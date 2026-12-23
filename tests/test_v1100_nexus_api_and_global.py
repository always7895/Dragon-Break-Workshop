"""v1.10.0: Nexus website downloads stay clicks (ToS 11), Premium uses the official API, global-first same-mod mirrors and Europe/Asia community hosts. Offline."""
import contextlib, hashlib, io, json, re, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, modops
import modops_net, modops_nexus_api as nx, modops_sources as src
KEY = b"K" * 40
DATA = {2: b"archive-two", 4: b"archive-four", 6: b"archive-six"}
MD5 = {f: hashlib.md5(b).hexdigest() for f, b in DATA.items()}

def reply(status, body=None, headers=None): return status, headers or {}, json.dumps(body).encode() if body is not None else b""

class Api:
    """Fake api.nexusmods.com transport plus a fake CDN."""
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
    def opener(self, *_a, **_kw):
        def send(req, timeout):
            self.fetched.append(fid := int(req.full_url.split("/")[-2]))
            return io.BytesIO(DATA[fid])
        return SimpleNamespace(open=send)

class NexusApiCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
    def test_breaker_daily_floor_and_meta_cache(self):
        br = nx.Breaker(clock=lambda: 1000.0, sleep=lambda s: None, max_pause=90)
        br.record(200, {"X-RL-Daily-Remaining": "0", "X-RL-Daily-Reset": "1970-01-01T06:00:00+00:00",
                        "X-RL-Hourly-Remaining": "0", "X-RL-Hourly-Reset": "1970-01-01T00:17:00+00:00"})
        self.assertEqual(("OPEN_QUOTA", 21600.0), (br.state, br.until))  # max(future): daily floor never bypassed by short hourly reset
        (self.root / "modops").mkdir(exist_ok=True)
        for raw_meta in ('{"rows": null}', "null", "[]", "123"):
            (self.root / "modops" / "nexus-meta.json").write_text(raw_meta, encoding="utf-8")
            self.assertEqual({}, nx.MetaCache(self.root / "modops" / "nexus-meta.json", clock=lambda: 100.0).rows)
        c = nx.MetaCache(self.root / "modops" / "m2.json", clock=lambda: 100.0)
        c.put("mod:5", 3600, {"name": "X"})
        c.put("mod:6", 3600, {"name": "Y"})
        self.assertEqual({"mod:5", "mod:6"}, set(nx.MetaCache(self.root / "modops" / "m2.json", clock=lambda: 100.0).rows))

class ResolveNexus(FakeMO2, unittest.TestCase):
    def go(self, api, entries, **kw):
        with mock.patch.object(nx, "read_credential", lambda **_k: nx.SecretBuffer(bytearray(KEY))), mock.patch.object(nx, "default_transport", lambda: api), \
             mock.patch.object(modops_net, "build_opener", api.opener), mock.patch.object(modops, "nexus_hash_batch", return_value={}), \
             mock.patch.object(modops, "open_click_page", kw.pop("opener", self.fail)), contextlib.redirect_stdout(io.StringIO()):
            return modops.resolve_nexus(self.ctx, entries, wait_seconds=0)
    def test_premium_downloads_through_the_api_and_a_free_account_keeps_the_click_page(self):
        row, opened = self.entry("Target", kind="nexus", modid=1, fileid=2, md5=MD5[2]), []
        with self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked"):  # Nexus ToS section 11: a free account's owner clicks
            self.go(api := Api(premium=False), [row], opener=lambda *a: opened.append(a) or True)
        self.assertEqual((1, [], []), (len(opened), api.fetched, [u for u in api.urls if "download_link" in u]))
        got = self.go(api := Api(), [row])  # Premium: no page opens (opener=self.fail)
        self.assertEqual(([2], DATA[2]), (api.fetched, got["Target"].read_bytes()))
SHA = "cd" * 32

def rel(repo, name):
    return {"tag_name": "v9.0", "assets": [{"name": name, "digest": "sha256:" + SHA, "browser_download_url": f"https://github.com/{repo}/releases/download/v9.0/{name}"}]}

class AcquirePromotion(FakeMO2, unittest.TestCase):
    def setUp(self):  # mirrors without a pin ask GitHub; the pinned path is tested last in test_existing_verified_reuse_...
        super().setUp()
        unpinned = [{k: v for k, v in m.items() if k not in ("url", "sha256", "tag", "archive")} for m in src.all_direct_mirrors()]
        self.pinned = mock.patch.object(src, "all_direct_mirrors", return_value=unpinned)
        self.pinned.start(), self.addCleanup(mock.patch.stopall)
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
        self.pinned.stop()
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
        # a row without checked plugins is only a pinned mirror of a Nexus mod: the catalogue row lists its plugins
        self.assertEqual([], [r["name"] for r in rows[57:] if r.get("plugins_verified") is not True and not (type(r.get("modid")) is int and re.fullmatch(r"[0-9a-f]{64}", r.get("sha256", "")) and not r["plugins"])])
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
if __name__ == "__main__": unittest.main()
