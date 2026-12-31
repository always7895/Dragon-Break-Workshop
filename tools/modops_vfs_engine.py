import concurrent.futures, mmap
from pathlib import PureWindowsPath
from modops_shared import use_shared, parse_ess_masters as _ess_masters
from modops_win32 import mft_change_time_ns
use_shared(globals(), 'vfs_rx')

def long_path(path):
    s = _pabs(path)
    return s if not_nt() or _X2090(s) or _X551(s) else '\\\\?\\UNC\\' + s[2:] if _X33(s) else '\\\\?\\' + s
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
    return _X2091(ctx)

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
        with _X1105(p) as it:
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
        _X2092(lne((out := lz4_decompress_frame(data, max_size=expected)), expected))
        return out
    return _X4653(data, expected)

def _inflate(data, limit):
    out = (z := _zobj()).decompress(data, limit + 1)
    return out if z.eof and lle(out, limit) and (_X4776(z)) and (_X4777(z)) else None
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
        return any((_rc(_resc(name.encode(e)), _RI).search(raw) for e in _QT5207))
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
        _au(_X231(data) or (expected := u32(data)) > MAX_MEMBER, 'compressed BSA member invalid length')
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
    off, packed, fl, ver = _X2093(entry)
    return _member(file, off, packed & 1073741823, total, bool(fl & 4) ^ bool(packed & 1073741824), True, bool(fl & 256), ver)

def _bsa_name(raw):
    try:
        return dec_u(raw)
    except UnicodeDecodeError:
        return _try(None, raw.decode, 'cp1252', err=UnicodeDecodeError) or dec_l(raw)
_QII = _X2094().unpack_from
_4SIII = _X2095().unpack_from
_BSA_MEMO, _TES4_MEMO, _COUNT_MEMO, _REC_MEMO, _MODAL_MEMO = (StatMemo(cap, copy_on_return=False) if i in {0, 4} else StatMemo(cap, copy_on_return=False,
    racy_window_ns=0, small_sha_bytes=0) for i, cap in enumerate(_QT2000))

_MCACHE_LOCK = _Lock()
_MCACHE_LOADED = set()
_NPC_MEMO = {}
_FG_MEMO = {}
_GATE_FACTS_MEMO = {}
VMAD_SCAN_VER = NPC_VER = FG_VER = GATE_FACTS_VER = 1

def _mfile_key(ver, path):
    try:
        st = _X1286(path)
        return (ver, str(path), st.st_size, st.st_mtime_ns, st.st_ino, hash_file(path) if st.st_size < 65536 or _X4778(st) or abs(time.time_ns() - st.st_mtime_ns) < 2000000000 else '')
    except OSError: return

def _mcache_load(path, ver, target):
    if path is None or nisf(path): return
    with _MCACHE_LOCK:
        if (tag := (str(path), id(target))) in _MCACHE_LOADED: return
        _MCACHE_LOADED.add(tag)
    if is_seq((raw := _try(None, lambda: _mloads(rbytes(path)), err=(*_E_OVT, EOFError)))) and _X286(raw) and _X149(raw, ver) and _X1794(raw):
        with _MCACHE_LOCK: target.update(raw[1])

def _mcache_save(path, ver, data, limit=16384):
    if path is None: return
    with _MCACHE_LOCK:
        for k in list(data)[:_X1010(len(data) - limit)]: del data[k]
        snap = dict(data)
    _try(None, arb_p, path, _mdumps((ver, snap)), err=_E_OVT)

def _mc_get(memo, cp, ver, path, build, *, keep=None):
    _mcache_load(cp, ver, memo)
    if (key := _mfile_key(ver, path)) is not None:
        with _MCACHE_LOCK:
            if (hit := memo.get(key)) is not None: return hit
    val = build(path)
    if key is not None and (keep is None or keep(val)):
        with _MCACHE_LOCK: memo[key] = val
    return val

def _mc_prewarm(memo, cp, ver, paths, build, *, save=True, err=_READ_Z, keep=None):
    _mcache_load(cp, ver, memo)
    before = len(memo)
    if (misses := [p for p in paths if (k := _mfile_key(ver, p)) is not None and k not in memo]):
        _X2096(lambda p: _try(None, lambda: _mc_get(memo, None, ver, p, build, keep=keep), err=err), misses)
        if save and len(memo) > before: _mcache_save(cp, ver, memo)

def _clear_disk_memos():
    with _MCACHE_LOCK:
        _MCACHE_LOADED.clear()
        for d in (_VMAD_SEEN, _NPC_MEMO, _FG_MEMO, _GATE_FACTS_MEMO): d.clear()
register_cache(_clear_disk_memos)

def _extract_gate_facts(path):
    from modops_autodebug import vmad_script_names
    cnt_all, cnt_tmp, dr_del, dr_ovr, ref_ops, lands, qust_ops, qust_vmad, dr_unres = Counter(), Counter(), [], [], [], [], [], [], 0
    with _plugin_buf((p := Path(path))) as (buf, size, tes4):
        masters, own, ns, xy = tes4['masters'], p.name, _origin_names(tes4, p), None
        mlen, c_own = len(masters), cf(own)
        for pos, tag, flags, fid, end, wk, _cc, persist in iter_records(buf, size, tes4['start'], with_grup=3):
            s1 = lambda t: _try(None, _sub1, buf, pos, end, flags, t, err=_READ_Z)
            if tag in COUNTED_TYPES:
                cnt_all[(dt := dec_a(tag))] += 1
                if not (flags & PERSISTENT_FLAG or persist): cnt_tmp[dt] += 1
            if tag in WATCHED:
                oid, idx = fid & 16777215, fid >> 24
                orig = masters[idx] if idx < mlen else own if idx == mlen else None
                if idx < mlen: dr_ovr.append(_dr_key(orig, oid))
                elif orig is None: dr_unres += 1
                if orig is not None and flags & DELETED_FLAG: dr_del.append([dec_a(tag), orig, '%06X' % oid, '%08X' % fid, bool(flags & 1024)])
            if not fid or flags & 4096: continue
            rk, is_del = _fref(ns, fid), bool(flags & 32)
            if tag in {b'REFR', b'ACHR'}:
                xb = None if is_del or tag != b'REFR' else s1(b'XTEL')
                ap(ref_ops, rk, is_del, (_fref(ns, u32(xb)), _X2098(xb)) if xb and _X2097(xb) else None)
            elif wk is not None and not is_del and tag in {b'CELL', b'LAND'}:
                if tag == b'CELL': xy = _up('<ii', xc) if (xc := s1(b'XCLC')) and _X608(xc) else None
                elif xy and (vh := s1(b'VHGT')) and _X2099(vh):
                    _r, ds = f32(vh), _up('<1089b', vh, 4)
                    g = [[(cur := (_r := _r + ds[r])), *[(cur := cur + d) for d in ds[r + 1:r + 33]]] for r in _X4562()]
                    ap(lands, (_fref(ns, wk), *xy), (lmap(_X2101(), g), lmap(_X1037(), g), g[32], g[0]))
            elif tag == b'QUST':
                alfr, vnames = [], []
                for stg, sv in _try((), lambda: iter_subrecords(raw, wanted={b'VMAD'} if is_del else {b'ALFR', b'VMAD'}), err=_READ_Z) if (raw := _try(None, _record_body, buf, pos, end, flags, err=_READ_Z)) else ():
                    (alfr.append(_fref(ns, u)) if stg == b'ALFR' and _X606(sv) and (u := u32(sv)) else
                        vnames.extend(map(cf, vmad_script_names(sv))) if stg == b'VMAD' else
                        None)
                ap(qust_ops, rk, is_del, alfr)
                if (mi := fid >> 24 & 255) <= mlen: ap(qust_vmad, (cfk(masters, mi) if mi < mlen else c_own, fid & 16777215), fid, flags, vnames)
    return mk('flags masters cnt_all cnt_tmp dr_del dr_ovr dr_unres ref_ops lands qust_ops qust_vmad',
        tes4['flags'], masters, dict(cnt_all), dict(cnt_tmp), dr_del, dr_ovr, dr_unres, ref_ops, lands, qust_ops, qust_vmad)

def plugin_gate_facts(path, *, mo2=None):
    return _mc_get(_GATE_FACTS_MEMO, _X2102(mo2) if mo2 else None, GATE_FACTS_VER, path, _extract_gate_facts)

def prewarm_gate_facts(paths, mo2=None, *, save=True):
    _mc_prewarm(_GATE_FACTS_MEMO, _X2102(mo2) if mo2 else None, GATE_FACTS_VER, paths, _extract_gate_facts, save=save)

def _memo(cache, path, compute):
    return cache.get(path, lambda _p: compute())

def bsa_inventory(path):

    def _parse():
        total = fsz(path)
        with _X74(path) as file:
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
                for _h, plen, loc in _X2103('<QII', _read(file, pos, number * 16, total)):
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
        with _X74(path) as file:
            if (magic := _X1009(file)) == b'BSA\x00':
                if _matches((inv := bsa_inventory(file.name)).remainder, plugin_name):
                    return 'ARCHIVE_FILENAME_REFERENCE'
                for entry in inv:
                    if _matches(_X4167(entry), plugin_name):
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
        return _upk(fmt, self.take(_X2105(fmt)))[0]

    def wstring(self, *, header=False):
        _sv((length := self.number('<H')) > MAX_NAME, 'oversized save wstring')
        raw = self.take(length)
        _sv(not header and (not raw or b'\x00' in raw), 'invalid save plugin/name wstring')
        return (_try(None, raw.decode, 'utf-8', err=UnicodeDecodeError) or _X96(raw)) if header else _X2106(raw)

def _sv(cond, msg):
    ban(cond, msg, SaveFormatError)

def _unverified_save():
    return _X2107()
_PARSE_Z = (ValueError, _SE, _zerr)

@lru_cache(maxsize=4096)
def _inspect_save_cached(path, mtime_ns, size, change_ns):
    try:
        raw = rbytes(path)
        pap = None
        w, ht, comp = _up('<IIH', raw, 7 + (h0 := _X2108(raw)))
        bo = 17 + h0 + w * ht * 4
        if comp == 0:
            r = _ess_masters(raw, strict_v12=False)
            _sv(_X2109(r) or h0 < 36 or not 0 < w * ht <= 8388608 or not 70 <= r['form_version'] <= 100
                or lne(cfs((ap_ := r['full'] + r['light'])), len(ap_)), 'invalid save')
            body = raw[bo:]
        elif comp in _QT4042:
            r = _ess_masters(raw, strict_v12=True)
            ul, cl = _up('<II', raw, bo)
            _sv(bo + 8 + cl > len(raw), 'truncated save body')
            pk = raw[bo + 8:bo + 8 + cl]
            _sv(lne((body := _zdec(pk) if comp == 1 else _lz4_decode(pk, ul)), ul), 'save body length mismatch')
        else:
            _sv(True, 'unsupported save compression')
        if lgt(body, (fp := 5 + _X2110(body))) and (lgt(body, fp + 4) or any(body[fp:])):
            _sv(llt(body, fp + 100), 'truncated FileLocationTable')
            if any((flt := _up('<25I', body, fp))[:10]):
                o = flt[5] - bo
                lim = f0 - bo if (f0 := flt[0]) else len(body)
                _sv(f0 and (f0 < flt[5] or lim > len(body)) or not fp + 100 <= o <= lim, 'FileLocationTable out of bounds')
                for idx in range(flt[8] + 1):
                    if _X4849(flt, idx) and o == lim:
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
                        pap = _X2111('version strings scripts instances active_scripts suspended_stacks', pv, sc, ns, ni, act)
                    o = ne
        return mk('verified full light version form_version compression papyrus', True, *_X2112(r), pap)
    except _PARSE_Z:
        return _unverified_save()

def save_details(path):
    try:
        st = (p := Path(path)).stat()
        return {**(res := _inspect_save_cached(str(p.resolve()), st.st_mtime_ns, st.st_size, mft_change_time_ns(p) or st.st_ctime_ns)),
            'full': _X2113(res), 'light': _X2114(res), **({'papyrus': {**pp}} if is_dict((pp := _X2115(res))) else {})}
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
    return _X2116('ok format_version skse_version runtime_version plugins chunks', fv, sv, rv, npl, tc)

def isolate_corrupt_latest_save(ctx):
    if _X2071(ctx): return []
    moved, roots, dest = [], _try([], save_roots, ctx, err=_E_AO), _X2117(_X312(ctx) or _X4168(ctx))
    for _ in _X2118():
        if not (ess := [p for r in roots if isd(r) and not _linked(r) for p in _ls(r, '*.ess') if isf(p) and not _linked(p)]): break
        newest, skse = (n_ := max(ess, key=fmtime)), _X2119(n_)
        try: ess_raw, skse_raw = rbytes(newest), rbytes(skse) if isf(skse) else None
        except OSError: break
        ok_ess = _try(False, lambda: bool(parse_ess_header(ess_raw)), err=READ_ERRORS)
        ok_skse = skse_raw is None or _try(False, lambda: _X2120(parse_skse_cosave(skse_raw)), err=READ_ERRORS)
        if ok_ess and ok_skse: break
        mkdirs(dest)
        stamp = _X908(_dt_cls.now(_tz_cls.utc))
        dst = lambda q: dest / (f'{stamp}-{q.name}' if exi(dest / q.name) else q.name)
        try: mv = [_X2121(str(newest), str((de := dst(newest))))]
        except OSError: break
        if skse_raw is not None and isf(skse):
            try: mv.append(_X2121(str(skse), str(dst(skse))))
            except OSError:
                _try(None, shutil.move, str(de), str(newest), err=OSError)
                break
        _X2122(moved, newest.name, mv, ok_ess, ok_skse)
        pfm('[saves] isolated corrupt save pair: {} -> {}', newest.name, dest)
    return moved

def save_roots(ctx, *, all_profiles=False):
    roots = [_X1242(ctx), _X1243(ctx)]
    _X2123(_linked(pf(ctx)), OSError)
    if all_profiles:
        _X2124(nisd((profiles := _X1212(ctx))) or _linked(profiles), OSError)
        _X2125(amap(_linked, (ps := sdir(profiles))), OSError)
        roots += [p / 'saves' for p in ps if isd(p)]
    return lvals({cf(r.absolute()): r for r in roots})

def _recursive_ini_saves(root):
    files = []
    unknown = []
    for cur, dirs, filenames in _X1287(root, onerror=lambda e: unknown.append('SAVE_DIRECTORY_UNVERIFIED: {} ({})'.format(e.filename or root, ename(e)))):
        for name in list(dirs):
            if _linked((child := Path(cur, name))):
                unknown.append(f'SAVE_DIRECTORY_UNVERIFIED: {child}')
                dirs.remove(name)
        files.extend((Path(cur, n) for n in filenames if _X2126(n)))
    return (sorted(files), unknown)

class PluginError(ValueError):
    pass

def _pe(c, m):
    ban(c, m, PluginError)

def profile_mods(profile):
    return [(s[1:].strip(), _X1318(s)) for s in read_modlist_lines(profile) if s[1:].strip()]

def ordered_mods(profile):
    return [n for n, on in reversed(profile_mods(profile)) if on]

def _sub_spans(source, pos=0, end=None, fail=_pe):
    err = (lambda c, m: _cs(c, fail, m)) if is_text(fail) else fail
    if (buf := isinstance(source, _T_BAM)):
        mv = memoryview(source) if _X2127(source) else source
        end = len(mv) if end is None else end
        lim = min(end, len(mv))
    else:
        pos = source.tell()
        if end is None:
            _X2128(source)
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
    hdr = stream[:24] if (buf := isinstance(stream, _BUF_T)) else (_X2129(stream), _X2130(stream))[1]
    _pe(size < 24 or _X2131(hdr) or hdr[:4] != b'TES4', 'plugin does not start with TES4')
    count, flags = _up('<II', hdr, 4)
    _pe((end := 24 + count) > size or (buf and llt(stream, end)), 'TES4 header exceeds file')
    out = _X2132(_X4169(), flags, end, _X2363(hdr))
    for kind, payload in iter_subrecords(stream[24:end] if buf else stream, count if buf else end, wanted={b'MAST', b'HEDR'}):
        if kind == b'MAST':
            _X2133(out, payload)
            _X2134(out, _bsa_name(payload.rstrip(b'\x00')))
        elif _X608(payload):
            upd_k(out, 'version records', *_up('<fI', payload))
    return out

@_ctxmgr
def _plugin(path):
    with _X74((path := Path(path))) as f:
        yield (f, (size := fsz(path)), read_tes4(f, size))

@_ctxmgr
def _plugin_buf(path):
    with _X74((path := Path(path))) as f:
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
        boundary, prev_dial, in_persist, wc, cc = last(stack)
        if pos == boundary:
            stack.pop()
            dial_pos = prev_dial
            continue
        _pe(pos + 24 > boundary, 'truncated GRUP/record header at offset %s' % pos)
        hdr, off = (stream, pos) if buffered else (_raw_slice(stream, pos, pos + 24), 0)
        _pe(not buffered and _X2131(hdr), 'truncated GRUP/record header at offset %s' % pos)
        kind, count, flags, form_id = _4SIII(hdr, off)
        if kind == b'GRUP':
            _pe(count < 24 or (end := pos + count) > boundary, 'bad GRUP size at offset %s' % pos)
            _pe(lgt(stack, MAX_GROUP_DEPTH), 'GRUP nesting exceeds {} at offset {}'.format(MAX_GROUP_DEPTH, pos))
            if top is not None and form_id == 0 and hdr[off + 8:off + 12] not in top:
                pos = end
            else:
                ap(stack, end, dial_pos, in_persist or form_id == 8, flags if form_id == 1 else wc, flags if form_id in _QT5208 else cc)
                pos += 24
        else:
            _pe((end := pos + 24 + count) > boundary, 'record extends outside containing GRUP at offset %s' % pos)
            if kind == b'DIAL':
                dial_pos = pos
            yield (pos, kind, flags, form_id, end, *((wc, cc, in_persist) if with_grup == 3 else (wc, cc) if with_grup == 2 else (dial_pos, in_persist) if with_grup else (dial_pos,)))
            pos = end

def resolve_formid(form_id, masters, own):
    if not form_id:
        return
    _pe((idx := form_id >> 24 & 255) > len(masters), 'unresolved FormID master index %s' % idx)
    return (cfk(masters, idx) if lgt(masters, idx) else cf(own), form_id & 16777215)

def decompress_record(body, max_size=134217728):
    _pe(_X231(body) or (declared := u32(body)) > max_size, 'invalid compressed record size')
    inflated = (z := _zobj()).decompress(body[4:], declared + 1)
    _pe(_X4779(z) or z.unused_data or lne(inflated, declared), 'compressed record length mismatch declared={} actual={}'.format(declared, len(inflated)))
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
    tag = _X2135(tag) if is_text(tag) else tag
    return b'XXXX' + _pk('<HI', 4, _c0) + tag + _pk('<H', 0) + payload if (_c0 := len(payload)) > 65535 else tag + _pk('<H', _c0) + payload

def pack_record(header, body, form_id=None):
    return header[:4] + _pk('<II', len(body), _u32(header, 8) & ~COMPRESSED) + (header[12:16] if form_id is None else _pk('<I',
        form_id)) + header[16:24] + body

def pack_grup(label, inner, group_type=0):
    return b'GRUP' + _pk('<I', 24 + len(inner)) + (_X2135(label) if is_text(label) else label) + _pk('<IHHHH', group_type, 0, 0, 0, 0) + inner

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
    return (p for p in folder.iterdir() if isf(p) and _X2136(p))

def plugin_paths(mo2, game, enabled_mods):
    return {ncf(p): {'name': p.name, 'path': p, 'provider': prov}
        for base, prov in ([(game / 'Data', None)] if game is not None else []) + [(_X6(mo2, n), n) for n in enabled_mods]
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
        with _X4170(path) as s:
            flagged = _X2137((head := _X2130(s))) and head[:4] == b'TES4' and bool(_X508(head) & ESM_FLAG)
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
    flags = {k: is_master_plugin(n, _X2138(visible, k), cache) for k, n in listed.items()}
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
    pinned_keys = cfs(map(str, (pinned := [cv(present, n) for n in implicit if cfin(n, present)])))
    hoisted = hoisted_plugins(names, visible, cache)
    masters = []
    others = []
    for name in names:
        if (k := cf(name)) not in pinned_keys:
            (masters if k in hoisted or is_master_plugin(name, _X2138(visible, k), cache) else others).append(name)
    return pinned + masters + others

def read_plugin_list(path, *, active_only=False):
    return [] if nisf((path := Path(path))) else [_X4627(t) for line in profile_text(path).splitlines() if (t := line.strip()) and _X292(t)
        and (not active_only or _X23(t))]

def generator_owners(mods_dir, mods=None, generated=()):
    mods_dir = Path(mods_dir)
    gen_keys = cfs(map(str, generated))
    names = _X2139().GENERATOR_PLUGIN_NAMES
    if mods is None:
        mods = [p.name for p in _ls(mods_dir) if isd(p)]
    owners = {}
    for mod in mods:
        folder = mods_dir / mod
        trusted = (receipt := nx((read_json_or(folder / rn, {}) for rn in GENERATOR_RECEIPTS if isf(folder / rn)))) is None and (cfin(mod, gen_keys)
            or _X2140(mod) or _X2141(mod))
        if receipt is None and not trusted:
            continue
        hashes = {cf(k): v for k, v in files.items()} if is_dict((files := _X574(receipt))) else {}
        for item in _ls(folder):
            if isf(item) and _X2142(item) and ((lk := ncf(item)) in names or not trusted):
                sdd(owners, lk)[mod] = d if is_text((d := hashes.get(lk))) else None
    return owners

def is_foreign_generator_output(plugin, mod, owners):
    return False if (key := cf(plugin)) not in _X2139().GENERATOR_PLUGIN_NAMES and key not in owners or mod is None else cfnin(
        str(mod), cfs(gd(owners, key)))
COUNTED_TYPES = frozenset(b'REFR ACHR PGRE PMIS PHZD PARW PBAR PBEA PCON PFLA'.split())

def verdict(total):
    return 'FAIL' if total >= FAIL_THRESHOLD else 'REPORT'

def active_plugins(profile_dir):
    return read_plugin_list(p, active_only=True) if isf((p := profile_dir / 'plugins.txt')) else None

def _index_locations(mo2, profile_dir, game_data):
    game = game_data.parent if game_data and _X2143(game_data) else None
    where = {ncf(p): (p, '<game Data>') for p in sorted(_plugins_in(game_data))} if game_data and game is None and isd(game_data) else {}
    for k, item in plugin_paths(mo2, game, ordered_mods(profile_dir)).items():
        where[k] = (item['path'], _X2144(item, '<game Data>'))
    if isd((ow := mo2 / 'overwrite')):
        where.update({ncf(p): (p, 'overwrite') for p in _plugins_in(ow)})
    return where

def count_plugin(path):
    return ((f := plugin_gate_facts(path))['cnt_all'], *_X4850(f))

def count_refs(mo2, profile_dir, game_data=None, implicit=()):
    if (names := active_plugins(profile_dir)) is not None and implicit:
        names = cf_excl(implicit, cfs(names)) + names
    if names is None:
        return {**_X2145(), 'source': SOURCE}
    where = _index_locations(mo2, profile_dir, game_data)
    rows, unreadable, missing = _X2146()
    total = spec = 0
    todo = [(n, *hit) for n in _cf_uniq(names) if (hit := cg(where, n)) is not None or missing.append(n)]
    prewarm_gate_facts([it[1] for it in todo], mo2)
    def _one(it):
        try:
            return (*it, count_plugin(it[1]), None)
        except _E_OV as exc:
            return (*it, None, _err(exc))
    for name, path, provider, counted, err in _X2147(_one, todo):
        if err is not None:
            _X2148(unreadable, name, err)
            continue
        everything, temporary, flags = counted
        tmp = _X4654(temporary)
        contrib = 0 if (esm := bool(flags & ESM_FLAG)) or _X2149(path) else tmp
        total += (tot := _X4654(everything))
        spec += contrib
        _X2150(rows, path.name, provider, contrib, tot, tmp, temporary, esm,
            bool(flags & ESL_FLAG))
    return mk('status spec_count spec_threshold total plugins top missing unreadable source label rule', verdict(spec), spec, FAIL_THRESHOLD, total,
        len(rows), sk((r for r in rows if r['count']), lambda r: (-r['count'], _X223(r)))[:TOP_N], missing, unreadable, SOURCE,
        'spec_count = temporary placed refs in plugins that are neither ESM-flagged nor .esl; total = every counted record in all active plugins '
        '(context only). Neither is the runtime handle count.',
        {'types': sorted(map(dec_a, COUNTED_TYPES)), 'spec': 'temporary (0x400 off) in plugins without ESM flag 0x1 and not .esl',
         'top_ranks': 'spec_count contribution per plugin'})
_VT = _X4655()
_ONLY = {k: tuple(v) for k, v in _X2151(_VT)}
_EXTRA = {k: tuple(v) for k, v in _X2152(_VT)}
_NO_COMMON = _X2153(_VT)

class Unrepairable(Exception):
    pass

def lstring_subrecords(rtype):
    return frozenset(_ONLY[rtype]) if rtype in _ONLY else frozenset() if rtype in _NO_COMMON else frozenset(_QT103 + gt(_EXTRA, rtype))

def table_kind(rtype, sub):
    return 'dlstrings' if sub == 'DESC' and rtype != 'LSCR' or (sub == 'CNAM'
        and rtype in _QT1062) else 'ilstrings' if rtype == 'INFO' and sub == 'NAM1' else 'strings'

def _looks_inline4(payload, *, localized=False):
    return (_X602(payload) and _X2154(payload) and _X1614(payload)
        and (text := _try(None, dec_u, payload[:3], err=UnicodeDecodeError)) is not None
        and all((ch.isprintable() or ch in '\r\n\t' for ch in text))
        and (amap(str.isalpha, text) or (_INLINE4_TOK_RX.match(text) is not None and not (localized and text.isdigit()))))

def _body(mm, pos, end, flags):
    raw = bytes(mm[pos + 24:end])
    if not flags & COMPRESSED:
        return raw
    ban(_X231(raw), f'compressed record too short at offset {pos}')
    return _zdec(raw[4:])

def open_plugin(path, handler):
    with _X4170(path) as f:
        _pe((size := _X2128(f)) < 24, 'plugin smaller than TES4 record header')
        _X2129(f)
        with rd_mmap(f) as mm:
            return handler(mm, size)

def _scan_bytes(buf, size):
    out = _X2155()
    loc = out['localized'] = bool((hdr := read_tes4(buf, size))['flags'] & LOCALIZED_FLAG)
    for pos, kind, flags, fid, end, _d in iter_records(buf, size, hdr['start']):
        if (wanted := lstring_subrecords((rtype := dec_l(kind))) if fid else ()):
            for sub, payload in iter_subrecords(_body(buf, pos, end, flags)):
                if (name := dec_l(sub)) in wanted and payload.rstrip(b'\x00'):
                    is_id = _X602(payload) and not _looks_inline4(payload, localized=loc)
                    if loc and is_id:
                        out['ids'] += 1
                    elif loc:
                        _X2156(out, (rtype, fid, name, payload))
                    elif is_id:
                        _X2157(out, (rtype, fid, name, payload))
    return out

def ls_scan_plugin(path):
    try:
        return open_plugin(path, _scan_bytes)
    except _READ_Z as exc:
        return {**_X2158(), 'errors': [_err(exc)]}

def classify(scan):
    return 'error' if scan['errors'] else ('all_inline_localized' if _X2159(scan) else 'inline_in_localized') if scan['localized'] and scan['inline'] else 'ids_in_nonlocalized' if _X323(scan) and scan['bad_ids'] else 'ok'

def string_spans(data, kind, *, unique_ids=False):
    _X2160(kind not in KINDS or _X601(data))
    count, size = _up('<II', data)
    seen = set()
    _X2161(lne(data, (base := 8 + count * 8) + size))
    for i in range(count):
        sid, offset = _up('<II', data, 8 + i * 8)
        start = ts = base + offset
        _X2162(unique_ids and sid in seen or lle(data, start))
        seen.add(sid)
        if kind == 'strings':
            end = data.find(b'\x00', start) + 1
        else:
            _X2163(llt(data, start + 4))
            ts += 4
            end = ts + u32(data, start)
        _X2164(end <= ts or llt(data, end) or _X2284(data, end - 1))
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
    _pe(data[:4] != b'TES4' or _X507(data), 'plugin does not start with TES4')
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
    used = {k: _X4514(rows) for k, rows in tables.items()}
    next_id = 1 + _X1313((sid for rows in tables.values() for sid, _ in rows))
    known = {}
    moved = 0

    def decide(rtype, sub, payload):
        nonlocal next_id, moved
        kind = table_kind(rtype, sub)
        if _X602(payload) and (_u32(payload) in used[kind] or not _looks_inline4(payload, localized=True)):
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
    _rewrite_range(data, _tes4_end(data), len(data), lambda rt, sub, p: ap(found, table_kind(rt, sub), _u32(p)) if _X602(p) and any(p)
        and (not _looks_inline4(p, localized=True)) else None)
    return found

def unresolved_ids(data, tables):
    index = {k: _X4514(rows) for k, rows in tables.items()}
    return {(k, sid) for k, sid in _iter_ids(data) if sid not in gseq(index, k)}

def verify_plugin(data, tables=None, tolerated=frozenset()):
    if _X507(data):
        return ['PluginError: plugin smaller than TES4 record header']
    try:
        scan = _scan_bytes(data, len(data))
    except _READ_Z as exc:
        return [_err(exc)]
    problems = _X2165(scan)
    if scan['localized'] and scan['inline']:
        problems.append(f"{_X2166(scan)} inline lstring(s) remain in a localized plugin")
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
    return sum((1 for _, _, _, subs in _read_top(path, (b'NPC_',), {b'FULL'}) for _, p in subs if _X4171(p))) if _tes4(path)['flags'] & 128 else 0

def malformed_sources(mods_dir, failed_names):
    wanted = cfs(map(str, failed_names))
    found = {}
    for folder in sorted(lflt(isd, _ls(Path(mods_dir)))):
        for name in wanted:
            for cand in (folder / name, *(c for c in _X229(folder) if ncf(c) == name)):
                if isf(cand) and (bad := _try(0, localized_inline_npc_names, cand, err=READ_ERRORS)):
                    push(found, name, (folder.name, bad))
                    break
    return found

def bsa_paths(path):
    return try_or(lambda: smap(_X88, bsa_inventory(path)), set(), READ_ERRORS)

def facegen_keys(root):
    root = Path(root)
    return {(m[1], m[2]) for p in grglob(root) if isf(p) and (sfx := extl(p)) in _QT1063 for rel in (bsa_paths(p) if sfx == '.bsa' else (relp(p,
        root),)) if (m := FACEGEOM_RE.match(_X4656(rel)))}

def _origin_names(tes4, path):
    return cfl(tes4['masters']) + [_X2167(path)]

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
        row = _X2168()
        template = False
        for sub, payload in subs:
            if sub in FACE_SUBS:
                _X2169(row, (sub, enc_u(_ref(names, u32(payload))) if sub in FORMID_FACE_SUBS and _X602(payload) else payload))
            elif sub == b'RNAM' and _X602(payload):
                row['rnam'] = _ref(names, u32(payload))
            elif sub == b'ACBS' and _X2170(payload):
                _X2171(row, bool(u32(payload) & 1), bool(_X4172(payload) & 1))
            elif sub == b'TPLT':
                template = True
            elif sub == b'EDID':
                row['edid'] = _X2173(payload.split(b'\x00', 1))
        _X2174(row, _X4173(row), row['templated'] and template)
        rows[key] = row
    return rows

class HeadTables:

    def __init__(self, plugins, order=()):
        _X2175(self.__dict__, plugins, {n: i for i, n in enumerate(order)}, {}, set(), {},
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
                        if sub == b'PNAM' and _X602(payload):
                            put(self.types, 0, key, u32(payload))
                    put(self.extras, 1, key, tuple((_ref(names, f) for sub, payload in subs if sub == b'HNAM' and _X602(payload) and (f := u32(payload)))))
                else:
                    heads = {0: [], 1: []}
                    inhead = False
                    sex = None
                    for sub, payload in subs:
                        if sub == b'NAM0':
                            inhead = True
                        elif inhead and sub in _QT4086:
                            sex = 0 if sub == b'MNAM' else 1
                        elif inhead and sex is not None and sub == b'HEAD' and _X602(payload):
                            vapp(heads, sex, _ref(names, u32(payload)))
                    put(self.races, 2, key, heads)
        except READ_ERRORS:
            pass

    def _loaded_for(self, ref):
        self._load(_X65(ref)[0])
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
        for d in self.race_defaults(*_X2176(row)):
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
            (layers.append([payload]) if tag == b'TINI' else
                vapp(layers, -1, (tag, payload)) if tag in _QT44 and layers else
                push(fields, tag, payload) if tag not in _QT4085 else
                None)
        return (fields, sorted(map(repr, layers)))
    fa, la = group(a)
    fb, lb = group(b)
    return ({k for k, c in (('RNAM', _X2177(a, b['rnam'])), ('PNAM', tables.shapes(a) != tables.shapes(b)), ('TINT', la != lb)) if c}
        | {dec_u(tag) for tag in _QT43 if (x := gl(fa, tag)) != (y := gl(fb, tag)) and not (
            tag in _QT4084 and len(x) == len(y) == 1 and leq((x0 := x[0]), len((y0 := y[0]))) and not len(x0) % 4
            and (fmt := '<%sf' % (len(x0) // 4)) and max((abs(i - j) for i, j in zip(_upk(fmt, x0), _upk(fmt, y0)))) < 0.01)})

def _entries(folder, ext):
    return (e for e in _X1105(folder) if isf(e) and cf_end(e.name, ext))

def _scan_loose(base, sub, ext):
    return {(ncf(folder), e.name[:8].lower()) for folder in lflt(isd, _ls(Path(base, sub)))
        for e in _scandir(folder) if isf(e) and cf_end(e.name, ext) and leq(e.name, 8 + len(ext))}

def _scan_bsa(path):
    geom = set()
    tint = set()
    for rel in bsa_paths(path):
        geom.add((m[1], m[2])) if ((m := FACEGEOM_RE.match(rel))) else tint.add((m[1], m[2])) if ((m := FACETINT_RE.match(rel))) else None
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

def _fg_cache_path(mods_dir, fname):
    p = Path(mods_dir)
    return p.parent / 'modops/cache' / fname if _X2178(p.name) and isd(p.parent) else None

def _scan_loose_cached(folder, sub, ext):
    if nisd((base := Path(folder, sub))): return set()
    try:
        subs = [(ncf(d), d, fmns(d)) for d in _ls(base) if isd(d)]
        ck = ('L', FG_VER, str(base), fmns(base), tuple((n, m) for n, _, m in subs))
    except OSError: return set()
    with _MCACHE_LOCK:
        if (hit := _FG_MEMO.get(ck)) is not None: return hit
    res = {(nm, e.name[:8].lower()) for nm, d, _ in subs for e in _scandir(d) if isf(e) and cf_end(e.name, ext) and leq(e.name, 8 + len(ext))}
    with _MCACHE_LOCK: _FG_MEMO[ck] = res
    return res

def _scan_bsa_cached(path):
    return _mc_get(_FG_MEMO, None, FG_VER, path, _scan_bsa)

def facegen_sources(mods_dir, mods_lowest_first, game_data, order, *, dry=False):
    index = _X2179()
    position = {n: i for i, n in enumerate(order)}
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    _mcache_load((cp := _fg_cache_path(mods_dir, 'facegen-sources.marshal')), FG_VER, _FG_MEMO)
    before_n = len(_FG_MEMO)
    winning_bsas = {}

    def put(kind, keys, prio, src):
        for k in keys:
            push(index[kind], k, (prio, src))
    roots = ([(game_data, None, -1, ('game',))] if game_data and isd(game_data) else []) + [(folder, mod, rank, ('loose',
        mod)) for rank, mod, folder, _ in _mods_with_plugins(mods_dir, mods_lowest_first)] + ([(ow, 'overwrite', len(mods_lowest_first),
        _QT106)] if _rdir((ow := _X2180(mods_dir))) else [])
    def _scan_root(item):
        folder, mod, rank, src = item
        bsas = sorted((e.path for e in _scandir(folder) if isf(e) and _X2181(e.name)))
        return (mod, rank, src, bsas, [(kind, _scan_loose_cached(folder, sub, ext)) for kind, sub, ext in GAME_FACEGEN_DIRS])
    for mod, rank, src, bsas, loose in _X2147(_scan_root, roots):
        for bsa in bsas:
            winning_bsas[cf(_op_base(bsa))] = (bsa, mod)
        for kind, vals in loose:
            put(kind, vals, (2, rank), src)
    active_stems = [(n, _X106(_pext(n))) for n in order]
    bsa_hits = []
    for bsa_key, (bsa, mod) in winning_bsas.items():
        if (hit := (_QT42, ('game',)) if mod is None else ((1, position[bn]), ('bsa', mod, bn)) if (matches := [n for n, st in active_stems
            if _bsa_hit(bsa_key, st) and not is_foreign_generator_output(n, mod, owners)])
            and (bn := max(matches, key=position.get)) else None):
            ap(bsa_hits, bsa, hit)
    for (_bsa, hit), scanned in zip(bsa_hits, _X2096(lambda it: _scan_bsa_cached(it[0]), bsa_hits)):
        for kind, vals in zip(_QT107, scanned):
            put(kind, vals, *hit)
    if not dry and len(_FG_MEMO) > before_n:
        _mcache_save(cp, FG_VER, _FG_MEMO)
    return index

def output_facegen_split(root):
    bsa = lmap(_scan_bsa, _X2182((root := Path(root))))
    return (*(_scan_loose(root, sub, ext) for _, sub, ext in GAME_FACEGEN_DIRS),
        {x for g, _ in bsa for x in g}, {x for _, t in bsa for x in t})

class FaceModel:

    def __init__(self, mods_dir, mods_lowest_first, game_data, plugin_names=None, esp=None, esp_name=ESP_NAME, produced=None, output_mod=None, wanted=None,
        implicit=None, *, dry=False):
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
            listed += [cv(plugs, n).name for n in implicit if cfin(n, plugs) and cfnin(n, have)]
        if has_esp and own not in cfs(listed):
            listed.append(esp_name)
        ord_ = cfl(effective_load_order(listed, {cf(n): {'path': plugs.get(cf(n), esp)} for n in listed}, implicit=implicit))
        out_rows = {}
        recs = {}
        masters = {}
        if has_esp:
            out_rows = recs[own] = npc_records(esp)
            masters[own] = _masters(esp)[:-1]
        origins = _X4514(w) if (w := set(out_rows) if wanted is None and has_esp else wanted) is not None else None
        todo_npc = [(name, path) for name in ord_ if (path := plugs.get(name)) is not None and not (has_esp and name == own)]
        _mc_prewarm(_NPC_MEMO, _fg_cache_path(mods_dir, 'npc-records.marshal'), NPC_VER, _X3132(todo_npc), lambda p: (_masters(p), npc_records(p)), save=not dry)
        for name, path in todo_npc:
            if (pair := _try(None, _mc_get, _NPC_MEMO, None, NPC_VER, path, lambda p: (_masters(p), npc_records(p)), err=READ_ERRORS)) is None:
                continue
            names, rows = pair
            masters[name] = names[:-1]
            if (origins is None or origins & set(names)) and (kept_r := rows if w is None else {k: v for k, v in rows.items() if k in w}):
                recs[name] = kept_r
        lg, lt, bg, bt = output_facegen_split(produced) if produced is not None else ((),) * 4
        _X4174(
            self.__dict__,
            own, Path(mods_dir), owner, plugs, ord_, {n: i for i, n in enumerate(ord_)},
            facegen_sources(mods_dir, mods, game_data, ord_, dry=dry), out_rows, w, recs, masters, {'geom': (lg, bg), 'tint': (lt, bt)},
            try_or(lambda: cfl(mods_lowest_first).index(om), len(mods_lowest_first), ValueError) - 0.5,
            HeadTables(dict(plugs, **{own: esp} if has_esp else {}), ord_),
        )

    def dropped_without_output(self):
        if self._dropped is None:
            gone = {self.own}
            while (add := {n for n, ms in _X4780(self) if n not in gone and any_in(ms, gone)}):
                gone |= add
            self._dropped = gone
        return self._dropped

    def _latest(self, key, accept):
        return nx((n for n in reversed(self.order) if accept(n) and key in gd(self.records, n)))

    def winner(self, key, on=True):
        gone = set() if on else self.dropped_without_output()
        return self._latest(key, lambda n: n not in gone)

    def provider(self, kind, key, on=True):
        best = _X2184(gseq(self.index[kind], key), key=_X1037())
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
        plugin = (self.own if _X2185((g := geom[1])) else self._latest(key, BASE_GAME_PLUGINS.__contains__) if _X2186(g)
            else g[2] if _X2187(g) and key in gd(recs, g[2]) else self._latest(key, lambda n: geq(self.owner, n, g[1])))
        if plugin is None and key in gd(recs, key[0]):
            plugin = key[0]
        src = g2(recs, plugin, key) if plugin else None
        st, df = (('geom_no_tint', set()) if self.provider('tint', key, on) is None else ('source_unknown', set()) if src is None
            else ('mismatch' if (d := face_diff(row, src, self.tables)) else 'match', d))
        return (st, win, row, plugin, None if st == 'source_unknown' else src, g, df)

def _modops():
    return _X2188()

def _version4(text):
    return (parts := m_tup(int, _X27(text))) + (0,) * (4 - len(parts))

def _runtime(ctx, unreadable):
    try:
        observed = _modops().file_version(_X1785(ctx)) if ctx.game else 'unknown'
    except OSError as exc:
        observed = 'unknown'
        _ = _unreadable(unreadable, '<profile evidence>', ctx.game or ctx.profile_dir, exc)
    return (observed, _version4(observed) if _QR108.fullmatch(observed) else None)

def _unreadable(errors, mod, path, exc, scope='file'):
    art = _X2189(_X4175(), mod, pn_of(path),
        (ps := str(path)), scope, (er := _err(exc)), '{}: {}'.format(ps, er))
    if nany((_X473(e, mod) and _X1583(e, ps) for e in errors)):
        errors.append(art)
    return art

def _text(path, errors, mod='<profile evidence>'):
    try:
        path.stat()
        return _X217(path)
    except FileNotFoundError:
        return ''
    except OSError as exc:
        _unreadable(errors, mod, path, exc)
        return ''

def _directory_files(folder, mod, scope, inventory, suffixes):
    try:
        if not _S_ISDIR(_X2190(folder)):
            return []
        _X2191(inventory, folder)
        with _X1105(folder) as scan:
            paths = sorted((p for e in scan if extcf((p := p_ent(e))) in suffixes))
    except FileNotFoundError:
        return []
    except OSError as exc:
        _unreadable(inventory['unreadable'], mod, folder, exc, scope)
        return
    files = []
    for path in paths:
        try:
            if _S_ISREG(_X2190(path)):
                files.append(path)
        except OSError as exc:
            _unreadable(inventory['unreadable'], mod, path, exc, scope + '_file')
    return files

def _inventory(ctx):
    errors = []
    profile = [(s, _X1318(l)) for l in _text(_X1322(ctx), errors).splitlines() if l[:1] in _QT41 and (s := l[1:].strip())]
    providers = [('<overwrite>', _ow(ctx)), *((n, mp(ctx, n)) for n, on in profile if on)] + ([('<game Data>', _X1464(ctx))] if ctx.game else [])
    res = mk('skse plugins mod_plugins unreadable folders profile installed priority', defaultdict(list), {}, defaultdict(list), errors, set(), profile,
        {}, {m: i for i, (m, _) in enumerate(providers)})
    for mod, folder in providers:
        if (files := _directory_files(folder, mod, 'provider', res, set(PLUGIN_EXTS))) is not None:
            for p in files:
                _X2192(res, cf(mod)).append(p)
                res['plugins'].setdefault(ncf(p), {'name': p.name, 'path': p, 'provider': mod})
            for p in _directory_files(folder / 'SKSE/Plugins', mod, 'skse', res, {'.dll', '.bin'}) or []:
                ap(_X2193(res, ncf(p)), mod, p)
            if _X2194(mod):
                res['installed'][cf(mod)] = _installed_versions(folder, errors)
    return res

def _winner_unknown(inventory, mod, name, skse=False):
    rank = _X2195(inventory, mod)
    scopes = {'provider', 'skse'} if skse else {'provider'}
    fscopes = {'skse_file'} if skse else {'provider_file'}
    return any((_X2196(inventory, e['mod'], -1) < rank and (_X2197(e, scopes) or (_X2197(e, fscopes) and cfeq(e['name'],
        name))) for e in inventory['unreadable']))

def _read_log(ctx, runtime, unreadable):
    res = {**_X2198(), 'path': str((path := ctx.ini / 'SKSE/skse64.log'))}
    try:
        text = _X217(path)
        res['mtime'] = fmtime(path)
    except FileNotFoundError:
        return res
    except OSError as exc:
        return {**res, **_unreadable(unreadable, '<profile evidence>', path, exc)}
    if (launches := list(_QR109.finditer(text))):
        text = text[last(launches).start():]
    current = None
    lines = text.splitlines()
    packed = _QR110.search((first := lines[0] if lines else ''))
    dotted = _QR111.search(text)
    _X2199(res, first if packed else dotted[0] if dotted else '', bool(runtime and (i16(packed[1]) == runtime[0] << 24 | runtime[1] << 16 | runtime[2] << 4 | runtime[3] if packed else dotted and _version4(dotted[1]) == runtime)))
    for line in lines:
        if (chk := _QR112.search(line)):
            current = _X4177(chk)
        named = _X4177(plug) if (plug := _QR113.search(line)) else None
        if ((loaded := 'loaded correctly' in cf(line)) or rx_b(_QR114, line.replace(named, '', 1) if named else line)) and (named or current):
            _X2201(res, {'plugin_path': named or current, 'status': 'LOADED' if loaded else 'REJECTED', 'line': line.strip()})
        if not chk:
            current = None
    return res

_VS_KEY = b'V\x00S\x00_\x00V\x00E\x00R\x00S\x00I\x00O\x00N\x00_\x00I\x00N\x00F\x00O\x00\x00\x00'

def dll_file_version(path):
    try:
        if (_X2203(path) or (data := rbytes(path))[:2] != b'MZ' or data[(pe := _X470(data)):pe + 4] != b'PE\x00\x00'
            or not (d_off := g0({523: 112, 267: 96}, u16(data, (opt := pe + 24)))) or (opt_size := u16(data, pe + 20)) < d_off + 24):
            return ''
        rrva, rsz = _up('<II', data, opt + d_off + 16)
        if not (rrva and rsz):
            return ''
        from modops_stability import _rva_location
        base = _rva_location(data, rrva, (secs := [(v, e, r, rs) for e, v, rs, r in (_up('<IIII', data, opt + opt_size + i * 40 + 8)
            for i in range(u16(data, pe + 6)))]), (align := u32(data, opt + 60)))

        def entries(rel):
            _X2204(rel + 16 > rsz or rel + 16 + (n := sum(_up('<HH', data, base + rel + 12))) * 8 > rsz)
            return [_up('<II', data, base + rel + 16 + i * 8) for i in range(n)]
        for root in (t for i, t in entries(0) if i == 16 and t & 2147483648):
            for _, nt in entries(root & 2147483647):
                for _, leaf in entries(nt & 2147483647) if nt & 2147483648 else ():
                    if leaf & 2147483648 or leaf + 16 > rsz:
                        continue
                    rva, sz = _up('<II', data, base + leaf)
                    if _X2205((blk := data[(off := _rva_location(data, rva, secs, align)):off + sz])) or blk[6:38] != _VS_KEY:
                        continue
                    length, vsz, kind = _up('<HHH', blk)
                    if kind == 0 and vsz >= 52 and 92 <= length <= len(blk) and _X2206(blk) == 4277077181:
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
    for key, providers in _X2207(inventory):
        if _X2208(key):
            continue
        winner = None if (uncertain := _winner_unknown(inventory, (p0 := providers[0])[0], key, True)) else p0[0]
        if _X145(providers):
            _X2209(duplicates, p0[1].name, _X522(providers), winner)
        for index, (mod, dll) in enumerate(providers):
            evidence = header = None
            file_version = ''
            effective = index == 0 and not uncertain
            try:
                obs = dll.stat()
                file_version = dll_file_version(dll)
                header = parser(dll) if parser else parse_skse_version(dll, runtime=runtime)
                status = header.get('status', 'HEADER_OK' if _X2210(header) else 'UNKNOWN')
                reason = _X1921(header) or ''
                if status == 'UNREADABLE':
                    _unreadable(unreadable, mod, dll, PermissionError(reason), 'skse_file')
                else:
                    if effective and log['runtime_matches'] and _X2211(log, max(obs.st_mtime, obs.st_ctime, _X4178(obs))
                        if mod in _QT40 else max(obs.st_mtime, _try(0, fmtime, _X3095(ctx, mod)))):
                        dcands = {_X2212(dll), f'skse/plugins/{(db := ncf(dll))}', f'data/skse/plugins/{db}',
                            *([_X2212(_X4179(ctx, dll.name))] if ctx.game else ())}
                        if (matching := [e for e in log['events'] if ncf(PureWindowsPath((lp := e['plugin_path']))) == db
                            and ('/' not in (nm := _X4180(lp)) or nm in dcands)]):
                            decisive = [e for e in matching if nrx(_QR115, e['line'])]
                            evidence = last(decisive) if (absent := _X2213(header)) and decisive else last(matching)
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
            _X2214(records, 'skse_dll',
                dll.name, mod, (ds := str(dll)), ds, header.get('name', dll.stem), status, effective, winner, reason, header, evidence, status in _QT1064,
                file_version)
    return mk('runtime dlls duplicates log unreadable unreadable_mods', observed, records, duplicates, log, unreadable,
        sorted({e['mod'] for e in unreadable if _X2194(e['mod'])}))

def _plugin_header(path):
    return mkd('flags masters form_version record_form_version', (tes4 := _tes4(path))['flags'], tes4['masters'], _X4911(fv) if (fv := tes4['version']) is not None and _X2215(fv) else None, tes4['record_form_version'])

def _installed_versions(folder, unreadable):
    res = []
    if (text := _text((receipt := (folder / '.modops-install.json')), unreadable, folder.name)):
        try:
            if is_dict((rec := _jl(text))) and _X146(rec):
                _X2217(res, 'install_receipt', _X4181(rec), str(receipt))
        except ValueError:
            pass
    if (text := _text((meta := (folder / 'meta.ini')), unreadable, folder.name)):
        cp = _CfgParser(interpolation=None, strict=False)
        try:
            cp.read_string(text)
            if (val := _X4657(cp)):
                _X2217(res, 'meta.ini', val, str(meta))
        except (ValueError, _CfgErr):
            pass
    return res

def _drift(row):
    present = [(s, str(v)) for s, v in (('catalogue.version', row['catalogue_version']),
        *(_X2219(v) for v in _X2220(row['installed_versions']))) if v]
    return [] if _X29({m_tup(int, _X27(_rsub('(?:\\.0+)+$', '', m[1]))) if (m := _QR118.fullmatch((sv := scf(v)))) else sv
        for _, v in present}) else [{'source': s, 'version': v} for s, v in present]

def _fixed_file_version(value):
    return _version4(value) if is_text(value) and _QR120.fullmatch(value) else None

def compat(ctx, entries=None, *, fix=False, snapshot_fn=None, write_reports=True, payload=None):
    unreadable = (inventory := _inventory(ctx))['unreadable']
    if entries is None:
        entries = _X218(_jl(t) if (t := _text(ctx.catalogue, unreadable)) else {})
    selected = {cfn(e): e for e in entries if _X46(e)}
    profile = inventory['profile']
    enabled = [n for n, on in profile if on]
    priority = {cf(n): i for i, (n, _) in enumerate(profile)}
    enabled_keys = cfs(enabled)
    for name in enabled:
        selected.setdefault(cf(name), {'name': name, 'kind': 'uncatalogued'})
    intentional_overrides, unexpected_duplicates, mods, eligible, launch_blockers = _X2221()
    for dup in (dll_report := inspect_dlls(ctx, inventory=inventory))['duplicates']:
        allowed = cfs(lflt(is_text, _X2223(wentry))) if (wentry := cg(selected, winner)
            if is_text((winner := _X2222(dup))) else None) else set()
        losers = [n for n in dup['providers'] if n != winner]
        rows = [a for a in dll_report['dlls'] if cfeq(a['dll'], dup['dll'])]
        if (wentry and losers and cfs(losers) <= allowed
            and (loaded := nx((i for i in rows if _X473(i, winner) and i['effective'] and _X2224(i))))
            and (wver := _fixed_file_version(_X2225(loaded))) is not None
            and leq((lvers := [_fixed_file_version(_X2225(i)) for i in rows if _X2226(i, losers)]), len(losers))
            and all((v is not None and wver >= v for v in lvers))):
            intentional_overrides.append({**dup, 'reason': 'declared update overrides base dependency', 'winner_file_version': loaded['file_version']})
        else:
            unexpected_duplicates.append(dup)
    dll_report['duplicates'] = unexpected_duplicates
    observed, runtime = _runtime(ctx, unreadable)
    by_mod = defaultdict(list)
    for a in dll_report['dlls']:
        vapp(by_mod, _X686(a), a)
    implicit = list(_modops().BASE_MASTERS)
    if ctx.game:
        data_names = smap(ncf, _X2227(inventory))
        for line in _text(_X2228(ctx), unreadable).splitlines():
            if (name := line.strip()) and nsw(name, _QT119):
                if cfin(name, data_names):
                    implicit.append(name)
                else:
                    for e in tuple(unreadable):
                        if _X2229(e) and (_X2230(e)
                            or (_X2231(e) and cfeq(e['name'], name))):
                            _unreadable(unreadable, '<profile evidence>', _X319(e), PermissionError(e['error']))
        implicit = uniq(map(cf, implicit))
    active = cfs((active_names := implicit + [l[1:].strip() for l in _text(_X1271(ctx), unreadable).splitlines()
        if _X23(l) and l[1:].strip()]))
    order = _ranks(implicit + cf_excl([l.strip() for l in _text(_X1272(ctx), unreadable).splitlines()
        if l.strip() and _X292(l)] or active_names, cfs(implicit)))
    unresolved = _X2232(unreadable)
    from modops_stability import scan_formids
    for key, item in (visible := inventory['plugins']).items():
        art = _X2233(_X4182(), (pp := item['path']).name, str(pp), key in active)
        try:
            pp.stat()
            art.update((info := _plugin_header(pp)))
            if _X2234(art):
                _X2235(art)
            else:
                act_m = cf_keep((ms := info['masters']), active)
                _X2236(art, (missing := [m for m in ms if cfnin(m, active) or (cfnin(m, visible) and not unresolved)]),
                    (late := [m for m in act_m if cfin(m, visible) and order.get(cf(m), len(order)) >= order.get(key, -1)]),
                    (unverified := cf_excl(act_m, visible) if unresolved else []))
                known_ver = (ver := info['form_version']) is not None and runtime is not None
                problems = [msg for cond, msg in (
                    (missing, 'missing active masters: ' + jc(missing)),
                    (late, 'masters must load earlier: ' + jc(late)),
                    (key not in order, 'active plugin absent from loadorder.txt'),
                    (known_ver and (ver <= 0 or ver > (1.71 if runtime >= _QT39 else 1.7)), 'TES4 HEDR %s unsupported by installed runtime' % ver),
                ) if cond]
                art['light'] = _X2237(pp) or bool(info['flags'] & 512)
                if art['light']:
                    _X2238(art, (sc := scan_formids(pp))['new_records'],
                        (lower := 0 if known_ver and runtime >= _QT39 and ver >= 1.71 else 2048))
                    if _X2239(sc, 4096 - lower) or any((not lower <= n <= 4095 for n in sc['new_ids'])):
                        problems.append('ESL new FormIDs exceed runtime/header light-plugin limits')
                _X2240(art, 'PLUGIN_BAD' if problems else 'UNKNOWN' if unverified or not known_ver else 'PLUGIN_OK',
                    _X1126(problems) if problems else 'master provider unreadable: ' + jc(unverified) if unverified
                    else 'masters/order and TES4/ESL checked' if known_ver else 'TES4 HEDR/runtime unavailable')
        except PermissionError as exc:
            _X2241(art, 'UNREADABLE', _err(exc), str(exc))
            _unreadable(unreadable, item['provider'], pp, exc, 'provider_file')
        except READ_ERRORS as exc:
            if (mm := art['missing_masters']):
                _X2240(art, 'PLUGIN_BAD', 'missing active masters: {}; {}'.format(jc(mm), exc))
            else:
                art['reason'] = str(exc)
        if _X2242(art) and _winner_unknown(inventory, item['provider'], key):
            _X2243(art)
        vapp(by_mod, _X2244(item), art)
    skse_files = inventory['skse']
    addr_name = 'versionlib-{}.bin'.format(_X4183(map(str, runtime))) if runtime else ''
    address = _X2245('kind name status path winner reason', addr_name or 'unknown runtime',
        'UNKNOWN' if (addr_unc := _winner_unknown(inventory, a0[0], addr_name, True)
            if (a0 := addr_win[0] if (addr_win := gl(skse_files, addr_name)) else None) else _X4184(unreadable))
        or not runtime else 'PRESENT' if a0 else 'MISSING', _X4185(a0) if a0 else None,
        a0[0] if a0 and not addr_unc else None,
        'provider unreadable; runtime database unverified' if addr_unc else 'winning runtime database present' if a0 else 'runtime database not found')
    installed = {k: gl(inventory['installed'], k) if k in enabled_keys else _installed_versions(ent_dir(ctx, e), unreadable)
        for k, e in selected.items()}
    for error in unreadable:
        vapp(by_mod, _X686(error), error)
    al_mods = {cf(m) for n, provs in skse_files.items() if _X2246(n) for m, _ in provs}

    def live(a):
        return _X2247(a) and _X2248(a)

    def aname(a):
        return a.get('dll', a.get('name', a['kind']))
    for key, entry in selected.items():
        en = key in enabled_keys
        bm = by_mod[key]
        for p in _X2192(inventory, key):
            if (winner := visible.get(ncf(p))) and _X2249(winner, p):
                bm.append(_X2250(_X4186(), p.name, str(p), winner['provider']))
        if en:
            for name in _X101(entry):
                if cfin(name, active) and cfnin(name, visible):
                    bm.append({**_X2251(), 'name': name})
            if (key in al_mods or 'address library' in key
                or any((_X2252(a) and a['effective'] and _X2253(a) for a in bm))):
                bm.append(dict(address))
        artifacts = bm + by_mod['<profile evidence>']
        verdict, reason = (
            ('UNVERIFIED_UNREADABLE', _X1126(dict.fromkeys(_X4187(denied)))) if (denied := _X2254(artifacts))
            else ('DOES_NOT_FIT', _X1126(('{}: {}'.format(aname(a), a['reason']) for a in bad)))
            if (bad := [a for a in artifacts if live(a) and _X2255(a)])
            else _QT1065 if not en or ent_dir(ctx, entry) not in inventory['folders']
            else _QT1066 if not artifacts
            else ('FITS_UNVERIFIED', _X4188(_X4450(uncertain)) or 'all artifacts shadowed')
            if (uncertain := [a for a in artifacts if _X2256(a) or (_X2247(a) and _X2257(a))])
            or nany((_X2247(a) for a in artifacts)) else _QT1067
        )
        row = mk('name source_kind catalogue_version catalogue_file_version installed_versions artifacts priority enabled verdict reason',
            entry['name'], _X2258(entry), _X129(entry), _X2259(entry), installed[key], artifacts, priority.get(key),
            en, verdict, reason)
        row['version_drift'] = _drift(row)
        mods.append(row)
    mods.sort(key=lambda r: (_X2260(r), _X1760(r['priority']), cfn(r)))
    for row in mods:
        if row['enabled']:
            rn, arts = _X2261(row)
            if _X1535(row) and any((live(a) and (_X2262(a) or _X2263(a)) for a in arts)):
                eligible.append(rn)
            marked = {cfk(_X4451(n), -1) for n in lflt(is_text, _X2264(cv(selected, rn)))}
            for a in arts:
                if (blk := (_X47(a), _X2266(a)) if _X2265(a) and live(a)
                    else ((ad, 'catalogue marks this DLL runtime-incompatible (RUNTIME_INCOMPATIBLE_DLL)' if im else 'RUNTIME_INCOMPATIBLE_DLL: ' + a['reason'])
                        if _X1851(a) and _X1852(a)
                        and ((im := cfin((ad := a['dll']), marked)) or _X2267(a)) else None)):
                    ap_d(launch_blockers, 'mod plugin reason', rn, *blk)
    result = _X2268(
        'schema runtime profile mods counts duplicates intentional_dll_overrides launch_blockers dll_status_counts log address_library '
        'unreadable unreadable_count would_disable disabled snapshot external_artifacts', observed, ctx.profile, mods, {s: _X4190(mods, s) for s in _QT124}, dll_report['duplicates'],
        intentional_overrides, launch_blockers, dict(Counter((a['status'] for a in dll_report['dlls'] if a['effective']))), dll_report['log'],
        address, unreadable, len(unreadable), eligible, [], None, [a for k in _QT1068 for a in by_mod[k]],
    )
    if payload is not None:
        result['payload'] = payload
    if fix and eligible:
        _X2269(result, disable_mods(ctx, eligible, snapshot_fn=snapshot_fn), eligible)
    if write_reports:
        for name in _QT34:
            try:
                if _X588(name):
                    _modops().write_json(pf(ctx, name), result)
                else:
                    lines = [
                        _COMPAT_MD_HDR.format(ctx.profile, compat_summary(result)),
                        *('| ' + _X2270((_X4727(_X4504(v)) for v in (
                            *_X4192(r), '%s / %s' % _X4193(r),
                            _X1126(('%s=%s' % _X2219(v) for v in r['installed_versions'])) or 'unknown',
                            _X1126(('{}: {}'.format(aname(a), a['status']) + ('' if _X2247(a) else ' (shadowed)')
                                + (' [file %s]' % a['file_version'] if _X2225(a) else '') for a in r['artifacts'])),
                            '%s: %s' % _X4194(r) + ('; VERSION_DRIFT' if r['version_drift'] else ''),
                        ))) + ' |' for r in mods),
                    ]
                    if unexpected_duplicates:
                        lines += ['\n## Duplicate DLL providers\n',
                            *('- {}: winner {}; providers {}'.format(*_X2271(d), _X2272(d)) for d in unexpected_duplicates)]
                    if result['disabled']:
                        lines.append('\nQuarantined: ' + _X1536(result))
                    _modops().write_text(pf(ctx, name), jnl(lines))
            except PermissionError as exc:
                _X2273(result, str(exc))
                pfm('[compat] UNREADABLE report destination {}: {}', name, exc)
    return result
SEVERITY_ORDER = _VT['severity_order']
DEGRADED_SUFFIXES = _X2274(_VT)
CONFIG_DIR = REPO_ROOT / 'config'

def _allowed_texture_references():
    _X2275(ndict((data := read_json(CONFIG_DIR / 'texture-qa-allowlist.json'))) or _X4195(data)
        or _X2551(data))
    allowed = {}
    for item in data['entries']:
        _X2276(ndict(item) or set(item) != {'mod', 'mesh', 'texture', 'reason'} or any((ntext(item[k]) or not vstrip(item, k) for k in _QT301)))
        _X2277(_X2338((key := tuple((slcf(item[k]) for k in _QT33)))[1]) or _X4196(key[1]) or _X3663(key[2]) or _X2278(key[2]) or any((p in _QT1069 for rel in key[1:] for p in sp_s(rel))) or key in allowed)
        allowed[key] = item['reason']
    return allowed

def _texture_info(value):
    if _X2278((raw := _X4728(_X96(value) if is_by(value) else str(value)))) or '\x00' in raw or _X2279(raw):
        return
    parts = sp_s(raw)
    tails = [i + 1 for i, p in enumerate(parts[:-1]) if p == 'data' and _X2280(parts, i + 1)]
    textures = [i for i, p in enumerate(parts) if p == 'textures']
    idx = tails or textures
    abs_m = _QR128.match(raw)
    if not idx and abs_m:
        return
    comps = sp_s((path := _X932(parts[last(idx):]) if idx else 'textures/' + _X346(raw)))
    return None if _X2281(path) or _X98(comps) or _X2282(comps) or _X2283(comps) or any((ord(c) < 32
        or c == '�' for c in path)) else (path, bool(abs_m or amap(_QR129.fullmatch, parts) or tails or (textures and _X2284(textures, -1))))

def texture_slots(raw):
    found = {}
    if b'BSShaderTextureSet' in raw:
        table_no = 0
        for match in _X2285(b'[\\x01-\\x10]\\x00\\x00\\x00', raw):
            offset = match.end()
            slots = []
            for idx in range(raw[match.start()]):
                if llt(raw, offset + 4) or (length := _u32(raw, offset)) > 512 or llt(raw, offset + 4 + length):
                    break
                offset += 4 + length
                if length:
                    if (info := _texture_info(raw[offset - length:offset].rstrip(b'\x00'))) is None:
                        break
                    _X2286(slots, info[0], idx, 'NISTRING', table_no, info[1])
            else:
                for item in slots:
                    if (prev := found.get(item['path'])) is None or (_X2287(item) and _X2288(prev)):
                        found[item['path']] = item
                table_no += bool(slots)
    folded = raw.lower()
    end = 0
    while (dot := folded.find(b'.dds', end)) >= 0:
        terminated = lgt(raw, (end := (dot + 4))) and _X2289(raw, end)
        for length in _X2290(_X4198(end - 4), -1):
            if (_u32(raw, (start := end - length) - 4) not in (length, length + terminated)
                or (b'/' not in (cand := raw[start:end]) and b'\\' not in cand or any((c < 32 or c == 127 for c in cand)))
                or (info := _texture_info(cand)) is None):
                continue
            if (p := info[0]) not in found:
                found[p] = mkd('path slot method absolute', p, None, 'LENGTH_PREFIXED', info[1])
            elif info[1]:
                found[p]['absolute'] = True
            break
    return _X2291(found)
NO_MODELS = frozenset(map(enc_u, _VT['no_models']))

def _model_key(name):
    return _QR9051.sub('.nif', _X346(last(_X4729(_rsub('[\\\\/]+', '/', name)))))

def named_models(plugins, configs=()):
    found = set()
    grass = []
    sown = set()

    def collect(data, stop=b'\\x00', into=found.add):
        for m in _QT31.finditer(data):
            into(_model_key(_X96(last(_rsplit(stop, data[_X1010(m.start() - 260):m.start()]))) + '.nif'))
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
                                (collect(body, into=lambda key, fk=_fref(names, fid): ap(grass, fk, key)) if label == b'GRAS' else
                                    sown.update((_fref(names, u32(ref)) for _, ref in iter_subrecords(body, wanted={b'GNAM'}))))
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
    van = tuple(_X2292(_VT))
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
                        raw = _rsub('^\\./', '', _rsub('(?:/\\.)+/', '/', _X2293(_QR9055.sub('/',
                            _X4735(pay.split(b'\x00', 1))))))
                        if _X2294(raw):
                            raw = raw[5:]
                        if _X2295(raw):
                            cur[tag] = (ow, pn, raw if _X2296(raw) else 'meshes/' + raw)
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
    return None if vno(memo, mkey) or _X2297(m, memo[mkey]) else 'FACEGEN_NOT_LOADED'

def _budget(ctx, explicit):
    if (val := nn(explicit, _X2298(ctx))) is None:
        val = read_json_dict(Path(env('MODOPS_LOCAL_SETTINGS', _modops().ROOT / 'config/local-settings.json'))).get('textures_budget_seconds',
            DEFAULT_BUDGET_SECONDS)
    _X2299(type(val) not in _T_IF or not 0 <= val <= 3600)
    return float(val)

def _walk_files(folder, *, clock, deadline):
    paths = []
    uncertain = []

    def bad(p, r='LINK_UNVERIFIED'):
        _X2300(uncertain, p, r)
    if is_link(folder):
        bad(str(folder))
        return (paths, uncertain, False)
    stack = [(folder, '')] if isd(folder) else []
    while stack:
        if clock() >= deadline:
            return (paths, uncertain, True)
        cur, prefix = stack.pop()
        try:
            with _X1105(cur) as it:
                entries = sk(it, ncf)
        except OSError as exc:
            bad(str(exc.filename or cur), 'DIRECTORY_UNREADABLE')
            continue
        dirs = []
        files = []
        for e in entries:
            (bad(e.path) if (lnk := e.is_symlink() or (_X4806(e) and e.is_junction())) and isd(e) else
                dirs.append(e) if not lnk and isd_ns(e) else
                ap(files, e, lnk))
        for e, lnk in files:
            if clock() >= deadline:
                return (paths, uncertain, True)
            bad(e.path) if lnk else ap(paths, prefix + ncf(e), p_ent(e))
        stack.extend(((p_ent(e), prefix + ncf(e) + '/') for e in reversed(dirs)))
    return (paths, uncertain, False)

def _vfs_fingerprint(sources, order, enabled_plugins):
    h = _h256(enc_u(_jd([PARSER_VERSION, list(order), (sorted(enabled_plugins) if _X2301(enabled_plugins) else list(enabled_plugins))], separators=_QT133)))
    dl = mono() + 30.0
    try:
        for label, folder in sources:
            if _rdir(folder):
                items, errs, to = _walk_files(folder, clock=mono, deadline=dl)
                if errs or to:
                    return
                parts = ['\n', label]
                for r, fp in sorted(((slcf(r), fp) for r, fp in items)):
                    if mono() > dl:
                        return
                    parts.append('\0{}:{}:{}'.format(r, (st := fp.stat()).st_size, st.st_mtime_ns))
                h.update(_X2302(parts))
    except OSError:
        return
    return h.hexdigest()

def _nif_header_ok(raw):
    if not (raw and any(raw[:16])): return False
    if nsw(raw, _NIF_MAGICS): return True
    if (nl := raw.find(b'\n', 0, 128)) < 0 or (pos := nl + 1) + 13 > (n := len(raw)): return False
    ver, endian, uver, nblk = _up('<IBII', raw, pos)
    if not 0 < nblk <= 1000000: return False
    if not (ver >= 335675399 and uver >= 11 and endian == 1): return True
    if (pos := pos + 17) > n: return False
    for _ in range(4 if _u32(raw, pos - 4) == 130 else 3):
        if pos >= n or (pos := pos + 1 + raw[pos]) > n: return False
    if pos + 2 > n: return False
    nbt, pos = u16(raw, pos), pos + 2
    for _ in range(nbt):
        if pos + 4 > n or (sl := _u32(raw, pos)) > 1024 or (pos := pos + 4 + sl) > n: return False
    return (pos := pos + 2 * nblk) + 4 * nblk <= n and pos + 4 * nblk + sum(_up('<%sI' % nblk, raw, pos)) <= n

def _pack_tex_slots(rows):
    return [(r['path'], _X2303(r), _X2304(r), r.get('texture_set', -1), _X2305(r)) for r in rows]

def _unpack_tex_slots(rows):
    return [{'path': p, 'slot': sl_, 'method': 'NISTRING' if m else 'LENGTH_PREFIXED',
        **({'texture_set': ts} if ts >= 0 else {}), 'absolute': bool(ab)} for p, sl_, m, ts, ab in rows]

def texture_qa(ctx, entries, *, budget_seconds=None, changed_mods=(), progress_every=5000, clock=None, cache_path=None, skip_if_unchanged=False):
    allowed_refs = _allowed_texture_references()
    deadline = (start_time := (now := clock or mono)()) + (budget := _budget(ctx, budget_seconds))
    _X2306(_X48(ctx) is None)
    selected = by_cfn((live := [e for e in entries if is_dict(e) and _X46(e)]))
    if (rows := profile_mods((profile := pf(ctx)))):
        order = [_X1263(selected, cf(n)) for n, en in rows if en and cfin(n, selected)]
        seen = {cf(n) for n, _ in rows}
        order.extend((e['name'] for e in live if cfnin(e['name'], seen)))
    else:
        order = _X93(sk(selected.values(), lambda x: (-_X58(x), cfn(x))))
    _X2307(lne(cfs(order), len(order)))
    priority = _ranks(order)
    changed = cfs(map(str, changed_mods))
    if isf((plugins := profile / 'plugins.txt')):
        try:
            raw_plugins = read_plugin_list(plugins, active_only=True)
        except _E_OU as exc:
            raise ValueError('active plugin list unreadable: ' + ename(exc)) from exc
    else:
        raw_plugins = [p for e in live for p in _X82(e)]
    enabled_plugins = cfs(raw_plugins)
    def_c = profile / 'modops-textures-cache.json'
    explicit_c = cache_path is not None
    cache_file = Path(cache_path) if explicit_c else (cache_path := def_c) if isinstance(ctx, _modops().Context) and _X358(ctx) else def_c
    sidecar = _X2308(ctx) if (use_mo2_c := _X134(ctx) is not None and (not explicit_c or cache_file == def_c)) else _X2309(cache_file)
    chdr = (TEXTURE_CACHE_SCHEMA, PARSER_VERSION)
    (cached, by_sha, cache_dirty, face_ids, archive_owner, loose, winners, source_meshes, archives, uncertain, plugin_files, plugin_owner, configs,
        named) = _X2310()
    pl_ = read_json_dict(cache_file)
    def _load_marshal(mp_file):
        if is_seq((rm := _try(None, lambda: _mloads(_zdec(rbytes(mp_file))), err=(*_E_OVT, EOFError, _zerr)))) and _X462(rm) and rm[:2] == chdr and _X2311(rm):
            for dst, src_d in ((cached, rm[2]), *((by_sha, rm[3]) for _ in (0,) if _X602(rm) and _X2312(rm))):
                dst.update({k: (_unpack_tex_slots(v[0]), _X1723(v)) if is_tup(v) and _X286(v) else (_unpack_tex_slots(v), True) for k, v in src_d.items()})
    if _X2314(pl_) == chdr:
        if _X2315(pl_):
            _load_marshal(sidecar)
        elif _X2316(pl_):
            cached.update({k: (v, True) if is_list(v) and (not v or _X2317(v)) else (v[0], _X1723(v)) for k, v in _X2318(pl_) if is_list(v)})
            if _X2319(pl_):
                by_sha.update({k: (v[0], _X1723(v)) for k, v in _X2320(pl_) if is_list(v) and _X286(v)})
    elif use_mo2_c and not pl_ and isf(sidecar):
        _load_marshal(sidecar)
    updated_cache, updated_sha, used_cache_keys, used_sha_keys = dict(cached), dict(by_sha), set(), set()
    archive_problems = (result := {**_jl(_TEX_REPORT_INIT), 'limit_seconds': budget})['archive_unverified']

    def timeout_result():
        _X2321(result, 'PARTIAL_TIME_LIMIT', list(order), g_sec(now, start_time))
        return result
    mod_root = mp(ctx)
    sources = [('GAME_DATA', _X1464(ctx)), *((n, mod_root / n) for n in reversed(order)), ('OVERWRITE', _ow(ctx))]
    vfs_fp = _vfs_fingerprint(sources, order, enabled_plugins) if skip_if_unchanged or cache_path is not None else None
    if skip_if_unchanged and vfs_fp and _X2322(pl_, vfs_fp) and _X2323(pl_) and _X1860(purple_gate((rep_c := _X4199(pl_)))):
        return _X2324(rep_c, 'VFS_UNCHANGED', vfs_fp, g_sec(now, start_time))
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
            if _X2325(rel, _QT28):
                configs[rel] = file
            if ew(_QT26):
                loose[rel] = label
                if is_gd:
                    vanilla.add(rel)
            if not is_gd and _X2326(rel):
                push(source_meshes, rel, label)
                result['loser_count'] += rel in winners
                winners[rel] = (label, file)
        if timed_out:
            return timeout_result()
    result['winner_count'] = len(winners)

    def generated_owner(name):
        return _X2328(e) if (e := cg(selected, name)) is not None and 'generated_output' in e else any_in(_QT27, cf(name))
    eff_order = effective_load_order(uniq(imp + raw_plugins), {k: {'path': p} for k, p in plugin_files.items()}, implicit=imp)
    p_stems = [(stcf(p), i) for i, p in enumerate(eff_order)]
    archive_resources = set()
    ext_archive_resources = set()
    for label, archive in sk(archives.values(), _X466):
        if now() >= deadline:
            return timeout_result()
        if _X2329(archive):
            _X4200(archive_problems, str(archive))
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
                        if (rel := _X4458(member)).endswith(_QT26):
                            archive_resources.add(rel)
                            if not_gen:
                                ext_archive_resources.add(rel)
                            if _X2295(rel) and (rel not in archive_owner or bsa_score > archive_owner[rel][0]):
                                archive_owner[rel] = (bsa_score, label)
                            if is_gd:
                                vanilla.add(rel)
                except _E_OV as exc:
                    _X2300(archive_problems, str(archive), _err(exc))
    archive_problems.extend(uncertain)

    ext_tex_folders = {_X105(r)[0] for r in (*ext_archive_resources, *(r for r, nm in loose.items() if not generated_owner(nm))) if _X693(r)}
    ordered = sk(winners.items(), lambda it: (0 if cfin((ow := _X372(it)), changed) else 1, -1 if ow == 'OVERWRITE' else priority.get(cf(ow), 1073741824),
        it[0]))

    def _valid_slots(val):
        return is_list(val) and all((is_dict(r) and _X2331(r) and _X2332(r) for r in val))

    def _scan_nif(item):
        mesh, (owner, file) = item
        try:
            if (st := file.stat()).st_size > MAX_NIF_SIZE:
                return (mesh, owner, None, None, None, ValueError('NIF_EXCEEDS_32_MIB'))
            if (hit := cached.get((ckey := _jd([PARSER_VERSION, mesh, cf(owner), *_X4925()(st)], separators=_QT133)))) is not None and _valid_slots(hit[0]):
                return (mesh, owner, ckey, None, (hit[0], hit[1], True, False), None)
            skey = sha256_bytes((raw := rbytes(file)))
            if (hit2 := by_sha.get(skey)) is not None and _valid_slots(hit2[0]):
                return (mesh, owner, ckey, skey, (hit2[0], hit2[1], True, True), None)
            return (mesh, owner, ckey, skey, (texture_slots(raw), _nif_header_ok(raw), False, True), None)
        except _E_OV as exc:
            return (mesh, owner, None, None, None, exc)
    entry_names = {e['name'] for e in entries if is_dict(e)}
    step = 512 if (threaded := clock is None and _X2333(ordered)) else 1
    with concurrent.futures.ThreadPoolExecutor(max_workers=_X976((_X4201() or 4) * 2)) as pool:
        for start in range(0, len(ordered), step):
            if now() >= deadline:
                _X2334(result, 'PARTIAL_TIME_LIMIT', sorted({nm for _, (nm, _) in ordered[start:] if nm != 'OVERWRITE'}))
                break
            for mesh, owner, ckey, skey, payload_item, exc in (pool.map if threaded else map)(_scan_nif, ordered[start:start + step]):
                result['scanned_meshes'] = (sm := result['scanned_meshes'] + 1)
                if progress_every and sm % progress_every == 0:
                    _pfm('[textures] scanned {} winning meshes', sm)
                ow_k = cf(owner)
                is_van = mesh in vanilla
                upstream_loose = _X145((ochain := gseq(source_meshes, mesh)))
                upstream = (ochain[-2] if upstream_loose else (archive_owner[mesh][1] if mesh in archive_owner else None)) if 'pgpatcher' in ow_k else None

                def add_row(sev, textures, status=None, **extra):
                    _X2335(result, {**mk('status severity mesh mod source_mod textures vanilla_mesh', status or sev, sev, mesh, owner, upstream,
                        textures, mesh if is_van else None), **{k: v for k, v in extra.items() if v}})
                    result[sev.lower() + '_count'] += 1
                    if status:
                        result['missing_count'] += 1
                if exc is not None:
                    add_row('UNVERIFIED', [], reason=_err(exc))
                else:
                    details, nif_ok, is_hit, l1_dirty = payload_item
                    used_cache_keys.add(ckey)
                    if skey:
                        used_sha_keys.add(skey)
                    result['cache_hits' if is_hit else 'cache_misses'] += 1
                    if l1_dirty:
                        updated_cache[ckey] = (details, nif_ok)
                        if skey:
                            updated_sha[skey] = (details, nif_ok)
                        cache_dirty = True
                    if not nif_ok:
                        result['nif_corrupt_count'] += 1
                        add_row('UNVERIFIED', [], status='NIF_CORRUPT', reason='NIF_CORRUPT', nif_corrupt=True)
                    missing = []
                    for item in details:
                        if (ip := item['path']) not in loose and ip not in archive_resources:
                            if (reason := nx((allowed_refs[key] for who in (owner, upstream) if who and (key := (cf(who), cf(mesh), cf(ip))) in allowed_refs
                                and (who == owner or not upstream_loose or _X2336(lambda w=who, t=ip: fsz((m := mod_root.joinpath(w, mesh))) <= MAX_NIF_SIZE
                                    and _X4202(texture_slots(rbytes(m)), t), _E_OV))))) is None:
                                missing.append(item)
                            else:
                                add_row('ALLOWED', [ip], reason=reason)
                    if missing:
                        mpaths = sorted(_X2337(missing))
                        if archive_problems:
                            add_row('UNVERIFIED', mpaths, reason='ARCHIVE_OR_PATH_UNVERIFIED')
                        else:
                            unreach = (
                                'OUTSIDE_GAME_MESHES' if _X2338(mesh)
                                else nx((code for tok, code, pfx in _UNREACH_RULES if (mesh.startswith(tok) if pfx else tok in mesh)))
                                or ('CREATION_CLUB_NOT_ACTIVE' if (cm := _QR130.search(mesh))
                                    and nany((cf_start(p, cm[1] if _X4204(cm) else 'cc' + cm[1]) for p in enabled_plugins))
                                    else _facegen_not_loaded(mesh, mod_root / owner, face_ids))
                                or ('GENERATED_REFIT_ORPHAN' if generated_owner(owner) and not (is_van or mesh in ext_archive_resources
                                    or any((cfne(s, ow_k) and not generated_owner(s) for s in ochain)))
                                    and nany((_X569(_X4206(i), ext_tex_folders) for i in missing)) else None)
                            )
                            if not unreach and not is_van and '/facegendata/' not in mesh:
                                named or named.append(named_models(plugin_files.values(), configs.values()))
                                if _X487(named) and _model_key(mesh) not in named[0]:
                                    unreach = 'NO_PLUGIN_NAMES_IT'
                            add_row((sev := 'UNREACHABLE' if unreach else 'PURPLE' if any((_X2287(i) if _X2340(i)
                                else new(last(_X4206(i))[:-4], DEGRADED_SUFFIXES) for i in missing)) else 'DEGRADED'),
                                mpaths, 'UNREACHABLE' if unreach else 'MISSING_TEXTURE',
                                texture_details=missing, method='NISTRING' if _X2341(missing) else 'LENGTH_PREFIXED',
                                unreachable_reason=unreach, note=_X1126((m for c, m in (
                                    (_X4207(missing), 'PATH_ABSOLUTE: author path normalized to Data/textures tail'),
                                    (cfin(mesh, cfs(map(str, g2(selected, ow_k, 'exclude_files', ())))), 'catalogue exclusion awaits a verified reinstall'),
                                ) if c)),
                                suggestion='exclude_files: ' + mesh if sev == 'PURPLE' and is_van and owner in entry_names else '')
    if _X2342(result) and not archive_problems:
        mm_rows = _missing_plugin_meshes(*(mm_a := (eff_order, plugin_files, plugin_owner, {r for r in (*loose, *archive_resources) if _X2295(r)})))
        result['rows'] += [_X4208('status severity mesh mod plugin source_mod textures vanilla_mesh', 'MISSING_MESH', m_rel, m_owner,
            m_plugin, None, []) for m_owner, m_plugin, m_rel in mm_rows]
        result['missing_mesh_count'] += len(mm_rows)
        result['missing_model_refs'] = [mk('mod plugin mesh', *r) for r in _missing_plugin_meshes(*mm_a, all_types=True)]
    result['rows'].sort(key=lambda r: (SEVERITY_ORDER.get(r['severity'], 99), _X686(r), r['mesh']))
    if vfs_fp:
        result['vfs_fingerprint'] = vfs_fp
    if cache_path is not None:
        items = updated_cache if _X2343(result) else pick_k(updated_cache, used_cache_keys)
        sha_items = updated_sha if _X2343(result) else {**by_sha, **pick_k(updated_sha, used_sha_keys)}
        if _X2344(sha_items):
            sha_items = pick_k(sha_items, used_sha_keys)
        pass_rep = _X2345(result) if vfs_fp and _X1860(purple_gate(result)) else None
        if cache_dirty or lne(items, len(cached)) or (vfs_fp and (_X2346(pl_, vfs_fp)
            or (pass_rep and not _X2323(pl_)))):
            try:
                mkdirp(cache_file)
                doc = {'schema': TEXTURE_CACHE_SCHEMA, 'parser_version': PARSER_VERSION,
                    **({'vfs_fingerprint': vfs_fp} if vfs_fp else {}), **({'cached_report': pass_rep} if pass_rep else {})}
                if use_mo2_c or lgt(items, TEXTURE_CACHE_COMPACT_THRESHOLD):
                    arb_p(sidecar, _zcmp(_mdumps((*chdr, {k: (_pack_tex_slots(rs), ok) for k, (rs, ok) in items.items()},
                        {k: (_pack_tex_slots(rs), ok) for k, (rs, ok) in sha_items.items()})), 1))
                    _X2347(doc, 'marshal', sidecar.name, len(items), {})
                else:
                    unlink_ok(sidecar)
                    doc['items'] = {k: rs if ok else [rs, ok] for k, (rs, ok) in items.items()}
                    doc['by_sha'] = {k: [rs, ok] for k, (rs, ok) in sha_items.items()}
                _modops().write_json(cache_file, doc)
                result['cache_status'] = 'UPDATED'
            except _E_OVT as exc:
                _X2348(result, 'WRITE_UNVERIFIED', _err(exc))
        else:
            result['cache_status'] = 'UNCHANGED'
    else:
        result['cache_status'] = 'READ_ONLY'
    result['elapsed_seconds'] = g_sec(now, start_time)
    return result
FORMS_IN_GROUP_LABEL = _X2349(_VT)
LAYOUTS = {enc_u(k): {enc_u(sk): sv for sk, sv in v.items()} for k, v in _X2350(_VT)}

class CompactSkip(ValueError):

    def __init__(self, reason, detail=''):
        self.reason = reason
        self.detail = detail
        super().__init__(reason + (': ' + detail if detail else ''))

def _cs(c, m, d=''):
    if c:
        raise CompactSkip(m, d)

def hedr_version(path):
    return _X2351(_tes4(path), 0)
_L2_CACHE = None

def l2_layouts():
    global _L2_CACHE
    if _L2_CACHE is not None:
        return _L2_CACHE
    import modops_conflict_patch as cp
    _L2_CACHE = (out := {enc_u(rt): {enc_u(s): sp for s, sp in vit(cp.LAYOUT, rt)} for rt, on in _X2352(cp._RULES) if on and rt in cp.LAYOUT})
    return out

def all_form_version_44(data, *, allow_zero=False):
    ok_v = _QT4082 if allow_zero else (44,)
    return (False if (meta := _try(None, _rtes4, data, err=_E_VS)) is None or ('record_form_version' in meta and _X2353(meta) not in ok_v)
        else all((u16(data, at + 20) in ok_v for at, _k, _f, _id, _e, _d in iter_records(data, len(data), meta['start']))))

def partition_dependents(dependents):
    exact = frozenset(_X2354((rc := _X4702())))
    pfxs = tuple(_X2355(rc))
    real = []
    regen = []
    for d in dependents:
        (regen if (low := cf(d)) in exact or low.startswith(pfxs) else real).append(d)
    return (real, regen)

def allocation(info, *, allow_hedr_upgrade=False):
    _cs(lne(set((ids := info['new_ids'])), len(ids)), 'DUPLICATE_NEW_FORMID')
    _cs((spill := not (is_171 := _X2356(info) >= 1.71 - 1e-05)
        and llt(excl(_X2357(), {v for v in ids if 2048 <= v <= 4095}), sum((o < 2048 or o > 4095 for o in ids))))
        and not allow_hedr_upgrade, 'FORM_VERSION_TOO_OLD_FOR_LOW_ESL_IDS')
    _cs(spill and _X2358(info), 'UNSUPPORTED_FORM_VERSION')
    min_id = 1 if (eff_171 := is_171 or spill) else 2048
    free = iter(excl(_X2357(), (reserved := {v for v in ids if min_id <= v <= 4095})) + (excl(_X2359(), reserved) if eff_171 else []))
    own_index = _X311(info)
    changed = {}
    for old in ids:
        if old < min_id or old > 4095:
            try:
                changed[own_index << 24 | old] = own_index << 24 | next(free)
            except StopIteration as exc:
                raise CompactSkip('NO_ESL_SLOTS') from exc
    _cs(not (changed or spill), 'ALREADY_ELIGIBLE')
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
        _cs(mapping is not None and _X2360(payload) in mapping, 'UNSUPPORTED_REFERENCE_LAYOUT', 'COED_AMBIGUOUS_SLOT_4')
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
        else (_X2361(0, n) if n % 4 == 0 else bad('FormID array length')) if sk == 'A'
        else (spec[2] if (_X607(spec, n) if _X501(spec) else all((0 <= o <= n - 4 for o in spec[2]))) else bad()) if sk == 'fid'
        else (tuple((at + o for at in range(0, n, s1) for o in spec[2])) if (s1 := spec[1]) > 0 and n % s1 == 0
            and all((0 <= o <= s1 - 4 for o in spec[2])) else bad()) if sk == 'arr'
        else (bad() if (offs := _X653(spec).get(n)) is None else offs) if sk == 'sized'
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
    _cs(_X507(data) or data[:4] != b'TES4', 'INVALID_TES4')
    try:
        start = _rtes4(data)['start']
    except _E_VS as exc:
        raise CompactSkip('INVALID_TES4', str(exc)) from exc
    flags = _X508((tes4 := bytearray(data[:start])))
    _pki('<I', tes4, 8, flags | ESL_FLAG if light else flags & ~ESL_FLAG)
    if hedr_version_override is not None or upgrade_hedr:
        for sub, s0, s1, _ in _sub_spans(tes4, 24, len(tes4), 'INVALID_TES4'):
            if sub == b'HEDR' and s1 - s0 >= 4:
                _pki('<f', tes4, s0, float(_X4209(hedr_version_override)))
                break
        else:
            _cs(True, 'INVALID_TES4', 'missing HEDR')
    counts = _X2362()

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
                remap(hdr, 8) if (gt := _X4210(hdr)) in FORMS_IN_GROUP_LABEL else _cs(gt not in _QT24, 'UNSUPPORTED_GROUP', str(gt))
                _pki('<I', hdr, 4, len(content) + 24)
                out += hdr + content
                counts['groups'] += 1
                at += length
                continue
            _cs((last := at + 24 + length) > end, 'BAD_RECORD', 'record size exceeds group')
            _cs(_X2363(hdr) != 44, 'UNSUPPORTED_FORM_VERSION', dec_a(kind))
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
    _cs(_X507(data), 'BAD_RECORD')
    _pki('<I', (header := bytearray(data[:(at := _rtes4(data)['start'])])), 8, _X508(header) & ~ESL_FLAG)
    out = [bytes(header)]
    while at < len(data):
        typ, n = _up('<4sI', (hdr := data[at:(_c0 := at + 24)]))
        if typ == b'GRUP':
            ap(out, b'GRUP', hdr[8:24])
            at = _c0
        else:
            ap(out, typ, hdr[8:24], _zdec(data[at + 28:_c0 + n]) if _X508(hdr) & COMPRESSED else data[_c0:_c0 + n])
            at = _c0 + n
    return out

def verify_no_high_own_formids(candidate):
    own = _X311((info := _rtes4(candidate)))
    min_id = 1 if (_X2351(info, 0)) >= 1.71 - 1e-05 else 2048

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
    with _X2364() as folder:
        (target := _X2365(folder)).write_bytes(rewritten)
        _ok, reason = eligibility((info := scan_formids(target)))
        min_id = 1 if _X2356(info) >= 1.71 - 1e-05 else 2048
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
    _X4211((reader := Cursor(data)).__dict__, VmadError)
    rn = reader.number

    def nm():
        _ve(not 0 < (sz := rn('<H')) < 200 or nall((32 <= x < 127 for x in reader.take(sz))), 'nonprintable or oversized script/property name')
    version, fmt, count = _up('<HHH', reader.take(6))
    _ve(not 1 <= version <= 6 or fmt not in _QT101 or count > MAX_SCRIPT_COUNT, 'invalid VMAD header')

    def val(k):
        reader.take(rn('<H') if k == 2 else _QT5209[k])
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
    if (seen := _mfile_key(VMAD_SCAN_VER, path)) is not None:
        with _MCACHE_LOCK:
            if (hit := _VMAD_SEEN.get(seen)) is not None:
                return dict(hit)
    report = {**_X2367(), 'plugin': path.name, 'path': str(path)}
    try:
        with _plugin_buf(path) as (mm, size, header):
            report['masters'] = header['masters']
            hedr, tes4_form = _X2368(header)
            _X2369(report, tes4_form, hedr)
            if (hedr is not None and hedr < 1.7) or tes4_form < 44:
                vapp(report, *(_QT5210 if hedr is None or hedr < 1.7 else _QT5211))
            for pos, kind, flags, formid, end, _ in iter_records(mm, size, header['start']):
                report['records'] += 1
                report['form43_records'] += _X2371(_raw_slice(mm, pos + 20, pos + 22))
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
                    _X621(report, (detail := '{} 0x{:08X} at {}: {}'.format(dec_a(kind), formid, pos, _err(exc))))
                    if isinstance(exc, VmadError):
                        _X2372(report, detail)
                    if _X2170(report['errors']):
                        break
    except READ_ERRORS as exc:
        _X621(report, f'SCAN_UNREADABLE: {_err(exc)}')
    report['status'] = 'MALFORMED' if report['errors'] else 'REVIEW' if report['review'] else 'WATCH' if report['watch'] else 'PASS'
    if seen and _X445(report):
        with _MCACHE_LOCK:
            _VMAD_SEEN[seen] = report
    return dict(report)

def _proven_vmad(result):
    return _X2373(result) and bool(_X2374(result) or any(('VmadError:' in str(m) for m in _X2375(result))))

def gate(ctx, *, fix=False, scan_one=vmad_scan_plugin, output=True, sleeper=None):
    sleeper = nn(sleeper, time.sleep)
    active, visible = profile_winners(ctx)
    if (reported := _X2376(ctx)) is None:
        reported = ctx._plugincheck_logged = set()
    if scan_one is vmad_scan_plugin:
        _mc_prewarm(_VMAD_SEEN, _X2377(ctx) if _X134(ctx) else None, VMAD_SCAN_VER,
            [visible[k]['path'] for n in active if (k := cf(n)) in visible], vmad_scan_plugin, save=_X358(ctx), err=(), keep=_X445)
    scanned = []

    def unproven(r):
        return _X2373(r) and not _proven_vmad(r)

    def inspect(name, winner):
        return {**scan_one(winner['path']), 'plugin': name, 'provider': winner['provider']}
    for name in active:
        if (winner := cg(visible, name)) is None:
            row = {**_X2378(),
                'plugin': name}
        elif unproven((row := inspect(name, winner))) and fix:
            pfm('[plugincheck] {}: non-VMAD/unreadable; retrying read once in 2 s', name)
            sleeper(2)
            if unproven((row := inspect(name, winner))):
                row['status'] = 'REVIEW'
                _X2379(row)
        scanned.append(row)
        if _X1708(row) and (finding := (cf(name), _X17(row), tuple((str(r) for f in _QT1071 for r in gseq(row, f))))) not in reported:
            print('[plugincheck] {}: {} '.format(name, row['status']) + _X1126(_X4212(row) or _X4213(row) or []))
            reported.add(finding)
    report = _X2380(
        _X4214(),
        len(active), scanned, _X4215((to_disable := [r for r in scanned if _X4459(r) or _proven_vmad(r)])),
        (blocked := [{'plugin': r['plugin'], 'required_by': deps} for r in to_disable
            if (deps := [o['plugin'] for o in scanned if cfne(o['plugin'], (rp := _X223(r))) and any((cfeq(m, rp) for m in _X3220(o)))])]),
        _X4216(scanned), _X4217(scanned),
        sum_m(_X4218, scanned), 'BLOCKED_DEPENDENCY' if blocked and fix else 'PASS',
    )

    def save():
        return _modops().write_json(_X2381(ctx), report) if output else None
    if blocked and fix:
        save()
        raise _modops().ModopsError('unsafe VMAD plugin is a master of active plugins: ' + _X1126(('{} -> {}'.format(r['plugin'], _X4219(r))
            for r in blocked)))
    if fix and to_disable:
        dis = report['disabled']
        dis_k = smap(_X223, to_disable)
        for i, line in enumerate((lines := _X2382((pfile := _X1271(ctx))))):
            if _X23(line) and scf(line[1:]) in dis_k:
                lines[i] = line[1:]
                dis.append(line[1:].strip())
        if dis:
            _modops().write_text(pfile, j0(lines))
            _X4220(report, list(dis),
                [{'plugin': r['plugin'], 'provider': _X433(r)} for r in to_disable if cfin(r['plugin'], cfs(dis))])
    if _X1860(report):
        report['status'] = 'REVIEW' if _X2384(report, to_disable) else 'WATCH' if report['watch'] else 'PASS'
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
    ban(nlist((entries := _X317(read_json(path)))), f'{path.name}: plugins must be a list')
    for entry in entries:
        ban(ntext((plugin := _X2385(entry))) or not cf_end(plugin, PLUGIN_EXTS) or (_X4517(_X269(entry))),
            f'{path.name}: every entry needs a plugin file name and a reason')
        names.add(cf(plugin))
    return names

def dirty_plugins(ctx):
    import modops_bashtags as _bt
    from modops_compat_patches import _ORIG_LOAD_ML, _load_masterlist
    from modops_stability import LOOT_MASTERLIST_PIN
    ml_path = _X302(ctx)
    sha = LOOT_MASTERLIST_PIN['sha256']
    masterlist = _load_masterlist(ml_path, sha, _X2387(ctx) if _X134(ctx) else None) if isf(ml_path) and _bt.load_masterlist is _ORIG_LOAD_ML else _bt.load_masterlist(ml_path, expected_sha256=sha)
    allowed = qac_allowlist()
    out = _X2388()
    for name, path, provider in load_order(ctx)[0]:
        if (sums := {_X2389(str(d.get('crc', -1))) for e in masterlist.entries_for(name) for d in _X2390(e.raw)}) and _bt.file_crc32(path) in sums:
            vapp(out, 'clean' if provider and cfin(name, allowed) else 'left', name)
    return out

def _dr_key(origin, object_id):
    return '{}:{:06X}'.format(cf(origin), object_id)

def dr_scan_plugin(path):
    return mk('masters deleted overrides unresolved', (f := plugin_gate_facts(path))['masters'], *_X4851(f))

def evaluate(scans, official=()):
    wanted = {_dr_key(row[1], i16(row[2])) for _n, _p, scan in scans for row in scan['deleted']}
    last = {k: index for index, (_n, _p, scan) in enumerate(scans)
        for k in (*scan['overrides'], *(_dr_key(r[1], i16(r[2])) for r in scan['deleted'])) if k in wanted}
    navmesh = _X2391()
    official = cfs(official)
    udr = _X2392()
    unresolved = {}
    for index, (name, provider, scan) in enumerate(scans):
        if (u := _X2393(scan)):
            unresolved[name] = u
        for kind, origin, object_id, form_id, persistent in scan['deleted']:
            row = {**mk('plugin provider type form_id origin object_id', name, provider, kind, form_id, origin, object_id),
                **({'overridden_by': _X1208(scans, winner)} if (winner := last[_dr_key(origin, i16(object_id))]) != index else {})}
            if kind == 'NAVM':
                vapp(navmesh, 'overridden_deleted' if winner != index else 'official_winning_deleted' if cfin(name, official) else 'winning_deleted', row)
            elif winner != index:
                udr['overridden'] += 1
            else:
                udr['winning'] += 1
                inc(udr['by_plugin'], name)
                if llt(udr['winning_sample'], LIST_LIMIT):
                    _X2394(udr, row)
                if persistent and cfnin(name, official):
                    _X2395(udr, row)
    return {'navmesh': navmesh, 'udr': udr, 'unresolved_form_ids': unresolved}

def _implicit(ctx):
    return try_or(lambda: list(_modops().implicit_game_plugins(ctx)), list(BASE_PLUGINS), (AttributeError, ImportError, OSError, TypeError))

def load_order(ctx):
    ban((names := active_plugins((profile := pf(ctx)))) is None, f'plugins.txt missing in {profile}', FileNotFoundError)
    where = _index_locations(m2(ctx), profile, game / 'Data' if (game := gm(ctx) if _X48(ctx) else None) else None)
    implicit = _implicit(ctx)
    return ([(path.name, path, provider) for path, provider in (cv(where, n) for n in effective_load_order(uniq([*implicit, *names]), {k: {'path': p,
        'provider': v} for k, (p, v) in where.items()}, implicit=implicit) if cfin(n, where))], cf_excl(names, where))

class _Run:

    def __init__(self, dry):
        _X2396(self.__dict__, dry, [], [], {})
        self.files = self.bytes = 0

    def remove(self, path, root, rule):
        row = {'path': str((path := Path(path))), 'rule': rule}

        def fail(error):
            self.failed.append({**row, 'error': error})
            return False
        if is_link(path) or not _X2336(lambda: _real(path.parent).is_relative_to(_real(root)), _E_OV) or _real(path) == _real(root):
            return fail('OUTSIDE_OWNED_ROOT')
        files = size = 0
        try:
            if isf(path):
                files = 1
                size = path.lstat().st_size
            else:
                for _, e in _X1210(path):
                    try:
                        size += stat_ns(e).st_size
                        files += 1
                    except OSError:
                        pass
        except OSError:
            files = size = 0
        if _X358(self):
            try:
                path.unlink() if isf(path) else _X1283(path, onerror=lambda fn, t, _e: (_chmod(t, 448), fn(t)))
                _X2397(exi(path), OSError)
            except OSError as exc:
                return fail(ename(exc))
        self.removed.append({**row, 'files': files, 'bytes': size})
        self.files += files
        self.bytes += size
        return True

def qa_run_victims(root, keep=KEEP_QA_RUNS):
    protected = {*(runs := sk((p for p in _rls(root) if RUN_NAME.fullmatch(p.name)), _X1180(), rev=True))[:keep],
        *nx((([r] for r in runs if _X1138(read_json_dict(r / 'modops-world.json')))), ())}
    return (excl(runs, protected), sk(protected, _X1180()))

def _mtime(path):
    return _try(0, fmtime, path)

def _backup_key(path):
    return (_X2398(path.name)[0], max(_mtime(path), _mtime(path / 'manifest.json')), path.name)

def _whole_snapshot(path):
    return bool(_X2399(_X4221(read_json_dict(path / 'manifest.json'))))
LAST_GOOD = 'last-good.json'

def snapshots_since_good(ctx):
    at = _X2400(read_json_dict(_X332(ctx, LAST_GOOD))) or math.inf

    def made(p):
        return _mtime(p / 'manifest.json')
    return sk((p for p in _X2401(ctx.backup) if made(p) >= at and _whole_snapshot(p)), made)

def replace_snapshot_victims(ctx, now=None):
    stamp = _now_ts(now)
    out = []
    profiles = _prof_dirs(ctx) if _X134(ctx) else []
    if _X52(ctx) and isd(ctx.profile_dir) and pf(ctx) not in profiles:
        profiles.append(pf(ctx))
    for profile in profiles:
        if _rdir((root := profile / 'modops-replace-snapshots')):
            active = set()
            for job in _X788(read_json_dict((state_file := profile / 'modops-add.json'))):
                if is_dict(job) and (sd := _X809(job)):
                    active.add(ncf((sp := Path(sd))))
                    if (rp := _try(None, _real, sp)) is not None:
                        active.add(rp)
            settled = isf(state_file)
            for d in _real_dirs(root):
                if ncf(d) not in active and not _X2402(lambda: _real(d) in active, OSError) and (settled or stamp - _mtime(d) > TEMP_MAX_AGE):
                    ap(out, d, root)
    return out

def backup_victims(ctx):
    victims = []
    kept = {}
    if nisd(ctx.backup):
        return (victims, kept)
    protected = cfs(map(pn_of, _X2403(ctx) or ())) | cfs(_X2404(ctx) or ())
    if (bk := _X312(_X208(ctx))):
        protected.add(_X2167(bk))
    roots = ([Path(p)] if (p := _X52(ctx)) else []) + ([_X2405(ctx), _X2406(ctx), *_prof_dirs(ctx)] if _X134(ctx) else [])

    def collect(node):
        if is_dict(node):
            for k, v in node.items():
                protected.add(_X2167(v)) if k in _QT19 and is_text(v) and v.strip() else collect(v)
        elif is_list(node):
            for item in node:
                collect(item)
    for root in dict.fromkeys((r for r in roots if isd(r))):
        for pat in _QT18:
            for fp in _ls(root, pat):
                if (doc := read_json_dict(fp)):
                    collect(_X788(doc) if fp.name == 'modops-add.json' else doc)
    go_started = _X2407(ctx, math.inf)
    today = _date_cls.today()
    for kind in _QT17:
        folders = sk((p for p in _real_dirs(ctx.backup) if p.name.startswith(kind + '-')), _backup_key, rev=True)
        whole = (lambda p: amap(_X2126, _X732(read_json_dict(p / 'manifest.json')))) if kind == 'saves' else _whole_snapshot
        base = set(nx((([f] for f in folders if whole(f))), folders[:1]))
        keep_n = (
            ({since[0], *_X1124((set(since[1:]) | base) - {since[0]}, _backup_key)[:_X1010(KEEP_SNAPSHOTS - 1)]}
                if (since := snapshots_since_good(ctx) if _X134(ctx) else []) else base)
            if kind == 'snapshot' else set(sk(base.union({d.date().isocalendar()[:2]: f for f in reversed(folders)
                if (d := _try(None, _dt_cls.strptime, _X2408(f.name)[1][:8], '%Y%m%d', err=ValueError))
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
    ordered = _X1124(groups, lambda s: (max(map(_mtime, groups[s])), s))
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
        if _X2410(_X4222(node)):
            yield (gnm(p) if is_dict((p := _X2411(node))) else p)
        node = lvals(node)
    for child in node if is_list(node) else ():
        yield from _oar_presets(child)

def _mcmu_overwrite_off(text):
    sec = val = ''
    for ln in _X4658(text):
        if not (s := ln.strip()) or _X2412(s):
            continue
        if _X2413(s) and ']' in s:
            sec = scf(s[1:_X2414(s)])
        elif '=' in s and sec == 'general' and _X2415((kv := _X564(s))[0]):
            val = _X441(kv)
    return bool(val) and _X2416(val)

def _ce_scan_root(root):
    res = _X2417()
    for e in _scandir(root):
        lo = ncf(e)
        if isf_ns(e):
            ap(res[0], lo, p_ent(e)) if lo.endswith(PLUGIN_EXTS) else ap(res[6], lo, p_ent(e)) if _X698(lo) else None
        elif isd_ns(e):
            p = p_ent(e)
            if (spec := _CE_DIRS.get(lo)):
                idx, sub, pfx, rec, ext = spec
                res[idx] += [(pfx + r, p_ent(se)) for r, se in scan_tree(p / sub, recurse=rec) if r.endswith(ext)]
            elif lo == 'interface' and isf((cm := p / 'Controls/PC/controlmap.txt')):
                _X2418(res[3], cm)
            elif lo == 'meshes':
                for ae in filter(isd_ns, _scandir(p / 'actors')):
                    ap_ = 'meshes/actors/%s/animations/openanimationreplacer/' % ncf(ae)
                    res[5] += [(ap_ + r, p_ent(se)) for r, se in scan_tree(_X2419(ae.path)) if _X588(r)]
    return res

def audit_live_counterexamples(mods_dir, enabled_mods, *, overwrite_dir=None):
    pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won = _X2420()
    rows = pmap(_ce_scan_root, _mod_roots(mods_dir, enabled_mods, overwrite_dir))
    for row in rows:
        for dst, src in zip((pl_won, skse_all, prisma_won, ctrl_won, pex, oar_won), row):
            dst.update(src)
    skse = {_X105(k)[1]: p for k, p in skse_all.items() if _X4224(k)}
    out = []

    def has(n):
        return cfin(n, skse)

    def add(ce, msg):
        return _X2421(out, ce, msg)
    for a, b, conflict, ce, word in _CE_DLL_RULES:
        if has(a) and (has(b) if conflict else not has(b)):
            add(ce, '{} {} {}'.format(a, word, b))
    packs = any((_X2422(k) and _X4225(k) or _X2423(k) for k in skse_all))
    for cond, ce, msg in (
        (has('PrismaUI.dll') and not (prisma_won or any((_X2424(k) and _X4226(k) for k in skse_all))),
         'CE-L1', 'PrismaUI.dll without PrismaUI/libs'),
        (has('NPCsNamesDistributor.dll') and not packs and not _rsearch('^\\s*bObscurity\\s*=\\s*false\\b',
            _ce_text(skse['npcsnamesdistributor.ini']) if has('NPCsNamesDistributor.ini') else '', _RI | _RM),
         'CE-L6', 'NPCsNamesDistributor.dll obscures names with no name packs'),
        (has('Paraglider.dll') and 'paragliding.esp' not in pl_won, 'CE-L7', 'Paraglider.dll without Paragliding.esp'),
        (has('NavmeshInfoCrashFix.ini') and _X2336(lambda: (
            (cp := _CfgParser(strict=False, interpolation=None, inline_comment_prefixes=_QT137)),
            cp.read_string(_X97(_ce_text(skse['navmeshinfocrashfix.ini']))),
            (secs := cfm(cp.sections())),
            any((_X4227(cp.get(cv(secs, s), k, fallback='').strip()) for s, k in _QT302 if cfin(s, secs))),
        )[3], _CfgErr), 'CE-L7', 'NavmeshInfoCrashFix.ini enables the visual debugger or HUD banner'),
        (has('MCM-Unlocked.dll') and not (has('MCM-Unlocked.ini') and _mcmu_overwrite_off(_ce_text(skse['mcm-unlocked.ini']))),
         'CE-L8', 'MCM-Unlocked.dll active without MCM-Unlocked.ini [General] bOverwriteInvalidScripts = 0'),
    ):
        if cond:
            add(ce, msg)
    for rel, p in skse_all.items():
        if _X2425(rel) and (n := sum((sp_english(m) for ln in _X2426(_ce_text(p))
            if nsw(ln.lstrip(), _QT1072) for m in SP_FULLNAME.findall(ln)))):
            add('CE-L3', '{}: {} English fullName= token(s)'.format(rel, n))
    oar_cfg = [(k, p, '{}/openanimationreplacer/{}'.format(pre, _X107(tail)[0]), _X671(tail)) for k, p in oar_won.items()
        if _X2427(k) and '/openanimationreplacer/' in k for pre, tail in (_X2428(k),)]
    parents = {r: read_json_dict(p) for _, p, r, d in oar_cfg if d == 1}
    for rel, p, root, d in oar_cfg:
        if d >= 2:
            known = {gnm(c) for c in _X2429(gd(parents, root)) if is_dict(c)}
            if (miss := sorted({str(n) for n in _oar_presets(read_json_dict(p)) if n not in known})):
                add('CE-L4', '{}: PRESET {} missing from parent config.json'.format(rel, miss))
    if ctrl_won:
        if 'creations' not in cf((text := _ce_text(_X4712(ctrl_won)))) or nany((_QR139.search((_QR9053.split(ln.strip()) + [''])[1])
            for ln in text.splitlines() if _X4659(ln))):
            add('CE-L5', 'winning controlmap.txt lacks the Creations context or Esc on Cancel')
    for dll in _QT14:
        if has(dll):
            add('CE-L5', dll + ' hijacks right mouse button')
    bsas = {}
    bsa_lock = _X2431()
    bsa_ordered = [(bn[:-4], bp) for _, bn, bp in _X1638({bn: (-i, bn, bp) for i, row in enumerate(rows) for bn, bp in row[6]})]
    allow = {(_X2432(r), _X2433(r)) for r in _X2434(read_json_or(CONFIG_DIR / 'log-gate-allowlists.json', {}))}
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
            for name in sorted(smap(dec_u, _X2435(b'[A-Za-z_]\\w{2,}', vm)) if intro else ()):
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
                                        with _X74(b) as h:
                                            data = bsa_member_data(h, r, fsz(b))
                                        break
                                    except _modal_err:
                                        continue
                    if data is not None:
                        try:
                            fns = defaultdict(list)
                            for fn, calls, *_ in _X1631()._pex_parse(data)[0]:
                                fns[cf(fn)] += [a for op, a in calls if op == 23 and _X145(a)]
                            front = set(CE_ROOTS) & fns.keys()
                            seen = set()
                            for _ in _X1016():
                                if any((_X2436(a[0]) and (m := _QR2001.fullmatch(a[1])) and CE_INTRO.search(m[1]) for f in front for a in fns[f])):
                                    return '{}: {} shows a modal intro MESG at startup'.format(plug.name, name)
                                seen |= front
                                front = {_X84(a) for f in front for a in fns[f] if _X2437(a[1])} - seen
                        except _modal_err:
                            continue
        except _modal_err:
            pass
    for h in lflt(None, pmap(_one_modal, [p for p in pl_won.values() if _X304(ncf(p))])):
        add('CE-L9', h)
    need = {}
    for rel, p in oar_won.items():
        if rel.endswith(_QT13):
            for n in suniq(_QR142.findall(_ce_text(p))):
                if (nk := cf(n)) + '.dll' not in skse:
                    push(need, nk, (rel, n))
    for k, dll in skse.items():
        if need and _X350(k) and (raw := _try(b'', rbytes, dll).lower()):
            need = {nk: v for nk, v in need.items() if enc_u(nk) + b'\x00' not in raw}
    for _, rows_n in sitems(need):
        for rel, n in sorted(rows_n):
            add('CE-L10', '{}: requiredPlugin {!r} is in no winning SKSE DLL'.format(rel, n))
    return out

def live_counterexamples(ctx):
    return audit_live_counterexamples(mp(ctx), ordered_mods(ctx.profile_dir), overwrite_dir=_ow(ctx))

def _profile_modlists(ctx, *, exclude=None):
    return {scf(ln[1:]) for p in _ls(_X1212(ctx), '*/modlist.txt')
        if exclude is None or _X4739(p) != exclude.resolve()
        for ln in _try((), read_modlist_lines, p.parent) if exclude is None or _X268(ln)}

def default_runner(ctx):
    settings = as_dict(ctx.local_settings)
    return (Path(configured) if _X2438(configured) else None) if (configured := env('MODOPS_RUNNER_DIR')
        or settings.get('runner_dir')) else Path(queue) if is_text((queue := g2(settings, 'service', 'queue') if gt_d(settings,
        'service') else None)) and queue.strip() else (_X2439(local) if (local := env('LOCALAPPDATA')) else None) if _pnc(_pabs(ctx.mo2)) == _pnc(_pabs(_modops().default_mo2_root())) else None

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

def _ensure_meta(folder):
    if nexi(folder / 'meta.ini'):
        _X2440(folder / 'meta.ini')

def _finish_rt(ctx, rt_dir):
    _ensure_meta(rt_dir)
    if _X52(ctx) and isf((ml := _X1322(ctx))):
        k = cf(RUNTIME_OUTPUT_MOD)
        out = ['+' + l[1:] if l[:1] in '+-' and scf(l[1:]) == k else l for l in _X4660(ml)]
        if nany((l[:1] == '+' and scf(l[1:]) == k for l in out)):
            out.insert(nx(((i for i, l in enumerate(out) if _X292(l.lstrip()))), len(out)), '+' + RUNTIME_OUTPUT_MOD)
        arb_p(ml, enc_u(jnl(out)))

def _move_ow_rt(src, rel, low, rt_dir, bak_dir, out, dry=False):
    dst = (rt_dir if (is_rt := low.startswith(_OW_RUNTIME_PFX)) else bak_dir) / (rel if is_rt else rel[16:])
    if not dry:
        mkdirp(dst)
        _X2121(str(src), str(dst))
    vapp(out, 'routed' if is_rt else 'backed_up', rel)
    return is_rt

def route_overwrite_runtime(ctx, *, dry_run=False, include_ffc=True):
    out = mk('routed backed_up mod', [], [], RUNTIME_OUTPUT_MOD)
    if not _rdir((ow := _ow(ctx))):
        return out
    pfxs = (*(_OW_RUNTIME_PFX if include_ffc else _OW_RUNTIME_PFX[:2]), *_OW_BACKUP_PFX)
    rt_dir = mp(ctx, RUNTIME_OUTPUT_MOD)
    bak_dir = _X2441(ctx)
    ow_a = Path(_pabs(ow))
    rt = False
    for dp, dns, fns in _X2442(ow):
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
    gens = [d for e in entries if _X272(e) and isd((d := ent_dir(ctx, e)))]
    pandora = {g for g in gens if 'pandora' in ncf(g)}
    rows = []
    for path in filter(_rfile, _X2443(overwrite)):
        reason, regen = (
            _QT5212 if (low := cf((rel := relp(path, overwrite)))).startswith(_OW_RUNTIME_PFX)
            else _QT5213 if low.startswith(_OW_BACKUP_PFX)
            else _QT144 if _X2444(low)
            else _QT145 if _X2445(low) and '/behaviors/' in low
            else _QT147 if _QR146.fullmatch(low)
            else (_stale_menu_setting(ctx, path), False) if _QR148.fullmatch(low)
            else (f'SHADOWS_GENERATOR_OUTPUT:{hit.name}', hit in pandora) if (hit := nx((g for g in gens if isf(g / rel))))
            else _QT1074
        )
        if reason:
            _X2446(rows, rel, reason, regen)
    return rows

def pending(ctx, entries):
    return bool(scan(ctx, entries))

def _load_receipt(path):
    return receipt if _X21((receipt := read_json_dict(path)), OW_SCHEMA) and _X585(receipt) else {'schema': OW_SCHEMA, 'files': []}

def _write_receipt(path, receipt):
    write_json(path, receipt)

def _now_ts(n):
    return time.time() if n is None else n

def _prune_empty_dirs(root):
    for d in sk((p for p in grglob(root) if isd(p)), lambda p: len(p.parts), rev=True):
        _try(None, d.rmdir)

def cleanup(ctx, *, dry_run=False, now=None, retention_days=OW_RETENTION_DAYS):
    out = _X2447()
    if not _rdir((folder := mp(ctx, OW_QUARANTINE_MOD))):
        return out
    stamp = _now_ts(now)
    receipt_path = folder / OW_RECEIPT
    kept = []
    for item in (receipt := _load_receipt(receipt_path))['files']:
        if (at := _X2448(item)) is None:
            item = {**item, 'at': (at := stamp)}
        if _rfile((stored := folder.joinpath(*sp_s(_X2449(item))))):
            if stamp - at < retention_days * 86400:
                kept.append(item)
            else:
                try:
                    size = fsz(stored)
                    dry_run or stored.unlink()
                    out['files'] += 1
                    out['bytes'] += size
                except OSError:
                    kept.append(item)
    if dry_run:
        return out
    receipt['files'] = kept
    if kept or any((e.name not in ('meta.ini', OW_RECEIPT, OW_RECEIPT + '.new') for _, e in _X1210(folder))):
        _write_receipt(receipt_path, receipt)
        if kept:
            _prune_empty_dirs(folder)
    else:
        try:
            _X1283(folder)
            out['mod_removed'] = True
        except OSError:
            pass
    return out

def owned_fonts(folder):
    try:
        if not _rdir(folder) or _X504((rec := read_json(folder / FONT_RECEIPT)), FONT_SCHEMA) or _X611(rec, FONT_MOD) or set((exp := _X2450(rec))) != _X4621(_WANTED):
            return False
        return not amap(is_link, (paths := _X1015(folder))) and exp == {relp(p, folder): hash_file(p) for p in paths if isf(p)
            and p.name not in (FONT_RECEIPT, 'meta.ini')}
    except _E_OVTA:
        return False

def ensure_fonts(ctx, snapshot, write_json):

    def unavailable(why):
        return ValueError('required CHT fonts unavailable: ' + why)
    if exi((output := mp(ctx, FONT_MOD))) or is_link(output):
        _X2451(owned_fonts(output))
        return False
    gdata = _X1464(ctx) if ctx.game else None
    if any((isf(r / 'Interface/fontconfig.txt') or (r != gdata and any((_X2452(x['name']) for b in _X598(r) for x in bsa_inventory(b)))) for r in ([gdata] if gdata else []) + [mp(ctx,
        n) for n in ordered_mods(ctx.profile_dir) if cfne(n, cf(FONT_MOD))] + [_ow(ctx)])):
        return False
    _X2453(ctx.game, unavailable)
    try:
        before = hash_file((archive := gdata / 'Skyrim - Interface.bsa'))
    except FileNotFoundError:
        raise unavailable(f'official Interface BSA absent: {archive}') from None
    with _X74(archive) as h:
        payloads = {dest: bsa_member_data(h, r, fsz(archive)) for r in bsa_inventory(archive) if (dest := _WANTED.get(cfn(r)))}
    ban((missing := sorted(_X4621(_WANTED) - set(payloads))), 'official font entries absent: ' + jc(missing), unavailable)
    _X2454(hash_file(archive) != before or b'fonts_cn.swf' not in (cfg := payloads['Interface/fontconfig.txt']) or b'DFMing-B5 Otf W9' not in cfg
        or payloads['Interface/fonts_cn.swf'][:3] not in _QT4081)
    snapshot(ctx, mods=[FONT_MOD])
    with inherited_temp_dir(mp(ctx), '.modops-fonts-') as stage:
        pkg = stage / 'package'
        for rel, data in payloads.items():
            mkdirp(pkg / rel)
            (pkg / rel).write_bytes(data)
        write_json(pkg / FONT_RECEIPT, mk('schema mod source source_sha256 outputs', FONT_SCHEMA, FONT_MOD, str(archive), before,
            {k: hash_file(pkg / k) for k in payloads}))
        pkg.rename(output)
    _X2455()
    return True
MEDIA = _X2456(_VT)
_ZERO_CHUNK = bytes(STREAM_CHUNK)

def build_reference_index(ctx, candidates, *, progress_every=5000):
    hits = dict.fromkeys((keys := {cf(name): _X338(r) for r in candidates if _X1110((name := _X4228(r)))}))
    l1_hits = dict.fromkeys(keys)
    symlinks, path_hits, archive_blocks, unreadable_blocks = _X2457()
    count_files = count_archives = 0
    folders = [mp(ctx, n) for n in uniq(lflt(None, keys.values()) + _try([], ordered_mods, ctx.profile_dir, err=_E_OV))] + [_ow(ctx)] + ([gd]
        if (gd := gm_data(ctx)) else [])
    seen = set()
    stems = {k[:-4]: k for k in keys}
    key_lens = sorted(smap(len, keys))
    max_a, max_w = (_X1313((len(k.encode(e)) for k in keys)) * 2 for e in _QT5207)
    overlap = max(max_a, max_w)

    def _open():
        return None in hits.values() or None in l1_hits.values()

    def compare_blob(raw, reason, sfx=''):
        if not (keys and _open()):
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
                st_i = _X1010((end_i := idx + len(pat)) - lim)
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
                        if any_in(_QT5214, file.parts) or _X2458(file.name):
                            continue
                        if sfx == '.seq' and (sk_ := stems.get(stemcf(file))) and vno(hits, sk_):
                            hits[sk_] = 'SEQ_FILE'
                        if '.esp' in (rel := cf(relp(file, folder))):
                            padded = '/%s/' % rel
                            sub_r = 'FACEGEN' if 'facegendata' in rel else 'VOICE_FILES' if _X2459(rel) else None
                            for k in keys:
                                if vno(hits, k):
                                    if sub_r and '/%s/' % k in padded:
                                        hits[k] = sub_r
                                    elif sfx not in MEDIA and k in rel:
                                        hits[k] = 'PATH_FILENAME_REFERENCE'
                                        _X2460(path_hits, k, str(file))
                        if sfx == '.bsa':
                            count_archives += 1
                            try:
                                compare_blob((inv := bsa_inventory(file)).remainder, 'ARCHIVE_FILENAME_REFERENCE')
                                with _X74(file) as handle:
                                    total = fsz(file)
                                    for row in inv:
                                        if _X2461((rn := _X4230(row))) and (sk_ := stems.get(pstem(rn))) and vno(hits, sk_):
                                            hits[sk_] = 'SEQ_FILE'
                                        if '.esp' in rn:
                                            compare_blob(_X2104(rn), 'ARCHIVE_FILENAME_REFERENCE')
                                        if rn.endswith(_QT12):
                                            try:
                                                compare_blob(bsa_member_data(handle, row, total), 'ARCHIVE_SCRIPT_DLL_REFERENCE',
                                                    rn[-4:] if rn.endswith(_QT5215) else '')
                                            except _E_OV as exc:
                                                block_arc(file, 'unverified script/DLL: ' + _err(exc), 'ARCHIVE_SCRIPT_DLL_REFERENCE',
                                                    'UNREADABLE_COMPRESSED_BSA' if bool(_X422(row) & 4) ^ bool(_X2462(row) & 1073741824) else None)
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
                                    with _X74(file) as stream:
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
    _X2463(data[:4] != PEX_MAGIC)
    pos = 16
    for _ in _X1016():
        pos += 2 + _X4912(data, pos)
    start = pos
    pos += 2
    strings = [data[(pos := pos + 2 + (n := _X4912(data, pos))) - n:pos] for _ in _X2465(_up('>H', data, start))]
    _X2466(llt(data, pos))
    return (start, strings, pos)

def pex_strings(data):
    return lmap(_X96, pex_string_table(data)[1])

def _files(root):
    return {} if nisd(root) else {r: p_ent(e) for r, e in scan_tree(root) if nrx(_SKIP, e.name)}

def _profile_lines(profile_dir, name):
    return _try('', profile_text, Path(profile_dir, name)).splitlines() if profile_dir is not None else []

def _ini_archives(profile_dir):
    return {scf(v) for ini in _QT11 for line in _profile_lines(profile_dir, ini)
        if _X2468(_X440((kv := _X2(line)))) for v in _X4232(kv) if v.strip()}

def _active_plugin_stems(profile_dir):
    return {stcf(s[1:]) for raw in _profile_lines(profile_dir, 'plugins.txt') if _X23((s := raw.strip()))}

def _loaded(bsa_name, stems, listed):
    return (name := cf(bsa_name)) in listed or any((_bsa_hit(name, s) for s in stems))

def fingerprint(found):
    digest = _h256()
    for key in sorted(found):
        digest.update(enc_u(_jd([key, _X1208(found, key)])) + b'\n')
    return digest.hexdigest()

def _same(a, b):
    return _X2336(lambda: b is not None and fsz(a) == fsz(b) and hash_file(a) == hash_file(b), OSError)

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
                            errors.append('unresolved FormID master index {} at offset {}'.format(form_id >> 24 & 255, pos))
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
        if (item := cg(visible, name)) is not None:
            for master in _plugin_masters(item):
                if (ref := cf(master)) not in skip and (msg := '{} requires missing master {}' if ref not in visible
                    else '{} requires inactive master {}' if ref not in pos
                    else '{} loads before its master {} in the effective load order' if vge(pos, ref, cv(pos, name)) else None):
                    _a0(msg.format(name, master))
    return problems

def scan_plugins(mo2, game, profile, enabled_mods):
    order = _ranks((active := effective_load_order(read_plugin_list(profile / 'plugins.txt', active_only=True),
        (visible := plugin_paths(mo2, game, enabled_mods)))))
    issues = [{'plugin': n, 'issue': 'ACTIVE_PLUGIN_MISSING'} for n in active if cfnin(n, visible)]
    owners = defaultdict(list)
    counts = {}
    for (name, key, _p), rec in zip((present := [(n, cf(n), _X1569(visible, cf(n))) for n in active if cfin(n, visible)]),
        _X2147(plugin_records, map(_X4233(), present))):
        counts[name] = {'records': _X2469(rec), 'compressed_records_skipped': rec['compressed_records_skipped']}
        issues.extend(({'plugin': name, 'issue': 'PARSE_WARNING', 'detail': e} for e in rec['errors'][:10]))
        issues.extend(({'plugin': name, 'issue': iss, 'master': m} for m in rec['masters']
            if (iss := 'MISSING_MASTER' if (mk_ := cf(m)) not in visible else 'DISABLED_MASTER' if mk_ not in order
                else 'MASTER_ORDER' if vge(order, mk_, order[key]) else None)))
        for r in rec['records']:
            vapp(owners, r, name)
    return {'issues': issues, 'record_conflicts': [mk('origin formid winner losers', o, '%06X' % oid, last(ps), ps[:-1]) for (o, oid),
        ps in sitems(owners) if _X99(ps) and (ps.sort(key=lambda x: order.get(cf(x), -1)) or True)], 'record_counts': counts}

def all_dependents(ctx, entries=()):
    deps = {}
    stack = [m2(ctx, name) for name in _QT9]
    while stack:
        for e in _scandir(long_path((base := stack.pop()))):
            ep = base / (en := e.name)
            if _X1265(_pext(en)[1]) and isf(e):
                try:
                    masters = _tes4(ep)['masters']
                except READ_ERRORS:
                    raise CompactSkip('DEPENDENCY_SCAN_UNVERIFIED', str(ep))
                for m in masters:
                    add_s(deps, cf(m), en)
            elif _X2470(en) and isd_ns(e):
                stack.append(ep)
    for child in (rows := lflt(is_dict, entries)):
        targets = {cf(x) for f in _QT8 for x in gseq(child, f)}
        for p in (p for parent in rows if child is not parent and _X45(parent) in targets for p in _X687(parent)):
            add_s(deps, cf(p), _X4234(child))
    return deps

def archive_receipt(directory, name):
    (dest := (directory / 'restored-{}-{}'.format(_X2472(_dt_cls.now(_tz_cls.utc)), _X1211().hex()))).mkdir(parents=True,
        exist_ok=False)
    moved = []
    for sfx in _QT7:
        if exi((src := (directory / (name + sfx)))):
            _X914(src, (dst := (dest / src.name)))
            moved.append(str(dst))
    return {'archive': str(dest), 'files': moved}

def restore_compacted(path):
    saved = (rdir := ((path := Path(path)).parent / '.modops-compact')) / (path.name + '.orig')
    receipt = rdir / (path.name + '.json')
    _cs(nisf(saved) or nisf(receipt), 'RESTORE_NO_RECEIPT')
    _cs(sha256_bytes((source := rbytes(saved))) != _X2473((meta := read_json(receipt, encoding='utf-8'))), 'RESTORE_ORIGINAL_HASH_MISMATCH')
    _cs(_X2474(path) != _X2475(meta), 'RESTORE_MODIFIED_PLUGIN')
    atomic_replace_bytes(path, source)
    return _X2476('status plugin source_sha256 archived', path.name, meta['source_sha256'], archive_receipt(rdir, path.name)['archive'])

def prefer_pluginless_variant(entry):
    if nlist((options := _X1949(entry))):
        return (entry, False)
    return (entry, False) if not (ranked := [(2 if pl else 1, opt) for opt in options if is_dict(opt) and gfid(opt)
        and ((pl := rx_b(_QR150, _X2477((gs_o(opt, k) for k in _QT6)))) or _X425(opt))]) else (_X4235(entry, (best := max(ranked, key=_X1037())[1])['fileid'],
        (_c0 := best.get)('name', _X4152(entry)), _c0('light') if is_bool(_c0('light')) else None,
        _c0('plugins', _X101(entry))), True)

def dr_run(ctx, *, cache_path=None, report_path=None, write=True):
    raw_c = r if _X21((r := read_json_dict((cache_path := Path(cache_path) if cache_path else pf(ctx, DR_CACHE)))), DR_CACHE_SCHEMA) else {}
    cache = {'schema': DR_CACHE_SCHEMA, **{k: dict(gmap(raw_c, k)) for k in _QT5}}
    order, missing = load_order(ctx)
    official = sorted(map(cf, _implicit(ctx)))
    hashed = []
    unreadable = []
    for name, path, provider in order:
        try:
            _X1286(path)
            ban((d := stat_sha256(os.path.realpath(path), cache['stat'])) is None, f'unreadable plugin: {path}', OSError)
            ap(hashed, name, path, provider, d)
        except OSError as exc:
            _X2148(unreadable, name, _err(exc))
    order_hash = _X2068(_jd([DR_SCHEMA, [[cf(n), _v, d] for n, _p, _v, d in hashed], cfl(missing), lmap(_X223, unreadable),
        official]))
    scanned = reused = 0
    if is_dict((found := _X2478(cache, order_hash))):
        result = found
        state = 'HIT'
    else:
        state = 'MISS'
        scans = []
        if dr_scan_plugin.__module__ == __name__ and (dr_miss := [p for n, p, _v, d in hashed if ndict(_X2480(cache, '{}:{}'.format(cf(n), d)))]):
            prewarm_gate_facts(dr_miss, _X134(ctx), save=_X358(ctx))
        for name, path, provider, digest in hashed:
            if is_dict((scan := _X2480(cache, (pkey := '{}:{}'.format(cf(name), digest))))):
                reused += 1
            else:
                try:
                    scan = dr_scan_plugin(path)
                except (OSError, ValueError, PluginError) as exc:
                    _X2148(unreadable, name, _err(exc))
                    continue
                cache['plugins'][pkey] = scan
                scanned += 1
            ap(scans, name, provider, scan)
        result = {**evaluate(scans, official), 'unreadable': unreadable, 'plugins': len(scans)}
        cache['load_orders'] = {**dict(list(_X2481(cache))[-(LOAD_ORDERS_KEPT - 1):]), order_hash: result}
    _X2482(cache, pick_in(cache['plugins'], {'{}:{}'.format(cf(n), d) for n, _p, _v, d in hashed}),
        pick_in(cache['stat'], {os.path.realpath(p) for _n, p, _v, _d in hashed}))
    vetted = {cf('%s|%s' % _X2483(r)) for r in _X2484(read_json_dict(QAC_ALLOWLIST))}
    navmesh = {**result['navmesh'], 'winning_deleted': [], 'vetted_winning_deleted': []}
    for r in _X2485(result):
        vapp(navmesh, 'vetted_winning_deleted' if cfin('%s|%s:%s' % _X2486(r), vetted) else 'winning_deleted', r)
    report = _X2487(
        result, DR_SCHEMA,
        'FAIL' if (blocking := navmesh['winning_deleted'] + (udr := result['udr'])['winning_persistent'])
        else 'UNVERIFIED' if _X4236(result, missing)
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
_AUD_EXTS = _QT5216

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
    if not (tgs := {(cf(o), i16(str(oi)) & 16777215): cf(_X2488(r)) for k in _QT5217 for r in gseq(_X2489(dr_report),
        k) if is_dict(r) and (o := _X2490(r)) and (oi := _X2491(r))}):
        return res('EMPTY', [], 0)
    sidx = cp._build_str_idx(uniq(roots)) if (roots := lflt(isd, (*([_ow(ctx), *([mp(ctx, m) for m in reversed(ordered_mods(ctx.profile_dir))]
        if _X52(ctx) and _X4095(ctx) else ())] if _X134(ctx) else ()),
        *([gda] if (gda := gm_data(ctx)) else ())))) else None
    anc, cells, wrlds, parts, plgs = _X2492()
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
                            if loc and t == b'FULL' and _X602(p):
                                try:
                                    val = (st_ := st_ or cp.StringTables(pp, roots, index=sidx)).table('strings').get(sid) if (sid := u32(p)) else None
                                except cp.Skip:
                                    val = None
                                if val is None:
                                    continue
                                p = enc_u(_try(None, dec_u, val, err=UnicodeDecodeError) or _X96(val)) + b'\x00'
                            ap(cleaned, t, p)
                        dst[rk] = (fl & ~COMPRESSED, cleaned, ns, u16(buf, at + 20) or 44)
                else:
                    anc[rk] = (tg, fl, subs, ns, None if wc is None else _fref(ns, wc), None if cc is None else _fref(ns, cc))

    def _fo(t, p):
        return (0,) if t in _WC_FID and _X606(p) else _X2361(0, len(p) - 3) if t == b'XCLR' else _X2493(8, len(p) - 7) if t == b'RNAM' else ()
    for rk, (tg, fl, subs, ns, wc, cc) in sitems(anc):
        if cc not in cells or (wc is not None and wc not in wrlds):
            continue
        hs = [(t, p[:8] + _pk('<f', -30000.0) + p[12:] if tg != b'ACHR' and t == b'DATA' and _X2494(p) else p) for t, p in subs if t in _UDR_KEEP]
        if (deps := {rk[0], cc[0], tgs[rk], 'skyrim.esm', *([wc[0]] if wc else ()),
            *(_origin(n_, fv) for s_, n_ in ((hs, ns), cells[cc][1:3], *([wrlds[wc][1:3]] if wc else ()))
              for t, p in s_ for o in _fo(t, p) if (fv := u32(p, o)))}) <= pos.keys() and lle(deps, max_masters):
            if not parts or lgt(_X1598(parts, -1) | deps, max_masters):
                ap(parts, [], set())
            lp, ld = last(parts)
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
        xesp = pack_subrecord(b'XESP', _pk('<II', fid(_QT5218), 1))
        for rk, tg, nf, hs, ns, wc, cc in part:
            push(sdd(sdd(bw, wc) if wc else bi, cc), 8 if nf & 1024 else 9, rc(tg, nf, fid(rk), _ps(hs, ns) + xesp))

        def cb(ck, gts):
            cfl, csubs, cns, cfv = cells[ck]
            return rc(b'CELL', cfl, (cf_ := fid(ck)), _ps(csubs, cns), cfv) + gr(cf_, 6, b''.join((gr(cf_, gt_, b''.join(gts[gt_])) for gt_ in _QT5219 if gt_ in gts)))
        wblks = []
        for wk, cm in sitems(bw):
            wfl, wsubs, wns, wfv = wrlds[wk]
            pers = []
            ext = []
            for ck, gts in cm.items():
                c_ = cb(ck, gts)
                pers.append(c_) if (xc := nx((p for t, p in _X1598(cells, ck) if t == b'XCLC' and _X608(p)))) is None else ap(ext, _up('<ii', xc), c_)
            wblks.append(rc(b'WRLD', wfl, (wf := fid(wk)), _ps(wsubs, wns), wfv) + gr(wf, 1, b''.join(pers) + (cp._nested_blocks(ext, cp.exterior_labels,
                4, 5) if ext else b'')))
        ch = (cp._cell_group([(fid(ck), cb(ck, gts)) for ck, gts in bi.items()]) if bi else b'') + (gr(b'WRLD', 0, b''.join(wblks)) if wblks else b'')
        p_ = n_ = 0
        while p_ + 24 <= len(ch):
            tg_, sz_ = _up('<4sI', ch, p_)
            n_ += 1
            p_ += 24 if tg_ == b'GRUP' else 24 + sz_
        arb_p(folder / (pn := 'ModOps_UDR_Undelete_%s.esp' % idx), cp._tes4_bytes([cp.encode_master(_X1263(visible, m)) for m in ms], n_,
            description=b'ModOps UDR\x00') + ch)
        plgs.append(pn)
    return res('GENERATED', plgs, sum_m(_X71, parts))

def build_seq_overrides(ctx, order, visible, *, out_dir=None, have_assets=None):
    folder = (Path(out_dir) if out_dir else mp(ctx, SEQ_MOD)) / 'Seq'
    win_q = {}
    pk_q = {}
    has_info = set()
    for pk, _pp, buf, sz, hd, ns in _each_plugin(order, visible):
        own_i = len(ns) - 1
        for p, tg, fl, f, end, _ in iter_records(buf, sz, hd['start'], top=_QT5220):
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
                            win_q[rk] = _X99((dn := _sub1(buf, p, end, fl, b'DNAM') or b'')) and bool(u16(dn) & 1)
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
            _X2071(ctx) or arb_p(folder / sn, _pk('<%sI' % len(sf), *sf))
    _X2071(ctx) or _sweep(folder, '*.seq', wr)
    hcf = smap(slcf, have_assets) if have_assets is not None else None
    return mk('mod seq_files voices_missing', SEQ_MOD, wr, [sn for pk, sn in by_stem.values() if hcf is not None and pk in has_info
        and nany((wraps(a, 'sound/voice/%s/' % pk, _AUD_EXTS) for a in hcf))])

def _norm_asset_rel(raw, pfx, ext=''):
    s = _X4460(_QR9055.sub('/', _X4731(raw)))
    s = s if s.startswith(pfx) else pfx + s
    return s if not ext or s.endswith(ext) else s + ext

def _win_mod_files(mods_dir, mods, subs, end):
    return {slcf(relp(p, md)): (m, p) for m in mods for sub in subs
        if isd((d := (md := Path(mods_dir, m)) / sub)) for p in grglob(d) if isf(p) and cf_end(p.name, end)}

def _missing_bos_meshes(mods_dir, mods_low_to_high, have_nifs):
    have = smap(slcf, have_nifs)
    return [_X2496('code mod file mesh', mod, rel, nif)
        for rel, (mod, fp) in sitems(_win_mod_files(mods_dir, mods_low_to_high, ('',), '_swap.ini'))
        for ln in map(str.strip, _try('', rtext_s, fp).splitlines()) if ln and _X2497(ln)
        for m in _BOS_NIF_RX.finditer(last(_X4237(ln))) if (nif := _norm_asset_rel(m[0], 'meshes/')) not in have]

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
        elif is_text(o) and (s := o.strip()) and nany_in('*?', s) and k in _PBR_TEX_KEYS and (raw := _norm_asset_rel(s, '')) and _X2498(raw):
            sub = raw[9:] if (has_t := _X2499(raw)) else raw
            if (is_d := _X693(sub)) or '.' not in last(_X105(sub)):
                yield (sub, is_d, has_t)
    for rel, (mod, fp) in sitems(_win_mod_files(mods_dir, mods_low_to_high, _QT5221, '.json')):
        try:
            doc = _jl(rtext_s(fp))
        except _E_OV as exc:
            _X2500(out, 'PBR_INVALID_JSON', mod, rel, str(fp), _err(exc))
            continue
        for sub, is_d, has_t in suniq(walk(doc)):
            exts = ('',) if is_d else _PBR_EXTS
            pfxs = ('',) if is_d or _X2501(sub) else _QT5222
            if nany(('textures/{}{}{}'.format(p, sub, e) in have for e in exts for p in pfxs)) and (has_t or nany((sub + e in suf for e in exts))):
                _X2502(out, 'PBR_MISSING_DDS', mod, rel, str(fp), 'textures/' + (sub if is_d else sub + '.dds'))
    return out

def repair_pbr_jsons(findings, *, dry_run=False, ctx=None):
    return mk('hidden pgpatcher_stale dry_run', (hidden := [ps for ps in sorted({_X2503(r) for r in findings if is_dict(r) and _X66(r)})
        if isf((p := Path(ps))) and (dry_run or (_X914(p, _X219(p)) or True))]),
        bool(hidden and not dry_run and ctx is not None and _try(False, _X2062().stale, ctx, 'pgpatcher', err=Exception)),
        bool(dry_run))

def _scan_v1113_plugins(eff_order, visible, *, deleted_refs=None, want_xtel=True, want_alfr=True, skip_refs=False, mo2=None):
    del_refs = set(deleted_refs or ())
    xtels = {}
    lands = {}
    quests = {}

    def fks(k):
        return '%s:%06X' % k
    plist = [(pk, Path(it['path'] if is_dict(it) else it)) for nm in eff_order if (it := visible.get((pk := cf(nm)))) is not None]
    prewarm_gate_facts(_X3132(plist), mo2, save=bool(mo2))
    for pk, pp in plist:
        try:
            f = plugin_gate_facts(pp)
        except _READ_Z:
            continue
        if not skip_refs:
            for rk, is_del, xt in f['ref_ops']:
                if is_del:
                    del_refs.add(rk)
                    xtels.pop(rk, None)
                else:
                    del_refs.discard(rk)
                    if want_xtel and xt is not None:
                        xtels[rk] = (pk, xt[0], xt[1])
            if want_xtel:
                for lk, edges in f['lands']:
                    lands[lk] = (pk, *edges)
        if want_alfr:
            for rk, is_del, alfr in f['qust_ops']:
                if is_del:
                    quests.pop(rk, None)
                else:
                    quests[rk] = (pk, alfr)
    return mk('xtel seams alfr deleted_refs',
        [{**mk('code plugin ref target', code, pk, fks(rk), fks(tgt)), **ex} for rk, (pk, tgt, dz) in sitems(xtels) for cond, code, ex in (
            (tgt in del_refs, 'XTEL_DELETED_TARGET', {}),
            (not _isfinite(dz) or dz <= -20000.0, 'XTEL_INVALID_DEST', {'dest_z': dz}),
        ) if cond],
        [_X2504('code world cell neighbor plugin neighbor_plugin max_delta', fks(wk), [gx, gy], [nx_, ny_], pk, nbr[0], r2(d))
            for (wk, gx, gy), (pk, re_, _le, te, _be) in sitems(lands) for nx_, ny_, e1, ei in ((gx + 1, gy, re_, 2), (gx, gy + 1, te, 4))
            if (nbr := lands.get((wk, nx_, ny_))) is not None and (d := max((abs(a - b) * 8.0 for a, b in zip(e1, nbr[ei])))) > 128.0],
        [_X2505('code plugin quest target', pk, fks(qk), fks(t)) for qk, (pk, refs) in sitems(quests) for t in refs if t in del_refs],
        del_refs)

def _audit_xtel_and_vhgt(eff_order, visible, *, deleted_refs=None):
    return pick_k(_scan_v1113_plugins(eff_order, visible, deleted_refs=deleted_refs, want_alfr=False), _QT5223)

def _audit_qust_alfr(eff_order, visible, deleted_refs=None, *, _precomputed_refs=False):
    return _scan_v1113_plugins(eff_order, visible, deleted_refs=deleted_refs, want_xtel=False, skip_refs=_precomputed_refs)['alfr']

def audit_voice_fuz_headers(mods_dir, mods_low_to_high, bsa_files=()):
    out = []

    def add(c, m, f, r, k='reason'):
        out.append({'code': c, 'mod': m, 'file': f, k: r})
    loose_win = _win_mod_files(mods_dir, mods_low_to_high, _QT5224, _AUD_EXTS)
    for rel, (mod, fp) in sitems(loose_win):
        try:
            if (sz := fsz(fp)) <= 0:
                add('AUDIO_EMPTY_FILE', mod, rel, 'ZERO_BYTE_AUDIO')
            elif _X2506(rel):
                with _X74(fp) as h:
                    hdr = _X2507(h)
                if _X2508(hdr) or hdr[:4] != b'FUZE':
                    add('FUZ_BAD_HEADER', mod, rel, 'INVALID_FUZE_MAGIC')
                else:
                    if (lip := _X508(hdr)) == 0 and _X2459(rel) and not (
                            _X352((ps := sp_s(rel))) and any_in(_CREATURE_VOICE, ps[3])):
                        add('FUZ_ZERO_LIP', mod, rel, 0, 'lip_size')
                    if 12 + lip >= sz:
                        add('AUDIO_EMPTY_FILE', mod, rel, 'FUZ_NO_AUDIO_PAYLOAD')
        except OSError as exc:
            add('AUDIO_READ_ERROR', mod, rel, _err(exc))
    return out + [_X4238('code mod file reason', bmod, rel)
        for rel, (bmod, blen) in sitems({_X4458(e): (pn_of(b), _X2462(e) & 1073741823) for b in bsa_files
        for e in _try((), bsa_inventory, b, err=(*READ_ERRORS, ArchiveUnverified)) if cf_end(e['name'], _AUD_EXTS)}) if blen == 0 and rel not in loose_win]

def _collect_vfs_exts(ctx, ord_mods, bsas, exts):
    out = set()
    for rt in filter(isd, ([_X1464(ctx)] if _X48(ctx) else []) + [Path(mp(ctx), m) for m in ord_mods] + ([_ow(ctx)] if _X134(ctx) else [])):
        for dp, _, fns in _X1287(rt):
            for fn in fns:
                if cf_end(fn, exts): out.add(slcf(relp(Path(dp, fn), rt)))
    for b in bsas:
        for e in _try((), bsa_inventory, b, err=(*READ_ERRORS, ArchiveUnverified)):
            if cf_end(e['name'], exts): out.add(_X4458(e))
    return out

def run_v1113_static_gates(ctx, eff_order, visible, have_nifs=None, have_dds=None, *, dr_report=None, deleted_refs=None, emit_seq=True):
    mods_dir = mp(ctx)
    ord_mods = ordered_mods(ctx.profile_dir) if _X52(ctx) and _X4095(ctx) else []
    p_rank = {stcf(n): k for k, n in enumerate(eff_order)}
    tiers = ([(True, _X1464(ctx))] if _X48(ctx) else []) + [(False, Path(mods_dir, m)) for m in ord_mods] + (
        [(False, _ow(ctx))] if _X134(ctx) else [])
    win_b = {ncf(p): (i, is_data, p) for i, (is_data, rt) in enumerate(tiers) for p in _ls(rt, '*.bsa')}
    bsa_rows = []
    for bn, (i, is_data, p) in win_b.items():
        bs = stemcf(p)
        (_X4239(bsa_rows, False, i, bn, is_data, p) if not p_rank else
            ap(bsa_rows, p_rank[(ow := max(ms, key=len))], bs != ow, i, bn, is_data, p) if ((ms := [s for s in p_rank if _bsa_hit(bs, s)])) else
            ap(bsa_rows, -1, False, i, bn, is_data, p) if _X1467(bn) else
            None)
    bsa_rows.sort()
    vfs_bsas, mod_bsas = lmap(last, bsa_rows), [last(r) for r in bsa_rows if not r[-2]]
    if have_nifs is None or have_dds is None:
        got = _collect_vfs_exts(ctx, ord_mods, vfs_bsas, ((*(('.nif',) if have_nifs is None else ()), *(('.dds',) if have_dds is None else ()))))
        if have_nifs is None: have_nifs = {r for r in got if _X2295(r)}
        if have_dds is None: have_dds = {r for r in got if _X693(r)}
    bos = _missing_bos_meshes(mods_dir, ord_mods, have_nifs)
    pbr = _audit_pbr_jsons(mods_dir, ord_mods, have_dds)
    xt, sm, al = _X2510(_scan_v1113_plugins(eff_order, visible, deleted_refs=deleted_refs, mo2=None if _X2071(ctx) else _X134(ctx)))
    fuz = audit_voice_fuz_headers(mods_dir, ord_mods, mod_bsas)
    hw_d = {**as_dict(_X2511(ctx)),
        **_X453(as_dict(_X52(ctx) and read_json_or(_X4082(ctx), {})))}
    try:
        ui_vp = _X2512().lint_ui_viewport_bounds(
            mods_dir, ord_mods, _X2513(hw_d) or 1920, _X2514(hw_d) or 1080)
    except Exception as exc:
        ui_vp = {'ok': False, 'violations': [{'code': 'UI_VIEWPORT_ERROR', 'reason': _err(exc)}]}
    try:
        mpins = _X980().lint_mirror_pins()
    except Exception as exc:
        mpins = {'ok': False, 'errors': [{'code': 'MIRROR_PINS_ERROR', 'reason': _err(exc)}]}
    findings = [*bos, *pbr, *xt, *sm, *fuz, *al, *_X2515(as_dict(ui_vp)), *_X2516(as_dict(mpins))]
    return _X2517('schema ok udr seq bos_missing pbr_issues xtel_issues land_seams fuz_issues quest_alias_issues ui_viewport mirror_pins findings', not findings,
        build_udr_undelete_patch(ctx, dr_report, eff_order, visible) if dr_report is not None else None,
        build_seq_overrides(ctx, eff_order, visible) if emit_seq and _X358(ctx) else None,
        bos, pbr, xt, sm, fuz, al, ui_vp, mpins, findings)

def watched(ctx, entries):
    config = (root := REPO_ROOT) / 'config'
    mod_dir = mp(ctx)
    files = {
        **{'{}/{}'.format(pfx, p.name): p for pfx, ps in (
            ('config', (config / n for n in sorted(set(CONFIG_FILES) | smap(_X1180(), _ls(config, '*.json'))))),
            ('tools', sorted(_ls(root / 'tools', '*.py'))),
            ('profile', (pf(ctx, n) for n in OUTPUT_FILES)),
            ('state', sorted(_ls(_X2518(ctx), '*.json'))),
        ) for p in ps if (isf if pfx == 'config' else exi)(p)},
        **{f'qa_coc/{n}': p for n in _QT1076 if exi((p := root.joinpath('tools/qa_coc', n)))},
        **({'engine': exe} if isf((exe := _X1785(ctx))) else {}),
    }
    from modops_done import _grass_cache_status
    metadata = mk('selected members game_runtime profile grass_cache', sorted(smap(cfn, entries)), sorted((ncf(p) for p in mod_dir.iterdir() if isd(p))),
        _X4165(ctx), str(ctx.profile_dir), _grass_cache_status(ctx))
    absent_mods = []
    for e in entries:
        folder = mod_dir / (_c0 := e['name'])
        ban(is_link(folder), 'missing or linked managed mod: ' + _c0, OSError)
        if _X1281(folder):
            ban(nisd(folder), 'missing or linked managed mod: ' + _c0, OSError)
            if isf((receipt := folder / '.modops-install.json')):
                files['receipt/' + _c0] = receipt
        else:
            absent_mods.append(cfn(e))
    if absent_mods:
        metadata['absent_mods'] = sorted(absent_mods)
    return (metadata, files)
OVERLAY_MOD = 'ModOps - CHT Lstring Repair'

def cht_owned(name):
    return 'cht' in (f := cf(name)) or f.startswith(_QT3)

def _child(folder, name):
    return _named(_ls(folder), name)

def find_defects(mo2, enabled_lowest_first, *, skip=(OVERLAY_MOD,), owned=cht_owned, cache=None):
    owners = generator_owners(_X213(mo2))
    rows = []
    for item in plugin_paths(Path(mo2), None, cf_excl(enabled_lowest_first, cfs(skip))).values():
        mod, path = _X2519(item)
        if owned(mod) and not is_foreign_generator_output(path.name, mod, owners) and (st := _try(None, path.stat)) is not None:
            if (scan := cache.get((ident := (str(path), st.st_size, st.st_mtime_ns))) if cache is not None else None) is None:
                scan = ls_scan_plugin(path)
                if cache is not None:
                    cache[ident] = scan
            if (kind := classify(scan)) != 'ok':
                _X2520(rows, path.name, mod, path, kind, _X2166(scan), scan['ids'],
                    _X4240(scan), scan['errors'])
    return rows

def quarantine(ctx, entries, *, dry_run=False, now=None):
    result = {**_X2521(),
        'regenerate': any(_X2522((rows := scan(ctx, entries)))), 'mod': OW_QUARANTINE_MOD}
    if dry_run or not rows:
        if dry_run and rows:
            print('[overwrite] DRY-RUN: %s stale overwrite file(s) would be removed' % len(rows))
        return result
    stamp = _now_ts(now)
    overwrite = _ow(ctx)
    rt_dir = (mods := mp(ctx)) / RUNTIME_OUTPUT_MOD
    bak_dir = _X2441(ctx)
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
        if rsn == 'NESTED_DATA' and _X2325(_X2495(low_p), OW_USER_CONFIG_EXT):
            parent = _X529((stripped := _c0[5:] if _X2444(low_p) else _c0))[0]
            gen_s = {cfn(e) for e in entries if _X272(e)} | {cf(OW_QUARANTINE_MOD)}
            if (owner := None if _X92((owners := [f for f in (sorted(_real_dirs(mods)) if parent and isd(mods) else ()) if cfnin(f.name, gen_s)
                and isd(f / parent)])) or exi(owners[0] / stripped) else owners[0]) is not None:
                try:
                    _X2121(str(source), str(owner / stripped))
                except OSError:
                    pass
                else:
                    _X2523(result, _c0)
                    pfm('[overwrite] moved {} into {}', _c0, owner.name)
                    continue
        elif _X2524(rsn):
            try:
                size = fsz(source)
                source.unlink()
            except OSError:
                pass
            else:
                _X2525(result, _c0)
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
            dst = dst.with_name('{}.dup{}'.format(dst.name, (idx := idx + 1)))
        mkdirp(dst)
        digest = hash_file(source)
        size = fsz(source)
        _X2121(str(source), str(dst))
        _X2526(receipt, mk('path stored_as reason sha256 bytes at', _c0, relp(dst, folder), rsn, digest, size, stamp))
        _X2527(result, _c0)
        pfm('[overwrite] quarantined {} ({}) -> {}', _c0, rsn, OW_QUARANTINE_MOD)
    if routed_any:
        _finish_rt(ctx, rt_dir)
    if receipt is not None:
        _write_receipt(receipt_path, receipt)
    _prune_empty_dirs(overwrite)
    return result

def prune(mo2, enabled_lowest_first, *, dry=False, profile_dir=None):
    if nisd((repair := _X6(mo2, REPAIR_MOD))) or repair.is_symlink():
        return {'status': 'ABSENT'}
    if cfnin(REPAIR_MOD, cfs(enabled_lowest_first)):
        return {'status': 'DISABLED'}
    fp = fingerprint((work := _X2528().plan(mo2, enabled_lowest_first, profile_dir))['found'])
    if (_X21((old := read_json_dict((receipt := repair / REPAIR_RECEIPT))), REPAIR_SCHEMA)
        and _X308(old, fp) and _X2529(work) and _X2530(work)):
        return {'status': 'CURRENT'}
    counts = {'dropped': _X2531(work), 'restored': _X2532(work), 'kept': _X2533(work)}
    if dry:
        return {'status': 'DRY', **counts}
    for kind, src_map, base, dst in (('drop', work['live'], repair, work['store']), ('restore', *_X2534(work), repair)):
        for row in work[kind]:
            mkdirp((target := dst / (src := src_map[row['path'] if kind == 'drop' else row]).relative_to(base)))
            _X914(src, target)
    _prune_empty_dirs(repair)
    atomic_replace_bytes(receipt, enc_u(_jd(mk('schema fingerprint kept dropped', REPAIR_SCHEMA, fp,
        (kept_total := sum(_X2535(counts))), counts['dropped']), indent=1)))
    return mk('status dropped restored kept', 'PRUNED', *_X2536(counts), kept_total)

def collect_save_plugins(ctx, *, all_profiles=False):
    previous = raw_sc['entries'] if _X21((raw_sc := read_json_dict((cache_path := _X4241(ctx)))),
        SAVE_CACHE_SCHEMA) and _X477(raw_sc) else {}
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
        _X4242(reports, p)
    for idx, root in enumerate(roots):
        if _linked(root):
            unknown.append(f'SAVE_DIRECTORY_UNVERIFIED: {root}')
        elif isd(root):
            try:
                files, unsafe = _recursive_ini_saves(root) if idx == 0 else (_X2538(root), [])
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
                if is_dict((ent := previous.get(identity))) and _X2539(ent) and nany((nint(ent.get(ek)) or vne(ent, ek, getattr(stat, sk)) for ek,
                    sk in _QT300)):
                    fl_, lt_ = _X2540(ent)
                    if is_list(fl_) and is_list(lt_) and _X2541(fl_) and lle(lt_, MAX_LIGHT):
                        both = fl_ + lt_
                        if nany((ntext(n) or not n or '\x00' in n or not cf_end(n, PLUGIN_EXTS) for n in both)) and leq(
                            cfs(both), len(both)) and _X2542(ent, sha256_json([fl_, lt_])):
                            detail = {'verified': True, 'full': list(fl_), 'light': list(lt_)}
                if detail is None:
                    detail = save_details(file)
                    if (parsed_saves := parsed_saves + 1) % 25 == 0:
                        _pfm('[saves] scanned {} save headers (cold parse; cache hits omitted)', parsed_saves)
                    if (st2 := _try(None, file.stat)) is None or any((getattr(st2, k) != getattr(stat, k) for k in _QT2)):
                        detail = _unverified_save()
                if _X2543(detail):
                    fail_row(file)
                else:
                    full, light = _X408(detail)
                    _X2544(reports, file, True, len(full), len(light))
                    latest[identity] = _X2116('verified mtime_ns ctime_ns size full light names_sha256', *_X4932()(stat),
                        full, light, sha256_json([full, light]))
                    plugins.update(map(cf, full + light))
    if latest != previous:
        try:
            write_json(cache_path, {'schema': SAVE_CACHE_SCHEMA, 'entries': latest}, sort_keys=False)
        except OSError:
            pass
    return (plugins, unknown, reports)
LEAN_SCHEMA = 'modops.lean.v1'
_META_FILES = _X2545(_VT)
_UNSAFE_SHADOW_EXT = _X2546(_VT)

def _prof_dirs(ctx):
    return _rls(_X1212(ctx))

def _is_repo_cat(ctx):
    return _X4531(ctx) or _X2547(ctx.catalogue) or pres(ctx.catalogue) == (_modops().ROOT / 'config/modlist-catalog.json').resolve()

def os_backup_victims(ctx):
    out = []
    for folder in filter(isd, (*_prof_dirs(ctx), ctx.backup)):
        files = sk((p for p in _X2548(folder) if _rfile(p)), lambda p: (_mtime(p), p.name), rev=True)
        seen_steps = set()
        keep = {_X300(non_empty)} if (non_empty := [(p, s) for p in files if _X2549((d := read_json_dict(p)))
            and (s := d['steps'])]) else set()
        for p, steps in reversed(non_empty):
            if (names := {_X228(s) for s in steps if _X137(s)} - seen_steps):
                keep.add(p)
                seen_steps |= names
        out += [(p, folder) for p in files if p not in keep]
    return out

def retired_owned_mod_victims(ctx, entries):
    if _X4531(ctx) or nisf(ctx.catalogue) or _X2551((raw := read_json_dict(ctx.catalogue))):
        return []
    disabled = {cfn(e) for e in raw['entries'] if is_dict(e) and _X227(e) and _X46(e) is False and _X2552(e)} - (
        {cfn(e) for e in entries or () if _X137(e)} | _profile_modlists(ctx, exclude=ctx.profile_dir)
        | _try(set(), _X1125().switched_off, ctx))
    is_imm = _X959().is_adopted_immutable
    return [f for f in sorted(_ls(mp(ctx))) if _rdir(f) and ncf(f) in disabled and not is_imm(f.name, ctx) and isf(f / '.modops-install.json')]

def shadowed_mod_victims(ctx, entries):
    if not entries or _X4243(ctx) or _is_repo_cat(ctx):
        return []
    by_name = {cfn(e): e for e in entries if _X137(e)}
    depended = ({cf(r) for e in entries if is_dict(e) for k in _QT1077 for r in (e.get(k) if gt_l(e, k) else [e[k]] if gt_s(e, k) else ())}
        | {cf(_X339(x, x)) for x in _X2553(read_json_dict(ctx.catalogue)) if x}
        | _profile_modlists(ctx, exclude=ctx.profile_dir))
    mods = mp(ctx)
    seen = set()
    victims = []

    def _scan_mod_rels(name):
        entry = by_name.get((low := cf(name)))
        return None if (not _rdir((folder := mods / name)) or (entry and _X2554(entry)) or _X381(name)
            or low.endswith(_QT1079) or any((isf(folder / r) for r in (*GENERATOR_RECEIPTS, '.modops-repair.json')))) else (
            folder, entry, low, (rels := [r for r, _e in scan_tree(folder, skip_dirs=_QT155) if _X2555(r) and r not in _META_FILES]),
            nany((r.endswith(_UNSAFE_SHADOW_EXT) for r in rels)))
    for folder, entry, low, rels, safe in lflt(None, pmap(_scan_mod_rels, reversed(ordered_mods(ctx.profile_dir)))):
        if safe and rels and entry and not _X959().is_adopted_immutable(entry, ctx) and low not in depended and isf(
            folder / '.modops-install.json') and all_in(rels, seen):
            victims.append(folder)
        else:
            seen.update(rels)
    return victims

def work_victims(ctx, now):
    auto = _X2556(ctx)
    rows = []

    def done(name):
        return _X241(read_json_dict(pf(ctx, 'modops-%s-auto.json' % name)))
    if done('lod'):
        ld = auto / 'lod'
        rows += [(p, ld) for p in _rls(ld)] + [(p, p.parent) for d in _rls(ctx.tools) if _X4244(d)
            for p in (d / 'TexGen_Output', d / 'DynDOLOD_Output', d / 'Edit Scripts/Export') if isd(p)]
    if done('easynpc') and isd((eo := auto / 'easynpc/output')):
        ap(rows, eo, eo.parent)
    if (local := env('LOCALAPPDATA')):
        rows += [(p, p.parent) for p in _X2558(_X4245(local)) if isd(p) and now - fmtime(p) > 1209600]
    if (unpacked := _ls((cache := _X2559(ctx)), '*.decomp')):
        archives = {ncf(p) for root in (*_X4246(ctx), *([_X1464(ctx)] if _X48(ctx) else [])) if isd(root) for p in _X598(root)}
        rows += [(p, cache) for p in unpacked if archives and _X4247(p) not in archives]
    bak_r = set((tmp_roots := [Path(f) if f else None for f in (ctx.profile_dir, _X2405(ctx), ctx.backup, _X366(ctx),
        _X31(ctx))])[:2])
    dl_r = set(tmp_roots[3:])
    for folder in filter(_rdir, dict.fromkeys(lflt(None, tmp_roots))):
        for p in _ls(folder):
            if _rfile(p) and now - _mtime(p) > TEMP_MAX_AGE and ((low := ncf(p)).endswith(_QT1) or (folder in bak_r and low.endswith(_QT_BAK))
                or (folder in dl_r and low.endswith(_QT_ARC_META) and (base := p.name[:-5]) and nany((exi(p.with_name(base + s)) for s in _QT304)))):
                ap(rows, p, folder)
    return rows + [(p, r) for r in dict.fromkeys(map(Path, lflt(None, (_X2405(ctx), _X416(ctx))))) if _rdir(r)
        for p in _ls(r, '__pycache__', True) if _rdir(p)]

def lean_run(ctx, *, dry=None, now=None, runner_dir='auto', temp_dir=None, protect=(), entries=None):
    stamp = _now_ts(now)
    sk_ = (state := _Run((dry := bool(ctx.dry) if dry is None else dry))).kept
    protected = cfs(map(pn_of, protect))

    def drop(paths, root, rule):
        for p in paths:
            inc(sk_, rule + '_protected') if ncf(p) in protected else state.remove(p, root, rule)
    kept_qa = 0
    for root in [profile / sub for profile in _prof_dirs(ctx) for sub in _QT0] + ([_X2561(ctx)] if _X312(ctx) else []):
        if isd(root):
            victims, kept = qa_run_victims(root, KEEP_QA_RUNS)
            kept_qa += len(kept)
            drop(victims, root, 'qa_evidence')
    sk_['qa_runs'] = kept_qa
    if (runner := default_runner(ctx) if runner_dir == 'auto' else Path(runner_dir) if runner_dir else None) is not None and isd(runner):
        victims, sk_['runner_runs'] = runner_victims(runner)
        drop(victims, runner, 'runner_log')
    victims, kept = backup_victims(ctx)
    _X2562(sk_, _X4248(kept), _X4249(kept))
    drop(victims, ctx.backup, 'backup')
    drop(temp_victims((temp := Path(temp_dir) if temp_dir else Path(_X1142())), stamp), temp, 'temp')
    if temp_dir is None and (local := env('LOCALAPPDATA')) and _rdir((stale := _X2563(local))):
        try:
            _X1025(stale)
        except OSError as exc:
            _X2564(state.failed, str(stale), 'models_temp', ename(exc))
        else:
            drop(temp_victims(stale, stamp), stale, 'models_temp')
    for items, rule in ((replace_snapshot_victims(ctx, stamp), 'replace_snapshot'), (work_victims(ctx, stamp), 'work_copy'),
        (os_backup_victims(ctx), 'os_backup')):
        for path, root in items:
            drop((path,), root, rule)
    routed_ow = try_or(lambda: route_overwrite_runtime(ctx, dry_run=dry, include_ffc=False),
        mk('routed backed_up mod', [], [], RUNTIME_OUTPUT_MOD), OSError)
    cleaned = try_or(lambda: cleanup(ctx, dry_run=dry, now=stamp), _X2447(), OSError)
    if (_c1 := cleaned['files']):
        _X2565(state.removed, str(mp(ctx, OW_QUARANTINE_MOD)), 'overwrite_quarantine', _c1, (_c2 := cleaned['bytes']))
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
        drop([f for f in sorted(_ls(mod_d)) if _rdir(f) and ncf(f) not in keep_all and _X597(f.name) and _X4618(f)],
            mod_d, 'empty_mod')
        drop((retired := retired_owned_mod_victims(ctx, entries)), mod_d, 'retired_mod')
        drop((shadowed := shadowed_mod_victims(ctx, entries)), mod_d, 'shadowed_mod')
        if not dry and (gone := [p.name for p in (*retired, *shadowed) if nexi(p)]):
            _try(None, _modops().drop_modlist_entries, ctx, gone)
            if (shad_keys := {ncf(p) for p in shadowed if nexi(p)}) and not _is_repo_cat(ctx):
                try:
                    for row in _X167((raw := read_json(_c0))):
                        if is_dict(row) and _X45(row) in shad_keys:
                            upd_k(row, 'enabled exclude_reason', *_QT157)
                            _X2566(row)
                    _modops().write_catalogue(_c0, raw)
                except _E_OV:
                    pass
    unknown = []
    dl_roots = lflt(None, (ctx.downloads, _X31(ctx)))
    if entries is not None and amap(isd, dl_roots):
        m = _modops()
        seen_rm = _X2337(state.removed)
        try:
            spent, unknown = m.archive_victims(ctx, entries)
            for p in [*(q for arc in (_X522(spent) if dry else m.record_spent(ctx, spent)) for q in (arc, _X180(arc)) if isf(q)),
                *m.stale_partials(ctx)]:
                if str(p) not in seen_rm:
                    drop((p,), p.parent, 'archive')
        except _E_OVKT:
            pass
        for root in dl_roots:
            qd = root / m.QUARANTINE_DIR
            drop([p for p in _ls(qd) if isf(p) and p.name != 'quarantine.json' and stamp - _mtime(p) > 604800], qd, 'quarantine')
        drop(_X1124(_c0.parent.glob(_c0.name + '.backup-2*'), _X1180())[3:], _c0.parent, 'catalogue_backup')
    empty_o = _X2567()
    report = mk('schema dry_run removed_files removed_bytes removed failed kept orphans_reported overwrite_quarantine overwrite_routed', LEAN_SCHEMA, dry,
        *_X4926()(state), sk_,
        (orphans := try_or(lambda: {'mods': names(_X2568(_modops()._prune_plan(ctx, entries, False))),
            'archives': [{'name': p.name, 'bytes': fsz(p)} for p in unknown]}, empty_o) if entries is not None else empty_o), cleaned, routed_ow)
    if isd(ctx.profile_dir) and not dry:
        _try(None, _modops().write_json, _X2569(ctx), report)
    freed = Counter()
    for row in state.removed:
        freed[vp(row, 'path').drive.upper() or '/'] += row['bytes']
    print('[lean] %s空間：' % ('可以釋放' if dry else '已釋放')
        + (_X1861(('{} {:.2f} GB'.format(d, n / 1073741824) for d, n in sitems(freed))) or '沒有多餘的檔案')
        + ('（%s 個檔案）' % state.files if state.files else '')
        + ('；保留 {:.2f} GB 已無法再下載的壓縮檔'.format(n / 1073741824) if (n := _X2570(ctx)) else ''))
    if _X4616(orphans):
        pfm('[lean] 只回報、不刪除：{} 個來源不明的模組資料夾、{} 個來源不明的壓縮檔（{:.2f} GB）', _X390(orphans), _X1917(orphans), _X2571(orphans['archives']) / 1073741824)
    return report

def face_coverage(produced, esp_name, mods_dir, mods_lowest_first, game_data=None, plugin_names=None, output_mod=None, implicit=None):
    result = {**_X2572(),
        'overrides': len((model := FaceModel(mods_dir, mods_lowest_first, game_data, plugin_names, _named(_X2573(produced), esp_name),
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
                        _X2574(result, mk('edid form winner facegen fields', row['edid'], fk, win,
                            '{} ({})'.format(plugin, _X932(geom[:2])), sorted(diff)))
                    else:
                        result['tint_only'] += 1
            elif _X1208(with_output, key) == 'mismatch' and verdict != 'mismatch':
                _, owin, orow, odiff, ogeom = with_output[key]
                vapp(result, 'inherited_tint' if odiff == {'TINT'} and owin == own and any(((rec := r.get(key)) is not None
                    and 'TINT' not in face_diff(rec, orow, model.tables) for n, r in _X4781(model) if n != own)) else 'new_mismatches',
                    mk('edid form winner fields without better_without', orow['edid'], fk, owin, sorted(odiff),
                        verdict, owin == own and _X2575(ogeom)))
            inc(counts, verdict)
        result['on' if on else 'off'] = counts
    if (later := _X2576(result['new_mismatches'], own)):
        _X2577(result, (lff := _X4250(later,
            {'%s:%s' % k for k, _, s, _ in _X4461().detect(model) if s})), excl(result['new_mismatches'], lff))
    result['regression'] = _X2578(result)
    return result

def assess_output(produced, log_text, esp_name=ESP_NAME, context=None):
    verdict = _X2579()
    if (esp := _named(_X2580((produced := Path(produced))), esp_name)) is None:
        return {**verdict, 'problems': ['MERGED_PLUGIN_MISSING']}
    try:
        masters, npcs, _ = read_plugin(esp)
    except READ_ERRORS as exc:
        return {**verdict, 'problems': ['MERGED_PLUGIN_UNREADABLE: ' + ename(exc)]}
    _X2581(verdict, len(npcs), sorted((failed := smap(_X436, FAILED_RE.finditer(log_text or '')))),
        (fm := sorted((m for m in masters if cfin(m, failed)))))
    if fm:
        _X2582(verdict, 'ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: ' + jc(fm))
    if failed:
        ns = cfl(masters) + [ncf(esp)]
        _X2583(verdict, len((wanted := {_npc_k(ns, f) for f in npcs})) - (_c0 := len((missing := wanted - facegen_keys(produced)))),
            _c0)
        if missing and not fm:
            _X2582(verdict, 'FACEGEN_MISSING: {} of {} overridden NPCs while analysis failed for '.format(_c0, len(wanted)) + jcs(failed))
    if context:
        try:
            verdict['face_coverage'] = cover = face_coverage(produced, esp.name, *_X2584(context),
                *_X2585(context))
            if (new := cover['new_mismatches']):
                _X2582(verdict,
                    'FACE_COVERAGE_REGRESSION: the output adds face/facegen mismatches on {} NPC(s): {}{} ({} with it, {} without)'.format(
                        len(new), jc(('{} {} ({})'.format(*_X4251(m), _X4463(m)) for m in new[:10])),
                        ', ...' if _X1627(new) else '', _X4252(cover['on']), _X4252(cover['off'])))
        except (OSError, ValueError, _SE, ImportError) as exc:
            _X2582(verdict, 'FACE_COVERAGE_UNREADABLE: ' + ename(exc))
    verdict['complete'] = _X2586(verdict)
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
        _pki('<I', out, 34, _X1010(_X4253(out) - gone))
    atomic_replace_bytes(esp, bytes(out))
    return gone

def assess_and_trim(produced, log_text, context):
    verdict = assess_output(produced, log_text, context=context)
    if not (worse := {_X4465(m) for m in _X2587(_X4254(verdict)) if m['better_without']}):
        return verdict
    pfm('[autogen] easynpc: {} NPC(s) look right only without it and were left out', drop_npcs(_named(_X2573(produced), ESP_NAME), worse))
    return {**assess_output(produced, log_text, context=context), 'left_out': sorted((_X2588(k) for k in worse))}

def compat_summary(report):
    return (
        '[compat] runtime {}: {}; UNREADABLE paths={}; duplicate DLLs={}; version drift={}{}'.format(
            report['runtime'], jc(('{}={}'.format(k, _X2589(report, k)) for k in _QT1080)),
            report['unreadable_count'], _X2590(report), sum_m(_X2591, report['mods']),
            '\n[compat] intentional_dll_overrides: ' + _X1126(('{}: {} overrides '.format(*_X2271(i))
                + jc((n for n in i['providers'] if _X2682(i, n))) for i in ov)) if (ov := _X2592(report)) else '',
        )
    )

def dr_summary(report):
    return (
        '[deleted] {}: winning deleted navmeshes {} (official {}, overridden {}); '
        'winning deleted references {}, persistent {}; blocking: {}; load-order cache {}'.format(
            report['status'], _X2593((nav := report['navmesh'])), _X2594(nav), _X2595(nav),
            _X2596(report), len(_X2597(report)),
            jcs(_X1311(report['blocking'])) or 'none', _X2598(report),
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
    if (drows := lflt(is_dict, rows) if is_list((rows := _X2089(report))) else None) is None or _X378(report) or _X2599(report) or _X2600(drows):
        return out('UNVERIFIED', None, None, None, None, {})
    mods = sdict(Counter((_X338(r) for r in _X2601(drows))))
    mm = _X2602(drows)
    nc = _X1463(report) or sum(1 for r in drows if _X2603(r))
    return out('FAIL' if (total := _X4654(mods)) or mm or nc else 'PASS', total, mm, sum((n for m, n in mods.items() if 'pgpatcher' in cf(m))),
        sum((n for m, n in mods.items() if 'dyndolod output' in cf(m))), mods)

def gate_line(gate):
    return (
        '[textures] GATE purple outside allowlist UNVERIFIED (scan incomplete)' if _X2604(gate)
        else '[textures] GATE purple outside allowlist 0 PASS' if _X1860(gate)
        else '[textures] GATE purple outside allowlist {} FAIL (PGPatcher Output {}; top: {}); review before sign-off'.format(
            *_X2605(gate),
            jc(('{} {}'.format(m, n) for m, n in sk(_X2606(gate), lambda kv: (-kv[1], kv[0]))[:5])),
        )
    )

def pgpatcher_purple_signature(profile_dir):
    if nlist((rows := _X2607((report := read_json_dict(Path(profile_dir, 'modops-textures.json')))))) or _X378(report):
        return
    return _X4163(meshes + [PGPATCHER_RERUN_TOKEN]) if (meshes := sorted((_X2608(r) for r in rows if is_dict(r) and _X274(r) and ('pgpatcher' in _X243(r))))) else None

def profile_winners(ctx):
    return (read_plugin_list(_X1271(ctx), active_only=True), plugin_paths(m2(ctx), gm(ctx) if ctx.game else None, ordered_mods(pf(ctx))))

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
