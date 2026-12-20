"""T15: quality-first renewal policy, upgrade_chains supersession and hardened ReDoS-safe exclude patterns."""
from pathlib import Path
import json, re, sys, tempfile, time, unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT

import modops_sort as sort
import modops_sources as src

CFG = src._slots_cfg()
EXCL = [re.compile(p, re.I) for p in CFG["exclude_patterns"]]
LEGACY = [re.compile(c["legacy"], re.I) for c in CFG["upgrade_chains"]]
hit = lambda s: any(p.search(s) for p in EXCL)
# catalogue entries the T15 audit flags for removal after Run 18: true positives, not false ones
KNOWN_TRUE = {"Daedric Enigma -Daedric Princes Voice Rework- SSE  (Old Version) 2.5"}


class Policy(unittest.TestCase):
    def test_policy_and_chains_are_well_formed(self):
        self.assertNotIn(b"\r\n", (ROOT / "config" / "renewal-slots.json").read_bytes())
        self.assertEqual({"quality_first": True, "min_fps_floor": 30, "prefer_resolution_order": ["8K", "4K", "PBR", "2K", "1K"],
                          "require_runtime_compat": "1.7.104", "staleness_months": 18, "hardware_ceiling_maximize": True,
                          "auto_replace_stale_same_category": True}, CFG["policy"])
        ids = [c["id"] for c in CFG["upgrade_chains"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(c["legacy"].startswith("^") for c in CFG["upgrade_chains"]))  # title-anchored: a summary naming the legacy mod never blocks
        self.assertTrue({"dar-to-oar", "fnis-nemesis-to-pandora", "mco-skysa-to-bfco", "enb-evlas-to-community-shaders", "controlmap-to-kontrol",
                         "legacy-textures-to-pbr-parallax", "legacy-lighting-to-lux"} <= set(ids))


class Excludes(unittest.TestCase):
    def test_blocks_outdated_gog_conflicts_and_english_renamers(self):
        for s in ("OUTDATED Realistic Greatsword Combat Animation Overhaul", "Brutal Flora Harvest Fix (Obsolete)", "ReProccer Reborn (OBSOLETE)",
                  "Iconic's Real Hay (Legacy)", "Tomato's PBR Whiterun (OLD)", "Some Voice Rework SSE (Old Version) 2.5", "Enigma (Redundant)",
                  "Auri - Dismount AI fix\nDEPRECATED AS OF AURI 2.0.", "Some Fix\nThis mod is no longer supported.",
                  "Cool Mod - GOG version", "Cool Mod [GOG]", "Cool Mod\nPatch for the GOG release only", "Cool Mod\n1.6.1170 only build",
                  "For Honor Power Attack", "Simple Power Attacks", "Power Attack Key NG",
                  "Tamrielic Names\nA name pack for NPCs Names Distributor.", "Improvement Names Customized", "Unique Region Names",
                  "Book Names SkyPatcher", "Soul Gem Universal Sorting - SkyPatcher", "EVLaS - Enhanced Volumetric Lighting and Shadows",
                  "Pretty Clouds\nRequires EVLaS.", "Paraglider - no ESP version", "Controlmap.txt Fixed",
                  "hank's gamepad and controller fixes\nAn edited controlmap.txt file"):
            self.assertTrue(hit(s), s)

    def test_zero_false_positives_on_curated_catalogue_and_active_stack(self):
        names = [r["name"] for r in src.load_global_sources()["curated_entries"]]
        names += [e["name"] for e in json.loads((ROOT / "config" / "modlist-catalog.json").read_bytes().decode("utf-8-sig"))["entries"] if e.get("enabled", True)]
        self.assertEqual(KNOWN_TRUE, {n for n in names if hit(n)})
        self.assertEqual([], [n for n in names if any(p.search(n) for p in LEGACY)])
        live = ("Faster Decompression\nImproves loading times by replacing the game's outdated decompression libraries.",
                "DrJacopo's - 3D Thistle\nA 3D replacer for the outdated thistle plant.", "Bow Before The Dead - Draugr Sounds Legacy Edition - SSE PORT",
                "Immersive Interactions - Animated Actions - Legacy Settings Loader", "Environs - Abandoned Abodes 1.0.4", "Kontrol",
                "Inventory Renamer SKSE", "Lux - SkyPatcher", "Pandora Behaviour Engine v5.0.0-beta", "NORDIC UI - Interface Overhaul - CHT Translation",
                "Open Animation Replacer\nModern replacement for Dynamic Animation Replacer.", "BFCO - elden rim moveset collection (SCAR)",
                "Community Shaders", "Paraglider", "Cool Mod\nSupports the Steam and GOG versions.", "Cool Mod\nWorks on GOG and Steam.",
                "House of Horrors Divine Intervention", "Better Jumping SE\nSupports SE and AE; no controlmap edit needed for AE.",
                "NND CHT Translation\nTraditional Chinese names for NPCs Names Distributor.", "Precision\nCompatible with Simple Power Attacks? No.",
                "Sky Sync - Community Shaders 1.1.0", "Vivid Landscapes - Complex Parallax Occlusion Snow",
                "NPCs Names Distributor")  # the framework stays curated (global-sources); only its English name packs are blocked
        self.assertEqual([], [s for s in live if hit(s) or any(p.search(s) for p in LEGACY)])

    def test_linear_time_on_40kb_adversarial_inputs(self):
        k = 40_000
        evil = ["OUTDATED " * (k // 9), "a " * (k // 2) + "GOG", "GOG " * (k // 4), "for " * (k // 4) + "NND", "NPCs " * (k // 5), "control " * (k // 8),
                "Paraglider " + "x " * (k // 2), "(" * k, "requires " * (k // 9) + "EVLaS", "x" * k + " controlmap", "a\n" * (k // 2) + "GOG version",
                "Dynamic Animation Replacer " * (k // 27), "Skyrim HD " * (k // 10), "no longer " * (k // 10), "[" * k + "legacy"]
        self.assertTrue(all(len(s) >= 39_000 for s in evil))
        t = time.process_time()
        for s in evil:
            for p in EXCL + LEGACY: p.search(s)
        self.assertLess(time.process_time() - t, 1.5)


class Supersession(unittest.TestCase):
    def test_installed_successor_blocks_its_legacy_mods(self):
        on = [{"name": "Open Animation Replacer"}, {"name": "Lux"}, {"name": "Kontrol"}, {"name": "Community Shaders"}]
        pats = src._excl(CFG, on)
        blocked = lambda s: any(p.search(s) for p in pats)
        self.assertTrue(all(map(blocked, ("Dynamic Animation Replacer", "ELFX - Enhanced Lights and FX", "Relighting Skyrim SSE",
                                          "Controlmap.txt Fixed", "EVLaS", "ENB Light"))))
        self.assertFalse(any(map(blocked, ("Lux Orbis", "Open Animation Replacer - IED Conditions", "Lanterns of Skyrim II"))))
        off = src._excl(CFG, [{"name": "Lux", "enabled": False}])  # a disabled successor proves nothing
        self.assertFalse(any(p.search("Relighting Skyrim SSE") for p in off))
        self.assertEqual(len(EXCL), len(src._excl(CFG, [])))
        self.assertEqual(len(EXCL), len(src._excl(CFG, [{"name": "Lux - Translation"}, {"name": "Open Animation Replacer - Patch"}])))  # addon/CHT never proves a successor

    def test_curated_slot_prefers_the_stronger_successor(self):
        slot = next(s for s in CFG["slots"] if s["slot_id"] == "animation-replacer")
        oar = next(c for c in slot["known_candidates"] if c["id"] == "oar-92109")
        self.assertEqual((["dar-33746"], True), (oar["supersedes"], "1.7.104" in oar["runtimes"]))
        dar = next(c for c in slot["known_candidates"] if c["id"] == "dar-33746")
        self.assertGreater(oar["quality_tier"], dar["quality_tier"])


class QualityFirst(FakeMO2, unittest.TestCase):
    POL = CFG["policy"]

    def test_hi_res_pbr_outranks_1k_2k_above_floor_and_falls_back_below(self):
        tier = lambda name, fps: src._peer_tier(3000, name, self.POL, fps)
        for fps in (None, 60, 83.5):
            self.assertGreater(tier("Rocks 4K PBR", fps), tier("Rocks 1K", fps))
            self.assertGreater(tier("Rocks 8K", fps), tier("Rocks 2K", fps))
        self.assertLess(tier("Rocks 4K PBR", 29.3), tier("Rocks 1K", 29.3))
        self.assertEqual(tier("Rocks 1K", 29.3), tier("Rocks 1K", 90))
        self.assertEqual(0, src._qf_bump("Rocks 4K PBR", {"quality_first": False}, 90))
        self.assertEqual(1, src._peer_tier(0, "Rocks 4K", self.POL, 10))  # clamped: never below tier 1

    def test_measured_fps_is_the_c1_winner_worst_vista(self):
        self.ctx.profile_dir.mkdir(parents=True)
        self.assertIsNone(src._c1_fps(self.ctx))
        vis = lambda *f: [{"frame_time": {"median_fps": x}} for x in f] + [{"key": "no telemetry"}]
        (self.ctx.profile_dir / "modops-c1.json").write_text(json.dumps({"winner": {"name": "high"}, "presets": [
            {"name": "ultra", "status": "FAIL", "vistas": vis(29.3, 60.8)}, {"name": "high", "status": "PASS", "vistas": vis(83.5, 86.7)},
            {"name": "high", "status": "PASS", "vistas": vis(95.5)}]}), encoding="utf-8")
        self.assertEqual(83.5, src._c1_fps(self.ctx))
        (self.ctx.profile_dir / "modops-c1.json").write_text("[1]", encoding="utf-8")
        self.assertIsNone(src._c1_fps(self.ctx))
        for body in ({"winner": {}, "presets": [{"status": "PASS", "vistas": vis(70.0)}]}, {"winner": {"name": "high"}, "presets": [{"name": "high", "status": "PASS", "vistas": vis(True)}]}):
            (self.ctx.profile_dir / "modops-c1.json").write_text(json.dumps(body), encoding="utf-8")
            self.assertIsNone(src._c1_fps(self.ctx))  # an unnamed winner matches nothing; a bool is not an fps


class AllCategoryRenewal(FakeMO2, unittest.TestCase):
    TEX, GP, Q, AU = (sort.CATEGORIES[i] for i in (3, 8, 9, 10))

    def test_every_category_has_renewal_coverage(self):
        for c in sort.CATEGORIES[:12]:
            self.assertTrue(any(sl["category"] == c and any(k.get("supersedes") for k in sl["known_candidates"]) for sl in CFG["slots"]), c)
        self.catalog([])
        cov = src.discover_renewal_spec(self.ctx, slots_path=ROOT / "config" / "renewal-slots.json")["category_coverage"]
        self.assertEqual(list(sort.CATEGORIES), list(cov))
        self.assertEqual([], [c for c, v in cov.items() if not (v["slots"] or v["pipeline_auto_renew"])])
        self.assertEqual([], [c for c, v in cov.items() if not v["stale_capable"] and c != "Generated"])

    def test_round_robin_stale_discovery_never_starves_a_category(self):
        ents = [self.entry(f"Tex {i}", kind="nexus", modid=500 + i, category=self.TEX, file_date_epoch=1 + i) for i in range(8)]
        ents += [self.entry(n, kind="nexus", modid=m, category=c, file_date_epoch=100) for n, m, c in (("Gp", 601, self.GP), ("Qs", 602, self.Q), ("Au", 603, self.AU))]
        self.catalog(ents)
        spec = src.discover_renewal_spec(self.ctx, discover=True, save_mode="clean_save", slots_path=ROOT / "config" / "renewal-slots.json",
                                         query_fn=lambda *_a, **_k: {"mods": {"nodes": []}}, files_fn=lambda *_a, **_k: [], contents_fn=lambda *_a, **_k: [])
        self.assertEqual({"stale-500", "stale-501", "stale-502", "stale-601", "stale-602", "stale-603"}, {k for k in spec["slots"] if k.startswith("stale-")})

    def test_mirrored_nexus_and_direct_entries_get_mirror_updates(self):
        rel = lambda tag, *names: {"tag_name": tag, "assets": [{"name": n, "digest": "sha256:" + "ef" * 32,
                                   "browser_download_url": f"https://github.com/o/gh/releases/download/{tag}/{n}"} for n in names]}
        mir = [{"name": "Gh Mod", "modid": 7, "kind": "github", "repo": "o/gh"}]
        e = {"name": "Gh Mod", "kind": "nexus", "modid": 7, "version": "1.0"}
        obs = src.check_mirror_updates([e, {**e, "kind": "direct"}], mirrors=mir, github_fn=lambda _r: rel("v1.4", "gh-1.4.7z"))
        self.assertEqual([("github", "1.0", "v1.4", "ef" * 32)] * 2, [(o["source"], o["installed"], o["available"], o["mirror"]["sha256"]) for o in obs])
        self.assertEqual([], src.check_mirror_updates([e], mirrors=mir, github_fn=lambda _r: rel("v1.0", "gh-1.0.7z")))  # not newer
        self.assertEqual([], src.check_mirror_updates([{**e, "modid": 8}], mirrors=mir, github_fn=lambda _r: rel("v9", "gh-9.7z")))  # no mirror
        gh = {"name": "Gh Mod", "kind": "github", "repo": "o/gh", "version": "1.0"}  # run_update covers github via detect_updates
        self.assertEqual([], src.check_mirror_updates([gh], mirrors=[], github_fn=lambda _r: rel("v1.4", "gh-1.4.7z")))

class VfsSupersession(unittest.TestCase):
    PAIRS = (("Cool Mod (Old Version)", "Cool Mod", "SUPERSEDED_MOD"), ("Fancy Hair [Deprecated]", "Fancy Hair SE", "SUPERSEDED_MOD"),
             ("Rocks (Outdated)", "Rocks Remastered", "SUPERSEDED_MOD"), ("Dynamic Animation Replacer", "Open Animation Replacer", "SUPERSEDED_BY_UPGRADE_CHAIN"),
             ("Enhanced Lights and FX", "Lux", "SUPERSEDED_BY_UPGRADE_CHAIN"), ("Skyrim Flora Overhaul SE", "Happy Little Trees", "SUPERSEDED_BY_UPGRADE_CHAIN"),
             ("Amazing Follower Tweaks SE", "Nether's Follower Framework", "SUPERSEDED_BY_UPGRADE_CHAIN"),
             ("Auto Unequip Shield to Back for Skyrim SE - Backshields SE", "Immersive Equipment Displays 1.7.4", "SUPERSEDED_BY_UPGRADE_CHAIN"))

    def guard(self, names):
        with tempfile.TemporaryDirectory() as d:
            for n in names: (Path(d) / "mods" / n).mkdir(parents=True)
            return sort.vfs_ui_map_guard(d, list(names))[1]

    def test_legacy_mods_retire_only_when_a_successor_is_active(self):
        self.assertEqual({old: why for old, _new, why in self.PAIRS}, self.guard([n for p in self.PAIRS for n in p[:2]]))
        self.assertEqual({}, self.guard([old for old, _new, _why in self.PAIRS]))
        self.assertEqual({}, self.guard(["Immersive Citizens - AI Overhaul SE"]))  # a legacy name matching its own successor pattern retires nothing
        elfx, alla, chain = "Enhanced Lights and FX", "Automated Leveled List Addition", "SUPERSEDED_BY_UPGRADE_CHAIN"
        for names, want in ((["Immersive Citizens - AI Overhaul SE", "CHT - Immersive Citizens - AI Overhaul SE"], {}), ([elfx, "Lux Via"], {}),
                            ([elfx, "JK's Skyrim - Lux Patch"], {}), ([elfx, "Lux"], {elfx: chain}), ([alla, "SkyPatcher - NARC Remade"], {}),
                            ([alla, "SkyPatcher 8.0.1"], {alla: chain}), (["Dynamic Animation Replacer", "[CHT] Open Animation Replacer"], {})):
            with self.subTest(names=names): self.assertEqual(want, self.guard(names))  # patches, CHT overlays and consumer packs are not successors


if __name__ == "__main__":
    unittest.main()
