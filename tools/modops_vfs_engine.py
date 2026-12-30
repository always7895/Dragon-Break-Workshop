import concurrent.futures, datetime as dt, marshal, mmap
from contextlib import contextmanager
from pathlib import PureWindowsPath
from modops_shared import use_shared, parse_ess_masters as _ess_masters
from modops_win32 import mft_change_time_ns
use_shared(globals(), 'vfs_rx')
def _shim(name): return __import__(name)  # Late-bound seams: shims own the names tests patch, so the engine resolves them through the shim module at call time.
def long_path(path):
    s = _pabs(path)
    return s if not_nt() or lle(s, 240) or s.startswith("\\\\?\\") else ("\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s)
READ_ERRORS = (OSError, ValueError, _SE)  # PluginError and ArchiveUnverified are ValueErrors.
_READ_Z = (*READ_ERRORS, _zerr)
def _attempt(action, default=None, errors=OSError):
    try: return action()
    except errors: return default
_up = _upf
_pk = _spk
def _mod(ctx, *p): return m2(ctx).joinpath("mods", *p)
def _ow(ctx): return m2(ctx, "overwrite")
_ul = uniq
_low = ncf
def _pf(ctx, *p): return pf(ctx).joinpath(*p)
def _origin(names, form): return names[min(form >> 24, len(names) - 1)]
def _u16(data, at=0): return _up("<H", data, at)[0]
def _u32(data, at=0): return _up("<I", data, at)[0]
def _folded(names): return cfs(names)
def _slash_key(path): return slcf(str(path))
def _ranks(names): return {cf(n): i for i, n in enumerate(names)}
def _named(paths, name): return nx((p for p in paths if _low(p) == cf(name)))
def _real(path): return Path(os.path.realpath(path))
def _real_dirs(root): return (p for p in root.iterdir() if isd(p) and not is_link(p))
def _lz4_decode(data, expected):
    if data.startswith(b"\x04\x22\x4d\x18"):
        ban(lne((out := lz4_decompress_frame(data, max_size=expected)), expected), "BSA expanded size mismatch")
        return out
    return lz4_decompress_block(data, expected, exact=True)
def _inflate(data, limit):  # None: cut short, longer than limit, or followed by other bytes
    out = (z := _zobj()).decompress(data, limit + 1)  # no flush(): it ignores the limit
    return out if z.eof and lle(out, limit) and not z.unused_data and not z.unconsumed_tail else None
MAX_MEMBER = 128 << 20
MAX_INDEX = 1_000_000  # SSE v105 / Oldrim v104 BSA and BA2 readers (offset + packed size bounded by the archive stat size).
class ArchiveUnverified(ValueError): pass
def _au(c, m): ban(c, m, ArchiveUnverified)
class BSAInventory(list):
    def __init__(self, rows, remainder):
        super().__init__(rows)
        self.remainder = remainder
def _read(file, at, size, total):
    _au(size < 0 or at < 0 or at + size > total or size > MAX_MEMBER, "archive range invalid or oversized")
    file.seek(at)
    _au(lne(raw := file.read(size), size), "archive read incomplete")
    return raw
def _matches(raw, name):
    try:
        ansi = _rc(_resc(enc_u(name)), _RI)
        wide = _rc(_resc(name.encode("utf-16le")), _RI)
    except UnicodeError as exc: raise ArchiveUnverified("unverifiable filename encoding") from exc
    return bool(ansi.search(raw) or wide.search(raw))
def _member(file, at, size, total, compressed, bsa=False, embedded=False, version=104):
    data = _read(file, at, size, total)
    if embedded:
        _au(not data or llt(data, 1 + data[0]), "truncated embedded BSA filename")
        data = data[1 + data[0]:]
    if not compressed: return data
    expected = None
    if bsa:
        _au(llt(data, 4), "compressed BSA member lacks length")
        _au((expected := _u32(data)) > MAX_MEMBER, "compressed BSA member too large")
        data = data[4:]
    try:
        if bsa and version == 105: return _lz4_decode(data, expected)
        _au((unpacked := _inflate(data, MAX_MEMBER)) is None, "incomplete compressed member")
    except (ValueError, _zerr) as exc: raise ArchiveUnverified("script/DLL compressed payload unverified") from exc
    _au(lgt(unpacked, MAX_MEMBER) or (expected is not None and lne(unpacked, expected)), "compressed member length mismatch")
    return unpacked
def bsa_member_data(file, entry, total): return _member(file, entry["offset"], (packed := entry["length"]) & 0x3fffffff, total,
        bool(entry["flags"] & 4) ^ bool(packed & 0x40000000), True, bool(entry["flags"] & 0x100), entry["version"])
def _bsa_name(raw):
    try: return dec_u(raw)
    except UnicodeDecodeError: return _attempt(lambda: raw.decode("cp1252"), dec_l(raw), UnicodeDecodeError)
_QII = struct.Struct("<QII").unpack_from
_4SIII = struct.Struct("<4sIII").unpack_from
_BSA_MEMO, _TES4_MEMO, _COUNT_MEMO, _REC_MEMO, _MODAL_MEMO = (StatMemo(cap, copy_on_return=False) if i in (0, 4) else StatMemo(cap, copy_on_return=False, racy_window_ns=0, small_sha_bytes=0) for i, cap in enumerate(_QT2000))
def _memo(cache, path, compute, cap=8192): return cache.get_or_compute(path, lambda _p: compute())
def bsa_inventory(path):
    path = Path(path)
    def _parse():
        total = fsz(path)
        with path.open("rb") as file:
            magic, version, offset, flags, folders, count, _, name_bytes, _ = _upk("<4s8I", _read(file, 0, 36, total))
            _au(magic != b"BSA\x00" or version not in _QT1060 or flags & 3 != 3 or folders > MAX_INDEX or count > MAX_INDEX,
                "unsupported BSA header/name flags")
            _au(name_bytes > MAX_MEMBER, "BSA file-name table too large")
            ftable = _read(file, offset, folders * (rec_sz := 24 if version == 105 else 16), total)
            _au(sum((counts := [_u32(ftable, i * rec_sz + 8) for i in range(folders)])) != count, "BSA folder/file counts disagree")
            pos = offset + folders * rec_sz
            entries = []
            for number in counts:
                _au((length := _read(file, pos, 1, total)[0]) > 254, "BSA folder-name length invalid")
                directory = _bsa_name(_read(file, (_c0 := pos + 1), length, total).rstrip(b"\0"))
                recs = _read(file, _c0 + length, number * 16, total)
                pos = _c0 + length + number * 16
                for i in range(number):
                    _h, plen, loc = _QII(recs, i * 16)
                    _au(loc + (plen & 0x3fffffff) > total, "BSA member out of bounds")
                    ap(entries, directory, plen, loc)
            raw_names = _read(file, pos, name_bytes, total)
            names = []
            cursor = 0
            for index in range(count):
                _au((term := raw_names.find(b"\0", cursor)) <= cursor, f"BSA filename table truncated or empty at member {index}")
                names.append(raw_names[cursor:term])
                cursor = term + 1
            return BSAInventory([mkd('name length offset flags version', sl((folder + "/" if folder else "") + _bsa_name(name)),
                    length, loc, flags, version) for name, (folder, length, loc) in zip(names, entries)], raw_names[cursor:])
    return _memo(_BSA_MEMO, path, _parse, 4096)
def archive_reference(path, plugin_name):
    try:
        total = fsz(path := Path(path))
        with path.open("rb") as file:
            if (magic := file.read(4)) == b"BSA\x00":
                if _matches((inv := bsa_inventory(file.name)).remainder, plugin_name): return "ARCHIVE_FILENAME_REFERENCE"
                for entry in inv:
                    if _matches(entry["name"].encode("utf-8", "replace"), plugin_name): return "ARCHIVE_FILENAME_REFERENCE"
                    if cf_end(entry["name"], _QT12):
                        try: data = bsa_member_data(file, entry, total)
                        except ArchiveUnverified: return "ARCHIVE_SCRIPT_DLL_REFERENCE"
                        if _matches(data, plugin_name): return "ARCHIVE_SCRIPT_DLL_REFERENCE"
                return
            if magic == b"BTDX":
                magic, version, kind, count, names_at = _upk("<4sI4sIQ", _read(file, 0, 24, total))
                _au(magic != b"BTDX" or kind != b"GNRL" or not 1 <= version <= 8 or count > MAX_INDEX, "unsupported BA2 header/version/type")
                recs = _read(file, 24, count * 36, total)
                at = names_at
                for i in range(count):
                    _au(not 0 < (length := _u16(_read(file, at, 2, total))) < 2048, "BA2 filename invalid")
                    raw = _read(file, at + 2, length, total)
                    at += 2 + length
                    if _matches(raw, plugin_name): return "ARCHIVE_FILENAME_REFERENCE"
                    if cf_end(dec_r(raw), _QT12):
                        offset, (packed, unpacked) = u64(recs, i * 36 + 16), _up("<II", recs, i * 36 + 24)
                        _au(unpacked > MAX_MEMBER, "BA2 script/DLL too large")
                        _au(lne(data := _member(file, offset, packed or unpacked, total, bool(packed)), unpacked), "BA2 unpacked size mismatch")
                        if _matches(data, plugin_name): return "ARCHIVE_SCRIPT_DLL_REFERENCE"
                return
            raise ArchiveUnverified("unknown archive signature")
    except (ArchiveUnverified, OSError, ValueError, _SE): return "ARCHIVE_UNVERIFIED"
SAVE_MAGIC = b"TESV_SAVEGAME"
class SaveFormatError(ValueError): pass
def _linked(path): return _attempt(lambda: is_link(path), True)
class Cursor:
    error = SaveFormatError
    short = "truncated save field"
    def __init__(self, buffer):
        self.data = buffer
        self.pos = 0
    def take(self, size):
        if size < 0 or llt(self.data, self.pos + size): raise self.error(self.short)
        self.pos += size
        return self.data[self.pos - size:self.pos]
    def number(self, fmt): return _upk(fmt, self.take(struct.calcsize(fmt)))[0]
    def wstring(self, *, header=False):
        _sv((length := self.number("<H")) > MAX_NAME, "oversized save wstring")
        raw = self.take(length)
        _sv(not header and (not raw or b"\0" in raw), "invalid save plugin/name wstring")
        if header:
            try: return raw.decode("utf-8")
            except UnicodeDecodeError: return raw.decode("cp1252", "replace")
        return raw.decode("cp1252", "strict")
def _sv(cond, msg): ban(cond, msg, SaveFormatError)
def _unverified_save(): return {"verified": False, "full": [], "light": []}
_PARSE_Z = tuple(e for e in _READ_Z if not issubclass(e, OSError))
@lru_cache(maxsize=4096)
def _inspect_save_cached(path, mtime_ns, size, change_ns):
    try:
        r = _ess_masters(path, strict_v12=True)
        pap = None
        if (raw := rbytes(path)).startswith(SAVE_MAGIC) and lge(raw, 17) and lge(raw, he := 17 + _u32(raw, 13)):
            w, ht = _up("<II", raw, he - (10 if (v12 := r["version"] >= 12) else 8))
            if lge(raw, bo := he + w * ht * (4 if v12 else 3)):
                comp = r["compression"]
                if v12 and comp in {1, 2}:
                    if lge(raw, bo + 8):
                        ul, cl = _up("<II", raw, bo)
                        _sv(lne(pk := raw[bo + 8:bo + 8 + cl], cl), "truncated save body")
                        _sv(lne(body := _zdec(pk) if comp == 1 else lz4_decompress_block(pk, ul, exact=True), ul), "save body length mismatch")
                    else: body = b""
                else:
                    _sv(v12 and comp != 0, f"unsupported save compression {comp}")
                    body = raw[bo:]
                if lge(body, 5):
                    _sv(llt(body, (fp := 5 + _u32(body, 1))), "truncated save plugin info")
                    if lgt(body, fp) and (lgt(body, fp + 4) or any(body[fp:])):
                        _sv(llt(body, fp + 100), "truncated FileLocationTable")
                        if any((flt := _up("<25I", body, fp))[:10]):
                            _sv(flt[5] < bo, "FileLocationTable g3 out of bounds")
                            g3 = flt[5] - bo
                            _sv(flt[0] and (flt[0] < flt[5] or flt[0] - bo > len(body)), "FileLocationTable formIDArray out of bounds")
                            lim = flt[0] - bo if flt[0] else len(body)
                            _sv(not fp + 100 <= g3 <= lim, "FileLocationTable g3 out of bounds")
                            o = g3
                            ts = "truncated save table"
                            for idx in range(flt[8] + 1):
                                if idx == flt[8] and o == lim: break
                                _sv(o + 8 > lim, ts)
                                dt, dl = _up("<II", body, o)
                                _sv((ne := (o := o + 8) + dl) > lim, ts)
                                if dt == 1001 and pap is None:
                                    _sv(dl < 4, ts)
                                    pv, p = _u16(body, o), o + 2
                                    def _u4():
                                        nonlocal p
                                        _sv(p + 4 > ne, ts)
                                        p += 4
                                        return _u32(body, p - 4)
                                    if s32 := (pv >= 6): sc = _u4()
                                    else:
                                        sc, p = _u16(body, p), p + 2
                                        if s32 := (sc == 0xFFFF): sc = _u4()
                                    for _ in range(sc): _sv(p + 2 > ne or (p := p + 2 + _u16(body, p)) > ne, ts)
                                    ix = 4 if s32 else 2
                                    for _ in range(ns := _u4()): _sv(p + 2 * ix + 4 > ne or (p := p + 2 * ix + 4 + _u32(body, p + 2 * ix) * 2 * ix) > ne, ts)
                                    _sv((p := (ni := _u4()) * ((ez := 8 if v12 else 4) + ix + 8) + p) > ne or (p := _u4() * (ez + ix) + p) > ne, ts)
                                    for _ in range(_u4()): _sv(p + ez + 1 > ne or (p := p + ez + 5 + (ix if vin(body, p + ez, (1, 11)) else 0)) > ne, ts)
                                    _u4()
                                    _sv((p := (act := _u4()) * (ez + 1) + p) > ne, ts)
                                    pap = mk('version strings scripts instances active_scripts suspended_stacks', pv, sc, ns, ni, act, None)
                                o = ne
        return mk("verified full light version form_version compression papyrus", True, *gv(r, "full light version form_version compression"), pap)
    except _PARSE_Z: return _unverified_save()
def save_details(path):
    try:
        st = (p := Path(path)).stat()
        res = _inspect_save_cached(str(p.resolve()), st.st_mtime_ns, st.st_size, mft_change_time_ns(p) or st.st_ctime_ns)
        return {**res, "full": list(res["full"]), "light": list(res["light"]),
                **({"papyrus": {**pp}} if is_dict(pp := res.get("papyrus")) else {})}
    except _E_OV: return _unverified_save()
def parse_skse_cosave(data):
    _sv((n := len(data)) < 20, "truncated SKSE cosave header")
    magic, fv, sv, rv, npl = _up("<4sIIII", data, 0)
    _sv(magic != b"SKSE", f"invalid SKSE cosave magic: {magic!r}")
    o = 20
    tc = 0
    for _ in range(npl):
        _sv(o + 12 > n, "truncated SKSE plugin header")
        _, nc, plen = _up("<III", data, o)
        _sv((o := o + 12) + plen > n, "truncated SKSE plugin payload")
        acc = 0
        for _ in range(nc):
            _sv(acc + 12 > plen or (acc := acc + 12 + _u32(data, o + acc + 8)) > plen, "truncated SKSE chunk")
        _sv(acc != plen, "SKSE plugin length mismatch")
        o += plen
        tc += nc
    _sv(o != n, "trailing SKSE cosave bytes")
    return mk("ok format_version skse_version runtime_version plugins chunks", True, fv, sv, rv, npl, tc)
def save_roots(ctx, *, all_profiles=False):
    roots = [ini_p(ctx, "Saves"), _pf(ctx, "saves")]
    ban(_linked(pf(ctx)), 'MO2 profile directory linked; save inventory unverified', OSError)
    if all_profiles:
        ban(nisd((profiles := m2(ctx, 'profiles'))) or _linked(profiles), 'MO2 profiles inventory missing or unsafe', OSError)
        for p in sdir(profiles):
            ban(_linked(p), 'MO2 profile symlink inventory is unverified', OSError)
            if isd(p): roots.append(p / "saves")
    return lvals({cf(r.absolute()): r for r in roots})
def _recursive_ini_saves(root):
    files = []
    unknown = []
    for cur, dirs, filenames in os.walk(root, topdown=True, followlinks=False,
            onerror=lambda e: unknown.append('SAVE_DIRECTORY_UNVERIFIED: {} ({})'.format(e.filename or root, ename(e)))):
        for name in list(dirs):
            if _linked(child := Path(cur, name)):
                unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {child}")
                dirs.remove(name)
        files.extend(Path(cur, n) for n in filenames if cf_end(n, ".ess"))
    return sorted(files), unknown
class PluginError(ValueError): pass
def _pe(c, m): ban(c, m, PluginError)
def profile_mods(profile): return [(s[1:].strip(), veq(s, 0, "+")) for s in read_modlist_lines(profile) if s[1:].strip()]
def ordered_mods(profile): return [n for n, on in reversed(profile_mods(profile)) if on]
def iter_subrecords(source, end=None, *, wanted=None):
    if (buffered := isinstance(source, _T_BAM)):
        buf = memoryview(source) if isinstance(source, bytearray) else source
        pos = 0
        end = len(source) if end is None else end
        limit = min(end, len(buf))
    else:
        pos = source.tell()
        if end is None:
            source.seek(0, 2)
            end = source.tell()
            source.seek(pos)
        limit = end
    def read_at(at, n, msg):
        _pe(at + n > limit, msg)
        if buffered: return buf[at:at + n]
        source.seek(at)
        _pe(lne(raw := source.read(n), n), msg)
        return raw
    big = None
    while pos < end:
        kind, count = _up("<4sH", read_at(pos, 6, f"truncated subrecord header at offset {pos}"))
        if kind == b"XXXX":
            _pe(count != 4 or big is not None, f"malformed XXXX at offset {pos}")
            big = _u32(read_at(pos + 6, 4, f"truncated XXXX at offset {pos}"))
            pos += 10
            continue
        if big is not None: count, big = big, None
        _pe((nxt := pos + 6 + count) > end, f"subrecord payload exceeds containing record at offset {pos}")
        if wanted is None or kind in wanted: yield kind, bytes(read_at(pos + 6, count, f"truncated subrecord payload at offset {pos}"))
        pos = nxt
    _pe(big is not None, f"dangling XXXX at offset {pos}")
_BUF_T = (bytes, bytearray, memoryview, mmap.mmap)
def read_tes4(stream, size):
    hdr = stream[:24] if (buf := isinstance(stream, _BUF_T)) else (stream.seek(0), stream.read(24))[1]
    _pe(size < 24 or lne(hdr, 24) or hdr[:4] != b"TES4", "plugin does not start with TES4")
    count, flags = _up("<II", hdr, 4)
    _pe((end := 24 + count) > size, "TES4 header exceeds file")
    _pe(buf and llt(stream, end), "truncated TES4 header")
    out = mkd('masters raw_masters flags start version records record_form_version', [], [], flags, end, None, None, _u16(hdr, 20))
    for kind, payload in iter_subrecords(stream[24:end] if buf else stream, count if buf else end, wanted={b"MAST", b"HEDR"}):
        if kind == b"MAST":
            vapp(out, "raw_masters", payload)
            vapp(out, "masters", _bsa_name(payload.rstrip(b"\0")))
        elif lge(payload, 8): out["version"], out["records"] = _up("<fI", payload)
    return out
@contextmanager
def _plugin(path):
    with (path := Path(path)).open("rb") as f: yield f, (size := fsz(path)), read_tes4(f, size)
@contextmanager
def _plugin_buf(path):
    with (path := Path(path)).open("rb") as f:
        size = fsz(path)
        try: mm = rd_mmap(f) if size > 0 else None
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
def iter_records(stream, size, pos, *, top=None, with_grup=False):
    buffered = isinstance(stream, _BUF_T)
    stack = [(size, None, False)]
    dial_pos = None
    while stack:
        boundary, prev_dial, in_persist = stack[-1]
        if pos == boundary:
            stack.pop()
            dial_pos = prev_dial
            continue
        _pe(pos + 24 > boundary, f"truncated GRUP/record header at offset {pos}")
        hdr, off = (stream, pos) if buffered else (_raw_slice(stream, pos, pos + 24), 0)
        _pe(not buffered and lne(hdr, 24), f"truncated GRUP/record header at offset {pos}")
        kind, count, flags, form_id = _4SIII(hdr, off)
        if kind == b"GRUP":
            _pe(count < 24 or (end := pos + count) > boundary, f"bad GRUP size at offset {pos}")
            _pe(lgt(stack, MAX_GROUP_DEPTH), 'GRUP nesting exceeds {} at offset {}'.format(MAX_GROUP_DEPTH, pos))
            if top is not None and form_id == 0 and hdr[off + 8:off + 12] not in top:
                pos = end
                continue
            ap(stack, end, dial_pos, in_persist or form_id == 8)
            pos += 24
            continue
        _pe((end := pos + 24 + count) > boundary, f"record extends outside containing GRUP at offset {pos}")
        if kind == b"DIAL": dial_pos = pos
        yield (pos, kind, flags, form_id, end, dial_pos, in_persist) if with_grup else (pos, kind, flags, form_id, end, dial_pos)
        pos = end
def resolve_formid(form_id, masters, own):
    if not form_id: return
    obj = form_id & 16777215
    if lgt(masters, (idx := form_id >> 24 & 255)): return cfk(masters, idx), obj
    if leq(masters, idx): return cf(own), obj
    raise PluginError(f"unresolved FormID master index {idx}")
def decompress_record(body, max_size=128 << 20):
    _pe(llt(body, 4), "compressed record lacks declared unpacked size")
    _pe((declared := _u32(body)) > max_size, f"unreasonable decompressed record size {declared}")
    inflated = (z := _zobj()).decompress(body[4:], declared + 1)
    _pe(not z.eof or z.unused_data or lne(inflated, declared), 'compressed record length mismatch declared={} actual={}'.format(declared, len(inflated)))
    return inflated
def _record_body(f, pos, end, flags):
    body = _raw_slice(f, pos + 24, end)
    return _attempt(lambda: decompress_record(body), None, (ValueError, _zerr)) if flags & COMPRESSED else body
def pack_subrecord(tag, payload):
    tag = tag.encode("latin-1") if is_text(tag) else tag
    return (b"XXXX" + _pk("<HI", 4, _c0) + tag + _pk("<H", 0) + payload) if (_c0 := len(payload)) > 0xffff else (tag + _pk("<H", _c0) + payload)
def pack_record(header, body, form_id=None): return header[:4] + _pk("<II", len(body), _u32(header, 8) & ~COMPRESSED) + (header[12:16] if form_id is None else _pk("<I", form_id)) + header[16:24] + body
def pack_grup(label, inner, group_type=0): return b"GRUP" + _pk("<I",
    24 + len(inner)) + (label.encode("latin-1") if is_text(label) else label) + _pk("<IHHHH", group_type, 0, 0, 0, 0) + inner
def stat_sha256(path, cache=None):
    try: info = (path := Path(path)).stat()
    except OSError: return
    stamp = [info.st_size, info.st_mtime_ns]
    key = str(path)
    if cache is not None and is_list(hit := cache.get(key)) and hit[:2] == stamp: return hit[2]
    digest = hash_file(path)
    if cache is not None: cache[key] = stamp + [digest]
    return digest
def _plugins_in(folder): return (p for p in folder.iterdir() if isf(p) and extl(p) in PLUGIN_EXTS)
def plugin_paths(mo2, game, enabled_mods):
    visible = {}
    for base, prov in ([(game / "Data", None)] if game is not None else []) + [(Path(mo2, "mods", n), n) for n in enabled_mods]:
        for p in sorted(_plugins_in(base)) if isd(base) else (): visible[_low(p)] = {"name": p.name, "path": p, "provider": prov}
    return visible
def is_master_plugin(name, path=None, cache=None):
    if cf(name).endswith(MASTER_SUFFIXES): return True
    if path is None: return False
    if cache is not None and (key := str(path)) in cache: return cache[key]
    flagged = False
    with suppress(OSError, _SE), Path(path).open("rb") as s:
        flagged = leq((head := s.read(24)), 24) and head[:4] == b"TES4" and bool(_u32(head, 8) & ESM_FLAG)
    if cache is not None: cache[str(path)] = flagged
    return flagged
def _plugin_masters(item): return _attempt(lambda: _tes4(item["path"])["masters"], [], (OSError, ValueError)) if item else []
def hoisted_plugins(names, visible, cache=None):
    visible = visible or {}
    listed = {cf(n): n for n in names}
    flags = {k: is_master_plugin(n, sub2(visible, k, "path") if k in visible else None, cache) for k, n in listed.items()}
    seen = set(stack := [k for k, v in flags.items() if v])
    hoisted = set()
    while stack:
        for ref in _plugin_masters(visible.get(stack.pop())):
            if (rk := cf(ref)) in listed and rk not in seen:
                seen.add(rk)
                stack.append(rk)
                if ng(flags, rk): hoisted.add(rk)
    return hoisted
def effective_load_order(names, visible=None, cache=None, implicit=BASE_PLUGINS):
    seen = set()
    visible = visible or {}
    names = [n for n in names if not ((k := cf(n)) in seen or seen.add(k))]
    present = {cf(n): n for n in names}
    pinned_keys = _folded(map(str, (pinned := [present[cf(n)] for n in implicit if cf(n) in present])))
    hoisted = hoisted_plugins(names, visible, cache)
    masters = []
    others = []
    for name in names:
        if (k := cf(name)) not in pinned_keys: (masters if k in hoisted or is_master_plugin(name, sub2(visible, k, "path") if k in visible else None,
            cache) else others).append(name)
    return pinned + masters + others
def read_plugin_list(path, *, active_only=False):
    if nisf(path := Path(path)): return []
    return [t.lstrip("*").strip() for line in profile_text(path).splitlines() if (t := line.strip()) and nsw(t, "#") and (not active_only
            or t.startswith("*"))]
def generator_owners(mods_dir, mods=None, generated=()):
    mods_dir = Path(mods_dir)
    gen_keys = _folded(map(str, generated))
    names = _shim("modops_conflicts").GENERATOR_PLUGIN_NAMES
    if mods is None: mods = _attempt(lambda: [p.name for p in mods_dir.iterdir() if isd(p)], [])
    owners = {}
    for mod in mods:
        folder = mods_dir / mod
        trusted = (receipt := nx((read_json_or(folder / rn, {}) for rn in GENERATOR_RECEIPTS if isf(folder / rn)))) is None and (cfin(mod,
                gen_keys) or cfeq(mod, "dyndolod output") or cf_start(mod, "dyndolod output - "))
        if receipt is None and not trusted: continue
        hashes = {cf(k): v for k, v in files.items()} if is_dict(files := (og(receipt, "files") if is_dict(receipt) else None)) else {}
        for item in _attempt(lambda: list(folder.iterdir()), []):
            if isf(item) and extcf(item) in PLUGIN_EXTS and not (trusted and _low(item) not in names): owners.setdefault(_low(item),
                {})[mod] = d if is_text(d := hashes.get(_low(item))) else None
    return owners
def is_foreign_generator_output(plugin, mod, owners):
    return False if (((key := cf(plugin)) not in _shim("modops_conflicts").GENERATOR_PLUGIN_NAMES and key not in owners) or mod is None) else cfnin(str(mod),
            cfs(gd(owners, key)))
COUNTED_TYPES = frozenset({b"REFR", b"ACHR", b"PGRE", b"PMIS", b"PHZD", b"PARW", b"PBAR", b"PBEA", b"PCON", b"PFLA"})
def verdict(total): return "FAIL" if total >= FAIL_THRESHOLD else "REPORT"
def active_plugins(profile_dir): return read_plugin_list(p, active_only=True) if (p := profile_dir / "plugins.txt").is_file() else None
def _index_locations(mo2, profile_dir, game_data):
    game = game_data.parent if game_data and _low(game_data) == "data" else None
    where = {}
    if game_data and game is None and isd(game_data): where.update({_low(p): (p, "<game Data>") for p in sorted(_plugins_in(game_data))})
    for k, item in plugin_paths(mo2, game, ordered_mods(profile_dir)).items(): where[k] = (item["path"], item["provider"] or "<game Data>")
    if (ow := mo2 / "overwrite").is_dir(): where.update({_low(p): (p, "overwrite") for p in _plugins_in(ow)})
    return where
def count_plugin(path):
    def _parse():
        with _plugin_buf(path) as (src, size, tes4):
            counted = [(dec_a(tag), bool(flags & PERSISTENT_FLAG) or persist)
                       for _pos, tag, flags, *_rest, persist in iter_records(src, size, tes4["start"], with_grup=True) if tag in COUNTED_TYPES]
        return dict(Counter(tag for tag, _ in counted)), dict(Counter(tag for tag, p in counted if not p)), tes4["flags"]
    return _memo(_COUNT_MEMO, path, _parse)
def count_refs(mo2, profile_dir, game_data=None, implicit=()):
    if (names := active_plugins(profile_dir)) is not None and implicit:
        names = cf_excl(implicit, _folded(names)) + names
    if names is None: return mkd('status error spec_count total top source plugins unreadable', "REPORT", "NO_PLUGINS_TXT", 0, 0, [], SOURCE, 0, [])
    seen = set()
    names = [n for n in names if not ((k := cf(n)) in seen or seen.add(k))]
    where = _index_locations(mo2, profile_dir, game_data)
    rows = []
    unreadable = []
    missing = []
    total = spec = 0
    present = [(n, *hit) for n in names if (hit := where.get(cf(n))) is not None or missing.append(n)]
    def _one(it):
        try: return (*it, count_plugin(it[1]), None)
        except _E_OV as exc: return (*it, None, _err(exc))
    for name, path, provider, counted, err in pmap(_one, present, 8):
        if err is not None:
            ap_d(unreadable, 'plugin error', name, err)
            continue
        everything, temporary, flags = counted
        contrib = 0 if ((esm := bool(flags & ESM_FLAG)) or extl(path) in _QT1061) else sum(temporary.values())
        total += sum(everything.values())
        spec += contrib
        rows.append(mkd('plugin provider count total temporary by_type esm esl', path.name, provider, contrib, sum(everything.values()),
                sum(temporary.values()), temporary, esm, bool(flags & ESL_FLAG)))
    return mkd('status spec_count spec_threshold total plugins top missing unreadable source label rule', verdict(spec), spec, FAIL_THRESHOLD, total,
            len(rows), sk((r for r in rows if r["count"]), lambda r: (-r["count"],
                            cfk(r, "plugin")))[
                                    :TOP_N], missing, unreadable, SOURCE,
                        "spec_count = temporary placed refs in plugins that are neither ESM-flagged nor .esl; total = every counted record "
                        "in all active plugins (context only). Neither is the runtime handle count.",
                        {"types": sorted(map(dec_a, COUNTED_TYPES)),
                        "spec": "temporary (0x400 off) in plugins without ESM flag 0x1 and not .esl", "top_ranks": "spec_count contribution per plugin"})
_VT = qa_table("vfs_tables")
_COMMON = _QT103
_ONLY = {k: tuple(v) for k, v in vit(_VT, "only")}
_EXTRA = {k: tuple(v) for k, v in vit(_VT, "extra")}
_NO_COMMON = frozenset(_VT["no_common"])
class Unrepairable(Exception): pass
def lstring_subrecords(rtype): return frozenset(_ONLY[rtype]) if rtype in _ONLY else frozenset() if rtype in _NO_COMMON else frozenset(_COMMON + gt(_EXTRA, rtype))
def table_kind(rtype,
        sub): return "dlstrings" if (sub == "DESC" and rtype != "LSCR") or (sub == "CNAM"
                and rtype in _QT1062) else "ilstrings" if rtype == "INFO" and sub == "NAM1" else "strings"
def _looks_inline4(payload):
    if lne(payload, 4) or vne(payload, 3, 0) or veq(payload, 0, 0): return False
    try: text = dec_u(payload[:3])
    except UnicodeDecodeError: return False
    return all(ch.isprintable() or ch in "\r\n\t" for ch in text) and any(ch.isalpha() for ch in text)
def _body(mm, pos, end, flags):
    raw = bytes(mm[pos + 24:end])
    if not flags & COMPRESSED: return raw
    ban(llt(raw, 4), f"compressed record too short at offset {pos}")
    return _zdec(raw[4:])
def open_plugin(path, handler):
    with Path(path).open("rb") as f:
        ban((size := f.seek(0, 2)) < 24, 'plugin smaller than TES4 record header', PluginError)
        f.seek(0)
        with rd_mmap(f) as mm: return handler(mm, size)
def _scan_bytes(buf, size):
    out = mkd('localized inline ids errors bad_ids', False, [], 0, [], [])
    loc = out["localized"] = bool((hdr := read_tes4(buf, size))["flags"] & LOCALIZED_FLAG)
    for pos, kind, flags, fid, end, _d in iter_records(buf, size, hdr["start"]):
        if not (wanted := lstring_subrecords(rtype := dec_l(kind)) if fid else ()): continue
        for sub, payload in iter_subrecords(_body(buf, pos, end, flags)):
            if (name := dec_l(sub)) in wanted and payload.rstrip(b"\0"):
                is_id = leq(payload, 4) and not _looks_inline4(payload)
                if loc and is_id: out["ids"] += 1
                elif loc: vapp(out, "inline", (rtype, fid, name, payload))
                elif is_id: vapp(out, "bad_ids", (rtype, fid, name, payload))
    return out
def ls_scan_plugin(path):
    try: return open_plugin(path, _scan_bytes)
    except _READ_Z as exc: return mkd('localized inline ids errors bad_ids', False, [], 0, [_err(exc)], [])
def classify(scan):
    return "error" if scan["errors"] else ("all_inline_localized" if nv(scan, "ids") else "inline_in_localized") if (scan["localized"] and scan["inline"]) else ("ids_in_nonlocalized" if nv(scan, "localized") and scan["bad_ids"] else "ok")
def string_spans(data, kind, *, unique_ids=False):
    ban(kind not in KINDS or llt(data, 8), "invalid strings kind/header")
    count, size = _up("<II", data)
    seen = set()
    ban(lne(data, (base := 8 + count * 8) + size), "strings directory/data size differs from file")
    for i in range(count):
        sid, offset = _up("<II", data, 8 + i * 8)
        start = ts = base + offset
        ban((unique_ids and sid in seen) or lle(data, start), "duplicate string ID or invalid offset")
        seen.add(sid)
        if kind == "strings": end = data.find(b"\0", start) + 1
        elif llt(data, start + 4): raise ValueError("truncated string length")
        else: ts, end = ts + 4, ts + 4 + _u32(data, start)
        ban(end <= ts or llt(data, end) or vne(data, end - 1, 0), "string exceeds data block or lacks terminator")
        yield sid, start, ts, end
def table_entries(data, kind): return [(sid, bytes(data[s:e])) for sid, s, _, e in string_spans(data, kind)]
def encode_entry(kind, text): return text + b"\0" if kind == "strings" else _pk("<I", len(text) + 1) + text + b"\0"
def build_table(rows):
    directory = bytearray()
    body = bytearray()
    for sid, raw in rows:
        directory += _pk("<II", sid, len(body))
        body += raw
    return _pk("<II", len(rows), len(body)) + bytes(directory) + bytes(body)
def entry_text(kind, raw): return raw[:-1] if kind == "strings" else raw[4:-1]
def _tes4_end(data):
    ban(data[:4] != b'TES4' or llt(data, 24), 'plugin does not start with TES4', PluginError)
    return 24 + _u32(data, 4)
def _rewrite_range(data, pos, end, decide):
    out = bytearray()
    while pos < end:
        ban(pos + 24 > end, f'truncated header at offset {pos}', PluginError)
        size = _u32(data, pos + 4)
        if (kind := data[pos:pos + 4]) == b"GRUP":
            ban(size < 24 or (stop := (pos + size)) > end, f'bad GRUP size at offset {pos}', PluginError)
            out += kind + _pk("<I", 24 + len((inner := _rewrite_range(data, pos + 24, stop, decide)))) + data[pos + 8:pos + 24] + inner
            pos = stop
            continue
        ban((stop := (pos + 24 + size)) > end, f'record extends outside its group at offset {pos}', PluginError)
        flags = _u32(data, pos + 8)
        new_body = None
        if wanted := lstring_subrecords((rtype := dec_l(kind))):
            parts = []
            changed = False
            for tag, payload in iter_subrecords(_body(data, pos, stop, flags)):
                if (rep := decide(rtype, name, payload) if (name := tag.decode("latin-1")) in wanted else None) is not None and rep != payload:
                    payload = rep
                    changed = True
                parts.append(pack_subrecord(tag, payload))
            if changed:
                new_body = b"".join(parts)
                if flags & COMPRESSED: new_body = _pk("<I", len(new_body)) + _zcmp(new_body)
        out += data[pos:stop] if new_body is None else kind + _pk("<I", len(new_body)) + data[pos + 8:pos + 24] + new_body
        pos = stop
    return bytes(out)
def clear_localized_flag(data):
    _tes4_end(data)
    return data[:8] + _pk("<I", _u32(data, 8) & ~LOCALIZED_FLAG) + data[12:]
def move_inline_to_tables(data, tables):
    tables = {k: list(gseq(tables, k)) for k in KINDS}
    used = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    next_id = 1 + max([0] + [sid for rows in tables.values() for sid, _ in rows])
    known = {}
    moved = [0]
    def decide(rtype, sub, payload):
        nonlocal next_id
        kind = table_kind(rtype, sub)
        if leq(payload, 4) and (_u32(payload) in used[kind] or not _looks_inline4(payload)): return
        if not (text := payload.split(b"\0", 1)[0]): return b"\0\0\0\0"
        if (kind, text) not in known:
            known[(kind, text)] = next_id
            vapp(tables, kind, (next_id, encode_entry(kind, text)))
            vadd(used, kind, next_id)
            next_id += 1
        moved[0] += 1
        return _pk("<I", known[(kind, text)])
    return bytes(data[:(start := _tes4_end(data))]) + _rewrite_range(data, start, len(data), decide), tables, moved[0]
def _iter_ids(data):
    found = []
    _rewrite_range(data, _tes4_end(data), len(data), lambda rt, sub,
            p: ap(found, table_kind(rt, sub), _u32(p)) if leq(p, 4) and any(p) and not _looks_inline4(p) else None)
    return found
def unresolved_ids(data, tables):
    index = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    return {(k, sid) for k, sid in _iter_ids(data) if sid not in gseq(index, k)}
def verify_plugin(data, tables=None, tolerated=frozenset()):
    if llt(data, 24): return ["PluginError: plugin smaller than TES4 record header"]
    try: scan = _scan_bytes(data, len(data))
    except _READ_Z as exc: return [_err(exc)]
    problems = list(scan["errors"])
    if scan["localized"] and scan["inline"]: problems.append(f"{vl(scan, 'inline')} inline lstring(s) remain in a localized plugin")
    if tables is not None and scan["localized"]: problems += ['unresolved {} ID {}'.format(kind, sid) for kind,
            sid in sorted(unresolved_ids(data, tables) - set(tolerated))][:1]
    return problems
ESP_NAME = "NPC Appearances Merged.esp"
FACE_SUBS = _QT47
FORMID_FACE_SUBS = frozenset(_QT46)
GAME_FACEGEN_DIRS = _QT45
BASE_GAME_PLUGINS = m_tup(cf, BASE_PLUGINS)
def read_plugin(path):
    with _plugin(path) as (f, size, tes4): rows = [(tag, fid) for _p, tag, _fl, fid, *_ in iter_records(f, size, tes4["start"])]
    return tes4["masters"], [fid for tag, fid in rows if tag == b"NPC_"], len(rows)
def localized_inline_npc_names(path):
    with _plugin(path) as (f, size, tes4):
        return 0 if not tes4["flags"] & 0x80 else sum(1 for pos, tag, flags, _fid, end, _d in iter_records(f, size, tes4["start"],
            top=(b"NPC_",)) if tag == b"NPC_" and (body := _record_body(f, pos, end,
            flags)) is not None for _s, p in iter_subrecords(body, wanted={b"FULL"}) if lne(p, 4))
def malformed_sources(mods_dir, failed_names):
    wanted = _folded(map(str, failed_names))
    found = {}
    for folder in _attempt(lambda: sorted(p for p in Path(mods_dir).iterdir() if isd(p)), []):
        for name in wanted:
            for cand in (folder / name, *(c for c in folder.glob("*") if _low(c) == name)):
                if (bad := _attempt(lambda: localized_inline_npc_names(cand) if isf(cand) else 0, 0, READ_ERRORS)):
                    push(found, name, (folder.name, bad))
                    break
    return found
def bsa_paths(path): return _attempt(lambda: {vlow(r, "name") for r in bsa_inventory(path)}, set(), READ_ERRORS)
def facegen_keys(root):
    root = Path(root)
    return {(m[1], m[2]) for p in grglob(root) if isf(p) and (sfx := extl(p)) in _QT1063 for rel in (bsa_paths(p) if sfx == ".bsa" else (relp(p,
            root),)) if (m := FACEGEOM_RE.match(sl(rel).lower()))}
def _origin_names(tes4, path): return cfl(tes4["masters"]) + [_low(Path(path))]
def _npc_header(path): return _origin_names(tes4 := _tes4(path), path), tes4["start"]
def _masters(path): return _npc_header(path)[0]
def _read_top(path, labels):
    with _plugin(path) as (f, size, tes4):
        names = _origin_names(tes4, path)
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=labels):
            if tag in labels and (body := _record_body(f, pos, end, flags)) is not None: yield names, tag, form, list(iter_subrecords(body))
def _ref(names, form): return '{}:{:06x}'.format(_origin(names, form), form & 0xFFFFFF)
def npc_records(path, wanted=None):
    rows = {}
    for names, _tag, form, subs in _read_top(path, (b"NPC_",)):
        key = (_origin(names, form), ('%08x' % (form & 0xFFFFFF)))
        if wanted is not None and key not in wanted: continue
        row = mkd('face rnam female templated edid', [], None, False, False, "")
        template = False
        for sub, payload in subs:
            if sub in FACE_SUBS: vapp(row, "face", (sub, enc_u(_ref(names, _u32(payload))) if sub in FORMID_FACE_SUBS and leq(payload, 4) else payload))
            elif sub == b"RNAM" and leq(payload, 4): row["rnam"] = _ref(names, _u32(payload))
            elif sub == b"ACBS" and lge(payload, 20): row["female"], row["templated"] = bool(_u32(payload) & 1), bool(_u16(payload, 18) & 1)
            elif sub == b"TPLT": template = True
            elif sub == b"EDID": row["edid"] = dec_l(payload.split(b"\0", 1)[0])
        upd_k(row, 'face templated', vt(row, "face"), row["templated"] and template)
        rows[key] = row
    return rows
class HeadTables:
    def __init__(self, plugins, order=()):
        upd_k(self.__dict__, 'plugins rank race_rank type_rank _loaded types defined races extras extra_rank edids',
              plugins, {n: i for i, n in enumerate(order)}, {}, {}, set(), {}, set(), {}, {}, {}, {})
    def _load(self, origin):
        if origin not in self._loaded:
            self._loaded.add(origin)
            if (path := self.plugins.get(origin)) is not None:
                rank = self.rank.get(origin, -1)
                with suppress(*READ_ERRORS):
                    for names, tag, form, subs in _read_top(path, _QT4087):
                        key = _ref(names, form)
                        if tag == b"HDPT":
                            self.defined.add(key)
                            if (named := dict(subs)).get(b"MODL", b"").strip(b"\0"): self.edids[key] = named.get(b"EDID", b"").rstrip(b"\0")
                            for sub, payload in subs:
                                if sub == b"PNAM" and leq(payload, 4) and rank >= self.type_rank.get(key, -1):
                                    self.types[key], self.type_rank[key] = _u32(payload), rank
                            ex = tuple(_ref(names, f) for sub, payload in subs if sub == b"HNAM" and leq(payload, 4) and (f := _u32(payload)))
                            if rank >= self.extra_rank.get(key, -1): self.extras[key], self.extra_rank[key] = ex, rank
                        elif tag == b"RACE":
                            heads = {0: [], 1: []}
                            inhead = False
                            sex = None
                            for sub, payload in subs:
                                if sub == b"NAM0": inhead = True
                                elif inhead and sub in _QT4086: sex = 0 if sub == b"MNAM" else 1
                                elif inhead and sex is not None and sub == b"HEAD" and leq(payload, 4): vapp(heads, sex, _ref(names, _u32(payload)))
                            if rank >= self.race_rank.get(key, -1): self.races[key], self.race_rank[key] = heads, rank
    def _loaded_for(self, ref):
        self._load(ref.split(":", 1)[0])
        return self
    def exists(self, ref): return ref in self._loaded_for(ref).defined
    def head_type(self, ref): return self._loaded_for(ref).types.get(ref)
    def extra_parts(self, ref): return gseq(self._loaded_for(ref).extras, ref)
    def race_defaults(self, race, female): return gl(gmap(self._loaded_for(race).races, race), 1 if female else 0) if race else []
    def effective_parts(self, row):
        have = smap(self.head_type, (parts := {dec_u(p) for t, p in row["face"] if t == b"PNAM"})) - {None}
        for d in self.race_defaults(row["rnam"], row["female"]):
            if (k := self.head_type(d)) is not None and k not in have:
                parts.add(d)
                have.add(k)
        todo = list(parts)
        while todo:
            todo.extend(e for e in self.extra_parts(todo.pop()) if e not in parts and not parts.add(e))
        return parts
    def shapes(self, row):
        return {(self.edids.get(p) or enc_u(p)).lower() for p in self.effective_parts(row) if p in self.edids or not self.exists(p)}
def face_diff(a, b, tables):
    for s in [x for r in (a, b) for x in ([r["rnam"]] if r["rnam"] else []) + [dec_u(p) for t, p in r["face"] if t == b"PNAM"]]: tables._loaded_for(s)
    diff = ({"RNAM"} if vne(a, "rnam", b["rnam"]) else set()) | ({"PNAM"} if tables.shapes(a) != tables.shapes(b) else set())
    def group(row):
        fields = {}
        layers = []
        for tag, payload in row["face"]:
            if tag == b"TINI": layers.append([payload])
            elif tag in _QT44 and layers: vapp(layers, -1, (tag, payload))
            elif tag not in _QT4085: push(fields, tag, payload)
        return fields, sorted(map(repr, layers))
    (fa, la), (fb, lb) = group(a), group(b)
    for tag in _QT43:
        if (x := gl(fa, tag)) != (y := gl(fb, tag)) and not (
            tag in _QT4084 and len(x) == len(y) == 1 and leq(x0 := x[0], len(y0 := y[0])) and not len(x0) % 4
            and max(abs(i - j) for i, j in zip(_upk('<%sf' % (len(x0) // 4), x0), _upk('<%sf' % (len(x0) // 4), y0))) < 0.01
        ): diff.add(dec_u(tag))
    return diff | ({"TINT"} if la != lb else set())
def _entries(folder, ext): return (e for e in os.scandir(folder) if isf(e) and cf_end(e.name, ext))
def _scan_loose(base, sub, ext):
    out = set()
    for folder in _attempt(lambda: lflt(isd, Path(base, sub).iterdir()), []):
        try: out.update((_low(folder), e.name[:8].lower()) for e in _entries(folder, ext) if leq(e.name, 8 + len(ext)))
        except OSError: pass
    return out
def _scan_bsa(path):
    geom = set()
    tint = set()
    for rel in bsa_paths(path):
        if (m := FACEGEOM_RE.match(rel)): geom.add((m[1], m[2]))
        elif (m := FACETINT_RE.match(rel)): tint.add((m[1], m[2]))
    return geom, tint
def _plugin_names(folder): return names(_entries(folder, PLUGIN_EXTS))
def _mods_with_plugins(mods_dir, mods):
    for rank, mod in enumerate(mods):
        try: yield rank, mod, Path(mods_dir, mod), _plugin_names(Path(mods_dir, mod))
        except OSError: pass
def plugin_files(mods_dir, mods_lowest_first, game_data):
    plugins = {}
    owner = {}
    if game_data and isd(game_data):
        for name in _plugin_names(game_data): plugins[cf(name)], owner[cf(name)] = Path(game_data, name), None
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    for _rank, mod, folder, names in _mods_with_plugins(mods_dir, mods_lowest_first):
        for name in names:
            if not is_foreign_generator_output(name, mod, owners): plugins[cf(name)], owner[cf(name)] = folder / name, mod
    return plugins, owner
def facegen_sources(mods_dir, mods_lowest_first, game_data, order):
    index = {"geom": {}, "tint": {}}
    position = {n: i for i, n in enumerate(order)}
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    winning_bsas = {}
    def put(kind, keys, prio, src):
        for k in keys: push(index[kind], k, (prio, src))
    for folder, mod, rank, src in (([(game_data, None, -1, ("game",))] if game_data and isd(game_data) else []) + [
        (folder, mod, rank, ("loose", mod)) for rank, mod, folder, _ in _mods_with_plugins(mods_dir, mods_lowest_first)
    ] + ([(ow, "overwrite", len(mods_lowest_first), _QT106)] if (ow := Path(mods_dir).with_name("overwrite")).is_dir() and not is_link(ow) else [])):
        for bsa in _attempt(lambda f=folder: sorted(map(ag('path'), _entries(f, ".bsa"))), []): winning_bsas[cf(_op_base(bsa))] = (bsa, mod)
        for kind, sub, ext in GAME_FACEGEN_DIRS: put(kind, _scan_loose(folder, sub, ext), (2, rank), src)
    active_stems = [(n, vlow(_pext(n), 0)) for n in order]
    for bsa_key, (bsa, mod) in winning_bsas.items():
        if mod is None:
            for kind, vals in zip(_QT107, _scan_bsa(bsa)): put(kind, vals, _QT42, ("game",))
        elif matches := [n for n, st in active_stems if ((ak := bsa_key.lower()) == st + ".bsa" or ak.startswith(st + " - ")) and not is_foreign_generator_output(n, mod, owners)]:
            best_n = max(matches, key=position.get)
            for kind, vals in zip(_QT107, _scan_bsa(bsa)): put(kind, vals, (1, position[best_n]), ("bsa", mod, best_n))
    return index
def output_facegen_split(root):
    root, loose = Path(root), {k: _scan_loose(Path(root), sub, ext) for k, sub, ext in GAME_FACEGEN_DIRS}
    bsa = lmap(_scan_bsa, root.rglob("*.bsa"))
    return loose["geom"], loose["tint"], set().union(*(g for g, _ in bsa)), set().union(*(t for _, t in bsa))
class FaceModel:
    def __init__(self, mods_dir, mods_lowest_first, game_data, plugin_names=None, esp=None, esp_name=ESP_NAME, produced=None, output_mod=None, wanted=None, implicit=None):
        implicit = nn(implicit, BASE_PLUGINS)
        own = cf(esp_name)
        plugs, owner = plugin_files(mods_dir, (mods := [m for m in mods_lowest_first if cfne(m,
                cf(output_mod or "") if esp is not None else "")]), game_data)
        if esp is not None: plugs.pop(own, None)
        if plugin_names is None: listed = sk(plugs, lambda n: (gok(owner, n), n))
        else:
            have = _folded((listed := [n for n in plugin_names if cfin(n, plugs) or cfeq(n, own)]))
            listed += [plugs[cf(n)].name for n in implicit if cf(n) in plugs and cf(n) not in have]
        if esp is not None and own not in _folded(listed): listed.append(esp_name)
        ord_ = cfl(effective_load_order(listed, {cf(n): {"path": plugs.get(cf(n), esp)} for n in listed}, implicit=implicit))
        out_rows = npc_records(esp) if esp is not None else {}
        recs = {own: out_rows} if esp is not None else {}
        masters = {}
        origins = {o for o, _ in w} if (w := set(out_rows) if (wanted is None and esp is not None) else wanted) is not None else None
        for name in ord_:
            if (path := plugs.get(name)) is None or (esp is not None and name == own): continue
            try:
                masters[name] = (names := _masters(path))[:-1]
                if (origins is None or (origins & set(names))) and (rows := npc_records(path, w)): recs[name] = rows
            except READ_ERRORS: continue
        if esp is not None: masters[own] = _masters(esp)[:-1]
        lg, lt, bg, bt = output_facegen_split(produced) if produced is not None else (set(), set(), set(), set())
        upd_k(self.__dict__, 'own mods_dir owner plugins order position index out_rows wanted records masters '
              'out_loose_geom out_loose_tint out_bsa_geom out_bsa_tint out_rank tables _dropped',
              own, Path(mods_dir), owner, plugs, ord_, {n: i for i, n in enumerate(ord_)},
              facegen_sources(mods_dir, mods, game_data, ord_), out_rows, w, recs, masters, lg, lt, bg, bt,
              next((i for i, m in enumerate(mods_lowest_first) if cfeq(m, cf(output_mod or ""))), len(mods_lowest_first)) - 0.5,
              HeadTables(dict(plugs, **({own: esp} if esp is not None else {})), ord_), None)
    def dropped_without_output(self):
        if self._dropped is None:
            gone = {self.own}
            while (add := {n for n, ms in self.masters.items() if n not in gone and any_in(ms, gone)}): gone |= add
            self._dropped = gone
        return self._dropped
    def _latest(self, key, accept): return nx((n for n in reversed(self.order) if accept(n) and key in gd(self.records, n)))
    def winner(self, key, on=True):
        gone = set() if on else self.dropped_without_output()
        return self._latest(key, lambda n: n not in gone)
    def provider(self, kind, key, on=True):
        best = max(gseq(self.index[kind], key), key=ig(0), default=None)
        if on and self.own in self.position:
            for found, prio in (((self.out_loose_geom if kind == "geom" else self.out_loose_tint), (2, self.out_rank)), ((self.out_bsa_geom if kind == "geom" else self.out_bsa_tint), (1, self.position[self.own]))):
                if key in found and (best is None or prio > best[0]): best = (prio, ("output",))
        return best
    def assess(self, key, on=True):
        if (win := self.winner(key, on)) is None: return "no_record", None, None, None, None, None, set()
        if (row := sub2(self.records, win, key))["templated"]: return "templated", win, row, None, None, None, set()
        if (geom := self.provider("geom", key, on)) is None: return "no_facegeom", win, row, None, None, None, set()
        plugin = (self.own if veq((_c0 := geom[1]), 0, 'output') else self._latest(key, BASE_GAME_PLUGINS.__contains__) if veq(_c0, 0, 'game')
                  else _c0[2] if veq(_c0, 0, 'bsa') and key in gd(self.records, _c0[2])
                  else self._latest(key, lambda n: geq(self.owner, n, _c0[1])))
        if plugin is None: plugin = key[0] if key in gd(self.records, key[0]) else None
        src = g2(self.records, plugin, key) if plugin else None
        return (("geom_no_tint", win, row, plugin, src, _c0, set()) if self.provider("tint", key, on) is None
                else ("source_unknown", win, row, plugin, None, _c0, set()) if src is None
                else (("mismatch" if (diff := face_diff(row, src, self.tables)) else "match"), win, row, plugin, src, _c0, diff))
def _modops(): return __import__("modops")
def _version4(text): return (parts := m_tup(int, text.split("."))) + (0,) * (4 - len(parts))
def _runtime(ctx, unreadable):
    try: observed = _modops().file_version(gm(ctx, "SkyrimSE.exe")) if ctx.game else "unknown"
    except OSError as exc:
        observed = "unknown"
        _ = _unreadable(unreadable, "<profile evidence>", ctx.game or ctx.profile_dir, exc)
    return observed, _version4(observed) if _QR108.fullmatch(observed) else None
def _unreadable(errors, mod, path, exc, scope="file"):
    art = mkd('kind mod name path status effective scope error reason', "filesystem", mod, pn_of(path), str(path), "UNREADABLE", True, scope,
            _err(exc), '{}: {}'.format(path, _err(exc)))
    if nany((veq(e, "mod", mod) and veq(e, "path", str(path)) for e in errors)): errors.append(art)
    return art
def _text(path, errors, mod="<profile evidence>"):
    try:
        path.stat()
        return rtext(path, "utf-8-sig")
    except FileNotFoundError: return ""
    except OSError as exc:
        _unreadable(errors, mod, path, exc)
        return ""
def _directory_files(folder, mod, scope, inventory, suffixes):
    try:
        if not stat.S_ISDIR(folder.stat().st_mode): return []
        vadd(inventory, "folders", folder)
        with os.scandir(folder) as scan: paths = sorted(p_ent(e) for e in scan if extcf(Path(e.name)) in suffixes)
    except FileNotFoundError: return []
    except OSError as exc:
        _unreadable(inventory["unreadable"], mod, folder, exc, scope)
        return
    files = []
    for path in paths:
        try:
            if stat.S_ISREG(path.stat().st_mode): files.append(path)
        except OSError as exc: _unreadable(inventory["unreadable"], mod, path, exc, scope + "_file")
    return files
def _inventory(ctx):
    errors = []
    profile = [(l[1:].strip(), veq(l, 0, "+")) for l in _text(_pf(ctx, "modlist.txt"), errors).splitlines() if l[:1] in _QT41 and l[1:].strip()]
    providers = [("<overwrite>", _ow(ctx))] + [(n, _mod(ctx, n)) for n, on in profile if on] + ([("<game Data>", gm(ctx, "Data"))] if ctx.game else [])
    res = mkd('skse plugins mod_plugins unreadable folders profile installed priority', defaultdict(list), {}, defaultdict(list), errors, set(),
            profile, {}, {m: i for i, (m, _) in enumerate(providers)})
    for mod, folder in providers:
        if (files := _directory_files(folder, mod, "provider", res, set(PLUGIN_EXTS))) is None: continue
        for p in files:
            sub2(res, "mod_plugins", cf(mod)).append(p)
            res["plugins"].setdefault(_low(p), {"name": p.name, "path": p, "provider": mod})
        for p in _directory_files(folder / 'SKSE/Plugins', mod, "skse", res, {".dll", ".bin"}) or []: ap(sub2(res, "skse", _low(p)), mod, p)
        if nsw(mod, "<"): res["installed"][cf(mod)] = _installed_versions(folder, errors)
    return res
def _winner_unknown(inventory, mod, name, skse=False):
    rank = sub2(inventory, "priority", mod)
    scopes = {"provider", "skse"} if skse else {"provider"}
    fscopes = {"skse_file"} if skse else {"provider_file"}
    return any(vget(inventory, "priority", e["mod"], -1) < rank and (vin(e, "scope", scopes) or (vin(e, "scope", fscopes) and cfeq(e["name"],
            cf(name)))) for e in inventory["unreadable"])
def _read_log(ctx, runtime, unreadable):
    res = mkd('path mtime runtime_matches events', str((path := ctx.ini / 'SKSE/skse64.log')), None, False, [])
    try: text, res["mtime"] = rtext(path, "utf-8-sig"), fmtime(path)
    except FileNotFoundError: return res
    except OSError as exc: return {**res, **_unreadable(unreadable, "<profile evidence>", path, exc)}
    if (launches := list(_QR109.finditer(text))): text = text[launches[-1].start():]
    current = None
    packed = _QR110.search((first := text.splitlines()[0] if text else ""))
    dotted = _QR111.search(text)
    upd_k(res, 'runtime_line runtime_matches', first if packed else (dotted.group(0) if dotted else ""), bool(runtime and (int(packed.group(1), 16) == ((runtime[0] << 24) | (runtime[1] << 16) | (runtime[2] << 4) | runtime[3]) if packed else dotted and _version4(dotted.group(1)) == runtime)))
    for line in text.splitlines():
        if (chk := _QR112.search(line)): current = chk[1].strip('" ')
        named = plug[1].strip('" ') if (plug := _QR113.search(line)) else None
        rejected = rx_b(_QR114, line.replace(named, "", 1) if named else line)
        if ((loaded := "loaded correctly" in cf(line)) or rejected) and (named or current): vapp(res, "events",
                {"plugin_path": named or current, "status": "LOADED" if loaded else "REJECTED", "line": line.strip()})
        if not chk: current = None
    return res
def dll_file_version(path):
    try:
        if fsz(path) > 128 * 1024 * 1024 or (data := path.read_bytes())[:2] != b"MZ": return ""
        if data[(pe := _u32(data, 0x3c)):pe + 4] != b"PE\0\0": return ""
        count = _u16(data, pe + 6)
        opt_size = _u16(data, pe + 20)
        if not (d_off := g0({0x20b: 112, 0x10b: 96}, _u16(data, (opt := pe + 24)))) or opt_size < d_off + 24 or not (rrva := _up("<II", data, opt + d_off
                + 16)[0]) or not (rsz := _up("<II", data, opt + d_off + 20)[0]): return ""
        from modops_stability import _rva_location
        base = (locate := lambda rva: _rva_location(data, rva, [(v, e, r, rs) for e, v, rs, r in (_up("<IIII", data, opt + opt_size + i * 40 + 8) for i in range(count))], _u32(data, opt + 60)))(rrva)
        def entries(rel):
            ban(rel + 16 > rsz, "resource directory out of bounds")
            named, ids = _up("<HH", data, base + rel + 12)
            ban(rel + 16 + (named + ids) * 8 > rsz, "resource entries out of bounds")
            return [_up("<II", data, base + rel + 16 + i * 8) for i in range(named + ids)]
        for root in [t for i, t in entries(0) if i == 16 and t & 0x80000000]:
            for _, nt in entries(root & 0x7fffffff):
                for _, leaf in (entries(nt & 0x7fffffff) if nt & 0x80000000 else ()):
                    if leaf & 0x80000000 or leaf + 16 > rsz: continue
                    rva, sz = _up("<II", data, base + leaf)
                    blk = data[locate(rva):locate(rva) + sz]
                    _c0 = len((key := "VS_VERSION_INFO\0".encode("utf-16-le")))
                    if llt(blk, 6 + _c0) or blk[6:6 + _c0] != key: continue
                    length, vsz, kind = _up("<HHH", blk)
                    val = (6 + _c0 + 3) & ~3
                    if kind == 0 and vsz >= 52 and lge(blk, length) and val + 52 <= length and veq(hdr := _up("<IIII", blk, val), 0, 0xfeef04bd):
                        return '{}.{}.{}.{}'.format(hdr[2] >> 16, hdr[2] & 65535, hdr[3] >> 16, hdr[3] & 65535)
    except PermissionError: raise
    except READ_ERRORS: pass
    return ""
def inspect_dlls(ctx, *, parser=None, inventory=None):
    from modops_stability import parse_skse_version
    inventory = _inventory(ctx) if inventory is None else inventory
    unreadable, (observed, runtime) = inventory["unreadable"], _runtime(ctx, inventory["unreadable"])
    log = _read_log(ctx, runtime, unreadable)
    records = []
    duplicates = []
    for key, providers in vit(inventory, "skse"):
        if new(key, ".dll"): continue
        winner = None if (uncertain := _winner_unknown(inventory, sub2(providers, 0, 0), key, True)) else sub2(providers, 0, 0)
        if lgt(providers, 1): ap_d(duplicates, 'dll providers winner', sub2(providers, 0, 1).name, [m for m, _ in providers], winner)
        for index, (mod, dll) in enumerate(providers):
            evidence = None
            file_version = ""
            effective = index == 0 and not uncertain
            try:
                obs = dll.stat()
                if mod in _QT40: ref = max(obs.st_mtime, obs.st_ctime, gaf(obs, "st_birthtime"))
                else:
                    try: ref = max(obs.st_mtime, fmtime(_mod(ctx, mod, ".modops-install.json")))
                    except FileNotFoundError: ref = obs.st_mtime
                file_version = dll_file_version(dll)
                header = parser(dll) if parser else parse_skse_version(dll, runtime=runtime)
                status = header.get("status", "HEADER_OK" if header.get("compatible") else "UNKNOWN")
                reason = gstr(header, "reason") or gstr(header, "status")
                if geq(header, "status", "UNREADABLE"): _unreadable(unreadable, mod, dll, PermissionError(reason), "skse_file")
                if status != "UNREADABLE" and effective and log["runtime_matches"] and vgt(log, "mtime", ref):
                    dcands = {_slash_key(dll), f"skse/plugins/{(db := _low(dll))}", f"data/skse/plugins/{db}",
                              *([_slash_key(gm(ctx, 'Data/SKSE/Plugins', dll.name))] if ctx.game else ())}
                    if matching := [e for e in log["events"] if _low(PureWindowsPath(lp := e["plugin_path"])) == db
                                    and ("/" not in (nm := _slash_key(lp).strip('"')) or nm in dcands)]:
                        decisive = [e for e in matching if nrx(_QR115, e["line"])]
                        evidence = decisive[-1] if (absent := header.get("skse_exports_absent")) and decisive else matching[-1]
                        status = "NON_PLUGIN" if absent and not decisive else evidence["status"]
                        reason = evidence["line"]
                if status != "UNREADABLE" and uncertain: status, reason = _QT116
            except PermissionError as exc:
                status = "UNREADABLE"
                reason = _unreadable(unreadable, mod, dll, exc, "skse_file")["reason"]
                header = None
            except READ_ERRORS as exc:
                status = "UNKNOWN"
                reason = str(exc)
                header = None
            if header is None: header = {"status": status, "compatible": None, "reason": reason}
            records.append(mkd('kind dll mod path source name status effective winner reason header log_evidence compatible file_version', "skse_dll",
                    dll.name, mod, str(dll), str(dll), header.get("name",
                            dll.stem), status, effective, winner, reason, header, evidence, status in _QT1064, file_version))
    return mkd('runtime dlls duplicates log unreadable unreadable_mods', observed, records, duplicates, log, unreadable,
            sorted({e["mod"] for e in unreadable if nsw(e["mod"], "<")}))
def _plugin_header(path):
    return mkd('flags masters form_version record_form_version', (tes4 := _tes4(path))["flags"], tes4["masters"],
            round(fv, 4) if (fv := tes4["version"]) is not None and math.isfinite(fv) else None, tes4["record_form_version"])
def _installed_versions(folder, unreadable):
    res = []
    if (text := _text(receipt := folder / ".modops-install.json", unreadable, folder.name)):
        try:
            if is_dict(rec := _jl(text)) and rec.get("version"): ap_d(res, 'source version path', "install_receipt", vs(rec, "version"), str(receipt))
        except ValueError: pass
    if (text := _text(meta := folder / "meta.ini", unreadable, folder.name)):
        cp = _CfgParser(interpolation=None, strict=False)
        try:
            cp.read_string(text)
            if (val := cp.get("General", "version", fallback="").strip()): ap_d(res, 'source version path', "meta.ini", val, str(meta))
        except (ValueError, _CfgErr): pass
    return res
def _drift(row):
    def norm(value):
        if not (m := _QR118.fullmatch(scf(str(value)))): return scf(str(value))
        parts = lmap(int, m[1].split("."))
        while lgt(parts, 1) and veq(parts, -1, 0): parts.pop()
        return tuple(parts)
    present = [(s, str(v)) for s, v in (
        ("catalogue.version", row["catalogue_version"]),
        *(gv(v, 'source version') for v in row["installed_versions"] if veq(v, "source", "install_receipt")),
    ) if v]  # DLL VS_FIXEDFILEINFO, meta.ini and file_version labels lag the author version: noise
    return [] if lle({norm(v) for _, v in present}, 1) else [{"source": s, "version": v} for s, v in present]
def _fixed_file_version(value): return _version4(value) if is_text(value) and _QR120.fullmatch(value) else None
def compat(ctx, entries=None, *, fix=False, snapshot_fn=None, write_reports=True, payload=None):
    unreadable = (inventory := _inventory(ctx))["unreadable"]
    if entries is None:
        text = _text(ctx.catalogue, unreadable)
        entries = [e for e in (_jl(text) if text else {"entries": []})["entries"] if gt1(e, "enabled")]
    selected = {cfn(e): e for e in entries if gt1(e, "enabled")}
    profile = inventory["profile"]
    enabled = [n for n, on in profile if on]
    priority = {cf(n): i for i, (n, _) in enumerate(profile)}
    enabled_keys = _folded(enabled)
    for name in enabled: selected.setdefault(cf(name), {"name": name, "kind": "uncatalogued"})
    intentional_overrides = []
    unexpected_duplicates = []
    for dup in (dll_report := inspect_dlls(ctx, inventory=inventory))["duplicates"]:
        wentry = selected.get(cf(winner)) if is_text(winner := dup.get("winner")) else None
        allowed = {cf(n) for n in deps if is_text(n)} if is_list((deps := gl(wentry, "dependencies") if wentry else [])) else set()
        losers = [n for n in dup["providers"] if n != winner]
        rows = [a for a in dll_report["dlls"] if cfeq(a["dll"], cfk(dup, "dll"))]
        loaded = nx((i for i in rows if veq(i, "mod", winner) and i["effective"] and veq(i, "status", "LOADED")))
        wver = _fixed_file_version(loaded.get("file_version")) if loaded else None
        lvers = [_fixed_file_version(i.get("file_version")) for i in rows if vin(i, "mod", losers)]
        if wentry and losers and all(cfin(n, allowed) for n in losers) and wver is not None and leq(lvers,
                len(losers)) and all(v is not None and wver >= v for v in lvers): intentional_overrides.append({**dup,
                        "reason": "declared update overrides base dependency", "winner_file_version": loaded["file_version"]})
        else: unexpected_duplicates.append(dup)
    dll_report["duplicates"] = unexpected_duplicates
    observed, runtime = _runtime(ctx, unreadable)
    by_mod = defaultdict(list)
    for a in dll_report["dlls"]: vapp(by_mod, cfk(a, "mod"), a)
    implicit = list(_modops().BASE_MASTERS)
    if ctx.game:
        data_names = smap(_low, sub2(inventory, "mod_plugins", "<game data>"))
        for line in _text(gm(ctx, "Skyrim.ccc"), unreadable).splitlines():
            if not (name := line.strip()) or name.startswith(_QT119): continue
            if cfin(name, data_names): implicit.append(name)
            else:
                for e in tuple(unreadable):
                    if veq(e, "mod", "<game Data>") and (veq(e, "scope", "provider") or (veq(e, "scope", "provider_file") and cfeq(e["name"],
                            cf(name)))): _unreadable(unreadable, "<profile evidence>", vp(e, "path"), PermissionError(e["error"]))
        implicit = _ul(map(cf, implicit))
    active = _folded((active_names := implicit + [l[1:].strip() for l in _text(_pf(ctx, "plugins.txt"),
            unreadable).splitlines() if l.startswith("*") and l[1:].strip()]))
    order = _ranks(implicit + cf_excl([l.strip() for l in order_text.splitlines() if l.strip() and nsw(l, "#")]
                                      if (order_text := _text(_pf(ctx, "loadorder.txt"), unreadable)) else active_names, _folded(implicit)))
    unresolved = any(vin(e, "scope", _QT38) for e in unreadable)
    from modops_stability import scan_formids
    for key, item in (visible := inventory["plugins"]).items():
        art = mkd('kind name path active effective status missing_masters late_masters', "plugin", (pp := item["path"]).name, str(pp), key in active,
                True, "UNKNOWN", [], [])
        try:
            pp.stat()
            art.update(info := _plugin_header(pp))
            if nv(art, "active"): upd_k(art, 'status reason', "INACTIVE", "plugin not active in plugins.txt")
            else:
                missing = [m for m in info["masters"] if cfnin(m, active) or (cfnin(m, visible) and not unresolved)]
                unverified = [m for m in info["masters"] if cfin(m, active) and cfnin(m, visible) and unresolved]
                upd_k(art, 'missing_masters late_masters unverified_masters', missing,
                        (late := [m for m in info["masters"] if m not in missing and m not in unverified and order.get(cf(m),
                        len(order)) >= order.get(key, -1)]), unverified)
                problems = ([] if not missing else ["missing active masters: " + jc(missing)]) + ([] if not late
                        else ["masters must load earlier: " + jc(late)]) + ([] if key in order else ["active plugin absent from loadorder.txt"])
                known_ver = (ver := info["form_version"]) is not None and runtime is not None
                if known_ver and (ver <= 0 or ver > (1.71 if runtime >= _QT39 else 1.70)):
                    problems.append('TES4 HEDR %s unsupported by installed runtime' % ver)
                art["light"] = light = extcf(pp) == ".esl" or bool(info["flags"] & 0x200)
                if light:
                    upd_k(art, 'esl_new_records esl_min_formid', (sc := scan_formids(pp))["new_records"],
                            (lower := 0 if runtime and runtime >= _QT39 and ver is not None and ver >= 1.71 else 0x800))
                    if vgt(sc, "new_records", 0x1000 - lower) or any(not lower <= n <= 0xfff for n in sc["new_ids"]):
                        problems.append("ESL new FormIDs exceed runtime/header light-plugin limits")
                upd_k(art, 'status reason', "PLUGIN_BAD" if problems else "PLUGIN_OK" if known_ver else "UNKNOWN",
                      "; ".join(problems) if problems else "masters/order and TES4/ESL checked" if known_ver else "TES4 HEDR/runtime unavailable")
                if unverified and not problems: upd_k(art, 'status reason', 'UNKNOWN', 'master provider unreadable: ' + jc(unverified))
        except PermissionError as exc: upd_k(art, 'status error reason', "UNREADABLE", _err(exc), str(exc))
        except READ_ERRORS as exc:
            if art["missing_masters"]: upd_k(art, 'status reason', "PLUGIN_BAD", "missing active masters: " + jc(art["missing_masters"]) + "; " + str(exc))
            else: art["reason"] = str(exc)
        if veq(art, 'status', 'UNREADABLE'): _unreadable(unreadable, item["provider"], pp, PermissionError(art["reason"]), "provider_file")
        elif _winner_unknown(inventory, item["provider"], key): upd_k(art, 'effective status reason', False, "UNKNOWN",
                "higher-priority provider unreadable; winning plugin unverified")
        vapp(by_mod, cfk(item, "provider"), art)
    a0 = addr_win[0] if (addr_win := gl((skse_files := inventory["skse"]), (addr_name := "versionlib-" + "-".join(map(str,
            runtime)) + ".bin" if runtime else ""))) else None
    addr_unc = _winner_unknown(inventory, a0[0], addr_name, True) if a0 else any(vin(e, "scope", _QT37) for e in unreadable)
    address = mkd('kind name status path winner reason', "address_library", addr_name or "unknown runtime",
            "UNKNOWN" if addr_unc or not runtime else "PRESENT" if a0 else "MISSING", str(a0[1]) if a0 else None,
            a0[0] if a0 and not addr_unc else None,
            "provider unreadable; runtime database unverified" if addr_unc else "winning runtime database present" if a0 else "runtime database not found")
    installed = {}
    for key, entry in selected.items():
        installed[key] = gl(inventory["installed"], key) if key in enabled_keys else _installed_versions(_mod(ctx, entry["name"]), unreadable)
        for p in sub2(inventory, "mod_plugins", key):
            if (winner := visible.get(_low(p))) and vne(winner, "path", p): vapp(by_mod, key,
                    mkd('kind name path status active effective winner reason', "plugin", p.name, str(p), "SHADOWED", False, False, winner["provider"],
                            "higher-priority provider wins"))
        if key in enabled_keys:
            for name in gl(entry, "plugins"):
                if cfin(name, active) and cfnin(name, visible): vapp(by_mod, key,
                        mkd('kind name status active effective reason', "plugin", name, "UNKNOWN", True, True, "active plugin file unavailable"))
            if any(any(cfeq(m, key) for m, _ in provs) for n,
                    provs in skse_files.items() if wraps(n, "versionlib-", ".bin")) or "address library" in key or any(veq(a, "kind",
                            "skse_dll") and a["effective"] and vget(a, "header", "address_library_independent") for a in by_mod[key]): vapp(by_mod, key,
                                    dict(address))
    for error in unreadable: vapp(by_mod, cfk(error, "mod"), error)
    shared_errors = by_mod["<profile evidence>"]
    mods = []
    def live(a): return gt1(a, "effective") and gt1(a, "active")
    for key, entry in selected.items():
        folder = _mod(ctx, entry["name"])
        denied = by_veq((artifacts := by_mod[key] + shared_errors), "status", "UNREADABLE")
        bad = [a for a in artifacts if live(a) and vin(a, "status", _QT36)]
        uncertain = [a for a in artifacts if veq(a, "status", "UNKNOWN") or (gt1(a, "effective") and vnin(a, "status", _QT35))]
        verdict, reason = (
            ("UNVERIFIED_UNREADABLE", "; ".join(dict.fromkeys(plki(denied, "reason")))) if denied
            else ("DOES_NOT_FIT", "; ".join('{}: {}'.format(a.get('dll', a.get('name', a['kind'])), a['reason']) for a in bad))
            if bad else _QT1065 if (key not in enabled_keys or folder not in inventory["folders"])
            else _QT1066 if not artifacts
            else ("FITS_UNVERIFIED", "; ".join(sorted(plks(uncertain, "status"))) or "all artifacts shadowed")
            if (uncertain or nany((gt1(a, "effective") for a in artifacts))) else _QT1067
        )
        mods.append({**(row := mkd('name source_kind catalogue_version catalogue_file_version installed_versions artifacts priority enabled verdict reason',
                entry["name"], entry.get("kind", "unknown"), gs(entry, "version"), gs(entry,
                        "file_version"), installed[key], artifacts, priority.get(key), key in enabled_keys, verdict, reason)), "version_drift": _drift(row)})
    mods.sort(key=lambda r: (vno(r, "priority"), nn(r["priority"], 0), cfn(r)))
    eligible = [
        r["name"] for r in mods
        if r["enabled"] and veq(r, "verdict", "DOES_NOT_FIT")
        and any(live(a) and (vin(a, "status", _QT_HB_REJ) or a.get("missing_masters")) for a in r["artifacts"])
    ]
    launch_blockers = [{"mod": r["name"], "plugin": gs(a, "name"), "reason": a.get("reason",
            "PLUGIN_BAD")} for r in mods if r["enabled"] for a in r["artifacts"] if veq(a, "status", "PLUGIN_BAD") and live(a)]
    for row in mods:
        if nv(row, "enabled"): continue
        marked = {cfk(sl(str(n)).rsplit("/", 1), -1) for n in gl(selected[cfn(row)], "runtime_incompatible_dlls") if is_text(n)}
        for a in row["artifacts"]:
            if geq(a, "kind", "skse_dll") and a.get("effective") and (cfin(a["dll"], marked) or vin(a, "status", _QT_HB_LEG)):
                ap_d(launch_blockers, 'mod plugin reason', row['name'], a['dll'],
                        'catalogue marks this DLL runtime-incompatible (RUNTIME_INCOMPATIBLE_DLL)' if cfin(a['dll'],
                        marked) else 'RUNTIME_INCOMPATIBLE_DLL: ' + a['reason'])
    result = mkd(
            'schema runtime profile mods counts duplicates intentional_dll_overrides launch_blockers dll_status_counts log address_library '
                'unreadable unreadable_count would_disable disabled snapshot external_artifacts', "modops.compat.v1", observed, ctx.profile, mods,
                    {s: cnt_veq(mods, "verdict", s) for s in _QT124}, dll_report["duplicates"], intentional_overrides, launch_blockers,
                        dict(Counter(a["status"] for a in dll_report["dlls"] if a["effective"])), dll_report["log"], address, unreadable,
                        len(unreadable), eligible, [], None, [a for k in _QT1068 for a in by_mod[k]])
    if payload is not None: result["payload"] = payload
    if fix and eligible: result["snapshot"], result["disabled"] = disable_mods(ctx, eligible, snapshot_fn=snapshot_fn), eligible
    if write_reports:
        for name in _QT34:
            try:
                if name.endswith(".json"): _modops().write_json(pf(ctx, name), result)
                else:
                    lines = [
                        f"# Compatibility: {ctx.profile}\n\n{compat_summary(result)}\n\n"
                        "Highest MO2 priority first. FITS is artifact evidence, not a gameplay or save-safety approval.\n"
                        "Version drift is advisory: package and DLL versions may intentionally differ.\n\n"
                        "| Priority | Mod | Source | Catalogue / file version | Installed evidence | Artifacts | Verdict / reason |\n"
                        "|---|---|---|---|---|---|---|",
                        *("| " + " | ".join(str(nn(v, "-")).replace("|", "\\|").replace("\n", " ") for v in (
                            row["priority"], row["name"], row["source_kind"],
                            '{} / {}'.format(row['catalogue_version'], row['catalogue_file_version']),
                            "; ".join(v["source"] + "=" + v["version"] for v in row["installed_versions"]) or "unknown",
                            "; ".join('{}: {}'.format(a.get('dll', a.get('name', a['kind'])), a['status'])
                                      + (" (shadowed)" if not gt1(a, "effective") else "")
                                      + (f" [file {a['file_version']}]" if a.get("file_version") else "") for a in row["artifacts"]),
                            row["verdict"] + ": " + row["reason"] + ("; VERSION_DRIFT" if row["version_drift"] else ""),
                        )) + " |" for row in mods),
                    ]
                    if unexpected_duplicates: lines += ["", "## Duplicate DLL providers", "",
                            *('- {}: winner {}; providers {}'.format(d['dll'], d['winner'], jc(d['providers'])) for d in unexpected_duplicates)]
                    if result["disabled"]: lines += ["", "Quarantined: " + jc(result["disabled"])]
                    _modops().write_text(pf(ctx, name), jn(lines) + "\n")
            except PermissionError as exc:
                push(result, "report_write_errors", str(exc))
                pfm('[compat] UNREADABLE report destination {}: {}', name, exc)
    return result
SEVERITY_ORDER = _VT["severity_order"]
DEGRADED_SUFFIXES = vt(_VT, "degraded_suffixes")
FACEGEOM_FOLDER_RE = FACEGEOM_RE
CONFIG_DIR = REPO_ROOT / "config"
def _allowed_texture_references():
    ban(ndict((data := read_json(CONFIG_DIR / "texture-qa-allowlist.json"))) or gne(data, "schema",
            "modops.texture-allowlist.v1") or nlist(data.get("entries")), "invalid texture QA allowlist schema")
    allowed = {}
    for item in data["entries"]:
        ban(ndict(item) or set(item) != {"mod", "mesh", "texture",
            "reason"} or any(ntext(item[k]) or not vstrip(item, k) for k in _QT301), "invalid texture QA allowlist record")
        ban(nsw((key := tuple(_slash_key(item[k]) for k in _QT33))[1], "meshes/") or new(key[1], ".nif") or nsw(key[2],
                "textures/") or new(key[2], ".dds") or any(p in _QT1069 for rel in key[1:]
                        for p in sp_s(rel)) or key in allowed, "unsafe or duplicate texture QA allowlist entry")
        allowed[key] = item["reason"]
    return allowed
def _texture_info(value):
    if new((raw := slcf((value.decode("cp1252", "replace") if is_by(value) else str(value)).strip().strip("\x00"))), ".dds") or "\x00" in raw or lgt(raw,
            1024): return
    parts = sp_s(raw)
    tails = [i + 1 for i, p in enumerate(parts[:-1]) if p == "data" and veq(parts, i + 1, "textures")]
    textures = [i for i, p in enumerate(parts) if p == "textures"]
    if tails: path = "/".join(parts[tails[-1]:])
    elif textures: path = "/".join(parts[textures[-1]:])
    elif _QR128.match(raw): return
    else: path = "textures/" + raw.lstrip("/")
    comps = sp_s(path)
    return None if lgt(path, 512) or llt(comps, 2) or vne(comps, 0, 'textures') or any_in(comps,
            _QT1069) or any((ord(c) < 32 or c == '�' for c in path)) else (path, bool(_QR128.match(raw) or amap(_QR129.fullmatch, parts) or tails
                    or (textures and vne(textures, -1, 0))))
def texture_slots(raw):
    found = {}
    if b"BSShaderTextureSet" in raw:
        table_no = 0
        for match in re.finditer(rb"[\x01-\x10]\x00\x00\x00", raw):
            count = raw[match.start()]
            offset = match.end()
            slots = []
            for idx in range(count):
                if llt(raw, offset + 4) or (length := _u32(raw, offset)) > 512 or llt(raw, offset + 4 + length): break
                val = raw[offset + 4:offset + 4 + length]
                offset += 4 + length
                if length:
                    if (info := _texture_info(val.rstrip(b"\x00"))) is None: break
                    ap_d(slots, 'path slot method texture_set absolute', info[0], idx, "NISTRING", table_no, info[1])
            else:
                for item in slots:
                    if (prev := found.get(item["path"])) is None or (veq(item, "slot", 0) and vne(prev, "slot", 0)): found[item["path"]] = item
                if slots: table_no += 1
    folded = raw.lower()
    end = 0
    while (dot := folded.find(b".dds", end)) >= 0:
        terminated = lgt(raw, (end := dot + 4)) and veq(raw, end, 0)
        for length in range(min(1024, end - 4), 3, -1):
            start = end - length
            try: declared = _u32(raw, start - 4)
            except _SE: continue
            if declared != length and not (terminated and declared == length + 1): continue
            if (b"/" not in (cand := raw[start:end]) and b"\\" not in cand) or any(c < 32 or c == 127 for c in cand): continue
            if (info := _texture_info(cand)) is not None:
                if (p := info[0]) not in found: found[p] = mkd('path slot method absolute', p, None, "LENGTH_PREFIXED", info[1])
                elif info[1]: found[p]["absolute"] = True
                break
    return [found[k] for k in sorted(found)]
NO_MODELS = frozenset(map(enc_u, _VT["no_models"]))
_DOT_NIF = _QT31
def _model_key(name): return _QR9051.sub(".nif", _rsub(r"[\\/]+", "/", name).lower().split("meshes/", 1)[-1].lstrip("/"))  # both weights of a body part count as one
def named_models(plugins, configs=()):
    found = set()
    grass = []
    sown = set()
    def collect(data, stop=rb"\x00", into=found.add):
        for m in _DOT_NIF.finditer(data): into(_model_key(_rsplit(stop, data[max(0, m.start() - 260):m.start()])[-1].decode("cp1252", "replace") + ".nif"))
    try:
        for path in plugins:
            with _plugin(path) as (f, size, head), rd_mmap(f) as data:
                pos = head["start"]
                names = [*map(str.casefold, head["masters"]), _low(Path(path))]
                def form(fid): return (_origin(names, fid), fid & 0xFFFFFF)
                while pos + 24 <= size:
                    tag, count, label = _up("<4sI4s", data, pos)
                    ban(tag != b'GRUP' or count < 24, f'no group at offset {pos}', PluginError)
                    end = pos + count
                    at = pos + 24
                    if (plain := label not in _QT4083) and label not in NO_MODELS: collect(data[at:end])
                    while label not in NO_MODELS and at + 24 <= end:
                        _, n, flags, fid = _up("<4sIII", data, at)
                        body = _zdec(data[at + 28:at + 24 + n]) if flags & 0x40000 else b"" if plain else data[at + 24:at + 24 + n]
                        if plain: collect(body)
                        elif label == b"GRAS": collect(body, into=lambda key, fid=form(fid): ap(grass, fid, key))
                        else: sown.update(form(_u32(ref)) for _, ref in iter_subrecords(body, wanted={b"GNAM"}))
                        at += 24 + n
                    pos = end
    except _E_OVSZ: return
    for path in configs:
        try: collect(rbytes(path), rb"[\x00-\x1f\"'=|,:;<>*?]")
        except OSError: pass
    return found | {key for fid, key in grass if fid in sown} if plugins else None
_MESH_SUBS_5 = frozenset(b"MODL MOD2 MOD3 MOD4 MOD5".split())
_MESH_ARMOR = {b"ARMA": {b"MOD2", b"MOD3"}, b"ARMO": {b"MOD2", b"MOD4"}}
_MESH_RECS = {**_MESH_ARMOR, **dict.fromkeys(b"STAT MSTT WEAP ACTI CONT FURN DOOR MISC ALCH INGR BOOK FLOR TREE GRAS PROJ LIGH HDPT".split(), _MESH_SUBS_5)}
def _missing_plugin_meshes(eff_order, plugin_files, plugin_owner, have, *, all_types=False):
    van = tuple(gseq(_VT, "vanilla_mesh_prefixes"))
    wanted = _MESH_RECS if all_types else _MESH_ARMOR
    refs = {}
    for pn in eff_order:
        if ((rel := cf(pn)) not in plugin_files or (ow := gs(plugin_owner, rel)) == "GAME_DATA"
                or rel in BASE_GAME_PLUGINS or _rm(r"^cc[a-z]{3}sse\d{3}-", rel)):
            continue
        try:
            with _plugin(plugin_files[rel]) as (f, size, head), rd_mmap(f) as mm:
                names = [*map(str.casefold, head["masters"]), rel]
                for pos, kind, flags, fid, end, _ in iter_records(mm, size, head["start"], top=frozenset(wanted)):
                    if not fid or flags & 0x1000: continue
                    fk = (kind, (_origin(names, fid), fid & 0xFFFFFF))
                    if flags & 0x20:
                        refs.pop(fk, None)
                        continue
                    with suppress(_SE, _zerr):
                        if flags & COMPRESSED and pos + 28 > end: continue
                        cur = {}
                        for tag, pay in iter_subrecords((_zdec(mm[pos + 28:end]) if flags & COMPRESSED else mm[pos + 24:end]), wanted=wanted[kind]):
                            raw = cf(_QR9055.sub("/", sl(pay.split(b"\0", 1)[0].decode("cp1252", "replace").strip())).lstrip("/"))
                            while "/./" in raw: raw = raw.replace("/./", "/")
                            if raw.startswith("./"): raw = raw[2:]
                            if raw.startswith("data/meshes/"): raw = raw[5:]
                            if raw.endswith(".nif"): cur[tag] = (ow, pn, raw if raw.startswith("meshes/") else "meshes/" + raw)
                            elif not raw: cur.pop(tag, None)
                        refs[fk] = cur
        except (OSError, ValueError, _SE): pass
    return _ul(((ow, pn, m) for slots in refs.values() for ow, pn, m in slots.values() if m and m not in have and nsw(m, van)))
def _facegen_not_loaded(mesh, owner_dir, memo):
    if not (m := FACEGEOM_FOLDER_RE.match(_slash_key(mesh))): return
    if (mkey := (str(owner_dir), plugin := m[1])) not in memo:
        memo[mkey] = None
        with suppress(*READ_ERRORS):
            if (found := _named((e for e in owner_dir.iterdir() if isf(e)), plugin)) is not None:
                memo[mkey] = {ident for origin, ident in npc_records(found) if origin == plugin}
    return None if vno(memo, mkey) or vin(m, 2, memo[mkey]) else "FACEGEN_NOT_LOADED"
def _budget(ctx, explicit):
    if (val := (nn(explicit, ga(ctx, 'textures_budget_seconds')))) is None:
        val = settings.get("textures_budget_seconds", DEFAULT_BUDGET_SECONDS) if is_dict((settings := read_json_or(Path(env("MODOPS_LOCAL_SETTINGS",
                _modops().ROOT / 'config/local-settings.json')), {}))) else DEFAULT_BUDGET_SECONDS
    ban(type(val) not in (int, float) or not 0 <= val <= 3600, "textures_budget_seconds must be within 0..3600")
    return float(val)
def _walk_files(folder, *, clock, deadline):  # os.walk(topdown) order over casefold-sorted names; DirEntry link/dir bits are cached by FindNextFile, so no per-file lstat.
    paths = []
    uncertain = []
    stack = [(folder, "")]
    if is_link(folder): return paths, [{"path": str(folder), "reason": "LINK_UNVERIFIED"}], False
    if nisd(folder): return paths, uncertain, False
    while stack:  # pre-order: a folder's own files, then each sorted subfolder in full
        if clock() >= deadline: return paths, uncertain, True
        cur, prefix = stack.pop()
        try:
            with os.scandir(cur) as it: entries = sk(it, lambda e: _low(e))
        except OSError as exc:
            ap_d(uncertain, 'path reason', str(exc.filename or cur), "DIRECTORY_UNREADABLE")
            continue
        dirs = []
        files = []
        for e in entries:
            if (lnk := e.is_symlink() or (hasattr(e, "is_junction") and e.is_junction())) and isd(e): ap_d(uncertain, 'path reason', e.path, "LINK_UNVERIFIED")
            else: ap(dirs if not lnk and isd_ns(e) else files, e, lnk)
        for e, lnk in files:
            if clock() >= deadline: return paths, uncertain, True
            if lnk: ap_d(uncertain, 'path reason', e.path, "LINK_UNVERIFIED")
            else: ap(paths, prefix + _low(e), p_ent(e))
        stack.extend((p_ent(e), '{}{}/'.format(prefix, _low(e))) for e, _ in reversed(dirs))
    return paths, uncertain, False
def texture_qa(ctx, entries, *, budget_seconds=None, changed_mods=(), progress_every=5000, clock=None, cache_path=None):
    allowed_refs = _allowed_texture_references()
    budget = _budget(ctx, budget_seconds)
    deadline = (start_time := (now := clock or time.monotonic)()) + budget
    ban(ga(ctx, "game") is None, "game root unavailable for texture QA")
    live = [e for e in entries if is_dict(e) and gt1(e, "enabled")]
    selected = {cf(e["name"]): e for e in live}
    if (rows := profile_mods((profile := pf(ctx)))):
        order = [sub2(selected, cf(n), "name") for n, en in rows if en and cfin(n, selected)]
        seen = {cf(n) for n, _ in rows}
        order.extend(e["name"] for e in live if cfnin(e["name"], seen))
    else: order = plk(sk(selected.values(), lambda x: (-gi0(x, "priority"), cf(x["name"]))), "name")
    ban(lne(_folded(order), len(order)), "duplicate active mesh provider")
    priority = _ranks(order)
    changed = _folded(map(str, changed_mods))
    if (plugins := profile / "plugins.txt").is_file():
        try: enabled_plugins = _folded(read_plugin_list(plugins, active_only=True))
        except _E_OU as exc: raise ValueError("active plugin list unreadable: " + ename(exc)) from exc
    else: enabled_plugins = {cf(p) for e in live for p in gseq(e, "plugins")}
    if cache_path is None and isinstance(ctx, _modops().Context) and not gaf(ctx, "dry"): cache_path = profile / "modops-textures-cache.json"
    cached = {}
    if is_dict(pl_ := read_json_or((cache_file := Path(cache_path) if cache_path is not None else profile / "modops-textures-cache.json"), {})) and geq(pl_,
            "schema", TEXTURE_CACHE_SCHEMA) and geq(pl_, "parser_version", PARSER_VERSION):
        if geq(pl_, "storage", "marshal"):
            try:
                sc_, vr_, pk_ = marshal.loads(_zdec(cache_file.with_suffix(".marshal").read_bytes()))
                if sc_ == TEXTURE_CACHE_SCHEMA and vr_ == PARSER_VERSION and is_dict(pk_):
                    cached = {k: [{'path': p, 'slot': sl, 'method': 'NISTRING' if m else 'LENGTH_PREFIXED',
                                   **({'texture_set': ts} if ts >= 0 else {}), 'absolute': bool(ab)} for p, sl, m, ts, ab in rows]
                              for k, rows in pk_.items()}
            except (OSError, ValueError, TypeError, EOFError, _zerr): pass
        elif gt_d(pl_, "items"): cached = pl_["items"]
    updated_cache = dict(cached)
    used_cache_keys = set()
    cache_dirty = False
    face_ids = {}
    result = {
        "schema": "modops.textures.v2", "status": "COMPLETE", "limit_seconds": budget,
        **dict.fromkeys((
            "scanned_meshes", "winner_count", "loser_count", "cache_hits", "cache_misses",
            *(k + "_count" for k in _QT132),
        ), 0),
        "mods_not_reached": [], "rows": [], "archive_unverified": [],
        "detection_limit": "BSShaderTextureSet NiString slots when validated, otherwise uint32-length-prefixed DDS strings",
    }
    def timeout_result(extra_probs=None):
        result["status"] = "PARTIAL_TIME_LIMIT"
        if extra_probs is not None: result["archive_unverified"] = extra_probs
        upd_k(result, 'mods_not_reached elapsed_seconds', list(order), g_sec(now, start_time))
        return result
    mod_root = _mod(ctx)
    sources = [("GAME_DATA", gm(ctx, "Data"))] + [(n, mod_root / n) for n in reversed(order)] + [("OVERWRITE", _ow(ctx))]
    loose = {}
    vanilla = set()
    winners = {}
    source_meshes = {}
    archives = {}
    uncertain = []
    plugin_files = {}
    plugin_owner = {}
    configs = {}
    named = []
    all_active_plugins = enabled_plugins | cfs((imp := _implicit(ctx)))
    for label, folder in sources:
        if now() >= deadline: return timeout_result()
        items, errs, timed_out = _walk_files(folder, clock=now, deadline=deadline)
        uncertain.extend(errs)
        is_gd = label == "GAME_DATA"
        for rel, file in items:
            if (_c0 := rel.endswith)(_QT30): archives[rel] = (label, file)
            if _c0(_QT29) and "/" not in rel and (is_gd or rel in all_active_plugins):
                plugin_files[rel] = file
                plugin_owner[rel] = label
            if rel.startswith("skse/plugins/") and _c0(_QT28): configs[rel] = file
            if _c0(_QT26):
                loose[rel] = label
                if is_gd: vanilla.add(rel)
            if rel.startswith("meshes/") and _c0(".nif") and not is_gd:
                push(source_meshes, rel, label)
                if rel in winners: result["loser_count"] += 1
                winners[rel] = (label, file)
        if timed_out: return timeout_result()
    result["winner_count"] = len(winners)
    def generated_owner(name):
        return e["generated_output"] is True if (e := selected.get(cf(name))) is not None and "generated_output" in e else any_in(_QT27,
                cf(name))
    eff_order = effective_load_order(_ul(imp + (read_plugin_list(plugins, active_only=True) if isf(plugins) else [p for e in live for p in gseq(e,
            "plugins")])), {k: {"path": p} for k, p in plugin_files.items()}, implicit=imp)
    p_stems = [(stcf(p), i) for p, i in {cf(p): i for i, p in enumerate(eff_order)}.items()]
    archive_resources = set()
    ext_archive_resources = set()
    vanilla_archives = set()
    archive_problems = []
    archive_owner = {}
    owner_rank = {}
    for label, archive in sk(archives.values(), lambda i: cf(i[1])):
        if now() >= deadline: return timeout_result(archive_problems)
        if extcf(archive) == ".ba2":
            ap_d(archive_problems, 'path reason', str(archive), "BA2_UNVERIFIED")
            continue
        stem = stemcf(archive)
        matched = [idx for s, idx in p_stems if stem == s or stem.startswith(s + " - ")]
        if label != "GAME_DATA" and not matched: continue
        bsa_score = (max(matched, default=-1), 0 if label == "GAME_DATA" else 1,
                     -(1 << 31 if label == "GAME_DATA" else priority.get(cf(label), 1 << 30)))
        try:
            for member in bsa_inventory(archive):
                if now() >= deadline: return timeout_result(archive_problems)
                if (rel := _slash_key(member["name"]).lstrip("/")).endswith(_QT26):
                    archive_resources.add(rel)
                    if not generated_owner(label): ext_archive_resources.add(rel)
                    if rel.endswith(".nif") and (rel not in archive_owner or bsa_score > owner_rank[rel]):
                        archive_owner[rel] = label
                        owner_rank[rel] = bsa_score
                    if label == "GAME_DATA": vanilla_archives.add(rel)
        except _E_OV as exc: ap_d(archive_problems, 'path reason', str(archive), _err(exc))
    archive_problems.extend(uncertain)
    result["archive_unverified"] = archive_problems
    def folder_of(rel): return rel.rsplit("/", 1)[0]
    ext_tex_folders = {folder_of(r) for r, nm in loose.items() if r.endswith(".dds") and not generated_owner(nm)} | {folder_of(r) for r in ext_archive_resources if r.endswith(".dds")}
    ordered = sk(winners.items(), lambda it: (0 if cfin(sub2(it, 1, 0), changed) else 1,
                    -1 if sub2(it, 1, 0) == "OVERWRITE" else priority.get(cf(sub2(it, 1, 0)), 1 << 30), it[0]))
    def _scan_nif(item):
        mesh, (owner, file) = item
        try:
            if (st := file.stat()).st_size > MAX_NIF_SIZE: return mesh, owner, None, None, ValueError("NIF_EXCEEDS_32_MIB")
            val = cached.get((ckey := _jd([PARSER_VERSION, mesh, cf(owner), st.st_size, st.st_mtime_ns], separators=_QT133)))
            return (mesh, owner, ckey, (val, True),
                    None) if is_list(val) and all((is_dict(r) and gt_s(r, 'path') and gin(r, 'method', _QT1070) for r in val)) else (mesh, owner, ckey,
                    (texture_slots(file.read_bytes()), False), None)
        except _E_OV as exc: return mesh, owner, None, None, exc
    entry_names = {e["name"] for e in entries if is_dict(e)}
    step = 512 if (threaded := clock is None and lgt(ordered, 64)) else 1
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, (os.cpu_count() or 4) * 2)) as pool:
        for start in range(0, len(ordered), step):
            if now() >= deadline:
                upd_k(result, "status mods_not_reached", "PARTIAL_TIME_LIMIT",
                      sorted({nm for _, (nm, _) in ordered[start:] if nm != "OVERWRITE"}))
                break
            for mesh, owner, ckey, payload_item, exc in (pool.map if threaded else map)(_scan_nif, ordered[start:start + step]):
                result["scanned_meshes"] += 1
                if progress_every and result["scanned_meshes"] % progress_every == 0:
                    try: pfm('[textures] scanned {} winning meshes', result['scanned_meshes'], flush=True)
                    except OSError: pass
                is_van = mesh in vanilla or mesh in vanilla_archives
                upstream_loose = lgt((ochain := gseq(source_meshes, mesh)), 1)
                upstream = (ochain[-2] if upstream_loose else archive_owner.get(mesh)) if "pgpatcher" in cf(owner) else None
                def add_row(status, sev, textures, count_key, **extra):
                    vapp(result, "rows", {**mk('status severity mesh mod source_mod textures vanilla_mesh',
                                               status, sev, mesh, owner, upstream, textures, mesh if is_van else None), **extra})
                    result[count_key] += 1
                if exc is not None:
                    add_row("UNVERIFIED", "UNVERIFIED", [], "unverified_count", reason=_err(exc))
                    continue
                details, is_hit = payload_item
                used_cache_keys.add(ckey)
                result["cache_hits" if is_hit else "cache_misses"] += 1
                if not is_hit:
                    updated_cache[ckey] = details
                    cache_dirty = True
                missing = []
                for item in [i for i in details if vnin(i, "path", loose) and vnin(i, "path", archive_resources)]:
                    reason = nx((
                        allowed_refs[key] for who in (owner, upstream)
                        if who and (key := (cf(who), cf(mesh), cfk(item, "path"))) in allowed_refs
                        and (who == owner or not upstream_loose or _attempt(
                            lambda w=who, t=item["path"]: (
                                fsz(m := mod_root / w / mesh) <= MAX_NIF_SIZE and any(veq(x, 'path', t) for x in texture_slots(m.read_bytes()))
                            ),
                            False, _E_OV))
                    ))
                    if reason is None: missing.append(item)
                    else: add_row("ALLOWED", "ALLOWED", [item["path"]], "allowed_count", reason=reason)
                if not missing: continue
                if archive_problems:
                    add_row("UNVERIFIED", "UNVERIFIED", sorted(plks(missing, "path")), "unverified_count", reason="ARCHIVE_OR_PATH_UNVERIFIED")
                    continue
                unreach = (
                    "OUTSIDE_GAME_MESHES" if nsw((rel_m := _slash_key(mesh)), "meshes/")
                    else "BODYSLIDE_SHAPE_DATA" if "calientetools/bodyslide/shapedata/" in rel_m
                    else "PGPATCHER_DUPLICATE" if "_pgpatcher_dups/" in rel_m
                    else "SHADER_TEST" if rel_m.startswith("meshes/shadertests/")
                    else "LOD_RESOURCE" if rel_m.startswith(_QT32) or "/lod/" in rel_m
                    else "CREATION_CLUB_NOT_ACTIVE" if (cm := _QR130.search(rel_m)) and nany(
                        cf_start(p, cm[1] if cm[1].startswith("cc") else "cc" + cm[1]) for p in enabled_plugins)
                    else _facegen_not_loaded(mesh, mod_root / owner, face_ids)
                )
                if (not unreach and generated_owner(owner)
                        and not (is_van or mesh in ext_archive_resources or any(cfne(s, cf(owner)) and not generated_owner(s) for s in ochain))):
                    if nany(folder_of(i["path"]) in ext_tex_folders for i in missing): unreach = "GENERATED_REFIT_ORPHAN"
                if not unreach and not is_van and "/facegendata/" not in mesh:  # a library brings models for many mods; what nobody places is never drawn
                    if not named: named.append(named_models(plugin_files.values(), configs.values()))
                    if vok(named, 0) and _model_key(mesh) not in named[0]: unreach = "NO_PLUGIN_NAMES_IT"
                sev = "UNREACHABLE" if unreach else "PURPLE" if any(veq(i, "slot", 0) if vok(i, "slot") else new(i["path"].rsplit("/", 1)[-1][:-4],
                        DEGRADED_SUFFIXES) for i in missing) else "DEGRADED"
                extra = {"texture_details": missing, "method": "NISTRING" if any(veq(i, "method", "NISTRING") for i in missing) else "LENGTH_PREFIXED"}
                if unreach: extra["unreachable_reason"] = unreach
                if any(i.get("absolute") for i in missing): extra["note"] = "PATH_ABSOLUTE: author path normalized to Data/textures tail"
                if sev == "PURPLE" and is_van and owner in entry_names: extra["suggestion"] = "exclude_files: " + mesh
                if (src := selected.get(cf(owner))) and cfin(mesh, _folded(map(str, gt(src, "exclude_files")))):
                    extra["note"] = (gs(extra, "note") + "; " if extra.get("note") else "") + "catalogue exclusion awaits a verified reinstall"
                add_row("UNREACHABLE" if unreach else "MISSING_TEXTURE", sev, sorted(plks(missing, "path")), "missing_count", **extra)
                result[sev.lower() + "_count"] += 1
    if veq(result, "status", "COMPLETE") and not archive_problems:
        have_nifs = {r for r in (*loose, *archive_resources) if r.endswith(".nif")}
        def _mm(at=False): return _missing_plugin_meshes(eff_order, plugin_files, plugin_owner, have_nifs, all_types=at)
        for m_owner, m_plugin, m_rel in _mm():
            ap_d(result["rows"], 'status severity mesh mod plugin source_mod textures vanilla_mesh',
                 "MISSING_MESH", "MISSING_MESH", m_rel, m_owner, m_plugin, None, [], None)
            result["missing_mesh_count"] += 1
        result["missing_model_refs"] = [mkd("mod plugin mesh", *r) for r in _mm(True)]
    result["rows"].sort(key=lambda r: (SEVERITY_ORDER.get(r["severity"], 99), cfk(r, "mod"), r["mesh"]))
    if cache_path is not None:
        items = updated_cache if vne(result, "status", "COMPLETE") else pick_k(updated_cache, used_cache_keys)
        if cache_dirty or lne(items, len(cached)):
            try:
                mkdirp(cache_file)
                sidecar = cache_file.with_suffix(".marshal")
                if lgt(items, TEXTURE_CACHE_COMPACT_THRESHOLD):
                    arb_p(sidecar, _zcmp(marshal.dumps((TEXTURE_CACHE_SCHEMA, PARSER_VERSION, {
                        k: [(r["path"], r.get("slot"), geq(r, "method", "NISTRING"), r.get("texture_set", -1), gb(r, "absolute")) for r in rows]
                        for k, rows in items.items()
                    })), 1))
                    _modops().write_json(cache_file, mkd('schema parser_version storage sidecar count items',
                                                         TEXTURE_CACHE_SCHEMA, PARSER_VERSION, "marshal", sidecar.name, len(items), {}))
                else:
                    unlink_ok(sidecar)
                    _modops().write_json(cache_file, {"schema": TEXTURE_CACHE_SCHEMA, "parser_version": PARSER_VERSION, "items": items})
                result["cache_status"] = "UPDATED"
            except _E_OVT as exc: upd_k(result, "cache_status cache_error", "WRITE_UNVERIFIED", _err(exc))
        else: result["cache_status"] = "UNCHANGED"
    else: result["cache_status"] = "READ_ONLY"
    result["elapsed_seconds"] = g_sec(now, start_time)
    return result
FORMS_IN_GROUP_LABEL = frozenset(_VT["forms_in_group_label"])  # Reversible ESL FormID compaction core (supported TES4 layouts only).
LAYOUTS = {enc_u(k): {enc_u(sk): sv for sk, sv in v.items()} for k, v in vit(_VT, "layouts")}
class CompactSkip(ValueError):
    def __init__(self, reason, detail=""):
        self.reason = reason
        self.detail = detail
        super().__init__(reason + (": " + detail if detail else ""))
def _cs(c, m, d=""):
    if c: raise CompactSkip(m, d)
def hedr_version(path): return _tes4(path)["version"] or 0
_L2_CACHE = None
def l2_layouts():
    global _L2_CACHE
    if _L2_CACHE is not None: return _L2_CACHE
    import modops_conflict_patch as cp
    _L2_CACHE = (out := {enc_u(rt): {enc_u(s): sp for s, sp in vit(cp.LAYOUT, rt)} for rt, on in vit(cp._RULES,
            "l2_compact") if on and rt in cp.LAYOUT})
    return out
def all_form_version_44(data, *, allow_zero=False):
    try: meta = read_tes4(data, len(data))
    except _E_VS: return False
    ok_v = _QT4082 if allow_zero else (44,)
    return False if (g0(meta, 'record_form_version') not in ok_v if 'record_form_version' in meta else False) else all((_u16(data, at + 20) in ok_v for at,
            _k, _f, _id, _e, _d in iter_records(data, len(data), meta['start'])))
def partition_dependents(dependents):
    exact = frozenset(sub2((rc := qa_table("relief_c")), "frozensets", "REGEN_OUTPUT_PLUGINS"))
    pfxs = tuple(sub2(rc, "frozensets", "REGEN_OUTPUT_PREFIXES"))
    real = []
    regen = []
    for d in dependents:
        (regen if (low := cf(d)) in exact or low.startswith(pfxs) else real).append(d)
    return real, regen
def allocation(info, *, allow_hedr_upgrade=False):
    _cs(lne(set(ids := info["new_ids"]), len(ids)), "DUPLICATE_NEW_FORMID")
    _cs((spill := (not (is_171 := gf0(info, "hedr_version") >= 1.71 - 1e-5)) and llt(excl(range(0x800, 0x1000), {v for v in ids if 0x800 <= v <= 0xFFF}),
            sum(o < 0x800 or o > 0xFFF for o in ids))) and not allow_hedr_upgrade, "FORM_VERSION_TOO_OLD_FOR_LOW_ESL_IDS")
    _cs(spill and ng(info, "all_form_version_44"), "UNSUPPORTED_FORM_VERSION")
    min_id = 1 if (eff_171 := is_171 or spill) else 0x800
    free = iter(excl(range(0x800, 0x1000), (reserved := {v for v in ids if min_id <= v <= 0xFFF})) + (excl(range(1, 0x800), reserved) if eff_171 else []))
    own_index = vl(info, 'masters')
    changed = {}
    for old in ids:
        if old < min_id or old > 0xFFF:
            try: obj = next(free)
            except StopIteration as exc: raise CompactSkip("NO_ESL_SLOTS") from exc
            changed[(own_index << 24) | old] = (own_index << 24) | obj
    _cs(not changed and not spill, "ALREADY_ELIGIBLE")
    if spill: info["_hedr_upgrade"] = True
    return changed
def _spec_offsets(kind, sub, payload, spec, mapping, where):
    _cs(sub == b"VMAD", "VMAD_UNSUPPORTED", where() if sub == b"VMAD" else "")
    n = len(payload)
    def bad(m=None): raise CompactSkip("BAD_REFERENCE_LAYOUT", where() if m is None else m)
    if (sk := spec[0] if is_tup(spec) else spec) in _QT3012: return ()
    if sk in _QT25: return (0,) if n == (4 if sk == "P" else 8) else bad()
    if sk == "A": return range(0, n, 4) if n % 4 == 0 else bad("FormID array length")
    if sk == "fid": return (s2 := spec[2]) if (n == spec[1] if vok(spec, 1) else all(0 <= o and o + 4 <= n for o in spec[2])) else bad()
    if sk == "arr":
        return tuple((at + o for at in range(0, n, s1) for o in spec[2])) if (
            (s1 := spec[1]) > 0 and n % s1 == 0 and all((0 <= o and o + 4 <= s1 for o in spec[2]))) else bad()
    if sk == "sized": return bad() if (offs := dict(spec[1]).get(n)) is None else offs
    if sk == "book": return ((4,) if payload[0] & 4 else ()) if n == 16 else bad()
    if sk == "coed":
        if n != 12: bad()
        _cs(mapping is not None and _u32(payload, 4) in mapping, "UNSUPPORTED_REFERENCE_LAYOUT", "COED_AMBIGUOUS_SLOT_4")
        return (0,)
    if sk in _QT3013:
        import modops_conflict_patch as cp
        try: return (cp._ctda_offsets if sk == "ctda" else cp._alttex_offsets)(payload, dec_a(kind), dec_a(sub))
        except cp.Skip as exc: raise CompactSkip("UNSUPPORTED_REFERENCE_LAYOUT", '{}: {}'.format(where(), exc.reason)) from exc
    raise CompactSkip("UNSUPPORTED_REFERENCE_LAYOUT" if sk in _QT3014 else "UNSUPPORTED_LAYOUT", where())
def _patch_hedr_ver(tes4, new_ver):
    pos = 24
    big = None
    while pos + 6 <= len(tes4):
        sub, sz = _up("<4sH", tes4, pos)
        if sub == b"XXXX":
            if sz != 4 or big is not None or pos + 10 > len(tes4): break
            big = _u32(tes4, pos + 6)
            pos += 10
            continue
        if big is not None: sz, big = big, None
        if sub == b"HEDR" and sz >= 4 and pos + 10 <= len(tes4):
            _pki("<f", tes4, pos + 6, float(new_ver))
            return
        pos += 6 + sz
    raise CompactSkip("INVALID_TES4", "missing HEDR")
def _unpacked(body, flags, reason):
    if not flags & COMPRESSED: return body
    try: return decompress_record(body, MAX_RECORD)
    except (ValueError, _zerr) as exc: raise CompactSkip(reason, str(exc)) from exc
def transform(data, mapping, *, light, upgrade_hedr=False, hedr_version_override=None):
    _cs(llt(data, 24) or data[:4] != b"TES4", "INVALID_TES4")
    try: meta = read_tes4(data, len(data))
    except _E_VS as exc: raise CompactSkip("INVALID_TES4", str(exc)) from exc
    flags = _u32(tes4 := bytearray(data[:(start := meta["start"])]), 8)
    _pki("<I", tes4, 8, (flags | ESL_FLAG) if light else flags & ~ESL_FLAG)
    if hedr_version_override is not None: _patch_hedr_ver(tes4, hedr_version_override)
    elif upgrade_hedr: _patch_hedr_ver(tes4, 1.71)
    counts = mkd('records subrecords compressed groups', 0, 0, 0, 0)
    def tree(at, end, depth=0):
        _cs(depth > 64, "UNSUPPORTED_RECORD", "GRUP depth")
        built = []
        while at < end:
            _cs(at + 24 > end, "BAD_RECORD", "truncated header")
            kind, length = _up("<4sI", (hdr := bytearray(data[at:at + 24])))
            if kind == b"GRUP":
                _cs(length < 24 or at + length > end, "BAD_GROUP")
                content = tree(at + 24, at + length, depth + 1)
                if (gt := i32(hdr, 12)) in FORMS_IN_GROUP_LABEL:
                    if (old := _u32(hdr, 8)) in mapping: _pki("<I", hdr, 8, mapping[old])
                else: _cs(gt not in _QT24, "UNSUPPORTED_GROUP", str(gt))
                _pki("<I", hdr, 4, len(content) + 24)
                built.append(bytes(hdr) + content)
                counts["groups"] += 1
                at += length
                continue
            _cs((last := at + 24 + length) > end, "BAD_RECORD", "record size exceeds group")
            _cs(_u16(hdr, 20) != 44, "UNSUPPORTED_FORM_VERSION", dec_a(kind))
            flags, formid = _up("<II", hdr, 8)
            _cs(kind == b"CELL" and formid in mapping, "UNSUPPORTED_RECORD", "CELL block labels follow the FormID")
            _cs((layout := l2_layouts().get(kind) or LAYOUTS.get(kind)) is None, "UNSUPPORTED_RECORD", dec_a(kind))
            out_b = bytearray((body := _unpacked(data[at + 24:last], flags, "BAD_COMPRESSED_RECORD")))
            spos = n = 0
            big = None
            def where(): return '{}/{}'.format(dec_a(kind), dec_a(sub))
            while lgt(body, spos):
                _cs(llt(body, spos + 6), "BAD_SUBRECORD", "truncated header")
                sub, sz_ = _up("<4sH", body, spos)
                if sub == b"XXXX":
                    _cs(sz_ != 4 or big is not None or llt(body, spos + 10), "BAD_SUBRECORD", "invalid XXXX extension")
                    big = _u32(body, spos + 6)
                    spos += 10
                    continue
                if big is not None: sz_, big = big, None
                _cs(llt(body, send := spos + 6 + sz_), "BAD_SUBRECORD", "payload outside record")
                if sub == b"VMAD": raise CompactSkip("VMAD_UNSUPPORTED", where())
                if (method := layout.get(sub)) is None: raise CompactSkip("UNSUPPORTED_RECORD", where())
                for off in _spec_offsets(kind, sub, body[spos + 6:send], method, mapping, where):
                    if (old := _u32(body, addr := spos + 6 + off)) in mapping: _pki("<I", out_b, addr, mapping[old])
                n += 1
                spos = send
            _cs(big is not None, "BAD_SUBRECORD", "dangling XXXX extension")
            new_body = bytes(out_b)
            if flags & COMPRESSED: new_body, counts["compressed"] = _pk("<I", len(new_body)) + _zcmp(new_body), counts["compressed"] + 1
            if formid in mapping: _pki("<I", hdr, 12, mapping[formid])
            _pki("<I", hdr, 4, len(new_body))
            built.append(bytes(hdr) + new_body)
            counts["records"], counts["subrecords"], at = counts["records"] + 1, counts["subrecords"] + n, last
        _cs(at != end, "BAD_RECORD", "group not consumed")
        return b"".join(built)
    return bytes(tes4) + tree(start, len(data)), counts
def logical_structure(data):
    _cs(llt(data, 24), "BAD_RECORD")
    _pki("<I", header := bytearray(data[:(meta := read_tes4(data, len(data)))["start"]]), 8, _u32(header, 8) & ~ESL_FLAG)
    out = [bytes(header)]
    def each(at, end):
        while at < end:
            typ, n = _up("<4sI", hdr := data[at:(_c0 := at + 24)])
            out.append((b"GRUP", hdr[8:24]) if typ == b"GRUP" else (typ, hdr[8:24], _zdec(data[at + 28:_c0 + n]) if _u32(hdr,
                    8) & COMPRESSED else data[_c0:_c0 + n]))
            if typ == b"GRUP": each(_c0, at + n)
            at += n if typ == b"GRUP" else 24 + n
    each(meta["start"], len(data))
    return out
def verify_no_high_own_formids(candidate):
    own = vl((info := read_tes4(candidate, len(candidate))), 'masters')
    min_id = 1 if (info['version'] or 0) >= 1.71 - 1e-05 else 2048
    l2 = l2_layouts()
    for at, kind, flags, formid, end, _ in iter_records(candidate, len(candidate), info["start"]):
        _cs(formid >> 24 == own and not (min_id <= (formid & 0xffffff) <= 0xfff), "VERIFY_OWN_FORMID_HIGH", f'record {kind!r} at {at}')
        lay = l2.get(kind) or LAYOUTS.get(kind) or {}
        for tag, payload in iter_subrecords(_unpacked(candidate[at + 24:end], flags, "VERIFY_UNPACK_FAILED")):
            if (spec := lay.get(tag)) is None: continue
            for off in _spec_offsets(kind, tag, payload, spec, None, lambda k=kind, t=tag: '{}/{}'.format(dec_a(k), dec_a(t))):
                if (ref := _u32(payload, off)) and ref >> 24 == own and not (min_id <= (ref & 0xffffff) <= 0xfff):
                    raise CompactSkip("VERIFY_OWN_FORMID_HIGH", '{}/{}'.format(dec_a(kind), dec_a(tag)))
    return True
def validate_rewrite(original, rewritten, mapping, stats, *, upgrade_hedr=False):
    from modops_stability import eligibility, scan_formids
    with tempfile.TemporaryDirectory(prefix="modops-compact-verify-") as folder:
        (target := Path(folder, "Proposed.esp")).write_bytes(rewritten)
        _ok, reason = eligibility(info := scan_formids(target))
        min_id = 1 if gf0(info, "hedr_version") >= 1.71 - 1e-5 else 0x800
        _cs(reason != "ALREADY_LIGHT" or any(i < min_id or i > 0xFFF for i in info["new_ids"]), "VERIFY_ELIGIBILITY", reason)
    verify_no_high_own_formids(rewritten)
    restored, reverse_stats = transform(rewritten, {v: k for k, v in mapping.items()}, light=False, hedr_version_override=(read_tes4(original,
            len(original))["version"] if upgrade_hedr else None))
    _cs(stats != reverse_stats or logical_structure(original) != logical_structure(restored), "VERIFY_REVERSE_MISMATCH")
    return True
class VmadError(PluginError): pass
def _ve(c, m): ban(c, m, VmadError)
class VMADReader(Cursor):
    error = VmadError
    short = "truncated VMAD scripts section"
    def name(self):
        raw = self.take(sz := self.number("<H"))
        _ve(not 0 < sz < 200 or nall(32 <= x < 127 for x in raw), "nonprintable or oversized script/property name")
        return dec_a(raw)
def parse_vmad(data):
    reader = VMADReader(data)
    u8, u16, u32 = (lambda f=f: reader.number(f) for f in _QT22)
    version = u16()
    fmt = u16()
    count = u16()
    _ve(not 1 <= version <= 6 or fmt not in _QT101, 'invalid VMAD version={} object_format={}'.format(version, fmt))
    _ve(count > MAX_SCRIPT_COUNT, f"unreasonable script count {count}")
    def val(kind):
        if (sz := {1: 8, 3: 4, 4: 4, 5: 1}.get(kind)) is not None: reader.take(sz)
        elif kind == 2: reader.take(u16())
        else: _ve(kind != 0, f"unsupported VMAD value type {kind}")
    for _ in range(count):
        reader.name()
        if version >= 4: u8()
        _ve((props := u16()) > MAX_PROPERTIES, f"unreasonable property count {props}")
        for _ in range(props):
            reader.name()
            _ve((kind := u8()) not in _QT21, f"invalid VMAD property type {kind}")
            if version >= 4: u8()
            if 11 <= kind <= 15:
                _ve((cnt := u32()) > MAX_ARRAY, f"VMAD array too large: {cnt}")
                for _ in range(cnt): val(kind - 10)
            else: val(kind)
    return reader.pos
def _decompress(body): return decompress_record(body, MAX_UNPACKED)
_VMAD_SEEN = {}
def vmad_scan_plugin(path):
    path = Path(path)
    if (seen := _attempt(lambda: (str(path), (st := path.stat()).st_size, st.st_mtime_ns))) in _VMAD_SEEN: return dict(_VMAD_SEEN[seen])
    report = mkd('plugin path errors review watch records form43_records tes4_form_version hedr_version vmad compressed masters vmad_errors', path.name,
            str(path), [], [], [], 0, 0, None, None, 0, 0, [], [])
    try:
        with _plugin_buf(path) as (mm, size, header):
            report["masters"] = header["masters"]
            hedr, tes4_form = gv(header, 'version record_form_version')
            upd_k(report, 'tes4_form_version hedr_version', tes4_form, hedr)
            sse_header = hedr is not None and hedr >= 1.7
            if hedr is not None and hedr < 1.7: vapp(report, "review", "FORM_VERSION_43_OLDRIM")
            elif tes4_form < 44: vapp(report, "watch" if sse_header else "review",
                    "TES4_FORM_BELOW_44_WITH_SSE_HEDR" if sse_header else "FORM_VERSION_43_OLDRIM")
            for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                report["records"] += 1
                report["form43_records"] += _u16(_raw_slice(mm, pos + 20, pos + 22)) < 44
                report["compressed"] += bool(flags & COMPRESSED)
                body = _raw_slice(mm, pos + 24, end)
                try:
                    if flags & COMPRESSED: body = decompress_record(body, MAX_UNPACKED)
                    if kind in _QT4046: continue
                    for _tag, payload in iter_subrecords(body, wanted={b"VMAD"}):
                        report["vmad"] += 1
                        parse_vmad(payload)
                except (PluginError, _SE, ValueError, _zerr) as exc:
                    vapp(report, "errors", detail := '{} 0x{:08X} at {}: {}'.format(dec_a(kind), formid, pos, _err(exc)))
                    if isinstance(exc, VmadError): vapp(report, "vmad_errors", detail)
                    if lge(report["errors"], 20): break
    except READ_ERRORS as exc: vapp(report, "errors", f"SCAN_UNREADABLE: {_err(exc)}")
    report["status"] = "MALFORMED" if report["errors"] else "REVIEW" if report["review"] else "WATCH" if report["watch"] else "PASS"
    if seen and nv(report, "errors") and time.time_ns() - seen[2] > 2_000_000_000: _VMAD_SEEN[seen] = report
    return dict(report)
def _proven_vmad(result): return geq(result, "status",
        "MALFORMED") and bool(result.get("vmad_errors") or any("VmadError:" in str(m) for m in gt(result, "errors")))
def gate(ctx, *, fix=False, scan_one=vmad_scan_plugin, output=True, sleeper=None):
    sleeper = time.sleep if sleeper is None else sleeper
    active, visible = profile_winners(ctx)
    if (reported := ga(ctx, "_plugincheck_logged")) is None: reported = ctx._plugincheck_logged = set()
    scanned = []
    def unproven(r): return geq(r, "status", "MALFORMED") and not _proven_vmad(r)
    def inspect(name, winner): return {**scan_one(winner["path"]), 'plugin': name, 'provider': winner["provider"]}
    for name in active:
        if (winner := visible.get(cf(name))) is None: row = mkd('plugin status provider errors review masters vmad_errors', name, "MISSING",
                None, ["active plugin has no winning file"], [], [], [])
        elif unproven(row := inspect(name, winner)) and fix:
            pfm('[plugincheck] {}: non-VMAD/unreadable; retrying read once in 2 s', name)
            sleeper(2)
            if unproven(row := inspect(name, winner)):
                row["status"] = "REVIEW"
                push(row, "review", "SCAN_UNREADABLE_OR_NON_VMAD_STRUCTURE_NOT_DEACTIVATED")
        scanned.append(row)
        if gne(row, "status",
                "PASS") and (finding := (cf(name), row.get("status"), tuple(str(r) for f in _QT1071 for r in (gseq(row, f))))) not in reported:
            print('[plugincheck] {}: {} '.format(name, row['status']) + "; ".join(gor2(row, "errors", "review") or row.get("watch") or []))
            reported.add(finding)
    to_disable = [r for r in scanned if geq(r, "status", "MISSING") or _proven_vmad(r)]
    blocked = [{"plugin": r["plugin"], "required_by": deps} for r in to_disable if (deps := [o["plugin"] for o in scanned if cfne(o["plugin"], cfk(r,
            "plugin")) and any(cfeq(m, cfk(r, "plugin")) for m in gt(o, "masters"))])]
    def with_status(status, rows): return plk_geq(rows, "plugin", "status", status)
    report = mkd('schema active scanned malformed blocked disabled disabled_plugins disabled_providers review watch form43_records status',
            "modops.plugincheck.v1", len(active), scanned, with_status("MALFORMED", to_disable), blocked, [], [], [], with_status("REVIEW",
                    scanned), with_status("WATCH", scanned), sum(g0(r,
                            "form43_records") for r in scanned), "BLOCKED_DEPENDENCY" if blocked and fix else "PASS")
    def save(): return _modops().write_json(_pf(ctx, "modops-plugincheck.json"), report) if output else None
    if blocked and fix:
        save()
        raise _modops().ModopsError("unsafe VMAD plugin is a master of active plugins: " + "; ".join('{} -> {}'.format(r['plugin'], jc(r['required_by']))
                for r in blocked))
    if fix and to_disable:
        pfile = _pf(ctx, "plugins.txt")
        names = {cfk(r, "plugin") for r in to_disable}
        for i, line in enumerate((lines := slines(rtext_s(pfile)))):
            if line.startswith("*") and scf(line[1:]) in names:
                lines[i] = line[1:]
                vapp(report, "disabled", line[1:].strip())
        if report["disabled"]:
            _modops().write_text(pfile, j0(lines))
            report["disabled_plugins"], dis_keys = list(report["disabled"]), _folded(report["disabled"])
            upd_k(report, 'disabled_providers status', [{"plugin": r["plugin"],
                    "provider": r.get("provider")} for r in to_disable if cfin(r["plugin"], dis_keys)], "DEACTIVATED")
    if veq(report, "status", "PASS"): report["status"] = "REVIEW" if report["review"] or to_disable else "WATCH" if report["watch"] else "PASS"
    save()
    return report
NAVMESH = b"NAVM"
REFERENCES = frozenset(_QT20)
WATCHED = REFERENCES | {NAVMESH}
OFFICIAL_CLEAN_MASTERS = BASE_PLUGINS[1:]
QAC_ALLOWLIST = CONFIG_DIR / "quick-auto-clean.json"
def qac_allowlist(path=QAC_ALLOWLIST):
    names = _folded(OFFICIAL_CLEAN_MASTERS)
    if nisf(path := Path(path)): return names
    ban(nlist(entries := og(read_json(path), "plugins")), f"{path.name}: plugins must be a list")
    for entry in entries:
        ban(ntext((plugin := og(entry, "plugin"))) or not cf_end(plugin, PLUGIN_EXTS) or (not strip_s(gstr(entry, 'reason'))),
                f'{path.name}: every entry needs a plugin file name and a reason')
        names.add(cf(plugin))
    return names
def dirty_plugins(ctx):
    import modops_bashtags as _bt
    from modops_compat_patches import _ORIG_LOAD_ML, _load_masterlist
    from modops_stability import LOOT_MASTERLIST_PIN
    ml_path = tl_p(ctx, "loot-data/games/Skyrim Special Edition/masterlist.yaml")
    sha = LOOT_MASTERLIST_PIN["sha256"]
    masterlist = _load_masterlist(ml_path, sha, ((m2(ctx, 'modops/tool-inputs/masterlist-parsed.marshal')) if ga(ctx,
            "mo2") else None)) if (isf(ml_path) and _bt.load_masterlist is _ORIG_LOAD_ML) else _bt.load_masterlist(ml_path,
            expected_sha256=sha)
    allowed = qac_allowlist()
    out = {"clean": [], "left": []}
    for name, path, provider in load_order(ctx)[0]:
        if (sums := {int(str(d.get("crc", -1)), 0) for e in masterlist.entries_for(name) for d in gseq(e.raw,
                "dirty")}) and _bt.file_crc32(path) in sums: vapp(out, "clean" if provider and cfin(name, allowed) else "left", name)
    return out
def _dr_key(origin, object_id): return '{}:{:06X}'.format(cf(origin), object_id)
def dr_scan_plugin(path):
    deleted = []
    overrides = []
    unresolved = 0
    with _plugin_buf(path) as (view, size, tes4):
        masters = tes4["masters"]
        for _pos, tag, flags, form_id, _end, _dial in iter_records(view, size, tes4["start"]):
            if tag not in WATCHED: continue
            object_id = form_id & 0xFFFFFF
            if lgt(masters, (index := form_id >> 24)): overrides.append(_dr_key(origin := masters[index], object_id))
            elif leq(masters, index): origin = pn_of(path)
            else:
                unresolved += 1
                continue
            if flags & DELETED_FLAG: deleted.append([dec_a(tag), origin, ('%06X' % object_id), ('%08X' % form_id), bool(flags & 0x400)])
    return mkd('masters deleted overrides unresolved', masters, deleted, overrides, unresolved)
def evaluate(scans, official=()):
    wanted = {_dr_key(row[1], i16(row[2])) for _n, _p, scan in scans for row in scan["deleted"]}
    last = {}
    for index, (_n, _p, scan) in enumerate(scans):
        last.update((key, index) for key in scan["overrides"] if key in wanted)
        for row in scan["deleted"]: last[_dr_key(row[1], i16(row[2]))] = index
    navmesh = {"winning_deleted": [], "overridden_deleted": [], "official_winning_deleted": []}
    official = _folded(official)
    udr = mkd('winning overridden by_plugin winning_sample winning_persistent', 0, 0, {}, [], [])
    unresolved = {}
    for index, (name, provider, scan) in enumerate(scans):
        if scan.get("unresolved"): unresolved[name] = scan["unresolved"]
        for kind, origin, object_id, form_id, persistent in scan["deleted"]:
            row = {"plugin": name, "provider": provider, "type": kind, "form_id": form_id, "origin": origin, "object_id": object_id,
                    **({"overridden_by": sub2(scans, winner, 0)} if (winner := last[_dr_key(origin, i16(object_id))]) != index else {})}
            if kind == "NAVM": vapp(navmesh,
                    "overridden_deleted" if winner != index else "official_winning_deleted" if cfin(name, official) else "winning_deleted", row)
            elif winner != index: udr["overridden"] += 1
            else:
                udr["winning"], udr["by_plugin"][name] = udr["winning"] + 1, g0(udr["by_plugin"], name) + 1
                if llt(udr["winning_sample"], LIST_LIMIT): vapp(udr, "winning_sample", row)
                if persistent and cfnin(name, official): vapp(udr, "winning_persistent", row)  # quests, aliases and enable parents still point at it
    return {"navmesh": navmesh, "udr": udr, "unresolved_form_ids": unresolved}
def _implicit(ctx): return _attempt(lambda: list(_modops().implicit_game_plugins(ctx)), list(BASE_PLUGINS), (AttributeError, ImportError, OSError, TypeError))
def load_order(ctx):
    ban((names := active_plugins((profile := pf(ctx)))) is None, f'plugins.txt missing in {profile}', FileNotFoundError)
    where = (_index_locations(m2(ctx), profile, (game / "Data") if (game := gm(ctx) if ga(ctx,
        "game") else None) else None))
    implicit = _implicit(ctx)
    return [(path.name, path, provider) for path, provider in (where[cf(n)] for n in effective_load_order(
        _ul([*implicit, *names]), {k: {"path": p, "provider": v} for k, (p, v) in where.items()},
        implicit=implicit) if cfin(n, where))], cf_excl(names, where)
class _Run:
    def __init__(self, dry):
        self.dry = dry
        self.removed = []
        self.failed = []
        self.kept = {}
        self.files = self.bytes = 0
    def remove(self, path, root, rule):
        path = Path(path)
        row = {"path": str(path), "rule": rule}
        def fail(error):
            self.failed.append({**row, "error": error})
            return False
        if is_link(path) or not _attempt(lambda: _real(path.parent).is_relative_to(_real(root)), False, (OSError, ValueError)) or _real(path) == _real(root):
            return fail("OUTSIDE_OWNED_ROOT")
        files = size = 0
        try:
            if isf(path) or is_link(path): files, size = 1, path.lstat().st_size
            else:
                for _, e in scan_tree(path, lower=False):
                    with suppress(OSError):
                        size += stat_ns(e).st_size
                        files += 1
        except OSError: files = size = 0
        if not self.dry:
            try:
                if is_link(path) or isf(path): path.unlink()
                else: shutil.rmtree(path, onerror=lambda fn, t, _e: (_chmod(t, 0o700), fn(t)))
                ban(exi(path), 'still present', OSError)
            except OSError as exc: return fail(ename(exc))
        self.removed.append({**row, 'files': files, 'bytes': size})
        self.files, self.bytes = self.files + files, self.bytes + size
        return True
def qa_run_victims(root, keep=KEEP_QA_RUNS):
    try: runs = sk((p for p in _real_dirs(root) if RUN_NAME.fullmatch(p.name)), ag('name'), rev=True)
    except OSError: return ([], [])
    protected = set(runs[:keep]) | set(next(([r] for r in runs if is_dict(j := read_json_or(r / "modops-world.json", None))
                                              and geq(j, "status", "PASS")), ()))
    return excl(runs, protected), sk(protected, ag('name'))
def _mtime(path): return _attempt(lambda: fmtime(path), 0)
def _backup_key(path): return path.name.rsplit("-", 1)[0], max(_mtime(path), _mtime(path / "manifest.json")), path.name
def _whole_snapshot(path): return any(geq(r, "root", "profile") for r in gseq(m, "records")) if is_dict(m := read_json_or(path / "manifest.json")) else False
LAST_GOOD = "last-good.json"
def snapshots_since_good(ctx):
    at = og(read_json_or(m2(ctx, "modops", LAST_GOOD)), "at") or math.inf
    def made(p): return _mtime(p / "manifest.json")
    return sk((p for p in ctx.backup.glob("snapshot-*") if made(p) >= at and _whole_snapshot(p)), made)
def replace_snapshot_victims(ctx, now=None):
    stamp = _now_ts(now)
    out = []
    profiles = _prof_dirs(ctx) if ga(ctx, "mo2") else []
    if ga(ctx, "profile_dir") and isd(ctx.profile_dir) and pf(ctx) not in profiles: profiles.append(pf(ctx))
    for profile in profiles:
        if nisd((root := profile / "modops-replace-snapshots")) or is_link(root): continue
        active = set()
        if is_dict(doc := read_json_or((state_file := profile / "modops-add.json"))):
            for job in gseq(doc, "pending"):
                if is_dict(job) and (sd := job.get("snapshot_dir")):
                    active.add(_low(Path(sd)))
                    try: active.add(_real(Path(sd)))
                    except OSError: pass
        settled = isf(state_file)
        for d in _real_dirs(root):
            if _low(d) in active or _attempt(lambda p=d: _real(p) in active, True): continue
            if settled or stamp - _mtime(d) > TEMP_MAX_AGE: ap(out, d, root)
    return out
def backup_victims(ctx):
    victims = []
    kept = {}
    if nisd(ctx.backup): return victims, kept
    protected = {_low(Path(e)) for e in getattr(ctx, "_extra_snapshots", ()) or ()} | smap(cf, getattr(ctx, "_backup_completions", {}) or {})
    if (b := ga(ctx, "_go_launch_budget")) is not None and ga(b, "backup"): protected.add(_low(Path(b.backup)))
    roots = [Path(p) for p in (ga(ctx, "profile_dir"), ga(ctx, "mo2") and m2(ctx, "modops")) if p]
    if ga(ctx, "mo2"): roots += [m2(ctx, 'modops/renewal'), *_prof_dirs(ctx)]
    def collect(node):
        if is_dict(node):
            for k, v in node.items():
                if k in _QT19 and is_text(v) and v.strip(): protected.add(_low(Path(v)))
                elif isinstance(v, _T_DL): collect(v)
        elif is_list(node):
            for item in node: collect(item)
    for root in dict.fromkeys(r for r in roots if isd(r)):
        for pat in _QT18:
            for fp in _attempt(lambda r=root, pt=pat: list(r.glob(pt)), []):
                if is_dict(doc := read_json_or(fp)): collect(gseq(doc, "pending") if fp.name == "modops-add.json" else doc)
    go_started = getattr(ctx, "_go_started", math.inf)
    for kind in _QT17:
        folders = sk((p for p in _real_dirs(ctx.backup) if p.name.startswith(kind + "-")), _backup_key, rev=True)
        pinned = {f for f in folders if _low(f) in protected or _mtime(f) >= go_started}
        whole = (lambda p: any(cf(f).endswith(".ess") for f in gseq(m, "files"))
                 if is_dict(m := read_json_or(p / "manifest.json")) else False) if kind == "saves" else _whole_snapshot
        base = set(next(([f] for f in folders if whole(f)), folders[:1]))
        if kind == "snapshot":
            keep_n = set([since[0]] + sk((set(since[1:]) | base) - {since[0]}, _backup_key, rev=True)[: max(0,
                    KEEP_SNAPSHOTS - 1)]) if (since := snapshots_since_good(ctx) if ga(ctx, "mo2") else []) else base
        else:
            keep_n = set(sk(base | set({
                d.isocalendar()[:2]: f for f in reversed(folders)
                if (d := _attempt(lambda f=f: _dt_cls.strptime(f.name.split("-")[1][:8], "%Y%m%d").date(), None, (ValueError, IndexError)))
                and (dt.date.today() - d).days < 31 and whole(f)
            }.values()), _backup_key, rev=True)[:KEEP_SAVE_BACKUPS])
        kept[kind] = len((hold := pinned | keep_n))
        victims += excl(folders, hold)
    return victims, kept
def runner_victims(runner, keep=KEEP_RUNNER):
    groups = {}
    try:
        for path in runner.iterdir():
            if (m := RUNNER_FILE.fullmatch(path.name)) and isf(path) and not is_link(path): push(groups, m[1], path)
    except OSError: return ([], 0)
    ordered = sk(groups, lambda s: (max(map(_mtime, groups[s])), s), rev=True)
    return [p for s in ordered[keep:] for p in groups[s]], min(len(ordered), keep)
def temp_victims(temp, now, max_age=TEMP_MAX_AGE):
    return _attempt(lambda: [p for p in temp.iterdir() if p.name.startswith(TEMP_PREFIXES) and isd(p) and not is_link(p) and now - _mtime(p) > max_age], [])
def sp_english(name): return name.isascii() and any(c.isalpha() for c in name)
def _mod_roots(mods_dir, enabled_mods, overwrite_dir=None):
    return [Path(mods_dir, m) for m in enabled_mods] + ([Path(overwrite_dir)] if overwrite_dir and isd(overwrite_dir) else [])
def _ce_won(mods_dir, enabled_mods, pattern, overwrite_dir=None):
    won = {}
    for root in _mod_roots(mods_dir, enabled_mods, overwrite_dir):
        won.update({cf(relp(p, root)): p for p in root.glob(pattern) if isf(p)})
    return won
def _ce_text(path): return _attempt(lambda: rtext(path), "")
def _oar_presets(node):
    if is_dict(node):
        if gs_o(node, "condition").upper() == "PRESET": yield gnm(p) if is_dict(p := node.get("Preset")) else p
        node = lvals(node)
    for child in node if is_list(node) else (): yield from _oar_presets(child)
def _mcmu_overwrite_off(text):  # CSimpleIniA GetBoolValue("General", "bOverwriteInvalidScripts", true) == false
    sec = val = ""
    for ln in text.lstrip("\ufeff").splitlines():
        if not (s := ln.strip()) or vin(s, 0, "#;"): continue
        if veq(s, 0, "[") and "]" in s: sec = scf(s[1:s.index("]")])
        elif "=" in s and sec == "general" and scf((kv := s.split("=", 1))[0]) == "boverwriteinvalidscripts": val = vstrip(kv, 1)
    return bool(val) and vin(val, 0, "0fFnN")
def _ce_scan_root(root):
    if nisd(root): return [], [], [], [], [], []
    top_pl, skse_f, prisma_f, ctrl_f, pex_f, oar_f = ([] for _ in range(6))
    with suppress(OSError), os.scandir(root) as it:
        for e in it:
            lo = _low(e)
            if isf_ns(e):
                if lo.endswith(PLUGIN_EXTS): ap(top_pl, lo, p_ent(e))
            elif isd_ns(e):
                p = p_ent(e)
                if lo == "skse": skse_f += [(f"skse/plugins/{r}", p_ent(se)) for r, se in scan_tree(p / "Plugins")]
                elif lo == "prismaui": prisma_f += [(f"prismaui/libs/{r}", p_ent(se)) for r, se in scan_tree(p / "libs", recurse=False)]
                elif lo == "interface" and (cm := p / 'Controls/PC/controlmap.txt').is_file(): ap(ctrl_f, "interface/controls/pc/controlmap.txt", cm)
                elif lo == "scripts": pex_f += [(f"scripts/{r}", p_ent(se)) for r, se in scan_tree(e.path, recurse=False) if r.endswith(".pex")]
                elif lo == "meshes":
                    with suppress(OSError), os.scandir(p / "actors") as ait:
                        for ae in ait:
                            if isd_ns(ae):
                                ap_ = ('meshes/actors/%s/animations/openanimationreplacer/' % _low(ae))
                                oar_f += [(ap_ + r, p_ent(se)) for r,
                                    se in scan_tree(Path(ae.path, 'animations/OpenAnimationReplacer')) if r.endswith(".json")]
    return top_pl, skse_f, prisma_f, ctrl_f, pex_f, oar_f
def audit_live_counterexamples(mods_dir, enabled_mods, *, overwrite_dir=None):
    pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won = ({} for _ in range(6))
    for row in pmap(_ce_scan_root, _mod_roots(mods_dir, enabled_mods, overwrite_dir)):
        for dst, src in zip((pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won), row): dst.update(src)
    skse = {k.rsplit("/", 1)[1]: p for k, p in skse_all.items() if k.count("/") == 2}
    out = []
    def has(n): return cfin(n, skse)
    def add(ce, msg): return ap_d(out, 'id problem', ce, msg)
    packs = any((k.startswith("skse/plugins/npcsnamesdistributor/") and k.count("/") == 3 and k.endswith(".json")) or k.endswith("_nnd.ini") for k
            in skse_all)
    for cond, ce, msg in (
        (has("SmoothCam.dll") and not has("SmoothCam_FollowBones_Default.txt"), "CE-L1", "SmoothCam.dll without SmoothCam_FollowBones_Default.txt"),
        (has("PrismaUI.dll") and not (prisma_won or any(k.startswith("skse/plugins/prismaui/libs/") and k.count("/") == 4 for k in skse_all)),
            "CE-L1", "PrismaUI.dll without PrismaUI/libs"),
        (has("EVLaS.dll") and has("CommunityShaders.dll"), "CE-L2", "EVLaS.dll active with CommunityShaders.dll"),
        (has("NPCsNamesDistributor.dll") and not packs and not _rsearch(r"^\s*bObscurity\s*=\s*false\b",
            _ce_text(skse["npcsnamesdistributor.ini"]) if has("NPCsNamesDistributor.ini") else "", _RI | _RM),
            "CE-L6", "NPCsNamesDistributor.dll obscures names with no name packs"),
        (has("Paraglider.dll") and "paragliding.esp" not in pl_won, "CE-L7", "Paraglider.dll without Paragliding.esp"),
        (has("Accuracy.dll") and not has("CoreImpactFramework.dll"), "CE-L7", "Accuracy.dll without CoreImpactFramework.dll"),
        (has("NavmeshInfoCrashFix.ini") and _attempt(lambda: (cp := _CfgParser(strict=False, interpolation=None, inline_comment_prefixes=_QT137),
            cp.read_string(_ce_text(skse["navmeshinfocrashfix.ini"])),
            any(cp.get(s, k, fallback="").strip().lower() in _QT16 for s, k in _QT302 if cp.has_section(s)))[2], False, _CfgErr),
            "CE-L7", "NavmeshInfoCrashFix.ini enables the visual debugger or HUD banner"),
        (has("MCM-Unlocked.dll") and not (has("MCM-Unlocked.ini") and _mcmu_overwrite_off(_ce_text(skse["mcm-unlocked.ini"]))),
            "CE-L8", "MCM-Unlocked.dll active without MCM-Unlocked.ini [General] bOverwriteInvalidScripts = 0"),
    ):
        if cond: add(ce, msg)
    for rel, p in skse_all.items():
        if wraps(rel, "skse/plugins/skypatcher/", ".ini") and (
                n := sum(sp_english(m) for ln in _ce_text(p).split("\n") if nsw(ln.lstrip(), _QT1072) for m in SP_FULLNAME.findall(ln))):
            add("CE-L3", '{}: {} English fullName= token(s)'.format(rel, n))
    parents = {k.rsplit("/", 1)[0]: read_json_or(p, {}) for k, p in oar_won.items() if k.endswith("/config.json") and k.count("/") == 6}
    for rel, p in oar_won.items():
        if rel.endswith("/config.json") and rel.count("/") == 7:
            known = {gnm(c) for c in gseq(par, "conditionPresets") if is_dict(c)} if is_dict(par := gd(parents, rel.rsplit("/", 2)[0])) else set()
            if miss := sorted({str(n) for n in _oar_presets(read_json_or(p, {})) if n not in known}):
                add("CE-L4", '{}: PRESET {} missing from parent config.json'.format(rel, miss))
    if ctrl_won:
        if "creations" not in cf((text := _ce_text(next(iter(ctrl_won.values()))))) or nany(
                _QR139.search((_QR9053.split(ln.strip()) + [""])[1]) for ln in text.splitlines() if ln.strip().startswith("Cancel")):
            add("CE-L5", "winning controlmap.txt lacks the Creations context or Esc on Cancel")
    for dll in _QT14:
        if has(dll): add("CE-L5", f"{dll} hijacks right mouse button")
    bsas = {}
    allow = {(gcf(r, "plugin"), gcf(r, "script")) for r in gt(read_json_or(CONFIG_DIR / "log-gate-allowlists.json", {}), "startup_modal_allowlist")}
    def _one_modal(plug):
        try:
            def _scan():
                intro = False
                vm = b""
                with _plugin_buf(plug) as (src, size, tes4):
                    for pos, kind, flags, _, end, _ in iter_records(src, size, tes4["start"], top={b"MESG", b"QUST"}):
                        if not gor((sub := dict(iter_subrecords(
                                _record_body(src, pos, end, flags) or b'', wanted={b'EDID', b'DNAM', b'VMAD'}))), b'DNAM', b'\x00')[0] & 1:
                            continue
                        if kind == b"MESG": intro = intro or rx_b(CE_INTRO, dec_a(sub.get(b"EDID", b"")))
                        else: vm += sub.get(b"VMAD", b"")
                return intro, vm
            intro, vm = _memo(_MODAL_MEMO, plug, _scan)
            hits = []
            for name in sorted(smap(dec_u, re.findall(rb"[A-Za-z_]\w{2,}", vm)) if intro else ()):
                if (_low(plug), nc := cf(name)) in allow: continue
                if p := pex.get(sr := 'scripts/%s.pex' % nc): data = p.read_bytes()
                else:
                    data = None
                    for b in plug.parent.glob("*.bsa"):
                        if r := (bsas[b] if b in bsas else bsas.setdefault(b, by_cfn(bsa_inventory(b)))).get(sr):
                            with b.open("rb") as h: data = bsa_member_data(h, r, fsz(b))
                            break
                if data is None: continue
                fns = defaultdict(list)
                for fn, calls, _, _ in __import__("modops_translate")._pex_parse(data)[0]:
                    fns[cf(fn)] += [a for op, a in calls if op == 23 and lgt(a, 1)]
                front = set(CE_ROOTS) & set(fns)
                seen = set()
                for _ in range(3):
                    if any(cfeq(a[0], "show") and (m := _QR2001.fullmatch(a[1])) and CE_INTRO.search(m[1]) for f in front for a in fns[f]):
                        hits.append('{}: {} shows a modal intro MESG at startup'.format(plug.name, name))
                    seen, front = seen | front, {cfk(a, 0) for f in front for a in fns[f] if cfeq(a[1], "self")} - seen - front
            return hits[:1]
        except (*READ_ERRORS, IndexError): return ()
    for hs in pmap(_one_modal, [p for p in pl_won.values() if nsw(_low(p), "modops - ")]):
        for h in hs: add("CE-L9", h)
    need = {n: rel for rel, p in oar_won.items() if rel.endswith(_QT13) for n in _QR142.findall(_ce_text(p))}
    for k, dll in skse.items():
        if not (need and k.endswith(".dll")): continue
        try: raw = dll.read_bytes().lower()
        except OSError: continue
        need = {n: r for n, r in need.items() if enc_u(n.lower()) not in raw}
    for n, rel in sitems(need): add("CE-L10", '{}: requiredPlugin {!r} is in no winning SKSE DLL'.format(rel, n))
    return out
def live_counterexamples(ctx): return audit_live_counterexamples(_mod(ctx), ordered_mods(ctx.profile_dir), overwrite_dir=_ow(ctx))
def _profile_modlists(ctx, *, exclude=None):
    names = set()
    for p in _attempt(lambda: list((m2(ctx, "profiles")).glob("*/modlist.txt")), []):
        if exclude is not None and p.parent.resolve() == exclude.resolve(): continue
        try:
            names.update(scf(ln[1:]) for ln in read_modlist_lines(p.parent) if (exclude is None and ln[:1] in "+-") or ln.startswith("+"))
        except OSError: pass
    return names
def default_runner(ctx):
    settings = as_dict(ctx.local_settings)
    if (configured := env("MODOPS_RUNNER_DIR") or settings.get("runner_dir")): return Path(configured) if cf(configured) not in _QT1073 else None
    return Path(queue) if is_text(queue := g2(settings, "service", "queue") if gt_d(settings, "service") else None) and queue.strip() else (Path(local,
            'DragonBreak/runner') if (local := env("LOCALAPPDATA")) else None) if _pnc(_pabs(ctx.mo2)) == _pnc(
                    _pabs(_modops().default_mo2_root())) else None
def _stale_menu_setting(ctx, path):
    import modops_mcm as mcm
    presets = mcm._load_presets(None)
    enabled = mcm.enabled_mods(pf(ctx))
    mods = _mod(ctx)
    menu = stemcf(path)
    if nany((isd(Path(mods, n, "MCM/Config", path.stem)) for n in enabled)): return "SETTINGS_OF_NO_INSTALLED_MOD"
    if mcm.player_choice(ctx, path): return
    if menu in _folded((policy := presets["__policy__"])["required"]) or menu not in _folded([*presets,
            *policy["defaults_ok"]]): return  # required menus are adopted by the MCM step
    def low(file):
        return {(cf(s), cf(k)): _attempt(lambda v=v: float(v), v, ValueError) for s,
                keys in (mcm._written_pairs(file.read_bytes()) if file else {}).items() for k, v in keys.items()}
    shipped = nx((f for n in enabled if (f := Path(mods, n, "MCM/Settings", path.name)).is_file()))
    preset_pairs = {(cf(s), cf(k)): _attempt(lambda v=v: float(v), str(v), ValueError) for pid,
            secs in presets.items() if pid != "__policy__" and cfeq(pid, menu) for s, keys in secs.items() for k, v in keys.items()}
    try:
        managed = {**low(mcm._defaults(mods, enabled, path.stem)[1]), **low(shipped), **preset_pairs}
        mine = low(path)
    except mcm.MCMPresetError: return "CORRUPT_SETTINGS"
    return "SETTINGS_BEAT_MANAGED_VALUE" if any(managed.get(k, v) != v for k, v in mine.items()) else None
def scan(ctx, entries):
    if nisd((overwrite := m2(ctx, "overwrite"))) or is_link(overwrite): return []
    gens = [d for e in entries if geq(e, "kind", "generated") and (d := _mod(ctx, e["name"])).is_dir()]
    pandora = {g for g in gens if "pandora" in _low(g)}
    rows = []
    for path in sorted(grglob(overwrite)):
        if is_link(path) or nisf(path): continue
        low = (rel := relp(path, overwrite)).casefold()
        reason, regen = (_QT144 if low.startswith("data/")
            else _QT145 if low.startswith("meshes/actors/") and "/behaviors/" in low and low.endswith(".hkx")
            else _QT147 if _QR146.fullmatch(low)
            else (_stale_menu_setting(ctx, path), False) if _QR148.fullmatch(low)
            else (f'SHADOWS_GENERATOR_OUTPUT:{hit.name}', hit in pandora) if (hit := nx((g for g in gens if isf(g / rel)))) else _QT1074)
        if reason: ap_d(rows, 'path reason regenerate', rel, reason, regen)
    return rows
def pending(ctx, entries): return bool(scan(ctx, entries))
def _load_receipt(path): return receipt if is_dict(receipt := read_json_or(path,
    encoding="utf-8")) and geq(receipt, "schema", OW_SCHEMA) and gt_l(receipt, "files") else {"schema": OW_SCHEMA, "files": []}
def _write_receipt(path, receipt): write_json(path, receipt, indent=2, sort_keys=True)
def _now_ts(n): return time.time() if n is None else n
def _prune_empty_dirs(root):
    for d in sk((p for p in grglob(root) if isd(p)), lambda p: len(p.parts), rev=True):
        try: d.rmdir()
        except OSError: pass
def cleanup(ctx, *, dry_run=False, now=None, retention_days=OW_RETENTION_DAYS):
    out = {"files": 0, "bytes": 0, "mod_removed": False}
    if nisd((folder := _mod(ctx, OW_QUARANTINE_MOD))) or is_link(folder): return out
    stamp = _now_ts(now)
    receipt_path = (rp := (folder / OW_RECEIPT))
    kept = []
    for item in (receipt := _load_receipt(rp))["files"]:
        if (at := item.get("at")) is None: item, at = {**item, 'at': stamp}, stamp
        if nisf((stored := folder.joinpath(*sp_s(gs_o(item, "stored_as"))))) or is_link(stored): continue
        if stamp - at < retention_days * 86400: kept.append(item)
        else:
            try:
                size = fsz(stored)
                if not dry_run: stored.unlink()
                upd_k(out, 'files bytes', out["files"] + 1, out["bytes"] + size)
            except OSError: kept.append(item)
    if dry_run: return out
    receipt["files"] = kept
    if kept or any(e.name not in ("meta.ini", OW_RECEIPT, OW_RECEIPT + ".new") for _, e in scan_tree(folder, lower=False)):
        _write_receipt(receipt_path, receipt)
        if kept: _prune_empty_dirs(folder)
    else:
        try:
            shutil.rmtree(folder)
            out["mod_removed"] = True
        except OSError: pass
    return out
def owned_fonts(folder):
    try:
        if nisd(folder) or is_link(folder): return False
        if gne((rec := read_json(folder / FONT_RECEIPT)), "schema", FONT_SCHEMA) or gne(rec, "mod", FONT_MOD) or set(exp := gd(rec,
                "outputs")) != set(_WANTED.values()): return False
        paths = list(grglob(folder))
        return all(not is_link(p) for p in paths) and exp == {relp(p,
                folder): hash_file(p) for p in paths if isf(p) and p.name not in (FONT_RECEIPT, "meta.ini")}
    except _E_OVTA: return False
def ensure_fonts(ctx, snapshot, write_json):
    def unavailable(why): return ValueError("required CHT fonts unavailable: " + why)
    if (output := _mod(ctx, FONT_MOD)).exists() or output.is_symlink() or is_link(output):
        chk(owned_fonts(output), "refusing to replace unowned/modified CHT fonts")
        return False
    gdata = gm(ctx, "Data") if ctx.game else None
    if (any((isf(r / 'Interface/fontconfig.txt')
            or (r != gdata
            and any((cfeq(x['name'],
            'interface/fontconfig.txt') for b in r.glob('*.bsa') for x in bsa_inventory(b)))) for r in ([gdata] if gdata else []) + [_mod(ctx,
            n) for n in ordered_mods(ctx.profile_dir) if cfne(n, cf(FONT_MOD))] + [m2(ctx, 'overwrite')]))):
        return False
    ban(not ctx.game, 'official game path unavailable', unavailable)
    archive = gdata / "Skyrim - Interface.bsa"
    try: before = hash_file(archive)
    except FileNotFoundError: raise unavailable(f"official Interface BSA absent: {archive}") from None
    with archive.open("rb") as h:
        total = fsz(archive)
        payloads = {dest: bsa_member_data(h, r, total) for r in bsa_inventory(archive) if (dest := _WANTED.get(cfn(r)))}
    if missing := sorted(set(_WANTED.values()) - set(payloads)): raise unavailable("official font entries absent: " + jc(missing))
    cfg = payloads["Interface/fontconfig.txt"]
    ban(hash_file(archive) != before or b"fonts_cn.swf" not in cfg or b"DFMing-B5 Otf W9" not in cfg or payloads["Interface/fonts_cn.swf"][:3] not in _QT4081, "official CHT font assets changed or invalid")
    snapshot(ctx, mods=[FONT_MOD])
    with inherited_temp_dir(_mod(ctx), ".modops-fonts-") as stage:
        pkg = stage / "package"
        for rel, data in payloads.items():
            mkdirp(pkg / rel)
            (pkg / rel).write_bytes(data)
        write_json(pkg / FONT_RECEIPT,
                mkd('schema mod source source_sha256 outputs', FONT_SCHEMA, FONT_MOD, str(archive), before, {k: hash_file(pkg / k) for k in payloads}))
        pkg.rename(output)
    print("[localize] installed official Traditional Chinese Scaleform fonts")
    return True
MEDIA = set(_VT["media"])
_ZERO_CHUNK = bytes(STREAM_CHUNK)
def build_reference_index(ctx, candidates, *, progress_every=5000):
    keys = {cf(name): gs_o(r, "mod") for r in candidates if cf_end(name := gs_o(r, "plugin"), ".esp")}
    hits = dict.fromkeys(keys)
    l1_hits = dict.fromkeys(keys)
    symlinks = []
    path_hits = []
    archive_blocks = []
    unreadable_blocks = []
    count_files = count_archives = 0
    folders = [_mod(ctx, n) for n in _ul(lflt(None, keys.values()) + _attempt(lambda: ordered_mods(ctx.profile_dir), [], _E_OV))] + [_ow(ctx)] + ([gd]
            if (gd := gm_data(ctx)) else [])
    seen = set()
    stems = {k[:-4]: k for k in keys}
    key_lens = sorted(smap(len, keys))
    overlap = max((max_a := max((len(enc_u(k)) for k in keys), default=0) * 2), (max_w := max((len(k.encode("utf-16le")) for k in keys), default=0) * 2))
    def _open(): return any(v is None for v in (*hits.values(), *l1_hits.values()))
    def compare_blob(raw, reason, sfx=""):
        if not keys or not _open(): return
        ia = (lo := raw.lower()).find(b".esp")
        iw = lo.find(b".\x00e\x00s\x00p\x00")
        if ia < 0 and iw < 0: return
        pex_l1 = sfx == ".pex" and b"getmodbyname" in lo and any_in(_QT4080, lo)
        for idx, step, ext_n, lim, enc, err, align in ((ia, 1, 4, max_a, "utf-8", "surrogateescape", False),
                                                      (iw, 2, 8, max_w, "utf-16-le", "surrogatepass", True)):
            pat = b".\x00e\x00s\x00p\x00" if align else b".esp"
            while idx >= 0:
                st_i = max(0, (end_i := idx + ext_n) - lim)
                if align and ((end_i - st_i) & 1): st_i += 1
                wlen = len(win := cf(raw[st_i:end_i].decode(enc, err)))
                for ln in key_lens:
                    if ln > wlen: break
                    if (k := win[wlen - ln:]) in keys:
                        if vno(hits, k): hits[k] = reason
                        if vno(l1_hits, k) and (sfx == ".dll" or pex_l1):
                            l1_hits[k] = "DLL_PLUGIN_REFERENCE" if sfx == ".dll" else "PEX_MOD_INDEX_REFERENCE"
                idx = lo.find(pat, idx + step)
    def block_everything(reason):
        hits.update({k: reason for k in keys if vno(hits, k)})
        l1_hits.update({k: reason for k in keys if vno(l1_hits, k)})
    def block_arc(p, reason, code="ARCHIVE_UNVERIFIED", detail_code=None):
        archive_blocks.append({'path': str(p), 'reason': reason, **({'code': detail_code} if detail_code else {})})
        block_everything(code)
    def block_unreadable(path, reason, exc=None):
        ap_d(unreadable_blocks, 'path reason', str(path), reason if exc is None else '{}: {}'.format(reason, _err(exc)))
        block_everything("CONFIG_UNREADABLE")
    def blk_sym(p):
        symlinks.append(str(p))
        block_everything("EXTERNAL_LINK_UNVERIFIED")
    for folder in folders:
        if folder.is_symlink(): blk_sym(folder)
        elif isd(folder):
            try:
                for file in grglob(folder):
                    if file.is_symlink():
                        blk_sym(file)
                        continue
                    if nisf(file) or (uid := cf(file)) in seen: continue
                    seen.add(uid)
                    count_files += 1
                    if progress_every and count_files % progress_every == 0:
                        try: pfm('[capacity-index] scanned {} files, {} archives; candidates={}', count_files, count_archives, len(keys), flush=True)
                        except _E_OV: pass
                    sfx = extcf(file)
                    if ".modops-compact" in file.parts or ".modops-relief" in file.parts or file.name.startswith(".modops-"): continue
                    if sfx == ".seq" and (sk := stems.get(stemcf(file))) and vno(hits, sk): hits[sk] = "SEQ_FILE"
                    if ".esp" in (rel := cf(relp(file, folder))):
                        padded = '/%s/' % rel
                        is_fg = 'facegendata' in rel
                        is_vc = rel.startswith('sound/voice/')
                        for k in (k for k in keys if vno(hits, k)):
                            if is_fg and ('/%s/' % k) in padded: hits[k] = "FACEGEN"
                            elif is_vc and ('/%s/' % k) in padded: hits[k] = "VOICE_FILES"
                            elif sfx not in MEDIA and k in rel:
                                hits[k] = "PATH_FILENAME_REFERENCE"
                                ap_d(path_hits, 'plugin path', k, str(file))
                    if sfx == ".bsa":
                        count_archives += 1
                        try:
                            compare_blob((inv := bsa_inventory(file)).remainder, "ARCHIVE_FILENAME_REFERENCE")
                            with file.open("rb") as handle:
                                total = fsz(file)
                                for row in inv:
                                    if (rn := slcf(row["name"])).endswith(".seq") and (sk := stems.get(rn.rsplit("/", 1)[-1][:-4])) and vno(hits,
                                            sk): hits[sk] = "SEQ_FILE"
                                    if ".esp" in rn: compare_blob(rn.encode("utf-8", "replace"), "ARCHIVE_FILENAME_REFERENCE")
                                    if cf_end(row["name"], _QT12):
                                        msfx = ".dll" if cf_end(row["name"], ".dll") else ".pex" if cf_end(row["name"], ".pex") else ""
                                        try: compare_blob(bsa_member_data(handle, row, total), "ARCHIVE_SCRIPT_DLL_REFERENCE", msfx)
                                        except _E_OV as exc:
                                            block_arc(file, f"unverified script/DLL: {_err(exc)}", "ARCHIVE_SCRIPT_DLL_REFERENCE",
                                                      "UNREADABLE_COMPRESSED_BSA"
                                                      if (bool(g0(row, "flags") & 4) ^ bool(g0(row, "length") & 0x40000000)) else None)
                        except _E_OV as exc: block_arc(file, _err(exc), "ARCHIVE_UNVERIFIED", "UNREADABLE_COMPRESSED_BSA")
                    elif sfx == ".ba2": block_arc(file, "BA2 archive unsupported for Skyrim SE")
                    elif sfx not in MEDIA:
                        try:
                            kind = _QT1075.get(sfx, "CONFIG_FORMID_REFERENCE")
                            if (before := file.stat()).st_size > HARD_CONTENT_CAP: block_unreadable(file, "FILE_EXCEEDS_4_GIB_HARD_CAP")
                            elif before.st_size <= MAX_CONTENT: compare_blob(file.read_bytes(), kind, sfx)
                            else:
                                prev = b""
                                with file.open("rb") as stream:
                                    while _open() and (frag := stream.read(STREAM_CHUNK)):
                                        if not prev and ((leq(frag, STREAM_CHUNK) and frag == _ZERO_CHUNK) or not frag.strip(b"\x00")):
                                            prev = b""
                                            continue
                                        compare_blob(chunk := prev + frag, kind, sfx)
                                        prev = chunk[-overlap:] if overlap else b""
                                if (after := file.stat()).st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns:
                                    block_unreadable(file, "FILE_CHANGED_DURING_SCAN")
                        except _E_OV as exc: block_unreadable(file, "FILE_READ_FAILED", exc)
            except _E_OV as exc: block_unreadable(folder, "FOLDER_WALK_FAILED", exc)
    return mkd('hits l1_hits saves symlink_blocks path_name_blocks archive_blocks unreadable_blocks scanned_files scanned_archives candidate_count',
        hits, l1_hits, collect_save_plugins(ctx, all_profiles=True), symlinks, path_hits, archive_blocks, unreadable_blocks, count_files, count_archives,
        len(keys),
    )
PEX_MAGIC = b"\xfa\x57\xc0\xde"
def pex_string_table(data):
    ban(data[:4] != PEX_MAGIC, "not a Skyrim .pex")
    pos = 16
    for _ in range(3): pos += 2 + _up(">H", data, pos)[0]
    count = _up(">H", data, pos)[0]
    start = pos
    pos += 2
    strings = []
    for _ in range(count):
        pos += 2 + (n := _up(">H", data, pos)[0])
        strings.append(data[pos - n:pos])
    ban(llt(data, pos), "truncated .pex string table")
    return start, strings, pos
def pex_strings(data): return [s.decode("cp1252", "replace") for s in pex_string_table(data)[1]]
def _files(root): return {} if nisd(root) else {r: p_ent(e) for r, e in scan_tree(root) if nrx(_SKIP, e.name)}
def _profile_lines(profile_dir, name): return _attempt(lambda: profile_text(Path(profile_dir, name)), "").splitlines() if profile_dir is not None else []
def _ini_archives(profile_dir):
    names = set()
    for key, _, val in (line.partition("=") for ini in _QT11 for line in _profile_lines(profile_dir, ini)):
        if key.strip().lower() in _QT10: names.update(scf(v) for v in val.split(",") if v.strip())
    return names
def _active_plugin_stems(profile_dir): return {stcf(s[1:]) for raw in _profile_lines(profile_dir, "plugins.txt") if (s := raw.strip()).startswith("*")}
def _loaded(bsa_name, stems, listed): return (name := cf(bsa_name)) in listed or any(name == s + ".bsa" or name.startswith(s + " - ") for s in stems)
def fingerprint(found):
    digest = _h256()
    for key in sorted(found): digest.update(enc_u(_jd([key, sub2(found, key, 0)])) + b"\n")
    return digest.hexdigest()
def _same(a, b): return _attempt(lambda: b is not None and fsz(a) == fsz(b) and hash_file(a) == hash_file(b), False)
def plugin_records(path):
    path = Path(path)
    def _parse():
        records = set()
        masters = []
        compressed = 0
        errors = []
        try:
            with _plugin_buf(path) as (src, size, header):
                masters = header["masters"]
                for pos, kind, flags, form_id, _end, _dial in iter_records(src, size, header["start"]):
                    compressed += bool(flags & COMPRESSED)
                    if kind != b"TES4" and form_id:
                        try: records.add(resolve_formid(form_id, masters, path.name))
                        except PluginError: errors.append('unresolved FormID master index {} at offset {}'.format((form_id >> 24) & 0xff, pos))
        except READ_ERRORS as exc: errors.append(f"parse error: {_err(exc)}")
        return mkd('masters records compressed_records_skipped errors', masters, records, compressed, errors)
    return _memo(_REC_MEMO, path, _parse, 4096)
def load_order_problems(profile, visible, implicit=BASE_PLUGINS):
    active = read_plugin_list((pdir := Path(profile)) / "plugins.txt", active_only=True)
    imp_list = tuple(implicit) or BASE_PLUGINS
    imp_rank = {cf(n): i for i, n in enumerate(imp_list)}
    cache = {}
    _a0 = (problems := []).append
    first_other = None
    hoisted = hoisted_plugins(active, visible, {})
    skip = _folded(map(str, imp_list))
    last_imp = -1
    for name in active:
        if (key := cf(name)) in imp_rank:
            if vlt(imp_rank, key, last_imp): _a0(f"{name} is out of canonical official/implicit order in plugins.txt")
            else: last_imp = imp_rank[key]
        if (item := visible.get(key)) is None or key in hoisted: continue
        if is_master_plugin(name, item["path"], cache):
            if first_other is not None: _a0('{} is master-flagged but listed after non-master {} in plugins.txt'.format(name, first_other))
        elif first_other is None: first_other = name
    if (lo_path := pdir / "loadorder.txt").is_file():
        if keep((all_pl := cfl(read_plugin_list(pdir / "plugins.txt"))),
                (shared := set(all_pl) & set((all_lo := cfl(read_plugin_list(lo_path)))))) != keep(all_lo, shared):
            _a0("plugins.txt and loadorder.txt disagree on shared plugin order")
    pos = _ranks((effective := effective_load_order(active, visible, cache, imp_list)))
    for name in effective:
        if (item := visible.get(cf(name))) is None: continue
        for master in _plugin_masters(item):
            if (ref := cf(master)) in skip: continue
            if ref not in visible: _a0('{} requires missing master {}'.format(name, master))
            elif ref not in pos: _a0('{} requires inactive master {}'.format(name, master))
            elif vge(pos, ref, pos[cf(name)]): _a0('{} loads before its master {} in the effective load order'.format(name, master))
    return problems
def scan_plugins(mo2, game, profile, enabled_mods):
    active = effective_load_order(read_plugin_list(profile / "plugins.txt", active_only=True), visible := plugin_paths(mo2, game, enabled_mods))
    order = _ranks(active)
    issues = [{"plugin": n, "issue": "ACTIVE_PLUGIN_MISSING"} for n in active if cfnin(n,
            visible)]
    owners = defaultdict(list)
    counts = {}
    for (name, key, _p), rec in zip((present := [(n, cf(n), sub2(visible, cf(n), "path")) for n in active if cfin(n, visible)]),
            pmap(lambda x: plugin_records(x[2]), present, 8)):
        counts[name] = {"records": vl(rec, "records"), "compressed_records_skipped": rec["compressed_records_skipped"]}
        issues.extend({"plugin": name, "issue": "PARSE_WARNING", "detail": e} for e in rec["errors"][:10])
        issues.extend({"plugin": name, "issue": iss,
                "master": m} for m in rec["masters"] if (iss := "MISSING_MASTER" if (mk := cf(m)) not in visible else "DISABLED_MASTER"
                        if mk not in order else "MASTER_ORDER" if vge(order, mk, order[key]) else None))
        for r in rec["records"]: vapp(owners, r, name)
    return {"issues": issues,
            "record_conflicts": [mkd('origin formid winner losers', o, ('%06X' % oid), ps[-1], ps[:-1]) for (o, oid),
                    ps in sitems(owners) if lge(ps, 2) and (ps.sort(key=lambda x: order.get(cf(x), -1)) or True)], "record_counts": counts}
def all_dependents(ctx, entries=()):
    deps = {}
    stack = [m2(ctx, name) for name in _QT9]
    while stack:
        base = stack.pop()
        for e in _attempt(lambda b=base: list(os.scandir(long_path(b))), ()):
            if cfin(_pext(e.name)[1], PLUGIN_EXTS) and isf(e):
                try: masters = _tes4(base / e.name)["masters"]
                except READ_ERRORS: raise CompactSkip("DEPENDENCY_SCAN_UNVERIFIED", str(base / e.name))
                for m in masters: add_s(deps, cf(m), e.name)
            elif _low(e) not in _ASSET_DIRS and isd_ns(e): stack.append(base / e.name)
    for child in (rows := lflt(is_dict, entries)):
        targets = {cf(x) for f in _QT8 for x in gseq(child, f)}
        for p in (p for parent in rows if child is not parent and gcf(parent, "name") in targets for p in gt(parent, "plugins")):
            add_s(deps, cf(p), str(child.get("name", "pending entry")))
    return deps
def archive_receipt(directory, name):
    (dest := directory / 'restored-{}-{}'.format(_dt_cls.now(_tz_cls.utc).strftime('%Y%m%dT%H%M%S%fZ'), os.urandom(3).hex())).mkdir(parents=True, exist_ok=False)
    moved = []
    for sfx in _QT7:
        if (src := directory / (name + sfx)).exists():
            os.replace(src, dst := dest / src.name)
            moved.append(str(dst))
    return {"archive": str(dest), "files": moved}
def restore_compacted(path):
    saved = (rdir := (path := Path(path)).parent / ".modops-compact") / (path.name + ".orig")
    receipt = rdir / (path.name + ".json")
    _cs(nisf(saved) or nisf(receipt), "RESTORE_NO_RECEIPT")
    meta = read_json(receipt, encoding="utf-8")
    _cs(sha256_bytes(source := saved.read_bytes()) != meta.get("source_sha256"), "RESTORE_ORIGINAL_HASH_MISMATCH")
    _cs(sha256_bytes(path.read_bytes()) != meta.get("target_sha256"), "RESTORE_MODIFIED_PLUGIN")
    atomic_replace_bytes(path, source, make_parents=False)
    return mkd('status plugin source_sha256 archived', "RESTORED", path.name, meta["source_sha256"], archive_receipt(rdir, path.name)["archive"])
def prefer_pluginless_variant(entry):
    if nlist(options := entry.get("variants")): return entry, False
    ranked = []
    for opt in options:
        if ndict(opt): continue
        pluginless = rx_b(_QR150, cf(j1((gs_o(opt, k) for k in _QT6))))
        if gfid(opt) and (pluginless or gis(opt, "light")): ap(ranked, 2 if pluginless else 1, opt)
    if not ranked: return entry, False
    return mku(entry, 'fileid file_name light plugins pluginless_variant_chosen', 
            (best := max(ranked, key=ig(0))[1])["fileid"], (_c0 := best.get)("name", gs(entry, "file_name")),
            _c0("light") if is_bool(_c0("light")) else None, _c0("plugins", gl(entry, "plugins")), True), True
def dr_run(ctx, *, cache_path=None, report_path=None, write=True):
    cache_path = Path(cache_path) if cache_path else pf(ctx, DR_CACHE)
    report_path = Path(report_path) if report_path else pf(ctx, DR_REPORT)
    if ndict((raw_c := read_json_or(cache_path, {}, encoding="utf-8"))) or gne(raw_c, "schema", DR_CACHE_SCHEMA): raw_c = {}
    cache = {"schema": DR_CACHE_SCHEMA, **{k: dict(gmap(raw_c, k)) for k in _QT5}}
    (order, missing), official = load_order(ctx), sorted(map(cf, _implicit(ctx)))
    hashed = []
    unreadable = []
    for name, path, provider in order:
        try:
            os.stat(path)  # raises for missing plugin; stat_sha256 alone returns None
            if (d := stat_sha256(os.path.realpath(path), cache["stat"])) is None: raise OSError("unreadable plugin: " + str(path))
            ap(hashed, name, path, provider, d)
        except OSError as exc: ap_d(unreadable, 'plugin error', name, _err(exc))
    order_hash = sha256_bytes(enc_u(_jd([DR_SCHEMA, [[n.casefold(), _v, d] for n, _p, _v, d in hashed], cfl(missing), [cfk(u, "plugin") for u in unreadable],
            official])))
    scanned = reused = 0
    if is_dict(found := vget(cache, "load_orders", order_hash)):
        result = found
        state = "HIT"
    else:
        state = "MISS"
        scans = []
        for name, path, provider, digest in hashed:
            if is_dict(scan := vget(cache, "plugins", (pkey := '{}:{}'.format(cf(name), digest)))): reused += 1
            else:
                try: scan = dr_scan_plugin(path)
                except (OSError, ValueError, PluginError) as exc:
                    ap_d(unreadable, 'plugin error', name, _err(exc))
                    continue
                cache["plugins"][pkey], scanned = scan, scanned + 1
            ap(scans, name, provider, scan)
        result = {**evaluate(scans, official), 'unreadable': unreadable, 'plugins': len(scans)}
        cache["load_orders"] = {**dict(list(vit(cache, "load_orders"))[-(LOAD_ORDERS_KEPT - 1):]), order_hash: result}
    current = {'{}:{}'.format(cf(n), d) for n, _p, _v, d in hashed}
    paths = {os.path.realpath(p) for _n, p, _v, _d in hashed}
    upd_k(cache, 'plugins stat', {k: v for k, v in vit(cache, "plugins") if k in current}, {p: r for p, r in vit(cache, "stat") if p in paths})
    vetted = {cf('{}|{}'.format(r['plugin'], r['record'])) for r in gseq(read_json_or(QAC_ALLOWLIST, {}), "vetted_deleted_navmeshes")}
    navmesh = {**result["navmesh"], 'winning_deleted': [], 'vetted_winning_deleted': []}
    for r in sub2(result, "navmesh", "winning_deleted"): vapp(navmesh,
            "vetted_winning_deleted" if cfin('{}|{}:{}'.format(r['plugin'], r['origin'], r['object_id']), vetted) else "winning_deleted", r)
    blocking = navmesh["winning_deleted"] + (udr := result["udr"])["winning_persistent"]
    report = mku(result, "schema status generated_at load_order_hash missing cache rule navmesh blocking", DR_SCHEMA,
            "FAIL" if blocking else "UNVERIFIED" if result["unreadable"] or missing else "WARN" if udr["winning"]
            or navmesh["official_winning_deleted"] or navmesh["vetted_winning_deleted"] else "PASS",
            _dt_cls.now(_tz_cls.utc).isoformat(timespec="seconds"), order_hash, missing,
            {"load_order": state, "plugins_scanned": scanned, "plugins_from_cache": reused},
            "FAIL: a deleted NAVM (unless vetted in quick-auto-clean.json) or a deleted persistent reference wins "
            "outside the official game plugins; other winning deleted records are WARN; header flag 0x20, no xEdit",
            navmesh, blocking)
    if write:
        arb_p(cache_path, enc_u(jdump(cache, separators=_QT133) + "\n"))
        write_json(report_path, report, indent=2, sort_keys=False)
    return report
UDR_PATCH_MOD = "ModOps_UDR_Undelete"
SEQ_MOD = "ModOps_SEQ_Overrides"
_UDR_TYPES = frozenset(b"REFR ACHR PGRE PMIS PHZD".split())
_UDR_KEEP = frozenset(b"EDID NAME DATA XSCL".split())
_WC_FID = frozenset(b"LTMP XEZN XLCN WNAM CNAM NAM2 NAM3 ZNAM XCWT XOWN XGLB XILL XCCM XCAS XCMO XCIM".split())
def build_udr_undelete_patch(ctx, dr_report, order, visible, *, out_dir=None, max_masters=250):
    import modops_conflict_patch as cp
    from modops_decision_engine import compact_masters
    folder = Path(out_dir) if out_dir else mp(ctx, UDR_PATCH_MOD)
    def res(st, pl, nr):
        for q in (folder.glob("ModOps_UDR_Undelete_*.esp") if isd(folder) else ()):
            if cfnin(q.name, cfs(pl)): unlink_ok(q)
        return mk("mod status plugins records", UDR_PATCH_MOD, st, pl, nr)
    if not (tgs := {(cf(o), i16(str(oi)) & 0xFFFFFF): cf(gs(r, "plugin"))
            for k in ("winning", "winning_persistent") for r in gseq(gd(dr_report, "udr"), k)
            if is_dict(r) and (o := r.get("origin")) and (oi := r.get("object_id"))}):
        return res("EMPTY", [], 0)
    roots = ([m2(ctx, "overwrite")] if ga(ctx, "mo2") and isd(m2(ctx, "overwrite")) else []) + (
        [mp(ctx, m) for m in reversed(ordered_mods(ctx.profile_dir))]
        if ga(ctx, "mo2") and ga(ctx, "profile_dir") and isf(pf(ctx, "modlist.txt")) else []
    ) + ([gm(ctx, "Data")] if ga(ctx, "game") and isd(gm(ctx, "Data")) else [])
    sidx = cp._build_str_idx(uniq(roots)) if roots else None
    anc = {}
    cells = {}
    wrlds = {}
    def _k(ns, f): return (_origin(ns, f), f & 0xFFFFFF)
    for pk in (pos := {cf(n): i for i, n in enumerate(order) if cfin(n, visible)}):
        try:
            with _plugin_buf(pp := sub2(visible, pk, "path")) as (buf, sz, hd):
                ns = [*map(cf, hd["masters"]), pk]
                loc = bool(_u32(buf, 8) & 0x80)
                st_ = None
                def _clean(tg, subs):
                    nonlocal st_
                    out = []
                    for t, p in subs:
                        if tg == b"WRLD" and t == b"OFST": continue
                        if loc and t == b"FULL" and leq(p, 4):
                            if not (sid := _u32(p)): continue
                            try: val = (st_ := st_ or cp.StringTables(pp, roots, index=sidx)).table("strings").get(sid)
                            except cp.Skip: val = None
                            if val is None: continue
                            p = enc_u(try_or(lambda: val.decode("utf-8"), val.decode("cp1252", "replace"), UnicodeDecodeError)) + b"\0"
                        ap(out, t, p)
                    return out
                def _wk(at, end, wc, cc):
                    while at + 24 <= end:
                        tg, n, fl, f = _4SIII(buf, at)
                        if tg == b"GRUP":
                            if n < 24 or at + n > end: break
                            _wk(at + 24, at := at + n, _k(ns, fl) if f == 1 else wc, _k(ns, fl) if f in {6, 8, 9} else cc)
                            continue
                        if (re_ := at + 24 + n) > end: break
                        rk = _k(ns, f)
                        if not fl & 0x1020 and (tg in {b"CELL", b"WRLD"} or (tg in _UDR_TYPES and rk in tgs)) and (not fl & COMPRESSED or at + 28 <= re_):
                            try:
                                subs = list(iter_subrecords(_zdec(buf[at + 28:re_]) if fl & COMPRESSED else buf[at + 24:re_]))
                                if tg in {b"WRLD", b"CELL"}:
                                    dst = wrlds if tg == b"WRLD" else cells
                                    if not (fl & 0x4000 and rk in dst): dst[rk] = (fl & ~COMPRESSED, _clean(tg, subs), ns, _u16(buf, at + 20) or 44)
                                else: anc[rk] = (tg, fl, subs, ns, wc, cc)
                            except _READ_Z: pass
                        at = re_
                _wk(hd["start"], sz, None, None)
        except READ_ERRORS: pass
    def _fo(t, p):
        return ((0,) if t in _WC_FID and lge(p, 4) else range(0, len(p) - 3, 4) if t == b"XCLR"
                else range(8, len(p) - 7, 8) if t == b"RNAM" and lge(p, 8) else ())
    def _srefs(subs, ns): return {_origin(ns, fv) for t, p in subs for o in _fo(t, p) if (fv := _u32(p, o))}
    def _nf(t, p): return _u32(p) if t == b"NAME" and lge(p, 4) else 0
    parts = []
    vis_set = set(pos)
    for rk, (tg, fl, subs, ns, wc, cc) in sitems(anc):
        if cc not in cells or (wc is not None and wc not in wrlds): continue
        hs = [(t, p[:8] + _pk("<f", -3e4) + p[12:] if tg != b"ACHR" and t == b"DATA" and lge(p, 12) else p) for t, p in subs if t in _UDR_KEEP]
        deps = ({rk[0], cc[0], tgs[rk], "skyrim.esm", *([wc[0]] if wc else ())}
                | {_origin(ns, fv) for t, p in hs if (fv := _nf(t, p))}
                | _srefs(*cells[cc][1:3]) | (_srefs(*wrlds[wc][1:3]) if wc else set()))
        if not (deps <= vis_set) or lgt(deps, max_masters): continue
        if not parts or lgt(sub2(parts, -1, 1) | deps, max_masters): ap(parts, [], set())
        ap(sub2(parts, -1, 0), rk, tg, (fl & ~0x40020) | 0x800, hs, ns, wc, cc)
        sub2(parts, -1, 1).update(deps)
    if not parts: return res("EMPTY", [], 0)
    mkdirs(folder)
    plgs = []
    gr = cp._grup
    def rc(tg, fl, fi, b, fv=44): return tg + _pk('<IIIIHH', len(b), fl, fi, 0, fv, 0) + b
    for idx, (part, pu) in enumerate(parts, 1):
        ms, fid = compact_masters(pu, pos)
        def _ps(subs, ns):
            out = []
            for t, p in subs:
                if os_ := _fo(t, p):
                    b = bytearray(p)
                    for o in os_:
                        if fv := _u32(p, o): b[o:o + 4] = _pk("<I", fid(_k(ns, fv)))
                    p = bytes(b)
                out.append(pack_subrecord(t, p))
            return b"".join(out)
        bw = {}
        bi = {}
        xesp = pack_subrecord(b"XESP", _pk("<II", fid(("skyrim.esm", 0x14)), 1))
        for rk, tg, nf, hs, ns, wc, cc in part:
            push(sdd(sdd(bw, wc) if wc else bi, cc), 8 if nf & 0x400 else 9, rc(tg, nf, fid(rk), b"".join(
                pack_subrecord(t, _pk("<I", fid(_k(ns, fv))) + p[4:] if (fv := _nf(t, p)) else p) for t, p in hs) + xesp))
        def cb(ck, gts):
            cfl, csubs, cns, cfv = cells[ck]
            return rc(b'CELL', cfl, (cf_ := fid(ck)), _ps(csubs, cns), cfv) + gr(
                cf_, 6, b"".join(gr(cf_, gt_, b"".join(gts[gt_])) for gt_ in (8, 9) if gts.get(gt_)))
        wblks = []
        for wk, cm in sitems(bw):
            wfl, wsubs, wns, wfv = wrlds[wk]
            pers = []
            ext = []
            for ck, gts in cm.items():
                if (xc := nx((p for t, p in sub2(cells, ck, 1) if t == b"XCLC" and lge(p, 8)))) is None: pers.append(cb(ck, gts))
                else: ap(ext, _up("<ii", xc), cb(ck, gts))
            wblks.append(rc(b"WRLD", wfl, wf := fid(wk), _ps(wsubs, wns), wfv) + gr(
                wf, 1, b"".join(pers) + (cp._nested_blocks(ext, cp.exterior_labels, 4, 5) if ext else b"")))
        ch = (cp._cell_group([(fid(ck), cb(ck, gts)) for ck, gts in bi.items()]) if bi else b"") + (gr(b"WRLD", 0, b"".join(wblks)) if wblks else b"")
        p_ = n_ = 0
        while p_ + 24 <= len(ch):
            tg_, sz_ = _up("<4sI", ch, p_)
            n_ += 1
            p_ += 24 if tg_ == b"GRUP" else 24 + sz_
        arb_p(folder / (pn := ('ModOps_UDR_Undelete_%s.esp' % idx)),
              cp._tes4_bytes([cp.encode_master(sub2(visible, m, "name")) for m in ms], n_, description=b"ModOps UDR\0") + ch)
        plgs.append(pn)
    return res("GENERATED", plgs, sum(len(p) for p, _ in parts))
def build_seq_overrides(ctx, order, visible, *, out_dir=None, have_assets=None):
    folder = (Path(out_dir) if out_dir else mp(ctx, SEQ_MOD)) / "Seq"
    win_q = {}
    pk_q = {}
    has_info = set()
    for pk in (cf(nm) for nm in order if cfin(nm, visible)):
        try:
            with _plugin_buf(sub2(visible, pk, "path")) as (buf, sz, hd):
                own_i = len(ns := [*map(cf, hd["masters"]), pk]) - 1
                for p, tg, fl, f, end, _ in iter_records(buf, sz, hd["start"], top=(b"QUST", b"DIAL")):
                    if not f or fl & 0x1000: continue
                    if tg == b"INFO":
                        if not fl & 0x20 and (f >> 24) >= own_i: has_info.add(pk)
                    elif tg == b"QUST":
                        rk = (_origin(ns, f), f & 0xFFFFFF)
                        if fl & 0x20: win_q[rk] = False
                        elif not fl & COMPRESSED or p + 28 <= end:
                            try:
                                win_q[rk] = lge((dn := nx((v for _, v in iter_subrecords(
                                    _zdec(buf[p + 28:end]) if fl & COMPRESSED else buf[p + 24:end], wanted={b"DNAM"}))) or b""), 2) and bool(_u16(dn) & 1)
                                if pk not in BASE_GAME_PLUGINS: push(pk_q, pk, (rk, f))
                            except _READ_Z: pass
        except READ_ERRORS: pass
    wr = {}
    by_stem = {}
    for nm in order:
        if (pk := cf(nm)) not in visible or pk in BASE_GAME_PLUGINS or (sk := cf(pstem(nm))) in by_stem: continue
        if sf := sorted({f for rk, f in gt(pk_q, pk) if win_q.get(rk)}):
            wr[sn := pstem(nm) + ".seq"] = sf
            by_stem[sk] = (pk, sn)
            arb_p(folder / sn, _pk('<%sI' % len(sf), *sf))
    for q in (folder.glob("*.seq") if isd(folder) else ()):
        if cfnin(q.name, cfs(wr)): unlink_ok(q)
    hcf = smap(slcf, have_assets) if have_assets is not None else None
    return mk('mod seq_files voices_missing', SEQ_MOD, wr,
            [sn for pk, sn in by_stem.values() if hcf is not None and pk in has_info
             and nany((wraps(a, 'sound/voice/%s/' % pk, ('.fuz', '.wav', '.xwm')) for a in hcf))])
def watched(ctx, entries):
    config = (root := REPO_ROOT) / "config"
    states = m2(ctx, 'modops/states')
    mod_dir = _mod(ctx)
    names = set(CONFIG_FILES) | ({p.name for p in config.glob("*.json")} if isd(config) else set())
    files = {**{f"config/{name}": p for name in sorted(names) if (p := config / name).is_file()},
            **{f"tools/{p.name}": p for p in sorted((root / "tools").glob("*.py"))}, **{f"qa_coc/{name}": p for name in _QT1076
                    if (p := Path(root, "tools/qa_coc", name)).exists()}, **{f"profile/{name}": p for name in OUTPUT_FILES if (p := pf(ctx,
                            name)).exists()}, **({f"state/{p.name}": p for p in sorted(states.glob("*.json"))} if isd(states)
                                    else {}), **({"engine": exe} if (exe := gm(ctx, "SkyrimSE.exe")).is_file() else {})}
    from modops_done import _grass_cache_status
    metadata = mkd('selected members game_runtime profile grass_cache', sorted(smap(cfn, entries)),
            sorted(_low(p) for p in mod_dir.iterdir()
                    if isd(p)), str(gm(ctx, "SkyrimSE.exe")), str(ctx.profile_dir), _grass_cache_status(
                            ctx))  # every winning mod file is in the fast path's own install digest
    absent_opt = []
    for e in entries:
        ban((folder := mod_dir / (_c0 := e["name"])).is_symlink() or (hasattr(folder, "is_junction") and folder.is_junction())
            or (nisd(folder) and gnin(e, "kind", _QT4)), 'missing or linked managed mod: ' + _c0, OSError)
        if nisd(folder):
            absent_opt.append(cfn(e))
            continue
        if (receipt := folder / ".modops-install.json").is_file(): files["receipt/" + _c0] = receipt
    if absent_opt: metadata["absent_optional"] = sorted(absent_opt)
    return metadata, files
OVERLAY_MOD = "ModOps - CHT Lstring Repair"
def cht_owned(name): return "cht" in (f := cf(name)) or f.startswith(_QT3)
def _child(folder, name): return _attempt(lambda: _named(folder.iterdir(), name))
def find_defects(mo2, enabled_lowest_first, *, skip=(OVERLAY_MOD,), owned=cht_owned, cache=None):
    owners = generator_owners(Path(mo2, "mods"))
    rows = []
    for item in plugin_paths(Path(mo2), None, cf_excl(enabled_lowest_first, _folded(skip))).values():
        mod, path = gv(item, 'provider path')
        if not owned(mod) or is_foreign_generator_output(path.name, mod, owners): continue
        try: st = path.stat()
        except OSError: continue
        if (scan := cache.get(ident := (str(path), st.st_size, st.st_mtime_ns)) if cache is not None else None) is None:
            scan = ls_scan_plugin(path)
            if cache is not None: cache[ident] = scan
        if (kind := classify(scan)) != "ok": ap_d(rows, 'plugin mod path class inline ids bad_ids errors', path.name, mod, path, kind, vl(scan,
                "inline"), scan["ids"], vl(scan, "bad_ids"), scan["errors"])
    return rows
def quarantine(ctx, entries, *, dry_run=False, now=None):
    result = mkd('moved deleted adopted bytes_deleted regenerate mod', [], [], [], 0, any(plki((rows := scan(ctx, entries)), "regenerate")),
            OW_QUARANTINE_MOD)
    if dry_run or not rows:
        if dry_run and rows: print('[overwrite] DRY-RUN: %s stale overwrite file(s) would be removed' % len(rows))
        return result
    stamp = _now_ts(now)
    overwrite = m2(ctx, "overwrite")
    receipt_path = (folder := _mod(ctx, OW_QUARANTINE_MOD)) / OW_RECEIPT
    receipt = None
    for row in rows:
        source = overwrite.joinpath(*sp_s((_c0 := row["path"])))
        low_p = cfk(row, "path")
        if veq(row, "reason", "NESTED_DATA") and wraps((low_p[5:] if low_p.startswith("data/") else low_p), "skse/plugins/", OW_USER_CONFIG_EXT):
            parent = (stripped := _c0[5:] if cf_start(_c0, 'data/') else _c0).rpartition('/')[0]
            mods = _mod(ctx)
            gen_s = {cfn(e) for e in entries if geq(e, "kind", "generated")} | {cf(OW_QUARANTINE_MOD)}
            if (owner := None if lne((owners := [f for f in (sorted(_real_dirs(mods)) if parent and isd(mods) else ()) if cfnin(f.name, gen_s)
                    and isd(f.joinpath(*sp_s(parent)))]), 1) or exi(owners[0].joinpath(*sp_s(stripped))) else owners[0]) is not None:
                try: shutil.move(str(source), str(owner.joinpath(*sp_s(stripped))))
                except OSError: pass
                else:
                    vapp(result, "adopted", _c0)
                    pfm('[overwrite] moved {} into {}', _c0, owner.name)
                    continue
        elif nsw(row["reason"], "SETTINGS_"):
            try:
                size = fsz(source)
                source.unlink()
            except OSError: pass
            else:
                vapp(result, "deleted", _c0)
                result["bytes_deleted"] += size
                pfm('[overwrite] deleted {} ({})', _c0, row['reason'])
                continue
        if receipt is None:
            mkdirs(folder)
            receipt = _load_receipt(receipt_path)
            if nexi(folder / "meta.ini"): wtext(folder / "meta.ini", "[General]\ncategory=0\n")
        dst = folder.joinpath(*sp_s(_c0))
        idx = 0
        while exi(dst): dst = dst.with_name('{}.dup{}'.format(dst.name, idx := idx + 1))
        mkdirp(dst)
        digest = hash_file(source)
        size = fsz(source)
        shutil.move(str(source), str(dst))
        vapp(receipt, "files", mkd('path stored_as reason sha256 bytes at', _c0, relp(dst, folder), row["reason"], digest, size, stamp))
        vapp(result, "moved", _c0)
        pfm('[overwrite] quarantined {} ({}) -> {}', _c0, row['reason'], OW_QUARANTINE_MOD)
    if receipt is not None: _write_receipt(receipt_path, receipt)
    _prune_empty_dirs(overwrite)
    return result
def prune(mo2, enabled_lowest_first, *, dry=False, profile_dir=None):
    if nisd((repair := Path(mo2, "mods", REPAIR_MOD))) or repair.is_symlink(): return {"status": "ABSENT"}
    if cfnin(REPAIR_MOD, _folded(enabled_lowest_first)): return {"status": "DISABLED"}
    fp = fingerprint((work := _shim("modops_repair").plan(mo2, enabled_lowest_first, profile_dir))["found"])
    old = read_json_or((receipt := repair / REPAIR_RECEIPT), {}, encoding="utf-8")
    if is_dict(old) and geq(old, "schema", REPAIR_SCHEMA) and geq(old, "fingerprint", fp) and nv(work, "drop") and nv(work,
            "restore"): return {"status": "CURRENT"}
    counts = {"dropped": vl(work, "drop"), "restored": vl(work, "restore"), "kept": vl(work, "keep")}
    if dry: return {"status": "DRY", **counts}
    for kind, src_map, base, dst in (("drop", work["live"], repair, work["store"]), ("restore", work["stored"], work["store"], repair)):
        for row in work[kind]:
            target = dst / (src := src_map[row["path"] if kind == "drop" else row]).relative_to(base)
            mkdirp(target)
            os.replace(src, target)
    for base, dirs, files in os.walk(repair, topdown=False):
        if base != str(repair) and not dirs and not files: os.rmdir(base)
    atomic_replace_bytes(receipt, enc_u(_jd(mkd('schema fingerprint kept dropped', REPAIR_SCHEMA, fp, (kept_total := counts["kept"] + counts["restored"]),
            counts["dropped"]), indent=1)))
    return mkd('status dropped restored kept', "PRUNED", counts["dropped"], counts["restored"], kept_total)
def collect_save_plugins(ctx, *, all_profiles=False):
    previous = raw_sc["entries"] if is_dict((raw_sc := read_json_or(
            (cache_path := _pf(ctx, "modops-save-cache.json")), {}))) and geq(raw_sc, "schema", SAVE_CACHE_SCHEMA) and gt_d(raw_sc,
            "entries") else {}
    plugins = set()
    unknown = []
    reports = []
    parsed_saves = 0
    try: roots = save_roots(ctx, all_profiles=all_profiles)
    except _E_OV as exc: return set(), [f"MO2_PROFILE_INVENTORY_UNVERIFIED: {ename(exc)}"], []
    active_roots = [r.resolve() for r in roots]
    latest = {k: v for k, v in previous.items() if (f := Path(k)).is_file() and nany(map(f.is_relative_to, active_roots))}
    def fail_row(p, err=None):
        unknown.append(str(p) if err is None else err)
        ap_d(reports, 'path verified full light', p, False, 0, 0)
    for idx, root in enumerate(roots):
        if _linked(root): unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {root}")
        elif isd(root):
            try: files, unsafe = _recursive_ini_saves(root) if idx == 0 else (sorted(root.glob("*.ess")), [])
            except OSError:
                files = []
                unsafe = [f"SAVE_DIRECTORY_UNVERIFIED: {root}"]
            unknown.extend(unsafe)
            for file in files:
                if _linked(file):
                    fail_row(file, f"SAVE_PATH_UNVERIFIED: {file}")
                    continue
                try:
                    stat = file.stat()
                    identity = str(file.resolve())
                except _E_OV:
                    fail_row(file)
                    continue
                detail = None
                if is_dict((ent := previous.get(identity))) and gis(ent, "verified") and nany(nint(ent.get(ek)) or vne(ent, ek, getattr(stat, sk))
                        for ek, sk in _QT300):
                    fl_, lt_ = gg(ent, 'full light')
                    if (is_list(fl_) and is_list(lt_) and lle(fl_, 255) and lle(lt_, MAX_LIGHT)
                            and nany(ntext(n) or not n or '\x00' in n or not cf_end(n, PLUGIN_EXTS) for n in fl_ + lt_)
                            and leq(_folded(fl_ + lt_), len(fl_) + len(lt_)) and geq(ent, 'names_sha256', sha256_json([fl_, lt_]))):
                        detail = {'verified': True, 'full': list(fl_), 'light': list(lt_)}
                if detail is None:
                    detail = save_details(file)
                    if (parsed_saves := parsed_saves + 1) % 25 == 0:
                        try: pfm('[saves] scanned {} save headers (cold parse; cache hits omitted)', parsed_saves, flush=True)
                        except OSError: pass
                    if _attempt(lambda: any(getattr(file.stat(), k) != getattr(stat, k) for k in _QT2), True): detail = _unverified_save()
                if nv(detail, "verified"):
                    fail_row(file)
                    continue
                full, light = gv(detail, 'full light')
                ap_d(reports, 'path verified full light', file, True, len(full), len(light))
                latest[identity] = mkd('verified mtime_ns ctime_ns size full light names_sha256', True, stat.st_mtime_ns, stat.st_ctime_ns,
                        stat.st_size, full, light, sha256_json([full, light]))
                plugins.update(map(cf, full + light))
    if latest != previous:
        try: write_json(cache_path, {"schema": SAVE_CACHE_SCHEMA, "entries": latest}, indent=2, sort_keys=False)
        except OSError: pass
    return plugins, unknown, reports
LEAN_SCHEMA = "modops.lean.v1"
_META_FILES = set(_VT["meta_files"])
_UNSAFE_SHADOW_EXT = vt(_VT, "unsafe_shadow_ext")
def _prof_dirs(ctx): return _attempt(lambda: list(_real_dirs(m2(ctx, "profiles"))), [])
def os_backup_victims(ctx):
    out = []
    for folder in (*_prof_dirs(ctx), ctx.backup):
        if nisd(folder): continue
        files = sk((p for p in folder.glob("os-optimize-backup-*.json") if isf(p) and not is_link(p)), lambda p: (_mtime(p), p.name), rev=True)
        non_empty = [(p, d["steps"]) for p in files if is_dict(d := read_json_or(p, {})) and gt_l(d, "steps") and d["steps"]]
        seen_steps = set()
        keep = {sub2(non_empty, 0, 0)} if non_empty else set()
        for p, steps in reversed(non_empty):
            if names := {gs_s(s, "name") for s in steps if og(s, "name")} - seen_steps:
                keep.add(p)
                seen_steps |= names
        out += [(p, folder) for p in files if p not in keep]
    return out
def retired_owned_mod_victims(ctx, entries):
    if not ga(ctx, "catalogue") or nisf(ctx.catalogue): return []
    if ndict((raw := read_json_or(ctx.catalogue, {}))) or nlist(raw.get("entries")): return []
    active_cat = {cfn(e) for e in (entries or ()) if og(e, "name")}
    active_prof = _profile_modlists(ctx, exclude=ctx.profile_dir)
    switched = _attempt(lambda: __import__("modops_saves").switched_off(ctx), set())
    disabled = {cfn(e) for e in raw["entries"] if is_dict(e) and gt_s(e, "name") and e.get("enabled",
        True) is False and gnis(e, "keep_installed")}
    mods = _mod(ctx)
    is_imm = __import__("modops_adopt").is_adopted_immutable
    return [
        f for f in _attempt(lambda: sdir(mods), [])
        if isd(f) and not is_link(f) and not is_imm(f.name, ctx)
        and (k := ncf(f)) in disabled and k not in active_cat and k not in active_prof
        and k not in switched and isf(f / ".modops-install.json")
    ]
def shadowed_mod_victims(ctx, entries):
    if not entries or nisf(_pf(ctx, "modlist.txt")): return []
    if not ga(ctx,
            "catalogue") or nisf(Path(ctx.catalogue)) or pres(ctx.catalogue) == (_modops().ROOT / 'config/modlist-catalog.json').resolve(): return []
    baseline = {cf(og(x, "name", x)) for x in (gseq(raw_cat, "stability_baseline")) if x} if is_dict((raw_cat := read_json_or(ctx.catalogue, {}))) else set()
    other_prof = _profile_modlists(ctx, exclude=ctx.profile_dir)
    by_name = {cfn(e): e for e in entries if og(e, "name")}
    depended = {cf(r) for e in entries if is_dict(e) for k in _QT1077
            for r in (e.get(k) if gt_l(e, k) else ([e[k]] if gt_s(e, k) else ()))} | baseline | other_prof
    ordered = ordered_mods(ctx.profile_dir)
    mods = _mod(ctx)
    seen = set()
    victims = []
    def _scan_mod_rels(name):
        entry = by_name.get(cf(name))
        low = cf(name)
        if nisd((folder := mods / name)) or is_link(folder) or (entry and gin(entry, "kind",
                _QT1078)) or name.startswith("ModOps - ") or low.endswith(_QT1079) or any(isf(folder / r) for r in (*GENERATOR_RECEIPTS,
                        ".modops-repair.json")): return
        return folder, entry, low, (rels := [r for r, _e in scan_tree(folder, skip_dirs=_QT155) if nsw(r, ".modops-") and r not
                in _META_FILES]), nany((r.endswith(_UNSAFE_SHADOW_EXT) for r in rels))
    for item in pmap(_scan_mod_rels, reversed(ordered)):
        if item is None: continue
        folder, entry, low, rels, safe = item
        if (safe and rels and entry and not __import__("modops_adopt").is_adopted_immutable(entry, ctx)
                and low not in depended and isf(folder / ".modops-install.json") and all_in(rels, seen)):
            victims.append(folder)
        else: seen.update(rels)
    return victims
def work_victims(ctx, now):
    auto = m2(ctx, 'modops/autogen')
    rows = []
    def done(name): return _attempt(lambda: read_json(_pf(ctx, 'modops-%s-auto.json' % name)).get("status"), "") == "CURRENT"
    if done("lod"):
        rows += [(p, auto / "lod") for p in _attempt(lambda: list(_real_dirs(auto / "lod")), [])]
        for tool in _attempt(lambda: [d for d in _real_dirs(ctx.tools) if _low(d).startswith("dyndolod")], []):
            rows += [(p, p.parent) for p in (tool / "TexGen_Output", tool / "DynDOLOD_Output", tool / 'Edit Scripts/Export') if isd(p)]
    if done("easynpc") and isd(auto / 'easynpc/output'): ap(rows, auto / 'easynpc/output', auto / "easynpc")
    if local := env("LOCALAPPDATA"):  # builds of the test plugin; the build script makes them again
        rows += [(p, p.parent) for p in Path(local, 'DragonBreak/qa_coc_deps').glob("build-*") if isd(p) and now - fmtime(p) > 14 * 86400]
    cache = m2(ctx, "overwrite/SKSE/Plugins/FasterFileCopy_cache")  # unpacked archives: those of removed mods
    if unpacked := _attempt(lambda: list(cache.glob("*.decomp")), []):
        archives = {ncf(p) for root in (*_mod(ctx).glob("*"), *([gm(ctx, "Data")] if ga(ctx,
            "game") else [])) if isd(root) for p in root.glob("*.bsa")}
        rows += [(p, cache) for p in unpacked if archives and _low(p).removesuffix(".decomp") not in archives]
    tmp_roots = (ctx.profile_dir, m2(ctx, "modops"), ctx.backup, ga(ctx, "downloads"), ga(ctx, "download_cache"))
    bak_r = {Path(f) for f in tmp_roots[:2] if f}
    dl_r = {Path(f) for f in tmp_roots[3:] if f}
    for folder in dict.fromkeys(Path(f) for f in tmp_roots if f):
        if isd(folder) and not is_link(folder):
            for p in _attempt(lambda d=folder: list(d.iterdir()), []):
                if nisf(p) or is_link(p): continue
                low = _low(p)
                if now - _mtime(p) > TEMP_MAX_AGE and (
                        low.endswith(_QT1) or folder in bak_r and low.endswith(_QT_BAK)
                        or folder in dl_r and low.endswith(_QT_ARC_META) and (base := p.name[:-5])
                        and nany((exi(p.with_name(base + s)) for s in _QT304))):
                    ap(rows, p, folder)
    for root in dict.fromkeys(Path(r) for r in (m2(ctx, "modops"), ga(ctx, "tools")) if r):
        if isd(root) and not is_link(root):
            rows += [(p, root) for p in _attempt(lambda r=root: list(r.rglob("__pycache__")), []) if isd(p) and not is_link(p)]
    return rows
def lean_run(ctx, *, dry=None, now=None, runner_dir="auto", temp_dir=None, protect=(), entries=None):
    dry = bool(ctx.dry) if dry is None else dry
    stamp = time.time() if now is None else now
    state = _Run(dry)
    protected = {_low(Path(p)) for p in protect}
    def drop(paths, root, rule):
        for p in paths:
            if _low(p) in protected: inc(state.kept, rule + "_protected")
            else: state.remove(p, root, rule)
    kept_qa = 0
    qa_roots = [profile / sub for profile in _prof_dirs(ctx) for sub in _QT0]
    if ga(ctx, "backup"): qa_roots.append(bk_p(ctx, "qa-runs"))
    for root in qa_roots:
        if nisd(root): continue
        victims, kept = qa_run_victims(root, KEEP_QA_RUNS)
        kept_qa += len(kept)
        drop(victims, root, "qa_evidence")
    state.kept["qa_runs"] = kept_qa
    if (runner := default_runner(ctx) if runner_dir == "auto" else (Path(runner_dir) if runner_dir else None)) is not None and isd(runner):
        victims, state.kept["runner_runs"] = runner_victims(runner)
        drop(victims, runner, "runner_log")
    victims, kept = backup_victims(ctx)
    upd_k(state.kept, 'snapshots save_backups', g0(kept, 'snapshot'), g0(kept, 'saves'))
    drop(victims, ctx.backup, "backup")
    drop(temp_victims(temp := Path(temp_dir) if temp_dir else Path(tempfile.gettempdir()), stamp), temp, "temp")
    if (temp_dir is None and (local := env("LOCALAPPDATA"))) and ((stale := Path(local, 'DragonBreak/models-tmp')).is_dir() and not is_link(stale)):
        try: os.listdir(stale)
        except OSError as exc: ap_d(state.failed, 'path rule error', str(stale), "models_temp", ename(exc))
        else: drop(temp_victims(stale, stamp), stale, "models_temp")
    for path, root in replace_snapshot_victims(ctx, stamp): drop([path], root, "replace_snapshot")
    for path, root in (*work_victims(ctx, stamp), *os_backup_victims(ctx)): drop([path], root, "os_backup" if path.name.startswith("os-optimize-backup-") else "work_copy")
    try: cleaned = cleanup(ctx, dry_run=dry, now=stamp)
    except OSError: cleaned = {"files": 0, "bytes": 0, "mod_removed": False}
    if (_c1 := cleaned["files"]):
        ap_d(state.removed, 'path rule files bytes', str(_mod(ctx, OW_QUARANTINE_MOD)), "overwrite_quarantine", _c1, cleaned["bytes"])
        state.files += _c1
        state.bytes += cleaned["bytes"]
    try:
        entries = list(entries) if entries is not None else _modops().read_catalogue(ctx)
        keep_names = smap(cfn, entries)
    except Exception: entries, keep_names = _QT156
    _c0 = ctx.catalogue
    mod_d = _mod(ctx)
    if keep_names is not None:
        from modops_translate import FILL_MOD
        keep_all = (set(keep_names) | _profile_modlists(ctx)
                    | {"skse scripts", cf(FILL_MOD), cf(FONT_MOD), "modops - cht lstring repair", "modops - face forward", "modops - conflict patch"})
        if cfg := _modops()._configured_grass_output(ctx): keep_all.add(cf(cfg))
        drop(_attempt(lambda: [f for f in sdir(mod_d) if isd(f) and not is_link(f) and _low(f) not in keep_all and new(f.name, "_separator")
                and nany((True for _ in f.iterdir()))], []), mod_d, "empty_mod")
        drop((retired := retired_owned_mod_victims(ctx, entries)), mod_d, "retired_mod")
        drop((shadowed := shadowed_mod_victims(ctx, entries)), mod_d, "shadowed_mod")
        if not dry and (gone := [p.name for p in (*retired, *shadowed) if nexi(p)]):
            try: _modops().drop_modlist_entries(ctx, gone)
            except OSError: pass
            if (shad_keys := {ncf(p) for p in shadowed if nexi(p)}) and ga(ctx,
                    "catalogue") and isf(_c0) and pres(_c0) != (_modops().ROOT / 'config/modlist-catalog.json').resolve():
                try:
                    for row in gseq((raw := read_json(_c0)), "entries"):
                        if is_dict(row) and gcf(row, "name") in shad_keys:
                            row["enabled"], row["exclude_reason"] = _QT157
                            row.pop("tier", None)
                    _modops().write_catalogue(_c0, raw)
                except (OSError, ValueError): pass
    unknown = []
    if entries is not None and any(f and isd(f) for f in (ctx.downloads, ga(ctx, "download_cache"))):
        m = _modops()
        seen_rm = plks(state.removed, "path")
        try:
            spent, unknown = m.archive_victims(ctx, entries)
            for p in [*[q for arc in ([a for a, _ in spent] if dry else m.record_spent(ctx, spent)) for q in (arc, sfx_p(arc, ".meta")) if isf(q)],
                    *m.stale_partials(ctx)]:
                if str(p) not in seen_rm: drop([p], p.parent, "archive")
        except (OSError, ValueError, KeyError, TypeError): pass
        for root in filter(None,
                (ctx.downloads,
                        ga(ctx, "download_cache"))): drop([p for p in (root / m.QUARANTINE_DIR).glob("*") if isf(p)
                                and p.name != "quarantine.json" and stamp - _mtime(p) > 7 * 86400], root / m.QUARANTINE_DIR, "quarantine")
        drop(sk(_c0.parent.glob(_c0.name + ".backup-2*"), ag('name'), rev=True)[3:], _c0.parent, "catalogue_backup")
    report = mkd('schema dry_run removed_files removed_bytes removed failed kept orphans_reported overwrite_quarantine', LEAN_SCHEMA, dry, state.files,
            state.bytes, state.removed, state.failed, state.kept, 
            (orphans := _attempt(lambda: {"mods": names(sub2(_modops()._prune_plan(ctx, entries, False), 1, "mods")), "archives": [{"name": p.name,
            "bytes": fsz(p)} for p in unknown]} if entries is not None else {"mods": [], "archives": []}, {"mods": [], "archives": []}, Exception)), cleaned)
    if isd(ctx.profile_dir) and not dry:
        try: _modops().write_json(_pf(ctx, "modops-lean.json"), report)
        except OSError: pass
    freed = Counter()
    for row in state.removed: freed[vp(row, "path").drive.upper() or "/"] += row["bytes"]
    print(('[lean] %s空間：' % ('可以釋放' if dry else '已釋放')) + ("、".join('{} {:.2f} GB'.format(d, n / 2**30) for d,
            n in sitems(freed)) or "沒有多餘的檔案") + (('（%s 個檔案）' % state.files) if state.files
                    else "") + ('；保留 {:.2f} GB 已無法再下載的壓縮檔'.format(n / 2**30) if (n := getattr(ctx, "_last_copies", 0)) else ""))
    if orphans["mods"] or orphans["archives"]: print('[lean] 只回報、不刪除：{} 個來源不明的模組資料夾、{} 個來源不明的壓縮檔（{:.2f} GB）'.format(vl(orphans, 'mods'), vl(orphans,
            'archives'), sum_p(orphans['archives'], 'bytes') / 2**30))
    return report
def face_coverage(produced, esp_name, mods_dir, mods_lowest_first, game_data=None, plugin_names=None, output_mod=None, implicit=None):
    model = FaceModel(mods_dir, mods_lowest_first, game_data, plugin_names, _named(Path(produced).rglob("*.esp"), esp_name), esp_name, produced, output_mod,
            implicit=implicit)
    result = (mkd('on off overrides head_candidates tint_only overridden_later new_mismatches inherited_tint left_to_face_forward', {}, {},
            len(model.out_rows), [], 0, 0, [], [], []))
    with_output = {}
    for on in _QT158:
        counts = {}
        for key in sorted(model.out_rows):
            verdict, win, row, plugin, _src, geom, diff = model.assess(key, on)
            if on:
                with_output[key] = (verdict, win, row, diff, geom)
                if win is not None and win != model.own: result["overridden_later"] += 1
                if verdict == "mismatch":
                    if diff & HEAD_FIELDS: vapp(result, "head_candidates",
                            mkd('edid form winner facegen fields', row["edid"], f"{key[0]}:{key[1]}", win, '{} ({})'.format(plugin, '/'.join(geom[:2])),
                                    sorted(diff)))
                    else: result["tint_only"] += 1
            elif sub2(with_output, key, 0) == "mismatch" and verdict != "mismatch":
                _, owin, orow, odiff, ogeom = with_output[key]
                vapp(result, "inherited_tint"
                        if (odiff == {"TINT"} and owin == model.own and any((rec := r.get(key)) is not None and "TINT" not in face_diff(rec, orow,
                                model.tables) for n, r in model.records.items() if n != model.own)) else "new_mismatches", mkd(
                                        'edid form winner fields without better_without', orow["edid"], '{}:{}'.format(key[0], key[1]), owin, sorted(
                                                odiff), verdict, owin == model.own and vne(ogeom, 0, "output")))
            inc(counts, verdict)
        result["on" if on else "off"] = counts
    if (later := by_vne(result["new_mismatches"], "winner", model.own)):
        result["left_to_face_forward"] = by_vin(later, "form", {f"{k[0]}:{k[1]}" for k, _, s, _ in __import__("modops_faceforward").detect(model) if s})
        result["new_mismatches"] = excl(result["new_mismatches"], result["left_to_face_forward"])
    result["regression"] = bool(result["new_mismatches"])
    return result
def assess_output(produced, log_text, esp_name=ESP_NAME, context=None):
    produced = Path(produced)
    verdict = mkd('complete problems overrides facegen facegen_missing failed_plugins failed_masters', False, [], 0, 0, 0, [], [])
    if (esp := _named(produced.rglob("*.esp"), esp_name)) is None: return {**verdict, "problems": ["MERGED_PLUGIN_MISSING"]}
    try: masters, npcs, _ = read_plugin(esp)
    except READ_ERRORS as exc: return {**verdict, "problems": ["MERGED_PLUGIN_UNREADABLE: " + ename(exc)]}
    upd_k(verdict, 'overrides failed_plugins failed_masters', len(npcs), sorted((failed := {scf(m[1]) for m in FAILED_RE.finditer(log_text or "")})),
            fm := sorted(m for m in masters if cfin(m, failed)))
    if fm: vapp(verdict, "problems", "ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: " + jc(fm))
    if failed:
        _c0 = len((missing := (wanted := {(cf(masters[f >> 24] if lgt(masters, f >> 24) else esp.name),
                ('%08x' % (f & 0xFFFFFF))) for f in npcs}) - facegen_keys(produced)))
        upd_k(verdict, 'facegen facegen_missing', len(wanted) - _c0, _c0)
        if missing and not fm: vapp(verdict, "problems",
                'FACEGEN_MISSING: {} of {} overridden NPCs while analysis failed for '.format(_c0, len(wanted)) + jcs(failed))
    if context:
        try:
            verdict["face_coverage"] = cover = face_coverage(produced, esp.name, context["mods_dir"], context["mods_lowest_first"], 
                    (_c1 := context.get)("game_data"),
                    _c1("plugin_names"), _c1("output_mod"), _c1("implicit_plugins"))
            if cover["regression"]:
                vapp(verdict, "problems",
                        'FACE_COVERAGE_REGRESSION: the output adds face/facegen mismatches on %s NPC(s): ' % len(
                        (new := cover["new_mismatches"])) + jc(('{} {} ({})'.format(m['edid'],
                                m['form'], '/'.join(m['fields'])) for m in new[:10])) + '{} ({} with it, {} without)'.format(', ...' if lgt(new,
                                        10) else '', g0(cover['on'], 'mismatch'), g0(cover['off'], 'mismatch')))
        except (OSError, ValueError, _SE, ImportError) as exc: vapp(verdict, "problems", "FACE_COVERAGE_UNREADABLE: " + ename(exc))
    verdict["complete"] = nv(verdict, "problems")
    return verdict
def drop_npcs(esp, keys):
    names, start = _npc_header(esp)
    out = []
    gone = 0
    head = bytearray((data := rbytes(esp))[:start])
    pos = start
    while lgt(data, pos):
        if (group := data[pos:(end := pos + _u32(data, pos + 4))])[8:12] == b"NPC_":
            kept = []
            at = pos + 24
            while at < end:
                stop = at + 24 + _u32(data, at + 4)
                if (_origin(names, (form := _u32(data, at + 12))), ('%08x' % (form & 0xFFFFFF))) in keys: gone += 1
                else: kept.append(data[at:stop])
                at = stop
            group = pack_grup(b"NPC_", b"".join(kept))
        out.append(group)
        pos = end
    if head[24:28] == b"HEDR": _pki("<I", head, 34, max(0, _u32(head, 34) - gone))
    atomic_replace_bytes(esp, bytes(head) + b"".join(out))
    return gone
def assess_and_trim(produced, log_text, context):
    verdict = assess_output(produced, log_text, context=context)
    if not (worse := {tuple(m["form"].split(":")) for m in gseq(gmap(verdict, "face_coverage"), "new_mismatches") if m["better_without"]}): return verdict
    pfm('[autogen] easynpc: {} NPC(s) look right only without it and were left out', drop_npcs(_named(Path(produced).rglob('*.esp'), ESP_NAME), worse))
    return {**assess_output(produced, log_text, context=context), "left_out": sorted(":".join(k) for k in worse)}
def compat_summary(report):
    return (('[compat] runtime %s: ' % report['runtime']) + jc(('{}={}'.format(k, sub2(report, 'counts', k))
            for k in _QT1080)) + '; UNREADABLE paths={}; duplicate DLLs={}; version drift={}'.format(report['unreadable_count'],
                    vl(report, 'duplicates'), sum(bool(m['version_drift']) for m in report['mods']))
            + ('\n[compat] intentional_dll_overrides: ' + "; ".join('{}: {} overrides '.format(i['dll'],
            i['winner']) + jc((n for n in i["providers"] if n != i["winner"])) for i in overrides) if (overrides := gl(report,
                    "intentional_dll_overrides")) else ""))
def dr_summary(report):
    return (
        '[deleted] {}: winning deleted navmeshes {} (official {}, overridden {}); winning deleted references {}, persistent {}; blocking: '
            '{}; load-order cache {}'.format(report['status'], vl((nav := report["navmesh"]), 'winning_deleted'), vl(nav, 'official_winning_deleted'), vl(nav,
                'overridden_deleted'), sub2(report, 'udr', 'winning'), len(sub2(report, 'udr', 'winning_persistent')),
                    jcs(plks(report['blocking'], 'plugin')) or 'none', sub2(report, 'cache', 'load_order'))
    )
def texture_summary(report): return "[textures] purple {purple_count}, degraded {degraded_count}, unreachable {unreachable_count} (report modops-textures.json); {status}; scanned {scanned_meshes} winners".format(**report)
def purple_gate(report):
    def out(*vs): return mkd('status purple_outside_allowlist missing_mesh_count pgpatcher_purple dyndolod_purple mods', *vs)
    if (nlist((rows := og(report, "rows"))) or gne(report, "status", "COMPLETE") or report.get("archive_unverified")
            or any(is_dict(r) and geq(r, "reason", "ARCHIVE_OR_PATH_UNVERIFIED") for r in rows)):
        return out("UNVERIFIED", None, None, None, None, {})
    mods = sdict(Counter(gs_o(r, "mod") for r in rows if is_dict(r) and geq(r, "severity", "PURPLE")))
    mm = sum(1 for r in rows if is_dict(r) and geq(r, "severity", "MISSING_MESH"))
    return out("FAIL" if ((total := sum(mods.values())) or mm) else "PASS", total, mm,
               sum(n for m, n in mods.items() if "pgpatcher" in cf(m)),
               sum(n for m, n in mods.items() if "dyndolod output" in cf(m)), mods)
def gate_line(gate):
    if veq(gate, "status", "UNVERIFIED"): return "[textures] GATE purple outside allowlist UNVERIFIED (scan incomplete)"
    if veq(gate, "status", "PASS"): return "[textures] GATE purple outside allowlist 0 PASS"
    return '[textures] GATE purple outside allowlist {} FAIL (PGPatcher Output {}; top: {}); review before sign-off'.format(
            gate['purple_outside_allowlist'], gate['pgpatcher_purple'], jc(('{} {}'.format(m, n) for m, n in sorted(vit(gate, "mods"), key=lambda kv: (-kv[1],
                    kv[0]))[:5])))
def pgpatcher_purple_signature(profile_dir):
    if ndict((report := read_json_or(Path(profile_dir, "modops-textures.json"), None))) or nlist(rows := report.get("rows")) or gne(report, "status",
            "COMPLETE"): return
    return sha256_bytes(enc_u(jn(meshes + [PGPATCHER_RERUN_TOKEN]))) if (meshes := sorted(gcf(r, "mesh") for r in rows if is_dict(r) and geq(r,
            "severity", "PURPLE") and "pgpatcher" in gcf(r, "mod"))) else None
def profile_winners(ctx):
    return read_plugin_list(pf(ctx, "plugins.txt"), active_only=True), plugin_paths(m2(ctx), gm(ctx) if ctx.game else None,
        ordered_mods(pf(ctx)))
def save_blocker(ctx, plugin, *, owner_override=False, inventory=None, all_profiles=False):
    plugins, unknown, _ = collect_save_plugins(ctx, all_profiles=all_profiles) if inventory is None else inventory
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if unknown else "SAVE_REFERENCES_PLUGIN" if cfin(plugin, plugins) and not owner_override else None
def newest_save_plugin_sets(ctx): return collect_save_plugins(ctx)[:2]
def disable_mods(ctx, mods, *, snapshot_fn=None):
    from modops_stability import _quarantine, _set_mods, _sync_active_plugins_after_isolation
    if not (selected := cf_keep((enabled := [n for n, on in profile_mods(ctx.profile_dir) if on]), cfs(mods))): return
    snap = snapshot_fn() if snapshot_fn else _modops().snapshot(ctx)
    _quarantine(ctx, selected)
    _set_mods(ctx, excl(enabled, selected))
    _sync_active_plugins_after_isolation(ctx)
    return str(snap)
