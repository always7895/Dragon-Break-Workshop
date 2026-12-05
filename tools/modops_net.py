"""G-2 sole network gateway (modops_net): every toolkit fetch goes through here.

Remote fetches are HTTPS to an exact hostname allowlist (no userinfo, no raw IP, port 443
only) and must carry a 64-hex SHA-256 pin. Loopback calls (MO2 bridge, ComfyUI) are http to
127.0.0.1 / ::1 only. Every opener drops system proxies (ProxyHandler({})); redirects are
refused or revalidated against the allowlist, and auth headers never cross hosts.
"""
import hashlib
import ipaddress
import re
import ssl
import urllib.parse
import urllib.request

HEX64 = re.compile(r"[0-9a-f]{64}")
LOOPBACK = ("127.0.0.1", "::1")
AUTH_HEADERS = frozenset(("authorization", "apikey", "cookie", "proxy-authorization"))
MAX_REDIRECTS, TIMEOUT, MAX_BYTES = 5, 60, 4 << 30


class NetRefused(RuntimeError):
    @property
    def code(self):
        return self.args[0]


def _is_ip(host):
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def check_url(url, hosts, *, loopback=False):
    """Split url, or raise NetRefused before any socket is opened."""
    try:
        u = urllib.parse.urlsplit(str(url))
        port = u.port
    except ValueError:
        raise NetRefused("URL_MALFORMED", str(url)) from None
    host = u.hostname or ""
    if "@" in u.netloc:
        raise NetRefused("USERINFO_REFUSED", host)
    if loopback:
        if u.scheme != "http" or host not in LOOPBACK or not port:
            raise NetRefused("LOOPBACK_ONLY", host)
        return u
    if u.scheme != "https":
        raise NetRefused("HTTPS_REQUIRED", host)
    if _is_ip(host):
        raise NetRefused("RAW_IP_REFUSED", host)
    if host not in hosts:
        raise NetRefused("HOST_NOT_ALLOWED", host)
    if port not in (None, 443):
        raise NetRefused("PORT_REFUSED", f"{host}:{port}")
    return u


def require_pin(sha256):
    value = sha256 if isinstance(sha256, str) else ""
    if not HEX64.fullmatch(value.lower()):
        raise NetRefused("UNPINNED_ARTIFACT_BLOCKED", repr(sha256))
    return value.lower()


class Redirects(urllib.request.HTTPRedirectHandler):
    """limit 0 refuses every redirect; otherwise each hop is re-checked like the first URL."""
    def __init__(self, hosts, limit=MAX_REDIRECTS):
        self.hosts, self.max_redirections = frozenset(hosts), limit

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.max_redirections:
            raise NetRefused("REDIRECT_REFUSED", newurl)
        new_host = check_url(newurl, self.hosts).hostname
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and new_host != urllib.parse.urlsplit(req.full_url).hostname:
            for name in [h for h in new.headers if h.casefold() in AUTH_HEADERS]:
                del new.headers[name]
            for name in [h for h in new.unredirected_hdrs if h.casefold() in AUTH_HEADERS]:
                del new.unredirected_hdrs[name]
        return new


def build_opener(hosts, *, redirects=MAX_REDIRECTS):
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        Redirects(hosts, redirects))


def _read(opener, req, timeout, max_bytes):
    with opener.open(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise NetRefused("RESPONSE_TOO_LARGE", str(max_bytes))
    return data


def fetch(url, *, sha256, hosts, headers=None, opener=None, timeout=TIMEOUT,
          max_bytes=MAX_BYTES, redirects=MAX_REDIRECTS):
    """Pinned artifact bytes; the pin is checked before the URL and after the body."""
    pin = require_pin(sha256)
    check_url(url, hosts)
    req = urllib.request.Request(url, headers=dict(headers or {}))
    data = _read(opener or build_opener(hosts, redirects=redirects), req, timeout, max_bytes)
    if hashlib.sha256(data).hexdigest() != pin:
        raise NetRefused("HASH_MISMATCH", url)
    return data


def loopback_get(url, *, opener=None, timeout=5, max_bytes=1 << 20):
    """Local services only; proxies are never consulted, so 127.0.0.1 cannot be relayed."""
    check_url(url, (), loopback=True)
    op = opener or build_opener((), redirects=0)
    return _read(op, urllib.request.Request(url), timeout, max_bytes)
