"""V171: universal hardware texture tiers, all-genre sources, zero-Full-slot scaling, interactive click page. Offline."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2

import modops
import modops_sources as src

ROOT = Path(__file__).resolve().parents[1]
SHA = "ab" * 32
NEW = {"BluishCat/free-menu-cursor": [], "CageTV/Scrolling_Speed_2026": [], "ApocryphaRealm/DynamicSimpleKnockSystemSKSE": [],
       "saruzoru/InteractivePlants": [], "sayngwyn/followers-follow": [], "Alduin-Thuri/UniversalCraftingFramework": [],
       "DeadOnKeyboard1/BehaviorNodeIdLimitFix": [], "xBoraNas/Dynamic-Music-Framework": [],
       "Blackshield-Company/barrow-iron-pact": ["BarrowIronPact.esp"], "Blackshield-Company/oathbreakers-price": ["OathbreakersPrice.esp"],
       "Blackshield-Company/the-ledger-of-ash": ["LedgerOfAsh.esp"], "Blackshield-Company/the-turncoat-contract": ["TurncoatContract.esp"],
       "Blackshield-Company/roadwarden": ["Roadwarden.esp"], "Blackshield-Company/contract-hunter": ["ContractHunter.esp"]}


def rel(repo):
    name = f"{repo.split('/')[1]}-1.0.zip"
    return {"tag_name": "v1.0", "assets": [{"name": name, "digest": "sha256:" + SHA,
                                            "browser_download_url": f"https://github.com/{repo}/releases/download/v1.0/{name}"}]}


class Config(unittest.TestCase):
    def test_global_sources_add_14_and_drop_2(self):
        raw = (ROOT / "config" / "global-sources.json").read_bytes()
        self.assertNotIn(b"\r", raw)
        rows = {r["repo"]: r for r in json.loads(raw)["curated_entries"]}
        self.assertFalse({"Ormcloakstay/KeyboardInputOffsetCrashFix", "Cl3mus33/BOSPriority"} & set(rows))
        for repo, plugs in NEW.items():
            r = rows[repo]
            self.assertEqual(("github", "github", plugs, True, bool(plugs) or None),
                             (r["kind"], r["platform"], r["plugins"], r["plugins_verified"], r.get("esl")), repo)
        others = (ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8") + (ROOT / "config" / "direct-mirrors.json").read_text(encoding="utf-8")
        self.assertEqual([], [r for r in NEW if r.casefold() in others.casefold()])
        self.assertEqual(len(rows), len({r["name"].casefold() for r in rows.values()}))

    def test_renewal_slots_cover_all_categories_and_drop_presets(self):
        cfg = src._slots_cfg()
        cats = cfg["tier_expansion_categories"]
        self.assertEqual(set(range(1, 12)), {int(r["category"].split()[0]) for r in cats})
        self.assertTrue({"Quests and Adventures", "Dungeons", "Followers & Companions", "Player Homes", "Crafting", "Books and Scrolls"}
                        <= {r.get("nexus_category") for r in cats})
        self.assertTrue({"SkyPatcher", "PBR", "SPID"} <= {r.get("term") for r in cats})
        pats = [re.compile(p, re.I) for p in cfg["exclude_patterns"]]
        hit = lambda s: any(p.search(s) for p in pats)
        self.assertTrue(all(map(hit, ("CBBE Preset Lydia", "RaceMenu preset", "Character Preset", "ReShade", "Wabbajack modlist", "Savegame"))))
        names = [r["name"] for r in src.load_global_sources()["curated_entries"]]
        self.assertEqual([], [n for n in names + ["SkyUI", "Interactive Plants SKSE"] if hit(n)])


class PickMain(unittest.TestCase):
    TEX = [{"fileId": 1, "name": "Tex 1K Performance", "category": "MAIN"}, {"fileId": 2, "name": "Tex 2K", "category": "MAIN"},
           {"fileId": 3, "name": "Tex 4K PBR", "category": "MAIN"}, {"fileId": 9, "name": "Tex 8K VR only", "category": "MAIN"}]

    def test_hardware_tier_picks_matching_main(self):
        self.assertEqual([1, 2, 3], [src._pick_main(self.TEX, t)["fileId"] for t in ("1K", "2K", "4K")])
        self.assertEqual(3, src._pick_main(self.TEX)["fileId"])  # no tier: the old highest non-bad fileId fallback
        one = [{"fileId": 4, "name": "Only", "category": "MAIN"}, {"fileId": 8, "name": "Opt", "category": "OPTIONAL"}]
        self.assertEqual((4, 4), (src._pick_main(one)["fileId"], src._pick_main(one, "4K")["fileId"]))

    def test_prefers_esl_and_pluginless(self):
        esl = [{"fileId": 5, "name": "Mod ESP", "category": "MAIN"}, {"fileId": 4, "name": "Mod ESL", "category": "MAIN"}]
        bare = [{"fileId": 7, "name": "Mod", "category": "MAIN"}, {"fileId": 6, "name": "Mod No ESP", "category": "MAIN"}]
        self.assertEqual((4, 6, 2), (src._pick_main(esl, "2K")["fileId"], src._pick_main(bare, "1K")["fileId"],
                                     src._pick_main([{"fileId": 2, "name": "Satellite 2K", "category": "MAIN"},
                                                     {"fileId": 3, "name": "Satellite", "category": "MAIN"}], "1K")["fileId"]))

    def test_resolve_texture_tier(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ctx, rep = SimpleNamespace(profile_dir=tmp), tmp / "modops-hardware-report.json"
        self.assertEqual(("2K", None), (src._resolve_texture_tier(ctx, "2K"), src._resolve_texture_tier(ctx, "8K")))
        rep.write_text(json.dumps({"recommendations": {"texture_tier": "1K"}}), encoding="utf-8")
        self.assertEqual(("1K", "4K"), (src._resolve_texture_tier(ctx), src._resolve_texture_tier(ctx, "4K")))
        for bad in ("{bad", "[]", json.dumps({"recommendations": {"texture_tier": "8K"}})):
            rep.write_text(bad, encoding="utf-8")
            self.assertIsNone(src._resolve_texture_tier(ctx), bad)
        self.assertIsNone(src._resolve_texture_tier(SimpleNamespace()))


class Curation(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("BaseMod", modid=10, fileid=100)])
        self.slots = self.base / "slots.json"
        self.slots.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [],
                                          "tier_expansion_categories": [{"nexus_category": "Alpha", "category": "Core", "quota": 1}]}), encoding="utf-8")
        self.gsrc = self.base / "global.json"
        self.gsrc.write_text(json.dumps({"schema": "modops.global-sources.v1", "curated_entries": [
            {"name": "FullOne", "kind": "github", "platform": "github", "repo": "auth/FullOne", "category": "Core", "plugins": ["FullOne.esp"]},
            {"name": "LightOne", "kind": "github", "platform": "github", "repo": "auth/LightOne", "category": "Core",
             "plugins": ["LightOne.esp"], "esl": True, "plugins_verified": True}]}), encoding="utf-8")
        self.queries, self.next_id = [], 5000

    def query(self, q, _v=None):
        self.queries.append(q)
        nodes = [{"modId": self.next_id + i, "name": f"Nx {self.next_id + i}", "summary": "SE", "version": "1.0"} for i in range(60)]
        self.next_id += 60
        return {"mods": {"nodes": nodes}}

    def batch(self, tier=2000, **kw):
        return src.curate_tier_batch(self.ctx, tier, target_count=kw.pop("target_count", 10), max_calls=kw.pop("max_calls", 4),
                                     query_fn=self.query, slots_path=self.slots, global_sources_path=self.gsrc, github_fn=rel,
                                     files_fn=lambda m: [], contents_fn=lambda m, f: [], **kw)

    def report(self, **rec):
        modops.write_json(self.ctx.profile_dir / "modops-hardware-report.json", {"recommendations": rec})

    def test_esl_esp_counts_light_and_zero_full_slots(self):
        names = lambda rep: {e["name"]: e["light"] for e in rep["entries"]}
        self.assertEqual({"FullOne": False, "LightOne": True}, names(self.batch(discover=False)))
        self.assertEqual({"LightOne": True}, names(self.batch(discover=False, zero_full_slots=True)))
        with mock.patch.object(modops, "plugin_budget", return_value={"full": 210, "light": 0}):
            self.assertEqual({"LightOne": True}, names(self.batch(2500, discover=False)))
            self.assertEqual({"FullOne": False, "LightOne": True}, names(self.batch(2000, discover=False)))

    def test_page_size_capped_at_50_and_offsets_page_on(self):
        cache = self.base / "c.json"
        for run in (1, 2):
            self.batch(target_count=300, max_calls=10, cache_path=cache)
            self.assertEqual(run, len(self.queries))
            self.assertEqual(50 * run, json.loads(cache.read_text(encoding="utf-8"))["offsets"]["Alpha"])
        self.assertEqual(["50", "50"], [n for q in self.queries for n in re.findall(r"count: (\d+)", q)])

    def test_tier_upgrades_follow_hardware_and_advisory(self):
        self.catalog([self.entry("BaseMod", modid=10, fileid=100), self.entry("Tex", kind="nexus", modid=77, fileid=1, variants={"1K": 11, "2K": 12, "4K": 14})])
        seen = []
        def fake_batch(ctx, tier, *, click_output, texture_tier, zero_full_slots, **_kw):
            seen.append((texture_tier, zero_full_slots))
            src.write_click_list_html(click_output, "w", [])
            return {"count": 1, "auto_direct": 1, "click_count": 0, "grow_ok": True, "grow_error": None, "api_calls": 0,
                    "call_budget": "OK", "source_breakdown": {"global_auto_direct": 1}}
        page = self.base / "up.html"
        def run(target=2000, **kw):
            with mock.patch.object(src, "curate_tier_batch", fake_batch):
                rep = src.curate_to_tier(self.ctx, target, click_output=page, include_tier_upgrades=True, **kw)
            rows = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))["rows"]
            return rep, [(r["reason"], r["fileid"]) for r in rows]
        rep, rows = run()
        self.assertEqual((None, [("2K_TEXTURE_UPGRADE", 12)], None), (rep["texture_tier"], rows, rep["hardware_advisory"]))
        for tier, fid in (("1K", 11), ("4K", 14)):
            self.report(texture_tier=tier, recommended_max_tier=2000)
            rep, rows = run(2500, zero_full_slots=True)
            self.assertEqual((tier, [(f"{tier}_TEXTURE_UPGRADE", fid)]), (rep["texture_tier"], rows))
            self.assertIn("2000", rep["hardware_advisory"])
        self.assertEqual(("4K", True), seen[-1])
        rep, rows = run(texture_tier="2K")
        self.assertEqual(("2K", [("2K_TEXTURE_UPGRADE", 12)], ("2K", False)), (rep["texture_tier"], rows, seen[-1]))
        self.report(texture_tier="1K", recommended_max_tier=3000)
        rep, rows = run(include_4k_upgrades=True)
        self.assertEqual(("4K", [("4K_TEXTURE_UPGRADE", 14)]), (rep["texture_tier"], rows))
        self.assertEqual(("1K", None), (run(2500)[0]["texture_tier"], run(2500)[0]["hardware_advisory"]))
        with self.assertRaises(ValueError):
            src.curate_to_tier(self.ctx, 2000, texture_tier="8K")

    def test_click_page_is_interactive_offline_and_sidecar_exact(self):
        page = self.base / "click.html"
        rows = [{"modid": 1, "fileid": 2, "name": "A&B", "category": "</script><b>", "reason": "CLICK_REQUIRED"},
                {"modid": 3, "fileid": 4, "name": "C", "category": "Quests"}]
        src.write_click_list_html(page, "T", rows)
        text = page.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!doctype html>") and "<ol>\n<li><a href=" in text and "localStorage" in text and 'id="hide"' in text)
        self.assertIn('<li><a href="https://www.nexusmods.com/skyrimspecialedition/mods/1?tab=files&amp;file_id=2" target="_blank" '
                      'rel="noopener noreferrer">A&amp;B</a> (CLICK_REQUIRED)</li>', text)
        self.assertEqual((1, 1), (text.count("</script>"), text.count("<script")))
        self.assertFalse(any(s in text for s in ("<script src", "window.open", "http://", "fetch(")))
        self.assertEqual({"title": "T", "count": 2, "rows": rows}, json.loads(page.with_suffix(".json").read_text(encoding="utf-8")))
        src.write_click_list_html(page, "T", [])
        self.assertNotIn("<script", page.read_text(encoding="utf-8"))

    def test_cli_flags_mutex_and_forwarding(self):
        base = SimpleNamespace(size=None, plan_ceiling=False, curate_to=None, curate=True, promote=False, execute=False, apply=False,
                               include_4k=False, no_discover=False, max_calls_per_wave=120, click_output=None, cache=None, no_global=False,
                               global_sources=None, json=False, output=None, evidence=None, include_tier_upgrades=False, texture_tier=None,
                               zero_full_slots=False)
        for bad in ({"include_tier_upgrades": True}, {"texture_tier": "1K"}, {"zero_full_slots": True}):
            with self.subTest(bad=bad), mock.patch.object(modops, "Context", return_value=self.ctx), self.assertRaises(modops.ModopsError):
                modops.run_tier_expand_command(SimpleNamespace(**{**vars(base), **bad}))
        captured = {}
        stub = lambda ctx, target, **kw: captured.update(kw) or {"waves": [], "all_grow_ok": True, "hardware_advisory": "warn"}
        argv = ["tier-expand", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini),
                "--catalog", str(self.base / "catalog.json"), "--curate-to", "2500", "--include-tier-upgrades", "--texture-tier", "1K", "--zero-full-slots"]
        with mock.patch.object(src, "curate_to_tier", stub):
            self.assertEqual(0, modops.main(argv))
        self.assertEqual((True, "1K", True), (captured["include_tier_upgrades"], captured["texture_tier"], captured["zero_full_slots"]))
        with self.assertRaises(SystemExit):
            modops.main(argv[:-3] + ["--texture-tier", "8K"])

    def test_nexus_429_long_retry_after_fails_fast(self):
        import urllib.error
        err = urllib.error.HTTPError(modops.NEXUS_API, 429, "Too Many Requests", {"Retry-After": "2800"}, None)
        with mock.patch("modops.urllib.request.urlopen", side_effect=err), mock.patch("modops.time.sleep") as slp:
            with self.assertRaises(modops.ModopsError) as ctx:
                modops.nexus_query("query { mods { nodes { modId } } }", {})
        self.assertIn("Retry-After 2800s", str(ctx.exception))
        slp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
