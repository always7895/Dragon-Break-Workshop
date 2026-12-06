"""M3 OD-2 Nexus client and modops_net streaming gateway: keyless, offline. No real credential read, no network."""
import ast, base64, contextlib, ctypes, datetime, hashlib, io, json, os, pickle, random, re, sys, tempfile, unittest
import urllib.error, urllib.parse, urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import ROOT
import modops_net as net
import modops_nexus_api as nx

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
        self.assertEqual(("DragonBreakWorkshop", "1.3.0"), (req.headers["Application-name"], req.headers["Application-version"]))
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
        links = json.dumps([{"URI": "http://cf-files.nexus-cdn.com/a.7z"}, {"URI": "https://cf-files.nexus-cdn.com/a.7z?md5=x"}]).encode()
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


if __name__ == "__main__":
    unittest.main()
