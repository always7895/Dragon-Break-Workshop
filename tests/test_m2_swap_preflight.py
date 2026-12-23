"""M2 crash-log parsing, Steam files and net gateway."""
import hashlib, os, shutil, sys, tempfile, unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_bootstrap as boot, modops_loggates as lg
import modops_net as net, modops_stability as S1
class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ctx = SimpleNamespace(mo2=self.tmp / "MO2")
        self.jdir = self.tmp / "MO2" / "modops"
    def mkdir(self, name, payload):
        d = self.tmp / name
        d.mkdir(parents=True)
        (d / "f.txt").write_text(payload, encoding="utf-8")
        return d
LOG = (Path(__file__).parent / "fixtures" / "swap_preflight_crash.log").read_text(encoding="utf-8")
def log(fault="SkyrimSE.exe+012B3A9", extra="", plugin="Skyrim.esm"):
    return LOG.format(fault=fault, extra=extra, plugin=plugin)
class CrashTriageTests(unittest.TestCase):
    def test_parse_fields(self):
        p = lg.parse_crashlogger_log(log(extra="\t[ 5] 0x7FFA00000000 BadMod.dll+00ABCDE", plugin="BadMod.esp"))
        self.assertEqual((p["exception"], p["module"], p["rva"]), ("EXCEPTION_ACCESS_VIOLATION", "SkyrimSE.exe", 0x12B3A9))
        self.assertEqual(p["frames"][-1], ("BadMod.dll", 0xABCDE))
        self.assertEqual(len(p["frames"]), 6)
        self.assertEqual((p["formids"], p["files"]), (["0A013BBF"], ["BadMod.esp"]))
        self.assertEqual(len(p["assets"]), 1)
        self.assertFalse(p["device_removed"])
    def test_parse_from_path(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "crash.log").write_text(log() + "DXGI_ERROR_DEVICE_REMOVED\n", encoding="utf-8")
        self.assertTrue(lg.parse_crashlogger_log(d / "crash.log")["device_removed"])
class C1HardeningTests(TempCase):
    def test_real_process_snapshot_sees_this_python(self):
        names = {n.casefold() for n in S1.running_process_names()}
        self.assertIn(Path(sys.executable).name.casefold(), names)
class SteamFiles(unittest.TestCase):
    def test_vdf_parser_and_ini_writer(self):
        for bad in ('"a" {', '"a" "b" }', '"a" "unterminated', '"a"', '{ "a" "b" }'):
            with self.assertRaises(boot.VdfError, msg=bad): boot.parse_kv(bad)
        self.assertEqual(boot.parse_kv('\ufeffa b [$WIN32]\n"c" "x\\"y"'), {"a": "b", "c": 'x"y'})
        for vdf in ('"LibraryFolders" { "TimeNextStatsReport" "1" "1" "D:\\\\Games" }', '"libraryfolders" { "0" // main\n { "path" "D:\\\\Games" "apps" { "489830" "1" } } }'):
            self.assertEqual(["D:\\Games"], boot.libraries(boot.parse_kv(vdf)))
        out = boot.set_ini("[general]\nSLANGUAGE=GERMAN\n\n[Display]\nfGamma=1\n", "General", "sLanguage", "ENGLISH")
        self.assertEqual(1, out.casefold().count("slanguage="))
        out = boot.set_ini(boot.set_ini(out, "Display", "iSize W", "800"), "Interface", "bGeneralSubtitles", "1")
        self.assertTrue(out.index("fGamma") < out.index("iSize W") and out.endswith("[Interface]\r\nbGeneralSubtitles=1\r\n") and boot.set_ini("", "A", "b", "1").startswith("[A]"))
class FakeResp:
    def __init__(self, data):
        self.data = data
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False
    def read(self, n):
        out, self.data = self.data[:n], self.data[n:]
        return out
class FakeOpener:
    def __init__(self, data=b"payload"):
        self.data, self.calls = data, []
    def open(self, req, timeout):
        self.calls.append((req.full_url, timeout))
        return FakeResp(self.data)
HOSTS = ("github.com", "objects.githubusercontent.com")
PIN = hashlib.sha256(b"payload").hexdigest()
class NetGatewayTests(unittest.TestCase):
    def refused(self, code, fn, *a, **kw):
        with self.assertRaises(net.NetRefused) as cm:
            fn(*a, **kw)
        self.assertEqual(code, cm.exception.code)
    def test_check_url_allowlist(self):
        self.assertEqual("github.com", net.check_url("https://github.com/a/b", HOSTS).hostname)
        self.assertEqual(443, net.check_url("https://GitHub.com:443/x", HOSTS).port)
        for url, code in (("https://user:pw@github.com/x", "USERINFO_REFUSED"), ("https://github.com@evil.example/x", "USERINFO_REFUSED"), ("http://github.com/x", "HTTPS_REQUIRED"), ("ftp://github.com/x", "HTTPS_REQUIRED"), ("https://140.82.112.3/x", "RAW_IP_REFUSED"), ("https://[::1]/x", "RAW_IP_REFUSED"), ("https://evil.github.com/x", "HOST_NOT_ALLOWED"), ("https://github.com./x", "HOST_NOT_ALLOWED"), ("https://github.com.evil.example/x", "HOST_NOT_ALLOWED"), ("https://github.com:8443/x", "PORT_REFUSED"), ("https://github.com:99999/x", "URL_MALFORMED"), ("https://[::1/x", "URL_MALFORMED")):
            self.refused(code, net.check_url, url, HOSTS)
    def test_loopback_only(self):
        self.assertEqual(8188, net.check_url("http://127.0.0.1:8188/q", (), loopback=True).port)
        self.assertEqual("::1", net.check_url("http://[::1]:5000/", (), loopback=True).hostname)
        for url in ("http://localhost:8188/q", "https://127.0.0.1:8188/q", "http://127.0.0.1/q", "http://10.0.0.1:80/", "http://u@127.0.0.1:1/"):
            with self.assertRaises(net.NetRefused, msg=url):
                net.check_url(url, (), loopback=True)
        op = FakeOpener(b"{}")
        self.assertEqual(b"{}", net.loopback_get("http://127.0.0.1:8188/queue", opener=op))
        self.refused("LOOPBACK_ONLY", net.loopback_get, "http://evil.example:80/", opener=op)
        self.assertEqual(1, len(op.calls))
    def fetch(self, url, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                net.fetch_to_file(url, Path(tmp, "a"), **kw)
                return Path(tmp, "a").read_bytes()
            finally: self.assertFalse(list(Path(tmp).glob("*.part")))
    def test_unpinned_artifact_blocked_before_any_open(self):
        op = FakeOpener()
        for pin in (None, "", "abc", "g" * 64, "a" * 63, "a" * 65, 7, b"a" * 64):
            self.refused("UNPINNED_ARTIFACT_BLOCKED", self.fetch, "https://github.com/x", sha256=pin, hosts=HOSTS, opener=op)
        self.refused("HOST_NOT_ALLOWED", self.fetch, "https://evil.example/x", sha256=PIN, hosts=HOSTS, opener=op)
        self.assertEqual([], op.calls)
    def test_fetch_verifies_body_and_size(self):
        op = FakeOpener()
        self.assertEqual(b"payload", self.fetch("https://github.com/x", sha256=PIN.upper(), hosts=HOSTS, opener=op))
        self.refused("HASH_MISMATCH", self.fetch, "https://github.com/x", sha256="0" * 64, hosts=HOSTS, opener=op)
        self.refused("RESPONSE_TOO_LARGE", self.fetch, "https://github.com/x", sha256=PIN, hosts=HOSTS, opener=op, max_bytes=3)
    def test_redirects_revalidated_and_auth_stripped(self):
        h = net.Redirects(HOSTS)
        req = urllib.request.Request("https://github.com/a", headers={"Authorization": "t"})
        req.add_unredirected_header("Apikey", "k")
        new = h.redirect_request(req, None, 302, "Found", {}, "https://objects.githubusercontent.com/b")
        self.assertNotIn("Authorization", new.headers)
        self.assertNotIn("Apikey", new.unredirected_hdrs)
        same = h.redirect_request(req, None, 302, "Found", {}, "https://github.com/c")
        self.assertEqual("t", same.headers["Authorization"])
        for url, code in (("https://evil.example/x", "HOST_NOT_ALLOWED"), ("http://github.com/x", "HTTPS_REQUIRED")):
            self.refused(code, h.redirect_request, req, None, 302, "Found", {}, url)
        self.refused("REDIRECT_REFUSED", net.Redirects(HOSTS, 0).redirect_request, req, None, 302, "Found", {}, "https://github.com/c")
    def test_opener_ignores_system_proxies(self):
        old = os.environ.get("HTTPS_PROXY")
        os.environ["HTTPS_PROXY"] = "http://proxy.example:3128"
        try:
            op, default = net.build_opener(HOSTS), urllib.request.build_opener()
        finally:
            os.environ.pop("HTTPS_PROXY") if old is None else os.environ.update(HTTPS_PROXY=old)
        proxied = lambda o: [h.proxies for h in o.handlers if isinstance(h, urllib.request.ProxyHandler)]
        self.assertEqual([], proxied(op))
        self.assertIn("proxy.example", str(proxied(default)))
        self.assertEqual(1, len([h for h in op.handlers if isinstance(h, net.Redirects)]))
