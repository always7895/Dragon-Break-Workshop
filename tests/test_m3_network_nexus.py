"""M3 network closure, Nexus API client, GPU lease, paid-API gate and integration hand-offs."""
import ast, base64, contextlib, ctypes, datetime, hashlib, http.server, io, json, os, pickle, random, re
import socket, sys, tempfile, threading, unittest, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops, modops_audit as nc, modops_bootstrap as boot, modops_elevate as el, modops_fastpath
import modops_hostlock as hl, modops_models as models, modops_net as net
import modops_nexus_api as nx, modops_owner_click, modops_sources as src_gate, test_fresh_bootstrap as fresh
from modops_shared import owner_record

# Network closure verifier (modops_audit), modops_net gateway exemption and the M3 4-tier
# community-source gate (modops_sources). Static and offline: nothing is imported, run or fetched.
CLOSURE = nc.load_closure(ROOT / "config" / "network-closure.json")

def tmpdir():
    return tempfile.TemporaryDirectory()

def scan(src):
    return nc.scan_source("tools/x.py", src, CLOSURE)[:2]

class NetworkClosureTests(unittest.TestCase):
    def test_closure_manifest_contents(self):
        self.assertEqual("modops.network-closure.v1", CLOSURE["schema"])
        for host in ("www.python.org", "github.com", "api.github.com", "api.nexusmods.com",
                     "objects.githubusercontent.com", "release-assets.githubusercontent.com",
                     "raw.githubusercontent.com", "download.visualstudio.microsoft.com",
                     "127.0.0.1", "::1"):
            self.assertIn(host, CLOSURE["hosts"])
        self.assertTrue(CLOSURE["nexus_cdn_suffixes"])
        text = json.dumps(CLOSURE["unresolved_hosts"])
        self.assertIn("SkyrimGuild", text)
        self.assertIn("Ed25519", text)

    def test_load_closure_rejects_schema(self):
        with tmpdir() as d:
            p = Path(d) / "c.json"
            p.write_text('{"schema": "x"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                nc.load_closure(p)

    def test_host_status(self):
        st = lambda h: nc.host_status(h, CLOSURE)  # noqa: E731
        self.assertEqual("STATIC_ALLOWED", st("cf-files.nexus-cdn.com"))
        self.assertEqual("STATIC_ALLOWED", st("[::1]"))
        self.assertEqual("STATIC_UNLISTED", st("nexus-cdn.com"))
        self.assertEqual("STATIC_UNLISTED", st("evil-nexus-cdn.com"))
        self.assertEqual("STATIC_OWNER_PAGE", st("www.nexusmods.com"))
        self.assertEqual("STATIC_UNLISTED", st("example.com"))

    def test_static_constant_and_request_once(self):
        sites, _ = scan('import urllib.request as u\nAPI = "https://api.nexusmods.com/v2"\n'
                        'def f():\n    return u.urlopen(u.Request(API, data=b""))\n')
        self.assertEqual([("Request", "api.nexusmods.com", "STATIC_ALLOWED")],
                         [(s["call"], s["host"], s["status"]) for s in sites])

    def test_urlopen_of_request_variable_not_double_counted(self):
        sites, _ = scan('def f(u):\n    req = Request("https://github.com/a")\n'
                        '    return urlopen(req)\n')
        self.assertEqual(["Request"], [s["call"] for s in sites])

    def test_dynamic_unguarded_and_owner_page_fetch(self):
        sites, _ = scan('def f(url):\n    assert url.startswith("https://")\n'
                        '    return urlopen(url)\n'
                        'def g():\n    return urlopen(f"https://www.nexusmods.com/{1}")\n')
        self.assertEqual(["DYNAMIC_UNGUARDED", "STATIC_OWNER_PAGE"],
                         [s["status"] for s in sites])

    def test_guard_by_host_prefix_and_compare(self):
        sites, _ = scan('def f(url, repo):\n'
                        '    if not url.startswith(f"https://github.com/{repo}/"): raise X\n'
                        '    return urlopen(url)\n'
                        'def g(p):\n    if p.hostname not in ("127.0.0.1", "::1"): raise X\n'
                        '    return HTTPConnection(p.hostname, 80)\n')
        self.assertEqual(["GUARDED", "GUARDED"], [s["status"] for s in sites])

    def test_guard_must_be_about_the_fetched_url(self):
        sites, _ = scan('def f(url, other, p):\n    if other == "github.com": pass\n'
                        '    if p.startswith("https://github.com/"): pass\n'
                        '    return urlopen(url)\n'
                        'def g(u):\n    if u.hostname != "api.github.com": raise X\n'
                        '    return urlopen(u.geturl())\n'
                        'import urllib.parse\n'
                        'def h(url, base):\n'
                        '    if urllib.parse.urlsplit(url).hostname != "127.0.0.1": raise X\n'
                        '    return Request(url), Request(urllib.parse.urljoin(base, "x"))\n')
        self.assertEqual(["DYNAMIC_UNGUARDED", "GUARDED", "GUARDED", "DYNAMIC_UNGUARDED"],
                         [s["status"] for s in sites])

    def test_connection_literal_host_and_tuple_consts(self):
        sites, lits = scan('URL, N = "http://127.0.0.1:8188/q", 15\n'
                           'c = HTTPSConnection("evil.example", 443)\n'
                           'def f():\n    return urlopen(URL)\n')
        self.assertEqual(["STATIC_UNLISTED", "STATIC_ALLOWED"], [s["status"] for s in sites])
        self.assertEqual([("127.0.0.1", "STATIC_ALLOWED")],
                         [(r["host"], r["status"]) for r in lits])

    def test_literal_urls(self):
        _, lits = scan('A = "see https://www.nexusmods.com/x and http://bad.example/y"\n'
                       'B = f"https://unlisted.example/{1}"\nC = "https://"\n')
        self.assertEqual([("www.nexusmods.com", "OWNER_PAGE_LINK"),
                          ("bad.example", "STATIC_UNLISTED"),
                          ("unlisted.example", "STATIC_UNLISTED")],
                         sorted([(r["host"], r["status"]) for r in lits],
                                key=lambda r: r[0] != "www.nexusmods.com"))

    def test_scan_parses_without_executing(self):
        sites, _ = scan('import not_a_real_module\nraise SystemExit(3)\n'
                        'urlopen("https://github.com/x")\n')
        self.assertEqual(["STATIC_ALLOWED"], [s["status"] for s in sites])

    def test_audit_pins(self):
        data = {"a": {"sha256": "ab" * 32, "dll-sha256": "OWNER_PIN_REQUIRED"},
                "p": {"sha256": "", "pin_status": "OWNER_PIN_REQUIRED"},
                "b": [{"exe_sha256": None}, {"sha256": "abc"}, {"sha256": ""}],
                "sha": "not a pin"}
        rows = nc.audit_pins("config/x.json", data)
        self.assertEqual([("/a/sha256", "VALID"), ("/a/dll-sha256", "PENDING_OWNER_PIN"),
                          ("/p/sha256", "PENDING_OWNER_PIN"), ("/b/0/exe_sha256", "MISSING_PIN"),
                          ("/b/1/sha256", "INVALID_PIN"), ("/b/2/sha256", "INVALID_PIN")],
                         [(r["pointer"], r["status"]) for r in rows])

    def test_verify_tree_verdicts(self):
        with tmpdir() as d:
            tools, config = Path(d, "tools"), Path(d, "config")
            tools.mkdir()
            (config / "tools").mkdir(parents=True)
            (tools / "a.py").write_text('urlopen("https://github.com/x")\n', encoding="utf-8")
            (config / "p.json").write_text(json.dumps({"sha256": "cd" * 32}),
                                           encoding="utf-8")
            rep = nc.verify(tools, config, CLOSURE)
            self.assertEqual(("CLOSED", ["github.com"]), (rep["verdict"], rep["hosts_seen"]))
            (config / "tools" / "q.json").write_text(
                '{"sha256": "", "pin_status": "OWNER_PIN_REQUIRED"}', encoding="utf-8")
            rep = nc.verify(tools, config, CLOSURE)
            self.assertEqual(("OPEN", 1, "config/tools/q.json"),
                             (rep["verdict"], rep["counts"]["PENDING_OWNER_PIN"],
                              rep["open_pins"][0]["file"]))
            with self.assertRaises(FileNotFoundError):
                nc.verify(Path(d, "nope"), config, CLOSURE)

    def test_verifier_source_has_no_exec(self):
        src = (ROOT / "tools" / "modops_audit.py").read_text(encoding="utf-8")
        names = {n.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Name)}
        self.assertFalse(names & {"exec", "eval", "compile", "__import__"})
        self.assertNotIn("importlib", src)

class NetImportGateTests(unittest.TestCase):
    def rows(self, src, rel="tools/x.py"):
        return [(r["module"], r["status"]) for r in nc.scan_source(rel, src, CLOSURE)[2]]

    def test_raw_network_imports_flagged_outside_gateway(self):
        src = ("import urllib.request\nimport urllib.parse, socketserver\n"
               "from urllib import request\nfrom http.client import HTTPConnection\n"
               "import socket as s\nfrom http import client\nimport http.cookies\n")
        self.assertEqual([("urllib.request", "NET_IMPORT_OUTSIDE_GATEWAY")] * 2
                         + [("http.client", "NET_IMPORT_OUTSIDE_GATEWAY")]
                         + [("socket", "NET_IMPORT_OUTSIDE_GATEWAY")]
                         + [("http.client", "NET_IMPORT_OUTSIDE_GATEWAY")],
                         self.rows(src))
        for rel in ("tools/modops_net.py", "slices/modops_net_slice.py"):
            self.assertEqual([], self.rows(src, rel))

    def test_shell_downloaders_flagged(self):
        src = ('subprocess.run(["curl.exe", "-L", u])\nX = "Invoke-WebRequest -Uri $u"\n'
               'Y = "iwr $u"\nZ = "curly braces and occurl"\n')
        self.assertEqual(3 * [("shell", "NET_SHELL_OUTSIDE_GATEWAY")], self.rows(src))

    def test_every_open_row_needs_documented_remediation(self):
        with tmpdir() as d:
            tools, config = Path(d, "tools"), Path(d, "config")
            tools.mkdir()
            config.mkdir()
            (tools / "a.py").write_text("def f(u):\n    return urlopen(u)\n", encoding="utf-8")
            (config / "p.json").write_text('{"sha256": null}', encoding="utf-8")
            bare = {**CLOSURE, "remediation": {"MISSING_PIN": "x", "DYNAMIC_UNGUARDED": "y"}}
            self.assertEqual(1, nc.verify(tools, config, bare)["undocumented_open"])
            plan = {**CLOSURE, "remediation": {"tools/a.py#urlopen": "route via modops_net",
                                               "config/p.json#/sha256": "owner pins"}}
            rep = nc.verify(tools, config, plan)
            self.assertEqual(("OPEN", 0), (rep["verdict"], rep["undocumented_open"]))
            self.assertEqual("route via modops_net", rep["call_sites"][0]["remediation"])

    def test_m3_nexus_api_is_a_documented_gateway_client(self):
        src = (ROOT / "tools" / "modops_nexus_api.py").read_text(encoding="utf-8")
        rows = [r for part in nc.scan_source("tools/modops_nexus_api.py", src, CLOSURE) for r in part if r["status"] in nc.OPEN]
        self.assertEqual({("Request", "DYNAMIC_UNGUARDED"), ("urllib.request", "NET_IMPORT_OUTSIDE_GATEWAY")},
                         {(r.get("call") or r["module"], r["status"]) for r in rows})
        for r in rows:
            self.assertTrue(nc.remediate(r, CLOSURE))
            self.assertIn("gateway_transport(modops_net)", CLOSURE["remediation"][f"{r['file']}#{r.get('call') or r['module']}"])
        self.assertIn("return gateway_transport(modops_net)", src)

    def test_manifest_documents_the_eight_sites_and_skylink_pin(self):
        plan = CLOSURE["remediation"]
        for key in ("tools/modops.py#Request", "tools/modops_bootstrap.py#Request",
                    "tools/modops_gui_run.py#urlopen", "config/tools/caprica.json#/sha256",
                    "config/tools/champollion.json#/sha256",
                    "tools/modops_models.py#HTTPSConnection",
                    "tools/modops_models.py#HTTPConnection",
                    "tools/modops_synthesis_install.py#Request",
                    "config/modlist-catalog.json#/qa_tools/skylink/sha256",
                    "NET_IMPORT_OUTSIDE_GATEWAY", "NET_SHELL_OUTSIDE_GATEWAY"):
            self.assertTrue(plan.get(key), key)
        self.assertIn("UNPINNED_ARTIFACT_BLOCKED",
                      plan["config/modlist-catalog.json#/qa_tools/skylink/sha256"])

class RepoClosure(unittest.TestCase):
    def test_repo_has_no_undocumented_open_row(self):
        rep = nc.verify(ROOT / "tools", ROOT / "config")
        self.assertEqual(0, rep["undocumented_open"], [r for k in ("call_sites", "open_pins", "net_imports", "open_literals")
                                                        for r in rep[k] if r["status"] in nc.OPEN and "remediation" not in r])
        self.assertEqual([], [r for r in rep["call_sites"] + rep["net_imports"] if r["file"] == "tools/modops_net.py"])
        self.assertEqual([], [r for r in rep["net_imports"] if r["status"] == "NET_SHELL_OUTSIDE_GATEWAY"])
        self.assertFalse([r for r in rep["open_pins"] if r["file"] == "config/network-closure.json"])
        self.assertEqual({"config/tools/caprica.json", "config/tools/champollion.json"},
                         {r["file"] for r in rep["open_pins"] if r["status"] == "PENDING_OWNER_PIN"})

    def test_audit_source_never_matches_its_own_shell_pattern(self):
        text = (ROOT / "tools" / "modops_audit.py").read_text(encoding="utf-8")
        self.assertEqual([], nc.net_imports("tools/modops_audit.py", ast.parse(text)))
        for hit in ("curl -L u", "curl.exe", "Invoke-WebRequest -Uri u", "invoke-restmethod", "iwr u"):
            self.assertTrue(nc.SHELL_RE.search(hit), hit)

POLICY = src_gate.community_policy()
PIN = "ab" * 32

class CommunitySources(unittest.TestCase):
    def refused(self, code, *args, **kw):
        with self.assertRaises(src_gate.SourceRefused) as cm:
            src_gate.check_community_source(*args, **kw)
        self.assertEqual(code, cm.exception.code)

    def test_policy_shape(self):
        self.assertEqual((False, [], "NO_TRUSTED_KEYS_REFUSE_ALL"), (POLICY["allow_nsfw"], POLICY["advisory_registries"]["keys"],
                                                                     POLICY["advisory_registries"]["status"]))
        self.assertEqual([0, 1, 2, 3], [t["tier"] for t in POLICY["tiers"]])

    def test_nsfw_skyrimguild_and_advisory_refused(self):
        self.refused("NSFW_SOURCE_REFUSED", "https://www.loverslab.com/files/x")
        self.assertEqual(3, src_gate.check_community_source("https://www.loverslab.com/f", policy={**POLICY, "allow_nsfw": True}))
        self.refused("UNRESOLVED_REFUSED", "https://www.nexusmods.com/x", name="skyrimguild")
        self.refused("NO_TRUSTED_KEYS_REFUSE_ALL", "https://github.com/a/b", advisory=True)
        for url, code in (("http://github.com/a", "HTTPS_REQUIRED"), ("https://github.com:8443/a", "HTTPS_REQUIRED"),
                          ("https://u@github.com/a", "HTTPS_REQUIRED"), ("https://evil.example/a", "SOURCE_NOT_IN_TIERS"),
                          ("https://github.com:x/a", "URL_MALFORMED")):
            self.refused(code, url, sha256=PIN)

    def test_tiers_follow_the_pin(self):
        self.assertEqual((1, 2, 3, 2), (src_gate.check_community_source("https://api.github.com/repos/a"),
                                        src_gate.check_community_source("https://github.com/a/b/x.7z", ["a.nif"], sha256=PIN),
                                        src_gate.check_community_source("https://www.moddb.com/x", ["a.dds"]),
                                        src_gate.check_community_source("https://www.moddb.com/x", ["a.dds"], sha256=PIN)))
        self.refused("SOURCE_NOT_IN_TIERS", "https://github.com/a/b/x.7z")

    def test_class_b_needs_a_pin(self):
        for f in ("Mod.ESP", "a.esm", "a.esl", "Scripts/a.pex", "Strings/a_english.STRINGS"):
            self.refused("UNPINNED_PLUGIN_OR_SCRIPT_REFUSED", "https://www.moddb.com/x", ["a.nif", f])
        self.assertEqual(2, src_gate.check_community_source("https://www.moddb.com/x", ["a.esp"], sha256=PIN))
        self.refused("UNPINNED_PLUGIN_OR_SCRIPT_REFUSED", "https://www.moddb.com/x", ["a.esp"], sha256="AB" * 32)

    def test_class_c_needs_tier_0_or_2_and_a_clean_d9_scan(self):
        self.refused("BINARY_SOURCE_REFUSED_D9", "https://www.moddb.com/x", ["SKSE/Plugins/a.dll"])  # Tier 3
        self.refused("BINARY_SOURCE_REFUSED_D9", "https://www.moddb.com/x", ["a.dll"], sha256=PIN)  # no scanner: fail closed
        self.refused("BINARY_SOURCE_REFUSED_D9", "https://www.moddb.com/x", ["a.dll", "b.exe"], sha256=PIN,
                     scanner=lambda p: 0 if p.name == "a.dll" else 2)
        seen = []
        self.assertEqual(2, src_gate.check_community_source("https://github.com/a/b/x.7z", ["a.DLL", "run.ps1", "a.nif"], sha256=PIN,
                                                            scanner=lambda p: seen.append(p.name) or 0))
        self.assertEqual(["a.DLL", "run.ps1"], seen)
        with mock.patch.dict(POLICY["tiers"][3], sha256_required=False):
            self.refused("BINARY_SOURCE_REFUSED_D9", "https://www.nexusmods.com/x", ["a.dll"], scanner=lambda p: 0)

# M3 OD-2 Nexus client and modops_net streaming gateway: keyless, offline. No real credential read, no network.
TOOLS = ROOT / "tools"

KEY = "AbCdEfGh1234567890-KeyForTests_xyz"

class FakeAdvapi:
    """CredReadW/CredFree stand-in backed by a real CREDENTIALW so the zeroing path runs."""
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
                self.assertEqual(KEY.encode(), bytes(secret))
                self.assertEqual((1 << 32) | 2, secret.last_written)
                for text in (repr(secret), str(secret), f"{secret}", f"{secret:>40}"):
                    self.assertEqual("<REDACTED:ModOrganizer2_APIKEY>", text.strip())
                self.assertRaises(TypeError, pickle.dumps, secret)
            self.assertEqual(bytes(len(blob)), api.at_free)
            self.assertEqual(bytes(len(KEY)), bytes(secret))
        for blob in (b"", b"short", (KEY[:8] + "\r\n\0" + KEY[8:]).encode(), ("x" * 600).encode(), "Kéy".encode("utf-8") * 8):
            self.assertIsNone(nx.read_credential(api=FakeAdvapi(blob)))
        self.assertIsNone(nx.read_credential(api=FakeAdvapi(KEY.encode(), found=False)))

    def test_null_or_empty_blob_returns_none_and_frees(self):
        for size in (0, 8):  # CredReadW may hand back BlobSize 0 with a NULL Blob; never cast or memset it
            api = FakeAdvapi(KEY.encode())
            api.cred.BlobSize, api.cred.Blob = size, ctypes.POINTER(ctypes.c_ubyte)()
            self.assertIsNone(nx.read_credential(api=api))
            self.assertIsNotNone(api.at_free)

class Requests(unittest.TestCase):
    def setUp(self):
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_key_header_is_unredirected_and_host_locked(self):
        calls = []
        nx._get("users/validate.json", self.secret, breaker=quiet(), transport=transport(calls))
        req = calls[0]
        self.assertEqual(("api.nexusmods.com", "GET"), (urllib.parse.urlsplit(req.full_url).hostname, req.get_method()))
        self.assertEqual((KEY.encode(), {}), (req.seen["Apikey"], req.unredirected_hdrs))
        self.assertNotIn("Apikey", req.headers)
        self.assertEqual(("DragonBreakWorkshop", nx.APP_VERSION), (req.headers["Application-name"], req.headers["Application-version"]))
        with self.assertRaises(net.NetRefused) as cm:
            net.Redirects({nx.API_HOST}, 0).redirect_request(req, None, 302, "Found", {}, "https://evil.example/x")
        self.assertEqual("REDIRECT_REFUSED", cm.exception.code)

    def test_key_header_cleared_when_the_send_raises(self):
        calls = []
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=quiet(), transport=transport(calls, 401))
        self.assertEqual(({}, KEY.encode()), (calls[0].unredirected_hdrs, calls[0].seen["Apikey"]))

    def test_validate_keeps_only_flags(self):
        calls, tmp = [], tempfile.mkdtemp()
        body = json.dumps({"key": KEY, "email": "me@example.com", "name": "me", "user_id": 7, "is_premium": False}).encode()
        cache = nx.MetaCache(Path(tmp, "nexus-meta.json"))
        acct = nx.validate(self.secret, breaker=quiet(), cache=cache, transport=transport(calls, body=body))
        self.assertEqual({"is_premium", "is_supporter", "validated_at", "fresh"}, set(acct))
        disk = Path(tmp, "nexus-meta.json").read_text(encoding="utf-8")
        for leak in (KEY, "me@example.com"):
            self.assertNotIn(leak, disk + repr(acct))

    def test_breaker_fuzz_never_calls_while_open(self):
        rng = random.Random(20261204)
        for _ in range(250):
            clock = [1_000_000.0]
            br, calls = nx.Breaker(clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s)), []
            for _ in range(rng.randint(1, 12)):
                status = rng.choice((200, 200, 404, 401, 403, 429, 500, 503, urllib.error.URLError("down")))
                hdr = {"X-RL-Daily-Remaining": str(rng.choice((5000, 1000, 999))), "X-RL-Hourly-Remaining": str(rng.choice((400, 100, 50)))}
                before, was_open = len(calls), not br.allow()
                try:
                    nx._get("x.json", self.secret, breaker=br, transport=transport(calls, status, headers=hdr))
                except nx.NexusApiError:
                    pass
                made = len(calls) - before
                if was_open:
                    self.assertEqual(0, made)
                if status in (401, 403, 429):
                    self.assertLessEqual(made, 1)
                clock[0] += rng.choice((1, 30, 400, 4000))
            self.assertLessEqual(br.calls, nx.MAX_KEYED_CALLS)

    def test_quota_floors_auth_and_call_cap(self):
        clock = [0.0]
        br = nx.Breaker(clock=lambda: clock[0], sleep=lambda s: None)
        hdr = {"X-RL-Daily-Remaining": "1000", "X-RL-Daily-Reset": "1970-01-01T01:00:00+00:00", "X-RL-Hourly-Remaining": "400"}
        nx._get("x.json", self.secret, breaker=br, transport=transport([], headers=hdr))
        self.assertEqual(("OPEN_QUOTA", 3600.0), (br.state, br.until))
        clock[0] = 3600.0
        self.assertTrue(br.allow())
        br = quiet()
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport([], 401))
        self.assertEqual("OPEN_AUTH", br.state)
        self.assertFalse(br.allow())
        br, calls = quiet(), []
        for _ in range(nx.MAX_KEYED_CALLS):
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        with self.assertRaises(nx.NexusApiError) as cm:
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        self.assertEqual(("CALL_CAP", 60), (cm.exception.code, len(calls)))

    def test_premium_links_have_their_own_budget(self):
        br, calls, acct = quiet(), [], {"is_premium": True, "fresh": True}
        links, ok = json.dumps([{"URI": "https://cf-files.nexus-cdn.com/a.7z"}]).encode(), {"X-RL-Hourly-Remaining": "400", "X-RL-Daily-Remaining": "5000"}
        for i in range(150):  # a 1500-mod Premium cold install must not stop at 59 archives
            nx.premium_download_url(acct, 1, i, secret=self.secret, breaker=br, transport=transport(calls, body=links, headers=ok))
        self.assertEqual((150, 0, "CLOSED"), (br.links, br.calls, br.state))
        for _ in range(nx.MAX_KEYED_CALLS):
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls))
        self.assertEqual(nx.MAX_KEYED_CALLS, br.calls)
        low = {"X-RL-Hourly-Remaining": str(nx.HOURLY_FLOOR), "X-RL-Daily-Remaining": "5000"}
        nx.premium_download_url(acct, 1, 2, secret=self.secret, breaker=br, transport=transport(calls, body=links, headers=low))
        with self.assertRaises(nx.NexusApiError) as cm:
            nx.premium_download_url(acct, 1, 3, secret=self.secret, breaker=br, transport=transport(calls, body=links, headers=ok))
        self.assertEqual(("OPEN_QUOTA", 151), (cm.exception.code, br.links))

    def test_5xx_retried_once_then_fault_breaker(self):
        br, calls = quiet(), []
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls, 503))
        self.assertEqual(2, len(calls))
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls, 503))
        self.assertEqual("OPEN_FAULT", br.state)
        self.assertIsNone(nx._get("x.json", self.secret, breaker=quiet(), transport=transport([], 404)))

class PremiumGate(unittest.TestCase):
    def setUp(self):
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))

    def test_free_cached_or_absent_never_calls(self):
        calls = []
        for acct in ({}, {"is_premium": False, "fresh": True}, {"is_premium": True}, {"is_premium": True, "fresh": False}, {"is_premium": 1, "fresh": True}):
            with self.assertRaises(nx.NexusPolicyError):
                nx.premium_download_url(acct, 1, 2, secret=self.secret, transport=transport(calls))
        self.assertEqual([], calls)

    def test_premium_link_host_allowlist(self):
        calls, acct = [], {"is_premium": True, "fresh": True}
        links = json.dumps([{"URI": "http://cf-files.nexus-cdn.com/a.7z"}, {"URI": "https://x.nexus-cdn.com:99999/"}, {"URI": "https://cf-files.nexus-cdn.com/a.7z?md5=x"}]).encode()
        url = nx.premium_download_url(acct, 266, 99, secret=self.secret, transport=transport(calls, body=links))
        self.assertEqual("https://cf-files.nexus-cdn.com/a.7z?md5=x", url)
        self.assertEqual(1, len(calls))
        self.assertTrue(calls[0].full_url.endswith("/mods/266/files/99/download_link.json"))
        evil = json.dumps([{"URI": "https://evil.example/a.7z"}]).encode()
        self.assertRaises(nx.NexusApiError, nx.premium_download_url, acct, 1, 2, secret=self.secret, transport=transport([], body=evil))

    def test_download_premium_archive_streams_through_gateway(self):
        acct, links = {"is_premium": True, "fresh": True}, json.dumps([{"URI": "https://cf-files.nexus-cdn.com/a.7z"}]).encode()
        with mock.patch.object(net, "fetch_to_file", return_value="ab" * 16) as fetch:
            got = nx.download_premium_archive(acct, 266, 99, "C:/dl/a.7z", md5="ab" * 16, secret=self.secret, transport=transport([], body=links))
        self.assertEqual("ab" * 16, got)
        fetch.assert_called_once_with("https://cf-files.nexus-cdn.com/a.7z", "C:/dl/a.7z", hosts=(), host_suffixes=nx.CDN_SUFFIXES, redirects=0, md5="ab" * 16, sha256=None)
        with mock.patch.object(net, "fetch_to_file", side_effect=net.NetRefused("HASH_MISMATCH", "u")):
            with self.assertRaises(nx.NexusApiError) as cm:
                nx.download_premium_archive(acct, 1, 2, "x", md5="0" * 32, secret=self.secret, transport=transport([], body=links))
        self.assertEqual("NET_HASH_MISMATCH", cm.exception.code)
        self.assertRaises(nx.NexusPolicyError, nx.download_premium_archive, {}, 1, 2, "x", md5="0" * 32, secret=self.secret)

    def test_account_modes(self):
        body = lambda p: json.dumps({"is_premium": p}).encode()
        self.assertEqual("NONE", nx.account_mode_for(None)["tier"])
        self.assertEqual(("CLICK_PAGE", "FREE"), tuple(nx.account_mode_for(self.secret, breaker=quiet(), transport=transport([], body=body(False)))[k] for k in ("route", "tier")))
        self.assertEqual(("PREMIUM_API", "PREMIUM"), tuple(nx.account_mode_for(self.secret, breaker=quiet(), transport=transport([], body=body(True)))[k] for k in ("route", "tier")))
        self.assertEqual("NONE", nx.account_mode_for(self.secret, breaker=quiet(), transport=transport([], 429))["tier"])

class CacheAndHandoff(unittest.TestCase):
    def test_cache_first_ttls_and_invalidation(self):
        clock, calls, secret = [0.0], [], nx.SecretBuffer(bytearray(KEY.encode()))
        cache = nx.MetaCache(None, clock=lambda: clock[0])
        kw = dict(secret=secret, breaker=quiet(), cache=cache)
        info = json.dumps({"name": "SkyUI", "version": "5.2", "available": True, "status": "published", "uploader": "x"}).encode()
        self.assertEqual("SkyUI", nx.mod_info(12604, transport=transport(calls, body=info), **kw)["name"])
        self.assertEqual("SkyUI", nx.mod_info(12604, transport=transport(calls, body=info), **kw)["name"])
        self.assertEqual(1, len(calls))
        self.assertEqual([], nx.md5_search("0" * 32, transport=transport(calls, 404), **kw))
        self.assertEqual(3600, cache.rows["md5:" + "0" * 32][1])
        hit = json.dumps([{"mod": {"mod_id": 5}, "file_details": {"file_id": 9}}]).encode()
        self.assertEqual([{"modId": 5, "fileId": 9}], nx.md5_search("1" * 32, transport=transport(calls, body=hit), **kw))
        self.assertEqual(604800, cache.rows["md5:" + "1" * 32][1])
        self.assertEqual([12604], nx.updated("1w", transport=transport(calls, body=b'[{"mod_id": 12604}]'), **kw))
        self.assertNotIn("mod:12604", cache.rows)
        self.assertRaises(ValueError, nx.md5_search, "../../x", **kw)
        self.assertRaises(ValueError, nx.updated, "1y", **kw)

    def test_mo2_handler_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mo2, dl, exe = root / "MO2", root / "MO2" / "downloads", root / "MO2" / "nxmhandler.exe"
            dl.mkdir(parents=True)
            exe.write_bytes(b"MZ")
            ini = lambda games, target: (mo2 / "nxmhandler.ini").write_text(f'[handlers]\nsize=1\n1\\games="{games}"\n1\\executable={str(target).replace(chr(92), chr(92) * 2)}\n', encoding="utf-8")
            (mo2 / "ModOrganizer.ini").write_text(f"[Settings]\ndownload_directory={dl.as_posix()}\n", encoding="utf-8")
            ctx = SimpleNamespace(mo2=mo2, downloads=dl)
            ini("skyrimse,skyrim", mo2 / "ModOrganizer.exe")
            self.assertTrue(nx.mo2_handler_matches(ctx, assoc=lambda: str(exe)))
            self.assertFalse(nx.mo2_handler_matches(ctx, assoc=lambda: str(root / "other.exe")))
            self.assertFalse(nx.mo2_handler_matches(SimpleNamespace(mo2=mo2, downloads=root / "elsewhere"), assoc=lambda: str(exe)))
            ini("skyrim", mo2 / "ModOrganizer.exe")
            self.assertFalse(nx.mo2_handler_matches(ctx, assoc=lambda: str(exe)))
            ini("skyrimse", root / "Other" / "ModOrganizer.exe")
            self.assertFalse(nx.mo2_handler_matches(ctx, assoc=lambda: str(exe)))
            self.assertFalse(nx.mo2_handler_matches(ctx, assoc=lambda: None))
            ini("skyrimse", mo2 / "ModOrganizer.exe")
            for name in ("nxmhandler.ini", "ModOrganizer.ini"):  # Qt and Notepad may write a UTF-8 BOM
                (mo2 / name).write_bytes(b"\xef\xbb\xbf" + (mo2 / name).read_bytes())
            self.assertTrue(nx.mo2_handler_matches(ctx, assoc=lambda: str(exe)))

class LeakAndStatic(unittest.TestCase):
    def test_controller_u2_block(self):
        """Mirror of the addendum U-2 block; a no-sleep breaker keeps the 5xx retry fast."""
        rng = random.Random(20261204)
        for _ in range(10):
            raw = "SENTINEL" + rng.randbytes(12).hex()
            forms = {raw, urllib.parse.quote(raw), base64.b64encode(raw.encode()).decode(), json.dumps(raw)[1:-1]} | {raw[i:i + 12] for i in range(len(raw) - 11)}
            secret, buf = nx.SecretBuffer(bytearray(raw.encode())), io.StringIO()
            for code in (401, 403, 429, 503):
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    res = nx.account_mode_for(secret, breaker=quiet(), transport=transport([], urllib.error.HTTPError("u", code, "x", {}, None)))
                self.assertEqual("CLICK_PAGE", res["route"])
                text = buf.getvalue() + repr(res) + repr(secret) + str(secret)
                self.assertFalse(any(f in text for f in forms), code)

    def test_leak_audit_cli(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(0, nx.main(["--leak-audit"]))
        self.assertEqual("matches=0", out.getvalue().strip())

    def test_archive_cache_m3_rules(self):
        txt = (TOOLS / "modops_nexus_api.py").read_text(encoding="utf-8")
        gate = [n for n in ast.walk(ast.parse(txt)) if isinstance(n, ast.FunctionDef) and n.name == "premium_download_url"]
        hits = [i for i, l in enumerate(txt.splitlines(), 1) if "download_link" in l]
        self.assertTrue(len(gate) == 1 and len(hits) == 1 and gate[0].lineno <= hits[0] <= gate[0].end_lineno, hits)
        self.assertRegex(ast.unparse(gate[0].body[0]), r"is_premium.*is not True")
        self.assertNotRegex(txt, r"CredWriteW|CredDeleteW|os\.environ\[[^]]*\]\s*=")
        self.assertNotRegex(txt, r"nxm://|files/\d+/download")

class FakeClock:
    """Virtual monotonic clock: advance(dt) moves time, sleep(dt) records the delay and advances."""
    def __init__(self, now=1_000_000.0):
        self.now, self.delays = now, []

    def __call__(self):
        return self.now

    def advance(self, dt):
        self.now += dt

    def sleep(self, dt):
        self.delays.append(dt)
        self.advance(dt)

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
        self.calls.append((req.full_url, timeout))
        return FakeResponse(*self.reply)

class QuotaPauseResume(unittest.TestCase):
    def setUp(self):
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_hourly_exhaustion_pauses_then_resumes(self):
        clock, calls = FakeClock(), []
        br = nx.Breaker(clock=clock, sleep=clock.sleep, max_pause=300)
        low = {"X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": iso(clock() + 120), "X-RL-Daily-Remaining": "5000"}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=low))
        self.assertEqual(("OPEN_QUOTA", clock() + 120), (br.state, br.until))
        ok = {"X-RL-Hourly-Remaining": "400", "X-RL-Daily-Remaining": "5000"}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=ok))
        self.assertEqual(([120.0], [120.0], "CLOSED", 2), (clock.delays, br.delays, br.state, len(calls)))

    def test_long_daily_window_fails_without_sleeping(self):
        clock, calls = FakeClock(), []
        br = nx.Breaker(clock=clock, sleep=clock.sleep, max_pause=300)
        low = {"X-RL-Daily-Remaining": "0", "X-RL-Daily-Reset": iso(clock() + 3600), "X-RL-Hourly-Remaining": "400"}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=low))
        with self.assertRaises(nx.NexusApiError) as cm:
            nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        self.assertEqual(("OPEN_QUOTA", [], 1), (cm.exception.code, clock.delays, len(calls)))
        clock.advance(3600)
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls))
        self.assertEqual((2, []), (len(calls), clock.delays))

    def test_default_breaker_never_pauses(self):
        clock, calls = FakeClock(), []
        br = nx.Breaker(clock=clock, sleep=clock.sleep)
        low = {"X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": iso(clock() + 30)}
        nx._get("x.json", self.secret, breaker=br, transport=transport(calls, headers=low))
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls))
        self.assertEqual(([], 1), (clock.delays, len(calls)))

    def test_5xx_retry_uses_virtual_sleep(self):
        clock, calls = FakeClock(), []
        br = nx.Breaker(clock=clock, sleep=clock.sleep)
        self.assertRaises(nx.NexusApiError, nx._get, "x.json", self.secret, breaker=br, transport=transport(calls, 503))
        self.assertEqual(([1.5], 2), (clock.delays, len(calls)))

class GatewaySeam(unittest.TestCase):
    """D6: no fallback opener; every API call goes through modops_net (exact host, no proxy, no hop)."""
    def setUp(self):
        self.built, self.op = [], FakeOpener(body=b'{"is_premium": true}')
        build = lambda hosts, redirects=5, host_suffixes=(): self.built.append((hosts, redirects)) or self.op  # noqa: E731
        self.enterContext(mock.patch.object(net, "build_opener", build))
        self.secret = nx.SecretBuffer(bytearray(KEY.encode()))

    def test_default_transport_is_the_gateway(self):
        got = nx._get("users/validate.json", self.secret, breaker=quiet())
        self.assertEqual(({"is_premium": True}, [(frozenset({"api.nexusmods.com"}), 0)]), (got, self.built))
        self.assertEqual([("https://api.nexusmods.com/v1/users/validate.json", nx.TIMEOUT)], self.op.calls)
        self.assertFalse({"make_opener", "transport_for", "Redirects"} & set(vars(nx)))
        self.assertEqual((200, {}, b""), nx._transport(urllib.request.Request("https://api.nexusmods.com/v1/x"), opener=FakeOpener(body=b"x" * (nx.MAX_BODY + 1))))

    def test_gateway_refuses_other_hosts_before_sending(self):
        send = nx.gateway_transport(net)
        for url in ("https://evil.example/v1/x", "http://api.nexusmods.com/v1/x", "https://api.nexusmods.com:8443/v1/x",
                    "https://u@api.nexusmods.com/v1/x", "https://1.2.3.4/v1/x", "https://cf-files.nexus-cdn.com/v1/x"):
            with self.assertRaises(nx.NexusApiError, msg=url) as cm:
                send(urllib.request.Request(url))
            self.assertTrue(cm.exception.code.startswith("NET_"), url)
        self.assertEqual([], self.op.calls)

    def test_redirect_refusal_maps_without_leaking(self):
        def hop(req, timeout):
            raise net.NetRefused("REDIRECT_REFUSED", "https://evil.example/?apikey=" + KEY)
        self.op.open = hop
        with self.assertRaises(nx.NexusApiError) as cm:
            nx._get("x.json", self.secret, breaker=quiet(), transport=nx.gateway_transport(net))
        self.assertEqual(("NET_REDIRECT_REFUSED", "NET_REDIRECT_REFUSED"), (cm.exception.code, str(cm.exception)))

class GatewayOpener(unittest.TestCase):
    def req(self):
        r = urllib.request.Request("https://api.nexusmods.com/v1/x.json", headers={"Authorization": "Bearer t", "Cookie": "c"})
        r.add_unredirected_header("apikey", KEY)
        return r

    def test_real_gateway_opener_is_proxy_free_and_hop_free(self):
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.example:3128"}):
            op, plain = net.build_opener(frozenset({nx.API_HOST}), redirects=0), urllib.request.build_opener()
        proxied = lambda o: [h for h in o.handlers if isinstance(h, urllib.request.ProxyHandler)]  # noqa: E731
        self.assertEqual((0, 1), (len(proxied(op)), len(proxied(plain))))  # ProxyHandler({}) suppresses env proxies
        hop = next(h for h in op.handlers if isinstance(h, net.Redirects))
        for url in ("https://api.nexusmods.com/v1/y.json", "https://cf-files.nexus-cdn.com/a.7z"):
            self.assertRaises(net.NetRefused, hop.redirect_request, self.req(), None, 302, "Found", {}, url)

    def test_suffix_hop_strips_auth_and_revalidates(self):
        h = net.Redirects({nx.API_HOST}, 5, nx.CDN_SUFFIXES)
        new = h.redirect_request(self.req(), None, 302, "Found", {}, "https://CF-Files.Nexus-CDN.com/a.7z")
        self.assertEqual([], [k for hdrs in (new.headers, new.unredirected_hdrs) for k in hdrs if k.casefold() in net.AUTH_HEADERS])
        self.assertEqual("Bearer t", h.redirect_request(self.req(), None, 302, "Found", {}, "https://api.nexusmods.com/v1/y").headers["Authorization"])
        for url in ("http://cf-files.nexus-cdn.com/a", "https://evil.example/a", "https://nexus-cdn.com.evil.example/a",
                    "https://evil-nexus-cdn.com/a", "https://u@cf-files.nexus-cdn.com/a"):
            self.assertRaises(net.NetRefused, h.redirect_request, self.req(), None, 302, "Found", {}, url)

class StreamResponse:
    """Chunked body: records every read size so the test proves nothing reads the whole file."""
    def __init__(self, body):
        self.body, self.pos, self.sizes = body, 0, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n=-1):
        self.sizes.append(n)
        n = len(self.body) - self.pos if n is None or n < 0 else n
        chunk, self.pos = self.body[self.pos:self.pos + n], self.pos + n
        return chunk

class StreamOpener:
    def __init__(self, body):
        self.resp, self.urls = StreamResponse(body), []

    def open(self, req, timeout):
        self.urls.append(req.full_url)
        return self.resp

class FetchToFile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.body = Path(tmp.name), os.urandom(net.CHUNK * 2 + 7)
        self.enterContext(mock.patch.object(net, "CHUNK", 4096))

    def fetch(self, url="https://cf-files.nexus-cdn.com/a.7z", body=None, **kw):
        op, dest = StreamOpener(self.body if body is None else body), self.dir / "a.7z"
        kw.setdefault("hosts", ())
        kw.setdefault("host_suffixes", nx.CDN_SUFFIXES)
        return net.fetch_to_file(url, dest, opener=op, **kw), op, dest

    def test_md5_and_sha256_stream_in_chunks(self):
        for kw in ({"md5": hashlib.md5(self.body).hexdigest().upper()}, {"sha256": hashlib.sha256(self.body).hexdigest()}):
            pin, op, dest = self.fetch(**kw)
            self.assertEqual((self.body, pin), (dest.read_bytes(), next(iter(kw.values())).lower()))
            self.assertEqual({4096}, set(op.resp.sizes))
            self.assertEqual(["a.7z"], [p.name for p in self.dir.iterdir()])
            dest.unlink()

    def test_mismatch_and_size_cap_leave_nothing(self):
        (self.dir / "a.7z").write_bytes(b"old")
        for kw, code in (({"md5": "0" * 32}, "HASH_MISMATCH"), ({"md5": hashlib.md5(self.body).hexdigest(), "max_bytes": 5000}, "RESPONSE_TOO_LARGE")):
            with self.assertRaises(net.NetRefused) as cm:
                self.fetch(**kw)
            self.assertEqual(code, cm.exception.code)
            self.assertEqual(([b"old"], ["a.7z"]), ([(self.dir / "a.7z").read_bytes()], [p.name for p in self.dir.iterdir()]))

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
                net.fetch_to_file(url, self.dir / "a.7z", opener=op, **{"hosts": (), "host_suffixes": nx.CDN_SUFFIXES, **kw})
            self.assertEqual((code, []), (cm.exception.code, op.urls), url)

    def test_hosts_casefold_json_and_loopback_post(self):
        self.assertEqual("github.com", net.check_url("https://github.com/x", ("GitHub.com",)).hostname)
        self.assertEqual({"a": 1}, net.fetch_json("https://api.github.com/x", hosts=("api.github.com",), opener=StreamOpener(b'{"a": 1}')))
        self.assertRaises(net.NetRefused, net.fetch_json, "https://evil.example/x", hosts=("api.github.com",), opener=StreamOpener(b"{}"))
        op = StreamOpener(b"ok")
        op.open = lambda req, timeout: op.urls.append((req.get_method(), req.data)) or op.resp
        self.assertEqual(b"ok", net.loopback_post("http://127.0.0.1:8188/prompt", b"{}", opener=op))
        self.assertEqual([("POST", b"{}")], op.urls)
        self.assertRaises(net.NetRefused, net.loopback_post, "http://evil.example:80/", b"", opener=op)

# M3 Phase S guards (paid-API dual gate, header/harness/YAML/env) and the GPU lease + Ollama handoff.
GIB = hl.GIB

def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port

class ReExports(unittest.TestCase):
    def test_hostlock_owns_and_models_reexports(self):
        for name in ("GpuLease", "handoff_gpu_to_skyrim", "grant_gpu_stage", "vram_floor_ok", "ModelGuardError", "NoRedirect"):
            self.assertIs(getattr(hl, name), getattr(models, name), name)
        self.assertTrue(hasattr(models.socket, "getaddrinfo") and hasattr(models.urllib.request, "build_opener"))

class PaidApiGateTests(unittest.TestCase):
    ENV = {"MODOPS_ALLOW_PAID_API": "1", "ACME_API_KEY": "sk-secret-123"}

    def gate(self, url="https://api.acme.test/v1", **kw):
        return models.enforce_paid_api_dual_gate(url, **{"allow_paid": True, "api_key_env": "ACME_API_KEY", "global_allow_paid": True, "env_map": dict(self.ENV), **kw})

    def blocked(self, reason, fn, *a, **kw):
        with self.assertRaises(models.ModelGuardError) as cm:
            fn(*a, **kw)
        self.assertEqual(reason, cm.exception.reason)
        self.assertNotIn("sk-secret", f"{cm.exception} {cm.exception.status}")
        return cm.exception

    def test_vector1_both_gates_required(self):
        self.assertEqual(("https://api.acme.test/v1", False, "ACME_API_KEY"), self.gate())
        for kw in ({"global_allow_paid": False}, {"allow_paid": False}, {"allow_paid": 1}, {"env_map": {"ACME_API_KEY": "k"}},
                   {"env_map": {"MODOPS_ALLOW_PAID_API": "1"}}, {"env_map": dict(self.ENV, ACME_API_KEY="")},
                   {"api_key_env": "PATH", "env_map": dict(self.ENV, PATH="x")}, {"api_key_env": "acme_key"},
                   {"runtime_opt_in": False}, {"api_key_env": None}):
            with self.subTest(kw):
                self.assertEqual("PAID_API_BLOCKED", self.blocked("PAID_API_DUAL_GATE_BLOCKED", self.gate, **kw).status)
        self.blocked("PAID_API_DUAL_GATE_BLOCKED", self.gate, "http://api.acme.test/v1")
        self.assertNotIn("sk-secret", repr(self.gate()))

    def test_vector2_loopback_key_egress(self):
        for host in ("127.0.0.1:11434", "localhost:8000", "[::1]:8000"):
            url = f"http://{host}/v1"
            with self.subTest(host):
                self.blocked("LOOPBACK_API_KEY_EGRESS_BLOCKED", self.gate, url, global_allow_paid=False)
                self.assertEqual((url, True, ""), self.gate(url, api_key_env=""))
                self.assertEqual((url, True, "ACME_API_KEY"), self.gate(url))
        hdrs = models.safe_request_headers({"Authorization": "Bearer sk-secret", "x-api-key": "k", "X-Goog-Api-Key": "g"}, "127.0.0.1:11434")
        self.assertFalse({"authorization", "x-api-key", "x-goog-api-key"} & {k.casefold() for k in hdrs})
        self.assertIn("Authorization", models.safe_request_headers({"Authorization": "Bearer x"}, "h", keep_auth=True))

    def test_provider_auth_keeps_ssrf_checks_and_positional_contract(self):
        self.assertEqual("PAID_API_BLOCKED", self.blocked("PAID_API_PROVIDER_NO_OWNER_APPROVAL", models._provider_auth, "https://api.example.com/v1", False, "").status)
        for bad in ("https://169.254.169.254/v1", "https://10.0.0.1/v1", "http://api.acme.test/v1", "https://u:p@api.acme.test/v1", "http://127.0.0.2:8080/v1"):
            with self.subTest(bad), self.assertRaises(ValueError):
                models._provider_auth(bad, True, "ACME_API_KEY", global_allow_paid=True)
        with mock.patch.dict(os.environ, self.ENV):
            self.blocked("PAID_API_DUAL_GATE_BLOCKED", models._provider_auth, "https://api.acme.test/v1", True, "ACME_API_KEY")
            self.blocked("LOOPBACK_API_KEY_EGRESS_BLOCKED", models._provider_auth, "http://127.0.0.1:11434", False, "ACME_API_KEY")
            self.assertEqual(("https://api.acme.test/v1", False, "sk-secret-123"), models._provider_auth("https://api.acme.test/v1", True, "ACME_API_KEY", global_allow_paid=True))
            self.assertEqual(("http://127.0.0.1:11434", True, ""), models._provider_auth("http://127.0.0.1:11434"))

    def test_call_provider_sends_key_only_through_both_gates(self):
        entry, calls = {"protocol": "openai", "base_url": "https://api.acme.test/v1", "model": "m", "allow_paid": True, "api_key_env": "ACME_API_KEY"}, []
        post = lambda url, **kw: calls.append(kw["headers"]) or {"choices": [{"message": {"content": '{"ok": true}'}}]}  # noqa: E731
        with mock.patch.dict(os.environ, self.ENV):
            self.blocked("PAID_API_DUAL_GATE_BLOCKED", models.call_provider, entry, "x", http_post=post)
            self.assertEqual([], calls)
            self.assertEqual({"ok": True}, models.call_provider({**entry, "global_allow_paid": True}, "x", http_post=post))
        self.assertEqual("Bearer sk-secret-123", calls[-1]["Authorization"])
        rows = models._provider_entries({"allow_paid": True, "providers": [dict(entry, id="acme")]})
        self.assertTrue(rows[0]["provider_config"]["global_allow_paid"])

    def test_vector3_header_smuggling_blocked_in_http_json(self):
        for hdrs in ({"Host": "evil"}, {"host": "evil"}, {"Transfer-Encoding": "chunked"}, {"CONTENT-LENGTH": "0"}, {"Connection": "keep-alive"},
                     {"X-A": "1", "x-a": "2"}, {"X-A": "1\r\nHost: evil"}, {"Proxy-Authorization": "x"}, {"Upgrade": "h2c"}):
            with self.subTest(hdrs):
                self.blocked("HEADER_SMUGGLING_BLOCKED", models.safe_request_headers, hdrs, "api.test")
                with mock.patch.object(models.http.client, "HTTPConnection", side_effect=AssertionError("connected")):
                    self.blocked("HEADER_SMUGGLING_BLOCKED", models._http_json, f"http://127.0.0.1:{closed_port()}/v1", payload={}, headers=hdrs, timeout=1)
        got = models.safe_request_headers({"content-type": "text/plain", "Accept": "*/*", "X-Trace": "1"}, "api.test:443")
        self.assertEqual(["X-Trace", "Host", "Content-Type", "Accept", "Connection"], list(got))
        self.assertEqual("application/json", got["Content-Type"])

    def test_vector4_harness_needs_isolation_and_a_real_no_tools_flag(self):
        unsafe, ok = ("UNSAFE_TOOLS", "TOOLS_NOT_DISABLED"), {"tool_isolation": "documented_no_tools"}
        self.assertEqual(unsafe, models.harness_tools_disabled({"allow_custom_harness": True}, ["agent", "--no-tools"]))
        self.assertEqual(unsafe, models.harness_tools_disabled({**ok, "allow_custom_harness": True}, ["agent"]))
        for argv in (["agent", "--tools=bash"], ["agent", "--sandbox"], ["agent", "--sandbox", "danger-full-access"], ["agent", "read-only", "--sandbox"],
                     ["agent", "--sandbox=danger-full-access"]):
            self.assertEqual(unsafe, models.harness_tools_disabled(ok, argv), argv)
        for argv in (["agent", "--no-tools"], ["agent", "--tools="], ["agent", "--sandbox=read-only"], ["agent", "--sandbox", "read-only", "-p"]):
            self.assertIsNone(models.harness_tools_disabled(ok, argv), argv)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp, "agent.exe")
            exe.write_bytes(b"MZ")
            rows = {r["name"]: r for r in models._harness_entries({"harnesses": [
                {"name": "custom", "executable": str(exe), "argv": [str(exe), "--no-tools"], "allow_custom_harness": True},
                {"name": "bare", "executable": str(exe), "argv": [str(exe), "--sandbox", "danger-full-access"], **ok},
                {"name": "safe", "executable": str(exe), "argv": [str(exe), "--sandbox", "read-only"], **ok}]})}
        self.assertEqual(("UNSAFE_TOOLS", "UNSAFE_TOOLS", "AVAILABLE"), tuple(rows[f"harness:{n}"]["status"] for n in ("custom", "bare", "safe")))

    def test_vector5_child_env_keeps_oauth_profile_and_drops_secrets(self):
        env = {"PATH": "p", "USERPROFILE": "u", "APPDATA": "a", "LOCALAPPDATA": "l", "HOME": "h", "ANTHROPIC_API_KEY": "s1",
               "OPENAI_BASE_URL": "s2", "GH_TOKEN": "s3", "MODOPS_ALLOW_PAID_API": "1", "GEMINI_API_KEY": "s4", "OPENROUTER_KEY": "s5"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual({"PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME", "PYTHONDONTWRITEBYTECODE", "NO_COLOR"}, set(models._safe_environment()))

    def test_vector6_yaml_subset_and_seed_wiring(self):
        ok = ["providers:", "  ollama-local:", "    baseUrl: http://127.0.0.1:11434/v1", "    api: openai-chat", "    models:",
              "      - id: qwen3", "        input:", "          - text", "  vllm-local:", "    baseUrl: http://127.0.0.1:8000/v1", "# c"]
        self.assertIsNone(models.yaml_subset_guard(ok))
        self.assertIsNone(models.yaml_subset_guard(["providers:", "  {}"]))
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
            yml.write_text("providers:\n  ollama-local:\n    baseUrl: http://127.0.0.1:11434/v1\n    models: {a: 1}\n", encoding="utf-8")
            self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models._local_provider_seed, yml)
            yml.write_text(models._local_provider_seed(Path(tmp, "missing.yml")), encoding="utf-8")
            self.assertEqual("providers:\n  {}\n", models._local_provider_seed(yml))

class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {"/api/tags": {"models": [{"name": "qwen3:8b"}, {"name": "bad name;rm"}]}, "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 0}]}}

    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://93.184.216.34/api/tags")
            self.end_headers()
            return
        body = json.dumps(self.routes.get(self.path, {})).encode()
        self.send_response(200 if self.path in self.routes else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

def serve(case):
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(server.server_close)
    case.addCleanup(server.shutdown)
    return server

class LocalHealthTests(unittest.TestCase):
    def fake(self, routes):
        calls = []
        def get(url):
            calls.append(url)
            if isinstance(routes, Exception):
                raise routes
            return routes["/" + url.split("/", 3)[3]]
        return get, calls

    def test_ollama_gate(self):
        busy = {"/api/tags": {"models": [{"name": "qwen3:8b"}]}, "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 6 << 30}]}}
        idle = {"/api/tags": busy["/api/tags"], "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 0}]}}
        cfg, probe = {"model": "qwen3:8b", "cpu_only_models": ["qwen3:8b"]}, models.probe_local_llm_health
        get, calls = self.fake(busy)
        self.assertEqual("GPU_RESERVED_VRAM_ACTIVE", probe(11434, "ollama", config=cfg, skyrim_active=True, http_get=get)["reason"])
        self.assertTrue(all(u.startswith("http://127.0.0.1:11434/") for u in calls))
        self.assertEqual("AVAILABLE", probe(11434, "ollama", config=cfg, skyrim_active=True, http_get=self.fake(idle)[0])["status"])
        self.assertEqual("GPU_RESERVED_VRAM_ACTIVE", probe(11434, "ollama", config={"model": "qwen3:8b"}, http_get=self.fake(idle)[0])["reason"])
        offline = dict(cfg, allow_offline_local_gpu=True, cpu_only_models=[])
        self.assertEqual("LOCAL_OLLAMA_HEALTHY", probe(11434, "ollama", config=offline, http_get=self.fake(busy)[0])["reason"])
        self.assertEqual("GPU_RESERVED_VRAM_ACTIVE", probe(11434, "ollama", config=offline, skyrim_active=True, http_get=self.fake(busy)[0])["reason"])
        self.assertEqual("LOCAL_MODEL_MISSING", probe(11434, "ollama", config=offline, model="llama", http_get=self.fake(busy)[0])["reason"])

    def test_vllm_and_failures(self):
        routes, probe = {"/health": {}, "/v1/models": {"data": [{"id": "qwen"}]}}, models.probe_local_llm_health
        self.assertEqual("GPU_RESERVED_CPU_ONLY_UNVERIFIED", probe(8000, "vllm", config={"model": "qwen"}, http_get=self.fake(routes)[0])["reason"])
        self.assertEqual("LOCAL_VLLM_HEALTHY", probe(8000, "vllm", config={"model": "qwen", "allow_offline_local_gpu": True}, http_get=self.fake(routes)[0])["reason"])
        self.assertEqual("LOCAL_LLM_UNREACHABLE", probe(8000, "vllm", http_get=self.fake(OSError("refused"))[0])["reason"])
        self.assertEqual("LOCAL_LLM_KIND_UNKNOWN", probe(1, "llamafile")["reason"])
        with self.assertRaises(models.ModelGuardError):
            hl._loopback_json("http://localhost:11434/api/tags")  # names can rebind; only the literal loopback IP is used
        self.assertEqual(0.8, hl.PROBE_TIMEOUT_S)

    def test_real_loopback_server_no_redirect_proxy_and_selector_filter(self):
        server = serve(self)
        port = server.server_address[1]
        got = models.probe_local_llm_health(port, "ollama", config={"allow_offline_local_gpu": True})
        self.assertEqual(("AVAILABLE", ["qwen3:8b"]), (got["status"], got["models"]))
        with self.assertRaises(OSError):
            hl._loopback_json(f"http://127.0.0.1:{port}/redirect")
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://10.255.255.1:9", "http_proxy": "http://10.255.255.1:9", "NO_PROXY": "", "no_proxy": ""}):
            self.assertEqual(["qwen3:8b"], [m["name"] for m in hl._loopback_json(f"http://127.0.0.1:{port}/api/ps")["models"]])

    def test_evict_sends_keep_alive_zero(self):
        post = mock.Mock()
        hl.evict_ollama(11434, ["qwen3:8b", "gemma"], http_post=post)
        self.assertEqual([mock.call("http://127.0.0.1:11434/api/generate", {"model": "qwen3:8b", "keep_alive": 0}),
                          mock.call("http://127.0.0.1:11434/api/generate", {"model": "gemma", "keep_alive": 0})], post.call_args_list)

class GpuLeaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.mutex = Path(tmp.name), f"Local\\DBW_GpuLeaseTest_{uuid.uuid4().hex}"
        self.lock = self.root / "modops" / "gpu_lease.lock"
        self.assertEqual("Local\\DBW_GPU_MUTEX_v1", hl.GPU_MUTEX)

    def holder(self): return json.loads(self.lock.read_text(encoding="utf-8"))

    def abandon(self):
        """A thread takes the named mutex and exits without releasing it: WAIT_ABANDONED for the next waiter."""
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype, k32.CreateMutexW.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        k32.WaitForSingleObject.argtypes, k32.CloseHandle.argtypes = (ctypes.c_void_p, ctypes.c_uint32), (ctypes.c_void_p,)
        k32.OpenThread.restype, k32.OpenThread.argtypes, dead = ctypes.c_void_p, (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32), []
        def grab():
            h = k32.CreateMutexW(None, False, self.mutex)
            self.assertEqual(0, k32.WaitForSingleObject(h, 0))
            k32.CloseHandle(h)  # the name lives on through the test's own handle below
            dead.append(k32.OpenThread(0x00100000, False, k32.GetCurrentThreadId()))  # SYNCHRONIZE handle: 3.12 join() returns before the OS thread ends
            self.addCleanup(k32.CloseHandle, dead[0])
        keep = k32.CreateMutexW(None, False, self.mutex)
        self.addCleanup(k32.CloseHandle, keep)
        t = threading.Thread(target=grab)
        t.start()
        t.join()
        self.assertEqual(0, k32.WaitForSingleObject(dead[0], 10_000))  # the mutex is abandoned only once the OS thread is gone; under load that lags join()

    def test_zero_overlap_and_owner_record(self):
        with hl.GpuLease(self.root, "ollama", mutex_name=self.mutex):
            self.assertEqual({"holder": "ollama", **owner_record()}, self.holder())
            with self.assertRaises(hl.ModelGuardError) as cm:
                hl.GpuLease(self.root, "DynDOLODx64.exe", mutex_name=self.mutex).__enter__()
            self.assertEqual("GPU_LEASE_BUSY", cm.exception.status)
            self.assertEqual("ollama", self.holder()["holder"])
        self.assertFalse(self.lock.exists())
        with hl.GpuLease(self.root, "SkyrimSE.exe", mutex_name=self.mutex):
            self.assertEqual("SkyrimSE.exe", self.holder()["holder"])

    def test_concurrent_threads_never_overlap(self):
        active, peak, guard = [0], [0], threading.Lock()
        def worker():
            for _ in range(20):
                try:
                    with hl.GpuLease(self.root, threading.current_thread().name, mutex_name=self.mutex):
                        with guard:
                            active[0] += 1
                            peak[0] = max(peak[0], active[0])
                        with guard:
                            active[0] -= 1
                except hl.ModelGuardError:
                    pass
        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(1, peak[0])

    def test_live_owner_file_is_never_deleted(self):
        """Session-0 runner and desktop take different Local mutexes: only a gone owner's file may be removed."""
        self.lock.parent.mkdir(parents=True)
        for record in ({"holder": "desktop", **owner_record()}, {"holder": "legacy, no pid"}):
            self.lock.write_text(json.dumps(record), encoding="utf-8")
            with self.subTest(record), self.assertRaises(hl.ModelGuardError) as cm:
                hl.GpuLease(self.root, "runner", mutex_name=self.mutex).__enter__()
            self.assertEqual(("GPU_LEASE_BUSY", record), (cm.exception.status, self.holder()))
        with mock.patch.object(hl, "owner_gone", return_value=True) as gone, hl.GpuLease(self.root, "fresh", mutex_name=self.mutex):
            self.assertEqual("fresh", self.holder()["holder"])
        gone.assert_called_once_with({"holder": "legacy, no pid"})

    @unittest.skipUnless(os.name == "nt", "named mutexes are Windows-only")
    def test_abandoned_mutex_evicts_and_clears_even_a_live_owner_file(self):
        self.lock.parent.mkdir(parents=True)
        self.lock.write_text(json.dumps({"holder": "crashed DynDOLOD", **owner_record()}), encoding="utf-8")
        evicted = []
        self.abandon()
        with hl.GpuLease(self.root, "fresh", mutex_name=self.mutex, on_abandoned=lambda: evicted.append(1)) as lease:
            self.assertTrue(lease.abandoned)
            self.assertEqual("fresh", self.holder()["holder"])
        self.assertEqual([1], evicted)
        with hl.GpuLease(self.root, "next", mutex_name=self.mutex) as again:  # released, not abandoned twice
            self.assertFalse(again.abandoned)

    @unittest.skipUnless(os.name == "nt", "named mutexes are Windows-only")
    def test_dirty_eviction_failure_still_releases_mutex(self):
        self.abandon()
        def boom():
            raise hl.ModelGuardError("UNAVAILABLE", "EVICT_FAILED")
        with self.assertRaisesRegex(hl.ModelGuardError, "EVICT_FAILED"):
            hl.GpuLease(self.root, "x", mutex_name=self.mutex, on_abandoned=boom).__enter__()
        with hl.GpuLease(self.root, "after", mutex_name=self.mutex):
            pass
        self.assertEqual(0x80, hl.WAIT_ABANDONED)

    def test_dead_owner_file_counts_as_dirty_gpu(self):
        self.lock.parent.mkdir(parents=True)
        self.lock.write_text(json.dumps({"holder": "crashed TexGen", "pid": 1}), encoding="utf-8")
        evicted = []
        with mock.patch.object(hl, "owner_gone", return_value=True), \
                hl.GpuLease(self.root, "fresh", mutex_name=self.mutex, on_abandoned=lambda: evicted.append(1)) as lease:
            self.assertEqual((True, "fresh"), (lease.abandoned, self.holder()["holder"]))
        self.assertEqual([1], evicted)
        with mock.patch.object(hl, "owner_gone", side_effect=AssertionError("no file, no owner check")), \
                hl.GpuLease(self.root, "clean", mutex_name=self.mutex, on_abandoned=lambda: evicted.append(2)) as lease:
            self.assertFalse(lease.abandoned)
        self.assertEqual([1], evicted)

    def test_exit_releases_even_when_the_lock_file_cannot_be_removed(self):
        lease = hl.GpuLease(self.root, "x", mutex_name=self.mutex).__enter__()
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("locked")), self.assertRaises(PermissionError):
            lease.__exit__(None, None, None)
        self.assertNotIn(self.mutex, hl._HELD)
        self.assertIsNone(lease._h)
        self.lock.unlink()
        with hl.GpuLease(self.root, "after", mutex_name=self.mutex):
            pass

    def test_grant_evicts_first_then_checks_vram_floor(self):
        order, total, stage_min = [], 24 * GIB, 8 * GIB
        floor = stage_min + int(0.15 * total)
        query = lambda free: lambda: (order.append("query"), (free, total))[1]  # noqa: E731
        lease = hl.grant_gpu_stage(self.root, "TexGenx64.exe", stage_min, vram_query=query(floor), evict=lambda: order.append("evict"), mutex_name=self.mutex)
        self.assertEqual(["evict", "query"], order)
        lease.__exit__(None, None, None)
        for vram, reason in ((query(floor - 1), "VRAM_FLOOR"), (lambda: None, "VRAM_UNVERIFIED")):
            with self.assertRaises(hl.ModelGuardError) as cm:
                hl.grant_gpu_stage(self.root, "TexGenx64.exe", stage_min, vram_query=vram, mutex_name=self.mutex)
            self.assertEqual(reason, cm.exception.reason)
        with hl.GpuLease(self.root, "next", mutex_name=self.mutex):  # the refused grant released its lease
            pass
        self.assertTrue(hl.vram_floor_ok(4 * GIB, 8 * GIB, 2 * GIB))
        self.assertFalse(hl.vram_floor_ok(4 * GIB - 1, 8 * GIB, 2 * GIB))

    @unittest.skipUnless(os.name == "nt", "named mutexes are Windows-only")
    def test_grant_passes_evict_as_on_abandoned_and_evicts_once(self):
        self.abandon()
        evicted = []
        lease = hl.grant_gpu_stage(self.root, "DynDOLODx64.exe", 0, vram_query=lambda: (20 * GIB, 24 * GIB), evict=lambda: evicted.append(1), mutex_name=self.mutex)
        self.assertTrue(lease.abandoned and lease.on_abandoned is not None)
        lease.__exit__(None, None, None)
        self.assertEqual([1], evicted)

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
        self.assertEqual(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": ["qwen3:8b"]}, [{"model": "qwen3:8b", "keep_alive": 0}]), (got, posts))
        self.assertEqual(2 * hl.HANDOFF_POLL_S, waited)
        self.assertEqual("GPU_HANDED_OFF", self.handoff([loaded, []], [ok])[0]["status"])  # free VRAM below a pre-handoff level is irrelevant
        self.assertEqual("GPU_HANDED_OFF", self.handoff([[], []], [])[0]["status"])  # nothing resident: no VRAM probe
        self.assertEqual("GPU_HANDED_OFF", self.handoff([loaded, []], [None])[0]["status"])  # DXGI unavailable: /api/ps decides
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
        self.assertTrue(5.0 <= hl.HANDOFF_TIMEOUT_S <= 8.0)

    def test_ollama_not_running_counts_as_evicted(self):
        for exc in (ConnectionRefusedError(), urllib.error.URLError(ConnectionRefusedError()), urllib.error.URLError(TimeoutError("timed out"))):
            with self.subTest(exc=exc):
                self.assertEqual(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, []), self.handoff([exc, exc], [])[:2])
        for exc in (TimeoutError("read stalled"), urllib.error.URLError("unknown url type")):
            with self.subTest(exc=exc), self.assertRaises(OSError):
                self.handoff([exc], [])
        self.assertEqual({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, hl.handoff_gpu_to_skyrim(closed_port(), vram_usage=lambda: 1 / 0))

    def test_malformed_ps_refuses_and_empty_ps_returns_at_once(self):
        for body in ({"models": [{"model": "x"}]}, [], {"models": 5}, {"models": [None]}):
            with self.subTest(body=body), self.assertRaises(hl.ModelGuardError) as cm:
                hl.handoff_gpu_to_skyrim(1, vram_usage=lambda: 1 / 0, http_get=lambda url, b=body: b, http_post=lambda *a: 1 / 0)
            self.assertEqual(("GPU_LEASE_REFUSED", "OLLAMA_PS_MALFORMED"), (cm.exception.status, cm.exception.reason))
        calls = []
        got = hl.handoff_gpu_to_skyrim(1, vram_usage=lambda: 1 / 0, http_get=lambda url: calls.append(url) or {"models": []},
                                       http_post=lambda *a: 1 / 0, clock=lambda: 1 / 0)
        self.assertEqual(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, 1), (got, len(calls)))

    def test_default_vram_probe_is_dxgi(self):
        with mock.patch.object(hl, "query_dxgi_vram_usage", return_value=(20 * GIB, 24 * GIB)) as dxgi, tempfile.TemporaryDirectory() as tmp:
            rows = iter([[{"name": "m"}], []])
            hl.handoff_gpu_to_skyrim(1, http_get=lambda url: {"models": next(rows)}, http_post=lambda *a: None)
            hl.grant_gpu_stage(tmp, "x", 0, mutex_name=f"Local\\DBW_GpuLeaseTest_{uuid.uuid4().hex}").__exit__(None, None, None)
        self.assertEqual(2, dxgi.call_count)

# M3 Wave 2 integration: nmm handoff link, fastpath runtime caches, bare-PC seeding and host hooks, B-3/B-6.
class NexusHandoffLinkTests(unittest.TestCase):
    def test_nmm_only_inside_a_click_page_whose_handler_is_this_mo2(self):
        row, seen = {"modid": 52, "fileid": 72}, []
        plain = "https://www.nexusmods.com/skyrimspecialedition/mods/52?tab=files&file_id=72"
        self.assertEqual(plain, modops.nexus_link(row))
        write = lambda ctx, entries, **kw: seen.append(modops.nexus_link(row))
        for matches, want in ((False, plain), (True, plain + "&nmm=1")):
            with mock.patch.object(nx, "mo2_handler_matches", return_value=matches), mock.patch.object(modops_owner_click, "write_page_with_state", side_effect=write):
                modops.write_owner_click_page(SimpleNamespace(), [])
            self.assertEqual(want, seen[-1])
            self.assertEqual(plain, modops.nexus_link(row))  # reset once the page is written

class FastpathRuntimeCacheTests(unittest.TestCase):
    def test_skse_quest_caches_written_in_game_never_reach_the_seal(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ctx = SimpleNamespace(profile_dir=base / "profile", game=base / "game", mo2=base / "mo2")
            plugins = ctx.mo2 / "overwrite" / "SKSE" / "Plugins"
            plugins.mkdir(parents=True)
            ctx.profile_dir.mkdir()
            for name in ("SmartTalk_QuestCache.json", "Other_questcache.JSON", "Kept.json", "x.log"): (plugins / name).write_text("{}", encoding="utf-8")
            before = {k for k in modops_fastpath.config_watch(ctx) if k.startswith("watch/overwrite/")}
            self.assertEqual({"watch/overwrite/SKSE/Plugins/Kept.json"}, before)
            (plugins / "SmartTalk_QuestCache.json").write_text('{"rewritten": true}', encoding="utf-8")  # a crash mid-run leaves it changed
            self.assertEqual(before, {k for k in modops_fastpath.config_watch(ctx) if k.startswith("watch/overwrite/")})

class BarePcAndHostHookTests(unittest.TestCase):
    def setUp(self): fresh.FreshBootstrapOffline.setUp(self)
    seed_skse = fresh.FreshBootstrapOffline.seed_skse

    def test_unlaunched_game_is_seeded_then_host_hook_recorded(self):
        calls = []
        def seed(**kw):
            calls.append(kw)
            for n in ("Skyrim.ini", "SkyrimPrefs.ini"): (Path(kw["ini_dir"]) / n).parent.mkdir(parents=True, exist_ok=True) or (Path(kw["ini_dir"]) / n).write_text("[General]\n", encoding="utf-8")
            return {"verdict": "SEEDED"}
        self.ops.registry_path, self.ops.seed_first_launch, self.ops.provision_host = None, seed, lambda b: {"elevation": "ALREADY_COMPLIANT", "seen": b.game == self.game.resolve()}
        with contextlib.redirect_stdout(io.StringIO()): rec = boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke").prepare()
        self.assertEqual((1, str(self.library.resolve()), "PROVISIONED"), (len(calls), calls[0]["library"], rec["status"]))
        self.assertEqual(({"verdict": "SEEDED"}, {"elevation": "ALREADY_COMPLIANT", "seen": True}), (rec["first_launch"], rec["host"]))

    def test_blocked_seed_keeps_the_owner_refusal(self):
        self.ops.registry_path, self.ops.seed_first_launch = None, lambda **kw: {"verdict": "BLOCKED_UNINSTALLED"}
        with self.assertRaisesRegex(boot.BootstrapError, "never been started"): boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke").prepare()

class HostChecksTests(unittest.TestCase):
    def test_onedrive_is_a_path_component_not_a_substring(self):
        def kfm(docs):
            out = boot.preflight(steam_roots=[], mo2_root=r"C:\Games\NotOneDrive\MO2", tier=1000, flags={"documents_path": docs}, read_text={}.get,
                                 is_file=lambda p: False, file_version=lambda e: None, free_gb=lambda d: 999)
            return next(c["status"] for c in out["checks"] if c["check"] == "onedrive_kfm")
        self.assertEqual(("PASS", "FAIL"), (kfm(r"C:\Games\NotOneDrive\Docs"), kfm(r"C:\Users\p\OneDrive\Documents")))

    def test_cache_root_excluded_only_with_its_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(el._cache_excluded(tmp))
            Path(tmp, "dbw-cache-index.json").write_text("{}", encoding="utf-8")
            self.assertEqual(tmp, el._cache_excluded(tmp))
            self.assertIsNone(el._cache_excluded(None))
