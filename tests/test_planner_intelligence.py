"""Unit tests for 100x planner intelligence, MECE 55-subcategory balance, auto-edge wiring, hardware ceilings, and 5000-mod blueprint."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeCuration, FakeMO2, ROOT, github_release, modops, put

import modops_add as add
import modops_size as size
import modops_sources as src


class AntiFillerAndMainSelection(unittest.TestCase):
    def setUp(self):
        self.existing = [
            {"name": "Unofficial Skyrim Special Edition Patch", "enabled": True, "tier": 1000, "category": "1 Fixes, engine and SKSE frameworks"},
            {"name": "Vanilla PBR AIO 1.33.1", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
            {"name": "SMIM SE 2-08", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
            {"name": "Tomato's Whiterun PBR", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
            {"name": "Northern Roads 1.3.1", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
        ]

    def test_rejects_orphan_patches_non_mods_filler_bad_dlls_and_shadowed_textures(self):
        cat3 = "3 Textures: landscape, architecture, clutter"
        cases = (
            ({"name": "Windhelm Lighthouse - Consistency Patch", "category": "Patches"}, "ORPHAN_PATCH"),
            ({"name": "Northern Roads - Patch for Missing Town", "category": "Patches"}, None),
            ({"name": "Dragon Statue Modder's Resource", "nexus_category": "Modders Resources"}, "MODDERS_RESOURCE"),
            ({"name": "PGPatcher Tool", "file_name": "PGPatcher.zip"}, "NON_MOD"),
            ({"name": "Ultimate Cheat Room", "category": "8 Gameplay: perks, magic, economy, survival, alchemy, smithing"}, "FILLER_NOISE"),
            ({"name": "OldSKSE", "file_name": "OldSKSE 1.5.97", "dlls": True}, "INCOMPATIBLE_DLL_RUNTIME"),
            ({"name": "OldAE", "file_name": "OldAE 1.6.640", "dlls": True}, "INCOMPATIBLE_DLL_RUNTIME"),
            ({"name": "GoodNG", "file_name": "GoodNG 1.6.1170+ CommonLibSSE-NG", "dlls": True}, None),
            ({"name": "Skyland Whiterun 2K", "category": cat3}, "SHADOWED_BY_PBR"),
            ({"name": "Skyrim 202X Downscale 2K", "category": cat3}, "SHADOWED_BY_PBR"),
            ({"name": "Whiterun 2K Retexture", "file_name": "Whiterun 2K", "category": cat3}, "SHADOWED_BY_PBR"),
            ({"name": "Vanaheimr Solitude True PBR 4K", "category": cat3}, None),
        )
        for cand, want in cases:
            with self.subTest(name=cand["name"]):
                self.assertEqual(want, src.screen_candidate_quality(cand, self.existing, texture_tier="4K"))

    def test_pick_main_prefers_primary_over_patch_and_4k_mixed_over_2k(self):
        patch_trap = [
            {"fileId": 10, "name": "Main File", "category": "MAIN"},
            {"fileId": 20, "name": "AE Patch", "category": "MAIN"},
        ]
        self.assertEqual(10, src._pick_main(patch_trap)["fileId"])
        fixes_mod = [
            {"fileId": 10, "name": "(Part 1) SSE Engine Fixes", "category": "MAIN"},
            {"fileId": 20, "name": "(Part 2) Preloader", "category": "MAIN"},
        ]
        self.assertEqual(10, src._pick_main(fixes_mod, mod_name="SSE Engine Fixes")["fileId"])
        mixed_4k = [
            {"fileId": 10, "name": "Mod - 4K-2K", "category": "MAIN"},
            {"fileId": 20, "name": "Mod - 2K", "category": "MAIN"},
        ]
        self.assertEqual(10, src._pick_main(mixed_4k, "4K")["fileId"])
        norm_1k = [
            {"fileId": 10, "name": "Mod - 4K (1K normals)", "category": "MAIN"},
            {"fileId": 20, "name": "Mod - 2K", "category": "MAIN"},
        ]
        self.assertEqual(10, src._pick_main(norm_1k, "4K")["fileId"])

    def test_wrong_build_and_safe_name_counterexamples_fixed(self):
        bad_dll = {"name": "CoolSKSE.dll", "version": "1.0", "description": "1.5.97 only! Requires Address Library 2 or higher."}
        self.assertTrue(src.wrong_build(bad_dll))
        safe = src._safe_name("LPT9.esp", 76504, set())
        self.assertFalse(safe.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))})


class TaxonomyBalanceAndAutoEdges(unittest.TestCase):
    def test_mece_55_subcategories_and_cat3_overweight_detection(self):
        cfg = src._slots_cfg()
        self.assertEqual(55, len(cfg["subcategory_taxonomy"]))
        self.assertEqual(11, len(cfg["category_quotas"]))
        cat3 = "3 Textures: landscape, architecture, clutter"
        entries = [
            {"name": f"Wall PBR {i}", "enabled": True, "category": cat3} for i in range(15)
        ] + [
            {"name": "SSE Engine Fixes", "enabled": True, "category": "1 Fixes, engine and SKSE frameworks"},
            {"name": "SkyUI", "enabled": True, "category": "2 UI, HUD, QoL"},
            {"name": "RS Children Overhaul", "enabled": True, "category": "6 NPC and creature appearance, AI, behaviour"},
            {"name": "Skyrim's Got Talent", "enabled": True, "category": "10 Audio, music, immersion"},
            {"name": "Dragon War", "enabled": True, "category": "8 Gameplay: perks, magic, economy, survival, alchemy, smithing"},
        ]
        bal = size.audit_taxonomy_balance(entries, cfg)
        self.assertEqual(len(entries), bal["total"])
        self.assertEqual(len(entries), sum(bal["subcategories"].values()))
        self.assertIn(cat3, bal["overweight_categories"])
        self.assertEqual(1, bal["subcategories"]["6.4"])
        self.assertEqual(1, bal["subcategories"]["10.4"])
        self.assertEqual(1, bal["subcategories"]["8.12"])
        self.assertIn("5.4", bal["missing_subcategories"])

    def test_score_boosts_thin_subcategory_and_penalizes_overweight_cat3(self):
        cfg = src._slots_cfg()
        cat3 = "3 Textures: landscape, architecture, clutter"
        existing = [{"name": f"Brick {i}", "enabled": True, "category": cat3} for i in range(20)] + [
            {"name": "SkyUI", "enabled": True, "category": "2 UI, HUD, QoL"}
        ]
        bal = size.audit_taxonomy_balance(existing, cfg)
        bard = {"name": "Playable Bard Lute Overhaul", "category": "10 Audio, music, immersion", "plugins": ["Bard.esl"]}
        brick = {"name": "Another Brick 2K", "category": cat3, "plugins": ["Brick.esp"]}
        self.assertGreater(
            src.score_candidate_quality(bard, existing, texture_tier="4K", balance=bal, cfg=cfg),
            src.score_candidate_quality(brick, existing, texture_tier="4K", balance=bal, cfg=cfg),
        )

    def test_auto_wire_edges_covers_frameworks_pbr_hierarchy_patches_and_anchors(self):
        existing = [
            {"name": "Unofficial Skyrim Special Edition Patch", "enabled": True, "tier": 1000, "category": "1 Fixes, engine and SKSE frameworks"},
            {"name": "Address Library for SKSE Plugins", "enabled": True, "tier": 1000, "category": "1 Fixes, engine and SKSE frameworks"},
            {"name": "SMIM SE 2-08", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
            {"name": "Vanilla PBR AIO 1.33.1", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
            {"name": "Open Animation Replacer", "enabled": True, "tier": 1000, "category": "7 Animation, combat, movement (OAR/BFCO-compatible)"},
            {"name": "Spell Perk Item Distributor (SPID)", "enabled": True, "tier": 1000, "category": "11 Armour, weapons, items (distributed by SPID/KID)"},
            {"name": "Northern Roads 1.3.1", "enabled": True, "tier": 1000, "category": "3 Textures: landscape, architecture, clutter"},
            {"name": "Future Tier Mod", "enabled": True, "tier": 4500, "category": "9 Quests, new lands, dungeons, followers"},
        ]
        # 1. Specialized PBR pack wires after + overwrites over SMIM & Vanilla PBR AIO
        pbr = {"name": "Tomato's Solitude True PBR", "tier": 4000, "category": "3 Textures: landscape, architecture, clutter", "requires": []}
        src.auto_wire_edges(pbr, existing)
        self.assertIn("SMIM SE 2-08", pbr["after"])
        self.assertIn("Vanilla PBR AIO 1.33.1", pbr["overwrites"])
        # 2. OAR animation wires requires + after OAR
        anim = {"name": "Vanargand OAR Moveset", "tier": 4000, "category": "7 Animation, combat, movement (OAR/BFCO-compatible)", "requires": []}
        src.auto_wire_edges(anim, existing)
        self.assertIn("Open Animation Replacer", anim["requires"])
        self.assertIn("Open Animation Replacer", anim["after"])
        # 3. Patch wires patch_for + requires + after
        patch = {"name": "Northern Roads - PBR Compatibility Patch", "tier": 4000, "category": "Patches", "requires": []}
        src.auto_wire_edges(patch, existing)
        self.assertIn("Northern Roads 1.3.1", patch["patch_for"])
        self.assertIn("Northern Roads 1.3.1", patch["requires"])
        # 4. Generic quest gets USSEP anchor and never points to higher-tier Future Tier Mod
        quest = {"name": "The Whispering Crypt", "tier": 4000, "category": "9 Quests, new lands, dungeons, followers", "requires": []}
        src.auto_wire_edges(quest, existing)
        self.assertIn("Unofficial Skyrim Special Edition Patch", quest["after"])
        self.assertNotIn("Future Tier Mod", quest.get("after", []))
        # 5. ENTRY_FIELDS preserves after and overwrites
        self.assertTrue({"after", "overwrites"} <= add.ENTRY_FIELDS)


class HardwareCeilingAndRenewalGuards(FakeMO2, unittest.TestCase):
    def test_hardware_ceiling_adapts_across_pc_tiers_and_rtx5090_4k(self):
        low_pc = {"gpu": {"vram_bytes": 8 * 2**30}, "display": {"height": 1080}, "system": {"ram_bytes": 16 * 2**30}}
        mid_pc = {"gpu": {"vram_bytes": 16 * 2**30}, "display": {"height": 1440}, "system": {"ram_bytes": 32 * 2**30}}
        rtx5090 = {"gpu": {"vram_bytes": 32 * 2**30}, "display": {"height": 2160}, "system": {"ram_bytes": 192 * 2**30}}
        low_r = size.hardware_ceiling_check(low_pc, current_mods=1500, target_mods=2000, full_plugins=100, light_plugins=800, peak_vram_mib=5500)
        mid_r = size.hardware_ceiling_check(mid_pc, current_mods=3000, target_mods=4000, full_plugins=150, light_plugins=1800, peak_vram_mib=11000)
        hi_r = size.hardware_ceiling_check(
            rtx5090, current_mods=4000, target_mods=5000, full_plugins=142,
            light_plugins=3200, ref_handles=650000, peak_vram_mib=25500,
        )
        self.assertEqual(("1K", 2000, True), (low_r["texture_tier"], low_r["recommended_max_tier"], low_r["ok"]))
        self.assertEqual(("2K", 4000, True), (mid_r["texture_tier"], mid_r["recommended_max_tier"], mid_r["ok"]))
        self.assertEqual(("4K", 5000, True), (hi_r["texture_tier"], hi_r["recommended_max_tier"], hi_r["ok"]))
        over_vram = size.hardware_ceiling_check(
            rtx5090, current_mods=4000, target_mods=5000, full_plugins=250,
            light_plugins=3900, ref_handles=810000, peak_vram_mib=30000,
        )
        self.assertFalse(over_vram["ok"])
        self.assertEqual(4, len(over_vram["blockers"]))

    def test_exclusive_renewal_never_downgrades_pbr_or_4k(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        modops.write_json(self.ctx.profile_dir / "modops-hardware-report.json", {"recommendations": {"texture_tier": "4K"}})
        rows = [
            self.entry("Custom Fortress True PBR 4K", modid=88801, fileid=1, quality_tier=2, category="3 Textures: landscape, architecture, clutter"),
            self.entry("Legacy Fortress 2K", modid=88802, fileid=2, quality_tier=4, enabled=False, category="3 Textures: landscape, architecture, clutter"),
        ]
        self.catalog(rows)
        put(self.ctx.profile_dir / "modlist.txt", "+Custom Fortress True PBR 4K\n")
        self.ctx.rules = {"exclusive_groups": [{"group": "fort", "modids": [88801, 88802]}]}
        spec = src.discover_renewal_spec(self.ctx, discover=False)
        self.assertEqual(1, len(spec["slots"]["exclusive-fort"]["candidates"]))


class CurateBatchIntelligence(FakeCuration, unittest.TestCase):
    def test_curate_batch_throttles_cat3_and_auto_wires_edges(self):
        cat3 = "3 Textures: landscape, architecture, clutter"
        base = [self.entry("Unofficial Skyrim Special Edition Patch", modid=266, fileid=1, category="1 Fixes, engine and SKSE frameworks")]
        base += [self.entry(f"Wall Tex {i}", modid=100 + i, fileid=10 + i, category=cat3) for i in range(25)]
        self.catalog(base)
        slots = self.base / "slots.json"
        slots.write_text(json.dumps({
            **src._slots_cfg(),
            "slots": [],
            "tier_expansion_categories": [
                {"nexus_category": "Models and Textures", "category": cat3, "quota": 10},
                {"nexus_category": "Audio", "category": "10 Audio, music, immersion", "quota": 10},
            ],
        }), encoding="utf-8")
        nodes = {
            "Models and Textures": [{"modId": 5001, "name": "Extra Wall 4K PBR", "summary": "PBR", "version": "1.0"}],
            "Audio": [{"modId": 5002, "name": "Tavern Bard Lute Songs", "summary": "Bard music", "version": "1.0"}],
        }
        qfn = lambda q, _v=None: {"mods": {"nodes": nodes["Audio" if "Audio" in q else "Models and Textures"]}}
        files = {5001: [{"fileId": 50010, "name": "Extra Wall 4K PBR", "category": "MAIN"}],
                 5002: [{"fileId": 50020, "name": "Tavern Bard Lute Songs", "category": "MAIN"}]}
        contents = {50010: ["textures/pbr/wall.dds"], 50020: ["sound/fx/lute.wav"]}
        rep = src.curate_tier_batch(
            self.ctx, 2000, target_count=2, max_calls=20, query_fn=qfn,
            files_fn=files.get, contents_fn=lambda _m, f: contents[f],
            slots_path=slots, global_first=False, texture_tier="4K",
        )
        names = [e["name"] for e in rep["entries"]]
        self.assertIn("Tavern Bard Lute Songs", names)
        self.assertNotIn("Extra Wall 4K PBR", names)
        self.assertTrue(all(e.get("after") or e.get("requires") for e in rep["entries"]))
        self.assertIn("taxonomy_balance", rep)


class Blueprint5000Readiness(unittest.TestCase):
    PLAN_FILE = Path(r"D:\t\dbw-plan\plan-5000-flagship.json")

    def test_5000_blueprint_invariants_when_present(self):
        if not self.PLAN_FILE.is_file():
            self.skipTest("plan-5000-flagship.json not present in this checkout")
        doc = json.loads(self.PLAN_FILE.read_bytes().decode("utf-8"))
        self.assertEqual("modops.plan-5000-flagship.v1", doc["schema"])
        proof = doc["final_5000_proof"]
        self.assertEqual(5000, proof["total_mods"])
        self.assertTrue(proof["full_ok"] and proof["full_plugins"] <= 244)
        self.assertTrue(proof["light_ok"] and proof["light_plugins"] <= 3800)
        self.assertTrue(proof["ref_handles_ok"] and proof["ref_handles"] < 800000)
        self.assertTrue(proof["vram_ok"] and proof["vram_rtx5090_4k_mib"] <= 27680)
        self.assertTrue(proof["cat3_cap_ok"] and proof["cat3_share_at_5000"] <= 0.22)
        self.assertTrue(proof["zero_edgeless_new_entries"])
        self.assertEqual([], proof["missing_subcategories_at_5000"])
        seen_mids = set()
        for wave in doc["waves"].values():
            for e in wave["entries"]:
                self.assertIsInstance(e["modid"], int)
                self.assertNotIn(e["modid"], seen_mids)
                seen_mids.add(e["modid"])
                self.assertTrue(any(e.get(k) for k in ("requires", "patch_for", "after", "overwrites")), e["name"])


class ZeroNotFoundLookupGuards(unittest.TestCase):
    def test_nexus_file_contents_and_file_rows_raise_on_api_error_when_requested(self):
        err = modops.ModopsError("rate limited")
        with mock.patch.object(modops, "nexus_query", side_effect=err):
            self.assertIsNone(add.nexus_file_contents(94863, 406162))
            self.assertIsNone(add.file_rows(94863, 406162))
            with self.assertRaises(modops.ModopsError):
                add.nexus_file_contents(94863, 406162, raise_on_api_error=True)
            with self.assertRaises(modops.ModopsError):
                add.file_rows(94863, 406162, raise_on_api_error=True)
        seen_q = []
        small = {
            "all": {"totalCount": 2, "nodes": [
                {"modId": 94863, "filePath": "SKSE/Plugins/demo_SWAP.ini"},
                {"modId": 94863, "filePath": "meshes/a.nif"},
            ]},
            "sel": {"totalCount": 0, "nodes": []},
        }
        with mock.patch.object(modops, "nexus_query", side_effect=lambda q, v: (seen_q.append(q), small)[1]):
            got = add.nexus_file_contents(94863, 406162)
        self.assertEqual(2, len(got))
        self.assertIn('{value:".ESP"}', seen_q[0])

    def test_choose_file_and_pick_main_resolve_sole_optional_and_supplement_ties(self):
        opt_only = [
            {"fileId": 406162, "name": "The Heart of Dibella QE - RS Children patch", "category": "OPTIONAL"},
            {"fileId": 100000, "name": "Old Build", "category": "OLD_VERSION"},
        ]
        self.assertEqual(406162, add.choose_file(opt_only)[0]["fileId"])
        self.assertEqual(406162, src._pick_main(opt_only)["fileId"])
        main_vs_fix = [
            {"fileId": 10, "name": "Dragon Mod", "category": "MAIN"},
            {"fileId": 20, "name": "Dragon Mod - Hotfix", "category": "MAIN"},
            {"fileId": 30, "name": "Dragon Mod (French)", "category": "MAIN"},
        ]
        self.assertEqual(10, add.choose_file(main_vs_fix)[0]["fileId"])

    def test_find_source_progressive_fallback_finds_tagged_and_punctuated_titles(self):
        asked = []
        def fake_search(q):
            asked.append(q)
            if q.lower() == "vanaheimr landscapes":
                return [{"modId": 145439, "name": "Vanaheimr - Landscapes - AIO", "endorsements": 5000}]
            return []
        parsed, path = add.find_source(SimpleNamespace(), "Vanaheimr: Landscapes (4K PBR) 2.1 SE", fake_search)
        self.assertEqual((145439, None), (parsed["modid"], path))
        self.assertGreaterEqual(len(asked), 2)


class SmartAddThreeOutcomes(FakeMO2, unittest.TestCase):
    URL = "https://www.nexusmods.com/skyrimspecialedition/mods/"
    KEYS = {"kind", "verdict", "title", "zh", "replaces", "adds", "clicks", "disk_mb", "vram_mb", "new_game", "minutes", "token"}
    NEW = 1_798_000_000

    def setUp(self):
        super().setUp()
        self.pages, self.files = {}, {}
        self.enterContext(mock.patch(
            "modops_sources._dl_index",
            side_effect=lambda _c, want=(): {"by_id": {}, "by_mod": {}, "by_name": {}},
        ))
        self.enterContext(mock.patch("modops_saves.add_note", return_value=""))

    def page(self, mid, name, paths, **kw):
        row = {
            "fileId": mid + 1000, "category": "MAIN", "name": kw.pop("file", name),
            "version": kw.pop("file_version", "1.0"), "date": self.NEW, "sizeInBytes": 5_000_000,
        }
        self.pages[mid] = {
            "name": name, "version": "1.0", "files": [row], "requirements": [],
            "metadata_complete": True, "summary": "", "description": "",
            "nexus_category": "Models and Textures", **kw,
        }
        self.files[mid + 1000] = [{"filePath": p, "fileSize": "1000000"} for p in paths]

    def installed(self, name, mid, paths=(), **kw):
        for p in paths:
            dst = self.mo2 / "mods" / name / p
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(b"x")
        return self.entry(name, kind="nexus", modid=mid, fileid=mid + 1000, **kw)

    def check_mod(self, mid, *, replace=False, replace_targets=None, opinion=None):
        cat = modops.load_json(self.ctx.catalogue)
        return add.check(
            self.ctx, cat, f"{self.URL}{mid}", replace=replace, replace_targets=replace_targets,
            nexus=self.pages.__getitem__, contents=lambda _m, f: self.files.get(f),
            opinion=opinion or (lambda *_: {}),
        )

    def test_reject_legacy_textures_animations_dlls_nonmods_and_orphan_patches(self):
        stack = [
            self.installed("Unofficial Skyrim Special Edition Patch", 266, category="1 Fixes, engine and SKSE frameworks"),
            self.installed("Vanilla PBR AIO 1.33.1", 141990, category="3 Textures: landscape, architecture, clutter"),
            self.installed("Tomato's Whiterun PBR", 145000, category="3 Textures: landscape, architecture, clutter"),
            self.installed("Open Animation Replacer", 92109, category="7 Animation, combat, movement (OAR/BFCO-compatible)"),
            self.installed("BFCO - Attack Behavior Framework", 117052, category="7 Animation, combat, movement (OAR/BFCO-compatible)"),
            self.installed("Pandora Behaviour Engine", 133232, category="7 Animation, combat, movement (OAR/BFCO-compatible)"),
        ]
        self.catalog(stack)
        cases = (
            (9001, "Noble Skyrim Mod HD-2K", ["textures/architecture/wall.dds"], {"nexus_category": "Models and Textures"}, "SHADOWED_BY_PBR"),
            (9002, "Whiterun 2K Retexture", ["textures/architecture/wr.dds"], {"nexus_category": "Models and Textures"}, "SHADOWED_BY_PBR"),
            (9003, "Fores New Idles in Skyrim SE - FNIS SE", ["tools/GenerateFNIS_for_Users/fnis.exe"],
             {"nexus_category": "Animation"}, "INCOMPATIBLE_ANIMATION"),
            (9004, "Dynamic Animation Replacer", ["SKSE/Plugins/DynamicAnimationReplacer.dll"], {"nexus_category": "Animation"}, "INCOMPATIBLE_ANIMATION"),
            (9005, "ADXP | MCO Elden Rim Moveset", ["meshes/actors/character/animations/mco/a.hkx"], {"nexus_category": "Animation"}, "INCOMPATIBLE_ANIMATION"),
            (9006, "SkySA Combat Moveset", ["meshes/actors/character/animations/skysa/a.hkx"], {"nexus_category": "Combat"}, "INCOMPATIBLE_ANIMATION"),
            (9007, "OldTool SKSE 1.6.640", ["SKSE/Plugins/OldTool.dll"],
             {"nexus_category": "Bug Fixes", "file": "OldTool 1.6.640"}, "INCOMPATIBLE_DLL_RUNTIME"),
            (9008, "Dragon Statue Modder's Resource", ["meshes/statue.nif"], {"nexus_category": "Modders Resources"}, "MODDERS_RESOURCE"),
            (9009, "Windhelm Lighthouse - Consistency Patch", ["WL_Patch.esp"], {"nexus_category": "Patches"}, "ORPHAN_PATCH"),
        )
        for mid, nm, paths, extra, code in cases:
            with self.subTest(name=nm, code=code):
                self.page(mid, nm, paths, **extra)
                card, plan = self.check_mod(mid)
                self.assertEqual(self.KEYS, set(card))
                self.assertEqual(("no", "REJECT", code, []), (card["kind"], plan["decision"], plan["reason_code"], plan["rows"]))
                self.assertTrue(2 <= len(card["zh"]) <= 4 and all(add.CJK.search(s) for s in card["zh"]), card["zh"])
                with mock.patch.object(self.ctx, "lang", "en"):
                    en_card, en_plan = self.check_mod(mid)
                self.assertEqual(("no", "REJECT", False), (
                    en_card["kind"], en_plan["decision"],
                    bool(add.CJK.search(json.dumps([en_card["verdict"], en_card["zh"]], ensure_ascii=False))),
                ))

    def test_replace_conflicting_quest_cascades_orphans_preserves_hub_and_reclaims_with_rollback(self):
        old_q = self.installed(
            "Destroy The Dark Brotherhood - Quest Expansion 1.03", 118229,
            ["Destroy the Dark Brotherhood - Quest Expansion.esp", "dialogueviews/db01/a.xml"],
            plugins=["Destroy the Dark Brotherhood - Quest Expansion.esp"],
            category="9 Quests, new lands, dungeons, followers",
        )
        wired_patch = self.installed(
            "Destroy The Dark Brotherhood QE - USSEP Patch", 151170, ["DtDB_USSEP.esp"],
            plugins=["DtDB_USSEP.esp"], requires=["Destroy The Dark Brotherhood - Quest Expansion 1.03"],
            patch_for=["Destroy The Dark Brotherhood - Quest Expansion 1.03"], category="Patches",
        )
        unwired_patch = self.installed(
            "Destroy The Dark Brotherhood QE - Artificer Patch 1.0.0", 151173, ["DtDB-QEArtificer Patch.esp"],
            plugins=["DtDB-QEArtificer Patch.esp"], requires=[], patch_for=[], category="Patches",
        )
        hub = self.installed(
            "Lux Orbis - Patch Hub 4.7 Orbis Patches", 56095, ["LuxOrbisHub.esp"],
            plugins=["LuxOrbisHub.esp"],
            requires=["Destroy The Dark Brotherhood - Quest Expansion 1.03", "Wyrmstooth 1.20.3", "Falskaar 2.2", "Lux Orbis 4.5"],
            patch_for=["Destroy The Dark Brotherhood - Quest Expansion 1.03", "Wyrmstooth 1.20.3", "Falskaar 2.2"],
            category="Patches",
        )
        ussep = self.installed("Unofficial Skyrim Special Edition Patch", 266, category="1 Fixes, engine and SKSE frameworks")
        self.catalog([ussep, old_q, wired_patch, unwired_patch, hub])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        ml = self.ctx.profile_dir / "modlist.txt"
        # Put replaced mod on line 1 with UTF-8 BOM to verify BOM + LF atomic modlist handling
        ml.write_bytes(b"\xef\xbb\xbf" + "".join(f"+{e['name']}\n" for e in (old_q, ussep, wired_patch, unwired_patch, hub)).encode("utf-8"))

        self.page(
            21061, "Penitus Oculatus", ["Penitus_Oculatus.esp", "scripts/po_quest.pex"],
            nexus_category="Quests and Adventures",
        )
        card, plan = self.check_mod(21061, replace=True, opinion=lambda *_: {"better": "installed"})
        self.assertEqual(self.KEYS, set(card))
        self.assertEqual(("replaces", "REPLACE"), (card["kind"], plan["decision"]))
        self.assertEqual(["Destroy The Dark Brotherhood - Quest Expansion 1.03"], card["replaces"])
        self.assertEqual(
            {"Destroy The Dark Brotherhood QE - USSEP Patch", "Destroy The Dark Brotherhood QE - Artificer Patch 1.0.0"},
            set(plan["cascade_disable"]),
        )
        self.assertNotIn("Lux Orbis - Patch Hub 4.7 Orbis Patches", plan["cascade_disable"])
        new_entry = plan["rows"][0]["entry"]
        self.assertIn("Unofficial Skyrim Special Edition Patch", new_entry.get("after", []))
        self.assertNotIn("Destroy The Dark Brotherhood - Quest Expansion 1.03", new_entry.get("after", []))

        # Write state and run accept(): snapshot, disable + supersede old & orphans, prune hub, reclaim folders
        sha = add.hash_file(self.ctx.catalogue)
        plan_json = json.loads(json.dumps(plan))
        card["token"] = add._token(plan_json, card, sha)
        modops.write_json(self.ctx.profile_dir / add.STATE, {
            "token": card["token"], "catalogue_sha256": sha, "card": card, "plan": plan_json,
        })
        # Pre-seed stale snap_root collision dir to prove accept() never nests old/old
        stale = self.ctx.profile_dir / "modops-replace-snapshots" / card["token"][:12] / old_q["name"]
        stale.mkdir(parents=True, exist_ok=True)
        (stale / "stale.tmp").write_bytes(b"old")
        acc = add.accept(self.ctx, card["token"], allow_replace=True)
        self.assertTrue(Path(acc["backup"]).is_file())
        self.assertFalse((stale / old_q["name"]).exists())
        self.assertEqual(["Destroy The Dark Brotherhood - Quest Expansion 1.03"], acc["replaced"])
        self.assertEqual(2, len(acc["cascade_disabled"]))
        self.assertEqual(3, len(acc["reclaimed"]))
        rows = {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
        self.assertFalse(rows["Destroy The Dark Brotherhood - Quest Expansion 1.03"]["enabled"])
        self.assertEqual(["Penitus Oculatus 1.0"], rows["Destroy The Dark Brotherhood - Quest Expansion 1.03"]["superseded_by"])
        self.assertFalse(rows["Destroy The Dark Brotherhood QE - USSEP Patch"]["enabled"])
        self.assertFalse(rows["Destroy The Dark Brotherhood QE - Artificer Patch 1.0.0"]["enabled"])
        self.assertTrue(rows["Lux Orbis - Patch Hub 4.7 Orbis Patches"]["enabled"])
        self.assertNotIn("Destroy The Dark Brotherhood - Quest Expansion 1.03", rows["Lux Orbis - Patch Hub 4.7 Orbis Patches"]["patch_for"])
        self.assertFalse((self.mo2 / "mods" / "Destroy The Dark Brotherhood - Quest Expansion 1.03").exists())
        ml_raw = ml.read_bytes()
        self.assertNotIn(b"\r\n", ml_raw)
        self.assertIn("-Destroy The Dark Brotherhood - Quest Expansion 1.03", ml_raw.decode("utf-8"))

        # Rollback on failure restores catalogue, folders, and modlist.txt cleanly
        rolled = add.settle(self.ctx, 1, "Penitus_Oculatus.esp caused CTD")
        self.assertEqual(1, len(rolled))
        restored = {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
        self.assertTrue(restored["Destroy The Dark Brotherhood - Quest Expansion 1.03"]["enabled"])
        self.assertTrue(restored["Destroy The Dark Brotherhood QE - USSEP Patch"]["enabled"])
        self.assertTrue((self.mo2 / "mods" / "Destroy The Dark Brotherhood - Quest Expansion 1.03").is_dir())
        self.assertIn("+Destroy The Dark Brotherhood - Quest Expansion 1.03", ml.read_text(encoding="utf-8"))

    def test_replace_via_loot_inc_and_worldspace_overlap_and_accept_clean_mod(self):
        ussep = self.installed("Unofficial Skyrim Special Edition Patch", 266, category="1 Fixes, engine and SKSE frameworks")
        bfco = self.installed("BFCO - Attack Behavior Framework", 117052, category="7 Animation, combat, movement (OAR/BFCO-compatible)")
        oar = self.installed("Open Animation Replacer", 92109, category="7 Animation, combat, movement (OAR/BFCO-compatible)")
        old_ws = self.installed(
            "Old Custom Island Quest", 95001,
            ["meshes/terrain/customisle/a.btr", "OldIsland.esp"],
            plugins=["OldIsland.esp"], category="9 Quests, new lands, dungeons, followers",
        )
        self.catalog([ussep, bfco, oar, old_ws])

        # 1. Worldspace terrain folder overlap -> REPLACE
        self.page(95002, "New Custom Island Remake", ["meshes/terrain/customisle/a.btr", "NewIsland.esp"], nexus_category="Quests and Adventures")
        c_ws, p_ws = self.check_mod(95002)
        self.assertEqual(("replaces", "REPLACE", ["Old Custom Island Quest"]), (c_ws["kind"], p_ws["decision"], c_ws["replaces"]))

        # 2. LOOT inc: conflict -> REPLACE
        self.page(95003, "LOOT Conflicting Quest", ["LootConflict.esp"], nexus_category="Quests and Adventures")
        with mock.patch.object(add, "loot_says", return_value=(["Old Custom Island Quest"], [])):
            c_lt, p_lt = self.check_mod(95003)
        self.assertEqual(("replaces", "REPLACE", ["Old Custom Island Quest"]), (c_lt["kind"], p_lt["decision"], c_lt["replaces"]))

        # 3. Clean compatible BFCO animation + clean quest -> ACCEPT with auto-wired edges
        self.page(95004, "BFCO Katana Moveset", ["meshes/actors/character/animations/OpenAnimationReplacer/bfco_katana/a.hkx"], nexus_category="Animation")
        c_ok, p_ok = self.check_mod(95004)
        self.assertEqual(("fits", "ACCEPT", []), (c_ok["kind"], p_ok["decision"], c_ok["replaces"]))
        self.assertTrue(set(p_ok["rows"][0]["entry"].get("after", [])) & {bfco["name"], oar["name"]})

    def test_z2p_r1_baked_goods_exclusivity_optional_primary_and_active_save_deferral(self):
        # 1. Z2P-CRIT-02B: Baked Goods (197744) vs Lingering Subtitle - Engine Fix (195784) exclusivity
        bg = self.installed("Baked Goods - Skyrim Engine Fixes 1.9.4", 197744, category="1 Fixes, engine and SKSE frameworks")
        ls = self.installed("Lingering Subtitle - Engine Fix", 195784, category="1 Fixes, engine and SKSE frameworks")
        conflicts = add.exclusive_conflicts({}, [bg, ls])
        self.assertTrue(any(g == "baked-goods-absorbed" for g, _, _ in conflicts))
        self.catalog([bg])
        self.page(195784, "Lingering Subtitle - Engine Fix", ["SKSE/Plugins/LingeringSubtitleEngineFix.dll"],
                  nexus_category="Bug Fixes", file="Lingering Subtitle 1.6.1170+")
        c_ls, p_ls = self.check_mod(195784)
        self.assertEqual(("better", "REJECT"), (c_ls["kind"], p_ls["decision"]))
        # Replacing 195784 with 197744 works cleanly with --replace
        self.catalog([ls])
        self.page(197744, "Baked Goods - Skyrim Engine Fixes", ["SKSE/Plugins/BakedGoods.dll"],
                  nexus_category="Bug Fixes", file="Baked Goods 1.6.1170+")
        c_bg, p_bg = self.check_mod(197744, replace=True)
        self.assertEqual(("replaces", "REPLACE", [ls["name"]]), (c_bg["kind"], p_bg["decision"], c_bg["replaces"]))

        # 2. Z2P-HIGH-05: choose_file resolves sole primary OPTIONAL over hotfix/update supplement when MAIN is empty
        opt_files = [
            {"fileId": 100, "name": "My Patch Pack", "category": "OPTIONAL"},
            {"fileId": 101, "name": "My Patch Pack - Hotfix", "category": "UPDATE"},
            {"fileId": 102, "name": "My Patch Pack (French)", "category": "OPTIONAL"},
        ]
        self.assertEqual(100, add.choose_file(opt_files)[0]["fileId"])

        # 3. Z2P-HIGH-06: active save preserves MO2/mods/<old> and modlist.txt during accept()
        old_q = self.installed(
            "Paarthurnax - Quest Expansion 1.13", 51711, ["PaarthurnaxQuestExpansion.esp"],
            plugins=["PaarthurnaxQuestExpansion.esp"], category="9 Quests, new lands, dungeons, followers",
        )
        self.catalog([old_q])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        ml = self.ctx.profile_dir / "modlist.txt"
        put(ml, f"+{old_q['name']}\n")
        self.page(365, "The Paarthurnax Dilemma", ["The Paarthurnax Dilemma.esp"], nexus_category="Quests and Adventures")
        c_rep, p_rep = self.check_mod(365, replace=True)
        self.assertEqual(("replaces", True), (c_rep["kind"], c_rep["new_game"]))
        sha = add.hash_file(self.ctx.catalogue)
        pj = json.loads(json.dumps(p_rep))
        c_rep["token"] = add._token(pj, c_rep, sha)
        modops.write_json(self.ctx.profile_dir / add.STATE, {"token": c_rep["token"], "catalogue_sha256": sha, "card": c_rep, "plan": pj})
        fake_save = {"path": Path("save.ess"), "key": ["save.ess", 1], "plugins": {"paarthurnaxquestexpansion.esp"}}
        with mock.patch("modops_saves.playthrough", return_value=fake_save):
            acc = add.accept(self.ctx, c_rep["token"], allow_replace=True)
        self.assertTrue(acc["deferred_for_save"])
        self.assertEqual([], acc["reclaimed"])
        self.assertTrue((self.mo2 / "mods" / old_q["name"]).is_dir())
        self.assertIn(f"+{old_q['name']}", ml.read_text(encoding="utf-8"))

    def test_ce_live_7abc_allow_replace_gate_and_case_insensitive_cascade_modlist_pruning(self):
        old_q = self.installed(
            "OldQuest 1.0", 96001, ["meshes/terrain/oldrealm/a.btr", "OldQuest.esp"],
            plugins=["OldQuest.esp"], category="9 Quests, new lands, dungeons, followers",
        )
        # Mixed-case requires on both a sole dependent and a multi-mod hub
        sole_dep = self.installed(
            "SurvivingAddon", 96002, ["Addon.esp"], plugins=["Addon.esp"],
            requires=["oldquest 1.0"], category="8 Gameplay: perks, magic, economy, survival, alchemy, smithing",
        )
        other_base = self.installed("OtherBase", 96003, category="1 Fixes, engine and SKSE frameworks")
        hub = self.installed(
            "Multi Patch Hub", 96004, ["Hub.esp"], plugins=["Hub.esp"],
            requires=["oldquest 1.0", "OtherBase"], patch_for=["oldquest 1.0", "OtherBase", "Third"],
            category="Patches",
        )
        self.catalog([old_q, sole_dep, other_base, hub])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        ml = self.ctx.profile_dir / "modlist.txt"
        put(ml, "+Multi Patch Hub\n+SurvivingAddon\n+oldquest 1.0\n+OtherBase\n")

        # _dependents & _replace_cascade match mixed-case requires
        active = modops.load_json(self.ctx.catalogue)["entries"]
        self.assertIn("SurvivingAddon", add._dependents(active, ["OldQuest 1.0"]))
        self.assertEqual(["SurvivingAddon"], add._replace_cascade(active, ["OldQuest 1.0"]))

        # R2-CE-1A: check WITHOUT --replace -> accept WITHOUT allow_replace MUST refuse without mutating anything
        self.page(96005, "NewQuest Remake", ["meshes/terrain/oldrealm/a.btr", "NewQuest.esp"], nexus_category="Quests and Adventures")
        c0, p0 = self.check_mod(96005, replace=False)
        self.assertEqual(("replaces", "REPLACE", False), (c0["kind"], p0["decision"], p0["allow_replace"]))
        sha = add.hash_file(self.ctx.catalogue)
        p0j = json.loads(json.dumps(p0))
        c0["token"] = add._token(p0j, c0, sha)
        modops.write_json(self.ctx.profile_dir / add.STATE, {"token": c0["token"], "catalogue_sha256": sha, "card": c0, "plan": p0j})
        with self.assertRaisesRegex(modops.ModopsError, "allow_replace"):
            add.accept(self.ctx, c0["token"])
        with self.assertRaisesRegex(modops.ModopsError, "allow_replace"):
            add.accept(self.ctx, c0["token"], allow_replace=False)
        self.assertTrue((self.mo2 / "mods" / "OldQuest 1.0").is_dir())

        # R2-CE-1B: check WITH --replace -> accept(allow_replace=False) still refuses, while accept() (allow_replace=None) succeeds!
        card, plan = self.check_mod(96005, replace=True)
        self.assertEqual(("replaces", "REPLACE", True), (card["kind"], plan["decision"], plan["allow_replace"]))
        pj = json.loads(json.dumps(plan))
        card["token"] = add._token(pj, card, sha)
        modops.write_json(self.ctx.profile_dir / add.STATE, {"token": card["token"], "catalogue_sha256": sha, "card": card, "plan": pj})
        with self.assertRaisesRegex(modops.ModopsError, "allow_replace"):
            add.accept(self.ctx, card["token"], allow_replace=False)
        self.assertTrue((self.mo2 / "mods" / "OldQuest 1.0").is_dir())

        # Step-1 --replace token accepted cleanly (allow_replace=None): flips mixed-case +oldquest 1.0 & prunes mixed-case hub requires
        acc = add.accept(self.ctx, card["token"])
        self.assertEqual(["OldQuest 1.0"], acc["replaced"])
        self.assertEqual(["SurvivingAddon"], acc["cascade_disabled"])
        ml_lines = ml.read_text(encoding="utf-8").splitlines()
        self.assertIn("-oldquest 1.0", ml_lines)
        self.assertIn("-SurvivingAddon", ml_lines)
        rows = {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
        self.assertFalse(rows["OldQuest 1.0"]["enabled"])
        self.assertFalse(rows["SurvivingAddon"]["enabled"])
        self.assertEqual(["OtherBase"], rows["Multi Patch Hub"]["requires"])
        self.assertEqual(["OtherBase", "Third"], rows["Multi Patch Hub"]["patch_for"])

        # Surviving edit to modlist.txt between accept() and settle() is preserved on rollback
        put(ml, ml.read_text(encoding="utf-8") + "+UserAddedLater\n")
        add.settle(self.ctx, 1, "NewQuest.esp crashed")
        restored_ml = ml.read_text(encoding="utf-8").splitlines()
        self.assertIn("+oldquest 1.0", restored_ml)
        self.assertIn("+SurvivingAddon", restored_ml)
        self.assertIn("+UserAddedLater", restored_ml)


if __name__ == "__main__":
    unittest.main()
