import ast, base64, contextlib, ctypes, datetime, hashlib, http.server, io, json, os, pickle, random
import socket, tempfile, threading, traceback, unittest, urllib.error, urllib.parse, urllib.request
from pathlib import Path; from types import SimpleNamespace; from unittest import mock
CDN_SUFFIXES = (".nexus-cdn.com",)
from fixture import ROOT, pn, po, put, rbytes, rtxt, wjson, md, ae, af, ain, at
import fixture  # noqa: F401  a quiet PC
import modops, modops_audit as nc, modops_elevate as el, modops_fastpath
import modops_hostlock as hl, modops_models as models, modops_net as net
import modops_nexus_api as nx, modops_sources as src_gate
CLOSURE = nc.load_closure(ROOT / 'config/network-closure.json')
def tmpdir():
    return tempfile.TemporaryDirectory()
def scan(src):
    return nc.scan_source("tools/x.py", src, CLOSURE)[:2]
class NetworkClosureTests(unittest.TestCase):
    def test_closure_manifest_contents(self):
        ae("modops.network-closure.v1", CLOSURE["schema"])
        for host in ("www.python.org", "github.com", "api.github.com", "api.nexusmods.com",
"objects.githubusercontent.com", "release-assets.githubusercontent.com",
"raw.githubusercontent.com", "download.visualstudio.microsoft.com", "127.0.0.1", "::1"):
            ain(host, CLOSURE["hosts"])
        at(CLOSURE["nexus_cdn_suffixes"]); text = json.dumps(CLOSURE["unresolved_hosts"])
        at(("SkyrimGuild") in (text) and ("Ed25519") in (text))
    def test_load_closure_rejects_schema(self):
        with tmpdir() as d:
            p = Path(d) / "c.json"; put(p, '{"schema": "x"}')
            with self.assertRaises(ValueError):
                nc.load_closure(p)
    def test_host_status(self):
        st = lambda h: nc.host_status(h, CLOSURE)  # noqa: E731
        ae((('STATIC_ALLOWED', 'STATIC_ALLOWED', 'STATIC_UNLISTED'), ('STATIC_UNLISTED', 'STATIC_OWNER_PAGE'), 'STATIC_UNLISTED'),
            ((st('cf-files.nexus-cdn.com'), st('[::1]'), st('nexus-cdn.com')), (st('evil-nexus-cdn.com'), st('www.nexusmods.com')), st('example.com')))
    def test_static_constant_and_request_once(self):
        sites, _ = scan('import urllib.request as u\nAPI = "https://api.nexusmods.com/v2"\n'
                        'def f():\n    return u.urlopen(u.Request(API, data=b""))\n')
        ae([("Request", "api.nexusmods.com", "STATIC_ALLOWED")],
                         [(s["call"], s["host"], s["status"]) for s in sites])
    def test_urlopen_of_request_variable_not_double_counted(self):
        sites, _ = scan('def f(u):\n    req = Request("https://github.com/a")\n' '    return urlopen(req)\n')
        ae(["Request"], [s["call"] for s in sites])
    def test_dynamic_unguarded_and_owner_page_fetch(self):
        sites, _ = scan('def f(url):\n    assert url.startswith("https://")\n' '    return urlopen(url)\n'
'def g():\n    return urlopen(f"https://www.nexusmods.com/{1}")\n')
        ae(["DYNAMIC_UNGUARDED", "STATIC_OWNER_PAGE"], [s["status"] for s in sites])
    def test_guard_by_host_prefix_and_compare(self):
        sites, _ = scan('def f(url, repo):\n'
'    if not url.startswith(f"https://github.com/{repo}/"): raise X\n' '    return urlopen(url)\n'
'def g(p):\n    if p.hostname not in ("127.0.0.1", "::1"): raise X\n'
'    return HTTPConnection(p.hostname, 80)\n')
        ae(["GUARDED", "GUARDED"], [s["status"] for s in sites])
    def test_guard_must_be_about_the_fetched_url(self):
        sites, _ = scan('def f(url, other, p):\n    if other == "github.com": pass\n'
'    if p.startswith("https://github.com/"): pass\n' '    return urlopen(url)\n'
'def g(u):\n    if u.hostname != "api.github.com": raise X\n' '    return urlopen(u.geturl())\n'
'import urllib.parse\n' 'def h(url, base):\n'
'    if urllib.parse.urlsplit(url).hostname != "127.0.0.1": raise X\n'
'    return Request(url), Request(urllib.parse.urljoin(base, "x"))\n')
        ae(["DYNAMIC_UNGUARDED", "GUARDED", "GUARDED", "DYNAMIC_UNGUARDED"],
                         [s["status"] for s in sites])
    def test_connection_literal_host_and_tuple_consts(self):
        sites, lits = scan('URL, N = "http://127.0.0.1:8188/q", 15\n'
'c = HTTPSConnection("evil.example", 443)\n' 'def f():\n    return urlopen(URL)\n')
        ae((['STATIC_UNLISTED', 'STATIC_ALLOWED'], [('127.0.0.1', 'STATIC_ALLOWED')]),
            ([s['status'] for s in sites], [(r['host'], r['status']) for r in lits]))
    def test_literal_urls(self):
        _, lits = scan('A = "see https://www.nexusmods.com/x and http://bad.example/y"\n'
                       'B = f"https://unlisted.example/{1}"\nC = "https://"\n')
        ae([("www.nexusmods.com", "OWNER_PAGE_LINK"), ("bad.example", "STATIC_UNLISTED"),
("unlisted.example", "STATIC_UNLISTED")], sorted([(r["host"], r["status"]) for r in lits],
key=lambda r: r[0] != "www.nexusmods.com"))
    def test_scan_parses_without_executing(self):
        sites, _ = scan('import not_a_real_module\nraise SystemExit(3)\n' 'urlopen("https://github.com/x")\n')
        ae(["STATIC_ALLOWED"], [s["status"] for s in sites])
    def test_audit_pins(self):
        data = {"a": {"sha256": "ab" * 32, "dll-sha256": "OWNER_PIN_REQUIRED"},
"p": {"sha256": "", "pin_status": "OWNER_PIN_REQUIRED"},
"b": [{"exe_sha256": None}, {"sha256": "abc"}, {"sha256": ""}], "sha": "not a pin"}
        rows = nc.audit_pins("config/x.json", data)
        ae([("/a/sha256", "VALID"), ("/a/dll-sha256", "PENDING_OWNER_PIN"),
("/p/sha256", "PENDING_OWNER_PIN"), ("/b/0/exe_sha256", "MISSING_PIN"),
("/b/1/sha256", "INVALID_PIN"), ("/b/2/sha256", "INVALID_PIN")], [(r["pointer"], r["status"]) for r in rows])
    def test_verify_tree_verdicts(self):
        with tmpdir() as d:
            tools, config = Path(d, "tools"), Path(d, "config"); tools.mkdir()
            md(config / "tools")
            put(tools / "a.py", 'urlopen("https://github.com/x")\n')
            wjson(config / "p.json", {"sha256": "cd" * 32})
            rep = nc.verify(tools, config, CLOSURE)
            ae(("CLOSED", ["github.com"]), (rep["verdict"], rep["hosts_seen"]))
            put(config / 'tools/q.json', '{"sha256": "", "pin_status": "OWNER_PIN_REQUIRED"}')
            rep = nc.verify(tools, config, CLOSURE); ae(("OPEN", 1, "config/tools/q.json"),
(rep["verdict"], rep["counts"]["PENDING_OWNER_PIN"], rep["open_pins"][0]["file"]))
            with self.assertRaises(FileNotFoundError):
                nc.verify(Path(d, "nope"), config, CLOSURE)
    def test_verifier_source_has_no_exec(self):
        src = rtxt(ROOT / 'tools/modops_audit.py')
        names = {n.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Name)}
        at(not (names & {"exec", "eval", "compile", "__import__"}) and ("importlib") not in (src))
class NetImportGateTests(unittest.TestCase):
    def rows(self, src, rel="tools/x.py"):
        return [(r["module"], r["status"]) for r in nc.scan_source(rel, src, CLOSURE)[2]]
    def test_raw_network_imports_flagged_outside_gateway(self):
        src = ("import urllib.request\nimport urllib.parse, socketserver\n"
               "from urllib import request\nfrom http.client import HTTPConnection\n"
               "import socket as s\nfrom http import client\nimport http.cookies\n")
        ae([("urllib.request", "NET_IMPORT_OUTSIDE_GATEWAY")] * 2
+ [("http.client", "NET_IMPORT_OUTSIDE_GATEWAY")] + [("socket", "NET_IMPORT_OUTSIDE_GATEWAY")]
+ [("http.client", "NET_IMPORT_OUTSIDE_GATEWAY")], self.rows(src))
        for rel in ("tools/modops_net.py", "slices/modops_net_slice.py"):
            ae([], self.rows(src, rel))
    def test_shell_downloaders_flagged(self):
        src = ('subprocess.run(["curl.exe", "-L", u])\nX = "Invoke-WebRequest -Uri $u"\n'
               'Y = "iwr $u"\nZ = "curly braces and occurl"\n')
        ae(3 * [("shell", "NET_SHELL_OUTSIDE_GATEWAY")], self.rows(src))
    def test_every_open_row_needs_documented_remediation(self):
        with tmpdir() as d:
            tools, config = Path(d, "tools"), Path(d, "config"); tools.mkdir(); config.mkdir()
            put(tools / "a.py", "def f(u):\n    return urlopen(u)\n")
            put(config / "p.json", '{"sha256": null}')
            bare = {**CLOSURE, "remediation": {"MISSING_PIN": "x", "DYNAMIC_UNGUARDED": "y"}}
            ae(1, nc.verify(tools, config, bare)["undocumented_open"])
            plan = {**CLOSURE, "remediation": {"tools/a.py#urlopen": "route via modops_net",
                                               "config/p.json#/sha256": "owner pins"}}
            rep = nc.verify(tools, config, plan)
            ae((('OPEN', 0), 'route via modops_net'), ((rep['verdict'], rep['undocumented_open']), rep['call_sites'][0]['remediation']))
    def test_m3_nexus_api_is_a_documented_gateway_client(self):
        src = rtxt(ROOT / 'tools/modops_nexus_api.py')
        rows = [r for part in nc.scan_source("tools/modops_nexus_api.py", src, CLOSURE) for r in part if r["status"] in nc.OPEN]
        ae({("Request", "DYNAMIC_UNGUARDED"), ("urllib.request", "NET_IMPORT_OUTSIDE_GATEWAY")},
                         {(r.get("call") or r["module"], r["status"]) for r in rows})
        for r in rows:
            at(
                (nc.remediate(r, CLOSURE))
                and ("gateway_transport(modops_net)") in (CLOSURE["remediation"][f"{r['file']}#{r.get('call') or r['module']}"])
            )
        ain("return gateway_transport(modops_net)", src)
    def test_manifest_documents_the_open_sites(self):
        plan = CLOSURE["remediation"]
        for key in ("tools/modops.py#Request", "tools/modops_bootstrap.py#Request",
"tools/modops_gui_run.py#urlopen",
"tools/modops_models.py#HTTPConnection",
"NET_IMPORT_OUTSIDE_GATEWAY", "NET_SHELL_OUTSIDE_GATEWAY"):
            at(plan.get(key), key)
class RepoClosure(unittest.TestCase):
    def test_repo_has_no_undocumented_open_row(self):
        rep = nc.verify(ROOT / "tools", ROOT / "config")
        ae(0, rep["undocumented_open"], [r for k in ("call_sites", "open_pins", "net_imports", "open_literals")
                                                        for r in rep[k] if r["status"] in nc.OPEN and "remediation" not in r])
        ae(([], []),
            ([r for r in rep['call_sites'] + rep['net_imports'] if r['file'] == 'tools/modops_net.py'],
            [r for r in rep['net_imports'] if r['status'] == 'NET_SHELL_OUTSIDE_GATEWAY']))
        at(
            not ([r for r in rep["open_pins"] if r["file"] == "config/network-closure.json"])
            and ([]) == ([r["file"] for r in rep["open_pins"] if r["status"] == "PENDING_OWNER_PIN"])
        )
    def test_audit_source_never_matches_its_own_shell_pattern(self):
        text = rtxt(ROOT / 'tools/modops_audit.py')
        ae([], nc.net_imports("tools/modops_audit.py", ast.parse(text)))
        for hit in ("curl -L u", "curl.exe", "Invoke-WebRequest -Uri u", "invoke-restmethod", "iwr u"):
            at(nc.SHELL_RE.search(hit), hit)
POLICY = src_gate.community_policy()
class CommunitySources(unittest.TestCase):
    def test_policy_shape(self):
        ae((False, [], "NO_TRUSTED_KEYS_REFUSE_ALL"), (POLICY["allow_nsfw"], POLICY["advisory_registries"]["keys"],
                                                                     POLICY["advisory_registries"]["status"]))
        ae([0, 1, 2, 3], [t["tier"] for t in POLICY["tiers"]])
TOOLS = ROOT / "tools"; KEY = "AbCdEfGh1234567890-KeyForTests_xyz"
class FakeAdvapi:
    def __init__(self, blob, found=True):
        self.buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob) if blob else (ctypes.c_ubyte * 1)()
        self.cred = nx.CREDENTIALW(BlobSize=len(blob), Blob=ctypes.cast(self.buf, ctypes.POINTER(ctypes.c_ubyte)))
        self.cred.LastWritten.dwHighDateTime, self.cred.LastWritten.dwLowDateTime = 1, 2
        self.found, self.at_free = found, None
    def CredReadW(self, target, kind, flags, pp):
        assert (target, kind, flags) == ("ModOrganizer2_APIKEY", 1, 0)
        if self.found:
            pp._obj.contents = self.cred
        return int(self.found)
    def CredFree(self, p):
        self.at_free = bytes(self.buf)
def transport(calls, status=200, body=b"{}", headers=None):
    def send(req):
        req.seen = dict(req.unredirected_hdrs)  # _get clears them once the call is over
        calls.append(req)
        if isinstance(status, Exception):
            raise status
        return status, headers or {}, body
    return send
def quiet(**kw):
    return nx.Breaker(sleep=lambda s: None, **kw)
class Credential(unittest.TestCase):
    def test_blob_forms_zeroing_and_redaction(self):
        for blob in (KEY.encode("utf-16-le"), KEY.encode(), (KEY + "\r\n").encode()):
            api = FakeAdvapi(blob)
            with nx.read_credential(api=api) as secret:
                ae((KEY.encode(), 1 << 32 | 2), (bytes(secret), secret.last_written))
                for text in (repr(secret), str(secret), f"{secret}", f"{secret:>40}"):
                    ae("<REDACTED:ModOrganizer2_APIKEY>", text.strip())
                self.assertRaises(TypeError, pickle.dumps, secret)
            ae((bytes(len(blob)), bytes(len(KEY))), (api.at_free, bytes(secret)))
        for blob in (b"", b"short", (KEY[:8] + "\r\n\0" + KEY[8:]).encode(), ("x" * 600).encode(), "Kéy".encode("utf-8") * 8):
            self.assertIsNone(nx.read_credential(api=FakeAdvapi(blob)))
        self.assertIsNone(nx.read_credential(api=FakeAdvapi(KEY.encode(), found=False)))
    def test_null_or_empty_blob_returns_none_and_frees(self):
        for size in (0, 8):  # CredReadW may hand back BlobSize 0 with a NULL Blob; never cast or memset it
            api = FakeAdvapi(KEY.encode())
            api.cred.BlobSize, api.cred.Blob = size, ctypes.POINTER(ctypes.c_ubyte)()
            at((nx.read_credential(api=api)) is None and (api.at_free) is not None)
class Requests(unittest.TestCase):
    def setUp(self):
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
    def test_key_header_is_unredirected_and_host_locked(self):
        calls = []; nx._get("users/validate.json", self.secret, breaker=quiet(), transport=transport(calls))
        req = calls[0]
        ae((('api.nexusmods.com', 'GET'), (KEY.encode(), {})),
            ((urllib.parse.urlsplit(req.full_url).hostname, req.get_method()), (req.seen['Apikey'], req.unredirected_hdrs)))
        at(
            ("Apikey") not in (req.headers)
            and (("DragonBreakWorkshop", nx.APP_VERSION)) == ((req.headers["Application-name"], req.headers["Application-version"]))
        )
        with self.assertRaises(net.NetRefused) as cm:
            net.Redirects({nx.API_HOST}, 0).redirect_request(req, None, 302, "Found", {}, "https://evil.example/x")
        ae("REDIRECT_REFUSED", cm.exception.code)
    def test_key_header_cleared_when_the_send_raises(self):
        calls = []
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=quiet(), transport=transport(calls, 401))
        ae(({}, KEY.encode()), (calls[0].unredirected_hdrs, calls[0].seen["Apikey"]))
    def test_breaker_fuzz_never_calls_while_open(self):
        rng = random.Random(20261204)
        for _ in range(250):
            clock = [1_000_000.0]
            br = nx.Breaker(clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))
            calls = []
            for _ in range(rng.randint(1, 12)):
                status = rng.choice((200, 200, 404, 401, 403, 429, 500, 503, urllib.error.URLError("down")))
                hdr = {"X-RL-Daily-Remaining": str(rng.choice((5000, 1000, 999))), "X-RL-Hourly-Remaining": str(rng.choice((400, 100, 50)))}
                before = len(calls)
                was_open = not br.allow()
                try:
                    nx._get("x.json", self.secret, breaker=br, transport=transport(calls, status, headers=hdr))
                except nx.NexusApiError:
                    pass
                made = len(calls) - before
                if was_open:
                    ae(0, made)
                if status in (401, 403, 429):
                    self.assertLessEqual(made, 1)
                clock[0] += rng.choice((1, 30, 400, 4000))
            self.assertLessEqual(br.calls, nx.MAX_KEYED_CALLS)
    def test_quota_floors_auth_and_call_cap(self):
        clock = [0.0]; br = nx.Breaker(clock=lambda: clock[0], sleep=lambda s: None)
        hdr = {"X-RL-Daily-Remaining": "1000", "X-RL-Daily-Reset": "1970-01-01T01:00:00+00:00", "X-RL-Hourly-Remaining": "400"}
        nx._get("x.json", self.secret, breaker=br, transport=transport([], headers=hdr))
        ae(("OPEN_QUOTA", 3600.0), (br.state, br.until)); clock[0] = 3600.0
        at(br.allow()); br = quiet()
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport([], 401))
        at(("OPEN_AUTH") == (br.state) and not (br.allow())); br, calls = quiet(), []
        for _ in range(nx.MAX_KEYED_CALLS):
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        with self.assertRaises(nx.NexusApiError) as cm:
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        ae(("CALL_CAP", 60), (cm.exception.code, len(calls)))
    def test_5xx_retried_once_then_fault_breaker(self):
        br = quiet()
        calls = []
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls, 503))
        ae(2, len(calls))
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls, 503))
        at(("OPEN_FAULT") == (br.state) and (nx._get("x.json", self.secret, breaker=quiet(), transport=transport([], 404))) is None)
class CacheAndHandoff(unittest.TestCase):
    def test_cache_first_ttls_and_invalidation(self):
        clock, calls, secret = [0.0], [], nx.SecretBuffer(bytearray(KEY.encode()))
        cache = nx.MetaCache(None, clock=lambda: clock[0])
        kw = dict(secret=secret, breaker=quiet(), cache=cache)
        for _ in range(2): ae([], nx.md5_search("0" * 32, transport=transport(calls, 404), **kw))
        ae((1, 3600), (len(calls), cache.rows['md5:' + '0' * 32][1]))
        hit = json.dumps([{"mod": {"mod_id": 5}, "file_details": {"file_id": 9}}]).encode()
        ae(([{'modId': 5, 'fileId': 9}], 604800),
            (nx.md5_search('1' * 32, transport=transport(calls, body=hit), **kw), cache.rows['md5:' + '1' * 32][1]))
        self.assertRaises(ValueError, nx.md5_search, "../../x", **kw)
class LeakAndStatic(unittest.TestCase):
    def test_controller_u2_block(self):
        rng = random.Random(20261204)
        for _ in range(10):
            raw = "SENTINEL" + rng.randbytes(12).hex()
            forms = {raw, urllib.parse.quote(raw), base64.b64encode(raw.encode()).decode(), json.dumps(raw)[1:-1]} | {raw[i:i + 12] for i in range(len(raw) - 11)}
            secret = nx.SecretBuffer(bytearray(raw.encode()))
            buf = io.StringIO()
            for code in (401, 403, 429, 503):
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    with self.assertRaises(nx.NexusApiError) as cm: nx._get("x.json", secret, breaker=quiet(), transport=transport([], urllib.error.HTTPError("u", code, "x", {}, None)))
                text = buf.getvalue() + "".join(traceback.format_exception(cm.exception)) + repr(secret) + str(secret)
                af(any(f in text for f in forms), code)
    def test_archive_cache_m3_rules(self):
        txt = rtxt(TOOLS / "modops_nexus_api.py")
        self.assertNotRegex(txt, r"CredWriteW|CredDeleteW|os\.environ\[[^]]*\]\s*=")
        self.assertNotRegex(txt, r"nxm://|files/\d+/download")
class FakeClock:
    def __init__(self, now=1_000_000.0):
        self.now, self.delays = now, []
    def __call__(self):
        return self.now
    def advance(self, dt):
        self.now += dt
    def sleep(self, dt):
        self.delays.append(dt); self.advance(dt)
def iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).isoformat()
class FakeResponse:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False
    def read(self, n):
        return self.body[:n]
class FakeOpener:
    def __init__(self, status=200, headers=None, body=b"{}"):
        self.reply, self.calls = (status, headers or {}, body), []
    def open(self, req, timeout):
        self.calls.append((req.full_url, timeout)); return FakeResponse(*self.reply)
class QuotaPauseResume(unittest.TestCase):
    def setUp(self):
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
    def test_hourly_exhaustion_pauses_then_resumes(self):
        clock, calls = FakeClock(), []; br = nx.Breaker(clock=clock, sleep=clock.sleep, max_pause=300)
        low = {"X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": iso(clock() + 120), "X-RL-Daily-Remaining": "5000"}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=low))
        ae(("OPEN_QUOTA", clock() + 120), (br.state, br.until))
        ok = {"X-RL-Hourly-Remaining": "400", "X-RL-Daily-Remaining": "5000"}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=ok))
        ae(([120.0], [120.0], "CLOSED", 2), (clock.delays, br.delays, br.state, len(calls)))
    def test_long_daily_window_fails_without_sleeping(self):
        clock, calls = FakeClock(), []; br = nx.Breaker(clock=clock, sleep=clock.sleep, max_pause=300)
        low = {"X-RL-Daily-Remaining": "0", "X-RL-Daily-Reset": iso(clock() + 3600), "X-RL-Hourly-Remaining": "400"}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=low))
        with self.assertRaises(nx.NexusApiError) as cm:
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        ae(("OPEN_QUOTA", [], 1), (cm.exception.code, clock.delays, len(calls)))
        clock.advance(3600); nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        ae((2, []), (len(calls), clock.delays))
    def test_default_breaker_never_pauses(self):
        clock, calls = FakeClock(), []; br = nx.Breaker(clock=clock, sleep=clock.sleep)
        low = {"X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": iso(clock() + 30)}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=low))
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls))
        ae(([], 1), (clock.delays, len(calls)))
    def test_5xx_retry_uses_virtual_sleep(self):
        clock, calls = FakeClock(), []; br = nx.Breaker(clock=clock, sleep=clock.sleep)
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls, 503))
        ae(([1.5], 2), (clock.delays, len(calls)))
class GatewaySeam(unittest.TestCase):
    def setUp(self):
        self.built, self.op = [], FakeOpener(body=b'{"is_premium": true}')
        build = lambda hosts, redirects=5, host_suffixes=(): self.built.append((hosts, redirects)) or self.op  # noqa: E731
        self.enterContext(pn(net, "build_opener", build))
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))
    def test_default_transport_is_the_gateway(self):
        got = nx._get("users/validate.json", self.secret, breaker=quiet())
        ae((({'is_premium': True}, [(frozenset({'api.nexusmods.com'}), 0)]),
            [('https://api.nexusmods.com/v1/users/validate.json', nx.TIMEOUT)]),
            ((got, self.built), self.op.calls))
        af({"make_opener", "transport_for", "Redirects"} & set(vars(nx)))
        ae((200, {}, b""), nx._transport(urllib.request.Request("https://api.nexusmods.com/v1/x"), opener=FakeOpener(body=b"x" * (nx.MAX_BODY + 1))))
    def test_gateway_refuses_other_hosts_before_sending(self):
        send = nx.gateway_transport(net)
        for url in ("https://evil.example/v1/x", "http://api.nexusmods.com/v1/x", "https://api.nexusmods.com:8443/v1/x",
                    "https://u@api.nexusmods.com/v1/x", "https://1.2.3.4/v1/x", "https://cf-files.nexus-cdn.com/v1/x"):
            with self.assertRaises(nx.NexusApiError, msg=url) as cm:
                send(urllib.request.Request(url))
            at(cm.exception.code.startswith("NET_"), url)
        ae([], self.op.calls)
    def test_redirect_refusal_maps_without_leaking(self):
        def hop(req, timeout):
            raise net.NetRefused("REDIRECT_REFUSED", "https://evil.example/?apikey=" + KEY)
        self.op.open = hop
        with self.assertRaises(nx.NexusApiError) as cm:
            nx._get("x.json", self.secret, breaker=quiet(), transport=nx.gateway_transport(net))
        ae(("NET_REDIRECT_REFUSED", "NET_REDIRECT_REFUSED"), (cm.exception.code, str(cm.exception)))
class GatewayOpener(unittest.TestCase):
    def req(self):
        r = urllib.request.Request("https://api.nexusmods.com/v1/x.json", headers={"Authorization": "Bearer t", "Cookie": "c"})
        r.add_unredirected_header("apikey", KEY); return r
    def test_real_gateway_opener_is_proxy_free_and_hop_free(self):
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.example:3128"}):
            op = net.build_opener(frozenset({nx.API_HOST}), redirects=0)
            plain = urllib.request.build_opener()
        proxied = lambda o: [h for h in o.handlers if isinstance(h, urllib.request.ProxyHandler)]  # noqa: E731
        ae((0, 1), (len(proxied(op)), len(proxied(plain))))  # ProxyHandler({}) suppresses env proxies
        hop = next(h for h in op.handlers if isinstance(h, net.Redirects))
        for url in ("https://api.nexusmods.com/v1/y.json", "https://cf-files.nexus-cdn.com/a.7z"):
            self.assertRaises(net.NetRefused, hop.redirect_request, self.req(), None, 302, "Found", {}, url)
    def test_suffix_hop_strips_auth_and_revalidates(self):
        h = net.Redirects({nx.API_HOST}, 5, CDN_SUFFIXES)
        new = h.redirect_request(self.req(), None, 302, "Found", {}, "https://CF-Files.Nexus-CDN.com/a.7z")
        ae(([], 'Bearer t'),
            ([k for hdrs in (new.headers, new.unredirected_hdrs) for k in hdrs if k.casefold() in net.AUTH_HEADERS],
            h.redirect_request(self.req(), None, 302, 'Found', {}, 'https://api.nexusmods.com/v1/y').headers['Authorization']))
        for url in ("http://cf-files.nexus-cdn.com/a", "https://evil.example/a", "https://nexus-cdn.com.evil.example/a",
                    "https://evil-nexus-cdn.com/a", "https://u@cf-files.nexus-cdn.com/a"):
            self.assertRaises(net.NetRefused, h.redirect_request, self.req(), None, 302, "Found", {}, url)
class StreamResponse:
    def __init__(self, body):
        self.body, self.pos, self.sizes = body, 0, []
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False
    def read(self, n=-1):
        self.sizes.append(n); n = len(self.body) - self.pos if n is None or n < 0 else n
        chunk, self.pos = self.body[self.pos:self.pos + n], self.pos + n; return chunk
class StreamOpener:
    def __init__(self, body):
        self.resp, self.urls = StreamResponse(body), []
    def open(self, req, timeout):
        self.urls.append(req.full_url); return self.resp
class FetchToFile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dir, self.body = Path(tmp.name), os.urandom(net.CHUNK * 2 + 7)
        self.enterContext(pn(net, "CHUNK", 4096))
    def fetch(self, url="https://cf-files.nexus-cdn.com/a.7z", body=None, **kw):
        op = StreamOpener(self.body if body is None else body)
        dest = self.dir / "a.7z"
        kw.setdefault("hosts", ()); kw.setdefault("host_suffixes", CDN_SUFFIXES)
        return net.fetch_to_file(url, dest, opener=op, **kw), op, dest
    def test_md5_and_sha256_stream_in_chunks(self):
        for kw in ({"md5": hashlib.md5(self.body).hexdigest().upper()}, {"sha256": hashlib.sha256(self.body).hexdigest()}):
            pin, op, dest = self.fetch(**kw)
            ae((((self.body, pin), {4096}), ['a.7z']),
                (((rbytes(dest), next(iter(kw.values())).lower()), set(op.resp.sizes)), [p.name for p in self.dir.iterdir()]))
    def test_mismatch_and_size_cap_leave_nothing(self):
        put(self.dir / "a.7z", b"old")
        for kw, code in (({"md5": "0" * 32}, "HASH_MISMATCH"), ({"md5": hashlib.md5(self.body).hexdigest(), "max_bytes": 5000}, "RESPONSE_TOO_LARGE")):
            with self.assertRaises(net.NetRefused) as cm:
                self.fetch(**kw)
            ae((code, ([b'old'], ['a.7z'])), (cm.exception.code, ([rbytes(self.dir / 'a.7z')], [p.name for p in self.dir.iterdir()])))
    def test_pins_and_hosts_refused_before_any_open(self):
        md5 = hashlib.md5(self.body).hexdigest()
        for url, kw, code in (("https://cf-files.nexus-cdn.com/a", {}, "UNPINNED_ARTIFACT_BLOCKED"),
                              ("https://cf-files.nexus-cdn.com/a", {"md5": md5, "sha256": "0" * 64}, "UNPINNED_ARTIFACT_BLOCKED"),
                              ("https://cf-files.nexus-cdn.com/a", {"md5": "xyz"}, "UNPINNED_ARTIFACT_BLOCKED"),
                              ("https://evil-nexus-cdn.com/a", {"md5": md5}, "HOST_NOT_ALLOWED"),
                              ("https://nexus-cdn.com.evil.example/a", {"md5": md5}, "HOST_NOT_ALLOWED"),
                              ("https://cf-files.nexus-cdn.com/a", {"md5": md5, "host_suffixes": ("nexus-cdn.com",)}, "HOST_NOT_ALLOWED"),
                              ("http://cf-files.nexus-cdn.com/a", {"md5": md5}, "HTTPS_REQUIRED")):
            op = StreamOpener(self.body)
            with self.assertRaises(net.NetRefused, msg=url) as cm:
                net.fetch_to_file(url, self.dir / "a.7z", opener=op, **{"hosts": (), "host_suffixes": CDN_SUFFIXES, **kw})
            ae((code, []), (cm.exception.code, op.urls), url)
    def test_hosts_casefold_and_json(self):
        ae(('github.com', {'a': 1}),
            (net.check_url('https://github.com/x', ('GitHub.com',)).hostname,
            net.fetch_json('https://api.github.com/x', hosts=('api.github.com',), opener=StreamOpener(b'{"a": 1}'))))
        self.assertRaises(net.NetRefused, net.fetch_json, "https://evil.example/x", hosts=("api.github.com",), opener=StreamOpener(b"{}"))
GIB = hl.GIB
def closed_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); return port
class ReExports(unittest.TestCase):
    def test_hostlock_owns_and_models_reexports(self):
        for name in ("handoff_gpu_to_skyrim", "vram_floor_ok", "ModelGuardError", "NoRedirect"):
            self.assertIs(getattr(hl, name), getattr(models, name), name)
        at(hasattr(models.socket, "getaddrinfo"))
class ModelCallTests(unittest.TestCase):
    def blocked(self, reason, fn, *a, **kw):
        with self.assertRaises(models.ModelGuardError) as cm:
            fn(*a, **kw)
        ae(reason, cm.exception.reason)
        return cm.exception
    def test_live_game_refuses_local_gpu_providers_even_from_a_stale_listing(self):
        config = {"providers": [{"id": n, "protocol": "ollama", "base_url": "http://127.0.0.1:11434", "models": ["m"]} for n in ("gpu", "cpu")], "cpu_only_models": ["provider:cpu"]}
        post = mock.Mock(return_value={"message": {"content": '{"ok": true}'}})
        with po(models, "skyrim_live", False): stale = models._provider_entries(config)
        ae(["AVAILABLE"] * 2, [r["status"] for r in stale])
        with po(models, "skyrim_live", True):
            ae([("UNAVAILABLE", "GPU_RESERVED_CPU_ONLY_UNVERIFIED"), ("AVAILABLE", "LOCAL_ENDPOINT_CONFIGURED")], [(r["status"],
                r["reason"]) for r in models._provider_entries(config)])
            self.blocked("GPU_RESERVED_CPU_ONLY_UNVERIFIED", models.call_provider, stale[0]["provider_config"], "x", http_post=post)
            post.assert_not_called()
            ae({"ok": True}, models.call_provider(stale[1]["provider_config"], "x", http_post=post))
    def test_vector4_harness_needs_isolation_and_a_real_no_tools_flag(self):
        unsafe, ok = ("UNSAFE_TOOLS", "TOOLS_NOT_DISABLED"), {"tool_isolation": "documented_no_tools"}
        ae((unsafe, unsafe),
            (models.harness_tools_disabled({'allow_custom_harness': True}, ['agent', '--no-tools']),
            models.harness_tools_disabled({**ok, 'allow_custom_harness': True}, ['agent'])))
        for argv in (["agent", "--tools=bash"], ["agent", "--sandbox"], ["agent", "--sandbox", "danger-full-access"], ["agent", "read-only", "--sandbox"],
                     ["agent", "--sandbox=danger-full-access"]):
            ae(unsafe, models.harness_tools_disabled(ok, argv), argv)
        for argv in (["agent", "--no-tools"], ["agent", "--tools="], ["agent", "--sandbox=read-only"], ["agent", "--sandbox", "read-only", "-p"]):
            self.assertIsNone(models.harness_tools_disabled(ok, argv), argv)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp, "agent.exe"); put(exe, b"MZ")
            rows = {r["name"]: r for r in models._harness_entries({"harnesses": [
                {"name": "custom", "executable": str(exe), "argv": [str(exe), "--no-tools"], "allow_custom_harness": True},
                {"name": "bare", "executable": str(exe), "argv": [str(exe), "--sandbox", "danger-full-access"], **ok},
                {"name": "safe", "executable": str(exe), "argv": [str(exe), "--sandbox", "read-only"], **ok}]})}
        ae(("UNSAFE_TOOLS", "UNSAFE_TOOLS", "AVAILABLE"), tuple(rows[f"harness:{n}"]["status"] for n in ("custom", "bare", "safe")))
    def test_vector5_child_env_keeps_oauth_profile_and_drops_secrets(self):
        env = {"PATH": "p", "USERPROFILE": "u", "APPDATA": "a", "LOCALAPPDATA": "l", "HOME": "h", "ANTHROPIC_API_KEY": "s1",
               "OPENAI_BASE_URL": "s2", "GH_TOKEN": "s3", "MODOPS_ALLOW_PAID_API": "1", "GEMINI_API_KEY": "s4", "OPENROUTER_KEY": "s5"}
        with mock.patch.dict(os.environ, env, clear=True):
            ae({"PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME", "PYTHONDONTWRITEBYTECODE", "NO_COLOR"}, set(models._safe_environment()))
    def test_vector6_yaml_subset_and_seed_wiring(self):
        ok = ["providers:", "  ollama-local:", "    baseUrl: http://127.0.0.1:11434/v1", "    api: openai-chat", "    models:",
              "      - id: qwen3", "        input:", "          - text", "  vllm-local:", "    baseUrl: http://127.0.0.1:8000/v1", "# c"]
        at((models.yaml_subset_guard(ok)) is None and (models.yaml_subset_guard(["providers:", "  {}"])) is None)
        quoted = ok[:3] + ['    host: "[http://[::1]:11434]"', "    alt: '[::1] # not a comment'", "    tags: []", "    extra: {}"]
        self.assertIsNone(models.yaml_subset_guard(quoted))
        for bad in ("models: {a: 1}", "  models: [a, b]", "  url: \"open", "  - [a]", "  key: [] x", "  key: |", "  key: >-", "  url: &anchor http://x", "  url: *anchor",
                    "  url: !!python/object x", "\tbaseUrl: x", "  baseUrl: x\r", "&a key: 1"):
            with self.subTest(bad):
                self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models.yaml_subset_guard, ["providers:", "  p-local:", "    " + bad.lstrip(" \t")]
                             if not bad.startswith("\t") else ["providers:", bad])
        self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models.yaml_subset_guard, ok + ["  ollama-local:"])
        with tempfile.TemporaryDirectory() as tmp:
            yml = Path(tmp, "models.yml")
            put(yml, "providers:\n  ollama-local:\n    baseUrl: http://127.0.0.1:11434/v1\n    models: {a: 1}\n")
            self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models._local_provider_seed, yml)
            put(yml, models._local_provider_seed(Path(tmp, "missing.yml")))
            ae("providers:\n  {}\n", models._local_provider_seed(yml))
class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {"/api/tags": {"models": [{"name": "qwen3:8b"}, {"name": "bad name;rm"}]}, "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 0}]}}
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302); self.send_header("Location", "http://93.184.216.34/api/tags")
            self.end_headers(); return
        body = json.dumps(self.routes.get(self.path, {})).encode()
        self.send_response(200 if self.path in self.routes else 404)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *args):
        pass
def serve(case):
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start(); case.addCleanup(server.server_close)
    case.addCleanup(server.shutdown); return server
class LocalHealthTests(unittest.TestCase):
    def test_loopback_json_refuses_names(self):
        with self.assertRaises(models.ModelGuardError):
            hl._loopback_json("http://localhost:11434/api/tags")  # names can rebind; only the literal loopback IP is used
        ae(0.8, hl.PROBE_TIMEOUT_S)
    def test_real_loopback_server_no_redirect_proxy_and_selector_filter(self):
        server = serve(self); port = server.server_address[1]
        with self.assertRaises(OSError):
            hl._loopback_json(f"http://127.0.0.1:{port}/redirect")
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://10.255.255.1:9", "http_proxy": "http://10.255.255.1:9", "NO_PROXY": "", "no_proxy": ""}):
            ae(["qwen3:8b"], [m["name"] for m in hl._loopback_json(f"http://127.0.0.1:{port}/api/ps")["models"]])
    def test_evict_sends_keep_alive_zero(self):
        post = mock.Mock(); hl.evict_ollama(11434, ["qwen3:8b", "gemma"], http_post=post)
        ae([mock.call("http://127.0.0.1:11434/api/generate", {"model": "qwen3:8b", "keep_alive": 0}),
                          mock.call("http://127.0.0.1:11434/api/generate", {"model": "gemma", "keep_alive": 0})], post.call_args_list)
class HandoffTests(unittest.TestCase):
    def handoff(self, ps_rows, vram, timeout_s=6.0, **kw):
        now, posts, rows, use = [0.0], [], iter(ps_rows), iter(vram)
        def get(url):
            row = next(rows)
            if isinstance(row, Exception):
                raise row
            return {"models": row}
        got = hl.handoff_gpu_to_skyrim(11434, vram_usage=lambda: next(use), http_get=get, http_post=lambda url, body: posts.append(body),
                                       timeout_s=timeout_s, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s), **kw)
        return got, posts, now[0]
    def test_waits_for_empty_ps_then_floor_ignoring_desktop_churn(self):
        loaded, ok = [{"name": "qwen3:8b"}], (12 * GIB, 24 * GIB)
        got, posts, waited = self.handoff([loaded, loaded, [], []], [(3 * GIB, 24 * GIB), (10 * GIB, 24 * GIB)])
        ae(
            (({"ok": True, "status": "GPU_HANDED_OFF", "evicted": ["qwen3:8b"]}, [{"model": "qwen3:8b", "keep_alive": 0}]), 2 * hl.HANDOFF_POLL_S,
             "GPU_HANDED_OFF",),
            ((got, posts), waited, self.handoff([loaded, []], [ok])[0]["status"],),
        )  # free VRAM below a pre-handoff level is irrelevant
        ae("GPU_HANDED_OFF", self.handoff([[], []], [])[0]["status"])  # nothing resident: no VRAM probe
        ae("GPU_HANDED_OFF", self.handoff([loaded, []], [None])[0]["status"])  # DXGI unavailable: /api/ps decides
        with self.assertRaisesRegex(hl.ModelGuardError, "OLLAMA_EVICT_TIMEOUT"):
            self.handoff([loaded] + [[]] * 100, [ok] * 100, stage_min=20 * GIB)
    def test_timeouts(self):
        loaded = [{"name": "qwen3:8b"}]
        with self.assertRaisesRegex(hl.ModelGuardError, "OLLAMA_EVICT_TIMEOUT"):
            self.handoff([loaded] + [[]] * 100, [(GIB, 24 * GIB)] * 100)
        with self.assertRaisesRegex(hl.ModelGuardError, "OLLAMA_EVICT_TIMEOUT"):
            self.handoff([loaded] * 100, [(20 * GIB, 24 * GIB)] * 100)  # VRAM free but /api/ps still lists a model
        for bad in (4.9, 8.1):
            with self.assertRaisesRegex(ValueError, "HANDOFF_TIMEOUT_OUT_OF_RANGE"):
                self.handoff([[]], [], timeout_s=bad)
        at(5.0 <= hl.HANDOFF_TIMEOUT_S <= 8.0)
    def test_ollama_not_running_counts_as_evicted(self):
        for exc in (ConnectionRefusedError(), urllib.error.URLError(ConnectionRefusedError()), urllib.error.URLError(TimeoutError("timed out"))):
            with self.subTest(exc=exc):
                ae(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, []), self.handoff([exc, exc], [])[:2])
        for exc in (TimeoutError("read stalled"), urllib.error.URLError("unknown url type")):
            with self.subTest(exc=exc), self.assertRaises(OSError):
                self.handoff([exc], [])
        ae({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, hl.handoff_gpu_to_skyrim(closed_port(), vram_usage=lambda: 1 / 0))
    def test_malformed_ps_refuses_and_empty_ps_returns_at_once(self):
        for body in ({"models": [{"model": "x"}]}, [], {"models": 5}, {"models": [None]}):
            with self.subTest(body=body), self.assertRaises(hl.ModelGuardError) as cm:
                hl.handoff_gpu_to_skyrim(1, vram_usage=lambda: 1 / 0, http_get=lambda url, b=body: b, http_post=lambda *a: 1 / 0)
            ae(("GPU_LEASE_REFUSED", "OLLAMA_PS_MALFORMED"), (cm.exception.status, cm.exception.reason))
        calls = []
        got = hl.handoff_gpu_to_skyrim(1, vram_usage=lambda: 1 / 0, http_get=lambda url: calls.append(url) or {"models": []},
                                       http_post=lambda *a: 1 / 0, clock=lambda: 1 / 0)
        ae(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, 1), (got, len(calls)))
    def test_default_vram_probe_is_dxgi(self):
        with po(hl, "query_dxgi_vram_usage", (20 * GIB, 24 * GIB)) as dxgi:
            rows = iter([[{"name": "m"}], []])
            hl.handoff_gpu_to_skyrim(1, http_get=lambda url: {"models": next(rows)}, http_post=lambda *a: None)
        dxgi.assert_called_once_with()
        at((hl.vram_floor_ok(4 * GIB, 8 * GIB, 2 * GIB)) and not (hl.vram_floor_ok(4 * GIB - 1, 8 * GIB, 2 * GIB)))
class NexusHandoffLinkTests(unittest.TestCase):
    def test_no_page_hands_the_click_to_mo2(self):  # an MO2 the browser started sits in the browser's job and cannot start SKSE
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(modops.write_owner_click_page(SimpleNamespace(downloads=Path(tmp)), [{"name": "A", "kind": "nexus", "modid": 52, "fileid": 72, "archive": "a.7z"}])).read_text("utf-8")
        at("mods/52?tab=files&amp;file_id=72" in page and "nmm" not in page)
class FastpathRuntimeCacheTests(unittest.TestCase):
    def test_run29c_skse_runtime_caches_skip_fastpath_and_run_fingerprint(self):
        runtime = ("FasterFileCopy_cache/Skyrim - Textures0.bsa.decomp", "FasterFileCopy_cache/Skyrim - Textures0.bsa.decomp.lock", "FasterFileCopy_cache/warm_priority.txt",
                   "LogWatcher/Watch/WatchReport.csv", "Recast/State/applied.bin", "Recast/State/patch-cache.bin", "WearableLanternsData/startup_test_file.json", "SmartTalk_QuestCache.json")
        kept = ("Kept.json", "LogWatcher/Settings/LogWatcherSettings.json", "warm_priority.txt")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ctx = SimpleNamespace(profile_dir=base / "profile", game=base / "game", mo2=base / "mo2")
            plugins = ctx.mo2 / 'overwrite/SKSE/Plugins'
            for d in (ctx.profile_dir, ctx.game / "Data", plugins): md(d)
            put(ctx.profile_dir / "modlist.txt", "")
            for rel in runtime + kept: (plugins / rel).parent.mkdir(parents=True, exist_ok=True) or (plugins / rel).write_text("{}", "utf-8")
            fp = modops_fastpath.install_digests(ctx)
            for rel in runtime: put(plugins / rel, '{"rewritten in game": true}')
            put(plugins / "FasterFileCopy_cache/Skyrim - Meshes0.bsa.decomp", b"new cache")
            ae(fp, modops_fastpath.install_digests(ctx))
            for rel in kept:
                with self.subTest(rel):
                    put(plugins / rel, '{"changed": ' + str(len(rel)) + "}")
                    self.assertNotEqual(fp, (fp := modops_fastpath.install_digests(ctx)))
class HostChecksTests(unittest.TestCase):
    def test_cache_root_excluded_only_with_its_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(el._cache_excluded(tmp))
            put(Path(tmp, "dbw-cache-index.json"), "{}")
            at((tmp) == (el._cache_excluded(tmp)) and (el._cache_excluded(None)) is None)
