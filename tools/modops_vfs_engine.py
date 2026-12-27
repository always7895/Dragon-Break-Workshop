"""M2a Pillar 1 VFS engine: Skyrim SE binary readers, two-tier VFS winners, shim cores."""
from __future__ import annotations
import concurrent.futures, configparser, datetime as dt, hashlib, io, json, marshal, math, mmap, os, re, shutil, stat, struct, tempfile, time, zlib
from collections import Counter, defaultdict
from contextlib import contextmanager, suppress
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from modops_shared import (_err, atomic_replace_bytes, hash_file, inherited_temp_dir, is_link, pmap,
    profile_text, read_json, read_json_or, read_modlist_lines, scan_tree, sha256_bytes, sha256_json, write_json)
def _shim(name): return __import__(name)  # Late-bound seams: shims own the names tests patch, so the engine resolves them through the shim module at call time.
def long_path(path):
    s = os.path.abspath(path)
    if os.name != "nt" or len(s) <= 240 or s.startswith("\\\\?\\"): return s
    return "\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s
READ_ERRORS = (OSError, ValueError, struct.error)  # PluginError and ArchiveUnverified are ValueErrors.
_READ_Z = (*READ_ERRORS, zlib.error)
def _attempt(action, default=None, errors=OSError):
    try: return action()
    except errors: return default
_up, _pk = struct.unpack_from, struct.pack
def _mod(ctx, *p): return Path(ctx.mo2).joinpath("mods", *p)
def _ow(ctx): return Path(ctx.mo2) / "overwrite"
def _origin(names, form): return names[min(form >> 24, len(names) - 1)]
def _u16(data, at=0): return _up("<H", data, at)[0]
def _u32(data, at=0): return _up("<I", data, at)[0]
def _low(path): return path.name.casefold()
def _folded(names): return {n.casefold() for n in names}
def _slash_key(path): return str(path).replace("\\", "/").casefold()
def _ranks(names): return {n.casefold(): i for i, n in enumerate(names)}
def _named(paths, name): return next((p for p in paths if _low(p) == name.casefold()), None)
def _real(path): return Path(os.path.realpath(path))
def _real_dirs(root): return (p for p in root.iterdir() if p.is_dir() and not is_link(p))
def _lz4_block(data, out, limit, floor=0):  # Bounded stdlib LZ4 block/frame decoder shared by SSE saves and v105 BSA resources.
    pos = 0
    def length(v):
        nonlocal pos
        extra = 255 if v == 15 else 0
        while extra == 255:
            if pos >= len(data): raise ValueError("truncated LZ4 length")
            extra, pos = data[pos], pos + 1
            v += extra
        return v
    while pos < len(data):
        tok, pos = data[pos], pos + 1
        cnt = length(tok >> 4)
        if pos + cnt > len(data) or len(out) + cnt > limit: raise ValueError("LZ4 literal exceeds bounds")
        out.extend(data[pos:pos + cnt])
        pos += cnt
        if pos == len(data): break
        if pos + 2 > len(data): raise ValueError("truncated LZ4 match")
        off, pos = _u16(data, pos), pos + 2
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
        if (flags := data[4]) >> 6 != 1 or flags & 1: raise ValueError("unsupported LZ4 frame version/dictionary")
        pos = 6 + (8 if flags & 8 else 0) + 1
        while True:
            if pos + 4 > len(data): raise ValueError("truncated LZ4 block header")
            sz, pos = _u32(data, pos), pos + 4
            if not sz: break
            raw, sz = bool(sz & 0x80000000), sz & 0x7fffffff
            if pos + sz > len(data): raise ValueError("truncated LZ4 block")
            if raw: out.extend(data[pos:pos + sz])
            else: _lz4_block(data[pos:pos + sz], out, expected, len(out) if flags & 0x20 else 0)
            if len(out) > expected: raise ValueError("LZ4 output exceeds declared size")
            pos += sz + (4 if flags & 0x10 else 0)
        if pos + (4 if flags & 4 else 0) != len(data): raise ValueError("LZ4 frame length differs from payload")
    if len(out) != expected: raise ValueError("BSA expanded size mismatch")
    return bytes(out)
def _inflate(data, limit):  # None: cut short, longer than limit, or followed by other bytes
    out = (z := zlib.decompressobj()).decompress(data, limit + 1)  # no flush(): it ignores the limit
    return out if z.eof and len(out) <= limit and not z.unused_data and not z.unconsumed_tail else None
MAX_MEMBER, MAX_INDEX = 128 << 20, 1_000_000  # SSE v105 / Oldrim v104 BSA and BA2 readers (offset + packed size bounded by the archive stat size).
class ArchiveUnverified(ValueError): pass
class BSAInventory(list):
    def __init__(self, rows, remainder):
        super().__init__(rows)
        self.remainder = remainder
def _read(file, at, size, total):
    if size < 0 or at < 0 or at + size > total or size > MAX_MEMBER: raise ArchiveUnverified("archive range invalid or oversized")
    file.seek(at)
    if len(raw := file.read(size)) != size: raise ArchiveUnverified("archive read incomplete")
    return raw
def _matches(raw, name):
    try: ansi, wide = re.compile(re.escape(name.encode("utf-8")), re.I), re.compile(re.escape(name.encode("utf-16le")), re.I)
    except UnicodeError as exc: raise ArchiveUnverified("unverifiable filename encoding") from exc
    return bool(ansi.search(raw) or wide.search(raw))
def _member(file, at, size, total, compressed, bsa=False, embedded=False, version=104):
    data = _read(file, at, size, total)
    if embedded:
        if not data or 1 + data[0] > len(data): raise ArchiveUnverified("truncated embedded BSA filename")
        data = data[1 + data[0]:]
    if not compressed: return data
    expected = None
    if bsa:
        if len(data) < 4: raise ArchiveUnverified("compressed BSA member lacks length")
        if (expected := _u32(data)) > MAX_MEMBER: raise ArchiveUnverified("compressed BSA member too large")
        data = data[4:]
    try:
        if bsa and version == 105: return _lz4_decode(data, expected)
        if (unpacked := _inflate(data, MAX_MEMBER)) is None: raise ArchiveUnverified("incomplete compressed member")
    except (ValueError, zlib.error) as exc: raise ArchiveUnverified("script/DLL compressed payload unverified") from exc
    if len(unpacked) > MAX_MEMBER or (expected is not None and len(unpacked) != expected): raise ArchiveUnverified("compressed member length mismatch")
    return unpacked
def bsa_member_data(file, entry, total): return _member(file, entry["offset"], (packed := entry["length"]) & 0x3fffffff, total, bool(entry["flags"] & 4) ^ bool(packed & 0x40000000), bsa=True, embedded=bool(entry["flags"] & 0x100), version=entry["version"])
def _bsa_name(raw):
    try: return raw.decode("utf-8")
    except UnicodeDecodeError: return _attempt(lambda: raw.decode("cp1252"), raw.decode("latin-1"), UnicodeDecodeError)
_BSA_MEMO, _TES4_MEMO, _COUNT_MEMO, _REC_MEMO, _MODAL_MEMO = {}, {}, {}, {}, {}
_QII, _4SIII = struct.Struct("<QII").unpack_from, struct.Struct("<4sIII").unpack_from
def _memo(cache, path, compute, cap=8192):
    try:
        st = os.stat(path)
        ck = (os.path.abspath(path), st.st_size, st.st_mtime_ns, st.st_ino) if time.time_ns() - st.st_mtime_ns > 60_000_000_000 else None
    except OSError: ck = None
    if ck is not None and (hit := cache.get(ck)) is not None: return hit
    res = compute()
    if ck is not None:
        if len(cache) >= cap: cache.clear()
        cache[ck] = res
    return res
def bsa_inventory(path):
    path = Path(path)
    def _parse():
        total = path.stat().st_size
        with path.open("rb") as file:
            magic, version, offset, flags, folders, count, _, name_bytes, _ = struct.unpack("<4s8I", _read(file, 0, 36, total))
            if magic != b"BSA\x00" or version not in (104, 105) or flags & 3 != 3 or folders > MAX_INDEX or count > MAX_INDEX: raise ArchiveUnverified("unsupported BSA header/name flags")
            if name_bytes > MAX_MEMBER: raise ArchiveUnverified("BSA file-name table too large")
            ftable = _read(file, offset, folders * (rec_sz := 24 if version == 105 else 16), total)
            counts = [_u32(ftable, i * rec_sz + 8) for i in range(folders)]
            if sum(counts) != count: raise ArchiveUnverified("BSA folder/file counts disagree")
            pos, entries = offset + folders * rec_sz, []
            for number in counts:
                if (length := _read(file, pos, 1, total)[0]) > 254: raise ArchiveUnverified("BSA folder-name length invalid")
                directory = _bsa_name(_read(file, pos + 1, length, total).rstrip(b"\0"))
                recs, pos = _read(file, pos + 1 + length, number * 16, total), pos + 1 + length + number * 16
                for i in range(number):
                    _h, plen, loc = _QII(recs, i * 16)
                    if loc + (plen & 0x3fffffff) > total: raise ArchiveUnverified("BSA member out of bounds")
                    entries.append((directory, plen, loc))
            raw_names, names, cursor = _read(file, pos, name_bytes, total), [], 0
            for index in range(count):
                if (term := raw_names.find(b"\0", cursor)) <= cursor: raise ArchiveUnverified(f"BSA filename table truncated or empty at member {index}")
                names.append(raw_names[cursor:term])
                cursor = term + 1
            return BSAInventory([{"name": ((folder + "/" if folder else "") + _bsa_name(name)).replace("\\", "/"), "length": length, "offset": loc, "flags": flags, "version": version} for name, (folder, length, loc) in zip(names, entries)], raw_names[cursor:])
    return _memo(_BSA_MEMO, path, _parse, 4096)
def _bsa(file, total, target):
    if _matches((inv := bsa_inventory(file.name)).remainder, target): return "ARCHIVE_FILENAME_REFERENCE"
    for entry in inv:
        if _matches(entry["name"].encode("utf-8", "replace"), target): return "ARCHIVE_FILENAME_REFERENCE"
        if entry["name"].casefold().endswith((".pex", ".dll")):
            try: data = bsa_member_data(file, entry, total)
            except ArchiveUnverified: return "ARCHIVE_SCRIPT_DLL_REFERENCE"
            if _matches(data, target): return "ARCHIVE_SCRIPT_DLL_REFERENCE"
    return None
def _ba2(file, total, target):
    magic, version, kind, count, names_at = struct.unpack("<4sI4sIQ", _read(file, 0, 24, total))
    if magic != b"BTDX" or kind != b"GNRL" or not 1 <= version <= 8 or count > MAX_INDEX: raise ArchiveUnverified("unsupported BA2 header/version/type")
    recs, at = _read(file, 24, count * 36, total), names_at
    for i in range(count):
        if not 0 < (length := _u16(_read(file, at, 2, total))) < 2048: raise ArchiveUnverified("BA2 filename invalid")
        raw, at = _read(file, at + 2, length, total), at + 2 + length
        if _matches(raw, target): return "ARCHIVE_FILENAME_REFERENCE"
        if raw.decode("utf-8", "replace").lower().endswith((".pex", ".dll")):
            offset, (packed, unpacked) = _up("<Q", recs, i * 36 + 16)[0], _up("<II", recs, i * 36 + 24)
            if unpacked > MAX_MEMBER: raise ArchiveUnverified("BA2 script/DLL too large")
            if len(data := _member(file, offset, packed or unpacked, total, compressed=bool(packed))) != unpacked: raise ArchiveUnverified("BA2 unpacked size mismatch")
            if _matches(data, target): return "ARCHIVE_SCRIPT_DLL_REFERENCE"
    return None
def archive_reference(path, plugin_name):
    try:
        total = (path := Path(path)).stat().st_size
        with path.open("rb") as file:
            if (magic := file.read(4)) == b"BSA\x00": return _bsa(file, total, plugin_name)
            if magic == b"BTDX": return _ba2(file, total, plugin_name)
            raise ArchiveUnverified("unknown archive signature")
    except (ArchiveUnverified, OSError, ValueError, struct.error): return "ARCHIVE_UNVERIFIED"
SAVE_MAGIC = b"TESV_SAVEGAME"
MAX_HEADER, MAX_PIXELS, MAX_COMPRESSED, MAX_UNCOMPRESSED, MAX_NAME, MAX_LIGHT, SAVE_CACHE_SCHEMA = 1 << 20, 8_388_608, 256 << 20, 512 << 20, 4096, 4096, "modops.save-cache.v1"
class SaveFormatError(ValueError): pass
def _linked(path): return _attempt(lambda: is_link(path), True)
class Cursor:
    error, short = SaveFormatError, "truncated save field"
    def __init__(self, buffer): self.data, self.pos = buffer, 0
    def take(self, size):
        if size < 0 or self.pos + size > len(self.data): raise self.error(self.short)
        self.pos += size
        return self.data[self.pos - size:self.pos]
    def number(self, fmt): return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]
    def wstring(self, *, header=False):
        if (length := self.number("<H")) > MAX_NAME: raise SaveFormatError("oversized save wstring")
        raw = self.take(length)
        if not header and (not raw or b"\0" in raw): raise SaveFormatError("invalid save plugin/name wstring")
        return raw.decode("cp1252", "replace" if header else "strict")
def _inspect_save(path):
    with Path(path).open("rb") as handle:
        if handle.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        if len(raw_sz := handle.read(4)) != 4: raise SaveFormatError("truncated save header size")
        if not 36 <= (hsz := _u32(raw_sz)) <= MAX_HEADER or len(hdr := handle.read(hsz)) != hsz: raise SaveFormatError("invalid or truncated save header")
        if (ver := (h := Cursor(hdr)).number("<I")) != 12: raise SaveFormatError("unsupported SSE save version")
        for fmt in ("<I", None, "<I", None, None, None, "<H", "<f", "<f", "<Q"): h.wstring(header=True) if fmt is None else h.number(fmt)
        w, ht, comp = h.number("<I"), h.number("<I"), h.number("<H")
        if h.pos != hsz or comp not in (1, 2) or not 0 < w * ht <= MAX_PIXELS: raise SaveFormatError("unrecognized save header, compression or dimensions")
        handle.seek(w * ht * 4, 1)
        if len(sz8 := handle.read(8)) != 8: raise SaveFormatError("truncated compressed-body sizes")
        unpacked_len, packed_len = struct.unpack("<II", sz8)
        if not 5 < unpacked_len <= MAX_UNCOMPRESSED or not 1 <= packed_len <= MAX_COMPRESSED: raise SaveFormatError("unreasonable save body lengths")
        if len(packed := handle.read(packed_len)) != packed_len: raise SaveFormatError("truncated compressed save body")
        if (body := _lz4_decode(packed, unpacked_len) if comp == 2 else _inflate(packed, unpacked_len)) is None: raise SaveFormatError("zlib save body is not complete")
        if len(body) != unpacked_len: raise SaveFormatError("uncompressed save length mismatch")
        form_ver, psiz = (c := Cursor(body)).number("<B"), c.number("<I")
        if not 70 <= form_ver <= 100 or psiz > len(body) - c.pos or psiz < 1: raise SaveFormatError("unknown SSE save form version or plugin info size")
        start, cnt_full = c.pos, c.number("<B")
        full, light = [c.wstring() for _ in range(cnt_full)], []
        if form_ver >= 78:
            if (cnt_light := c.number("<H")) > MAX_LIGHT: raise SaveFormatError("too many light plugins")
            light = [c.wstring() for _ in range(cnt_light)]
        if c.pos - start != psiz or len(_folded(full + light)) != len(full) + len(light): raise SaveFormatError("pluginInfoSize mismatch or duplicate plugin names")
        return {"verified": True, "full": full, "light": light, "version": ver, "form_version": form_ver, "compression": comp}
def _unverified_save(): return {"verified": False, "full": [], "light": []}
@lru_cache(maxsize=4096)
def _inspect_save_cached(path, mtime_ns, size, ctime_ns):
    return _attempt(lambda: _inspect_save(path), _unverified_save(), _READ_Z)
def save_details(path):
    try:
        st = (p := Path(path)).stat()
        return _inspect_save_cached(str(p.resolve()), st.st_mtime_ns, st.st_size, st.st_ctime_ns)
    except (OSError, ValueError): return _unverified_save()
def save_roots(ctx, *, all_profiles=False):
    roots = [Path(ctx.ini) / "Saves", Path(ctx.profile_dir) / "saves"]
    if _linked(Path(ctx.profile_dir)): raise OSError("MO2 profile directory linked; save inventory unverified")
    if all_profiles:
        if not (profiles := Path(ctx.mo2) / "profiles").is_dir() or _linked(profiles): raise OSError("MO2 profiles inventory missing or unsafe")
        for p in sorted(profiles.iterdir()):
            if _linked(p): raise OSError("MO2 profile symlink inventory is unverified")
            if p.is_dir(): roots.append(p / "saves")
    return list({str(r.absolute()).casefold(): r for r in roots}.values())
def _cache_digest(full, light): return sha256_json([full, light])
def _from_profile_cache(entry, stat):
    if not isinstance(entry, dict) or entry.get("verified") is not True or any(type(entry.get(ek)) is not int or entry[ek] != getattr(stat, sk) for ek, sk in (("mtime_ns", "st_mtime_ns"), ("ctime_ns", "st_ctime_ns"), ("size", "st_size"))): return None
    full, light = entry.get("full"), entry.get("light")
    if (not isinstance(full, list) or not isinstance(light, list) or len(full) > 255 or len(light) > MAX_LIGHT or any(not isinstance(n, str) or not n or "\0" in n or not n.casefold().endswith(PLUGIN_EXTS) for n in full + light) or len(_folded(full + light)) != len(full) + len(light) or entry.get("names_sha256") != _cache_digest(full, light)): return None
    return {"verified": True, "full": list(full), "light": list(light)}
def _recursive_ini_saves(root):
    files, unknown = [], []
    for cur, dirs, filenames in os.walk(root, topdown=True, followlinks=False, onerror=lambda e: unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {e.filename or root} ({type(e).__name__})")):
        for name in list(dirs):
            if _linked(child := Path(cur) / name):
                unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {child}")
                dirs.remove(name)
        files.extend(Path(cur) / n for n in filenames if n.casefold().endswith(".ess"))
    return sorted(files), unknown
MAX_GROUP_DEPTH, COMPRESSED, ESM_FLAG, MASTER_SUFFIXES, PLUGIN_EXTS = 64, 0x00040000, 0x1, (".esm", ".esl"), (".esp", ".esm", ".esl")
BASE_PLUGINS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
GENERATOR_PLUGIN_NAMES = frozenset(("npc appearances merged.esp", "pgpatcher.esp", "pg_1.esp", "dyndolod.esp", "dyndolod.esm", "occlusion.esp", "modops - leveled list merge.esp", "modops - face forward.esp", "modops - conflict patch.esp", *(f"modops - conflict patch {n}.esp" for n in range(2, 33))))
GENERATOR_RECEIPTS = (".modops-autogen.json", ".modops-generate.json")
class PluginError(ValueError): pass
def profile_mods(profile): return [(s[1:].strip(), s[0] == "+") for s in read_modlist_lines(profile) if s[1:].strip()]
def ordered_mods(profile): return [n for n, on in reversed(profile_mods(profile)) if on]
def iter_subrecords(source, end=None, *, wanted=None):
    buffered = isinstance(source, (bytes, bytearray, memoryview))
    if buffered:
        buf, pos, end = (memoryview(source) if isinstance(source, bytearray) else source), 0, (len(source) if end is None else end)
        limit = min(end, len(buf))
    else:
        pos = source.tell()
        if end is None:
            source.seek(0, 2)
            end = source.tell()
            source.seek(pos)
        limit = end
    def read_at(at, n, msg):
        if at + n > limit: raise PluginError(msg)
        if buffered: return buf[at:at + n]
        source.seek(at)
        if len(raw := source.read(n)) != n: raise PluginError(msg)
        return raw
    big = None
    while pos < end:
        kind, count = _up("<4sH", read_at(pos, 6, f"truncated subrecord header at offset {pos}"))
        if kind == b"XXXX":
            if count != 4 or big is not None: raise PluginError(f"malformed XXXX at offset {pos}")
            big, pos = _u32(read_at(pos + 6, 4, f"truncated XXXX at offset {pos}")), pos + 10
            continue
        if big is not None: count, big = big, None
        if (nxt := pos + 6 + count) > end: raise PluginError(f"subrecord payload exceeds containing record at offset {pos}")
        if wanted is None or kind in wanted:
            yield kind, bytes(read_at(pos + 6, count, f"truncated subrecord payload at offset {pos}"))
        pos = nxt
    if big is not None: raise PluginError(f"dangling XXXX at offset {pos}")
_BUF_T = (bytes, bytearray, memoryview, mmap.mmap)
def read_tes4(stream, size):
    buf = isinstance(stream, _BUF_T)
    hdr = stream[:24] if buf else (stream.seek(0), stream.read(24))[1]
    if size < 24 or len(hdr) != 24 or hdr[:4] != b"TES4": raise PluginError("plugin does not start with TES4")
    count, flags = _up("<II", hdr, 4)
    if (end := 24 + count) > size: raise PluginError("TES4 header exceeds file")
    if buf and len(stream) < end: raise PluginError("truncated TES4 header")
    out = {"masters": [], "raw_masters": [], "flags": flags, "start": end, "version": None, "records": None, "record_form_version": _u16(hdr, 20)}
    for kind, payload in iter_subrecords(stream[24:end] if buf else stream, count if buf else end, wanted={b"MAST", b"HEDR"}):
        if kind == b"MAST":
            out["raw_masters"].append(payload)
            out["masters"].append(_bsa_name(payload.rstrip(b"\0")))
        elif len(payload) >= 8: out["version"], out["records"] = _up("<fI", payload)
    return out
@contextmanager
def _plugin(path):
    with (path := Path(path)).open("rb") as f: yield f, (size := path.stat().st_size), read_tes4(f, size)
@contextmanager
def _plugin_buf(path):
    with (path := Path(path)).open("rb") as f:
        size = path.stat().st_size
        try: mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if size > 0 else None
        except (OSError, ValueError, io.UnsupportedOperation): mm = None
        if mm is not None:
            with mm: yield mm, size, read_tes4(mm, size)
        else: yield f, size, read_tes4(f, size)
def _tes4(path):
    def _parse():
        with _plugin(path) as (_f, _size, tes4): return tes4
    return _memo(_TES4_MEMO, path, _parse)
def _raw_slice(f, start, end):
    if isinstance(f, _BUF_T): return f[start:end]
    f.seek(start)
    return f.read(end - start)
def iter_records(stream, size, pos, *, top=None):
    buffered, stack, dial_pos = isinstance(stream, _BUF_T), [(size, None)], None
    while stack:
        boundary, prev_dial = stack[-1]
        if pos == boundary:
            stack.pop()
            dial_pos = prev_dial
            continue
        if pos + 24 > boundary: raise PluginError(f"truncated GRUP/record header at offset {pos}")
        hdr = stream if buffered else _raw_slice(stream, pos, pos + 24)
        off = pos if buffered else 0
        if not buffered and len(hdr) != 24: raise PluginError(f"truncated GRUP/record header at offset {pos}")
        kind, count, flags, form_id = _4SIII(hdr, off)
        if kind == b"GRUP":
            if count < 24 or (end := pos + count) > boundary: raise PluginError(f"bad GRUP size at offset {pos}")
            if len(stack) > MAX_GROUP_DEPTH: raise PluginError(f"GRUP nesting exceeds {MAX_GROUP_DEPTH} at offset {pos}")
            if top is not None and form_id == 0 and hdr[off + 8:off + 12] not in top:
                pos = end
                continue
            stack.append((end, dial_pos))
            pos += 24
            continue
        if (end := pos + 24 + count) > boundary: raise PluginError(f"record extends outside containing GRUP at offset {pos}")
        if kind == b"DIAL": dial_pos = pos
        yield pos, kind, flags, form_id, end, dial_pos
        pos = end
def resolve_formid(form_id, masters, own):
    if not form_id: return None
    idx, obj = (form_id >> 24) & 0xff, form_id & 0xffffff
    if idx < len(masters): return masters[idx].casefold(), obj
    if idx == len(masters): return own.casefold(), obj
    raise PluginError(f"unresolved FormID master index {idx}")
def decompress_record(body, max_size=128 << 20):
    if len(body) < 4: raise PluginError("compressed record lacks declared unpacked size")
    if (declared := _u32(body)) > max_size: raise PluginError(f"unreasonable decompressed record size {declared}")
    inflated = (z := zlib.decompressobj()).decompress(body[4:], declared + 1)
    if not z.eof or z.unused_data or len(inflated) != declared: raise PluginError(f"compressed record length mismatch declared={declared} actual={len(inflated)}")
    return inflated
def _record_body(f, pos, end, flags):
    body = _raw_slice(f, pos + 24, end)
    return _attempt(lambda: decompress_record(body), None, (ValueError, zlib.error)) if flags & COMPRESSED else body
def pack_subrecord(tag, payload):
    tag = tag.encode("latin-1") if isinstance(tag, str) else tag
    return (b"XXXX" + _pk("<HI", 4, len(payload)) + tag + _pk("<H", 0) + payload) if len(payload) > 0xffff else (tag + _pk("<H", len(payload)) + payload)
def pack_record(header, body, form_id=None): return header[:4] + _pk("<II", len(body), _u32(header, 8) & ~COMPRESSED) + (header[12:16] if form_id is None else _pk("<I", form_id)) + header[16:24] + body
def pack_grup(label, inner, group_type=0): return b"GRUP" + _pk("<I", 24 + len(inner)) + (label.encode("latin-1") if isinstance(label, str) else label) + _pk("<IHHHH", group_type, 0, 0, 0, 0) + inner
def stat_sha256(path, cache=None):
    try: info = (path := Path(path)).stat()
    except OSError: return None
    stamp, key = [info.st_size, info.st_mtime_ns], str(path)
    if cache is not None and isinstance(hit := cache.get(key), list) and hit[:2] == stamp: return hit[2]
    digest = hash_file(path)
    if cache is not None: cache[key] = stamp + [digest]
    return digest
def _plugins_in(folder): return (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in PLUGIN_EXTS)
def plugin_paths(mo2, game, enabled_mods):
    visible = {}
    for base, prov in ([(game / "Data", None)] if game is not None else []) + [(mo2 / "mods" / n, n) for n in enabled_mods]:
        for p in sorted(_plugins_in(base)) if base.is_dir() else (): visible[_low(p)] = {"name": p.name, "path": p, "provider": prov}
    return visible
def is_master_plugin(name, path=None, cache=None):
    if str(name).casefold().endswith(MASTER_SUFFIXES): return True
    if path is None: return False
    if cache is not None and (key := str(path)) in cache: return cache[key]
    flagged = False
    with suppress(OSError, struct.error), Path(path).open("rb") as s:
        head = s.read(24)
        flagged = len(head) == 24 and head[:4] == b"TES4" and bool(_u32(head, 8) & ESM_FLAG)
    if cache is not None: cache[str(path)] = flagged
    return flagged
def _plugin_masters(item): return _attempt(lambda: _tes4(item["path"])["masters"], [], (OSError, ValueError)) if item else []
def hoisted_plugins(names, visible, cache=None):
    visible, listed = visible or {}, {str(n).casefold(): n for n in names}
    flags = {k: is_master_plugin(n, visible[k]["path"] if k in visible else None, cache) for k, n in listed.items()}
    seen, hoisted = set(stack := [k for k, v in flags.items() if v]), set()
    while stack:
        for ref in _plugin_masters(visible.get(stack.pop())):
            if (rk := ref.casefold()) in listed and rk not in seen:
                seen.add(rk)
                stack.append(rk)
                if not flags.get(rk): hoisted.add(rk)
    return hoisted
def effective_load_order(names, visible=None, cache=None, implicit=BASE_PLUGINS):
    visible, names = visible or {}, list(names)
    present = {str(n).casefold(): n for n in names}
    pinned = [present[str(n).casefold()] for n in implicit if str(n).casefold() in present]
    pinned_keys, hoisted, masters, others = _folded(map(str, pinned)), hoisted_plugins(names, visible, cache), [], []
    for name in names:
        if (k := str(name).casefold()) not in pinned_keys: (masters if k in hoisted or is_master_plugin(name, visible[k]["path"] if k in visible else None, cache) else others).append(name)
    return pinned + masters + others
def read_plugin_list(path, *, active_only=False):
    if not (path := Path(path)).is_file(): return []
    return [t.lstrip("*").strip() for line in profile_text(path).splitlines() if (t := line.strip()) and not t.startswith("#") and (not active_only or t.startswith("*"))]
def generator_owners(mods_dir, mods=None, generated=()):
    mods_dir, gen_keys, names = Path(mods_dir), _folded(map(str, generated)), _shim("modops_conflicts").GENERATOR_PLUGIN_NAMES
    if mods is None: mods = _attempt(lambda: [p.name for p in mods_dir.iterdir() if p.is_dir()], [])
    owners = {}
    for mod in mods:
        folder = mods_dir / mod
        receipt = next((read_json_or(folder / rn, {}) for rn in GENERATOR_RECEIPTS if (folder / rn).is_file()), None)
        trusted = receipt is None and (mod.casefold() in gen_keys or mod.casefold() == "dyndolod output" or mod.casefold().startswith("dyndolod output - "))
        if receipt is None and not trusted: continue
        hashes = {str(k).casefold(): v for k, v in files.items()} if isinstance(files := ((receipt or {}).get("files") if isinstance(receipt, dict) else None), dict) else {}
        for item in _attempt(lambda: list(folder.iterdir()), []):
            if item.is_file() and item.suffix.casefold() in PLUGIN_EXTS and not (trusted and _low(item) not in names): owners.setdefault(_low(item), {})[mod] = d if isinstance(d := hashes.get(_low(item)), str) else None
    return owners
def is_foreign_generator_output(plugin, mod, owners):
    key = str(plugin).casefold()
    return False if ((key not in _shim("modops_conflicts").GENERATOR_PLUGIN_NAMES and key not in owners) or mod is None) else str(mod).casefold() not in {m.casefold() for m in owners.get(key, {})}
COUNTED_TYPES = frozenset({b"REFR", b"ACHR", b"PGRE", b"PMIS", b"PHZD", b"PARW", b"PBAR", b"PBEA", b"PCON", b"PFLA"})
FAIL_THRESHOLD, TOP_N, ESL_FLAG, PERSISTENT_FLAG = 800_000, 20, 0x200, 0x400
SOURCE = {"verified": False, "repository": "TES5Edit/TES5Edit", "commit": None, "file": None, "lines": None, "note": "Count Loaded Refs.pas is absent at the pinned commit 081cd8672bd366306eaafbbc8771f3a72c6cea7a; no counting rule was verified."}
def verdict(total): return "FAIL" if total >= FAIL_THRESHOLD else "REPORT"
def active_plugins(profile_dir): return read_plugin_list(p, active_only=True) if (p := profile_dir / "plugins.txt").is_file() else None
def _index_locations(mo2, profile_dir, game_data):
    game, where = game_data.parent if game_data and game_data.name.casefold() == "data" else None, {}
    if game_data and game is None and game_data.is_dir(): where.update({_low(p): (p, "<game Data>") for p in sorted(_plugins_in(game_data))})
    for k, item in plugin_paths(mo2, game, ordered_mods(profile_dir)).items(): where[k] = (item["path"], item["provider"] or "<game Data>")
    if (ow := mo2 / "overwrite").is_dir(): where.update({_low(p): (p, "overwrite") for p in _plugins_in(ow)})
    return where
def count_plugin(path):
    def _parse():
        with _plugin_buf(path) as (src, size, tes4):
            counted = [(tag.decode("ascii"), flags) for _pos, tag, flags, *_ in iter_records(src, size, tes4["start"]) if tag in COUNTED_TYPES]
        return dict(Counter(tag for tag, _ in counted)), dict(Counter(tag for tag, flags in counted if not flags & PERSISTENT_FLAG)), tes4["flags"]
    return _memo(_COUNT_MEMO, path, _parse)
def count_refs(mo2, profile_dir, game_data=None, implicit=()):
    if (names := active_plugins(profile_dir)) is not None and implicit:
        listed = _folded(names)
        names = [n for n in implicit if n.casefold() not in listed] + names
    if names is None: return {"status": "REPORT", "error": "NO_PLUGINS_TXT", "spec_count": 0, "total": 0, "top": [], "source": SOURCE, "plugins": 0, "unreadable": []}
    where, rows, unreadable, missing, total, spec = _index_locations(mo2, profile_dir, game_data), [], [], [], 0, 0
    present = [(n, *hit) for n in names if (hit := where.get(n.casefold())) is not None or missing.append(n)]
    def _one(it):
        try: return (*it, count_plugin(it[1]), None)
        except (OSError, ValueError) as exc: return (*it, None, _err(exc))
    for name, path, provider, counted, err in pmap(_one, present, 8):
        if err is not None:
            unreadable.append({"plugin": name, "error": err})
            continue
        everything, temporary, flags = counted
        contrib = 0 if ((esm := bool(flags & ESM_FLAG)) or path.suffix.lower() == ".esl") else sum(temporary.values())
        total, spec = total + sum(everything.values()), spec + contrib
        rows.append({"plugin": path.name, "provider": provider, "count": contrib, "total": sum(everything.values()), "temporary": sum(temporary.values()), "by_type": temporary, "esm": esm, "esl": bool(flags & ESL_FLAG)})
    spec_rows = sorted((r for r in rows if r["count"]), key=lambda r: (-r["count"], r["plugin"].casefold()))
    return {"status": verdict(spec), "spec_count": spec, "spec_threshold": FAIL_THRESHOLD, "total": total, "plugins": len(rows), "top": spec_rows[:TOP_N], "missing": missing, "unreadable": unreadable, "source": SOURCE, "label": "spec_count = temporary placed refs in plugins that are neither ESM-flagged nor .esl; total = every counted record in all active plugins (context only). Neither is the runtime handle count.", "rule": {"types": sorted(t.decode("ascii") for t in COUNTED_TYPES), "spec": "temporary (0x400 off) in plugins without ESM flag 0x1 and not .esl", "top_ranks": "spec_count contribution per plugin"}}
LOCALIZED_FLAG, KINDS = 0x80, ("strings", "dlstrings", "ilstrings")
_COMMON, _ONLY = ("FULL", "DESC"), {"REFR": ("FULL",), "GMST": (), "BPTD": ("BPTN",)}
_EXTRA = {"NPC_": ("SHRT",), "BOOK": ("CNAM",), "QUST": ("NNAM", "CNAM"), "INFO": ("NAM1", "RNAM"), "MESG": ("ITXT",), "MGEF": ("DNAM",), "ACTI": ("RNAM",), "FLOR": ("RNAM",), "WOOP": ("TNAM",), "NOTE": ("TNAM",), "REGN": ("RDMP",), "PERK": ("EPF2",), "FACT": ("MNAM", "FNAM"), "LSCR": (), "RACE": (), "LCTN": (), "DIAL": ()}
_NO_COMMON = frozenset(("TES4", "GRUP", "REFR", "ACHR", "NAVM", "LAND", "PGRE", "PHZD", "PARW", "PBAR", "PBEA", "PCON", "PFLA", "PMIS", "NAVI", "DLBR", "DLVW", "LAYR"))
class Unrepairable(Exception): pass
def lstring_subrecords(rtype): return frozenset(_ONLY[rtype]) if rtype in _ONLY else frozenset() if rtype in _NO_COMMON else frozenset(_COMMON + _EXTRA.get(rtype, ()))
def table_kind(rtype, sub): return "dlstrings" if (sub == "DESC" and rtype != "LSCR") or (sub == "CNAM" and rtype in ("BOOK", "QUST")) else "ilstrings" if rtype == "INFO" and sub == "NAM1" else "strings"
def _looks_inline4(payload):
    if len(payload) != 4 or payload[3] != 0 or payload[0] == 0: return False
    try: text = payload[:3].decode("utf-8")
    except UnicodeDecodeError: return False
    return all(ch.isprintable() or ch in "\r\n\t" for ch in text) and any(ch.isalpha() for ch in text)
def _body(mm, pos, end, flags):
    raw = bytes(mm[pos + 24:end])
    if not flags & COMPRESSED: return raw
    if len(raw) < 4: raise ValueError(f"compressed record too short at offset {pos}")
    return zlib.decompress(raw[4:])
def open_plugin(path, handler):
    with Path(path).open("rb") as f:
        if (size := f.seek(0, 2)) < 24: raise PluginError("plugin smaller than TES4 record header")
        f.seek(0)
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm: return handler(mm, size)
def _scan_bytes(buf, size):
    out = {"localized": False, "inline": [], "ids": 0, "errors": [], "bad_ids": []}
    hdr = read_tes4(buf, size)
    loc = out["localized"] = bool(hdr["flags"] & LOCALIZED_FLAG)
    for pos, kind, flags, fid, end, _d in iter_records(buf, size, hdr["start"]):
        if not (wanted := lstring_subrecords(rtype := kind.decode("latin-1")) if fid else ()): continue
        for sub, payload in iter_subrecords(_body(buf, pos, end, flags)):
            if (name := sub.decode("latin-1")) in wanted and payload.rstrip(b"\0"):
                is_id = len(payload) == 4 and not _looks_inline4(payload)
                if loc and is_id: out["ids"] += 1
                elif loc: out["inline"].append((rtype, fid, name, payload))
                elif is_id: out["bad_ids"].append((rtype, fid, name, payload))
    return out
def ls_scan_plugin(path):
    try: return open_plugin(path, _scan_bytes)
    except _READ_Z as exc: return {"localized": False, "inline": [], "ids": 0, "errors": [_err(exc)], "bad_ids": []}
def classify(scan):
    if scan["errors"]: return "error"
    if scan["localized"] and scan["inline"]: return "all_inline_localized" if not scan["ids"] else "inline_in_localized"
    return "ids_in_nonlocalized" if not scan["localized"] and scan["bad_ids"] else "ok"
def string_spans(data, kind, *, unique_ids=False):
    if kind not in KINDS or len(data) < 8: raise ValueError("invalid strings kind/header")
    count, size = _up("<II", data)
    base, seen = 8 + count * 8, set()
    if base + size != len(data): raise ValueError("strings directory/data size differs from file")
    for i in range(count):
        sid, offset = _up("<II", data, 8 + i * 8)
        start = ts = base + offset
        if (unique_ids and sid in seen) or start >= len(data): raise ValueError("duplicate string ID or invalid offset")
        seen.add(sid)
        if kind == "strings": end = data.find(b"\0", start) + 1
        elif start + 4 > len(data): raise ValueError("truncated string length")
        else: ts, end = ts + 4, ts + 4 + _u32(data, start)
        if end <= ts or end > len(data) or data[end - 1] != 0: raise ValueError("string exceeds data block or lacks terminator")
        yield sid, start, ts, end
def table_entries(data, kind): return [(sid, bytes(data[s:e])) for sid, s, _, e in string_spans(data, kind)]
def encode_entry(kind, text): return text + b"\0" if kind == "strings" else _pk("<I", len(text) + 1) + text + b"\0"
def build_table(rows):
    directory, body = bytearray(), bytearray()
    for sid, raw in rows:
        directory += _pk("<II", sid, len(body))
        body += raw
    return _pk("<II", len(rows), len(body)) + bytes(directory) + bytes(body)
def entry_text(kind, raw): return raw[:-1] if kind == "strings" else raw[4:-1]
def _tes4_end(data):
    if data[:4] != b"TES4" or len(data) < 24: raise PluginError("plugin does not start with TES4")
    return 24 + _u32(data, 4)
def _rewrite_range(data, pos, end, decide):
    out = bytearray()
    while pos < end:
        if pos + 24 > end: raise PluginError(f"truncated header at offset {pos}")
        kind, size = data[pos:pos + 4], _u32(data, pos + 4)
        if kind == b"GRUP":
            if size < 24 or (stop := pos + size) > end: raise PluginError(f"bad GRUP size at offset {pos}")
            inner = _rewrite_range(data, pos + 24, stop, decide)
            out += kind + _pk("<I", 24 + len(inner)) + data[pos + 8:pos + 24] + inner
            pos = stop
            continue
        if (stop := pos + 24 + size) > end: raise PluginError(f"record extends outside its group at offset {pos}")
        flags, rtype, new_body = _u32(data, pos + 8), kind.decode("latin-1"), None
        if wanted := lstring_subrecords(rtype):
            parts, changed = [], False
            for tag, payload in iter_subrecords(_body(data, pos, stop, flags)):
                if (rep := decide(rtype, name, payload) if (name := tag.decode("latin-1")) in wanted else None) is not None and rep != payload: payload, changed = rep, True
                parts.append(pack_subrecord(tag, payload))
            if changed:
                new_body = b"".join(parts)
                if flags & COMPRESSED: new_body = _pk("<I", len(new_body)) + zlib.compress(new_body)
        out += data[pos:stop] if new_body is None else kind + _pk("<I", len(new_body)) + data[pos + 8:pos + 24] + new_body
        pos = stop
    return bytes(out)
def clear_localized_flag(data):
    _tes4_end(data)
    return data[:8] + _pk("<I", _u32(data, 8) & ~LOCALIZED_FLAG) + data[12:]
def move_inline_to_tables(data, tables):
    tables = {k: list(tables.get(k, ())) for k in KINDS}
    used = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    next_id, known, moved = 1 + max([0] + [sid for rows in tables.values() for sid, _ in rows]), {}, [0]
    def decide(rtype, sub, payload):
        nonlocal next_id
        kind = table_kind(rtype, sub)
        if len(payload) == 4 and (_u32(payload) in used[kind] or not _looks_inline4(payload)): return None
        if not (text := payload.split(b"\0", 1)[0]): return b"\0\0\0\0"
        if (kind, text) not in known:
            known[(kind, text)] = next_id
            tables[kind].append((next_id, encode_entry(kind, text)))
            used[kind].add(next_id)
            next_id += 1
        moved[0] += 1
        return _pk("<I", known[(kind, text)])
    start = _tes4_end(data)
    return bytes(data[:start]) + _rewrite_range(data, start, len(data), decide), tables, moved[0]
def _iter_ids(data):
    found = []
    _rewrite_range(data, _tes4_end(data), len(data), lambda rt, sub, p: found.append((table_kind(rt, sub), _u32(p))) if len(p) == 4 and any(p) and not _looks_inline4(p) else None)
    return found
def unresolved_ids(data, tables):
    index = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    return {(k, sid) for k, sid in _iter_ids(data) if sid not in index.get(k, ())}
def verify_plugin(data, tables=None, tolerated=frozenset()):
    if len(data) < 24: return ["PluginError: plugin smaller than TES4 record header"]
    try: scan = _scan_bytes(data, len(data))
    except _READ_Z as exc: return [_err(exc)]
    problems = list(scan["errors"])
    if scan["localized"] and scan["inline"]: problems.append(f"{len(scan['inline'])} inline lstring(s) remain in a localized plugin")
    if tables is not None and scan["localized"]: problems += [f"unresolved {kind} ID {sid}" for kind, sid in sorted(unresolved_ids(data, tables) - set(tolerated))][:1]
    return problems
ESP_NAME, FAILED_RE = "NPC Appearances Merged.esp", re.compile(r"(?m)^[^\r\n]*\[ERR\] Analysis failed for (.+?)[ \t]*\r?$")
FACEGEOM_RE = re.compile(r"^meshes/actors/character/facegendata/facegeom/([^/]+)/([0-9a-f]{8})\.nif$")
FACETINT_RE = re.compile(r"^textures/actors/character/facegendata/facetint/([^/]+)/([0-9a-f]{8})\.dds$")
FACE_SUBS = (b"PNAM", b"FTST", b"NAM9", b"QNAM", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS", b"HCLF", b"TIND")
FORMID_FACE_SUBS, HEAD_FIELDS = frozenset((b"PNAM", b"FTST", b"HCLF")), frozenset(("PNAM", "RNAM"))
GAME_FACEGEN_DIRS = (("geom", "meshes/actors/character/facegendata/facegeom", ".nif"), ("tint", "textures/actors/character/facegendata/facetint", ".dds"))
BASE_GAME_PLUGINS = tuple(n.casefold() for n in BASE_PLUGINS)
def read_plugin(path):
    with _plugin(path) as (f, size, tes4): rows = [(tag, fid) for _p, tag, _fl, fid, *_ in iter_records(f, size, tes4["start"])]
    return tes4["masters"], [fid for tag, fid in rows if tag == b"NPC_"], len(rows)
def localized_inline_npc_names(path):
    with _plugin(path) as (f, size, tes4):
        if not tes4["flags"] & 0x80: return 0
        return sum(1 for pos, tag, flags, _fid, end, _d in iter_records(f, size, tes4["start"], top=(b"NPC_",)) if tag == b"NPC_" and (body := _record_body(f, pos, end, flags)) is not None for _s, p in iter_subrecords(body, wanted={b"FULL"}) if len(p) != 4)
def malformed_sources(mods_dir, failed_names):
    wanted, found = _folded(map(str, failed_names)), {}
    for folder in _attempt(lambda: sorted(p for p in Path(mods_dir).iterdir() if p.is_dir()), []):
        for name in wanted:
            for cand in (folder / name, *(c for c in folder.glob("*") if c.name.casefold() == name)):
                bad = _attempt(lambda: localized_inline_npc_names(cand) if cand.is_file() else 0, 0, READ_ERRORS)
                if bad:
                    found.setdefault(name, []).append((folder.name, bad))
                    break
    return found
def bsa_paths(path): return _attempt(lambda: {r["name"].lower() for r in bsa_inventory(path)}, set(), READ_ERRORS)
def facegen_keys(root):
    root = Path(root)
    return {(m.group(1), m.group(2)) for p in root.rglob("*") if p.is_file() and (sfx := p.suffix.lower()) in (".bsa", ".nif") for rel in (bsa_paths(p) if sfx == ".bsa" else (p.relative_to(root).as_posix(),)) if (m := FACEGEOM_RE.match(rel.replace("\\", "/").lower()))}
def _origin_names(tes4, path): return [m.casefold() for m in tes4["masters"]] + [Path(path).name.casefold()]
def _npc_header(path): return _origin_names(tes4 := _tes4(path), path), tes4["start"]
def _masters(path): return _npc_header(path)[0]
def _read_top(path, labels):
    with _plugin(path) as (f, size, tes4):
        names = _origin_names(tes4, path)
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=labels):
            if tag in labels and (body := _record_body(f, pos, end, flags)) is not None: yield names, tag, form, list(iter_subrecords(body))
def _ref(names, form): return f"{_origin(names, form)}:{(form & 0xFFFFFF):06x}"
def npc_records(path, wanted=None):
    rows = {}
    for names, _tag, form, subs in _read_top(path, (b"NPC_",)):
        key = (_origin(names, form), f"{form & 0xFFFFFF:08x}")
        if wanted is not None and key not in wanted: continue
        row, template = {"face": [], "rnam": None, "female": False, "templated": False, "edid": ""}, False
        for sub, payload in subs:
            if sub in FACE_SUBS: row["face"].append((sub, _ref(names, _u32(payload)).encode("utf-8") if sub in FORMID_FACE_SUBS and len(payload) == 4 else payload))
            elif sub == b"RNAM" and len(payload) == 4: row["rnam"] = _ref(names, _u32(payload))
            elif sub == b"ACBS" and len(payload) >= 20: row["female"], row["templated"] = bool(_u32(payload) & 1), bool(_u16(payload, 18) & 1)
            elif sub == b"TPLT": template = True
            elif sub == b"EDID": row["edid"] = payload.split(b"\0", 1)[0].decode("latin-1")
        row["face"], row["templated"] = tuple(row["face"]), row["templated"] and template
        rows[key] = row
    return rows
class HeadTables:
    def __init__(self, plugins, order=()): self.plugins, self.rank, self.race_rank, self.type_rank, self._loaded, self.types, self.defined, self.races, self.extras, self.extra_rank, self.edids = plugins, {n: i for i, n in enumerate(order)}, {}, {}, set(), {}, set(), {}, {}, {}, {}
    def _load(self, origin):
        if origin in self._loaded or (path := self.plugins.get(origin)) is None: return self._loaded.add(origin)
        self._loaded.add(origin)
        rank = self.rank.get(origin, -1)
        with suppress(*READ_ERRORS):
            for names, tag, form, subs in _read_top(path, (b"HDPT", b"RACE")):
                key = _ref(names, form)
                if tag == b"HDPT":
                    self.defined.add(key)
                    if (named := dict(subs)).get(b"MODL", b"").strip(b"\0"): self.edids[key] = named.get(b"EDID", b"").rstrip(b"\0")  # a part without a model leaves no shape in the face mesh
                    for sub, payload in subs:
                        if sub == b"PNAM" and len(payload) == 4 and rank >= self.type_rank.get(key, -1): self.types[key], self.type_rank[key] = _u32(payload), rank
                    ex = tuple(_ref(names, f) for sub, payload in subs if sub == b"HNAM" and len(payload) == 4 and (f := _u32(payload)))
                    if rank >= self.extra_rank.get(key, -1): self.extras[key], self.extra_rank[key] = ex, rank  # an override without HNAM clears them
                elif tag == b"RACE":
                    heads, inhead, sex = {0: [], 1: []}, False, None
                    for sub, payload in subs:
                        if sub == b"NAM0": inhead = True
                        elif inhead and sub in (b"MNAM", b"FNAM"): sex = 0 if sub == b"MNAM" else 1
                        elif inhead and sex is not None and sub == b"HEAD" and len(payload) == 4: heads[sex].append(_ref(names, _u32(payload)))
                    if rank >= self.race_rank.get(key, -1): self.races[key], self.race_rank[key] = heads, rank
    def _loaded_for(self, ref):
        self._load(ref.split(":", 1)[0])
        return self
    def exists(self, ref): return ref in self._loaded_for(ref).defined
    def head_type(self, ref): return self._loaded_for(ref).types.get(ref)
    def extra_parts(self, ref): return self._loaded_for(ref).extras.get(ref, ())
    def race_defaults(self, race, female): return self._loaded_for(race).races.get(race, {}).get(1 if female else 0, []) if race else []
    def effective_parts(self, row):
        parts = {p.decode("utf-8") for t, p in row["face"] if t == b"PNAM"}
        have = {self.head_type(p) for p in parts} - {None}
        for d in self.race_defaults(row["rnam"], row["female"]):
            if (k := self.head_type(d)) is not None and k not in have:
                parts.add(d)
                have.add(k)
        todo = list(parts)  # the engine attaches HDPT.HNAM extra parts transitively; the set stops cycles
        while todo: todo.extend(e for e in self.extra_parts(todo.pop()) if e not in parts and not parts.add(e))
        return parts
    def shapes(self, row):
        return {(self.edids.get(p) or p.encode("utf-8")).lower() for p in self.effective_parts(row) if p in self.edids or not self.exists(p)}
def face_diff(a, b, tables):
    for s in [x for r in (a, b) for x in ([r["rnam"]] if r["rnam"] else []) + [p.decode("utf-8") for t, p in r["face"] if t == b"PNAM"]]: tables._loaded_for(s)
    diff = ({"RNAM"} if a["rnam"] != b["rnam"] else set()) | ({"PNAM"} if tables.shapes(a) != tables.shapes(b) else set())
    def group(row):
        fields, layers = {}, []
        for tag, payload in row["face"]:
            if tag == b"TINI": layers.append([payload])
            elif tag in (b"TINC", b"TINV", b"TIND") and layers: layers[-1].append((tag, payload))
            elif tag not in (b"TIAS", b"PNAM"): fields.setdefault(tag, []).append(payload)
        return fields, sorted(map(repr, layers))
    near = lambda x, y: len(x) == len(y) and not len(x) % 4 and max(abs(i - j) for i, j in zip(struct.unpack(f"<{len(x)//4}f", x), struct.unpack(f"<{len(x)//4}f", y))) < 0.01
    (fa, la), (fb, lb) = group(a), group(b)
    for tag in (b"FTST", b"HCLF", b"NAM9", b"QNAM", b"NAMA"):
        if (x := fa.get(tag, [])) != (y := fb.get(tag, [])) and not (tag in (b"NAM9", b"QNAM") and len(x) == len(y) == 1 and near(x[0], y[0])): diff.add(tag.decode())
    return diff | ({"TINT"} if la != lb else set())
def _entries(folder, ext): return (e for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(ext))
def _scan_loose(base, sub, ext):
    out, root = set(), Path(base) / sub
    for folder in _attempt(lambda: [p for p in root.iterdir() if p.is_dir()], []):
        with suppress(OSError): out.update((folder.name.casefold(), e.name[:8].lower()) for e in _entries(folder, ext) if len(e.name) == 8 + len(ext))
    return out
def _scan_bsa(path):
    geom, tint = set(), set()
    for rel in bsa_paths(path):
        if (m := FACEGEOM_RE.match(rel)): geom.add((m.group(1), m.group(2)))
        elif (m := FACETINT_RE.match(rel)): tint.add((m.group(1), m.group(2)))
    return geom, tint
def _plugin_names(folder): return [e.name for e in _entries(folder, PLUGIN_EXTS)]
def _mods_with_plugins(mods_dir, mods):
    for rank, mod in enumerate(mods):
        with suppress(OSError): yield rank, mod, Path(mods_dir) / mod, _plugin_names(Path(mods_dir) / mod)
def plugin_files(mods_dir, mods_lowest_first, game_data):
    plugins, owner = {}, {}
    if game_data and Path(game_data).is_dir():
        for name in _plugin_names(game_data): plugins[name.casefold()], owner[name.casefold()] = Path(game_data) / name, None
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    for _rank, mod, folder, names in _mods_with_plugins(mods_dir, mods_lowest_first):
        for name in names:
            if not is_foreign_generator_output(name, mod, owners): plugins[name.casefold()], owner[name.casefold()] = folder / name, mod
    return plugins, owner
def facegen_sources(mods_dir, mods_lowest_first, game_data, order):
    index, position, owners, winning_bsas = {"geom": {}, "tint": {}}, {n: i for i, n in enumerate(order)}, generator_owners(mods_dir, list(mods_lowest_first)), {}
    def put(kind, keys, prio, src):
        for k in keys: index[kind].setdefault(k, []).append((prio, src))
    sources = ([(game_data, None, -1, ("game",))] if game_data and Path(game_data).is_dir() else []) + [
        (folder, mod, rank, ("loose", mod)) for rank, mod, folder, _ in _mods_with_plugins(mods_dir, mods_lowest_first)
    ] + ([(ow, "overwrite", len(mods_lowest_first), ("loose", "overwrite"))] if (ow := Path(mods_dir).parent / "overwrite").is_dir() and not is_link(ow) else [])
    for folder, mod, rank, src in sources:
        for bsa in _attempt(lambda f=folder: sorted(e.path for e in _entries(f, ".bsa")), []): winning_bsas[os.path.basename(bsa).casefold()] = (bsa, mod)
        for kind, sub, ext in GAME_FACEGEN_DIRS: put(kind, _scan_loose(folder, sub, ext), (2, rank), src)
    active_stems = [(n, os.path.splitext(n)[0].lower()) for n in order]
    for bsa_key, (bsa, mod) in winning_bsas.items():
        if mod is None:
            for kind, vals in zip(("geom", "tint"), _scan_bsa(bsa)): put(kind, vals, (0, -1), ("game",))
        elif matches := [n for n, st in active_stems if ((ak := bsa_key.lower()) == st + ".bsa" or ak.startswith(st + " - ")) and not is_foreign_generator_output(n, mod, owners)]:
            best_n = max(matches, key=position.get)
            for kind, vals in zip(("geom", "tint"), _scan_bsa(bsa)): put(kind, vals, (1, position[best_n]), ("bsa", mod, best_n))
    return index
def output_facegen_split(root):
    root, loose = Path(root), {k: _scan_loose(Path(root), sub, ext) for k, sub, ext in GAME_FACEGEN_DIRS}
    bsa = [_scan_bsa(p) for p in root.rglob("*.bsa")]
    return loose["geom"], loose["tint"], set().union(*(g for g, _ in bsa)), set().union(*(t for _, t in bsa))
class FaceModel:
    def __init__(self, mods_dir, mods_lowest_first, game_data, plugin_names=None, esp=None, esp_name=ESP_NAME, produced=None, output_mod=None, wanted=None, implicit=None):
        implicit, self.own, self.mods_dir = (BASE_PLUGINS if implicit is None else implicit), esp_name.casefold(), Path(mods_dir)
        mods = [m for m in mods_lowest_first if m.casefold() != ((output_mod or "").casefold() if esp is not None else "")]
        self.plugins, self.owner = plugin_files(mods_dir, mods, game_data)
        if esp is not None: self.plugins.pop(self.own, None)
        if plugin_names is None: listed = sorted(self.plugins, key=lambda n: (self.owner.get(n) is not None, n))
        else:
            listed = [n for n in plugin_names if n.casefold() in self.plugins or n.casefold() == self.own]
            have = _folded(listed)
            listed += [self.plugins[str(n).casefold()].name for n in implicit if str(n).casefold() in self.plugins and str(n).casefold() not in have]
        if esp is not None and self.own not in _folded(listed): listed.append(esp_name)
        self.order = [n.casefold() for n in effective_load_order(listed, {n.casefold(): {"path": self.plugins.get(n.casefold(), esp)} for n in listed}, implicit=implicit)]
        self.position, self.index, self.out_rows = {n: i for i, n in enumerate(self.order)}, facegen_sources(mods_dir, mods, game_data, self.order), (npc_records(esp) if esp is not None else {})
        self.wanted = set(self.out_rows) if (wanted is None and esp is not None) else wanted
        self.records, self.masters, origins = ({self.own: self.out_rows} if esp is not None else {}), {}, ({o for o, _ in self.wanted} if self.wanted is not None else None)
        for name in self.order:
            if (path := self.plugins.get(name)) is None or (esp is not None and name == self.own): continue
            try:
                self.masters[name] = (names := _masters(path))[:-1]
                if (origins is None or (origins & set(names))) and (rows := npc_records(path, self.wanted)): self.records[name] = rows
            except READ_ERRORS: continue
        if esp is not None: self.masters[self.own] = _masters(esp)[:-1]
        self.out_loose_geom, self.out_loose_tint, self.out_bsa_geom, self.out_bsa_tint = output_facegen_split(produced) if produced is not None else (set(), set(), set(), set())
        self.out_rank = next((i for i, m in enumerate(mods_lowest_first) if m.casefold() == (output_mod or "").casefold()), len(mods_lowest_first)) - 0.5
        self.tables, self._dropped = HeadTables(dict(self.plugins, **({self.own: esp} if esp is not None else {})), self.order), None
    def dropped_without_output(self):
        if self._dropped is None:
            gone = {self.own}
            while (add := {n for n, ms in self.masters.items() if n not in gone and any(m in gone for m in ms)}): gone |= add
            self._dropped = gone
        return self._dropped
    def _latest(self, key, accept): return next((n for n in reversed(self.order) if accept(n) and key in self.records.get(n, {})), None)
    def winner(self, key, on=True):
        gone = set() if on else self.dropped_without_output()
        return self._latest(key, lambda n: n not in gone)
    def provider(self, kind, key, on=True):
        best = max(self.index[kind].get(key, ()), key=lambda x: x[0], default=None)
        if on and self.own in self.position:
            for found, prio in (((self.out_loose_geom if kind == "geom" else self.out_loose_tint), (2, self.out_rank)), ((self.out_bsa_geom if kind == "geom" else self.out_bsa_tint), (1, self.position[self.own]))):
                if key in found and (best is None or prio > best[0]): best = (prio, ("output",))
        return best
    def source_row(self, key, source):
        plugin = self.own if source[0] == "output" else self._latest(key, BASE_GAME_PLUGINS.__contains__) if source[0] == "game" else source[2] if source[0] == "bsa" and key in self.records.get(source[2], {}) else self._latest(key, lambda n: self.owner.get(n) == source[1])
        if plugin is None: plugin = key[0] if key in self.records.get(key[0], {}) else None
        return plugin, (self.records.get(plugin, {}).get(key) if plugin else None)
    def assess(self, key, on=True):
        if (win := self.winner(key, on)) is None: return "no_record", None, None, None, None, None, set()
        if (row := self.records[win][key])["templated"]: return "templated", win, row, None, None, None, set()
        if (geom := self.provider("geom", key, on)) is None: return "no_facegeom", win, row, None, None, None, set()
        plugin, src = self.source_row(key, geom[1])
        if self.provider("tint", key, on) is None: return "geom_no_tint", win, row, plugin, src, geom[1], set()
        if src is None: return "source_unknown", win, row, plugin, None, geom[1], set()
        return ("mismatch" if (diff := face_diff(row, src, self.tables)) else "match"), win, row, plugin, src, geom[1], diff
def _modops(): return __import__("modops")
def _version4(text): return (parts := tuple(map(int, text.split(".")))) + (0,) * (4 - len(parts))
def _runtime(ctx, unreadable):
    try: observed = _modops().file_version(ctx.game / "SkyrimSE.exe") if ctx.game else "unknown"
    except OSError as exc: observed, _ = "unknown", _unreadable(unreadable, "<profile evidence>", ctx.game or ctx.profile_dir, exc)
    return observed, _version4(observed) if re.fullmatch(r"\d+(?:\.\d+){2,3}", observed) else None
def _unreadable(errors, mod, path, exc, scope="file"):
    art = {"kind": "filesystem", "mod": mod, "name": Path(path).name, "path": str(path), "status": "UNREADABLE", "effective": True, "scope": scope, "error": _err(exc), "reason": f"{path}: {_err(exc)}"}
    if not any(e["mod"] == mod and e["path"] == str(path) for e in errors): errors.append(art)
    return art
def _text(path, errors, mod="<profile evidence>"):
    try:
        path.stat()
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except FileNotFoundError: return ""
    except OSError as exc:
        _unreadable(errors, mod, path, exc)
        return ""
def _directory_files(folder, mod, scope, inventory, suffixes):
    try:
        if not stat.S_ISDIR(folder.stat().st_mode): return []
        inventory["folders"].add(folder)
        with os.scandir(folder) as scan: paths = sorted(Path(e.path) for e in scan if Path(e.name).suffix.casefold() in suffixes)
    except FileNotFoundError: return []
    except OSError as exc:
        _unreadable(inventory["unreadable"], mod, folder, exc, scope)
        return None
    files = []
    for path in paths:
        try:
            if stat.S_ISREG(path.stat().st_mode): files.append(path)
        except OSError as exc: _unreadable(inventory["unreadable"], mod, path, exc, scope + "_file")
    return files
def _inventory(ctx):
    errors = []
    profile = [(l[1:].strip(), l[0] == "+") for l in _text(ctx.profile_dir / "modlist.txt", errors).splitlines() if l[:1] in ("+", "-") and l[1:].strip()]
    providers = [("<overwrite>", _ow(ctx))] + [(n, _mod(ctx, n)) for n, on in profile if on] + ([("<game Data>", ctx.game / "Data")] if ctx.game else [])
    res = {"skse": defaultdict(list), "plugins": {}, "mod_plugins": defaultdict(list), "unreadable": errors, "folders": set(), "profile": profile, "installed": {}, "priority": {m: i for i, (m, _) in enumerate(providers)}}
    for mod, folder in providers:
        if (files := _directory_files(folder, mod, "provider", res, set(PLUGIN_EXTS))) is None: continue
        for p in files:
            res["mod_plugins"][mod.casefold()].append(p)
            res["plugins"].setdefault(_low(p), {"name": p.name, "path": p, "provider": mod})
        for p in _directory_files(folder / "SKSE" / "Plugins", mod, "skse", res, {".dll", ".bin"}) or []: res["skse"][_low(p)].append((mod, p))
        if not mod.startswith("<"): res["installed"][mod.casefold()] = _installed_versions(folder, errors)
    return res
def _winner_unknown(inventory, mod, name, skse=False):
    rank, scopes, fscopes = inventory["priority"][mod], ({"provider", "skse"} if skse else {"provider"}), ({"skse_file"} if skse else {"provider_file"})
    return any(inventory["priority"].get(e["mod"], -1) < rank and (e["scope"] in scopes or (e["scope"] in fscopes and e["name"].casefold() == name.casefold())) for e in inventory["unreadable"])
def _read_log(ctx, runtime, unreadable):
    path = ctx.ini / "SKSE" / "skse64.log"
    res = {"path": str(path), "mtime": None, "runtime_matches": False, "events": []}
    try: text, res["mtime"] = path.read_text(encoding="utf-8-sig", errors="replace"), path.stat().st_mtime
    except FileNotFoundError: return res
    except OSError as exc: return {**res, **_unreadable(unreadable, "<profile evidence>", path, exc)}
    if (launches := list(re.finditer(r"(?im)^SKSE64 runtime: initialize.*$", text))): text = text[launches[-1].start():]
    first, current = (text.splitlines()[0] if text else ""), None
    packed, dotted = re.search(r"version\s*=\s*[\d.]+\s+([0-9a-fA-F]{8})\b", first), re.search(r"(?im)^\s*(?:runtime|game(?: runtime)?|skyrim(?: runtime)?)(?: version)?\s*[:=]\s*(\d+\.\d+\.\d+(?:\.\d+)?)", text)
    res["runtime_line"] = first if packed else (dotted.group(0) if dotted else "")
    res["runtime_matches"] = bool(runtime and (int(packed.group(1), 16) == ((runtime[0] << 24) | (runtime[1] << 16) | (runtime[2] << 4) | runtime[3]) if packed else dotted and _version4(dotted.group(1)) == runtime))
    for line in text.splitlines():
        if (chk := re.search(r"(?i)\bchecking plugin\s+(.+?\.dll)\b", line)): current = chk.group(1).strip('" ')
        plug = re.search(r"(?i)\bplugin\s+[\"']?(.+?\.dll)\b", line)
        named, loaded = (plug.group(1).strip('" ') if plug else None), ("loaded correctly" in line.casefold())
        rejected = bool(re.search(r"(?i)disabled|incompatible|could(?:n't| not) load|failed to load|not a valid plugin|must be recompiled for new address library|no version data|LE plugin cannot be used with SE|does not appear to be an SKSE plugin|crashed during (?:post)?load", (line.replace(named, "", 1) if named else line)))
        if (loaded or rejected) and (named or current): res["events"].append({"plugin_path": named or current, "status": "LOADED" if loaded else "REJECTED", "line": line.strip()})
        if not chk: current = None
    return res
def _log_path_matches(ctx, logged, dll):
    norm, base = _slash_key(logged).strip('"'), PureWindowsPath(logged).name.casefold()
    if base != _low(dll): return False
    if "/" not in norm: return True
    cands = {_slash_key(dll), f"skse/plugins/{base}", f"data/skse/plugins/{base}"}
    if ctx.game: cands.add(_slash_key(ctx.game / "Data" / "SKSE" / "Plugins" / dll.name))
    return norm in cands
def dll_file_version(path):
    try:
        if path.stat().st_size > 128 * 1024 * 1024 or (data := path.read_bytes())[:2] != b"MZ": return ""
        if data[(pe := _u32(data, 0x3c)):pe + 4] != b"PE\0\0": return ""
        count, opt_size, opt = _u16(data, pe + 6), _u16(data, pe + 20), pe + 24
        d_off = {0x20b: 112, 0x10b: 96}.get(_u16(data, opt), 0)
        if not d_off or opt_size < d_off + 24 or not (rrva := _up("<II", data, opt + d_off + 16)[0]) or not (rsz := _up("<II", data, opt + d_off + 20)[0]): return ""
        from modops_stability import _rva_location
        base = (locate := lambda rva: _rva_location(data, rva, [(v, e, r, rs) for e, v, rs, r in (_up("<IIII", data, opt + opt_size + i * 40 + 8) for i in range(count))], _u32(data, opt + 60)))(rrva)
        def entries(rel):
            if rel + 16 > rsz: raise ValueError("resource directory out of bounds")
            named, ids = _up("<HH", data, base + rel + 12)
            if rel + 16 + (named + ids) * 8 > rsz: raise ValueError("resource entries out of bounds")
            return [_up("<II", data, base + rel + 16 + i * 8) for i in range(named + ids)]
        for root in [t for i, t in entries(0) if i == 16 and t & 0x80000000]:
            for _, nt in entries(root & 0x7fffffff):
                for _, leaf in (entries(nt & 0x7fffffff) if nt & 0x80000000 else ()):
                    if leaf & 0x80000000 or leaf + 16 > rsz: continue
                    rva, sz = _up("<II", data, base + leaf)
                    blk, key = data[locate(rva):locate(rva) + sz], "VS_VERSION_INFO\0".encode("utf-16-le")
                    if len(blk) < 6 + len(key) or blk[6:6 + len(key)] != key: continue
                    length, vsz, kind = _up("<HHH", blk)
                    val = (6 + len(key) + 3) & ~3
                    if kind == 0 and vsz >= 52 and length <= len(blk) and val + 52 <= length and (hdr := _up("<IIII", blk, val))[0] == 0xfeef04bd:
                        return f"{hdr[2] >> 16}.{hdr[2] & 65535}.{hdr[3] >> 16}.{hdr[3] & 65535}"
    except PermissionError: raise
    except READ_ERRORS: pass
    return ""
def _freshness_reference(ctx, mod, dll):
    obs = dll.stat()
    if mod in ("<overwrite>", "<game Data>"): return max(obs.st_mtime, obs.st_ctime, getattr(obs, "st_birthtime", 0))
    try: return max(obs.st_mtime, (_mod(ctx, mod, ".modops-install.json")).stat().st_mtime)
    except FileNotFoundError: return obs.st_mtime
def inspect_dlls(ctx, *, parser=None, inventory=None):
    from modops_stability import parse_skse_version
    inventory = _inventory(ctx) if inventory is None else inventory
    unreadable, (observed, runtime) = inventory["unreadable"], _runtime(ctx, inventory["unreadable"])
    log, records, duplicates = _read_log(ctx, runtime, unreadable), [], []
    for key, providers in inventory["skse"].items():
        if not key.endswith(".dll"): continue
        winner = None if (uncertain := _winner_unknown(inventory, providers[0][0], key, skse=True)) else providers[0][0]
        if len(providers) > 1: duplicates.append({"dll": providers[0][1].name, "providers": [m for m, _ in providers], "winner": winner})
        for index, (mod, dll) in enumerate(providers):
            evidence, file_version, effective = None, "", index == 0 and not uncertain
            try:
                ref, file_version = _freshness_reference(ctx, mod, dll), dll_file_version(dll)
                header = parser(dll) if parser else parse_skse_version(dll, runtime=runtime)
                status, reason = header.get("status", "HEADER_OK" if header.get("compatible") else "UNKNOWN"), header.get("reason", "") or header.get("status", "")
                if header.get("status") == "UNREADABLE": _unreadable(unreadable, mod, dll, PermissionError(reason), "skse_file")
                if status != "UNREADABLE" and effective and log["runtime_matches"] and log["mtime"] > ref and (matching := [e for e in log["events"] if _log_path_matches(ctx, e["plugin_path"], dll)]):
                    decisive, absent = [e for e in matching if not re.search(r"(?i)\bno version data\b", e["line"])], header.get("skse_exports_absent")
                    evidence = decisive[-1] if absent and decisive else matching[-1]
                    status, reason = "NON_PLUGIN" if absent and not decisive else evidence["status"], evidence["line"]
                if status != "UNREADABLE" and uncertain: status, reason = "UNKNOWN", "higher-priority provider unreadable; winning DLL unverified"
            except PermissionError as exc: status, reason, header = "UNREADABLE", _unreadable(unreadable, mod, dll, exc, "skse_file")["reason"], None
            except READ_ERRORS as exc: status, reason, header = "UNKNOWN", str(exc), None
            if header is None: header = {"status": status, "compatible": None, "reason": reason}
            records.append({"kind": "skse_dll", "dll": dll.name, "mod": mod, "path": str(dll), "source": str(dll), "name": header.get("name", dll.stem), "status": status, "effective": effective, "winner": winner, "reason": reason, "header": header, "log_evidence": evidence, "compatible": status in ("LOADED", "HEADER_OK"), "file_version": file_version})
    return {"runtime": observed, "dlls": records, "duplicates": duplicates, "log": log, "unreadable": unreadable, "unreadable_mods": sorted({e["mod"] for e in unreadable if not e["mod"].startswith("<")})}
def _plugin_header(path):
    tes4 = _tes4(path)
    fv = tes4["version"]
    return {"flags": tes4["flags"], "masters": tes4["masters"], "form_version": round(fv, 4) if fv is not None and math.isfinite(fv) else None, "record_form_version": tes4["record_form_version"]}
def _plugin_artifact(path, active, order, visible, runtime, unresolved_providers=False):
    from modops_stability import scan_formids
    key, row = _low(path), {"kind": "plugin", "name": path.name, "path": str(path), "active": _low(path) in active, "effective": True, "status": "UNKNOWN", "missing_masters": [], "late_masters": []}
    try:
        path.stat()
        row.update(info := _plugin_header(path))
        if not row["active"]: return {**row, "status": "INACTIVE", "reason": "plugin not active in plugins.txt"}
        missing = [m for m in info["masters"] if m.casefold() not in active or (m.casefold() not in visible and not unresolved_providers)]
        unverified = [m for m in info["masters"] if m.casefold() in active and m.casefold() not in visible and unresolved_providers]
        late = [m for m in info["masters"] if m not in missing and m not in unverified and order.get(m.casefold(), len(order)) >= order.get(key, -1)]
        row.update(missing_masters=missing, late_masters=late, unverified_masters=unverified)
        problems = ([] if not missing else ["missing active masters: " + ", ".join(missing)]) + ([] if not late else ["masters must load earlier: " + ", ".join(late)]) + ([] if key in order else ["active plugin absent from loadorder.txt"])
        known_ver = (ver := info["form_version"]) is not None and runtime is not None
        if known_ver and (ver <= 0 or ver > (1.71 if runtime >= (1, 6, 1130, 0) else 1.70)): problems.append(f"TES4 HEDR {ver} unsupported by installed runtime")
        row["light"] = light = path.suffix.casefold() == ".esl" or bool(info["flags"] & 0x200)
        if light:
            sc, lower = scan_formids(path), (0 if runtime and runtime >= (1, 6, 1130, 0) and ver is not None and ver >= 1.71 else 0x800)
            row["esl_new_records"], row["esl_min_formid"] = sc["new_records"], lower
            if sc["new_records"] > 0x1000 - lower or any(not lower <= n <= 0xfff for n in sc["new_ids"]): problems.append("ESL new FormIDs exceed runtime/header light-plugin limits")
        row["status"], row["reason"] = ("PLUGIN_BAD" if problems else "PLUGIN_OK" if known_ver else "UNKNOWN"), ("; ".join(problems) if problems else "masters/order and TES4/ESL checked" if known_ver else "TES4 HEDR/runtime unavailable")
        if unverified and not problems: row.update(status="UNKNOWN", reason="master provider unreadable: " + ", ".join(unverified))
    except PermissionError as exc: row.update(status="UNREADABLE", error=_err(exc), reason=str(exc))
    except READ_ERRORS as exc: row.update(status="PLUGIN_BAD", reason="missing active masters: " + ", ".join(row["missing_masters"]) + "; " + str(exc)) if row["missing_masters"] else row.update(reason=str(exc))
    return row
def _installed_versions(folder, unreadable):
    res = []
    if (text := _text(receipt := folder / ".modops-install.json", unreadable, folder.name)):
        with suppress(ValueError):
            if isinstance(rec := json.loads(text), dict) and rec.get("version"): res.append({"source": "install_receipt", "version": str(rec["version"]), "path": str(receipt)})
    if (text := _text(meta := folder / "meta.ini", unreadable, folder.name)):
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        with suppress(ValueError, configparser.Error):
            cp.read_string(text)
            if (val := cp.get("General", "version", fallback="").strip()): res.append({"source": "meta.ini", "version": val, "path": str(meta)})
    return res
def _drift(row):
    def norm(value):
        if not (m := re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(value).strip().casefold())): return str(value).strip().casefold()
        parts = [int(n) for n in m.group(1).split(".")]
        while len(parts) > 1 and parts[-1] == 0: parts.pop()
        return tuple(parts)
    vals = [("catalogue.version", row["catalogue_version"]), *((v["source"], v["version"]) for v in row["installed_versions"] if v["source"] == "install_receipt")]  # DLL VS_FIXEDFILEINFO, meta.ini and file_version labels lag the author version: noise
    present = [(s, str(v)) for s, v in vals if v]
    return [] if len({norm(v) for _, v in present}) <= 1 else [{"source": s, "version": v} for s, v in present]
def _implicit_masters(ctx, inventory):
    names = list(_modops().BASE_MASTERS)
    if not ctx.game: return names
    data_names = {_low(p) for p in inventory["mod_plugins"]["<game data>"]}
    for line in _text(ctx.game / "Skyrim.ccc", inventory["unreadable"]).splitlines():
        if not (name := line.strip()) or name.startswith(("#", ";")): continue
        if name.casefold() in data_names: names.append(name)
        else:
            for e in tuple(inventory["unreadable"]):
                if e["mod"] == "<game Data>" and (e["scope"] == "provider" or (e["scope"] == "provider_file" and e["name"].casefold() == name.casefold())): _unreadable(inventory["unreadable"], "<profile evidence>", Path(e["path"]), PermissionError(e["error"]))
    return list(dict.fromkeys(n.casefold() for n in names))
def _fixed_file_version(value): return _version4(value) if isinstance(value, str) and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", value) else None
def compat(ctx, entries=None, *, fix=False, snapshot_fn=None, write_reports=True, payload=None):
    unreadable = (inventory := _inventory(ctx))["unreadable"]
    if entries is None:
        text = _text(ctx.catalogue, unreadable)
        entries = [e for e in (json.loads(text) if text else {"entries": []})["entries"] if e.get("enabled", True)]
    selected, profile = {e["name"].casefold(): e for e in entries if e.get("enabled", True)}, inventory["profile"]
    enabled, priority = [n for n, on in profile if on], {n.casefold(): i for i, (n, _) in enumerate(profile)}
    enabled_keys = _folded(enabled)
    for name in enabled: selected.setdefault(name.casefold(), {"name": name, "kind": "uncatalogued"})
    dll_report, intentional_overrides, unexpected_duplicates = inspect_dlls(ctx, inventory=inventory), [], []
    for dup in dll_report["duplicates"]:
        wentry = selected.get(winner.casefold()) if isinstance(winner := dup.get("winner"), str) else None
        deps = wentry.get("dependencies", []) if wentry else []
        allowed, losers = ({n.casefold() for n in deps if isinstance(n, str)} if isinstance(deps, list) else set()), [n for n in dup["providers"] if n != winner]
        rows = [a for a in dll_report["dlls"] if a["dll"].casefold() == dup["dll"].casefold()]
        loaded = next((i for i in rows if i["mod"] == winner and i["effective"] and i["status"] == "LOADED"), None)
        wver, lvers = (_fixed_file_version(loaded.get("file_version")) if loaded else None), [_fixed_file_version(i.get("file_version")) for i in rows if i["mod"] in losers]
        if wentry and losers and all(n.casefold() in allowed for n in losers) and wver is not None and len(lvers) == len(losers) and all(v is not None and wver >= v for v in lvers): intentional_overrides.append({**dup, "reason": "declared update overrides base dependency", "winner_file_version": loaded["file_version"]})
        else: unexpected_duplicates.append(dup)
    dll_report["duplicates"], (observed, runtime), by_mod = unexpected_duplicates, _runtime(ctx, unreadable), defaultdict(list)
    for a in dll_report["dlls"]: by_mod[a["mod"].casefold()].append(a)
    visible, implicit = inventory["plugins"], _implicit_masters(ctx, inventory)
    active_names = implicit + [l[1:].strip() for l in _text(ctx.profile_dir / "plugins.txt", unreadable).splitlines() if l.startswith("*") and l[1:].strip()]
    active, order_text = _folded(active_names), _text(ctx.profile_dir / "loadorder.txt", unreadable)
    ordered, imp_keys = ([l.strip() for l in order_text.splitlines() if l.strip() and not l.startswith("#")] if order_text else active_names), _folded(implicit)
    order, unresolved = _ranks(implicit + [n for n in ordered if n.casefold() not in imp_keys]), any(e["scope"] in ("provider", "provider_file") for e in unreadable)
    for key, item in visible.items():
        art = _plugin_artifact(item["path"], active, order, visible, runtime, unresolved)
        if art["status"] == "UNREADABLE": _unreadable(unreadable, item["provider"], item["path"], PermissionError(art["reason"]), "provider_file")
        elif _winner_unknown(inventory, item["provider"], key): art.update(effective=False, status="UNKNOWN", reason="higher-priority provider unreadable; winning plugin unverified")
        by_mod[item["provider"].casefold()].append(art)
    skse_files, addr_name = inventory["skse"], ("versionlib-" + "-".join(str(n) for n in runtime) + ".bin" if runtime else "")
    addr_win = skse_files.get(addr_name, [])
    addr_unc = _winner_unknown(inventory, addr_win[0][0], addr_name, skse=True) if addr_win else any(e["scope"] in ("provider", "skse", "skse_file") for e in unreadable)
    address = {"kind": "address_library", "name": addr_name or "unknown runtime", "status": "UNKNOWN" if addr_unc or not runtime else "PRESENT" if addr_win else "MISSING", "path": str(addr_win[0][1]) if addr_win else None, "winner": addr_win[0][0] if addr_win and not addr_unc else None, "reason": "provider unreadable; runtime database unverified" if addr_unc else "winning runtime database present" if addr_win else "runtime database not found"}
    installed = {}
    for key, entry in selected.items():
        installed[key] = inventory["installed"].get(key, []) if key in enabled_keys else _installed_versions(_mod(ctx, entry["name"]), unreadable)
        for p in inventory["mod_plugins"][key]:
            if (winner := visible.get(_low(p))) and winner["path"] != p: by_mod[key].append({"kind": "plugin", "name": p.name, "path": str(p), "status": "SHADOWED", "active": False, "effective": False, "winner": winner["provider"], "reason": "higher-priority provider wins"})
        if key in enabled_keys:
            for name in entry.get("plugins", []):
                if name.casefold() in active and name.casefold() not in visible: by_mod[key].append({"kind": "plugin", "name": name, "status": "UNKNOWN", "active": True, "effective": True, "reason": "active plugin file unavailable"})
            if any(any(m.casefold() == key for m, _ in provs) for n, provs in skse_files.items() if n.startswith("versionlib-") and n.endswith(".bin")) or "address library" in key or any(a["kind"] == "skse_dll" and a["effective"] and a["header"].get("address_library_independent") for a in by_mod[key]): by_mod[key].append(dict(address))
    for error in unreadable: by_mod[error["mod"].casefold()].append(error)
    shared_errors, mods, live = by_mod["<profile evidence>"], [], lambda a: a.get("effective", True) and a.get("active", True)
    for key, entry in selected.items():
        folder, artifacts = _mod(ctx, entry["name"]), by_mod[key] + shared_errors
        denied, bad = [a for a in artifacts if a["status"] == "UNREADABLE"], [a for a in artifacts if live(a) and a["status"] in ("REJECTED", "HEADER_BAD", "PLUGIN_BAD", "MISSING")]
        uncertain = [a for a in artifacts if a["status"] == "UNKNOWN" or (a.get("effective", True) and a["status"] not in ("LOADED", "PLUGIN_OK", "PRESENT"))]
        verdict, reason = (("UNVERIFIED_UNREADABLE", "; ".join(dict.fromkeys(a["reason"] for a in denied))) if denied else ("DOES_NOT_FIT", "; ".join(f"{a.get('dll', a.get('name', a['kind']))}: {a['reason']}" for a in bad)) if bad else ("FITS_UNVERIFIED", "not enabled/installed in this profile") if (key not in enabled_keys or folder not in inventory["folders"]) else ("FITS_UNVERIFIED", "data/assets only; no runtime-fit evidence") if not artifacts else ("FITS_UNVERIFIED", "; ".join(sorted({a["status"] for a in uncertain})) or "all artifacts shadowed") if (uncertain or not any(a.get("effective", True) for a in artifacts)) else ("FITS", "winning artifacts checked; all SKSE DLLs have current matching-runtime load evidence"))
        row = {"name": entry["name"], "source_kind": entry.get("kind", "unknown"), "catalogue_version": entry.get("version", ""), "catalogue_file_version": entry.get("file_version", ""), "installed_versions": installed[key], "artifacts": artifacts, "priority": priority.get(key), "enabled": key in enabled_keys, "verdict": verdict, "reason": reason}
        mods.append({**row, "version_drift": _drift(row)})
    mods.sort(key=lambda r: (r["priority"] is None, r["priority"] if r["priority"] is not None else 0, r["name"].casefold()))
    counts, eligible = {s: sum(r["verdict"] == s for r in mods) for s in ("FITS", "FITS_UNVERIFIED", "DOES_NOT_FIT", "UNVERIFIED_UNREADABLE")}, [r["name"] for r in mods if r["enabled"] and r["verdict"] == "DOES_NOT_FIT" and any(live(a) and (a["status"] == "REJECTED" or a.get("missing_masters")) for a in r["artifacts"])]
    launch_blockers = [{"mod": r["name"], "plugin": a.get("name", ""), "reason": a.get("reason", "PLUGIN_BAD")} for r in mods if r["enabled"] for a in r["artifacts"] if a["status"] == "PLUGIN_BAD" and live(a)]
    for row in mods:
        if not row["enabled"]: continue
        marked = {str(n).replace("\\", "/").rsplit("/", 1)[-1].casefold() for n in selected[row["name"].casefold()].get("runtime_incompatible_dlls", []) if isinstance(n, str)}
        for a in row["artifacts"]:
            if a.get("kind") == "skse_dll" and a.get("effective") and (a["dll"].casefold() in marked or a["status"] == "LEGACY_QUERY"): launch_blockers.append({"mod": row["name"], "plugin": a["dll"], "reason": "catalogue marks this DLL runtime-incompatible (RUNTIME_INCOMPATIBLE_DLL)" if a["dll"].casefold() in marked else "RUNTIME_INCOMPATIBLE_DLL: " + a["reason"]})
    result = {"schema": "modops.compat.v1", "runtime": observed, "profile": ctx.profile, "mods": mods, "counts": counts, "duplicates": dll_report["duplicates"], "intentional_dll_overrides": intentional_overrides, "launch_blockers": launch_blockers, "dll_status_counts": dict(Counter(a["status"] for a in dll_report["dlls"] if a["effective"])), "log": dll_report["log"], "address_library": address, "unreadable": unreadable, "unreadable_count": len(unreadable), "would_disable": eligible, "disabled": [], "snapshot": None, "external_artifacts": [a for k in ("<overwrite>", "<game data>", "<profile evidence>") for a in by_mod[k]]}
    if payload is not None: result["payload"] = payload
    if fix and eligible: result["snapshot"], result["disabled"] = _shim("modops_compat").disable_mods(ctx, eligible, snapshot_fn=snapshot_fn), eligible
    if write_reports:
        for name in ("modops-compat.json", "modops-compat.md"):
            try: _modops().write_json(ctx.profile_dir / name, result) if name.endswith(".json") else _modops().write_text(ctx.profile_dir / name, _shim("modops_compat")._markdown(result))
            except PermissionError as exc:
                result.setdefault("report_write_errors", []).append(str(exc))
                print(f"[compat] UNREADABLE report destination {name}: {exc}")
    return result
MAX_NIF_SIZE, PARSER_VERSION, TEXTURE_CACHE_SCHEMA, DEFAULT_BUDGET_SECONDS = 32 << 20, 4, "modops.textures-cache.v1", 300
TEXTURE_CACHE_COMPACT_THRESHOLD = 2000
SEVERITY_ORDER, PGPATCHER_RERUN_TOKEN = {"PURPLE": 0, "DEGRADED": 1, "UNREACHABLE": 2, "UNVERIFIED": 3, "ALLOWED": 4}, "2026-11-25-texture-triage"
DEGRADED_SUFFIXES, FACEGEOM_FOLDER_RE = ("_n", "_msn", "_e", "_em", "_m", "_p", "_g", "_s", "_b", "_sk", "_h", "_r", "_parallax", "_env", "_spec", "_glow"), FACEGEOM_RE
CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
def _allowed_texture_references():
    data = read_json(CONFIG_DIR / "texture-qa-allowlist.json")
    if not isinstance(data, dict) or data.get("schema") != "modops.texture-allowlist.v1" or not isinstance(data.get("entries"), list): raise ValueError("invalid texture QA allowlist schema")
    allowed = {}
    for item in data["entries"]:
        if not isinstance(item, dict) or set(item) != {"mod", "mesh", "texture", "reason"} or any(not isinstance(item[k], str) or not item[k].strip() for k in ("mod", "mesh", "texture", "reason")): raise ValueError("invalid texture QA allowlist record")
        key = tuple(_slash_key(item[k]) for k in ("mod", "mesh", "texture"))
        if (not key[1].startswith("meshes/") or not key[1].endswith(".nif") or not key[2].startswith("textures/") or not key[2].endswith(".dds") or any(p in ("", ".", "..") for rel in key[1:] for p in rel.split("/")) or key in allowed): raise ValueError("unsafe or duplicate texture QA allowlist entry")
        allowed[key] = item["reason"]
    return allowed
def _texture_info(value):
    raw = (value.decode("cp1252", "replace") if isinstance(value, bytes) else str(value)).strip().strip("\x00").replace("\\", "/").casefold()
    if not raw.endswith(".dds") or "\x00" in raw or len(raw) > 1024: return None
    parts = raw.split("/")
    tails, textures = [i + 1 for i, p in enumerate(parts[:-1]) if p == "data" and parts[i + 1] == "textures"], [i for i, p in enumerate(parts) if p == "textures"]
    absolute = bool(re.match(r"^[a-z]:/", raw) or any(re.fullmatch(r"[a-z]:", p) for p in parts) or tails or (textures and textures[-1] != 0))
    if tails: path = "/".join(parts[tails[-1]:])
    elif textures: path = "/".join(parts[textures[-1]:])
    elif re.match(r"^[a-z]:/", raw): return None
    else: path = "textures/" + raw.lstrip("/")
    comps = path.split("/")
    if len(path) > 512 or len(comps) < 2 or comps[0] != "textures" or any(p in ("", ".", "..") for p in comps) or any(ord(c) < 32 or c == "\ufffd" for c in path): return None
    return path, absolute
def _load_texture_cache(cache_file):
    payload = read_json_or(cache_file, {})
    if not isinstance(payload, dict) or payload.get("schema") != TEXTURE_CACHE_SCHEMA or payload.get("parser_version") != PARSER_VERSION: return {}
    if payload.get("storage") == "marshal":
        try:
            schema, ver, packed = marshal.loads(zlib.decompress(cache_file.with_suffix(".marshal").read_bytes()))
            if schema != TEXTURE_CACHE_SCHEMA or ver != PARSER_VERSION or not isinstance(packed, dict): return {}
            return {k: [{"path": p, "slot": sl, "method": "NISTRING" if m else "LENGTH_PREFIXED",
                         **({"texture_set": ts} if ts >= 0 else {}), "absolute": bool(ab)}
                        for p, sl, m, ts, ab in rows] for k, rows in packed.items()}
        except (OSError, ValueError, TypeError, EOFError, zlib.error): return {}
    return payload["items"] if isinstance(payload.get("items"), dict) else {}
def _save_texture_cache(cache_file, items):
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    sidecar = cache_file.with_suffix(".marshal")
    if len(items) > TEXTURE_CACHE_COMPACT_THRESHOLD:
        packed = {k: [(r["path"], r.get("slot"), r.get("method") == "NISTRING", r.get("texture_set", -1), bool(r.get("absolute")))
                      for r in rows] for k, rows in items.items()}
        atomic_replace_bytes(sidecar, zlib.compress(marshal.dumps((TEXTURE_CACHE_SCHEMA, PARSER_VERSION, packed)), 1), make_parents=True)
        _modops().write_json(cache_file, {
            "schema": TEXTURE_CACHE_SCHEMA, "parser_version": PARSER_VERSION,
            "storage": "marshal", "sidecar": sidecar.name, "count": len(items), "items": {},
        })
    else:
        with suppress(OSError): sidecar.unlink(missing_ok=True)
        _modops().write_json(cache_file, {"schema": TEXTURE_CACHE_SCHEMA, "parser_version": PARSER_VERSION, "items": items})
def _length_prefixed_dds(raw):
    folded, end = raw.lower(), 0
    while (dot := folded.find(b".dds", end)) >= 0:
        end = dot + 4
        terminated = end < len(raw) and raw[end] == 0
        for length in range(min(1024, end - 4), 3, -1):
            start = end - length
            try: declared = _u32(raw, start - 4)
            except struct.error: continue
            if declared != length and not (terminated and declared == length + 1): continue
            cand = raw[start:end]
            if (b"/" not in cand and b"\\" not in cand) or any(c < 32 or c == 127 for c in cand): continue
            if (info := _texture_info(cand)) is not None:
                yield {"path": info[0], "slot": None, "method": "LENGTH_PREFIXED", "absolute": info[1]}
                break
def texture_slots(raw):
    found = {}
    if b"BSShaderTextureSet" in raw:
        table_no = 0
        for match in re.finditer(rb"[\x01-\x10]\x00\x00\x00", raw):
            count, offset, slots = raw[match.start()], match.end(), []
            for idx in range(count):
                if offset + 4 > len(raw) or (length := _u32(raw, offset)) > 512 or offset + 4 + length > len(raw): break
                val, offset = raw[offset + 4:offset + 4 + length], offset + 4 + length
                if length:
                    if (info := _texture_info(val.rstrip(b"\x00"))) is None: break
                    slots.append({"path": info[0], "slot": idx, "method": "NISTRING", "texture_set": table_no, "absolute": info[1]})
            else:
                for item in slots:
                    if (prev := found.get(item["path"])) is None or (item["slot"] == 0 and prev["slot"] != 0): found[item["path"]] = item
                if slots: table_no += 1
    for item in _length_prefixed_dds(raw):
        if (p := item["path"]) not in found: found[p] = item
        elif item["absolute"]: found[p]["absolute"] = True
    return [found[k] for k in sorted(found)]
def _unreachable(mesh, enabled_plugins):
    rel = _slash_key(mesh)
    if not rel.startswith("meshes/"): return "OUTSIDE_GAME_MESHES"
    if "calientetools/bodyslide/shapedata/" in rel: return "BODYSLIDE_SHAPE_DATA"
    if "_pgpatcher_dups/" in rel: return "PGPATCHER_DUPLICATE"
    if rel.startswith("meshes/shadertests/"): return "SHADER_TEST"
    if rel.startswith(("meshes/dyndolod/", "meshes/lod/")) or "/lod/" in rel: return "LOD_RESOURCE"
    if (m := re.search(r"(?:^|/)creationclub/([^/]+)/", rel)):
        if not any(p.casefold().startswith(m.group(1) if m.group(1).startswith("cc") else "cc" + m.group(1)) for p in enabled_plugins): return "CREATION_CLUB_NOT_ACTIVE"
    return None
NO_MODELS, _DOT_NIF = frozenset((b"CELL", b"WRLD", b"DIAL", b"QUST", b"NPC_", b"NAVI", b"PACK", b"SCEN", b"SPEL", b"PERK", b"FLST", b"KYWD", b"GLOB")), re.compile(rb"(?i)\.nif")
def _model_key(name): return re.sub(r"_[01]\.nif$", ".nif", re.sub(r"[\\/]+", "/", name).lower().split("meshes/", 1)[-1].lstrip("/"))  # both weights of a body part count as one
def named_models(plugins, configs=()):
    found, grass, sown = set(), [], set()
    def collect(data, stop=rb"\x00", into=found.add):
        for m in _DOT_NIF.finditer(data): into(_model_key(re.split(stop, data[max(0, m.start() - 260):m.start()])[-1].decode("cp1252", "replace") + ".nif"))
    try:
        for path in plugins:
            with _plugin(path) as (f, size, head), mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
                pos, names = head["start"], [*map(str.casefold, head["masters"]), Path(path).name.casefold()]
                form = lambda fid: (_origin(names, fid), fid & 0xFFFFFF)
                while pos + 24 <= size:
                    tag, count, label = _up("<4sI4s", data, pos)
                    if tag != b"GRUP" or count < 24: raise PluginError(f"no group at offset {pos}")
                    end, at, plain = pos + count, pos + 24, label not in (b"GRAS", b"LTEX")
                    if plain and label not in NO_MODELS: collect(data[at:end])
                    while label not in NO_MODELS and at + 24 <= end:
                        _, n, flags, fid = _up("<4sIII", data, at)
                        body = zlib.decompress(data[at + 28:at + 24 + n]) if flags & 0x40000 else b"" if plain else data[at + 24:at + 24 + n]
                        if plain: collect(body)
                        elif label == b"GRAS": collect(body, into=lambda key, fid=form(fid): grass.append((fid, key)))
                        else: sown.update(form(_u32(ref)) for _, ref in iter_subrecords(body, wanted={b"GNAM"}))
                        at += 24 + n
                    pos = end
    except (OSError, ValueError, struct.error, zlib.error): return None
    for path in configs:
        with suppress(OSError): collect(Path(path).read_bytes(), rb"[\x00-\x1f\"'=|,:;<>*?]")
    return found | {key for fid, key in grass if fid in sown} if plugins else None
def _facegen_not_loaded(mesh, owner_dir, memo):
    if not (m := FACEGEOM_FOLDER_RE.match(_slash_key(mesh))): return None
    if (mkey := (str(owner_dir), plugin := m.group(1))) not in memo:
        memo[mkey] = None
        with suppress(*READ_ERRORS):
            if (found := _named((e for e in owner_dir.iterdir() if e.is_file()), plugin)) is not None: memo[mkey] = {ident for origin, ident in npc_records(found) if origin == plugin}
    return None if memo[mkey] is None or m.group(2) in memo[mkey] else "FACEGEN_NOT_LOADED"
def _budget(ctx, explicit):
    if (val := explicit if explicit is not None else getattr(ctx, "textures_budget_seconds", None)) is None:
        settings = read_json_or(Path(os.environ.get("MODOPS_LOCAL_SETTINGS", _modops().ROOT / "config" / "local-settings.json")), {})
        val = settings.get("textures_budget_seconds", DEFAULT_BUDGET_SECONDS) if isinstance(settings, dict) else DEFAULT_BUDGET_SECONDS
    if type(val) not in (int, float) or not 0 <= val <= 3600: raise ValueError("textures_budget_seconds must be within 0..3600")
    return float(val)
def _walk_files(folder, *, clock, deadline):  # os.walk(topdown) order over casefold-sorted names; DirEntry link/dir bits are cached by FindNextFile, so no per-file lstat.
    paths, uncertain, stack = [], [], [(folder, "")]
    if is_link(folder): return paths, [{"path": str(folder), "reason": "LINK_UNVERIFIED"}], False
    if not folder.is_dir(): return paths, uncertain, False
    while stack:  # pre-order: a folder's own files, then each sorted subfolder in full
        if clock() >= deadline: return paths, uncertain, True
        cur, prefix = stack.pop()
        try:
            with os.scandir(cur) as it: entries = sorted(it, key=lambda e: _low(e))
        except OSError as exc:
            uncertain.append({"path": str(exc.filename or cur), "reason": "DIRECTORY_UNREADABLE"})
            continue
        dirs, files = [], []
        for e in entries:
            if (lnk := e.is_symlink() or (hasattr(e, "is_junction") and e.is_junction())) and e.is_dir(): uncertain.append({"path": e.path, "reason": "LINK_UNVERIFIED"})
            else: (dirs if not lnk and e.is_dir(follow_symlinks=False) else files).append((e, lnk))
        for e, lnk in files:
            if clock() >= deadline: return paths, uncertain, True
            if lnk: uncertain.append({"path": e.path, "reason": "LINK_UNVERIFIED"})
            else: paths.append((prefix + _low(e), Path(e.path)))
        stack.extend((Path(e.path), f"{prefix}{_low(e)}/") for e, _ in reversed(dirs))
    return paths, uncertain, False
def texture_qa(ctx, entries, *, budget_seconds=None, changed_mods=(), progress_every=5000, clock=None, cache_path=None):
    T, allowed_refs, now, budget = _shim("modops_textures"), _allowed_texture_references(), clock or time.monotonic, _budget(ctx, budget_seconds)
    deadline = (start_time := now()) + budget
    if getattr(ctx, "game", None) is None: raise ValueError("game root unavailable for texture QA")
    live = [e for e in entries if isinstance(e, dict) and e.get("enabled", True)]
    selected, profile = {str(e["name"]).casefold(): e for e in live}, Path(ctx.profile_dir)
    rows = profile_mods(profile)
    if rows:
        order = [selected[n.casefold()]["name"] for n, en in rows if en and n.casefold() in selected]
        seen = {n.casefold() for n, _ in rows}
        order.extend(e["name"] for e in live if e["name"].casefold() not in seen)
    else: order = [e["name"] for e in sorted(selected.values(), key=lambda x: (-int(x.get("priority", 0)), str(x["name"]).casefold()))]
    if len(_folded(order)) != len(order): raise ValueError("duplicate active mesh provider")
    priority, changed, plugins = _ranks(order), _folded(map(str, changed_mods)), profile / "plugins.txt"
    if plugins.is_file():
        try: enabled_plugins = _folded(read_plugin_list(plugins, active_only=True))
        except (OSError, UnicodeError) as exc: raise ValueError("active plugin list unreadable: " + type(exc).__name__) from exc
    else: enabled_plugins = {str(p).casefold() for e in live for p in e.get("plugins", ())}
    if cache_path is None and isinstance(ctx, _modops().Context) and not getattr(ctx, "dry", False): cache_path = profile / "modops-textures-cache.json"
    cache_file = Path(cache_path) if cache_path is not None else profile / "modops-textures-cache.json"
    cached = _load_texture_cache(cache_file)
    updated_cache, used_cache_keys, cache_dirty, face_ids = dict(cached), set(), False, {}
    result = {"schema": "modops.textures.v2", "status": "COMPLETE", "limit_seconds": budget, **dict.fromkeys(("scanned_meshes", "winner_count", "loser_count", "cache_hits", "cache_misses", *(k + "_count" for k in ("missing", "unverified", "allowed", "purple", "degraded", "unreachable"))), 0), "mods_not_reached": [], "rows": [], "archive_unverified": [], "detection_limit": "BSShaderTextureSet NiString slots when validated; otherwise validated uint32-length-prefixed DDS strings; no runtime reachability proof"}
    def timeout_result(extra_probs=None):
        result["status"] = "PARTIAL_TIME_LIMIT"
        if extra_probs is not None: result["archive_unverified"] = extra_probs
        result["mods_not_reached"], result["elapsed_seconds"] = list(order), round(now() - start_time, 3)
        return result
    mod_root = Path(ctx.mo2) / "mods"
    sources = [("GAME_DATA", Path(ctx.game) / "Data")] + [(n, mod_root / n) for n in reversed(order)] + [("OVERWRITE", _ow(ctx))]
    loose, vanilla, winners, source_meshes, archives, uncertain, plugin_files, configs, named = {}, set(), {}, {}, {}, [], {}, {}, []
    imp = _implicit(ctx)
    all_active_plugins = enabled_plugins | {n.casefold() for n in imp}
    for label, folder in sources:
        if now() >= deadline: return timeout_result()
        items, errs, timed_out = _walk_files(folder, clock=now, deadline=deadline)
        uncertain.extend(errs)
        for rel, file in items:
            if rel.endswith((".bsa", ".ba2")): archives[rel] = (label, file)
            if rel.endswith((".esp", ".esm", ".esl")) and "/" not in rel and (label == "GAME_DATA" or rel in all_active_plugins): plugin_files[rel] = file
            if rel.startswith("skse/plugins/") and rel.endswith((".json", ".ini", ".toml", ".yaml")): configs[rel] = file
            if rel.endswith((".dds", ".nif")):
                loose[rel] = label
                if label == "GAME_DATA": vanilla.add(rel)
            if rel.startswith("meshes/") and rel.endswith(".nif") and label != "GAME_DATA":
                source_meshes.setdefault(rel, []).append(label)
                if rel in winners: result["loser_count"] += 1
                winners[rel] = (label, file)
        if timed_out: return timeout_result()
    result["winner_count"] = len(winners)
    def generated_owner(name):
        e = selected.get(name.casefold())
        return e["generated_output"] is True if e is not None and "generated_output" in e else any(p in name.casefold() for p in ("bodyslide output", "outfit studio output", "generated refit", "bodyslide - output", "himbo refit", "refits"))
    active_list = read_plugin_list(plugins, active_only=True) if plugins.is_file() else [p for e in live for p in e.get("plugins", ())]
    eff_order = effective_load_order(list(dict.fromkeys([*imp, *active_list])), {k: {"path": p} for k, p in plugin_files.items()}, implicit=imp)
    p_rank = {p.casefold(): i for i, p in enumerate(eff_order)}
    p_stems = [(Path(p).stem.casefold(), i) for p, i in p_rank.items()]
    archive_resources, ext_archive_resources, vanilla_archives, archive_problems, archive_owner, owner_rank = set(), set(), set(), [], {}, {}
    arank = lambda nm: 1 << 31 if nm == "GAME_DATA" else priority.get(nm.casefold(), 1 << 30)
    for label, archive in sorted(archives.values(), key=lambda i: str(i[1]).casefold()):
        if now() >= deadline: return timeout_result(archive_problems)
        if archive.suffix.casefold() == ".ba2":
            archive_problems.append({"path": str(archive), "reason": "BA2_UNVERIFIED"})
            continue
        stem = archive.stem.casefold()
        matched = [idx for s, idx in p_stems if stem == s or stem.startswith(s + " - ")]
        if label != "GAME_DATA" and not matched: continue
        bsa_score = (max(matched, default=-1), 0 if label == "GAME_DATA" else 1, -arank(label))
        try:
            for member in T.bsa_inventory(archive):
                if now() >= deadline: return timeout_result(archive_problems)
                rel = _slash_key(member["name"]).lstrip("/")
                if rel.endswith((".dds", ".nif")):
                    archive_resources.add(rel)
                    if not generated_owner(label): ext_archive_resources.add(rel)
                    if rel.endswith(".nif") and (rel not in archive_owner or bsa_score > owner_rank[rel]):
                        archive_owner[rel], owner_rank[rel] = label, bsa_score
                    if label == "GAME_DATA": vanilla_archives.add(rel)
        except (OSError, ValueError) as exc: archive_problems.append({"path": str(archive), "reason": _err(exc)})
    archive_problems.extend(uncertain)
    result["archive_unverified"] = archive_problems
    folder_of = lambda rel: rel.rsplit("/", 1)[0]
    ext_tex_folders = {folder_of(r) for r, nm in loose.items() if r.endswith(".dds") and not generated_owner(nm)} | {folder_of(r) for r in ext_archive_resources if r.endswith(".dds")}
    ordered = sorted(winners.items(), key=lambda it: (0 if it[1][0].casefold() in changed else 1, -1 if it[1][0] == "OVERWRITE" else priority.get(it[1][0].casefold(), 1 << 30), it[0]))
    def _scan_nif(item):
        mesh, (owner, file) = item
        try:
            st = file.stat()
            if st.st_size > MAX_NIF_SIZE: return mesh, owner, None, None, ValueError("NIF_EXCEEDS_32_MIB")
            ckey = json.dumps([PARSER_VERSION, mesh, owner.casefold(), st.st_size, st.st_mtime_ns], separators=(",", ":"))
            val = cached.get(ckey)
            if isinstance(val, list) and all(isinstance(r, dict) and isinstance(r.get("path"), str) and r.get("method") in ("NISTRING", "LENGTH_PREFIXED") for r in val): return mesh, owner, ckey, (val, True), None
            return mesh, owner, ckey, (T.texture_slots(file.read_bytes()), False), None
        except (OSError, ValueError) as exc: return mesh, owner, None, None, exc
    def _iter_scanned():  # worker threads start on first submit, so the one-by-one path never creates any
        threaded = clock is None and len(ordered) > 64
        step = 512 if threaded else 1
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, (os.cpu_count() or 4) * 2)) as pool:
            for start in range(0, len(ordered), step):
                if now() >= deadline:
                    yield ("_TIMEOUT_", start)
                    return
                yield from (pool.map if threaded else map)(_scan_nif, ordered[start:start + step])
    entry_names = {e["name"] for e in entries if isinstance(e, dict)}
    for entry in _iter_scanned():
        if entry[0] == "_TIMEOUT_":
            result["status"] = "PARTIAL_TIME_LIMIT"
            result["mods_not_reached"] = sorted({nm for _, (nm, _) in ordered[entry[1]:] if nm != "OVERWRITE"})
            break
        mesh, owner, ckey, payload_item, exc = entry
        result["scanned_meshes"] += 1
        if progress_every and result["scanned_meshes"] % progress_every == 0:
            with suppress(OSError): print(f"[textures] scanned {result['scanned_meshes']} winning meshes", flush=True)
        is_van, ochain = mesh in vanilla or mesh in vanilla_archives, source_meshes.get(mesh, ())
        upstream_loose = len(ochain) > 1
        upstream = (ochain[-2] if upstream_loose else archive_owner.get(mesh)) if "pgpatcher" in owner.casefold() else None
        def add_row(status, sev, textures, count_key, **extra):
            result["rows"].append({"status": status, "severity": sev, "mesh": mesh, "mod": owner, "source_mod": upstream, "textures": textures, "vanilla_mesh": mesh if is_van else None, **extra})
            result[count_key] += 1
        if exc is not None:
            add_row("UNVERIFIED", "UNVERIFIED", [], "unverified_count", reason=_err(exc))
            continue
        details, is_hit = payload_item
        used_cache_keys.add(ckey)
        result["cache_hits" if is_hit else "cache_misses"] += 1
        if not is_hit: updated_cache[ckey], cache_dirty = details, True
        missing = []
        for item in [i for i in details if i["path"] not in loose and i["path"] not in archive_resources]:
            has_src = lambda w, t: _attempt(lambda: (m := mod_root / w / mesh).stat().st_size <= MAX_NIF_SIZE and any(x["path"] == t for x in T.texture_slots(m.read_bytes())), False, (OSError, ValueError))
            reason = next((allowed_refs[key] for who in (owner, upstream) if who and (key := (who.casefold(), mesh.casefold(), item["path"].casefold())) in allowed_refs and (who == owner or not upstream_loose or has_src(who, item["path"]))), None)
            if reason is None: missing.append(item)
            else: add_row("ALLOWED", "ALLOWED", [item["path"]], "allowed_count", reason=reason)
        if not missing: continue
        if archive_problems:
            add_row("UNVERIFIED", "UNVERIFIED", sorted({i["path"] for i in missing}), "unverified_count", reason="ARCHIVE_OR_PATH_UNVERIFIED")
            continue
        unreach = _unreachable(mesh, enabled_plugins) or _facegen_not_loaded(mesh, mod_root / owner, face_ids)
        if not unreach and generated_owner(owner) and not (is_van or mesh in ext_archive_resources or any(s.casefold() != owner.casefold() and not generated_owner(s) for s in ochain)):
            if not any(folder_of(i["path"]) in ext_tex_folders for i in missing): unreach = "GENERATED_REFIT_ORPHAN"
        if not unreach and not is_van and "/facegendata/" not in mesh:  # a library brings models for many mods; what nobody places is never drawn
            if not named: named.append(named_models(plugin_files.values(), configs.values()))
            if named[0] is not None and _model_key(mesh) not in named[0]: unreach = "NO_PLUGIN_NAMES_IT"
        diffuse = any(i["slot"] == 0 if i["slot"] is not None else not i["path"].rsplit("/", 1)[-1][:-4].endswith(DEGRADED_SUFFIXES) for i in missing)
        sev = "UNREACHABLE" if unreach else "PURPLE" if diffuse else "DEGRADED"
        extra = {"texture_details": missing, "method": "NISTRING" if any(i["method"] == "NISTRING" for i in missing) else "LENGTH_PREFIXED"}
        if unreach: extra["unreachable_reason"] = unreach
        if any(i.get("absolute") for i in missing): extra["note"] = "PATH_ABSOLUTE: author path normalized to Data/textures tail"
        if sev == "PURPLE" and is_van and owner in entry_names: extra["suggestion"] = "exclude_files: " + mesh
        src = selected.get(owner.casefold())
        if src and mesh.casefold() in _folded(map(str, src.get("exclude_files", ()))): extra["note"] = (extra.get("note", "") + "; " if extra.get("note") else "") + "catalogue exclusion awaits a verified reinstall"
        add_row("UNREACHABLE" if unreach else "MISSING_TEXTURE", sev, sorted({i["path"] for i in missing}), "missing_count", **extra)
        result[sev.lower() + "_count"] += 1
    result["rows"].sort(key=lambda r: (SEVERITY_ORDER.get(r["severity"], 99), r["mod"].casefold(), r["mesh"]))
    if cache_path is not None:
        items = updated_cache if result["status"] != "COMPLETE" else {k: updated_cache[k] for k in used_cache_keys}
        if cache_dirty or len(items) != len(cached):
            try:
                _save_texture_cache(cache_file, items)
                result["cache_status"] = "UPDATED"
            except (OSError, ValueError, TypeError) as exc: result["cache_status"], result["cache_error"] = "WRITE_UNVERIFIED", _err(exc)
        else: result["cache_status"] = "UNCHANGED"
    else: result["cache_status"] = "READ_ONLY"
    result["elapsed_seconds"] = round(now() - start_time, 3)
    return result
FORMS_IN_GROUP_LABEL, MAX_RECORD = frozenset((1, 6, 7, 8, 9, 10)), 128 << 20  # Reversible ESL FormID compaction core (supported TES4 layouts only).
LAYOUTS = {b"FLST": {b"EDID": "O", b"FULL": "O", b"LNAM": "P"}, b"KYWD": {b"EDID": "O", b"CNAM": "O", b"TNAM": "O"}, b"STAT": {b"EDID": "O", b"OBND": "O", b"MODL": "O", b"MODT": "O", b"MODS": "U", b"WNAM": "P"}, b"MISC": {b"EDID": "O", b"FULL": "O", b"OBND": "O", b"MODL": "O", b"DATA": "O", b"KSIZ": "O", b"KWDA": "A", b"CNAM": "P"}, b"REFR": {b"EDID": "O", b"NAME": "P", b"DATA": "O", b"XSCL": "O", b"XOWN": "P", b"XESP": "E", b"XLCM": "O", b"XMRK": "O"}, b"CELL": {b"EDID": "O", b"FULL": "O", b"DATA": "O", b"XCLW": "O", b"XOWN": "P", b"XCCM": "P", b"LTMP": "P", b"XCLR": "A"}}
class CompactSkip(ValueError):
    def __init__(self, reason, detail=""):
        self.reason, self.detail = reason, detail
        super().__init__(reason + (": " + detail if detail else ""))
def hedr_version(path): return _tes4(path)["version"] or 0
def allocation(info):
    if len(set(ids := info["new_ids"])) != len(ids): raise CompactSkip("DUPLICATE_NEW_FORMID")
    reserved, version = {v for v in ids if 0 <= v <= 0xFFF}, float(info.get("hedr_version") or 0)
    high_free = [i for i in range(0x800, 0x1000) if i not in reserved]
    if sum(o > 0xfff for o in ids) > len(high_free) and version < 1.71 - 1e-5: raise CompactSkip("FORM_VERSION_TOO_OLD_FOR_LOW_ESL_IDS")
    lower = [i for i in range(1, 0x800) if i not in reserved] if version >= 1.71 - 1e-5 else []
    free, own_index, changed = iter(high_free + lower), len(info["masters"]), {}
    for old in ids:
        if old > 0xFFF:
            try: obj = next(free)
            except StopIteration as exc: raise CompactSkip("NO_ESL_SLOTS") from exc
            changed[(own_index << 24) | old] = (own_index << 24) | obj
    if not changed: raise CompactSkip("ALREADY_ELIGIBLE")
    return changed
def _subrecords(body, kind, mapping):
    if (layout := LAYOUTS.get(kind)) is None: raise CompactSkip("UNSUPPORTED_RECORD", kind.decode("ascii", "replace"))
    output, pos, big, count = bytearray(body), 0, None, 0
    def where(): return f"{kind.decode('ascii', 'replace')}/{sub.decode('ascii', 'replace')}"
    while pos < len(body):
        if pos + 6 > len(body): raise CompactSkip("BAD_SUBRECORD", "truncated header")
        sub, size = _up("<4sH", body, pos)
        if sub == b"XXXX":
            if size != 4 or big is not None or pos + 10 > len(body): raise CompactSkip("BAD_SUBRECORD", "invalid XXXX extension")
            big = _u32(body, pos + 6)
            pos += 10
            continue
        if big is not None: size, big = big, None
        if (end := pos + 6 + size) > len(body): raise CompactSkip("BAD_SUBRECORD", "payload outside record")
        if (method := layout.get(sub)) is None: raise CompactSkip("UNSUPPORTED_RECORD", where())
        if method in ("P", "E"):
            if size != (4 if method == "P" else 8): raise CompactSkip("BAD_REFERENCE_LAYOUT", where())
            offsets = (0,)
        elif method == "A":
            if size % 4: raise CompactSkip("BAD_REFERENCE_LAYOUT", "FormID array length")
            offsets = range(0, size, 4)
        elif method == "O": offsets = ()
        else: raise CompactSkip("UNSUPPORTED_REFERENCE_LAYOUT" if method == "U" else "UNSUPPORTED_LAYOUT", where() if method == "U" else str(method))
        for off in offsets:
            if (old := _u32(body, addr := pos + 6 + off)) in mapping: struct.pack_into("<I", output, addr, mapping[old])
        count, pos = count + 1, end
    if big is not None: raise CompactSkip("BAD_SUBRECORD", "dangling XXXX extension")
    return bytes(output), count
def _unpacked(body, flags, reason):
    if not flags & COMPRESSED: return body
    try: return decompress_record(body, MAX_RECORD)
    except (ValueError, zlib.error) as exc: raise CompactSkip(reason, str(exc)) from exc
def transform(data, mapping, *, light):
    if len(data) < 24 or data[:4] != b"TES4": raise CompactSkip("INVALID_TES4")
    try: meta = read_tes4(data, len(data))
    except (ValueError, struct.error) as exc: raise CompactSkip("INVALID_TES4", str(exc)) from exc
    flags = _u32(tes4 := bytearray(data[:(start := meta["start"])]), 8)
    struct.pack_into("<I", tes4, 8, (flags | ESL_FLAG) if light else flags & ~ESL_FLAG)
    counts = {"records": 0, "subrecords": 0, "compressed": 0, "groups": 0}
    def tree(at, end, depth=0):
        if depth > 64: raise CompactSkip("UNSUPPORTED_RECORD", "GRUP depth")
        built = []
        while at < end:
            if at + 24 > end: raise CompactSkip("BAD_RECORD", "truncated header")
            hdr = bytearray(data[at:at + 24])
            kind, length = _up("<4sI", hdr)
            if kind == b"GRUP":
                if length < 24 or at + length > end: raise CompactSkip("BAD_GROUP")
                gt, content = _up("<i", hdr, 12)[0], tree(at + 24, at + length, depth + 1)
                if gt in FORMS_IN_GROUP_LABEL:
                    if (old := _u32(hdr, 8)) in mapping: struct.pack_into("<I", hdr, 8, mapping[old])
                elif gt not in (0, 2, 3, 4, 5): raise CompactSkip("UNSUPPORTED_GROUP", str(gt))
                struct.pack_into("<I", hdr, 4, len(content) + 24)
                built.append(bytes(hdr) + content)
                counts["groups"], at = counts["groups"] + 1, at + length
                continue
            if (last := at + 24 + length) > end: raise CompactSkip("BAD_RECORD", "record size exceeds group")
            flags, formid = _up("<II", hdr, 8)
            if kind == b"CELL" and formid in mapping: raise CompactSkip("UNSUPPORTED_RECORD", "CELL block labels follow the FormID")
            new_body, n = _subrecords(_unpacked(data[at + 24:last], flags, "BAD_COMPRESSED_RECORD"), kind, mapping)
            if flags & COMPRESSED: new_body, counts["compressed"] = _pk("<I", len(new_body)) + zlib.compress(new_body), counts["compressed"] + 1
            if formid in mapping: struct.pack_into("<I", hdr, 12, mapping[formid])
            struct.pack_into("<I", hdr, 4, len(new_body))
            built.append(bytes(hdr) + new_body)
            counts["records"], counts["subrecords"], at = counts["records"] + 1, counts["subrecords"] + n, last
        if at != end: raise CompactSkip("BAD_RECORD", "group not consumed")
        return b"".join(built)
    return bytes(tes4) + tree(start, len(data)), counts
def logical_structure(data):
    if len(data) < 24: raise CompactSkip("BAD_RECORD")
    struct.pack_into("<I", header := bytearray(data[:(meta := read_tes4(data, len(data)))["start"]]), 8, _u32(header, 8) & ~ESL_FLAG)
    out = [bytes(header)]
    def each(at, end):
        while at < end:
            typ, n = _up("<4sI", hdr := data[at:at + 24])
            out.append((b"GRUP", hdr[8:24]) if typ == b"GRUP" else (typ, hdr[8:24], zlib.decompress(data[at + 28:at + 24 + n]) if _u32(hdr, 8) & COMPRESSED else data[at + 24:at + 24 + n]))
            if typ == b"GRUP": each(at + 24, at + n)
            at += n if typ == b"GRUP" else 24 + n
    each(meta["start"], len(data))
    return out
def verify_no_high_own_formids(candidate):
    info = read_tes4(candidate, len(candidate))
    own = len(info["masters"])
    for at, kind, flags, formid, end, _ in iter_records(candidate, len(candidate), info["start"]):
        if formid and formid >> 24 == own and formid & 0xffffff > 0xfff: raise CompactSkip("VERIFY_OWN_FORMID_HIGH", f"record {kind!r} at {at}")
        for tag, payload in iter_subrecords(_unpacked(candidate[at + 24:end], flags, "VERIFY_UNPACK_FAILED")):
            if (layout := LAYOUTS.get(kind, {}).get(tag)) not in ("P", "E", "A"): continue
            if len(payload) < (8 if layout == "E" else 4) or (layout == "P" and len(payload) != 4) or (layout == "A" and len(payload) % 4): raise CompactSkip("VERIFY_REFERENCE_LAYOUT", repr(tag))
            for off in (range(0, len(payload), 4) if layout == "A" else (0,)):
                if (ref := _u32(payload, off)) >> 24 == own and ref & 0xffffff > 0xfff: raise CompactSkip("VERIFY_OWN_FORMID_HIGH", f"{kind.decode('ascii')}/{tag.decode('ascii')}")
    return True
def validate_rewrite(original, rewritten, mapping, stats):
    from modops_stability import eligibility, scan_formids
    with tempfile.TemporaryDirectory(prefix="modops-compact-verify-") as folder:
        (target := Path(folder) / "Proposed.esp").write_bytes(rewritten)
        _ok, reason = eligibility(info := scan_formids(target))
        if reason != "ALREADY_LIGHT" or any(i > 0xFFF for i in info["new_ids"]): raise CompactSkip("VERIFY_ELIGIBILITY", reason)
    verify_no_high_own_formids(rewritten)
    restored, reverse_stats = transform(rewritten, {v: k for k, v in mapping.items()}, light=False)
    if stats != reverse_stats or logical_structure(original) != logical_structure(restored): raise CompactSkip("VERIFY_REVERSE_MISMATCH")
    return True
MAX_SCRIPT_COUNT, MAX_PROPERTIES, MAX_ARRAY, MAX_UNPACKED = 10000, 50000, 100000, 128 << 20  # Fail-closed TES4/VMAD checks of the active winning plugins.
class VmadError(PluginError): pass
class VMADReader(Cursor):
    error, short = VmadError, "truncated VMAD scripts section"
    def name(self):
        raw = self.take(sz := self.number("<H"))
        if not 0 < sz < 200 or not all(32 <= x < 127 for x in raw): raise VmadError("nonprintable or oversized script/property name")
        return raw.decode("ascii")
def parse_vmad(data):
    reader = VMADReader(data)
    u8, u16, u32 = (lambda f=f: reader.number(f) for f in ("<B", "<H", "<I"))
    version, fmt, count = u16(), u16(), u16()
    if not 1 <= version <= 6 or fmt not in (1, 2): raise VmadError(f"invalid VMAD version={version} object_format={fmt}")
    if count > MAX_SCRIPT_COUNT: raise VmadError(f"unreasonable script count {count}")
    def val(kind):
        if (sz := {1: 8, 3: 4, 4: 4, 5: 1}.get(kind)) is not None: reader.take(sz)
        elif kind == 2: reader.take(u16())
        elif kind != 0: raise VmadError(f"unsupported VMAD value type {kind}")
    for _ in range(count):
        reader.name()
        if version >= 4: u8()
        if (props := u16()) > MAX_PROPERTIES: raise VmadError(f"unreasonable property count {props}")
        for _ in range(props):
            reader.name()
            if (kind := u8()) not in (0, 1, 2, 3, 4, 5, 11, 12, 13, 14, 15): raise VmadError(f"invalid VMAD property type {kind}")
            if version >= 4: u8()
            if 11 <= kind <= 15:
                if (cnt := u32()) > MAX_ARRAY: raise VmadError(f"VMAD array too large: {cnt}")
                for _ in range(cnt): val(kind - 10)
            else: val(kind)
    return reader.pos
def _decompress(body): return decompress_record(body, MAX_UNPACKED)
_VMAD_SEEN = {}
def vmad_scan_plugin(path):
    path = Path(path)
    if (seen := _attempt(lambda: (str(path), (st := path.stat()).st_size, st.st_mtime_ns))) in _VMAD_SEEN: return dict(_VMAD_SEEN[seen])
    report = {"plugin": path.name, "path": str(path), "errors": [], "review": [], "watch": [], "records": 0, "form43_records": 0, "tes4_form_version": None, "hedr_version": None, "vmad": 0, "compressed": 0, "masters": [], "vmad_errors": []}
    try:
        with _plugin_buf(path) as (mm, size, header):
            report["masters"], hedr, tes4_form = header["masters"], header["version"], header["record_form_version"]
            report["tes4_form_version"], report["hedr_version"] = tes4_form, hedr
            sse_header = hedr is not None and hedr >= 1.7
            if hedr is not None and hedr < 1.7: report["review"].append("FORM_VERSION_43_OLDRIM")
            elif tes4_form < 44: report["watch" if sse_header else "review"].append("TES4_FORM_BELOW_44_WITH_SSE_HEDR" if sse_header else "FORM_VERSION_43_OLDRIM")
            for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                report["records"] += 1
                report["form43_records"] += _u16(_raw_slice(mm, pos + 20, pos + 22)) < 44
                report["compressed"] += bool(flags & COMPRESSED)
                body = _raw_slice(mm, pos + 24, end)
                try:
                    if flags & COMPRESSED: body = decompress_record(body, MAX_UNPACKED)
                    if kind in (b"NAVM", b"NAVI"): continue
                    for _tag, payload in iter_subrecords(body, wanted={b"VMAD"}):
                        report["vmad"] += 1
                        parse_vmad(payload)
                except (PluginError, struct.error, ValueError, zlib.error) as exc:
                    report["errors"].append(detail := f"{kind.decode('ascii', 'replace')} 0x{formid:08X} at {pos}: {_err(exc)}")
                    if isinstance(exc, VmadError): report["vmad_errors"].append(detail)
                    if len(report["errors"]) >= 20: break
    except READ_ERRORS as exc: report["errors"].append(f"SCAN_UNREADABLE: {_err(exc)}")
    report["status"] = "MALFORMED" if report["errors"] else "REVIEW" if report["review"] else "WATCH" if report["watch"] else "PASS"
    if seen and not report["errors"] and time.time_ns() - seen[2] > 2_000_000_000: _VMAD_SEEN[seen] = report
    return dict(report)
def _proven_vmad(result): return result.get("status") == "MALFORMED" and bool(result.get("vmad_errors") or any("VmadError:" in str(m) for m in result.get("errors", ())))
def gate(ctx, *, fix=False, scan_one=vmad_scan_plugin, output=True, sleeper=None):
    sleeper = time.sleep if sleeper is None else sleeper
    active, visible = _shim("modops_plugincheck").profile_winners(ctx)
    if (reported := getattr(ctx, "_plugincheck_logged", None)) is None: reported = ctx._plugincheck_logged = set()
    scanned, unproven = [], lambda r: r.get("status") == "MALFORMED" and not _proven_vmad(r)
    def inspect(name, winner): return {**scan_one(winner["path"]), "plugin": name, "provider": winner["provider"]}
    for name in active:
        if (winner := visible.get(name.casefold())) is None: row = {"plugin": name, "status": "MISSING", "provider": None, "errors": ["active plugin has no winning file"], "review": [], "masters": [], "vmad_errors": []}
        elif unproven(row := inspect(name, winner)) and fix:
            print(f"[plugincheck] {name}: non-VMAD/unreadable; retrying read once in 2 s")
            sleeper(2)
            if unproven(row := inspect(name, winner)):
                row["status"] = "REVIEW"
                row.setdefault("review", []).append("SCAN_UNREADABLE_OR_NON_VMAD_STRUCTURE_NOT_DEACTIVATED")
        scanned.append(row)
        if row.get("status") != "PASS" and (finding := (name.casefold(), row.get("status"), tuple(str(r) for f in ("errors", "review", "watch") for r in (row.get(f) or ())))) not in reported:
            print(f"[plugincheck] {name}: {row['status']} " + "; ".join(row.get("errors") or row.get("review") or row.get("watch") or []))
            reported.add(finding)
    to_disable = [r for r in scanned if r.get("status") == "MISSING" or _proven_vmad(r)]
    blocked = [{"plugin": r["plugin"], "required_by": deps} for r in to_disable if (deps := [o["plugin"] for o in scanned if o["plugin"].casefold() != r["plugin"].casefold() and any(m.casefold() == r["plugin"].casefold() for m in o.get("masters", ()))])]
    with_status = lambda status, rows: [r["plugin"] for r in rows if r.get("status") == status]
    report = {"schema": "modops.plugincheck.v1", "active": len(active), "scanned": scanned, "malformed": with_status("MALFORMED", to_disable), "blocked": blocked, "disabled": [], "disabled_plugins": [], "disabled_providers": [], "review": with_status("REVIEW", scanned), "watch": with_status("WATCH", scanned), "form43_records": sum(r.get("form43_records", 0) for r in scanned), "status": "BLOCKED_DEPENDENCY" if blocked and fix else "PASS"}
    def save(): return _modops().write_json(Path(ctx.profile_dir) / "modops-plugincheck.json", report) if output else None
    if blocked and fix:
        save()
        raise _modops().ModopsError("unsafe VMAD plugin is a master of active plugins: " + "; ".join(f"{r['plugin']} -> {', '.join(r['required_by'])}" for r in blocked))
    if fix and to_disable:
        pfile, names = Path(ctx.profile_dir) / "plugins.txt", {r["plugin"].casefold() for r in to_disable}
        lines = pfile.read_text(encoding="utf-8-sig").splitlines(keepends=True)
        for i, line in enumerate(lines):
            if line.startswith("*") and line[1:].strip().casefold() in names:
                lines[i] = line[1:]
                report["disabled"].append(line[1:].strip())
        if report["disabled"]:
            _modops().write_text(pfile, "".join(lines))
            report["disabled_plugins"], dis_keys = list(report["disabled"]), _folded(report["disabled"])
            report["disabled_providers"], report["status"] = [{"plugin": r["plugin"], "provider": r.get("provider")} for r in to_disable if r["plugin"].casefold() in dis_keys], "DEACTIVATED"
    if report["status"] == "PASS": report["status"] = "REVIEW" if report["review"] or to_disable else "WATCH" if report["watch"] else "PASS"
    save()
    return report
DR_SCHEMA, DR_REPORT, DR_CACHE, DR_CACHE_SCHEMA = "modops.deleted-records.v1", "modops-deleted-records.json", "modops-deleted-records-cache.json", "modops.deleted-records-cache.v2"
DELETED_FLAG, NAVMESH, REFERENCES = 0x20, b"NAVM", frozenset((b"REFR", b"ACHR", b"PGRE"))
WATCHED, LIST_LIMIT, LOAD_ORDERS_KEPT, GATE_OK = REFERENCES | {NAVMESH}, 200, 4, ("PASS", "WARN")
OFFICIAL_CLEAN_MASTERS, QAC_ALLOWLIST = BASE_PLUGINS[1:], CONFIG_DIR / "quick-auto-clean.json"
def qac_allowlist(path=QAC_ALLOWLIST):
    names = _folded(OFFICIAL_CLEAN_MASTERS)
    if not (path := Path(path)).is_file(): return names
    data = read_json(path)
    if not isinstance(entries := data.get("plugins") if isinstance(data, dict) else None, list): raise ValueError(f"{path.name}: plugins must be a list")
    for entry in entries:
        plugin = entry.get("plugin") if isinstance(entry, dict) else None
        if not isinstance(plugin, str) or not plugin.casefold().endswith(PLUGIN_EXTS) or not str(entry.get("reason") or "").strip(): raise ValueError(f"{path.name}: every entry needs a plugin file name and a reason")
        names.add(plugin.casefold())
    return names
def dirty_plugins(ctx):
    from modops_bashtags import file_crc32, load_masterlist
    from modops_stability import LOOT_MASTERLIST_PIN
    masterlist, allowed, out = load_masterlist(Path(ctx.tools) / "loot-data/games/Skyrim Special Edition/masterlist.yaml", LOOT_MASTERLIST_PIN["sha256"]), qac_allowlist(), {"clean": [], "left": []}
    for name, path, provider in load_order(ctx)[0]:
        sums = {int(str(d.get("crc", -1)), 0) for e in masterlist.entries_for(name) for d in e.raw.get("dirty") or ()}
        if sums and file_crc32(path) in sums: out["clean" if provider and name.casefold() in allowed else "left"].append(name)
    return out
def _dr_key(origin, object_id): return f"{origin.casefold()}:{object_id:06X}"
def dr_scan_plugin(path):
    deleted, overrides, unresolved = [], [], 0
    with _plugin_buf(path) as (view, size, tes4):
        masters = tes4["masters"]
        for _pos, tag, flags, form_id, _end, _dial in iter_records(view, size, tes4["start"]):
            if tag not in WATCHED: continue
            index, object_id = form_id >> 24, form_id & 0xFFFFFF
            if index < len(masters): overrides.append(_dr_key(origin := masters[index], object_id))
            elif index == len(masters): origin = Path(path).name
            else:
                unresolved += 1
                continue
            if flags & DELETED_FLAG: deleted.append([tag.decode("ascii"), origin, f"{object_id:06X}", f"{form_id:08X}", bool(flags & 0x400)])
    return {"masters": masters, "deleted": deleted, "overrides": overrides, "unresolved": unresolved}
def evaluate(scans, official=()):
    wanted, last = {_dr_key(row[1], int(row[2], 16)) for _n, _p, scan in scans for row in scan["deleted"]}, {}
    for index, (_n, _p, scan) in enumerate(scans):
        last.update((key, index) for key in scan["overrides"] if key in wanted)
        for row in scan["deleted"]: last[_dr_key(row[1], int(row[2], 16))] = index
    navmesh, official = {"winning_deleted": [], "overridden_deleted": [], "official_winning_deleted": []}, _folded(official)
    udr, unresolved = {"winning": 0, "overridden": 0, "by_plugin": {}, "winning_sample": [], "winning_persistent": []}, {}
    for index, (name, provider, scan) in enumerate(scans):
        if scan.get("unresolved"): unresolved[name] = scan["unresolved"]
        for kind, origin, object_id, form_id, persistent in scan["deleted"]:
            winner = last[_dr_key(origin, int(object_id, 16))]
            row = {"plugin": name, "provider": provider, "type": kind, "form_id": form_id, "origin": origin, "object_id": object_id, **({"overridden_by": scans[winner][0]} if winner != index else {})}
            if kind == "NAVM": navmesh["overridden_deleted" if winner != index else "official_winning_deleted" if name.casefold() in official else "winning_deleted"].append(row)
            elif winner != index: udr["overridden"] += 1
            else:
                udr["winning"], udr["by_plugin"][name] = udr["winning"] + 1, udr["by_plugin"].get(name, 0) + 1
                if len(udr["winning_sample"]) < LIST_LIMIT: udr["winning_sample"].append(row)
                if persistent and name.casefold() not in official: udr["winning_persistent"].append(row)  # quests, aliases and enable parents still point at it
    return {"navmesh": navmesh, "udr": udr, "unresolved_form_ids": unresolved}
def _implicit(ctx): return _attempt(lambda: list(_modops().implicit_game_plugins(ctx)), list(BASE_PLUGINS), (AttributeError, ImportError, OSError, TypeError))
def load_order(ctx):
    profile = Path(ctx.profile_dir)
    if (names := active_plugins(profile)) is None: raise FileNotFoundError(f"plugins.txt missing in {profile}")
    where, implicit = _index_locations(Path(ctx.mo2), profile, (game / "Data") if (game := Path(ctx.game) if getattr(ctx, "game", None) else None) else None), _implicit(ctx)
    order = effective_load_order(list(dict.fromkeys([*implicit, *names])), {k: {"path": p, "provider": v} for k, (p, v) in where.items()}, implicit=implicit)
    return [(path.name, path, provider) for path, provider in (where[n.casefold()] for n in order if n.casefold() in where)], [n for n in names if n.casefold() not in where]
KEEP_SNAPSHOTS, KEEP_SAVE_BACKUPS, KEEP_QA_RUNS, KEEP_RUNNER, TEMP_MAX_AGE = 3, 5, 3, 20, 86400
RUN_NAME, RUNNER_FILE = re.compile(r"\d{8}-\d{6}"), re.compile(r"(run-[0-9A-Za-z-]+)\.(log|exit)\Z")
TEMP_PREFIXES = ("fresh-bootstrap-", "modops-", "agy-canary-", "dbw-", "minimal-smoke-", "par-suite-")
def _measure(path):
    try:
        if path.is_file() or is_link(path): return 1, path.lstat().st_size
        files = size = 0
        for _, e in scan_tree(path, lower=False):
            with suppress(OSError):
                size += e.stat(follow_symlinks=False).st_size
                files += 1
        return files, size
    except OSError: return 0, 0
class _Run:
    def __init__(self, dry): self.dry, self.removed, self.failed, self.kept, self.files, self.bytes = dry, [], [], {}, 0, 0
    def remove(self, path, root, rule):
        path = Path(path)
        row = {"path": str(path), "rule": rule}
        def fail(error):
            self.failed.append({**row, "error": error})
            return False
        if is_link(path) or not _attempt(lambda: _real(path.parent).is_relative_to(_real(root)), False, (OSError, ValueError)) or _real(path) == _real(root):
            return fail("OUTSIDE_OWNED_ROOT")
        files, size = _measure(path)
        if not self.dry:
            try:
                if is_link(path) or path.is_file(): path.unlink()
                else: shutil.rmtree(path, onerror=lambda fn, t, _e: (os.chmod(t, 0o700), fn(t)))
                if path.exists(): raise OSError("still present")
            except OSError as exc: return fail(type(exc).__name__)
        self.removed.append({**row, "files": files, "bytes": size})
        self.files, self.bytes = self.files + files, self.bytes + size
        return True
def qa_run_victims(root, keep=KEEP_QA_RUNS):
    try: runs = sorted((p for p in _real_dirs(root) if RUN_NAME.fullmatch(p.name)), key=lambda p: p.name, reverse=True)
    except OSError: return [], []
    is_pass = lambda d: isinstance(j := read_json_or(d / "modops-world.json", None), dict) and j.get("status") == "PASS"
    protected = set(runs[:keep]) | set(next(([r] for r in runs if is_pass(r)), ()))
    return [p for p in runs if p not in protected], sorted(protected, key=lambda p: p.name)
def _run_backup_names(ctx):
    names = {Path(e).name.casefold() for e in getattr(ctx, "_extra_snapshots", ()) or ()} | {str(k).casefold() for k in getattr(ctx, "_backup_completions", {}) or {}}
    if (b := getattr(ctx, "_go_launch_budget", None)) is not None and getattr(b, "backup", None): names.add(Path(b.backup).name.casefold())
    return names
def _mtime(path): return _attempt(lambda: path.stat().st_mtime, 0)
def _backup_key(path): return path.name.rsplit("-", 1)[0], max(_mtime(path), _mtime(path / "manifest.json")), path.name
def _whole_snapshot(path): return any(r.get("root") == "profile" for r in m.get("records") or ()) if isinstance(m := read_json_or(path / "manifest.json"), dict) else False
LAST_GOOD = "last-good.json"
def snapshots_since_good(ctx):
    at, made = (read_json_or(Path(ctx.mo2) / "modops" / LAST_GOOD) or {}).get("at") or math.inf, lambda p: _mtime(p / "manifest.json")
    return sorted((p for p in ctx.backup.glob("snapshot-*") if made(p) >= at and _whole_snapshot(p)), key=made)
def _active_recovery_snapshots(ctx):
    names, roots = set(), [Path(p) for p in (getattr(ctx, "profile_dir", None), getattr(ctx, "mo2", None) and Path(ctx.mo2) / "modops") if p]
    if getattr(ctx, "mo2", None):
        roots += [Path(ctx.mo2) / "modops" / "renewal", *_attempt(lambda: list(_real_dirs(Path(ctx.mo2) / "profiles")), [])]
    keys = ("snapshot", "snapshot_dir", "backup", "backup_dir", "restore_from", "recovery_snapshot")
    def collect(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in keys and isinstance(v, str) and v.strip(): names.add(Path(v).name.casefold())
                elif isinstance(v, (dict, list)): collect(v)
        elif isinstance(node, list):
            for item in node: collect(item)
    for root in dict.fromkeys(r for r in roots if r.is_dir()):
        for pat in ("renewal-*.journal.json", "*recovery*.json", "*restore-journal*.json", "modops-add.json"):
            for fp in _attempt(lambda r=root, pt=pat: list(r.glob(pt)), []):
                if isinstance(doc := read_json_or(fp), dict): collect(doc.get("pending") or () if fp.name == "modops-add.json" else doc)
    return names
def replace_snapshot_victims(ctx, now=None):
    stamp, out = time.time() if now is None else now, []
    profiles = _attempt(lambda: list(_real_dirs(ctx.mo2 / "profiles")), []) if getattr(ctx, "mo2", None) else []
    if getattr(ctx, "profile_dir", None) and Path(ctx.profile_dir).is_dir() and Path(ctx.profile_dir) not in profiles: profiles.append(Path(ctx.profile_dir))
    for profile in profiles:
        root = profile / "modops-replace-snapshots"
        if not root.is_dir() or is_link(root): continue
        state_file, active = profile / "modops-add.json", set()
        if isinstance(doc := read_json_or(state_file), dict):
            for job in doc.get("pending") or ():
                if isinstance(job, dict) and (sd := job.get("snapshot_dir")):
                    active.add(Path(sd).name.casefold())
                    with suppress(OSError): active.add(_real(Path(sd)))
        settled = state_file.is_file()
        for d in _real_dirs(root):
            if _low(d) in active or _attempt(lambda p=d: _real(p) in active, True): continue
            if settled or stamp - _mtime(d) > TEMP_MAX_AGE: out.append((d, root))
    return out
def backup_victims(ctx):
    victims, kept = [], {}
    if not ctx.backup.is_dir(): return victims, kept
    protected = _run_backup_names(ctx) | _active_recovery_snapshots(ctx)
    go_started = getattr(ctx, "_go_started", math.inf)
    for kind in ("snapshot", "saves"):
        folders = sorted((p for p in _real_dirs(ctx.backup) if p.name.startswith(kind + "-")), key=_backup_key, reverse=True)
        pinned = {f for f in folders if _low(f) in protected or _mtime(f) >= go_started}
        is_ess = lambda p: any(str(f).casefold().endswith(".ess") for f in m.get("files") or ()) if isinstance(m := read_json_or(p / "manifest.json"), dict) else False
        whole = is_ess if kind == "saves" else _whole_snapshot
        base = set(next(([f] for f in folders if whole(f)), folders[:1]))
        if kind == "snapshot":
            since = snapshots_since_good(ctx) if getattr(ctx, "mo2", None) else []
            keep_n = set([since[0]] + sorted((set(since[1:]) | base) - {since[0]}, key=_backup_key, reverse=True)[: max(0, KEEP_SNAPSHOTS - 1)]) if since else base
        else:
            parse_d = lambda p: _attempt(lambda: dt.datetime.strptime(p.name.split("-")[1][:8], "%Y%m%d").date(), None, (ValueError, IndexError))
            weeks = {d.isocalendar()[:2]: f for f in reversed(folders) if (d := parse_d(f)) and (dt.date.today() - d).days < 31 and whole(f)}
            keep_n = set(sorted(base | set(weeks.values()), key=_backup_key, reverse=True)[:KEEP_SAVE_BACKUPS])
        hold = pinned | keep_n
        kept[kind] = len(hold)
        victims += [f for f in folders if f not in hold]
    return victims, kept
def runner_victims(runner, keep=KEEP_RUNNER):
    groups = {}
    try:
        for path in runner.iterdir():
            if (m := RUNNER_FILE.fullmatch(path.name)) and path.is_file() and not is_link(path): groups.setdefault(m.group(1), []).append(path)
    except OSError: return [], 0
    ordered = sorted(groups, key=lambda s: (max(_mtime(p) for p in groups[s]), s), reverse=True)
    return [p for s in ordered[keep:] for p in groups[s]], min(len(ordered), keep)
def temp_victims(temp, now, max_age=TEMP_MAX_AGE): return _attempt(lambda: [p for p in temp.iterdir() if p.name.startswith(TEMP_PREFIXES) and p.is_dir() and not is_link(p) and now - _mtime(p) > max_age], [])
SP_FULLNAME = re.compile(r":?fullName\s*=\s*~([^~]*)~", re.I)
def sp_english(name): return name.isascii() and any(c.isalpha() for c in name)
def _mod_roots(mods_dir, enabled_mods, overwrite_dir=None):
    return [Path(mods_dir) / m for m in enabled_mods] + ([Path(overwrite_dir)] if overwrite_dir and Path(overwrite_dir).is_dir() else [])
def _ce_won(mods_dir, enabled_mods, pattern, overwrite_dir=None):
    won = {}
    for root in _mod_roots(mods_dir, enabled_mods, overwrite_dir):
        won.update({p.relative_to(root).as_posix().casefold(): p for p in root.glob(pattern) if p.is_file()})
    return won
def _ce_text(path): return _attempt(lambda: path.read_text(encoding="utf-8", errors="replace"), "")
def _oar_presets(node):
    if isinstance(node, dict):
        if str(node.get("condition", "")).upper() == "PRESET": yield p.get("name") if isinstance(p := node.get("Preset"), dict) else p
        node = list(node.values())
    for child in node if isinstance(node, list) else (): yield from _oar_presets(child)
def _ini_true(text, keys):
    cp = configparser.ConfigParser(strict=False, interpolation=None, inline_comment_prefixes=(";", "#"))
    try: cp.read_string(text)
    except configparser.Error: return False
    return any(cp.get(s, k, fallback="").strip().lower() in ("true", "1") for s, k in keys if cp.has_section(s))
def _mcmu_overwrite_off(text):  # CSimpleIniA GetBoolValue("General", "bOverwriteInvalidScripts", true) == false
    sec = val = ""
    for ln in text.lstrip("\ufeff").splitlines():
        if not (s := ln.strip()) or s[0] in "#;": continue
        if s[0] == "[" and "]" in s: sec = s[1:s.index("]")].strip().casefold()
        elif "=" in s and sec == "general" and (kv := s.split("=", 1))[0].strip().casefold() == "boverwriteinvalidscripts": val = kv[1].strip()
    return bool(val) and val[0] in "0fFnN"
CE_INTRO, CE_ROOTS = re.compile(r"(?i)(?:msg)?(?:intro|welcome)(?:msg|message)?"), ("oninit", "onplayerloadgame", "onupdate", "onupdategametime")
def _ce_scan_root(root):
    if not root.is_dir(): return (), (), (), (), (), ()
    top_pl, skse_f, prisma_f, ctrl_f, pex_f, oar_f = [], [], [], [], [], []
    with suppress(OSError), os.scandir(root) as it:
        for e in it:
            lo = e.name.casefold()
            if e.is_file(follow_symlinks=False):
                if lo.endswith(PLUGIN_EXTS): top_pl.append((lo, Path(e.path)))
            elif e.is_dir(follow_symlinks=False):
                p = Path(e.path)
                if lo == "skse": skse_f += [(f"skse/plugins/{r}", Path(se.path)) for r, se in scan_tree(p / "Plugins")]
                elif lo == "prismaui": prisma_f += [(f"prismaui/libs/{r}", Path(se.path)) for r, se in scan_tree(p / "libs", recurse=False)]
                elif lo == "interface" and (cm := p / "Controls" / "PC" / "controlmap.txt").is_file(): ctrl_f.append(("interface/controls/pc/controlmap.txt", cm))
                elif lo == "scripts": pex_f += [(f"scripts/{r}", Path(se.path)) for r, se in scan_tree(e.path, recurse=False) if r.endswith(".pex")]
                elif lo == "meshes":
                    with suppress(OSError), os.scandir(p / "actors") as ait:
                        for ae in ait:
                            if ae.is_dir(follow_symlinks=False):
                                ap = f"meshes/actors/{ae.name.casefold()}/animations/openanimationreplacer/"
                                oar_f += [(ap + r, Path(se.path)) for r, se in scan_tree(Path(ae.path) / "animations" / "OpenAnimationReplacer") if r.endswith(".json")]
    return top_pl, skse_f, prisma_f, ctrl_f, pex_f, oar_f
def _ce_startup_modal(plug, script, allow=()):
    def _scan():
        intro, vm = False, b""
        with _plugin_buf(plug) as (src, size, tes4):
            for pos, kind, flags, _, end, _ in iter_records(src, size, tes4["start"], top={b"MESG", b"QUST"}):
                sub = dict(iter_subrecords(_record_body(src, pos, end, flags) or b"", wanted={b"EDID", b"DNAM", b"VMAD"}))
                if not (sub.get(b"DNAM") or b"\0")[0] & 1: continue
                if kind == b"MESG": intro = intro or bool(CE_INTRO.search(sub.get(b"EDID", b"").decode("ascii", "replace")))
                else: vm += sub.get(b"VMAD", b"")
        return intro, vm
    intro, vm = _memo(_MODAL_MEMO, plug, _scan)
    hits = []
    for name in sorted({n.decode() for n in re.findall(rb"[A-Za-z_]\w{2,}", vm)} if intro else ()):
        if (plug.name.casefold(), name.casefold()) in allow or (data := script(name)) is None: continue
        fns = defaultdict(list)
        for fn, calls, _, _ in __import__("modops_translate")._pex_parse(data)[0]: fns[fn.casefold()] += [a for op, a in calls if op == 23 and len(a) > 1]
        front, seen = set(CE_ROOTS) & set(fns), set()
        for _ in range(3):
            if any(a[0].casefold() == "show" and (m := re.fullmatch(r"::(\w+)_var", a[1])) and CE_INTRO.search(m[1]) for f in front for a in fns[f]): hits.append(f"{plug.name}: {name} shows a modal intro MESG at startup")
            seen, front = seen | front, {a[0].casefold() for f in front for a in fns[f] if a[1].casefold() == "self"} - seen - front
    return hits[:1]
def audit_live_counterexamples(mods_dir, enabled_mods, *, overwrite_dir=None):
    roots = _mod_roots(mods_dir, enabled_mods, overwrite_dir)
    pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won = {}, {}, {}, {}, {}, {}
    for row in pmap(_ce_scan_root, roots):
        for dst, src in zip((pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won), row): dst.update(src)
    skse, out = {k.rsplit("/", 1)[1]: p for k, p in skse_all.items() if k.count("/") == 2}, []
    has, add = lambda n: n.casefold() in skse, lambda ce, msg: out.append({"id": ce, "problem": msg})
    if has("SmoothCam.dll") and not has("SmoothCam_FollowBones_Default.txt"): add("CE-L1", "SmoothCam.dll without SmoothCam_FollowBones_Default.txt")
    if has("PrismaUI.dll") and not (prisma_won or any(k.startswith("skse/plugins/prismaui/libs/") and k.count("/") == 4 for k in skse_all)): add("CE-L1", "PrismaUI.dll without PrismaUI/libs")
    if has("EVLaS.dll") and has("CommunityShaders.dll"): add("CE-L2", "EVLaS.dll active with CommunityShaders.dll")
    for rel, p in ((k, v) for k, v in skse_all.items() if k.startswith("skse/plugins/skypatcher/") and k.endswith(".ini")):
        if n := sum(sp_english(m) for ln in _ce_text(p).split("\n") if not ln.lstrip().startswith((";", "#")) for m in SP_FULLNAME.findall(ln)): add("CE-L3", f"{rel}: {n} English fullName= token(s)")
    parents = {k.rsplit("/", 1)[0]: read_json_or(p, {}) for k, p in oar_won.items() if k.endswith("/config.json") and k.count("/") == 6}
    for rel, p in ((k, v) for k, v in oar_won.items() if k.endswith("/config.json") and k.count("/") == 7):
        par = parents.get(rel.rsplit("/", 2)[0], {})
        known = {c.get("name") for c in (par.get("conditionPresets") or ()) if isinstance(c, dict)} if isinstance(par, dict) else set()
        if miss := sorted({str(n) for n in _oar_presets(read_json_or(p, {})) if n not in known}): add("CE-L4", f"{rel}: PRESET {miss} missing from parent config.json")
    if ctrl_won:
        text = _ce_text(next(iter(ctrl_won.values())))
        esc = any(re.search(r"\b0x0?1\b|\bPause\b", (re.split(r"\t+", ln.strip()) + [""])[1], re.I) for ln in text.splitlines() if ln.strip().startswith("Cancel"))
        if "creations" not in text.casefold() or not esc: add("CE-L5", "winning controlmap.txt lacks the Creations context or Esc on Cancel")
    for dll in ("ForHonorPowerAttack.dll", "SimplePowerAttack.dll"):
        if has(dll): add("CE-L5", f"{dll} hijacks right mouse button")
    packs = any((k.startswith("skse/plugins/npcsnamesdistributor/") and k.count("/") == 3 and k.endswith(".json")) or k.endswith("_nnd.ini") for k in skse_all)
    if has("NPCsNamesDistributor.dll") and not packs and not re.search(r"^\s*bObscurity\s*=\s*false\b", _ce_text(skse["npcsnamesdistributor.ini"]) if has("NPCsNamesDistributor.ini") else "", re.I | re.M): add("CE-L6", "NPCsNamesDistributor.dll obscures names with no name packs")
    if has("Paraglider.dll") and "paragliding.esp" not in pl_won: add("CE-L7", "Paraglider.dll without Paragliding.esp")
    if has("Accuracy.dll") and not has("CoreImpactFramework.dll"): add("CE-L7", "Accuracy.dll without CoreImpactFramework.dll")
    if has("NavmeshInfoCrashFix.ini") and _ini_true(_ce_text(skse["navmeshinfocrashfix.ini"]), (("VisualDebugger", "bEnabled"), ("VisualDebugger", "bShowStatusBanner"), ("StartupScan", "bNotifyHud"))): add("CE-L7", "NavmeshInfoCrashFix.ini enables the visual debugger or HUD banner")
    if has("MCM-Unlocked.dll") and not (has("MCM-Unlocked.ini") and _mcmu_overwrite_off(_ce_text(skse["mcm-unlocked.ini"]))): add("CE-L8", "MCM-Unlocked.dll active without MCM-Unlocked.ini [General] bOverwriteInvalidScripts = 0")
    bsas = {}
    def script(plug, name):  # shortcut: loose winner, else a BSA beside the plugin; upgrade to the full archive VFS if a modal ships in another mod's BSA
        if (p := pex.get(f"scripts/{name.casefold()}.pex")): return p.read_bytes()
        for b in plug.parent.glob("*.bsa"):
            if (r := (bsas[b] if b in bsas else bsas.setdefault(b, {e["name"].casefold(): e for e in bsa_inventory(b)})).get(f"scripts/{name.casefold()}.pex")):
                with b.open("rb") as h: return bsa_member_data(h, r, b.stat().st_size)
    allow = {(r.get("plugin", "").casefold(), r.get("script", "").casefold()) for r in read_json_or(CONFIG_DIR / "log-gate-allowlists.json", {}).get("startup_modal_allowlist", ())}
    plugs = [p for p in pl_won.values() if not _low(p).startswith("modops - ")]
    def _one_modal(plug):
        with suppress(*READ_ERRORS, IndexError): return _ce_startup_modal(plug, lambda n: script(plug, n), allow)
        return ()
    for hs in pmap(_one_modal, plugs):
        for h in hs: add("CE-L9", h)
    need = {n: rel for rel, p in oar_won.items() if rel.endswith(("/config.json", "/user.json")) for n in re.findall(r'"requiredPlugin"\s*:\s*"([^"]+)"', _ce_text(p))}
    for dll in (p for k, p in skse.items() if need and k.endswith(".dll")):
        try: raw = dll.read_bytes().lower()
        except OSError: continue
        need = {n: r for n, r in need.items() if n.lower().encode() not in raw}
    for n, rel in sorted(need.items()): add("CE-L10", f"{rel}: requiredPlugin {n!r} is in no winning SKSE DLL")
    return out
def live_counterexamples(ctx): return audit_live_counterexamples(_mod(ctx), ordered_mods(ctx.profile_dir), overwrite_dir=_ow(ctx))
def _profile_modlists(ctx, *, exclude=None):
    names = set()
    for p in _attempt(lambda: list((ctx.mo2 / "profiles").glob("*/modlist.txt")), []):
        if exclude is not None and p.parent.resolve() == exclude.resolve(): continue
        with suppress(OSError):
            names.update(ln[1:].strip().casefold() for ln in read_modlist_lines(p.parent) if (exclude is None and ln[:1] in "+-") or ln.startswith("+"))
    return names
def default_runner(ctx):
    settings = ctx.local_settings if isinstance(ctx.local_settings, dict) else {}
    if (configured := os.environ.get("MODOPS_RUNNER_DIR") or settings.get("runner_dir")): return Path(configured) if str(configured).casefold() not in ("off", "none") else None
    if isinstance(queue := (settings.get("service") or {}).get("queue") if isinstance(settings.get("service"), dict) else None, str) and queue.strip(): return Path(queue)
    return (Path(local) / "DragonBreak" / "runner" if (local := os.environ.get("LOCALAPPDATA")) else None) if os.path.normcase(os.path.abspath(ctx.mo2)) == os.path.normcase(os.path.abspath(_modops().default_mo2_root())) else None
OW_QUARANTINE_MOD, OW_RECEIPT, OW_SCHEMA, OW_RETENTION_DAYS = "ModOps - Stale Overwrite (Disabled)", ".modops-overwrite-quarantine.json", "modops.overwrite-quarantine.v1", 30
OW_USER_CONFIG_EXT = (".ini", ".json", ".toml", ".cfg", ".yaml", ".yml")
def _stale_menu_setting(ctx, path):
    import modops_mcm as mcm
    presets, enabled, mods, menu = mcm._load_presets(None), mcm.enabled_mods(Path(ctx.profile_dir)), _mod(ctx), path.stem.casefold()
    if not any((mods / n / "MCM/Config" / path.stem).is_dir() for n in enabled): return "SETTINGS_OF_NO_INSTALLED_MOD"
    if mcm.player_choice(ctx, path): return None
    policy = presets["__policy__"]
    if menu in _folded(policy["required"]) or menu not in _folded([*presets, *policy["defaults_ok"]]): return None  # required menus are adopted by the MCM step
    low = lambda file: {(s.casefold(), k.casefold()): _attempt(lambda v=v: float(v), v, ValueError) for s, keys in (mcm._written_pairs(file.read_bytes()) if file else {}).items() for k, v in keys.items()}
    shipped = next((f for n in enabled if (f := mods / n / "MCM/Settings" / path.name).is_file()), None)
    preset_pairs = {(s.casefold(), k.casefold()): _attempt(lambda v=v: float(v), str(v), ValueError) for pid, secs in presets.items() if pid != "__policy__" and pid.casefold() == menu for s, keys in secs.items() for k, v in keys.items()}
    try: managed, mine = {**low(mcm._defaults(mods, enabled, path.stem)[1]), **low(shipped), **preset_pairs}, low(path)
    except mcm.MCMPresetError: return "CORRUPT_SETTINGS"
    return "SETTINGS_BEAT_MANAGED_VALUE" if any(managed.get(k, v) != v for k, v in mine.items()) else None
def scan(ctx, entries):
    overwrite = ctx.mo2 / "overwrite"
    if not overwrite.is_dir() or is_link(overwrite): return []
    gens = [d for e in entries if e.get("kind") == "generated" and (d := _mod(ctx, e["name"])).is_dir()]
    pandora, rows = {g for g in gens if "pandora" in g.name.casefold()}, []
    for path in sorted(overwrite.rglob("*")):
        if is_link(path) or not path.is_file(): continue
        low = (rel := path.relative_to(overwrite).as_posix()).casefold()
        if low.startswith("data/"): reason, regen = "NESTED_DATA", False
        elif low.startswith("meshes/actors/") and "/behaviors/" in low and low.endswith(".hkx"): reason, regen = "STALE_BEHAVIOR", True
        elif re.fullmatch(r"grass/[^/]+\.cgid", low): reason, regen = "STALE_GRASS_CACHE", False
        elif re.fullmatch(r"mcm/settings/[^/]+\.ini", low): reason, regen = _stale_menu_setting(ctx, path), False
        else: reason, regen = (f"SHADOWS_GENERATOR_OUTPUT:{hit.name}", hit in pandora) if (hit := next((g for g in gens if (g / rel).is_file()), None)) else (None, False)
        if reason: rows.append({"path": rel, "reason": reason, "regenerate": regen})
    return rows
def pending(ctx, entries): return bool(scan(ctx, entries))
def _load_receipt(path): return receipt if isinstance(receipt := read_json_or(path, encoding="utf-8"), dict) and receipt.get("schema") == OW_SCHEMA and isinstance(receipt.get("files"), list) else {"schema": OW_SCHEMA, "files": []}
def _write_receipt(path, receipt): write_json(path, receipt, indent=2, sort_keys=True)
def _owning_mod(ctx, entries, rel):
    stripped, parent = (s := rel[5:] if rel.casefold().startswith("data/") else rel), s.rpartition("/")[0]
    generated, mods = {e["name"].casefold() for e in entries if e.get("kind") == "generated"} | {OW_QUARANTINE_MOD.casefold()}, _mod(ctx)
    owners = [folder for folder in (sorted(_real_dirs(mods)) if parent and mods.is_dir() else ()) if folder.name.casefold() not in generated and folder.joinpath(*parent.split("/")).is_dir()]
    if len(owners) != 1 or owners[0].joinpath(*stripped.split("/")).exists(): return None, stripped
    return owners[0], stripped
def _prune_empty_dirs(root):
    for d in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        with suppress(OSError): d.rmdir()
def cleanup(ctx, *, dry_run=False, now=None, retention_days=OW_RETENTION_DAYS):
    folder, out = _mod(ctx, OW_QUARANTINE_MOD), {"files": 0, "bytes": 0, "mod_removed": False}
    if not folder.is_dir() or is_link(folder): return out
    stamp, receipt_path, receipt, kept = time.time() if now is None else now, (rp := folder / OW_RECEIPT), _load_receipt(rp), []
    for item in receipt["files"]:
        if (at := item.get("at")) is None: item, at = dict(item, at=stamp), stamp
        stored = folder.joinpath(*str(item.get("stored_as", "")).split("/"))
        if not stored.is_file() or is_link(stored): continue
        if stamp - at < retention_days * 86400: kept.append(item)
        else:
            try:
                size = stored.stat().st_size
                if not dry_run: stored.unlink()
                out["files"], out["bytes"] = out["files"] + 1, out["bytes"] + size
            except OSError: kept.append(item)
    if dry_run: return out
    receipt["files"] = kept
    if kept or any(e.name not in ("meta.ini", OW_RECEIPT, OW_RECEIPT + ".new") for _, e in scan_tree(folder, lower=False)):
        _write_receipt(receipt_path, receipt)
        if kept: _prune_empty_dirs(folder)
    else:
        with suppress(OSError):
            shutil.rmtree(folder)
            out["mod_removed"] = True
    return out
FONT_MOD, FONT_RECEIPT, FONT_SCHEMA = "ModOps - CHT Fonts", ".modops-cht-fonts.json", "modops.cht-fonts.v1"  # Fresh Scaleform CHT fonts from the owner's official Interface BSA only.
_WANTED = {"interface/fontconfig_cn.txt": "Interface/fontconfig.txt", "interface/fonts_cn.swf": "Interface/fonts_cn.swf"}
def owned_fonts(folder):
    try:
        if not folder.is_dir() or is_link(folder): return False
        rec = read_json(folder / FONT_RECEIPT)
        if rec.get("schema") != FONT_SCHEMA or rec.get("mod") != FONT_MOD or set(exp := rec.get("outputs", {})) != set(_WANTED.values()): return False
        paths = list(folder.rglob("*"))
        return all(not is_link(p) for p in paths) and exp == {p.relative_to(folder).as_posix(): hash_file(p) for p in paths if p.is_file() and p.name not in (FONT_RECEIPT, "meta.ini")}
    except (OSError, ValueError, TypeError, AttributeError): return False
def ensure_fonts(ctx, snapshot, write_json):
    unavailable = lambda why: ValueError("required CHT fonts unavailable: " + why)
    output = _mod(ctx, FONT_MOD)
    if output.exists() or output.is_symlink() or is_link(output):
        if not owned_fonts(output): raise ValueError("refusing to replace unowned/modified CHT fonts")
        return False
    gdata = ctx.game / "Data" if ctx.game else None
    roots = ([gdata] if gdata else []) + [_mod(ctx, n) for n in ordered_mods(ctx.profile_dir) if n.casefold() != FONT_MOD.casefold()] + [ctx.mo2 / "overwrite"]
    if any((r / "Interface/fontconfig.txt").is_file() or (r != gdata and any(x["name"].casefold() == "interface/fontconfig.txt" for b in r.glob("*.bsa") for x in bsa_inventory(b))) for r in roots): return False
    if not ctx.game: raise unavailable("official game path unavailable")
    archive = gdata / "Skyrim - Interface.bsa"
    try: before = hash_file(archive)
    except FileNotFoundError: raise unavailable(f"official Interface BSA absent: {archive}") from None
    with archive.open("rb") as h:
        total = archive.stat().st_size
        payloads = {dest: bsa_member_data(h, r, total) for r in bsa_inventory(archive) if (dest := _WANTED.get(r["name"].casefold()))}
    if missing := sorted(set(_WANTED.values()) - set(payloads)): raise unavailable("official font entries absent: " + ", ".join(missing))
    cfg = payloads["Interface/fontconfig.txt"]
    if hash_file(archive) != before or b"fonts_cn.swf" not in cfg or b"DFMing-B5 Otf W9" not in cfg or payloads["Interface/fonts_cn.swf"][:3] not in (b"FWS", b"CWS"): raise ValueError("official CHT font assets changed or invalid")
    snapshot(ctx, mods=[FONT_MOD])
    with inherited_temp_dir(_mod(ctx), ".modops-fonts-") as stage:
        pkg = stage / "package"
        for rel, data in payloads.items():
            (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
            (pkg / rel).write_bytes(data)
        write_json(pkg / FONT_RECEIPT, {"schema": FONT_SCHEMA, "mod": FONT_MOD, "source": str(archive), "source_sha256": before, "outputs": {k: hash_file(pkg / k) for k in payloads}})
        pkg.rename(output)
    print("[localize] installed official Traditional Chinese Scaleform fonts")
    return True
MEDIA = {".esp", ".esm", ".esl", ".dds", ".nif", ".tri", ".wav", ".xwm", ".fuz", ".lip", ".bik", ".hkx", ".png", ".jpg", ".jpeg", ".bmp", ".mp3", ".ogg", ".mp4"}
MAX_CONTENT, STREAM_CHUNK, HARD_CONTENT_CAP = 128 << 20, 8 << 20, 4 << 30
_ZERO_CHUNK = bytes(STREAM_CHUNK)
def build_reference_index(ctx, candidates, *, progress_every=5000):
    keys = {name.casefold(): {"ascii": name.casefold().encode("utf-8"), "wide": name.casefold().encode("utf-16le"), "provider": str(r.get("mod") or "")} for r in candidates if (name := str(r.get("plugin", ""))).lower().endswith(".esp")}
    hits, symlinks, path_hits, archive_blocks, unreadable_blocks = {k: None for k in keys}, [], [], [], []
    count_files = count_archives = 0
    owners = _attempt(lambda: ordered_mods(ctx.profile_dir), [], (OSError, ValueError))
    owners = list(dict.fromkeys([v["provider"] for v in keys.values() if v["provider"]] + owners))
    folders = [_mod(ctx, n) for n in owners] + [_ow(ctx)] + ([Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else [])
    seen, overlap = set(), max((max(len(v["ascii"]), len(v["wide"])) - 1 for v in keys.values()), default=0)
    def compare_blob(raw, reason):
        if not keys or not any(v is None for v in hits.values()): return
        lo = raw.lower()
        for k, v in keys.items():
            if hits[k] is None and (v["ascii"] in lo or v["wide"] in lo): hits[k] = reason
    def block_everything(reason): hits.update({k: reason for k in keys if hits[k] is None})
    def block_sym(p):
        symlinks.append(str(p))
        block_everything("EXTERNAL_LINK_UNVERIFIED")
    def block_arc(p, reason, code="ARCHIVE_UNVERIFIED"):
        archive_blocks.append({"path": str(p), "reason": reason})
        block_everything(code)
    def block_unreadable(path, reason, exc=None):
        unreadable_blocks.append({"path": str(path), "reason": reason if exc is None else f"{reason}: {_err(exc)}"})
        block_everything("CONFIG_UNREADABLE")
    def scan_archive(file):
        compare_blob((inv := _shim("modops_reference_index").bsa_inventory(file)).remainder, "ARCHIVE_FILENAME_REFERENCE")
        with file.open("rb") as handle:
            total = file.stat().st_size
            for row in inv:
                compare_blob(row["name"].encode("utf-8", "replace"), "ARCHIVE_FILENAME_REFERENCE")
                if row["name"].casefold().endswith((".pex", ".dll")):
                    try: compare_blob(bsa_member_data(handle, row, total), "ARCHIVE_SCRIPT_DLL_REFERENCE")
                    except (OSError, ValueError) as exc: block_arc(file, f"unverified script/DLL: {_err(exc)}", "ARCHIVE_SCRIPT_DLL_REFERENCE")
    def scan_content(file, kind):
        if (before := file.stat()).st_size > HARD_CONTENT_CAP: return block_unreadable(file, "FILE_EXCEEDS_4_GIB_HARD_CAP")
        if before.st_size <= MAX_CONTENT: return compare_blob(file.read_bytes(), kind)
        prev = b""
        with file.open("rb") as stream:
            while any(v is None for v in hits.values()) and (frag := stream.read(STREAM_CHUNK)):
                if len(frag) == STREAM_CHUNK and frag == _ZERO_CHUNK:
                    prev = b""
                    continue
                if not prev and not frag.strip(b"\x00"):
                    prev = b""
                    continue
                compare_blob(chunk := prev + frag, kind)
                prev = chunk[-overlap:] if overlap else b""
        if (after := file.stat()).st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns: block_unreadable(file, "FILE_CHANGED_DURING_SCAN")
    def scan_file(folder, file):
        nonlocal count_files, count_archives
        if file.is_symlink(): return block_sym(file)
        if not file.is_file() or (uid := str(file).casefold()) in seen: return
        seen.add(uid)
        count_files += 1
        if progress_every and count_files % progress_every == 0:
            with suppress(OSError, ValueError): print(f"[capacity-index] scanned {count_files} files, {count_archives} archives; candidates={len(keys)}", flush=True)
        rel, sfx = file.relative_to(folder).as_posix().casefold(), file.suffix.casefold()
        if ".modops-compact" in file.parts or file.name.startswith(".modops-"): return
        for k in (k for k in keys if hits[k] is None):
            if "facegendata" in rel and k in rel: hits[k] = "FACEGEN"
            elif rel.startswith("sound/voice/") and f"/{k}/" in f"/{rel}/": hits[k] = "VOICE_FILES"
            elif sfx == ".seq" and file.stem.casefold() == Path(k).stem: hits[k] = "SEQ_FILE"
            elif sfx not in MEDIA and k in rel:
                hits[k] = "PATH_FILENAME_REFERENCE"
                path_hits.append({"plugin": k, "path": str(file)})
        if sfx == ".bsa":
            count_archives += 1
            try: scan_archive(file)
            except (OSError, ValueError) as exc: block_arc(file, _err(exc))
        elif sfx == ".ba2": block_arc(file, "BA2 archive unsupported for Skyrim SE")
        elif sfx not in MEDIA:
            try: scan_content(file, {".pex": "PEX_GETFORMFROMFILE", ".dll": "DLL_PLUGIN_REFERENCE"}.get(sfx, "CONFIG_FORMID_REFERENCE"))
            except (OSError, ValueError) as exc: block_unreadable(file, "FILE_READ_FAILED", exc)
    for folder in folders:
        if folder.is_symlink(): block_sym(folder)
        elif folder.is_dir():
            try:
                for file in folder.rglob("*"): scan_file(folder, file)
            except (OSError, ValueError) as exc: block_unreadable(folder, "FOLDER_WALK_FAILED", exc)
    return {"hits": hits, "saves": _shim("modops_saverefs").collect_save_plugins(ctx, all_profiles=True), "symlink_blocks": symlinks, "path_name_blocks": path_hits, "archive_blocks": archive_blocks, "unreadable_blocks": unreadable_blocks, "scanned_files": count_files, "scanned_archives": count_archives, "candidate_count": len(keys)}
PEX_MAGIC = b"\xfa\x57\xc0\xde"
def pex_string_table(data):
    if data[:4] != PEX_MAGIC: raise ValueError("not a Skyrim .pex")
    pos = 16
    for _ in range(3): pos += 2 + _up(">H", data, pos)[0]
    count, start, pos, strings = _up(">H", data, pos)[0], pos, pos + 2, []
    for _ in range(count):
        pos += 2 + (n := _up(">H", data, pos)[0])
        strings.append(data[pos - n:pos])
    if pos > len(data): raise ValueError("truncated .pex string table")
    return start, strings, pos
def pex_strings(data): return [s.decode("cp1252", "replace") for s in pex_string_table(data)[1]]
_SKIP = re.compile(r"(?:^\.modops|^meta\.ini\Z|\.mohidden\Z)", re.I)
def _files(root: Path): return {} if not root.is_dir() else {r: Path(e.path) for r, e in scan_tree(root) if not _SKIP.search(e.name)}
def _profile_lines(profile_dir, name): return _attempt(lambda: profile_text(Path(profile_dir) / name), "").splitlines() if profile_dir is not None else []
def _ini_archives(profile_dir):
    names = set()
    for key, _, val in (line.partition("=") for ini in ("Skyrim.ini", "SkyrimCustom.ini") for line in _profile_lines(profile_dir, ini)):
        if key.strip().lower() in ("sresourcearchivelist", "sresourcearchivelist2"): names.update(v.strip().casefold() for v in val.split(",") if v.strip())
    return names
def _active_plugin_stems(profile_dir): return {Path(s[1:]).stem.casefold() for raw in _profile_lines(profile_dir, "plugins.txt") if (s := raw.strip()).startswith("*")}
def _loaded(bsa_name, stems, listed): return (name := bsa_name.casefold()) in listed or any(name == s + ".bsa" or name.startswith(s + " - ") for s in stems)
def fingerprint(found):
    digest = hashlib.sha256()
    for key in sorted(found): digest.update(json.dumps([key, found[key][0]]).encode("utf-8") + b"\n")
    return digest.hexdigest()
def _same(a: Path, b: Path): return _attempt(lambda: b is not None and a.stat().st_size == b.stat().st_size and hash_file(a) == hash_file(b), False)
def plugin_records(path):
    path = Path(path)
    def _parse():
        records, masters, compressed, errors = set(), [], 0, []
        try:
            with _plugin_buf(path) as (src, size, header):
                masters = header["masters"]
                for pos, kind, flags, form_id, _end, _dial in iter_records(src, size, header["start"]):
                    compressed += bool(flags & COMPRESSED)
                    if kind != b"TES4" and form_id:
                        try: records.add(resolve_formid(form_id, masters, path.name))
                        except PluginError: errors.append(f"unresolved FormID master index {(form_id >> 24) & 0xff} at offset {pos}")
        except READ_ERRORS as exc: errors.append(f"parse error: {_err(exc)}")
        return {"masters": masters, "records": records, "compressed_records_skipped": compressed, "errors": errors}
    return _memo(_REC_MEMO, path, _parse, 4096)
def load_order_problems(profile, visible, implicit=BASE_PLUGINS):
    pdir = Path(profile)
    active = read_plugin_list(pdir / "plugins.txt", active_only=True)
    imp_list = tuple(implicit) or BASE_PLUGINS
    imp_rank = {str(n).casefold(): i for i, n in enumerate(imp_list)}
    cache, problems, first_other, hoisted, skip = {}, [], None, hoisted_plugins(active, visible, {}), _folded(map(str, imp_list))
    last_imp = -1
    for name in active:
        key = name.casefold()
        if key in imp_rank:
            if imp_rank[key] < last_imp: problems.append(f"{name} is out of canonical official/implicit order in plugins.txt")
            else: last_imp = imp_rank[key]
        if (item := visible.get(key)) is None or key in hoisted: continue
        if is_master_plugin(name, item["path"], cache):
            if first_other is not None: problems.append(f"{name} is master-flagged but listed after non-master {first_other} in plugins.txt")
        elif first_other is None: first_other = name
    if (lo_path := pdir / "loadorder.txt").is_file():
        all_pl = [n.casefold() for n in read_plugin_list(pdir / "plugins.txt", active_only=False)]
        all_lo = [n.casefold() for n in read_plugin_list(lo_path, active_only=False)]
        shared = set(all_pl) & set(all_lo)
        if [n for n in all_pl if n in shared] != [n for n in all_lo if n in shared]:
            problems.append("plugins.txt and loadorder.txt disagree on shared plugin order")
    effective = effective_load_order(active, visible, cache, implicit=imp_list)
    pos = _ranks(effective)
    for name in effective:
        if (item := visible.get(name.casefold())) is None: continue
        for master in _plugin_masters(item):
            if (ref := master.casefold()) in skip: continue
            if ref not in visible: problems.append(f"{name} requires missing master {master}")
            elif ref not in pos: problems.append(f"{name} requires inactive master {master}")
            elif pos[ref] >= pos[name.casefold()]: problems.append(f"{name} loads before its master {master} in the effective load order")
    return problems
def scan_plugins(mo2, game, profile, enabled_mods):
    active = effective_load_order(read_plugin_list(profile / "plugins.txt", active_only=True), visible := plugin_paths(mo2, game, enabled_mods))
    order, issues, owners, counts = _ranks(active), [{"plugin": n, "issue": "ACTIVE_PLUGIN_MISSING"} for n in active if n.casefold() not in visible], defaultdict(list), {}
    present = [(n, n.casefold(), visible[n.casefold()]["path"]) for n in active if n.casefold() in visible]
    recs = pmap(lambda x: plugin_records(x[2]), present, 8)
    for (name, key, _p), rec in zip(present, recs):
        counts[name] = {"records": len(rec["records"]), "compressed_records_skipped": rec["compressed_records_skipped"]}
        issues.extend({"plugin": name, "issue": "PARSE_WARNING", "detail": e} for e in rec["errors"][:10])
        issues.extend({"plugin": name, "issue": iss, "master": m} for m in rec["masters"] if (iss := "MISSING_MASTER" if (mk := m.casefold()) not in visible else "DISABLED_MASTER" if mk not in order else "MASTER_ORDER" if order[mk] >= order[key] else None))
        for r in rec["records"]: owners[r].append(name)
    return {"issues": issues, "record_conflicts": [{"origin": o, "formid": f"{oid:06X}", "winner": ps[-1], "losers": ps[:-1]} for (o, oid), ps in sorted(owners.items()) if len(ps) >= 2 and (ps.sort(key=lambda x: order.get(x.casefold(), -1)) or True)], "record_counts": counts}
_ASSET_DIRS = frozenset(("meshes", "textures", "scripts", "interface", "sound", "music", "skse", "seq", "strings"))  # never hold a plugin
def _walk_plugins(root):  # rglob("*") costs one stat per asset; only plugin names and folders are looked at here
    stack = [root]
    while stack:
        base = stack.pop()
        for e in _attempt(lambda: list(os.scandir(long_path(base))), ()):
            if os.path.splitext(e.name)[1].casefold() in PLUGIN_EXTS and e.is_file(): yield base / e.name
            elif e.name.casefold() not in _ASSET_DIRS and e.is_dir(follow_symlinks=False): stack.append(base / e.name)
def all_dependents(ctx, entries=()):
    deps = {}
    for path in (p for name in ("mods", "overwrite") for p in _walk_plugins(Path(ctx.mo2) / name)):
        try: masters = _tes4(path)["masters"]
        except READ_ERRORS: raise CompactSkip("DEPENDENCY_SCAN_UNVERIFIED", str(path))
        for m in masters: deps.setdefault(m.casefold(), set()).add(path.name)
    rows = [e for e in entries if isinstance(e, dict)]
    for child in rows:
        targets = {str(x).casefold() for f in ("requires", "patch_for") for x in child.get(f, ())}
        for p in (p for parent in rows if child is not parent and str(parent.get("name", "")).casefold() in targets for p in parent.get("plugins", ())): deps.setdefault(p.casefold(), set()).add(str(child.get("name", "pending entry")))
    return deps
def archive_receipt(directory, name):
    (dest := directory / f"restored-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{os.urandom(3).hex()}").mkdir(parents=True, exist_ok=False)
    moved = []
    for sfx in (".json", ".orig"):
        if (src := directory / (name + sfx)).exists():
            os.replace(src, dst := dest / src.name)
            moved.append(str(dst))
    return {"archive": str(dest), "files": moved}
def restore_compacted(path):
    saved, receipt = (rdir := (path := Path(path)).parent / ".modops-compact") / (path.name + ".orig"), rdir / (path.name + ".json")
    if not saved.is_file() or not receipt.is_file(): raise CompactSkip("RESTORE_NO_RECEIPT")
    meta, source = read_json(receipt, encoding="utf-8"), saved.read_bytes()
    if sha256_bytes(source) != meta.get("source_sha256"): raise CompactSkip("RESTORE_ORIGINAL_HASH_MISMATCH")
    if sha256_bytes(path.read_bytes()) != meta.get("target_sha256"): raise CompactSkip("RESTORE_MODIFIED_PLUGIN")
    atomic_replace_bytes(path, source, make_parents=False)
    return {"status": "RESTORED", "plugin": path.name, "source_sha256": meta["source_sha256"], "archived": archive_receipt(rdir, path.name)["archive"]}
def prefer_pluginless_variant(entry):
    if not isinstance(options := entry.get("variants"), list): return entry, False
    ranked = []
    for opt in options:
        if not isinstance(opt, dict): continue
        lbl = " ".join(str(opt.get(k, "")) for k in ("format", "name", "description", "kind")).casefold()
        pluginless = bool(re.search(r"\b(spid|kid|skypatcher|bos|flm|pluginless|no[ -]esp)\b", lbl))
        if opt.get("fileid") and (pluginless or opt.get("light") is True): ranked.append((2 if pluginless else 1, opt))
    if not ranked: return entry, False
    best = max(ranked, key=lambda x: x[0])[1]
    return {**entry, "fileid": best["fileid"], "file_name": best.get("name", entry.get("file_name", "")), "light": best.get("light") if type(best.get("light")) is bool else None, "plugins": best.get("plugins", entry.get("plugins", [])), "pluginless_variant_chosen": True}, True
def dr_run(ctx, *, cache_path=None, report_path=None, write=True):
    cache_path, report_path = Path(cache_path) if cache_path else Path(ctx.profile_dir) / DR_CACHE, Path(report_path) if report_path else Path(ctx.profile_dir) / DR_REPORT
    raw_c = read_json_or(cache_path, {}, encoding="utf-8")
    if not isinstance(raw_c, dict) or raw_c.get("schema") != DR_CACHE_SCHEMA: raw_c = {}
    cache = {"schema": DR_CACHE_SCHEMA, **{k: dict(raw_c.get(k) or {}) for k in ("stat", "plugins", "load_orders")}}
    (order, missing), official = load_order(ctx), sorted(n.casefold() for n in _implicit(ctx))
    hashed, unreadable = [], []
    for name, path, provider in order:
        try:
            os.stat(path)  # raises for missing plugin; stat_sha256 alone returns None
            hashed.append((name, path, provider, stat_sha256(os.path.realpath(path), cache["stat"])))
        except OSError as exc: unreadable.append({"plugin": name, "error": _err(exc)})
    identity = [DR_SCHEMA, [[n.casefold(), d] for n, _p, _v, d in hashed], [m.casefold() for m in missing], [u["plugin"].casefold() for u in unreadable], official]
    order_hash, scanned, reused = sha256_bytes(json.dumps(identity).encode("utf-8")), 0, 0
    if isinstance(found := cache["load_orders"].get(order_hash), dict): result, state = found, "HIT"
    else:
        state, scans = "MISS", []
        for name, path, provider, digest in hashed:
            pkey = f"{name.casefold()}:{digest}"
            if isinstance(scan := cache["plugins"].get(pkey), dict): reused += 1
            else:
                try: scan = _shim("modops_deleted_records").scan_plugin(path)
                except (OSError, ValueError, PluginError) as exc:
                    unreadable.append({"plugin": name, "error": _err(exc)})
                    continue
                cache["plugins"][pkey], scanned = scan, scanned + 1
            scans.append((name, provider, scan))
        result = {**evaluate(scans, official), "unreadable": unreadable, "plugins": len(scans)}
        cache["load_orders"] = {**dict(list(cache["load_orders"].items())[-(LOAD_ORDERS_KEPT - 1):]), order_hash: result}
    current, paths = {f"{n.casefold()}:{d}" for n, _p, _v, d in hashed}, {os.path.realpath(p) for _n, p, _v, _d in hashed}
    cache["plugins"], cache["stat"] = {k: v for k, v in cache["plugins"].items() if k in current}, {p: r for p, r in cache["stat"].items() if p in paths}
    vetted, udr = {f"{r['plugin']}|{r['record']}".casefold() for r in read_json_or(QAC_ALLOWLIST, {}).get("vetted_deleted_navmeshes", ())}, result["udr"]
    navmesh = {**result["navmesh"], "winning_deleted": [], "vetted_winning_deleted": []}
    for r in result["navmesh"]["winning_deleted"]: navmesh["vetted_winning_deleted" if f"{r['plugin']}|{r['origin']}:{r['object_id']}".casefold() in vetted else "winning_deleted"].append(r)
    blocking = navmesh["winning_deleted"] + udr["winning_persistent"]
    status = "FAIL" if blocking else "UNVERIFIED" if result["unreadable"] or missing else "WARN" if udr["winning"] or navmesh["official_winning_deleted"] or navmesh["vetted_winning_deleted"] else "PASS"
    report = {"schema": DR_SCHEMA, "status": status, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "load_order_hash": order_hash, "missing": missing, "cache": {"load_order": state, "plugins_scanned": scanned, "plugins_from_cache": reused}, "rule": "FAIL: a deleted NAVM (unless vetted in quick-auto-clean.json) or a deleted persistent reference wins outside the official game plugins; other winning deleted records are WARN; header flag 0x20, no xEdit", **result, "navmesh": navmesh, "blocking": blocking}
    if write:
        atomic_replace_bytes(cache_path, (json.dumps(cache, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"), make_parents=True)
        write_json(report_path, report, indent=2, sort_keys=False)
    return report
OUTPUT_FILES = ("modlist.txt", "plugins.txt", "Skyrim.ini", "SkyrimPrefs.ini", "modops-loot.json", "modops-capacity.json", "modops-baseline.json", "modops-compat.json", "modops-skse-scan.json", "modops-cht-priority.json", "modops-lod-auto.json", "modops-lod-gates.json", "modops-grass-auto.json")
CONFIG_FILES = ("modlist-catalog.json", "modops-rules.json", "cht-dictionary.json", "mcm-presets.json", "local-settings.json", "cht-owner-terms.json", "cht-japanese-source.json", "cht-glossary-overrides.json", "cht-taiwan-terms.json", "cht-s2t-ambiguous.json")
def watched(ctx, entries):
    config, states, mod_dir = (root := Path(__file__).resolve().parents[1]) / "config", ctx.mo2 / "modops" / "states", _mod(ctx)
    names = set(CONFIG_FILES) | ({p.name for p in config.glob("*.json")} if config.is_dir() else set())
    files = {**{f"config/{name}": p for name in sorted(names) if (p := config / name).is_file()}, **{f"tools/{p.name}": p for p in sorted((root / "tools").glob("*.py"))}, **{f"qa_coc/{name}": p for name in ("ModOpsQACoc.cpp", "dist/ModOpsQACoc.dll") if (p := root / "tools/qa_coc" / name).exists()}, **{f"profile/{name}": p for name in OUTPUT_FILES if (p := ctx.profile_dir / name).exists()}, **({f"state/{p.name}": p for p in sorted(states.glob("*.json"))} if states.is_dir() else {}), **({"engine": exe} if (exe := ctx.game / "SkyrimSE.exe").is_file() else {})}
    from modops_done import _grass_cache_status
    metadata = {"selected": sorted({e["name"].casefold() for e in entries}), "members": sorted(_low(p) for p in mod_dir.iterdir() if p.is_dir()), "game_runtime": str(ctx.game / "SkyrimSE.exe"), "profile": str(ctx.profile_dir), "grass_cache": _grass_cache_status(ctx)}  # every winning mod file is in the fast path's own install digest
    absent_opt = []
    for e in entries:
        folder = mod_dir / e["name"]
        if folder.is_symlink(): raise OSError("missing or linked managed mod: " + e["name"])
        if not folder.is_dir():
            if e.get("kind") in ("generated", "translation", "local"):
                absent_opt.append(e["name"].casefold())
                continue
            raise OSError("missing or linked managed mod: " + e["name"])
        if (receipt := folder / ".modops-install.json").is_file(): files["receipt/" + e["name"]] = receipt
    if absent_opt: metadata["absent_optional"] = sorted(absent_opt)
    return metadata, files
OVERLAY_MOD = "ModOps - CHT Lstring Repair"
def cht_owned(name): return "cht" in (f := name.casefold()) or f.startswith(("zz - ", "modops"))
def _child(folder, name): return _attempt(lambda: _named(folder.iterdir(), name))
def find_defects(mo2, enabled_lowest_first, *, skip=(OVERLAY_MOD,), owned=cht_owned, cache=None):
    skipped, owners, rows = _folded(skip), generator_owners(Path(mo2) / "mods"), []
    for item in plugin_paths(Path(mo2), None, [m for m in enabled_lowest_first if m.casefold() not in skipped]).values():
        mod, path = item["provider"], item["path"]
        if not owned(mod) or is_foreign_generator_output(path.name, mod, owners): continue
        try: st = path.stat()
        except OSError: continue
        if (scan := cache.get(ident := (str(path), st.st_size, st.st_mtime_ns)) if cache is not None else None) is None:
            scan = ls_scan_plugin(path)
            if cache is not None: cache[ident] = scan
        if (kind := classify(scan)) != "ok": rows.append({"plugin": path.name, "mod": mod, "path": path, "class": kind, "inline": len(scan["inline"]), "ids": scan["ids"], "bad_ids": len(scan["bad_ids"]), "errors": scan["errors"]})
    return rows
def quarantine(ctx, entries, *, dry_run=False, now=None):
    rows = scan(ctx, entries)
    result = {"moved": [], "deleted": [], "adopted": [], "bytes_deleted": 0, "regenerate": any(r["regenerate"] for r in rows), "mod": OW_QUARANTINE_MOD}
    if dry_run or not rows:
        if dry_run and rows: print(f"[overwrite] DRY-RUN: {len(rows)} stale overwrite file(s) would be removed")
        return result
    stamp, overwrite, folder = time.time() if now is None else now, ctx.mo2 / "overwrite", _mod(ctx, OW_QUARANTINE_MOD)
    receipt_path, receipt = folder / OW_RECEIPT, None
    for row in rows:
        source = overwrite.joinpath(*row["path"].split("/"))
        low_p = row["path"].casefold()
        st_low = low_p[5:] if low_p.startswith("data/") else low_p
        if row["reason"] == "NESTED_DATA" and st_low.startswith("skse/plugins/") and st_low.endswith(OW_USER_CONFIG_EXT):
            owner, stripped = _owning_mod(ctx, entries, row["path"])
            if owner is not None:
                try: shutil.move(str(source), str(owner.joinpath(*stripped.split("/"))))
                except OSError: pass
                else:
                    result["adopted"].append(row["path"])
                    print(f"[overwrite] moved {row['path']} into {owner.name}")
                    continue
        elif not row["reason"].startswith("SETTINGS_"):
            try:
                size = source.stat().st_size
                source.unlink()
            except OSError: pass
            else:
                result["deleted"].append(row["path"])
                result["bytes_deleted"] += size
                print(f"[overwrite] deleted {row['path']} ({row['reason']})")
                continue
        if receipt is None:
            folder.mkdir(parents=True, exist_ok=True)
            receipt = _load_receipt(receipt_path)
            if not (folder / "meta.ini").exists(): (folder / "meta.ini").write_text("[General]\ncategory=0\n", encoding="utf-8", newline="\n")
        dst, idx = folder.joinpath(*row["path"].split("/")), 0
        while dst.exists(): dst = dst.with_name(f"{dst.name}.dup{(idx := idx + 1)}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        digest, size = hash_file(source), source.stat().st_size
        shutil.move(str(source), str(dst))
        receipt["files"].append({"path": row["path"], "stored_as": dst.relative_to(folder).as_posix(), "reason": row["reason"], "sha256": digest, "bytes": size, "at": stamp})
        result["moved"].append(row["path"])
        print(f"[overwrite] quarantined {row['path']} ({row['reason']}) -> {OW_QUARANTINE_MOD}")
    if receipt is not None: _write_receipt(receipt_path, receipt)
    _prune_empty_dirs(overwrite)
    return result
REPAIR_MOD, REPAIR_RECEIPT, REPAIR_SCHEMA = "EasyNPC Missing Asset Repair", ".modops-repair.json", "modops.repair-receipt.v1"
def prune(mo2, enabled_lowest_first, *, dry=False, profile_dir=None):
    repair = mo2 / "mods" / REPAIR_MOD
    if not repair.is_dir() or repair.is_symlink(): return {"status": "ABSENT"}
    if REPAIR_MOD.casefold() not in _folded(enabled_lowest_first): return {"status": "DISABLED"}
    work = _shim("modops_repair").plan(mo2, enabled_lowest_first, profile_dir)
    fp, receipt = fingerprint(work["found"]), repair / REPAIR_RECEIPT
    old = read_json_or(receipt, {}, encoding="utf-8")
    if isinstance(old, dict) and old.get("schema") == REPAIR_SCHEMA and old.get("fingerprint") == fp and not work["drop"] and not work["restore"]: return {"status": "CURRENT"}
    counts = {"dropped": len(work["drop"]), "restored": len(work["restore"]), "kept": len(work["keep"])}
    if dry: return {"status": "DRY", **counts}
    for kind, src_map, base, dst in (("drop", work["live"], repair, work["store"]), ("restore", work["stored"], work["store"], repair)):
        for row in work[kind]:
            src = src_map[row["path"] if kind == "drop" else row]
            target = dst / src.relative_to(base)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, target)
    for base, dirs, files in os.walk(repair, topdown=False):
        if base != str(repair) and not dirs and not files: os.rmdir(base)
    kept_total = counts["kept"] + counts["restored"]
    atomic_replace_bytes(receipt, json.dumps({"schema": REPAIR_SCHEMA, "fingerprint": fp, "kept": kept_total, "dropped": counts["dropped"]}, indent=1).encode("utf-8"))
    return {"status": "PRUNED", "dropped": counts["dropped"], "restored": counts["restored"], "kept": kept_total}
def collect_save_plugins(ctx, *, all_profiles=False):
    cache_path = Path(ctx.profile_dir) / "modops-save-cache.json"
    raw_sc = read_json_or(cache_path, {})
    previous = raw_sc["entries"] if isinstance(raw_sc, dict) and raw_sc.get("schema") == SAVE_CACHE_SCHEMA and isinstance(raw_sc.get("entries"), dict) else {}
    plugins, unknown, reports, parsed_saves = set(), [], [], 0
    try: roots = save_roots(ctx, all_profiles=all_profiles)
    except (OSError, ValueError) as exc: return set(), [f"MO2_PROFILE_INVENTORY_UNVERIFIED: {type(exc).__name__}"], []
    active_roots = [r.resolve() for r in roots]
    latest = {k: v for k, v in previous.items() if (f := Path(k)).is_file() and not any(f.is_relative_to(r) for r in active_roots)}
    def fail_row(p, err=None):
        unknown.append(str(p) if err is None else err)
        reports.append({"path": p, "verified": False, "full": 0, "light": 0})
    def inspect(file):
        nonlocal parsed_saves
        if _linked(file): return fail_row(file, f"SAVE_PATH_UNVERIFIED: {file}")
        try: stat, identity = file.stat(), str(file.resolve())
        except (OSError, ValueError): return fail_row(file)
        if (detail := _from_profile_cache(previous.get(identity), stat)) is None:
            detail = _shim("modops_saverefs").save_details(file)
            if (parsed_saves := parsed_saves + 1) % 25 == 0:
                with suppress(OSError): print(f"[saves] scanned {parsed_saves} save headers (cold parse; cache hits omitted)", flush=True)
            if _attempt(lambda: any(getattr(file.stat(), k) != getattr(stat, k) for k in ("st_mtime_ns", "st_ctime_ns", "st_size")), True): detail = _unverified_save()
        if not detail["verified"]: return fail_row(file)
        full, light = detail["full"], detail["light"]
        reports.append({"path": file, "verified": True, "full": len(full), "light": len(light)})
        latest[identity] = {"verified": True, "mtime_ns": stat.st_mtime_ns, "ctime_ns": stat.st_ctime_ns, "size": stat.st_size, "full": full, "light": light, "names_sha256": _cache_digest(full, light)}
        plugins.update(n.casefold() for n in full + light)
    for idx, root in enumerate(roots):
        if _linked(root): unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {root}")
        elif root.is_dir():
            try: files, unsafe = _recursive_ini_saves(root) if idx == 0 else (sorted(root.glob("*.ess")), [])
            except OSError: files, unsafe = [], [f"SAVE_DIRECTORY_UNVERIFIED: {root}"]
            unknown.extend(unsafe)
            for file in files: inspect(file)
    if latest != previous:
        with suppress(OSError): write_json(cache_path, {"schema": SAVE_CACHE_SCHEMA, "entries": latest}, indent=2, sort_keys=False)
    return plugins, unknown, reports
LEAN_SCHEMA = "modops.lean.v1"
_META_FILES = {"meta.ini", "readme.txt", "readme.md", "changelog.txt", "license.txt"}
_UNSAFE_SHADOW_EXT = (".esp", ".esm", ".esl", ".bsa", ".ba2", ".dll", ".exe", ".ini", ".toml", ".json", ".cfg", ".yaml", ".yml", ".hkx", ".pex", ".psc")
def os_backup_victims(ctx):
    out = []
    for folder in (*_attempt(lambda: list(_real_dirs(ctx.mo2 / "profiles")), []), ctx.backup):
        if not folder.is_dir(): continue
        files = sorted((p for p in folder.glob("os-optimize-backup-*.json") if p.is_file() and not is_link(p)), key=lambda p: (_mtime(p), p.name), reverse=True)
        non_empty = [(p, d["steps"]) for p in files if isinstance((d := read_json_or(p, {})), dict) and isinstance(d.get("steps"), list) and d["steps"]]
        seen_steps, keep = set(), ({non_empty[0][0]} if non_empty else set())
        for p, steps in reversed(non_empty):
            if names := {str(s.get("name")) for s in steps if isinstance(s, dict) and s.get("name")} - seen_steps:
                keep.add(p)
                seen_steps |= names
        out += [(p, folder) for p in files if p not in keep]
    return out
def retired_owned_mod_victims(ctx, entries):
    if not getattr(ctx, "catalogue", None) or not Path(ctx.catalogue).is_file(): return []
    raw = read_json_or(ctx.catalogue, {})
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list): return []
    active_cat = {e["name"].casefold() for e in (entries or ()) if isinstance(e, dict) and e.get("name")}
    active_prof = set()
    for p in _attempt(lambda: list((ctx.mo2 / "profiles").glob("*/modlist.txt")), []):
        with suppress(OSError): active_prof.update(ln[1:].strip().casefold() for ln in read_modlist_lines(p.parent) if ln.startswith("+"))
    switched = _attempt(lambda: __import__("modops_saves").switched_off(ctx), set())
    disabled = {e["name"].casefold() for e in raw["entries"] if isinstance(e, dict) and isinstance(e.get("name"), str) and e.get("enabled", True) is False and e.get("keep_installed") is not True}
    mods = _mod(ctx)
    return [f for f in _attempt(lambda: sorted(mods.iterdir()), []) if f.is_dir() and not is_link(f) and (k := f.name.casefold()) in disabled and k not in active_cat and k not in active_prof and k not in switched and (f / ".modops-install.json").is_file()]
def shadowed_mod_victims(ctx, entries):
    if not entries or not (ctx.profile_dir / "modlist.txt").is_file(): return []
    if not getattr(ctx, "catalogue", None) or not Path(ctx.catalogue).is_file() or Path(ctx.catalogue).resolve() == (_modops().ROOT / "config" / "modlist-catalog.json").resolve(): return []
    raw_cat = read_json_or(ctx.catalogue, {})
    baseline = {str(x.get("name") if isinstance(x, dict) else x).casefold() for x in (raw_cat.get("stability_baseline") or ()) if x} if isinstance(raw_cat, dict) else set()
    other_prof = _profile_modlists(ctx, exclude=ctx.profile_dir)
    by_name = {e["name"].casefold(): e for e in entries if isinstance(e, dict) and e.get("name")}
    depended = {r.casefold() for e in entries if isinstance(e, dict) for k in ("requires", "patch_for", "dependencies", "after") for r in (e.get(k) if isinstance(e.get(k), list) else ([e[k]] if isinstance(e.get(k), str) else ()))} | baseline | other_prof
    ordered, mods, seen, victims = ordered_mods(ctx.profile_dir), _mod(ctx), set(), []
    def _scan_mod_rels(name):
        folder, entry, low = mods / name, by_name.get(name.casefold()), name.casefold()
        if not folder.is_dir() or is_link(folder) or (entry and entry.get("kind") in ("generated", "tool")) or name.startswith("ModOps - ") or low.endswith((" output", "_output", " cache")) or any((folder / r).is_file() for r in (*GENERATOR_RECEIPTS, ".modops-repair.json")): return None
        rels = [r for r, _e in scan_tree(folder, skip_dirs=("fomod", "docs")) if not r.startswith(".modops-") and r not in _META_FILES]
        return folder, entry, low, rels, not any(r.endswith(_UNSAFE_SHADOW_EXT) for r in rels)
    for item in pmap(_scan_mod_rels, reversed(ordered)):
        if item is None: continue
        folder, entry, low, rels, safe = item
        if safe and rels and entry and low not in depended and (folder / ".modops-install.json").is_file() and all(r in seen for r in rels): victims.append(folder)
        else: seen.update(rels)
    return victims
def work_victims(ctx, now):
    auto, rows = ctx.mo2 / "modops" / "autogen", []
    done = lambda name: _attempt(lambda: read_json(ctx.profile_dir / f"modops-{name}-auto.json").get("status"), "") == "CURRENT"
    if done("lod"):
        rows += [(p, auto / "lod") for p in _attempt(lambda: list(_real_dirs(auto / "lod")), [])]
        for tool in _attempt(lambda: [d for d in _real_dirs(ctx.tools) if d.name.casefold().startswith("dyndolod")], []):
            rows += [(p, p.parent) for p in (tool / "TexGen_Output", tool / "DynDOLOD_Output", tool / "Edit Scripts" / "Export") if p.is_dir()]
    if done("easynpc") and (auto / "easynpc" / "output").is_dir(): rows.append((auto / "easynpc" / "output", auto / "easynpc"))
    if local := os.environ.get("LOCALAPPDATA"):  # builds of the test plugin; the build script makes them again
        rows += [(p, p.parent) for p in Path(local, "DragonBreak", "qa_coc_deps").glob("build-*") if p.is_dir() and now - p.stat().st_mtime > 14 * 86400]
    cache = ctx.mo2 / "overwrite/SKSE/Plugins/FasterFileCopy_cache"  # unpacked archives: those of removed mods
    if unpacked := _attempt(lambda: list(cache.glob("*.decomp")), []):
        archives = {p.name.casefold() for root in (*_mod(ctx).glob("*"), *([Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else [])) if root.is_dir() for p in root.glob("*.bsa")}
        rows += [(p, cache) for p in unpacked if archives and p.name.casefold().removesuffix(".decomp") not in archives]
    tmp_roots = (ctx.profile_dir, ctx.mo2 / "modops", ctx.backup, getattr(ctx, "downloads", None), getattr(ctx, "download_cache", None))
    for folder in dict.fromkeys(Path(f) for f in tmp_roots if f):
        if folder.is_dir() and not is_link(folder):
            rows += [(p, folder) for p in _attempt(lambda d=folder: list(d.iterdir()), [])
                     if p.is_file() and not is_link(p) and p.name.casefold().endswith((".tmp", ".dbw-tmp", ".part")) and now - _mtime(p) > TEMP_MAX_AGE]
    for root in dict.fromkeys(Path(r) for r in (ctx.mo2 / "modops", getattr(ctx, "tools", None)) if r):
        if root.is_dir() and not is_link(root):
            rows += [(p, root) for p in _attempt(lambda r=root: list(r.rglob("__pycache__")), []) if p.is_dir() and not is_link(p)]
    return rows
def lean_run(ctx, *, dry=None, now=None, runner_dir="auto", temp_dir=None, protect=(), entries=None):
    dry = bool(ctx.dry) if dry is None else dry
    stamp, state, protected = time.time() if now is None else now, _Run(dry), {Path(p).name.casefold() for p in protect}
    def drop(paths, root, rule):
        for p in paths:
            if _low(p) in protected: state.kept[rule + "_protected"] = state.kept.get(rule + "_protected", 0) + 1
            else: state.remove(p, root, rule)
    kept_qa = 0
    profile_dirs = _attempt(lambda: list(_real_dirs(ctx.mo2 / "profiles")), [])
    qa_roots = [profile / sub for profile in profile_dirs for sub in ("modops-worldqa", "modops-qa")]
    if getattr(ctx, "backup", None): qa_roots.append(Path(ctx.backup) / "qa-runs")
    for root in qa_roots:
        if not root.is_dir(): continue
        victims, kept = qa_run_victims(root, KEEP_QA_RUNS)
        kept_qa += len(kept)
        drop(victims, root, "qa_evidence")
    state.kept["qa_runs"] = kept_qa
    if (runner := default_runner(ctx) if runner_dir == "auto" else (Path(runner_dir) if runner_dir else None)) is not None and runner.is_dir():
        victims, state.kept["runner_runs"] = runner_victims(runner)
        drop(victims, runner, "runner_log")
    victims, kept = backup_victims(ctx)
    state.kept.update(snapshots=kept.get("snapshot", 0), save_backups=kept.get("saves", 0))
    drop(victims, ctx.backup, "backup")
    drop(temp_victims(temp := Path(temp_dir) if temp_dir else Path(tempfile.gettempdir()), stamp), temp, "temp")
    if temp_dir is None and (local := os.environ.get("LOCALAPPDATA")):
        stale = Path(local) / "DragonBreak" / "models-tmp"
        if stale.is_dir() and not is_link(stale):
            try: os.listdir(stale)
            except OSError as exc: state.failed.append({"path": str(stale), "rule": "models_temp", "error": type(exc).__name__})
            else: drop(temp_victims(stale, stamp), stale, "models_temp")
    for path, root in replace_snapshot_victims(ctx, stamp): drop([path], root, "replace_snapshot")
    for path, root in (*work_victims(ctx, stamp), *os_backup_victims(ctx)): drop([path], root, "os_backup" if path.name.startswith("os-optimize-backup-") else "work_copy")
    try:
        import modops_overwrite
        cleaned = modops_overwrite.cleanup(ctx, dry_run=dry, now=stamp)
    except OSError: cleaned = {"files": 0, "bytes": 0, "mod_removed": False}
    if cleaned["files"]:
        state.removed.append({"path": str(_mod(ctx, modops_overwrite.QUARANTINE_MOD)), "rule": "overwrite_quarantine", "files": cleaned["files"], "bytes": cleaned["bytes"]})
        state.files, state.bytes = state.files + cleaned["files"], state.bytes + cleaned["bytes"]
    try:
        entries = list(entries) if entries is not None else _modops().read_catalogue(ctx)
        keep_names = {e["name"].casefold() for e in entries}
    except Exception: entries, keep_names = None, None
    if keep_names is not None:
        from modops_fonts import FONT_MOD
        from modops_translate import FILL_MOD
        keep_all = set(keep_names) | _profile_modlists(ctx) | {"skse scripts", FILL_MOD.casefold(), FONT_MOD.casefold(), "modops - cht lstring repair", "modops - face forward", "modops - conflict patch"}
        if cfg := _modops()._configured_grass_output(ctx): keep_all.add(cfg.casefold())
        empties = _attempt(lambda: [f for f in sorted(_mod(ctx).iterdir()) if f.is_dir() and not is_link(f) and _low(f) not in keep_all and not f.name.endswith("_separator") and not any(True for _ in f.iterdir())], [])
        drop(empties, _mod(ctx), "empty_mod")
        retired = retired_owned_mod_victims(ctx, entries)
        drop(retired, _mod(ctx), "retired_mod")
        shadowed = shadowed_mod_victims(ctx, entries)
        drop(shadowed, _mod(ctx), "shadowed_mod")
        if not dry and (gone := [p.name for p in (*retired, *shadowed) if not p.exists()]):
            with suppress(OSError): _modops().drop_modlist_entries(ctx, gone)
            if (shad_keys := {p.name.casefold() for p in shadowed if not p.exists()}) and getattr(ctx, "catalogue", None) and Path(ctx.catalogue).is_file() and Path(ctx.catalogue).resolve() != (_modops().ROOT / "config" / "modlist-catalog.json").resolve():
                with suppress(OSError, ValueError):
                    raw = read_json(ctx.catalogue)
                    for row in raw.get("entries", ()):
                        if isinstance(row, dict) and str(row.get("name", "")).casefold() in shad_keys:
                            row["enabled"], row["exclude_reason"] = False, "100% shadowed in VFS"
                            row.pop("tier", None)
                    _modops().write_catalogue(ctx.catalogue, raw)
    unknown = []
    if entries is not None and any(f and Path(f).is_dir() for f in (ctx.downloads, getattr(ctx, "download_cache", None))):
        m, seen_rm = _modops(), {r["path"] for r in state.removed}
        with suppress(OSError, ValueError, KeyError, TypeError):
            spent, unknown = m.archive_victims(ctx, entries)
            arcs = [q for arc in ([a for a, _ in spent] if dry else m.record_spent(ctx, spent)) for q in (arc, arc.with_name(arc.name + ".meta")) if q.is_file()]
            for p in [*arcs, *m.stale_partials(ctx)]:
                if str(p) not in seen_rm: drop([p], p.parent, "archive")
        for root in filter(None, (ctx.downloads, getattr(ctx, "download_cache", None))): drop([p for p in (root / m.QUARANTINE_DIR).glob("*") if p.is_file() and p.name != "quarantine.json" and stamp - _mtime(p) > 7 * 86400], root / m.QUARANTINE_DIR, "quarantine")
        drop(sorted(ctx.catalogue.parent.glob(ctx.catalogue.name + ".backup-2*"), key=lambda p: p.name, reverse=True)[3:], ctx.catalogue.parent, "catalogue_backup")
    orphans = _attempt(lambda: {"mods": [p.name for p in _modops()._prune_plan(ctx, entries, False)[1]["mods"]], "archives": [{"name": p.name, "bytes": p.stat().st_size} for p in unknown]} if entries is not None else {"mods": [], "archives": []}, {"mods": [], "archives": []}, Exception)
    report = {"schema": LEAN_SCHEMA, "dry_run": dry, "removed_files": state.files, "removed_bytes": state.bytes, "removed": state.removed, "failed": state.failed, "kept": state.kept, "orphans_reported": orphans, "overwrite_quarantine": cleaned}
    if ctx.profile_dir.is_dir() and not dry:
        with suppress(OSError): _modops().write_json(ctx.profile_dir / "modops-lean.json", report)
    freed = Counter()
    for row in state.removed: freed[Path(row["path"]).drive.upper() or "/"] += row["bytes"]
    print(f"[lean] {'可以釋放' if dry else '已釋放'}空間：" + ("、".join(f"{d} {n / 2**30:.2f} GB" for d, n in sorted(freed.items())) or "沒有多餘的檔案") + (f"（{state.files} 個檔案）" if state.files else "") + (f"；保留 {n / 2**30:.2f} GB 已無法再下載的壓縮檔" if (n := getattr(ctx, "_last_copies", 0)) else ""))
    if orphans["mods"] or orphans["archives"]: print(f"[lean] 只回報、不刪除：{len(orphans['mods'])} 個來源不明的模組資料夾、{len(orphans['archives'])} 個來源不明的壓縮檔（{sum(a['bytes'] for a in orphans['archives']) / 2**30:.2f} GB）")
    return report
def face_coverage(produced, esp_name, mods_dir, mods_lowest_first, game_data=None, plugin_names=None, output_mod=None, implicit=None):
    esp = _named(Path(produced).rglob("*.esp"), esp_name)
    model = FaceModel(mods_dir, mods_lowest_first, game_data, plugin_names, esp, esp_name, produced, output_mod, implicit=implicit)
    result, with_output = {"on": {}, "off": {}, "overrides": len(model.out_rows), "head_candidates": [], "tint_only": 0, "overridden_later": 0, "new_mismatches": [], "inherited_tint": [], "left_to_face_forward": []}, {}
    for on in (True, False):
        counts = {}
        for key in sorted(model.out_rows):
            verdict, win, row, plugin, _src, geom, diff = model.assess(key, on)
            if on:
                with_output[key] = (verdict, win, row, diff, geom)
                if win is not None and win != model.own: result["overridden_later"] += 1
                if verdict == "mismatch":
                    if diff & HEAD_FIELDS: result["head_candidates"].append({"edid": row["edid"], "form": f"{key[0]}:{key[1]}", "winner": win, "facegen": f"{plugin} ({'/'.join(geom[:2])})", "fields": sorted(diff)})
                    else: result["tint_only"] += 1
            elif with_output[key][0] == "mismatch" and verdict != "mismatch":
                _, owin, orow, odiff, ogeom = with_output[key]
                inherited = odiff == {"TINT"} and owin == model.own and any((rec := r.get(key)) is not None and "TINT" not in face_diff(rec, orow, model.tables) for n, r in model.records.items() if n != model.own)
                result["inherited_tint" if inherited else "new_mismatches"].append({"edid": orow["edid"], "form": f"{key[0]}:{key[1]}", "winner": owin, "fields": sorted(odiff), "without": verdict, "better_without": owin == model.own and ogeom[0] != "output"})
            counts[verdict] = counts.get(verdict, 0) + 1
        result["on" if on else "off"] = counts
    if (later := [m for m in result["new_mismatches"] if m["winner"] != model.own]):
        repairable = {f"{k[0]}:{k[1]}" for k, _, s, _ in __import__("modops_faceforward").detect(model) if s}
        result["left_to_face_forward"] = [m for m in later if m["form"] in repairable]
        result["new_mismatches"] = [m for m in result["new_mismatches"] if m not in result["left_to_face_forward"]]
    result["regression"] = bool(result["new_mismatches"])
    return result
def assess_output(produced, log_text, esp_name=ESP_NAME, context=None):
    produced, verdict = Path(produced), {"complete": False, "problems": [], "overrides": 0, "facegen": 0, "facegen_missing": 0, "failed_plugins": [], "failed_masters": []}
    if (esp := _named(produced.rglob("*.esp"), esp_name)) is None: return {**verdict, "problems": ["MERGED_PLUGIN_MISSING"]}
    try: masters, npcs, _ = read_plugin(esp)
    except READ_ERRORS as exc: return {**verdict, "problems": ["MERGED_PLUGIN_UNREADABLE: " + type(exc).__name__]}
    failed = {m.group(1).strip().casefold() for m in FAILED_RE.finditer(log_text or "")}
    verdict.update(overrides=len(npcs), failed_plugins=sorted(failed), failed_masters=(fm := sorted(m for m in masters if m.casefold() in failed)))
    if fm: verdict["problems"].append("ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: " + ", ".join(fm))
    if failed:
        wanted = {((masters[f >> 24] if (f >> 24) < len(masters) else esp.name).casefold(), f"{f & 0xFFFFFF:08x}") for f in npcs}
        missing = wanted - facegen_keys(produced)
        verdict.update(facegen=len(wanted) - len(missing), facegen_missing=len(missing))
        if missing and not fm: verdict["problems"].append(f"FACEGEN_MISSING: {len(missing)} of {len(wanted)} overridden NPCs while analysis failed for " + ", ".join(sorted(failed)))
    if context:
        try:
            verdict["face_coverage"] = cover = face_coverage(produced, esp.name, context["mods_dir"], context["mods_lowest_first"], context.get("game_data"), context.get("plugin_names"), context.get("output_mod"), context.get("implicit_plugins"))
            if cover["regression"]:
                new = cover["new_mismatches"]
                verdict["problems"].append(f"FACE_COVERAGE_REGRESSION: the output adds face/facegen mismatches on {len(new)} NPC(s): " + ", ".join(f"{m['edid']} {m['form']} ({'/'.join(m['fields'])})" for m in new[:10]) + f"{', ...' if len(new) > 10 else ''} ({cover['on'].get('mismatch', 0)} with it, {cover['off'].get('mismatch', 0)} without)")
        except (OSError, ValueError, struct.error, ImportError) as exc: verdict["problems"].append("FACE_COVERAGE_UNREADABLE: " + type(exc).__name__)
    verdict["complete"] = not verdict["problems"]
    return verdict
def drop_npcs(esp, keys):
    names, start = _npc_header(esp)
    data, out, gone = Path(esp).read_bytes(), [], 0
    head, pos = bytearray(data[:start]), start
    while pos < len(data):
        end, group = pos + _u32(data, pos + 4), data[pos:pos + _u32(data, pos + 4)]
        if group[8:12] == b"NPC_":
            kept, at = [], pos + 24
            while at < end:
                form, stop = _u32(data, at + 12), at + 24 + _u32(data, at + 4)
                if (_origin(names, form), f"{form & 0xFFFFFF:08x}") in keys: gone += 1
                else: kept.append(data[at:stop])
                at = stop
            group = pack_grup(b"NPC_", b"".join(kept))
        out.append(group)
        pos = end
    if head[24:28] == b"HEDR": struct.pack_into("<I", head, 34, max(0, _u32(head, 34) - gone))
    atomic_replace_bytes(esp, bytes(head) + b"".join(out))
    return gone
def assess_and_trim(produced, log_text, context):
    verdict = assess_output(produced, log_text, context=context)
    if not (worse := {tuple(m["form"].split(":")) for m in (verdict.get("face_coverage") or {}).get("new_mismatches", ()) if m["better_without"]}): return verdict
    print(f"[autogen] easynpc: {drop_npcs(_named(Path(produced).rglob('*.esp'), ESP_NAME), worse)} NPC(s) look right only without it and were left out")
    return {**assess_output(produced, log_text, context=context), "left_out": sorted(":".join(k) for k in worse)}
def compat_summary(report):
    c = report["counts"]
    line = f"[compat] runtime {report['runtime']}: " + ", ".join(f"{k}={c[k]}" for k in ("FITS", "FITS_UNVERIFIED", "DOES_NOT_FIT", "UNVERIFIED_UNREADABLE")) + f"; UNREADABLE paths={report['unreadable_count']}; duplicate DLLs={len(report['duplicates'])}; version drift={sum(bool(m['version_drift']) for m in report['mods'])}"
    return line + (f"\n[compat] intentional_dll_overrides: " + "; ".join(f"{i['dll']}: {i['winner']} overrides " + ", ".join(n for n in i["providers"] if n != i["winner"]) for i in overrides) if (overrides := report.get("intentional_dll_overrides", [])) else "")
def _markdown(report):
    cell = lambda v: str(v if v is not None else "-").replace("|", "\\|").replace("\n", " ")
    lines = [f"# Compatibility: {report['profile']}", "", _shim("modops_compat").summary(report), "", "Highest MO2 priority first. FITS is artifact evidence, not a gameplay or save-safety approval.", "Version drift is advisory: package and DLL versions may intentionally differ.", "", "| Priority | Mod | Source | Catalogue / file version | Installed evidence | Artifacts | Verdict / reason |", "|---|---|---|---|---|---|---|"]
    for row in report["mods"]:
        inst, arts = "; ".join(v["source"] + "=" + v["version"] for v in row["installed_versions"]) or "unknown", "; ".join(f"{a.get('dll', a.get('name', a['kind']))}: {a['status']}" + (" (shadowed)" if not a.get("effective", True) else "") + (f" [file {a['file_version']}]" if a.get("file_version") else "") for a in row["artifacts"])
        vals = (row["priority"], row["name"], row["source_kind"], f"{row['catalogue_version']} / {row['catalogue_file_version']}", inst, arts, row["verdict"] + ": " + row["reason"] + ("; VERSION_DRIFT" if row["version_drift"] else ""))
        lines.append("| " + " | ".join(cell(v) for v in vals) + " |")
    if report["duplicates"]: lines.extend(["", "## Duplicate DLL providers", "", *(f"- {d['dll']}: winner {d['winner']}; providers {', '.join(d['providers'])}" for d in report["duplicates"])])
    if report["disabled"]: lines.extend(["", "Quarantined: " + ", ".join(report["disabled"])])
    return "\n".join(lines) + "\n"
def dr_summary(report):
    nav = report["navmesh"]
    return f"[deleted] {report['status']}: winning deleted navmeshes {len(nav['winning_deleted'])} (official {len(nav['official_winning_deleted'])}, overridden {len(nav['overridden_deleted'])}); winning deleted references {report['udr']['winning']}, persistent {len(report['udr']['winning_persistent'])}; blocking: {', '.join(sorted({r['plugin'] for r in report['blocking']})) or 'none'}; load-order cache {report['cache']['load_order']}"
def texture_summary(report): return "[textures] purple {purple_count}, degraded {degraded_count}, unreachable {unreachable_count} (report modops-textures.json); {status}; scanned {scanned_meshes} winners".format(**report)
def purple_gate(report):
    rows = report.get("rows") if isinstance(report, dict) else None
    bad_row = isinstance(rows, list) and any(isinstance(r, dict) and r.get("reason") == "ARCHIVE_OR_PATH_UNVERIFIED" for r in rows)
    if not isinstance(rows, list) or report.get("status") != "COMPLETE" or report.get("archive_unverified") or bad_row:
        return {"status": "UNVERIFIED", "purple_outside_allowlist": None, "pgpatcher_purple": None, "dyndolod_purple": None, "mods": {}}
    mods = dict(sorted(Counter(str(r.get("mod", "")) for r in rows if isinstance(r, dict) and r.get("severity") == "PURPLE").items()))
    pg = sum(n for m, n in mods.items() if "pgpatcher" in m.casefold())
    dyn = sum(n for m, n in mods.items() if "dyndolod output" in m.casefold())
    total = sum(mods.values())
    return {
        "status": "FAIL" if total else "PASS", "purple_outside_allowlist": total,
        "pgpatcher_purple": pg, "dyndolod_purple": dyn, "mods": mods,
    }
def gate_line(gate):
    if gate["status"] == "UNVERIFIED": return "[textures] GATE purple outside allowlist UNVERIFIED (scan incomplete)"
    if gate["status"] == "PASS": return "[textures] GATE purple outside allowlist 0 PASS"
    top = ", ".join(f"{m} {n}" for m, n in sorted(gate["mods"].items(), key=lambda kv: (-kv[1], kv[0]))[:5])
    return f"[textures] GATE purple outside allowlist {gate['purple_outside_allowlist']} FAIL (PGPatcher Output {gate['pgpatcher_purple']}; top: {top}); review before sign-off"
def pgpatcher_purple_signature(profile_dir):
    report = read_json_or(Path(profile_dir) / "modops-textures.json", None)
    if not isinstance(report, dict) or not isinstance(rows := report.get("rows"), list) or report.get("status") != "COMPLETE": return None
    meshes = sorted(str(r.get("mesh", "")).casefold() for r in rows if isinstance(r, dict) and r.get("severity") == "PURPLE" and "pgpatcher" in str(r.get("mod", "")).casefold())
    return sha256_bytes("\n".join(meshes + [PGPATCHER_RERUN_TOKEN]).encode("utf-8")) if meshes else None
