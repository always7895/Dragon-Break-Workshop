"""Nexus REST v1 (M3 OD-2): MO2 key in memory, read-only metadata, Premium-gated links."""
import configparser, contextlib, ctypes, ctypes.wintypes as w, datetime, email.utils, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path, PureWindowsPath
API_HOST, GAME, TARGET, APP_VERSION = "api.nexusmods.com", "skyrimspecialedition", "ModOrganizer2_APIKEY", "1.10.0"
MAX_KEYED_CALLS, DAILY_FLOOR, HOURLY_FLOOR, FAULT_LIMIT, FAULT_COOLDOWN, TIMEOUT, MAX_BODY = 60, 1000, 100, 3, 300, 15, 4 << 20
CDN_SUFFIXES = (".nexus-cdn.com",)  # shortcut: from a fixture; recheck on a real Premium reply
HEADERS = {"Accept": "application/json", "Application-Name": "DragonBreakWorkshop", "Application-Version": APP_VERSION, "User-Agent": f"DragonBreakWorkshop/{APP_VERSION}"}
REDACTED = f"<REDACTED:{TARGET}>"
class NexusApiError(RuntimeError): code, __str__ = property(lambda self: self.args[0]), lambda self: " ".join(filter(None, self.args))
class NexusPolicyError(NexusApiError): pass
class SecretBuffer:
    """Redacted, unpicklable, zeroed on exit; tests prove sink absence (U-2)."""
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
    """MO2's key or None. Blob zeroed before CredFree; only mutable copies."""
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
    """T7 G-2 seam: modops_net checks the exact host and sends through its ProxyHandler({}) opener with redirects=0, so the apikey never follows a hop. Refusals become NexusApiError NET_<code>."""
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
    """CLOSED/OPEN_QUOTA/OPEN_AUTH/OPEN_FAULT plus 60 keyed metadata calls per run (D-10).
    Premium link calls (links) skip that cap: only the X-RL-Hourly/Daily-Remaining floors stop them.
    max_pause > 0 pauses out a short quota window (X-RL-Hourly/Daily-Remaining at the floor)
    through the injected sleep, records it in delays, then resumes; longer windows still fail."""
    def __init__(self, clock=time.time, sleep=time.sleep, max_pause=0):
        self.state, self.until, self.faults, self.calls, self.clock, self.sleep, self.limits = "CLOSED", 0.0, 0, 0, clock, sleep, {}
        self.max_pause, self.delays, self.links = max_pause, [], 0
    def wait_quota(self):
        wait = self.until - self.clock()
        if self.state == "OPEN_QUOTA" and 0 < wait <= self.max_pause and not self.delays:  # at most one short quota pause per run
            self.sleep(wait)
            self.delays.append(wait)
    def allow(self, link=False): return self.state != "OPEN_AUTH" and (link or self.calls < MAX_KEYED_CALLS) and (self.state == "CLOSED" or self.clock() >= self.until)
    def record(self, status, headers):
        now, h = self.clock(), {str(k).casefold(): v for k, v in (headers or {}).items()}
        for k, conv in (("daily-remaining", _num), ("hourly-remaining", _num), ("daily-reset", _epoch), ("hourly-reset", _epoch)):
            if (v := conv(h.get(f"x-rl-{k}"))) is not None: self.limits[k] = v
        low = [p for p, floor in (("daily", DAILY_FLOOR), ("hourly", HOURLY_FLOOR)) if self.limits.get(f"{p}-remaining", floor + 1) <= floor]
        if status in (401, 403): self.state, _ = "OPEN_AUTH", print("Nexus rejected the MO2 key: re-link it in MO2 Settings > Nexus.", file=sys.stderr)
        elif status == 429 or low:
            future = [t for p in low if (t := self.limits.get(f"{p}-reset")) and t > now]
            ra = _retry_after(h.get("retry-after"), now)
            until = float("inf") if (low and len(future) < len(low)) else max(future) if future else (ra if ra and ra > now else float("inf"))
            self.state, self.until = "OPEN_QUOTA", until
        elif status == 0 or status >= 500:
            self.faults += 1
            if self.faults >= FAULT_LIMIT: self.state, self.until = "OPEN_FAULT", now + FAULT_COOLDOWN
        else: self.state, self.faults = "CLOSED", 0
def _get(path, secret, *, breaker, transport=None, link=False):
    u = urllib.parse.urlsplit(f"https://{API_HOST}/v1/{path}")
    if u.hostname != API_HOST or u.port or not u.path.startswith("/v1/"): raise NexusApiError("URL_REFUSED")
    endpoint, req = u.path.rsplit("/", 1)[-1].split(".")[0], urllib.request.Request(u.geturl(), headers=HEADERS, method="GET")
    send = transport or default_transport()
    try:
        req.add_unredirected_header("apikey", bytes(secret))
        for attempt in (0, 1):
            breaker.wait_quota()
            if not breaker.allow(link): raise NexusApiError(breaker.state if breaker.state != "CLOSED" else "CALL_CAP", endpoint)
            if link: breaker.links += 1
            else: breaker.calls += 1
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
    """Rows [stored_at, ttl, value]; 5,000 max, oldest evicted."""
    def __init__(self, path, clock=time.time):
        self.path, self.clock, self.rows = Path(path) if path else None, clock, {}
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
            if self.path and self.path.is_file() and isinstance(raw := json.loads(self.path.read_text(encoding="utf-8")).get("rows"), dict):
                self.rows = {k: v for k, v in raw.items() if isinstance(v, list) and len(v) == 3 and all(isinstance(v[i], (int, float)) and not isinstance(v[i], bool) for i in (0, 1))}
    def save(self):
        with contextlib.suppress(OSError): self.path and _write_json(self.path, {"schema": "dragonbreak.nexus-meta.v1", "rows": self.rows})
    def get(self, key): return row[2] if (row := self.rows.get(key)) and self.clock() - row[0] < row[1] else None
    def put(self, key, ttl, value):
        self.rows[key] = [self.clock(), ttl, value]
        for k in sorted(self.rows, key=lambda k: self.rows[k][0])[: max(0, len(self.rows) - 5000)]: del self.rows[k]
        self.save()
def _cached(key, ttl, path, shape, *, secret, breaker, cache, transport=None):
    if (hit := cache.get(key)) is not None: return hit
    value = shape(_get(path, secret, breaker=breaker, transport=transport))
    return cache.put(key, ttl(value) if callable(ttl) else ttl, value) or value
def validate(secret, *, breaker, cache, transport=None):
    body = _get("users/validate.json", secret, breaker=breaker, transport=transport) or {}  # echoes the key: keep 2 flags
    if not isinstance(body, dict): raise NexusApiError("BAD_JSON", "validate")
    account = {"is_premium": body.get("is_premium") is True, "is_supporter": body.get("is_supporter") is True, "validated_at": int(breaker.clock())}
    return cache.put(f"validate:{secret.last_written}", 3600, account) or {**account, "fresh": True}
def _shape_files(b):
    if b is None: return {}
    if not isinstance(b, dict) or not isinstance(files := b.get("files", []), list): raise NexusApiError("BAD_JSON", "files")
    if any(not isinstance(f, dict) or f.get("file_id") is None for f in files): raise NexusApiError("BAD_JSON", "files")
    return {str(f["file_id"]): {k: f.get(k) for k in ("file_name", "version", "category_id", "size_kb", "md5")} for f in files}
def mod_info(mod_id, **kw): return _cached(f"mod:{int(mod_id)}", 21600, f"games/{GAME}/mods/{int(mod_id)}.json", lambda b: {k: (b or {}).get(k) for k in ("name", "version", "available", "status")}, **kw)
def mod_files(mod_id, **kw): return _cached(f"files:{int(mod_id)}", 21600, f"games/{GAME}/mods/{int(mod_id)}/files.json", _shape_files, **kw)
def md5_search(md5, **kw):
    if not re.fullmatch(r"[0-9a-f]{32}", md5): raise ValueError("md5 must be 32 lowercase hex characters")
    return _cached(f"md5:{md5}", lambda v: 604800 if v else 3600, f"games/{GAME}/mods/md5_search/{md5}.json", lambda b: [{"modId": r["mod"]["mod_id"], "fileId": r["file_details"]["file_id"]} for r in b or []], **kw)
def updated(period, *, cache, **kw):
    if period not in ("1d", "1w", "1m"): raise ValueError("period must be 1d, 1w or 1m")
    ids = _cached(f"updated:{period}", 86400, f"games/{GAME}/mods/updated.json?period={period}", lambda b: [r["mod_id"] for r in b or []], cache=cache, **kw)
    if any([(cache.rows.pop(f"mod:{m}", None), cache.rows.pop(f"files:{m}", None)) != (None, None) for m in ids]): cache.save()
    return ids
def premium_download_url(account, mod_id, file_id, *, secret, breaker=None, transport=None):
    if account.get("is_premium") is not True or account.get("fresh") is not True: raise NexusPolicyError("NEXUS_PREMIUM_REQUIRED")
    links = _get(f"games/{GAME}/mods/{int(mod_id)}/files/{int(file_id)}/download_link.json", secret, breaker=breaker or Breaker(), transport=transport, link=True)
    if links is not None and not isinstance(links, list): raise NexusApiError("BAD_JSON", "links")
    for link in links or ():
        if not isinstance(link, dict): continue
        try: u = urllib.parse.urlsplit(str(link.get("URI", "")))
        except ValueError: continue
        if u.scheme == "https" and u.port in (None, 443) and not u.username and not u.password and (u.hostname or "").endswith(CDN_SUFFIXES): return u.geturl()
    raise NexusApiError("CDN_HOST_REFUSED")
def download_premium_archive(account, mod_id, file_id, dest, *, secret, md5=None, sha256=None, breaker=None, transport=None):
    """Premium only: stream the CDN archive to dest through modops_net, pinned by the files.json md5 (or a sha256)."""
    import modops_net
    url = premium_download_url(account, mod_id, file_id, secret=secret, breaker=breaker, transport=transport)
    try: return modops_net.fetch_to_file(url, dest, hosts=(), host_suffixes=CDN_SUFFIXES, redirects=0, md5=md5, sha256=sha256)
    except modops_net.NetRefused as e: raise NexusApiError(f"NET_{e.code}") from None
_OPEN, _ARC = ("OPEN_AUTH", "OPEN_QUOTA", "OPEN_FAULT"), re.compile(r'[^\x00-\x1f/\\:*?"<>|]+\.(?:7z|zip|rar)', re.I)
_DEV = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9\xb9\xb2\xb3]|LPT[1-9\xb9\xb2\xb3])", re.I)
def _arc_name(raw, modid, fileid):  # cross-platform basename; reject reserved device names, dot-stems, >128 chars
    n = PureWindowsPath(str(raw or "")).name.strip()
    stem = n.rsplit(".", 1)[0].strip(" .") if "." in n else ""
    return n if 0 < len(n) <= 128 and stem and _ARC.fullmatch(n) and not _DEV.fullmatch(stem.split(".", 1)[0].strip(" ")) else f"nexus-{modid}-{fileid}.7z"
def _same_md5(path, want, excl, hash_file):
    try: return path.is_file() and not path.is_symlink() and str(path.resolve()).casefold() not in excl and hash_file(path, "md5") == want
    except OSError: return False
def _save_limits(modops, breaker):
    with contextlib.suppress(OSError): breaker.limits and _write_json(modops / "nexus-ratelimit.json", breaker.limits)
def _breaker_stop(code, breaker):
    return code if code in _OPEN else breaker.state if breaker.state in ("OPEN_AUTH", "OPEN_FAULT") else "OPEN_QUOTA" if breaker.state == "OPEN_QUOTA" and (breaker.delays or breaker.until - breaker.clock() > breaker.max_pause) else None
def auto_download_pending(ctx, pending, resolved, record_ready, *, max_pause=90, transport=None, excluded=()):
    """Premium MO2 key: fetch unresolved Nexus files through the API, MD5-pinned; anything else stays on the click page."""
    from modops_shared import hash_file
    if (secret := read_credential()) is None: return {"tier": "NONE", "route": "CLICK_PAGE", "downloaded": 0, "skipped": 0}
    modops, breaker, excl = Path(ctx.mo2) / "modops", Breaker(max_pause=max_pause), {str(Path(x).resolve()).casefold() for x in excluded}
    try:
        cache = MetaCache(modops / "nexus-meta.json")
        try: acct = validate(secret, breaker=breaker, cache=cache, transport=transport)
        except NexusApiError as exc: return {"tier": "NONE", "route": "CLICK_PAGE", "downloaded": 0, "skipped": 0, "error": exc.code}
        if acct.get("is_premium") is not True or acct.get("fresh") is not True:
            print("[acquire] MO2 Nexus API key detected (tier=FREE): official API auto-download requires Nexus Premium; using click page")
            return {"tier": "FREE", "route": "CLICK_PAGE", "downloaded": 0, "skipped": 0}
        todo, done, skipped, capped, stop = [(k, rows) for k, rows in pending.items() if k not in resolved], 0, 0, False, None
        if todo: print(f"[acquire] MO2 Nexus Premium API key verified: auto-downloading {len(todo)} Nexus archive(s)")
        for (modid, fileid), rows in todo:
            want = next((d for r in rows if re.fullmatch(r"[0-9a-f]{32}", d := str(r.get("md5") or "").lower())), "")
            fname = next((r.get("archive") for r in rows if r.get("archive")), None)
            if not want and not capped:
                try: fmeta = (mod_files(modid, secret=secret, breaker=breaker, cache=cache, transport=transport) or {}).get(str(fileid)) or {}
                except NexusApiError as exc:
                    if (stop := _breaker_stop(exc.code, breaker)): break
                    capped, fmeta = capped or exc.code == "CALL_CAP", {}
                want, fname = str(fmeta.get("md5") or "").lower(), fmeta.get("file_name") or fname
            if not re.fullmatch(r"[0-9a-f]{32}", want):
                skipped += 1
                print(f"[acquire] Nexus {modid}/{fileid}: no MD5 pin; left on the click page")
                continue
            base, n = (dest := Path(ctx.downloads) / _arc_name(fname, modid, fileid)), 0
            while (dest.exists() or dest.is_symlink()) and not _same_md5(dest, want, excl, hash_file):
                dest, n = base.with_name(f"{base.stem}-{fileid}{f'-{n}' if n else ''}{base.suffix}"), n + 1
            if not dest.exists():
                for retry in (0, 1):
                    try:
                        download_premium_archive(acct, modid, fileid, dest, secret=secret, md5=want, breaker=breaker, transport=transport)
                        break
                    except (NexusApiError, OSError) as exc:
                        code = exc.code if isinstance(exc, NexusApiError) else type(exc).__name__
                        if retry == 0 and breaker.state == "OPEN_QUOTA" and not breaker.delays and 0 < breaker.until - breaker.clock() <= breaker.max_pause: continue
                        if (stop := _breaker_stop(code, breaker)): break
                        skipped, _ = skipped + 1, print(f"[acquire] Nexus {modid}/{fileid}: API download failed ({code}); left on the click page")
                        break
                if stop: break
                if not dest.is_file(): continue
            record_ready((modid, fileid), dest, want)
            done += 1
        if stop: print(f"[acquire] Nexus API stopped ({stop}); the rest stays on the click page")
        return {"tier": "PREMIUM", "route": "PREMIUM_API", "downloaded": done, "skipped": skipped, "stopped_reason": stop}
    finally: secret.zero(), _save_limits(modops, breaker)
def account_mode_for(secret, *, handoff=False, breaker=None, cache=None, transport=None):
    if secret is None: return {"route": "CLICK_PAGE", "handoff": handoff, "tier": "NONE"}
    try: acct = validate(secret, breaker=breaker or Breaker(), cache=cache or MetaCache(None), transport=transport)
    except NexusApiError as e: return {"route": "CLICK_PAGE", "handoff": handoff, "tier": "NONE", "error": e.code}
    tier = "PREMIUM" if acct["is_premium"] and acct["fresh"] else "FREE"
    return {"route": "PREMIUM_API" if tier == "PREMIUM" else "CLICK_PAGE", "handoff": handoff, "tier": tier, "account": acct}
def account_mode(ctx, *, transport=None):
    secret, breaker, modops = read_credential(), Breaker(), Path(ctx.mo2) / "modops"
    try: return account_mode_for(secret, handoff=mo2_handler_matches(ctx), breaker=breaker, cache=MetaCache(modops / "nexus-meta.json"), transport=transport)
    finally: secret and secret.zero(), _save_limits(modops, breaker)
def _assoc_exe():
    fn, buf, n = ctypes.WinDLL("shlwapi").AssocQueryStringW, ctypes.create_unicode_buffer(1024), w.DWORD(1024)
    fn.argtypes, fn.restype = [w.DWORD, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.LPWSTR, ctypes.POINTER(w.DWORD)], ctypes.c_long
    return buf.value if fn(0, 2, "nxm", "open", buf, ctypes.byref(n)) == 0 else None
def _unq(v): return (v[11:-1] if (v := str(v or "").strip().strip('"')).startswith("@ByteArray(") else v).replace("\\\\", "\\")
def _fold(p): return os.path.normcase(os.path.normpath(p)) if p else ""
def mo2_handler_matches(ctx, *, assoc=None):
    """Read-only: nxm runs nxmhandler.exe whose skyrimse handler is this MO2 with ctx.downloads."""
    try:
        exe, ini, mo = Path((assoc or _assoc_exe)() or ""), *(configparser.ConfigParser(interpolation=None, strict=False) for _ in "ab")
        if exe.name.casefold() != "nxmhandler.exe" or not exe.is_file(): return False
        ini.read(exe.with_name("nxmhandler.ini"), encoding="utf-8-sig"), mo.read(Path(ctx.mo2) / "ModOrganizer.ini", encoding="utf-8-sig")
        h, target = ini["handlers"] if ini.has_section("handlers") else {}, _fold(str(Path(ctx.mo2) / "ModOrganizer.exe"))
        ok = any("skyrimse" in _unq(h.get(f"{i}\\games")).split(",") and _fold(_unq(h.get(f"{i}\\executable"))) == target for i in range(1, (_num(h.get("size")) or 0) + 1))
        dl = _unq(mo.get("Settings", "download_directory", fallback="")).replace("%BASE_DIR%", base := _unq(mo.get("Settings", "base_directory", fallback="")) or str(ctx.mo2))
        return ok and _fold(dl or str(Path(base) / "downloads")) == _fold(str(ctx.downloads))
    except (OSError, ValueError, KeyError, configparser.Error): return False
def leak_audit(rounds=20, seed=20261204):
    """Sentinel keys via 200/401/403/429/503 and Premium refusal; counts leaks."""
    import base64, contextlib, io, random, tempfile, traceback
    rng, found, quiet = random.Random(seed), 0, lambda: Breaker(sleep=lambda s: None)
    for _ in range(rounds):
        raw, out = "SENTINEL" + rng.randbytes(12).hex(), io.StringIO()
        forms = {urllib.parse.quote(raw), base64.b64encode(raw.encode()).decode(), json.dumps(raw)[1:-1]} | {raw[i:i + 12] for i in range(len(raw) - 11)}
        secret, body = SecretBuffer(bytearray(raw.encode())), json.dumps({"key": raw, "email": "e@x", "is_premium": False}).encode()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            out.write(repr(account_mode_for(secret, cache=MetaCache(Path(tmp, "meta.json")), breaker=quiet(), transport=lambda r: (200, {}, body))))
            for call in [lambda c=c: _get("users/validate.json", secret, breaker=quiet(), transport=lambda r: (c, {}, body)) for c in (401, 403, 429, 503)] + [lambda: premium_download_url({}, 1, 2, secret=secret)]:
                try: call()
                except NexusApiError: out.write(traceback.format_exc())
            orig_rc = globals()["read_credential"]
            try:
                globals()["read_credential"] = lambda **_k: SecretBuffer(bytearray(raw.encode()))
                out.write(repr(auto_download_pending(type("C", (), {"mo2": Path(tmp), "downloads": Path(tmp)})(), {(1, 2): [{}]}, {}, lambda *a: None, transport=lambda r: (200, {}, body))))
            finally: globals()["read_credential"] = orig_rc
            text = out.getvalue() + f"{secret!r}{secret}{secret:>9}" + str(os.environ) + "".join(f.read_text(encoding="utf-8") for f in Path(tmp).rglob("*") if f.is_file())
        found += sum(f in text for f in forms)
    return found
def main(argv=None):
    if "--leak-audit" not in (sys.argv[1:] if argv is None else argv): return print("usage: --leak-audit") or 2
    return print(f"matches={(m := leak_audit())}") or int(m != 0)
if __name__ == "__main__": sys.exit(main())
