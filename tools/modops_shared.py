"""Shared file, process, lease, and MO2 helpers for ModOps tools."""
import copy, ctypes, functools, hashlib, importlib, json, marshal, math, operator as _op, os, re
import secrets, shutil, stat, struct, subprocess, sys, tempfile, threading, time, weakref, zlib
from ctypes import wintypes
from contextlib import contextmanager
from pathlib import Path
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure") and getattr(_s, "encoding", "").casefold().replace("_", "-") != "utf-8":
        _s.reconfigure(encoding="utf-8", errors="replace")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LEASE_MAX_TTL = 86400
_LEASE_IO_TIMEOUT = 0.75
OWNER_SUFFIX = ".modops-owner.json"
_HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")
_PRIVATE_DESKTOP_RE = re.compile(r"DBWPrivate-[0-9a-f]{32}\Z")
class DesktopLeaseError(RuntimeError): pass
@contextmanager
def inherited_temp_dir(parent, prefix):
    parent = Path(parent)
    chk(is_text(prefix) and prefix and "/" not in prefix and "\\" not in prefix, "invalid inherited temporary directory prefix")
    for _ in range(32):
        stage = parent / (prefix + secrets.token_hex(10))
        try:
            os.mkdir(stage)
            break
        except FileExistsError: continue
    else: raise FileExistsError("could not allocate inherited temporary directory")
    def unlock(func, path, _exc):
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
        func(path)
    try: yield stage
    finally:
        orig = sys.exc_info()[1]
        try: shutil.rmtree(stage, onerror=unlock)
        except Exception as exc:
            msg = f"could not clean inherited staging directory {stage}: {exc}"
            if orig is not None and hasattr(orig, "add_note"): orig.add_note(msg)
            print(f"[temp] warning: {msg}", file=sys.stderr)
_upf_s, _G = struct.unpack_from, globals()
def sha256_bytes(data): return hashlib.sha256(data).hexdigest()
def sha256_json(obj): return sha256_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8"))
_HASH_MEMO, _HASH_LOADED, _HASH_DIRTY, _HASH_LOCK = {}, set(), False, threading.Lock()
_SHARED_POOL, _POOL_LOCK, _IN_PMAP = None, threading.Lock(), threading.local()
_REGISTERED_CACHES, _CACHE_REG_LOCK = [], threading.Lock()
_PRIMITIVE_TYPES = (int, float, str, bytes, bool, type(None))


def _lz4_block_into(src, out, limit, floor=0):
    mv = memoryview(src)
    pos = 0
    n = len(mv)
    def _len(v):
        nonlocal pos
        if v == 15:
            extra = 255
            while extra == 255:
                ban(pos >= n, "truncated LZ4 length")
                extra = mv[pos]
                pos += 1
                v += extra
        return v
    while pos < n:
        tok = mv[pos]
        pos += 1
        cnt = _len(tok >> 4)
        ban(pos + cnt > n or len(out) + cnt > limit, "LZ4 literal exceeds bounds")
        out.extend(mv[pos : pos + cnt])
        pos += cnt
        if pos == n: break
        ban(pos + 2 > n, "truncated LZ4 match")
        off = mv[pos] | (mv[pos + 1] << 8)
        pos += 2
        cnt = _len(tok & 15) + 4
        ban(not off or off > len(out) - floor or len(out) + cnt > limit, "LZ4 match exceeds bounds")
        start = len(out) - off
        while cnt:
            take = min(len(out) - start, cnt)
            out.extend(out[start : start + take])
            cnt -= take


_XXP1, _XXP2, _XXP3, _XXP4, _XXP5, _U32 = 2654435761, 2246822519, 3266489917, 668265263, 374761393, 0xFFFFFFFF


def _rotl32(x, r): return ((x << r) | (x >> (32 - r))) & _U32


def _xxh32(data, seed=0):
    mv = memoryview(data)
    n = len(data)
    pos = 0
    if n >= 16:
        v = [seed + d & _U32 for d in (_XXP1 + _XXP2, _XXP2, 0, -_XXP1)]
        while pos <= n - 16:
            v = [_rotl32(a + x * _XXP2 & _U32, 13) * _XXP1 & _U32 for a, x in zip(v, _upf_s('<4I', mv, pos))]
            pos += 16
        h = sum((_rotl32(x, r) for x, r in zip(v, (1, 7, 12, 18)))) & _U32
    else:
        h = seed + _XXP5 & _U32
    h = h + n & _U32
    while pos + 4 <= n:
        h = _rotl32(h + u32(mv, pos) * _XXP3 & _U32, 17) * _XXP4 & _U32
        pos += 4
    while pos < n:
        h = _rotl32(h + mv[pos] * _XXP5 & _U32, 11) * _XXP1 & _U32
        pos += 1
    for sh, pm in ((15, _XXP2), (13, _XXP3)):
        h = (h ^ h >> sh) * pm & _U32
    return (h ^ h >> 16) & _U32


def lz4_decompress_block(src, uncompressed_size, *, exact=False):
    ban(uncompressed_size < 0, 'negative LZ4 uncompressed_size')
    _lz4_block_into(src, (out := bytearray()), uncompressed_size)
    ban(exact and lne(out, uncompressed_size), 'LZ4 block expanded size mismatch')
    return bytes(out)


def lz4_decompress_frame(data, *, max_size=128 << 20):
    mv, n, pos, out = memoryview(data), len(data), 0, bytearray()
    chk(n >= 7, 'invalid LZ4 frame')
    while pos < n:
        chk(pos + 4 <= n, 'truncated LZ4 frame magic')
        if 0x184D2A50 <= (magic := u32(mv, pos)) <= 0x184D2A5F:
            chk(pos + 8 <= n and pos + 8 + (skip_sz := u32(mv, pos + 4)) <= n, 'truncated LZ4 skippable frame')
            pos += 8 + skip_sz
            continue
        chk(magic == 0x184D2204 and pos + 7 <= n, 'invalid LZ4 frame magic')
        flg, bd = mv[hs := pos + 4], mv[pos + 5]
        chk(flg >> 6 == 1 and not flg & 3 and not bd & 143 and (bcode := bd >> 4 & 7) in _LZ4_BLK_MAX, 'unsupported LZ4 frame header')
        pos, declared = hs + 2, None
        if flg & 8:
            chk(pos + 9 <= n and len(out) + (declared := u64(mv, pos)) <= max_size, 'LZ4 content size invalid')
            pos += 8
        chk(pos < n and _xxh32(mv[hs:pos]) >> 8 & 255 == mv[pos], 'LZ4 header checksum mismatch')
        pos, fstart, b_indep, b_cksum, bmax = pos + 1, len(out), bool(flg & 32), bool(flg & 16), _LZ4_BLK_MAX[bcode]
        limit = fstart + declared if declared is not None else max_size
        while True:
            chk(pos + 4 <= n, 'truncated LZ4 block header')
            hdr, pos = u32(mv, pos), pos + 4
            if not hdr: break
            chk((sz := hdr & 0x7FFFFFFF) <= bmax and pos + sz <= n, 'LZ4 block exceeds bounds')
            blk, pos = mv[pos:pos + sz], pos + sz
            if b_cksum:
                chk(pos + 4 <= n and _xxh32(blk) == u32(mv, pos), 'LZ4 block checksum mismatch')
                pos += 4
            if hdr & 0x80000000:
                chk(len(out) + sz <= limit, 'LZ4 raw block exceeds limit')
                out.extend(blk)
            else: _lz4_block_into(blk, out, limit, len(out) if b_indep else max(fstart, len(out) - 65536))
        if flg & 4:
            chk(pos + 4 <= n and _xxh32(memoryview(out)[fstart:]) == u32(mv, pos), 'LZ4 content checksum mismatch')
            pos += 4
        chk(declared is None or len(out) - fstart == declared, 'LZ4 frame size mismatch')
    return bytes(out)


def _safe_copy(val):
    return val if (t := type(val)) in _PRIMITIVE_TYPES else (val if all((type(x) in _PRIMITIVE_TYPES for x in val)) else tuple(map(_safe_copy,
        val))) if t is tuple else {_safe_copy(k): _safe_copy(v) for k, v in val.items()} if t is dict else list(map(_safe_copy,
        val)) if t is list else smap(_safe_copy, val) if t is set else copy.deepcopy(val)


def _rd_meth(s, fn):
    with s._lock: return fn(s._data)
class StatMemo:
    def __init__(self, max_entries=4096, *, copy_on_return=True, racy_window_ns=50_000_000, small_sha_bytes=65536):
        self._lock, self._data, self._inflight, self._epoch = threading.Lock(), {}, {}, 0
        self._max_entries, self._copy_on_return, self._racy_window_ns, self._small_sha_bytes = max(1, int(max_entries)), bool(copy_on_return), int(racy_window_ns), int(small_sha_bytes)
        with _CACHE_REG_LOCK: _REGISTERED_CACHES.append(weakref.WeakMethod(self.clear))
    def _wr(self, fn):
        with self._lock:
            self._epoch += 1
            return fn(self._data)
    def __len__(s): return _rd_meth(s, len)
    def __bool__(s): return _rd_meth(s, bool)
    def __contains__(s, k): return _rd_meth(s, lambda d: k in d)
    def __iter__(s): return _rd_meth(s, lambda d: iter(list(d)))
    def __getitem__(s, k): return _rd_meth(s, lambda d: d[k])
    def copy(s): return _rd_meth(s, dict)
    def clear(s): return s._wr(dict.clear)
    def update(s, *a, **kw): return s._wr(lambda d: d.update(*a, **kw))
    def __setitem__(s, k, v): return s._wr(lambda d: d.__setitem__(k, v))
    def __delitem__(s, k): return s._wr(lambda d: d.__delitem__(k))
    def stat_key(self, path):
        try:
            st, mft_ns, now_ns = os.stat(path), __import__("modops_win32").mft_change_time_ns(path), time.time_ns()
            chg_ns = mft_ns if mft_ns is not None else (st.st_ctime_ns if os.name != "nt" and st.st_ino else None)
            if (st.st_size <= self._small_sha_bytes or not st.st_ino or chg_ns is None
                    or abs(now_ns - st.st_mtime_ns) < self._racy_window_ns or (mft_ns is not None and abs(now_ns - mft_ns) < self._racy_window_ns)):
                if st.st_size > max(self._small_sha_bytes, 4 << 20): return
                sha = sha256_bytes(rbytes(path))
            else: sha = None
            return (os.path.normcase(os.path.abspath(path)), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, chg_ns, sha)
        except OSError: return
    def get_or_compute(self, path, factory, *, extra_key=None):
        if (skey := self.stat_key(path)) is None: return factory(path)
        key, tid = skey if extra_key is None else (skey, extra_key), threading.get_ident()
        while True:
            with self._lock:
                if key in self._data:
                    v = self._data[key]
                    return _safe_copy(v) if self._copy_on_return else v
                if (w := self._inflight.get(key)) is not None:
                    ban(w[1] == tid, f"StatMemo re-entrant compute for {path}", RuntimeError)
                    ev = w[0]
                else:
                    ev, start_epoch = threading.Event(), self._epoch
                    self._inflight[key] = (ev, tid)
                    break
            ev.wait()
        computed = False
        try:
            val = factory(path)
            stored, ret = (_safe_copy(val), _safe_copy(val)) if self._copy_on_return else (val, val)
            computed = True
            return ret
        finally:
            with self._lock:
                try:
                    if computed and self._epoch == start_epoch:
                        if lge(self._data, self._max_entries):
                            for old in list(self._data)[:max(1, len(self._data) // 4)]: del self._data[old]
                        self._data[key] = stored
                finally:
                    self._inflight.pop(key, None)
                    ev.set()
    get = get_or_compute


def register_cache(clear_fn):
    try:
        ref = weakref.WeakMethod(clear_fn)
    except TypeError:

        def ref(fn=clear_fn):
            return fn
    with _CACHE_REG_LOCK:
        _REGISTERED_CACHES.append(ref)
    return clear_fn


def disk_memo(tag, key_obj, build, *, check=None):
    pdir = os.environ.get('PYTHONPYCACHEPREFIX')
    safe_tag = ''.join((ch if ch.isalnum() or ch in '_-' else '_' for ch in str(tag)))
    if (cp := (Path(pdir, 'dbw-{}-{}.marshal'.format(safe_tag, sha256_json([sys.implementation.cache_tag, marshal.version,
        key_obj])[:20])) if pdir else None)) is not None:
        try:
            val = marshal.loads(cp.read_bytes())
            if check is None or check(val):
                return val
        except Exception:
            pass
    val = build()
    if cp is not None:
        try:
            atomic_replace_bytes(cp, marshal.dumps(val), make_parents=True)
        except (OSError, ValueError, TypeError):
            pass
    return val


def clear_all_caches():
    global _HASH_DIRTY
    with _HASH_LOCK:
        _HASH_MEMO.clear()
        _HASH_LOADED.clear()
        _HASH_DIRTY = False
    _qa_tables.cache_clear()
    owner_texts.cache_clear()
    with _CACHE_REG_LOCK:
        _REGISTERED_CACHES[:] = (live := [r for r in _REGISTERED_CACHES if r() is not None])
        callbacks = [fn for r in live if (fn := r()) is not None]
    for fn in callbacks:
        fn()


def iter_tes4_headers(paths, *, strict=False, max_header_bytes=16 << 20, require_hedr=True):
    """Stream ONLY TES4 header bytes for each plugin path (never reads full multi-MB ESP bodies)."""
    for raw_path in paths:
        p = Path(raw_path)
        try:
            with p.open('rb') as fh:
                chk(lge((head := fh.read(24)), 24) and head.startswith(b'TES4'), 'not a TES4 plugin')
                size, flags, _fid, _vc1, form_ver, _vc2 = _upf_s('<IIIIHH', head, 4)
                chk(size <= max_header_bytes and leq((body := fh.read(size)), size), 'bad TES4 header size')
            if flags & 262144:
                chk(lge(body, 4) and (usz := u32(body)) <= max_header_bytes, 'bad compressed TES4 header')
                zd = zlib.decompressobj()
                chk(leq((body := zd.decompress(body[4:], usz + 1)), usz) and (not zd.unconsumed_tail), 'TES4 zlib size mismatch')
            pos = 0
            masters = []
            ver = num_recs = next_id = ext_sz = None
            bn = len(body)
            while pos + 6 <= bn:
                tag = body[pos:pos + 4]
                sz = u16(body, pos + 4)
                pos += 6
                if tag == b'XXXX':
                    chk(sz == 4 and pos + 4 <= bn and (ext_sz is None), 'invalid TES4 XXXX')
                    ext_sz = u32(body, pos)
                    pos += 4
                    continue
                if ext_sz is not None:
                    sz, ext_sz = (ext_sz, None)
                chk(pos + sz <= bn, 'truncated TES4 subrecord')
                data = body[pos:pos + sz]
                pos += sz
                if tag == b'HEDR':
                    chk(lge(data, 12), 'truncated TES4 HEDR')
                    ver, num_recs, next_id = _upf_s('<fII', data, 0)
                elif tag == b'MAST':
                    raw_m = data.split(b'\x00', 1)[0]
                    try:
                        m_name = dec_u(raw_m)
                    except UnicodeDecodeError:
                        m_name = raw_m.decode('cp1252')
                    chk(m_name, 'empty TES4 MAST')
                    masters.append(m_name)
            chk(pos == bn and ext_sz is None and (ver is None or math.isfinite(ver)) and (not require_hedr or ver is not None)
                and (ver is not None or form_ver in (0, 44)), 'incomplete or invalid TES4 header')
            yield (p, mk('flags form_version version num_records next_object_id masters esm localized esl header_bytes', flags, form_ver, ver, num_recs,
                next_id, masters, bool(flags & 1), bool(flags & 128), bool(flags & 512), 24 + size))
        except _E_OVSZ:
            if strict:
                raise
            yield (p, None)
def is_link(path):
    if (p := Path(path)).is_symlink(): return True
    if fn := getattr(p, "is_junction", None): return fn()
    try: return getattr(os.lstat(p), "st_reparse_tag", 0) == 0xA0000003
    except OSError: return False
def rtext(p, enc="utf-8", err="replace"): return p.read_text(enc, err)
def cfo(x): return str(x or "").casefold()
def text_of(x): return str(x or "")
def gt1(d, k): return d.get(k, True)
REPO_ROOT = Path(__file__).resolve().parents[1]
def g2(d, k1, k2, default=None): return (d.get(k1) or {}).get(k2, default)
def relp(p, r): return p.relative_to(r).as_posix()
def by_cfn(xs): return {cfn(e): e for e in xs}
def cnt_veq(xs, k, v): return sum(veq(r, k, v) for r in xs)
def names(ps): return [p.name for p in ps]
def rd_mmap(f): return (mm := __import__("mmap")).mmap(f.fileno(), 0, access=mm.ACCESS_READ)
def g_sec(clock, started): return round(clock() - started, 3)
def gm_data(ctx): return gm(ctx, "Data") if ga(ctx, "game") else None
def ent_dir(ctx, e): return mp(ctx, e["name"])
def env(k, default=None): return os.environ.get(k, default)
def pmap(fn, items, threshold=16):
    global _SHARED_POOL
    if len((items := list(items))) <= threshold or gaf(_IN_PMAP, "active"): return list(map(fn, items))
    from concurrent.futures import ThreadPoolExecutor, wait as _wait_futures
    if _SHARED_POOL is None:
        with _POOL_LOCK:
            if _SHARED_POOL is None: _SHARED_POOL = ThreadPoolExecutor(12)
    def _run(x):
        _IN_PMAP.active = True
        try: return fn(x)
        finally: _IN_PMAP.active = False
    futs = [_SHARED_POOL.submit(_run, x) for x in items]
    try: return [f.result() for f in futs]
    finally:
        for f in futs: f.cancel()
        _wait_futures(futs)
def scan_tree(root, *, skip_dirs=(), recurse=True, lower=True):
    stack = [("", str(root))]
    while stack:
        pfx, cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    nm = e.name.casefold() if lower else e.name
                    if recurse and e.is_dir(follow_symlinks=False):
                        if pfx or nm.casefold() not in skip_dirs:
                            ap(stack, f'{pfx}{nm}/', e.path)
                    elif e.is_file(follow_symlinks=False):
                        yield (f'{pfx}{nm}', e)
        except OSError:
            continue
def hash_cache(path, *, save = False):
    global _HASH_DIRTY
    try:
        if save:
            with _HASH_LOCK:
                if not (_HASH_DIRTY and _HASH_MEMO): return
                snap = dict(_HASH_MEMO)
                _HASH_DIRTY = False
            atomic_replace_bytes(Path(path), marshal.dumps(snap), make_parents=True)
        else:
            key = os.path.abspath(path)
            with _HASH_LOCK:
                if key in _HASH_LOADED or not Path(path).is_file(): return
                _HASH_LOADED.add(key)
            if is_dict(raw := marshal.loads(Path(path).read_bytes())):
                with _HASH_LOCK: _HASH_MEMO.update(raw)
    except (OSError, ValueError, TypeError, EOFError): pass
def _hash_algs(path, algs):
    global _HASH_DIRTY
    try:
        st = os.stat(path)
        base = (os.path.abspath(path), st.st_size, st.st_mtime_ns, st.st_ino)
        settled = time.time_ns() - st.st_mtime_ns > 2000000000
    except OSError:
        base = None
        settled = False
    if (keys := (tuple(((*base, a) for a in algs)) if base is not None else ())):
        with _HASH_LOCK:
            if all((hits := tuple(map(_HASH_MEMO.get, keys)))):
                return hits
    hs = tuple(map(hashlib.new, algs))
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            for h in hs:
                h.update(chunk)
    digs = tuple((h.hexdigest() for h in hs))
    if settled:
        try:
            st2 = os.stat(path)
        except OSError:
            st2 = None
        if st2 is not None and (st2.st_size, st2.st_mtime_ns, st2.st_ino) == base[1:]:
            with _HASH_LOCK:
                if len(_HASH_MEMO) >= 524288:
                    for old_k in list(_HASH_MEMO)[:len(_HASH_MEMO) // 4]:
                        del _HASH_MEMO[old_k]
                for k, d in zip(keys, digs):
                    _HASH_MEMO[k] = d
                _HASH_DIRTY = True
    return digs
def hash_files_many(paths, algorithm = "sha256", *, exists_only = False, fn=None):
    return pmap((fn or ((lambda p: hash_file(p, algorithm) if Path(p).is_file() else None) if exists_only else (lambda p: hash_file(p, algorithm)))), paths)
def folder_digest(folder, hash_suffixes=None):
    if nisd(folder): return sha256_bytes(b"[]")
    rows = []
    to_hash = []
    for rel, e in scan_tree(folder, lower=False):
        if e.name == "meta.ini" or e.name.startswith(".modops-"): continue
        if hash_suffixes is None or os.path.splitext(e.name)[1].casefold() in hash_suffixes:
            ap(to_hash, len(rows), e.path)
            rows.append([rel, None])
        else: rows.append([rel, e.stat(follow_symlinks=False).st_size])
    for (idx, _), dig in zip(to_hash, hash_files_many(p for _, p in to_hash)) if to_hash else (): rows[idx][1] = dig
    rows.sort(key=lambda r: m_tup(cf, sp_s(r[0])))
    return sha256_bytes(enc_u(jdump(rows)))
def generator_modlist_sha256(path, output_mod):
    if nisf(path := Path(path)): return
    ban(ntext(output_mod) or not output_mod, "generator output mod must be named")
    wanted = cf(output_mod)
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines(keepends=True)
    return sha256_bytes(enc_u(j0(ln for ln in lines if not (ln[:1] in "+-" and scf(ln[1:]) == wanted))))
def _unverified(reason, **extra): return {"status": "UNVERIFIED", "reason": reason, **extra}
def _err(exc): return f"{type(exc).__name__}: {exc}"
def read_json(path, *, encoding="utf-8-sig"):
    with Path(path).open(encoding=encoding) as handle: return json.load(handle)
def read_json_or(path, default=None, *, encoding="utf-8-sig"):
    try: return read_json(path, encoding=encoding)
    except (OSError, ValueError): return default
def read_json_dict(path, *, encoding="utf-8-sig"): return as_dict(read_json_or(Path(path), {}, encoding=encoding))
def try_or(fn, default=None, exc=Exception, *, on_err=None):
    try: return fn()
    except exc as err: return on_err(err) if on_err is not None else default
def file_mtime(path):
    try: return Path(path).stat().st_mtime
    except OSError: return None
@functools.lru_cache(1)
def _qa_tables(): return read_json(REPO_ROOT / "config/qa-tables.json")
def qa_table(section): return copy.deepcopy(_qa_tables()[section])
def _deep_tuple(v): return tuple(map(_deep_tuple, v)) if is_list(v) else v
_SHARED_EXPORT = None
def use_shared(ns, section=None):
    global _SHARED_EXPORT
    if _SHARED_EXPORT is None:
        import types as _types
        _SHARED_EXPORT = {
            k: v for k, v in globals().items()
            if not k.startswith("__") and not isinstance(v, _types.ModuleType)
            and (getattr(v, "__module__", None) == __name__ or k.startswith(("_E_", "_T_")) or k in ("REPO_ROOT", "ANSI", "ag", "ig", "NO_WINDOW", "TRIAL"))
        }
        for _mn, _its in gmap(_qa_tables().get("core", {}), "stdlib_aliases").items():
            _mo = importlib.import_module(_mn)
            for _ak, _at in _its.items(): _SHARED_EXPORT.setdefault(_ak, _mo if _at == "*" else getattr(_mo, _at))
        if is_dict(_sq := _qa_tables().get("shared_qt")): load_consts(_SHARED_EXPORT, _sq)
    for k, v in _SHARED_EXPORT.items(): ns.setdefault(k, v)
    return load_consts(ns, section) if section is not None else None
def load_consts(ns, section):
    t = qa_table(section) if is_text(section) else copy.deepcopy(section)
    ns.update(gseq(t, "consts"))
    for k, fn in (("tuples", tuple), ("ntuples", _deep_tuple), ("frozensets", frozenset), ("sets", set)):
        ns.update({n: fn(v) for n, v in (gmap(t, k)).items()})
    for k, fn in (("btuples", tuple), ("bfrozensets", frozenset), ("bsets", set)):
        ns.update({n: fn(s.encode("latin-1") for s in v) for n, v in (gmap(t, k)).items()})
    ns.update({n: re.compile(v) for n, v in (gmap(t, "rx")).items()})
    ns.update({n: re.compile(v.encode("latin-1")) for n, v in (gmap(t, "brx")).items()})
    return t
@functools.lru_cache(1)
def owner_texts(): return read_json(REPO_ROOT / "config/ready-messages.json")
def say(part, key, *args):
    settings = env('MODOPS_LOCAL_SETTINGS') or REPO_ROOT / 'config/local-settings.json'
    return (owner_texts()['en'] if (env('MODOPS_LANG') or read_json_dict(settings).get('language')) == 'en' else owner_texts())[part][key].format(*args)
def _replace(temp, path):
    for wait in (.05, .1, .2, .4, 0):
        try: return os.replace(temp, path)
        except PermissionError:
            if not wait: raise
            time.sleep(wait)
def atomic_replace_bytes(path, data, *, make_parents=False, durable=False, suffix=".modops-tmp", replace=None):
    path = Path(path)
    if make_parents: mkdirs(path.parent)
    if durable:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
        temp = Path(name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            (replace or _replace)(temp, path)
        except BaseException:
            unlink_ok(temp)
            raise
        return
    temp = path.with_name('{}.{:x}-{:x}-{}{}'.format(path.name, os.getpid(), threading.get_ident(), secrets.token_hex(4), suffix))
    try:
        temp.write_bytes(data)
        _replace(temp, path)
    finally: unlink_ok(temp)
def write_json(path, obj, *, indent=2, sort_keys=True, durable=False):
    atomic_replace_bytes(path, enc_u(jdump(obj, indent=indent, sort_keys=sort_keys) + "\n"), make_parents=True, durable=durable)
def run_hidden(argv, *, cwd=None, env=None, timeout=None, check=False, text=True, input=None, capture_output=True, stdin=None):
    return subprocess.run(argv, cwd=cwd, env=env, timeout=timeout, check=check, text=text, input=input, capture_output=capture_output, stdin=stdin, creationflags=_NO_WINDOW)
def terminate_tree(pid, *, runner=None, text=False, timeout=None):
    opts = {"capture_output": True, "check": False, "creationflags": _NO_WINDOW}
    if text: opts["text"] = True
    if timeout is not None: opts["timeout"] = timeout
    return (runner or subprocess.run)(["taskkill", "/PID", str(pid), "/T", "/F"], **opts)
def game_launch_env(base_env=None):
    tokens = gs((env := dict(os.environ if base_env is None else base_env)), '__COMPAT_LAYER').split()
    if not any((t.casefold() == 'highdpiaware' for t in tokens)):
        tokens.append('HighDpiAware')
    env['__COMPAT_LAYER'] = ' '.join(tokens)
    return env
ANSI = "mbcs" if os.name == "nt" else "utf-8"
def profile_text(path):
    if b"\x00" in (raw := Path(path).read_bytes()): raise UnicodeDecodeError("utf-8", raw, raw.index(0), raw.index(0) + 1, "null byte in profile text")
    try: return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode(ANSI)
        if any(0x80 <= ord(ch) <= 0x9F for ch in text): raise UnicodeDecodeError(ANSI, raw, 0, min(1, len(raw)), "control byte in profile text")
        return text
def write_profile_text(path, text):
    try: data = text.encode(ANSI if Path(path).name.casefold() == "plugins.txt" else "utf-8")
    except UnicodeEncodeError: data = text.encode("utf-8")
    atomic_replace_bytes(path, data, make_parents=True, durable=True)
def flush_tree(folder):
    def flush(path):
        if not os.access(path, os.W_OK): os.chmod(path, 0o666)
        with open(path, "rb+") as handle: os.fsync(handle.fileno())
    pmap(flush, (e.path for _, e in scan_tree(folder, lower=False)), 1)
def _profile_lines(profile_dir, filename, prefixes):
    return [line for line in profile_text(path).splitlines() if line.startswith(prefixes)] if (path := (Path(profile_dir) / filename)).is_file() else []
def enable_plugin_lines(profile_dir, names, drop=()):

    def key(ln):
        return scf(ln.lstrip('*'))
    gone = cfs(drop)
    fresh = []
    want = {}
    for n in names:
        want.setdefault(cf(n), n)
    for fn, pfx in (('plugins.txt', '*'), ('loadorder.txt', '')):
        path = Path(profile_dir, fn)
        rows = [ln for ln in (profile_text(path).splitlines() if isf(path) else []) if key(ln) not in gone]
        on = {key(ln) for ln in rows if ln.startswith(pfx) and ln.strip()}
        keep = {}
        live = on | want.keys()
        new = [n for k, n in want.items() if k not in on]
        for i, ln in enumerate([pfx + ln if key(ln) in live and nsw(ln, pfx) else ln for ln in rows] + [pfx + n for n in new]):
            keep.setdefault(key(ln) if key(ln)[:1] not in ('', '#') else i, ln)
        write_profile_text(path, jn(keep.values()) + '\n')
        if pfx:
            fresh = new
    return fresh
def win_err(): return ctypes.WinError(ctypes.get_last_error())
def _checked_win32(value):
    if not value: raise win_err()
    return value
def _req(cond, msg):
    if not cond: raise DesktopLeaseError(msg)
from modops_win32 import _BY, _DW, _HD, _PT, _VP, api as _wapi, apis as _apis, dll as _dll
wapi = _wapi
checked_win32 = _checked_win32
def _lease_process_info(pid):
    open_proc, close_h, wait_s, get_times, pid_sid = _apis('kernel32', 'OpenProcess:H D B D,CloseHandle:B H,WaitForSingleObject:D H D,GetProcessTimes:B H F F F F,ProcessIdToSessionId:B D P')
    open_tok, get_tok, lookup = _apis('advapi32', 'OpenProcessToken:B H D PH,GetTokenInformation:B H D V D P,LookupAccountSidW:B S V W P W P P')
    handle = _checked_win32(open_proc(1052672, False, pid))
    try:
        sid = _DW()
        times = [wintypes.FILETIME() for _ in range(4)]
        _checked_win32(pid_sid(pid, _BY(sid)))
        _checked_win32(get_times(handle, *map(_BY, times)))
        if (state := wait_s(handle, 0)) not in (0, 258): raise win_err()
        _checked_win32(open_tok(handle, 8, _BY(token := _HD())))
        try:
            n, nn, dn, use = (_DW() for _ in range(4))
            _req(not get_tok(token, 1, None, 0, _BY(n)) and ctypes.get_last_error() == 122 and n.value, 'Cannot size holder TokenUser')
            _checked_win32(get_tok(token, 1, (raw := ctypes.create_string_buffer(n.value)), n, _BY(n)))
            _req(not lookup(None, (usid := ctypes.cast(raw, _PT(_VP))[0]), None, _BY(nn), None, _BY(dn), _BY(use)) and ctypes.get_last_error() == 122 and nn.value and dn.value, 'Cannot size holder account')
            _checked_win32(lookup(None, usid, (nm := ctypes.create_unicode_buffer(nn.value)), _BY(nn), (dom := ctypes.create_unicode_buffer(dn.value)), _BY(dn), _BY(use)))
            return (sid.value, times[0].dwHighDateTime << 32 | times[0].dwLowDateTime, f'{dom.value}\\{nm.value}', state == 258)
        finally: close_h(token)
    finally: close_h(handle)
def _lease_listener_pid(port):
    _req(len((pids := sorted(gt(__import__('modops_win32').tcp_listening_pids(loopback_only=True), port)))) == 1,
        'Lease endpoint does not have a unique loopback listener')
    return pids[0]
def _lease_challenge(state):
    import hmac, socket
    encoded = json.dumps([(nonce := secrets.token_hex(32)), {k: v for k, v in state.items() if k != 'key'}], sort_keys=True,
        separators=(',', ':')).encode('ascii')
    expected = hmac.new(bytes.fromhex(state['key']), encoded, hashlib.sha256).hexdigest().encode('ascii')
    deadline = mono() + _LEASE_IO_TIMEOUT
    with socket.create_connection(('127.0.0.1', state['port']), timeout=_LEASE_IO_TIMEOUT) as sock:
        sock.sendall(nonce.encode('ascii'))
        reply = bytearray()
        while llt(reply, 64):
            _req((remaining := (deadline - mono())) > 0, 'Lease handshake timed out')
            sock.settimeout(remaining)
            _req((part := sock.recv(64 - len(reply))), 'Lease socket disconnected')
            reply.extend(part)
    _req(hmac.compare_digest(bytes(reply), expected), 'Invalid live lease challenge response')
def _no_reparse_file(path):
    for node in ((abs_path := Path(os.path.abspath(path))), *abs_path.parents):
        _req(not (stat.S_ISLNK((info := node.lstat()).st_mode) or getattr(info, 'st_file_attributes', 0) & 1024), f'Reparse path rejected: {node}')
    _req(stat.S_ISREG(abs_path.lstat().st_mode), f'Expected regular file: {abs_path}')
    return abs_path
def _validate_lease_state(state, now):
    _req(type(state) is dict and state.keys() in (_LEASE_FIELDS, _LEASE_FIELDS | {"input_desktop"}), "Malformed lease state")
    if "input_desktop" in state: _req(type(state["input_desktop"]) is str and _PRIVATE_DESKTOP_RE.fullmatch(state["input_desktop"]), "Invalid isolated desktop name")
    _req(all(type(state[k]) is str and vstrip(state, k) and lle(state[k], 256) for k in ("run_id", "attempt_id", "user"))
         and state["user"].count("\\") == 1, "Malformed lease identity")
    for f, mx in _SG["lease_bounds"]:
        _req(is_int(state[f]) and 0 < state[f] <= mx, "Invalid lease " + f)
    _req(type(state["key"]) is str and _HEX64_RE.fullmatch(state["key"]), "Malformed lease key")
    issued, expires, ttl = gv(state, "issued_at expires_at ttl_seconds")
    _req(all(type(n) in _T_IF and math.isfinite(n) for n in (issued, expires, ttl))
         and 0 < ttl <= _LEASE_MAX_TTL and expires == issued + ttl and issued <= now < expires, "Lease is stale, future-dated or expired")
    return state
def _desktop_fence_path(session_id):
    get_p, close_h = _apis("kernel32", "GetCurrentProcess:H,CloseHandle:B H")
    (open_tok,), (folder_fn,) = _apis("advapi32", "OpenProcessToken:B H D PH"), _apis("shell32", "SHGetFolderPathW:L H I H D W")
    folder = ctypes.create_unicode_buffer(260)
    token = _HD()
    _checked_win32(open_tok(get_p(), 0x000C, _BY(token)))
    try: _req(folder_fn(None, 0x001C, token, 0, folder) == 0, "Cannot resolve Windows Local AppData")
    finally: _checked_win32(close_h(token))
    return Path(folder.value, "DragonBreak", "desktop-leases", f".desktop-lease-session-{session_id}.json")
def _lease_desktop_names():
    (tid,) = _apis("kernel32", "GetCurrentThreadId:D")
    station, t_desk, open_in, close_d, query = _apis(
        "user32", "GetProcessWindowStation:H,GetThreadDesktop:H D,OpenInputDesktop:H D B D,CloseDesktop:B H,GetUserObjectInformationW:B H I V D P",
    )
    def name(handle):
        buf = ctypes.create_unicode_buffer(128)
        needed = _DW()
        _checked_win32(query(_checked_win32(handle), 2, buf, ctypes.sizeof(buf), _BY(needed)))
        return buf.value
    active = _checked_win32(open_in(0, False, 0x0001))
    try: return name(station()), name(t_desk(tid())), name(active)
    finally: _checked_win32(close_d(active))
def _lease_session_active(session_id):
    query, free = _apis("wtsapi32", "WTSQuerySessionInformationW:B H D I PV P,WTSFreeMemory:N V")
    data = _VP()
    count = _DW()
    _checked_win32(query(None, session_id, 8, _BY(data), _BY(count)))
    try:
        _req(data.value and count.value == ctypes.sizeof(ctypes.c_int), "Invalid Windows session state")
        return ctypes.cast(data, _PT(ctypes.c_int)).contents.value == 0
    finally: free(data)
def require_desktop_lease(context=''):
    if not any_in(_LEASE_ENV_KEYS, os.environ):
        return
    _req(all((env_d := {k: gs(os.environ, k).strip() for k in _LEASE_ENV_KEYS}).values()),
        'DESKTOP_LEASE_LOST:%s: incomplete DBW_LEASE_* environment' % context)
    try:
        _req((sid_raw := env_d['DBW_LEASE_SESSION_ID']).isdigit() and (sid := int(sid_raw)) > 0 and (str(sid) == sid_raw), 'Invalid DBW_LEASE_SESSION_ID')
        _req(((state := _validate_lease_state(json.loads(rtext((state_path := _no_reparse_file(Path(env_d['DBW_LEASE_STATE_PATH']))))),
            time.time()))['run_id'], state['attempt_id'], state['session_id'], vs(state, 'pid'), vs(state, 'start_filetime')) == (env_d['DBW_LEASE_RUN_ID'],
            env_d['DBW_LEASE_ATTEMPT_ID'], sid, env_d['DBW_LEASE_HOLDER_PID'], env_d['DBW_LEASE_START_FILETIME']), 'Lease env identity mismatch')
        recv_sid, _, recv_user, recv_alive = _lease_process_info(os.getpid())
        hold_sid, hold_ft, hold_user, hold_alive = _lease_process_info(state['pid'])
        _req(recv_alive and hold_alive and (recv_sid == sid) and (hold_sid == sid) and cfeq(recv_user, state['user']) and cfeq(hold_user, state['user'])
            and (hold_ft == state['start_filetime']), 'Live receiver/holder process identity mismatch')
        fence_path = _no_reparse_file(_desktop_fence_path(recv_sid))
        _req(Path(os.path.abspath(env_d['DBW_LEASE_FENCE_PATH'])) == fence_path and (not state_path.samefile(fence_path)),
            'Lease does not use the authoritative session fence')
        _req(read_json(fence_path) == state, 'Session fence does not match lease state')
        _req(_lease_listener_pid(state['port']) == state['pid'], 'Lease listener PID mismatch')
        _lease_challenge(state)
        _validate_lease_state(state, time.time())
        _, hold_ft2, _, hold_alive2 = _lease_process_info(state['pid'])
        _req(hold_alive2 and hold_ft2 == state['start_filetime'] and (_lease_listener_pid(state['port']) == state['pid']),
            'Lease holder exited or disconnected during handshake')
        _req(read_json(fence_path) == state, 'Session fence changed during handshake')
        if (expected := state.get('input_desktop')) is not None:
            station, own, active = _lease_desktop_names()
            _req(cfeq(station, 'winsta0') and cfeq(own, expected) and cfeq(active, expected), 'Isolated input desktop is no longer active')
            _req(_lease_session_active(recv_sid), 'Isolated Windows session is disconnected')
        return dict(state)
    except Exception as exc:
        raise DesktopLeaseError('DESKTOP_LEASE_LOST:{}: {}'.format(context, exc)) from exc
def direct_backup_manifests(backup_dir):
    return {} if nisd(backup_dir) else {
        e.name: hash_file(mf) if isf(mf := e / "manifest.json") else ""
        for e in sk(backup_dir.iterdir(), ag("name")) if isd(e) and e.name.startswith(("snapshot-", "saves-"))
    }
def backup_directory_identity(backup):
    ban(not stat.S_ISDIR((info := backup.lstat()).st_mode) or info.st_ino <= 0 or getattr(info, 'st_file_attributes', 0) & 1024,
        f'Backup does not have a stable directory identity: {backup}', RuntimeError)
    return mk('device file_id birth_ns', info.st_dev, info.st_ino, ga(info, 'st_birthtime_ns'))
def backup_completion_identity(backup):
    before = backup_directory_identity(backup)
    digest = hash_file(_no_reparse_file(backup / "manifest.json"))
    chk(before == backup_directory_identity(backup), f"Backup changed while recording completion: {backup}", RuntimeError)
    return {**before, "manifest_sha256": digest}
def pre_prune_barrier_script():
    if not any(k in os.environ for k in _PRUNE_BARRIER_KEYS): return
    required, path, digest = (gs(os.environ, k).strip() for k in _PRUNE_BARRIER_KEYS)
    chk(required == "1" and path and _HEX64_RE.fullmatch(digest.lower()), "Incomplete or invalid DBW_PRUNE_BARRIER_* environment", RuntimeError)
    chk(sha256_bytes((script := _no_reparse_file(Path(path)).read_bytes())) == digest.lower(), "Pre-prune barrier script SHA-256 mismatch", RuntimeError)
    return script
def run_pre_prune_barrier(ctx, *, script_bytes, keep_mod_names, keep_archive_names, archives, direct_backups, victims):
    require_desktop_lease('prune_pre_barrier')

    def write_sync(p, raw):
        with p.open('xb') as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
    with tempfile.TemporaryDirectory(prefix='dbw-prune-barrier-') as tmp:
        tmp_dir = Path(tmp)
        staged_script, req_path, rec_path = (tmp_dir / n for n in ('barrier.py', 'request.json', 'receipt.json'))
        write_sync(staged_script, script_bytes)
        write_sync(req_path, enc_u(jdump(mk('schema backup_root profile_dir prune_context direct_backups completed_backups victims',
            'modops.pre-prune-barrier-request.v1', str(ctx.backup), str(ctx.profile_dir),
            mk('mods_dir states_dir downloads_dir keep_mod_names keep_archive_names archives inputs_verified', str(m2(ctx, 'mods')),
            str(m2(ctx, 'modops', 'states')), str(ctx.downloads), list(keep_mod_names), list(keep_archive_names), bool(archives), True),
            dict(direct_backups), dict(getattr(ctx, '_backup_completions', {})), dict(victims)), indent=2, sort_keys=True) + '\n'))
        req_sha = hash_file(req_path)
        chk((proc := run_hidden([sys.executable, '-B', str(staged_script), str(req_path), str(rec_path)], stdin=subprocess.DEVNULL,
            timeout=600)).returncode == 0, 'Pre-prune barrier refused (exit {}): {}'.format(proc.returncode, proc.stderr[-500:]), RuntimeError)
        chk(rec_path.is_file(), 'Pre-prune barrier did not write receipt.json', RuntimeError)
        chk(is_dict((receipt := read_json(rec_path, encoding='utf-8'))) and geq(receipt, 'status', 'PRESERVED_AND_VERIFIED')
            and geq(receipt, 'request_sha256', req_sha), 'Invalid pre-prune barrier receipt', RuntimeError)
    require_desktop_lease('prune_post_barrier')
    chk(direct_backup_manifests(ctx.backup) == direct_backups, 'Backup roots changed during pre-prune preservation', RuntimeError)
    return receipt
def process_start(pid):
    if type(pid) is not int or pid < 1:
        return "unknown"
    if os.name == "nt":
        open_p, get_t, get_e, close_h = _apis("kernel32", "OpenProcess:H D B D,GetProcessTimes:B H F F F F,GetExitCodeProcess:B H P,CloseHandle:B H")
        if not (handle := open_p(4096, False, pid)):
            return None if ctypes.get_last_error() in (87, 1168) else "unknown"
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            return "unknown" if not get_e(handle, _BY((status := _DW()))) or not get_t(handle, *(_BY(t) for t in times)) else None if status.value != 259 else times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
        finally:
            close_h(handle)
    try:
        return int(Path("/proc", str(pid), "stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()[19])
    except FileNotFoundError:
        return
    except (OSError, ValueError, IndexError):
        return "unknown"
def owner_record(): return {"pid": os.getpid(), "start": process_start(os.getpid())}
def owner_gone(record):
    return False if not is_dict(record) else True if (cur := process_start(record.get("pid"))) is None else cur != record.get("start") if cur != "unknown" and record.get("start") not in (None, "unknown") else False
@contextmanager
def aside_owner(target):
    target = Path(target)
    marker = target.with_name(target.name + OWNER_SUFFIX)
    mkdirs(marker.parent)
    marker.write_text(json.dumps(owner_record()), encoding="utf-8")
    try: yield marker
    finally: unlink_ok(marker)
def _win_long_path(p):
    s = os.path.abspath(str(p))
    return Path(s) if os.name != "nt" or s.startswith("\\\\?\\") or len(s) < 240 else Path("\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s)
def _reparse_tag_of(p, st=None): return getattr(st, "st_reparse_tag", 0) or __import__("modops_win32").reparse_tag(p)
def _cloud_tag(tag): return (tag & 4294905855) == 2415919130 or tag == 2147483681
def is_cloud_reparse(path, st=None):
    if getattr(st, 'st_file_attributes', 1024) & 1024 == 0 and not getattr(st, 'st_reparse_tag', 0): return False
    p = _win_long_path(path)
    try:
        if p.is_symlink(): return False
    except OSError: return False
    return _cloud_tag(_reparse_tag_of(p, st))
def is_unsafe_reparse(path):
    p = _win_long_path(path)
    try:
        if p.is_symlink(): return True
        st = os.lstat(p)
    except (FileNotFoundError, NotADirectoryError): return False
    except OSError: return True
    if not getattr(st, 'st_file_attributes', 0) & 1024: return False
    tag = _reparse_tag_of(p, st)
    return True if not tag or tag & 536870912 or tag == 2147483675 else False if tag in (2147483671, 2147483667) else not _cloud_tag(tag)
def mk(ks, *vals): return dict(zip(ks.split(), vals))
mkd = mk
def mku(base, ks, *vals): return {**base, **dict(zip(ks.split(), vals))}
def gg(d, ks): return tuple(d.get(k) for k in ks.split())
def gv(d, ks): return tuple(d[k] for k in ks.split())
def og(d, k, fb=None): return d.get(k, fb) if isinstance(d, dict) else fb
def vor(d, k, fb): return d[k] or fb
_SG = _qa_tables()["shared_gen"]
_LEASE_ENV_KEYS, _LEASE_FIELDS, _PRUNE_BARRIER_KEYS = tuple(_SG["lease_keys"]), frozenset(_SG["lease_fields"]), tuple(_SG["prune_keys"])
_LZ4_BLK_MAX = {int(k): v for k, v in _SG["lz4_max"].items()}
_BT = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
_OP = {"eq": _op.eq, "ne": _op.ne, "gt": _op.gt, "lt": _op.lt, "ge": _op.ge, "le": _op.le, "in": lambda a, b: a in b, "nin": lambda a, b: a not in b}
_FN = {"isT": lambda v: v is True, "isF": lambda v: v is False, "no": lambda v: v is None, "ok": lambda v: v is not None, "nT": lambda v: v is not True,
       "nF": lambda v: v is not False, "not": _op.not_, "bool": bool, "str": str, "int": int, "tuple": tuple, "len": len, "Path": Path, "cfo": cfo,
       "strip": lambda v: str(v or "").strip(), "so": text_of, "i0": lambda v: int(v or 0), "f0": lambda v: float(v or 0), "lg": lambda v: len(v or ()),
       "is_i": lambda v: type(v) is int, "as_d": lambda v: v if isinstance(v, dict) else {}, "mit": lambda v: (v or {}).items(),
       "list": list, "dict": dict, "split": str.split, "frozenset": frozenset}
_POST = {"": lambda x: x, "sorted": sorted, "list": list, "sdict": lambda x: dict(sorted(x)), "not": _op.not_, "cf": str.casefold}
_PM = {0: lambda x, s: x in s, 1: lambda x, s: cf(x) in s, 2: _op.eq, 3: _op.ne, 4: lambda x, s: x not in s, 5: str.startswith}
for _n, _m, _ts in _SG["types"]:
    _t = tuple(_BT[t] for t in _ts) if len(_ts) > 1 or _m in (0, 6) else _BT[_ts[0]]
    _G[_n] = (
        _t if _m == 6 else (lambda x, _t=_t: isinstance(x, _t)) if _m == 0
        else (lambda x, _t=_t: not isinstance(x, _t)) if _m == 1
        else (lambda x, _t=_t, _e=_m == 2: (type(x) is _t) is _e) if _m in (2, 3)
        else (lambda v, _t=_t: v if isinstance(v, _t) else _t()) if _m == 4
        else (lambda d, k, _t=_t: isinstance(d.get(k), _t)) if _m == 5
        else (lambda d, k, _t=_t: d.setdefault(k, _t())))
for _n, _m, _a, _kw, _wp, _po in _SG["mc"]:
    _G[_n] = lambda x, _m=_m, _a=_a, _kw=_kw, _wp=_wp, _po=_POST[_po]: _po(
        getattr((str(x) if _wp == 2 else Path(x) if _wp else x), _m)(*_a, **_kw))
for _n, _t, _o in _SG["gdef"]:
    _G[_n] = (lambda d, k, _f=_BT[_t]: d.get(k) or _f()) if _o else (lambda d, k, _f=_BT[_t]: d.get(k, _f()))
for _n, _t, _m in _SG["col"]:
    _G[_n] = lambda d, k, v, _t=_BT[_t], _m=_m: getattr(d.setdefault(k, _t()), _m)(v)
for _n, _m, _o in _SG["pm"]:
    _G[_n] = lambda p, _m=_m, _om=getattr(os.path, _o): getattr(p, _m)() if hasattr(p, _m) else _om(p)
for _n, _m in _SG["pick"]:
    _G[_n] = lambda d, ks, _m=_m: {k: d.get(k) for k in ks} if _m == 1 else {k: d[k] for k in ks if _m == 0 or k in d}
for _n, _f, _c, _ng in _SG["any_all"]:
    _G[_n] = (
        (lambda xs, s, _f=_BT[_f], _p=_PM[_c]: not _f(_p(x, s) for x in xs)) if _ng
        else (lambda xs, s, _f=_BT[_f], _p=_PM[_c]: _f(_p(x, s) for x in xs)))
for _n, _d, _m in _SG["ga_x"]:
    _G[_n] = (
        (lambda o, k, d=_d: getattr(o, k, d)) if not _m
        else (lambda o, k, _f=(_op.not_ if _m == 2 else bool): _f(getattr(o, k, False))))
for _n, _a, _x in _SG["pf"]:
    _G[_n] = lambda ctx, *p, _a=_a, _x=_x: Path(getattr(ctx, _a), *_x, *p)
for _n, _fn, _px, _sl, _st in _SG["prof_l"]:
    _G[_n] = lambda pd, _fn=_fn, _px=tuple(_px), _sl=_sl, _st=_st: [
        l[_sl:].strip() if _st else l[_sl:] for l in _profile_lines(pd, _fn, _px)]
for _n, _m, _a, _b in _SG["sm"]:
    _G[_n] = (
        (lambda b, o=0, _fmt=_a: _upf_s(_fmt, b, o)[0]) if _m == 0
        else (lambda b, _e=_a, _r=_b: b.decode(_e, _r)) if _m == 1
        else (lambda xs, _s=_a: _s.join(xs)) if _m == 2
        else (lambda x, _d=_a: round(x, _d)) if _m == 3
        else (lambda p, b, _d=bool(_a): atomic_replace_bytes(p, b, make_parents=True, durable=_d)) if _m == 4
        else (lambda s, r, _k=_a, **kw: {_k: s, "reason": r, **kw}) if _m == 5
        else (lambda _e=bool(_a): (os.name == "nt") is _e))
for _n, _m, _a, _b in _SG["u1"]:
    _G[_n] = (
        (lambda d, k, _a=_a: getattr(d[k], _a)()) if _m == 0
        else (lambda d, k, _f=(_FN.get(_a) or _G[_a]): _f(d[k])) if _m == 1
        else (lambda d, k, _f=_FN[_a]: _f(d.get(k))) if _m == 2
        else (lambda d, _k=_a: d.get(_k)) if _m == 3
        else (lambda x, _f=(_BT.get(_a) or _G[_a]): not _f(x)) if _m == 4
        else (lambda p, _a=_a, _b=_b: getattr(getattr(p, _a), _b)()) if _m == 5
        else (lambda p, _a=_a: getattr(p.stat(), _a)) if _m == 6
        else (lambda x, _a=_a, _po=_POST[_b]: _po(getattr(Path(x), _a))))
for _n, _m, _f, _x in _SG["cmp"]:
    _op_f = _OP[_f]
    _G[_n] = (
        (lambda d, k, v, _f=_op_f: _f(d.get(k), v)) if _m == 0
        else (lambda d, k, v, _f=_op_f: _f(d[k], v)) if _m == 1
        else (lambda x, n, _f=_op_f: _f(len(x), n)) if _m == 2
        else (lambda x, y, _f=_op_f, _r=_x: _f(cf(x), cf(y) if _r else y)) if _m == 3
        else (lambda p, v, _af=_G[_x], _f=_op_f: _f(_af(p), v)))
for _n, _m, _a in _SG["m2"]:
    _G[_n] = (
        (lambda s, p, _m=_a: not getattr(s, _m)(p)) if _m == 0
        else (lambda x, s, _m=_a: getattr(x.lower() if is_by(x) else x.casefold(), _m)(s)) if _m == 1
        else (lambda d, k, x, _m=_a: getattr(d[k], _m)(x)) if _m == 2
        else (lambda r, s, _m=_a: bool(getattr(r, _m)(s))))
for _n, _m, _a, _b in _SG["colf"]:
    _G[_n] = (
        (lambda f, xs, _c=_BT[_a]: _c(map(f, xs))) if _m == 0
        else (lambda xs, _c=_BT[_a]: _c(x.casefold() for x in xs)) if _m == 1
        else ((lambda xs, k: map(ig(k), xs)) if not _a else (lambda xs, k, _c=_BT[_a]: _c(x[k] for x in xs))) if _m == 2
        else (lambda xs, s, _in=_a, _cf=_b: [x for x in xs if ((x.casefold() if _cf else x) in s) is _in]) if _m == 3
        else (lambda xs, k, v, _f=_G[_a]: [x for x in xs if _f(x, k, v)]) if _m == 4
        else (lambda xs, k2, k, v, _f=_G[_a]: [x[k2] for x in xs if _f(x, k, v)]))
def hash_file(path, algorithm="sha256"): return _hash_algs(path, (algorithm,))[0]
def md5_and_sha256(path): return _hash_algs(path, ("md5", "sha256"))
def chk(cond, msg, exc=ValueError):
    if not cond: raise exc(msg)
def ban(cond, msg, exc=ValueError):
    if cond: raise exc(msg)
def uniq(xs): return list(dict.fromkeys(xs))
def suniq(xs): return sorted(set(xs))
def srev(xs): return sorted(xs, reverse=True)
def jcs(xs): return jc(sorted(xs))
def sub2(d, k1, k2): return d[k1][k2]
def nn(a, b): return a if a is not None else b
def rm_tree(p): shutil.rmtree(p, ignore_errors=True)
def wtext(p, s): return Path(p).write_text(s, encoding="utf-8", newline="\n")
def rlines(p): return rtext(p).splitlines()
def i16(x): return int(x, 16)
def vget(d, k, k2, *a): return d[k].get(k2, *a)
def vfmt(d, k, *a): return d[k].format(*a)
def nis(x, t): return not isinstance(x, t)
from operator import attrgetter as ag, itemgetter as ig
def kcf(k): return lambda x: x[k].casefold()
_EM = {"A": AttributeError, "K": KeyError, "O": OSError, "R": RuntimeError, "S": struct.error, "T": TypeError, "U": UnicodeError, "V": ValueError,
       "Z": zlib.error, "B": subprocess.SubprocessError, "X": subprocess.TimeoutExpired}
for _n, _ks in _SG["exc"]: _G[_n] = tuple(_EM[c] for c in _ks)
def ap(xs, *a): xs.append(a[0] if len(a) == 1 else a)
def ap_d(xs, keys, *vals): xs.append(dict(zip(keys.split(), vals)))
def nx(it, d=None): return next(it, d)
def sk(xs, key, *, rev=False): return sorted(xs, key=key, reverse=rev)
def upd_k(d, keys, *vals): d.update(zip(keys.split(), vals))
def ename(x): return type(x).__name__
def sfx_p(p, s): return p.with_name(p.name + s)
def wraps(s, a, b): return s.startswith(a) and s.endswith(b)
def mono(): return time.monotonic()
def since(t): return time.monotonic() - t
def gor(d, k, fb): return d.get(k) or fb
def gor2(d, a, b): return d.get(a) or d.get(b)
def gi(d, k, fb=0): return int(d.get(k, fb))
def cfm(xs): return {x.casefold(): x for x in xs}
def plk_g(xs, k): return [x.get(k) for x in xs]
def by_k(xs, k): return {x[k]: x for x in xs}
def has_g(xs, k): return [x for x in xs if x.get(k)]
def add_cli_args(target, spec, *, types=None, choices=None):
    tmap = {"int": int, "float": float, "path": Path, **(types or {})}
    for n in spec.get("flags") or (): target.add_argument(n, action="store_true")
    for n in spec.get("opts") or (): target.add_argument(n)
    for n, kw in spec.get("args") or ():
        kw = dict(kw)
        if "type" in kw: kw["type"] = tmap[kw["type"]]
        if kw.get("nargs") == "REMAINDER": kw["nargs"] = __import__("argparse").REMAINDER
        if choices and is_text(kw.get("choices")) and kw["choices"] in choices: kw["choices"] = choices[kw["choices"]]
        target.add_argument(n, **kw)
    for grp in spec.get("mutex") or (): add_cli_args(target.add_mutually_exclusive_group(required=bool(grp.get("required"))), grp, types=types, choices=choices)
def sw_in(xs, p): return [x for x in xs if x.startswith(p)]
def inc(d, k, n=1): d[k] = d.get(k, 0) + n
def jdump(x, **kw): return json.dumps(x, ensure_ascii=False, **kw)
def ps_json(cmd, *, runner=None, timeout=12):
    argv = ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', cmd]
    try:
        return json.loads(r.stdout) if (r := (runner(argv, timeout=timeout) if runner is run_hidden else (runner or subprocess.run)(argv,
            capture_output=True, text=True, timeout=timeout, check=False, creationflags=_NO_WINDOW))) and r.returncode == 0 and (r.stdout
            or '').strip() else None
    except _E_OSUBV:
        return
def ps_cmdlines(pids, *, timeout=15, runner=None, limit=None):
    if not (want := [int(p) for p in pids if is_int(p)]) or os.name != "nt": return {}
    q = "Get-CimInstance Win32_Process -Filter '" + " OR ".join(f"ProcessId={p}" for p in want) + "' | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"
    try: r = (runner or run_hidden)(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", q], timeout=timeout)
    except _E_OSUBV: return {}
    out = {}
    for ln in (r.stdout or "").splitlines() if r else ():
        pid_s, sep, txt = ln.partition("\t")
        if not sep: pid_s, sep, txt = ln.partition(" ")
        if pid_s.strip().isdigit(): out[int(pid_s)] = txt.strip()[:limit] if limit else txt.strip()
    return out
def pfm(s, *a, **kw): print(s.format(*a), **kw)
def lflt(f, xs): return list(filter(f, xs))
def mkdirp(p): mkdirs(p.parent)
def cfn(d): return d["name"].casefold()
def last(x): return x[-1]
def jnl(xs): return jn(xs) + "\n"
def cg(d, k): return d.get(cf(k))
def cv(d, k): return d[cf(k)]
def ncfin(d, s): return cf(d["name"]) in s
def ncfnin(d, s): return cf(d["name"]) not in s
def p_ent(e): return Path(e.path)
def pglob(x, p): return Path(x).glob(p)
def _ess_wstr(buf, pos, end, enc="utf-8", err="replace", strict=False):
    chk(pos + 2 <= end and (ln := u16(buf, pos)) <= 4096 and pos + 2 + ln <= end, "invalid or truncated save wstring")
    raw = buf[pos + 2:pos + 2 + ln]
    chk(not strict or (raw and b"\x00" not in raw), "invalid save plugin/name wstring")
    try: return raw.decode(enc, err), pos + 2 + ln
    except UnicodeDecodeError as exc: raise ValueError("invalid save wstring encoding") from exc
def parse_ess_header(src):
    if isinstance(src, _T_BAM):
        head = bytes(src[:17])
        hdr = bytes(src[17:17 + (hsz := u32(head, 13) if leq(head, 17) else 0)])
    else:
        with Path(src).open('rb') as fh:
            head = fh.read(17)
            hdr = fh.read(hsz) if 36 <= (hsz := u32(head, 13) if leq(head, 17) else 0) <= 1 << 20 else b''
    chk(leq(head, 17) and head.startswith(b'TESV_SAVEGAME') and 36 <= hsz <= 1 << 20 and leq(hdr, hsz), 'invalid save header')
    ver, num = _upf_s('<II', hdr, 0)
    player, pos = _ess_wstr(hdr, 8, hsz)
    chk(pos + 4 <= hsz, 'truncated save level')
    return mk('header_size version save_number player level location', hsz, ver, num, player, u32(hdr, pos), _ess_wstr(hdr, pos + 4, hsz)[0])
def parse_ess_masters(src, *, strict_v12=False):
    chk(lge((data := bytes(src) if isinstance(src, _T_BAM) else rbytes(src)), 25) and data.startswith(b'TESV_SAVEGAME'), 'invalid TESV_SAVEGAME magic')
    hend = 17 + (hsz := u32(data, 13))
    chk((36 if strict_v12 else 12) <= hsz <= 1 << 20 and hend <= len(data), 'invalid or truncated save header')
    ver = u32(data, 17)
    if strict_v12:
        chk(ver == 12, 'unsupported SSE save version')
        pos = 21
        for sz in _SG['ess_v12']:
            if not sz: _, pos = _ess_wstr(data, pos, hend, 'cp1252', 'replace')
            else:
                chk(pos + sz <= hend, 'truncated save header')
                pos += sz
        chk(pos + 10 == hend, 'unrecognized save header')
        sw, sh, comp = _upf_s('<IIH', data, pos)
        chk(comp in (1, 2) and 0 < sw * sh <= 8388608, 'unrecognized save compression or dimensions')
    else:
        chk(ver < 12 or hsz >= 14, 'invalid v12 headerSize')
        sw, sh, comp = _upf_s('<IIH', data, hend - 10) if ver >= 12 else (*_upf_s('<II', data, hend - 8), 0)
        chk(sw <= 16384 and sh <= 16384, 'screenshot dimensions exceed bounds')
    chk((pos := hend + (4 if ver >= 12 else 3) * sw * sh) <= len(data), 'screenshot dimensions exceed file length')
    if comp == 0: body = data[pos:]
    elif comp in (1, 2):
        chk(pos + 8 <= len(data), 'truncated compressed-body sizes')
        ulen, plen = _upf_s('<II', data, pos)
        chk(5 < ulen <= 512 << 20 and 1 <= plen <= 256 << 20 if strict_v12 else ulen >= 5 and plen > 0, 'unreasonable save body lengths')
        chk(leq((packed := data[pos + 8:pos + 8 + plen]), plen), 'truncated compressed save body')
        if strict_v12:
            if comp == 2:
                body = lz4_decompress_frame(packed, max_size=ulen) if packed.startswith(b'\x04"M\x18') else lz4_decompress_block(packed, ulen, exact=True)
            else:
                zd = zlib.decompressobj()
                body = zd.decompress(packed, ulen + 1)
                chk(zd.eof and lle(body, ulen) and not (zd.unused_data or zd.unconsumed_tail), 'zlib save body is not complete')
            chk(leq(body, ulen), 'uncompressed save length mismatch')
        else:
            zd = zlib.decompressobj() if comp == 1 else None
            probe = zd.decompress(packed, min(ulen, 65536)) if zd else lz4_decompress_block(packed, min(ulen, 65536))
            chk(lge(probe, 5) and (need := 5 + u32(probe, 1)) <= ulen and need <= 16 << 20, 'pluginInfoSize exceeds bounds')
            body = probe if lge(probe, need) else (probe + zd.decompress(zd.unconsumed_tail, need - len(probe)) if zd else lz4_decompress_block(packed, need))
    else: raise ValueError('unsupported compression type %s' % comp)
    chk(lge(body, 6), 'truncated plugin info header')
    pend = 5 + (psiz := u32(body, 1))
    chk((not strict_v12 or (70 <= (fver := body[0]) <= 100 and psiz >= 1)) and pend <= len(body), 'pluginInfoSize exceeds buffer')
    fver = body[0]
    def _rd(cnt, cur):
        out = []
        for _ in range(cnt):
            nm, cur = _ess_wstr(body, cur, pend, 'cp1252' if strict_v12 else 'utf-8', 'strict' if strict_v12 else 'replace', strict_v12)
            out.append(nm)
        return out, cur
    reg, cur = _rd(body[5], 6)
    light = []
    if fver >= 78:
        chk(cur + 2 <= pend and (lcnt := u16(body, cur)) <= 4096, 'invalid light master count')
        light, cur = _rd(lcnt, cur + 2)
    chk(not strict_v12 or (cur == pend and leq(cfs(reg + light), len(reg) + len(light))), 'pluginInfoSize mismatch or duplicate plugin names')
    return mk('verified full light regular_masters light_masters all_masters version form_version compression',
              True, reg, light, reg, light, reg + light, ver, fver, comp)
