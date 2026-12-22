"""T15: quality-first renewal policy, upgrade_chains supersession and hardened ReDoS-safe exclude patterns."""
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import json, os, re, sys, tempfile, time, unittest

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


class QualityVfsRank(FakeMO2, unittest.TestCase):
    def test_tiers_and_sort_mods_order_with_explicit_edges_winning(self):
        import modops
        tiers = {"Illustrious Whiterun 8K PBR": 0, "Kanjs - Nests and Eggs PBRed": 0, "Vanilla PBR AIO": 1, "SMIM PBR": 1, "Rocks Complex Parallax": 2,
                 "Rocks 4K": 3, "Rocks High Poly": 3, "Skyrim 202X Downscale 4K": 4, "Wet and Cold SE 2.4.0": 4, "Skyland Whiterun": 5, "Rocks 2K": 5,
                 "Rocks 1K": 6, "Iconic Hay (Legecy)": 6, "Osmodius Pack": 6, "Rocks 2016": 6, "Rock4Kids": 4, "UI Overhaul": 4}
        self.assertEqual(tiers, {n: sort.quality_vfs_rank(n) for n in tiers})
        (self.mo2 / "mods" / "Plain Rocks" / "PBRNifPatcher").mkdir(parents=True)
        self.assertEqual((0, 4), (sort.quality_vfs_rank("Plain Rocks", root=self.mo2 / "mods" / "Plain Rocks"), sort.quality_vfs_rank("Plain Rocks")))
        self.assertEqual(4, sort.quality_vfs_rank("Plain Rocks", root=self.mo2 / "mods" / "missing"))
        e = lambda n, **k: self.entry(n, **k)
        low = ["Rocks 1K", "Skyland Whiterun", "Skyking Alchemy Ingredients", "Wet and Cold SE 2.4.0", "Rocks 4K", "Rocks Complex Parallax", "Vanilla PBR AIO",
               "Kanjs - Nests and Eggs PBRed", "Wet and Cold - Cleaned and Upscaled PBR", "Illustrious Whiterun 8K PBR"]
        self.assertEqual(["Kanjs - Nests and Eggs PBRed", "Wet and Cold - Cleaned and Upscaled PBR", "Illustrious Whiterun 8K PBR", "Vanilla PBR AIO", "Rocks Complex Parallax",
                          "Rocks 4K", "Skyking Alchemy Ingredients", "Wet and Cold SE 2.4.0", "Skyland Whiterun", "Rocks 1K"], modops.sort_mods([e(n) for n in low]))  # ties keep catalogue order
        self.assertEqual(["Plain Rocks", "Rocks 4K"], modops.sort_mods([e("Rocks 4K"), e("Plain Rocks")], self.mo2))  # PBRNifPatcher folder on disk
        for k in ("requires", "dependencies", "after"):  # an explicit edge beats the quality rank
            self.assertEqual(["Skyland Whiterun", "Illustrious Whiterun 8K PBR"], modops.sort_mods([e("Illustrious Whiterun 8K PBR"), e("Skyland Whiterun", **{k: ["Illustrious Whiterun 8K PBR"]})]), k)
        self.assertEqual(["Skyland Whiterun", "Illustrious Whiterun 8K PBR"], modops.sort_mods([e("Illustrious Whiterun 8K PBR", before=["Skyland Whiterun"]), e("Skyland Whiterun")]))
        cyc = [e("A 1K", after=["B 4K"]), e("B 4K", after=["A 1K"], requires=["A 1K"])]
        self.assertEqual(["B 4K", "A 1K"], modops.sort_mods(cyc))  # an after/before cycle falls back to the hard edges

    def test_null_edges_and_a_soft_cycle_keep_every_other_soft_edge(self):
        import modops
        e = lambda n, **k: self.entry(n, **k)
        self.assertEqual(["Rocks 4K", "Rocks 1K"], modops.sort_mods([e("Rocks 1K", after=None, before=None, requires=None), e("Rocks 4K", dependencies=None)]))
        out = modops.sort_mods([e("A 2K", after=["B 2K"]), e("B 2K", after=["A 2K"]), e("C 8K"), e("D 1K", after=["C 8K"]), e("E 1K", before=["C 8K"])])
        self.assertTrue(out.index("D 1K") < out.index("C 8K") < out.index("E 1K"), out)  # A<->B cycle drops one edge, D/E rules survive
        self.assertEqual(sorted(["X 4K", "Y 1K"]), sorted(modops.sort_mods([e("X 4K", requires=["Y 1K"]), e("Y 1K", requires=["X 4K"])])))  # hard cycle

    def test_translation_overlays_outrank_english_4k_bases(self):
        import modops
        e, r = self.entry, sort.quality_vfs_rank
        fl = "zz - FastLean V8 Unified Taiwan CHT Overlay"
        cht = "CHT - Final Translation Patch"
        lsc = "Lore-Friendly Load Screen Compendium 2.1 - 16-9 4K"
        self.assertEqual(0, r(fl, {"name": fl, "kind": "translation"}))
        self.assertEqual((0, 4), (r("Some Mod", {"category": "Translation"}), r("UI - Traditional Chinese", {"category": "Translation", "requires": ["UI"]})))
        self.assertEqual(4, r("Some Mod", {"name": "Some Mod"}))
        self.assertEqual((3, 5), (r("Some 4K Mod"), r("Some 2K Mod")))
        tr = lambda n: e(n, kind="translation")
        got = modops.sort_mods([e(lsc), tr(fl), tr(cht)])
        self.assertEqual([fl, cht, lsc], got)
        got = modops.sort_mods([e("Some 2K Mod"), e("Some 4K Mod")])
        self.assertEqual(["Some 4K Mod", "Some 2K Mod"], got)

    def test_detect_updates_covers_every_pinned_core_tool(self):
        import modops
        nx = lambda m: [{"version": "999.0", "category": "MAIN"}]
        rows = [r for r in modops.detect_updates(self.ctx, [], github_lookup=lambda r: "v999", nexus_lookup=nx) if r["source"] == "tool"]
        core = {"7-Zip", "Pandora Behaviour Engine+", "Mod Organizer 2", "SKSE64", "LOOT", "xEdit (SSEEdit64)", "PGPatcher", "FasterNGIO", "BodySlide", "Synthesis", "EasyNPC"}
        self.assertTrue(core <= {r["name"] for r in rows} and all(r["update"] for r in rows if r["name"] in core))
        self.assertEqual({"unknown"}, {r["available"] for r in modops.detect_updates(self.ctx, [], github_lookup=lambda r: {}[r], nexus_lookup=lambda m: {}[m])})


class LowerResAndOrphans(unittest.TestCase):
    def guard(self, mods):
        with tempfile.TemporaryDirectory() as d:
            for n, tops in mods.items():
                for t in tops: (Path(d) / "mods" / n / t).mkdir(parents=True)
                (Path(d) / "mods" / n).mkdir(parents=True, exist_ok=True)
            return sort.vfs_ui_map_guard(d, list(mods))[1]

    def test_lower_res_duplicates_retire_without_mesh_or_plugin_loss(self):
        T, TM = ("textures",), ("textures", "meshes")
        pairs = {"ElSopa - HD Keys Redone 1K": "ElSopa - HD Keys Redone SE", "ElSopa HD - Dirt Blast SE 2K": "ElSopa HD - Dirt Blast SE",
                 "ElSopa HD - Remade Better Dust Piles 2K": "ElSopa HD - Remade Better Dust Piles SE", "Rally's Lava": "Rally's Lava 4K",
                 "ElSopa HD - Unique Hand Made Signs Overhaul SE 2K": "ElSopa HD - Unique Hand Made Signs Overhaul SE", "Rally's Water Foam": "Rally's Water Foam HQ - 4K",
                 "Rally's Werewolf Totems": "Rally's Werewolf Totems 4K-2K", "Quality CubeMaps - HD Cube Maps Optimized 1.02": "Quality CubeMaps - HD Cube Maps 1.02",
                 "Glowing Ore Veins 300 SSE - Optimized 1.0": "Glowing Ore Veins 300 SSE"}
        self.assertEqual(dict.fromkeys(pairs, "LOWER_RES_DUPLICATE"), self.guard({n: T for p in pairs.items() for n in p}))
        keep = {"Embers XD": ("embers xd.esp", "textures"), "Embers XD 4K": T, "Wet and Cold SE 2.4.0": ("wetandcold.esp",), "Wet and Cold SE 4K": T,
                "GDOS SE 1.1": ("gdos.bsa",), "GDOS SE 4K": T, "Pilgrim 1.3.1": ("skse",), "Pilgrim 4K": T, "Rally's Rocks": TM, "Rally's Rocks 4K": T,
                "Tomato's Rocks": T, "Tomato's Rocks PBR": T, "Lamps 1K": ("pbrnifpatcher",), "Lamps 4K": T, "Abc 1K": T, "Abc 4K": T}
        self.assertEqual({}, self.guard(keep))  # plugin/BSA/DLL, meshes vs textures-only, PBR addon, PBRNifPatcher and short stems stay
        T = ("textures",)
        self.assertEqual({"Skyrim 202X Downscale 4K": "OBSOLETE_DOWNSCALE_PACK"}, self.guard(dict.fromkeys(["Skyrim 202X", "Skyrim 202X Downscale 4K", "Vanilla PBR AIO"], T)))
        self.assertEqual({}, self.guard(dict.fromkeys(["Skyrim 202X - Part 1 - 4K", "Skyrim 202X - Part 2 - 2K"], T)))
        self.assertEqual(("skyrim 202x - part 1", "skyrim 202x - part 2", 0, 1, 3), (sort._dup_stem("Skyrim 202X - Part 1 - 4K"), sort._dup_stem("Skyrim 202X - Part 2 - 2K"),
                         sort._dup_score("Skyrim 202X Downscale 4K"), sort._dup_score("Skyrim 202X"), sort._dup_score("Mod 4K-2K")))
        for mods, want in (({"Nordic Armor SE": ("nordic.esp", "meshes"), "Nordic Armor SE 2K": T}, {}), ({"Wet and Cold SE 2.4.0": ("wet.esp", "textures"), "Wet and Cold SE 2K": T}, {}),
                           ({"Wet and Cold SE 4K": ("wet.esp", "textures"), "Wet and Cold SE 2K": T}, {"Wet and Cold SE 2K": "LOWER_RES_DUPLICATE"}),
                           ({"FX Overhaul 2K": ("textures", "sound"), "FX Overhaul 4K": T}, {}), ({"FX Overhaul 2K": ("textures", "docs"), "FX Overhaul 4K": T}, {"FX Overhaul 2K": "LOWER_RES_DUPLICATE"})):
            with self.subTest(mods=mods): self.assertEqual(want, self.guard(mods))  # never loses an asset folder or a base mod's own textures

    def test_dup_stem_is_linear_on_adversarial_suffixes(self):
        start = time.perf_counter()
        self.assertEqual("mod" + " - 4k-2k" * 200 + " (pbr)", sort._dup_stem("Mod" + " - 4K-2K" * 200 + " (PBR)"))
        self.assertEqual("mod", sort._dup_stem("Mod" + " - 4K-2K" * 200))
        self.assertLess(time.perf_counter() - start, 0.05)

    def test_orphan_hair_patch_retires_only_without_its_base(self):
        patch = "Faithful Faces - Vanilla Hair Remake SMP - Consistency Patches"
        self.assertEqual({patch: "ORPHAN_HAIR_PATCH"}, self.guard({patch: (), "Faithful Faces": ()}))
        for base in ("Vanilla hair remake", "Vanilla hair remake SMP"):
            self.assertEqual({}, self.guard({patch: (), base: ()}), base)
        self.assertIsNotNone(sort._OBSOLETE_TEX.search("Iconic's Real Hay (Legecy)"))


class LuxHdrGate(FakeMO2, unittest.TestCase):
    def test_lux_hdr_plugin_follows_the_measured_display(self):
        import modops
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        for p in ("Lux.esp", "Lux - HDR.esp"): (self.mo2 / "mods" / "Lux" / p).write_bytes(b"TES4" + bytes(20))
        ents = [self.entry("Lux", plugins=["Lux.esp", "Lux - HDR.esp"])]
        self.catalog(ents)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        rows = lambda: (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        for hdr, want in ((False, "Lux - HDR.esp"), (True, "*Lux - HDR.esp"), (None, "*Lux - HDR.esp")):
            rep = self.ctx.profile_dir / "modops-hardware-report.json"
            rep.write_text(json.dumps({"display": {"hdr_active": hdr}} if hdr is not None else {}), encoding="utf-8")
            modops.write_profile(self.ctx, ents)
            self.assertIn(want, rows(), hdr)
            self.assertIn("*Lux.esp", rows())


class PotatoStrippers(unittest.TestCase):
    def test_quality_strippers_and_lighting_conflicts_are_blocked(self):
        for s in ("Remove Landscape Vertex Color", "Remove Clouds", "Remove Dust Fog Smoke Mist Glow", "Remove Small Rocks", "Remove Blurry Snowflakes",
                  "Remove All Ugly Dead Shrubs and Thickets", "Skyrim Performance - More FPS", "Interior Floating Fog Remover", "Ugly Wind-and-Snow Effect Remover",
                  "Pebbles and Underwater Grass Remover", "Faster HDT-SMP - Ultra Performance Config", "Skyrim is Luminous - SkyPatcher", "DALC Fix KreatE Preset", "Interior DALC Fix"):
            self.assertTrue(hit(s), s)
        for s in ("Remove Ugly Torch Glow Special Edition 1.0", "Faster HDT-SMP", "Clouds Remastered", "Lux", "DALC", "How to Remove Clouds", "Interior Lighting Fix"):
            self.assertFalse(hit(s), s)  # the catalogue's torch-glow entry, successors and mid-title mentions stay
        ids = {i: r for i, r in CFG["blocked_modids"].items() if r.startswith(("QUALITY_FIRST_", "LIGHTING_CONFLICT", "REDUNDANT_INI", "OBSOLETE_PRE_PBR", "SUPERSEDED_AUDIO"))}
        self.assertEqual(27, len(ids))
        self.assertTrue({"64132", "5679", "112540", "89992", "2477", "151035", "83757", "144637", "1782", "21034", "23419", "23420"} <= set(ids))
        cat = {str(e.get("modid")) for e in json.loads((ROOT / "config" / "modlist-catalog.json").read_bytes().decode("utf-8-sig"))["entries"]}
        cur = {str(r.get("modid")) for r in src.load_global_sources()["curated_entries"]}
        self.assertEqual(set(), set(ids) & (cat | cur))
        self.assertFalse({"26687", "30029", "11222"} & set(CFG["blocked_modids"]))
        slot = next(s for s in CFG["slots"] if s["slot_id"] == "vanilla-hair-replacer")
        self.assertEqual(["salt-wind-45147"], next(c for c in slot["known_candidates"] if c["modid"] == 63979)["supersedes"])


class CharacterSeams(unittest.TestCase):
    """Run 18/19: skin UV seams, orphan HPH morphs, skin fix ordering and post-FaceGen NPC_ clobbers."""
    def guard(self, mods, order=None):
        with tempfile.TemporaryDirectory() as d:
            for n, files in mods.items():
                for rel, size in files.items():
                    (p := Path(d) / "mods" / n / rel).parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"\0" * size)
                (Path(d) / "mods" / n).mkdir(parents=True, exist_ok=True)
            return sort.vfs_ui_map_guard(d, list(order or mods))

    def test_blocked_modids_and_chains_retire_legacy_skins(self):
        new = {"37485", "49327", "20517", "160357", "70691", "82271", "133392"}
        self.assertTrue(new <= set(CFG["blocked_modids"]) and not {"45147", "57701"} & set(CFG["blocked_modids"]))
        cat = json.loads((ROOT / "config" / "modlist-catalog.json").read_bytes().decode("utf-8-sig"))["entries"]
        self.assertEqual(set(), new & {str(e.get("modid")) for e in cat})
        chains = {c["id"]: c for c in CFG["upgrade_chains"]}
        live = [e["name"] for e in cat if e.get("enabled", True)]
        for i in ("male-skin-zzjay-to-bnp", "unp-vanilla-to-cbbe-3ba", "vanilla-hair-efm-fix-to-vhr", "helmet-toggle-smp-cfg-to-fsmp", "skip-opening-to-ap"):
            self.assertEqual([], [n for n in live if re.search(chains[i]["legacy"], n, re.I)], i)
        chain = "SUPERSEDED_BY_UPGRADE_CHAIN"
        for old, new_, want in (("Males Of Skyrim by zzjay", "BnP Male Skin 4K", chain), ("Males Of Skyrim by zzjay", "BnP Male Skin 2.2 Fix", None),
                                ("Vanilla Body with UNP Textures", "CBBE 3BA", chain), ("Vanilla Hairs Fixes (EFM Compatibility)", "Vanilla hair remake", chain),
                                ("Vanilla Hairs Fixes (EFM Compatibility)", "Vanilla hair remake SMP - NPCs", None), ("Helmet Toggle 2 - SMP Hair Fix", "Faster HDT-SMP", chain),
                                ("Skip The Opening Video", "Alternate Perspective", chain), ("Skip The Opening Video", "Alternate Perspective - Alternate Start", None)):
            with self.subTest(old=old, new=new_): self.assertEqual({old: want} if want else {}, self.guard({old: {}, new_: {}})[1])

    def test_orphan_hph_mods_retire_only_without_high_poly_head(self):
        meep, waifu, tex = "LDD - MEEP for HPH", "Waifu Expression Redux (With High Poly Head Support)", "Argonian Textures for HPH"
        mods = {meep: {"meshes/actors/character/character assets/eyes.nif": 1}, waifu: {"meshes/actors/character/character assets/femalehead.tri": 1},
                tex: {"textures/a.dds": 1}, "Vanilla Head": {"meshes/actors/character/character assets/femalehead.nif": 83_000}}
        self.assertEqual({meep: "ORPHAN_HPH_MOD", waifu: "ORPHAN_HPH_MOD"}, self.guard(mods)[1])
        self.assertEqual({}, self.guard({**mods, "High Poly Head": {"High Poly Head.esm": 1}})[1])
        self.assertEqual({}, self.guard({**mods, "HPH Meshes": {"meshes/actors/character/character assets/FemaleHead.nif": 300_000}})[1])

    def test_skin_update_and_fix_move_above_their_base(self):
        names = ["Modops - Output", "BnP Female Skin 4K CBBE", "BnP Male Skin 4K", "Other Mod"] + ["BnP Female Skin 2.1 Update", "BnP Male Skin 2.2 Fix"]
        order, off, moves = self.guard({n: {"textures/a.dds": 1} for n in names}, names)
        self.assertEqual({}, off)
        self.assertEqual(["Modops - Output", "BnP Female Skin 2.1 Update", "BnP Female Skin 4K CBBE", "BnP Male Skin 2.2 Fix", "BnP Male Skin 4K", "Other Mod"], order)
        self.assertEqual([{"mod": "BnP Female Skin 2.1 Update", "action": "above BnP Female Skin 4K CBBE"}, {"mod": "BnP Male Skin 2.2 Fix", "action": "above BnP Male Skin 4K"}], moves)
        self.assertEqual([], self.guard({n: {"textures/a.dds": 1} for n in names[4:] + names[:4]}, names[4:] + names[:4])[2])  # already above: no move

    def test_face_forward_repairs_post_facegen_clobbers_but_never_the_player(self):
        import modops_faceforward as ff
        ok = lambda: {"face": [(b"PNAM", b"skyrim.esm:000800")], "templated": False}
        keys = (("skyrim.esm", "00000800"), ("skyrim.esm", "00000007"), ("skyrim.esm", "00000900"))
        class Model:
            records = {"immersive weapons.esp": {k: ok() for k in keys}}
            tables = type("T", (), {"exists": staticmethod(lambda p: True)})
            winner = lambda self, key: "immersive weapons.esp"
            assess = lambda self, key: ("match" if key[1] == "00000900" else "mismatch", None, None, Model.src, ok(), Model.geom, {"PNAM"})
        for src_, geom, want in (("npc appearances merged.esp", ("loose", "EasyNPC Output"), [(keys[0], "immersive weapons.esp", "npc appearances merged.esp")]),
                                 ("immersive weapons.esp", ("loose", "Mod"), []), ("skyrim.esm", ("game",), [])):  # winner's own or vanilla FaceGen: no repair
            Model.src, Model.geom = src_, geom
            with self.subTest(src=src_): self.assertEqual(want, [r[:3] for r in ff.detect(Model())])


class KnownCtdDll(unittest.TestCase):
    """Run 23: Whereabouts.dll 2.2.0 crashes 1.7.104 in its kNewGame callback."""
    def test_holistic_qa_flags_only_an_active_whereabouts_dll(self):
        import modops_audit as audit
        mod = "Whereabouts NPC Tracker"
        for row, dll, bad in ((f"+{mod}", "Whereabouts.dll", True), (f"-{mod}", "Whereabouts.dll", False), (f"+{mod}", "Other.dll", False)):
            with self.subTest(row=row, dll=dll), tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):
                (p := Path(d) / "mods" / mod / "SKSE" / "Plugins" / dll).parent.mkdir(parents=True)
                p.write_bytes(b"MZ")
                (prof := Path(d) / "p").mkdir()
                (prof / "modlist.txt").write_text(row + "\n", encoding="utf-8")
                patches = audit.holistic_qa(SimpleNamespace(profile_dir=prof, mo2=Path(d), game=None))["dimensions"]["patches"]
                self.assertEqual(["KNOWN_CTD_DLL_WHEREABOUTS"] if bad else [], patches.get("warnings", []))
                self.assertEqual("WARN" if bad else "UNKNOWN", patches["status"])

    def test_whereabouts_block_hits_no_other_enabled_entry(self):
        keys = {"whereabouts npc tracker", "soulslyly/whereabouts"}
        self.assertTrue(keys <= {n.casefold() for n in CFG["blocked_names"]})
        only = src.blocked_fn({"blocked_names": keys})
        self.assertTrue(only({"name": "Whereabouts NPC Tracker", "modid": 0}) and only({"repo": "Soulslyly/Whereabouts"}))
        cat = json.loads((ROOT / "config" / "modlist-catalog.json").read_bytes().decode("utf-8-sig"))["entries"]
        self.assertEqual([], [e["name"] for e in cat if e.get("enabled", True) and only(e)])
        rows = src.load_global_sources()["curated_entries"]  # its own curated row may stay: blocked_fn skips it
        self.assertEqual([], [r["name"] for r in rows if only(r) and r.get("repo") != "Soulslyly/Whereabouts"])


if __name__ == "__main__":
    unittest.main()
