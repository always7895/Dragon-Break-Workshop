"""Nexus REST metadata gateway with in-memory credentials."""
import contextlib, ctypes, ctypes.wintypes as w, datetime, email.utils, errno, functools, hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from modops_shared import read_json
API_HOST, GAME, TARGET, APP_VERSION = "api.nexusmods.com", "skyrimspecialedition", "ModOrganizer2_APIKEY", "1.10.0"
MAX_KEYED_CALLS, DAILY_FLOOR, HOURLY_FLOOR, FAULT_LIMIT, FAULT_COOLDOWN, TIMEOUT, MAX_BODY = 60, 1000, 100, 3, 300, 15, 4 << 20
HEADERS = {"Accept": "application/json", "Application-Name": "DragonBreakWorkshop", "Application-Version": APP_VERSION, "User-Agent": f"DragonBreakWorkshop/{APP_VERSION}"}
REDACTED = f"<REDACTED:{TARGET}>"
class NexusApiError(RuntimeError): code, __str__ = property(lambda self: self.args[0]), lambda self: " ".join(filter(None, self.args))
class SecretBuffer:
    __slots__ = ("_buf", "last_written")
    def __init__(self, buf, last_written=0): self._buf, self.last_written = buf, last_written
    def __repr__(self): return REDACTED
    __str__, __format__ = __repr__, lambda self, spec: REDACTED
    def __reduce__(self): raise TypeError("SecretBuffer cannot be pickled")
    __bytes__, __enter__, __exit__ = lambda self: bytes(self._buf), lambda self: self, lambda self, *exc: self.zero()
    def zero(self): self._buf[:] = bytes(len(self._buf))
class CREDENTIALW(ctypes.Structure): _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR), ("LastWritten", w.FILETIME), ("BlobSize", w.DWORD), ("Blob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", w.DWORD), ("AttrCount", w.DWORD), ("Attrs", ctypes.c_void_p), ("Alias", w.LPWSTR), ("User", w.LPWSTR)]
def _advapi():
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    a.CredReadW.argtypes, a.CredReadW.restype, a.CredFree.argtypes, a.CredFree.restype = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIALW))], w.BOOL, [ctypes.c_void_p], None
    return a
def read_credential(*, api=None):
    api = api or (_advapi() if os.name == "nt" else None)
    if api is None or not api.CredReadW(TARGET, 1, 0, ctypes.byref(p := ctypes.POINTER(CREDENTIALW)())): return None
    try:
        if not (c := p.contents).BlobSize or not c.Blob: return None  # NULL/empty blob: nothing to cast or zero
        raw, written = bytearray(ctypes.cast(c.Blob, ctypes.POINTER(ctypes.c_ubyte * c.BlobSize)).contents), (c.LastWritten.dwHighDateTime << 32) | c.LastWritten.dwLowDateTime
        ctypes.memset(c.Blob, 0, c.BlobSize)
    finally: api.CredFree(p)
    try:
        key = raw[0::2] if raw and len(raw) % 2 == 0 and not any(raw[1::2]) else bytearray(raw)
        while key and key[-1] <= 0x20: key.pop()
        if 16 <= len(key) <= 512 and all(0x21 <= b <= 0x7E for b in key): return SecretBuffer(key, written)
        key[:] = bytes(len(key))
    finally: raw[:] = bytes(len(raw))
def _transport(req, *, opener):
    with opener.open(req, timeout=TIMEOUT) as r:
        body = r.read(MAX_BODY + 1)
        return r.status, dict(r.headers), body if len(body) <= MAX_BODY else b""
def gateway_transport(net):
    hosts = frozenset((API_HOST,))
    opener = net.build_opener(hosts, redirects=0)
    def send(req):
        try:
            net.check_url(req.full_url, hosts)
            return _transport(req, opener=opener)
        except net.NetRefused as e: raise NexusApiError(f"NET_{e.code}") from None
    return send
def default_transport():
    import modops_net  # lazy: the gateway is only needed once a keyed call is sent
    return gateway_transport(modops_net)
def _num(v): return int(v) if re.fullmatch(r"\s*\d+\s*", str(v)) else None
def _epoch(v):
    try: return datetime.datetime.fromisoformat(str(v).strip()).timestamp()
    except ValueError: return None
def _retry_after(v, now):
    if (n := _num(v)) is not None: return now + n
    try: return email.utils.parsedate_to_datetime(str(v).strip()).timestamp() if v else None
    except (TypeError, ValueError, IndexError): return None
class Breaker:
    def __init__(self, clock=time.time, sleep=time.sleep, max_pause=0, cap=MAX_KEYED_CALLS):
        self.state, self.until, self.faults, self.calls, self.clock, self.sleep, self.limits = "CLOSED", 0.0, 0, 0, clock, sleep, {}
        self.max_pause, self.delays, self.cap = max_pause, [], cap
    def wait_quota(self):
        wait = self.until - self.clock()
        if self.state == "OPEN_QUOTA" and 0 < wait <= self.max_pause and not self.delays:  # at most one short quota pause per run
            self.sleep(wait)
            self.delays.append(wait)
    def allow(self): return self.state != "OPEN_AUTH" and self.calls < self.cap and (self.state == "CLOSED" or self.clock() >= self.until)
    def record(self, status, headers):
        now, h = self.clock(), {str(k).casefold(): v for k, v in (headers or {}).items()}
        for k, conv in (("daily-remaining", _num), ("hourly-remaining", _num), ("daily-reset", _epoch), ("hourly-reset", _epoch)):
            if (v := conv(h.get(f"x-rl-{k}"))) is not None: self.limits[k] = v
        low = [p for p, floor in (("daily", DAILY_FLOOR), ("hourly", HOURLY_FLOOR)) if self.limits.get(f"{p}-remaining", floor + 1) <= floor]
        if status in (401, 403): self.state, _ = "OPEN_AUTH", print("Nexus rejected the MO2 key: re-link it in MO2 Settings > Nexus.", file=sys.stderr)
        elif status == 429 or low:
            future = [t for p in low if (t := self.limits.get(f"{p}-reset")) and t > now]
            ra = _retry_after(h.get("retry-after"), now)
            waits = future + [ra] if ra and ra > now else future  # the longest wait wins; an unknown reset stays open
            until = float("inf") if len(future) < len(low) else max(waits, default=float("inf"))
            self.state, self.until = "OPEN_QUOTA", until
        elif status == 0 or status >= 500:
            self.faults += 1
            if self.faults >= FAULT_LIMIT: self.state, self.until = "OPEN_FAULT", now + FAULT_COOLDOWN
        else: self.state, self.faults = "CLOSED", 0
def _get(path, secret, *, breaker, transport=None):
    u = urllib.parse.urlsplit(f"https://{API_HOST}/v1/{path}")
    if u.hostname != API_HOST or u.port or not u.path.startswith("/v1/"): raise NexusApiError("URL_REFUSED")
    endpoint, req = u.path.rsplit("/", 1)[-1].split(".")[0], urllib.request.Request(u.geturl(), headers=HEADERS, method="GET")
    send = transport or default_transport()
    try:
        req.add_unredirected_header("apikey", bytes(secret))
        for attempt in (0, 1):
            breaker.wait_quota()
            if not breaker.allow(): raise NexusApiError(breaker.state if breaker.state != "CLOSED" else "CALL_CAP", endpoint)
            breaker.calls += 1
            try: status, headers, body = send(req)
            except urllib.error.HTTPError as e: status, headers, body = e.code, dict(e.headers or {}), b""
            except OSError: status, headers, body = 0, {}, b""  # URLError and SSLError are OSErrors
            breaker.record(status, headers)
            if not (status >= 500 and attempt == 0 and breaker.state == "CLOSED"): break
            breaker.sleep(1.5)
    finally: req.unredirected_hdrs.clear()  # drop the immutable bytes copy of the key with the request
    if status != 200 and status != 404: raise NexusApiError(f"HTTP_{status}", endpoint)
    try: return json.loads(body) if status == 200 else None
    except ValueError: raise NexusApiError("BAD_JSON", endpoint) from None
def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try: tmp.write_text(json.dumps(obj, sort_keys=True), encoding="utf-8"), os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError): tmp.unlink(missing_ok=True)
        raise
class MetaCache:
    def __init__(self, path, clock=time.time, cap=5000):
        self.path, self.clock, self.rows, self.cap = Path(path) if path else None, clock, {}, cap
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
            if self.path and self.path.is_file() and isinstance(raw := read_json(self.path).get("rows"), dict):
                self.rows = {k: v for k, v in raw.items() if isinstance(v, list) and len(v) == 3 and all(isinstance(v[i], (int, float)) and not isinstance(v[i], bool) for i in (0, 1))}
    def save(self):
        with contextlib.suppress(OSError): self.path and _write_json(self.path, {"schema": "dragonbreak.nexus-meta.v1", "rows": self.rows})
    def get(self, key): return row[2] if (row := self.rows.get(key)) and 0 <= self.clock() - row[0] < row[1] else None
    def put(self, key, ttl, value):
        self.rows[key] = [self.clock(), ttl, value]
        for k in sorted(self.rows, key=lambda k: self.rows[k][0])[: len(self.rows) - self.cap] if len(self.rows) > self.cap else (): del self.rows[k]
        self.save()
GITHUB_ETAGS = None  # the update run's MetaCache while its GitHub checks run
@functools.lru_cache(maxsize=1)
def _gh_cli_token():
    import modops_shared, shutil, subprocess
    try: return str(modops_shared.run_hidden([gh, "auth", "token"], timeout=10).stdout).strip() if (gh := shutil.which("gh")) else ""
    except (OSError, subprocess.SubprocessError): return ""
def github_fetch(url, headers, fetch):  # the user's token (never logged) and a cached ETag; a rejected token falls back to an anonymous call
    if not url.startswith("https://api.github.com/"): return fetch(headers)
    import modops_net, types
    token, cache, key, seen, kw = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or _gh_cli_token(), GITHUB_ETAGS, f"etag:{url}", [], {}
    gone = "gone:" + "/".join(url.split("/")[4:6]) if cache and url.endswith("/releases/latest") else None  # modops._last_copy keeps its archive
    if cache:
        opener = modops_net.build_opener(("api.github.com",), redirects=0)
        kw["opener"] = types.SimpleNamespace(open=lambda *a, **k: seen.append(opener.open(*a, **k)) or seen[-1])
        if row := cache.get(key): headers = {**headers, "If-None-Match": row[0]}
    for auth in ({"Authorization": f"Bearer {token}"}, {}) if re.fullmatch(r"[!-~]+", token) else ({},):
        try: value = fetch({**headers, **auth}, **kw)
        except urllib.error.HTTPError as e:
            if e.code == 304 and cache and row: return row[1]
            if e.code == 404 and gone: cache.rows[gone] = [cache.clock(), 2592000, True]
            if e.code != 401 or not auth: raise
        else: break
    if gone in (cache.rows if cache else ()): cache.rows[gone] = [cache.clock(), 2592000, False]
    if seen and (etag := seen[-1].headers.get("ETag")): cache.rows[key] = [cache.clock(), 2592000, [etag, value]]
    return value
def update_cache(ctx): return MetaCache(Path(ctx.mo2) / "modops" / "update-meta-cache.json", cap=50000)
def pooled(fn, items, cache=None):  # GitHub calls in fn revalidate the cache's ETags
    global GITHUB_ETAGS
    import concurrent.futures as cf
    GITHUB_ETAGS = cache
    with cf.ThreadPoolExecutor(max_workers=8) as pool: futures = [pool.submit(fn, item) for item in items]
    GITHUB_ETAGS = None  # errors stay in their futures
    if cache and cache.rows: cache.save()
    return futures
_RES_TIER = re.compile(r"(?i)(?<![a-z0-9])(16k|[1248]k|512|1024|2048|4096|8192)(?![a-z0-9])")
_RES_NORM = {"512": "1k", "1024": "1k", "2048": "2k", "4096": "4k", "8192": "8k"}
_ARC_TAIL = re.compile(r"(?i)(?:-\d{3,}(?:-[\da-z.]+)*)?\.(?:zip|7z|rar)$")
_RUNTIME_VER = re.compile(r"\b1\.(?:5\.97|6\.\d{3,4}|7\.\d{2,3})\b")
def newer_files(entry, files, installed, own):  # same title first, then its prefix; never an older upload, hotfix-over-main, wrong build, or resolution downgrade
    import html, modops, modops_add, modops_sources as src
    cur_row = next((f for f in files if str(f.get("fileId")) == str(own)), None)
    raw_title = (cur_row.get("name") if isinstance(cur_row, dict) and cur_row.get("name") else entry.get("file_name")) or ""
    title, name, epoch = html.unescape(str(raw_title)).casefold(), lambda f: html.unescape(str(f.get("name") or "")).casefold(), modops._upload_epoch
    clean_title = _ARC_TAIL.sub("", title)
    patch = bool(title and entry.get("patch_for"))
    def bare(s):
        s = _RES_TIER.sub(lambda m: _RES_NORM.get(m.group(1).casefold(), m.group(1).casefold()), _ARC_TAIL.sub("", s))
        rts = _RUNTIME_VER.findall(s)
        out = re.sub(r"(?i)[\s_-]*(?<![a-z0-9])\(?v?\d+(?:[._]\d+)+\w*\)?|[\s_-]+v\d+\b", "", s).strip()
        return f"{out} {' '.join(rts)}".strip() if rts else out
    cat = lambda f: str(f.get("category", "")).upper()
    cur_addon = bool(title and src._ADDON_MAIN.search(title))
    rows = [f for f in files if (cat(f) not in ("ARCHIVED", "OLD_VERSION", "REMOVED", "DELETED") if patch else cat(f) in ("MAIN", "1"))
            and not src.wrong_build(f) and not modops_add.foreign(name(f)) and (patch or cur_addon or not src._ADDON_MAIN.search(name(f)))]
    named = title and ([f for f in rows if bare(name(f)) == bare(title)] or [f for f in rows if name(f).startswith(clean_title)])
    since = (epoch(cur_row) if isinstance(cur_row, dict) else 0) or str(own) == str(entry.get("fileid")) and entry.get("file_date_epoch") or 0
    listed = any(str(f.get("fileId")) == str(own) for f in rows)
    res_of = lambda s: _RES_NORM.get(m.group(1).casefold(), m.group(1).casefold()) if (m := _RES_TIER.search(_ARC_TAIL.sub("", s))) else ""
    cur_res = res_of(title)
    def wrong_res(f):
        if not cur_res: return False
        cand = res_of(name(f))
        return bool(cand) and cand != cur_res
    def variant(f):  # undated 1.2L and 1.2S offered side by side are editions; 1.0a that left the page for 1.0b was patched
        (a, x, *b), (c, y, *d) = modops.version_key(f.get("version", "")), modops.version_key(installed)
        return listed and not (epoch(f) or since) and bool(x and y) and (a, b) == (c, d)
    allow_single = len(rows) == 1 and not entry.get("_shared_modid") and (cur_row is None or cat(cur_row) in ("MAIN", "1", "OLD_VERSION", "ARCHIVED"))
    pool = named if named or patch else (rows if not title or allow_single else [])
    return [f for f in pool if modops.version_newer(f.get("version", ""), installed) and not 0 < epoch(f) <= since and not variant(f) and not wrong_res(f)]
def update_lookups(ctx, modids, repos, *, files, latest, query=None):
    """(nexus, github) lookups. query: 25 mods per call into a one-day disk cache, oldest first; a Nexus outage stops later calls."""
    import modops, modops_sources
    cache, down = update_cache(ctx), []
    if query and (until := cache.get("cooldown_until")): down.append(modops.ModopsError(f"Nexus metadata API rate limited until {time.ctime(until)}"))
    need = [] if down or not query else sorted((m for m in dict.fromkeys(int(m) for m in modids if str(m).isdigit()) if cache.get(f"update:{m}") is None), key=lambda m: (cache.rows.get(f"update:{m}") or [0])[0])
    def nexus(mid, call=None):
        if query and not call and (rows := cache.get(f"update:{mid}")) is not None: return rows
        if down: raise down[0].with_traceback(None)
        try: rows = call() if call else files(mid)
        except Exception as e:
            s = str(e)
            if re.search(r"(?i)rate limited|quota exhausted|unavailable|retries exhausted", s): down.append(e)
            if query and re.search(r"(?i)rate limited|quota exhausted", s):
                cache.put("cooldown_until", wait := max(1, min(int(m[1]), 86400)) if (m := re.search(r"Retry-After (\d+)s", s)) else (3600 if "quota" in s.lower() else 180), cache.clock() + wait)
            raise
        if query and not call: cache.put(f"update:{mid}", 86400, rows)
        return rows
    for i in range(0, len(need), 25):
        with contextlib.suppress(Exception):  # an outage fills down; any other failed batch is asked again mod by mod
            got = nexus(None, lambda: modops_sources._batch_mod_files(need[i:i + 25], query_fn=query, files_fn=None, calls=[0], cap=1))
            cache.rows.update({f"update:{m}": [cache.clock(), 86400, rows] for m, rows in got.items() if rows})
        if down or (end := i + 25) >= len(need) or end % 250 == 0: cache.save()
        if down: break
    tags = dict(zip(names := list(dict.fromkeys(repos)), pooled(latest, names, cache)))
    return nexus, lambda repo: tags[repo].result()
def _cached(key, ttl, path, shape, *, secret, breaker, cache, transport=None):
    if (hit := cache.get(key)) is not None: return hit
    value = shape(_get(path, secret, breaker=breaker, transport=transport))
    return cache.put(key, ttl(value) if callable(ttl) else ttl, value) or value
def md5_search(md5, **kw):
    if not re.fullmatch(r"[0-9a-f]{32}", md5): raise ValueError("md5 must be 32 lowercase hex characters")
    return _cached(f"md5:{md5}", lambda v: 604800 if v else 3600, f"games/{GAME}/mods/md5_search/{md5}.json", lambda b: [{"modId": r["mod"]["mod_id"], "fileId": r["file_details"]["file_id"]} for r in b or []], **kw)
def _premium_file(ctx, key, row, opener, suffixes, **kw):
    import modops, modops_net
    for link in _get("games/{}/mods/{}/files/{}/download_link.json".format(GAME, *key), kw["secret"], breaker=kw["breaker"], transport=kw["transport"]) or ():
        with contextlib.suppress(modops_net.NetRefused):
            modops_net.check_url(url := urllib.parse.quote(str(link["URI"]), safe="%/:=&?~+!$,;'@()*[]"), (), host_suffixes=suffixes)
            break
    else: raise NexusApiError("NO_LINK")
    name, sent = str(row.get("archive") or ""), urllib.parse.unquote(url.split("?")[0].rsplit("/", 1)[-1])
    if not name.lower().endswith((".7z", ".zip", ".rar")): name = sent
    path = modops._free_path(ctx.downloads / modops.archive_name(name), "-")
    part, digest = path.with_name(path.name + ".part"), hashlib.md5()
    try:
        with opener.open(urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]}), timeout=90) as answer, open(part, "wb") as out:
            while chunk := answer.read(1 << 20): digest.update(chunk), out.write(chunk)
        found = digest.hexdigest()
        if row.get("md5") != found and {"modId": key[0], "fileId": key[1]} not in md5_search(found, **kw): raise NexusApiError("HASH_MISMATCH")
        os.replace(part, path)
    finally: part.unlink(missing_ok=True)
    return path, found
def premium_files(ctx, wanted, *, breaker=None, transport=None, opener=None):
    """Yields (key, path, md5). The official API gives Premium accounts direct links; a free account or no key yields nothing. No link is ever printed."""
    import modops, modops_net
    if not wanted or (secret := read_credential()) is None: return
    br, suffixes = breaker or Breaker(cap=9 * len(wanted) + 9), read_json(modops.ROOT / "config" / "network-closure.json")["nexus_cdn_suffixes"]
    kw = {"secret": secret, "breaker": br, "transport": transport, "cache": MetaCache(None)}
    opener = opener or modops_net.build_opener((), host_suffixes=suffixes)
    with secret:
        try: premium = (_get("users/validate.json", secret, breaker=br, transport=transport) or {}).get("is_premium") is True
        except NexusApiError as exc: premium = print(f"[acquire] Nexus account not checked: {exc.code}")
        for key, row in wanted.items() if premium else ():
            for last in (False, True):  # the second try asks for a fresh link
                try: got = _premium_file(ctx, key, row, opener, suffixes, **kw)
                except Exception as exc:  # one file never stops the others
                    code, wait = getattr(exc, "code", type(exc).__name__), br.until - br.clock()
                    if getattr(exc, "errno", None) == errno.ENOSPC: raise
                    if code == "HTTP_403": br.state = "CLOSED"  # this file only: the account was accepted above
                    if br.state == "OPEN_QUOTA" and wait <= 3700:
                        print(f"[acquire] Nexus 每小時額度用完，{wait / 60:.0f} 分鐘後自動繼續。")
                        br.sleep(max(0, wait))
                    elif br.state != "CLOSED": return print(f"[acquire] Nexus Premium stopped: {br.state}")
                    elif last: print(f"[acquire] {row['name']}: Nexus Premium download failed ({code}); it stays on the download page")
                else:
                    yield key, *got
                    break
