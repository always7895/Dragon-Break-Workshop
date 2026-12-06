"""Network closure verifier (modops_audit), modops_net gateway exemption and the M3 4-tier
community-source gate (modops_sources). Static and offline: nothing is imported, run or fetched."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT
import modops_audit as nc
import modops_sources as src_gate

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


if __name__ == "__main__":
    unittest.main()
