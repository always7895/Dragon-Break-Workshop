import concurrent.futures, mmap
from pathlib import PureWindowsPath
from modops_shared import use_shared, parse_ess_masters as _ess_masters
from modops_win32 import mft_change_time_ns
use_shared(globals(), 'vfs_rx')

def long_path(path):
    s = _pabs(path)
    return s if not_nt() or lle(s, 240) or s.startswith('\\\\?\\') else '\\\\?\\UNC\\' + s[2:] if s.startswith('\\\\') else '\\\\?\\' + s
READ_ERRORS = (OSError, ValueError, _SE)
_READ_Z = (*READ_ERRORS, _zerr)

def _try(default, fn, *a, err=OSError):
    try:
        return fn(*a)
    except err:
        return default
_up = _upf
_pk = _spk
_u32 = u32
_folded = cfs

def _ow(ctx):
    return m2(ctx, 'overwrite')

def _origin(names, form):
    return names[min(form >> 24, len(names) - 1)]

def _fref(ns, f):
    return (_origin(ns, f), f & 16777215)

def _rdir(p):
    return isd(p) and (not is_link(p))

def _rfile(p):
    return isf(p) and (not is_link(p))

def _ranks(names):
    return {cf(n): i for i, n in enumerate(names)}

def _cf_uniq(names):
    out = {}
    for n in names:
        out.setdefault(cf(n), n)
    return lvals(out)

def _named(paths, name):
    return nx((p for p in paths if ncf(p) == cf(name)))

def _real(path):
    return Path(os.path.realpath(path))

def _real_dirs(root):
    return filter(_rdir, root.iterdir())

def _ls(p, pat=None, rec=False):
    try:
        return list(p.rglob(pat) if rec else p.glob(pat) if pat else p.iterdir())
    except OSError:
        return []

def _rls(p):
    return lflt(_rdir, _ls(p))

def _scandir(p):
    try:
        with os.scandir(p) as it:
            return list(it)
    except OSError:
        return ()

def _pfm(fmt, *a):
    try:
        pfm(fmt, *a, flush=True)
    except _E_OV:
        pass

def _bsa_hit(name, st):
    return name in (st, st + '.bsa') or name.startswith(st + ' - ')

def _lz4_decode(data, expected):
    if data.startswith(b'\x04"M\x18'):
        ban(lne((out := lz4_decompress_frame(data, max_size=expected)), expected), 'BSA expanded size mismatch')
        return out
    return lz4_decompress_block(data, expected, exact=True)

def _inflate(data, limit):
    out = (z := _zobj()).decompress(data, limit + 1)
    return out if z.eof and lle(out, limit) and (not z.unused_data) and (not z.unconsumed_tail) else None
MAX_MEMBER = 134217728
MAX_INDEX = 1000000

class ArchiveUnverified(ValueError):
    pass

def _au(c, m):
    ban(c, m, ArchiveUnverified)

class BSAInventory(list):

    def __init__(self, rows, remainder):
        super().__init__(rows)
        self.remainder = remainder

def _read(file, at, size, total):
    _au(size < 0 or at < 0 or at + size > total or (size > MAX_MEMBER), 'archive range invalid or oversized')
    file.seek(at)
    _au(lne((raw := file.read(size)), size), 'archive read incomplete')
    return raw

def _matches(raw, name):
    try:
        return any((_rc(_resc(name.encode(e)), _RI).search(raw) for e in ('utf-8', 'utf-16le')))
    except UnicodeError as exc:
        raise ArchiveUnverified('unverifiable filename encoding') from exc

def _member(file, at, size, total, compressed, bsa=False, embedded=False, version=104):
    data = _read(file, at, size, total)
    if embedded:
        _au(not data or llt(data, 1 + data[0]), 'truncated embedded BSA filename')
        data = data[1 + data[0]:]
    if not compressed:
        return data
    expected = None
    if bsa:
        _au(llt(data, 4) or (expected := u32(data)) > MAX_MEMBER, 'compressed BSA member invalid length')
        data = data[4:]
    try:
        if bsa and version == 105:
            return _lz4_decode(data, expected)
        _au((unpacked := _inflate(data, MAX_MEMBER)) is None, 'incomplete compressed member')
    except (ValueError, _zerr) as exc:
        raise ArchiveUnverified('script/DLL compressed payload unverified') from exc
    _au(lgt(unpacked, MAX_MEMBER) or (expected is not None and lne(unpacked, expected)), 'compressed member length mismatch')
    return unpacked

def bsa_member_data(file, entry, total):
    off, packed, fl, ver = gv(entry, 'offset length flags version')
    return _member(file, off, packed & 1073741823, total, bool(fl & 4) ^ bool(packed & 1073741824), True, bool(fl & 256), ver)

def _bsa_name(raw):
    try:
        return dec_u(raw)
    except UnicodeDecodeError:
        return _try(None, raw.decode, 'cp1252', err=UnicodeDecodeError) or dec_l(raw)
_QII = struct.Struct('<QII').unpack_from
_4SIII = struct.Struct('<4sIII').unpack_from
_BSA_MEMO, _TES4_MEMO, _COUNT_MEMO, _REC_MEMO, _MODAL_MEMO = (StatMemo(cap, copy_on_return=False) if i in {0, 4} else StatMemo(cap, copy_on_return=False,
    racy_window_ns=0, small_sha_bytes=0) for i, cap in enumerate(_QT2000))

def _memo(cache, path, compute):
    return cache.get(path, lambda _p: compute())

def bsa_inventory(path):

    def _parse():
        total = fsz(path)
        with path.open('rb') as file:
            magic, version, offset, flags, folders, count, _, name_bytes, _ = _upk('<4s8I', _read(file, 0, 36, total))
            _au(magic != b'BSA\x00' or version not in _QT1060 or flags & 3 != 3 or folders > MAX_INDEX or count > MAX_INDEX
                or name_bytes > MAX_MEMBER, 'unsupported BSA header/name flags')
            ftable = _read(file, offset, folders * (rec_sz := 24 if version == 105 else 16), total)
            _au(sum((counts := [u32(ftable, i * rec_sz + 8) for i in range(folders)])) != count, 'BSA folder/file counts disagree')
            pos = offset + folders * rec_sz
            entries = []
            for number in counts:
                _au((length := _read(file, pos, 1, total)[0]) > 254, 'BSA folder-name length invalid')
                directory = _bsa_name(_read(file, pos + 1, length, total).rstrip(b'\x00'))
                pos += 1 + length
                for _h, plen, loc in struct.iter_unpack('<QII', _read(file, pos, number * 16, total)):
                    _au(loc + (plen & 1073741823) > total, 'BSA member out of bounds')
                    ap(entries, directory, plen, loc)
                pos += number * 16
            _au(lne((parts := _read(file, pos, name_bytes, total).split(b'\x00', count)), count + 1) or nall(parts[:count]),
                'BSA filename table truncated or empty')
            return BSAInventory([mk('name length offset flags version', sl((folder + '/' if folder else '') + _bsa_name(name)), length, loc, flags,
                version) for name, (folder, length, loc) in zip(parts, entries)], parts[count])
    return _memo(_BSA_MEMO, (path := Path(path)), _parse)

def archive_reference(path, plugin_name):
    try:
        total = fsz((path := Path(path)))
        with path.open('rb') as file:
            if (magic := file.read(4)) == b'BSA\x00':
                if _matches((inv := bsa_inventory(file.name)).remainder, plugin_name):
                    return 'ARCHIVE_FILENAME_REFERENCE'
                for entry in inv:
                    if _matches(entry['name'].encode('utf-8', 'replace'), plugin_name):
                        return 'ARCHIVE_FILENAME_REFERENCE'
                    if cf_end(entry['name'], _QT12):
                        try:
                            if _matches(bsa_member_data(file, entry, total), plugin_name):
                                return 'ARCHIVE_SCRIPT_DLL_REFERENCE'
                        except ArchiveUnverified:
                            return 'ARCHIVE_SCRIPT_DLL_REFERENCE'
                return
            elif magic == b'BTDX':
                _, version, kind, count, at = _upk('<4sI4sIQ', _read(file, 0, 24, total))
                _au(kind != b'GNRL' or not 1 <= version <= 8 or count > MAX_INDEX, 'unsupported BA2 header/version/type')
                recs = _read(file, 24, count * 36, total)
                for i in range(count):
                    _au(not 0 < (length := u16(_read(file, at, 2, total))) < 2048, 'BA2 filename invalid')
                    at += 2 + length
                    if _matches((raw := _read(file, at - length, length, total)), plugin_name):
                        return 'ARCHIVE_FILENAME_REFERENCE'
                    if cf_end(dec_r(raw), _QT12):
                        offset, packed, unpacked = _QII(recs, i * 36 + 16)
                        _au(unpacked > MAX_MEMBER or lne((data := _member(file, offset, packed or unpacked, total, bool(packed))), unpacked),
                            'BA2 script/DLL invalid')
                        if _matches(data, plugin_name):
                            return 'ARCHIVE_SCRIPT_DLL_REFERENCE'
                return
    except (ArchiveUnverified, OSError, ValueError, _SE):
        pass
    return 'ARCHIVE_UNVERIFIED'
SAVE_MAGIC = b'TESV_SAVEGAME'

class SaveFormatError(ValueError):
    pass

def _linked(path):
    return _try(True, is_link, path)

class Cursor:
    error = SaveFormatError
    short = 'truncated save field'

    def __init__(self, buffer):
        self.data = buffer
        self.pos = 0

    def take(self, size):
        if size < 0 or llt(self.data, self.pos + size):
            raise self.error(self.short)
        self.pos += size
        return self.data[self.pos - size:self.pos]

    def number(self, fmt):
        return _upk(fmt, self.take(struct.calcsize(fmt)))[0]

    def wstring(self, *, header=False):
        _sv((length := self.number('<H')) > MAX_NAME, 'oversized save wstring')
        raw = self.take(length)
        _sv(not header and (not raw or b'\x00' in raw), 'invalid save plugin/name wstring')
        return (_try(None, raw.decode, 'utf-8', err=UnicodeDecodeError) or raw.decode('cp1252', 'replace')) if header else raw.decode('cp1252', 'strict')

def _sv(cond, msg):
    ban(cond, msg, SaveFormatError)

def _unverified_save():
    return _jl('{"verified":false,"full":[],"light":[]}')
_PARSE_Z = (ValueError, _SE, _zerr)

@lru_cache(maxsize=4096)
def _inspect_save_cached(path, mtime_ns, size, change_ns):
    try:
        raw = rbytes(path)
        pap = None
        w, ht, comp = _up('<IIH', raw, 7 + (h0 := u32(raw, 13)))
        bo = 17 + h0 + w * ht * 4
        if comp == 0:
            r = _ess_masters(raw, strict_v12=False)
            _sv(r['version'] != 12 or h0 < 36 or not 0 < w * ht <= 8388608 or not 70 <= r['form_version'] <= 100
                or lne(cfs((ap_ := r['full'] + r['light'])), len(ap_)), 'invalid save')
            body = raw[bo:]
        elif comp in (1, 2):
            r = _ess_masters(raw, strict_v12=True)
            ul, cl = _up('<II', raw, bo)
            _sv(bo + 8 + cl > len(raw), 'truncated save body')
            pk = raw[bo + 8:bo + 8 + cl]
            _sv(lne((body := _zdec(pk) if comp == 1 else _lz4_decode(pk, ul)), ul), 'save body length mismatch')
        else:
            _sv(True, 'unsupported save compression')
        if lgt(body, (fp := 5 + u32(body, 1))) and (lgt(body, fp + 4) or any(body[fp:])):
            _sv(llt(body, fp + 100), 'truncated FileLocationTable')
            if any((flt := _up('<25I', body, fp))[:10]):
                o = flt[5] - bo
                lim = f0 - bo if (f0 := flt[0]) else len(body)
                _sv(f0 and (f0 < flt[5] or lim > len(body)) or not fp + 100 <= o <= lim, 'FileLocationTable out of bounds')
                for idx in range(flt[8] + 1):
                    if idx == flt[8] and o == lim:
                        break
                    _sv(o + 8 > lim, 'truncated save table')
                    dt, dl = _up('<II', body, o)
                    o += 8
                    _sv((ne := o + dl) > lim, 'truncated save table')
                    if dt == 1001 and pap is None:
                        _sv(dl < 4, 'truncated save table')
                        pv = u16(body, o)
                        p = o + 2

                        def _adv(n):
                            nonlocal p
                            _sv((p := p + n) > ne, 'truncated save table')
                            return p - n

                        def _u4():
                            return u32(body, _adv(4))
                        for _ in range((sc := _u4() if (s32 := pv >= 6) else (_u4() if (s32 := (t_ := u16(body, _adv(2))) == 65535) else t_))):
                            _adv(u16(body, _adv(2)))
                        ix = 4 if s32 else 2
                        for _ in range((ns := _u4())):
                            _adv(u32(body, _adv(2 * ix + 4) + 2 * ix) * 2 * ix)
                        _adv((ni := _u4()) * (ix + 16))
                        _adv(_u4() * (ix + 8))
                        for _ in range(_u4()):
                            _adv(4 + (ix if body[_adv(9) + 8] in {1, 11} else 0))
                        _u4()
                        _adv((act := _u4()) * 9)
                        pap = mk('version strings scripts instances active_scripts suspended_stacks', pv, sc, ns, ni, act, None)
                    o = ne
        return mk('verified full light version form_version compression papyrus', True, *gv(r, 'full light version form_version compression'), pap)
    except _PARSE_Z:
        return _unverified_save()

def save_details(path):
    try:
        st = (p := Path(path)).stat()
        return {**(res := _inspect_save_cached(str(p.resolve()), st.st_mtime_ns, st.st_size, mft_change_time_ns(p) or st.st_ctime_ns)),
            'full': list(res['full']), 'light': list(res['light']), **({'papyrus': {**pp}} if is_dict((pp := res.get('papyrus'))) else {})}
    except _E_OV:
        return _unverified_save()

def parse_skse_cosave(data):
    _sv((n := len(data)) < 20, 'truncated SKSE cosave header')
    magic, fv, sv, rv, npl = _up('<4sIIII', data)
    _sv(magic != b'SKSE', f'invalid SKSE cosave magic: {magic!r}')
    o = 20
    tc = 0
    for _ in range(npl):
        _sv(o + 12 > n, 'truncated SKSE plugin header')
        _, nc, plen = _up('<III', data, o)
        _sv((o := (o + 12)) + plen > n, 'truncated SKSE plugin payload')
        acc = 0
        for _ in range(nc):
            _sv(acc + 12 > plen or (acc := (acc + 12 + _u32(data, o + acc + 8))) > plen, 'truncated SKSE chunk')
        _sv(acc != plen, 'SKSE plugin length mismatch')
        o += plen
        tc += nc
    _sv(o != n, 'trailing SKSE cosave bytes')
    return mk('ok format_version skse_version runtime_version plugins chunks', True, fv, sv, rv, npl, tc)

def save_roots(ctx, *, all_profiles=False):
    roots = [ini_p(ctx, 'Saves'), pf(ctx, 'saves')]
    ban(_linked(pf(ctx)), 'MO2 profile directory linked; save inventory unverified', OSError)
    if all_profiles:
        ban(nisd((profiles := m2(ctx, 'profiles'))) or _linked(profiles), 'MO2 profiles inventory missing or unsafe', OSError)
        ban(amap(_linked, (ps := sdir(profiles))), 'MO2 profile symlink inventory is unverified', OSError)
        roots += [p / 'saves' for p in ps if isd(p)]
    return lvals({cf(r.absolute()): r for r in roots})

def _recursive_ini_saves(root):
    files = []
    unknown = []
    for cur, dirs, filenames in os.walk(root,
        onerror=lambda e: unknown.append('SAVE_DIRECTORY_UNVERIFIED: {} ({})'.format(e.filename or root, ename(e)))):
        for name in list(dirs):
            if _linked((child := Path(cur, name))):
                unknown.append(f'SAVE_DIRECTORY_UNVERIFIED: {child}')
                dirs.remove(name)
        files.extend((Path(cur, n) for n in filenames if cf_end(n, '.ess')))
    return (sorted(files), unknown)

class PluginError(ValueError):
    pass

def _pe(c, m):
    ban(c, m, PluginError)

def profile_mods(profile):
    return [(s[1:].strip(), veq(s, 0, '+')) for s in read_modlist_lines(profile) if s[1:].strip()]

def ordered_mods(profile):
    return [n for n, on in reversed(profile_mods(profile)) if on]

def _sub_spans(source, pos=0, end=None, fail=_pe):
    err = (lambda c, m: _cs(c, fail, m)) if is_text(fail) else fail
    if (buf := isinstance(source, _T_BAM)):
        mv = memoryview(source) if isinstance(source, bytearray) else source
        end = len(mv) if end is None else end
        lim = min(end, len(mv))
    else:
        pos = source.tell()
        if end is None:
            source.seek(0, 2)
            end = source.tell()
            source.seek(pos)
        lim = end

    def rd(at, n):
        err(at + n > lim, 'truncated subrecord')
        if buf:
            return mv[at:at + n]
        source.seek(at)
        err(lne((raw := source.read(n)), n), 'truncated subrecord')
        return raw
    big = None
    while pos < end:
        tag, cnt = _up('<4sH', rd(pos, 6))
        if tag == b'XXXX':
            err(cnt != 4 or big is not None, 'malformed XXXX')
            big = u32(rd(pos + 6, 4))
            pos += 10
        else:
            if big is not None:
                cnt = big
                big = None
            err((nxt := pos + 6 + cnt) > end, 'subrecord payload exceeds record')
            yield (tag, pos + 6, nxt, rd)
            pos = nxt
    err(big is not None, 'dangling XXXX')

def iter_subrecords(source, end=None, *, wanted=None):
    for tag, s0, s1, rd in _sub_spans(source, 0, end):
        if wanted is None or tag in wanted:
            yield (tag, bytes(rd(s0, s1 - s0)))
_BUF_T = (bytes, bytearray, memoryview, mmap.mmap)

def read_tes4(stream, size):
    hdr = stream[:24] if (buf := isinstance(stream, _BUF_T)) else (stream.seek(0), stream.read(24))[1]
    _pe(size < 24 or lne(hdr, 24) or hdr[:4] != b'TES4', 'plugin does not start with TES4')
    count, flags = _up('<II', hdr, 4)
    _pe((end := 24 + count) > size or (buf and llt(stream, end)), 'TES4 header exceeds file')
    out = mku(_jl('{"masters":[],"raw_masters":[],"version":null,"records":null}'), 'flags start record_form_version', flags, end, u16(hdr, 20))
    for kind, payload in iter_subrecords(stream[24:end] if buf else stream, count if buf else end, wanted={b'MAST', b'HEDR'}):
        if kind == b'MAST':
            vapp(out, 'raw_masters', payload)
            vapp(out, 'masters', _bsa_name(payload.rstrip(b'\x00')))
        elif lge(payload, 8):
            upd_k(out, 'version records', *_up('<fI', payload))
    return out

@_ctxmgr
def _plugin(path):
    with (path := Path(path)).open('rb') as f:
        yield (f, (size := fsz(path)), read_tes4(f, size))

@_ctxmgr
def _plugin_buf(path):
    with (path := Path(path)).open('rb') as f:
        size = fsz(path)
        try:
            mm = rd_mmap(f) if size > 0 else None
        except (OSError, ValueError, io.UnsupportedOperation):
            mm = None
        if mm is not None:
            with mm:
                yield (mm, size, read_tes4(mm, size))
        else:
            yield (f, size, read_tes4(f, size))

def _tes4(path):
    def _parse():
        with _plugin(path) as (_f, _size, tes4):
            return tes4
    return _memo(_TES4_MEMO, path, _parse)

def _raw_slice(f, start, end):
    if isinstance(f, _BUF_T):
        return f[start:end]
    f.seek(start)
    return f.read(end - start)

def iter_records(stream, size, pos, *, top=None, with_grup=False):
    buffered = isinstance(stream, _BUF_T)
    stack = [(size, None, False, None, None)]
    dial_pos = None
    while stack:
        boundary, prev_dial, in_persist, wc, cc = stack[-1]
        if pos == boundary:
            stack.pop()
            dial_pos = prev_dial
            continue
        _pe(pos + 24 > boundary, 'truncated GRUP/record header at offset %s' % pos)
        hdr, off = (stream, pos) if buffered else (_raw_slice(stream, pos, pos + 24), 0)
        _pe(not buffered and lne(hdr, 24), 'truncated GRUP/record header at offset %s' % pos)
        kind, count, flags, form_id = _4SIII(hdr, off)
        if kind == b'GRUP':
            _pe(count < 24 or (end := pos + count) > boundary, 'bad GRUP size at offset %s' % pos)
            _pe(lgt(stack, MAX_GROUP_DEPTH), 'GRUP nesting exceeds {} at offset {}'.format(MAX_GROUP_DEPTH, pos))
            if top is not None and form_id == 0 and hdr[off + 8:off + 12] not in top:
                pos = end
            else:
                ap(stack, end, dial_pos, in_persist or form_id == 8, flags if form_id == 1 else wc, flags if form_id in {6, 8, 9} else cc)
                pos += 24
        else:
            _pe((end := pos + 24 + count) > boundary, 'record extends outside containing GRUP at offset %s' % pos)
            if kind == b'DIAL':
                dial_pos = pos
            yield (pos, kind, flags, form_id, end, *((wc, cc) if with_grup == 2 else (dial_pos, in_persist) if with_grup else (dial_pos,)))
            pos = end

def resolve_formid(form_id, masters, own):
    if not form_id:
        return
    _pe((idx := form_id >> 24 & 255) > len(masters), 'unresolved FormID master index %s' % idx)
    return (cfk(masters, idx) if lgt(masters, idx) else cf(own), form_id & 16777215)

def decompress_record(body, max_size=134217728):
    _pe(llt(body, 4) or (declared := u32(body)) > max_size, 'invalid compressed record size')
    inflated = (z := _zobj()).decompress(body[4:], declared + 1)
    _pe(not z.eof or z.unused_data or lne(inflated, declared), 'compressed record length mismatch declared={} actual={}'.format(declared, len(inflated)))
    return inflated

def _record_body(f, pos, end, flags):
    body = _raw_slice(f, pos + 24, end)
    return _try(None, decompress_record, body, err=(ValueError, _zerr)) if flags & COMPRESSED else body

def _sub1(buf, pos, end, flags, tag):
    return nx((v for _, v in iter_subrecords(raw, wanted={tag}))) if (raw := _record_body(buf, pos, end, flags)) else None

def _each_plugin(order, visible):
    for pk in (cf(n) for n in order if cfin(n, visible)):
        try:
            with _plugin_buf((pp := v['path'] if is_dict((v := visible[pk])) else v)) as (buf, sz, hd):
                yield (pk, pp, buf, sz, hd, [*map(cf, hd['masters']), pk])
        except READ_ERRORS:
            pass

def _rtes4(data):
    return read_tes4(data, len(data))

def _pack_body(body, flags):
    return _pk('<I', len(body)) + _zcmp(body) if flags & COMPRESSED else body

def pack_subrecord(tag, payload):
    tag = tag.encode('latin-1') if is_text(tag) else tag
    return b'XXXX' + _pk('<HI', 4, _c0) + tag + _pk('<H', 0) + payload if (_c0 := len(payload)) > 65535 else tag + _pk('<H', _c0) + payload

def pack_record(header, body, form_id=None):
    return header[:4] + _pk('<II', len(body), _u32(header, 8) & ~COMPRESSED) + (header[12:16] if form_id is None else _pk('<I',
        form_id)) + header[16:24] + body

def pack_grup(label, inner, group_type=0):
    return b'GRUP' + _pk('<I', 24 + len(inner)) + (label.encode('latin-1') if is_text(label) else label) + _pk('<IHHHH', group_type, 0, 0, 0, 0) + inner

def stat_sha256(path, cache=None):
    if (info := _try(None, (path := Path(path)).stat)) is None:
        return
    stamp = [info.st_size, info.st_mtime_ns]
    key = str(path)
    if cache is not None and is_list((hit := cache.get(key))) and (hit[:2] == stamp):
        return hit[2]
    digest = hash_file(path)
    if cache is not None:
        cache[key] = stamp + [digest]
    return digest

def _plugins_in(folder):
    return (p for p in folder.iterdir() if isf(p) and extl(p) in PLUGIN_EXTS)

def plugin_paths(mo2, game, enabled_mods):
    return {ncf(p): {'name': p.name, 'path': p, 'provider': prov}
        for base, prov in ([(game / 'Data', None)] if game is not None else []) + [(Path(mo2, 'mods', n), n) for n in enabled_mods]
        if isd(base) for p in sorted(_plugins_in(base))}

def is_master_plugin(name, path=None, cache=None):
    if cf(name).endswith(MASTER_SUFFIXES):
        return True
    if path is None:
        return False
    if cache is not None and (key := str(path)) in cache:
        return cache[key]
    flagged = False
    try:
        with Path(path).open('rb') as s:
            flagged = leq((head := s.read(24)), 24) and head[:4] == b'TES4' and bool(u32(head, 8) & ESM_FLAG)
    except (OSError, _SE):
        pass
    if cache is not None:
        cache[key] = flagged
    return flagged

def _plugin_masters(item):
    return try_or(lambda: _tes4(item['path'])['masters'], [], _E_OV) if item else []

def hoisted_plugins(names, visible, cache=None):
    visible = visible or {}
    listed = cfm(names)
    flags = {k: is_master_plugin(n, g2(visible, k, 'path'), cache) for k, n in listed.items()}
    seen = set((stack := [k for k, v in flags.items() if v]))
    hoisted = set()
    while stack:
        for ref in _plugin_masters(visible.get(stack.pop())):
            if (rk := cf(ref)) in listed and rk not in seen:
                seen.add(rk)
                stack.append(rk)
                if ng(flags, rk):
                    hoisted.add(rk)
    return hoisted

def effective_load_order(names, visible=None, cache=None, implicit=BASE_PLUGINS):
    visible = visible or {}
    names = _cf_uniq(names)
    present = cfm(names)
    pinned_keys = cfs(map(str, (pinned := [present[cf(n)] for n in implicit if cfin(n, present)])))
    hoisted = hoisted_plugins(names, visible, cache)
    masters = []
    others = []
    for name in names:
        if (k := cf(name)) not in pinned_keys:
            (masters if k in hoisted or is_master_plugin(name, g2(visible, k, 'path'), cache) else others).append(name)
    return pinned + masters + others

def read_plugin_list(path, *, active_only=False):
    return [] if nisf((path := Path(path))) else [t.lstrip('*').strip() for line in profile_text(path).splitlines() if (t := line.strip()) and nsw(t, '#')
        and (not active_only or t.startswith('*'))]

def generator_owners(mods_dir, mods=None, generated=()):
    mods_dir = Path(mods_dir)
    gen_keys = cfs(map(str, generated))
    names = __import__('modops_conflicts').GENERATOR_PLUGIN_NAMES
    if mods is None:
        mods = [p.name for p in _ls(mods_dir) if isd(p)]
    owners = {}
    for mod in mods:
        folder = mods_dir / mod
        trusted = (receipt := nx((read_json_or(folder / rn, {}) for rn in GENERATOR_RECEIPTS if isf(folder / rn)))) is None and (cfin(mod, gen_keys)
            or cfeq(mod, 'dyndolod output') or cf_start(mod, 'dyndolod output - '))
        if receipt is None and not trusted:
            continue
        hashes = {cf(k): v for k, v in files.items()} if is_dict((files := og(receipt, 'files'))) else {}
        for item in _ls(folder):
            if isf(item) and extcf(item) in PLUGIN_EXTS and ((lk := ncf(item)) in names or not trusted):
                sdd(owners, lk)[mod] = d if is_text((d := hashes.get(lk))) else None
    return owners

def is_foreign_generator_output(plugin, mod, owners):
    return False if (key := cf(plugin)) not in __import__('modops_conflicts').GENERATOR_PLUGIN_NAMES and key not in owners or mod is None else cfnin(
        str(mod), cfs(gd(owners, key)))
COUNTED_TYPES = frozenset(b'REFR ACHR PGRE PMIS PHZD PARW PBAR PBEA PCON PFLA'.split())

def verdict(total):
    return 'FAIL' if total >= FAIL_THRESHOLD else 'REPORT'

def active_plugins(profile_dir):
    return read_plugin_list(p, active_only=True) if isf((p := profile_dir / 'plugins.txt')) else None

def _index_locations(mo2, profile_dir, game_data):
    game = game_data.parent if game_data and ncf(game_data) == 'data' else None
    where = {ncf(p): (p, '<game Data>') for p in sorted(_plugins_in(game_data))} if game_data and game is None and isd(game_data) else {}
    for k, item in plugin_paths(mo2, game, ordered_mods(profile_dir)).items():
        where[k] = (item['path'], item['provider'] or '<game Data>')
    if isd((ow := mo2 / 'overwrite')):
        where.update({ncf(p): (p, 'overwrite') for p in _plugins_in(ow)})
    return where

def count_plugin(path):
    def _parse():
        with _plugin_buf(path) as (src, size, tes4):
            counted = [(dec_a(tag), bool(flags & PERSISTENT_FLAG) or persist) for _pos, tag, flags, *_rest, persist in iter_records(src, size,
                tes4['start'], with_grup=True) if tag in COUNTED_TYPES]
        return (dict(Counter((tag for tag, _ in counted))), dict(Counter((tag for tag, p in counted if not p))), tes4['flags'])
    return _memo(_COUNT_MEMO, path, _parse)

def count_refs(mo2, profile_dir, game_data=None, implicit=()):
    if (names := active_plugins(profile_dir)) is not None and implicit:
        names = cf_excl(implicit, cfs(names)) + names
    if names is None:
        return {**_jl('{"status":"REPORT","error":"NO_PLUGINS_TXT","spec_count":0,"total":0,"top":[],"plugins":0,"unreadable":[]}'), 'source': SOURCE}
    where = _index_locations(mo2, profile_dir, game_data)
    rows, unreadable, missing = _jl('[[],[],[]]')
    total = spec = 0
    def _one(it):
        try:
            return (*it, count_plugin(it[1]), None)
        except _E_OV as exc:
            return (*it, None, _err(exc))
    for name, path, provider, counted, err in pmap(_one, [(n, *hit) for n in _cf_uniq(names) if (hit := where.get(cf(n))) is not None
        or missing.append(n)], 8):
        if err is not None:
            ap_d(unreadable, 'plugin error', name, err)
            continue
        everything, temporary, flags = counted
        tmp = sum(temporary.values())
        contrib = 0 if (esm := bool(flags & ESM_FLAG)) or extl(path) in _QT1061 else tmp
        total += (tot := sum(everything.values()))
        spec += contrib
        ap_d(rows, 'plugin provider count total temporary by_type esm esl', path.name, provider, contrib, tot, tmp, temporary, esm,
            bool(flags & ESL_FLAG))
    return mk('status spec_count spec_threshold total plugins top missing unreadable source label rule', verdict(spec), spec, FAIL_THRESHOLD, total,
        len(rows), sk((r for r in rows if r['count']), lambda r: (-r['count'], cfk(r, 'plugin')))[:TOP_N], missing, unreadable, SOURCE,
        'spec_count = temporary placed refs in plugins that are neither ESM-flagged nor .esl; total = every counted record in all active plugins '
        '(context only). Neither is the runtime handle count.',
        {'types': sorted(map(dec_a, COUNTED_TYPES)), 'spec': 'temporary (0x400 off) in plugins without ESM flag 0x1 and not .esl',
         'top_ranks': 'spec_count contribution per plugin'})
_VT = qa_table('vfs_tables')
_ONLY = {k: tuple(v) for k, v in vit(_VT, 'only')}
_EXTRA = {k: tuple(v) for k, v in vit(_VT, 'extra')}
_NO_COMMON = frozenset(_VT['no_common'])

class Unrepairable(Exception):
    pass

def lstring_subrecords(rtype):
    return frozenset(_ONLY[rtype]) if rtype in _ONLY else frozenset() if rtype in _NO_COMMON else frozenset(_QT103 + gt(_EXTRA, rtype))

def table_kind(rtype, sub):
    return 'dlstrings' if sub == 'DESC' and rtype != 'LSCR' or (sub == 'CNAM'
        and rtype in _QT1062) else 'ilstrings' if rtype == 'INFO' and sub == 'NAM1' else 'strings'

def _looks_inline4(payload):
    return (leq(payload, 4) and veq(payload, 3, 0) and vne(payload, 0, 0)
        and (text := _try(None, dec_u, payload[:3], err=UnicodeDecodeError)) is not None
        and all((ch.isprintable() or ch in '\r\n\t' for ch in text)) and amap(str.isalpha, text))

def _body(mm, pos, end, flags):
    raw = bytes(mm[pos + 24:end])
    if not flags & COMPRESSED:
        return raw
    ban(llt(raw, 4), f'compressed record too short at offset {pos}')
    return _zdec(raw[4:])

def open_plugin(path, handler):
    with Path(path).open('rb') as f:
        _pe((size := f.seek(0, 2)) < 24, 'plugin smaller than TES4 record header')
        f.seek(0)
        with rd_mmap(f) as mm:
            return handler(mm, size)

def _scan_bytes(buf, size):
    out = _jl('{"localized":false,"inline":[],"ids":0,"errors":[],"bad_ids":[]}')
    loc = out['localized'] = bool((hdr := read_tes4(buf, size))['flags'] & LOCALIZED_FLAG)
    for pos, kind, flags, fid, end, _d in iter_records(buf, size, hdr['start']):
        if (wanted := lstring_subrecords((rtype := dec_l(kind))) if fid else ()):
            for sub, payload in iter_subrecords(_body(buf, pos, end, flags)):
                if (name := dec_l(sub)) in wanted and payload.rstrip(b'\x00'):
                    is_id = leq(payload, 4) and not _looks_inline4(payload)
                    if loc and is_id:
                        out['ids'] += 1
                    elif loc:
                        vapp(out, 'inline', (rtype, fid, name, payload))
                    elif is_id:
                        vapp(out, 'bad_ids', (rtype, fid, name, payload))
    return out

def ls_scan_plugin(path):
    try:
        return open_plugin(path, _scan_bytes)
    except _READ_Z as exc:
        return {**_jl('{"localized":false,"inline":[],"ids":0,"bad_ids":[]}'), 'errors': [_err(exc)]}

def classify(scan):
    return 'error' if scan['errors'] else ('all_inline_localized' if nv(scan,
        'ids') else 'inline_in_localized') if scan['localized'] and scan['inline'] else 'ids_in_nonlocalized' if nv(scan,
        'localized') and scan['bad_ids'] else 'ok'

def string_spans(data, kind, *, unique_ids=False):
    ban(kind not in KINDS or llt(data, 8), 'invalid strings kind/header')
    count, size = _up('<II', data)
    seen = set()
    ban(lne(data, (base := 8 + count * 8) + size), 'strings directory/data size differs from file')
    for i in range(count):
        sid, offset = _up('<II', data, 8 + i * 8)
        start = ts = base + offset
        ban(unique_ids and sid in seen or lle(data, start), 'duplicate string ID or invalid offset')
        seen.add(sid)
        if kind == 'strings':
            end = data.find(b'\x00', start) + 1
        else:
            ban(llt(data, start + 4), 'truncated string length')
            ts += 4
            end = ts + u32(data, start)
        ban(end <= ts or llt(data, end) or vne(data, end - 1, 0), 'string exceeds data block or lacks terminator')
        yield (sid, start, ts, end)

def table_entries(data, kind):
    return [(sid, bytes(data[s:e])) for sid, s, _, e in string_spans(data, kind)]

def encode_entry(kind, text):
    return text + b'\x00' if kind == 'strings' else _pk('<I', len(text) + 1) + text + b'\x00'

def build_table(rows):
    directory = bytearray()
    body = bytearray()
    for sid, raw in rows:
        directory += _pk('<II', sid, len(body))
        body += raw
    return _pk('<II', len(rows), len(body)) + bytes(directory) + bytes(body)

def entry_text(kind, raw):
    return raw[:-1] if kind == 'strings' else raw[4:-1]

def _tes4_end(data):
    _pe(data[:4] != b'TES4' or llt(data, 24), 'plugin does not start with TES4')
    return 24 + _u32(data, 4)

def _rewrite_range(data, pos, end, decide):
    out = bytearray()
    while pos < end:
        _pe(pos + 24 > end, 'truncated header at offset %s' % pos)
        kind, size, flags = _up('<4sII', data, pos)
        if kind == b'GRUP':
            _pe(size < 24 or (stop := pos + size) > end, 'bad GRUP size at offset %s' % pos)
            out += kind + _pk('<I', 24 + len((inner := _rewrite_range(data, pos + 24, stop, decide)))) + data[pos + 8:pos + 24] + inner
        else:
            _pe((stop := pos + 24 + size) > end, 'record extends outside its group at offset %s' % pos)
            new_body = None
            if (wanted := lstring_subrecords((rtype := dec_l(kind)))):
                raw_s = list(iter_subrecords(_body(data, pos, stop, flags)))
                if (new_s := [(t, p if (r := decide(rtype, dn, p) if (dn := dec_l(t)) in wanted else None) is None else r) for t, p in raw_s]) != raw_s:
                    new_body = _pack_body(b''.join((pack_subrecord(t, p) for t, p in new_s)), flags)
            out += data[pos:stop] if new_body is None else kind + _pk('<I', len(new_body)) + data[pos + 8:pos + 24] + new_body
        pos = stop
    return bytes(out)

def clear_localized_flag(data):
    _tes4_end(data)
    return data[:8] + _pk('<I', _u32(data, 8) & ~LOCALIZED_FLAG) + data[12:]

def move_inline_to_tables(data, tables):
    tables = {k: list(gseq(tables, k)) for k in KINDS}
    used = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    next_id = 1 + max((sid for rows in tables.values() for sid, _ in rows), default=0)
    known = {}
    moved = 0

    def decide(rtype, sub, payload):
        nonlocal next_id, moved
        kind = table_kind(rtype, sub)
        if leq(payload, 4) and (_u32(payload) in used[kind] or not _looks_inline4(payload)):
            return
        if not (text := payload.split(b'\x00', 1)[0]):
            return b'\x00\x00\x00\x00'
        if (kind, text) not in known:
            known[kind, text] = next_id
            vapp(tables, kind, (next_id, encode_entry(kind, text)))
            vadd(used, kind, next_id)
            next_id += 1
        moved += 1
        return _pk('<I', known[kind, text])
    return (bytes(data[:(start := _tes4_end(data))]) + _rewrite_range(data, start, len(data), decide), tables, moved)

def _iter_ids(data):
    found = []
    _rewrite_range(data, _tes4_end(data), len(data), lambda rt, sub, p: ap(found, table_kind(rt, sub), _u32(p)) if leq(p, 4) and any(p)
        and (not _looks_inline4(p)) else None)
    return found

def unresolved_ids(data, tables):
    index = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    return {(k, sid) for k, sid in _iter_ids(data) if sid not in gseq(index, k)}

def verify_plugin(data, tables=None, tolerated=frozenset()):
    if llt(data, 24):
        return ['PluginError: plugin smaller than TES4 record header']
    try:
        scan = _scan_bytes(data, len(data))
    except _READ_Z as exc:
        return [_err(exc)]
    problems = list(scan['errors'])
    if scan['localized'] and scan['inline']:
        problems.append(f"{vl(scan, 'inline')} inline lstring(s) remain in a localized plugin")
    if tables is not None and scan['localized']:
        problems += ['unresolved {} ID {}'.format(kind, sid) for kind, sid in sorted(unresolved_ids(data, tables) - set(tolerated))][:1]
    return problems
ESP_NAME = 'NPC Appearances Merged.esp'
FACE_SUBS = _QT47
FORMID_FACE_SUBS = frozenset(_QT46)
GAME_FACEGEN_DIRS = _QT45
BASE_GAME_PLUGINS = m_tup(cf, BASE_PLUGINS)

def read_plugin(path):
    with _plugin(path) as (f, size, tes4):
        rows = [(tag, fid) for _p, tag, _fl, fid, *_ in iter_records(f, size, tes4['start'])]
    return (tes4['masters'], [fid for tag, fid in rows if tag == b'NPC_'], len(rows))

def localized_inline_npc_names(path):
    return 0 if not _tes4(path)['flags'] & 128 else sum((1 for _, _, _, subs in _read_top(path, (b'NPC_',), {b'FULL'}) for _, p in subs if lne(p, 4)))

def malformed_sources(mods_dir, failed_names):
    wanted = cfs(map(str, failed_names))
    found = {}
    for folder in sorted(lflt(isd, _ls(Path(mods_dir)))):
        for name in wanted:
            for cand in (folder / name, *(c for c in folder.glob('*') if ncf(c) == name)):
                if isf(cand) and (bad := _try(0, localized_inline_npc_names, cand, err=READ_ERRORS)):
                    push(found, name, (folder.name, bad))
                    break
    return found

def bsa_paths(path):
    return try_or(lambda: {vlow(r, 'name') for r in bsa_inventory(path)}, set(), READ_ERRORS)

def facegen_keys(root):
    root = Path(root)
    return {(m[1], m[2]) for p in grglob(root) if isf(p) and (sfx := extl(p)) in _QT1063 for rel in (bsa_paths(p) if sfx == '.bsa' else (relp(p,
        root),)) if (m := FACEGEOM_RE.match(sl(rel).lower()))}

def _origin_names(tes4, path):
    return cfl(tes4['masters']) + [ncf(Path(path))]

def _npc_header(path):
    return (_origin_names((tes4 := _tes4(path)), path), tes4['start'])

def _masters(path):
    return _npc_header(path)[0]

def _read_top(path, labels, wanted=None):
    with _plugin_buf(path) as (f, size, tes4):
        names = _origin_names(tes4, path)
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4['start'], top=labels):
            if tag in labels and (body := _record_body(f, pos, end, flags)) is not None:
                yield (names, tag, form, list(iter_subrecords(body, wanted=wanted)))

def _ref(names, form):
    return '{}:{:06x}'.format(*_fref(names, form))

def _npc_k(ns, f):
    return (_origin(ns, f), '%08x' % (f & 16777215))

def npc_records(path, wanted=None):
    rows = {}
    for names, _tag, form, subs in _read_top(path, (b'NPC_',)):
        key = _npc_k(names, form)
        if wanted is not None and key not in wanted:
            continue
        row = _jl('{"face":[],"rnam":null,"female":false,"templated":false,"edid":""}')
        template = False
        for sub, payload in subs:
            if sub in FACE_SUBS:
                vapp(row, 'face', (sub, enc_u(_ref(names, u32(payload))) if sub in FORMID_FACE_SUBS and leq(payload, 4) else payload))
            elif sub == b'RNAM' and leq(payload, 4):
                row['rnam'] = _ref(names, u32(payload))
            elif sub == b'ACBS' and lge(payload, 20):
                upd_k(row, 'female templated', bool(u32(payload) & 1), bool(u16(payload, 18) & 1))
            elif sub == b'TPLT':
                template = True
            elif sub == b'EDID':
                row['edid'] = dec_l(payload.split(b'\x00', 1)[0])
        upd_k(row, 'face templated', vt(row, 'face'), row['templated'] and template)
        rows[key] = row
    return rows

class HeadTables:

    def __init__(self, plugins, order=()):
        upd_k(self.__dict__, 'plugins rank _rk _loaded types defined races extras edids', plugins, {n: i for i, n in enumerate(order)}, {}, set(), {},
            set(), {}, {}, {})

    def _load(self, origin):
        if origin in self._loaded or self._loaded.add(origin) or (path := self.plugins.get(origin)) is None:
            return
        rank = self.rank.get(origin, -1)

        def put(tbl, tk, key, val):
            if rank >= self._rk.get((tk, key), -1):
                tbl[key] = val
                self._rk[tk, key] = rank
        try:
            for names, tag, form, subs in _read_top(path, _QT4087):
                key = _ref(names, form)
                if tag == b'HDPT':
                    self.defined.add(key)
                    if (named := dict(subs)).get(b'MODL', b'').strip(b'\x00'):
                        self.edids[key] = named.get(b'EDID', b'').rstrip(b'\x00')
                    for sub, payload in subs:
                        if sub == b'PNAM' and leq(payload, 4):
                            put(self.types, 0, key, u32(payload))
                    put(self.extras, 1, key, tuple((_ref(names, f) for sub, payload in subs if sub == b'HNAM' and leq(payload, 4) and (f := u32(payload)))))
                else:
                    heads = {0: [], 1: []}
                    inhead = False
                    sex = None
                    for sub, payload in subs:
                        if sub == b'NAM0':
                            inhead = True
                        elif inhead and sub in _QT4086:
                            sex = 0 if sub == b'MNAM' else 1
                        elif inhead and sex is not None and sub == b'HEAD' and leq(payload, 4):
                            vapp(heads, sex, _ref(names, u32(payload)))
                    put(self.races, 2, key, heads)
        except READ_ERRORS:
            pass

    def _loaded_for(self, ref):
        self._load(ref.split(':', 1)[0])
        return self

    def exists(self, ref):
        return ref in self._loaded_for(ref).defined

    def head_type(self, ref):
        return self._loaded_for(ref).types.get(ref)

    def extra_parts(self, ref):
        return gseq(self._loaded_for(ref).extras, ref)

    def race_defaults(self, race, female):
        return gl(gmap(self._loaded_for(race).races, race), bool(female)) if race else []

    def effective_parts(self, row):
        have = smap(self.head_type, (parts := {dec_u(p) for t, p in row['face'] if t == b'PNAM'})) - {None}
        for d in self.race_defaults(*gv(row, 'rnam female')):
            if (k := self.head_type(d)) is not None and k not in have:
                parts.add(d)
                have.add(k)
        todo = list(parts)
        while todo:
            todo.extend((e for e in self.extra_parts(todo.pop()) if e not in parts and not parts.add(e)))
        return parts

    def shapes(self, row):
        return {gor(self.edids, p, enc_u(p)).lower() for p in self.effective_parts(row) if p in self.edids or not self.exists(p)}

def face_diff(a, b, tables):
    for r in (a, b):
        for s in (r['rnam'], *(dec_u(p) for t, p in r['face'] if t == b'PNAM')):
            if s:
                tables._loaded_for(s)

    def group(row):
        fields = {}
        layers = []
        for tag, payload in row['face']:
            if tag == b'TINI':
                layers.append([payload])
            elif tag in _QT44 and layers:
                vapp(layers, -1, (tag, payload))
            elif tag not in _QT4085:
                push(fields, tag, payload)
        return (fields, sorted(map(repr, layers)))
    fa, la = group(a)
    fb, lb = group(b)
    return ({k for k, c in (('RNAM', vne(a, 'rnam', b['rnam'])), ('PNAM', tables.shapes(a) != tables.shapes(b)), ('TINT', la != lb)) if c}
        | {dec_u(tag) for tag in _QT43 if (x := gl(fa, tag)) != (y := gl(fb, tag)) and not (
            tag in _QT4084 and len(x) == len(y) == 1 and leq((x0 := x[0]), len((y0 := y[0]))) and not len(x0) % 4
            and (fmt := '<%sf' % (len(x0) // 4)) and max((abs(i - j) for i, j in zip(_upk(fmt, x0), _upk(fmt, y0)))) < 0.01)})

def _entries(folder, ext):
    return (e for e in os.scandir(folder) if isf(e) and cf_end(e.name, ext))

def _scan_loose(base, sub, ext):
    return {(ncf(folder), e.name[:8].lower()) for folder in lflt(isd, _ls(Path(base, sub)))
        for e in _scandir(folder) if isf(e) and cf_end(e.name, ext) and leq(e.name, 8 + len(ext))}

def _scan_bsa(path):
    geom = set()
    tint = set()
    for rel in bsa_paths(path):
        if (m := FACEGEOM_RE.match(rel)):
            geom.add((m[1], m[2]))
        elif (m := FACETINT_RE.match(rel)):
            tint.add((m[1], m[2]))
    return (geom, tint)

def _plugin_names(folder):
    return names(_entries(folder, PLUGIN_EXTS))

def _mods_with_plugins(mods_dir, mods):
    for rank, mod in enumerate(mods):
        try:
            yield (rank, mod, Path(mods_dir, mod), _plugin_names(Path(mods_dir, mod)))
        except OSError:
            pass

def plugin_files(mods_dir, mods_lowest_first, game_data):
    plugins = {}
    owner = {}
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    for mod, folder, ns in ([(None, Path(game_data), _plugin_names(game_data))] if game_data and isd(game_data) else []) + [
        (m, f, ns) for _, m, f, ns in _mods_with_plugins(mods_dir, mods_lowest_first)]:
        for name in ns:
            if mod is None or not is_foreign_generator_output(name, mod, owners):
                plugins[(k := cf(name))] = folder / name
                owner[k] = mod
    return (plugins, owner)

def facegen_sources(mods_dir, mods_lowest_first, game_data, order):
    index = _jl('{"geom":{},"tint":{}}')
    position = {n: i for i, n in enumerate(order)}
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    winning_bsas = {}

    def put(kind, keys, prio, src):
        for k in keys:
            push(index[kind], k, (prio, src))
    for folder, mod, rank, src in ([(game_data, None, -1, ('game',))] if game_data and isd(game_data) else []) + [(folder, mod, rank, ('loose',
        mod)) for rank, mod, folder, _ in _mods_with_plugins(mods_dir, mods_lowest_first)] + ([(ow, 'overwrite', len(mods_lowest_first),
        _QT106)] if _rdir((ow := Path(mods_dir).with_name('overwrite'))) else []):
        for bsa in sorted((e.path for e in _scandir(folder) if isf(e) and cf_end(e.name, '.bsa'))):
            winning_bsas[cf(_op_base(bsa))] = (bsa, mod)
        for kind, sub, ext in GAME_FACEGEN_DIRS:
            put(kind, _scan_loose(folder, sub, ext), (2, rank), src)
    active_stems = [(n, vlow(_pext(n), 0)) for n in order]
    for bsa_key, (bsa, mod) in winning_bsas.items():
        if (hit := (_QT42, ('game',)) if mod is None else ((1, position[bn]), ('bsa', mod, bn)) if (matches := [n for n, st in active_stems
            if _bsa_hit(bsa_key, st) and not is_foreign_generator_output(n, mod, owners)])
            and (bn := max(matches, key=position.get)) else None):
            for kind, vals in zip(_QT107, _scan_bsa(bsa)):
                put(kind, vals, *hit)
    return index

def output_facegen_split(root):
    bsa = lmap(_scan_bsa, (root := Path(root)).rglob('*.bsa'))
    return (*(_scan_loose(root, sub, ext) for _, sub, ext in GAME_FACEGEN_DIRS),
        {x for g, _ in bsa for x in g}, {x for _, t in bsa for x in t})

class FaceModel:

    def __init__(self, mods_dir, mods_lowest_first, game_data, plugin_names=None, esp=None, esp_name=ESP_NAME, produced=None, output_mod=None, wanted=None,
        implicit=None):
        implicit = nn(implicit, BASE_PLUGINS)
        own = cf(esp_name)
        om = cf(output_mod or '')
        has_esp = esp is not None
        plugs, owner = plugin_files(mods_dir, (mods := [m for m in mods_lowest_first if cfne(m, om if has_esp else '')]), game_data)
        if has_esp:
            plugs.pop(own, None)
        if plugin_names is None:
            listed = sk(plugs, lambda n: (gok(owner, n), n))
        else:
            have = cfs((listed := [n for n in plugin_names if cfin(n, plugs) or cfeq(n, own)]))
            listed += [plugs[cf(n)].name for n in implicit if cfin(n, plugs) and cfnin(n, have)]
        if has_esp and own not in cfs(listed):
            listed.append(esp_name)
        ord_ = cfl(effective_load_order(listed, {cf(n): {'path': plugs.get(cf(n), esp)} for n in listed}, implicit=implicit))
        out_rows = {}
        recs = {}
        masters = {}
        if has_esp:
            out_rows = recs[own] = npc_records(esp)
            masters[own] = _masters(esp)[:-1]
        origins = {o for o, _ in w} if (w := set(out_rows) if wanted is None and has_esp else wanted) is not None else None
        for name in ord_:
            if (path := plugs.get(name)) is None or (has_esp and name == own):
                continue
            try:
                masters[name] = (names := _masters(path))[:-1]
                if (origins is None or origins & set(names)) and (rows := npc_records(path, w)):
                    recs[name] = rows
            except READ_ERRORS:
                continue
        lg, lt, bg, bt = output_facegen_split(produced) if produced is not None else ((),) * 4
        upd_k(
            self.__dict__,
            'own mods_dir owner plugins order position index out_rows wanted records masters _out out_rank tables _dropped',
            own, Path(mods_dir), owner, plugs, ord_, {n: i for i, n in enumerate(ord_)},
            facegen_sources(mods_dir, mods, game_data, ord_), out_rows, w, recs, masters, {'geom': (lg, bg), 'tint': (lt, bt)},
            try_or(lambda: cfl(mods_lowest_first).index(om), len(mods_lowest_first), ValueError) - 0.5,
            HeadTables(dict(plugs, **{own: esp} if has_esp else {}), ord_), None,
        )

    def dropped_without_output(self):
        if self._dropped is None:
            gone = {self.own}
            while (add := {n for n, ms in self.masters.items() if n not in gone and any_in(ms, gone)}):
                gone |= add
            self._dropped = gone
        return self._dropped

    def _latest(self, key, accept):
        return nx((n for n in reversed(self.order) if accept(n) and key in gd(self.records, n)))

    def winner(self, key, on=True):
        gone = set() if on else self.dropped_without_output()
        return self._latest(key, lambda n: n not in gone)

    def provider(self, kind, key, on=True):
        best = max(gseq(self.index[kind], key), key=ig(0), default=None)
        if on and self.own in self.position:
            for found, prio in zip(self._out[kind], ((2, self.out_rank), (1, self.position[self.own]))):
                if key in found and (best is None or prio > best[0]):
                    best = (prio, ('output',))
        return best

    def assess(self, key, on=True):
        recs = self.records
        if (win := self.winner(key, on)) is None or (row := sub2(recs, win, key))['templated'] or (geom := self.provider('geom', key, on)) is None:
            return ('no_record' if win is None else 'templated' if row['templated'] else 'no_facegeom', win, None if win is None else row, None, None, None,
                set())
        plugin = (self.own if veq((g := geom[1]), 0, 'output') else self._latest(key, BASE_GAME_PLUGINS.__contains__) if veq(g, 0, 'game')
            else g[2] if veq(g, 0, 'bsa') and key in gd(recs, g[2]) else self._latest(key, lambda n: geq(self.owner, n, g[1])))
        if plugin is None and key in gd(recs, key[0]):
            plugin = key[0]
        src = g2(recs, plugin, key) if plugin else None
        st, df = (('geom_no_tint', set()) if self.provider('tint', key, on) is None else ('source_unknown', set()) if src is None
            else ('mismatch' if (d := face_diff(row, src, self.tables)) else 'match', d))
        return (st, win, row, plugin, None if st == 'source_unknown' else src, g, df)

def _modops():
    return __import__('modops')

def _version4(text):
    return (parts := m_tup(int, text.split('.'))) + (0,) * (4 - len(parts))

def _runtime(ctx, unreadable):
    try:
        observed = _modops().file_version(gm(ctx, 'SkyrimSE.exe')) if ctx.game else 'unknown'
    except OSError as exc:
        observed = 'unknown'
        _ = _unreadable(unreadable, '<profile evidence>', ctx.game or ctx.profile_dir, exc)
    return (observed, _version4(observed) if _QR108.fullmatch(observed) else None)

def _unreadable(errors, mod, path, exc, scope='file'):
    art = mku(_jl('{"kind":"filesystem","status":"UNREADABLE","effective":true}'), 'mod name path scope error reason', mod, pn_of(path),
        (ps := str(path)), scope, (er := _err(exc)), ps + ': ' + er)
    if nany((veq(e, 'mod', mod) and veq(e, 'path', ps) for e in errors)):
        errors.append(art)
    return art

def _text(path, errors, mod='<profile evidence>'):
    try:
        path.stat()
        return rtext(path, 'utf-8-sig')
    except FileNotFoundError:
        return ''
    except OSError as exc:
        _unreadable(errors, mod, path, exc)
        return ''

def _directory_files(folder, mod, scope, inventory, suffixes):
    try:
        if not _S_ISDIR(folder.stat().st_mode):
            return []
        vadd(inventory, 'folders', folder)
        with os.scandir(folder) as scan:
            paths = sorted((p for e in scan if extcf((p := p_ent(e))) in suffixes))
    except FileNotFoundError:
        return []
    except OSError as exc:
        _unreadable(inventory['unreadable'], mod, folder, exc, scope)
        return
    files = []
    for path in paths:
        try:
            if _S_ISREG(path.stat().st_mode):
                files.append(path)
        except OSError as exc:
            _unreadable(inventory['unreadable'], mod, path, exc, scope + '_file')
    return files

def _inventory(ctx):
    errors = []
    profile = [(s, veq(l, 0, '+')) for l in _text(pf(ctx, 'modlist.txt'), errors).splitlines() if l[:1] in _QT41 and (s := l[1:].strip())]
    providers = [('<overwrite>', _ow(ctx)), *((n, mp(ctx, n)) for n, on in profile if on)] + ([('<game Data>', gm(ctx, 'Data'))] if ctx.game else [])
    res = mk('skse plugins mod_plugins unreadable folders profile installed priority', defaultdict(list), {}, defaultdict(list), errors, set(), profile,
        {}, {m: i for i, (m, _) in enumerate(providers)})
    for mod, folder in providers:
        if (files := _directory_files(folder, mod, 'provider', res, set(PLUGIN_EXTS))) is not None:
            for p in files:
                sub2(res, 'mod_plugins', cf(mod)).append(p)
                res['plugins'].setdefault(ncf(p), {'name': p.name, 'path': p, 'provider': mod})
            for p in _directory_files(folder / 'SKSE/Plugins', mod, 'skse', res, {'.dll', '.bin'}) or []:
                ap(sub2(res, 'skse', ncf(p)), mod, p)
            if nsw(mod, '<'):
                res['installed'][cf(mod)] = _installed_versions(folder, errors)
    return res

def _winner_unknown(inventory, mod, name, skse=False):
    rank = sub2(inventory, 'priority', mod)
    scopes = {'provider', 'skse'} if skse else {'provider'}
    fscopes = {'skse_file'} if skse else {'provider_file'}
    return any((vget(inventory, 'priority', e['mod'], -1) < rank and (vin(e, 'scope', scopes) or (vin(e, 'scope', fscopes) and cfeq(e['name'],
        name))) for e in inventory['unreadable']))

def _read_log(ctx, runtime, unreadable):
    res = {**_jl('{"mtime":null,"runtime_matches":false,"events":[]}'), 'path': str((path := ctx.ini / 'SKSE/skse64.log'))}
    try:
        text = rtext(path, 'utf-8-sig')
        res['mtime'] = fmtime(path)
    except FileNotFoundError:
        return res
    except OSError as exc:
        return {**res, **_unreadable(unreadable, '<profile evidence>', path, exc)}
    if (launches := list(_QR109.finditer(text))):
        text = text[launches[-1].start():]
    current = None
    lines = text.splitlines()
    packed = _QR110.search((first := lines[0] if lines else ''))
    dotted = _QR111.search(text)
    upd_k(res, 'runtime_line runtime_matches', first if packed else dotted[0] if dotted else '', bool(runtime and (int(packed[1],
        16) == runtime[0] << 24 | runtime[1] << 16 | runtime[2] << 4 | runtime[3] if packed else dotted and _version4(dotted[1]) == runtime)))
    for line in lines:
        if (chk := _QR112.search(line)):
            current = chk[1].strip('" ')
        named = plug[1].strip('" ') if (plug := _QR113.search(line)) else None
        if ((loaded := 'loaded correctly' in cf(line)) or rx_b(_QR114, line.replace(named, '', 1) if named else line)) and (named or current):
            vapp(res, 'events', {'plugin_path': named or current, 'status': 'LOADED' if loaded else 'REJECTED', 'line': line.strip()})
        if not chk:
            current = None
    return res

_VS_KEY = b'V\x00S\x00_\x00V\x00E\x00R\x00S\x00I\x00O\x00N\x00_\x00I\x00N\x00F\x00O\x00\x00\x00'

def dll_file_version(path):
    try:
        if (fsz(path) > 134217728 or (data := rbytes(path))[:2] != b'MZ' or data[(pe := u32(data, 60)):pe + 4] != b'PE\x00\x00'
            or not (d_off := g0({523: 112, 267: 96}, u16(data, (opt := pe + 24)))) or (opt_size := u16(data, pe + 20)) < d_off + 24):
            return ''
        rrva, rsz = _up('<II', data, opt + d_off + 16)
        if not (rrva and rsz):
            return ''
        from modops_stability import _rva_location
        base = _rva_location(data, rrva, (secs := [(v, e, r, rs) for e, v, rs, r in (_up('<IIII', data, opt + opt_size + i * 40 + 8)
            for i in range(u16(data, pe + 6)))]), (align := u32(data, opt + 60)))

        def entries(rel):
            ban(rel + 16 > rsz or rel + 16 + (n := sum(_up('<HH', data, base + rel + 12))) * 8 > rsz, 'resource directory out of bounds')
            return [_up('<II', data, base + rel + 16 + i * 8) for i in range(n)]
        for root in (t for i, t in entries(0) if i == 16 and t & 2147483648):
            for _, nt in entries(root & 2147483647):
                for _, leaf in entries(nt & 2147483647) if nt & 2147483648 else ():
                    if leaf & 2147483648 or leaf + 16 > rsz:
                        continue
                    rva, sz = _up('<II', data, base + leaf)
                    if llt((blk := data[(off := _rva_location(data, rva, secs, align)):off + sz]), 92) or blk[6:38] != _VS_KEY:
                        continue
                    length, vsz, kind = _up('<HHH', blk)
                    if kind == 0 and vsz >= 52 and 92 <= length <= len(blk) and u32(blk, 40) == 4277077181:
                        return '{1}.{0}.{3}.{2}'.format(*_up('<HHHH', blk, 48))
    except PermissionError:
        raise
    except READ_ERRORS:
        pass
    return ''

def inspect_dlls(ctx, *, parser=None, inventory=None):
    from modops_stability import parse_skse_version
    inventory = _inventory(ctx) if inventory is None else inventory
    observed, runtime = _runtime(ctx, (unreadable := inventory['unreadable']))
    log = _read_log(ctx, runtime, unreadable)
    records = []
    duplicates = []
    for key, providers in vit(inventory, 'skse'):
        if new(key, '.dll'):
            continue
        winner = None if (uncertain := _winner_unknown(inventory, (p0 := providers[0])[0], key, True)) else p0[0]
        if lgt(providers, 1):
            ap_d(duplicates, 'dll providers winner', p0[1].name, [m for m, _ in providers], winner)
        for index, (mod, dll) in enumerate(providers):
            evidence = header = None
            file_version = ''
            effective = index == 0 and not uncertain
            try:
                obs = dll.stat()
                file_version = dll_file_version(dll)
                header = parser(dll) if parser else parse_skse_version(dll, runtime=runtime)
                status = header.get('status', 'HEADER_OK' if header.get('compatible') else 'UNKNOWN')
                reason = gor2(header, 'reason', 'status') or ''
                if status == 'UNREADABLE':
                    _unreadable(unreadable, mod, dll, PermissionError(reason), 'skse_file')
                else:
                    if effective and log['runtime_matches'] and vgt(log, 'mtime', max(obs.st_mtime, obs.st_ctime, gaf(obs, 'st_birthtime'))
                        if mod in _QT40 else max(obs.st_mtime, _try(0, fmtime, mp(ctx, mod, '.modops-install.json')))):
                        dcands = {slcf(str(dll)), f'skse/plugins/{(db := ncf(dll))}', f'data/skse/plugins/{db}',
                            *([slcf(str(gm(ctx, 'Data/SKSE/Plugins', dll.name)))] if ctx.game else ())}
                        if (matching := [e for e in log['events'] if ncf(PureWindowsPath((lp := e['plugin_path']))) == db
                            and ('/' not in (nm := slcf(lp).strip('"')) or nm in dcands)]):
                            decisive = [e for e in matching if nrx(_QR115, e['line'])]
                            evidence = decisive[-1] if (absent := header.get('skse_exports_absent')) and decisive else matching[-1]
                            status = 'NON_PLUGIN' if absent and not decisive else evidence['status']
                            reason = evidence['line']
                    if uncertain:
                        status, reason = _QT116
            except PermissionError as exc:
                status = 'UNREADABLE'
                reason = _unreadable(unreadable, mod, dll, exc, 'skse_file')['reason']
            except READ_ERRORS as exc:
                status = 'UNKNOWN'
                reason = str(exc)
            if header is None:
                header = {'status': status, 'compatible': None, 'reason': reason}
            ap_d(records, 'kind dll mod path source name status effective winner reason header log_evidence compatible file_version', 'skse_dll',
                dll.name, mod, (ds := str(dll)), ds, header.get('name', dll.stem), status, effective, winner, reason, header, evidence, status in _QT1064,
                file_version)
    return mk('runtime dlls duplicates log unreadable unreadable_mods', observed, records, duplicates, log, unreadable,
        sorted({e['mod'] for e in unreadable if nsw(e['mod'], '<')}))

def _plugin_header(path):
    return mkd('flags masters form_version record_form_version', (tes4 := _tes4(path))['flags'], tes4['masters'], round(fv,
        4) if (fv := tes4['version']) is not None and math.isfinite(fv) else None, tes4['record_form_version'])

def _installed_versions(folder, unreadable):
    res = []
    if (text := _text((receipt := (folder / '.modops-install.json')), unreadable, folder.name)):
        try:
            if is_dict((rec := _jl(text))) and rec.get('version'):
                ap_d(res, 'source version path', 'install_receipt', vs(rec, 'version'), str(receipt))
        except ValueError:
            pass
    if (text := _text((meta := (folder / 'meta.ini')), unreadable, folder.name)):
        cp = _CfgParser(interpolation=None, strict=False)
        try:
            cp.read_string(text)
            if (val := cp.get('General', 'version', fallback='').strip()):
                ap_d(res, 'source version path', 'meta.ini', val, str(meta))
        except (ValueError, _CfgErr):
            pass
    return res

def _drift(row):
    present = [(s, str(v)) for s, v in (('catalogue.version', row['catalogue_version']),
        *(gv(v, 'source version') for v in by_veq(row['installed_versions'], 'source', 'install_receipt'))) if v]
    return [] if lle({m_tup(int, _rsub('(?:\\.0+)+$', '', m[1]).split('.')) if (m := _QR118.fullmatch((sv := scf(v)))) else sv
        for _, v in present}, 1) else [{'source': s, 'version': v} for s, v in present]

def _fixed_file_version(value):
    return _version4(value) if is_text(value) and _QR120.fullmatch(value) else None

def compat(ctx, entries=None, *, fix=False, snapshot_fn=None, write_reports=True, payload=None):
    unreadable = (inventory := _inventory(ctx))['unreadable']
    if entries is None:
        entries = gl(_jl(t) if (t := _text(ctx.catalogue, unreadable)) else {}, 'entries')
    selected = {cfn(e): e for e in entries if gt1(e, 'enabled')}
    profile = inventory['profile']
    enabled = [n for n, on in profile if on]
    priority = {cf(n): i for i, (n, _) in enumerate(profile)}
    enabled_keys = cfs(enabled)
    for name in enabled:
        selected.setdefault(cf(name), {'name': name, 'kind': 'uncatalogued'})
    intentional_overrides, unexpected_duplicates, mods, eligible, launch_blockers = _jl('[[],[],[],[],[]]')
    for dup in (dll_report := inspect_dlls(ctx, inventory=inventory))['duplicates']:
        allowed = cfs(lflt(is_text, gseq(wentry, 'dependencies'))) if (wentry := selected.get(cf(winner))
            if is_text((winner := dup.get('winner'))) else None) else set()
        losers = [n for n in dup['providers'] if n != winner]
        rows = [a for a in dll_report['dlls'] if cfeq(a['dll'], dup['dll'])]
        if (wentry and losers and cfs(losers) <= allowed
            and (loaded := nx((i for i in rows if veq(i, 'mod', winner) and i['effective'] and veq(i, 'status', 'LOADED'))))
            and (wver := _fixed_file_version(loaded.get('file_version'))) is not None
            and leq((lvers := [_fixed_file_version(i.get('file_version')) for i in rows if vin(i, 'mod', losers)]), len(losers))
            and all((v is not None and wver >= v for v in lvers))):
            intentional_overrides.append({**dup, 'reason': 'declared update overrides base dependency', 'winner_file_version': loaded['file_version']})
        else:
            unexpected_duplicates.append(dup)
    dll_report['duplicates'] = unexpected_duplicates
    observed, runtime = _runtime(ctx, unreadable)
    by_mod = defaultdict(list)
    for a in dll_report['dlls']:
        vapp(by_mod, cfk(a, 'mod'), a)
    implicit = list(_modops().BASE_MASTERS)
    if ctx.game:
        data_names = smap(ncf, sub2(inventory, 'mod_plugins', '<game data>'))
        for line in _text(gm(ctx, 'Skyrim.ccc'), unreadable).splitlines():
            if (name := line.strip()) and nsw(name, _QT119):
                if cfin(name, data_names):
                    implicit.append(name)
                else:
                    for e in tuple(unreadable):
                        if veq(e, 'mod', '<game Data>') and (veq(e, 'scope', 'provider')
                            or (veq(e, 'scope', 'provider_file') and cfeq(e['name'], name))):
                            _unreadable(unreadable, '<profile evidence>', vp(e, 'path'), PermissionError(e['error']))
        implicit = uniq(map(cf, implicit))
    active = cfs((active_names := implicit + [l[1:].strip() for l in _text(pf(ctx, 'plugins.txt'), unreadable).splitlines()
        if l.startswith('*') and l[1:].strip()]))
    order = _ranks(implicit + cf_excl([l.strip() for l in _text(pf(ctx, 'loadorder.txt'), unreadable).splitlines()
        if l.strip() and nsw(l, '#')] or active_names, cfs(implicit)))
    unresolved = by_vin(unreadable, 'scope', _QT38)
    from modops_stability import scan_formids
    for key, item in (visible := inventory['plugins']).items():
        art = mku(_jl('{"kind":"plugin","effective":true,"status":"UNKNOWN","missing_masters":[],"late_masters":[]}'),
            'name path active', (pp := item['path']).name, str(pp), key in active)
        try:
            pp.stat()
            art.update((info := _plugin_header(pp)))
            if nv(art, 'active'):
                upd_k(art, 'status reason', 'INACTIVE', 'plugin not active in plugins.txt')
            else:
                act_m = cf_keep((ms := info['masters']), active)
                missing = [m for m in ms if cfnin(m, active) or (cfnin(m, visible) and not unresolved)]
                upd_k(art, 'missing_masters late_masters unverified_masters', missing,
                    (late := [m for m in act_m if cfin(m, visible) and order.get(cf(m), len(order)) >= order.get(key, -1)]),
                    (unverified := cf_excl(act_m, visible) if unresolved else []))
                known_ver = (ver := info['form_version']) is not None and runtime is not None
                problems = [msg for cond, msg in (
                    (missing, 'missing active masters: ' + jc(missing)),
                    (late, 'masters must load earlier: ' + jc(late)),
                    (key not in order, 'active plugin absent from loadorder.txt'),
                    (known_ver and (ver <= 0 or ver > (1.71 if runtime >= _QT39 else 1.7)), 'TES4 HEDR %s unsupported by installed runtime' % ver),
                ) if cond]
                art['light'] = extcf(pp) == '.esl' or bool(info['flags'] & 512)
                if art['light']:
                    upd_k(art, 'esl_new_records esl_min_formid', (sc := scan_formids(pp))['new_records'],
                        (lower := 0 if known_ver and runtime >= _QT39 and ver >= 1.71 else 2048))
                    if vgt(sc, 'new_records', 4096 - lower) or any((not lower <= n <= 4095 for n in sc['new_ids'])):
                        problems.append('ESL new FormIDs exceed runtime/header light-plugin limits')
                upd_k(art, 'status reason', 'PLUGIN_BAD' if problems else 'UNKNOWN' if unverified or not known_ver else 'PLUGIN_OK',
                    '; '.join(problems) if problems else 'master provider unreadable: ' + jc(unverified) if unverified
                    else 'masters/order and TES4/ESL checked' if known_ver else 'TES4 HEDR/runtime unavailable')
        except PermissionError as exc:
            upd_k(art, 'status error reason', 'UNREADABLE', _err(exc), str(exc))
            _unreadable(unreadable, item['provider'], pp, exc, 'provider_file')
        except READ_ERRORS as exc:
            if (mm := art['missing_masters']):
                upd_k(art, 'status reason', 'PLUGIN_BAD', 'missing active masters: {}; {}'.format(jc(mm), exc))
            else:
                art['reason'] = str(exc)
        if vne(art, 'status', 'UNREADABLE') and _winner_unknown(inventory, item['provider'], key):
            upd_k(art, 'effective status reason', False, 'UNKNOWN', 'higher-priority provider unreadable; winning plugin unverified')
        vapp(by_mod, cfk(item, 'provider'), art)
    skse_files = inventory['skse']
    addr_name = 'versionlib-' + '-'.join(map(str, runtime)) + '.bin' if runtime else ''
    address = mk('kind name status path winner reason', 'address_library', addr_name or 'unknown runtime',
        'UNKNOWN' if (addr_unc := _winner_unknown(inventory, a0[0], addr_name, True)
            if (a0 := addr_win[0] if (addr_win := gl(skse_files, addr_name)) else None) else by_vin(unreadable, 'scope', _QT37))
        or not runtime else 'PRESENT' if a0 else 'MISSING', str(a0[1]) if a0 else None,
        a0[0] if a0 and not addr_unc else None,
        'provider unreadable; runtime database unverified' if addr_unc else 'winning runtime database present' if a0 else 'runtime database not found')
    installed = {k: gl(inventory['installed'], k) if k in enabled_keys else _installed_versions(ent_dir(ctx, e), unreadable)
        for k, e in selected.items()}
    for error in unreadable:
        vapp(by_mod, cfk(error, 'mod'), error)
    al_mods = {cf(m) for n, provs in skse_files.items() if wraps(n, 'versionlib-', '.bin') for m, _ in provs}

    def live(a):
        return gt1(a, 'effective') and gt1(a, 'active')

    def aname(a):
        return a.get('dll', a.get('name', a['kind']))
    for key, entry in selected.items():
        en = key in enabled_keys
        bm = by_mod[key]
        for p in sub2(inventory, 'mod_plugins', key):
            if (winner := visible.get(ncf(p))) and vne(winner, 'path', p):
                bm.append(mku(_jl('{"kind":"plugin","status":"SHADOWED","active":false,"effective":false,'
                    '"reason":"higher-priority provider wins"}'), 'name path winner', p.name, str(p), winner['provider']))
        if en:
            for name in gl(entry, 'plugins'):
                if cfin(name, active) and cfnin(name, visible):
                    bm.append({**_jl('{"kind":"plugin","status":"UNKNOWN","active":true,"effective":true,'
                        '"reason":"active plugin file unavailable"}'), 'name': name})
            if (key in al_mods or 'address library' in key
                or any((veq(a, 'kind', 'skse_dll') and a['effective'] and vget(a, 'header', 'address_library_independent') for a in bm))):
                bm.append(dict(address))
        artifacts = bm + by_mod['<profile evidence>']
        verdict, reason = (
            ('UNVERIFIED_UNREADABLE', '; '.join(dict.fromkeys(plki(denied, 'reason')))) if (denied := by_veq(artifacts, 'status', 'UNREADABLE'))
            else ('DOES_NOT_FIT', '; '.join(('{}: {}'.format(aname(a), a['reason']) for a in bad)))
            if (bad := [a for a in artifacts if live(a) and vin(a, 'status', _QT36)])
            else _QT1065 if not en or ent_dir(ctx, entry) not in inventory['folders']
            else _QT1066 if not artifacts
            else ('FITS_UNVERIFIED', '; '.join(sorted(plks(uncertain, 'status'))) or 'all artifacts shadowed')
            if (uncertain := [a for a in artifacts if veq(a, 'status', 'UNKNOWN') or (gt1(a, 'effective') and vnin(a, 'status', _QT35))])
            or nany((gt1(a, 'effective') for a in artifacts)) else _QT1067
        )
        row = mk('name source_kind catalogue_version catalogue_file_version installed_versions artifacts priority enabled verdict reason',
            entry['name'], entry.get('kind', 'unknown'), gs(entry, 'version'), gs(entry, 'file_version'), installed[key], artifacts, priority.get(key),
            en, verdict, reason)
        row['version_drift'] = _drift(row)
        mods.append(row)
    mods.sort(key=lambda r: (vno(r, 'priority'), nn(r['priority'], 0), cfn(r)))
    for row in mods:
        if row['enabled']:
            rn, arts = gv(row, 'name artifacts')
            if veq(row, 'verdict', 'DOES_NOT_FIT') and any((live(a) and (vin(a, 'status', _QT_HB_REJ) or a.get('missing_masters')) for a in arts)):
                eligible.append(rn)
            marked = {cfk(sl(str(n)).rsplit('/', 1), -1) for n in lflt(is_text, gl(selected[cf(rn)], 'runtime_incompatible_dlls'))}
            for a in arts:
                if (blk := (gs(a, 'name'), a.get('reason', 'PLUGIN_BAD')) if veq(a, 'status', 'PLUGIN_BAD') and live(a)
                    else ((ad, 'catalogue marks this DLL runtime-incompatible (RUNTIME_INCOMPATIBLE_DLL)' if im else 'RUNTIME_INCOMPATIBLE_DLL: ' + a['reason'])
                        if geq(a, 'kind', 'skse_dll') and a.get('effective')
                        and ((im := cfin((ad := a['dll']), marked)) or vin(a, 'status', _QT_HB_LEG)) else None)):
                    ap_d(launch_blockers, 'mod plugin reason', rn, *blk)
    result = mk(
        'schema runtime profile mods counts duplicates intentional_dll_overrides launch_blockers dll_status_counts log address_library '
        'unreadable unreadable_count would_disable disabled snapshot external_artifacts',
        'modops.compat.v1', observed, ctx.profile, mods, {s: cnt_veq(mods, 'verdict', s) for s in _QT124}, dll_report['duplicates'],
        intentional_overrides, launch_blockers, dict(Counter((a['status'] for a in dll_report['dlls'] if a['effective']))), dll_report['log'],
        address, unreadable, len(unreadable), eligible, [], None, [a for k in _QT1068 for a in by_mod[k]],
    )
    if payload is not None:
        result['payload'] = payload
    if fix and eligible:
        upd_k(result, 'snapshot disabled', disable_mods(ctx, eligible, snapshot_fn=snapshot_fn), eligible)
    if write_reports:
        for name in _QT34:
            try:
                if name.endswith('.json'):
                    _modops().write_json(pf(ctx, name), result)
                else:
                    lines = [
                        '# Compatibility: {}\n\n{}\n\nHighest MO2 priority first. FITS is artifact evidence, not a gameplay or save-safety approval.\n'
                        'Version drift is advisory: package and DLL versions may intentionally differ.\n\n'
                        '| Priority | Mod | Source | Catalogue / file version | Installed evidence | Artifacts | Verdict / reason |\n'
                        '|---|---|---|---|---|---|---|'.format(ctx.profile, compat_summary(result)),
                        *('| ' + ' | '.join((str(nn(v, '-')).replace('|', '\\|').replace('\n', ' ') for v in (
                            *gv(r, 'priority name source_kind'), '%s / %s' % gv(r, 'catalogue_version catalogue_file_version'),
                            '; '.join(('%s=%s' % gv(v, 'source version') for v in r['installed_versions'])) or 'unknown',
                            '; '.join(('{}: {}'.format(aname(a), a['status']) + ('' if gt1(a, 'effective') else ' (shadowed)')
                                + (' [file %s]' % a['file_version'] if a.get('file_version') else '') for a in r['artifacts'])),
                            '%s: %s' % gv(r, 'verdict reason') + ('; VERSION_DRIFT' if r['version_drift'] else ''),
                        ))) + ' |' for r in mods),
                    ]
                    if unexpected_duplicates:
                        lines += ['\n## Duplicate DLL providers\n',
                            *('- {}: winner {}; providers {}'.format(*gv(d, 'dll winner'), jc(d['providers'])) for d in unexpected_duplicates)]
                    if result['disabled']:
                        lines.append('\nQuarantined: ' + jc(result['disabled']))
                    _modops().write_text(pf(ctx, name), jn(lines) + '\n')
            except PermissionError as exc:
                push(result, 'report_write_errors', str(exc))
                pfm('[compat] UNREADABLE report destination {}: {}', name, exc)
    return result
SEVERITY_ORDER = _VT['severity_order']
DEGRADED_SUFFIXES = vt(_VT, 'degraded_suffixes')
CONFIG_DIR = REPO_ROOT / 'config'

def _allowed_texture_references():
    ban(ndict((data := read_json(CONFIG_DIR / 'texture-qa-allowlist.json'))) or gne(data, 'schema', 'modops.texture-allowlist.v1')
        or nlist(data.get('entries')), 'invalid texture QA allowlist schema')
    allowed = {}
    for item in data['entries']:
        ban(ndict(item) or set(item) != {'mod', 'mesh', 'texture', 'reason'} or any((ntext(item[k]) or not vstrip(item, k) for k in _QT301)),
            'invalid texture QA allowlist record')
        ban(nsw((key := tuple((slcf(item[k]) for k in _QT33)))[1], 'meshes/') or new(key[1], '.nif') or nsw(key[2], 'textures/') or new(key[2],
            '.dds') or any((p in _QT1069 for rel in key[1:] for p in sp_s(rel))) or key in allowed, 'unsafe or duplicate texture QA allowlist entry')
        allowed[key] = item['reason']
    return allowed

def _texture_info(value):
    if new((raw := slcf((value.decode('cp1252', 'replace') if is_by(value) else str(value)).strip().strip('\x00'))), '.dds') or '\x00' in raw or lgt(raw,
        1024):
        return
    parts = sp_s(raw)
    tails = [i + 1 for i, p in enumerate(parts[:-1]) if p == 'data' and veq(parts, i + 1, 'textures')]
    textures = [i for i, p in enumerate(parts) if p == 'textures']
    idx = tails or textures
    abs_m = _QR128.match(raw)
    if not idx and abs_m:
        return
    comps = sp_s((path := '/'.join(parts[idx[-1]:]) if idx else 'textures/' + raw.lstrip('/')))
    return None if lgt(path, 512) or llt(comps, 2) or vne(comps, 0, 'textures') or any_in(comps, _QT1069) or any((ord(c) < 32
        or c == '�' for c in path)) else (path, bool(abs_m or amap(_QR129.fullmatch, parts) or tails or (textures and vne(textures, -1, 0))))

def texture_slots(raw):
    found = {}
    if b'BSShaderTextureSet' in raw:
        table_no = 0
        for match in re.finditer(b'[\\x01-\\x10]\\x00\\x00\\x00', raw):
            offset = match.end()
            slots = []
            for idx in range(raw[match.start()]):
                if llt(raw, offset + 4) or (length := _u32(raw, offset)) > 512 or llt(raw, offset + 4 + length):
                    break
                offset += 4 + length
                if length:
                    if (info := _texture_info(raw[offset - length:offset].rstrip(b'\x00'))) is None:
                        break
                    ap_d(slots, 'path slot method texture_set absolute', info[0], idx, 'NISTRING', table_no, info[1])
            else:
                for item in slots:
                    if (prev := found.get(item['path'])) is None or (veq(item, 'slot', 0) and vne(prev, 'slot', 0)):
                        found[item['path']] = item
                table_no += bool(slots)
    folded = raw.lower()
    end = 0
    while (dot := folded.find(b'.dds', end)) >= 0:
        terminated = lgt(raw, (end := (dot + 4))) and veq(raw, end, 0)
        for length in range(min(1024, end - 4), 3, -1):
            if (_u32(raw, (start := end - length) - 4) not in (length, length + terminated)
                or (b'/' not in (cand := raw[start:end]) and b'\\' not in cand or any((c < 32 or c == 127 for c in cand)))
                or (info := _texture_info(cand)) is None):
                continue
            if (p := info[0]) not in found:
                found[p] = mkd('path slot method absolute', p, None, 'LENGTH_PREFIXED', info[1])
            elif info[1]:
                found[p]['absolute'] = True
            break
    return lvals(sdict(found))
NO_MODELS = frozenset(map(enc_u, _VT['no_models']))

def _model_key(name):
    return _QR9051.sub('.nif', _rsub('[\\\\/]+', '/', name).lower().split('meshes/', 1)[-1].lstrip('/'))

def named_models(plugins, configs=()):
    found = set()
    grass = []
    sown = set()

    def collect(data, stop=b'\\x00', into=found.add):
        for m in _QT31.finditer(data):
            into(_model_key(_rsplit(stop, data[max(0, m.start() - 260):m.start()])[-1].decode('cp1252', 'replace') + '.nif'))
    try:
        for path in plugins:
            with _plugin_buf(path) as (data, size, head):
                pos = head['start']
                names = _origin_names(head, path)
                while pos + 24 <= size:
                    tag, count, label = _up('<4sI4s', data, pos)
                    _pe(tag != b'GRUP' or count < 24, f'no group at offset {pos}')
                    end = pos + count
                    at = pos + 24
                    if label not in NO_MODELS:
                        if (plain := label not in _QT4083):
                            collect(data[at:end])
                        while at + 24 <= end:
                            _, n, flags, fid = _4SIII(data, at)
                            nxt = at + 24 + n
                            if plain:
                                if flags & COMPRESSED:
                                    collect(_zdec(data[at + 28:nxt]))
                            else:
                                body = _zdec(data[at + 28:nxt]) if flags & COMPRESSED else data[at + 24:nxt]
                                if label == b'GRAS':
                                    collect(body, into=lambda key, fk=_fref(names, fid): ap(grass, fk, key))
                                else:
                                    sown.update((_fref(names, u32(ref)) for _, ref in iter_subrecords(body, wanted={b'GNAM'})))
                            at = nxt
                    pos = end
    except _E_OVSZ:
        return
    for path in configs:
        try:
            collect(rbytes(path), b'[\\x00-\\x1f\\"\'=|,:;<>*?]')
        except OSError:
            pass
    return found | {key for fid, key in grass if fid in sown} if plugins else None
_MESH_SUBS_5 = frozenset(b'MODL MOD2 MOD3 MOD4 MOD5'.split())
_MESH_ARMOR = {b'ARMA': {b'MOD2', b'MOD3'}, b'ARMO': {b'MOD2', b'MOD4'}}
_MESH_RECS = {**_MESH_ARMOR, **dict.fromkeys(b'STAT MSTT WEAP ACTI CONT FURN DOOR MISC ALCH INGR BOOK FLOR TREE GRAS PROJ LIGH HDPT'.split(), _MESH_SUBS_5)}

def _missing_plugin_meshes(eff_order, plugin_files, plugin_owner, have, *, all_types=False):
    van = tuple(gseq(_VT, 'vanilla_mesh_prefixes'))
    wanted = _MESH_RECS if all_types else _MESH_ARMOR
    orig = cfm(eff_order)
    refs = {}
    for rel, _, mm, size, head, names in _each_plugin([pn for pn in eff_order if (k := cf(pn)) not in BASE_GAME_PLUGINS
        and gs(plugin_owner, k) != 'GAME_DATA' and not _rm('^cc[a-z]{3}sse\\d{3}-', k)], plugin_files):
        ow, pn = gs(plugin_owner, rel), orig[rel]
        for pos, kind, flags, fid, end, _ in iter_records(mm, size, head['start'], top=frozenset(wanted)):
            if not fid or flags & 4096:
                continue
            fk = (kind, _fref(names, fid))
            if flags & 32:
                refs.pop(fk, None)
            elif (body := _record_body(mm, pos, end, flags)) is not None:
                try:
                    cur = {}
                    for tag, pay in iter_subrecords(body, wanted=wanted[kind]):
                        raw = _rsub('^\\./', '', _rsub('(?:/\\.)+/', '/', cf(_QR9055.sub('/',
                            sl(pay.split(b'\x00', 1)[0].decode('cp1252', 'replace').strip())).lstrip('/'))))
                        if raw.startswith('data/meshes/'):
                            raw = raw[5:]
                        if raw.endswith('.nif'):
                            cur[tag] = (ow, pn, raw if raw.startswith('meshes/') else 'meshes/' + raw)
                        elif not raw:
                            cur.pop(tag, None)
                    refs[fk] = cur
                except _E_VS:
                    pass
    return uniq(((ow, pn, m) for slots in refs.values() for ow, pn, m in slots.values() if m and m not in have and nsw(m, van)))

def _facegen_not_loaded(mesh, owner_dir, memo):
    if not (m := FACEGEOM_RE.match(slcf(mesh))):
        return
    if (mkey := (str(owner_dir), (plugin := m[1]))) not in memo:
        memo[mkey] = None
        try:
            if (found := _named((e for e in owner_dir.iterdir() if isf(e)), plugin)) is not None:
                memo[mkey] = {ident for origin, ident in npc_records(found) if origin == plugin}
        except READ_ERRORS:
            pass
    return None if vno(memo, mkey) or vin(m, 2, memo[mkey]) else 'FACEGEN_NOT_LOADED'

def _budget(ctx, explicit):
    if (val := nn(explicit, ga(ctx, 'textures_budget_seconds'))) is None:
        val = read_json_dict(Path(env('MODOPS_LOCAL_SETTINGS', _modops().ROOT / 'config/local-settings.json'))).get('textures_budget_seconds',
            DEFAULT_BUDGET_SECONDS)
    ban(type(val) not in _T_IF or not 0 <= val <= 3600, 'textures_budget_seconds must be within 0..3600')
    return float(val)

def _walk_files(folder, *, clock, deadline):
    paths = []
    uncertain = []

    def bad(p, r='LINK_UNVERIFIED'):
        ap_d(uncertain, 'path reason', p, r)
    if is_link(folder):
        bad(str(folder))
        return (paths, uncertain, False)
    stack = [(folder, '')] if isd(folder) else []
    while stack:
        if clock() >= deadline:
            return (paths, uncertain, True)
        cur, prefix = stack.pop()
        try:
            with os.scandir(cur) as it:
                entries = sk(it, ncf)
        except OSError as exc:
            bad(str(exc.filename or cur), 'DIRECTORY_UNREADABLE')
            continue
        dirs = []
        files = []
        for e in entries:
            if (lnk := e.is_symlink() or (hasattr(e, 'is_junction') and e.is_junction())) and isd(e):
                bad(e.path)
            elif not lnk and isd_ns(e):
                dirs.append(e)
            else:
                ap(files, e, lnk)
        for e, lnk in files:
            if clock() >= deadline:
                return (paths, uncertain, True)
            if lnk:
                bad(e.path)
            else:
                ap(paths, prefix + ncf(e), p_ent(e))
        stack.extend(((p_ent(e), prefix + ncf(e) + '/') for e in reversed(dirs)))
    return (paths, uncertain, False)

def _vfs_fingerprint(sources, order, enabled_plugins):
    ep = sorted(enabled_plugins) if isinstance(enabled_plugins, (set, frozenset)) else list(enabled_plugins)
    h = _h256(enc_u(_jd([PARSER_VERSION, list(order), ep], separators=_QT133)))
    dl = mono() + 30.0
    try:
        for label, folder in sources:
            if _rdir(folder):
                items, errs, to = _walk_files(folder, clock=mono, deadline=dl)
                if errs or to:
                    return None
                parts = ['\n', label]
                for r, fp in sorted(((slcf(r), fp) for r, fp in items)):
                    if mono() > dl:
                        return None
                    st = fp.stat()
                    parts.append('\0{}:{}:{}'.format(r, st.st_size, st.st_mtime_ns))
                h.update(enc_u(j0(parts)))
    except OSError:
        return None
    return h.hexdigest()

_UNREACH_RULES = _jl(
    '[["calientetools/bodyslide/shapedata/","BODYSLIDE_SHAPE_DATA",0],["_pgpatcher_dups/","PGPATCHER_DUPLICATE",0],'
    '["meshes/shadertests/","SHADER_TEST",1],["meshes/dyndolod/","LOD_RESOURCE",1],["meshes/lod/","LOD_RESOURCE",1],["/lod/","LOD_RESOURCE",0]]'
)

def texture_qa(ctx, entries, *, budget_seconds=None, changed_mods=(), progress_every=5000, clock=None, cache_path=None, skip_if_unchanged=False):
    allowed_refs = _allowed_texture_references()
    deadline = (start_time := (now := clock or mono)()) + (budget := _budget(ctx, budget_seconds))
    ban(ga(ctx, 'game') is None, 'game root unavailable for texture QA')
    selected = by_cfn((live := [e for e in entries if is_dict(e) and gt1(e, 'enabled')]))
    if (rows := profile_mods((profile := pf(ctx)))):
        order = [sub2(selected, cf(n), 'name') for n, en in rows if en and cfin(n, selected)]
        seen = {cf(n) for n, _ in rows}
        order.extend((e['name'] for e in live if cfnin(e['name'], seen)))
    else:
        order = plk(sk(selected.values(), lambda x: (-gi0(x, 'priority'), cfn(x))), 'name')
    ban(lne(cfs(order), len(order)), 'duplicate active mesh provider')
    priority = _ranks(order)
    changed = cfs(map(str, changed_mods))
    if isf((plugins := profile / 'plugins.txt')):
        try:
            raw_plugins = read_plugin_list(plugins, active_only=True)
        except _E_OU as exc:
            raise ValueError('active plugin list unreadable: ' + ename(exc)) from exc
    else:
        raw_plugins = [p for e in live for p in gseq(e, 'plugins')]
    enabled_plugins = cfs(raw_plugins)
    def_c = profile / 'modops-textures-cache.json'
    sidecar = (cache_file := Path(cache_path) if cache_path is not None else (cache_path := def_c) if isinstance(ctx, _modops().Context)
        and not gaf(ctx, 'dry') else def_c).with_suffix('.marshal')
    chdr = (TEXTURE_CACHE_SCHEMA, PARSER_VERSION)
    (cached, cache_dirty, face_ids, archive_owner, loose, winners, source_meshes, archives, uncertain, plugin_files, plugin_owner, configs,
        named) = _jl('[{},false,{},{},{},{},{},{},[],{},{},{},[]]')
    if gg((pl_ := read_json_dict(cache_file)), 'schema parser_version') == chdr:
        if geq(pl_, 'storage', 'marshal'):
            try:
                sc_, vr_, pk_ = _mloads(_zdec(rbytes(sidecar)))
                if (sc_, vr_) == chdr and is_dict(pk_):
                    cached = {k: [{'path': p, 'slot': sl_, 'method': 'NISTRING' if m else 'LENGTH_PREFIXED',
                        **({'texture_set': ts} if ts >= 0 else {}), 'absolute': bool(ab)} for p, sl_, m, ts, ab in rows]
                        for k, rows in pk_.items()}
            except (*_E_OVT, EOFError, _zerr):
                pass
        elif gt_d(pl_, 'items'):
            cached = pl_['items']
    updated_cache = dict(cached)
    used_cache_keys = set()
    archive_problems = (result := {**_jl(
        '{"schema":"modops.textures.v2","status":"COMPLETE","scanned_meshes":0,"winner_count":0,"loser_count":0,'
        '"cache_hits":0,"cache_misses":0,"missing_count":0,"missing_mesh_count":0,"unverified_count":0,'
        '"allowed_count":0,"purple_count":0,"degraded_count":0,"unreachable_count":0,"mods_not_reached":[],'
        '"rows":[],"archive_unverified":[],'
        '"detection_limit":"BSShaderTextureSet NiString slots when validated, otherwise uint32-length-prefixed DDS strings"}'
    ), 'limit_seconds': budget})['archive_unverified']

    def timeout_result():
        upd_k(result, 'status mods_not_reached elapsed_seconds', 'PARTIAL_TIME_LIMIT', list(order), g_sec(now, start_time))
        return result
    mod_root = mp(ctx)
    sources = [('GAME_DATA', gm(ctx, 'Data')), *((n, mod_root / n) for n in reversed(order)), ('OVERWRITE', _ow(ctx))]
    vfs_fp = _vfs_fingerprint(sources, order, enabled_plugins) if skip_if_unchanged or cache_path is not None else None
    if skip_if_unchanged and vfs_fp and geq(pl_, 'vfs_fingerprint', vfs_fp) and gt_d(pl_, 'cached_report') and veq(
        purple_gate((rep_c := dict(pl_['cached_report']))), 'status', 'PASS'):
        return mku(rep_c, 'cache_status vfs_fingerprint elapsed_seconds', 'VFS_UNCHANGED', vfs_fp, g_sec(now, start_time))
    vanilla = set()
    all_active_plugins = enabled_plugins | cfs((imp := _implicit(ctx)))
    for label, folder in sources:
        if now() >= deadline:
            return timeout_result()
        items, errs, timed_out = _walk_files(folder, clock=now, deadline=deadline)
        uncertain.extend(errs)
        is_gd = label == 'GAME_DATA'
        for rel, file in items:
            if (ew := rel.endswith)(_QT30):
                archives[rel] = (label, file)
            if ew(_QT29) and '/' not in rel and (is_gd or rel in all_active_plugins):
                plugin_files[rel] = file
                plugin_owner[rel] = label
            if wraps(rel, 'skse/plugins/', _QT28):
                configs[rel] = file
            if ew(_QT26):
                loose[rel] = label
                if is_gd:
                    vanilla.add(rel)
            if not is_gd and wraps(rel, 'meshes/', '.nif'):
                push(source_meshes, rel, label)
                result['loser_count'] += rel in winners
                winners[rel] = (label, file)
        if timed_out:
            return timeout_result()
    result['winner_count'] = len(winners)

    def generated_owner(name):
        return e['generated_output'] is True if (e := selected.get(cf(name))) is not None and 'generated_output' in e else any_in(_QT27, cf(name))
    eff_order = effective_load_order(uniq(imp + raw_plugins), {k: {'path': p} for k, p in plugin_files.items()}, implicit=imp)
    p_stems = [(stcf(p), i) for i, p in enumerate(eff_order)]
    archive_resources = set()
    ext_archive_resources = set()
    for label, archive in sk(archives.values(), lambda i: cf(i[1])):
        if now() >= deadline:
            return timeout_result()
        if extcf(archive) == '.ba2':
            ap_d(archive_problems, 'path reason', str(archive), 'BA2_UNVERIFIED')
        else:
            is_gd = label == 'GAME_DATA'
            stem = stemcf(archive)
            matched = [idx for s, idx in p_stems if _bsa_hit(stem, s)]
            if is_gd or matched:
                not_gen = not generated_owner(label)
                bsa_score = (max(matched, default=-1), 0 if is_gd else 1, -(2147483648 if is_gd else priority.get(cf(label), 1073741824)))
                try:
                    for member in bsa_inventory(archive):
                        if now() >= deadline:
                            return timeout_result()
                        if (rel := slcf(member['name']).lstrip('/')).endswith(_QT26):
                            archive_resources.add(rel)
                            if not_gen:
                                ext_archive_resources.add(rel)
                            if rel.endswith('.nif') and (rel not in archive_owner or bsa_score > archive_owner[rel][0]):
                                archive_owner[rel] = (bsa_score, label)
                            if is_gd:
                                vanilla.add(rel)
                except _E_OV as exc:
                    ap_d(archive_problems, 'path reason', str(archive), _err(exc))
    archive_problems.extend(uncertain)

    ext_tex_folders = {r.rsplit('/', 1)[0] for r in (*ext_archive_resources, *(r for r, nm in loose.items() if not generated_owner(nm))) if r.endswith('.dds')}
    ordered = sk(winners.items(), lambda it: (0 if cfin((ow := it[1][0]), changed) else 1, -1 if ow == 'OVERWRITE' else priority.get(cf(ow), 1073741824),
        it[0]))

    def _scan_nif(item):
        mesh, (owner, file) = item
        try:
            if (st := file.stat()).st_size > MAX_NIF_SIZE:
                return (mesh, owner, None, None, ValueError('NIF_EXCEEDS_32_MIB'))
            return ((mesh, owner, ckey, (val, True), None) if is_list((val := cached.get((ckey := _jd([PARSER_VERSION, mesh, cf(owner),
                st.st_size, st.st_mtime_ns], separators=_QT133))))) and all((is_dict(r) and gt_s(r, 'path') and gin(r, 'method', _QT1070) for r in val))
                else (mesh, owner, ckey, (texture_slots(rbytes(file)), False), None))
        except _E_OV as exc:
            return (mesh, owner, None, None, exc)
    entry_names = {e['name'] for e in entries if is_dict(e)}
    step = 512 if (threaded := clock is None and lgt(ordered, 64)) else 1
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, (os.cpu_count() or 4) * 2)) as pool:
        for start in range(0, len(ordered), step):
            if now() >= deadline:
                upd_k(result, 'status mods_not_reached', 'PARTIAL_TIME_LIMIT', sorted({nm for _, (nm, _) in ordered[start:] if nm != 'OVERWRITE'}))
                break
            for mesh, owner, ckey, payload_item, exc in (pool.map if threaded else map)(_scan_nif, ordered[start:start + step]):
                result['scanned_meshes'] = (sm := result['scanned_meshes'] + 1)
                if progress_every and sm % progress_every == 0:
                    _pfm('[textures] scanned {} winning meshes', sm)
                ow_k = cf(owner)
                is_van = mesh in vanilla
                upstream_loose = lgt((ochain := gseq(source_meshes, mesh)), 1)
                upstream = (ochain[-2] if upstream_loose else (archive_owner[mesh][1] if mesh in archive_owner else None)) if 'pgpatcher' in ow_k else None

                def add_row(sev, textures, status=None, **extra):
                    vapp(result, 'rows', {**mk('status severity mesh mod source_mod textures vanilla_mesh', status or sev, sev, mesh, owner, upstream,
                        textures, mesh if is_van else None), **{k: v for k, v in extra.items() if v}})
                    result[sev.lower() + '_count'] += 1
                    if status:
                        result['missing_count'] += 1
                if exc is not None:
                    add_row('UNVERIFIED', [], reason=_err(exc))
                else:
                    details, is_hit = payload_item
                    used_cache_keys.add(ckey)
                    result['cache_hits' if is_hit else 'cache_misses'] += 1
                    if not is_hit:
                        updated_cache[ckey] = details
                        cache_dirty = True
                    missing = []
                    for item in details:
                        if (ip := item['path']) not in loose and ip not in archive_resources:
                            if (reason := nx((allowed_refs[key] for who in (owner, upstream) if who and (key := (cf(who), cf(mesh), cf(ip))) in allowed_refs
                                and (who == owner or not upstream_loose or try_or(lambda w=who, t=ip: fsz((m := mod_root.joinpath(w, mesh))) <= MAX_NIF_SIZE
                                    and by_veq(texture_slots(rbytes(m)), 'path', t), False, _E_OV))))) is None:
                                missing.append(item)
                            else:
                                add_row('ALLOWED', [ip], reason=reason)
                    if missing:
                        mpaths = sorted(plks(missing, 'path'))
                        if archive_problems:
                            add_row('UNVERIFIED', mpaths, reason='ARCHIVE_OR_PATH_UNVERIFIED')
                        else:
                            unreach = (
                                'OUTSIDE_GAME_MESHES' if nsw(mesh, 'meshes/')
                                else nx((code for tok, code, pfx in _UNREACH_RULES if (mesh.startswith(tok) if pfx else tok in mesh)))
                                or ('CREATION_CLUB_NOT_ACTIVE' if (cm := _QR130.search(mesh))
                                    and nany((cf_start(p, cm[1] if cm[1].startswith('cc') else 'cc' + cm[1]) for p in enabled_plugins))
                                    else _facegen_not_loaded(mesh, mod_root / owner, face_ids))
                                or ('GENERATED_REFIT_ORPHAN' if generated_owner(owner) and not (is_van or mesh in ext_archive_resources
                                    or any((cfne(s, ow_k) and not generated_owner(s) for s in ochain)))
                                    and nany((i['path'].rsplit('/', 1)[0] in ext_tex_folders for i in missing)) else None)
                            )
                            if not unreach and not is_van and '/facegendata/' not in mesh:
                                if not named:
                                    named.append(named_models(plugin_files.values(), configs.values()))
                                if vok(named, 0) and _model_key(mesh) not in named[0]:
                                    unreach = 'NO_PLUGIN_NAMES_IT'
                            add_row((sev := 'UNREACHABLE' if unreach else 'PURPLE' if any((veq(i, 'slot', 0) if vok(i, 'slot')
                                else new(i['path'].rsplit('/', 1)[-1][:-4], DEGRADED_SUFFIXES) for i in missing)) else 'DEGRADED'),
                                mpaths, 'UNREACHABLE' if unreach else 'MISSING_TEXTURE',
                                texture_details=missing, method='NISTRING' if by_veq(missing, 'method', 'NISTRING') else 'LENGTH_PREFIXED',
                                unreachable_reason=unreach, note='; '.join((m for c, m in (
                                    (has_g(missing, 'absolute'), 'PATH_ABSOLUTE: author path normalized to Data/textures tail'),
                                    (cfin(mesh, cfs(map(str, g2(selected, ow_k, 'exclude_files', ())))), 'catalogue exclusion awaits a verified reinstall'),
                                ) if c)),
                                suggestion='exclude_files: ' + mesh if sev == 'PURPLE' and is_van and owner in entry_names else '')
    if veq(result, 'status', 'COMPLETE') and not archive_problems:
        mm_rows = _missing_plugin_meshes(*(mm_a := (eff_order, plugin_files, plugin_owner, {r for r in (*loose, *archive_resources) if r.endswith('.nif')})))
        result['rows'] += [mk('status severity mesh mod plugin source_mod textures vanilla_mesh', 'MISSING_MESH', 'MISSING_MESH', m_rel, m_owner,
            m_plugin, None, [], None) for m_owner, m_plugin, m_rel in mm_rows]
        result['missing_mesh_count'] += len(mm_rows)
        result['missing_model_refs'] = [mk('mod plugin mesh', *r) for r in _missing_plugin_meshes(*mm_a, all_types=True)]
    result['rows'].sort(key=lambda r: (SEVERITY_ORDER.get(r['severity'], 99), cfk(r, 'mod'), r['mesh']))
    if vfs_fp:
        result['vfs_fingerprint'] = vfs_fp
    if cache_path is not None:
        items = updated_cache if vne(result, 'status', 'COMPLETE') else pick_k(updated_cache, used_cache_keys)
        pass_rep = dict(result, cache_status='CACHED') if vfs_fp and veq(purple_gate(result), 'status', 'PASS') else None
        if cache_dirty or lne(items, len(cached)) or (vfs_fp and (gne(pl_, 'vfs_fingerprint', vfs_fp)
            or (pass_rep and not gt_d(pl_, 'cached_report')))):
            try:
                mkdirp(cache_file)
                doc = {'schema': TEXTURE_CACHE_SCHEMA, 'parser_version': PARSER_VERSION,
                    **({'vfs_fingerprint': vfs_fp} if vfs_fp else {}), **({'cached_report': pass_rep} if pass_rep else {})}
                if lgt(items, TEXTURE_CACHE_COMPACT_THRESHOLD):
                    arb_p(sidecar, _zcmp(_mdumps((*chdr, {k: [(r['path'], r.get('slot'), geq(r, 'method', 'NISTRING'),
                        r.get('texture_set', -1), gb(r, 'absolute')) for r in rows] for k, rows in items.items()})), 1))
                    upd_k(doc, 'storage sidecar count items', 'marshal', sidecar.name, len(items), {})
                else:
                    unlink_ok(sidecar)
                    doc['items'] = items
                _modops().write_json(cache_file, doc)
                result['cache_status'] = 'UPDATED'
            except _E_OVT as exc:
                upd_k(result, 'cache_status cache_error', 'WRITE_UNVERIFIED', _err(exc))
        else:
            result['cache_status'] = 'UNCHANGED'
    else:
        result['cache_status'] = 'READ_ONLY'
    result['elapsed_seconds'] = g_sec(now, start_time)
    return result
FORMS_IN_GROUP_LABEL = frozenset(_VT['forms_in_group_label'])
LAYOUTS = {enc_u(k): {enc_u(sk): sv for sk, sv in v.items()} for k, v in vit(_VT, 'layouts')}

class CompactSkip(ValueError):

    def __init__(self, reason, detail=''):
        self.reason = reason
        self.detail = detail
        super().__init__(reason + (': ' + detail if detail else ''))

def _cs(c, m, d=''):
    if c:
        raise CompactSkip(m, d)

def hedr_version(path):
    return _tes4(path)['version'] or 0
_L2_CACHE = None

def l2_layouts():
    global _L2_CACHE
    if _L2_CACHE is not None:
        return _L2_CACHE
    import modops_conflict_patch as cp
    _L2_CACHE = (out := {enc_u(rt): {enc_u(s): sp for s, sp in vit(cp.LAYOUT, rt)} for rt, on in vit(cp._RULES, 'l2_compact') if on and rt in cp.LAYOUT})
    return out

def all_form_version_44(data, *, allow_zero=False):
    ok_v = _QT4082 if allow_zero else (44,)
    return (False if (meta := _try(None, _rtes4, data, err=_E_VS)) is None or ('record_form_version' in meta and g0(meta, 'record_form_version') not in ok_v)
        else all((u16(data, at + 20) in ok_v for at, _k, _f, _id, _e, _d in iter_records(data, len(data), meta['start']))))

def partition_dependents(dependents):
    exact = frozenset(sub2((rc := qa_table('relief_c')), 'frozensets', 'REGEN_OUTPUT_PLUGINS'))
    pfxs = tuple(sub2(rc, 'frozensets', 'REGEN_OUTPUT_PREFIXES'))
    real = []
    regen = []
    for d in dependents:
        (regen if (low := cf(d)) in exact or low.startswith(pfxs) else real).append(d)
    return (real, regen)

def allocation(info, *, allow_hedr_upgrade=False):
    _cs(lne(set((ids := info['new_ids'])), len(ids)), 'DUPLICATE_NEW_FORMID')
    _cs((spill := not (is_171 := gf0(info, 'hedr_version') >= 1.71 - 1e-05)
        and llt(excl(range(2048, 4096), {v for v in ids if 2048 <= v <= 4095}), sum((o < 2048 or o > 4095 for o in ids))))
        and not allow_hedr_upgrade, 'FORM_VERSION_TOO_OLD_FOR_LOW_ESL_IDS')
    _cs(spill and ng(info, 'all_form_version_44'), 'UNSUPPORTED_FORM_VERSION')
    min_id = 1 if (eff_171 := is_171 or spill) else 2048
    free = iter(excl(range(2048, 4096), (reserved := {v for v in ids if min_id <= v <= 4095})) + (excl(range(1, 2048), reserved) if eff_171 else []))
    own_index = vl(info, 'masters')
    changed = {}
    for old in ids:
        if old < min_id or old > 4095:
            try:
                changed[own_index << 24 | old] = own_index << 24 | next(free)
            except StopIteration as exc:
                raise CompactSkip('NO_ESL_SLOTS') from exc
    _cs(not changed and not spill, 'ALREADY_ELIGIBLE')
    if spill:
        info['_hedr_upgrade'] = True
    return changed

def _tag2(a, b):
    return '{}/{}'.format(dec_a(a), dec_a(b))

def _spec_offsets(kind, sub, payload, spec, mapping, where=None):
    def w():
        return where() if where else _tag2(kind, sub)
    if sub == b'VMAD':
        _cs(True, 'VMAD_UNSUPPORTED', w())
    n = len(payload)

    def bad(m=None):
        _cs(True, 'BAD_REFERENCE_LAYOUT', w() if m is None else m)
    if (sk := spec[0] if is_tup(spec) else spec) == 'coed':
        if n != 12:
            bad()
        _cs(mapping is not None and u32(payload, 4) in mapping, 'UNSUPPORTED_REFERENCE_LAYOUT', 'COED_AMBIGUOUS_SLOT_4')
        return (0,)
    if sk in _QT3013:
        import modops_conflict_patch as cp
        try:
            return (cp._ctda_offsets if sk == 'ctda' else cp._alttex_offsets)(payload, dec_a(kind), dec_a(sub))
        except cp.Skip as exc:
            raise CompactSkip('UNSUPPORTED_REFERENCE_LAYOUT', '{}: {}'.format(w(), exc.reason)) from exc
    return (
        () if sk in _QT3012
        else ((0,) if n == (4 if sk == 'P' else 8) else bad()) if sk in _QT25
        else (range(0, n, 4) if n % 4 == 0 else bad('FormID array length')) if sk == 'A'
        else (spec[2] if (n == spec[1] if vok(spec, 1) else all((0 <= o <= n - 4 for o in spec[2]))) else bad()) if sk == 'fid'
        else (tuple((at + o for at in range(0, n, s1) for o in spec[2])) if (s1 := spec[1]) > 0 and n % s1 == 0
            and all((0 <= o <= s1 - 4 for o in spec[2])) else bad()) if sk == 'arr'
        else (bad() if (offs := dict(spec[1]).get(n)) is None else offs) if sk == 'sized'
        else (((4,) if payload[0] & 4 else ()) if n == 16 else bad()) if sk == 'book'
        else _cs(True, 'UNSUPPORTED_REFERENCE_LAYOUT' if sk in _QT3014 else 'UNSUPPORTED_LAYOUT', w())
    )

def _unpacked(body, flags, reason):
    if not flags & COMPRESSED:
        return body
    try:
        return decompress_record(body, MAX_RECORD)
    except (ValueError, _zerr) as exc:
        raise CompactSkip(reason, str(exc)) from exc

def transform(data, mapping, *, light, upgrade_hedr=False, hedr_version_override=None):
    _cs(llt(data, 24) or data[:4] != b'TES4', 'INVALID_TES4')
    try:
        start = _rtes4(data)['start']
    except _E_VS as exc:
        raise CompactSkip('INVALID_TES4', str(exc)) from exc
    flags = u32((tes4 := bytearray(data[:start])), 8)
    _pki('<I', tes4, 8, flags | ESL_FLAG if light else flags & ~ESL_FLAG)
    if hedr_version_override is not None or upgrade_hedr:
        for sub, s0, s1, _ in _sub_spans(tes4, 24, len(tes4), 'INVALID_TES4'):
            if sub == b'HEDR' and s1 - s0 >= 4:
                _pki('<f', tes4, s0, float(1.71 if hedr_version_override is None else hedr_version_override))
                break
        else:
            _cs(True, 'INVALID_TES4', 'missing HEDR')
    counts = _jl('{"records":0,"subrecords":0,"compressed":0,"groups":0}')

    def remap(buf, off):
        if (old := u32(buf, off)) in mapping:
            _pki('<I', buf, off, mapping[old])

    def tree(at, end, depth=0):
        _cs(depth > 64, 'UNSUPPORTED_RECORD', 'GRUP depth')
        out = bytearray()
        while at < end:
            _cs(at + 24 > end, 'BAD_RECORD', 'truncated header')
            kind, length = _up('<4sI', (hdr := bytearray(data[at:at + 24])))
            if kind == b'GRUP':
                _cs(length < 24 or at + length > end, 'BAD_GROUP')
                content = tree(at + 24, at + length, depth + 1)
                if (gt := i32(hdr, 12)) in FORMS_IN_GROUP_LABEL:
                    remap(hdr, 8)
                else:
                    _cs(gt not in _QT24, 'UNSUPPORTED_GROUP', str(gt))
                _pki('<I', hdr, 4, len(content) + 24)
                out += hdr + content
                counts['groups'] += 1
                at += length
                continue
            _cs((last := at + 24 + length) > end, 'BAD_RECORD', 'record size exceeds group')
            _cs(u16(hdr, 20) != 44, 'UNSUPPORTED_FORM_VERSION', dec_a(kind))
            flags, formid = _up('<II', hdr, 8)
            _cs(kind == b'CELL' and formid in mapping, 'UNSUPPORTED_RECORD', 'CELL block labels follow the FormID')
            _cs((layout := l2_layouts().get(kind) or LAYOUTS.get(kind)) is None, 'UNSUPPORTED_RECORD', dec_a(kind))
            out_b = bytearray((body := _unpacked(data[at + 24:last], flags, 'BAD_COMPRESSED_RECORD')))
            for sub, s0, send, _ in _sub_spans(body, 0, len(body), 'BAD_SUBRECORD'):
                if sub == b'VMAD' or (method := layout.get(sub)) is None:
                    _cs(True, 'VMAD_UNSUPPORTED' if sub == b'VMAD' else 'UNSUPPORTED_RECORD', _tag2(kind, sub))
                for off in _spec_offsets(kind, sub, body[s0:send], method, mapping):
                    remap(out_b, s0 + off)
                counts['subrecords'] += 1
            new_body = _pack_body(bytes(out_b), flags)
            if flags & COMPRESSED:
                counts['compressed'] += 1
            remap(hdr, 12)
            _pki('<I', hdr, 4, len(new_body))
            out += hdr + new_body
            counts['records'] += 1
            at = last
        _cs(at != end, 'BAD_RECORD', 'group not consumed')
        return bytes(out)
    return (bytes(tes4) + tree(start, len(data)), counts)

def logical_structure(data):
    _cs(llt(data, 24), 'BAD_RECORD')
    _pki('<I', (header := bytearray(data[:(at := _rtes4(data)['start'])])), 8, u32(header, 8) & ~ESL_FLAG)
    out = [bytes(header)]
    while at < len(data):
        typ, n = _up('<4sI', (hdr := data[at:(_c0 := at + 24)]))
        if typ == b'GRUP':
            ap(out, b'GRUP', hdr[8:24])
            at = _c0
        else:
            ap(out, typ, hdr[8:24], _zdec(data[at + 28:_c0 + n]) if u32(hdr, 8) & COMPRESSED else data[_c0:_c0 + n])
            at = _c0 + n
    return out

def verify_no_high_own_formids(candidate):
    own = vl((info := _rtes4(candidate)), 'masters')
    min_id = 1 if (info['version'] or 0) >= 1.71 - 1e-05 else 2048

    def hi(v):
        return v >> 24 == own and not min_id <= v & 16777215 <= 4095
    l2 = l2_layouts()
    for at, kind, flags, formid, end, _ in iter_records(candidate, len(candidate), info['start']):
        _cs(hi(formid), 'VERIFY_OWN_FORMID_HIGH', 'record {!r} at {}'.format(kind, at))
        lay = l2.get(kind) or LAYOUTS.get(kind) or {}
        for tag, payload in iter_subrecords(_unpacked(candidate[at + 24:end], flags, 'VERIFY_UNPACK_FAILED')):
            if (spec := lay.get(tag)) is not None:
                for off in _spec_offsets(kind, tag, payload, spec, None):
                    if (ref := u32(payload, off)) and hi(ref):
                        _cs(True, 'VERIFY_OWN_FORMID_HIGH', _tag2(kind, tag))
    return True

def validate_rewrite(original, rewritten, mapping, stats, *, upgrade_hedr=False):
    from modops_stability import eligibility, scan_formids
    with tempfile.TemporaryDirectory(prefix='modops-compact-verify-') as folder:
        (target := Path(folder, 'Proposed.esp')).write_bytes(rewritten)
        _ok, reason = eligibility((info := scan_formids(target)))
        min_id = 1 if gf0(info, 'hedr_version') >= 1.71 - 1e-05 else 2048
        _cs(reason != 'ALREADY_LIGHT' or any((i < min_id or i > 4095 for i in info['new_ids'])), 'VERIFY_ELIGIBILITY', reason)
    verify_no_high_own_formids(rewritten)
    restored, reverse_stats = transform(rewritten, {v: k for k, v in mapping.items()}, light=False,
        hedr_version_override=_rtes4(original)['version'] if upgrade_hedr else None)
    _cs(stats != reverse_stats or logical_structure(original) != logical_structure(restored), 'VERIFY_REVERSE_MISMATCH')
    return True

class VmadError(PluginError):
    pass

def _ve(c, m):
    ban(c, m, VmadError)

def parse_vmad(data):
    upd_k((reader := Cursor(data)).__dict__, 'error short', VmadError, 'truncated VMAD scripts section')
    rn = reader.number

    def nm():
        _ve(not 0 < (sz := rn('<H')) < 200 or nall((32 <= x < 127 for x in reader.take(sz))), 'nonprintable or oversized script/property name')
    version, fmt, count = _up('<HHH', reader.take(6))
    _ve(not 1 <= version <= 6 or fmt not in _QT101 or count > MAX_SCRIPT_COUNT, 'invalid VMAD header')

    def val(k):
        reader.take(rn('<H') if k == 2 else (0, 8, 0, 4, 4, 1)[k])
    for _ in range(count):
        nm()
        if version >= 4:
            rn('<B')
        _ve((props := rn('<H')) > MAX_PROPERTIES, 'unreasonable property count %s' % props)
        for _ in range(props):
            nm()
            _ve((kind := rn('<B')) not in _QT21, 'invalid VMAD property type %s' % kind)
            if version >= 4:
                rn('<B')
            if 11 <= kind <= 15:
                _ve((cnt := rn('<I')) > MAX_ARRAY, 'VMAD array too large: %s' % cnt)
                for _ in range(cnt):
                    val(kind - 10)
            else:
                val(kind)
    return reader.pos

def _decompress(body):
    return decompress_record(body, MAX_UNPACKED)
_VMAD_SEEN = {}

def vmad_scan_plugin(path):
    path = Path(path)
    if (seen := try_or(lambda: (str(path), (st := path.stat()).st_size, st.st_mtime_ns), None, OSError)) in _VMAD_SEEN:
        return dict(_VMAD_SEEN[seen])
    report = {**_jl('{"errors":[],"review":[],"watch":[],"records":0,"form43_records":0,"tes4_form_version":null,'
        '"hedr_version":null,"vmad":0,"compressed":0,"masters":[],"vmad_errors":[]}'), 'plugin': path.name, 'path': str(path)}
    try:
        with _plugin_buf(path) as (mm, size, header):
            report['masters'] = header['masters']
            hedr, tes4_form = gv(header, 'version record_form_version')
            upd_k(report, 'tes4_form_version hedr_version', tes4_form, hedr)
            if (hedr is not None and hedr < 1.7) or tes4_form < 44:
                vapp(report, *(('review', 'FORM_VERSION_43_OLDRIM') if hedr is None or hedr < 1.7 else ('watch', 'TES4_FORM_BELOW_44_WITH_SSE_HEDR')))
            for pos, kind, flags, formid, end, _ in iter_records(mm, size, header['start']):
                report['records'] += 1
                report['form43_records'] += u16(_raw_slice(mm, pos + 20, pos + 22)) < 44
                body = _raw_slice(mm, pos + 24, end)
                try:
                    if flags & COMPRESSED:
                        report['compressed'] += 1
                        body = decompress_record(body, MAX_UNPACKED)
                    if kind not in _QT4046:
                        for _tag, payload in iter_subrecords(body, wanted={b'VMAD'}):
                            report['vmad'] += 1
                            parse_vmad(payload)
                except (PluginError, _SE, ValueError, _zerr) as exc:
                    vapp(report, 'errors', (detail := '{} 0x{:08X} at {}: {}'.format(dec_a(kind), formid, pos, _err(exc))))
                    if isinstance(exc, VmadError):
                        vapp(report, 'vmad_errors', detail)
                    if lge(report['errors'], 20):
                        break
    except READ_ERRORS as exc:
        vapp(report, 'errors', f'SCAN_UNREADABLE: {_err(exc)}')
    report['status'] = 'MALFORMED' if report['errors'] else 'REVIEW' if report['review'] else 'WATCH' if report['watch'] else 'PASS'
    if seen and nv(report, 'errors') and time.time_ns() - seen[2] > 2000000000:
        _VMAD_SEEN[seen] = report
    return dict(report)

def _proven_vmad(result):
    return geq(result, 'status', 'MALFORMED') and bool(result.get('vmad_errors') or any(('VmadError:' in str(m) for m in gt(result, 'errors'))))

def gate(ctx, *, fix=False, scan_one=vmad_scan_plugin, output=True, sleeper=None):
    sleeper = nn(sleeper, time.sleep)
    active, visible = profile_winners(ctx)
    if (reported := ga(ctx, '_plugincheck_logged')) is None:
        reported = ctx._plugincheck_logged = set()
    scanned = []

    def unproven(r):
        return geq(r, 'status', 'MALFORMED') and not _proven_vmad(r)

    def inspect(name, winner):
        return {**scan_one(winner['path']), 'plugin': name, 'provider': winner['provider']}
    for name in active:
        if (winner := visible.get(cf(name))) is None:
            row = {**_jl('{"status":"MISSING","provider":null,"errors":["active plugin has no winning file"],"review":[],"masters":[],"vmad_errors":[]}'),
                'plugin': name}
        elif unproven((row := inspect(name, winner))) and fix:
            pfm('[plugincheck] {}: non-VMAD/unreadable; retrying read once in 2 s', name)
            sleeper(2)
            if unproven((row := inspect(name, winner))):
                row['status'] = 'REVIEW'
                push(row, 'review', 'SCAN_UNREADABLE_OR_NON_VMAD_STRUCTURE_NOT_DEACTIVATED')
        scanned.append(row)
        if gne(row, 'status', 'PASS') and (finding := (cf(name), row.get('status'), tuple((str(r) for f in _QT1071 for r in gseq(row, f))))) not in reported:
            print('[plugincheck] {}: {} '.format(name, row['status']) + '; '.join(gor2(row, 'errors', 'review') or row.get('watch') or []))
            reported.add(finding)
    report = mku(
        _jl('{"schema":"modops.plugincheck.v1","disabled":[],"disabled_plugins":[],"disabled_providers":[]}'),
        'active scanned malformed blocked review watch form43_records status',
        len(active), scanned, plk_geq((to_disable := [r for r in scanned if geq(r, 'status', 'MISSING') or _proven_vmad(r)]),
            'plugin', 'status', 'MALFORMED'),
        (blocked := [{'plugin': r['plugin'], 'required_by': deps} for r in to_disable
            if (deps := [o['plugin'] for o in scanned if cfne(o['plugin'], (rp := cfk(r, 'plugin'))) and any((cfeq(m, rp) for m in gt(o, 'masters')))])]),
        plk_geq(scanned, 'plugin', 'status', 'REVIEW'), plk_geq(scanned, 'plugin', 'status', 'WATCH'),
        sum((g0(r, 'form43_records') for r in scanned)), 'BLOCKED_DEPENDENCY' if blocked and fix else 'PASS',
    )

    def save():
        return _modops().write_json(pf(ctx, 'modops-plugincheck.json'), report) if output else None
    if blocked and fix:
        save()
        raise _modops().ModopsError('unsafe VMAD plugin is a master of active plugins: ' + '; '.join(('{} -> {}'.format(r['plugin'], jc(r['required_by']))
            for r in blocked)))
    if fix and to_disable:
        dis = report['disabled']
        dis_k = {cfk(r, 'plugin') for r in to_disable}
        for i, line in enumerate((lines := slines(rtext_s((pfile := pf(ctx, 'plugins.txt')))))):
            if line.startswith('*') and scf(line[1:]) in dis_k:
                lines[i] = line[1:]
                dis.append(line[1:].strip())
        if dis:
            _modops().write_text(pfile, j0(lines))
            upd_k(report, 'disabled_plugins disabled_providers status', list(dis),
                [{'plugin': r['plugin'], 'provider': r.get('provider')} for r in to_disable if cfin(r['plugin'], cfs(dis))], 'DEACTIVATED')
    if veq(report, 'status', 'PASS'):
        report['status'] = 'REVIEW' if report['review'] or to_disable else 'WATCH' if report['watch'] else 'PASS'
    save()
    return report
NAVMESH = b'NAVM'
REFERENCES = frozenset(_QT20)
WATCHED = REFERENCES | {NAVMESH}
OFFICIAL_CLEAN_MASTERS = BASE_PLUGINS[1:]
QAC_ALLOWLIST = CONFIG_DIR / 'quick-auto-clean.json'

def qac_allowlist(path=QAC_ALLOWLIST):
    names = _folded(OFFICIAL_CLEAN_MASTERS)
    if nisf((path := Path(path))):
        return names
    ban(nlist((entries := og(read_json(path), 'plugins'))), f'{path.name}: plugins must be a list')
    for entry in entries:
        ban(ntext((plugin := og(entry, 'plugin'))) or not cf_end(plugin, PLUGIN_EXTS) or (not strip_s(gstr(entry, 'reason'))),
            f'{path.name}: every entry needs a plugin file name and a reason')
        names.add(cf(plugin))
    return names

def dirty_plugins(ctx):
    import modops_bashtags as _bt
    from modops_compat_patches import _ORIG_LOAD_ML, _load_masterlist
    from modops_stability import LOOT_MASTERLIST_PIN
    ml_path = tl_p(ctx, 'loot-data/games/Skyrim Special Edition/masterlist.yaml')
    sha = LOOT_MASTERLIST_PIN['sha256']
    masterlist = _load_masterlist(ml_path, sha, m2(ctx, 'modops/tool-inputs/masterlist-parsed.marshal') if ga(ctx,
        'mo2') else None) if isf(ml_path) and _bt.load_masterlist is _ORIG_LOAD_ML else _bt.load_masterlist(ml_path, expected_sha256=sha)
    allowed = qac_allowlist()
    out = _jl('{"clean":[],"left":[]}')
    for name, path, provider in load_order(ctx)[0]:
        if (sums := {int(str(d.get('crc', -1)), 0) for e in masterlist.entries_for(name) for d in gseq(e.raw, 'dirty')}) and _bt.file_crc32(path) in sums:
            vapp(out, 'clean' if provider and cfin(name, allowed) else 'left', name)
    return out

def _dr_key(origin, object_id):
    return '{}:{:06X}'.format(cf(origin), object_id)

def dr_scan_plugin(path):
    deleted = []
    overrides = []
    unresolved = 0
    with _plugin_buf(path) as (view, size, tes4):
        masters = tes4['masters']
        for _pos, tag, flags, form_id, _end, _dial in iter_records(view, size, tes4['start']):
            if tag in WATCHED:
                object_id = form_id & 16777215
                if lgt(masters, (index := form_id >> 24)):
                    overrides.append(_dr_key((origin := masters[index]), object_id))
                elif leq(masters, index):
                    origin = pn_of(path)
                else:
                    unresolved += 1
                    continue
                if flags & DELETED_FLAG:
                    deleted.append([dec_a(tag), origin, '%06X' % object_id, '%08X' % form_id, bool(flags & 1024)])
    return mk('masters deleted overrides unresolved', masters, deleted, overrides, unresolved)

def evaluate(scans, official=()):
    wanted = {_dr_key(row[1], i16(row[2])) for _n, _p, scan in scans for row in scan['deleted']}
    last = {k: index for index, (_n, _p, scan) in enumerate(scans)
        for k in (*scan['overrides'], *(_dr_key(r[1], i16(r[2])) for r in scan['deleted'])) if k in wanted}
    navmesh = _jl('{"winning_deleted":[],"overridden_deleted":[],"official_winning_deleted":[]}')
    official = cfs(official)
    udr = _jl('{"winning":0,"overridden":0,"by_plugin":{},"winning_sample":[],"winning_persistent":[]}')
    unresolved = {}
    for index, (name, provider, scan) in enumerate(scans):
        if (u := scan.get('unresolved')):
            unresolved[name] = u
        for kind, origin, object_id, form_id, persistent in scan['deleted']:
            row = {**mk('plugin provider type form_id origin object_id', name, provider, kind, form_id, origin, object_id),
                **({'overridden_by': sub2(scans, winner, 0)} if (winner := last[_dr_key(origin, i16(object_id))]) != index else {})}
            if kind == 'NAVM':
                vapp(navmesh, 'overridden_deleted' if winner != index else 'official_winning_deleted' if cfin(name, official) else 'winning_deleted', row)
            elif winner != index:
                udr['overridden'] += 1
            else:
                udr['winning'] += 1
                inc(udr['by_plugin'], name)
                if llt(udr['winning_sample'], LIST_LIMIT):
                    vapp(udr, 'winning_sample', row)
                if persistent and cfnin(name, official):
                    vapp(udr, 'winning_persistent', row)
    return {'navmesh': navmesh, 'udr': udr, 'unresolved_form_ids': unresolved}

def _implicit(ctx):
    return try_or(lambda: list(_modops().implicit_game_plugins(ctx)), list(BASE_PLUGINS), (AttributeError, ImportError, OSError, TypeError))

def load_order(ctx):
    ban((names := active_plugins((profile := pf(ctx)))) is None, f'plugins.txt missing in {profile}', FileNotFoundError)
    where = _index_locations(m2(ctx), profile, game / 'Data' if (game := gm(ctx) if ga(ctx, 'game') else None) else None)
    implicit = _implicit(ctx)
    return ([(path.name, path, provider) for path, provider in (where[cf(n)] for n in effective_load_order(uniq([*implicit, *names]), {k: {'path': p,
        'provider': v} for k, (p, v) in where.items()}, implicit=implicit) if cfin(n, where))], cf_excl(names, where))

class _Run:

    def __init__(self, dry):
        upd_k(self.__dict__, 'dry removed failed kept', dry, [], [], {})
        self.files = self.bytes = 0

    def remove(self, path, root, rule):
        row = {'path': str((path := Path(path))), 'rule': rule}

        def fail(error):
            self.failed.append({**row, 'error': error})
            return False
        if is_link(path) or not try_or(lambda: _real(path.parent).is_relative_to(_real(root)), False, _E_OV) or _real(path) == _real(root):
            return fail('OUTSIDE_OWNED_ROOT')
        files = size = 0
        try:
            if isf(path):
                files = 1
                size = path.lstat().st_size
            else:
                for _, e in scan_tree(path, lower=False):
                    try:
                        size += stat_ns(e).st_size
                        files += 1
                    except OSError:
                        pass
        except OSError:
            files = size = 0
        if not self.dry:
            try:
                if isf(path):
                    path.unlink()
                else:
                    shutil.rmtree(path, onerror=lambda fn, t, _e: (_chmod(t, 448), fn(t)))
                ban(exi(path), 'still present', OSError)
            except OSError as exc:
                return fail(ename(exc))
        self.removed.append({**row, 'files': files, 'bytes': size})
        self.files += files
        self.bytes += size
        return True

def qa_run_victims(root, keep=KEEP_QA_RUNS):
    protected = {*(runs := sk((p for p in _rls(root) if RUN_NAME.fullmatch(p.name)), ag('name'), rev=True))[:keep],
        *next(([r] for r in runs if geq(read_json_dict(r / 'modops-world.json'), 'status', 'PASS')), ())}
    return (excl(runs, protected), sk(protected, ag('name')))

def _mtime(path):
    return _try(0, fmtime, path)

def _backup_key(path):
    return (path.name.rsplit('-', 1)[0], max(_mtime(path), _mtime(path / 'manifest.json')), path.name)

def _whole_snapshot(path):
    return bool(by_geq(gseq(read_json_dict(path / 'manifest.json'), 'records'), 'root', 'profile'))
LAST_GOOD = 'last-good.json'

def snapshots_since_good(ctx):
    at = og(read_json_dict(m2(ctx, 'modops', LAST_GOOD)), 'at') or math.inf

    def made(p):
        return _mtime(p / 'manifest.json')
    return sk((p for p in ctx.backup.glob('snapshot-*') if made(p) >= at and _whole_snapshot(p)), made)

def replace_snapshot_victims(ctx, now=None):
    stamp = _now_ts(now)
    out = []
    profiles = _prof_dirs(ctx) if ga(ctx, 'mo2') else []
    if ga(ctx, 'profile_dir') and isd(ctx.profile_dir) and pf(ctx) not in profiles:
        profiles.append(pf(ctx))
    for profile in profiles:
        if _rdir((root := profile / 'modops-replace-snapshots')):
            active = set()
            for job in gseq(read_json_dict((state_file := profile / 'modops-add.json')), 'pending'):
                if is_dict(job) and (sd := job.get('snapshot_dir')):
                    active.add(ncf((sp := Path(sd))))
                    if (rp := _try(None, _real, sp)) is not None:
                        active.add(rp)
            settled = isf(state_file)
            for d in _real_dirs(root):
                if ncf(d) not in active and not try_or(lambda: _real(d) in active, True, OSError) and (settled or stamp - _mtime(d) > TEMP_MAX_AGE):
                    ap(out, d, root)
    return out

def backup_victims(ctx):
    victims = []
    kept = {}
    if nisd(ctx.backup):
        return (victims, kept)
    protected = cfs(map(pn_of, ga(ctx, '_extra_snapshots') or ())) | cfs(ga(ctx, '_backup_completions') or ())
    if (bk := ga(ga(ctx, '_go_launch_budget'), 'backup')):
        protected.add(ncf(Path(bk)))
    roots = ([Path(p)] if (p := ga(ctx, 'profile_dir')) else []) + ([m2(ctx, 'modops'), m2(ctx, 'modops/renewal'), *_prof_dirs(ctx)] if ga(ctx, 'mo2') else [])

    def collect(node):
        if is_dict(node):
            for k, v in node.items():
                if k in _QT19 and is_text(v) and v.strip():
                    protected.add(ncf(Path(v)))
                else:
                    collect(v)
        elif is_list(node):
            for item in node:
                collect(item)
    for root in dict.fromkeys((r for r in roots if isd(r))):
        for pat in _QT18:
            for fp in _ls(root, pat):
                if (doc := read_json_dict(fp)):
                    collect(gseq(doc, 'pending') if fp.name == 'modops-add.json' else doc)
    go_started = getattr(ctx, '_go_started', math.inf)
    today = _date_cls.today()
    for kind in _QT17:
        folders = sk((p for p in _real_dirs(ctx.backup) if p.name.startswith(kind + '-')), _backup_key, rev=True)
        whole = (lambda p: any((cf_end(f, '.ess') for f in gseq(read_json_dict(p / 'manifest.json'), 'files')))) if kind == 'saves' else _whole_snapshot
        base = set(next(([f] for f in folders if whole(f)), folders[:1]))
        keep_n = (
            ({since[0], *sk((set(since[1:]) | base) - {since[0]}, _backup_key, rev=True)[:max(0, KEEP_SNAPSHOTS - 1)]}
                if (since := snapshots_since_good(ctx) if ga(ctx, 'mo2') else []) else base)
            if kind == 'snapshot' else set(sk(base.union({d.date().isocalendar()[:2]: f for f in reversed(folders)
                if (d := _try(None, _dt_cls.strptime, f.name.split('-')[1][:8], '%Y%m%d', err=ValueError))
                and (today - d.date()).days < 31 and whole(f)}.values()), _backup_key, rev=True)[:KEEP_SAVE_BACKUPS])
        )
        kept[kind] = len((hold := {f for f in folders if ncf(f) in protected or _mtime(f) >= go_started} | keep_n))
        victims += excl(folders, hold)
    return (victims, kept)

def runner_victims(runner, keep=KEEP_RUNNER):
    groups = {}
    try:
        for path in runner.iterdir():
            if (m := RUNNER_FILE.fullmatch(path.name)) and _rfile(path):
                push(groups, m[1], path)
    except OSError:
        return ([], 0)
    ordered = sk(groups, lambda s: (max(map(_mtime, groups[s])), s), rev=True)
    return ([p for s in ordered[keep:] for p in groups[s]], min(len(ordered), keep))

def temp_victims(temp, now, max_age=TEMP_MAX_AGE):
    return [p for p in _ls(temp) if p.name.startswith(TEMP_PREFIXES) and _rdir(p) and now - _mtime(p) > max_age]

def sp_english(name):
    return name.isascii() and amap(str.isalpha, name)

def _mod_roots(mods_dir, enabled_mods, overwrite_dir=None):
    return [Path(mods_dir, m) for m in enabled_mods] + ([Path(overwrite_dir)] if overwrite_dir and isd(overwrite_dir) else [])

def _ce_won(mods_dir, enabled_mods, pattern, overwrite_dir=None):
    return {cf(relp(p, root)): p for root in _mod_roots(mods_dir, enabled_mods, overwrite_dir) for p in root.glob(pattern) if isf(p)}

def _ce_text(path):
    return _try('', rtext, path)

def _oar_presets(node):
    if is_dict(node):
        if gs_o(node, 'condition').upper() == 'PRESET':
            yield (gnm(p) if is_dict((p := node.get('Preset'))) else p)
        node = lvals(node)
    for child in node if is_list(node) else ():
        yield from _oar_presets(child)

def _mcmu_overwrite_off(text):
    sec = val = ''
    for ln in text.lstrip('\ufeff').splitlines():
        if not (s := ln.strip()) or vin(s, 0, '#;'):
            continue
        if veq(s, 0, '[') and ']' in s:
            sec = scf(s[1:s.index(']')])
        elif '=' in s and sec == 'general' and scf((kv := s.split('=', 1))[0]) == 'boverwriteinvalidscripts':
            val = vstrip(kv, 1)
    return bool(val) and vin(val, 0, '0fFnN')

_CE_DIRS = _jl('{"skse":[1,"Plugins","skse/plugins/",1,""],"prismaui":[2,"libs","prismaui/libs/",0,""],"scripts":[4,"","scripts/",0,".pex"]}')

def _ce_scan_root(root):
    res = _jl('[[],[],[],[],[],[],[]]')
    for e in _scandir(root):
        lo = ncf(e)
        if isf_ns(e):
            if lo.endswith(PLUGIN_EXTS):
                ap(res[0], lo, p_ent(e))
            elif lo.endswith('.bsa'):
                ap(res[6], lo, p_ent(e))
        elif isd_ns(e):
            p = p_ent(e)
            if (spec := _CE_DIRS.get(lo)):
                idx, sub, pfx, rec, ext = spec
                res[idx] += [(pfx + r, p_ent(se)) for r, se in scan_tree(p / sub, recurse=rec) if r.endswith(ext)]
            elif lo == 'interface' and isf((cm := p / 'Controls/PC/controlmap.txt')):
                ap(res[3], 'interface/controls/pc/controlmap.txt', cm)
            elif lo == 'meshes':
                for ae in _scandir(p / 'actors'):
                    if isd_ns(ae):
                        ap_ = 'meshes/actors/%s/animations/openanimationreplacer/' % ncf(ae)
                        res[5] += [(ap_ + r, p_ent(se)) for r, se in scan_tree(Path(ae.path,
                            'animations/OpenAnimationReplacer')) if r.endswith('.json')]
    return res

_CE_DLL_RULES = _jl(
    '[["SmoothCam.dll","SmoothCam_FollowBones_Default.txt",0,"CE-L1","without"],'
    '["EVLaS.dll","CommunityShaders.dll",1,"CE-L2","active with"],'
    '["Accuracy.dll","CoreImpactFramework.dll",0,"CE-L7","without"]]'
)

def audit_live_counterexamples(mods_dir, enabled_mods, *, overwrite_dir=None):
    pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won = _jl('[{},{},{},{},{},{}]')
    rows = pmap(_ce_scan_root, _mod_roots(mods_dir, enabled_mods, overwrite_dir))
    for row in rows:
        for dst, src in zip((pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won), row):
            dst.update(src)
    skse = {k.rsplit('/', 1)[1]: p for k, p in skse_all.items() if k.count('/') == 2}
    out = []

    def has(n):
        return cfin(n, skse)

    def add(ce, msg):
        return ap_d(out, 'id problem', ce, msg)
    for a, b, conflict, ce, word in _CE_DLL_RULES:
        if has(a) and (has(b) if conflict else not has(b)):
            add(ce, '{} {} {}'.format(a, word, b))
    packs = any((wraps(k, 'skse/plugins/npcsnamesdistributor/', '.json') and k.count('/') == 3 or k.endswith('_nnd.ini') for k in skse_all))
    for cond, ce, msg in (
        (has('PrismaUI.dll') and not (prisma_won or any((k.startswith('skse/plugins/prismaui/libs/') and k.count('/') == 4 for k in skse_all))),
         'CE-L1', 'PrismaUI.dll without PrismaUI/libs'),
        (has('NPCsNamesDistributor.dll') and not packs and not _rsearch('^\\s*bObscurity\\s*=\\s*false\\b',
            _ce_text(skse['npcsnamesdistributor.ini']) if has('NPCsNamesDistributor.ini') else '', _RI | _RM),
         'CE-L6', 'NPCsNamesDistributor.dll obscures names with no name packs'),
        (has('Paraglider.dll') and 'paragliding.esp' not in pl_won, 'CE-L7', 'Paraglider.dll without Paragliding.esp'),
        (has('NavmeshInfoCrashFix.ini') and try_or(lambda: (
            (cp := _CfgParser(strict=False, interpolation=None, inline_comment_prefixes=_QT137)),
            cp.read_string(_ce_text(skse['navmeshinfocrashfix.ini']).lstrip('\ufeff')),
            (secs := {cf(sn): sn for sn in cp.sections()}),
            any((cp.get(secs[cf(s)], k, fallback='').strip().lower() in _QT16 for s, k in _QT302 if cf(s) in secs)),
        )[3], False, _CfgErr), 'CE-L7', 'NavmeshInfoCrashFix.ini enables the visual debugger or HUD banner'),
        (has('MCM-Unlocked.dll') and not (has('MCM-Unlocked.ini') and _mcmu_overwrite_off(_ce_text(skse['mcm-unlocked.ini']))),
         'CE-L8', 'MCM-Unlocked.dll active without MCM-Unlocked.ini [General] bOverwriteInvalidScripts = 0'),
    ):
        if cond:
            add(ce, msg)
    for rel, p in skse_all.items():
        if wraps(rel, 'skse/plugins/skypatcher/', '.ini') and (n := sum((sp_english(m) for ln in _ce_text(p).split('\n')
            if nsw(ln.lstrip(), _QT1072) for m in SP_FULLNAME.findall(ln)))):
            add('CE-L3', '{}: {} English fullName= token(s)'.format(rel, n))
    oar_cfg = [(k, p, pre + '/openanimationreplacer/' + tail.split('/', 1)[0], tail.count('/')) for k, p in oar_won.items()
        if k.endswith('/config.json') and '/openanimationreplacer/' in k for pre, tail in (k.split('/openanimationreplacer/', 1),)]
    parents = {r: read_json_dict(p) for _, p, r, d in oar_cfg if d == 1}
    for rel, p, root, d in oar_cfg:
        if d >= 2:
            known = {gnm(c) for c in gseq(gd(parents, root), 'conditionPresets') if is_dict(c)}
            if (miss := sorted({str(n) for n in _oar_presets(read_json_dict(p)) if n not in known})):
                add('CE-L4', '{}: PRESET {} missing from parent config.json'.format(rel, miss))
    if ctrl_won:
        if 'creations' not in cf((text := _ce_text(next(iter(ctrl_won.values()))))) or nany((_QR139.search((_QR9053.split(ln.strip()) + [''])[1])
            for ln in text.splitlines() if ln.strip().startswith('Cancel'))):
            add('CE-L5', 'winning controlmap.txt lacks the Creations context or Esc on Cancel')
    for dll in _QT14:
        if has(dll):
            add('CE-L5', dll + ' hijacks right mouse button')
    bsas = {}
    bsa_lock = threading.Lock()
    bsa_ordered = [(bn[:-4], bp) for _, bn, bp in sorted({bn: (-i, bn, bp) for i, row in enumerate(rows) for bn, bp in row[6]}.values())]
    allow = {(gcf(r, 'plugin'), gcf(r, 'script')) for r in gt(read_json_or(CONFIG_DIR / 'log-gate-allowlists.json', {}), 'startup_modal_allowlist')}
    _modal_err = (*READ_ERRORS, ArchiveUnverified, *_PARSE_Z, IndexError)

    def _one_modal(plug):
        try:
            def _scan():
                intro = False
                vm = b''
                for _, kind, _, subs in _read_top(plug, {b'MESG', b'QUST'}, {b'EDID', b'DNAM', b'VMAD'}):
                    if gor((sub := dict(subs)), b'DNAM', b'\x00')[0] & 1:
                        if kind == b'MESG':
                            intro = intro or rx_b(CE_INTRO, dec_a(sub.get(b'EDID', b'')))
                        else:
                            vm += sub.get(b'VMAD', b'')
                return (intro, vm)
            intro, vm = _memo(_MODAL_MEMO, plug, _scan)
            st = stemcf(plug)
            for name in sorted(smap(dec_u, re.findall(b'[A-Za-z_]\\w{2,}', vm)) if intro else ()):
                if (ncf(plug), (nc := cf(name))) not in allow:
                    if (p := pex.get((sr := 'scripts/%s.pex' % nc))):
                        data = _try(None, rbytes, p, err=_modal_err)
                    else:
                        data = None
                        for bstem, b in bsa_ordered:
                            if _bsa_hit(bstem, st) or b.parent == plug.parent:
                                with bsa_lock:
                                    if (inv := bsas.get(b)) is None:
                                        bsas[b] = (inv := _try({}, lambda: by_cfn(bsa_inventory(b)), err=_modal_err))
                                if (r := inv.get(sr)):
                                    try:
                                        with b.open('rb') as h:
                                            data = bsa_member_data(h, r, fsz(b))
                                        break
                                    except _modal_err:
                                        continue
                    if data is not None:
                        try:
                            fns = defaultdict(list)
                            for fn, calls, *_ in __import__('modops_translate')._pex_parse(data)[0]:
                                fns[cf(fn)] += [a for op, a in calls if op == 23 and lgt(a, 1)]
                            front = set(CE_ROOTS) & fns.keys()
                            seen = set()
                            for _ in range(3):
                                if any((cfeq(a[0], 'show') and (m := _QR2001.fullmatch(a[1])) and CE_INTRO.search(m[1]) for f in front for a in fns[f])):
                                    return '{}: {} shows a modal intro MESG at startup'.format(plug.name, name)
                                seen |= front
                                front = {cfk(a, 0) for f in front for a in fns[f] if cfeq(a[1], 'self')} - seen
                        except _modal_err:
                            continue
        except _modal_err:
            pass
    for h in lflt(None, pmap(_one_modal, [p for p in pl_won.values() if nsw(ncf(p), 'modops - ')])):
        add('CE-L9', h)
    need = {}
    for rel, p in oar_won.items():
        if rel.endswith(_QT13):
            for n in suniq(_QR142.findall(_ce_text(p))):
                if (nk := cf(n)) + '.dll' not in skse:
                    push(need, nk, (rel, n))
    for k, dll in skse.items():
        if need and k.endswith('.dll') and (raw := _try(b'', rbytes, dll).lower()):
            need = {nk: v for nk, v in need.items() if enc_u(nk) + b'\x00' not in raw}
    for _, rows_n in sitems(need):
        for rel, n in sorted(rows_n):
            add('CE-L10', '{}: requiredPlugin {!r} is in no winning SKSE DLL'.format(rel, n))
    return out

def live_counterexamples(ctx):
    return audit_live_counterexamples(mp(ctx), ordered_mods(ctx.profile_dir), overwrite_dir=_ow(ctx))

def _profile_modlists(ctx, *, exclude=None):
    return {scf(ln[1:]) for p in _ls(m2(ctx, 'profiles'), '*/modlist.txt')
        if exclude is None or p.parent.resolve() != exclude.resolve()
        for ln in _try((), read_modlist_lines, p.parent) if exclude is None or ln.startswith('+')}

def default_runner(ctx):
    settings = as_dict(ctx.local_settings)
    return (Path(configured) if cfnin(configured, _QT1073) else None) if (configured := env('MODOPS_RUNNER_DIR')
        or settings.get('runner_dir')) else Path(queue) if is_text((queue := g2(settings, 'service', 'queue') if gt_d(settings,
        'service') else None)) and queue.strip() else (Path(local,
        'DragonBreak/runner') if (local := env('LOCALAPPDATA')) else None) if _pnc(_pabs(ctx.mo2)) == _pnc(_pabs(_modops().default_mo2_root())) else None

def _stale_menu_setting(ctx, path):
    import modops_mcm as mcm
    presets = mcm._load_presets(None)
    enabled = mcm.enabled_mods(pf(ctx))
    mods = mp(ctx)
    menu = stemcf(path)
    if nany((isd(Path(mods, n, 'MCM/Config', path.stem)) for n in enabled)):
        return 'SETTINGS_OF_NO_INSTALLED_MOD'
    if mcm.player_choice(ctx, path) or menu in cfs((policy := presets['__policy__'])['required']) or menu not in cfs([*presets, *policy['defaults_ok']]):
        return

    def pairs(d):
        return {(cf(s), cf(k)): _try((sv := str(v)), float, sv, err=ValueError) for s, keys in d.items() for k, v in keys.items()}

    def low(file):
        return pairs(mcm._written_pairs(rbytes(file))) if file else {}
    try:
        managed = {**low(mcm._defaults(mods, enabled, path.stem)[1]),
            **low(nx((f for n in enabled if isf((f := Path(mods, n, 'MCM/Settings', path.name)))))),
            **{k: v for pid, secs in presets.items() if pid != '__policy__' and cfeq(pid, menu) for k, v in pairs(secs).items()}}
        mine = low(path)
    except mcm.MCMPresetError:
        return 'CORRUPT_SETTINGS'
    return 'SETTINGS_BEAT_MANAGED_VALUE' if any((managed.get(k, v) != v for k, v in mine.items())) else None

RUNTIME_OUTPUT_MOD = 'Runtime Output - Community Shaders and SKSE'
_OW_RUNTIME_PFX = ('shadercache/', 'celloffsets/', 'skse/plugins/fasterfilecopy_cache/')
_OW_BACKUP_PFX = ('sseedit backups/',)

def _ensure_meta(folder):
    if nexi(folder / 'meta.ini'):
        wtext(folder / 'meta.ini', '[General]\ncategory=0\n')

def _finish_rt(ctx, rt_dir):
    _ensure_meta(rt_dir)
    if ga(ctx, 'profile_dir') and isf((ml := pf(ctx, 'modlist.txt'))):
        k = cf(RUNTIME_OUTPUT_MOD)
        out = ['+' + l[1:] if l[:1] in '+-' and scf(l[1:]) == k else l for l in rtext_s(ml).splitlines()]
        if nany((l[:1] == '+' and scf(l[1:]) == k for l in out)):
            out.insert(next((i for i, l in enumerate(out) if nsw(l.lstrip(), '#')), len(out)), '+' + RUNTIME_OUTPUT_MOD)
        arb_p(ml, enc_u(jn(out) + '\n'))

def _move_ow_rt(src, rel, low, rt_dir, bak_dir, out, dry=False):
    dst = (rt_dir if (is_rt := low.startswith(_OW_RUNTIME_PFX)) else bak_dir) / (rel if is_rt else rel[16:])
    if not dry:
        mkdirp(dst)
        shutil.move(str(src), str(dst))
    vapp(out, 'routed' if is_rt else 'backed_up', rel)
    return is_rt

def route_overwrite_runtime(ctx, *, dry_run=False, include_ffc=True):
    out = mk('routed backed_up mod', [], [], RUNTIME_OUTPUT_MOD)
    if not _rdir((ow := _ow(ctx))):
        return out
    pfxs = (*(_OW_RUNTIME_PFX if include_ffc else _OW_RUNTIME_PFX[:2]), *_OW_BACKUP_PFX)
    rt_dir = mp(ctx, RUNTIME_OUTPUT_MOD)
    bak_dir = m2(ctx, 'modops/backups/sseedit-backups')
    ow_a = Path(_pabs(ow))
    rt = False
    for dp, dns, fns in os.walk(ow, followlinks=False):
        dns[:] = sorted((d for d in dns if not is_link(Path(dp, d))))
        for fn in sorted(fns):
            p = Path(dp, fn)
            if _rfile(p) and Path(_pabs(p)).is_relative_to(ow_a) and (low := cf((rel := relp(p, ow)))).startswith(pfxs):
                rt |= _move_ow_rt(p, rel, low, rt_dir, bak_dir, out, dry_run)
    if rt and not dry_run:
        _finish_rt(ctx, rt_dir)
    if not dry_run and (out['routed'] or out['backed_up']):
        _prune_empty_dirs(ow)
    return out

def scan(ctx, entries):
    if not _rdir((overwrite := _ow(ctx))):
        return []
    gens = [d for e in entries if geq(e, 'kind', 'generated') and isd((d := ent_dir(ctx, e)))]
    pandora = {g for g in gens if 'pandora' in ncf(g)}
    rows = []
    for path in sorted(grglob(overwrite)):
        if _rfile(path):
            reason, regen = (
                ('ROUTE_RUNTIME', False) if (low := cf((rel := relp(path, overwrite)))).startswith(_OW_RUNTIME_PFX)
                else ('BACKUP_MOVE', False) if low.startswith(_OW_BACKUP_PFX)
                else _QT144 if low.startswith('data/')
                else _QT145 if wraps(low, 'meshes/actors/', '.hkx') and '/behaviors/' in low
                else _QT147 if _QR146.fullmatch(low)
                else (_stale_menu_setting(ctx, path), False) if _QR148.fullmatch(low)
                else (f'SHADOWS_GENERATOR_OUTPUT:{hit.name}', hit in pandora) if (hit := nx((g for g in gens if isf(g / rel))))
                else _QT1074
            )
            if reason:
                ap_d(rows, 'path reason regenerate', rel, reason, regen)
    return rows

def pending(ctx, entries):
    return bool(scan(ctx, entries))

def _load_receipt(path):
    return receipt if geq((receipt := read_json_dict(path)), 'schema', OW_SCHEMA) and gt_l(receipt, 'files') else {'schema': OW_SCHEMA, 'files': []}

def _write_receipt(path, receipt):
    write_json(path, receipt)

def _now_ts(n):
    return time.time() if n is None else n

def _prune_empty_dirs(root):
    for d in sk((p for p in grglob(root) if isd(p)), lambda p: len(p.parts), rev=True):
        _try(None, d.rmdir)

def cleanup(ctx, *, dry_run=False, now=None, retention_days=OW_RETENTION_DAYS):
    out = _jl('{"files":0,"bytes":0,"mod_removed":false}')
    if not _rdir((folder := mp(ctx, OW_QUARANTINE_MOD))):
        return out
    stamp = _now_ts(now)
    receipt_path = folder / OW_RECEIPT
    kept = []
    for item in (receipt := _load_receipt(receipt_path))['files']:
        if (at := item.get('at')) is None:
            item = {**item, 'at': (at := stamp)}
        if _rfile((stored := folder.joinpath(*sp_s(gs_o(item, 'stored_as'))))):
            if stamp - at < retention_days * 86400:
                kept.append(item)
            else:
                try:
                    size = fsz(stored)
                    if not dry_run:
                        stored.unlink()
                    out['files'] += 1
                    out['bytes'] += size
                except OSError:
                    kept.append(item)
    if dry_run:
        return out
    receipt['files'] = kept
    if kept or any((e.name not in ('meta.ini', OW_RECEIPT, OW_RECEIPT + '.new') for _, e in scan_tree(folder, lower=False))):
        _write_receipt(receipt_path, receipt)
        if kept:
            _prune_empty_dirs(folder)
    else:
        try:
            shutil.rmtree(folder)
            out['mod_removed'] = True
        except OSError:
            pass
    return out

def owned_fonts(folder):
    try:
        if not _rdir(folder) or gne((rec := read_json(folder / FONT_RECEIPT)), 'schema', FONT_SCHEMA) or gne(rec, 'mod', FONT_MOD) or set((exp := gd(rec,
            'outputs'))) != set(_WANTED.values()):
            return False
        return not amap(is_link, (paths := list(grglob(folder)))) and exp == {relp(p, folder): hash_file(p) for p in paths if isf(p)
            and p.name not in (FONT_RECEIPT, 'meta.ini')}
    except _E_OVTA:
        return False

def ensure_fonts(ctx, snapshot, write_json):

    def unavailable(why):
        return ValueError('required CHT fonts unavailable: ' + why)
    if exi((output := mp(ctx, FONT_MOD))) or is_link(output):
        chk(owned_fonts(output), 'refusing to replace unowned/modified CHT fonts')
        return False
    gdata = gm(ctx, 'Data') if ctx.game else None
    if any((isf(r / 'Interface/fontconfig.txt') or (r != gdata and any((cfeq(x['name'],
        'interface/fontconfig.txt') for b in r.glob('*.bsa') for x in bsa_inventory(b)))) for r in ([gdata] if gdata else []) + [mp(ctx,
        n) for n in ordered_mods(ctx.profile_dir) if cfne(n, cf(FONT_MOD))] + [_ow(ctx)])):
        return False
    chk(ctx.game, 'official game path unavailable', unavailable)
    try:
        before = hash_file((archive := gdata / 'Skyrim - Interface.bsa'))
    except FileNotFoundError:
        raise unavailable(f'official Interface BSA absent: {archive}') from None
    with archive.open('rb') as h:
        payloads = {dest: bsa_member_data(h, r, fsz(archive)) for r in bsa_inventory(archive) if (dest := _WANTED.get(cfn(r)))}
    ban((missing := sorted(set(_WANTED.values()) - set(payloads))), 'official font entries absent: ' + jc(missing), unavailable)
    ban(hash_file(archive) != before or b'fonts_cn.swf' not in (cfg := payloads['Interface/fontconfig.txt']) or b'DFMing-B5 Otf W9' not in cfg
        or payloads['Interface/fonts_cn.swf'][:3] not in _QT4081, 'official CHT font assets changed or invalid')
    snapshot(ctx, mods=[FONT_MOD])
    with inherited_temp_dir(mp(ctx), '.modops-fonts-') as stage:
        pkg = stage / 'package'
        for rel, data in payloads.items():
            mkdirp(pkg / rel)
            (pkg / rel).write_bytes(data)
        write_json(pkg / FONT_RECEIPT, mk('schema mod source source_sha256 outputs', FONT_SCHEMA, FONT_MOD, str(archive), before,
            {k: hash_file(pkg / k) for k in payloads}))
        pkg.rename(output)
    print('[localize] installed official Traditional Chinese Scaleform fonts')
    return True
MEDIA = set(_VT['media'])
_ZERO_CHUNK = bytes(STREAM_CHUNK)

def build_reference_index(ctx, candidates, *, progress_every=5000):
    hits = dict.fromkeys((keys := {cf(name): gs_o(r, 'mod') for r in candidates if cf_end((name := gs_o(r, 'plugin')), '.esp')}))
    l1_hits = dict.fromkeys(keys)
    symlinks, path_hits, archive_blocks, unreadable_blocks = _jl('[[],[],[],[]]')
    count_files = count_archives = 0
    folders = [mp(ctx, n) for n in uniq(lflt(None, keys.values()) + _try([], ordered_mods, ctx.profile_dir, err=_E_OV))] + [_ow(ctx)] + ([gd]
        if (gd := gm_data(ctx)) else [])
    seen = set()
    stems = {k[:-4]: k for k in keys}
    key_lens = sorted(smap(len, keys))
    max_a, max_w = (max((len(k.encode(e)) for k in keys), default=0) * 2 for e in ('utf-8', 'utf-16le'))
    overlap = max(max_a, max_w)

    def _open():
        return None in hits.values() or None in l1_hits.values()

    def compare_blob(raw, reason, sfx=''):
        if not keys or not _open():
            return
        lo = raw.lower()
        l1_r = ('DLL_PLUGIN_REFERENCE' if sfx == '.dll'
            else 'PEX_MOD_INDEX_REFERENCE' if sfx == '.pex' and b'getmodbyname' in lo and any_in(_QT4080, lo) else None)
        for pat, step, lim, enc, err in (
            (b'.esp', 1, max_a, 'utf-8', 'surrogateescape'),
            (b'.\x00e\x00s\x00p\x00', 2, max_w, 'utf-16-le', 'surrogatepass'),
        ):
            idx = lo.find(pat)
            while idx >= 0:
                st_i = max(0, (end_i := idx + len(pat)) - lim)
                st_i += (step - 1) & (end_i - st_i)
                wlen = len((win := cf(raw[st_i:end_i].decode(enc, err))))
                for ln in key_lens:
                    if ln > wlen:
                        break
                    if (k := win[wlen - ln:]) in keys:
                        hits[k] = hits[k] or reason
                        if l1_r and vno(l1_hits, k):
                            l1_hits[k] = l1_r
                idx = lo.find(pat, idx + step)

    def blk(lst, item, code):
        lst.append(item)
        for d in (hits, l1_hits):
            for k in keys:
                d[k] = d[k] or code

    def block_arc(p, reason, code='ARCHIVE_UNVERIFIED', detail_code=None):
        blk(archive_blocks, {'path': str(p), 'reason': reason, **({'code': detail_code} if detail_code else {})}, code)

    def block_unreadable(path, reason, exc=None):
        blk(unreadable_blocks, {'path': str(path), 'reason': reason if exc is None else '{}: {}'.format(reason, _err(exc))}, 'CONFIG_UNREADABLE')
    for folder in folders:
        if folder.is_symlink():
            blk(symlinks, str(folder), 'EXTERNAL_LINK_UNVERIFIED')
        elif isd(folder):
            try:
                for file in grglob(folder):
                    if file.is_symlink():
                        blk(symlinks, str(file), 'EXTERNAL_LINK_UNVERIFIED')
                    elif isf(file) and (uid := cf(file)) not in seen:
                        seen.add(uid)
                        count_files += 1
                        if progress_every and count_files % progress_every == 0:
                            _pfm('[capacity-index] scanned {} files, {} archives; candidates={}', count_files, count_archives, len(keys))
                        sfx = extcf(file)
                        if any_in(('.modops-compact', '.modops-relief'), file.parts) or file.name.startswith('.modops-'):
                            continue
                        if sfx == '.seq' and (sk_ := stems.get(stemcf(file))) and vno(hits, sk_):
                            hits[sk_] = 'SEQ_FILE'
                        if '.esp' in (rel := cf(relp(file, folder))):
                            padded = '/%s/' % rel
                            sub_r = 'FACEGEN' if 'facegendata' in rel else 'VOICE_FILES' if rel.startswith('sound/voice/') else None
                            for k in keys:
                                if vno(hits, k):
                                    if sub_r and '/%s/' % k in padded:
                                        hits[k] = sub_r
                                    elif sfx not in MEDIA and k in rel:
                                        hits[k] = 'PATH_FILENAME_REFERENCE'
                                        ap_d(path_hits, 'plugin path', k, str(file))
                        if sfx == '.bsa':
                            count_archives += 1
                            try:
                                compare_blob((inv := bsa_inventory(file)).remainder, 'ARCHIVE_FILENAME_REFERENCE')
                                with file.open('rb') as handle:
                                    total = fsz(file)
                                    for row in inv:
                                        if (rn := slcf(row['name'])).endswith('.seq') and (sk_ := stems.get(pstem(rn))) and vno(hits, sk_):
                                            hits[sk_] = 'SEQ_FILE'
                                        if '.esp' in rn:
                                            compare_blob(rn.encode('utf-8', 'replace'), 'ARCHIVE_FILENAME_REFERENCE')
                                        if rn.endswith(_QT12):
                                            try:
                                                compare_blob(bsa_member_data(handle, row, total), 'ARCHIVE_SCRIPT_DLL_REFERENCE',
                                                    rn[-4:] if rn.endswith(('.dll', '.pex')) else '')
                                            except _E_OV as exc:
                                                block_arc(file, 'unverified script/DLL: ' + _err(exc), 'ARCHIVE_SCRIPT_DLL_REFERENCE',
                                                    'UNREADABLE_COMPRESSED_BSA' if bool(g0(row, 'flags') & 4) ^ bool(g0(row, 'length') & 1073741824) else None)
                            except _E_OV as exc:
                                block_arc(file, _err(exc), 'ARCHIVE_UNVERIFIED', 'UNREADABLE_COMPRESSED_BSA')
                        elif sfx == '.ba2':
                            block_arc(file, 'BA2 archive unsupported for Skyrim SE')
                        elif sfx not in MEDIA:
                            try:
                                kind = _QT1075.get(sfx, 'CONFIG_FORMID_REFERENCE')
                                if (before := file.stat()).st_size > HARD_CONTENT_CAP:
                                    block_unreadable(file, 'FILE_EXCEEDS_4_GIB_HARD_CAP')
                                elif before.st_size <= MAX_CONTENT:
                                    compare_blob(rbytes(file), kind, sfx)
                                else:
                                    prev = b''
                                    with file.open('rb') as stream:
                                        while _open() and (frag := stream.read(STREAM_CHUNK)):
                                            if not prev and (frag == _ZERO_CHUNK or not frag.strip(b'\x00')):
                                                continue
                                            compare_blob((chunk := prev + frag), kind, sfx)
                                            prev = chunk[-overlap:] if overlap else b''
                                    if (after := file.stat()).st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns:
                                        block_unreadable(file, 'FILE_CHANGED_DURING_SCAN')
                            except _E_OV as exc:
                                block_unreadable(file, 'FILE_READ_FAILED', exc)
            except _E_OV as exc:
                block_unreadable(folder, 'FOLDER_WALK_FAILED', exc)
    return mk('hits l1_hits saves symlink_blocks path_name_blocks archive_blocks unreadable_blocks scanned_files scanned_archives candidate_count', hits,
        l1_hits, collect_save_plugins(ctx, all_profiles=True), symlinks, path_hits, archive_blocks, unreadable_blocks, count_files, count_archives, len(keys))
PEX_MAGIC = b'\xfaW\xc0\xde'

def pex_string_table(data):
    ban(data[:4] != PEX_MAGIC, 'not a Skyrim .pex')
    pos = 16
    for _ in range(3):
        pos += 2 + _up('>H', data, pos)[0]
    start = pos
    pos += 2
    strings = [data[(pos := pos + 2 + (n := _up('>H', data, pos)[0])) - n:pos] for _ in range(_up('>H', data, start)[0])]
    ban(llt(data, pos), 'truncated .pex string table')
    return (start, strings, pos)

def pex_strings(data):
    return [s.decode('cp1252', 'replace') for s in pex_string_table(data)[1]]

def _files(root):
    return {} if nisd(root) else {r: p_ent(e) for r, e in scan_tree(root) if nrx(_SKIP, e.name)}

def _profile_lines(profile_dir, name):
    return _try('', profile_text, Path(profile_dir, name)).splitlines() if profile_dir is not None else []

def _ini_archives(profile_dir):
    return {scf(v) for ini in _QT11 for line in _profile_lines(profile_dir, ini)
        if (kv := line.partition('='))[0].strip().lower() in _QT10 for v in kv[2].split(',') if v.strip()}

def _active_plugin_stems(profile_dir):
    return {stcf(s[1:]) for raw in _profile_lines(profile_dir, 'plugins.txt') if (s := raw.strip()).startswith('*')}

def _loaded(bsa_name, stems, listed):
    return (name := cf(bsa_name)) in listed or any((_bsa_hit(name, s) for s in stems))

def fingerprint(found):
    digest = _h256()
    for key in sorted(found):
        digest.update(enc_u(_jd([key, sub2(found, key, 0)])) + b'\n')
    return digest.hexdigest()

def _same(a, b):
    return try_or(lambda: b is not None and fsz(a) == fsz(b) and hash_file(a) == hash_file(b), False, OSError)

def plugin_records(path):

    def _parse():
        records = set()
        masters = []
        errors = []
        compressed = 0
        try:
            with _plugin_buf(path) as (src, size, header):
                masters = header['masters']
                for pos, kind, flags, form_id, _end, _dial in iter_records(src, size, header['start']):
                    compressed += bool(flags & COMPRESSED)
                    if kind != b'TES4' and form_id:
                        try:
                            records.add(resolve_formid(form_id, masters, path.name))
                        except PluginError:
                            errors.append(f'unresolved FormID master index {form_id >> 24 & 255} at offset {pos}')
        except READ_ERRORS as exc:
            errors.append(f'parse error: {_err(exc)}')
        return mk('masters records compressed_records_skipped errors', masters, records, compressed, errors)
    return _memo(_REC_MEMO, (path := Path(path)), _parse)

def load_order_problems(profile, visible, implicit=BASE_PLUGINS):
    active = read_plugin_list((pdir := Path(profile)) / 'plugins.txt', active_only=True)
    imp_rank = _ranks((imp_list := tuple(implicit) or BASE_PLUGINS))
    cache = {}
    _a0 = (problems := []).append
    first_other = None
    hoisted = hoisted_plugins(active, visible, {})
    skip = cfs(map(str, imp_list))
    last_imp = -1
    for name in active:
        if (key := cf(name)) in imp_rank:
            if vlt(imp_rank, key, last_imp):
                _a0(f'{name} is out of canonical official/implicit order in plugins.txt')
            else:
                last_imp = imp_rank[key]
        if (item := visible.get(key)) is not None and key not in hoisted:
            if is_master_plugin(name, item['path'], cache):
                if first_other is not None:
                    _a0('{} is master-flagged but listed after non-master {} in plugins.txt'.format(name, first_other))
            elif first_other is None:
                first_other = name
    if isf((lo_path := pdir / 'loadorder.txt')):
        if keep((all_pl := cfl(read_plugin_list(pdir / 'plugins.txt'))),
            (shared := set(all_pl) & set((all_lo := cfl(read_plugin_list(lo_path)))))) != keep(all_lo, shared):
            _a0('plugins.txt and loadorder.txt disagree on shared plugin order')
    pos = _ranks((effective := effective_load_order(active, visible, cache, imp_list)))
    for name in effective:
        if (item := visible.get(cf(name))) is not None:
            for master in _plugin_masters(item):
                if (ref := cf(master)) not in skip and (msg := '{} requires missing master {}' if ref not in visible
                    else '{} requires inactive master {}' if ref not in pos
                    else '{} loads before its master {} in the effective load order' if vge(pos, ref, pos[cf(name)]) else None):
                    _a0(msg.format(name, master))
    return problems

def scan_plugins(mo2, game, profile, enabled_mods):
    order = _ranks((active := effective_load_order(read_plugin_list(profile / 'plugins.txt', active_only=True),
        (visible := plugin_paths(mo2, game, enabled_mods)))))
    issues = [{'plugin': n, 'issue': 'ACTIVE_PLUGIN_MISSING'} for n in active if cfnin(n, visible)]
    owners = defaultdict(list)
    counts = {}
    for (name, key, _p), rec in zip((present := [(n, cf(n), sub2(visible, cf(n), 'path')) for n in active if cfin(n, visible)]),
        pmap(plugin_records, map(ig(2), present), 8)):
        counts[name] = {'records': vl(rec, 'records'), 'compressed_records_skipped': rec['compressed_records_skipped']}
        issues.extend(({'plugin': name, 'issue': 'PARSE_WARNING', 'detail': e} for e in rec['errors'][:10]))
        issues.extend(({'plugin': name, 'issue': iss, 'master': m} for m in rec['masters']
            if (iss := 'MISSING_MASTER' if (mk_ := cf(m)) not in visible else 'DISABLED_MASTER' if mk_ not in order
                else 'MASTER_ORDER' if vge(order, mk_, order[key]) else None)))
        for r in rec['records']:
            vapp(owners, r, name)
    return {'issues': issues, 'record_conflicts': [mk('origin formid winner losers', o, '%06X' % oid, ps[-1], ps[:-1]) for (o, oid),
        ps in sitems(owners) if lge(ps, 2) and (ps.sort(key=lambda x: order.get(cf(x), -1)) or True)], 'record_counts': counts}

def all_dependents(ctx, entries=()):
    deps = {}
    stack = [m2(ctx, name) for name in _QT9]
    while stack:
        for e in _scandir(long_path((base := stack.pop()))):
            ep = base / (en := e.name)
            if cfin(_pext(en)[1], PLUGIN_EXTS) and isf(e):
                try:
                    masters = _tes4(ep)['masters']
                except READ_ERRORS:
                    raise CompactSkip('DEPENDENCY_SCAN_UNVERIFIED', str(ep))
                for m in masters:
                    add_s(deps, cf(m), en)
            elif cfnin(en, _ASSET_DIRS) and isd_ns(e):
                stack.append(ep)
    for child in (rows := lflt(is_dict, entries)):
        targets = {cf(x) for f in _QT8 for x in gseq(child, f)}
        for p in (p for parent in rows if child is not parent and gcf(parent, 'name') in targets for p in gt(parent, 'plugins')):
            add_s(deps, cf(p), str(child.get('name', 'pending entry')))
    return deps

def archive_receipt(directory, name):
    (dest := (directory / 'restored-{}-{}'.format(_dt_cls.now(_tz_cls.utc).strftime('%Y%m%dT%H%M%S%fZ'), os.urandom(3).hex()))).mkdir(parents=True,
        exist_ok=False)
    moved = []
    for sfx in _QT7:
        if exi((src := (directory / (name + sfx)))):
            os.replace(src, (dst := (dest / src.name)))
            moved.append(str(dst))
    return {'archive': str(dest), 'files': moved}

def restore_compacted(path):
    saved = (rdir := ((path := Path(path)).parent / '.modops-compact')) / (path.name + '.orig')
    receipt = rdir / (path.name + '.json')
    _cs(nisf(saved) or nisf(receipt), 'RESTORE_NO_RECEIPT')
    _cs(sha256_bytes((source := rbytes(saved))) != (meta := read_json(receipt, encoding='utf-8')).get('source_sha256'), 'RESTORE_ORIGINAL_HASH_MISMATCH')
    _cs(sha256_bytes(rbytes(path)) != meta.get('target_sha256'), 'RESTORE_MODIFIED_PLUGIN')
    atomic_replace_bytes(path, source)
    return mkd('status plugin source_sha256 archived', 'RESTORED', path.name, meta['source_sha256'], archive_receipt(rdir, path.name)['archive'])

def prefer_pluginless_variant(entry):
    if nlist((options := entry.get('variants'))):
        return (entry, False)
    return (entry, False) if not (ranked := [(2 if pl else 1, opt) for opt in options if is_dict(opt) and gfid(opt)
        and ((pl := rx_b(_QR150, cf(j1((gs_o(opt, k) for k in _QT6))))) or gis(opt, 'light'))]) else (mku(entry,
        'fileid file_name light plugins pluginless_variant_chosen', (best := max(ranked, key=ig(0))[1])['fileid'],
        (_c0 := best.get)('name', gs(entry, 'file_name')), _c0('light') if is_bool(_c0('light')) else None,
        _c0('plugins', gl(entry, 'plugins')), True), True)

def dr_run(ctx, *, cache_path=None, report_path=None, write=True):
    raw_c = r if geq((r := read_json_dict((cache_path := Path(cache_path) if cache_path else pf(ctx, DR_CACHE)))), 'schema', DR_CACHE_SCHEMA) else {}
    cache = {'schema': DR_CACHE_SCHEMA, **{k: dict(gmap(raw_c, k)) for k in _QT5}}
    order, missing = load_order(ctx)
    official = sorted(map(cf, _implicit(ctx)))
    hashed = []
    unreadable = []
    for name, path, provider in order:
        try:
            os.stat(path)
            ban((d := stat_sha256(os.path.realpath(path), cache['stat'])) is None, f'unreadable plugin: {path}', OSError)
            ap(hashed, name, path, provider, d)
        except OSError as exc:
            ap_d(unreadable, 'plugin error', name, _err(exc))
    order_hash = sha256_bytes(enc_u(_jd([DR_SCHEMA, [[cf(n), _v, d] for n, _p, _v, d in hashed], cfl(missing), [cfk(u, 'plugin') for u in unreadable],
        official])))
    scanned = reused = 0
    if is_dict((found := vget(cache, 'load_orders', order_hash))):
        result = found
        state = 'HIT'
    else:
        state = 'MISS'
        scans = []
        for name, path, provider, digest in hashed:
            if is_dict((scan := vget(cache, 'plugins', (pkey := '%s:%s' % (cf(name), digest))))):
                reused += 1
            else:
                try:
                    scan = dr_scan_plugin(path)
                except (OSError, ValueError, PluginError) as exc:
                    ap_d(unreadable, 'plugin error', name, _err(exc))
                    continue
                cache['plugins'][pkey] = scan
                scanned += 1
            ap(scans, name, provider, scan)
        result = {**evaluate(scans, official), 'unreadable': unreadable, 'plugins': len(scans)}
        cache['load_orders'] = {**dict(list(vit(cache, 'load_orders'))[-(LOAD_ORDERS_KEPT - 1):]), order_hash: result}
    upd_k(cache, 'plugins stat', pick_in(cache['plugins'], {'%s:%s' % (cf(n), d) for n, _p, _v, d in hashed}),
        pick_in(cache['stat'], {os.path.realpath(p) for _n, p, _v, _d in hashed}))
    vetted = {cf('%s|%s' % gv(r, 'plugin record')) for r in gseq(read_json_dict(QAC_ALLOWLIST), 'vetted_deleted_navmeshes')}
    navmesh = {**result['navmesh'], 'winning_deleted': [], 'vetted_winning_deleted': []}
    for r in sub2(result, 'navmesh', 'winning_deleted'):
        vapp(navmesh, 'vetted_winning_deleted' if cfin('%s|%s:%s' % gv(r, 'plugin origin object_id'), vetted) else 'winning_deleted', r)
    report = mku(
        result, 'schema status generated_at load_order_hash missing cache rule navmesh blocking', DR_SCHEMA,
        'FAIL' if (blocking := navmesh['winning_deleted'] + (udr := result['udr'])['winning_persistent'])
        else 'UNVERIFIED' if result['unreadable'] or missing
        else 'WARN' if udr['winning'] or navmesh['official_winning_deleted'] or navmesh['vetted_winning_deleted'] else 'PASS',
        _dt_cls.now(_tz_cls.utc).isoformat(timespec='seconds'), order_hash, missing,
        {'load_order': state, 'plugins_scanned': scanned, 'plugins_from_cache': reused},
        'FAIL: a deleted NAVM (unless vetted in quick-auto-clean.json) or a deleted persistent reference wins outside the official game plugins; '
        'other winning deleted records are WARN; header flag 0x20, no xEdit',
        navmesh, blocking,
    )
    if write:
        arb_p(cache_path, enc_u(jdump(cache, separators=_QT133) + '\n'))
        write_json(Path(report_path) if report_path else pf(ctx, DR_REPORT), report, sort_keys=False)
    return report
UDR_PATCH_MOD = 'ModOps_UDR_Undelete'
SEQ_MOD = 'ModOps_SEQ_Overrides'
_UDR_TYPES = frozenset(b'REFR ACHR PGRE PMIS PHZD'.split())
_UDR_KEEP = frozenset(b'EDID NAME DATA XSCL'.split())
_WC_FID = frozenset(b'NAME LTMP XEZN XLCN WNAM CNAM NAM2 NAM3 ZNAM XCWT XOWN XGLB XILL XCCM XCAS XCMO XCIM'.split())
_AUD_EXTS = ('.fuz', '.xwm', '.wav')

def _sweep(folder, pat, keep):
    kept = cfs(keep)
    for q in _ls(folder, pat):
        if cfnin(q.name, kept):
            unlink_ok(q)

def build_udr_undelete_patch(ctx, dr_report, order, visible, *, out_dir=None, max_masters=250):
    import modops_conflict_patch as cp
    from modops_decision_engine import compact_masters
    folder = Path(out_dir) if out_dir else mp(ctx, UDR_PATCH_MOD)

    def res(st, pl, nr):
        _sweep(folder, 'ModOps_UDR_Undelete_*.esp', pl)
        return mk('mod status plugins records', UDR_PATCH_MOD, st, pl, nr)
    if not (tgs := {(cf(o), i16(str(oi)) & 16777215): cf(gs(r, 'plugin')) for k in ('winning', 'winning_persistent') for r in gseq(gd(dr_report, 'udr'),
        k) if is_dict(r) and (o := r.get('origin')) and (oi := r.get('object_id'))}):
        return res('EMPTY', [], 0)
    sidx = cp._build_str_idx(uniq(roots)) if (roots := lflt(isd, (*([_ow(ctx), *([mp(ctx, m) for m in reversed(ordered_mods(ctx.profile_dir))]
        if ga(ctx, 'profile_dir') and isf(pf(ctx, 'modlist.txt')) else ())] if ga(ctx, 'mo2') else ()),
        *([gda] if (gda := gm_data(ctx)) else ())))) else None
    anc, cells, wrlds, parts, plgs = _jl('[{},{},{},[],[]]')
    for pk, pp, buf, sz, hd, ns in _each_plugin((pos := {cf(n): i for i, n in enumerate(order) if cfin(n, visible)}), visible):
        loc = hd['flags'] & 128
        st_ = None
        for at, tg, fl, f, re_, wc, cc in iter_records(buf, sz, hd['start'], with_grup=2):
            rk = _fref(ns, f)
            if (not fl & 4128 and ((is_wc := tg in {b'CELL', b'WRLD'}) or (tg in _UDR_TYPES and rk in tgs))
                and (raw := _record_body(buf, at, re_, fl)) is not None):
                try:
                    subs = list(iter_subrecords(raw))
                except _READ_Z:
                    continue
                if is_wc:
                    dst = wrlds if tg == b'WRLD' else cells
                    if not (fl & 16384 and rk in dst):
                        cleaned = []
                        for t, p in subs:
                            if tg == b'WRLD' and t == b'OFST':
                                continue
                            if loc and t == b'FULL' and leq(p, 4):
                                try:
                                    val = (st_ := st_ or cp.StringTables(pp, roots, index=sidx)).table('strings').get(sid) if (sid := u32(p)) else None
                                except cp.Skip:
                                    val = None
                                if val is None:
                                    continue
                                p = enc_u(_try(None, dec_u, val, err=UnicodeDecodeError) or val.decode('cp1252', 'replace')) + b'\x00'
                            ap(cleaned, t, p)
                        dst[rk] = (fl & ~COMPRESSED, cleaned, ns, u16(buf, at + 20) or 44)
                else:
                    anc[rk] = (tg, fl, subs, ns, None if wc is None else _fref(ns, wc), None if cc is None else _fref(ns, cc))

    def _fo(t, p):
        return (0,) if t in _WC_FID and lge(p, 4) else range(0, len(p) - 3, 4) if t == b'XCLR' else range(8, len(p) - 7, 8) if t == b'RNAM' else ()
    for rk, (tg, fl, subs, ns, wc, cc) in sitems(anc):
        if cc not in cells or (wc is not None and wc not in wrlds):
            continue
        hs = [(t, p[:8] + _pk('<f', -30000.0) + p[12:] if tg != b'ACHR' and t == b'DATA' and lge(p, 12) else p) for t, p in subs if t in _UDR_KEEP]
        if (deps := {rk[0], cc[0], tgs[rk], 'skyrim.esm', *([wc[0]] if wc else ()),
            *(_origin(n_, fv) for s_, n_ in ((hs, ns), cells[cc][1:3], *([wrlds[wc][1:3]] if wc else ()))
              for t, p in s_ for o in _fo(t, p) if (fv := u32(p, o)))}) <= pos.keys() and lle(deps, max_masters):
            if not parts or lgt(sub2(parts, -1, 1) | deps, max_masters):
                ap(parts, [], set())
            lp, ld = parts[-1]
            ap(lp, rk, tg, fl & ~262176 | 2048, hs, ns, wc, cc)
            ld.update(deps)
    if not parts:
        return res('EMPTY', [], 0)
    mkdirs(folder)
    gr = cp._grup

    def rc(tg, fl, fi, b, fv=44):
        return tg + _pk('<IIIIHH', len(b), fl, fi, 0, fv, 0) + b
    for idx, (part, pu) in enumerate(parts, 1):
        ms, fid = compact_masters(pu, pos)

        def _ps(subs, ns):
            out = bytearray()
            for t, p in subs:
                if (os_ := _fo(t, p)):
                    b = bytearray(p)
                    for o in os_:
                        if (fv := u32(p, o)):
                            _pki('<I', b, o, fid(_fref(ns, fv)))
                    p = b
                out += pack_subrecord(t, p)
            return out
        bw = {}
        bi = {}
        xesp = pack_subrecord(b'XESP', _pk('<II', fid(('skyrim.esm', 20)), 1))
        for rk, tg, nf, hs, ns, wc, cc in part:
            push(sdd(sdd(bw, wc) if wc else bi, cc), 8 if nf & 1024 else 9, rc(tg, nf, fid(rk), _ps(hs, ns) + xesp))

        def cb(ck, gts):
            cfl, csubs, cns, cfv = cells[ck]
            return rc(b'CELL', cfl, (cf_ := fid(ck)), _ps(csubs, cns), cfv) + gr(cf_, 6, b''.join((gr(cf_, gt_, b''.join(gts[gt_])) for gt_ in (8,
                9) if gt_ in gts)))
        wblks = []
        for wk, cm in sitems(bw):
            wfl, wsubs, wns, wfv = wrlds[wk]
            pers = []
            ext = []
            for ck, gts in cm.items():
                c_ = cb(ck, gts)
                if (xc := nx((p for t, p in sub2(cells, ck, 1) if t == b'XCLC' and lge(p, 8)))) is None:
                    pers.append(c_)
                else:
                    ap(ext, _up('<ii', xc), c_)
            wblks.append(rc(b'WRLD', wfl, (wf := fid(wk)), _ps(wsubs, wns), wfv) + gr(wf, 1, b''.join(pers) + (cp._nested_blocks(ext, cp.exterior_labels,
                4, 5) if ext else b'')))
        ch = (cp._cell_group([(fid(ck), cb(ck, gts)) for ck, gts in bi.items()]) if bi else b'') + (gr(b'WRLD', 0, b''.join(wblks)) if wblks else b'')
        p_ = n_ = 0
        while p_ + 24 <= len(ch):
            tg_, sz_ = _up('<4sI', ch, p_)
            n_ += 1
            p_ += 24 if tg_ == b'GRUP' else 24 + sz_
        arb_p(folder / (pn := 'ModOps_UDR_Undelete_%s.esp' % idx), cp._tes4_bytes([cp.encode_master(sub2(visible, m, 'name')) for m in ms], n_,
            description=b'ModOps UDR\x00') + ch)
        plgs.append(pn)
    return res('GENERATED', plgs, sum((len(p[0]) for p in parts)))

def build_seq_overrides(ctx, order, visible, *, out_dir=None, have_assets=None):
    folder = (Path(out_dir) if out_dir else mp(ctx, SEQ_MOD)) / 'Seq'
    win_q = {}
    pk_q = {}
    has_info = set()
    for pk, _pp, buf, sz, hd, ns in _each_plugin(order, visible):
        own_i = len(ns) - 1
        for p, tg, fl, f, end, _ in iter_records(buf, sz, hd['start'], top=(b'QUST', b'DIAL')):
            if f and not fl & 4096:
                if tg == b'INFO':
                    if not fl & 32 and f >> 24 >= own_i:
                        has_info.add(pk)
                elif tg == b'QUST':
                    rk = _fref(ns, f)
                    if fl & 32:
                        win_q[rk] = False
                    else:
                        try:
                            win_q[rk] = lge((dn := _sub1(buf, p, end, fl, b'DNAM') or b''), 2) and bool(u16(dn) & 1)
                            if pk not in BASE_GAME_PLUGINS:
                                push(pk_q, pk, (rk, f))
                        except _READ_Z:
                            pass
    wr = {}
    by_stem = {}
    for nm in order:
        if (pk := cf(nm)) not in visible or pk in BASE_GAME_PLUGINS or (sk_ := cf((st := pstem(nm)))) in by_stem:
            continue
        if (sf := sorted({f for rk, f in gt(pk_q, pk) if win_q.get(rk)})):
            wr[(sn := st + '.seq')] = sf
            by_stem[sk_] = (pk, sn)
            if not gaf(ctx, 'dry'):
                arb_p(folder / sn, _pk('<%sI' % len(sf), *sf))
    if not gaf(ctx, 'dry'):
        _sweep(folder, '*.seq', wr)
    hcf = smap(slcf, have_assets) if have_assets is not None else None
    return mk('mod seq_files voices_missing', SEQ_MOD, wr, [sn for pk, sn in by_stem.values() if hcf is not None and pk in has_info
        and nany((wraps(a, 'sound/voice/%s/' % pk, _AUD_EXTS) for a in hcf))])

_BOS_NIF_RX = _rc(r'(?i)(?:data[\\/])?(?:meshes[\\/])?[a-z0-9_./\\\- ]+\.nif')
_PBR_TEX_KEYS = frozenset(
    'diffuse normal glow emissive rmaos cnr parallax cubemap subsurface coat coat_normal fuzz texture textures texture_path pbr_texture base_texture'.split()
)
_PBR_SKIP_PFX = tuple('match exclude filter comment'.split())
_PBR_SKIP_KEYS = frozenset('name description author'.split())
_CREATURE_VOICE = tuple((
    'creature dragon animal monster draugr atronach spriggan troll wolf bear spider skeever chaurus falmer giant mammoth '
    'horse dog chicken cow goat deer elk fox horker mudcrab slaughterfish sabrecat icewraith wisp gargoyle dwemer automaton'
).split())

def _norm_asset_rel(raw, pfx, ext=''):
    s = _QR9055.sub('/', slcf(str(raw)).strip()).lstrip('/').removeprefix('data/')
    s = s if s.startswith(pfx) else pfx + s
    return s if not ext or s.endswith(ext) else s + ext

def _win_mod_files(mods_dir, mods, subs, end):
    return {slcf(relp(p, md)): (m, p) for m in mods for sub in subs
        if isd((d := (md := Path(mods_dir, m)) / sub)) for p in d.rglob('*') if isf(p) and cf_end(p.name, end)}

def _missing_bos_meshes(mods_dir, mods_low_to_high, have_nifs):
    have = smap(slcf, have_nifs)
    return [mk('code mod file mesh', 'BOS_MISSING_MESH', mod, rel, nif)
        for rel, (mod, fp) in sitems(_win_mod_files(mods_dir, mods_low_to_high, ('',), '_swap.ini'))
        for ln in map(str.strip, _try('', rtext_s, fp).splitlines()) if ln and vnin(ln, 0, ';#[')
        for m in _BOS_NIF_RX.finditer(ln.split('|', 1)[-1]) if (nif := _norm_asset_rel(m[0], 'meshes/')) not in have]

_PBR_EXTS = tuple('.dds _n.dds _rmaos.dds _p.dds'.split())

def _audit_pbr_jsons(mods_dir, mods_low_to_high, have_dds):
    have = smap(slcf, have_dds)
    suf = {h[i + 1:] for h in have for i, ch in enumerate(h) if ch == '/'} | have
    out = []

    def walk(o, k=''):
        if is_dict(o):
            for ck, v in o.items():
                if not ((fk := cf(ck)).startswith(_PBR_SKIP_PFX) or fk in _PBR_SKIP_KEYS):
                    yield from walk(v, fk)
        elif is_list(o):
            for it in o:
                yield from walk(it, k)
        elif is_text(o) and (s := o.strip()) and not any_in('*?', s) and k in _PBR_TEX_KEYS and (raw := _norm_asset_rel(s, '')) and not raw.endswith('/'):
            sub = raw[9:] if (has_t := raw.startswith('textures/')) else raw
            if (is_d := sub.endswith('.dds')) or '.' not in sub.rsplit('/', 1)[-1]:
                yield (sub, is_d, has_t)
    for rel, (mod, fp) in sitems(_win_mod_files(mods_dir, mods_low_to_high, ('PBRTextureSets', 'PBRNifPatcher'), '.json')):
        try:
            doc = _jl(rtext_s(fp))
        except _E_OV as exc:
            ap_d(out, 'code mod file path reason', 'PBR_INVALID_JSON', mod, rel, str(fp), _err(exc))
            continue
        for sub, is_d, has_t in suniq(walk(doc)):
            exts = ('',) if is_d else _PBR_EXTS
            pfxs = ('',) if is_d or sub.startswith('pbr/') else ('', 'pbr/')
            if nany(('textures/' + p + sub + e in have for e in exts for p in pfxs)) and (has_t or nany((sub + e in suf for e in exts))):
                ap_d(out, 'code mod file path texture', 'PBR_MISSING_DDS', mod, rel, str(fp), 'textures/' + (sub if is_d else sub + '.dds'))
    return out

def repair_pbr_jsons(findings, *, dry_run=False, ctx=None):
    return mk('hidden pgpatcher_stale dry_run', (hidden := [ps for ps in sorted({gs_o(r, 'path') for r in findings if is_dict(r) and r.get('path')})
        if isf((p := Path(ps))) and (dry_run or (os.replace(p, sfx_p(p, '.mohidden')) or True))]),
        bool(hidden and not dry_run and ctx is not None and _try(False, __import__('modops_tour').stale, ctx, 'pgpatcher', err=Exception)),
        bool(dry_run))

def _scan_v1113_plugins(eff_order, visible, *, deleted_refs=None, want_xtel=True, want_alfr=True, skip_refs=False):
    del_refs = set(deleted_refs or ())
    xtels = {}
    lands = {}
    quests = {}

    def fks(k):
        return '%s:%06X' % k
    top = (b'QUST',) if skip_refs else (b'CELL', b'WRLD') if not want_alfr else (b'CELL', b'WRLD', b'QUST')
    for pk, _pp, buf, sz, hd, ns in _each_plugin(eff_order, visible):
        xy = None
        try:
            for at, tg, fl, f, re_, wk, _cc in iter_records(buf, sz, hd['start'], top=top, with_grup=2):
                if f and not fl & 4096:
                    rk = _fref(ns, f)
                    if tg in {b'REFR', b'ACHR'}:
                        if fl & 32:
                            del_refs.add(rk)
                            xtels.pop(rk, None)
                        else:
                            del_refs.discard(rk)
                            if want_xtel and tg == b'REFR' and (xt := _sub1(buf, at, re_, fl, b'XTEL')) and lge(xt, 16):
                                xtels[rk] = (pk, _fref(ns, u32(xt)), f32(xt, 12))
                    elif want_xtel and wk is not None and not fl & 32 and tg in {b'CELL', b'LAND'}:
                        if tg == b'CELL':
                            xy = _up('<ii', xc) if (xc := _sub1(buf, at, re_, fl, b'XCLC')) and lge(xc, 8) else None
                        elif xy and (vh := _sub1(buf, at, re_, fl, b'VHGT')) and lge(vh, 1093):
                            _r = f32(vh)
                            ds = _up('<1089b', vh, 4)
                            lands[_fref(ns, wk), *xy] = (pk, lmap(ig(32), (g := [[(cur := (_r := _r + ds[r])),
                                *[(cur := cur + d) for d in ds[r + 1:r + 33]]] for r in range(0, 1089, 33)])), lmap(ig(0), g), g[32], g[0])
                    elif want_alfr and tg == b'QUST':
                        if fl & 32:
                            quests.pop(rk, None)
                        elif (raw := _record_body(buf, at, re_, fl)):
                            quests[rk] = (pk, [_fref(ns, u) for _, v in iter_subrecords(raw, wanted={b'ALFR'}) if lge(v, 4) and (u := u32(v))])
        except _READ_Z:
            continue
    return mk('xtel seams alfr deleted_refs',
        [{**mk('code plugin ref target', code, pk, fks(rk), fks(tgt)), **ex} for rk, (pk, tgt, dz) in sitems(xtels) for cond, code, ex in (
            (tgt in del_refs, 'XTEL_DELETED_TARGET', {}),
            (not _isfinite(dz) or dz <= -20000.0, 'XTEL_INVALID_DEST', {'dest_z': dz}),
        ) if cond],
        [mk('code world cell neighbor plugin neighbor_plugin max_delta', 'LAND_SEAM_TEAR', fks(wk), [gx, gy], [nx_, ny_], pk, nbr[0], r2(d))
            for (wk, gx, gy), (pk, re_, _le, te, _be) in sitems(lands) for nx_, ny_, e1, ei in ((gx + 1, gy, re_, 2), (gx, gy + 1, te, 4))
            if (nbr := lands.get((wk, nx_, ny_))) is not None and (d := max((abs(a - b) * 8.0 for a, b in zip(e1, nbr[ei])))) > 128.0],
        [mk('code plugin quest target', 'QUEST_ALIAS_DELETED_REF', pk, fks(qk), fks(t)) for qk, (pk, refs) in sitems(quests) for t in refs if t in del_refs],
        del_refs)

def _audit_xtel_and_vhgt(eff_order, visible, *, deleted_refs=None):
    return pick_k(_scan_v1113_plugins(eff_order, visible, deleted_refs=deleted_refs, want_alfr=False), ('xtel', 'seams', 'deleted_refs'))

def _audit_qust_alfr(eff_order, visible, deleted_refs=None, *, _precomputed_refs=False):
    return _scan_v1113_plugins(eff_order, visible, deleted_refs=deleted_refs, want_xtel=False, skip_refs=_precomputed_refs)['alfr']

def audit_voice_fuz_headers(mods_dir, mods_low_to_high, bsa_files=()):
    out = []

    def add(c, m, f, r, k='reason'):
        out.append({'code': c, 'mod': m, 'file': f, k: r})
    loose_win = _win_mod_files(mods_dir, mods_low_to_high, ('sound', 'music'), _AUD_EXTS)
    for rel, (mod, fp) in sitems(loose_win):
        try:
            if (sz := fsz(fp)) <= 0:
                add('AUDIO_EMPTY_FILE', mod, rel, 'ZERO_BYTE_AUDIO')
            elif rel.endswith('.fuz'):
                with fp.open('rb') as h:
                    hdr = h.read(12)
                if llt(hdr, 12) or hdr[:4] != b'FUZE':
                    add('FUZ_BAD_HEADER', mod, rel, 'INVALID_FUZE_MAGIC')
                else:
                    if (lip := u32(hdr, 8)) == 0 and rel.startswith('sound/voice/') and not (
                            lgt((ps := rel.split('/')), 4) and any_in(_CREATURE_VOICE, ps[3])):
                        add('FUZ_ZERO_LIP', mod, rel, 0, 'lip_size')
                    if 12 + lip >= sz:
                        add('AUDIO_EMPTY_FILE', mod, rel, 'FUZ_NO_AUDIO_PAYLOAD')
        except OSError as exc:
            add('AUDIO_READ_ERROR', mod, rel, _err(exc))
    bsa_win = {slcf(e['name']).lstrip('/'): (pn_of(b), g0(e, 'length') & 1073741823) for b in bsa_files
        for e in _try((), bsa_inventory, b, err=(*READ_ERRORS, ArchiveUnverified)) if cf_end(e['name'], _AUD_EXTS)}
    return out + [mk('code mod file reason', 'AUDIO_EMPTY_FILE', bmod, rel, 'ZERO_BYTE_BSA_AUDIO')
        for rel, (bmod, blen) in sitems(bsa_win) if blen == 0 and rel not in loose_win]

def _collect_vfs_exts(ctx, ord_mods, bsas, exts):
    out = set()
    roots = ([gm(ctx, 'Data')] if ga(ctx, 'game') else []) + [Path(mp(ctx), m) for m in ord_mods] + ([_ow(ctx)] if ga(ctx, 'mo2') else [])
    for rt in roots:
        if isd(rt):
            for dp, _, fns in os.walk(rt):
                for fn in fns:
                    if cf_end(fn, exts): out.add(slcf(relp(Path(dp, fn), rt)))
    for b in bsas:
        for e in _try((), bsa_inventory, b, err=(*READ_ERRORS, ArchiveUnverified)):
            if cf_end(e['name'], exts): out.add(slcf(e['name']).lstrip('/'))
    return out

def run_v1113_static_gates(ctx, eff_order, visible, have_nifs=None, have_dds=None, *, dr_report=None, deleted_refs=None, emit_seq=True):
    mods_dir = mp(ctx)
    ord_mods = ordered_mods(ctx.profile_dir) if ga(ctx, 'profile_dir') and isf(pf(ctx, 'modlist.txt')) else []
    p_rank = {stcf(n): k for k, n in enumerate(eff_order)}
    tiers = ([(True, gm(ctx, 'Data'))] if ga(ctx, 'game') else []) + [(False, Path(mods_dir, m)) for m in ord_mods] + (
        [(False, _ow(ctx))] if ga(ctx, 'mo2') else [])
    win_b = {ncf(p): (i, is_data, p) for i, (is_data, rt) in enumerate(tiers) for p in _ls(rt, '*.bsa')}
    bsa_rows = []
    for bn, (i, is_data, p) in win_b.items():
        bs = stemcf(p)
        if not p_rank: bsa_rows.append((0, False, i, bn, is_data, p))
        elif (ms := [s for s in p_rank if _bsa_hit(bs, s)]):
            ow = max(ms, key=len)
            bsa_rows.append((p_rank[ow], bs != ow, i, bn, is_data, p))
        elif bn.startswith('skyrim - '):
            bsa_rows.append((-1, False, i, bn, is_data, p))
    bsa_rows.sort()
    vfs_bsas, mod_bsas = [r[-1] for r in bsa_rows], [r[-1] for r in bsa_rows if not r[-2]]
    if have_nifs is None or have_dds is None:
        exts = (*(('.nif',) if have_nifs is None else ()), *(('.dds',) if have_dds is None else ()))
        got = _collect_vfs_exts(ctx, ord_mods, vfs_bsas, exts)
        if have_nifs is None: have_nifs = {r for r in got if r.endswith('.nif')}
        if have_dds is None: have_dds = {r for r in got if r.endswith('.dds')}
    bos = _missing_bos_meshes(mods_dir, ord_mods, have_nifs)
    pbr = _audit_pbr_jsons(mods_dir, ord_mods, have_dds)
    xt, sm, dr = gv(_audit_xtel_and_vhgt(eff_order, visible, deleted_refs=deleted_refs), 'xtel seams deleted_refs')
    al = _audit_qust_alfr(eff_order, visible, deleted_refs=dr, _precomputed_refs=True)
    fuz = audit_voice_fuz_headers(mods_dir, ord_mods, mod_bsas)
    hw_d = {**as_dict(ga(ctx, '_hw_policy')),
        **gmap(as_dict(ga(ctx, 'profile_dir') and read_json_or(pf(ctx, 'modops-hardware-report.json'), {})), 'display')}
    try:
        ui_vp = __import__('modops_uiqa').lint_ui_viewport_bounds(
            mods_dir, ord_mods, gi0(hw_d, 'width') or 1920, gi0(hw_d, 'height') or 1080)
    except Exception as exc:
        ui_vp = {'ok': False, 'violations': [{'code': 'UI_VIEWPORT_ERROR', 'reason': _err(exc)}]}
    try:
        mpins = __import__('modops_sources').lint_mirror_pins()
    except Exception as exc:
        mpins = {'ok': False, 'errors': [{'code': 'MIRROR_PINS_ERROR', 'reason': _err(exc)}]}
    findings = [*bos, *pbr, *xt, *sm, *fuz, *al, *gseq(as_dict(ui_vp), 'violations'), *gseq(as_dict(mpins), 'errors')]
    return mk('schema ok udr seq bos_missing pbr_issues xtel_issues land_seams fuz_issues quest_alias_issues ui_viewport mirror_pins findings',
        'modops.v1113-static-gates.v1', not findings,
        build_udr_undelete_patch(ctx, dr_report, eff_order, visible) if dr_report is not None else None,
        build_seq_overrides(ctx, eff_order, visible) if emit_seq and not gaf(ctx, 'dry') else None,
        bos, pbr, xt, sm, fuz, al, ui_vp, mpins, findings)

def watched(ctx, entries):
    config = (root := REPO_ROOT) / 'config'
    mod_dir = mp(ctx)
    files = {
        **{'{}/{}'.format(pfx, p.name): p for pfx, ps in (
            ('config', (config / n for n in sorted(set(CONFIG_FILES) | {p.name for p in _ls(config, '*.json')}))),
            ('tools', sorted(_ls(root / 'tools', '*.py'))),
            ('profile', (pf(ctx, n) for n in OUTPUT_FILES)),
            ('state', sorted(_ls(m2(ctx, 'modops/states'), '*.json'))),
        ) for p in ps if (isf if pfx == 'config' else exi)(p)},
        **{f'qa_coc/{n}': p for n in _QT1076 if exi((p := root.joinpath('tools/qa_coc', n)))},
        **({'engine': exe} if isf((exe := gm(ctx, 'SkyrimSE.exe'))) else {}),
    }
    from modops_done import _grass_cache_status
    metadata = mk('selected members game_runtime profile grass_cache', sorted(smap(cfn, entries)), sorted((ncf(p) for p in mod_dir.iterdir() if isd(p))),
        str(gm(ctx, 'SkyrimSE.exe')), str(ctx.profile_dir), _grass_cache_status(ctx))
    absent_opt = []
    for e in entries:
        ban(is_link((folder := mod_dir / (_c0 := e['name']))) or (nisd(folder) and gnin(e, 'kind', _QT4)), 'missing or linked managed mod: ' + _c0, OSError)
        if nisd(folder):
            absent_opt.append(cfn(e))
        elif isf((receipt := folder / '.modops-install.json')):
            files['receipt/' + _c0] = receipt
    if absent_opt:
        metadata['absent_optional'] = sorted(absent_opt)
    return (metadata, files)
OVERLAY_MOD = 'ModOps - CHT Lstring Repair'

def cht_owned(name):
    return 'cht' in (f := cf(name)) or f.startswith(_QT3)

def _child(folder, name):
    return _named(_ls(folder), name)

def find_defects(mo2, enabled_lowest_first, *, skip=(OVERLAY_MOD,), owned=cht_owned, cache=None):
    owners = generator_owners(Path(mo2, 'mods'))
    rows = []
    for item in plugin_paths(Path(mo2), None, cf_excl(enabled_lowest_first, cfs(skip))).values():
        mod, path = gv(item, 'provider path')
        if owned(mod) and not is_foreign_generator_output(path.name, mod, owners) and (st := _try(None, path.stat)) is not None:
            if (scan := cache.get((ident := (str(path), st.st_size, st.st_mtime_ns))) if cache is not None else None) is None:
                scan = ls_scan_plugin(path)
                if cache is not None:
                    cache[ident] = scan
            if (kind := classify(scan)) != 'ok':
                ap_d(rows, 'plugin mod path class inline ids bad_ids errors', path.name, mod, path, kind, vl(scan, 'inline'), scan['ids'],
                    vl(scan, 'bad_ids'), scan['errors'])
    return rows

def quarantine(ctx, entries, *, dry_run=False, now=None):
    result = {**_jl('{"moved":[],"deleted":[],"adopted":[],"routed":[],"backed_up":[],"bytes_deleted":0}'),
        'regenerate': any(plki((rows := scan(ctx, entries)), 'regenerate')), 'mod': OW_QUARANTINE_MOD}
    if dry_run or not rows:
        if dry_run and rows:
            print('[overwrite] DRY-RUN: %s stale overwrite file(s) would be removed' % len(rows))
        return result
    stamp = _now_ts(now)
    overwrite = _ow(ctx)
    rt_dir = (mods := mp(ctx)) / RUNTIME_OUTPUT_MOD
    bak_dir = m2(ctx, 'modops/backups/sseedit-backups')
    routed_any = False
    receipt_path = (folder := mods / OW_QUARANTINE_MOD) / OW_RECEIPT
    receipt = None
    for row in rows:
        source = overwrite / (_c0 := row['path'])
        low_p = cf(_c0)
        if (rsn := row['reason']) in {'ROUTE_RUNTIME', 'BACKUP_MOVE'}:
            try:
                routed_any |= _move_ow_rt(source, _c0, low_p, rt_dir, bak_dir, result)
            except OSError:
                pass
            else:
                continue
        if rsn == 'NESTED_DATA' and wraps(low_p.removeprefix('data/'), 'skse/plugins/', OW_USER_CONFIG_EXT):
            parent = (stripped := _c0[5:] if low_p.startswith('data/') else _c0).rpartition('/')[0]
            gen_s = {cfn(e) for e in entries if geq(e, 'kind', 'generated')} | {cf(OW_QUARANTINE_MOD)}
            if (owner := None if lne((owners := [f for f in (sorted(_real_dirs(mods)) if parent and isd(mods) else ()) if cfnin(f.name, gen_s)
                and isd(f / parent)]), 1) or exi(owners[0] / stripped) else owners[0]) is not None:
                try:
                    shutil.move(str(source), str(owner / stripped))
                except OSError:
                    pass
                else:
                    vapp(result, 'adopted', _c0)
                    pfm('[overwrite] moved {} into {}', _c0, owner.name)
                    continue
        elif nsw(rsn, 'SETTINGS_'):
            try:
                size = fsz(source)
                source.unlink()
            except OSError:
                pass
            else:
                vapp(result, 'deleted', _c0)
                result['bytes_deleted'] += size
                pfm('[overwrite] deleted {} ({})', _c0, rsn)
                continue
        if receipt is None:
            mkdirs(folder)
            receipt = _load_receipt(receipt_path)
            _ensure_meta(folder)
        dst = folder / _c0
        idx = 0
        while exi(dst):
            dst = dst.with_name('%s.dup%s' % (dst.name, (idx := idx + 1)))
        mkdirp(dst)
        digest = hash_file(source)
        size = fsz(source)
        shutil.move(str(source), str(dst))
        vapp(receipt, 'files', mk('path stored_as reason sha256 bytes at', _c0, relp(dst, folder), rsn, digest, size, stamp))
        vapp(result, 'moved', _c0)
        pfm('[overwrite] quarantined {} ({}) -> {}', _c0, rsn, OW_QUARANTINE_MOD)
    if routed_any:
        _finish_rt(ctx, rt_dir)
    if receipt is not None:
        _write_receipt(receipt_path, receipt)
    _prune_empty_dirs(overwrite)
    return result

def prune(mo2, enabled_lowest_first, *, dry=False, profile_dir=None):
    if nisd((repair := Path(mo2, 'mods', REPAIR_MOD))) or repair.is_symlink():
        return {'status': 'ABSENT'}
    if cfnin(REPAIR_MOD, cfs(enabled_lowest_first)):
        return {'status': 'DISABLED'}
    fp = fingerprint((work := __import__('modops_repair').plan(mo2, enabled_lowest_first, profile_dir))['found'])
    if (geq((old := read_json_dict((receipt := repair / REPAIR_RECEIPT))), 'schema', REPAIR_SCHEMA)
        and geq(old, 'fingerprint', fp) and nv(work, 'drop') and nv(work, 'restore')):
        return {'status': 'CURRENT'}
    counts = {'dropped': vl(work, 'drop'), 'restored': vl(work, 'restore'), 'kept': vl(work, 'keep')}
    if dry:
        return {'status': 'DRY', **counts}
    for kind, src_map, base, dst in (('drop', work['live'], repair, work['store']), ('restore', *gv(work, 'stored store'), repair)):
        for row in work[kind]:
            mkdirp((target := dst / (src := src_map[row['path'] if kind == 'drop' else row]).relative_to(base)))
            os.replace(src, target)
    _prune_empty_dirs(repair)
    atomic_replace_bytes(receipt, enc_u(_jd(mk('schema fingerprint kept dropped', REPAIR_SCHEMA, fp,
        (kept_total := sum(gv(counts, 'kept restored'))), counts['dropped']), indent=1)))
    return mk('status dropped restored kept', 'PRUNED', *gv(counts, 'dropped restored'), kept_total)

def collect_save_plugins(ctx, *, all_profiles=False):
    previous = raw_sc['entries'] if geq((raw_sc := read_json_dict((cache_path := pf(ctx, 'modops-save-cache.json')))), 'schema',
        SAVE_CACHE_SCHEMA) and gt_d(raw_sc, 'entries') else {}
    plugins = set()
    unknown = []
    reports = []
    parsed_saves = 0
    try:
        roots = save_roots(ctx, all_profiles=all_profiles)
    except _E_OV as exc:
        return (set(), [f'MO2_PROFILE_INVENTORY_UNVERIFIED: {ename(exc)}'], [])
    active_roots = lmap(pres, roots)
    latest = {k: v for k, v in previous.items() if isf((f := Path(k))) and nany(map(f.is_relative_to, active_roots))}

    def fail_row(p, err=None):
        unknown.append(str(p) if err is None else err)
        ap_d(reports, 'path verified full light', p, False, 0, 0)
    for idx, root in enumerate(roots):
        if _linked(root):
            unknown.append(f'SAVE_DIRECTORY_UNVERIFIED: {root}')
        elif isd(root):
            try:
                files, unsafe = _recursive_ini_saves(root) if idx == 0 else (sorted(root.glob('*.ess')), [])
            except OSError:
                unknown.append('SAVE_DIRECTORY_UNVERIFIED: %s' % root)
                continue
            unknown.extend(unsafe)
            for file in files:
                if _linked(file):
                    fail_row(file, f'SAVE_PATH_UNVERIFIED: {file}')
                    continue
                try:
                    stat = file.stat()
                    identity = str(file.resolve())
                except _E_OV:
                    fail_row(file)
                    continue
                detail = None
                if is_dict((ent := previous.get(identity))) and gis(ent, 'verified') and nany((nint(ent.get(ek)) or vne(ent, ek, getattr(stat, sk)) for ek,
                    sk in _QT300)):
                    fl_, lt_ = gg(ent, 'full light')
                    if is_list(fl_) and is_list(lt_) and lle(fl_, 255) and lle(lt_, MAX_LIGHT):
                        both = fl_ + lt_
                        if nany((ntext(n) or not n or '\x00' in n or not cf_end(n, PLUGIN_EXTS) for n in both)) and leq(
                            cfs(both), len(both)) and geq(ent, 'names_sha256', sha256_json([fl_, lt_])):
                            detail = {'verified': True, 'full': list(fl_), 'light': list(lt_)}
                if detail is None:
                    detail = save_details(file)
                    if (parsed_saves := parsed_saves + 1) % 25 == 0:
                        _pfm('[saves] scanned {} save headers (cold parse; cache hits omitted)', parsed_saves)
                    if (st2 := _try(None, file.stat)) is None or any((getattr(st2, k) != getattr(stat, k) for k in _QT2)):
                        detail = _unverified_save()
                if nv(detail, 'verified'):
                    fail_row(file)
                else:
                    full, light = gv(detail, 'full light')
                    ap_d(reports, 'path verified full light', file, True, len(full), len(light))
                    latest[identity] = mk('verified mtime_ns ctime_ns size full light names_sha256', True, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size,
                        full, light, sha256_json([full, light]))
                    plugins.update(map(cf, full + light))
    if latest != previous:
        try:
            write_json(cache_path, {'schema': SAVE_CACHE_SCHEMA, 'entries': latest}, sort_keys=False)
        except OSError:
            pass
    return (plugins, unknown, reports)
LEAN_SCHEMA = 'modops.lean.v1'
_META_FILES = set(_VT['meta_files'])
_UNSAFE_SHADOW_EXT = vt(_VT, 'unsafe_shadow_ext')

def _prof_dirs(ctx):
    return _rls(m2(ctx, 'profiles'))

def _is_repo_cat(ctx):
    return not ga(ctx, 'catalogue') or nisf(Path(ctx.catalogue)) or pres(ctx.catalogue) == (_modops().ROOT / 'config/modlist-catalog.json').resolve()

def os_backup_victims(ctx):
    out = []
    for folder in (*_prof_dirs(ctx), ctx.backup):
        if isd(folder):
            files = sk((p for p in folder.glob('os-optimize-backup-*.json') if _rfile(p)), lambda p: (_mtime(p), p.name), rev=True)
            seen_steps = set()
            keep = {sub2(non_empty, 0, 0)} if (non_empty := [(p, s) for p in files if gt_l((d := read_json_dict(p)), 'steps')
                and (s := d['steps'])]) else set()
            for p, steps in reversed(non_empty):
                if (names := {gs_s(s, 'name') for s in steps if og(s, 'name')} - seen_steps):
                    keep.add(p)
                    seen_steps |= names
            out += [(p, folder) for p in files if p not in keep]
    return out

def retired_owned_mod_victims(ctx, entries):
    if not ga(ctx, 'catalogue') or nisf(ctx.catalogue) or nlist((raw := read_json_dict(ctx.catalogue)).get('entries')):
        return []
    disabled = {cfn(e) for e in raw['entries'] if is_dict(e) and gt_s(e, 'name') and gt1(e, 'enabled') is False and gnis(e, 'keep_installed')} - (
        {cfn(e) for e in entries or () if og(e, 'name')} | _profile_modlists(ctx, exclude=ctx.profile_dir)
        | _try(set(), __import__('modops_saves').switched_off, ctx))
    is_imm = __import__('modops_adopt').is_adopted_immutable
    return [f for f in sorted(_ls(mp(ctx))) if _rdir(f) and ncf(f) in disabled and not is_imm(f.name, ctx) and isf(f / '.modops-install.json')]

def shadowed_mod_victims(ctx, entries):
    if not entries or nisf(pf(ctx, 'modlist.txt')) or _is_repo_cat(ctx):
        return []
    by_name = {cfn(e): e for e in entries if og(e, 'name')}
    depended = ({cf(r) for e in entries if is_dict(e) for k in _QT1077 for r in (e.get(k) if gt_l(e, k) else [e[k]] if gt_s(e, k) else ())}
        | {cf(og(x, 'name', x)) for x in gseq(read_json_dict(ctx.catalogue), 'stability_baseline') if x}
        | _profile_modlists(ctx, exclude=ctx.profile_dir))
    mods = mp(ctx)
    seen = set()
    victims = []

    def _scan_mod_rels(name):
        entry = by_name.get((low := cf(name)))
        return None if (not _rdir((folder := mods / name)) or (entry and gin(entry, 'kind', _QT1078)) or name.startswith('ModOps - ')
            or low.endswith(_QT1079) or any((isf(folder / r) for r in (*GENERATOR_RECEIPTS, '.modops-repair.json')))) else (
            folder, entry, low, (rels := [r for r, _e in scan_tree(folder, skip_dirs=_QT155) if nsw(r, '.modops-') and r not in _META_FILES]),
            nany((r.endswith(_UNSAFE_SHADOW_EXT) for r in rels)))
    for folder, entry, low, rels, safe in lflt(None, pmap(_scan_mod_rels, reversed(ordered_mods(ctx.profile_dir)))):
        if safe and rels and entry and not __import__('modops_adopt').is_adopted_immutable(entry, ctx) and low not in depended and isf(
            folder / '.modops-install.json') and all_in(rels, seen):
            victims.append(folder)
        else:
            seen.update(rels)
    return victims

def work_victims(ctx, now):
    auto = m2(ctx, 'modops/autogen')
    rows = []

    def done(name):
        return geq(read_json_dict(pf(ctx, 'modops-%s-auto.json' % name)), 'status', 'CURRENT')
    if done('lod'):
        ld = auto / 'lod'
        rows += [(p, ld) for p in _rls(ld)] + [(p, p.parent) for d in _rls(ctx.tools) if ncf(d).startswith('dyndolod')
            for p in (d / 'TexGen_Output', d / 'DynDOLOD_Output', d / 'Edit Scripts/Export') if isd(p)]
    if done('easynpc') and isd((eo := auto / 'easynpc/output')):
        ap(rows, eo, eo.parent)
    if (local := env('LOCALAPPDATA')):
        rows += [(p, p.parent) for p in Path(local, 'DragonBreak/qa_coc_deps').glob('build-*') if isd(p) and now - fmtime(p) > 1209600]
    cache = m2(ctx, 'overwrite/SKSE/Plugins/FasterFileCopy_cache')
    if (unpacked := _ls(cache, '*.decomp')):
        archives = {ncf(p) for root in (*mp(ctx).glob('*'), *([gm(ctx, 'Data')] if ga(ctx, 'game') else [])) if isd(root) for p in root.glob('*.bsa')}
        rows += [(p, cache) for p in unpacked if archives and ncf(p).removesuffix('.decomp') not in archives]
    bak_r = set((tmp_roots := [Path(f) if f else None for f in (ctx.profile_dir, m2(ctx, 'modops'), ctx.backup, ga(ctx, 'downloads'),
        ga(ctx, 'download_cache'))])[:2])
    dl_r = set(tmp_roots[3:])
    for folder in dict.fromkeys(lflt(None, tmp_roots)):
        if _rdir(folder):
            for p in _ls(folder):
                if _rfile(p) and now - _mtime(p) > TEMP_MAX_AGE and ((low := ncf(p)).endswith(_QT1) or (folder in bak_r and low.endswith(_QT_BAK))
                    or (folder in dl_r and low.endswith(_QT_ARC_META) and (base := p.name[:-5]) and nany((exi(p.with_name(base + s)) for s in _QT304)))):
                    ap(rows, p, folder)
    return rows + [(p, r) for r in dict.fromkeys(map(Path, lflt(None, (m2(ctx, 'modops'), ga(ctx, 'tools'))))) if _rdir(r)
        for p in _ls(r, '__pycache__', True) if _rdir(p)]

def lean_run(ctx, *, dry=None, now=None, runner_dir='auto', temp_dir=None, protect=(), entries=None):
    stamp = _now_ts(now)
    sk_ = (state := _Run((dry := bool(ctx.dry) if dry is None else dry))).kept
    protected = cfs(map(pn_of, protect))

    def drop(paths, root, rule):
        for p in paths:
            if ncf(p) in protected:
                inc(sk_, rule + '_protected')
            else:
                state.remove(p, root, rule)
    kept_qa = 0
    for root in [profile / sub for profile in _prof_dirs(ctx) for sub in _QT0] + ([bk_p(ctx, 'qa-runs')] if ga(ctx, 'backup') else []):
        if isd(root):
            victims, kept = qa_run_victims(root, KEEP_QA_RUNS)
            kept_qa += len(kept)
            drop(victims, root, 'qa_evidence')
    sk_['qa_runs'] = kept_qa
    if (runner := default_runner(ctx) if runner_dir == 'auto' else Path(runner_dir) if runner_dir else None) is not None and isd(runner):
        victims, sk_['runner_runs'] = runner_victims(runner)
        drop(victims, runner, 'runner_log')
    victims, kept = backup_victims(ctx)
    upd_k(sk_, 'snapshots save_backups', g0(kept, 'snapshot'), g0(kept, 'saves'))
    drop(victims, ctx.backup, 'backup')
    drop(temp_victims((temp := Path(temp_dir) if temp_dir else Path(tempfile.gettempdir())), stamp), temp, 'temp')
    if temp_dir is None and (local := env('LOCALAPPDATA')) and _rdir((stale := Path(local, 'DragonBreak/models-tmp'))):
        try:
            os.listdir(stale)
        except OSError as exc:
            ap_d(state.failed, 'path rule error', str(stale), 'models_temp', ename(exc))
        else:
            drop(temp_victims(stale, stamp), stale, 'models_temp')
    for items, rule in ((replace_snapshot_victims(ctx, stamp), 'replace_snapshot'), (work_victims(ctx, stamp), 'work_copy'),
        (os_backup_victims(ctx), 'os_backup')):
        for path, root in items:
            drop((path,), root, rule)
    routed_ow = try_or(lambda: route_overwrite_runtime(ctx, dry_run=dry, include_ffc=False),
        mk('routed backed_up mod', [], [], RUNTIME_OUTPUT_MOD), OSError)
    cleaned = try_or(lambda: cleanup(ctx, dry_run=dry, now=stamp), _jl('{"files":0,"bytes":0,"mod_removed":false}'), OSError)
    if (_c1 := cleaned['files']):
        ap_d(state.removed, 'path rule files bytes', str(mp(ctx, OW_QUARANTINE_MOD)), 'overwrite_quarantine', _c1, (_c2 := cleaned['bytes']))
        state.files += _c1
        state.bytes += _c2
    try:
        entries = list(entries) if entries is not None else _modops().read_catalogue(ctx)
        keep_names = smap(cfn, entries)
    except Exception:
        entries, keep_names = _QT156
    _c0 = ctx.catalogue
    mod_d = mp(ctx)
    if keep_names is not None:
        from modops_translate import FILL_MOD
        keep_all = keep_names | _profile_modlists(ctx) | {'skse scripts', cf(FILL_MOD), cf(FONT_MOD), cf(RUNTIME_OUTPUT_MOD),
            'modops - cht lstring repair', 'modops - face forward', 'modops - conflict patch'}
        if (cfg := _modops()._configured_grass_output(ctx)):
            keep_all.add(cf(cfg))
        drop([f for f in sorted(_ls(mod_d)) if _rdir(f) and ncf(f) not in keep_all and new(f.name, '_separator') and nany(f.iterdir())],
            mod_d, 'empty_mod')
        drop((retired := retired_owned_mod_victims(ctx, entries)), mod_d, 'retired_mod')
        drop((shadowed := shadowed_mod_victims(ctx, entries)), mod_d, 'shadowed_mod')
        if not dry and (gone := [p.name for p in (*retired, *shadowed) if nexi(p)]):
            _try(None, _modops().drop_modlist_entries, ctx, gone)
            if (shad_keys := {ncf(p) for p in shadowed if nexi(p)}) and not _is_repo_cat(ctx):
                try:
                    for row in gseq((raw := read_json(_c0)), 'entries'):
                        if is_dict(row) and gcf(row, 'name') in shad_keys:
                            upd_k(row, 'enabled exclude_reason', *_QT157)
                            row.pop('tier', None)
                    _modops().write_catalogue(_c0, raw)
                except _E_OV:
                    pass
    unknown = []
    dl_roots = lflt(None, (ctx.downloads, ga(ctx, 'download_cache')))
    if entries is not None and amap(isd, dl_roots):
        m = _modops()
        seen_rm = plks(state.removed, 'path')
        try:
            spent, unknown = m.archive_victims(ctx, entries)
            for p in [*(q for arc in ([a for a, _ in spent] if dry else m.record_spent(ctx, spent)) for q in (arc, sfx_p(arc, '.meta')) if isf(q)),
                *m.stale_partials(ctx)]:
                if str(p) not in seen_rm:
                    drop((p,), p.parent, 'archive')
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for root in dl_roots:
            qd = root / m.QUARANTINE_DIR
            drop([p for p in _ls(qd) if isf(p) and p.name != 'quarantine.json' and stamp - _mtime(p) > 604800], qd, 'quarantine')
        drop(sk(_c0.parent.glob(_c0.name + '.backup-2*'), ag('name'), rev=True)[3:], _c0.parent, 'catalogue_backup')
    empty_o = _jl('{"mods":[],"archives":[]}')
    report = mk('schema dry_run removed_files removed_bytes removed failed kept orphans_reported overwrite_quarantine overwrite_routed', LEAN_SCHEMA, dry,
        state.files, state.bytes, state.removed, state.failed, sk_,
        (orphans := try_or(lambda: {'mods': names(sub2(_modops()._prune_plan(ctx, entries, False), 1, 'mods')),
            'archives': [{'name': p.name, 'bytes': fsz(p)} for p in unknown]}, empty_o) if entries is not None else empty_o), cleaned, routed_ow)
    if isd(ctx.profile_dir) and not dry:
        _try(None, _modops().write_json, pf(ctx, 'modops-lean.json'), report)
    freed = Counter()
    for row in state.removed:
        freed[vp(row, 'path').drive.upper() or '/'] += row['bytes']
    print('[lean] %s空間：' % ('可以釋放' if dry else '已釋放')
        + ('、'.join(('{} {:.2f} GB'.format(d, n / 1073741824) for d, n in sitems(freed))) or '沒有多餘的檔案')
        + ('（%s 個檔案）' % state.files if state.files else '')
        + ('；保留 {:.2f} GB 已無法再下載的壓縮檔'.format(n / 1073741824) if (n := getattr(ctx, '_last_copies', 0)) else ''))
    if any(orphans.values()):
        print('[lean] 只回報、不刪除：{} 個來源不明的模組資料夾、{} 個來源不明的壓縮檔（{:.2f} GB）'.format(
            vl(orphans, 'mods'), vl(orphans, 'archives'), sum_p(orphans['archives'], 'bytes') / 1073741824))
    return report

def face_coverage(produced, esp_name, mods_dir, mods_lowest_first, game_data=None, plugin_names=None, output_mod=None, implicit=None):
    result = {**_jl('{"on":{},"off":{},"head_candidates":[],"tint_only":0,"overridden_later":0,"new_mismatches":[],'
        '"inherited_tint":[],"left_to_face_forward":[]}'),
        'overrides': len((model := FaceModel(mods_dir, mods_lowest_first, game_data, plugin_names, _named(Path(produced).rglob('*.esp'), esp_name),
            esp_name, produced, output_mod, implicit=implicit)).out_rows)}
    own = model.own
    with_output = {}
    for on in _QT158:
        counts = {}
        for key in sorted(model.out_rows):
            verdict, win, row, plugin, _src, geom, diff = model.assess(key, on)
            fk = '%s:%s' % key
            if on:
                with_output[key] = (verdict, win, row, diff, geom)
                if win is not None and win != own:
                    result['overridden_later'] += 1
                if verdict == 'mismatch':
                    if diff & HEAD_FIELDS:
                        vapp(result, 'head_candidates', mk('edid form winner facegen fields', row['edid'], fk, win,
                            '{} ({})'.format(plugin, '/'.join(geom[:2])), sorted(diff)))
                    else:
                        result['tint_only'] += 1
            elif sub2(with_output, key, 0) == 'mismatch' and verdict != 'mismatch':
                _, owin, orow, odiff, ogeom = with_output[key]
                vapp(result, 'inherited_tint' if odiff == {'TINT'} and owin == own and any(((rec := r.get(key)) is not None
                    and 'TINT' not in face_diff(rec, orow, model.tables) for n, r in model.records.items() if n != own)) else 'new_mismatches',
                    mk('edid form winner fields without better_without', orow['edid'], fk, owin, sorted(odiff),
                        verdict, owin == own and vne(ogeom, 0, 'output')))
            inc(counts, verdict)
        result['on' if on else 'off'] = counts
    if (later := by_vne(result['new_mismatches'], 'winner', own)):
        upd_k(result, 'left_to_face_forward new_mismatches', (lff := by_vin(later, 'form',
            {'%s:%s' % k for k, _, s, _ in __import__('modops_faceforward').detect(model) if s})), excl(result['new_mismatches'], lff))
    result['regression'] = bool(result['new_mismatches'])
    return result

def assess_output(produced, log_text, esp_name=ESP_NAME, context=None):
    verdict = _jl('{"complete":false,"problems":[],"overrides":0,"facegen":0,"facegen_missing":0,"failed_plugins":[],"failed_masters":[]}')
    if (esp := _named((produced := Path(produced)).rglob('*.esp'), esp_name)) is None:
        return {**verdict, 'problems': ['MERGED_PLUGIN_MISSING']}
    try:
        masters, npcs, _ = read_plugin(esp)
    except READ_ERRORS as exc:
        return {**verdict, 'problems': ['MERGED_PLUGIN_UNREADABLE: ' + ename(exc)]}
    upd_k(verdict, 'overrides failed_plugins failed_masters', len(npcs), sorted((failed := {scf(m[1]) for m in FAILED_RE.finditer(log_text or '')})),
        (fm := sorted((m for m in masters if cfin(m, failed)))))
    if fm:
        vapp(verdict, 'problems', 'ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: ' + jc(fm))
    if failed:
        ns = cfl(masters) + [ncf(esp)]
        upd_k(verdict, 'facegen facegen_missing', len((wanted := {_npc_k(ns, f) for f in npcs})) - (_c0 := len((missing := wanted - facegen_keys(produced)))),
            _c0)
        if missing and not fm:
            vapp(verdict, 'problems', 'FACEGEN_MISSING: {} of {} overridden NPCs while analysis failed for '.format(_c0, len(wanted)) + jcs(failed))
    if context:
        try:
            verdict['face_coverage'] = cover = face_coverage(produced, esp.name, *gv(context, 'mods_dir mods_lowest_first'),
                *gg(context, 'game_data plugin_names output_mod implicit_plugins'))
            if (new := cover['new_mismatches']):
                vapp(verdict, 'problems',
                    'FACE_COVERAGE_REGRESSION: the output adds face/facegen mismatches on {} NPC(s): {}{} ({} with it, {} without)'.format(
                        len(new), jc(('{} {} ({})'.format(*gv(m, 'edid form'), '/'.join(m['fields'])) for m in new[:10])),
                        ', ...' if lgt(new, 10) else '', g0(cover['on'], 'mismatch'), g0(cover['off'], 'mismatch')))
        except (OSError, ValueError, _SE, ImportError) as exc:
            vapp(verdict, 'problems', 'FACE_COVERAGE_UNREADABLE: ' + ename(exc))
    verdict['complete'] = nv(verdict, 'problems')
    return verdict

def drop_npcs(esp, keys):
    names, pos = _npc_header(esp)
    out = bytearray((data := rbytes(esp))[:pos])
    gone = 0
    while lgt(data, pos):
        if (group := data[pos:(end := pos + u32(data, pos + 4))])[8:12] == b'NPC_':
            kept = bytearray()
            at = pos + 24
            while at < end:
                stop = at + 24 + u32(data, at + 4)
                if _npc_k(names, u32(data, at + 12)) in keys:
                    gone += 1
                else:
                    kept += data[at:stop]
                at = stop
            group = pack_grup(b'NPC_', kept)
        out += group
        pos = end
    if out[24:28] == b'HEDR':
        _pki('<I', out, 34, max(0, u32(out, 34) - gone))
    atomic_replace_bytes(esp, bytes(out))
    return gone

def assess_and_trim(produced, log_text, context):
    verdict = assess_output(produced, log_text, context=context)
    if not (worse := {tuple(m['form'].split(':')) for m in gseq(gmap(verdict, 'face_coverage'), 'new_mismatches') if m['better_without']}):
        return verdict
    pfm('[autogen] easynpc: {} NPC(s) look right only without it and were left out', drop_npcs(_named(Path(produced).rglob('*.esp'), ESP_NAME), worse))
    return {**assess_output(produced, log_text, context=context), 'left_out': sorted((':'.join(k) for k in worse))}

def compat_summary(report):
    return (
        '[compat] runtime {}: {}; UNREADABLE paths={}; duplicate DLLs={}; version drift={}{}'.format(
            report['runtime'], jc(('{}={}'.format(k, sub2(report, 'counts', k)) for k in _QT1080)),
            report['unreadable_count'], vl(report, 'duplicates'), sum((bool(m['version_drift']) for m in report['mods'])),
            '\n[compat] intentional_dll_overrides: ' + '; '.join(('{}: {} overrides '.format(*gv(i, 'dll winner'))
                + jc((n for n in i['providers'] if n != i['winner'])) for i in ov)) if (ov := gl(report, 'intentional_dll_overrides')) else '',
        )
    )

def dr_summary(report):
    return (
        '[deleted] {}: winning deleted navmeshes {} (official {}, overridden {}); '
        'winning deleted references {}, persistent {}; blocking: {}; load-order cache {}'.format(
            report['status'], vl((nav := report['navmesh']), 'winning_deleted'), vl(nav, 'official_winning_deleted'), vl(nav, 'overridden_deleted'),
            sub2(report, 'udr', 'winning'), len(sub2(report, 'udr', 'winning_persistent')),
            jcs(plks(report['blocking'], 'plugin')) or 'none', sub2(report, 'cache', 'load_order'),
        )
    )

def texture_summary(report):
    return (
        '[textures] purple {purple_count}, degraded {degraded_count}, unreachable {unreachable_count} '
        '(report modops-textures.json); {status}; scanned {scanned_meshes} winners'.format(**report)
    )

def purple_gate(report):

    def out(*vs):
        return mk('status purple_outside_allowlist missing_mesh_count pgpatcher_purple dyndolod_purple mods', *vs)
    if (drows := lflt(is_dict, rows) if is_list((rows := og(report, 'rows'))) else None) is None or gne(report, 'status', 'COMPLETE') or report.get(
        'archive_unverified') or by_geq(drows, 'reason', 'ARCHIVE_OR_PATH_UNVERIFIED'):
        return out('UNVERIFIED', None, None, None, None, {})
    mods = sdict(Counter((gs_o(r, 'mod') for r in by_veq(drows, 'severity', 'PURPLE'))))
    mm = cnt_veq(drows, 'severity', 'MISSING_MESH')
    return out('FAIL' if (total := sum(mods.values())) or mm else 'PASS', total, mm, sum((n for m, n in mods.items() if 'pgpatcher' in cf(m))),
        sum((n for m, n in mods.items() if 'dyndolod output' in cf(m))), mods)

def gate_line(gate):
    return (
        '[textures] GATE purple outside allowlist UNVERIFIED (scan incomplete)' if veq(gate, 'status', 'UNVERIFIED')
        else '[textures] GATE purple outside allowlist 0 PASS' if veq(gate, 'status', 'PASS')
        else '[textures] GATE purple outside allowlist {} FAIL (PGPatcher Output {}; top: {}); review before sign-off'.format(
            *gv(gate, 'purple_outside_allowlist pgpatcher_purple'),
            jc(('{} {}'.format(m, n) for m, n in sk(vit(gate, 'mods'), lambda kv: (-kv[1], kv[0]))[:5])),
        )
    )

def pgpatcher_purple_signature(profile_dir):
    if nlist((rows := (report := read_json_dict(Path(profile_dir, 'modops-textures.json'))).get('rows'))) or gne(report, 'status', 'COMPLETE'):
        return
    return sha256_bytes(enc_u(jn(meshes + [PGPATCHER_RERUN_TOKEN]))) if (meshes := sorted((gcf(r, 'mesh') for r in rows if is_dict(r) and geq(r,
        'severity', 'PURPLE') and ('pgpatcher' in gcf(r, 'mod'))))) else None

def profile_winners(ctx):
    return (read_plugin_list(pf(ctx, 'plugins.txt'), active_only=True), plugin_paths(m2(ctx), gm(ctx) if ctx.game else None, ordered_mods(pf(ctx))))

def save_blocker(ctx, plugin, *, owner_override=False, inventory=None, all_profiles=False):
    plugins, unknown, _ = collect_save_plugins(ctx, all_profiles=all_profiles) if inventory is None else inventory
    return 'SAVE_PLUGIN_LIST_UNVERIFIED' if unknown else 'SAVE_REFERENCES_PLUGIN' if cfin(plugin, plugins) and (not owner_override) else None

def newest_save_plugin_sets(ctx):
    return collect_save_plugins(ctx)[:2]

def disable_mods(ctx, mods, *, snapshot_fn=None):
    from modops_stability import _quarantine, _set_mods, _sync_active_plugins_after_isolation
    if not (selected := cf_keep((enabled := [n for n, on in profile_mods(ctx.profile_dir) if on]), cfs(mods))):
        return
    snap = snapshot_fn() if snapshot_fn else _modops().snapshot(ctx)
    _quarantine(ctx, selected)
    _set_mods(ctx, excl(enabled, selected))
    _sync_active_plugins_after_isolation(ctx)
    return str(snap)
