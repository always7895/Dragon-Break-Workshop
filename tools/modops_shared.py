"""Shared file, process, lease, and MO2 helpers for ModOps tools."""
import copy, ctypes, functools, hashlib, importlib, json, marshal, math, os, re
import secrets, shutil, stat, struct, subprocess, sys, tempfile, threading, time, weakref, zlib
from ctypes import wintypes
from contextlib import contextmanager
from pathlib import Path
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure") and getattr(_s, "encoding", "").casefold().replace("_", "-") != "utf-8":
        _s.reconfigure(encoding="utf-8", errors="replace")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LEASE_ENV_KEYS = tuple("DBW_LEASE_STATE_PATH DBW_LEASE_RUN_ID DBW_LEASE_ATTEMPT_ID DBW_LEASE_SESSION_ID DBW_LEASE_FENCE_PATH DBW_LEASE_HOLDER_PID DBW_LEASE_START_FILETIME".split())
_LEASE_FIELDS = frozenset("run_id attempt_id user session_id pid start_filetime issued_at expires_at ttl_seconds port key".split())
_HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")
_PRIVATE_DESKTOP_RE = re.compile(r"DBWPrivate-[0-9a-f]{32}\Z")
_LEASE_MAX_TTL = 86400
_LEASE_IO_TIMEOUT = 0.75
_PRUNE_BARRIER_KEYS = tuple("DBW_PRUNE_BARRIER_REQUIRED DBW_PRUNE_BARRIER_SCRIPT DBW_PRUNE_BARRIER_SHA256".split())
OWNER_SUFFIX = ".modops-owner.json"
class DesktopLeaseError(RuntimeError): pass
@contextmanager
def inherited_temp_dir(parent, prefix):
    parent = Path(parent)
    if not isinstance(prefix, str) or not prefix or "/" in prefix or "\\" in prefix: raise ValueError("invalid inherited temporary directory prefix")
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
        original = sys.exc_info()[1]
        try: shutil.rmtree(stage, onerror=unlock)
        except Exception as exc:
            message = 'could not clean inherited staging directory {}: {}'.format(stage, exc)
            if original is not None and hasattr(original, "add_note"): original.add_note(message)
            print(f"[temp] warning: {message}", file=sys.stderr)
_upf_s = struct.unpack_from
def u32(b, o=0): return _upf_s("<I", b, o)[0]
def u16(b, o=0): return _upf_s("<H", b, o)[0]
def u64(b, o=0): return _upf_s("<Q", b, o)[0]
def i32(b, o=0): return _upf_s("<i", b, o)[0]
def f32(b, o=0): return _upf_s("<f", b, o)[0]
def chk(cond, msg, exc=ValueError):
    if not cond: raise exc(msg)
def ban(cond, msg, exc=ValueError):
    if cond: raise exc(msg)
def sha256_bytes(data): return hashlib.sha256(data).hexdigest()
def sha256_json(obj): return sha256_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8"))
_HASH_MEMO = {}
_HASH_LOADED = set()
_HASH_DIRTY = False
_HASH_LOCK = threading.Lock()
_SHARED_POOL = None
_POOL_LOCK = threading.Lock()
_IN_PMAP = threading.local()
_REGISTERED_CACHES = []
_CACHE_REG_LOCK = threading.Lock()
_PRIMITIVE_TYPES = (int, float, str, bytes, bool, type(None))


def _lz4_block_into(src, out, limit, floor=0):
    mv = memoryview(src)
    pos = 0
    n = len(mv)
    def _len(v):
        nonlocal pos
        if v == 15:
            while True:
                ban(pos >= n, "truncated LZ4 length")
                extra = mv[pos]
                pos += 1
                v += extra
                if extra != 255: break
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


_XXP1 = 2654435761
_XXP2 = 2246822519
_XXP3 = 3266489917
_XXP4 = 668265263
_XXP5 = 374761393
_U32 = 0xFFFFFFFF
_LZ4_BLK_MAX = {4: 65536, 5: 262144, 6: 1048576, 7: 4194304}


def _rotl32(x, r): return ((x << r) | (x >> (32 - r))) & _U32


def _xxh32(data, seed=0):
    mv = memoryview(data)
    n = len(data)
    pos = 0
    if n >= 16:
        v = [(seed + _XXP1 + _XXP2) & _U32, (seed + _XXP2) & _U32, seed & _U32, (seed - _XXP1) & _U32]
        while pos <= n - 16:
            for j, x in enumerate(_upf_s("<4I", mv, pos)): v[j] = (_rotl32((v[j] + x * _XXP2) & _U32, 13) * _XXP1) & _U32
            pos += 16
        h = sum(_rotl32(x, r) for x, r in zip(v, (1, 7, 12, 18))) & _U32
    else: h = (seed + _XXP5) & _U32
    h = (h + n) & _U32
    while pos + 4 <= n:
        h = (_rotl32((h + u32(mv, pos) * _XXP3) & _U32, 17) * _XXP4) & _U32
        pos += 4
    while pos < n:
        h = (_rotl32((h + mv[pos] * _XXP5) & _U32, 11) * _XXP1) & _U32
        pos += 1
    for sh, pm in ((15, _XXP2), (13, _XXP3)): h = ((h ^ (h >> sh)) * pm) & _U32
    return (h ^ (h >> 16)) & _U32


def lz4_decompress_block(src, uncompressed_size, *, exact=False):
    ban(uncompressed_size < 0, "negative LZ4 uncompressed_size")
    out = bytearray()
    _lz4_block_into(src, out, uncompressed_size)
    ban(exact and lne(out, uncompressed_size), "LZ4 block expanded size mismatch")
    return bytes(out)


def lz4_decompress_frame(data, *, max_size=128 << 20):
    mv = memoryview(data)
    n = len(data)
    pos = 0
    out = bytearray()
    chk(n >= 7, "invalid LZ4 frame")
    while pos < n:
        chk(pos + 4 <= n, "truncated LZ4 frame magic")
        if 0x184D2A50 <= (magic := u32(mv, pos)) <= 0x184D2A5F:
            chk(pos + 8 <= n and pos + 8 + (skip_sz := u32(mv, pos + 4)) <= n, "truncated LZ4 skippable frame")
            pos += 8 + skip_sz
            continue
        chk(magic == 0x184D2204 and pos + 7 <= n, "invalid LZ4 frame magic")
        hdr_start = pos + 4
        flg = mv[hdr_start]
        bd = mv[hdr_start + 1]
        chk(flg >> 6 == 1 and not (flg & 0x03) and not (bd & 0x8F) and (bcode := (bd >> 4) & 7) in _LZ4_BLK_MAX, "unsupported LZ4 frame header")
        pos = hdr_start + 2
        declared = None
        if flg & 0x08:
            chk(pos + 9 <= n, "truncated LZ4 content size")
            declared = u64(mv, pos)
            pos += 8
            chk(len(out) + declared <= max_size, "LZ4 declared content size exceeds limit")
        chk(pos < n and ((_xxh32(mv[hdr_start:pos]) >> 8) & 0xFF) == mv[pos], "LZ4 header checksum mismatch")
        pos += 1
        frame_start = len(out)
        limit = frame_start + declared if declared is not None else max_size
        b_indep = bool(flg & 0x20)
        b_cksum = bool(flg & 0x10)
        bmax = _LZ4_BLK_MAX[bcode]
        while True:
            chk(pos + 4 <= n, "truncated LZ4 block header")
            hdr = u32(mv, pos)
            pos += 4
            if not hdr: break
            sz = hdr & 0x7FFFFFFF
            chk(sz <= bmax and pos + sz <= n, "LZ4 block exceeds bounds")
            blk = mv[pos : pos + sz]
            pos += sz
            if b_cksum:
                chk(pos + 4 <= n and _xxh32(blk) == u32(mv, pos), "LZ4 block checksum mismatch")
                pos += 4
            if hdr & 0x80000000:
                chk(len(out) + sz <= limit, "LZ4 raw block exceeds limit")
                out.extend(blk)
            else: _lz4_block_into(blk, out, limit, len(out) if b_indep else max(frame_start, len(out) - 65536))
        if flg & 0x04:
            chk(pos + 4 <= n and _xxh32(memoryview(out)[frame_start:]) == u32(mv, pos), "LZ4 content checksum mismatch")
            pos += 4
        chk(declared is None or len(out) - frame_start == declared, "LZ4 frame size mismatch")
    return bytes(out)


def _safe_copy(val):
    if (t := type(val)) in _PRIMITIVE_TYPES: return val
    if t is tuple: return val if all(type(x) in _PRIMITIVE_TYPES for x in val) else tuple(map(_safe_copy, val))
    if t is dict: return {_safe_copy(k): _safe_copy(v) for k, v in val.items()}
    return list(map(_safe_copy, val)) if t is list else {_safe_copy(x) for x in val} if t is set else copy.deepcopy(val)


class StatMemo:
    """Thread-safe non-reentrant file-stat memo with NTFS ChangeTime, racily-clean SHA, epoch & copy-on-return."""
    def __init__(self, max_entries=4096, *, copy_on_return=True, racy_window_ns=50_000_000, small_sha_bytes=65536):
        self._lock = threading.Lock()
        self._data = {}
        self._inflight = {}
        self._epoch = 0
        self._max_entries = max(1, int(max_entries))
        self._copy_on_return = bool(copy_on_return)
        self._racy_window_ns = int(racy_window_ns)
        self._small_sha_bytes = int(small_sha_bytes)
        with _CACHE_REG_LOCK: _REGISTERED_CACHES.append(weakref.WeakMethod(self.clear))

    def _rd(self, fn):
        with self._lock: return fn(self._data)

    def _wr(self, fn):
        with self._lock:
            self._epoch += 1
            return fn(self._data)

    def __len__(self): return self._rd(len)
    def __bool__(self): return bool(len(self))
    def __contains__(self, key): return self._rd(lambda d: key in d)
    def __iter__(self): return self._rd(lambda d: iter(list(d)))
    def __getitem__(self, key): return self._rd(lambda d: d[key])
    def copy(self): return self._rd(dict)
    def clear(self): self._wr(dict.clear)
    def update(self, *a, **kw): self._wr(lambda d: d.update(*a, **kw))
    def __setitem__(self, key, val): self._wr(lambda d: d.__setitem__(key, val))
    def __delitem__(self, key): self._wr(lambda d: d.__delitem__(key))

    def stat_key(self, path):
        try:
            st = os.stat(path)
            mft_ns = __import__("modops_win32").mft_change_time_ns(path)
            now_ns = time.time_ns()
            chg_ns = mft_ns if mft_ns is not None else (st.st_ctime_ns if os.name != "nt" and st.st_ino else None)
            if st.st_size <= self._small_sha_bytes or not st.st_ino or chg_ns is None or abs(now_ns - st.st_mtime_ns) < self._racy_window_ns or (mft_ns is not None and abs(now_ns - mft_ns) < self._racy_window_ns):
                if st.st_size > max(self._small_sha_bytes, 4 << 20): return
                sha = sha256_bytes(Path(path).read_bytes())
            else: sha = None
            return (os.path.normcase(os.path.abspath(path)), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, chg_ns, sha)
        except OSError: return

    def get_or_compute(self, path, factory, *, extra_key=None):
        if (skey := self.stat_key(path)) is None: return factory(path)
        key = skey if extra_key is None else (skey, extra_key)
        tid = threading.get_ident()
        while True:
            hit = False
            hit_val = None
            with self._lock:
                if key in self._data: hit, hit_val = True, self._data[key]
                elif (waiter := self._inflight.get(key)) is not None:
                    ev, owner_tid = waiter
                    if owner_tid == tid: raise RuntimeError(f"StatMemo re-entrant compute for {path}")
                else:
                    ev = threading.Event()
                    start_epoch = self._epoch
                    self._inflight[key] = (ev, tid)
                    break
            if hit: return _safe_copy(hit_val) if self._copy_on_return else hit_val
            ev.wait()
        computed = False
        stored = None
        try:
            val = factory(path)
            stored, ret = (_safe_copy(val), _safe_copy(val)) if self._copy_on_return else (val, val)
            computed = True
            return ret
        finally:
            with self._lock:
                try:
                    if computed and self._epoch == start_epoch:
                        if len(self._data) >= self._max_entries:
                            for old in list(self._data)[: max(1, len(self._data) // 4)]: del self._data[old]
                        self._data[key] = stored
                finally:
                    self._inflight.pop(key, None)
                    ev.set()

    get = get_or_compute


def register_cache(clear_fn):
    try: ref = weakref.WeakMethod(clear_fn)
    except TypeError: ref = lambda fn=clear_fn: fn
    with _CACHE_REG_LOCK: _REGISTERED_CACHES.append(ref)
    return clear_fn


def disk_memo(tag, key_obj, build, *, check=None):
    pdir = os.environ.get("PYTHONPYCACHEPREFIX")
    safe_tag = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in str(tag))
    cp = Path(pdir, 'dbw-{}-{}.marshal'.format(safe_tag, sha256_json([sys.implementation.cache_tag, marshal.version, key_obj])[:20])) if pdir else None
    if cp is not None:
        try:
            val = marshal.loads(cp.read_bytes())
            if check is None or check(val): return val
        except Exception: pass
    val = build()
    if cp is not None:
        try: atomic_replace_bytes(cp, marshal.dumps(val), make_parents=True)
        except (OSError, ValueError, TypeError): pass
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
        live = [r for r in _REGISTERED_CACHES if r() is not None]
        _REGISTERED_CACHES[:] = live
        callbacks = [fn for r in live if (fn := r()) is not None]
    for fn in callbacks: fn()


def iter_tes4_headers(paths, *, strict=False, max_header_bytes=16 << 20, require_hedr=True):
    """Stream ONLY TES4 header bytes for each plugin path (never reads full multi-MB ESP bodies)."""
    for raw_path in paths:
        p = Path(raw_path)
        try:
            with p.open("rb") as fh:
                chk(lge(head := fh.read(24), 24) and head[:4] == b"TES4", "not a TES4 plugin")
                size, flags, _fid, _vc1, form_ver, _vc2 = _upf_s("<IIIIHH", head, 4)
                chk(size <= max_header_bytes and leq(body := fh.read(size), size), "bad TES4 header size")
            if flags & 0x00040000:
                chk(lge(body, 4) and (usz := u32(body)) <= max_header_bytes, "bad compressed TES4 header")
                zd = zlib.decompressobj()
                chk(leq(body := zd.decompress(body[4:], usz + 1), usz) and not zd.unconsumed_tail, "TES4 zlib size mismatch")
            pos = 0
            masters = []
            ver = num_recs = next_id = ext_sz = None
            bn = len(body)
            while pos + 6 <= bn:
                tag = body[pos : pos + 4]
                sz = u16(body, pos + 4)
                pos += 6
                if tag == b"XXXX":
                    chk(sz == 4 and pos + 4 <= bn and ext_sz is None, "invalid TES4 XXXX")
                    ext_sz = u32(body, pos)
                    pos += 4
                    continue
                if ext_sz is not None: sz, ext_sz = ext_sz, None
                chk(pos + sz <= bn, "truncated TES4 subrecord")
                data = body[pos : pos + sz]
                pos += sz
                if tag == b"HEDR":
                    chk(lge(data, 12), "truncated TES4 HEDR")
                    ver, num_recs, next_id = _upf_s("<fII", data, 0)
                elif tag == b"MAST":
                    raw_m = data.split(b"\x00", 1)[0]
                    try: m_name = dec_u(raw_m)
                    except UnicodeDecodeError: m_name = raw_m.decode("cp1252")
                    chk(m_name, "empty TES4 MAST")
                    masters.append(m_name)
            chk(pos == bn and ext_sz is None and (ver is None or math.isfinite(ver))
                and (not require_hedr or ver is not None) and (ver is not None or form_ver in (0, 44)),
                "incomplete or invalid TES4 header")
            yield p, mk("flags form_version version num_records next_object_id masters esm localized esl header_bytes",
                        flags, form_ver, ver, num_recs, next_id, masters, bool(flags & 0x1), bool(flags & 0x80), bool(flags & 0x200), 24 + size)
        except _E_OVSZ:
            if strict: raise
            yield p, None
def is_link(path):
    if (p := Path(path)).is_symlink(): return True
    if fn := getattr(p, "is_junction", None): return fn()
    try: return getattr(os.lstat(p), "st_reparse_tag", 0) == 0xA0000003
    except OSError: return False
def mkdirs(p): p.mkdir(parents=True, exist_ok=True)
def unlink_ok(p): p.unlink(missing_ok=True)
def rtext(p, enc="utf-8", err="replace"): return p.read_text(enc, err)
def is_dict(x): return isinstance(x, dict)
def is_text(x): return isinstance(x, str)
def is_seq(x): return isinstance(x, (list, tuple))
def is_list(x): return isinstance(x, list)
def is_int(x): return type(x) is int
def cf(x): return str(x).casefold()
def cfo(x): return str(x or "").casefold()
def text_of(x): return str(x or "")
def ga(o, k): return getattr(o, k, None)
def gmap(d, k): return d.get(k) or {}
def gseq(d, k): return d.get(k) or ()
def glist(d, k): return d.get(k) or []
def gstr(d, k): return d.get(k) or ""
REPO_ROOT = Path(__file__).resolve().parents[1]
def gnum(d, k): return d.get(k) or 0
def g2(d, k1, k2, default=None): return (d.get(k1) or {}).get(k2, default)
def gd(d, k): return d.get(k, {})
def gl(d, k): return d.get(k, [])
def gt(d, k): return d.get(k, ())
def gs(d, k): return d.get(k, "")
def g0(d, k): return d.get(k, 0)
def gt1(d, k): return d.get(k, True)
def gaf(o, k): return getattr(o, k, False)
def is_num(x): return isinstance(x, (int, float))
def push(d, k, v): d.setdefault(k, []).append(v)
def add_s(d, k, v): d.setdefault(k, set()).add(v)
def upd_d(d, k, v): d.setdefault(k, {}).update(v)
def relp(p, r): return p.relative_to(r).as_posix()
def ncf(p): return p.name.casefold()
def extcf(p): return p.suffix.casefold()
def extl(p): return p.suffix.lower()
def stemcf(p): return p.stem.casefold()
def fsz(p): return p.stat().st_size
def fmtime(p): return p.stat().st_mtime
def fmns(p): return p.stat().st_mtime_ns
def rbytes(p): return Path(p).read_bytes()
def strip_s(x): return str(x).strip()
def cf_end(x, s): return (x.lower() if is_by(x) else x.casefold()).endswith(s)
def cf_start(x, s): return x.casefold().startswith(s)
def scf(x): return x.strip().casefold()
def uniq(xs): return list(dict.fromkeys(xs))
def suniq(xs): return sorted(set(xs))
def pf(ctx, *p): return Path(ctx.profile_dir, *p)
def m2(ctx, *p): return Path(ctx.mo2, *p)
def ini_p(ctx, *p): return Path(ctx.ini, *p)
def tl_p(ctx, *p): return Path(ctx.tools, *p)
def dl_p(ctx, *p): return Path(ctx.downloads, *p)
def bk_p(ctx, *p): return Path(ctx.backup, *p)
def gnis(d, k): return d.get(k) is not True
def gnf(d, k): return d.get(k) is not False
def pick_k(d, ks): return {k: d[k] for k in ks}
def pick_g(d, ks): return {k: d.get(k) for k in ks}
def pick_in(d, ks): return {k: d[k] for k in ks if k in d}
def by_cfn(xs): return {cfn(e): e for e in xs}
def cnt_veq(xs, k, v): return sum(veq(r, k, v) for r in xs)
def names(ps): return [p.name for p in ps]
def dec_l(b): return b.decode("latin-1")
def dec_a(b): return b.decode("ascii", "replace")
def dec_s(b): return b.decode("utf-8-sig")
def dec_sr(b): return b.decode("utf-8-sig", "replace")
def rd_mmap(f): return __import__("mmap").mmap(f.fileno(), 0, access=__import__("mmap").ACCESS_READ)
def g_sec(clock, started): return round(clock() - started, 3)
def gm_data(ctx): return gm(ctx, "Data") if ga(ctx, "game") else None
def ent_dir(ctx, e): return mp(ctx, e["name"])
def mp(ctx, *p): return Path(ctx.mo2, "mods", *p)
def isf(p): return p.is_file() if hasattr(p, "is_file") else os.path.isfile(p)
def isd(p): return p.is_dir() if hasattr(p, "is_dir") else os.path.isdir(p)
def exi(p): return p.exists() if hasattr(p, "exists") else os.path.exists(p)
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
                        if pfx or nm.casefold() not in skip_dirs: stack.append((f"{pfx}{nm}/", e.path))
                    elif e.is_file(follow_symlinks=False): yield f"{pfx}{nm}", e
        except OSError: continue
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
        settled = time.time_ns() - st.st_mtime_ns > 2_000_000_000
    except OSError: base, settled = None, False
    if (keys := tuple((*base, a) for a in algs) if base is not None else ()):
        with _HASH_LOCK:
            if all((hits := tuple(map(_HASH_MEMO.get, keys)))): return hits
    hs = tuple(map(hashlib.new, algs))
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            for h in hs: h.update(chunk)
    digs = tuple(h.hexdigest() for h in hs)
    if settled:
        try: st2 = os.stat(path)
        except OSError: st2 = None
        if st2 is not None and (st2.st_size, st2.st_mtime_ns, st2.st_ino) == base[1:]:
            with _HASH_LOCK:
                if len(_HASH_MEMO) >= 524288:
                    for old_k in list(_HASH_MEMO)[:len(_HASH_MEMO) // 4]: del _HASH_MEMO[old_k]
                for k, d in zip(keys, digs): _HASH_MEMO[k] = d
                _HASH_DIRTY = True
    return digs
def hash_file(path, algorithm = "sha256"): return _hash_algs(path, (algorithm,))[0]
def md5_and_sha256(path): return _hash_algs(path, ("md5", "sha256"))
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
def as_dict(val): return val if isinstance(val, dict) else {}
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
    settings = env("MODOPS_LOCAL_SETTINGS") or REPO_ROOT / "config/local-settings.json"
    lang = env("MODOPS_LANG") or read_json_dict(settings).get("language")
    return (owner_texts()["en"] if lang == "en" else owner_texts())[part][key].format(*args)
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
    env = dict(os.environ if base_env is None else base_env)
    tokens = gs(env, "__COMPAT_LAYER").split()
    if not any(t.casefold() == "highdpiaware" for t in tokens): tokens.append("HighDpiAware")
    env["__COMPAT_LAYER"] = " ".join(tokens)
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
    path = Path(profile_dir) / filename
    return [line for line in profile_text(path).splitlines() if line.startswith(prefixes)] if path.is_file() else []
def read_modlist_lines(profile_dir): return _profile_lines(profile_dir, "modlist.txt", ("+", "-"))
def enabled_mods(profile_dir): return [ln[1:] for ln in read_modlist_lines(profile_dir) if ln.startswith("+")]
def active_plugins_list(profile_dir): return [ln[1:].strip() for ln in _profile_lines(profile_dir, "plugins.txt", ("*",))]
def enable_plugin_lines(profile_dir, names, drop=()):
    key = lambda ln: scf(ln.lstrip("*"))
    gone = cfs(drop)
    fresh = []
    want = {}
    for n in names: want.setdefault(cf(n), n)
    for fn, pfx in (("plugins.txt", "*"), ("loadorder.txt", "")):
        path = Path(profile_dir, fn)
        rows = [ln for ln in (profile_text(path).splitlines() if isf(path) else []) if key(ln) not in gone]
        on = {key(ln) for ln in rows if ln.startswith(pfx) and ln.strip()}
        keep = {}
        live = on | want.keys()
        new = [n for k, n in want.items() if k not in on]
        for i, ln in enumerate([pfx + ln if key(ln) in live and nsw(ln, pfx) else ln for ln in rows] + [pfx + n for n in new]):
            keep.setdefault(key(ln) if key(ln)[:1] not in ("", "#") else i, ln)
        write_profile_text(path, jn(keep.values()) + "\n")
        if pfx: fresh = new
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
    open_proc, close_h, wait_s, get_times, pid_sid = _apis(
        "kernel32", "OpenProcess:H D B D,CloseHandle:B H,WaitForSingleObject:D H D,GetProcessTimes:B H F F F F,ProcessIdToSessionId:B D P",
    )
    open_tok, get_tok, lookup = _apis(
        "advapi32", "OpenProcessToken:B H D PH,GetTokenInformation:B H D V D P,LookupAccountSidW:B S V W P W P P",
    )
    handle = _checked_win32(open_proc(1052672, False, pid))
    try:
        sid = _DW()
        times = [wintypes.FILETIME() for _ in range(4)]
        _checked_win32(pid_sid(pid, _BY(sid)))
        _checked_win32(get_times(handle, *(map(_BY, times))))
        if (state := wait_s(handle, 0)) not in (0, 0x102): raise win_err()
        token = _HD()
        _checked_win32(open_tok(handle, 8, _BY(token)))
        try:
            n, nn, dn, use = (_DW() for _ in range(4))
            if get_tok(token, 1, None, 0, _BY(n)) or ctypes.get_last_error() != 122 or not n.value:
                raise DesktopLeaseError("Cannot size holder TokenUser")
            raw = ctypes.create_string_buffer(n.value)
            _checked_win32(get_tok(token, 1, raw, n, _BY(n)))
            user_sid = ctypes.cast(raw, _PT(_VP))[0]
            if lookup(None, user_sid, None, _BY(nn), None, _BY(dn), _BY(use)) or ctypes.get_last_error() != 122 or not nn.value or not dn.value:
                raise DesktopLeaseError("Cannot size holder account")
            name = ctypes.create_unicode_buffer(nn.value)
            domain = ctypes.create_unicode_buffer(dn.value)
            _checked_win32(lookup(None, user_sid, name, _BY(nn), domain, _BY(dn), _BY(use)))
            return sid.value, ((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime), f"{domain.value}\\{name.value}", state == 0x102
        finally: close_h(token)
    finally: close_h(handle)
def _lease_listener_pid(port):
    pids = sorted(gt(__import__("modops_win32").tcp_listening_pids(loopback_only=True), port))
    _req(len(pids) == 1, "Lease endpoint does not have a unique loopback listener")
    return pids[0]
def _lease_challenge(state):
    import hmac, socket
    nonce = secrets.token_hex(32)
    encoded = json.dumps([nonce, {k: v for k, v in state.items() if k != "key"}], sort_keys=True, separators=(",", ":")).encode("ascii")
    expected = hmac.new(bytes.fromhex(state["key"]), encoded, hashlib.sha256).hexdigest().encode("ascii")
    deadline = mono() + _LEASE_IO_TIMEOUT
    with socket.create_connection(("127.0.0.1", state["port"]), timeout=_LEASE_IO_TIMEOUT) as sock:
        sock.sendall(nonce.encode("ascii"))
        reply = bytearray()
        while llt(reply, 64):
            _req((remaining := deadline - mono()) > 0, "Lease handshake timed out")
            sock.settimeout(remaining)
            _req(part := sock.recv(64 - len(reply)), "Lease socket disconnected")
            reply.extend(part)
    _req(hmac.compare_digest(bytes(reply), expected), "Invalid live lease challenge response")
def _no_reparse_file(path):
    abs_path = Path(os.path.abspath(path))
    for node in (abs_path, *abs_path.parents):
        info = node.lstat()
        _req(not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400), f"Reparse path rejected: {node}")
    _req(stat.S_ISREG(abs_path.lstat().st_mode), f"Expected regular file: {abs_path}")
    return abs_path
def _validate_lease_state(state, now):
    _req(type(state) is dict and state.keys() in (_LEASE_FIELDS, _LEASE_FIELDS | {"input_desktop"}), "Malformed lease state")
    if "input_desktop" in state: _req(type(state["input_desktop"]) is str and _PRIVATE_DESKTOP_RE.fullmatch(state["input_desktop"]), "Invalid isolated desktop name")
    _req(all(type(state[k]) is str and vstrip(state, k) and lle(state[k], 256) for k in ("run_id", "attempt_id", "user"))
         and state["user"].count("\\") == 1, "Malformed lease identity")
    for f, mx in (("pid", 0xffffffff), ("session_id", 0xffffffff), ("start_filetime", 0xffffffffffffffff), ("port", 65535)):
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
def require_desktop_lease(context=""):
    if not any_in(_LEASE_ENV_KEYS, os.environ): return
    env_d = {k: gs(os.environ, k).strip() for k in _LEASE_ENV_KEYS}
    _req(all(env_d.values()), "DESKTOP_LEASE_LOST:%s: incomplete DBW_LEASE_* environment" % context)
    try:
        sid_raw = env_d["DBW_LEASE_SESSION_ID"]
        _req(sid_raw.isdigit() and (sid := int(sid_raw)) > 0 and str(sid) == sid_raw, "Invalid DBW_LEASE_SESSION_ID")
        state_path = _no_reparse_file(Path(env_d["DBW_LEASE_STATE_PATH"]))
        state = _validate_lease_state(json.loads(rtext(state_path)), time.time())
        _req((state["run_id"], state["attempt_id"], state["session_id"], vs(state, "pid"),
              vs(state, "start_filetime")) == (env_d["DBW_LEASE_RUN_ID"], env_d["DBW_LEASE_ATTEMPT_ID"],
              sid, env_d["DBW_LEASE_HOLDER_PID"], env_d["DBW_LEASE_START_FILETIME"]), "Lease env identity mismatch")
        recv_sid, _, recv_user, recv_alive = _lease_process_info(os.getpid())
        hold_sid, hold_ft, hold_user, hold_alive = _lease_process_info(state["pid"])
        _req(recv_alive and hold_alive and recv_sid == sid and hold_sid == sid
             and cfeq(recv_user, state["user"]) and cfeq(hold_user, state["user"]) and hold_ft == state["start_filetime"],
             "Live receiver/holder process identity mismatch")
        fence_path = _no_reparse_file(_desktop_fence_path(recv_sid))
        _req(Path(os.path.abspath(env_d["DBW_LEASE_FENCE_PATH"])) == fence_path and not state_path.samefile(fence_path),
             "Lease does not use the authoritative session fence")
        _req(read_json(fence_path) == state, "Session fence does not match lease state")
        _req(_lease_listener_pid(state["port"]) == state["pid"], "Lease listener PID mismatch")
        _lease_challenge(state)
        _validate_lease_state(state, time.time())
        _, hold_ft2, _, hold_alive2 = _lease_process_info(state["pid"])
        _req(hold_alive2 and hold_ft2 == state["start_filetime"] and _lease_listener_pid(state["port"]) == state["pid"],
             "Lease holder exited or disconnected during handshake")
        _req(read_json(fence_path) == state, "Session fence changed during handshake")
        if (expected := state.get("input_desktop")) is not None:
            station, own, active = _lease_desktop_names()
            _req(cfeq(station, "winsta0") and cfeq(own, expected) and cfeq(active, expected), "Isolated input desktop is no longer active")
            _req(_lease_session_active(recv_sid), "Isolated Windows session is disconnected")
        return dict(state)
    except Exception as exc: raise DesktopLeaseError('DESKTOP_LEASE_LOST:{}: {}'.format(context, exc)) from exc
def direct_backup_manifests(backup_dir):
    return {} if nisd(backup_dir) else {
        e.name: hash_file(mf) if isf(mf := e / "manifest.json") else ""
        for e in sk(backup_dir.iterdir(), ag("name")) if isd(e) and e.name.startswith(("snapshot-", "saves-"))
    }
def backup_directory_identity(backup):
    info = backup.lstat()
    ban(not stat.S_ISDIR(info.st_mode) or info.st_ino <= 0 or getattr(info, "st_file_attributes", 0) & 0x400,
        f"Backup does not have a stable directory identity: {backup}", RuntimeError)
    return mk("device file_id birth_ns", info.st_dev, info.st_ino, ga(info, "st_birthtime_ns"))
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
    require_desktop_lease("prune_pre_barrier")
    def write_sync(p, raw):
        with p.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
    with tempfile.TemporaryDirectory(prefix="dbw-prune-barrier-") as tmp:
        tmp_dir = Path(tmp)
        staged_script, req_path, rec_path = (tmp_dir / n for n in ("barrier.py", "request.json", "receipt.json"))
        write_sync(staged_script, script_bytes)
        write_sync(req_path, enc_u(jdump(mk(
            "schema backup_root profile_dir prune_context direct_backups completed_backups victims",
            "modops.pre-prune-barrier-request.v1", str(ctx.backup), str(ctx.profile_dir),
            mk("mods_dir states_dir downloads_dir keep_mod_names keep_archive_names archives inputs_verified",
               str(m2(ctx, "mods")), str(m2(ctx, "modops", "states")), str(ctx.downloads),
               list(keep_mod_names), list(keep_archive_names), bool(archives), True),
            dict(direct_backups), dict(getattr(ctx, "_backup_completions", {})), dict(victims),
        ), indent=2, sort_keys=True) + "\n"))
        req_sha = hash_file(req_path)
        proc = run_hidden([sys.executable, "-B", str(staged_script), str(req_path), str(rec_path)], stdin=subprocess.DEVNULL, timeout=600)
        chk(proc.returncode == 0, 'Pre-prune barrier refused (exit {}): {}'.format(proc.returncode, proc.stderr[-500:]), RuntimeError)
        chk(rec_path.is_file(), "Pre-prune barrier did not write receipt.json", RuntimeError)
        receipt = read_json(rec_path, encoding="utf-8")
        chk(is_dict(receipt) and geq(receipt, "status", "PRESERVED_AND_VERIFIED") and geq(receipt, "request_sha256", req_sha),
            "Invalid pre-prune barrier receipt", RuntimeError)
    require_desktop_lease("prune_post_barrier")
    chk(direct_backup_manifests(ctx.backup) == direct_backups, "Backup roots changed during pre-prune preservation", RuntimeError)
    return receipt
def process_start(pid):
    if type(pid) is not int or pid < 1: return "unknown"
    if os.name == "nt":
        open_p, get_t, get_e, close_h = _apis("kernel32", "OpenProcess:H D B D,GetProcessTimes:B H F F F F,GetExitCodeProcess:B H P,CloseHandle:B H")
        if not (handle := open_p(0x1000, False, pid)):
            return None if ctypes.get_last_error() in (87, 1168) else "unknown"
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not get_e(handle, _BY((status := _DW()))) or not get_t(handle, *(_BY(t) for t in times)): return "unknown"
            return None if status.value != 259 else (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        finally: close_h(handle)
    try: return int((Path("/proc", str(pid), "stat")).read_text(encoding="ascii").rsplit(")", 1)[1].split()[19])
    except FileNotFoundError: return
    except (OSError, ValueError, IndexError): return "unknown"
def owner_record(): return {"pid": os.getpid(), "start": process_start(os.getpid())}
def owner_gone(record):
    if not is_dict(record): return False
    if (cur := process_start(record.get("pid"))) is None: return True
    return cur != record.get("start") if cur != "unknown" and record.get("start") not in (None, "unknown") else False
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
def is_cloud_reparse(path, st=None):
    if getattr(st, "st_file_attributes", 0x400) & 0x400 == 0 and not getattr(st, "st_reparse_tag", 0): return False
    p = _win_long_path(path)
    try:
        if p.is_symlink(): return False
    except OSError: return False
    tag = _reparse_tag_of(p, st)
    return (tag & 0xFFFF0FFF) == 0x9000001A or tag == 0x80000021
def is_unsafe_reparse(path):
    p = _win_long_path(path)
    try:
        if p.is_symlink(): return True
        st = os.lstat(p)
    except (FileNotFoundError, NotADirectoryError): return False
    except OSError: return True
    if not (getattr(st, "st_file_attributes", 0) & 0x400): return False
    tag = _reparse_tag_of(p, st)
    if tag == 0 or (tag & 0x20000000) != 0 or tag == 0x8000001B: return True
    return False if tag in (0x80000017, 0x80000013) else not ((tag & 0xFFFF0FFF) == 0x9000001A or tag == 0x80000021)
def mk(ks, *vals): return dict(zip(ks.split(), vals))
def mku(base, ks, *vals): return {**base, **dict(zip(ks.split(), vals))}
def gg(d, ks): return tuple(d.get(k) for k in ks.split())
def gv(d, ks): return tuple(d[k] for k in ks.split())
def geq(d, k, v): return d.get(k) == v
def gne(d, k, v): return d.get(k) != v
def gin(d, k, s): return d.get(k) in s
def gnin(d, k, s): return d.get(k) not in s
def gis(d, k): return d.get(k) is True
def gfl(d, k): return d.get(k) is False
def gno(d, k): return d.get(k) is None
def gok(d, k): return d.get(k) is not None
def ng(d, k): return not d.get(k)
def gb(d, k): return bool(d.get(k))
def gs_s(d, k): return str(d.get(k))
def og(d, k, fb=None): return d.get(k, fb) if isinstance(d, dict) else fb
def gf(d, k): return d.get(k, False)
def cfk(d, k): return d[k].casefold()
def gcf(d, k): return str(d.get(k) or "").casefold()
def cfin(x, s): return x.casefold() in s
def cfnin(x, s): return x.casefold() not in s
def cfeq(x, y): return x.casefold() == y.casefold()
def cfne(x, y): return x.casefold() != y.casefold()
def veq(d, k, v): return d[k] == v
def vne(d, k, v): return d[k] != v
def vin(d, k, s): return d[k] in s
def vno(d, k): return d[k] is None
def vok(d, k): return d[k] is not None
def sub2(d, k1, k2): return d[k1][k2]
def sl(x): return x.replace("\\", "/")
def slcf(x): return x.replace("\\", "/").casefold()
def dec_u(b): return b.decode("utf-8")
def dec_r(b): return b.decode("utf-8", "replace")
def enc_u(s): return s.encode("utf-8")
def jc(xs): return ", ".join(xs)
def jn(xs): return "\n".join(xs)
def j0(xs): return "".join(xs)
def j1(xs): return " ".join(xs)
def nn(a, b): return a if a is not None else b
def rm_tree(p): shutil.rmtree(p, ignore_errors=True)
def arb_p(p, b): return atomic_replace_bytes(p, b, make_parents=True)
def isd_ns(e): return e.is_dir(follow_symlinks=False)
def wtext(p, s): return Path(p).write_text(s, encoding="utf-8", newline="\n")
def rtext_s(p): return Path(p).read_text("utf-8-sig")
def rlines(p): return rtext(p).splitlines()
def srev(xs): return sorted(xs, reverse=True)
def sp_s(s): return s.split("/")
def r1(x): return round(x, 1)
def r2(x): return round(x, 2)
def r3(x): return round(x, 3)
def sdd(d, k): return d.setdefault(k, {})
def sdl(d, k): return d.setdefault(k, [])
def i16(x): return int(x, 16)
def is_tup(x): return isinstance(x, tuple)
def is_by(x): return isinstance(x, bytes)
mkd = mk
def is_bool(x): return type(x) is bool
def nint(x): return type(x) is not int
def ndict(x): return not isinstance(x, dict)
def ntext(x): return not isinstance(x, str)
def nlist(x): return not isinstance(x, list)
def nany(x): return not any(x)
def nisf(p): return not isf(p)
def nisd(p): return not isd(p)
def nexi(p): return not exi(p)
def nsw(s, p): return not s.startswith(p)
def new(s, p): return not s.endswith(p)
def nsym(p): return not p.is_symlink()
def leq(x, n): return len(x) == n
def lne(x, n): return len(x) != n
def lgt(x, n): return len(x) > n
def lge(x, n): return len(x) >= n
def llt(x, n): return len(x) < n
def lle(x, n): return len(x) <= n
def vnin(d, k, s): return d[k] not in s
def vapp(d, k, x): d[k].append(x)
def vget(d, k, k2, *a): return d[k].get(k2, *a)
def vit(d, k): return d[k].items()
def vstrip(d, k): return d[k].strip()
def vupd(d, k, x): d[k].update(x)
def nv(d, k): return not d[k]
def vi(d, k): return int(d[k])
def vs(d, k): return str(d[k])
def vt(d, k): return tuple(d[k])
def vl(d, k): return len(d[k])
def vgt(d, k, v): return d[k] > v
def vlt(d, k, v): return d[k] < v
def vge(d, k, v): return d[k] >= v
def vle(d, k, v): return d[k] <= v
def nall(x): return not all(x)
def nis(x, t): return not isinstance(x, t)
def nrx(r, s): return not r.search(s)
def nrm(r, s): return not r.match(s)
def nfm(r, s): return not r.fullmatch(s)
def lg(d, k): return len(d.get(k) or ())
from operator import attrgetter as ag, itemgetter as ig
def kcf(k): return lambda x: x[k].casefold()
_E_OV = (OSError, ValueError)
_E_OVS = (OSError, ValueError, struct.error)
_E_OVZ = (OSError, ValueError, zlib.error)
_E_OVSZ = (OSError, ValueError, struct.error, zlib.error)
_E_OVT = (OSError, TypeError, ValueError)
_E_OVTA = (AttributeError, OSError, TypeError, ValueError)
_E_OVKTA = (AttributeError, KeyError, OSError, TypeError, ValueError)
_E_OVKT = (KeyError, OSError, TypeError, ValueError)
_E_VKTA = (AttributeError, KeyError, TypeError, ValueError)
_E_KTV = (KeyError, TypeError, ValueError)
_E_AO = (AttributeError, OSError)
_E_AOV = (AttributeError, OSError, ValueError)
_E_AOT = (AttributeError, OSError, TypeError)
_E_OSUB = (OSError, subprocess.SubprocessError)
_E_OSUBV = (OSError, subprocess.SubprocessError, ValueError)
_E_OSUBR = (OSError, RuntimeError, subprocess.SubprocessError)
_E_OSUBT = (OSError, subprocess.TimeoutExpired, ValueError)
_E_OU = (OSError, UnicodeError)
_E_OUV = (OSError, UnicodeError, ValueError)
_E_ORV = (OSError, RuntimeError, ValueError)
_E_VS = (ValueError, struct.error)
_E_TV = (TypeError, ValueError)
_T_BA = (bytes, bytearray)
_T_BAM = (bytes, bytearray, memoryview)
_T_DL = (dict, list)
_T_SF = (set, frozenset)
_T_SI = (str, int)
_T_IF = (int, float)
def ap(xs, *a): xs.append(a[0] if len(a) == 1 else a)
def ap_d(xs, keys, *vals): xs.append(dict(zip(keys.split(), vals)))
def nx(it, d=None): return next(it, d)
def sk(xs, key, *, rev=False): return sorted(xs, key=key, reverse=rev)
def upd_k(d, keys, *vals): d.update(zip(keys.split(), vals))
def ename(x): return type(x).__name__
def is_nt(): return os.name == "nt"
def not_nt(): return os.name != "nt"
def sitems(d): return sorted(d.items())
def sdir(p): return sorted(p.iterdir())
def vp(d, k): return Path(d[k])
def sfx_p(p, s): return p.with_name(p.name + s)
def sdict(d): return dict(sorted(d.items()))
def wraps(s, a, b): return s.startswith(a) and s.endswith(b)
def mono(): return time.monotonic()
def since(t): return time.monotonic() - t
def gor(d, k, fb): return d.get(k) or fb
def gor2(d, a, b): return d.get(a) or d.get(b)
def gi(d, k, fb=0): return int(d.get(k, fb))
def gi0(d, k): return int(d.get(k) or 0)
def gf0(d, k): return float(d.get(k) or 0)
def gstrip(d, k): return str(d.get(k) or "").strip()
def gs_o(d, k): return str(d.get(k) or "")
def gp(d, k): return Path(d.get(k))
def gm(ctx, *p): return Path(ctx.game, *p)
def as_list(val): return val if isinstance(val, list) else []
def as_str(val): return val if isinstance(val, str) else ""
def isf_ns(e): return e.is_file(follow_symlinks=False)
def stat_ns(p): return p.stat(follow_symlinks=False)
def slines(s): return s.splitlines(keepends=True)
def cfs(xs): return {x.casefold() for x in xs}
def cfl(xs): return [x.casefold() for x in xs]
def cfm(xs): return {x.casefold(): x for x in xs}
def plk(xs, k): return [x[k] for x in xs]
def plks(xs, k): return {x[k] for x in xs}
def plki(xs, k): return (x[k] for x in xs)
def by_k(xs, k): return {x[k]: x for x in xs}
def excl(xs, s): return [x for x in xs if x not in s]
def keep(xs, s): return [x for x in xs if x in s]
def any_in(xs, s): return any(x in s for x in xs)
def all_in(xs, s): return all(x in s for x in xs)
def cf_excl(xs, s): return [x for x in xs if x.casefold() not in s]
def cf_keep(xs, s): return [x for x in xs if x.casefold() in s]
def by_veq(xs, k, v): return [x for x in xs if x[k] == v]
def by_vne(xs, k, v): return [x for x in xs if x[k] != v]
def by_vin(xs, k, s): return [x for x in xs if x[k] in s]
def by_geq(xs, k, v): return [x for x in xs if x.get(k) == v]
def plk_veq(xs, k2, k, v): return [x[k2] for x in xs if x[k] == v]
def plk_geq(xs, k2, k, v): return [x[k2] for x in xs if x.get(k) == v]
def plk_g(xs, k): return [x.get(k) for x in xs]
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
def arb_d(p, b): return atomic_replace_bytes(p, b, make_parents=True, durable=True)
def jdump(x, **kw): return json.dumps(x, ensure_ascii=False, **kw)
def ps_json(cmd, *, runner=None, timeout=12):
    argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd]
    try:
        r = (runner(argv, timeout=timeout) if runner is run_hidden
             else (runner or subprocess.run)(argv, capture_output=True, text=True, timeout=timeout, check=False, creationflags=_NO_WINDOW))
        return json.loads(r.stdout) if r and r.returncode == 0 and (r.stdout or "").strip() else None
    except _E_OSUBV: return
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
def st_r(s, r, **kw): return {"status": s, "reason": r, **kw}
def ok_r(o, r, **kw): return {"ok": o, "reason": r, **kw}
def pfm(s, *a, **kw): print(s.format(*a), **kw)
def smap(f, xs): return set(map(f, xs))
def lmap(f, xs): return list(map(f, xs))
def m_tup(f, xs): return tuple(map(f, xs))
def amap(f, xs): return any(map(f, xs))
def allm(f, xs): return all(map(f, xs))
def lflt(f, xs): return list(filter(f, xs))
def gt_s(d, k): return isinstance(d.get(k), str)
def gt_d(d, k): return isinstance(d.get(k), dict)
def gt_i(d, k): return type(d.get(k)) is int
def gt_l(d, k): return isinstance(d.get(k), list)
def gad(d, k): return as_dict(d.get(k))
def rx_b(r, s): return bool(r.search(s))
def mkdirp(p): mkdirs(p.parent)
def cfn(d): return d["name"].casefold()
def p_ent(e): return Path(e.path)
def gnm(d): return d.get("name")
def gmid(d): return d.get("modid")
def gfid(d): return d.get("fileid")
def grglob(p): return p.rglob("*")
def pn_of(x): return Path(x).name
def pstem(x): return Path(x).stem
def pres(x): return Path(x).resolve()
def pglob(x, p): return Path(x).glob(p)
def gmit(d, k): return gmap(d, k).items()
def lvals(d): return list(d.values())
def vlow(d, k): return d[k].lower()
def vvals(d, k): return d[k].values()
def vadd(d, k, x): d[k].add(x)
def vext(d, k, x): d[k].extend(x)
def vfmt(d, k, *a): return d[k].format(*a)
def sum_p(xs, k): return sum(plki(xs, k))
def stcf(x): return stemcf(Path(x))
def jcs(xs): return jc(sorted(xs))
def _ess_wstr(buf, pos, end, enc="utf-8", err="replace", strict=False):
    chk(pos + 2 <= end and (ln := u16(buf, pos)) <= 4096 and pos + 2 + ln <= end, "invalid or truncated save wstring")
    raw = buf[pos + 2:pos + 2 + ln]
    chk(not strict or (raw and b"\x00" not in raw), "invalid save plugin/name wstring")
    try: return raw.decode(enc, err), pos + 2 + ln
    except UnicodeDecodeError as exc: raise ValueError("invalid save wstring encoding") from exc
def parse_ess_header(src):
    if isinstance(src, _T_BAM):
        head = bytes(src[:17])
        hsz = u32(head, 13) if leq(head, 17) else 0
        hdr = bytes(src[17:17 + hsz])
    else:
        with Path(src).open("rb") as fh:
            head = fh.read(17)
            hsz = u32(head, 13) if leq(head, 17) else 0
            hdr = fh.read(hsz) if 36 <= hsz <= (1 << 20) else b""
    chk(leq(head, 17) and head[:13] == b"TESV_SAVEGAME" and 36 <= hsz <= (1 << 20) and leq(hdr, hsz), "invalid save header")
    ver, num = _upf_s("<II", hdr, 0)
    player, pos = _ess_wstr(hdr, 8, hsz)
    chk(pos + 4 <= hsz, "truncated save level")
    return mk("header_size version save_number player level location", hsz, ver, num, player, u32(hdr, pos), _ess_wstr(hdr, pos + 4, hsz)[0])
def parse_ess_masters(src, *, strict_v12=False):
    data = bytes(src) if isinstance(src, _T_BAM) else rbytes(src)
    chk(lge(data, 25) and data[:13] == b"TESV_SAVEGAME", "invalid TESV_SAVEGAME magic")
    hsz = u32(data, 13)
    hend = 17 + hsz
    chk((36 if strict_v12 else 12) <= hsz <= (1 << 20) and hend <= len(data), "invalid or truncated save header")
    ver = u32(data, 17)
    if strict_v12:
        chk(ver == 12, "unsupported SSE save version")
        pos = 21
        for sz in (4, 0, 4, 0, 0, 0, 2, 4, 4, 8):
            if not sz: _, pos = _ess_wstr(data, pos, hend, "cp1252", "replace")
            else:
                chk(pos + sz <= hend, "truncated save header")
                pos += sz
        chk(pos + 10 == hend, "unrecognized save header")
        sw, sh, comp = _upf_s("<IIH", data, pos)
        chk(comp in (1, 2) and 0 < sw * sh <= 8_388_608, "unrecognized save compression or dimensions")
    else:
        chk(ver < 12 or hsz >= 14, "invalid v12 headerSize")
        sw, sh, comp = _upf_s("<IIH", data, hend - 10) if ver >= 12 else (*_upf_s("<II", data, hend - 8), 0)
        chk(sw <= 16384 and sh <= 16384, "screenshot dimensions exceed bounds")
    pos = hend + (4 if ver >= 12 else 3) * sw * sh
    chk(pos <= len(data), "screenshot dimensions exceed file length")
    if comp == 0: body = data[pos:]
    elif comp in (1, 2):
        chk(pos + 8 <= len(data), "truncated compressed-body sizes")
        ulen, plen = _upf_s("<II", data, pos)
        chk((5 < ulen <= (512 << 20) and 1 <= plen <= (256 << 20)) if strict_v12 else (ulen >= 5 and plen > 0), "unreasonable save body lengths")
        chk(leq(packed := data[pos + 8:pos + 8 + plen], plen), "truncated compressed save body")
        if strict_v12:
            if comp == 2:
                body = lz4_decompress_frame(packed, max_size=ulen) if packed.startswith(b"\x04\x22\x4d\x18") else lz4_decompress_block(packed, ulen, exact=True)
            else:
                zd = zlib.decompressobj()
                body = zd.decompress(packed, ulen + 1)
                chk(zd.eof and lle(body, ulen) and not zd.unused_data and not zd.unconsumed_tail, "zlib save body is not complete")
            chk(leq(body, ulen), "uncompressed save length mismatch")
        else:
            zd = zlib.decompressobj() if comp == 1 else None
            probe = zd.decompress(packed, min(ulen, 65536)) if zd else lz4_decompress_block(packed, min(ulen, 65536), exact=False)
            chk(lge(probe, 5) and (need := 5 + u32(probe, 1)) <= ulen and need <= (16 << 20), "pluginInfoSize exceeds bounds")
            body = probe if lge(probe, need) else (probe + zd.decompress(zd.unconsumed_tail, need - len(probe))) if zd else lz4_decompress_block(packed, need, exact=False)
    else: raise ValueError("unsupported compression type %s" % comp)
    chk(lge(body, 6), "truncated plugin info header")
    fver = body[0]
    psiz = u32(body, 1)
    pend = 5 + psiz
    chk((not strict_v12 or (70 <= fver <= 100 and psiz >= 1)) and pend <= len(body), "pluginInfoSize exceeds buffer")
    enc = "cp1252" if strict_v12 else "utf-8"
    err = "strict" if strict_v12 else "replace"
    def _rd(cnt, cur):
        out = []
        for _ in range(cnt):
            nm, cur = _ess_wstr(body, cur, pend, enc, err, strict_v12)
            out.append(nm)
        return out, cur
    reg, cur = _rd(body[5], 6)
    light = []
    if fver >= 78:
        chk(cur + 2 <= pend and (lcnt := u16(body, cur)) <= 4096, "invalid light master count")
        light, cur = _rd(lcnt, cur + 2)
    chk(not strict_v12 or (cur == pend and leq(cfs(reg + light), len(reg) + len(light))), "pluginInfoSize mismatch or duplicate plugin names")
    return mk("verified full light regular_masters light_masters all_masters version form_version compression",
              True, reg, light, reg, light, [*reg, *light], ver, fver, comp)
