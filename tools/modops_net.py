import hashlib, ipaddress, json, os, re, ssl, urllib.parse, urllib.request
from modops_shared import use_shared
use_shared(globals(), 'net_c')
MAX_REDIRECTS, TIMEOUT, MAX_BYTES, MAX_JSON, CHUNK = 5, 60, 4 << 30, 25 << 20, 1 << 20
class NetRefused(RuntimeError):
    @property
    def code(self): return self.args[0]
def _is_ip(host):
    try: ipaddress.ip_address(host)
    except ValueError: return False
    return True
def check_url(url, hosts, *, loopback=False, host_suffixes=()):
    try:
        u = urllib.parse.urlsplit(str(url))
        port = u.port
    except ValueError: raise NetRefused("URL_MALFORMED", str(url)) from None
    host = u.hostname or ""
    if "@" in u.netloc: raise NetRefused("USERINFO_REFUSED", host)
    if loopback:
        if u.scheme != "http" or host not in LOOPBACK or not port: raise NetRefused("LOOPBACK_ONLY", host)
        return u
    if u.scheme != "https": raise NetRefused("HTTPS_REQUIRED", host)
    if _is_ip(host): raise NetRefused("RAW_IP_REFUSED", host)
    suffixes = tuple(s.casefold() for s in host_suffixes if s.startswith("."))
    if host not in cfs(hosts) and not (suffixes and host.endswith(suffixes)): raise NetRefused("HOST_NOT_ALLOWED", host)
    if port not in _QT100: raise NetRefused("PORT_REFUSED", f"{host}:{port}")
    return u
def require_pin(sha256):
    if nfm(HEX64, (value := as_str(sha256)).lower()): raise NetRefused("UNPINNED_ARTIFACT_BLOCKED", repr(sha256))
    return value.lower()
class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts, limit=MAX_REDIRECTS, suffixes=()): self.hosts, self.max_redirections, self.suffixes = frozenset(hosts), limit, tuple(suffixes)
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.max_redirections: raise NetRefused("REDIRECT_REFUSED", newurl)
        new_host = check_url(newurl, self.hosts, host_suffixes=self.suffixes).hostname
        if (new := super().redirect_request(req, fp, code, msg, headers, newurl)) is not None and new_host != urllib.parse.urlsplit(req.full_url).hostname:
            for name in cf_keep(new.headers, AUTH_HEADERS): del new.headers[name]
            for name in cf_keep(new.unredirected_hdrs, AUTH_HEADERS): del new.unredirected_hdrs[name]
        return new
def build_opener(hosts, *, redirects=MAX_REDIRECTS, host_suffixes=()):
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ssl.create_default_context()), Redirects(hosts, redirects, host_suffixes))
def _read(opener, req, timeout, max_bytes):
    with opener.open(req, timeout=timeout) as resp: data = resp.read(max_bytes + 1)
    if lgt(data, max_bytes): raise NetRefused("RESPONSE_TOO_LARGE", str(max_bytes))
    return data
def loopback_get(url, *, opener=None, timeout=5, max_bytes=1 << 20):
    check_url(url, (), loopback=True)
    return _read((opener or build_opener((), redirects=0)), urllib.request.Request(url), timeout, max_bytes)
def fetch_to_file(url, dest, *, hosts, sha256=None, md5=None, host_suffixes=(), headers=None, opener=None, timeout=TIMEOUT, max_bytes=MAX_BYTES, redirects=MAX_REDIRECTS):
    if (sha256 is None) == (md5 is None): raise NetRefused("UNPINNED_ARTIFACT_BLOCKED", "one of sha256 or md5")
    pin = require_pin(sha256) if md5 is None else str(md5).lower()
    if nfm(HEX64 if md5 is None else HEX32, pin): raise NetRefused("UNPINNED_ARTIFACT_BLOCKED", repr(md5))
    check_url(url, hosts, host_suffixes=host_suffixes)
    digest = hashlib.new("sha256" if md5 is None else "md5")
    size = 0
    req = urllib.request.Request(url, headers=dict(headers or {}))
    op = opener or build_opener(hosts, redirects=redirects, host_suffixes=host_suffixes)
    part = '{}.{}.part'.format(dest, os.getpid())
    try:
        with op.open(req, timeout=timeout) as resp, open(part, "wb") as out:
            while chunk := resp.read(CHUNK):
                size += len(chunk)
                if size > max_bytes: raise NetRefused("RESPONSE_TOO_LARGE", str(max_bytes))
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != pin: raise NetRefused("HASH_MISMATCH", url)
        os.replace(part, dest)
    finally:
        if os.path.exists(part): os.remove(part)
    return pin
def fetch_json(url, *, hosts, headers=None, data=None, opener=None, timeout=TIMEOUT, max_bytes=MAX_JSON, redirects=0):
    check_url(url, hosts)
    req = urllib.request.Request(url, data=data, headers=dict(headers or {}))
    return json.loads(_read(opener or build_opener(hosts, redirects=redirects), req, timeout, max_bytes))
def fetch_text(url, *, hosts, headers=None, opener=None, timeout=TIMEOUT, max_bytes=65536, redirects=0):
    check_url(url, hosts)
    req = urllib.request.Request(url, headers=dict(headers or {}))
    return _read(opener or build_opener(hosts, redirects=redirects), req, timeout, max_bytes).decode("utf-8", "replace")
