import ctypes, ctypes.wintypes as w, email.utils, urllib.error, urllib.parse, urllib.request
from modops_shared import use_shared
use_shared(globals(), 'nexus_api_c')
from modops_win32 import dll as wdll
REDACTED = '<REDACTED:%s>' % TARGET

class NexusApiError(RuntimeError):
    code = property(lambda self: self.args[0])
    __str__ = lambda self: j1(filter(None, self.args))

class SecretBuffer:
    __slots__ = _QT100

    def __init__(self, buf, last_written=0):
        self._buf = buf
        self.last_written = last_written

    def __repr__(self):
        return REDACTED
    __str__ = __repr__
    __format__ = lambda self, spec: REDACTED

    def __reduce__(self):
        raise TypeError('SecretBuffer cannot be pickled')
    __bytes__ = lambda self: bytes(self._buf)
    __enter__ = lambda self: self
    __exit__ = lambda self, *exc: self.zero()

    def zero(self):
        self._buf[:] = bytes(len(self._buf))
CREDENTIALW = __import__('modops_win32').struct_t('CREDENTIALW',
    'Flags:D,Type:D,TargetName:W,Comment:W,LastWritten:FT,BlobSize:D,Blob:PU8,Persist:D,AttrCount:D,Attrs:V,Alias:W,User:W')

def read_credential(*, api=None):
    if api is None and is_nt():
        api = wdll('advapi32')
        api.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, _cptr(_cptr(CREDENTIALW))]
        api.CredReadW.restype = w.BOOL
        api.CredFree.argtypes = [_cvp]
        api.CredFree.restype = None
    if api is None or not api.CredReadW(TARGET, 1, 0, _byref((p := _cptr(CREDENTIALW)()))):
        return
    try:
        if not (c := p.contents).BlobSize or not c.Blob:
            return
        raw = bytearray(ctypes.cast(c.Blob, _cptr(ctypes.c_ubyte * c.BlobSize)).contents)
        written = c.LastWritten.dwHighDateTime << 32 | c.LastWritten.dwLowDateTime
        ctypes.memset(c.Blob, 0, c.BlobSize)
    finally:
        api.CredFree(p)
    try:
        key = raw[0::2] if raw and len(raw) % 2 == 0 and nany(raw[1::2]) else bytearray(raw)
        while key and vle(key, -1, 32):
            key.pop()
        if 16 <= len(key) <= 512 and all((33 <= b <= 126 for b in key)):
            return SecretBuffer(key, written)
        key[:] = bytes(len(key))
    finally:
        raw[:] = bytes(len(raw))

def _transport(req, *, opener):
    with opener.open(req, timeout=TIMEOUT) as r:
        return (r.status, dict(r.headers), body if lle((body := r.read(MAX_BODY + 1)), MAX_BODY) else b'')

def gateway_transport(net):
    opener = net.build_opener((hosts := frozenset((API_HOST,))), redirects=0)

    def send(req):
        try:
            net.check_url(req.full_url, hosts)
            return _transport(req, opener=opener)
        except net.NetRefused as e:
            raise NexusApiError(f'NET_{e.code}') from None
    return send

def default_transport():
    import modops_net
    return gateway_transport(modops_net)

def _num(v):
    return int(v) if _QR101.fullmatch(str(v)) else None

def _epoch(v):
    try:
        return _dt_cls.fromisoformat(strip_s(v)).timestamp()
    except ValueError:
        return

def _retry_after(v, now):
    if (n := _num(v)) is not None:
        return now + n
    try:
        return email.utils.parsedate_to_datetime(strip_s(v)).timestamp() if v else None
    except (TypeError, ValueError, IndexError):
        return

class Breaker:

    def __init__(self, clock=time.time, sleep=time.sleep, max_pause=0, cap=MAX_KEYED_CALLS):
        upd_k(self.__dict__, 'state until faults calls clock sleep limits max_pause delays cap', 'CLOSED', 0.0, 0, 0, clock, sleep, {}, max_pause, [], cap)

    def wait_quota(self):
        wait = self.until - self.clock()
        if self.state == 'OPEN_QUOTA' and 0 < wait <= self.max_pause and not self.delays:
            self.sleep(wait)
            self.delays.append(wait)

    def allow(self):
        return self.state != 'OPEN_AUTH' and self.calls < self.cap and (self.state == 'CLOSED' or self.clock() >= self.until)

    def record(self, status, headers):
        now = self.clock()
        h = {cf(str(k)): v for k, v in (headers or {}).items()}
        for p in ('daily', 'hourly'):
            for suf, conv in (('remaining', _num), ('reset', _epoch)):
                if (v := conv(h.get('x-rl-{}-{}'.format(p, suf)))) is not None:
                    self.limits[f'{p}-{suf}'] = v
        low = [p for p, floor in (('daily', DAILY_FLOOR), ('hourly', HOURLY_FLOOR)) if self.limits.get(f'{p}-remaining', floor + 1) <= floor]
        if status in _QT102:
            self.state = 'OPEN_AUTH'
            print('Nexus rejected the MO2 key: re-link it in MO2 Settings > Nexus.', file=sys.stderr)
        elif status == 429 or low:
            future = [t for p in low if (t := self.limits.get(f'{p}-reset')) and t > now]
            waits = future + [ra] if (ra := _retry_after(h.get('retry-after'), now)) and ra > now else future
            self.state = 'OPEN_QUOTA'
            self.until = float('inf') if llt(future, len(low)) else max(waits, default=float('inf'))
        elif not status or status >= 500:
            self.faults += 1
            if self.faults >= FAULT_LIMIT:
                self.state = 'OPEN_FAULT'
                self.until = now + FAULT_COOLDOWN
        else:
            self.state, self.faults = _QT103

def _get(path, secret, *, breaker, transport=None):
    if (u := urlsplit('https://{}/v1/{}'.format(API_HOST, path))).hostname != API_HOST or u.port or nsw(u.path, '/v1/'):
        raise NexusApiError('URL_REFUSED')
    endpoint = u.path.rsplit('/', 1)[-1].split('.')[0]
    req = urllib.request.Request(u.geturl(), headers=HEADERS, method='GET')
    send = transport or default_transport()
    try:
        req.add_unredirected_header('apikey', bytes(secret))
        for attempt in _QT104:
            breaker.wait_quota()
            if not breaker.allow():
                raise NexusApiError(breaker.state if breaker.state != 'CLOSED' else 'CALL_CAP', endpoint)
            breaker.calls += 1
            try:
                status, headers, body = send(req)
            except HTTPError as e:
                status = e.code
                headers = dict(e.headers or {})
                body = b''
            except OSError:
                status = 0
                headers = {}
                body = b''
            breaker.record(status, headers)
            if not (status >= 500 and (not attempt) and (breaker.state == 'CLOSED')):
                break
            breaker.sleep(1.5)
    finally:
        req.unredirected_hdrs.clear()
    if status not in _QT3005:
        raise NexusApiError(f'HTTP_{status}', endpoint)
    try:
        return _jl(body) if status == 200 else None
    except ValueError:
        raise NexusApiError('BAD_JSON', endpoint) from None

class MetaCache:

    def __init__(self, path, clock=time.time, cap=5000):
        upd_k(self.__dict__, 'path clock rows cap', Path(path) if path else None, clock, {}, cap)
        try:
            if self.path and isf(self.path) and is_dict((raw := read_json(self.path).get('rows'))):
                self.rows = {k: v for k, v in raw.items() if is_list(v) and leq(v, 3) and all((is_num(v[i]) and nis(v[i], bool) for i in _QT994))}
        except _E_OVKTA:
            pass

    def save(self):
        if not self.path: return
        try:
            mkdirp(self.path)
            tmp = self.path.with_name('{}.{}.tmp'.format(self.path.name, _getpid()))
            try:
                tmp.write_text(_jd({'schema': 'dragonbreak.nexus-meta.v1', 'rows': self.rows}, sort_keys=True), 'utf-8')
                os.replace(tmp, self.path)
            except OSError:
                try: unlink_ok(tmp)
                except OSError: pass
                raise
        except OSError:
            pass

    def get(self, key):
        return row[2] if (row := self.rows.get(key)) and 0 <= self.clock() - row[0] < row[1] else None

    def put(self, key, ttl, value):
        _v1 = self.rows
        _v1[key] = [self.clock(), ttl, value]
        for k in sk(_v1, lambda k: sub2(_v1, k, 0))[:len(_v1) - self.cap] if lgt(_v1, self.cap) else ():
            del _v1[k]
        self.save()
GITHUB_ETAGS = None

@_lru(1)
def _gh_cli_token():
    import modops_shared
    try:
        return strip_s(modops_shared.run_hidden([gh, 'auth', 'token'], timeout=10).stdout) if (gh := shutil.which('gh')) else ''
    except _E_OSUB:
        return ''

def github_fetch(url, headers, fetch):
    if nsw(url, 'https://api.github.com/'):
        return fetch(headers)
    import modops_net
    token = env('GITHUB_TOKEN') or env('GH_TOKEN') or _gh_cli_token()
    key = f'etag:{url}'
    seen = []
    kw = {}
    gone = 'gone:' + '/'.join(sp_s(url)[4:6]) if (cache := GITHUB_ETAGS) and url.endswith('/releases/latest') else None
    if cache:
        opener = modops_net.build_opener(('api.github.com',), redirects=0)
        kw['opener'] = SimpleNamespace(open=lambda *a, **k: seen.append(opener.open(*a, **k)) or seen[-1])
        if (row := cache.get(key)):
            headers = {**headers, 'If-None-Match': row[0]}
    for auth in ({'Authorization': f'Bearer {token}'}, {}) if _QR105.fullmatch(token) else ({},):
        try:
            value = fetch({**headers, **auth}, **kw)
        except HTTPError as e:
            if e.code == 304 and cache and row:
                return row[1]
            if e.code == 404 and gone:
                cache.rows[gone] = [cache.clock(), 2592000, True]
            if e.code != 401 or not auth:
                raise
        else:
            break
    if gone in (cache.rows if cache else ()):
        cache.rows[gone] = [cache.clock(), 2592000, False]
    if seen and (etag := seen[-1].headers.get('ETag')):
        cache.rows[key] = [cache.clock(), 2592000, [etag, value]]
    return value

def update_cache(ctx):
    return MetaCache(m2(ctx, 'modops/update-meta-cache.json'), cap=50000)

def pooled(fn, items, cache=None):
    global GITHUB_ETAGS
    import concurrent.futures as cf
    GITHUB_ETAGS = cache
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(fn, item) for item in items]
    GITHUB_ETAGS = None
    if cache and cache.rows:
        cache.save()
    return futures

def newer_files(entry, files, installed, own, *, texture_tier=None):
    import html, modops, modops_add, modops_sources as src
    _c0 = str(own)
    title = cf(html.unescape(str((gnm(cur_row) if og((cur_row := nx((f for f in files if gs_s(f, 'fileId') == _c0))), 'name') else entry.get('file_name'))
        or '')))

    def name(f):
        return cf(html.unescape(gs_o(f, 'name')))
    epoch = modops._upload_epoch
    vnew = modops.version_newer
    clean_title = _ARC_TAIL.sub('', title)
    patch = bool(title and entry.get('patch_for'))

    def rn(m):
        return _RES_NORM.get((k := cfk(m, 1)), k)

    def bare(s):
        s = _RES_TIER.sub(rn, _ARC_TAIL.sub('', s))
        rts = _RUNTIME_VER.findall(s)
        out = _QR106.sub('', s).strip()
        return f'{out} {j1(rts)}'.strip() if rts else out

    def stem(s):
        return _QR107.sub(' ', _RES_TIER.sub(' ', bare(s))).strip()

    def cat(f):
        return gs_o(f, 'category').upper()
    cur_addon = bool(title and src._ADDON_MAIN.search(title))
    rows = [f for f in files if (cat(f) not in _QT3 if patch else cat(f) in _QT2) and not (src.wrong_build(f) or modops_add.foreign(name(f)))
        and (patch or cur_addon or nrx(src._ADDON_MAIN, name(f)))]
    named = title and ([f for f in rows if bare(name(f)) == bare(title)] or [f for f in rows if name(f).startswith(clean_title)])
    since = (epoch(cur_row) if is_dict(cur_row) else 0) or (_c0 == gs_s(entry, 'fileid') and entry.get('file_date_epoch')) or 0
    listed = any((gs_s(f, 'fileId') == _c0 for f in rows))

    def res_of(s):
        return rn(m) if (m := _RES_TIER.search(_ARC_TAIL.sub('', s))) else ''
    cur_res = res_of(title)
    tier_l = cfo(texture_tier)
    allow_single = leq(rows, 1) and ng(entry, '_shared_modid') and (cur_row is None or cat(cur_row) in _QT1)
    pool = list(named) if named or patch else list(rows) if not title or allow_single else []
    up_ids = set()
    if (can_up := bool(tier_l == '4k' and cur_res == '2k' and ng(entry, 'variants') and not patch and title)):
        cur_stem = stem(title)
        ref_sz = int(og(cur_row, 'sizeInBytes') or entry.get('size_bytes') or max((gi0(x, 'sizeInBytes') for x in pool if res_of(name(x)) == '2k'),
            default=0))
        seen_ids = {f.get('fileId') for f in pool}
        for f in rows:
            fid = f.get('fileId')
            r = res_of((fn := name(f)))
            if fid is not None and stem(fn) == cur_stem and (r == '4k' or (not r and ref_sz > 0 and gi0(f, 'sizeInBytes') >= 1.25 * ref_sz)):
                if fid not in seen_ids:
                    pool.append(f)
                    seen_ids.add(fid)
                up_ids.add(fid)
    ic, iy, *id_ = modops.version_key(installed)

    def keep_f(f):
        v = gs(f, 'version')
        ok = bool(v) and not vnew(installed, v) and not (since and 0 < epoch(f) < since - 86400) if gin(f, 'fileId', up_ids) else vnew(v,
            installed) and not 0 < epoch(f) <= since
        if not ok:
            return False
        if listed and not (epoch(f) or since) and iy:
            a, x, *b = modops.version_key(v)
            if x and (a, b) == (ic, id_):
                return False
        return True
    cands = lflt(keep_f, pool)
    has_ft = bool(tier_l) and any((res_of(name(x)) in ('', tier_l) for x in cands))
    has_4k = can_up and any((res_of(name(x)) == '4k' for x in cands))
    bad_r = gt({'4k': _QT108, '2k': _QT109, '1k': _QT110}, tier_l)

    def wrong_res(f):
        cand = res_of(name(f))
        return bool(has_ft
                and cand in bad_r) if not cur_res else bool(cand) and cand != cur_res if not can_up else False if cand == '4k' else has_4k if not cand else True if cand == '2k' and any((gin(u,
                'fileId', up_ids) and not vnew(gs(f, 'version'), gs(u, 'version')) for u in cands)) else cand != cur_res
    return [f for f in cands if not wrong_res(f)]

def update_lookups(ctx, modids, repos, *, files, latest, query=None):
    import modops, modops_sources
    cache = update_cache(ctx)
    down = []
    if query and (until := cache.get('cooldown_until')):
        down.append(modops.ModopsError(f'Nexus metadata API rate limited until {time.ctime(until)}'))
    need = [] if down or not query else sk((m for m in dict.fromkeys((int(m) for m in modids if str(m).isdigit())) if gno(cache, f'update:{m}')),
        lambda m: gor(cache.rows, f'update:{m}', [0])[0])

    def nexus(mid, call=None):
        if query and not call and (rows := cache.get(f'update:{mid}')) is not None:
            return rows
        if down:
            raise down[0].with_traceback(None)
        try:
            rows = call() if call else files(mid)
        except Exception as e:
            if _QR111.search((s := str(e))):
                down.append(e)
            if query and _QR112.search(s):
                cache.put('cooldown_until', (wait := (max(1, min(vi(m, 1),
                    86400)) if (m := _QR2000.search(s)) else 3600 if 'quota' in s.lower() else 180)), cache.clock() + wait)
            raise
        if query and not call:
            cache.put(f'update:{mid}', 86400, rows)
        return rows
    for i in range(0, len(need), 25):
        try:
            got = nexus(None, lambda: modops_sources._batch_mod_files(need[i:i + 25], query_fn=query, files_fn=None, calls=[0], cap=1))
            cache.rows.update({f'update:{m}': [cache.clock(), 86400, rows] for m, rows in got.items() if rows})
        except Exception:
            pass
        if down or lle(need, (end := (i + 25))) or not end % 250:
            cache.save()
        if down:
            break
    tags = dict(zip((names := uniq(repos)), pooled(latest, names, cache)))
    return (nexus, lambda repo: tags[repo].result())

def md5_search(md5, *, secret, breaker, cache, transport=None):
    ban(nfm(_QR114, md5), 'md5 must be 32 lowercase hex characters')
    if (hit := cache.get((key := f'md5:{md5}'))) is not None: return hit
    val = [{'modId': sub2(r, 'mod', 'mod_id'), 'fileId': sub2(r, 'file_details', 'file_id')}
        for r in _get('games/{}/mods/md5_search/{}.json'.format(GAME, md5), secret, breaker=breaker, transport=transport) or []]
    return cache.put(key, 604800 if val else 3600, val) or val

def premium_files(ctx, wanted, *, breaker=None, transport=None, opener=None):
    import modops, modops_net
    if not wanted or (secret := read_credential()) is None:
        return
    br = breaker or Breaker(cap=9 * len(wanted) + 9)
    suffixes = read_json(modops.ROOT / 'config/network-closure.json')['nexus_cdn_suffixes']
    kw = mk('secret breaker transport cache', secret, br, transport, MetaCache(None))
    opener = opener or modops_net.build_opener((), host_suffixes=suffixes)
    with secret:
        try:
            premium = gis(_get('users/validate.json', secret, breaker=br, transport=transport) or {}, 'is_premium')
        except NexusApiError as exc:
            premium = pfm('[acquire] Nexus account not checked: {}', exc.code)
        for key, row in wanted.items() if premium else ():
            for last in _QT995:
                try:
                    for link in _get('games/{}/mods/{}/files/{}/download_link.json'.format(GAME, *key), secret, breaker=br, transport=transport) or ():
                        try:
                            modops_net.check_url((url := quote(vs(link, 'URI'), safe="%/:=&?~+!$,;'@()*[]")), (), host_suffixes=suffixes)
                            break
                        except modops_net.NetRefused: pass
                    else: raise NexusApiError('NO_LINK')
                    name = gs_o(row, 'archive')
                    if new(name.lower(), _QT0): name = unquote(url.split('?')[0].rsplit('/', 1)[-1])
                    part = sfx_p((path := modops._free_path(dl_p(ctx, modops.archive_name(name)), '-')), '.part')
                    digest = hashlib.md5()
                    try:
                        with opener.open(urllib.request.Request(url, headers={'User-Agent': HEADERS['User-Agent']}), timeout=90) as answer, open(part,
                        'wb') as out:
                            while (chunk := answer.read(1 << 20)):
                                digest.update(chunk)
                                out.write(chunk)
                        if gne(row, 'md5', (found := digest.hexdigest())) and {'modId': key[0], 'fileId': key[1]} not in md5_search(found, **kw):
                            raise NexusApiError('HASH_MISMATCH')
                        os.replace(part, path)
                    finally: unlink_ok(part)
                except Exception as exc:
                    code = getattr(exc, 'code', ename(exc))
                    wait = br.until - br.clock()
                    if ga(exc, 'errno') == errno.ENOSPC: raise
                    if code == 'HTTP_403': br.state = 'CLOSED'
                    if br.state == 'OPEN_QUOTA' and wait <= 3700:
                        print('[acquire] Nexus 每小時額度用完，{:.0f} 分鐘後自動繼續。'.format(wait / 60))
                        br.sleep(max(0, wait))
                    elif br.state != 'CLOSED': return pfm('[acquire] Nexus Premium stopped: {}', br.state)
                    elif last: pfm('[acquire] {}: Nexus Premium download failed ({}); it stays on the download page', row['name'], code)
                else:
                    yield (key, path, found)
                    break
