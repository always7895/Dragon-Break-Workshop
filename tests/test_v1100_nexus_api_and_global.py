"""v1.10.0: MO2 Premium key auto-download, global-first same-mod mirrors and Europe/Asia community hosts. Offline."""
import contextlib, hashlib, io, json, re, tempfile, types, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, ROOT, modops
import modops_net, modops_nexus_api as nx, modops_sources as src

KEY = b"K" * 40
DATA = {2: b"archive-two", 4: b"archive-four", 6: b"archive-six"}
MD5 = {f: hashlib.md5(b).hexdigest() for f, b in DATA.items()}


def reply(status, body=None, headers=None):
    return status, headers or {}, json.dumps(body).encode() if body is not None else b""


class Api:
    """Fake api.nexusmods.com transport plus a fake CDN fetch_to_file that enforces the MD5 pin."""
    def __init__(self, premium=True, files=None, link_status=None, raise_on_link=None):
        self.premium, self.files, self.link_status, self.raise_on_link = premium, files or {}, link_status or {}, raise_on_link or {}
        self.urls, self.fetched = [], []

    def __call__(self, req):
        url = req.full_url
        self.urls.append(url)
        if url.endswith("users/validate.json"):
            return reply(200, {"is_premium": self.premium, "key": "x"}, {"X-RL-Daily-Remaining": "19000", "X-RL-Hourly-Remaining": "450"})
        mod, fid = (int(x) for x in re.search(r"mods/(\d+)(?:/files/(\d+))?", url).groups(default="0"))
        if url.endswith("/files.json"):
            return reply(200, {"files": [{"file_id": f, "file_name": n, "md5": MD5.get(f)} for f, n in self.files.get(mod, {}).items()]})
        if fid in self.raise_on_link: raise nx.NexusApiError(self.raise_on_link[fid])
        if fid in self.link_status: return reply(self.link_status[fid])
        return reply(200, [{"URI": f"https://cf-files.nexus-cdn.com/{mod}/{fid}/a.7z"}])

    def fetch_to_file(self, url, dest, *, md5=None, **_kw):
        body = DATA[int(url.split("/")[-2])]
        if hashlib.md5(body).hexdigest() != md5: raise modops_net.NetRefused("HASH_MISMATCH", url)
        self.fetched.append(Path(dest).name)
        Path(dest).write_bytes(body)
        return md5


class AutoDownload(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (dl := self.root / "downloads").mkdir()
        self.ctx, self.secret, self.ready = types.SimpleNamespace(mo2=self.root, downloads=dl), nx.SecretBuffer(bytearray(KEY)), []

    def run_api(self, api, pending, **kw):
        out = io.StringIO()
        with mock.patch.object(nx, "read_credential", lambda **_k: self.secret), mock.patch.object(modops_net, "fetch_to_file", api.fetch_to_file), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            res = nx.auto_download_pending(self.ctx, pending, {}, lambda k, p, d: self.ready.append((k, p.name, d)), transport=api, **kw)
        return res, out.getvalue()

    def test_premium_downloads_md5_pinned_records_and_zeroes_key(self):
        api = Api(files={3: {4: "Four Main-3-4.7z"}})
        res, out = self.run_api(api, {(1, 2): [{"md5": MD5[2], "archive": "Two.7z"}], (3, 4): [{"archive": ""}]})
        self.assertEqual(("PREMIUM", "PREMIUM_API", 2, 0, None), tuple(res[k] for k in ("tier", "route", "downloaded", "skipped", "stopped_reason")))
        self.assertEqual([((1, 2), "Two.7z", MD5[2]), ((3, 4), "Four Main-3-4.7z", MD5[4])], self.ready)
        self.assertEqual(DATA[4], (self.ctx.downloads / "Four Main-3-4.7z").read_bytes())
        self.assertEqual(1, sum(u.endswith("files.json") for u in api.urls))  # a row MD5 needs no metadata call
        self.assertEqual(bytes(len(KEY)), bytes(self.secret))
        self.assertEqual(19000, json.loads((self.root / "modops" / "nexus-ratelimit.json").read_text(encoding="utf-8"))["daily-remaining"])
        self.assertIn("Premium API key verified: auto-downloading 2", out)
        self.assertNotIn(KEY.decode(), out)

    def test_free_and_missing_keys_use_click_page(self):
        api = Api(premium=False)
        res, out = self.run_api(api, {(1, 2): [{"md5": MD5[2]}]})
        self.assertEqual(("FREE", "CLICK_PAGE", 0), (res["tier"], res["route"], res["downloaded"]))
        self.assertIn("tier=FREE", out)
        self.assertEqual(([], 1), (api.fetched, len(api.urls)))
        self.assertEqual(bytes(len(KEY)), bytes(self.secret))
        with mock.patch.object(nx, "read_credential", lambda **_k: None):
            self.assertEqual({"tier": "NONE", "route": "CLICK_PAGE", "downloaded": 0, "skipped": 0}, nx.auto_download_pending(self.ctx, {(1, 2): [{}]}, {}, self.fail, transport=self.fail))

    def test_breaker_stops_keep_finished_downloads(self):
        pend = {(1, 2): [{"md5": MD5[2]}], (3, 4): [{"md5": MD5[4]}], (5, 6): [{"md5": MD5[6]}]}
        res, out = self.run_api(Api(link_status={4: 429}), pend)  # default max_pause=90 must NOT sleep-hammer 429 without Retry-After
        self.assertEqual((1, 0, "OPEN_QUOTA"), (res["downloaded"], res["skipped"], res["stopped_reason"]))
        self.assertIn("stopped (OPEN_QUOTA)", out)
        self.assertTrue((self.ctx.downloads / "nexus-1-2.7z").is_file())
        for status, want in ((401, "OPEN_AUTH"), (403, "OPEN_AUTH")):
            self.ready.clear()
            self.secret = nx.SecretBuffer(bytearray(KEY))
            res, out = self.run_api(Api(link_status={4: status}), pend)
            self.assertEqual((want, 1, [(1, 2)]), (res["stopped_reason"], res["downloaded"], [r[0] for r in self.ready]), status)
            self.assertIn(f"stopped ({want})", out)
        self.ready.clear()
        self.secret = nx.SecretBuffer(bytearray(KEY))
        br = nx.Breaker(clock=lambda: 1000.0, sleep=lambda s: None, max_pause=90)
        br.record(200, {"X-RL-Daily-Remaining": "0", "X-RL-Daily-Reset": "1970-01-01T06:00:00+00:00",
                        "X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": "1970-01-01T00:17:00+00:00"})
        self.assertEqual(("OPEN_QUOTA", 21600.0), (br.state, br.until))  # max(future): daily floor never bypassed by short hourly reset

    def test_locked_file_bad_json_and_cache_invalidation(self):
        (other := self.ctx.downloads / "Two.7z").write_bytes(b"locked")
        (self.root / "modops").mkdir(exist_ok=True)
        for raw_meta in ('{"rows": null}', "null", "[]", "123"):
            (self.root / "modops" / "nexus-meta.json").write_text(raw_meta, encoding="utf-8")
            self.assertEqual({}, nx.MetaCache(self.root / "modops" / "nexus-meta.json", clock=lambda: 100.0).rows)
        with mock.patch("modops_shared.hash_file", side_effect=PermissionError("locked")):
            res, _ = self.run_api(Api(), {(1, 2): [{"md5": MD5[2], "archive": "Two.7z"}]})
        self.assertEqual((1, [((1, 2), "Two-2.7z", MD5[2])]), (res["downloaded"], self.ready))
        c = nx.MetaCache(self.root / "modops" / "m2.json", clock=lambda: 100.0)
        c.put("mod:5", 3600, {"name": "X"})
        c.put("mod:6", 3600, {"name": "Y"})
        nx.updated("1d", secret=nx.SecretBuffer(bytearray(KEY)), breaker=nx.Breaker(), cache=c, transport=lambda r: reply(200, [{"mod_id": 5}, {"mod_id": 6}]))
        reloaded = nx.MetaCache(self.root / "modops" / "m2.json", clock=lambda: 100.0).rows
        self.assertFalse({"mod:5", "mod:6"} & set(reloaded))
        with self.assertRaises(nx.NexusApiError):
            nx.mod_files(9, secret=nx.SecretBuffer(bytearray(KEY)), breaker=nx.Breaker(), cache=nx.MetaCache(None), transport=lambda r: reply(200, {"files": None}))

    def test_call_cap_on_metadata_still_downloads_pinned_rows(self):
        with mock.patch.object(nx, "MAX_KEYED_CALLS", 1):  # validate takes the only metadata call
            res, out = self.run_api(Api(files={1: {2: "x.7z"}}), {(1, 2): [{}], (3, 4): [{"md5": MD5[4]}]})
        self.assertEqual((1, 1, None), (res["downloaded"], res["skipped"], res["stopped_reason"]))
        self.assertEqual([(3, 4)], [r[0] for r in self.ready])
        self.assertIn("no MD5 pin", out)

    def test_reuse_collision_and_unsafe_names(self):
        (same := self.ctx.downloads / "Two.7z").write_bytes(DATA[2])
        (other := self.ctx.downloads / "Four.7z").write_bytes(b"unrelated")
        api = Api(files={5: {6: "CON.7z"}})
        res, _ = self.run_api(api, {(1, 2): [{"md5": MD5[2], "archive": "Two.7z"}], (3, 4): [{"md5": MD5[4], "archive": "Four.7z"}], (5, 6): [{}]})
        self.assertEqual(3, res["downloaded"])
        self.assertEqual(["Four-4.7z", "nexus-5-6.7z"], api.fetched)  # Two.7z reused, Four.7z never overwritten
        self.assertEqual((DATA[2], b"unrelated"), (same.read_bytes(), other.read_bytes()))
        for raw, want in (("../evil.7z", "evil.7z"), ("..\\evil.zip", "evil.zip"), ("CON.7z", "nexus-1-2.7z"), ("CON .7z", "nexus-1-2.7z"),
                          ("CONIN$.zip", "nexus-1-2.7z"), ("COM\xb9.7z", "nexus-1-2.7z"), ("..7z", "nexus-1-2.7z"), ("a" * 130 + ".7z", "nexus-1-2.7z"),
                          ("lpt1.zip", "nexus-1-2.7z"), ("run.exe", "nexus-1-2.7z"), ("", "nexus-1-2.7z"), ("..", "nexus-1-2.7z"), ("a\x01b.7z", "nexus-1-2.7z"), ("ok.RAR", "ok.RAR")):
            self.assertEqual(want, nx._arc_name(raw, 1, 2), raw)

    def test_static_rules_and_leak_audit(self):
        txt = (ROOT / "tools" / "modops_nexus_api.py").read_text(encoding="utf-8")
        self.assertEqual(1, txt.count("download_link"))
        self.assertEqual(0, nx.leak_audit(rounds=3))


class ResolveNexus(FakeMO2, unittest.TestCase):
    def go(self, api, entries, **kw):
        with mock.patch.object(nx, "read_credential", lambda **_k: nx.SecretBuffer(bytearray(KEY))), mock.patch.object(nx, "default_transport", lambda: api), \
             mock.patch.object(modops_net, "fetch_to_file", api.fetch_to_file), mock.patch.object(modops, "nexus_hash_batch", return_value={}), \
             mock.patch.object(modops, "open_click_page", kw.pop("opener", self.fail)), contextlib.redirect_stdout(io.StringIO()):
            return modops.resolve_nexus(self.ctx, entries, wait_seconds=0)

    def test_premium_finishes_without_click_page(self):
        row = self.entry("Target", kind="nexus", modid=1, fileid=2, archive="Target-1-2.7z", md5=MD5[2])
        got = self.go(Api(), [row])
        self.assertEqual((self.ctx.downloads / "Target-1-2.7z", MD5[2]), (got["Target"], self.ctx.verified_nexus_md5["Target"]))

    def test_free_key_falls_back_to_click_page(self):
        opened = []
        with self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked"):
            self.go(Api(premium=False), [self.entry("Target", kind="nexus", modid=1, fileid=2, md5=MD5[2])], opener=lambda *a: opened.append(a) or True)
        self.assertEqual(1, len(opened))


SHA = "cd" * 32


def rel(repo, name):
    return {"tag_name": "v9.0", "assets": [{"name": name, "digest": "sha256:" + SHA, "browser_download_url": f"https://github.com/{repo}/releases/download/v9.0/{name}"}]}


class AcquirePromotion(FakeMO2, unittest.TestCase):
    def run_acquire(self, entries, download):
        seen = []
        def fake_resolve(ctx, nexus, **_kw):
            seen.extend(e["name"] for e in nexus)
            return {}
        gh = {"powerof3/Spell-Perk-Item-Distributor": "po3_SPID-9.0.7z", "adya/NPCs-Names-Distributor": "NND-9.0.7z"}
        with mock.patch.object(src, "_gh_latest", lambda repo: rel(repo, gh[repo])), mock.patch.object(modops, "download_verified", download), \
             mock.patch.object(modops, "resolve_nexus", fake_resolve), contextlib.redirect_stdout(io.StringIO()) as out:
            got = modops.acquire(self.ctx, entries)
        return got, seen, out.getvalue()

    def test_base_and_global_mirrors_promote_and_skip_nexus(self):
        rows = [self.entry("SPID", kind="nexus", modid=36869, fileid=9), self.entry("NND", kind="nexus", modid=73081, fileid=7, md5=MD5[2]),
                self.entry("Plain", kind="nexus", modid=999999, fileid=1)]
        ready = []
        def dl(url, path, sha):
            self.assertEqual(SHA, sha)
            path.write_bytes(b"x")
            return path
        gh = {"powerof3/Spell-Perk-Item-Distributor": "po3_SPID-9.0.7z", "adya/NPCs-Names-Distributor": "NND-9.0.7z"}
        seen = []
        with mock.patch.object(src, "_gh_latest", lambda repo: rel(repo, gh[repo])), mock.patch.object(modops, "download_verified", dl), \
             mock.patch.object(modops, "resolve_nexus", lambda c, nx_rows, **_k: seen.extend(e["name"] for e in nx_rows) or {}), contextlib.redirect_stdout(io.StringIO()) as out:
            got = modops.acquire(self.ctx, rows, on_ready=lambda e, p: ready.append((e["name"], p.name)))
        self.assertEqual((["Plain"], {"SPID": "po3_SPID-9.0.7z", "NND": "NND-9.0.7z"}), (seen, {k: v.name for k, v in got.items()}))
        self.assertEqual([("SPID", "po3_SPID-9.0.7z"), ("NND", "NND-9.0.7z")], ready)
        self.assertEqual(("github", "adya/NPCs-Names-Distributor", SHA, "v9.0", None, None), tuple(rows[1].get(k) for k in ("kind", "repo", "sha256", "version", "fileid", "md5")))
        self.assertIn("NND: promoted to verified global mirror (github: adya/NPCs-Names-Distributor)", out.getvalue())

    def test_existing_verified_reuse_multifile_and_static_pin_fallback(self):
        pre = self.ctx.downloads / "NND-9.0.7z"
        pre.write_bytes(b"verified-body")
        sha = hashlib.sha256(b"verified-body").hexdigest()
        r_pre = self.entry("NND", kind="nexus", modid=73081, fileid=7)
        with mock.patch.object(src, "_gh_latest", lambda r: {"tag_name": "v9.0", "assets": [{"name": "NND-9.0.7z", "digest": "sha256:" + sha, "browser_download_url": f"https://github.com/{r}/releases/download/v9.0/NND-9.0.7z"}]}), \
             mock.patch.object(modops, "download_verified", self.fail), mock.patch.object(modops, "resolve_nexus", return_value={}), contextlib.redirect_stdout(io.StringIO()):
            got = modops.acquire(self.ctx, [r_pre])
        self.assertEqual(pre, got["NND"])
        # Multi-file same-modid must NOT collapse main + optional patch into one GitHub release
        dup = [self.entry("NND Main", kind="nexus", modid=73081, fileid=7), self.entry("NND Patch", kind="nexus", modid=73081, fileid=8)]
        got, seen, _ = self.run_acquire(dup, self.fail)
        self.assertEqual(({}, ["NND Main", "NND Patch"]), (got, seen))
        # Static pin in global-sources.json works even when GitHub API is offline
        pref = src.resolve_preferred_source({"name": "NND", "kind": "nexus", "modid": 73081, "fileid": 7}, github_fn=lambda r: {})
        self.assertEqual(("non_nexus_preferred", "github", "2.6.4"), (pref["source_policy"], pref["kind"], pref["tag"]))

    def test_failed_mirror_falls_back_to_nexus(self):
        row = self.entry("NND", kind="nexus", modid=73081, fileid=7)
        got, seen, out = self.run_acquire([row], mock.Mock(side_effect=modops.ModopsError("offline")))
        self.assertEqual(({}, ["NND"], "nexus"), (got, seen, row["kind"]))
        self.assertIn("global mirror unavailable", out)

    def test_lagging_mirror_never_downgrades_newer_nexus_entry(self):
        row = self.entry("NND", kind="nexus", modid=73081, fileid=7, version="9.5.0")
        got, seen, _ = self.run_acquire([row], self.fail)
        self.assertEqual(({}, ["NND"], "nexus"), (got, seen, row["kind"]))

    def test_excluded_archive_is_not_reused_by_premium_api(self):
        (same := self.ctx.downloads / "Two.7z").write_bytes(DATA[2])
        api = Api()
        with mock.patch.object(nx, "read_credential", lambda **_k: nx.SecretBuffer(bytearray(KEY))), mock.patch.object(modops_net, "fetch_to_file", api.fetch_to_file), contextlib.redirect_stdout(io.StringIO()):
            ready = []
            res = nx.auto_download_pending(self.ctx, {(1, 2): [{"md5": MD5[2], "archive": "Two.7z"}]}, {}, lambda k, p, d: ready.append(p.name), transport=api, excluded=[same])
        self.assertEqual((1, ["Two-2.7z"], ["Two-2.7z"]), (res["downloaded"], api.fetched, ready))


class GlobalConfig(unittest.TestCase):
    HUBS = {"https://www.confrerie-des-traducteurs.fr/x": "confrerie", "https://confrerie-des-traducteurs.fr/x": "confrerie",
            "https://www.elderscrollsportal.de/x": "elderscrollsportal", "https://www.scharesoft.de/x": "scharesoft",
            "https://tesall.club/x": "tesall", "https://tesall.ru/x": "tesall", "https://gamer-mods.ru/load/skyrim_se/1": "gamermods",
            "https://skyrimspecialedition.2game.info/x": "skyrim2game", "https://mod.3dmgame.com/x": "3dm", "https://bbs.3dmgame.com/x": "3dm"}

    def test_europe_asia_hubs_are_https_click_cards(self):
        tier3 = next(t for t in src.community_policy()["tiers"] if t["tier"] == 3)
        for url, plat in self.HUBS.items():
            host = url.split("/")[2]
            self.assertEqual(("community_click_card", host, plat), src.classify_community_url(url))
            self.assertIn(host, tier3["hosts"])
            self.assertEqual("refused", src.classify_community_url(url.replace("https", "http"))[0])
            self.assertEqual("refused", src.classify_community_url(url.replace(host, host + ":8443"))[0])
        self.assertEqual("refused", src.classify_community_url("https://skyrim.2game.info/x")[0])  # 32-bit LE refused
        self.assertEqual(("refused", "nsfw_disabled"), (lambda r: (r[0], r[2]))(src.classify_community_url("https://gamer-mods.ru/load/skyrim_se/ljubov_18/1")))
        self.assertEqual(("refused", "nsfw_disabled"), (lambda r: (r[0], r[2]))(src.classify_community_url("https://www.loverslab.com/x")))
        for name in ("community-sources.json", "network-closure.json", "global-sources.json"):
            self.assertNotIn(b"\r", (ROOT / "config" / name).read_bytes())

    def test_mirrors_and_global_rows(self):
        base, every = src.load_direct_mirrors(), src.all_direct_mirrors()
        self.assertEqual(base, every[:len(base)])
        self.assertEqual(len(every), len({m["modid"] for m in every}))
        self.assertGreaterEqual(len(every), 27)
        self.assertTrue({73081, 41252, 74689, 148718, 175062, 195573, 190890, 200921} <= {m["modid"] for m in every})
        rows = src.load_global_sources()["curated_entries"]
        self.assertGreaterEqual(len(rows), 74)
        repos = {r["repo"] for r in rows}
        self.assertFalse({"DeadOnKeyboard1/Behavior-Data-Injector---SE-AE", "DeadOnKeyboard1/AnimatedInteractionsNG-Universal-SE-AE", "Alaxouche/Dynamic-Region-Pop-Up", "HeavyMoon-nexus/CostumeExpansionFW", "Blackshield-Company/agentbench", "powerof3/AlchemyXPFix"} & repos)
        self.assertTrue(all(r.get("plugins_verified") is True for r in rows[57:]))
        self.assertTrue(all(src._pin_ok(src.resolve_preferred_source(r, mirrors=[], github_fn=self.fail)) for r in rows if r.get("url")))

    def test_curate_global_first_claims_the_modid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "g.json")
            row = {"name": "Mirror Mod", "modid": 424242, "kind": "github", "platform": "github", "repo": "o/mirror-mod", "category": "2 UI, HUD, QoL",
                   "plugins": [], "tag": "v1", "url": "https://github.com/o/mirror-mod/releases/download/v1/m.7z", "sha256": SHA}
            path.write_text(json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [row, {**row, "repo": "o/again", "name": "Again"}]}), encoding="utf-8")
            used = set()
            out, _ = src._curate_global_first(None, {"entries": []}, {}, [], 2000, 5, global_sources_path=path, excl_pats=[], used_ids=used,
                                              used_names=set(), used_plugs=set(), calls=[0], cap=0)
        self.assertEqual((["Mirror Mod"], {424242}), ([o["name"] for o in out], used))


if __name__ == "__main__":
    unittest.main()
