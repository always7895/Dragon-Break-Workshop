"""acquire-new-modlist: plan-bound archive acquisition. Every candidate, archive, host, address, account answer, key and token
here is invented test data served by a local fake transport and name table; no test reaches a real service, account or MO2
instance, and real sockets are patched to fail."""
import contextlib
import copy
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import make_mo2, modops, run  # noqa: E402
from test_modops_newplan import cand, hardware, request, tree  # noqa: E402

KEY = "FAKE-NEXUS-KEY-0123456789abcdef"
TOKEN = "fake-github-token-0123"
IDS = ("ex.gh", "ex.gh2", "ex.lib", "ex.local", "ex.web")
BYTES = {cid: f"synthetic archive {cid}\n".encode() * 64 for cid in IDS}
SHA = {cid: hashlib.sha256(b).hexdigest() for cid, b in BYTES.items()}
REPO = "example-owner/example-repo"
GH_API = f"https://api.github.com/repos/{REPO}/releases/tags/v1.0.0"
GH_URL = {cid: f"https://github.com/{REPO}/releases/download/v1.0.0/{cid}-1.0.0.7z" for cid in ("ex.gh", "ex.gh2")}
GH_BLOB = {cid: f"https://objects.example.net/blob/{cid}?sig=SIGNED-GH&expires=9" for cid in ("ex.gh", "ex.gh2")}
NX = "https://api.nexusmods.com/v1"
VALIDATE = f"{NX}/users/validate.json"
NX_FILE = f"{NX}/games/skyrimspecialedition/mods/100/files/1001.json"
NX_LINK = f"{NX}/games/skyrimspecialedition/mods/100/files/1001/download_link.json"
NX_CDN = "https://cdn.example.net/files/ex.lib.7z?md5=SIGNED-NX0&expires=9"
NX_CDN2 = "https://cdn2.example.net/ex.lib.7z?md5=SIGNED-NX&expires=9"
NX_PAGE = "https://www.nexusmods.com/skyrimspecialedition/mods/100?tab=files&file_id=1001"
WEB_URL = "https://files.example.org/releases/ex.web-1.0.0.7z"
DNS = {"api.github.com": ["140.82.112.5"], "github.com": ["140.82.112.3"], "objects.example.net": ["151.101.1.1"],
       "files.example.org": ["93.184.215.14"], "api.nexusmods.com": ["104.18.1.1"], "cdn.example.net": ["151.101.2.2"],
       "cdn2.example.net": ["151.101.3.3"], "private.example.org": ["10.0.0.5"], "loop.example.org": ["127.0.0.1"],
       "mixed.example.org": ["93.184.215.15", "192.168.1.2"], "link.example.org": ["169.254.169.254"],
       "mapped.example.org": ["::ffff:127.0.0.1"], "v6.example.org": ["2606:4700::1111"], "site6.example.org": ["fec0::1"],
       "reserved6.example.org": ["4000::1"], "nat64.example.org": ["64:ff9b::a00:1"]}


class Resp:
    """A fake HTTP answer; fail_after raises a timeout once that many body bytes were read."""

    def __init__(self, status=200, body=b"", headers=None, length=True, fail_after=None):
        self.status, self.body, self.pos, self.fail_after, self.closed = status, body, 0, fail_after, False
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        if length and status == 200:
            self.headers.setdefault("content-length", str(len(body)))

    def header(self, name):
        return self.headers.get(name.lower())

    def read(self, n):
        if self.fail_after is not None and self.pos >= self.fail_after:
            raise TimeoutError("timed out")
        end = min(len(self.body), self.pos + n, self.fail_after if self.fail_after is not None else len(self.body))
        block, self.pos = self.body[self.pos:end], end
        return block

    def close(self):
        self.closed = True


def ok(body):
    return lambda: Resp(body=body)


def release(**over):
    assets = [{"name": f"{cid}-1.0.0.7z", "size": len(BYTES[cid]), "digest": "sha256:" + SHA[cid], "browser_download_url": GH_URL[cid]}
              for cid in ("ex.gh", "ex.gh2")]
    return json.dumps({"tag_name": "v1.0.0", "assets": assets} | over).encode()


def routes(premium=True):
    r = {GH_API: ok(release()), VALIDATE: ok(json.dumps({"is_premium": premium, "name": "secret-account-name",
                                                         "email": "secret@example.invalid", "key": KEY}).encode()),
         NX_FILE: ok(json.dumps({"file_id": 1001, "file_name": "ex.lib-1.0.0.7z", "size_in_bytes": len(BYTES["ex.lib"])}).encode()),
         NX_LINK: ok(json.dumps([{"name": "CDN", "short_name": "cdn", "URI": NX_CDN}]).encode()),
         NX_CDN: lambda: Resp(302, headers={"Location": NX_CDN2}), NX_CDN2: ok(BYTES["ex.lib"]), WEB_URL: ok(BYTES["ex.web"]),
         "https://files.example.org/releases/ex.local-1.0.0.7z": ok(BYTES["ex.local"])}
    for cid in ("ex.gh", "ex.gh2"):
        r[GH_URL[cid]] = (lambda u: lambda: Resp(302, headers={"Location": u}))(GH_BLOB[cid])
        r[GH_BLOB[cid]] = ok(BYTES[cid])
    return r


class FakeNet:
    def __init__(self):
        self.routes, self.calls = routes(), []

    def resolve(self, host, port):
        if host not in DNS:
            raise OSError("unknown host")
        return DNS[host]

    def transport(self, url, headers, addresses, timeout):
        self.calls.append((url, dict(headers)))
        if url not in self.routes:
            raise AssertionError(f"unexpected request {url}")
        return self.routes[url]()

    def urls(self, part=""):
        return [u for u, _ in self.calls if part in u]


class Clock:
    """The acquirer's monotonic clock; only a Peer moves it."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Peer:
    """An offline stand-in for the connected TLS socket under the production http.client parsing. The script yields
    (delay in seconds, bytes or an exception to raise); the delay passes on the fake clock, and a delay longer than the
    socket timeout ends as socket.timeout after exactly that timeout. The end of the script is EOF."""

    def __init__(self, clock, script):
        self.clock, self.script, self.pending = clock, iter(script), None
        self.timeout, self.timeouts, self.sent, self.closed = None, [], b"", False

    def settimeout(self, value):
        self.timeout = value
        self.timeouts.append((self.clock.t, value))

    def send(self, view):
        if self.closed:
            raise OSError("closed")
        self.sent += bytes(view)
        return len(view)

    def recv_into(self, buffer):
        if self.closed:
            raise OSError("closed")
        if self.pending is None:
            self.pending = next(self.script, None)
            if self.pending is None:
                return 0
        delay, data = self.pending
        if delay > self.timeout:
            self.clock.t += self.timeout
            self.pending = (delay - self.timeout, data)
            raise socket.timeout("timed out")
        self.clock.t += delay
        if isinstance(data, BaseException):
            self.pending = None
            raise data
        n = min(len(buffer), len(data))
        buffer[:n] = data[:n]
        self.pending = (0, data[n:]) if n < len(data) else None
        return n

    def close(self):
        self.closed = True

    def within(self, end):
        """Every timeout this socket was given ended by the deadline end."""
        return all(at + value <= end + 1e-9 for at, value in self.timeouts)


def answer(status_headers: bytes, body=b"", length=True):
    head = status_headers + (b"Content-Length: %d\r\n" % len(body) if length else b"") + b"\r\n"
    return [(0, head + body)]


def chunked(body: bytes, trailer_delay=None, lines=100000):
    yield 0, b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
    yield 0, b"%x\r\n" % len(body) + body + b"\r\n0\r\n"
    if trailer_delay is None:
        yield 0, b"X-Done: 1\r\n\r\n"
        return
    for _ in range(lines):  # trailer lines, each well inside the idle timeout; finite so a regression ends
        yield trailer_delay, b"X-Trailer: 1\r\n"


def candidates(web_url=WEB_URL):
    out = []
    for cid, cat, retrieval in (("ex.gh", "tool", {"route": "github-release", "repo": REPO, "tag": "v1.0.0"}),
                                ("ex.gh2", "tool2", {"route": "github-release", "repo": REPO, "tag": "v1.0.0"}),
                                ("ex.lib", "framework", {"route": "nexus", "game": "skyrimspecialedition", "mod_id": 100, "file_id": 1001}),
                                ("ex.local", "local", {"route": "manual"}), ("ex.web", "web", {"route": "https", "url": web_url})):
        c = cand(cid, [cat])
        c["source"].update(sha256=SHA[cid], retrieval=retrieval, file_id="1001" if cid == "ex.lib" else f"file-{cid}")
        out.append(c)
    return out


def catalogue(cands, qualification="owner-reviewed"):
    return {"schema": modops.NEW_PLAN_CANDIDATES, "candidates": cands,
            "catalogue": {"id": "test-only", "qualification": qualification, "reviewed_on": "2026-09-29",
                          "evidence": ["synthetic:test-only-review"] if qualification == "owner-reviewed" else []}}


REQUIRED = ["framework", "tool", "tool2", "local", "web"]


class AcquireTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.net = FakeNet()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(modops, "acquire_transport", self.net.transport))
        stack.enter_context(mock.patch.object(modops, "acquire_resolve", self.net.resolve))
        self.key = stack.enter_context(mock.patch.object(modops, "nexus_api_key", return_value=KEY))
        stack.enter_context(mock.patch.object(modops.socket, "create_connection", side_effect=AssertionError("real connection")))
        stack.enter_context(mock.patch.dict(os.environ, {"GITHUB_TOKEN": TOKEN}))
        (self.dir / "downloads").mkdir()
        self.local = self.dir / "downloads" / "ex.local-1.0.0 (1).7z"  # a browser's second copy of the file
        self.local.write_bytes(BYTES["ex.local"])

    def make_plan(self, cands=None, req=None, target=None, qualification="owner-reviewed", keep_manual=False):
        from test_modops_plan_seal import SyntheticSeal
        selected = SyntheticSeal.supported_sources(cands or candidates(), keep_manual)
        (self.dir / "c.json").write_bytes(json.dumps(catalogue(selected, qualification), indent=1).encode())
        (self.dir / "r.json").write_bytes(json.dumps(req or request(REQUIRED), indent=1).encode())
        (self.dir / "h.json").write_bytes(json.dumps(hardware(), indent=1).encode())
        argv = ["plan-new-modlist", "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"),
                "--hardware", str(self.dir / "h.json"), "--out", str(self.dir / "plan.json")]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = run(argv + (["--target-mo2", str(target)] if target else []))
        self.seal = SyntheticSeal(self, self.dir / "sealed-run")
        if code == 0:
            self.seal.create({"candidates": self.dir / "c.json", "request": self.dir / "r.json",
                              "hardware": self.dir / "h.json", "plan": self.dir / "plan.json"}, target=target)
        else:
            self.seal.argv = []
        return code

    def acquire(self, *extra, execute=True, report="acq-report.json", manifest="acquisition.json", cache="cache", local=True):
        argv = (["--report", str(self.dir / report)] if report else []) + [
            "acquire-new-modlist", "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"),
            "--request", str(self.dir / "r.json"), "--hardware", str(self.dir / "h.json"), "--cache", str(self.dir / cache),
            "--manifest", str(self.dir / manifest), *self.seal.argv] + (["--local", str(self.dir / "downloads")] if local else []) + (
            ["--execute"] if execute else []) + list(extra)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(argv)
        return code, self.json_or_none(self.dir / manifest), self.json_or_none(self.dir / report if report else None),             out.getvalue() + err.getvalue()

    @staticmethod
    def json_or_none(path):
        """The JSON a run wrote, None when the file is absent or is not JSON (a protected file the run had to leave alone)."""
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else None
        except (ValueError, UnicodeDecodeError):
            return None

    def item(self, man, cid):
        return next(i for i in man["items"] if i["id"] == cid)

    def owned_cache(self, name="cache"):
        cache = self.dir / name
        cache.mkdir()
        (cache / modops.ACQ_CACHE_MARKER).write_bytes(modops.ACQ_CACHE_ID)
        return cache

    # ------------------------------------------------------------ positive routes, cache, resume

    def test_manifest_paths_with_noncanonical_temp_spelling(self):
        # CI can supply a short-name TEMP while the manifest resolves it to a long path. Exercise the same lexical
        # mismatch without requiring short-name creation, special privileges, or weakening the containment assertion.
        (self.dir / "spelling").mkdir()
        self.dir = self.dir / "spelling" / ".."
        self.test_execute_acquires_every_route_and_binds_install_inputs()

    def test_execute_acquires_every_route_and_binds_install_inputs(self):
        self.assertEqual(self.make_plan(), 0)
        plan = json.loads((self.dir / "plan.json").read_text(encoding="utf-8"))
        code, man, rep, text = self.acquire()
        self.assertEqual((code, man["status"], rep["status"]), (0, "COMPLETE", "PASS"), text)
        self.assertEqual({i["id"]: (i["state"], i["origin"]) for i in man["items"]},
                         {"ex.gh": ("ACQUIRED", "github-release"), "ex.gh2": ("ACQUIRED", "github-release"),
                          "ex.lib": ("ACQUIRED", "nexus"), "ex.local": ("ACQUIRED", "local"), "ex.web": ("ACQUIRED", "https")})
        self.assertEqual([i["id"] for i in man["install_inputs"]], plan["install_order"])
        for entry in man["install_inputs"]:
            data = Path(entry["archive_path"]).read_bytes()
            self.assertEqual((data, entry["sha256"]), (BYTES[entry["id"]], SHA[entry["id"]]))
            self.assertEqual(Path(entry["archive_path"]).relative_to((self.dir / "cache").resolve()).parts[:2],
                             ("archives", SHA[entry["id"]]))
        raw_plan = (self.dir / "plan.json").read_bytes()
        self.assertEqual(man["plan"], {"file": "plan.json", "plan_id": plan["plan_id"], "bytes": len(raw_plan),
                                       "sha256": hashlib.sha256(raw_plan).hexdigest()})
        self.assertEqual(man["inputs"], plan["inputs"])
        self.assertEqual(rep["inputs"][str(self.dir / "plan.json")], hashlib.sha256(raw_plan).hexdigest())
        # keys only where they belong: the Nexus key to the API host, the GitHub token to the GitHub API host
        for url, headers in self.net.calls:
            host = urllib.parse.urlsplit(url).hostname
            self.assertEqual("apikey" in headers, host == "api.nexusmods.com", url)
            self.assertEqual("Authorization" in headers, host == "api.github.com", url)
        self.assertEqual(self.net.urls("nexus"), [VALIDATE, NX_FILE, NX_LINK])  # entitlement first, then the exact file
        self.assertEqual(self.net.urls("cdn"), [NX_CDN, NX_CDN2])
        blob = text + (self.dir / "acquisition.json").read_text(encoding="utf-8") + (self.dir / "acq-report.json").read_text(encoding="utf-8")
        for secret in (KEY, TOKEN, "SIGNED", "secret-account-name", "secret@example.invalid"):
            self.assertNotIn(secret, blob)
        self.assertEqual(list((self.dir / "cache" / "partial").iterdir()), [])
        self.assertEqual(self.local.read_bytes(), BYTES["ex.local"])
        self.assertTrue(any(g.startswith("INSTALL_NOT_RUN") for g in man["gaps"]))

    def test_rerun_uses_the_verified_cache_without_requests(self):
        self.make_plan()
        self.acquire()
        self.net.calls.clear()
        code, man, rep, _ = self.acquire(local=False)
        self.assertEqual((code, self.net.calls, man["status"]), (0, [], "COMPLETE"))
        self.assertEqual({i["origin"] for i in man["items"]}, {"cache"})
        self.assertEqual(self.key.call_count, 1)  # the key was read by the first run only, and not at all when nothing is fetched

    def test_resume_after_a_failure_requests_only_the_missing_archive(self):
        self.make_plan()
        self.net.routes[WEB_URL] = lambda: Resp(503)
        code, man, _, _ = self.acquire()
        self.assertEqual((code, man["status"], man["install_inputs"]), (4, "INCOMPLETE", []))
        self.assertEqual((self.item(man, "ex.web")["state"], self.item(man, "ex.web")["status"]), ("NETWORK_FAILED", "DEFER"))
        self.assertTrue(man["gaps"][0].startswith("ACQUISITION_INCOMPLETE: 4 of 5"))
        self.net.routes[WEB_URL] = ok(BYTES["ex.web"])
        self.net.calls.clear()
        code, man, _, _ = self.acquire()
        self.assertEqual((code, man["status"], self.net.urls()), (0, "COMPLETE", [WEB_URL]))

    def test_check_mode_writes_and_requests_nothing(self):
        self.make_plan()
        before = tree(self.dir)
        code, man, rep, text = self.acquire(execute=False)
        self.assertEqual((code, man, rep["status"]), (0, None, "SKIPPED"), text)
        self.assertEqual((self.net.calls, self.key.call_count), ([], 0))
        self.assertEqual([p for p in tree(self.dir) if p[0] != "acq-report.json"], before)
        states = {f["subject"]: f["code"] for f in rep["findings"] if f["subject"].startswith("ex.")}
        self.assertEqual(states, {"ex.gh": "ACQUIRE_WOULD_FETCH", "ex.gh2": "ACQUIRE_WOULD_FETCH", "ex.lib": "ACQUIRE_WOULD_FETCH",
                                  "ex.local": "ACQUIRE_LOCAL_AVAILABLE", "ex.web": "ACQUIRE_WOULD_FETCH"})
        self.assertIn("check only", text)
        # Supported routes remain check-only without a local copy. Manual handoff
        # coverage lives before selection; it cannot authorize a sealed plan.
        code, _, rep, _ = self.acquire(execute=False, local=False)
        self.assertEqual((code, rep["status"], self.net.calls), (0, "SKIPPED", []))
        self.assertEqual(rep["human_actions"], [])
        self.assertFalse((self.dir / "cache").exists())

    def test_manual_route_without_a_local_copy_is_a_human_action(self):
        from test_modops_plan_seal import selection
        request = selection.context()
        source = selection.variant([request], name="ex.local", category="local")["source"]
        source["source"].update(page="https://mods.example.org/ex.local", retrieval={"route": "manual"})
        source["file"].update(id="file-ex.local", name="ex.local-1.0.0.7z", sha256=SHA["ex.local"])
        source["release"]["version"] = "1.0.0"
        source["rights"]["files"] = [{"id": source["file"]["id"], "sha256": source["file"]["sha256"]}]
        source["scan"]["sha256"] = SHA["ex.local"]
        before = tree(self.dir)
        handoff = modops.toolkit_sibling("autonomy_supply").manual_source_handoff(source)
        self.assertEqual(handoff["status"], "NEEDS_OWNER_ACTION")
        self.assertEqual((handoff["state"], handoff["page"]), ("MANUAL_DOWNLOAD", "https://mods.example.org/ex.local"))
        self.assertEqual((handoff["file_id"], handoff["file"], handoff["version"], handoff["expected_sha256"]),
                         ("file-ex.local", "ex.local-1.0.0.7z", "1.0.0", SHA["ex.local"]))
        self.assertEqual(handoff["code"], "ACQUIRE_MANUAL")
        self.assertEqual((handoff["authority"], handoff["acquisition"]), ("NONE", "NOT_AUTHORIZED"))
        self.assertEqual(self.net.urls(), [])
        self.assertEqual(tree(self.dir), before)

    def assert_seal_refused(self, expected, target, *, exit_code=1):
        before = tree(target), tree(self.dir / "downloads")
        code, manifest, report, text = self.acquire("--target-mo2", str(target))
        self.assertEqual((code, manifest, report, self.net.calls), (exit_code, None, None, []), text)
        self.assertIn(expected + ":", text)
        self.assertFalse((self.dir / "cache").exists())
        self.assertEqual((tree(target), tree(self.dir / "downloads")), before)

    def test_unsealed_nexus_entitlement_makes_no_request(self):
        candidate = next(c for c in candidates() if c["source"]["retrieval"]["route"] == "nexus")
        item = dict(candidate["source"], id=candidate["id"], name=candidate["name"], version=candidate["version"])
        args = modops.argparse.Namespace(execute=True, max_mib=1, deadline_s=30, min_free_mib=0)
        acquirer = modops._Acquirer(self.dir / "cache", args, {})
        before = tree(self.dir)
        with self.assertRaises(modops.ModopsError) as raised:
            acquirer.nexus(item, item["retrieval"], modops._AcqBudget(30))
        self.assertEqual(raised.exception.code, "PLAN_SEAL_REQUIRED")
        self.assertEqual(self.net.calls, [], "No entitlement or other HTTP request before seal admission")
        self.assertEqual(tree(self.dir), before)

    def test_acquisition_requires_current_seal_before_every_output(self):
        target = make_mo2(self.dir / "target")
        for mutation, expected in (
                ("missing", "PLAN_SEAL_REQUIRED"), ("stale", "PLAN_SEAL_STALE"),
                ("invalidated", "PLAN_SEAL_INVALIDATED"), ("proposal", "PLAN_SEAL_INVALID"),
                ("projection", "PLAN_SEAL_PROJECTION_MISMATCH")):
            with self.subTest(mutation=mutation):
                self.make_plan(target=target)
                if mutation == "missing":
                    self.seal.argv = []
                elif mutation == "stale":
                    self.seal.argv[-1] = "f" * 64
                elif mutation == "invalidated":
                    self.seal.current.invalidate()
                elif mutation == "proposal":
                    path = self.seal.root / "proposal.json"
                    proposal = json.loads(path.read_bytes())
                    proposal["status"] = "UNKNOWN"
                    path.write_bytes(json.dumps(proposal).encode())
                else:
                    path = self.dir / "plan.json"
                    plan = json.loads(path.read_bytes())
                    plan["seal"]["proposal_sha256"] = "0" * 64
                    path.write_bytes(json.dumps(plan).encode())
                self.assert_seal_refused(expected, target)

    def test_current_records_use_distinct_v3_schemas_from_the_legacy_ones(self):
        self.make_plan(target=make_mo2(self.dir / "target"))
        self.assertEqual(json.loads((self.dir / "plan.json").read_bytes())["schema"], "modops.new-modlist-plan.v3")
        self.assertEqual((modops.NEW_PLAN_SCHEMA, modops.ACQ_SCHEMA, modops.NI_RECEIPT),
                         ("modops.new-modlist-plan.v3", "modops.new-modlist-acquisition.v3", "modops.new-modlist-install.v3"))
        self.assertEqual((modops.NEW_PLAN_LEGACY_SCHEMA, modops.ACQ_LEGACY_SCHEMA),
                         ("modops.new-modlist-plan.v1", "modops.new-modlist-acquisition.v1"))
        self.assertTrue({"modops.new-modlist-install.v1", "modops.new-modlist-install.v2"} <= modops.NI_RECEIPT_HISTORICAL)
        self.assertNotIn(modops.NI_RECEIPT, modops.NI_RECEIPT_HISTORICAL)

    def test_each_plan_seal_binding_field_is_checked_independently(self):
        # The immutable-projection byte comparison would catch an edited plan first; this isolates the binding
        # fields by serving the edited bytes as the stored projection so only the field checks can refuse.
        target = make_mo2(self.dir / "target")
        self.make_plan(target=target)
        current = self.seal.current
        real_store = current.parent_store()
        projection = next(r["path"] for r in real_store.files if r["stage"] == "projection" and r["path"].endswith("/plan.json"))
        good = json.loads((self.dir / "plan.json").read_bytes())
        for field, value, expected in (
                (None, None, None), ("sha256", "0" * 64, "PLAN_SEAL_PROJECTION_MISMATCH"),
                ("request_sha256", "0" * 64, "PLAN_SEAL_PROJECTION_MISMATCH"),
                ("proposal_sha256", "0" * 64, "PLAN_SEAL_PROJECTION_MISMATCH"),
                ("run_id", "other-run", "PLAN_SEAL_PROJECTION_MISMATCH"),
                ("trial_id", "other-trial", "PLAN_SEAL_PROJECTION_MISMATCH"),
                ("target_root", "elsewhere", "PLAN_SEAL_PROJECTION_MISMATCH")):
            with self.subTest(field=field):
                plan = json.loads(json.dumps(good))
                if field:
                    plan["seal"][field] = value
                edited = modops.plan_json_bytes(plan)
                path = self.dir / "edited-plan.json"
                path.write_bytes(edited)
                class Store:
                    def __init__(self, real, data):
                        self.real, self.data = real, data
                    def __getattr__(self, name):
                        return getattr(self.real, name)
                    def read(self, rel):
                        return self.data if rel == projection else self.real.read(rel)
                args = modops.argparse.Namespace(
                    plan=str(path), target_mo2=str(target), candidates=str(self.dir / "c.json"), request=str(self.dir / "r.json"),
                    hardware=str(self.dir / "h.json"), facts=None, write_report=lambda *_: None,
                    sealed_root=self.seal.argv[1], seal_sha256=self.seal.argv[3])
                with mock.patch.object(current, "parent_store", return_value=Store(real_store, edited)), current.command_scope():
                    if expected is None:
                        modops.require_plan_seal(args, "acquire")
                    else:
                        with self.assertRaises(modops.ModopsError) as raised:
                            modops.require_plan_seal(args, "acquire")
                        self.assertEqual(raised.exception.code, expected)
                        self.assertIsNone(args.write_report)
                # S6a repair C1: a binding mismatch invalidates the seal like every other mismatch branch; a clean check does not.
                self.assertEqual((self.seal.root / "invalidation.json").is_file(), field is not None)
                current.failed = False  # a refusal invalidates the seal; the next subcase needs a fresh verdict
                if field:
                    self.make_plan(target=target)
                    current = self.seal.current
                    real_store = current.parent_store()
                    projection = next(r["path"] for r in real_store.files if r["stage"] == "projection" and r["path"].endswith("/plan.json"))
                    good = json.loads((self.dir / "plan.json").read_bytes())

    @staticmethod
    def manual_route_rated_eligible():
        """Fixture override of S4's source rating only: a manual-route source normally never reaches selection (it is a pre-selection handoff)."""
        catalog = modops.toolkit_sibling("autonomy_supply")._catalog()
        real = catalog.report
        def report(candidate, operation="acquire"):
            body = real(candidate, operation)
            if body["status"] == "NEEDS_OWNER_ACTION" and candidate["source"]["retrieval"]["route"] == "manual" and body["reasons"] == []:
                body = dict({k: v for k, v in body.items() if k != "sha256"}, status="ELIGIBLE", adapter_support="supported")
                body["sha256"] = catalog.digest(body)
            return body
        return mock.patch.object(catalog, "report", report)

    def test_a_sealed_manual_route_source_is_refused_at_acquire_with_no_request_or_write(self):
        target = make_mo2(self.dir / "target")
        with self.manual_route_rated_eligible():
            self.assertEqual(self.make_plan(target=target, keep_manual=True), 0)
            plan = json.loads((self.dir / "plan.json").read_bytes())
            self.assertIn("manual", [a["retrieval"]["route"] for a in plan["acquisition"]])
            (self.dir / "downloads").mkdir(exist_ok=True)
            (self.dir / "downloads" / "ex.local-1.0.0.7z").write_bytes(b"the exact owner copy")
            self.assert_seal_refused("PLAN_SEAL_MANUAL_SOURCE", target)
            self.assertTrue((self.seal.root / "invalidation.json").is_file(), "the defective seal is invalidated")
            # the install boundary refuses the same projection with the same dedicated code, writer cleared
            self.assertEqual(self.make_plan(target=target, keep_manual=True), 0)
            args = modops.argparse.Namespace(
                plan=str(self.dir / "plan.json"), target_mo2=str(target), candidates=str(self.dir / "c.json"),
                request=str(self.dir / "r.json"), hardware=str(self.dir / "h.json"), facts=None,
                write_report=lambda *_: None, sealed_root=self.seal.argv[1], seal_sha256=self.seal.argv[3])
            before = tree(target), tree(self.dir / "downloads"), self.net.calls[:]
            with self.seal.current.command_scope(), self.assertRaises(modops.ModopsError) as raised:
                modops.require_plan_seal(args, "install")
            self.assertEqual(raised.exception.code, "PLAN_SEAL_MANUAL_SOURCE")
            self.assertIsNone(args.write_report)
            self.assertEqual((tree(target), tree(self.dir / "downloads"), self.net.calls), before)

    def test_a_sealed_request_that_cannot_be_revalidated_is_a_structured_refusal(self):
        # S6a repair S3: ToolchainError, OSError and ValueError after the seal check are seal drift, never an unhandled error.
        from test_modops_plan_seal import tc
        target = make_mo2(self.dir / "target")
        for label, error in (("toolchain", tc.ToolchainError("SELECTED_INPUT_CHANGED")), ("os", OSError("gone")), ("value", ValueError("bad"))):
            with self.subTest(error=label):
                self.make_plan(target=target)
                with mock.patch.object(modops, "project_selected_plan", side_effect=error):
                    code, manifest, report, text = self.acquire("--target-mo2", str(target))
                    self.assertEqual((code, manifest, report, self.net.calls), (1, None, None, []), text)
                    self.assertIn("PLAN_SEAL_INVALID:", text)
                    self.assertNotIn("Traceback", text)
                self.assertTrue((self.seal.root / "invalidation.json").is_file())

    def test_the_sealed_request_read_inside_verified_new_plan_is_a_structured_refusal(self):
        # R2-T2: the sealed request READ of verified_new_plan itself (not only its projection) is covered by the same mapping;
        # the seal's own verification read is left alone so only the read under test fails.
        from test_modops_plan_seal import tc
        target = make_mo2(self.dir / "target")
        real = tc._selected_read
        for label, error in (("toolchain", tc.ToolchainError("SELECTED_INPUT_CHANGED")), ("os", OSError("gone")), ("value", ValueError("bad"))):
            with self.subTest(error=label):
                self.make_plan(target=target)
                def read(path, *args, **kwargs):
                    frame = sys._getframe(1)
                    if Path(path).name == "request.json" and frame.f_code.co_name == "verified_new_plan":
                        raise error
                    return real(path, *args, **kwargs)
                before = tree(target), tree(self.dir / "downloads")
                with mock.patch.object(tc, "_selected_read", read):
                    code, manifest, report, text = self.acquire("--target-mo2", str(target))
                    self.assertEqual((code, manifest, report, self.net.calls), (1, None, None, []), text)
                    self.assertIn("PLAN_SEAL_INVALID:", text)
                    self.assertNotIn("Traceback", text)  # this refused invocation's own output, inside the mock
                self.assertTrue((self.seal.root / "invalidation.json").is_file())
                self.assertEqual((tree(target), tree(self.dir / "downloads")), before)

    def test_nested_run_evidence_cache_paths_work_under_a_current_seal(self):
        # The nested launcher-sized cache path scenario of test_modops_acquire_paths, with the real seal gate (R4 defect 1).
        import shutil
        self.assertEqual(self.make_plan(cands=[candidates()[0]], req=request(["tool"])), 0)
        cache = self.dir / ("run-" + "x" * 125) / "cache"
        try:
            modops.acquire_cache_root(cache, create=True)
            data = b"ordinary synthetic archive payload" * 100
            item = {"sha256": hashlib.sha256(data).hexdigest(), "file_name": "Example-world-map-" + "a" * 70 + ".zip"}
            args = modops.argparse.Namespace(execute=True, max_mib=8, deadline_s=60, min_free_mib=0,
                plan=str(self.dir / "plan.json"), candidates=str(self.dir / "c.json"), request=str(self.dir / "r.json"),
                hardware=str(self.dir / "h.json"), cache=str(cache), sealed_root=str(self.seal.root),
                seal_sha256=self.seal.sha256, target_mo2=None)
            runner = modops._Acquirer(cache, args, {})
            path, size = runner.store(item, iter([data]), len(data))
            self.assertGreater(len(str(path)), 260)
            self.assertEqual((path, size), (cache / "archives" / item["sha256"] / item["file_name"], len(data)))
            self.assertEqual(runner.cached(item), (path, size))
            self.assertEqual(b"".join(modops._acq_file_chunks(path)), data)
            self.assertEqual(modops.ni_archive(cache, item | {"id": "example.map", "bytes": size}).read_bytes(), data)
            self.assertEqual(list((cache / "partial").iterdir()), [])
            # the seal gate itself: an invalidated seal stops the next cache operation
            self.assertTrue(self.seal.current.invalidate())
            with self.assertRaises(modops.ModopsError) as raised:
                runner.folder("partial")
            self.assertEqual(raised.exception.code, "PLAN_SEAL_INVALIDATED")
        finally:
            if cache.exists():
                shutil.rmtree(modops.win_long(cache))

    def test_manual_plan_refuses_at_acquisition_boundary(self):
        target = make_mo2(self.dir / "target")
        self.make_plan(target=target)
        path = self.dir / "plan.json"
        plan = json.loads(path.read_bytes())
        plan["acquisition"][0]["retrieval"] = {"route": "manual"}
        path.write_bytes(json.dumps(plan).encode())
        self.assert_seal_refused("PLAN_SEAL_PROJECTION_MISMATCH", target)

    def test_activity_defers_before_acquisition_outputs(self):
        target = make_mo2(self.dir / "target")
        self.make_plan(target=target)
        ap = modops.toolkit_sibling("autopilot")
        with mock.patch.object(ap, "selected_stage_bindings", side_effect=ap.Stop("OWNER_ACTIVE", "DEFER", 4)):
            self.assert_seal_refused("OWNER_ACTIVE", target, exit_code=4)

    # ------------------------------------------------------------ Nexus entitlement

    def test_nexus_without_premium_requests_no_download_link(self):
        self.make_plan()
        answers = [(ok(b'{"is_premium": false, "name": "x"}'), "not Premium"), (ok(b'{"name": "x"}'), "did not state Premium"),
                   (lambda: Resp(401), "refused the API key"), (lambda: Resp(403), "refused the API key"),
                   (lambda: Resp(302, headers={"Location": "https://api.nexusmods.com/v1/other"}), "account check failed"),
                   (ok(b"not json"), "account check failed")]
        for n, (answer, why) in enumerate(answers):
            with self.subTest(why=why, n=n):
                self.net.routes[VALIDATE] = answer
                self.net.calls.clear()
                code, man, rep, _ = self.acquire(cache=f"cache{n}", manifest=f"m{n}.json")
                self.assertEqual((code, man["status"], man["install_inputs"]), (3, "INCOMPLETE", []))
                lib = self.item(man, "ex.lib")
                self.assertEqual((lib["state"], lib["url"]), ("ENTITLEMENT_REQUIRED", NX_PAGE))
                self.assertIn(why, lib["detail"])
                self.assertIn("no download link was requested", lib["detail"])
                self.assertEqual(self.net.urls("nexus"), [VALIDATE])
                self.assertEqual(self.net.urls("cdn"), [])
                self.assertEqual({i["state"] for i in man["items"] if i["id"] != "ex.lib"}, {"ACQUIRED"})
                self.assertIn(NX_PAGE, [h.get("url") for h in rep["human_actions"]])
        self.key.return_value = None  # no key at all: Nexus is not asked
        self.net.calls.clear()
        code, man, _, _ = self.acquire(cache="cache-nokey", manifest="nokey.json")
        self.assertEqual((code, self.net.urls("nexus")), (3, []))
        self.assertIn("no Nexus API key", self.item(man, "ex.lib")["detail"])

    def test_nexus_identity_must_match_the_plan(self):
        self.make_plan()
        self.net.routes[NX_FILE] = ok(json.dumps({"file_id": 1001, "file_name": "other-file.7z"}).encode())
        code, man, _, _ = self.acquire()
        self.assertEqual((code, self.item(man, "ex.lib")["code"]), (1, "ACQUIRE_NEXUS_IDENTITY"))
        self.assertNotIn(NX_LINK, self.net.urls())

    # ------------------------------------------------------------ plans that must not be used

    def assert_refused(self, code_expected, finding, *extra, execute=True):
        code, man, rep, text = self.acquire(*extra, execute=execute)
        self.assertEqual(code, code_expected, text)
        self.assertEqual((man, self.net.calls), (None, []))
        self.assertFalse((self.dir / "cache").exists())
        if finding.startswith("PLAN_SEAL_") or finding in {"ACQUIRE_PLAN_TAMPERED", "ACQUIRE_PLAN_STALE", "ACQUIRE_PLAN_UNSUPPORTED", "PLAN_INPUT_INVALID"}:
            self.assertIsNone(rep)
            self.assertIn(finding + ":", text)
        else:
            codes = [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]
            self.assertIn(finding, codes)
        self.assertEqual(self.local.read_bytes(), BYTES["ex.local"])
        return rep, text

    def test_tampered_stale_blocked_or_unsupported_plans_make_no_request(self):
        for field, value in (("sha256", "0" * 64), ("retrieval", {"route": "https", "url": "https://private.example.org/x.7z"})):
            with self.subTest(tamper=field):
                self.make_plan()
                edited = json.loads((self.dir / "plan.json").read_bytes())
                edited["acquisition"][0][field] = value
                (self.dir / "plan.json").write_bytes(modops.plan_json_bytes(edited))
                self.assert_refused(1, "PLAN_SEAL_PROJECTION_MISMATCH")
        self.make_plan()
        good = (self.dir / "plan.json").read_bytes()
        (self.dir / "plan.json").write_bytes(good.replace(b"\n", b"\r\n"))
        self.assert_refused(1, "PLAN_SEAL_PROJECTION_MISMATCH")
        (self.dir / "plan.json").write_bytes(good)
        self.assert_refused(1, "PLAN_SEAL_INVALIDATED")  # restoring bytes never revives the seal
        self.make_plan()
        req = json.loads((self.dir / "r.json").read_bytes())
        (self.dir / "r.json").write_bytes(json.dumps(req, indent=4).encode())
        self.assert_refused(1, "PLAN_SEAL_PROJECTION_MISMATCH")
        (self.dir / "r.json").write_bytes(json.dumps(req, indent=1).encode())
        self.assert_refused(1, "PLAN_SEAL_INVALIDATED")
        self.make_plan()
        real = modops.sha256_file
        with mock.patch.object(modops, "sha256_file", lambda p: "f" * 64 if Path(p).name == "modops.py" else real(p)):
            _, text = self.assert_refused(1, "ACQUIRE_PLAN_STALE")
        self.assertIn("another planner build", text)
        for kind, finding in (("schema", "ACQUIRE_PLAN_UNSUPPORTED"), ("json", "PLAN_INPUT_INVALID"), ("extra", "PLAN_SEAL_PROJECTION_MISMATCH")):
            with self.subTest(kind=kind):
                self.make_plan()
                plan = json.loads((self.dir / "plan.json").read_bytes())
                raw = b'{"schema": "other"}' if kind == "schema" else b'{"schema": ' if kind == "json" else json.dumps(plan | {"x": 1}).encode()
                (self.dir / "plan.json").write_bytes(raw)
                self.assert_refused(1, finding)

    def test_blocked_plan_with_a_missing_dependency_is_refused(self):
        cands = candidates()
        cands[4]["dependencies"] = [{"kind": "required", "any_of": [{"id": "ex.absent", "version": "1.0.0"}], "reason": "synthetic"}]
        self.assertEqual(self.make_plan(cands), 3)
        self.assertEqual(json.loads((self.dir / "plan.json").read_bytes())["status"], "BLOCKED")
        self.assert_refused(1, "PLAN_SEAL_REQUIRED")

    def test_synthetic_catalogue_never_authorizes_requests(self):
        self.make_plan(qualification="synthetic")
        self.assert_refused(1, "ACQUIRE_CATALOGUE_SYNTHETIC")
        code, man, rep, _ = self.acquire(execute=False)  # it can still be checked, without any request
        self.assertEqual((code, man, self.net.calls, rep["status"]), (0, None, [], "SKIPPED"))

    def test_unlistable_local_folder_is_refused_before_any_request(self):
        self.make_plan()
        self.assert_refused(1, "ACQUIRE_LOCAL_INVALID", "--local", str(self.dir / "absent-folder"))

    def test_plan_for_a_target_needs_the_same_unchanged_target(self):
        mo2 = make_mo2(self.dir / "target", profiles={"Fresh": {"modlist": "# empty\r\n"}})
        self.make_plan(target=mo2)
        before = tree(mo2)
        self.assert_refused(1, "PLAN_SEAL_PROJECTION_MISMATCH")
        # S6a repair C1: the mismatch invalidated the seal, so even the right target is refused until a new seal exists
        code, man, _, _ = self.acquire("--target-mo2", str(mo2))
        self.assertEqual((code, man), (1, None))
        self.make_plan(target=mo2)
        code, man, _, _ = self.acquire("--target-mo2", str(mo2))
        self.assertEqual((code, man["status"]), (0, "COMPLETE"))
        self.assertEqual(tree(mo2), before)
        (mo2 / "mods" / "Other").mkdir()
        changed = tree(mo2)
        self.net.calls.clear()
        code, man, rep, text = self.acquire("--target-mo2", str(mo2), manifest="again.json", report="again-report.json")
        self.assertEqual((code, man, rep, self.net.calls), (1, None, None, []))
        self.assertIn("PLAN_SEAL_PROJECTION_MISMATCH:", text)
        self.assertEqual(tree(mo2), changed)

    # ------------------------------------------------------------ bytes that must not be accepted

    def test_wrong_bytes_oversize_and_truncation_never_become_acquired(self):
        self.make_plan()
        cases = [(ok(b"other bytes"), (), "HASH_MISMATCH", "ACQUIRE_HASH_MISMATCH", 1),
                 (lambda: Resp(body=BYTES["ex.web"], headers={"Content-Length": str(10 << 30)}), (), "OVERSIZE", "ACQUIRE_OVERSIZE", 1),
                 (lambda: Resp(body=b"x" * (2 << 20), length=False), ("--max-mib", "1"), "OVERSIZE", "ACQUIRE_OVERSIZE", 1),
                 (lambda: Resp(body=BYTES["ex.web"], headers={"Content-Length": str(len(BYTES["ex.web"]) + 100)}), (),
                  "NETWORK_FAILED", "ACQUIRE_TRUNCATED", 4),
                 (lambda: Resp(body=BYTES["ex.web"], fail_after=100), (), "NETWORK_FAILED", "ACQUIRE_NETWORK", 4)]
        for n, (answer, extra, state, finding, exit_code) in enumerate(cases):
            with self.subTest(finding=finding, n=n):
                responses = []
                self.net.routes[WEB_URL] = lambda a=answer: responses.append(a()) or responses[-1]
                code, man, rep, _ = self.acquire(*extra, cache=f"cache{n}", manifest=f"m{n}.json")
                web = self.item(man, "ex.web")
                self.assertEqual((code, web["state"], web["code"], man["status"], man["install_inputs"]),
                                 (exit_code, state, finding, "INCOMPLETE", []))
                self.assertFalse((self.dir / f"cache{n}" / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z").exists())
                self.assertEqual(list((self.dir / f"cache{n}" / "partial").iterdir()), [])
                self.assertEqual({i["state"] for i in man["items"] if i["id"] != "ex.web"}, {"ACQUIRED"})
                self.assertTrue(responses[0].closed)
                if n == 1:
                    self.assertEqual(responses[0].pos, 0)  # refused on the announced size, before reading
        self.net.routes[GH_API] = ok(release(assets=[{"name": "ex.gh-1.0.0.7z", "size": 1, "digest": "sha256:" + "a" * 64,
                                                      "browser_download_url": GH_URL["ex.gh"]}]))
        self.net.calls.clear()
        code, man, _, _ = self.acquire(cache="cache-digest", manifest="digest.json")
        self.assertEqual((code, self.item(man, "ex.gh")["code"], self.item(man, "ex.gh2")["code"]),
                         (1, "ACQUIRE_DIGEST_CONFLICT", "ACQUIRE_ASSET_MISSING"))
        self.assertNotIn(GH_URL["ex.gh"], self.net.urls())

    def test_existing_cache_bytes_are_kept_never_replaced(self):
        self.make_plan()
        cache = self.owned_cache()
        (cache / "archives" / SHA["ex.web"]).mkdir(parents=True)
        wrong = cache / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z"
        wrong.write_bytes(b"corrupt earlier bytes")
        (cache / "partial").mkdir()
        (cache / "partial" / "earlier.part").write_bytes(b"left by another run")
        code, man, rep, _ = self.acquire()
        web = self.item(man, "ex.web")
        self.assertEqual((code, web["state"], web["code"]), (1, "CACHE_CONFLICT", "ACQUIRE_CACHE_CONFLICT"))
        self.assertEqual(wrong.read_bytes(), b"corrupt earlier bytes")
        self.assertNotIn(WEB_URL, self.net.urls())
        self.assertEqual((cache / "partial" / "earlier.part").read_bytes(), b"left by another run")
        self.assertIn("ACQUIRE_STALE_PARTIAL", [f["code"] for f in rep["findings"]])
        wrong.unlink()
        (self.dir / "elsewhere.7z").write_bytes(BYTES["ex.web"])
        os.link(self.dir / "elsewhere.7z", wrong)  # right bytes, but another name can change them
        code, man, _, _ = self.acquire()
        self.assertEqual((code, self.item(man, "ex.web")["code"]), (1, "ACQUIRE_CACHE_UNSAFE"))
        self.assertEqual((self.dir / "elsewhere.7z").read_bytes(), BYTES["ex.web"])

    def test_unowned_or_foreign_cache_folders_are_refused(self):
        self.make_plan()
        (self.dir / "cache").mkdir()
        (self.dir / "cache" / "owner.txt").write_bytes(b"owner file")
        rep, _ = self.assert_refused_with_cache("ACQUIRE_CACHE_UNOWNED")
        self.assertEqual(sorted(p.name for p in (self.dir / "cache").iterdir()), ["owner.txt"])
        (self.dir / "cache" / "owner.txt").unlink()
        (self.dir / "cache" / modops.ACQ_CACHE_MARKER).write_bytes(b"something else")
        self.assert_refused_with_cache("ACQUIRE_CACHE_UNOWNED")
        (self.dir / "cache" / modops.ACQ_CACHE_MARKER).write_bytes(modops.ACQ_CACHE_ID)
        (self.dir / "cache" / "archives").write_bytes(b"a file where a folder belongs")
        self.assert_refused_with_cache("ACQUIRE_CACHE_UNSAFE")

    def assert_refused_with_cache(self, finding):
        self.net.calls.clear()
        code, man, rep, _ = self.acquire()
        self.assertEqual((code, man, self.net.calls, rep["findings"][0]["code"]), (1, None, [], finding))
        return rep, None

    def test_local_files_with_other_bytes_are_kept_and_not_used(self):
        self.make_plan()
        self.local.unlink()
        wrong = self.dir / "downloads" / "ex.local-1.0.0.7z"
        wrong.write_bytes(b"not the reviewed file")
        self.net.routes["https://files.example.org/releases/ex.local-1.0.0.7z"] = ok(b"also not the reviewed file")
        code, man, rep, _ = self.acquire(execute=False)
        self.assertEqual((code, rep["status"], man), (0, "SKIPPED", None))
        self.assertFalse((self.dir / "cache").exists())
        self.assertIn("LOCAL_HASH_MISMATCH", [f["code"] for f in rep["findings"]])
        code, man, rep, _ = self.acquire()
        self.assertEqual((code, self.item(man, "ex.local")["state"]), (1, "HASH_MISMATCH"))
        self.assertIn("LOCAL_HASH_MISMATCH", [f["code"] for f in rep["findings"]])
        self.assertEqual(wrong.read_bytes(), b"not the reviewed file")
        self.assertEqual(list((self.dir / "cache" / "partial").iterdir()), [])
        second = self.dir / "more"
        second.mkdir()
        (second / "EX.LOCAL-1.0.0.7z").write_bytes(BYTES["ex.local"])  # the right bytes in the next folder, other case
        code, man, _, _ = self.acquire("--local", str(self.dir / "downloads"), str(second), local=False)
        self.assertEqual((code, self.item(man, "ex.local")["origin"]), (0, "local"))
        self.assertEqual(wrong.read_bytes(), b"not the reviewed file")

    # ------------------------------------------------------------ network boundaries

    def test_redirects_are_bounded_checked_and_carry_no_credentials(self):
        self.make_plan()
        refused = [("https://loop.example.org/x.7z", "ACQUIRE_DESTINATION_PRIVATE"), ("https://127.0.0.1/x.7z", "ACQUIRE_DESTINATION_PRIVATE"),
                   ("https://[::1]/x.7z", "ACQUIRE_DESTINATION_PRIVATE"), ("https://mixed.example.org/x", "ACQUIRE_DESTINATION_PRIVATE"),
                   ("https://link.example.org/latest", "ACQUIRE_DESTINATION_PRIVATE"), ("https://mapped.example.org/x", "ACQUIRE_DESTINATION_PRIVATE"),
                   ("http://files.example.org/x.7z", "ACQUIRE_URL_UNSAFE"), ("https://files.example.org:8443/x", "ACQUIRE_URL_UNSAFE"),
                   ("https://user:pw@files.example.org/x", "ACQUIRE_URL_UNSAFE"), ("file:///C:/Windows/win.ini", "ACQUIRE_URL_UNSAFE"),
                   ("https://localhost/x", "ACQUIRE_URL_UNSAFE")]
        for n, (target, finding) in enumerate(refused):
            with self.subTest(target=target):
                self.net.routes[WEB_URL] = lambda t=target: Resp(302, headers={"Location": t})
                self.net.calls.clear()
                code, man, _, _ = self.acquire(cache=f"cache{n}", manifest=f"m{n}.json")
                self.assertEqual((code, self.item(man, "ex.web")["state"], self.item(man, "ex.web")["code"]), (1, "BLOCKED", finding))
                self.assertEqual(self.net.urls("files.example.org")[-1:], [WEB_URL])
                self.assertNotIn(target, self.net.urls())
        # headers given for the first URL never follow a redirect; a keyed API request refuses redirects outright
        self.net.routes["https://files.example.org/start"] = lambda: Resp(302, headers={"Location": "https://cdn.example.net/next"})
        self.net.routes["https://cdn.example.net/next"] = ok(b"x")
        self.net.calls.clear()
        resp, host = modops.acquire_get("https://files.example.org/start", {"apikey": KEY})
        self.assertEqual((host, [sorted(h) for _, h in self.net.calls]), ("cdn.example.net", [["User-Agent", "apikey"], ["User-Agent"]]))
        with self.assertRaises(modops._AcqStop) as ctx:
            modops.acquire_get("https://files.example.org/start", {"apikey": KEY}, redirects=False)
        self.assertEqual(ctx.exception.code, "ACQUIRE_REDIRECT_REFUSED")
        hop = [f"https://files.example.org/hop{i}" for i in range(7)]
        self.net.routes[WEB_URL] = lambda: Resp(302, headers={"Location": hop[0]})
        for i in range(6):
            self.net.routes[hop[i]] = (lambda nxt: lambda: Resp(302, headers={"Location": nxt}))(hop[i + 1])
        self.net.calls.clear()
        code, man, _, _ = self.acquire(cache="cache-hops", manifest="hops.json")
        self.assertEqual((code, self.item(man, "ex.web")["code"]), (1, "ACQUIRE_REDIRECTS"))
        self.assertEqual(len(self.net.urls("files.example.org")), 1 + modops.ACQ_REDIRECTS)
        # a Nexus link that points at a private address is never requested, and never gets the key
        self.net.routes[WEB_URL] = ok(BYTES["ex.web"])
        self.net.routes[NX_LINK] = ok(json.dumps([{"URI": "https://private.example.org/ex.lib.7z?md5=SIGNED"}]).encode())
        self.net.calls.clear()
        code, man, _, text = self.acquire(cache="cache-nx", manifest="nx.json")
        self.assertEqual((code, self.item(man, "ex.lib")["code"]), (1, "ACQUIRE_DESTINATION_PRIVATE"))
        self.assertNotIn("private.example.org", " ".join(self.net.urls()))
        self.assertNotIn("SIGNED", text + (self.dir / "nx.json").read_text(encoding="utf-8"))
        # a GitHub asset that does not download from github.com is refused before any request
        self.net.routes[GH_API] = ok(release(assets=[{"name": "ex.gh-1.0.0.7z", "size": 1, "browser_download_url": "https://files.example.org/ex.gh.7z"}]))
        code, man, _, _ = self.acquire(cache="cache-gh", manifest="gh.json")
        self.assertEqual(self.item(man, "ex.gh")["code"], "ACQUIRE_ASSET_URL")

    def test_locator_on_a_private_host_is_refused_before_any_request(self):
        self.make_plan(candidates(web_url="https://private.example.org/ex.web-1.0.0.7z"))
        code, man, _, _ = self.acquire()
        self.assertEqual((code, self.item(man, "ex.web")["code"]), (1, "ACQUIRE_DESTINATION_PRIVATE"))
        self.assertNotIn("private.example.org", " ".join(self.net.urls()))

    def test_destination_checks(self):
        with mock.patch.object(modops, "acquire_resolve", FakeNet().resolve):
            self.assertEqual(modops.acquire_destination("https://files.example.org/a.7z"), ("files.example.org", ["93.184.215.14"]))
            self.assertEqual(modops.acquire_destination("https://v6.example.org/a")[1], ["2606:4700::1111"])
            self.assertEqual(modops.acquire_destination("https://8.8.8.8/a")[1], ["8.8.8.8"])
            for url in ("https://10.1.2.3/a", "https://192.168.0.1/a", "https://169.254.169.254/a", "https://[fe80::1]/a",
                        "https://[::ffff:10.0.0.1]/a", "https://100.64.0.1/a", "https://0.0.0.0/a", "https://224.0.0.1/a",
                        "https://files.example.org/a b", "https://files.example.org/\u00e4", "https:///a", "https://unknown.example.org/a",
                        "https://files.example.org:443x/a"):
                with self.subTest(url=url):
                    with self.assertRaises(modops._AcqStop):
                        modops.acquire_destination(url)
        # the production transport connects only to the checked addresses (no second name lookup) and verifies the host
        connect = mock.Mock(side_effect=OSError("refused"))
        with mock.patch.object(modops.socket, "create_connection", connect), \
                mock.patch.object(modops.socket, "getaddrinfo", side_effect=AssertionError("second lookup")):
            with self.assertRaises(OSError):
                modops._acq_https("https://files.example.org/a.7z?x=1", {"User-Agent": "t"}, ["93.184.215.14", "93.184.215.15"], 5)
        self.assertEqual([c.args[0] for c in connect.call_args_list], [("93.184.215.14", 443), ("93.184.215.15", 443)])
        self.assertTrue(modops._AcqConnection("files.example.org", [], 5)._context.check_hostname)

    def test_rate_limits_defer_the_provider_without_a_retry_storm(self):
        self.make_plan()
        self.net.routes[GH_API] = lambda: Resp(403, headers={"X-RateLimit-Remaining": "0"})
        self.net.routes[NX_LINK] = lambda: Resp(429, headers={"Retry-After": "120"})
        code, man, rep, _ = self.acquire()
        self.assertEqual((code, rep["status"], man["status"]), (4, "DEFER", "INCOMPLETE"))
        # S6b: the first rate-limited answer is a global stop of the series: no provider, not only the limited one, is asked afterwards
        self.assertEqual({i["id"]: i["state"] for i in man["items"]},
                         {"ex.gh": "RATE_LIMITED", "ex.gh2": "NOT_ATTEMPTED", "ex.lib": "RATE_LIMITED", "ex.local": "ACQUIRED",
                          "ex.web": "RATE_LIMITED"})
        self.assertEqual(self.net.urls(), [GH_API])  # asked once, not again for the second asset, and nothing else is asked after it
        self.assertEqual(self.net.urls("download_link"), [])
        self.assertIn("rate limited this series", self.item(man, "ex.lib")["detail"])
        self.assertEqual(rep["acquisition_evidence"]["quota"][0]["headers"], {"X-RateLimit-Remaining": "0"})  # the quota evidence of the one limited answer is retained
        # a Nexus-only limit keeps its provider's retry-after and ends the archives after it the same way
        self.net.routes.update(routes())
        self.net.routes[NX_LINK] = lambda: Resp(429, headers={"Retry-After": "120"})
        self.net.calls.clear()
        code, man, _, _ = self.acquire(cache="cache-nx", manifest="nx-limited.json")
        self.assertEqual((code, self.item(man, "ex.lib")["state"], self.item(man, "ex.web")["state"]), (4, "RATE_LIMITED", "RATE_LIMITED"))
        self.assertIn("retry after 120 s", self.item(man, "ex.lib")["detail"])
        self.assertEqual(self.net.urls("download_link"), [NX_LINK])
        self.assertNotIn(WEB_URL, self.net.urls())
        self.net.routes.update(routes())
        self.net.calls.clear()
        code, man, _, _ = self.acquire()  # a new run with a new (ephemeral) ledger: only what is missing is requested
        self.assertEqual((code, man["status"]), (0, "COMPLETE"))
        self.assertIn(WEB_URL, self.net.urls())
        self.assertEqual(sorted({urllib.parse.urlsplit(u).hostname for u in self.net.urls()}),
                         ["api.github.com", "api.nexusmods.com", "cdn.example.net", "cdn2.example.net", "files.example.org", "github.com", "objects.example.net"])

    def test_disk_space_timeouts_and_deadline_remove_only_own_partials(self):
        self.make_plan()
        cache = self.owned_cache()
        (cache / "partial").mkdir()
        (cache / "partial" / "earlier.part").write_bytes(b"kept")
        with mock.patch.object(modops, "_acq_free", return_value=1):
            code, man, _, _ = self.acquire()
        self.assertEqual((code, {i["state"] for i in man["items"]}), (1, {"INSUFFICIENT_SPACE"}))
        self.assertEqual(sorted(p.name for p in (cache / "partial").iterdir()), ["earlier.part"])
        self.assertEqual(self.net.urls("objects.example.net") + self.net.urls("cdn2") + self.net.urls("files.example.org"),
                         [GH_BLOB["ex.gh"], GH_BLOB["ex.gh2"], NX_CDN2, WEB_URL])  # answered, then refused before any byte was kept
        clock = iter(range(0, 10 ** 9, 1000))
        with mock.patch.object(modops, "_acq_now", lambda: next(clock)):
            code, man, _, _ = self.acquire("--deadline-s", "5", manifest="deadline.json")
        self.assertEqual({i["id"]: i["code"] for i in man["items"]},
                         {"ex.gh": "ACQUIRE_DEADLINE", "ex.gh2": "ACQUIRE_DEADLINE", "ex.lib": "ACQUIRE_DEADLINE",
                          "ex.local": "ACQUIRED", "ex.web": "ACQUIRE_DEADLINE"})
        self.assertEqual(code, 4)
        self.assertEqual(sorted(p.name for p in (cache / "partial").iterdir()), ["earlier.part"])

    # ------------------------------------------------------------ destinations and the report finalizer

    def test_protected_paths_are_never_written_even_for_malformed_input(self):
        mo2 = make_mo2(self.dir / "target", profiles={"Fresh": {"modlist": "# keep\r\n"}})
        self.make_plan(target=mo2)
        cache = self.owned_cache()
        (cache / "note.json").write_bytes(b"cache file")
        (self.dir / "other.txt").write_bytes(b"owner file")
        os.link(self.dir / "other.txt", self.dir / "linked.json")
        good = (self.dir / "plan.json").read_bytes()
        target = ["--target-mo2", str(mo2)]
        cases = [({"report": "plan.json"}, "--report is the same file as --plan"),
                 ({"report": "c.json"}, "--report is the same file as --candidates"),
                 ({"report": "cache/note.json"}, "--report must not be inside --cache"),
                 ({"report": "target/MO2/profiles/Fresh/modlist.txt"}, "--report must not be inside the target MO2 instance"),
                 ({"manifest": "target/MO2/acquisition.json"}, "--manifest must not be inside the target MO2 instance"),
                 ({"manifest": "cache/note.json"}, "--manifest must not be inside --cache"),
                 ({"manifest": "acq-report.json"}, "--report is the same file as --manifest"),
                 ({"manifest": "linked.json"}, "has 2 hard links"), ({"report": "linked.json"}, "has 2 hard links"),
                 ({"cache": "target/MO2/cache"}, "--cache overlaps the target MO2 instance"),
                 ({"cache": "downloads"}, "--cache overlaps a --local folder"),
                 ({"cache": "."}, "--report must not be inside --cache"), ({"cache": "c.json"}, "--cache is a link, a reparse point or not a folder")]
        report = self.dir / "acq-report.json"
        for invalid in (False, True):
            (self.dir / "plan.json").write_bytes(b'{"schema": ' if invalid else good)
            for over, why in cases:
                with self.subTest(invalid=invalid, over=over):
                    report.unlink(missing_ok=True)
                    invalidation = (self.seal.root / "invalidation.json").relative_to(self.dir.resolve()).as_posix()
                    ignored = {"acq-report.json", invalidation} if invalid else {"acq-report.json"}
                    snapshot = [p for p in tree(self.dir) if p[0] not in ignored]
                    kwargs = {"report": over.get("report", "acq-report.json"), "manifest": over.get("manifest", "acquisition.json"),
                              "cache": over.get("cache", "cache")}
                    self.net.calls.clear()
                    code, _, rep, text = self.acquire(*target, **kwargs)
                    self.assertEqual(code, 1)
                    self.assertIn(why, text)
                    self.assertEqual(self.net.calls, [])
                    # Only valid seals may publish ordinary reports; drift may add the owned invalidation record.
                    self.assertEqual([p for p in tree(self.dir) if p[0] not in ignored], snapshot)
                    report_refused = invalid or "report" in over or kwargs["manifest"] == "acq-report.json" or kwargs["cache"] == "."
                    self.assertEqual(report.exists(), not report_refused)
                    if not report_refused:
                        self.assertEqual((rep["status"], rep["findings"][0]["severity"], rep["outputs"]), ("FAIL", "error", {}))
        # Malformed input never authorizes a report, even at a safe destination.
        before = tree(self.dir)
        code, man, rep, text = self.acquire(*target)
        self.assertEqual((code, man, rep), (1, None, None))
        self.assertIn("PLAN_INPUT_INVALID:", text)
        self.assertEqual(tree(self.dir), before)
        self.assertEqual((self.dir / "plan.json").read_bytes(), b'{"schema": ')

    @unittest.skipUnless(os.name == "nt", "Windows path spellings")
    def test_namespace_spellings_are_refused_before_any_write(self):
        self.make_plan()
        before = tree(self.dir)
        for label in ("cache", "manifest", "report"):
            with self.subTest(label=label):
                spelled = "\\\\?\\" + str(self.dir / {"cache": "cache", "manifest": "m.json", "report": "r2.json"}[label])
                argv = ["--report", spelled if label == "report" else str(self.dir / "rep.json"), "acquire-new-modlist",
                        "--plan", str(self.dir / "plan.json"), "--candidates", str(self.dir / "c.json"), "--request", str(self.dir / "r.json"),
                        "--hardware", str(self.dir / "h.json"), "--cache", spelled if label == "cache" else str(self.dir / "cache"),
                        "--manifest", spelled if label == "manifest" else str(self.dir / "m.json"), "--execute", *self.seal.argv]
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(run(argv), 1)
                self.assertIn(f"--{label} uses a Windows device or extended-length namespace prefix", err.getvalue())
                self.assertEqual([p for p in tree(self.dir) if p[0] != "rep.json"], before)
                self.assertEqual(self.net.calls, [])

    # ------------------------------------------------------------ the retrieval contract of the candidates

    def test_retrieval_contract_is_strict(self):
        def invalid(over, why, extra=None):
            c = candidates()
            c[4]["source"]["retrieval"] = over
            if extra:
                c[4]["source"].update(extra)
            with self.assertRaises(modops.ModopsError) as ctx:
                modops.plan_candidates(catalogue(c))
            self.assertIn(why, str(ctx.exception))
        invalid({"route": "torrent"}, "must be one of")
        invalid({"route": "manual", "url": WEB_URL}, "unknown field(s) 'url'")
        invalid({"route": "https", "url": "http://files.example.org/a.7z"}, "https")
        invalid({"route": "https", "url": "https://93.184.215.14/a.7z"}, "DNS host")
        invalid({"route": "https", "url": "https://files.example.org:443/a.7z"}, "default port")
        invalid({"route": "https", "url": "https://files.example.org/a.7z#x"}, "fragment")
        invalid({"route": "https", "url": "https://files.example.org/a.7z?token=1"}, "signed")
        invalid({"route": "https", "url": "https://localhost/a.7z"}, "DNS host")
        invalid({"route": "github-release", "repo": "owner", "tag": "v1"}, "repo")
        invalid({"route": "github-release", "repo": "owner/..", "tag": "v1"}, "repo")
        invalid({"route": "github-release", "repo": "owner/name", "tag": "../v1"}, "tag")
        invalid({"route": "nexus", "game": "skyrimspecialedition", "mod_id": 100, "file_id": 1002}, "source.file_id must be the Nexus file id")
        invalid({"route": "nexus", "game": "skyrimspecialedition", "mod_id": 0, "file_id": 1001}, "mod_id", {"file_id": "1001"})
        invalid({"route": "nexus", "game": "Skyrim SE", "mod_id": 1, "file_id": 1001}, "game", {"file_id": "1001"})
        twin = candidates()
        twin[4]["source"]["retrieval"] = twin[2]["source"]["retrieval"]
        twin[4]["source"]["file_id"] = "1001"
        with self.assertRaisesRegex(modops.ModopsError, "retrieval locator is also used by ex.lib"):
            modops.plan_candidates(catalogue(twin))
        plain = cand("ex.plain", ["x"])  # no retrieval: a manual route in the plan
        _, by_id = modops.plan_candidates(catalogue([plain]))
        p = modops.plan_new_modlist({"qualification": "owner-reviewed", "id": "t", "reviewed_on": "2026-09-29"}, by_id,
                                    modops.plan_request(request(["x"])), modops.plan_hardware(hardware()), {})
        self.assertEqual(p["acquisition"][0]["retrieval"], {"route": "manual"})

    # ------------------------------------------------------------ repairs of the independent review (2026-09-29)

    def test_outputs_inside_a_local_folder_are_refused_even_for_a_malformed_plan(self):
        # review 1: --report at the archive of a read-only --local folder replaced the verified archive
        self.make_plan()
        good = (self.dir / "plan.json").read_bytes()
        target = "downloads/ex.local-1.0.0 (1).7z"
        for invalid in (False, True):
            (self.dir / "plan.json").write_bytes(b'{"schema": ' if invalid else good)
            for execute, over, why in ((False, {"report": target}, "--report must not be inside a --local folder"),
                                       (True, {"report": target}, "--report must not be inside a --local folder"),
                                       (True, {"report": "downloads/new-report.json"}, "--report must not be inside a --local folder"),
                                       (True, {"manifest": target}, "--manifest must not be inside a --local folder")):
                with self.subTest(invalid=invalid, execute=execute, over=over):
                    (self.dir / "acq-report.json").unlink(missing_ok=True)
                    invalidation = (self.seal.root / "invalidation.json").relative_to(self.dir.resolve()).as_posix()
                    ignored = {"acq-report.json", invalidation} if invalid else {"acq-report.json"}
                    before = [p for p in tree(self.dir) if p[0] not in ignored]
                    self.net.calls.clear()
                    code, _, rep, text = self.acquire(execute=execute, **over)
                    self.assertEqual(code, 1)
                    self.assertIn(why, text)
                    self.assertEqual((self.net.calls, self.local.read_bytes()), ([], BYTES["ex.local"]))
                    self.assertEqual([p for p in tree(self.dir) if p[0] not in ignored], before)
                    self.assertFalse((self.dir / "downloads" / "new-report.json").exists())
                    if invalid:
                        self.assertIsNone(rep)
                    elif "manifest" in over:
                        self.assertEqual((rep["status"], rep["findings"][0]["code"]), ("FAIL", "ACQUIRE_OUTPUT_UNSAFE"))

    @unittest.skipUnless(os.name == "nt", "Windows namespace comparisons")
    def test_configured_and_discovered_roots_join_the_namespace_check(self):
        # review 2: the configured MO2 on a local drive, every explicit path through a UNC share, --report at the UNC alias
        # of its profile's modlist.txt. No SMB/account access: UNC paths resolve to themselves, as in the planner's test.
        mo2 = make_mo2(self.dir / "configured", profiles={"Fresh": {"modlist": "# preserve\r\n"}})
        before = tree(mo2)

        def unc(path):
            text = str(path)
            return "\\\\localhost\\" + text[0] + "$" + text[2:]
        resolve, lstat = Path.resolve, os.lstat

        def resolved(path, *args, **kwargs):
            return path if path.drive.startswith("\\\\") else resolve(path, *args, **kwargs)

        def offline_lstat(path, *args, **kwargs):  # even a regressed guard must not reach SMB through a UNC path
            if str(path).startswith("\\\\"):
                raise FileNotFoundError(path)
            return lstat(path, *args, **kwargs)
        argv = ["--report", unc(mo2 / "profiles" / "Fresh" / "modlist.txt"), "acquire-new-modlist", "--plan", unc(self.dir / "plan.json"),
                "--candidates", unc(self.dir / "c.json"), "--request", unc(self.dir / "r.json"), "--hardware", unc(self.dir / "h.json"),
                "--cache", unc(self.dir / "cache"), "--manifest", unc(self.dir / "acquisition.json"),
                # S6a: a syntactically complete but deliberately unverified seal lets
                # namespace validation reject before any S5 proof or input reader.
                "--sealed-root", unc(self.dir / "synthetic-seal"), "--seal-sha256", "0" * 64, "--execute"]
        game = self.dir / "game" / "Skyrim Special Edition"
        for label, patches in (("the configured MO2 instance", {"DEFAULT_MO2": str(mo2), "GAME_DATA": None}),
                               ("the configured game folder", {"DEFAULT_MO2": None, "GAME_DATA": str(game / "Data")})):
            with self.subTest(label=label), contextlib.ExitStack() as stack:
                for name, value in patches.items():
                    stack.enter_context(mock.patch.object(modops, name, value))
                stack.enter_context(mock.patch.object(Path, "resolve", resolved))
                stack.enter_context(mock.patch.object(modops.os, "lstat", offline_lstat))
                writer = stack.enter_context(mock.patch.object(modops, "plan_write"))
                reader = stack.enter_context(mock.patch.object(modops, "plan_input", side_effect=modops.ModopsError("PLAN_INPUT_INVALID", "x")))
                stack.enter_context(mock.patch.object(modops, "_plan_file_id", return_value=None))
                stack.enter_context(mock.patch.object(modops, "_plan_dest_problem", return_value=None))
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(run(argv), 1)
                self.assertIn(f"{label} is in another namespace", err.getvalue())
                writer.assert_not_called()
                reader.assert_not_called()  # refused before any input is read, so a valid or malformed plan is the same
                self.assertEqual((tree(mo2), self.net.calls), (before, []))
        # the target's discovered game folder takes part as well
        with mock.patch.object(modops, "DEFAULT_MO2", None), mock.patch.object(modops, "GAME_DATA", None), \
                mock.patch.object(Path, "resolve", resolved), mock.patch.object(modops, "mo2_game_dir", return_value=game), \
                mock.patch.object(modops.os, "lstat", offline_lstat), \
                mock.patch.object(modops, "_plan_file_id", return_value=None), \
                mock.patch.object(modops, "_plan_dest_problem", return_value=None):
            import argparse
            ns = argparse.Namespace(report=unc(self.dir / "r.json"), manifest=unc(self.dir / "m.json"), cache=unc(self.dir / "cache"),
                                    target_mo2=unc(mo2), plan=unc(self.dir / "plan.json"), candidates=unc(self.dir / "c.json"),
                                    request=unc(self.dir / "r.json"), hardware=unc(self.dir / "h.json"), local=[],
                                    max_mib=1, deadline_s=1, min_free_mib=0,
                                    sealed_root=unc(self.dir / "synthetic-seal"), seal_sha256="0" * 64)
            with self.assertRaisesRegex(modops.ModopsError, "the target's game folder is in another namespace"):
                modops.acquire_destinations(ns)
            self.assertFalse(hasattr(ns, "write_report") or hasattr(ns, "write_manifest"))
        # one local namespace with the configured MO2 still passes
        self.make_plan()
        with mock.patch.object(modops, "DEFAULT_MO2", str(mo2)):
            code, _, rep, text = self.acquire(execute=False)
        self.assertEqual((code, rep["status"]), (0, "SKIPPED"), text)

    def test_site_local_reserved_and_embedded_ipv6_are_not_public(self):
        # review 3: ipaddress.is_global alone accepts fec0::1
        for text in ("fec0::1", "feff::1", "fec0:1:2:3::4", "4000::1", "e000::1", "fe00::1", "5f00::1", "100::1", "::1.2.3.4",
                     "::ffff:0:a00:1", "64:ff9b::a00:1", "64:ff9b::7f00:1", "64:ff9b:1::1", "2001:db8::1", "2002:a00:1::1",
                     "2001:0:4136:e378:8000:63bf:f5ff:fffe", "::ffff:192.168.0.1", "::", "ff02::1", "fe80::1%12", "240.0.0.1",
                     "100.64.0.1", "0.0.0.0", "64:ff9b::808:808", "not an address"):
            with self.subTest(text=text):
                self.assertFalse(modops._acq_public(text))
        for text in ("2606:4700::1111", "2620:4f:8000::1", "8.8.8.8", "93.184.215.14"):
            with self.subTest(text=text):
                self.assertTrue(modops._acq_public(text))
        for url in ("https://site6.example.org/a", "https://reserved6.example.org/a", "https://nat64.example.org/a",
                    "https://[fec0::1]/a", "https://[4000::1]/a", "https://[64:ff9b::a00:1]/a"):
            with self.subTest(url=url):
                with self.assertRaises(modops._AcqStop) as ctx:
                    modops.acquire_destination(url)
                self.assertEqual(ctx.exception.code, "ACQUIRE_DESTINATION_PRIVATE")
        self.make_plan()
        self.net.routes[WEB_URL] = lambda: Resp(302, headers={"Location": "https://site6.example.org/x.7z"})
        code, man, _, _ = self.acquire()
        self.assertEqual((code, self.item(man, "ex.web")["code"]), (1, "ACQUIRE_DESTINATION_PRIVATE"))
        self.assertNotIn("site6.example.org", " ".join(self.net.urls()))

    # production transport: http.client parses status line, headers, chunk framing and trailers from an offline Peer

    def production(self, peers, clock=None):
        """Route requests through the production _acq_https; socket.create_connection hands out the Peer of the checked
        address, and only the TLS layer is replaced (no certificates offline). Returns the connect and TLS records."""
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        if clock is not None:
            stack.enter_context(mock.patch.object(modops, "_acq_now", clock))
        connects, tls = [], []

        def connect(address, timeout):
            connects.append((address, timeout, clock.t if clock else None))
            peer = peers[address[0]]
            if isinstance(peer, BaseException):
                if clock is not None:
                    clock.t += timeout
                raise peer
            return peer
        stack.enter_context(mock.patch.object(modops.socket, "create_connection", connect))
        stack.enter_context(mock.patch.object(modops, "acquire_tls", lambda ctx, sock, host: tls.append(
            (host, ctx.check_hostname, sock.timeout)) or sock))
        return connects, tls

    def test_slow_headers_end_at_the_wall_clock_deadline(self):
        # review 4: headers trickled below the idle timeout were outside every deadline
        clock = Clock()

        def trickle():
            yield 0, b"HTTP/1.1 200 OK\r\nX-Pad: "
            while True:
                yield 10, b"a"  # 10 s per byte, far inside the 60 s idle timeout; 65536 bytes would take 7.6 days
        peer = Peer(clock, trickle())
        connects, tls = self.production({"93.184.215.14": peer}, clock)
        with mock.patch.object(modops, "acquire_transport", modops._acq_https):
            with self.assertRaises(modops._AcqStop) as ctx:
                modops.acquire_get(WEB_URL, budget=modops._AcqBudget(30, "test"))
        self.assertEqual((ctx.exception.code, ctx.exception.status), ("ACQUIRE_DEADLINE", "DEFER"))
        self.assertLessEqual(clock.t, 30)
        self.assertTrue(peer.within(30) and peer.closed)
        self.assertEqual(peer.sent.count(b"GET "), 1)  # one request, no retry after the deadline
        self.assertEqual([t[:2] for t in tls], [("files.example.org", True)])  # hostname-checked TLS for the checked host
        self.assertLessEqual(tls[0][2], 30)  # the handshake got the time left, not more
        self.assertEqual([c[0] for c in connects], [("93.184.215.14", 443)])

    def test_connect_and_redirects_share_one_budget(self):
        clock = Clock()
        slow = socket.timeout("timed out")
        connects, _ = self.production({"151.101.1.1": slow, "151.101.2.2": slow, "93.184.215.14": slow}, clock)
        with mock.patch.object(modops, "acquire_transport", modops._acq_https), \
                mock.patch.dict(DNS, {"files.example.org": ["93.184.215.14", "151.101.1.1", "151.101.2.2"]}):
            with self.assertRaises(modops._AcqStop) as ctx:
                modops.acquire_get(WEB_URL, budget=modops._AcqBudget(45, "test"))
        self.assertEqual(ctx.exception.code, "ACQUIRE_DEADLINE")
        # the first address gets the 45 s left (below the 60 s idle cap); no later address is tried once it ran out
        self.assertEqual([(c[0][0], c[1]) for c in connects], [("93.184.215.14", 45)])
        self.assertLessEqual(clock.t, 45)
        # a redirect chain: the second hop only gets what the first left
        clock2 = Clock()
        first = Peer(clock2, [(20, b"HTTP/1.1 302 Found\r\nLocation: https://cdn.example.net/next\r\nContent-Length: 0\r\n\r\n")])
        second = Peer(clock2, [(0, b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n"), (50, b"hello")])
        self.production({"93.184.215.14": first, "151.101.2.2": second}, clock2)
        with mock.patch.object(modops, "acquire_transport", modops._acq_https):
            resp, host = modops.acquire_get(WEB_URL, budget=modops._AcqBudget(30, "test"))
            self.assertEqual((resp.status, host), (200, "cdn.example.net"))
            with self.assertRaises(TimeoutError):
                resp.read(5)
            resp.close()
        self.assertLessEqual(clock2.t, 30)
        self.assertTrue(first.closed and second.closed and first.within(30) and second.within(30))

    def test_slow_chunk_trailers_end_at_the_deadline_and_clean_up(self):
        # review 4: read1 reads chunk-size lines and trailers in a loop; a trickled trailer never ended
        self.make_plan()
        clock = Clock()
        peer = Peer(clock, chunked(BYTES["ex.web"], trailer_delay=5))
        self.production({"93.184.215.14": peer}, clock)
        fake = self.net.transport
        with mock.patch.object(modops, "acquire_transport", lambda url, *a: (modops._acq_https if url == WEB_URL else fake)(url, *a)):
            code, man, _, _ = self.acquire("--deadline-s", "30")
        web = self.item(man, "ex.web")
        self.assertEqual((code, web["state"], web["code"], web["status"]), (4, "NETWORK_FAILED", "ACQUIRE_DEADLINE", "DEFER"))
        self.assertLessEqual(clock.t, 30)
        self.assertTrue(peer.closed and peer.within(30))
        self.assertEqual(list((self.dir / "cache" / "partial").iterdir()), [])
        self.assertFalse((self.dir / "cache" / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z").exists())
        self.assertEqual({i["state"] for i in man["items"] if i["id"] != "ex.web"}, {"ACQUIRED"})

    def test_production_parsing_accepts_chunked_and_closing_answers(self):
        self.make_plan()
        for n, script in enumerate((list(chunked(BYTES["ex.web"])),
                                    [(0, b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(BYTES["ex.web"])),
                                     (3, BYTES["ex.web"][:700]), (3, BYTES["ex.web"][700:])])):
            with self.subTest(n=n):
                clock = Clock()
                peer = Peer(clock, script)
                self.production({"93.184.215.14": peer}, clock)
                fake = self.net.transport
                with mock.patch.object(modops, "acquire_transport", lambda url, *a: (modops._acq_https if url == WEB_URL else fake)(url, *a)):
                    code, man, _, text = self.acquire(cache=f"cache{n}", manifest=f"m{n}.json")
                self.assertEqual((code, self.item(man, "ex.web")["state"]), (0, "ACQUIRED"), text)
                self.assertEqual((self.dir / f"cache{n}" / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z").read_bytes(), BYTES["ex.web"])
                self.assertTrue(peer.closed)
                self.assertTrue(peer.sent.startswith(b"GET /releases/ex.web-1.0.0.7z HTTP/1.1\r\n"))
                self.assertIn(b"Host: files.example.org\r\n", peer.sent)

    def test_an_interrupt_mid_body_closes_the_socket_and_removes_the_partial(self):
        self.make_plan()
        clock = Clock()
        body = BYTES["ex.web"]
        peer = Peer(clock, [(0, b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body[:100]), (1, KeyboardInterrupt())])
        self.production({"93.184.215.14": peer}, clock)
        fake = self.net.transport
        with mock.patch.object(modops, "acquire_transport", lambda url, *a: (modops._acq_https if url == WEB_URL else fake)(url, *a)):
            with self.assertRaises(KeyboardInterrupt):
                self.acquire()
        self.assertTrue(peer.closed)
        self.assertEqual(list((self.dir / "cache" / "partial").iterdir()), [])
        rep = json.loads((self.dir / "acq-report.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["status"], rep["findings"][-1]["code"]), ("FAIL", "INTERRUPTED"))
        self.assertIsNone(self.json_or_none(self.dir / "acquisition.json"))

    def test_real_tls_handshake_with_a_silent_peer_ends_at_the_deadline(self):
        # the unreplaced TLS layer on a local socket pair: the peer never answers the ClientHello
        client, server = socket.socketpair()
        self.addCleanup(server.close)
        self.addCleanup(client.close)
        with mock.patch.object(modops, "acquire_transport", modops._acq_https), \
                mock.patch.object(modops.socket, "create_connection", lambda address, timeout: client):
            start = time.monotonic()
            with self.assertRaises(modops._AcqStop) as ctx:
                modops.acquire_get(WEB_URL, budget=modops._AcqBudget(0.5, "test"))
            elapsed = time.monotonic() - start
        self.assertEqual(ctx.exception.code, "ACQUIRE_DEADLINE")
        self.assertLess(elapsed, 5)
        server.settimeout(5)
        hello = server.recv(65536)
        self.assertEqual(hello[:1], b"\x16")  # a TLS handshake record
        self.assertIn(b"files.example.org", hello)  # SNI for the checked host
        while server.recv(65536):  # the client side was closed: EOF, not a hang until the 5 s timeout
            pass

    def test_a_hanging_name_lookup_ends_at_the_deadline_without_a_late_request(self):
        release = threading.Event()
        asked = []

        def hanging(host, port):
            asked.append(host)
            release.wait(30)
            return ["93.184.215.14"]
        self.addCleanup(release.set)
        before = threading.active_count()
        with mock.patch.object(modops, "acquire_resolve", hanging):
            for n in range(2):  # the second lookup waits for the first thread within its own budget; no second thread
                start = time.monotonic()
                with self.assertRaises(modops._AcqStop) as ctx:
                    modops.acquire_get(WEB_URL, budget=modops._AcqBudget(0.3, "test"))
                self.assertEqual((ctx.exception.code, ctx.exception.status), ("ACQUIRE_DEADLINE", "DEFER"))
                self.assertLess(time.monotonic() - start, 5)
            self.assertEqual((asked, threading.active_count()), (["files.example.org"], before + 1))
            release.set()
            modops._ACQ_LOOKUP[0].join(5)
            self.assertFalse(modops._ACQ_LOOKUP[0].is_alive())
        self.assertEqual((threading.active_count(), self.net.calls), (before, []))  # no leak, no late request
        resp, _ = modops.acquire_get(WEB_URL)  # the next lookup works again
        resp.close()

    def big_plan(self):
        big = {"ex.web": b"w" * (2 << 20), "ex.local": b"l" * (2 << 20)}
        cands = candidates()
        for c in cands:
            if c["id"] in big:
                c["source"]["sha256"] = hashlib.sha256(big[c["id"]]).hexdigest()
        self.make_plan(cands)
        self.local.write_bytes(big["ex.local"])
        self.net.routes[WEB_URL] = lambda: Resp(body=big["ex.web"], length=False)  # unknown length, like chunked
        return big, {cid: hashlib.sha256(b).hexdigest() for cid, b in big.items()}

    def disk(self, cache, initial, peaks=None):
        """A simulated drive: free space is initial minus the bytes under the cache (flushed writes included). peaks
        collects, per archive SHA256, the largest partial file seen at any measurement, and "used" the most bytes used."""
        def free(path):
            files = [p for p in (self.dir / cache).rglob("*") if p.is_file()]
            used = sum(p.stat().st_size for p in files)
            if peaks is not None:
                peaks["used"] = max(peaks.get("used", 0), used)
                for p in files:
                    if p.parent.name == "partial":
                        key = p.name.split(".")[0]
                        peaks[key] = max(peaks.get(key, 0), p.stat().st_size)
            return initial - used
        return mock.patch.object(modops, "_acq_free", free)

    def test_small_unknown_length_and_local_writes_keep_the_reserve(self):
        # review 5: reserve + 1 MiB free, a matching 2 MiB archive completed below the reserve (next check at 64 MiB)
        big, sha = self.big_plan()
        reserve = 2 << 20
        for room in (1 << 20, 3 << 19):  # 1 MiB and 1.5 MiB above the reserve; each archive is 2 MiB
            with self.subTest(room=room):
                peaks, cache = {}, f"tight{room}"
                with self.disk(cache, reserve + room, peaks):
                    code, man, _, _ = self.acquire("--min-free-mib", "2", cache=cache, manifest=f"{cache}.json")
                self.assertEqual(code, 1)
                for cid in ("ex.web", "ex.local"):
                    self.assertEqual((self.item(man, cid)["state"], self.item(man, cid)["code"]),
                                     ("INSUFFICIENT_SPACE", "ACQUIRE_DISK_SPACE"))
                    folder = self.dir / cache / "archives" / sha[cid]
                    self.assertFalse(folder.exists() and any(folder.iterdir()))
                self.assertEqual(list((self.dir / cache / "partial").iterdir()), [])
                self.assertEqual(self.local.read_bytes(), big["ex.local"])
                self.assertLessEqual(peaks["used"], room)  # the drive never went below the reserve
                self.assertEqual(peaks.get(sha["ex.local"], 0), 0)  # the known local size is refused before any byte
                self.assertLessEqual(peaks.get(sha["ex.web"], 0), room)  # an unknown length stops at the room left
        # enough room: transfers smaller than the 64 MiB check interval complete, and the drive keeps the reserve
        with self.disk("roomy", reserve + (5 << 20)):
            code, man, _, text = self.acquire("--min-free-mib", "2", cache="roomy", manifest="roomy.json")
            left = modops._acq_free(self.dir / "roomy")
        self.assertEqual((code, man["status"]), (0, "COMPLETE"), text)
        self.assertGreaterEqual(left, reserve)
        for cid in big:
            self.assertEqual((self.dir / "roomy" / "archives" / sha[cid] / f"{cid}-1.0.0.7z").read_bytes(), big[cid])

    def test_cached_archives_over_the_size_limit_are_not_hashed_or_used(self):
        # review 6: a 2 MiB cache hit was hashed and accepted under --max-mib 1
        big, sha = self.big_plan()
        code, man, _, _ = self.acquire()
        self.assertEqual((code, man["status"]), (0, "COMPLETE"))
        cached = self.dir / "cache" / "archives" / sha["ex.web"] / "ex.web-1.0.0.7z"
        hashed = []
        real = modops.sha256_file
        self.net.calls.clear()
        with mock.patch.object(modops, "sha256_file", lambda p: hashed.append(Path(p).name) or real(p)):
            code, man, _, _ = self.acquire("--max-mib", "1", local=False, manifest="small.json")
        self.assertEqual((code, man["status"], man["install_inputs"]), (1, "INCOMPLETE", []))
        for cid in big:
            self.assertEqual((self.item(man, cid)["state"], self.item(man, cid)["code"]), ("OVERSIZE", "ACQUIRE_OVERSIZE"))
            self.assertNotIn(f"{cid}-1.0.0.7z", hashed)
        self.assertEqual((cached.read_bytes(), self.net.urls(WEB_URL)), (big["ex.web"], []))

    def test_truncated_api_answers_never_authorize_a_further_request(self):
        # review 7: {"is_premium":true} with a larger Content-Length, then EOF, was accepted and links were requested
        self.make_plan()
        body = b'{"is_premium":true}'
        for n, (url, later) in enumerate(((VALIDATE, [NX_FILE, NX_LINK]), (NX_FILE, [NX_LINK]), (NX_LINK, [NX_CDN]),
                                          (GH_API, list(GH_URL.values())))):
            with self.subTest(url=url):
                self.net.routes = routes()
                payload = body if url == VALIDATE else self.net.routes[url]().body
                self.net.routes[url] = lambda p=payload: Resp(body=p, headers={"Content-Length": str(len(p) + 50)})
                self.net.calls.clear()
                code, man, _, _ = self.acquire(cache=f"cache{n}", manifest=f"m{n}.json")
                cid = "ex.gh" if url == GH_API else "ex.lib"
                self.assertEqual((code, self.item(man, cid)["state"], self.item(man, cid)["code"], self.item(man, cid)["status"]),
                                 (4, "NETWORK_FAILED", "ACQUIRE_TRUNCATED", "DEFER"))
                for u in later:
                    self.assertNotIn(u, self.net.urls())
        self.net.routes = routes()
        self.net.routes[VALIDATE] = lambda: Resp(body=body, headers={"Content-Length": "19, 19"})
        self.net.calls.clear()
        code, man, _, _ = self.acquire(cache="cache-len", manifest="len.json")
        self.assertEqual((code, self.item(man, "ex.lib")["state"]), (3, "ENTITLEMENT_REQUIRED"))
        self.assertIn("unreadable length", self.item(man, "ex.lib")["detail"])
        self.assertNotIn(NX_LINK, self.net.urls())
        # the same through production parsing: http.client itself returns EOF without an error for the missing bytes
        clock = Clock()
        peer = Peer(clock, [(0, b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n" + body)])
        self.production({"104.18.1.1": peer}, clock)
        with mock.patch.object(modops, "acquire_transport", modops._acq_https):
            with self.assertRaises(modops._AcqStop) as ctx:
                modops.nexus_entitlement(KEY, modops._AcqBudget(30, "test"))
        self.assertEqual((ctx.exception.code, ctx.exception.halt), ("ACQUIRE_TRUNCATED", True))
        self.assertTrue(peer.closed)

    def test_exhausted_rate_limit_on_the_account_check_defers_all_of_nexus(self):
        # review 8: 403 with X-RateLimit-Remaining: 0 from users/validate.json became ENTITLEMENT_REQUIRED (exit 3)
        cands = candidates()
        second = cand("ex.lib2", ["framework2"])
        lib2 = b"synthetic archive ex.lib2\n" * 64
        second["source"].update(sha256=hashlib.sha256(lib2).hexdigest(), file_id="1002",
                                retrieval={"route": "nexus", "game": "skyrimspecialedition", "mod_id": 100, "file_id": 1002})
        self.make_plan(cands + [second], request(REQUIRED + ["framework2"]))
        for n, header in enumerate(("X-RateLimit-Remaining", "X-RL-Hourly-Remaining", "X-RL-Daily-Remaining")):
            with self.subTest(header=header):
                self.net.routes[VALIDATE] = lambda h=header: Resp(403, headers={h: "0"})
                self.net.calls.clear()
                code, man, rep, _ = self.acquire(cache=f"cache{n}", manifest=f"m{n}.json")
                self.assertEqual((code, rep["status"]), (4, "DEFER"))
                self.assertEqual((self.item(man, "ex.lib")["state"], self.item(man, "ex.lib")["code"]), ("RATE_LIMITED", "ACQUIRE_RATE_LIMITED"))
                self.assertEqual((self.item(man, "ex.lib2")["state"], self.item(man, "ex.lib2")["status"]), ("NOT_ATTEMPTED", "DEFER"))
                self.assertEqual(self.net.urls("nexus"), [VALIDATE])
                self.assertEqual(rep["human_actions"], [])

    def test_wrong_planner_or_inputs_types_are_a_stable_refusal(self):
        # Invalid identifiers never reach dictionary use or become a new projection.
        for field, value in (("planner", "x"), ("inputs", [1]), ("planner", None), ("inputs", "x"), ("planner", {})):
            with self.subTest(field=field, value=value):
                self.make_plan()
                good = json.loads((self.dir / "plan.json").read_bytes())
                (self.dir / "plan.json").write_bytes(modops.plan_json_bytes(good | {field: value}))
                _, text = self.assert_refused(1, "PLAN_SEAL_PROJECTION_MISMATCH")
                self.assertNotIn("UNHANDLED", text)
                self.assertNotIn("Traceback", text)


# ---------------------------------------------------------------- AUTO-S6b: shared acquisition budget ledger, Nexus order, quota evidence, typed handoff
# These classes live here (an unshipped harness module that already holds the acquisition fixtures) because a new shipped test file could not import them.
import datetime  # noqa: E402
import stat  # noqa: E402

supply = modops.toolkit_sibling("autonomy_supply")
auto = modops.toolkit_sibling("autonomy")
ap = modops.toolkit_sibling("autopilot")
CATEGORY = {"ex.gh": "tool", "ex.gh2": "tool2", "ex.lib": "framework", "ex.local": "local", "ex.web": "web"}
BIG = 10 ** 12


def s6b_harness():
    class Harness(AcquireTests):  # built here, not at module level, so the loader never collects its inherited tests
        def runTest(self):
            pass
    return Harness()


def s6b_scan_record(**updates):
    return dict(exit_code=0, reason="PASS", root_exited=True, tree_clean=True, post_exit="POST_EXIT_EMPTY", signature_before="1.2.3", signature_after="1.2.3",
                threats=[], stdout_sha256=hashlib.sha256(b"").hexdigest(), stdout_utf8_valid=True) | updates


def s6b_runner(record=None):
    return mock.Mock(return_value=(0, json.dumps(record or s6b_scan_record()).encode() + b"\n"))


class S6bBase(unittest.TestCase):
    def setUp(self):
        self.h = s6b_harness()
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.dir, self.net = self.h.dir, self.h.net
        self.stops = self.dir / "provider-stops"  # never the owner's real per-user folder
        patcher = mock.patch.dict(os.environ, {"MODOPS_PROVIDER_STOP_DIR": str(self.stops)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def plan(self, *ids, hash_trust=None):
        cands = [c for c in candidates() if c["id"] in ids]
        if hash_trust:
            for c in cands:
                c["source"]["hash_trust"] = hash_trust
        self.assertEqual(self.h.make_plan(cands, request([CATEGORY[i] for i in ids])), 0)

    def ledger(self, name="ledger.json", **caps):
        return supply.AcqLedger.create(self.dir / name, dict.fromkeys(supply.LEDGER_COUNTERS, BIG) | caps)

    def acquire(self, ledger=None, *extra, **kw):
        return self.h.acquire(*((["--budget-ledger", str(ledger.path)] if ledger else []) + list(extra)), **kw)

    def evidence(self, rep):
        return rep["acquisition_evidence"]

    def nexus_urls(self):
        return [u for u in self.net.urls() if "api.nexusmods.com" in u]


class S6bPublicRouteTests(S6bBase):
    def test_public_route_hash_or_size_mismatch_quarantines(self):
        self.plan("ex.web")
        for n, body in enumerate((b"x" * len(BYTES["ex.web"]), b"a different, shorter body")):  # wrong digest at the right length, and at another length
            with self.subTest(length=len(body)):
                self.net.routes[WEB_URL] = lambda body=body: Resp(body=body)
                code, man, rep, text = self.h.acquire(cache=f"cache{n}", manifest=f"m{n}.json")
                item = self.h.item(man, "ex.web")
                self.assertEqual((code, item["state"], item["code"], man["status"], man["install_inputs"]), (1, "HASH_MISMATCH", "ACQUIRE_HASH_MISMATCH", "INCOMPLETE", []))
                cache = self.dir / f"cache{n}"
                self.assertFalse((cache / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z").exists(), "never published to the cache")
                self.assertEqual(list((cache / "partial").iterdir()), [])
                kept = sorted(p.name for p in (cache / "quarantine").iterdir())
                rejected = f"{SHA['ex.web']}.{hashlib.sha256(body).hexdigest()}.rejected"
                self.assertEqual(kept, [rejected, rejected + ".json"])
                self.assertEqual((cache / "quarantine" / rejected).read_bytes(), body)
                note = json.loads((cache / "quarantine" / (rejected + ".json")).read_text(encoding="utf-8"))
                self.assertEqual((note["expected_sha256"], note["observed_sha256"], note["bytes"]), (SHA["ex.web"], hashlib.sha256(body).hexdigest(), len(body)))
                self.assertIn("kept for inspection", item["detail"])
        # the same bytes in the cache are never a hit: the next run asks again
        self.net.routes[WEB_URL] = ok(BYTES["ex.web"])
        self.net.calls.clear()
        code, man, _, _ = self.h.acquire(cache="cache0", manifest="again.json")
        self.assertEqual((code, man["status"], self.net.urls()), (0, "COMPLETE", [WEB_URL]))


class S6bNexusTests(S6bBase):
    def test_nexus_app_registration_is_not_automated(self):
        self.plan("ex.lib")
        forbidden = ("register", "oauth", "login", "signin", "sign-in", "sso", "consent", "apps")
        code, man, rep, _ = self.h.acquire()
        self.assertEqual((code, man["status"]), (0, "COMPLETE"))
        self.assertEqual(self.nexus_urls(), [VALIDATE, NX_FILE, NX_LINK])
        self.assertFalse([u for u in self.net.urls() if any(word in u.lower() for word in forbidden)])
        # without an approved key nothing is registered or signed in: zero Nexus requests and the exact owner action
        self.net.calls.clear()
        self.h.key.return_value = None
        code, man, rep, _ = self.h.acquire(cache="cache2", manifest="m2.json")
        item = self.h.item(man, "ex.lib")
        self.assertEqual((code, item["state"], item["status"], item["code"]), (3, "ENTITLEMENT_REQUIRED", "NEEDS_HUMAN", "ACQUIRE_NEXUS_MANUAL"))
        self.assertEqual(self.net.calls, [])
        (written,) = self.evidence(rep)["handoffs"]
        doc = supply.read_handoff(written["path"], written["sha256"])
        self.assertIsNone(auto.owner_action_problem(supply.owner_action_of(doc)))
        self.assertEqual((doc["page_url"], doc["reason"], doc["authority"], doc["acquisition"]), (NX_PAGE, "ACQUIRE_NEXUS_MANUAL", "NONE", "NOT_AUTHORIZED"))

    def test_nexus_request_has_required_identifying_headers(self):
        self.plan("ex.lib")
        code, man, rep, text = self.h.acquire()
        self.assertEqual((code, man["status"]), (0, "COMPLETE"))
        api_calls = [(u, h) for u, h in self.net.calls if "api.nexusmods.com" in u]
        self.assertEqual([u for u, _ in api_calls], [VALIDATE, NX_FILE, NX_LINK])
        for url, headers in api_calls:
            self.assertEqual(headers, {"User-Agent": modops.ACQ_AGENT, "apikey": KEY, "Application-Name": modops.ACQ_AGENT.split("/")[0],
                                       "Application-Version": modops.ACQ_AGENT.split("/")[1], "Accept": "application/json"}, url)
        for url, headers in self.net.calls:  # the key and the app headers go to the API host and nowhere else
            if "api.nexusmods.com" not in url:
                self.assertEqual(headers, {"User-Agent": modops.ACQ_AGENT}, url)
        blob = text + "".join(p.read_text(encoding="utf-8") for p in self.dir.glob("*.json"))
        self.assertNotIn(KEY, blob)
        # an API answer that redirects is never followed: the key could not follow it, and the target is never asked
        self.net.routes[NX_LINK] = lambda: Resp(302, headers={"Location": "https://cdn.example.net/elsewhere?sig=SIGNED"})
        self.net.calls.clear()
        code, man, _, text = self.h.acquire(cache="cache2", manifest="m2.json")
        self.assertEqual((code, self.h.item(man, "ex.lib")["code"]), (1, "ACQUIRE_REDIRECT_REFUSED"))
        self.assertEqual([u for u in self.net.urls() if "elsewhere" in u], [])
        self.assertNotIn("SIGNED", text)

    def test_nexus_entitlement_is_read_only_and_bound_to_exact_file(self):
        self.plan("ex.lib")
        code, man, _, _ = self.h.acquire()
        self.assertEqual(self.nexus_urls(), [VALIDATE, NX_FILE, NX_LINK], "entitlement first, then the exact file, then one link request")
        self.assertTrue(all(u.endswith(".json") for u in self.nexus_urls()))
        for n, wrong in enumerate(({"file_id": 1002}, {"mod_id": 101}, {"version": "9.9.9"}, {"file_name": "other.7z"})):
            with self.subTest(wrong=wrong):
                body = {"file_id": 1001, "file_name": "ex.lib-1.0.0.7z", "size_in_bytes": len(BYTES["ex.lib"])} | wrong
                self.net.routes[NX_FILE] = ok(json.dumps(body).encode())
                self.net.calls.clear()
                code, man, _, _ = self.h.acquire(cache=f"c{n}", manifest=f"m{n}.json")
                self.assertEqual((code, self.h.item(man, "ex.lib")["code"]), (1, "ACQUIRE_NEXUS_IDENTITY"))
                self.assertEqual(self.nexus_urls(), [VALIDATE, NX_FILE], "no download link for a file that is not the exact one")

    def test_nexus_missing_entitlement_emits_handoff_without_download_request(self):
        self.plan("ex.lib", hash_trust="owner-verified")
        for n, answer in enumerate((ok(json.dumps({"name": "n"}).encode()), lambda: Resp(401), lambda: Resp(200, b"not json"))):
            with self.subTest(case=n):
                self.net.routes[VALIDATE] = answer
                self.net.calls.clear()
                code, man, rep, _ = self.h.acquire(cache=f"c{n}", manifest=f"m{n}.json")
                item = self.h.item(man, "ex.lib")
                self.assertEqual((code, item["state"], item["code"], item["status"]), (3, "ENTITLEMENT_REQUIRED", "ACQUIRE_NEXUS_MANUAL", "NEEDS_HUMAN"))
                self.assertEqual(self.nexus_urls(), [VALIDATE], "no metadata or link request")
                self.assertEqual(self.net.urls("cdn"), [])
                (written,) = self.evidence(rep)["handoffs"]
                doc = supply.read_handoff(written["path"], written["sha256"])
                self.assertEqual(rep["human_actions"][0]["url"], NX_PAGE)
                self.assertIn(written["sha256"], rep["human_actions"][0]["text"], "the report carries the handoff's digest")
                self.assertIn(written["path"], rep["human_actions"][0]["text"])
                self.assertEqual({k: doc[k] for k in ("community", "mod_id", "mod_name", "file_id", "file_name", "file_version", "archive_name", "destination")},
                                 {"community": "forum.example", "mod_id": "100", "mod_name": "Example ex.lib", "file_id": "1001", "file_name": "ex.lib-1.0.0.7z",
                                  "file_version": "1.0.0", "archive_name": "ex.lib-1.0.0.7z", "destination": str(self.dir / "downloads")})
                self.assertEqual(doc["rights"], {"retrieval": "allowed", "install": "unknown", "other": "modify=allowed;translate=allowed;redistribute=restricted"},
                                 "the install right comes from its own catalogue field, never from acquire")
                self.assertEqual((doc["expected"], doc["observed"]), ({"type": "SHA256", "value": SHA["ex.lib"]}, "NOT_OBSERVED"))
                self.assertEqual(doc["integrity"]["publisher_integrity"], "NOT_ESTABLISHED")

    def test_nexus_nonpremium_emits_exact_handoff_without_link_request(self):
        self.plan("ex.lib", hash_trust="owner-verified")
        self.net.routes.update(routes(premium=False))
        code, man, rep, _ = self.h.acquire()
        item = self.h.item(man, "ex.lib")
        self.assertEqual((code, item["state"], item["status"]), (3, "ENTITLEMENT_REQUIRED", "NEEDS_HUMAN"))
        self.assertEqual(self.nexus_urls(), [VALIDATE])
        self.assertIn("not Premium", item["detail"])
        (written,) = self.evidence(rep)["handoffs"]
        doc = supply.read_handoff(written["path"], written["sha256"])
        self.assertEqual(sorted(doc), sorted(supply.HANDOFF_KEYS))
        self.assertEqual(doc["schema"], "modops.external-file-handoff.v1")
        self.assertEqual((doc["page_url"], doc["mod_id"], doc["file_id"], doc["archive_name"], doc["file_version"]),
                         (NX_PAGE, "100", "1001", "ex.lib-1.0.0.7z", "1.0.0"))
        self.assertIsNone(auto.owner_action_problem(supply.owner_action_of(doc)))
        self.assertEqual(Path(written["path"]).name, f"external-file-handoff-{written['sha256']}.json")
        reserve, guard, scan = mock.Mock(), mock.Mock(), mock.Mock()
        quarantine = self.dir / "real-producer-admission"
        with self.assertRaises(supply.LedgerError) as refused:
            supply.admit_external_file(written["path"], written["sha256"],
                self.dir / "downloads" / doc["archive_name"], quarantine,
                ids=("run-20261102T010204000Z-bbbbbbbb", "Fresh", doc["file_id"]),
                previous=("run-20261102T010203000Z-aaaaaaaa", "Prior"), expected_size=1,
                before_copy=reserve, before_mutation=guard, scan_runner=scan,
                rights_state={"retrieval": "allowed", "install": "allowed"})
        self.assertEqual(refused.exception.code, "EXTERNAL_FILE_RIGHTS")
        self.assertFalse(quarantine.exists())
        reserve.assert_not_called()
        guard.assert_not_called()
        scan.assert_not_called()
        self.assertEqual(supply.read_handoff(written["path"], written["sha256"]), doc)
        # immutable: the same bytes are accepted again, other bytes under the same name are refused
        self.assertEqual(supply.write_handoff(Path(written["path"]).parent, doc), {k: written[k] for k in ("path", "sha256")})
        Path(written["path"]).write_bytes(b"{}")
        with self.assertRaises(supply.LedgerError) as raised:
            supply.write_handoff(Path(written["path"]).parent, doc)
        self.assertEqual(raised.exception.code, "HANDOFF_EXISTS")

    def test_nexus_429_records_quota_and_stops_without_retry_or_wait(self):
        self.plan("ex.lib")
        body = b"too many requests"
        self.net.routes[VALIDATE] = lambda: Resp(429, body, headers={"Retry-After": "120", "Date": "Sun, 01 Nov 2026 12:00:00 GMT"})
        ledger = self.ledger()
        with mock.patch.object(modops.time, "sleep", side_effect=AssertionError("no wait")):
            code, man, rep, _ = self.acquire(ledger)
        item = self.h.item(man, "ex.lib")
        self.assertEqual((code, item["state"], item["status"], item["code"], man["status"]), (4, "RATE_LIMITED", "DEFER", "ACQUIRE_RATE_LIMITED", "INCOMPLETE"))
        self.assertEqual(self.net.urls(), [VALIDATE], "one request, no retry, no other adapter")
        (quota,) = self.evidence(rep)["quota"]
        self.assertEqual((quota["provider"], quota["status"], quota["body_sha256"], quota["body_bytes"]), ("api.nexusmods.com", 429, hashlib.sha256(body).hexdigest(), len(body)))
        reset = int(datetime.datetime(2026, 11, 1, 12, 2, tzinfo=datetime.UTC).timestamp())
        self.assertEqual(quota["reset_epoch"], reset)
        # the stop is durable and global: the next explicit run, by carry, asks nobody before the reset
        stored = supply.AcqLedger.load(ledger.path)
        self.assertEqual((stored.stop["provider"], stored.stop["status"], stored.stop["reset_epoch"]), ("api.nexusmods.com", 429, reset))
        carried = stored.carry(self.dir / "ledger2.json")
        self.net.calls.clear()
        code, man, rep, _ = self.acquire(carried, cache="cache2", manifest="m2.json")
        self.assertEqual((code, self.h.item(man, "ex.lib")["code"], self.net.calls), (4, "ACQUIRE_RATE_LIMITED", []))
        carried = supply.AcqLedger.load(carried.path)  # the run charged its saturating wall time
        with self.assertRaises(supply.LedgerError) as early:
            carried.release_stop(reset - 1)
        self.assertEqual(early.exception.code, "RATE_LIMIT_NOT_RESET")
        carried.release_stop(reset)
        self.assertIsNone(carried.stop)
        self.assertIsNone(supply.AcqLedger.load(carried.path).stop)
        # a 429 that names no reset is never read as passed
        self.net.routes[VALIDATE] = lambda: Resp(429)
        silent = self.ledger("silent.json")
        self.acquire(silent, cache="cache3", manifest="m3.json")
        stop = supply.AcqLedger.load(silent.path)
        self.assertIsNone(stop.stop["reset_epoch"])
        with self.assertRaises(supply.LedgerError) as missing:
            stop.release_stop(10 ** 10)
        self.assertEqual(missing.exception.code, "RATE_LIMIT_RESET_MISSING")

    def test_global_stop_covers_every_adapter(self):
        self.plan("ex.gh", "ex.lib", "ex.web")
        self.net.routes[GH_API] = lambda: Resp(403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1793538000"})
        code, man, rep, _ = self.h.acquire()
        self.assertEqual(code, 4)
        self.assertEqual(self.net.urls(), [GH_API], "after the first limited answer no provider is asked")
        self.assertEqual({i["id"]: i["state"] for i in man["items"]}, {"ex.gh": "RATE_LIMITED", "ex.lib": "RATE_LIMITED", "ex.web": "RATE_LIMITED"})
        self.assertEqual(self.evidence(rep)["quota"][0]["reset_epoch"], 1793538000)

    def test_quota_headers_and_reset_are_retained(self):
        self.plan("ex.lib")
        headers = {"X-RL-Hourly-Limit": "100", "X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": "2026-11-01T13:00:00+00:00", "X-RL-Daily-Limit": "2500",
                   "X-RL-Daily-Remaining": "2400", "X-RL-Daily-Reset": "2026-11-02 00:00:00 +0000", "Retry-After": "120", "Date": "Sun, 01 Nov 2026 12:00:00 GMT",
                   "X-RateLimit-Resource": "core?apikey=SENTINEL-KEY",
                   "Set-Cookie": "session=SENTINEL-COOKIE", "Location": "https://cdn.example.net/x?sig=SENTINEL-SIGNED", "Authorization": "Bearer SENTINEL-AUTH"}
        self.net.routes[VALIDATE] = lambda: Resp(429, b"", headers=headers)
        code, man, rep, text = self.h.acquire()
        (quota,) = self.evidence(rep)["quota"]
        expected = {k: v for k, v in headers.items() if k in supply.QUOTA_HEADERS} | {"X-RateLimit-Resource": "[redacted]"}
        self.assertEqual(quota["headers"], expected, "exactly the allow-listed names, the credential-like value redacted")
        self.assertEqual(quota["status"], 429)
        self.assertEqual(quota["reset_epoch"], int(datetime.datetime(2026, 11, 1, 13, 0, tzinfo=datetime.UTC).timestamp()), "the exhausted hourly reset decides")
        blob = text + (self.dir / "acq-report.json").read_text(encoding="utf-8") + (self.dir / "acquisition.json").read_text(encoding="utf-8")
        for secret in ("SENTINEL", "Set-Cookie", "Authorization", "sig="):
            self.assertNotIn(secret, blob)
        self.assertEqual(self.h.item(man, "ex.lib")["state"], "RATE_LIMITED")
        self.assertIn("reset at epoch", self.h.item(man, "ex.lib")["detail"])


class S6bLedgerTests(S6bBase):
    def test_series_allowance_attempts_and_exclusions_across_fresh_runs(self):
        policy = auto.load_policy(Path(__file__).resolve().parents[1] / auto.POLICY_PATH)
        dimensions = ("network_requests", "nexus_requests", "network_bytes", "download_bytes", "attempts", "exclusions")
        cap = 8
        policy[1]["caps"].update(dict.fromkeys(dimensions, cap))
        for key in dimensions:
            with self.subTest(counter=key):
                prior = dict.fromkeys(supply.LEDGER_COUNTERS, 0)
                prior[key] = cap - 3
                first = FakeArtifacts(self.dir / (key + "-first"))
                first.counters[key] = 1
                ledger = ap.acq_ledger_open(first, policy, prior)
                self.assertEqual(ledger.counters[key], cap - 2)
                self.assertIs(ap.acq_ledger_open(first, policy, prior), ledger)
                self.assertEqual(ledger.counters[key], cap - 2, "opening again never absorbs twice")
                ledger.charge(**{key: 1})
                ap.sync_acq_ledger(first)
                ap.sync_acq_ledger(first)
                baseline = {k: prior[k] + first.counters.get(k, 0) for k in prior}
                self.assertEqual((first.counters[key], baseline[key]), (2, cap - 1))
                for carry in (False, True):
                    second = FakeArtifacts(self.dir / f"{key}-next-{carry}")
                    next_ledger = ap.acq_ledger_open(second, policy, baseline, ledger.path if carry else None)
                    self.assertEqual(next_ledger.counters[key], cap - 1)
                    dispatched = []
                    def dispatch():
                        next_ledger.charge(**{key: 1})
                        dispatched.append(key)
                    dispatch()
                    with self.assertRaises(supply.LedgerError) as refused:
                        dispatch()
                    self.assertEqual((refused.exception.code, refused.exception.bound, dispatched), ("ACQ_BUDGET_EXCEEDED", key, [key]))
                    ap.sync_acq_ledger(second)
                    self.assertEqual(second.counters[key], 1)
                    for exhausted in (cap, cap + 1):
                        full = dict(baseline, **{key: exhausted})
                        pred = supply.AcqLedger.create(self.dir / f"{key}-pred-{carry}-{exhausted}.json", ledger.caps, full)
                        fresh = FakeArtifacts(self.dir / f"{key}-full-{carry}-{exhausted}")
                        next_ledger = ap.acq_ledger_open(fresh, policy, full, pred.path if carry else None)
                        dispatched.clear()
                        with self.assertRaises(supply.LedgerError):
                            dispatch()
                        self.assertEqual(dispatched, [], "an exhausted series refuses before its first effect")

    def test_predecessor_totals_caps_and_accounting_version_refuse_before_run_creation(self):
        policy = auto.load_policy(Path(__file__).resolve().parents[1] / auto.POLICY_PATH)
        ledger = ap.acq_ledger_open(FakeArtifacts(self.dir / "prior"), policy, None)
        spent = dict.fromkeys(supply.LEDGER_COUNTERS, 0)
        for key in ("network_requests", "nexus_requests", "network_bytes", "download_bytes", "attempts", "exclusions", "caps", "schema", "series"):
            with self.subTest(field=key):
                doc = json.loads(ap.canonical(ledger.document()))
                if key in spent:
                    doc["counters"][key] = 1
                elif key == "caps":
                    doc["caps"]["attempts"] -= 1
                    doc["policy_sha256"] = ap.digest(ap.canonical(doc["caps"]))
                elif key == "schema":
                    doc["schema"] = "modops.acquisition-ledger.v1"
                else:
                    doc["series"] = "not-a-series-digest"
                doc["sha256"] = ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "sha256"}))
                pred = self.dir / (key + ".json")
                pred.write_bytes(ap.canonical(doc))
                run_path = self.dir / (key + "-refused")
                with mock.patch.object(ap, "OwnedSession", side_effect=AssertionError("must refuse before ownership")):
                    result = ap.run_downloads(run_path, self.dir / "downloads", self.dir / "target", "QA", "runtime",
                                              series_spent=spent, series_ledger=pred)
                self.assertEqual((result["code"], result["terminal"]), ("AUTOPILOT_SERIES_LEDGER_INVALID", "HARD_STOP"))
                self.assertFalse(run_path.exists())

    def test_predecessor_replacement_after_gate_is_not_a_new_series(self):
        policy = auto.load_policy(Path(__file__).resolve().parents[1] / auto.POLICY_PATH)
        prior = ap.acq_ledger_open(FakeArtifacts(self.dir / "prior"), policy, None)
        validated = ap.series_ledger_gate(prior.path, {}, policy)
        replacement = supply.AcqLedger(prior.caps, prior.counters, series="f" * 64)
        prior.path.write_bytes(ap.canonical(replacement.document()))
        next_run = FakeArtifacts(self.dir / "next")
        with self.assertRaises(ap.Stop) as refused:
            ap.acq_ledger_open(next_run, policy, {}, validated)
        self.assertEqual(refused.exception.code, "AUTOPILOT_SERIES_LEDGER_INVALID")
        self.assertFalse(next_run.root.exists())

    def test_request_byte_disk_time_attempt_budgets_are_shared_and_persistent(self):
        # one successful run: every provider and the redirects charge the one ledger, and the file holds what the run holds
        self.plan(*CATEGORY)
        ledger = self.ledger()
        code, man, rep, _ = self.acquire(ledger)
        self.assertEqual((code, man["status"]), (0, "COMPLETE"))
        stored = supply.AcqLedger.load(ledger.path)
        self.assertEqual(stored.counters["network_requests"], len(self.net.calls))
        self.assertEqual(stored.counters["nexus_requests"], 3)
        self.assertEqual(stored.counters["attempts"], 4, "the four fetched archives; the local copy is no dispatch attempt")
        archive_bytes = sum(len(b) for b in BYTES.values())
        self.assertEqual(stored.counters["download_bytes"], archive_bytes - len(BYTES["ex.local"]), "network archives only: the local copy is disk spend, not a download")
        self.assertEqual(stored.counters["disk_bytes"], archive_bytes, "every archive is reserved on disk before it is written")
        self.assertGreater(stored.counters["network_bytes"], archive_bytes - len(BYTES["ex.local"]))
        self.assertEqual(self.evidence(rep)["ledger"]["counters"], stored.counters)
        # a selected-tool transfer charges the same ledger through the same callback
        tc = ap.toolchain_module()
        data = BYTES["ex.web"]
        row = {"url": WEB_URL, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": "tool.7z"}

        class Attempt:
            @contextlib.contextmanager
            def file(self, path):
                with open(path, "xb") as fh:
                    yield fh

            def finish(self, path):
                pass
        before = dict(stored.counters)
        with modops.acq_ledger_scope(stored):
            tc._selected_download(modops, row, self.dir / "tool.7z", Attempt(), lambda: None)
        self.assertEqual((stored.counters["network_requests"], stored.counters["attempts"]), (before["network_requests"] + 1, before["attempts"] + 1))
        self.assertEqual(stored.counters["disk_bytes"], before["disk_bytes"] + len(data))
        self.assertEqual(supply.AcqLedger.load(ledger.path).counters, stored.counters)
        # each dimension, exhausted on its own across two explicit runs
        cases = {"network_requests": 3, "nexus_requests": 1, "network_bytes": 1500, "download_bytes": 2000, "disk_bytes": 2000, "attempts": 2, "stage_seconds": 0}
        for bound, cap in cases.items():
            with self.subTest(bound=bound):
                self.net.calls.clear()
                low = self.ledger(f"low-{bound}.json", **{bound: cap})
                code, man, rep, _ = self.acquire(low, cache=f"c-{bound}", manifest=f"m-{bound}.json")
                items = [i for i in man["items"] if i["code"] == "ACQUIRE_BUDGET_EXCEEDED"]
                self.assertEqual(code, 1)
                self.assertTrue(items and all(bound in i["detail"] for i in items), man["items"])
                first = supply.AcqLedger.load(low.path)
                self.assertLessEqual(first.counters[bound], cap, "nothing is charged past the cap")
                self.assertLessEqual(len(self.net.calls), first.counters["network_requests"], "no request without a charge")
                if bound == "nexus_requests":
                    self.assertEqual(self.nexus_urls(), [VALIDATE], "the file request is refused before it is dispatched")
                if bound == "disk_bytes":
                    self.assertEqual(list((self.dir / f"c-{bound}" / "partial").iterdir()), [], "the disk reservation is refused before a partial file exists")
                # the explicit next run starts from every spent value and cannot reset them
                carried = first.carry(self.dir / f"carried-{bound}.json")
                self.assertEqual(carried.counters, first.counters)
                self.net.calls.clear()
                code, man, _, _ = self.acquire(carried, cache=f"d-{bound}", manifest=f"n-{bound}.json")
                again = supply.AcqLedger.load(carried.path)
                self.assertTrue(all(again.counters[k] >= first.counters[k] for k in supply.LEDGER_COUNTERS), "monotonic")
                self.assertLessEqual(again.counters[bound], cap)
                if bound in ("network_requests", "attempts", "stage_seconds"):
                    self.assertEqual(self.net.calls, [], "an exhausted request, attempt or time budget dispatches nothing in the next run")

    def test_retries_redirects_and_replans_share_budget(self):
        self.plan("ex.gh")
        # GitHub's API answer, the download address and its redirect are three requests; the third is refused before it is dispatched
        ledger = self.ledger(network_requests=2)
        code, man, _, _ = self.acquire(ledger)
        self.assertEqual(self.net.urls(), [GH_API, GH_URL[ "ex.gh"]])
        self.assertEqual((code, self.h.item(man, "ex.gh")["code"]), (1, "ACQUIRE_BUDGET_EXCEEDED"))
        self.assertEqual(supply.AcqLedger.load(ledger.path).counters["network_requests"], 2)
        # a retry is another attempt and another request: one attempt allowed, the failure is never refunded
        self.net.calls.clear()
        self.net.routes[GH_API] = lambda: Resp(503)
        once = self.ledger("once.json", attempts=1)
        self.acquire(once, cache="cache2", manifest="m2.json")
        self.assertEqual(supply.AcqLedger.load(once.path).counters["attempts"], 1)
        self.net.calls.clear()
        code, man, _, _ = self.acquire(supply.AcqLedger.load(once.path).carry(self.dir / "once2.json"), cache="cache3", manifest="m3.json")
        self.assertEqual((self.net.calls, self.h.item(man, "ex.gh")["code"]), ([], "ACQUIRE_BUDGET_EXCEEDED"))
        # a replan (an exclusion) is charged too, and neither a new file, a carried file nor a doctored or restored file resets anything
        led = self.ledger("replan.json", exclusions=2)
        led.charge(exclusions=1)
        nxt = led.carry(self.dir / "replan2.json")
        self.assertEqual(nxt.counters["exclusions"], 1)
        nxt.charge(exclusions=1)
        with self.assertRaises(supply.LedgerError) as raised:
            nxt.charge(exclusions=1)
        self.assertEqual((raised.exception.code, raised.exception.bound), ("ACQ_BUDGET_EXCEEDED", "exclusions"))
        doctored = json.loads(nxt.path.read_text(encoding="utf-8"))
        doctored["counters"]["exclusions"] = 0
        (self.dir / "doctored.json").write_text(json.dumps(doctored), encoding="utf-8")
        with self.assertRaises(supply.LedgerError) as bad:
            supply.AcqLedger.load(self.dir / "doctored.json")
        self.assertEqual(bad.exception.code, "LEDGER_INVALID")
        old = nxt.path.read_bytes()
        newer = supply.AcqLedger.load(nxt.path)
        newer.charge(network_requests=1)
        nxt.path.write_bytes(old)  # a rolled-back file
        with self.assertRaises(supply.LedgerError) as diverged:
            newer.charge(network_requests=1)
        self.assertEqual(diverged.exception.code, "LEDGER_DIVERGED")
        with self.assertRaises(supply.LedgerError):
            led.charge(nothing=1)
        with self.assertRaises(supply.LedgerError):
            led.charge(attempts=-1)

    def test_a_standing_stop_refuses_every_request_charge_without_a_dispatch(self):
        ledger = self.ledger()
        ledger.stop_global({"provider": "api.example.invalid", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "headers": {}})
        before = dict(ledger.counters)
        with self.assertRaises(supply.LedgerError) as raised:
            ledger.charge_request("files.example.org")
        self.assertEqual(raised.exception.code, "ACQ_GLOBAL_STOP")
        self.assertEqual(ledger.counters, before, "a refused request charges nothing")
        # the transport itself (any adapter, any host) is never reached while the stop stands
        with modops.acq_ledger_scope(ledger):
            with self.assertRaises(modops._AcqStop) as stop:
                modops.acquire_get(WEB_URL)
        self.assertEqual((stop.exception.code, stop.exception.status, stop.exception.halt), ("ACQUIRE_RATE_LIMITED", "DEFER", True))
        self.assertEqual(self.net.calls, [])
        # the stop is the first one recorded: a later answer does not replace its evidence
        ledger.stop_global({"provider": "other.example.invalid", "status": 403, "reset_epoch": 9, "recorded_epoch": 9, "headers": {}})
        self.assertEqual(supply.AcqLedger.load(ledger.path).stop["provider"], "api.example.invalid")

    def test_a_failed_ledger_write_never_lowers_the_count(self):
        ledger = self.ledger()
        with mock.patch.object(modops, "atomic_write", side_effect=OSError("disk")):  # the write is refused: the file keeps its old bytes
            with self.assertRaises(supply.LedgerError) as raised:
                ledger.charge(attempts=1)
        self.assertEqual(raised.exception.code, "LEDGER_WRITE")
        self.assertEqual(ledger.counters["attempts"], 1, "the uncertain charge is kept, never refunded")
        with self.assertRaises(supply.LedgerError) as diverged:  # and the run cannot go on against a file that no longer matches it
            ledger.charge(attempts=1)
        self.assertEqual(diverged.exception.code, "LEDGER_DIVERGED")

    def test_charge_is_made_before_the_request_is_dispatched(self):
        self.plan("ex.web")
        ledger = self.ledger()
        seen = []
        original = self.net.transport

        def transport(url, headers, addresses, timeout):
            seen.append(supply.AcqLedger.load(ledger.path).counters["network_requests"])
            return original(url, headers, addresses, timeout)
        with mock.patch.object(modops, "acquire_transport", transport):
            self.acquire(ledger)
        self.assertEqual(seen, [1], "the durable ledger already held the request when the transport was called")

    def test_credentials_never_enter_report_or_child_environment(self):
        self.plan(*CATEGORY)
        ledger = self.ledger()
        code, man, rep, text = self.acquire(ledger)
        self.assertEqual(code, 0)
        written = self.evidence(rep)["handoffs"]
        blob = text + "".join(p.read_text(encoding="utf-8") for p in self.dir.glob("*.json")) + ledger.path.read_text(encoding="utf-8")
        for secret in (KEY, TOKEN, "SIGNED", "secret-account-name", "secret@example.invalid"):
            self.assertNotIn(secret, blob)
        keyed = [h for u, h in self.net.calls if "api.nexusmods.com" in u]
        self.assertEqual({h["apikey"] for h in keyed}, {KEY}, "the approved header still reaches the transport")
        self.assertEqual(written, [])
        env = {"PATH": "p", "NEXUS_API_KEY": KEY, "GITHUB_TOKEN": TOKEN, "GH_TOKEN": "t", "MY_APIKEY": "k", "SECRET_THING": "s", "PSModulePath": "x", "Cookie": "c",
               "SystemRoot": "r"}
        self.assertEqual(supply.child_env(env), {"PATH": "p", "SystemRoot": "r"})
        captured = {}

        def fake(tag, argv, stdin, cwd, env, timeout, **kw):
            captured.update(argv=argv, env=env)
            return 0, b"{}"
        with mock.patch.dict(os.environ, {"NEXUS_API_KEY": KEY, "GITHUB_TOKEN": TOKEN}), mock.patch.object(modops, "run_cli", fake):
            supply._scan_runner(["pwsh", "-Path", str(self.dir / "a.bin")], timeout=1)
        flat = json.dumps([captured["argv"], captured["env"]])
        self.assertNotIn(KEY, flat)
        self.assertNotIn(TOKEN, flat)

    def test_linked_or_outside_download_path_refuses(self):
        self.plan("ex.web")
        ledger = self.ledger()
        alias = self.dir / "alias.json"
        os.link(ledger.path, alias)  # a second name for the ledger file
        before = list(self.net.calls)
        code, man, rep, text = self.acquire(supply.AcqLedger(ledger.caps, path=alias))
        self.assertEqual((code, man, self.net.calls), (1, None, before))
        self.assertIn("not a usable acquisition ledger", text)
        self.assertFalse((self.dir / "cache").exists())
        code, *_ = self.h.acquire("--budget-ledger", str(self.dir / "missing.json"))
        self.assertEqual((code, self.net.calls), (1, before))
        # the external file: a hard link (a second name) and a link are never admitted
        data = b"owner supplied bytes"
        doc, written = self.handoff(("SHA256", hashlib.sha256(data).hexdigest()), data)
        outside = self.dir / "elsewhere"
        outside.mkdir()
        original = self.dir / "downloads" / doc["archive_name"]
        os.link(original, outside / doc["archive_name"])
        for source in (original, outside / doc["archive_name"]):
            with self.assertRaises(supply.LedgerError) as raised:
                self.admit(written, source, self.dir / "q-hard")
            self.assertEqual(raised.exception.code, "EXTERNAL_FILE_UNSAFE")
        self.assertFalse((self.dir / "q-hard").exists())
        # a cache that is a directory junction (no privilege needed) is refused before any request or write; --local is a read-only source and is not a write destination
        real = self.dir / "real-cache"
        real.mkdir()
        self.junction(self.dir / "junction-cache", real)
        code, man, *_ = self.h.acquire(cache="junction-cache", manifest="junction.json")
        self.assertNotEqual(code, 0)
        self.assertEqual((man, self.net.calls, list(real.iterdir())), (None, before, []))
        # the owner-handoff destination inside an owned cache that is a junction: refused, nothing written through it, no handoff reported
        self.plan("ex.lib")
        self.h.owned_cache("cache-handoff")
        redirected = self.dir / "redirected-handoffs"
        redirected.mkdir()
        self.junction(self.dir / "cache-handoff" / "handoffs", redirected)
        self.net.routes.update(routes(premium=False))
        code, man, rep, _ = self.h.acquire(cache="cache-handoff", manifest="handoff.json")
        item = self.h.item(man, "ex.lib")
        self.assertEqual((code, item["status"], item["code"], list(redirected.iterdir()), self.evidence(rep)["handoffs"], rep["human_actions"]),
                         (1, "FAIL", "ACQUIRE_CACHE_UNSAFE", [], [], []), "an unsafe cache is never an owner action")
        # a hard-linked archive in the cache is never a cache hit: kept, refused, nothing requested
        self.net.routes.update(routes())
        self.plan("ex.web")
        self.assertEqual(self.h.acquire(cache="cache-hard", manifest="hard.json")[0], 0)
        archive = self.dir / "cache-hard" / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z"
        os.link(archive, self.dir / "alias-of-archive.7z")
        self.net.calls.clear()
        code, man, *_ = self.h.acquire(cache="cache-hard", manifest="hard2.json", local=False)
        self.assertEqual((code, self.h.item(man, "ex.web")["code"], self.net.calls), (1, "ACQUIRE_CACHE_UNSAFE", []))
        self.assertEqual(archive.read_bytes(), BYTES["ex.web"])

    def junction(self, link, target):
        if os.name != "nt":
            self.skipTest("directory junctions are a Windows facility")
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest("this account cannot create a directory junction: " + done.stdout.strip()[:80])

    def test_interrupted_fetch_never_replays_partial_archive(self):
        self.plan("ex.web")
        self.net.routes[WEB_URL] = lambda: Resp(body=BYTES["ex.web"], fail_after=100)
        ledger = self.ledger()
        code, man, _, _ = self.acquire(ledger)
        item = self.h.item(man, "ex.web")
        self.assertEqual((code, item["state"], man["install_inputs"]), (4, "NETWORK_FAILED", []))
        cache = self.dir / "cache"
        self.assertEqual(list((cache / "partial").iterdir()), [])
        self.assertFalse((cache / "archives" / SHA["ex.web"] / "ex.web-1.0.0.7z").exists())
        spent = supply.AcqLedger.load(ledger.path).counters
        self.assertEqual(spent["attempts"], 1, "the interrupted attempt is charged and never refunded")
        self.assertGreater(spent["network_bytes"], 0)
        # a complete-looking partial that a dead run left is not adopted on the next run: it stays where it was, and the archive is fetched afresh
        stale = cache / "partial" / f"{SHA['ex.web']}.deadbeef.part"
        stale.write_bytes(BYTES["ex.web"])
        self.net.routes[WEB_URL] = ok(BYTES["ex.web"])
        self.net.calls.clear()
        code, man, _, _ = self.acquire(supply.AcqLedger.load(ledger.path).carry(self.dir / "next.json"), cache="cache", manifest="again.json")
        self.assertEqual((code, self.h.item(man, "ex.web")["origin"], self.net.urls()), (0, "https", [WEB_URL]))
        self.assertEqual(stale.read_bytes(), BYTES["ex.web"])

    def test_activity_active_defers_before_any_cache_quarantine_or_request(self):
        self.plan("ex.web")
        calls, written = [], []

        def count(args):
            calls.append(1)
            if not written and (self.dir / "acquisition.json").exists():
                written.append(len(calls))  # the first entry after the manifest exists: everything before it precedes the last write
        with mock.patch.object(modops, "acq_mutation_check", side_effect=count):
            self.h.acquire()
        entries = written[0] - 1
        self.assertGreaterEqual(entries, 6, "every sealed operation of the acquisition is an entry: the command, the item, each folder, the request, the publish")
        for n in sorted({1, 2, 3, entries // 2, entries - 1, entries}):  # the first entries, a middle one and the last ones: each run is a full acquisition
            with self.subTest(entry=n):
                state = {"seen": 0, "snapshot": None}
                cache = self.dir / f"c{n}"

                def listing():
                    return sorted(p.relative_to(self.dir).as_posix() for p in cache.rglob("*")) if cache.exists() else None

                def check(args, n=n, state=state):
                    state["seen"] += 1
                    if state["seen"] == n:
                        state["snapshot"] = (len(self.net.calls), listing())
                        raise modops.ModopsError("OWNER_ACTIVE", "the owner is active", "DEFER")
                self.net.calls.clear()
                (self.dir / "acq-report.json").unlink(missing_ok=True)
                with mock.patch.object(modops, "acq_mutation_check", side_effect=check):
                    code, man, rep, _ = self.h.acquire(cache=f"c{n}", manifest=f"m{n}.json")
                self.assertEqual((code, man), (4, None), "a deferral, and no manifest")
                if rep is not None:  # the first entry precedes the report writer, which a refused destination check never creates
                    self.assertEqual(rep["status"], "DEFER")
                requests, tree_then = state["snapshot"]
                self.assertEqual(len(self.net.calls), requests, "no request after the activity")
                self.assertLessEqual(set(listing() or []), set(tree_then or []), "no cache, quarantine or handoff file is created after the activity (an own partial may be cleaned)")
                if n == 1:
                    self.assertFalse(cache.exists(), "the first entry is before the cache root exists")
                self.assertFalse((cache / "quarantine").exists())
                self.assertFalse((cache / "handoffs").exists())

    # ---------------------------------------------------------------- the external file of a handoff
    def handoff(self, expected, data, name="ex.local-1.0.0.7z", rights=None, sealed=None):
        folder = self.dir / "handoffs"
        folder.mkdir(exist_ok=True)
        (self.dir / "downloads").mkdir(exist_ok=True)
        (self.dir / "downloads" / name).write_bytes(data)
        doc = supply.external_file_handoff(
            reason="ACQUIRE_MANUAL", community="forum.example", author="An Author", page_url="https://mods.example.org/ex.local", mod_id="7", mod_name="Example",
            file_id="file-ex.local", file_name=name, file_version="1.0.0", archive_name=name, destination=str(self.dir / "downloads"),
            rights=rights or {"retrieval": "allowed", "install": "allowed", "other": "modify=unknown"}, expected=expected, sealed_sha256=sealed)
        written = supply.write_handoff(folder, doc)
        if not hasattr(self, "handoff_sizes"):
            self.handoff_sizes = {}
        self.handoff_sizes[written["sha256"]] = len(data)
        return doc, written

    def admit(self, written, source, quarantine, **over):
        ap = modops.toolkit_sibling("autopilot")
        store = ap.Artifacts(self.dir, [], {}, {"disk_bytes": 1 << 20}, checkpoint=lambda: None, check=lambda: None)
        def reserve(size):
            store.charge(size)
            store.put(Path(quarantine).relative_to(self.dir).as_posix() + "/" + supply.MARKER,
                      b"modops autopilot quarantine\n", "quarantine")
        kw = dict(ids=("run-2", "trial-2", "file-ex.local"), previous=("run-1", "trial-1"),
                  expected_size=self.handoff_sizes[written["sha256"]], before_copy=reserve, before_mutation=lambda: None,
                  rights_state={"retrieval": "allowed", "install": "allowed"}, scan_runner=s6b_runner())
        kw.update(over)
        return supply.admit_external_file(written["path"], written["sha256"], source, quarantine, **kw)

    def test_manual_continue_accepts_only_named_hash_in_new_run(self):
        data = b"owner supplied bytes" * 50
        doc, written = self.handoff(("SHA256", hashlib.sha256(data).hexdigest()), data)
        source = self.dir / "downloads" / doc["archive_name"]
        result = self.admit(written, source, self.dir / "q1")
        self.assertEqual((result["status"], result["observed"], result["scan"]), ("IDENTITY_MATCHED", {"type": "SHA256", "value": hashlib.sha256(data).hexdigest()}, "CLEAN"))
        self.assertEqual((self.dir / "q1" / doc["archive_name"]).read_bytes(), data)
        self.assertEqual(source.read_bytes(), data, "the owner's file is copied, never moved")
        from test_modops_owner_supplied import OwnerHandoffIntegrationTests
        integration = OwnerHandoffIntegrationTests()
        integration.setUp()
        try:
            integration.exercise()
        finally:
            integration.doCleanups()

        def refused(code, name=None, **over):
            with self.subTest(code=code, over=sorted(over)):
                with self.assertRaises(supply.LedgerError) as raised:
                    self.admit(written, name or source, self.dir / f"q-{code}-{len(over)}", **over)
                self.assertEqual(raised.exception.code, code)
        refused("SAME_RUN_RETRY", ids=("run-1", "trial-2", "file-ex.local"))
        refused("SAME_RUN_RETRY", ids=("run-2", "trial-1", "file-ex.local"))
        refused("EXTERNAL_FILE_ID", ids=("run-2", "trial-2", "file-other"))
        renamed = self.dir / "downloads" / "ex.local-1.0.0 (1).7z"
        renamed.write_bytes(data)
        refused("EXTERNAL_FILE_NAME", renamed)
        modified = self.dir / "other"
        modified.mkdir()
        (modified / doc["archive_name"]).write_bytes(data + b"!")
        refused("EXTERNAL_FILE_SIZE", modified / doc["archive_name"])
        with self.assertRaises(supply.LedgerError) as tampered:
            supply.admit_external_file(written["path"], "0" * 64, source, self.dir / "q-t", ids=("run-2", "trial-2", "file-ex.local"), previous=("run-1", "trial-1"),
                                       rights_state={"retrieval": "allowed", "install": "allowed"}, scan_runner=s6b_runner())
        self.assertEqual(tampered.exception.code, "HANDOFF_DIGEST")

    def test_nexus_md5_is_not_treated_as_sha256_integrity(self):
        data = b"nexus identified bytes" * 30
        md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
        sha = hashlib.sha256(data).hexdigest()
        doc, written = self.handoff(("NEXUS_MD5", md5), data, sealed=sha)
        # the plan's sealed SHA256 stays the integrity expectation; the MD5 is only additional provider identity
        self.assertEqual(doc["integrity"], {"expected_sha256": sha, "nexus_md5": md5, "publisher_integrity": "NOT_ESTABLISHED"})
        self.assertEqual(doc["expected"], {"type": "NEXUS_MD5", "value": md5})
        for forged in ({"expected_sha256": md5, "nexus_md5": md5, "publisher_integrity": "NOT_ESTABLISHED"},
                       {"expected_sha256": sha, "nexus_md5": md5, "publisher_integrity": "ESTABLISHED"},
                       {"expected_sha256": sha, "nexus_md5": None, "publisher_integrity": "NOT_ESTABLISHED"}):
            self.assertEqual(supply.handoff_problem(dict(doc, integrity=forged)), "HANDOFF_INTEGRITY")
        with self.assertRaises(supply.LedgerError):  # a 32-digit MD5 is not a SHA256
            supply.external_file_handoff(**{k: v for k, v in doc.items() if k in ("reason", "community", "author", "mod_id", "mod_name", "file_id", "file_name", "archive_name",
                                                                                 "destination", "rights")}, page_url=doc["page_url"], file_version="1", expected=("SHA256", md5))
        with self.assertRaises(supply.LedgerError):  # nor may it sit in the sealed SHA256 field
            supply.external_file_handoff(**{k: doc[k] for k in ("reason", "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version",
                                                               "archive_name", "destination", "rights")}, expected=("NEXUS_MD5", md5), sealed_sha256=md5)
        result = self.admit(written, self.dir / "downloads" / doc["archive_name"], self.dir / "q-md5")
        self.assertEqual(result["observed"], {"type": "NEXUS_MD5", "value": md5})
        self.assertEqual((result["expected_sha256"], result["publisher_integrity"]), (sha, "NOT_ESTABLISHED"))
        self.assertEqual(result["observed_sha256"], sha)
        # a file whose MD5 matches but whose SHA256 is not the sealed one is refused: the SHA256 must match whenever it is known
        other = hashlib.sha256(b"another sealed archive").hexdigest()
        doc2, written2 = self.handoff(("NEXUS_MD5", md5), data, sealed=other)
        with self.assertRaises(supply.LedgerError) as raised:
            self.admit(written2, self.dir / "downloads" / doc2["archive_name"], self.dir / "q-md5-sha")
        self.assertEqual(raised.exception.code, "EXTERNAL_FILE_IDENTITY")
        # only a publisher digest states publisher integrity
        published = supply.external_file_handoff(**{k: doc[k] for k in ("reason", "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name",
                                                                       "file_version", "archive_name", "destination", "rights")}, expected=("PUBLISHER_DIGEST", sha))
        self.assertEqual(published["integrity"], {"expected_sha256": sha, "nexus_md5": None, "publisher_integrity": "ESTABLISHED"})
        # and a catalogue item whose trust is Nexus identity never becomes a publisher digest in the handoff the acquirer writes; an MD5 keeps the item's sealed SHA256
        item = {"sha256": sha, "hash_trust": "nexus-identity", "retrieval": {"route": "nexus", "mod_id": 1}, "community": "c", "name": "n", "version": "1", "file_name": "a.7z",
                "page_url": "https://p.example.org/x", "file_id": "9"}
        self.assertEqual(self.handoff_doc(item)["expected"]["type"], "SHA256")
        with_md5 = self.handoff_doc(dict(item, nexus_md5=md5))
        self.assertEqual((with_md5["expected"]["type"], with_md5["integrity"]["expected_sha256"], with_md5["integrity"]["nexus_md5"]), ("NEXUS_MD5", sha, md5))
        self.assertEqual(self.handoff_doc(dict(item, hash_trust="publisher-digest"))["expected"]["type"], "PUBLISHER_DIGEST")
        # the install right is the catalogue's own field: a value that differs from acquire is carried, and an absent one is unknown, never copied from acquire
        rights = {"acquire": "allowed", "install": "restricted", "modify": "allowed", "translate": "unknown", "redistribute": "restricted"}
        self.assertEqual(self.handoff_doc(dict(item, rights=rights))["rights"], {"retrieval": "allowed", "install": "restricted",
                                                                                  "other": "modify=allowed;translate=unknown;redistribute=restricted"})
        self.assertEqual(self.handoff_doc(dict(item, rights={"acquire": "allowed"}))["rights"]["install"], "unknown")

    def handoff_doc(self, item):
        args = modops.argparse.Namespace(execute=True, max_mib=1, deadline_s=30, min_free_mib=0, local=[str(self.dir / "downloads")])
        run = modops._Acquirer(self.dir / "cache-type", args, {})
        run.folder = lambda *parts: self.dir / "handoffs-type"
        (self.dir / "handoffs-type").mkdir(exist_ok=True)
        written = run.handoff(item, modops._AcqStop("X", "ACQUIRE_NEXUS_MANUAL", "d", "NEEDS_HUMAN", url="https://p.example.org/x"))
        return supply.read_handoff(written["path"], written["sha256"])

    def test_external_file_requires_scan_hash_rights_and_exact_identity(self):
        data = b"owner supplied bytes" * 20
        doc, written = self.handoff(("SHA256", hashlib.sha256(data).hexdigest()), data)
        source = self.dir / "downloads" / doc["archive_name"]
        # rights first, before any byte is copied
        for rights in ({"retrieval": "unknown", "install": "allowed"}, {"retrieval": "allowed", "install": "restricted"}, {"retrieval": "allowed"}):
            with self.assertRaises(supply.LedgerError) as raised:
                self.admit(written, source, self.dir / "q-rights", rights_state=rights)
            self.assertEqual(raised.exception.code, "EXTERNAL_FILE_RIGHTS", rights)
            self.assertFalse((self.dir / "q-rights").exists(), "nothing is quarantined for an unestablished right")
        # a scan that found a threat, or that did not run, is a refusal; the quarantined copy stays as evidence
        threat = s6b_scan_record(exit_code=2, reason="NONZERO_EXIT", threats=["Test.Threat"])
        for n, bad in enumerate((s6b_runner(threat), mock.Mock(side_effect=ValueError("no scan")))):
            (self.dir / f"q-scan{n}").mkdir()
            with self.assertRaises(supply.LedgerError) as raised:
                self.admit(written, source, self.dir / f"q-scan{n}", scan_runner=bad)
            self.assertEqual(raised.exception.code, "EXTERNAL_FILE_SCAN")
            self.assertEqual((self.dir / f"q-scan{n}" / doc["archive_name"]).read_bytes(), data)
        # identity: another file with the right name and the wrong bytes
        other = self.dir / "other"
        other.mkdir()
        (other / doc["archive_name"]).write_bytes(data[:-1] + b"?")
        with self.assertRaises(supply.LedgerError) as raised:
            self.admit(written, other / doc["archive_name"], self.dir / "q-id")
        self.assertEqual(raised.exception.code, "EXTERNAL_FILE_IDENTITY")
        # all four hold: the file is quarantined under its marker, hashed with both digests, scanned clean and named exactly
        clean = s6b_runner()
        result = self.admit(written, source, self.dir / "q-ok", scan_runner=clean)
        self.assertTrue((self.dir / "q-ok" / supply.MARKER).is_file())
        self.assertEqual((result["observed_sha256"], result["observed_md5"], result["size"], result["scan"]),
                         (hashlib.sha256(data).hexdigest(), hashlib.md5(data, usedforsecurity=False).hexdigest(), len(data), "CLEAN"))
        clean.assert_called_once()
        self.assertTrue(os.path.samefile(clean.call_args.args[0][-1], self.dir / "q-ok" / doc["archive_name"]),
                        "Defender must read the quarantine copy, not the original")

    def test_unknown_handoff_rights_cannot_be_overridden_by_allowed_rights_state(self):
        data = b"separate install grant"
        for n, rights in enumerate(({"retrieval": "allowed", "install": "unknown", "other": "unknown"},
                                    {"retrieval": "unknown", "install": "allowed", "other": "unknown"},
                                    {"retrieval": "allowed", "install": "restricted", "other": "unknown"})):
            doc, written = self.handoff(("SHA256", hashlib.sha256(data).hexdigest()), data, rights=rights)
            q = self.dir / f"rights-{n}"
            with self.assertRaises(supply.LedgerError) as caught:
                self.admit(written, self.dir / "downloads" / doc["archive_name"], q,
                           rights_state={"retrieval": "allowed", "install": "allowed"})
            self.assertEqual(caught.exception.code, "EXTERNAL_FILE_RIGHTS")
            self.assertFalse(q.exists())

    def test_owner_supplied_disk_cap_refuses_before_quarantine_copy(self):
        data = b"charge before copy" * 100
        doc, written = self.handoff(("SHA256", hashlib.sha256(data).hexdigest()), data)
        source, q = self.dir / "downloads" / doc["archive_name"], self.dir / "capped"
        ap = modops.toolkit_sibling("autopilot")
        a = ap.Artifacts(self.dir, [], {}, {"disk_bytes": len(data) - 1}, checkpoint=lambda: None, check=lambda: None)
        with self.assertRaises(ap.Stop) as caught:
            self.admit(written, source, q, before_copy=a.charge)
        self.assertEqual(caught.exception.terminal, "CAP_REACHED")
        self.assertFalse(q.exists())
        self.assertEqual(source.read_bytes(), data)
        for over, code in (({"expected_size": None}, "EXTERNAL_EXPECTATION_MISSING"),
                           ({"expected_size": len(data) + 1}, "EXTERNAL_FILE_SIZE"),
                           ({"before_copy": None}, "EXTERNAL_FILE_RESERVATION"),
                           ({"before_mutation": None}, "EXTERNAL_FILE_RESERVATION")):
            with self.subTest(over=over), self.assertRaises(supply.LedgerError) as caught:
                self.admit(written, source, q, **over)
            self.assertEqual(caught.exception.code, code)
            self.assertFalse(q.exists())

    def test_owner_admission_links_partials_and_activity_never_start_a_copy(self):
        data = b"exact archive"
        doc, written = self.handoff(("SHA256", hashlib.sha256(data).hexdigest()), data)
        source, q = self.dir / "downloads" / doc["archive_name"], self.dir / "unsafe"
        link = source.with_name("hardlink.zip")
        os.link(source, link)
        with self.assertRaises(supply.LedgerError) as caught:
            self.admit(written, source, q)
        self.assertEqual(caught.exception.code, "EXTERNAL_FILE_UNSAFE")
        link.unlink()
        partial = source.with_name(source.name + ".part")
        partial.write_bytes(data)
        with self.assertRaises(supply.LedgerError) as caught:
            self.admit(written, partial, q)
        self.assertEqual(caught.exception.code, "EXTERNAL_FILE_NAME")
        def active():
            raise modops.ModopsError("OWNER_ACTIVE", "synthetic activity", "DEFER")
        with self.assertRaises(modops.ModopsError):
            self.admit(written, source, q, before_mutation=active)
        self.assertFalse(q.exists())
        self.assertEqual(source.read_bytes(), data)



class FakeArtifacts:
    """The part of the run's artifact store that the ledger helpers of tools/autopilot.py use."""

    def __init__(self, root):
        self.root, self.counters, self.checkpoints = Path(root), {}, 0

    def path(self, rel, mkdir=False):
        path = self.root / rel
        if mkdir:
            path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def checkpoint(self):
        self.checkpoints += 1

    files = {}

    def json(self, rel, value, stage):  # the part of Artifacts.json that the binding check reads back
        self.files[rel] = ap.canonical(value)
        return self.root / rel

    def read(self, rel):
        return self.files[rel]


class S6bRepairTests(S6bBase):
    def test_ledger_stops_are_never_an_entitlement_answer(self):
        self.plan("ex.lib")
        for bound in ("network_requests", "nexus_requests"):
            with self.subTest(bound=bound):
                self.net.calls.clear()
                code, man, rep, _ = self.acquire(self.ledger(f"zero-{bound}.json", **{bound: 0}), cache=f"c-{bound}", manifest=f"m-{bound}.json")
                item = self.h.item(man, "ex.lib")
                self.assertEqual((code, item["state"], item["code"], item["status"]), (1, "BUDGET_EXCEEDED", "ACQUIRE_BUDGET_EXCEEDED", "FAIL"))
                self.assertIn(bound, item["detail"])
                self.assertEqual((self.net.calls, self.evidence(rep)["handoffs"], rep["human_actions"]), ([], [], []), "no request, no handoff, no owner action")
        # a standing provider stop is a rate limit, not a missing entitlement
        stopped = self.ledger("stopped.json")
        stopped.stop_global({"provider": "api.example.invalid", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "headers": {}})
        code, man, rep, _ = self.acquire(supply.AcqLedger.load(stopped.path), cache="c-stop", manifest="m-stop.json")
        self.assertEqual((code, self.h.item(man, "ex.lib")["code"], self.evidence(rep)["handoffs"], self.net.calls), (4, "ACQUIRE_RATE_LIMITED", [], []))
        # and an unusable ledger fails the archive the same way
        with mock.patch.object(supply.AcqLedger, "charge_request", side_effect=supply.LedgerError("LEDGER_DIVERGED", "x")):
            entitlement = modops.nexus_entitlement
            with modops.acq_ledger_scope(self.ledger("broken.json")):
                with self.assertRaises(modops._AcqStop) as raised:
                    entitlement(KEY)
        self.assertEqual((raised.exception.code, raised.exception.status), ("ACQUIRE_LEDGER_INVALID", "FAIL"))

    def test_carry_never_raises_the_series_policy_and_acquire_checks_the_bound_predecessor(self):
        first = self.ledger("first.json", attempts=5)
        first.charge(attempts=1)
        caps = dict(first.caps)
        with self.assertRaises(supply.LedgerError) as raised:
            first.carry(self.dir / "raised.json", dict(caps, attempts=6))
        self.assertEqual(raised.exception.code, "LEDGER_POLICY_RAISED")
        self.assertFalse((self.dir / "raised.json").exists())
        lowered = first.carry(self.dir / "lowered.json", dict(caps, attempts=3, network_bytes=caps["network_bytes"] - 1))
        self.assertEqual((lowered.lowered, lowered.counters["attempts"], lowered.carried_from), (["attempts", "network_bytes"], 1, first.document()["sha256"]))
        again = lowered.carry(self.dir / "again.json")
        self.assertEqual(again.lowered, ["attempts", "network_bytes"], "what was lowered stays recorded")
        with self.assertRaises(supply.LedgerError):
            again.carry(self.dir / "again-raised.json", dict(lowered.caps, attempts=4))
        self.assertEqual(supply.AcqLedger.load(again.path).lowered, ["attempts", "network_bytes"])
        # acquire refuses a ledger that is not the bound one, and a fresh zero-spend ledger in a series that has a predecessor
        self.plan("ex.web")
        bound = supply.AcqLedger.load(lowered.path).document()["carried_from"]
        fresh = self.ledger("fresh.json")
        for ledger, wanted in ((fresh, bound), (supply.AcqLedger.load(lowered.path), "f" * 64), (supply.AcqLedger.load(lowered.path), "none")):
            with self.subTest(ledger=ledger.path.name, wanted=wanted[:6]):
                self.net.calls.clear()
                code, man, _, text = self.acquire(ledger, "--budget-carried-from", wanted, cache=f"c-{wanted[:4]}-{ledger.path.name}", manifest=f"m-{wanted[:4]}-{ledger.path.name}.json")
                self.assertEqual((code, man, self.net.calls), (1, None, []))
                self.assertIn("not the ledger the run is bound to", text)
        code, man, _, _ = self.acquire(supply.AcqLedger.load(lowered.path), "--budget-carried-from", bound, cache="c-ok", manifest="m-ok.json")
        self.assertEqual(code, 0)
        code, man, _, _ = self.acquire(fresh, "--budget-carried-from", "none", cache="c-none", manifest="m-none.json")
        self.assertEqual(code, 0, "a series-first ledger is bound by none")

    def test_tool_transfer_budget_exhaustion_makes_no_call_and_no_file(self):
        tc = ap.toolchain_module()
        data = BYTES["ex.web"]
        row = {"url": WEB_URL, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": "tool.7z"}

        class Attempt:
            opened = []

            @contextlib.contextmanager
            def file(self, path):
                self.opened.append(path)
                with open(path, "xb") as fh:
                    yield fh

            def finish(self, path):
                pass
        for bound in ("network_requests", "disk_bytes", "attempts", "download_bytes", "network_bytes"):
            with self.subTest(bound=bound):
                ledger = self.ledger(f"tool-{bound}.json", **{bound: 0 if bound in ("network_requests", "disk_bytes", "attempts") else len(data) // 2})
                self.net.calls.clear()
                Attempt.opened.clear()
                target = self.dir / f"tool-{bound}.7z"
                with modops.acq_ledger_scope(supply.AcqLedger.load(ledger.path)):
                    with self.assertRaises(tc.ToolchainError) as raised:
                        tc._selected_download(modops, row, target, Attempt(), lambda: None)
                if bound in ("network_requests", "disk_bytes", "attempts"):
                    self.assertEqual((self.net.calls, Attempt.opened, target.exists()), ([], [], False), "refused before any request and before any file exists")
                self.assertEqual(raised.exception.code, "SELECTED_BUDGET_EXCEEDED")  # the ledger stop of a transfer, never a selected hard stop
                self.assertIn(f"stops {bound}:", raised.exception.detail, "the exhausted counter is the named cause")
                self.assertLessEqual(supply.AcqLedger.load(ledger.path).counters[bound], max(0, ledger.caps[bound]))

    def test_pinned_downloads_charge_the_same_ledger(self):
        data = b"pinned seven zip bytes" * 40
        url = "https://github.com/example-owner/example-repo/releases/download/v1/7z.zip"
        digest = hashlib.sha256(data).hexdigest()
        self.net.routes[url] = lambda: Resp(body=data)
        # inside a ledger scope the shared ledger pays: attempt, exact disk reservation, request and every block
        ledger = self.ledger("pinned.json")
        with modops.acq_ledger_scope(supply.AcqLedger.load(ledger.path)) as active:
            modops._seven_zip_download(url, self.dir / "seven.zip", len(data), digest)
        counters = supply.AcqLedger.load(ledger.path).counters
        self.assertEqual((counters["attempts"], counters["disk_bytes"], counters["download_bytes"], counters["network_requests"]), (1, len(data), len(data), 1))
        self.assertGreaterEqual(counters["network_bytes"], len(data))
        # an exhausted ledger refuses before any request
        low = self.ledger("pinned-low.json", disk_bytes=len(data) - 1)
        self.net.calls.clear()
        with modops.acq_ledger_scope(supply.AcqLedger.load(low.path)):
            with self.assertRaises(modops.ModopsError) as raised:
                modops._seven_zip_download(url, self.dir / "seven2.zip", len(data), digest)
        self.assertEqual((raised.exception.code, self.net.calls, (self.dir / "seven2.zip.part").exists()), ("ACQUIRE_BUDGET_EXCEEDED", [], False))
        # outside any scope the download is bounded by its own exact pins, never uncapped
        seen = {}
        original = self.net.transport

        def transport(url_, headers, addresses, timeout):
            seen["caps"] = dict(modops.acq_ledger().caps)
            return original(url_, headers, addresses, timeout)
        self.assertIsNone(modops.acq_ledger())
        (self.dir / "stage").mkdir()
        with mock.patch.object(modops, "acquire_transport", transport):
            modops._seven_zip_download(url, self.dir / "stage" / "seven3.zip", len(data), digest)
        self.assertEqual((seen["caps"]["attempts"], seen["caps"]["download_bytes"], seen["caps"]["disk_bytes"]), (1, len(data), len(data)), "bounded by its own pins")
        self.assertLess(seen["caps"]["network_requests"], 20)
        self.assertIsNone(modops.acq_ledger())
        self.assertEqual(sorted(p.name for p in self.dir.glob(".*ledger*")) + (list(self.stops.iterdir()) if self.stops.exists() else []), [], "no counter file, and no stop without a rate limit")
        # the Pandora download is charged the same way
        recipe = {"asset": {"url": url, "size": len(data)}}
        stop = self.ledger("pandora-stop.json", disk_bytes=0)
        self.net.calls.clear()
        with modops.acq_ledger_scope(supply.AcqLedger.load(stop.path)):
            with self.assertRaises(modops.ModopsError) as raised:
                modops.pd_download(recipe, self.dir / "pandora.zip", {}, [], [10 ** 9], 5)
        self.assertEqual((raised.exception.code, self.net.calls, (self.dir / "pandora.zip").exists()), ("ACQUIRE_BUDGET_EXCEEDED", [], False))
        self.assertTrue(hasattr(modops.pd_download, "__wrapped__") and hasattr(modops._seven_zip_download, "__wrapped__"))

    def policy(self):
        return auto.load_policy(Path(__file__).resolve().parents[1] / auto.POLICY_PATH)

    def test_autopilot_opens_the_one_ledger_from_policy_and_series(self):
        policy = self.policy()
        spent = {"network_requests": 7, "network_bytes": 70, "nexus_requests": 2, "disk_bytes": 5, "download_bytes": 9, "attempts": 1, "exclusions": 0, "stage_seconds": 30}
        artifacts = FakeArtifacts(self.dir / "run1")
        ledger = ap.acq_ledger_open(artifacts, policy, spent)
        caps = policy[1]["caps"]
        self.assertEqual(ledger.caps, {k: caps["stage_wall_seconds" if k == "stage_seconds" else k] for k in supply.LEDGER_COUNTERS})
        self.assertEqual(ledger.counters, spent, "all eight dimensions retain their prior series spend")
        self.assertEqual(ledger.carried_from, ap.digest(ap.canonical(spent)))
        self.assertTrue((self.dir / "run1" / ap.LEDGER_REL).is_file())
        binding = artifacts.acq_ledger_binding
        self.assertEqual((binding["series"], binding["policy_sha256"], binding["carried_from"], binding["ledger_sha256"]),
                         (ledger.series, ledger.policy_sha256, ledger.carried_from, ledger.document()["sha256"]))
        self.assertIs(ap.acq_ledger_open(artifacts, policy, spent), ledger, "one ledger per run")
        first = ap.acq_ledger_open(FakeArtifacts(self.dir / "run0"), policy, None)
        self.assertEqual((first.carried_from, sum(first.counters.values())), (None, 0))
        # the run's own summary counters mirror what the ledger spent, once
        ledger.charge(network_requests=3, network_bytes=11, download_bytes=4)  # a local copy is ledger spend but not a network download of the run
        ap.sync_acq_ledger(artifacts)
        ap.sync_acq_ledger(artifacts)
        self.assertEqual((artifacts.counters["network_requests"], artifacts.counters["network_bytes"], artifacts.counters.get("download_bytes", 0)), (3, 11, 4))  # download_bytes of the ledger reach the run counters (a local copy never charges it)
        self.assertEqual(artifacts.checkpoints, 2)
        # the next explicit run carries the predecessor ledger: same series, every counter, and caps that may not be raised
        successor = ap.acq_ledger_open(FakeArtifacts(self.dir / "run2"), policy, ledger.counters, ledger.path)
        self.assertEqual((successor.series, successor.counters, successor.carried_from), (ledger.series, ledger.counters, supply.AcqLedger.load(ledger.path).document()["sha256"]))
        lowered = ledger.carry(self.dir / "lowered-pred.json", dict(ledger.caps, attempts=ledger.caps["attempts"] - 1))
        with self.assertRaises(ap.Stop) as raised:
            ap.acq_ledger_open(FakeArtifacts(self.dir / "run3"), policy, spent, lowered.path)
        self.assertEqual(raised.exception.code, "AUTOPILOT_SERIES_LEDGER_INVALID")

    def test_a_following_run_waits_for_the_recorded_reset(self):
        policy = self.policy()
        ledger = ap.acq_ledger_open(FakeArtifacts(self.dir / "run1"), policy, None)
        now = 10 ** 9 + 5
        for reset, ok in ((now + 100, False), (None, False), (now - 1, True)):
            with self.subTest(reset=reset):
                path = self.dir / f"pred-{reset}.json"
                led = supply.AcqLedger.create(path, ledger.caps, ledger.counters, series=ledger.series)
                led.stop_global({"provider": "api.example.invalid", "status": 429, "reset_epoch": reset, "recorded_epoch": 1, "headers": {}})
                with mock.patch.object(ap.time, "time", return_value=now):
                    if ok:
                        self.assertIsNotNone(ap.series_ledger_gate(path, {}, policy))
                        successor = ap.acq_ledger_open(FakeArtifacts(self.dir / f"run-{reset}"), policy, {}, path)
                        self.assertIsNone(successor.stop, "the passed stop is released in the carried copy")
                        self.assertIsNotNone(supply.AcqLedger.load(path).stop, "the predecessor file is never rewritten")
                    else:
                        with self.assertRaises(ap.Stop) as raised:
                            ap.series_ledger_gate(path, {}, policy)
                        self.assertEqual((raised.exception.code, raised.exception.terminal, raised.exception.exit_code), ("RATE_LIMITED", "RATE_LIMITED", 4))
                        with self.assertRaises(ap.Stop) as opened:
                            ap.acq_ledger_open(FakeArtifacts(self.dir / f"run-{reset}"), policy, {}, path)
                        self.assertEqual(opened.exception.terminal, "RATE_LIMITED")
        with self.assertRaises(ap.Stop) as bad:
            ap.series_ledger_gate(self.dir / "missing-ledger.json", {}, policy)
        self.assertEqual(bad.exception.code, "AUTOPILOT_SERIES_LEDGER_INVALID")


    def test_capture_spend_and_ledger_spend_share_one_cap(self):
        policy = self.policy()
        for key in ("network_requests", "attempts", "exclusions"):
            cap = policy[1]["caps"][key]
            for carry in (False, True):
                with self.subTest(counter=key, predecessor=carry):
                    prior = dict.fromkeys(supply.LEDGER_COUNTERS, 0)
                    prior[key] = cap - 2
                    pred = ap.acq_ledger_open(FakeArtifacts(self.dir / f"{key}-pred-{carry}"), policy, prior)
                    art = FakeArtifacts(self.dir / f"{key}-run-{carry}")
                    art.counters[key] = 1
                    ledger = ap.acq_ledger_open(art, policy, prior, pred.path if carry else None)
                    self.assertEqual(ledger.counters[key], cap - 1)
                    ledger.charge(**{key: 1})
                    with self.assertRaises(supply.LedgerError) as raised:
                        ledger.charge(**{key: 1})
                    self.assertEqual((raised.exception.code, raised.exception.bound), ("ACQ_BUDGET_EXCEEDED", key))
                    ap.sync_acq_ledger(art)
                    self.assertEqual(art.counters[key], 2)
                    full = FakeArtifacts(self.dir / f"{key}-full-{carry}")
                    full.counters[key] = 2
                    spent = ap.acq_ledger_open(full, policy, prior, pred.path if carry else None)
                    with self.assertRaises(supply.LedgerError):
                        spent.charge(**{key: 1})

    def test_the_ledger_download_bytes_reach_the_next_series_baseline(self):
        policy = self.policy()
        first = FakeArtifacts(self.dir / "first")
        ledger = ap.acq_ledger_open(first, policy, None)
        ledger.charge(download_bytes=7, network_bytes=9, network_requests=2, nexus_requests=1, disk_bytes=3)
        ap.sync_acq_ledger(first)
        self.assertEqual(first.counters, {"network_requests": 2, "nexus_requests": 1, "network_bytes": 9, "download_bytes": 7})
        self.assertNotIn("disk_bytes", first.counters, "child disk is never mirrored into Artifacts")
        total = 3
        reservation = total + len(modops.ACQ_CACHE_ID)
        first.caps = ap.policy_caps(policy)
        first._reservation = None
        ap.Artifacts.charge(first, reservation)
        ap.sync_acq_ledger(first)
        self.assertEqual(first.counters["disk_bytes"], reservation, "the actual archive-plus-marker reservation is counted exactly once")
        baseline = {k: first.counters.get(k, 0) for k in ap.COUNTERS}
        self.assertTrue(ap.valid_series_spent(baseline))
        second = ap.acq_ledger_open(FakeArtifacts(self.dir / "second"), policy, baseline)
        self.assertEqual((second.counters["download_bytes"], second.counters["disk_bytes"]), (7, reservation))
        third = ap.acq_ledger_open(FakeArtifacts(self.dir / "third"), policy, baseline, ledger.path)
        self.assertEqual((third.counters["download_bytes"], third.counters["disk_bytes"]), (7, total))
        # a local copy is ledger disk spend only: it is no download of the run
        self.plan("ex.local")
        code, man, *_ = self.acquire(self.ledger("local.json"), cache="c-local", manifest="m-local.json")
        self.assertEqual(code, 0)
        self.assertEqual(supply.AcqLedger.load(self.dir / "local.json").counters["download_bytes"], 0)

    def test_acquire_refuses_any_ledger_file_but_the_bound_one(self):
        self.plan("ex.web")
        bound = self.ledger("bound.json")
        bound.charge(attempts=1)  # the bound ledger has spent something, so a zero-spend replacement differs
        genuine = supply.AcqLedger.load(bound.path)
        digest = genuine.document()["sha256"]
        forged = supply.AcqLedger.create(self.dir / "forged.json", genuine.caps, None, series=genuine.series, carried_from=genuine.carried_from)
        self.assertEqual(forged.counters, dict.fromkeys(supply.LEDGER_COUNTERS, 0))
        for ledger, wanted in ((forged, digest), (genuine, "0" * 64)):
            with self.subTest(ledger=ledger.path.name):
                self.net.calls.clear()
                code, man, _, text = self.acquire(supply.AcqLedger.load(ledger.path), "--budget-ledger-sha256", wanted, cache=f"c-{ledger.path.stem}", manifest=f"m-{ledger.path.stem}.json")
                self.assertEqual((code, man, self.net.calls), (1, None, []))
                self.assertIn("not the exact ledger file", text)
        code, man, *_ = self.acquire(genuine, "--budget-ledger-sha256", digest, cache="c-ok", manifest="m-ok.json")
        self.assertEqual(code, 0)

    def test_autopilot_checks_the_ledger_the_child_handed_back(self):
        policy = self.policy()
        art = FakeArtifacts(self.dir / "run")
        ledger = ap.acq_ledger_open(art, policy, {"network_requests": 5, "network_bytes": 1, "nexus_requests": 0, "disk_bytes": 0})
        ledger.charge(attempts=1)
        before = supply.AcqLedger.load(ledger.path)
        ap.acq_reload_check(before, supply.AcqLedger.load(ledger.path))  # unchanged: fine
        grown = supply.AcqLedger.load(ledger.path)
        grown.charge(network_requests=1)
        ap.acq_reload_check(before, grown, {"series": grown.series, "counters": grown.counters, "stop": None})
        with self.assertRaises(ap.Stop) as missing:
            ap.acq_reload_check(before, grown)
        self.assertEqual(missing.exception.code, "AUTOPILOT_SERIES_LEDGER_INVALID")
        forged = supply.AcqLedger(before.caps, None, series=before.series, carried_from=before.carried_from, sequence=before.sequence + 5)  # zero spend, higher sequence
        other_caps = supply.AcqLedger(dict(before.caps, attempts=before.caps["attempts"] - 1), before.counters, series=before.series, carried_from=before.carried_from,
                                      sequence=before.sequence + 1)
        stale = supply.AcqLedger(before.caps, before.counters, series=before.series, carried_from=before.carried_from, sequence=before.sequence - 1)
        foreign = supply.AcqLedger(before.caps, before.counters, series="a" * 64, carried_from=before.carried_from, sequence=before.sequence + 1)
        for name, bad in (("zero-spend swap", forged), ("other caps", other_caps), ("rolled-back sequence", stale), ("other series", foreign)):
            with self.subTest(name):
                with self.assertRaises(ap.Stop) as raised:
                    ap.acq_reload_check(before, bad, {"series": bad.series, "counters": bad.counters, "stop": None})
                self.assertEqual((raised.exception.code, raised.exception.terminal), ("AUTOPILOT_SERIES_LEDGER_INVALID", "HARD_STOP"))
        # the binding artifact must be the one on record and must match the ledger
        art.acq_ledger_binding_rel = "selected/ledger-binding.json"
        art.json(art.acq_ledger_binding_rel, art.acq_ledger_binding, "selected-tools")
        ap.acq_binding_check(art, before)
        for bad in (forged, foreign):
            if bad.series != before.series:
                with self.assertRaises(ap.Stop):
                    ap.acq_binding_check(art, bad)
        art.files[art.acq_ledger_binding_rel] = ap.canonical(dict(art.acq_ledger_binding, series="b" * 64))
        with self.assertRaises(ap.Stop):
            ap.acq_binding_check(art, before)

    def test_a_selected_tool_ledger_stop_maps_to_its_own_terminal_or_code(self):
        self.assertEqual(ap.SELECTED_ACQ_STOPS["SELECTED_RATE_LIMITED"], ("RATE_LIMITED", "RATE_LIMITED", 4))
        self.assertEqual(ap.SELECTED_ACQ_STOPS["SELECTED_BUDGET_EXCEEDED"][0:2], ("ACQUIRE_BUDGET_EXCEEDED", "HARD_STOP"))
        self.assertEqual(ap.SELECTED_ACQ_STOPS["SELECTED_LEDGER_INVALID"][0:2], ("ACQUIRE_LEDGER_INVALID", "HARD_STOP"))
        tc = ap.toolchain_module()
        row = {"url": WEB_URL, "bytes": 10, "sha256": "0" * 64, "file": "t.7z"}
        ledger = self.ledger("stopped-tool.json")
        ledger.stop_global({"provider": "api.example.invalid", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "headers": {}})
        with modops.acq_ledger_scope(supply.AcqLedger.load(ledger.path)):
            with self.assertRaises(tc.ToolchainError) as raised:
                tc._selected_download(modops, row, self.dir / "t.7z", mock.Mock(), lambda: None)
        self.assertEqual(raised.exception.code, "SELECTED_RATE_LIMITED")
        self.assertEqual(self.net.calls, [])
        with mock.patch.object(supply.AcqLedger, "charge", side_effect=supply.LedgerError("LEDGER_DIVERGED", "x")):
            with modops.acq_ledger_scope(self.ledger("bad-tool.json")):
                with self.assertRaises(tc.ToolchainError) as raised:
                    tc._selected_download(modops, row, self.dir / "t2.7z", mock.Mock(), lambda: None)
        self.assertEqual(raised.exception.code, "SELECTED_LEDGER_INVALID")

    PIN_URL = "https://github.com/example-owner/example-repo/releases/download/v1/7z.zip"
    PIN_DATA = b"pinned seven zip bytes" * 40

    def pinned(self, root, name, **kw):
        folder = self.dir / root / "stage"
        folder.mkdir(parents=True, exist_ok=True)
        return modops._seven_zip_download(self.PIN_URL, folder / name, len(self.PIN_DATA), hashlib.sha256(self.PIN_DATA).hexdigest())

    def limited(self):
        self.net.routes[self.PIN_URL] = lambda: Resp(429, b"slow down", headers={"Retry-After": "120", "Date": "Sun, 01 Nov 2026 12:00:00 GMT"})
        with self.assertRaises(modops.ModopsError) as first:
            self.pinned("root-a", "a.zip")
        self.assertEqual(first.exception.code, "ACQUIRE_RATE_LIMITED")
        self.net.routes[self.PIN_URL] = lambda: Resp(body=self.PIN_DATA)
        return int(datetime.datetime(2026, 11, 1, 12, 2, tzinfo=datetime.UTC).timestamp())

    def test_a_recorded_rate_limit_is_met_by_the_next_invocation_with_another_root(self):
        reset = self.limited()
        (record,) = list(self.stops.iterdir())
        self.assertRegex(record.name, r"stop-github\.com-[0-9a-f]{32}\.json")
        doc = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual((doc["schema"], doc["provider"], doc["status"], doc["reset_epoch"]), ("modops.provider-stop.v1", "github.com", 429, reset))
        self.assertNotIn("apikey", record.read_text(encoding="utf-8"))
        self.assertEqual(self.net.urls(), [self.PIN_URL])
        self.net.calls.clear()
        with mock.patch.object(modops.time, "time", return_value=reset - 1):
            with self.assertRaises(modops.ModopsError) as second:
                self.pinned("root-b", "b.zip")  # another root: the record is per user, not per owned tree
        self.assertEqual((second.exception.code, second.exception.status, self.net.calls), ("ACQUIRE_RATE_LIMITED", "DEFER", []))
        self.assertEqual([p.name for p in (self.dir / "root-a").rglob("*") if p.name.startswith(".")], [], "nothing is written inside an owned root")
        self.assertEqual(list((self.dir / "root-a" / "stage").iterdir()), [])

    def test_an_expired_stop_is_retired_by_rename_and_the_request_goes_ahead(self):
        reset = self.limited()
        (record,) = list(self.stops.iterdir())
        original = record.read_bytes()
        with mock.patch.object(modops.time, "time", return_value=reset + 1):
            self.pinned("root-b", "b.zip")
        self.assertEqual(self.net.urls(), [self.PIN_URL, self.PIN_URL])
        names = sorted(p.name for p in self.stops.iterdir())
        self.assertEqual(len(names), 1)
        self.assertRegex(names[0], r"stop-github\.com-[0-9a-f]{32}\.released-[0-9a-f]{32}")
        self.assertEqual((self.stops / names[0]).read_bytes(), original, "retired, never deleted or rewritten")
        self.assertFalse(record.exists())

    def test_provider_stop_records_that_are_unsafe_malformed_or_without_a_reset_refuse(self):
        reset = self.limited()
        (record,) = list(self.stops.iterdir())
        good = record.read_bytes()
        now = reset + 10 ** 6
        alias = self.dir / "alias-of-record"
        os.link(record, alias)  # a second name: nlink 2
        with mock.patch.object(modops.time, "time", return_value=now):
            with self.assertRaises(modops.ModopsError) as linked:
                self.pinned("root-b", "b.zip")
        self.assertEqual(linked.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
        alias.unlink()
        for label, content in (("not json", b"{ not json"), ("wrong provider", good.replace(b"github.com", b"example.org")), ("missing field", b'{"schema": "modops.provider-stop.v1"}'),
                               ("string reset", good.replace(str(reset).encode(), b'"soon"'))):
            with self.subTest(label):
                record.write_bytes(content)
                with mock.patch.object(modops.time, "time", return_value=now):
                    with self.assertRaises(modops.ModopsError) as bad:
                        self.pinned("root-b", "b.zip")
                self.assertEqual((bad.exception.code, self.net.urls()[1:]), ("ACQUIRE_PROVIDER_STOP_INVALID", []))
        # a record that names no reset never passes, whatever the clock says
        doc = json.loads(good)
        record.write_bytes(json.dumps(dict(doc, reset_epoch=None)).encode("utf-8"))
        with mock.patch.object(modops.time, "time", return_value=now):
            with self.assertRaises(modops.ModopsError) as missing:
                self.pinned("root-b", "b.zip")
        self.assertEqual((missing.exception.code, self.net.urls()[1:]), ("ACQUIRE_RATE_LIMITED", []))
        self.assertIn(record.name, [p.name for p in self.stops.iterdir()], "still there: never retired by passing time")
        # Model a reparse-tagged regular file so the link guard, not the file-type guard, must refuse.
        record.write_bytes(good)
        real_lstat = os.lstat
        def linked_stat(path, *args, **kwargs):
            st = real_lstat(path, *args, **kwargs)
            if Path(path) == record:
                return types.SimpleNamespace(st_mode=st.st_mode, st_nlink=st.st_nlink, st_size=st.st_size, st_file_attributes=modops.stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return st
        with mock.patch.object(supply.os, "lstat", side_effect=linked_stat), mock.patch.object(modops.time, "time", return_value=now):
            with self.assertRaises(modops.ModopsError) as symlinked:
                self.pinned("root-b", "b.zip")
        self.assertEqual((symlinked.exception.code, self.net.urls()[1:]), ("ACQUIRE_PROVIDER_STOP_INVALID", []))

    def test_provider_stop_folder_survives_production_model_environment_scrub(self):
        env = {k: v for k, v in os.environ.items() if k not in ("MODOPS_PROVIDER_STOP_DIR", "MODOPS_NO_MODEL_CONFIG")}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(auto, "_local_appdata", return_value=self.dir):
            self.assertEqual(supply.provider_stop_dir(), self.dir / "SkyrimModOps" / "provider-stops")
            previous = ap.scrub_model_environment()
            try:
                self.assertEqual(os.environ["MODOPS_NO_MODEL_CONFIG"], "1")
                self.assertEqual(supply.provider_stop_dir(), self.dir / "SkyrimModOps" / "provider-stops")
            finally:
                ap.restore_model_environment(previous)

    def test_invalid_provider_stop_folder_or_provider_refuses_before_request_and_record(self):
        stop = {"status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "evidence": {}}
        for case in ("relative", "unresolved", "provider"):
            with self.subTest(case=case), mock.patch.dict(os.environ, dict(os.environ), clear=True):
                if case == "relative":
                    os.environ["MODOPS_PROVIDER_STOP_DIR"] = "relative-stops"
                elif case == "unresolved":
                    os.environ.pop("MODOPS_PROVIDER_STOP_DIR", None)
                provider = "invalid/provider" if case == "provider" else "github.com"
                with mock.patch.object(auto, "_local_appdata", return_value=None):
                    self.assertEqual(supply.provider_stop_problem(provider, 1)[0], "ACQUIRE_PROVIDER_STOP_INVALID")
                    with self.assertRaises(supply.LedgerError) as record:
                        supply.record_provider_stop(provider, stop)
                    self.assertEqual(record.exception.code, "ACQUIRE_PROVIDER_STOP_UNRECORDED")
                    with self.assertRaises(modops.ModopsError) as transfer:
                        with modops.acq_download_scope(10, provider):
                            modops.acquire_get(self.PIN_URL, budget=modops._AcqBudget(30, "invalid folder"))
                    self.assertEqual(transfer.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
        self.assertEqual(self.net.calls, [])
        self.assertFalse(self.stops.exists())

    def test_provider_stop_folder_failures_refuse_without_requests(self):
        stop = {"status": 429, "reset_epoch": 2**39, "recorded_epoch": 1000, "evidence": {}}
        self.stops.write_bytes(b"not a directory")
        with self.assertRaises(modops.ModopsError) as transfer:
            self.pinned("file-folder", "pin.zip")
        self.assertEqual(transfer.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
        with self.assertRaises(supply.LedgerError) as record:
            supply.record_provider_stop("github.com", stop)
        self.assertEqual(record.exception.code, "ACQUIRE_PROVIDER_STOP_UNRECORDED")
        self.stops.unlink()

        target = self.dir / "target-stops"
        target.mkdir()
        with mock.patch.dict(os.environ, {"MODOPS_PROVIDER_STOP_DIR": str(target)}):
            supply.record_provider_stop("github.com", stop)
        try:
            self.stops.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest("directory symlinks unavailable: " + str(exc))
        for label in ("linked", "dangling"):
            with self.subTest(label=label):
                if label == "dangling":
                    self.stops.unlink()
                    self.stops.symlink_to(self.dir / "missing-target", target_is_directory=True)
                with self.assertRaises(modops.ModopsError) as transfer:
                    self.pinned(label, "pin.zip")
                self.assertEqual(transfer.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
                with self.assertRaises(supply.LedgerError) as record:
                    supply.record_provider_stop("github.com", stop)
                self.assertEqual(record.exception.code, "ACQUIRE_PROVIDER_STOP_UNRECORDED")
        self.assertEqual(self.net.calls, [])

    def test_provider_stop_reparse_directory_is_not_followed(self):
        stop = {"status": 429, "reset_epoch": 2**39, "recorded_epoch": 1000, "evidence": {}}
        self.stops.mkdir()
        supply.record_provider_stop("github.com", stop)
        real_lstat = os.lstat
        def linked_stat(path, *args, **kwargs):
            st = real_lstat(path, *args, **kwargs)
            if Path(path) == self.stops:
                return types.SimpleNamespace(st_mode=st.st_mode, st_file_attributes=modops.stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return st
        with mock.patch.object(supply.os, "lstat", side_effect=linked_stat):
            with self.assertRaises(modops.ModopsError) as transfer:
                self.pinned("reparse", "pin.zip")
            self.assertEqual(transfer.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
            with self.assertRaises(supply.LedgerError) as record:
                supply.record_provider_stop("github.com", stop)
            self.assertEqual(record.exception.code, "ACQUIRE_PROVIDER_STOP_UNRECORDED")
        self.assertEqual(self.net.calls, [])

    def test_dangling_provider_stop_link_refuses_without_requests(self):
        stop = {"status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "evidence": {}}
        real_lstat = os.lstat
        def dangling(path, *args, **kwargs):
            if Path(path) == self.stops:
                return types.SimpleNamespace(st_mode=stat.S_IFLNK | 0o777)
            return real_lstat(path, *args, **kwargs)
        with mock.patch.object(supply.os, "lstat", side_effect=dangling):
            with self.assertRaises(modops.ModopsError) as transfer:
                self.pinned("dangling", "pin.zip")
            self.assertEqual(transfer.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
            with self.assertRaises(supply.LedgerError) as record:
                supply.record_provider_stop("github.com", stop)
            self.assertEqual(record.exception.code, "ACQUIRE_PROVIDER_STOP_UNRECORDED")
        self.assertEqual(self.net.calls, [])

    def test_provider_stop_folder_io_errors_refuse_without_requests(self):
        stop = {"status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "evidence": {}}
        self.stops.mkdir()
        real_lstat = os.lstat
        def inaccessible(path, *args, **kwargs):
            if Path(path) == self.stops:
                raise PermissionError("denied")
            return real_lstat(path, *args, **kwargs)
        for operation in ("lstat", "listdir"):
            with self.subTest(operation=operation), mock.patch.object(supply.os, operation, side_effect=inaccessible if operation == "lstat" else PermissionError("denied")):
                with self.assertRaises(modops.ModopsError) as transfer:
                    self.pinned("io-" + operation, "pin.zip")
                self.assertEqual(transfer.exception.code, "ACQUIRE_PROVIDER_STOP_INVALID")
        with mock.patch.object(supply.os, "lstat", side_effect=inaccessible):
            with self.assertRaises(supply.LedgerError) as record:
                supply.record_provider_stop("github.com", stop)
            self.assertEqual(record.exception.code, "ACQUIRE_PROVIDER_STOP_UNRECORDED")
        self.assertEqual(self.net.calls, [])

    def test_standalone_stop_blocks_scoped_selected_and_pinned_transfers(self):
        reset = self.limited()
        self.net.calls.clear()
        tc = ap.toolchain_module()
        row = {"url": self.PIN_URL, "bytes": len(self.PIN_DATA), "sha256": hashlib.sha256(self.PIN_DATA).hexdigest()}
        ledger = self.ledger()
        before = ledger.document()
        with mock.patch.object(modops.time, "time", return_value=reset - 1), modops.acq_ledger_scope(ledger):
            with self.assertRaises(tc.ToolchainError) as selected:
                tc._selected_download(modops, row, self.dir / "selected.zip", mock.Mock(), lambda: None)
            self.assertEqual(selected.exception.code, "SELECTED_RATE_LIMITED")
            with self.assertRaises(modops.ModopsError) as pinned:
                self.pinned("scoped", "pin.zip")
            self.assertEqual(pinned.exception.code, "ACQUIRE_RATE_LIMITED")
            self.assertIs(modops.acq_ledger(), ledger)
        self.assertEqual((self.net.calls, ledger.document()), ([], before))
        self.assertFalse((self.dir / "selected.zip").exists())

    def test_scoped_selected_rate_limit_blocks_later_standalone_transfer(self):
        tc = ap.toolchain_module()
        row = {"url": self.PIN_URL, "bytes": len(self.PIN_DATA), "sha256": hashlib.sha256(self.PIN_DATA).hexdigest()}
        self.net.routes[self.PIN_URL] = lambda: Resp(302, headers={"Location": GH_BLOB["ex.gh"]})
        self.net.routes[GH_BLOB["ex.gh"]] = lambda: Resp(429, b"slow down", headers={"Retry-After": "120", "Date": "Sun, 01 Nov 2026 12:00:00 GMT"})
        ledger = self.ledger()
        with modops.acq_ledger_scope(ledger):
            with self.assertRaises(tc.ToolchainError) as selected:
                tc._selected_download(modops, row, self.dir / "selected.zip", mock.Mock(), lambda: None)
            self.assertEqual(selected.exception.code, "SELECTED_RATE_LIMITED")
            self.assertIs(modops.acq_ledger(), ledger)
        (record,) = list(self.stops.iterdir())
        doc = json.loads(record.read_bytes())
        self.assertEqual((doc["provider"], doc["status"]), ("github.com", 429))
        self.assertEqual(ledger.stop["provider"], "objects.example.net", "the ledger retains the answering host; the per-user stop covers the original transfer route")
        self.net.calls.clear()
        with mock.patch.object(modops.time, "time", return_value=doc["reset_epoch"] - 1):
            with self.assertRaises(modops.ModopsError) as later:
                self.pinned("later", "pin.zip")
        self.assertEqual((later.exception.code, self.net.calls), ("ACQUIRE_RATE_LIMITED", []))

    def test_provider_stop_failures_are_selected_hard_stops(self):
        tc = ap.toolchain_module()
        row = {"url": self.PIN_URL, "bytes": len(self.PIN_DATA), "sha256": hashlib.sha256(self.PIN_DATA).hexdigest()}
        for code in ("ACQUIRE_PROVIDER_STOP_INVALID", "ACQUIRE_PROVIDER_STOP_UNRECORDED"):
            with self.subTest(code=code), mock.patch.object(modops, "acq_download_scope", side_effect=modops.ModopsError(code, "refused")):
                with self.assertRaises(tc.ToolchainError) as raised:
                    tc._selected_download(modops, row, self.dir / "refused.zip", mock.Mock(), lambda: None)
                self.assertEqual(ap.SELECTED_ACQ_STOPS[raised.exception.code], (code, "HARD_STOP", 1))
        self.assertEqual(self.net.calls, [])

    def test_failed_provider_stop_recording_is_a_hard_failure(self):
        self.net.routes[self.PIN_URL] = lambda: Resp(429, b"slow down", headers={"Retry-After": "120"})
        with mock.patch.object(supply, "record_provider_stop", side_effect=supply.LedgerError("ACQUIRE_PROVIDER_STOP_UNRECORDED", "unresolved")):
            with self.assertRaises(modops.ModopsError) as raised:
                self.pinned("record-failed", "pin.zip")
        self.assertEqual((raised.exception.code, raised.exception.status), ("ACQUIRE_PROVIDER_STOP_UNRECORDED", "FAIL"))
        self.assertEqual(self.net.urls(), [self.PIN_URL])

    def test_acquire_defer_mid_loop_still_reports_final_ledger(self):
        self.plan("ex.web")
        ledger = self.ledger()
        def defer(acquirer, item):
            modops.acq_ledger().charge(attempts=1)
            modops.acq_ledger().stop_global({"provider": "example.org", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "headers": {}})
            raise modops.ModopsError("OWNER_ACTIVE", "synthetic mid-loop deferral", "DEFER")
        with mock.patch.object(modops._Acquirer, "item", defer):
            code, man, rep, _ = self.acquire(ledger)
        ended = supply.AcqLedger.load(ledger.path)
        self.assertEqual((code, man), (4, None))
        evidence = self.evidence(rep)["ledger"]
        self.assertEqual(evidence["counters"], ended.counters)
        self.assertEqual(evidence["counters"]["attempts"], 1)
        self.assertEqual(evidence["stop"], {k: ended.stop[k] for k in ("provider", "status", "reset_epoch", "recorded_epoch")})

    def test_two_recorders_both_leave_a_stop(self):
        stop = {"provider": "github.com", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000, "evidence": {"headers": {}}}
        # two invocations that both passed the pre-check before either recorded: each leaves its own record, none is lost or overwritten
        self.assertIsNone(supply.provider_stop_problem("github.com", 1500))
        self.assertIsNone(supply.provider_stop_problem("github.com", 1500))
        first, second = supply.record_provider_stop("github.com", stop), supply.record_provider_stop("github.com", stop)
        self.assertNotEqual(first, second)
        self.assertEqual(len(list(self.stops.iterdir())), 2)
        # and truly concurrent recorders
        errors = []

        def record():
            try:
                for _ in range(25):
                    supply.record_provider_stop("github.com", stop)
            except Exception as exc:  # pragma: no cover
                errors.append(exc)
        threads = [threading.Thread(target=record) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((errors, len(list(self.stops.iterdir()))), ([], 52))
        self.assertEqual(supply.provider_stop_problem("github.com", 1500)[0], "ACQUIRE_RATE_LIMITED")
        self.assertIsNone(supply.provider_stop_problem("example.org", 1500), "another provider is not stopped")
        self.assertIsNone(supply.provider_stop_problem("github.com", 2000))  # all expired: each is retired by rename
        self.assertEqual(sum(".released-" in p.name for p in self.stops.iterdir()), 52)

    def test_ledger_attempts_and_exclusions_share_the_series_allowance(self):
        policy = self.policy()
        spent = {"network_requests": 7, "network_bytes": 70, "nexus_requests": 2, "disk_bytes": 5, "download_bytes": 9, "attempts": 4, "exclusions": 3, "stage_seconds": 30}
        first = FakeArtifacts(self.dir / "run1")
        first.counters = {"attempts": 1, "exclusions": 1}
        ledger = ap.acq_ledger_open(first, policy, spent)
        self.assertEqual((ledger.counters["attempts"], ledger.counters["exclusions"]), (5, 4))
        self.assertEqual(ledger.caps["attempts"], policy[1]["caps"]["attempts"])
        ledger.charge(attempts=2, exclusions=1, download_bytes=6)
        ap.sync_acq_ledger(first)
        ap.sync_acq_ledger(first)
        self.assertEqual(first.counters, {"attempts": 3, "exclusions": 2, "download_bytes": 6})
        baseline = {k: spent[k] + first.counters.get(k, 0) for k in spent}
        successor = ap.acq_ledger_open(FakeArtifacts(self.dir / "run2"), policy, baseline, ledger.path)
        self.assertEqual((successor.counters["attempts"], successor.counters["exclusions"], successor.counters["download_bytes"]), (7, 5, 15))
        self.assertEqual(supply.AcqLedger.load(ledger.path).counters["attempts"], 7, "the predecessor file is never rewritten")
        kept = supply.AcqLedger.load(ledger.path).carry(self.dir / "kept.json")
        self.assertEqual(kept.counters, ledger.counters)


class S6bBoundEvidenceTests(S6bBase):
    policy = S6bRepairTests.policy

    def bound(self):
        policy = self.policy()
        parent = self.dir.resolve() / "runs"
        prior = parent / "run-20261102T010203000Z-aaaaaaaa"
        ledger = ap.acq_ledger_open(FakeArtifacts(prior), policy, None)
        spent = dict.fromkeys(supply.LEDGER_COUNTERS, 0)
        return policy, parent, ledger, spent

    def test_cli_bound_predecessor_refuses_before_font_staging_and_run_claim(self):
        policy, parent, ledger, spent = self.bound()
        fresh = parent / "run-20261102T010204000Z-bbbbbbbb"
        target, downloads = self.dir / "target", self.dir / "downloads"
        flags = [word for k, v in spent.items() for word in ("--series-spent-" + k.replace("_", "-"), str(v))]
        triplet = ["--series-ledger", str(ledger.path), "--series-ledger-sha256", ap.digest(ledger.path.read_bytes()),
                   "--series-ledger-series", ledger.series]
        argv = ["autopilot", "--run", str(fresh), "--downloads", str(downloads), "--target-mo2", str(target), "--trial", "Fresh"]
        font = modops.toolkit_sibling("font_store")
        before = tree(self.dir)
        invalid = [(triplet[:2], 2), (triplet[2:], 2),
                   (triplet[:3] + ["A" * 64] + triplet[4:], 1),
                   (triplet[:3] + ["0" * 64] + triplet[4:], 1),
                   (triplet[:-1] + ["f" * 64], 1),
                   (["--series-ledger", str(ledger.path.parent / ".." / "acq-ledger" / "ledger.json")] + triplet[2:], 1),
                   (["--owner-handoff-sha256", "A" * 64], 2),
                   (["--owner-handoff-sha256", "a" * 64], 2),
                   (triplet + ["--owner-handoff-sha256", "a" * 64], 1),
                   (triplet + ["--owner-handoff-sha256", "a" * 64, "--observed-launch"], 2),
                   (triplet + ["--owner-handoff-sha256", "a" * 64, "--prior-qualification-sha256", "b" * 64], 2)]
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), \
                mock.patch.object(font, "stage_for_run", side_effect=AssertionError("staged invalid predecessor")) as staged:
            for options, expected in invalid:
                with self.subTest(options=options), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as stopped:
                        modops.main(argv + flags + options)
                    self.assertEqual(stopped.exception.code, expected)
                    self.assertFalse(fresh.exists())
                    self.assertEqual(tree(self.dir), before)
            for conflict in (["--recover-launch", "x", "--out", "y"], ["--verify-launch-marker", "x"], ["--observed-launch"]):
                with self.subTest(conflict=conflict), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as stopped:
                        modops.main(argv + ([] if conflict == ["--observed-launch"] else flags) + triplet + conflict)
                    self.assertEqual(stopped.exception.code, 1 if conflict == ["--observed-launch"] else 2)
            staged.assert_not_called()

    def test_cli_rejects_foreign_root_and_hardlinked_predecessor(self):
        policy, parent, ledger, spent = self.bound()
        foreign = ap.acq_ledger_open(FakeArtifacts(self.dir.resolve() / "foreign" /
            "run-20261102T010205000Z-cccccccc"), policy, None)
        foreign_root = foreign.path.parents[2]
        foreign_index = supply.acquisition_evidence_index(foreign_root, foreign, [], [])
        (foreign_root / supply.EVIDENCE_INDEX_REL).write_bytes(supply._canon(foreign_index) + b"\n")
        fresh = parent / "run-20261102T010204000Z-bbbbbbbb"
        target, downloads = self.dir / "target", self.dir / "downloads"
        flags = [word for k, v in spent.items() for word in ("--series-spent-" + k.replace("_", "-"), str(v))]
        argv = ["autopilot", "--run", str(fresh), "--downloads", str(downloads), "--target-mo2", str(target), "--trial", "Fresh"]
        link = self.dir / "linked-ledger.json"
        os.link(ledger.path, link)
        before = tree(self.dir)
        font = modops.toolkit_sibling("font_store")
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), \
                mock.patch.object(font, "stage_for_run", side_effect=AssertionError("staged invalid predecessor")) as staged:
            for invalid in (foreign, ledger):
                triplet = ["--series-ledger", str(invalid.path), "--series-ledger-sha256", ap.digest(invalid.path.read_bytes()),
                           "--series-ledger-series", invalid.series]
                with self.subTest(path=invalid.path), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as stopped:
                        modops.main(argv + flags + triplet)
                    self.assertEqual(stopped.exception.code, 1)
                self.assertFalse(fresh.exists())
                self.assertEqual(tree(self.dir), before)
            staged.assert_not_called()

    def test_series_ledger_cli_predecessor_preserves_r7_allowance_once(self):
        policy, parent, ledger, spent = self.bound()
        ledger.charge(attempts=3)
        ledger.charge(exclusions=2)
        spent.update(attempts=3, exclusions=2)
        old = ledger.path.read_bytes()
        index = supply.acquisition_evidence_index(ledger.path.parents[2], ledger, [], [])
        (ledger.path.parents[2] / supply.EVIDENCE_INDEX_REL).write_bytes(supply._canon(index) + b"\n")
        bound = ap.series_ledger_gate(ledger.path, spent, policy, sha256=ap.digest(old), series=ledger.series, runs_root=parent)
        fresh = FakeArtifacts(parent / "run-20261102T010204000Z-bbbbbbbb")
        carried = ap.acq_ledger_open(fresh, policy, spent, bound)
        self.assertEqual((carried.counters["attempts"], carried.counters["exclusions"]), (3, 2))
        carried.charge(attempts=1)
        self.assertEqual(carried.counters["attempts"], 4)
        self.assertEqual(ledger.path.read_bytes(), old)
        seeded = ap.acq_ledger_open(FakeArtifacts(parent / "run-20261102T010205000Z-cccccccc"), policy, spent)
        self.assertEqual((seeded.counters["attempts"], seeded.counters["exclusions"]), (3, 2))
        ledger.charge(attempts=1)
        result = ap.run_downloads(parent / "run-20261102T010206000Z-dddddddd", self.dir / "downloads", self.dir / "target", "Fresh", "1.7.104",
            series_spent=spent, series_ledger=bound, series_ledger_sha256=ap.digest(old), series_ledger_series=ledger.series)
        self.assertEqual((result["terminal"], result["exit"]), ("HARD_STOP", 1))
        self.assertFalse((parent / "run-20261102T010206000Z-dddddddd").exists())

    def test_cli_indexless_ledger_requires_matching_launcher_transfer(self):
        policy, parent, ledger, spent = self.bound()
        fresh = parent / "run-20261102T010204000Z-bbbbbbbb"
        target, downloads = self.dir.resolve() / "target", self.dir.resolve() / "downloads"
        target.mkdir()
        sha = ap.digest(ledger.path.read_bytes())
        ref = {"run_id": ledger.path.parents[2].name, "series": ledger.series, "sha256": sha, "index_sha256": None}
        prior = {"last_run_id": ref["run_id"], "last_trial_id": "Previous", "last_terminal": "DEFER",
                 "evidence_sha256": None, "ledger": ref, "handoff_sha256": None}
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(target), "downloads": str(downloads),
                    "run_id": fresh.name, "series_run_id": ref["run_id"], "trial_id": "Fresh",
                    "started_utc": "2026-11-02T01:02:03.0000000Z", "spent": spent, "predecessor": prior}
        flags = [word for k, v in spent.items() for word in ("--series-spent-" + k.replace("_", "-"), str(v))]
        triplet = ["--series-ledger", str(ledger.path), "--series-ledger-sha256", sha, "--series-ledger-series", ledger.series]
        argv = ["autopilot", "--run", str(fresh), "--downloads", str(downloads), "--target-mo2", str(target), "--trial", "Fresh"] + flags + triplet
        path = parent / "transfer.json"
        wrong = []
        for key, value in (("run_id", "run-20261102T010205000Z-cccccccc"), ("target", str(downloads)), ("trial_id", "Other"), ("extra", 1)):
            item = copy.deepcopy(transfer); item[key] = value; wrong.append(item)
        for key, value in (("handoff_sha256", "a" * 64), ("ledger", dict(ref, sha256="f" * 64)),
                           ("ledger", dict(ref, index_sha256="b" * 64))):
            item = copy.deepcopy(transfer); item["predecessor"][key] = value; wrong.append(item)
        settled = "run-20261102T010206000Z-dddddddd"
        settled_ledger = parent / settled / ap.LEDGER_REL
        settled_ledger.parent.mkdir(parents=True)
        settled_ledger.write_bytes(b"{}\n")
        older = copy.deepcopy(transfer); older["predecessor"]["last_run_id"] = settled; wrong.append(older)
        font = modops.toolkit_sibling("font_store")
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), \
                mock.patch.object(font, "stage_for_run", side_effect=AssertionError("invalid transfer reached staging")) as staged:
            for item in [None, b"{"] + wrong:
                if item is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(item if isinstance(item, bytes) else ap.canonical(item))
                before = tree(self.dir)
                output = io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as refused:
                        modops.main(argv)
                self.assertEqual(refused.exception.code, 1)
                self.assertIn("AUTOPILOT_SERIES_LEDGER_INVALID", output.getvalue())
                self.assertEqual(tree(self.dir), before)
                staged.assert_not_called()
        path.write_bytes(ap.canonical(transfer))
        bound = ap.series_ledger_gate(ledger.path, spent, policy, sha256=sha, series=ledger.series, runs_root=parent,
                                      run=fresh, downloads=downloads, target=target, trial="Fresh")
        self.assertEqual((bound.series, bound.path.read_bytes()), (ledger.series, ledger.path.read_bytes()))
        ledger.sequence += 1
        ledger.path.write_bytes(supply._canon(ledger.document()) + b"\n")
        before = tree(self.dir)
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), \
                mock.patch.object(font, "stage_for_run", side_effect=AssertionError("changed ledger reached staging")) as staged, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as refused:
                modops.main(argv)
            self.assertEqual(refused.exception.code, 1)
            staged.assert_not_called()
        self.assertEqual(tree(self.dir), before)

    def test_bound_ledger_standing_global_stop_is_read_only(self):
        policy, parent, ledger, spent = self.bound()
        index = supply.acquisition_evidence_index(ledger.path.parents[2], ledger, [], [])
        (ledger.path.parents[2] / supply.EVIDENCE_INDEX_REL).write_bytes(supply._canon(index) + b"\n")
        stop = {"provider": "api.nexusmods.com", "status": 429, "reset_epoch": None, "recorded_epoch": 1, "evidence": {}}
        supply.record_provider_stop(stop["provider"], stop)
        before = tree(self.stops)
        with self.assertRaises(ap.Stop) as blocked:
            ap.series_ledger_gate(ledger.path, spent, policy, sha256=ap.digest(ledger.path.read_bytes()), series=ledger.series, runs_root=parent)
        self.assertEqual((blocked.exception.terminal, blocked.exception.exit_code), ("RATE_LIMITED", 4))
        self.assertEqual(tree(self.stops), before)

    def test_qualification_transfer_is_closed_and_bound_before_staging(self):
        import contextlib
        import io
        _, parent, ledger, spent = self.bound()
        run = parent / "run-20261102T010204000Z-bbbbbbbb"
        target, downloads = self.dir.resolve() / "target", self.dir.resolve() / "downloads"
        target.mkdir(); self.assertTrue(downloads.is_dir())
        prior = {"last_run_id": ledger.path.parents[2].name, "last_trial_id": "Previous", "last_terminal": "NOT_QUALIFIED",
                 "evidence_sha256": "a" * 64, "ledger": None, "handoff_sha256": None}
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(target), "downloads": str(downloads),
                    "run_id": run.name, "series_run_id": prior["last_run_id"], "trial_id": "Current", "started_utc": "2026-11-02T01:02:03.0000000Z",
                    "spent": spent, "predecessor": prior}
        path = parent / "transfer.json"
        path.write_bytes(ap.canonical(transfer))
        proof = ap.prior_qualification_gate(run, downloads, target, "Current", spent, "a" * 64)
        self.assertEqual((proof["terminal"], proof["sha256"]), ("NOT_QUALIFIED", "a" * 64))
        flags = [word for k, v in spent.items() for word in ("--series-spent-" + k.replace("_", "-"), str(v))]
        argv = ["autopilot", "--run", str(run), "--downloads", str(downloads), "--target-mo2", str(target), "--trial", "Current"] + flags
        cases = []
        for key, value in (("trial_id", None), ("trial_id", "Previous"), ("started_utc", "2026-99-02T01:02:03.0000000Z"),
                           ("started_utc", "2026-11-02T01:02:03Z"), ("run_id", prior["last_run_id"]), ("extra", 1)):
            doc = copy.deepcopy(transfer); doc[key] = value; cases.append(doc)
        for key, value in (("last_terminal", "DEFER"), ("last_terminal", "RATE_LIMITED"), ("last_trial_id", "Current"),
                           ("evidence_sha256", "b" * 64), ("ledger", {})):
            doc = copy.deepcopy(transfer); doc["predecessor"][key] = value; cases.append(doc)
        stage = modops.toolkit_sibling("font_store")
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(target)), mock.patch.object(stage, "stage_for_run") as staging, \
                mock.patch.object(ap, "run_downloads") as owned:
            for doc in cases:
                path.write_bytes(ap.canonical(doc))
                before = tree(self.dir)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as refused:
                        modops.main(argv + ["--prior-qualification-sha256", "a" * 64])
                    self.assertEqual(refused.exception.code, 1)
                self.assertEqual(tree(self.dir), before)
            for bad in ("A" * 64, "a" * 63, "g" * 64):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as usage:
                        modops.main(argv + ["--prior-qualification-sha256", bad])
                    self.assertEqual(usage.exception.code, 2)
            staging.assert_not_called(); owned.assert_not_called()
        self.assertFalse(run.exists())

    def test_qualification_bound_ledger_without_index_and_present_index_refusal(self):
        policy, parent, ledger, spent = self.bound()
        root, run = ledger.path.parents[2], parent / "run-20261102T010204000Z-bbbbbbbb"
        target, downloads = self.dir.resolve() / "target", self.dir.resolve() / "downloads"
        target.mkdir()
        sha = ap.digest(ledger.path.read_bytes())
        ref = {"run_id": root.name, "series": ledger.series, "sha256": sha, "index_sha256": None}
        prior = {"last_run_id": root.name, "last_trial_id": "Previous", "last_terminal": "NOT_QUALIFIED",
                 "evidence_sha256": "a" * 64, "ledger": ref, "handoff_sha256": None}
        transfer = {"schema": "modops.autopilot-transfer.v2", "target": str(target), "downloads": str(downloads),
                    "run_id": run.name, "series_run_id": root.name, "trial_id": "Current",
                    "started_utc": "2026-11-02T01:02:03.0000000Z", "spent": spent, "predecessor": prior}
        (parent / "transfer.json").write_bytes(ap.canonical(transfer))
        def qualify():
            return ap.prior_qualification_gate(run, downloads, target, "Current", spent, "a" * 64,
                                               ledger=ledger.path, ledger_sha256=sha, ledger_series=ledger.series)
        self.assertEqual(qualify()["terminal"], "NOT_QUALIFIED")
        context = {"run": run, "downloads": downloads, "target": target, "trial": "Current"}
        self.assertEqual(ap.series_ledger_gate(ledger.path, spent, policy, sha256=sha, series=ledger.series, runs_root=parent, **context).series, ledger.series)
        earlier = copy.deepcopy(transfer)
        earlier["predecessor"]["last_run_id"] = "run-20261102T010205000Z-cccccccc"
        (parent / "transfer.json").write_bytes(ap.canonical(earlier))
        self.assertEqual(qualify()["terminal"], "NOT_QUALIFIED")
        conflicting = parent / earlier["predecessor"]["last_run_id"] / ap.LEDGER_REL
        conflicting.parent.mkdir(parents=True)
        conflicting.write_bytes(b"{}\n")
        with self.assertRaises(ap.Stop):
            qualify()
        with self.assertRaises(ap.Stop):
            ap.series_ledger_gate(ledger.path, spent, policy, sha256=sha, series=ledger.series, runs_root=parent, **context)
        conflicting.unlink()
        (parent / "transfer.json").write_bytes(ap.canonical(transfer))
        index = supply.acquisition_evidence_index(root, ledger, [], [])
        index["ledger"]["sha256"] = "0" * 64
        (root / supply.EVIDENCE_INDEX_REL).write_bytes(supply._canon(index) + b"\n")
        with self.assertRaises(ap.Stop):
            qualify()
        with self.assertRaises(ap.Stop):
            ap.series_ledger_gate(ledger.path, spent, policy, sha256=sha, series=ledger.series, runs_root=parent, **context)
        (root / supply.EVIDENCE_INDEX_REL).unlink()
        ledger.path.write_bytes(b"{}\n")
        with self.assertRaises(ap.Stop):
            qualify()

    def test_acquisition_evidence_index_is_closed_run_bound_and_digest_verified(self):
        _, parent, ledger, _ = self.bound()
        root = ledger.path.parents[2]
        doc = supply.acquisition_evidence_index(root, ledger, [], [])
        raw = supply._canon(doc) + b"\n"
        path = root / supply.EVIDENCE_INDEX_REL
        path.write_bytes(raw)
        self.assertEqual(supply.read_acquisition_evidence_index(root, ap.digest(raw)), doc)
        for wrong in (dict(doc, extra=True), dict(doc, run_id="run-20261102T010204000Z-bbbbbbbb"),
                      dict(doc, series="f" * 64), dict(doc, quota=[{"path": "../outside", "sha256": "a" * 64}]),
                      dict(doc, ledger={"path": "work/acq-ledger/ledger.json", "sha256": "f" * 64})):
            changed = supply._canon(wrong) + b"\n"
            path.write_bytes(changed)
            with self.subTest(wrong=wrong), self.assertRaises(supply.LedgerError):
                supply.read_acquisition_evidence_index(root, ap.digest(changed))
        for changed in (raw.replace(b'"schema":', b'"schema":"duplicate","schema":'), raw + b" ", raw.replace(b'":', b'": ')):
            path.write_bytes(changed)
            with self.assertRaises(supply.LedgerError):
                supply.read_acquisition_evidence_index(root, ap.digest(changed))
        path.write_bytes(raw)
        linked = parent / "linked-index.json"
        os.link(path, linked)
        with self.assertRaises(supply.LedgerError):
            supply.read_acquisition_evidence_index(root, ap.digest(raw))
        linked.unlink()
        ledger.charge(attempts=1)
        with self.assertRaises(supply.LedgerError):
            supply.read_acquisition_evidence_index(root, ap.digest(raw))

    def test_nonempty_index_preserves_handoff_rights_and_redacted_quota(self):
        _, _, ledger, _ = self.bound()
        root = ledger.path.parents[2]
        handoff = supply.external_file_handoff(reason="ACQUIRE_MANUAL", community="synthetic", author="Synthetic Author",
            page_url="https://example.org/mod", mod_id="1", mod_name="Synthetic", file_id="2", file_name="Synthetic.zip", file_version="1",
            archive_name="Synthetic.zip", destination=str(self.dir / "downloads"), rights={"retrieval": "allowed", "install": "unknown", "other": "unknown"},
            expected=("SHA256", "c" * 64))
        folder = root / "cache/handoffs"
        folder.mkdir(parents=True)
        ref = supply.write_handoff(folder, handoff)
        header = {"Retry-After": "30", "Authorization": "NEVER_PERSIST", "Set-Cookie": "NEVER_PERSIST", "X-RateLimit-Resource": "https://example.org/?token=secret"}
        quota = supply.quota_evidence("api.github.com", 429, header.get, b"bounded", recorded=1700000000)
        child = {"ledger": {"schema": supply.LEDGER_SCHEMA, "series": ledger.series, "policy_sha256": ledger.policy_sha256, "counters": ledger.counters, "stop": None},
                 "handoffs": [dict(ref, id="synthetic", code="ACQUIRE_MANUAL")], "quota": [dict(quota, id="synthetic")]}
        def publish(rel, raw):
            path = root / rel; path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(raw)
        doc = supply.write_acquisition_evidence_index(root, ledger, child, {"synthetic"}, publish=publish, retain=lambda *args: None)
        saved_handoff = supply.read_handoff(root / doc["handoffs"][0]["path"], ref["sha256"])
        self.assertEqual(saved_handoff["rights"]["install"], "unknown")
        saved_quota = json.loads((root / doc["quota"][0]["path"]).read_bytes())
        self.assertEqual(saved_quota["headers"], {"Retry-After": "30", "X-RateLimit-Resource": supply.REDACTED})
        self.assertEqual((saved_quota["reset_epoch"], saved_quota["body_sha256"]), (1700000030, ap.digest(b"bounded")))
        original = (root / supply.EVIDENCE_INDEX_REL).read_bytes()
        for key in ("handoffs", "quota"):
            bad = copy.deepcopy(doc); bad[key] *= 2
            raw = supply._canon(bad) + b"\n"
            (root / supply.EVIDENCE_INDEX_REL).write_bytes(raw)
            with self.assertRaises(supply.LedgerError):
                supply.read_acquisition_evidence_index(root, ap.digest(raw))
        (root / supply.EVIDENCE_INDEX_REL).write_bytes(original)

    def test_index_publication_requires_reconciled_child(self):
        _, _, ledger, _ = self.bound()
        root = ledger.path.parents[2]
        child = {"ledger": {"schema": supply.LEDGER_SCHEMA, "series": ledger.series, "policy_sha256": ledger.policy_sha256,
                           "counters": ledger.counters, "stop": None}, "handoffs": [], "quota": []}
        writes = []
        def publish(rel, raw):
            writes.append(rel)
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(raw)
        with self.assertRaises(supply.LedgerError):
            supply.write_acquisition_evidence_index(root, ledger, dict(child, ledger=None), set(), publish=publish, retain=lambda *args: None)
        self.assertEqual(writes, [])
        doc = supply.write_acquisition_evidence_index(root, ledger, child, set(), publish=publish, retain=lambda *args: None)
        self.assertEqual(doc["ledger"]["sha256"], ap.digest(ledger.path.read_bytes()))
        self.assertEqual(writes, [supply.EVIDENCE_INDEX_REL])

    def test_qualification_reentry_preserves_stored_dates_and_refuses_unchanged(self):
        import test_modops_selection as selection
        request, _ = selection.fixture()
        first = ap.qualification_digest(request)
        second = ap.qualification_digest(json.loads(json.dumps(request)))
        self.assertEqual(first, second, "two Starts over the same stored inputs have identical evidence")
        prior = {"terminal": "NOT_QUALIFIED", "sha256": first}
        with self.assertRaises(ap.Stop) as refused:
            ap.qualification_reentry(request, prior)
        self.assertEqual((refused.exception.terminal, refused.exception.exit_code, refused.exception.details),
                         ("NOT_QUALIFIED", 3, {"reason": "EVIDENCE_UNCHANGED", "qualification_sha256": first}))
        request["variants"][0]["source"]["scan"]["scanned_on"] = "2026-01-04"
        changed = ap.qualification_reentry(request, prior)
        self.assertNotEqual(first, changed)
        self.assertEqual(changed, ap.qualification_digest(request))


if __name__ == "__main__":
    unittest.main()
