"""v1103 Positive & Negative Regression Matrix (PN-1A..PN-3F + P0/P1/P2 speedup invariants)."""
from __future__ import annotations

import json, marshal, os, struct, sys, tempfile, time, unittest, zipfile, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from _helpers import plugin_bytes
from fixture import FakeMO2, ROOT, modops, put, write_png as _write_png
from fixture_ess import make_sse_save
import modops_add as add
import modops_bashtags as bt
import modops_catalog as cat
import modops_conflict_patch as cp
import modops_fastpath as fp
import modops_mcm as mcm
import modops_owner_click as oc
import modops_rules as rules
import modops_saves as saves
import modops_shared as shared
from modops_shared import hash_file, md5_and_sha256
import modops_size as size
import modops_sources as src
import modops_translate as tr
import modops_uiqa as uiqa
import modops_vfs_engine as vfs
import modops_worldqa as wq
from test_smoke_compat import OLD_RUNTIME, RUNTIME, pe_dll

FREE_CC = ("ccBGSSSE001-Fish.esm", "ccBGSSSE025-AdvDSGS.esm", "ccBGSSSE037-Curios.esl", "ccQDRSSE001-SurvivalMode.esl")
CAT3 = "3 Textures: landscape, architecture, clutter"


class Category1ScreeningMatrix(unittest.TestCase):
    """PN-1A..PN-1E: CC orphans, overhaul addons, visual downgrades, stack conflicts, and 1.7.104 DLLs."""

    def test_pn1a_paid_cc_orphans_free_cc_and_lookalikes(self):
        paid_cases = (
            ({"name": "Creation Club Alternative Armors - Complex Material and PBR", "modid": 139065}, "ccbgssse050-ba_daedric.esl"),
            ({"name": "Alternative Armors Reforged", "modid": 183915}, "ccbgssse063-ba_ebony.esl"),
            ({"name": "Vigilant Enforcer Reforged", "modid": 187133}, "ccmtysse002-ve.esl"),
            ({"name": "Civil War Champions Reforged", "modid": 185524}, "ccffbsse001-imperialdragon.esl"),
            ({"name": "CC Horse Armor PBR and CM", "modid": 185326}, "ccbgssse011-hrsarmrelvn.esl"),
            ({"name": "Ghosts of the Tribunal PBR", "modid": 170506}, "ccasvsse001-almsivi.esm"),
            ({"name": "Chrysamere - PBR", "modid": 175824}, "ccbgssse007-chrysamere.esl"),
            ({"name": "Umbra - PBR and CM", "modid": 179779}, "ccbgssse016-umbra.esm"),
            ({"name": "Divine Crusader Reforged", "modid": 192592}, "ccmtysse001-knightsofthenine.esl"),
            ({"name": "Nordic Jewelry - PBR and CM", "modid": 179715}, "ccedhsse001-norjewel.esl"),
            ({"name": "Lord's Mail PBR and CM", "modid": 184219}, "ccbgssse021-lordsmail.esl"),
            ({"name": "Sunder and Wraithguard PBR", "modid": 169212}, "ccbgssse008-wraithguard.esl"),
            ({"name": "Steel Plate PBR", "file_paths": ["meshes/creationclub/bgssse063/cuirass.nif"]}, "ccbgssse063-ba_ebony.esl"),
            # H1: missing paid CC packs, widened The Cause & (CC) Umbra
            ({"name": "Carriage Service for Goldenhills Plantation", "modid": 65185}, "ccvsvsse004-beafarmer.esl"),
            ({"name": "CC Farming - Tweaks Enhancements and Quest Expansion", "modid": 69029}, "ccvsvsse004-beafarmer.esl"),
            ({"name": "Creation Club Backpacks for NPCs", "modid": 52565}, "ccfsvsse001-backpacks.esl"),
            ({"name": "Fearsome Fists - Overhaul", "modid": 59989}, "cccbhsse001-gaunt.esl"),
            ({"name": "The Gray Cowl Returns - Tweaks", "modid": 67439}, "ccbgssse020-graycowl.esl"),
            ({"name": "Nix-Hound Retexture", "modid": 22480}, "ccbgssse035-petnhound.esl"),
            ({"name": "Expanded Crossbow Pack Craftable", "modid": 30529}, "ccffbsse002-crossbowpack.esl"),
            ({"name": "CC Bone Colossus Skeleton Fix", "modid": 63167}, "ccvsvsse003-necroarts.esl"),
            ({"name": "Shadowfoot Sanctum - Tweaks"}, "cceejsse003-hollow.esl"),
            ({"name": "Pets of Skyrim - Overhaul"}, "ccvsvsse002-pets.esl"),
            ({"name": "The Cause - Reduced Cut", "modid": 66676}, "ccbgssse067-daedinv.esm"),
            ({"name": "There Is No (CC) Umbra", "modid": 69553}, "ccbgssse016-umbra.esm"),
            ({"name": "Creation Club Integration - Armours", "modid": 29020}, "ccbgssse050-ba_daedric.esl"),
        )
        for cand, req_cc in paid_cases:
            with self.subTest(name=cand["name"]):
                self.assertEqual("ORPHAN_CC_CONTENT", src.screen_candidate_quality(cand, [], game_data_plugins=FREE_CC))
                self.assertEqual("ORPHAN_CC_CONTENT", src.screen_candidate_quality(cand, [], installed_cc=FREE_CC))
                self.assertIsNone(src.screen_candidate_quality(cand, [], game_data_plugins=(*FREE_CC, req_cc)))
                self.assertIsNone(src.screen_candidate_quality(cand, [], installed_cc=(*FREE_CC, req_cc)))
        for ok_cand in (
            {"name": "Creation Club (Rare Curios) - Poison Apple texture swap fix"},
            {"name": "Fishing PBR"},
            {"name": "Saints and Seducers PBR"},
            {"name": "Survival Mode Improved"},
            {"name": "Survival Shrines - No Costs", "file_name": "Creation Club - Survival Shrines - No Costs"},
            {"name": "No More Creation Club News"},
            {"name": "There is No Umbra - Chapter III"},
            {"name": "VIGILANT SE"},
            {"name": "VIGILANT(missing lines) - ElevenLabs Voiced"},
            # C3 #4: vanilla+CC multi-target & standalone non-CC lore items
            {"name": "3D Dwemer Sun - Subterranean Object SMIMed - Blackreach - Forgotten Seasons - Myrwatch 0.3.1"},
            {"name": "See Through Portals and Oblivion Gates - Myrwatch - The Cause - Base Object Swapper"},
            {"name": "Staff of Sheogorath (Fully Voiced)", "modid": 16873},
            {"name": "Lord's Mail - Armor and Quest", "modid": 22816},
            {"name": "Torches Ignite Oil", "file_name": "Torches Ignite Oil - Shock Edition Arcane Archer Pack Compatibility"},
            {"name": "There is No Umbra - Usable Bittercup", "modid": 128866},
        ):
            self.assertIsNone(src.screen_candidate_quality(ok_cand, [], game_data_plugins=FREE_CC), ok_cand)

    def test_pn1b_overhaul_and_resource_addons_pos_neg(self):
        baseline = [{"name": "Campsite", "enabled": True}, {"name": "Nature of the Wild Lands", "enabled": True},
                    {"name": "Embers XD", "enabled": True}]
        pairs = (
            ({"name": "ColdSun's Frea - A Visions NPC Replacer", "modid": 134320}, "ColdSun's Visions - Asset Pack"),
            ({"name": "FuzzBeed's Resource Addon"}, "FuzzBeed's Resource Repository"),
            ({"name": "Dishonored Dead - An Yngvild Overhaul", "summary": "Requires FuzzBeed's Resource Repository"}, "FuzzBeed's Resource Repository"),
            ({"name": "Warm Drinks SSE - for Campfire", "modid": 14645}, "Campfire - Complete Camping System"),
            ({"name": "Usable Unlit Campfires - A Campfire Addon", "modid": 108712}, "Campfire"),
            ({"name": "Campfire Complex Material Ash", "modid": 111284}, "Campfire"),
            ({"name": "Undeath - Classical Lichdom", "modid": 40802}, "Undeath Remastered"),
            ({"name": "Happy PBR Trees", "modid": 129150}, "Happy Little Trees"),
            ({"name": "Diverse Campfires - Base Object Swapper", "file_name": "Diverse Campfires - Inferno and FYX edition"}, "Inferno - Fire Effects Redux"),
            ({"name": "PBR Eyes for (HPH-UBE-COtR)", "file_name": "LDD - PBR Eyes For (COtR) 4K"}, "Charmers of the Reach (COtR)"),
            ({"name": "Moonlight Tales MCM", "modid": 17363}, "Moonlight Tales SE"),
            ({"name": "Widget Addon - Keep It Clean - Bathing In Skyrim - Dirt and Blood", "modid": 34502}, "Keep It Clean"),
            ({"name": "LOTD PBR Odds and Ends"}, "Legacy of the Dragonborn SSE"),
            ({"name": "Beyond Skyrim - Bruma PBR"}, "Beyond Skyrim - Bruma SE"),
            ({"name": "Bijin Family - Salt and Wind Textures SE"}, "Bijin AIO"),
            ({"name": "RS Children - Salt and Wind"}, "RS Children Overhaul"),
        )
        for cand, base_name in pairs:
            with self.subTest(addon=cand["name"]):
                self.assertEqual("ORPHAN_PATCH", src.screen_candidate_quality(cand, baseline, texture_tier="4K"))
                with_base = [*baseline, {"name": base_name, "enabled": True}]
                self.assertIsNone(src.screen_candidate_quality(cand, with_base, texture_tier="4K"))
        for adv in (
            {"name": "(NEW) Thogra gra-Mugur - Orc Follower and Quest", "summary": "Features ColdSun high-poly visuals"},
            {"name": "Cozy Campfires"},
            {"name": "Bijin Skin CBBE 4K"},
            {"name": "LOTD Friendly Dungeon"},
            {"name": "Legacy of the Dragonborn SSE"},
            {"name": "Beyond Skyrim - Bruma SE"},
            {"name": "RS Children Overhaul"},
            {"name": "Bijin Warmaidens SE"},
            {"name": "Relationship Dialogue Overhaul - RDO SE"},
            # C3 #1, #2, #3, #6 live false-positive regressions
            {"name": "Durnehviir Enigma -Undying Voice Remake-", "file_name": "Durnehviir Enigma -Undeath- (Full Release)"},
            {"name": "Campfire Fixes - BOS", "modid": 145209},
            {"name": "Light a Campfire with Magic", "modid": 132094},
            {"name": "Skunk's xVASynth Cleanup for Fishing - Voiced Narrative", "modid": 74351},
        ):
            self.assertIsNone(src.screen_candidate_quality(adv, baseline, texture_tier="4K"), adv)
        self.assertIsNone(src.screen_candidate_quality(
            {"name": "Glenmoril Unslaad and the unvoiced parts of Vigilant xVASynth Voiced", "modid": 65959},
            [*baseline, {"name": "Unslaad SE", "enabled": True}], texture_tier="4K"))
        coin_base = [*baseline, {"name": "C.O.I.N. - Coins of Interesting Nature 3.5.3", "enabled": True}]
        coin_smelt = {"name": "C.O.I.N. - Smelting add-on for your COINS 3",
                      "requires": ["C.O.I.N. - Coins of Interesting Nature 3.5.3"]}
        self.assertIsNone(src.screen_candidate_quality(coin_smelt, coin_base, texture_tier="4K"))
        self.assertEqual("ORPHAN_PATCH", src.screen_candidate_quality(coin_smelt, baseline, texture_tier="4K"))
        self.assertEqual("NON_MOD", src.screen_candidate_quality({"name": "xVASynth 3"}, baseline))

    def test_pn1c_visual_downgrade_radial_blur_and_pbr_props(self):
        pbr_stack = [{"name": "Vanilla PBR AIO 1.33.1", "enabled": True, "category": CAT3}]
        for nm in (
            "No more Radial Blur - Performance optimization", "Remove Radial Blur",
            "Moar FPS", "Paramount - FPS Galore for Newrim", "Remove Underwater Grass",
            "Riften City Grass Remover - FPS fix", "Remove Dust Fog Smoke Mist Glow", "Street Cleaning - City FPS Helper",
        ):
            self.assertEqual("VISUAL_DOWNGRADE", src.screen_candidate_quality({"name": nm}, pbr_stack, texture_tier="4K"), nm)
            self.assertEqual("VISUAL_DOWNGRADE", src.screen_candidate_quality({"name": nm}, [], texture_tier="4K", has_pbr_stack=False), nm)
            self.assertIsNone(src.screen_candidate_quality({"name": nm}, [], texture_tier="1K", has_pbr_stack=False), nm)
        for ok_cand in (
            {"name": "Solitude City Gate Remake 4K", "category": CAT3},
            {"name": "Whiterun Stone Bench 4K", "category": CAT3},
            {"name": "Windhelm Brazier Overhaul 4K", "category": CAT3},
            {"name": "Markarth Stone Bridge 4K", "category": CAT3},
            {"name": "Vanaheimr - Mines and Caves - Complex Material - PBR", "file_name": "Vanaheimr - Mines and Caves - PBR - 4k", "category": CAT3},
            {"name": "Realistic PBR Footprints", "modid": 140780, "category": CAT3},
        ):
            self.assertIsNone(src.screen_candidate_quality(ok_cand, pbr_stack, texture_tier="4K"), ok_cand)
        for non_pbr in ("Riton Solitude", "Ancient AF Windhelm", "Pfuscher's mods - AIO"):
            self.assertIsNone(src.screen_candidate_quality({"name": non_pbr, "category": CAT3}, [], has_pbr_stack=False), non_pbr)

    def test_pn1d_stack_conflicts_flora_bard_hud_lighting_music_and_dmco(self):
        stack = [
            {"name": "Freak's Floral Fields 3.2.3", "enabled": True},
            {"name": "Nature of the Wild Lands 3.14", "enabled": True},
            {"name": "Skyrim's Got Talent - Improve As a Bard", "enabled": True},
            {"name": "NORDIC UI - Interface Overhaul", "enabled": True},
            {"name": "TrueHUD - HUD Additions", "enabled": True},
            {"name": "Lux", "enabled": True},
            {"name": "Lux Via", "enabled": True},
            {"name": "Music Type Distributor", "enabled": True},
            {"name": "BFCO - Attack Behavior Framework", "enabled": True},
        ]
        for nm, want in (
            ("Seasonal Landscapes", "STACK_CONFLICT"),
            ("Cathedral Landscapes", "STACK_CONFLICT"),
            ("Northern Grass SE", "STACK_CONFLICT"),
            ("Origins Of Forest - 3D Forest Grass", "STACK_CONFLICT"),
            ("Verdant - A Skyrim Grass Plugin", "STACK_CONFLICT"),
            ("QW's Grass Patch - Veydosebrom Regions - Folkvangr - Cathedral", "STACK_CONFLICT"),
            ("Happy Little Trees", "STACK_CONFLICT"),
            ("Traverse the Ulvenwald - 3.3 - Trees and Forests of Skyrim", "STACK_CONFLICT"),
            ("Become a Bard", "STACK_CONFLICT"),
            ("Immersive HUD - iHUD Special Edition", "UI_CONFLICT"),
            ("Less Intrusive HUD II SE - AE", "UI_CONFLICT"),
            ("B.O.O.B.I.E.S (aka Immersive Icons)", "UI_CONFLICT"),
            ("Lanterns of Skyrim SE", "STACK_CONFLICT"),
            ("Medieval Lanterns of Skyrim", "STACK_CONFLICT"),
            ("Tamriel Master Lights", "STACK_CONFLICT"),
            ("Relighting Skyrim SE", "STACK_CONFLICT"),
            ("Luminosity Lighting Overhaul - The Cathedral Concept", "STACK_CONFLICT"),
        ):
            self.assertEqual(want, src.screen_candidate_quality({"name": nm}, stack), nm)
            self.assertIsNone(src.screen_candidate_quality({"name": nm}, [], has_pbr_stack=False), nm)
        for ok_nm in ("Turn of the Seasons", "Shrubs of Snow - Seasons of Skyrim SKSE", "BA Bard Songs",
                      "Super Simple Playable Instruments", "Yggdrasil - World Tree Redux"):
            self.assertIsNone(src.screen_candidate_quality({"name": ok_nm, "plugins": ["Ok.esp"]}, stack), ok_nm)
        self.assertIsNone(src.screen_candidate_quality({"name": "Some Quest - Chapter II", "plugins": ["Q.esp"]}, stack))
        # Non-MTD music ESP vs MTD vs pure .xwm / MTD pack / active MTD override
        for mus_nm, mus_esp in (
            ("Immersive Music", "Immersive Music.esp"),
            ("Yggdrasil Music and SoundFX", "Yggdrasil Music.esp"),
            ("Chapter II - Jeremy Soule Inspired Music v4 ESL", "Chapter II - Soundtrack mod by Dreyma Music.esp"),
            ("Personalized Music - Skyrim Special Edition", "Personalized Music.esp"),
            ("Fantasy Soundtrack Project SE", "Fantasy Soundtrack Project.esp"),
            ("Nyghtfall - Dark Fantasy Music", "NyghtfallMM.esp"),
        ):
            self.assertEqual("STACK_CONFLICT", src.screen_candidate_quality({"name": mus_nm, "plugins": [mus_esp]}, stack), mus_nm)
        mtd_stack = [*stack, {"name": "Soule-like Music - Vanilla Plus Music Type Distributor 1.0", "enabled": True,
                              "plugins": ["Chapter II - Soundtrack mod by Dreyma Music.esp"]}]
        self.assertIsNone(src.screen_candidate_quality(
            {"name": "Chapter II - Jeremy Soule Inspired Music v4 ESL", "plugins": ["Chapter II - Soundtrack mod by Dreyma Music.esp"]},
            mtd_stack))
        self.assertIsNone(src.screen_candidate_quality({"name": "Immersive Music", "file_paths": ["Music/explore/a.xwm"]}, stack))
        self.assertIsNone(src.screen_candidate_quality(
            {"name": "Immersive Music - MTD", "file_paths": ["SKSE/Plugins/MusicTypeDistributor/im.json", "Immersive Music.esp"]}, stack))
        # DMCO-only vs BFCO/OAR
        self.assertEqual("INCOMPATIBLE_ANIMATION", src.screen_candidate_quality({"name": "Dodge Pack (DMCO | BFCO)", "file_name": "Dodge Pack DMCO"}, stack))
        self.assertIsNone(src.screen_candidate_quality({"name": "Dodge Pack (DMCO | BFCO)", "file_name": "Dodge Pack - BFCO Version"}, stack))
        self.assertIsNone(src.screen_candidate_quality({"name": "Dodge Pack (DMCO | BFCO)", "file_name": "Dodge Pack OAR"}, stack))

    def test_pn1e_pre17_dll_screening_and_dlls_run_pe_headers(self):
        for cand in (
            {"name": "Dragon War", "modid": 51310, "dll_paths": ["SKSE/Plugins/DragonWar.dll"]},
            {"name": "Fourth Era Spell-Crafting", "modid": 157287, "dll_paths": ["SKSE/Plugins/EM03SpellCrafting.dll"]},
            {"name": "Campfire", "modid": 667, "file_version": "1.12.1SEVR", "dll_paths": ["SKSE/Plugins/StorageUtil.dll"]},
            {"name": "Loki's Wade In Water", "modid": 42854, "file_name": "1.5.97", "dll_paths": ["SKSE/Plugins/loki_WadeInWater.dll"]},
            # C2 negatives: VR-only and 1.6.1170-only DLLs
            {"name": "YASTM", "modid": 56144, "file_name": "YASTM VR (FOMOD)", "dlls": True},
            {"name": "Follower Parkour Plus", "modid": 186033, "file_name": "FollowerParkour VR", "dlls": True},
            {"name": "Regular Quicksave for System Menu for 1.6.1170", "modid": 131701, "dlls": True},
            {"name": "SMP Wind", "modid": 76776, "file_name": "SMP Wind 1170", "dlls": True},
        ):
            self.assertEqual("INCOMPATIBLE_DLL_RUNTIME", src.screen_candidate_quality(cand, []), cand["name"])
        for cand in (
            {"name": "Honed Metal", "modid": 61015,
             "dll_paths": ["HM/Plugins/SE_1.5.97/HonedMetal.dll", "HM/Plugins/AE_1.7.104/Data/SKSE/Plugins/HonedMetal.dll"]},
            # C2 positives: real mod version 1.5.2 / 1.1.5.1 / 1.7.99+ / 1.6.1130 onward / AE1170
            {"name": "Hit Where You Aim - Crosshair Accuracy Fix for Arrows and Spells", "modid": 193960,
             "file_version": "1.5.2", "summary": "Fixes crosshair aim for arrows", "dll_paths": ["SKSE/Plugins/HitWhereYouAim.dll"]},
            {"name": "Comprehensive Attack Rate Patch - SKSE 1.1.5.1", "modid": 89042,
             "file_version": "1.1.5.1", "dll_paths": ["SKSE/Plugins/AttackRate.dll"]},
            {"name": "Console Plus Plus 1.5.1 1.7.99+", "dll_paths": ["SKSE/Plugins/ConsolePlusPlus.dll"]},
            {"name": "Widescreen Scale Removed 1.1.0", "modid": 136793,
             "summary": "Removes scaling from game version 1.6.1130 onward", "dll_paths": ["SKSE/Plugins/WSR.dll"]},
            {"name": "Behavior Data Injector Universal Support 0.13.0.4 AE1170", "modid": 78159,
             "file_version": "v0.13.0.4", "dll_paths": ["SKSE/Plugins/BehaviorDataInjector.dll"]},
            {"name": "Open Animation Replacer - RaySense", "modid": 175498, "file_version": "1.7.104", "dll_paths": ["SKSE/Plugins/RaySense.dll"]},
            {"name": "Perfectly Valid Wards", "modid": 153401, "file_version": "1.7.104", "dll_paths": ["SKSE/Plugins/Wards.dll"]},
            {"name": "Archery Locational Damage", "modid": 63863, "file_name": "1.6.1170 - 1.7.104", "dll_paths": ["SKSE/Plugins/ALD.dll"]},
        ):
            self.assertIsNone(src.screen_candidate_quality(cand, []), cand["name"])
        with tempfile.TemporaryDirectory(prefix="pn1e-dlls-") as td:
            base = Path(td)
            ctx = SimpleNamespace(seven_zip=None)
            bad_zip = base / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("SKSE/Plugins/DragonWar.dll", pe_dll(runtimes=(OLD_RUNTIME,), name="DragonWar"))
                zf.writestr("SKSE/Plugins/EM03SpellCrafting.dll", pe_dll(runtimes=(OLD_RUNTIME,), name="EM03SpellCrafting"))
            self.assertFalse(add.dlls_run(ctx, bad_zip))
            good_zip = base / "honed_metal.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("HM/Plugins/SE_1.5.97/SKSE/Plugins/HonedMetal.dll", pe_dll(runtimes=(OLD_RUNTIME,), name="HonedMetal"))
                zf.writestr("HM/Plugins/AE_1.7.104/SKSE/Plugins/HonedMetal.dll", pe_dll(runtimes=(RUNTIME,), name="HonedMetal"))
            self.assertTrue(add.dlls_run(ctx, good_zip))


class Category2PipelineOrderingMatrix(FakeMO2, unittest.TestCase):
    """PN-2A..PN-2E: _arc_modid, DAC0DA ordering, retire_superseded, grow_plan, own_list rebase, and speedups."""

    def _cand(self, name, **kw):
        return {
            "name": name, "kind": "nexus", "modid": kw.pop("modid", 90001), "fileid": kw.pop("fileid", 900010),
            "version": "1.0", "file_name": f"{name}.7z", "file_version": "1.0", "plugins": [], "light": None,
            "category": "9 Quests, new lands, dungeons, followers", "requires": [], "cht": None,
            "runtime_evidence": "1.7.104", "why": "regression test", "sources": ["https://www.nexusmods.com/skyrimspecialedition/mods/1"],
            "archive": "", **kw,
        }

    def test_pn2a_arc_modid_and_stalled_downloads(self):
        dl = self.ctx.downloads
        pos = (
            ("Honed Metal 61015 1.27 2026-10-01T01-54Z token.7z", "61015"),
            ("Honed Metal 61015 1 27 2026-10-01T01-54Z token.7z", "61015"),
            ("Cool Mod 61015 1.0 RC 2 Hotfix 2026-12-27T01-54Z tok.7z", "61015"),
            ("Cool Mod 61015 1.0 Beta 2026-12-27T01-54Z tok.7z", "61015"),
            ("Small Mod 9 1.0 2026-11-05T01-54Z tok.7z", "9"),
            ("Version 2 Mod 61015 1.0 2026-10-01T01-54Z tok.7z", "61015"),
            ("Honed Metal-61015-1-27-1727747640.7z", "61015"),
            ("DAC0DA-134405-v1-1-0b-1730000000.7z", "134405"),
        )
        for nm, want in pos:
            self.assertEqual(want, modops._arc_modid(dl / nm), nm)
        override = put(dl / "random_mod.zip", b"z")
        put(dl / "random_mod.zip.meta", "[General]\nmodID=61015\n")
        self.assertEqual("61015", modops._arc_modid(override))
        for nm in (
            "Plain 2026-10-01T01-54Z archive.7z", "Mod 01234 1.0 2026-10-01T01-54Z tok.7z",
            "My Backup 2026.7z", "no_meta.zip",
            "Personal Report 1040 Final 2026-04-15T09-00.pdf.part",
            "Personal Report 1040 Final 2026-04-15T09-00.pdf",
            "report-1040-2026.pdf.crdownload",
            "report-1040-2026.pdf",
        ):
            self.assertIsNone(modops._arc_modid(dl / nm), nm)
        old_t = time.time() - modops.PARTIAL_STALE_SECONDS - 120
        for nm in ("Honed Metal 61015 1.27 2026-10-01T01-54Z token.7z", "Honed Metal-61015-1-27-1727747640.7z", "Plain 2026-10-01T01-54Z archive.7z"):
            for p in (put(dl / nm, b"part"), put(dl / (nm + ".aria2"), b"ctrl")):
                os.utime(p, (old_t, old_t))
        stalled = modops.stalled_downloads(self.ctx, set(), {61015, 10})
        got_names = sorted(p.name for p in stalled)
        self.assertEqual(["Honed Metal 61015 1.27 2026-10-01T01-54Z token.7z", "Honed Metal-61015-1-27-1727747640.7z"], got_names)

    def test_pn2b_dac0da_english_translation_order_and_foreign_page(self):
        tag = {"tags": [{"name": "Translation"}]}
        self.assertFalse(add.foreign_page({**tag, "name": "DAC0DA - English Translation", "summary": "Translation"}))
        self.assertTrue(add.foreign_page({**tag, "name": "DAC0DA - Spanish Translation", "summary": "Spanish translation"}))
        base_e = self._cand("DAc0da", modid=134405, fileid=1344050, plugins=["DAc0da.esm"], light=False)
        en_bad = self._cand("DAC0DA - English Translation", modid=135682, fileid=1356820, plugins=["DAc0da.esm"], light=False)
        cat_doc = {"schema": "modops.modlist-catalog.v1", "entries": [base_e]}
        with self.assertRaises(modops.ModopsError):
            modops.grow_plan(cat_doc, {"entries": [en_bad]})
        en_ok = {**en_bad, "requires": ["DAc0da"], "patch_for": ["DAc0da"]}
        grown, _add, _untr, bud = modops.grow_plan(cat_doc, {"entries": [en_ok]})
        self.assertEqual(len(modops.BASE_MASTERS) + 1, bud["full"])
        for pair in ([en_ok, base_e], [base_e, en_ok]):
            ordered = modops.sort_mods(pair)
            self.assertLess(ordered.index("DAC0DA - English Translation"), ordered.index("DAc0da"))
        self.catalog(grown["entries"])
        put(self.ctx.game / "Data/Skyrim.esm", plugin_bytes([]))
        for name in ("DAc0da", "DAC0DA - English Translation"):
            put(self.mo2 / "mods" / name / "DAc0da.esm", plugin_bytes([], masters=["Skyrim.esm"]))
        self.ctx.profile_dir.mkdir(exist_ok=True)
        for lang in ("en", "zh"):
            self.ctx.lang = lang
            read = modops.read_catalogue(self.ctx)
            self.assertEqual({"DAc0da", "DAC0DA - English Translation"}, {e["name"] for e in read})
            modops.write_profile(self.ctx, read)
            ptxt = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
            self.assertEqual((1, 1), (ptxt.count("*DAc0da.esm"), (self.ctx.profile_dir / "loadorder.txt").read_text(encoding="utf-8").count("DAc0da.esm")))

    def test_pn2c_retire_superseded_exact_name_and_tier_monotonicity(self):
        # Save-hold guard: REAL active .ess save WITHOUT mocking saves.playthrough or saves.unsafe
        sent = self.entry("Sentinel - An Equipment Overhaul", modid=100985, plugins=["Sentinel.esp"])
        ia = self.entry("Immersive Armors 8.1", modid=3479, plugins=["Hothtrooper44_ArmorCompilation.esp"],
                        superseded_by=["Sentinel - An Equipment Overhaul"])
        ia_dep = self.entry("IA Dependent Patch", modid=99911, requires=["Immersive Armors 8.1"])
        ich_ia = self.entry("Improved Closedfaced Helmets Patches - Immersive Armors Patch 2", modid=12405,
                            superseded_by=["Sentinel - An Equipment Overhaul"])
        ich_ussep = self.entry("Improved Closedfaced Helmets Patches - USSEP patch 2", modid=12405)
        self.catalog([sent, ia, ia_dep, ich_ia, ich_ussep])
        put(self.ctx.game / "Data/Skyrim.esm", plugin_bytes([]))
        for nm, plg, arc in (("Sentinel - An Equipment Overhaul", "Sentinel.esp", "sent.7z"),
                             ("Immersive Armors 8.1", "Hothtrooper44_ArmorCompilation.esp", "ia81.7z"),
                             ("IA Dependent Patch", "IADep.esp", "iadep.7z"),
                             ("Improved Closedfaced Helmets Patches - Immersive Armors Patch 2", "ICH-IA.esp", "ich-ia.7z"),
                             ("Improved Closedfaced Helmets Patches - USSEP patch 2", "ICH-USSEP.esp", "ich-ussep.7z")):
            put(self.mo2 / "mods" / nm / plg, plugin_bytes([], masters=["Skyrim.esm"]))
            put(self.mo2 / "mods" / nm / ".modops-install.json", json.dumps({"name": nm, "archive": arc}))
            put(self.ctx.downloads / arc, b"archive-bytes")
        self.ctx.profile_dir.mkdir(exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt",
                          "+Sentinel - An Equipment Overhaul\n+Immersive Armors 8.1\n+IA Dependent Patch\n"
                          "+Improved Closedfaced Helmets Patches - Immersive Armors Patch 2\n"
                          "+Improved Closedfaced Helmets Patches - USSEP patch 2\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt",
                          "*Sentinel.esp\n*Hothtrooper44_ArmorCompilation.esp\n*IADep.esp\n*ICH-IA.esp\n*ICH-USSEP.esp\n")
        ess_p = put(self.ctx.profile_dir / "saves/Save1.ess",
                    make_sse_save(full=["Skyrim.esm", "Hothtrooper44_ArmorCompilation.esp"]))
        if hasattr(self.ctx, "_playthrough"): delattr(self.ctx, "_playthrough")
        entries_live_save = modops.read_catalogue(self.ctx)
        kept_save = modops.retire_superseded(self.ctx, entries_live_save)
        self.assertIn("Immersive Armors 8.1", {e["name"] for e in kept_save})
        self.assertIn("IA Dependent Patch", {e["name"] for e in kept_save})
        self.assertNotIn("Improved Closedfaced Helmets Patches - Immersive Armors Patch 2", {e["name"] for e in kept_save})
        # Also honors save_held=True even without an active save
        ess_p.unlink()
        if hasattr(self.ctx, "_playthrough"): delattr(self.ctx, "_playthrough")
        held_ia = [{**e, "save_held": True} if e["name"] == "Immersive Armors 8.1" else e for e in entries_live_save]
        self.assertIn("Immersive Armors 8.1", {e["name"] for e in modops.retire_superseded(self.ctx, held_ia)})
        # Without active save: IA retires, IA Dependent Patch cascades out, USSEP patch stays untouched
        entries = modops.read_catalogue(self.ctx)
        # Shipped REPO write guard: retire_superseded never mutates ROOT/config/modlist-catalog.json
        ship_fake = self.base / "fake_root" / "config" / "modlist-catalog.json"
        put(ship_fake, self.ctx.catalogue.read_bytes())
        before_ship = ship_fake.read_bytes()
        orig_cat = self.ctx.catalogue
        with mock.patch.object(modops, "ROOT", self.base / "fake_root"):
            self.ctx.catalogue = ship_fake
            modops.retire_superseded(self.ctx, entries)
        self.assertEqual(before_ship, ship_fake.read_bytes())
        self.ctx.catalogue = orig_cat
        self.ctx._selected_catalogue_hash = hash_file(self.ctx.catalogue)
        kept = modops.retire_superseded(self.ctx, entries)
        self.assertEqual({"Sentinel - An Equipment Overhaul", "Improved Closedfaced Helmets Patches - USSEP patch 2"},
                         {e["name"] for e in kept})
        self.assertEqual(hash_file(self.ctx.catalogue), self.ctx._selected_catalogue_hash)
        # Malformed non-dict .modops-install.json returns "" instead of AttributeError
        bad_dir = self.mo2 / "mods/BadMeta"
        put(bad_dir / ".modops-install.json", "[]")
        self.assertEqual("", size._meta_archive(bad_dir))
        # retired_owned_mod_victims excludes ctx.profile_dir and reclaim_retired_mods reads .modops-install.json archive
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Sentinel - An Equipment Overhaul\n+Immersive Armors 8.1\n")
        victims = [p.name for p in vfs.retired_owned_mod_victims(self.ctx, kept)]
        self.assertIn("Immersive Armors 8.1", victims)
        self.assertNotIn("Improved Closedfaced Helmets Patches - USSEP patch 2", victims)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Sentinel - An Equipment Overhaul\n")
        rec = size.reclaim_retired_mods(self.ctx, ["Immersive Armors 8.1"], dry_run=True)
        self.assertEqual(str(self.ctx.downloads / "ia81.7z"), rec["candidates"][0]["archive"])
        # Tier monotonicity: RS Children Patch (tier 2000) -> RS Children Overhaul (tier 4000)
        rsc = self._cand("RS Children Overhaul", modid=2650, fileid=26500, tier=4000, plugins=["RSkyrimChildren.esm"], light=False)
        rsc_p = self._cand("RS Children Overhaul - Patch Compendium - Shiny hair texture fix", modid=2651, fileid=26510,
                           tier=2000, requires=["RS Children Overhaul"], category="6 NPC and creature appearance, AI, behaviour")
        cat_inv = {"schema": "modops.modlist-catalog.v1", "entries": [rsc, rsc_p]}
        rd2000 = size.tier_expansion_readiness(cat_inv, 2000)
        self.assertTrue(rd2000["missing_dependencies"])
        self.catalog([rsc, rsc_p])
        self.ctx.size = 2000
        self.assertEqual([], [e["name"] for e in modops.read_catalogue(self.ctx)])
        hoisted, *_ = modops.grow_plan({"schema": "modops.modlist-catalog.v1", "entries": [rsc]}, {"entries": [rsc_p]})
        self.assertEqual(4000, next(e["tier"] for e in hoisted["entries"] if e["name"] == rsc_p["name"]))

    def test_pn2d_grow_plan_measured_headers_fomod_and_own_list_rebase(self):
        full_bytes = plugin_bytes([], masters=["Skyrim.esm"])
        esl_bytes = full_bytes[:8] + struct.pack("<I", 0x200) + full_bytes[12:]
        base_rows = []
        for i in range(240):
            nm, plg = f"LightMod{i:03d}", f"Light{i:03d}.esp"
            put(self.mo2 / "mods" / nm / plg, esl_bytes)
            base_rows.append(self.entry(nm, plugins=[plg], light=None))
        self.catalog(base_rows)
        cand = self._cand("FomodCore", modid=88881, fileid=888810, plugins=["Core.esp"], light=False,
                          archive_plugin_inventory=[f"Opt{i}.esp" for i in range(12)] + ["Core.esp"])
        doc = {"schema": "modops.modlist-catalog.v1", "entries": base_rows}
        _, _, _, bud = modops.grow_plan(doc, {"entries": [cand]}, ctx=self.ctx)
        self.assertEqual((len(modops.BASE_MASTERS) + 1, 240, 240), (bud["full"], bud["light"], bud["measured"]))
        with self.assertRaises(modops.ModopsError):
            modops.grow_plan(doc, {"entries": [cand]}, ctx=None)
        for i in range(240):
            put(self.mo2 / "mods" / f"LightMod{i:03d}" / f"Light{i:03d}.esp", full_bytes)
        with self.assertRaises(modops.ModopsError):
            modops.grow_plan(doc, {"entries": [cand]}, ctx=self.ctx)
        base_m = {"assumed": 0, "unreadable": 0, "safe_esl_candidates": 0, "errors": []}
        for bad_m in (
            {**base_m, "full": 245, "light": 0, "measured": 245, "projected_full": 245, "projected_light": 0},
            {**base_m, "full": 10, "light": 3801, "measured": 3811, "projected_full": 10, "projected_light": 3801},
        ):
            with self.assertRaises(modops.ModopsError):
                modops.grow_plan({"schema": "modops.modlist-catalog.v1", "entries": []}, {"entries": [cand]}, measured=bad_m)
        # 3-way own_list rebase preserves local edits/deletions/intentional downgrades AND takes shipped S2 updates on untouched mods
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"x")
        repo, settings = self.base / "shipped.json", {"mo2_root": str(self.mo2)}
        gh_row = lambda tag, sha: {k: v for k, v in self.entry("M_gh", kind="github", repo="org/mod", tag=tag, sha256=sha, priority=2).items()
                                   if v is not None}
        ship1 = {"schema": "modops.modlist-catalog.v1", "entries": [
            self.entry("M1", modid=1, fileid=10, priority=0, why="s1-why"),
            self.entry("M2", modid=2, fileid=20, priority=1, tier=1000),
            gh_row("v1.0", "aa" * 32),
            self.entry("M_retire", modid=4, fileid=40, priority=3, enabled=True),
            self.entry("M_del", modid=5, fileid=50, priority=4),
            self.entry("M_down", modid=6, fileid=60, priority=5),
        ]}
        modops.write_catalogue(repo, ship1)
        with mock.patch.object(cat, "REPO", repo.resolve()):
            local_p = cat.own_list(repo, self.mo2, settings)
            self.assertTrue(local_p.with_name(cat.BASE).is_file())
            # Directly edit local list WITHOUT calling write_catalogue / remember
            local_doc = modops.load_json(local_p)
            local_doc["entries"][0]["why"] = "owner-local-note"
            local_doc["entries"] = [e for e in local_doc["entries"] if e["name"] != "M_del"]
            for e in local_doc["entries"]:
                if e["name"] == "M_down": e["fileid"] = 0
            local_doc["entries"].append(self.entry("LocalOnlyMod", modid=999, fileid=9990, priority=9))
            local_p.write_bytes(modops.catalogue_bytes(local_doc))
            # Shipped repo S2 updates untouched mods: bumps M2 fileid/tier, bumps M_gh tag/sha256, retires M_retire, adds M3
            ship2 = {"schema": "modops.modlist-catalog.v1", "entries": [
                self.entry("M1", modid=1, fileid=10, priority=0, why="s1-why"),
                self.entry("M2", modid=2, fileid=25, priority=1, tier=1500),
                gh_row("v2.0", "bb" * 32),
                self.entry("M_retire", modid=4, fileid=40, priority=3, enabled=False),
                self.entry("M_del", modid=5, fileid=50, priority=4),
                self.entry("M_down", modid=6, fileid=60, priority=5),
                self.entry("M3", modid=3, fileid=30, priority=6),
            ]}
            modops.write_catalogue(repo, ship2)
            out_p = cat.own_list(repo, self.mo2, settings)
            res = {e["name"]: e for e in modops.load_json(out_p)["entries"]}
            self.assertEqual({"M1", "M2", "M_gh", "M_retire", "M_down", "M3", "LocalOnlyMod"}, set(res))
            self.assertEqual("owner-local-note", res["M1"]["why"])
            self.assertEqual((25, 1500), (res["M2"]["fileid"], res["M2"]["tier"]))
            self.assertEqual(("v2.0", "bb" * 32), (res["M_gh"]["tag"], res["M_gh"]["sha256"]))
            self.assertFalse(res["M_retire"]["enabled"])
            self.assertEqual(0, res["M_down"]["fileid"])
            ch_rows = modops.load_json(out_p.with_name(cat.CHANGES))["changes"]["rows"]
            self.assertNotIn("M_gh", ch_rows)
            self.assertNotIn("M_retire", ch_rows)

    def test_pn2e_conflict_patch_dirs_probes_strings_hash_and_dict_marshal(self):
        r1, r2 = self.base / "r1", self.base / "r2"
        put(r1 / "SKSE/Plugins/a.dll", b"1")
        put(r1 / "top.esp", b"1")
        put(r2 / "skse/plugins/A.DLL", b"2")
        put(r2 / "SKSE/Plugins/b.ini", b"2")
        dfr = bt.DataFileResolver([r1, r2])
        self.assertEqual(["top.esp"], dfr.list_dir(""))
        self.assertEqual({"A.DLL", "b.ini"}, set(dfr.list_dir("SKSE/Plugins")))
        # Carbon #3: RecordingFacts + probes_match + split-folder string invalidation + rules_digest on _TAG_DATA
        rf = cp.RecordingFacts([r1, r2])
        self.assertTrue(rf.files("SKSE/Plugins/b.ini"))
        self.assertFalse(rf.files("SKSE/Plugins/missing.ini"))
        self.assertEqual({"A.DLL", "b.ini"}, set(rf.list_dir("SKSE/Plugins")))
        self.assertIsNotNone(rf.checksums("SKSE/Plugins/b.ini"))
        self.assertTrue(cp.probes_match(rf.probes, [r1, r2]))
        put(r2 / "SKSE/Plugins/missing.ini", b"new")
        self.assertFalse(cp.probes_match(rf.probes, [r1, r2]))
        (r2 / "SKSE/Plugins/missing.ini").unlink()
        self.assertTrue(cp.probes_match(rf.probes, [r1, r2]))
        put(r2 / "SKSE/Plugins/b.ini", b"changed")
        self.assertFalse(cp.probes_match(rf.probes, [r1, r2]))
        # Split-folder CHT string-table edit invalidates cp.fingerprint(..., roots=vfs_roots)
        m_base, m_cht = self.base / "m_base", self.base / "m_cht"
        esp_p = put(m_base / "Foo.esp", plugin_bytes([]))
        str_p = put(m_cht / "Strings/Foo_english.strings", b"v1-strings")
        vis = {"foo.esp": {"name": "Foo.esp", "path": esp_p}}
        fp1 = cp.fingerprint(["Foo.esp"], vis, roots=[m_cht, m_base])
        str_p.write_bytes(b"v2-strings-changed")
        fp2 = cp.fingerprint(["Foo.esp"], vis, roots=[m_cht, m_base])
        self.assertNotEqual(fp1, fp2)
        fp3 = cp.fingerprint(["Foo.esp"], vis, roots=[m_base])
        self.assertNotEqual(fp2, fp3)
        # rules_digest hashes B._TAG_DATA (not only B.TAG_FACTS)
        d_before = cp.rules_digest()
        with mock.patch.dict(bt._TAG_DATA, {"tag_aliases": {**bt._TAG_DATA["tag_aliases"], "_Probe": ["Names"]}}):
            self.assertNotEqual(d_before, cp.rules_digest())
        # Carbon #4: _hash_algs fresh-file guard + settled re-stat + dual-hash parity
        sample = put(self.base / "arc.7z", b"dragon-break-dual-hash" * 100)
        self.assertEqual((hash_file(sample, "md5"), hash_file(sample, "sha256")), md5_and_sha256(sample))
        fresh_p = put(self.base / "fresh.bin", b"aaaa")
        h_a = hash_file(fresh_p, "sha256")
        with shared._HASH_LOCK:
            self.assertFalse(any(k[0] == os.path.abspath(fresh_p) for k in shared._HASH_MEMO))
        fresh_p.write_bytes(b"bbbb")
        self.assertNotEqual(h_a, hash_file(fresh_p, "sha256"))
        # Settled file cached when post-stat matches pre-stat, and NOT cached on torn mid-read re-stat mismatch
        old_p = put(self.base / "settled.bin", b"1111")
        old_t = time.time() - 60
        os.utime(old_p, (old_t, old_t))
        h1 = hash_file(old_p, "sha256")
        with shared._HASH_LOCK:
            self.assertTrue(any(k[0] == os.path.abspath(old_p) and v == h1 for k, v in shared._HASH_MEMO.items()))
        torn_p = put(self.base / "torn.bin", b"2222")
        os.utime(torn_p, (old_t, old_t))
        real_stat = os.stat
        calls = [0]
        def _mut_stat(p, *a, **kw):
            st = real_stat(p, *a, **kw)
            if os.path.abspath(p) == os.path.abspath(torn_p):
                calls[0] += 1
                if calls[0] >= 2:
                    return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid, st.st_gid,
                                           st.st_size + 1, st.st_atime, st.st_mtime, st.st_ctime))
            return st
        with mock.patch("modops_shared.os.stat", side_effect=_mut_stat):
            hash_file(torn_p, "sha256")
        with shared._HASH_LOCK:
            self.assertFalse(any(k[0] == os.path.abspath(torn_p) for k in shared._HASH_MEMO))
        # generate_conflict_patch backfills fast_fp and tag_probes on a legacy receipt without them
        self.ctx.profile_dir.mkdir(exist_ok=True)
        put(self.ctx.game / "Data/Skyrim.esm", plugin_bytes([]))
        put(self.mo2 / "mods/ModA/ModA.esp", plugin_bytes([], masters=["Skyrim.esm"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModA\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*ModA.esp\n")
        r1_cp = modops.generate_conflict_patch(self.ctx)
        self.assertEqual("EMPTY", r1_cp["status"])
        rcpt_p = self.mo2 / "mods" / cp.MOD_NAME / cp.RECEIPT_NAME
        rcpt = modops.load_json(rcpt_p)
        self.assertIn("fast_fp", rcpt)
        self.assertIn("tag_probes", rcpt)
        rcpt.pop("fast_fp")
        rcpt.pop("tag_probes")
        modops.write_json(rcpt_p, rcpt)
        self.assertEqual("CURRENT", modops.generate_conflict_patch(self.ctx)["status"])
        backfilled = modops.load_json(rcpt_p)
        self.assertIn("fast_fp", backfilled)
        self.assertIn("tag_probes", backfilled)
        # Carbon #4: load_dictionary .marshal sidecar recovers from TypeError on truncated tuple-of-dict
        ddir = self.base / "dict_test"
        ddir.mkdir()
        dpath = ddir / "modops-translate-dictionary.json"
        entries = {f"key_{i:05d}": f"val_{i:05d}_" + ("x" * 40) for i in range(18000)}
        dpath.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        self.assertGreaterEqual(dpath.stat().st_size, 1 << 20)
        tr._DICTIONARY_CACHE.clear()
        loaded = tr.load_dictionary(dpath)
        self.assertEqual(entries["key_00000"], loaded["key_00000"])
        mp = dpath.with_suffix(".marshal")
        self.assertTrue(mp.is_file())
        raw_m = mp.read_bytes()
        parsed_m = marshal.loads(raw_m)
        self.assertEqual((1, sys.version_info[:2]), parsed_m[0][:2])
        # Truncate marshal bytes inside dict so marshal.loads raises TypeError/EOFError/ValueError
        mp.write_bytes(raw_m[:max(20, len(raw_m) // 3)])
        tr._DICTIONARY_CACHE.clear()
        self.assertEqual(entries["key_00000"], tr.load_dictionary(dpath)["key_00000"])
        # Non-string dict value in sidecar is rejected and rebuilt
        st_d = dpath.stat()
        mp.write_bytes(marshal.dumps(((1, sys.version_info[:2], st_d.st_mtime_ns, st_d.st_size), {"bad": 123}), 4))
        tr._DICTIONARY_CACHE.clear()
        self.assertEqual(entries["key_00000"], tr.load_dictionary(dpath)["key_00000"])


class Category3RuntimePackagingMatrix(FakeMO2, unittest.TestCase):
    """PN-3A..PN-3F: BOM symmetry, Convenient Reading verify FAIL, DMNI bottom clip, 1-launch PID, catalog & clicks."""

    def test_pn3a_bom_ping_pong_symmetry_and_non_bom_invalidation(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        sdt = put(self.mo2 / "mods/Eng/SKSE/Plugins/SSEDisplayTweaks.ini", b"[Render]\nFramerateLimit=235\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Eng\n")
        plain_loot, plain_fp = rules.inputs(self.ctx, "loot"), fp.install_digests(self.ctx)
        sdt.write_bytes(b"\xef\xbb\xbf[Render]\nFramerateLimit=235\n")
        self.assertEqual((plain_loot, plain_fp), (rules.inputs(self.ctx, "loot"), fp.install_digests(self.ctx)))
        sdt.write_bytes(b"[Render]\nFramerateLimit=235\n")
        self.assertEqual((plain_loot, plain_fp), (rules.inputs(self.ctx, "loot"), fp.install_digests(self.ctx)))
        for bad in (b"\xef\xbb\xbf\xef\xbb\xbf[Render]\nFramerateLimit=235\n", b"###[Render]\nFramerateLimit=235\n"):
            sdt.write_bytes(bad)
            self.assertNotEqual(plain_loot, rules.inputs(self.ctx, "loot"))
            self.assertNotEqual(plain_fp, fp.install_digests(self.ctx))

    def test_pn3b_convenient_reading_drifted_verify_fail_and_repair(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.mo2 / "mods/ModOps - MCM Presets").mkdir(parents=True, exist_ok=True)
        put(self.mo2 / "mods/ConvRead/Convenient Reading.ini", "[Interface]\nfBookDistance=87.0000\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - MCM Presets\n+ConvRead\n")
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        cr_out = self.mo2 / "mods/ModOps - MCM Presets/Convenient Reading.ini"
        cr_out.write_text("[Interface]\nfBookDistance = 87.0000\n", encoding="utf-8")
        ver = mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        self.assertEqual("FAIL", ver["status"])
        self.assertTrue(any("Convenient Reading.ini" in str(d) and "fBookDistance" in str(d) for d in ver["differences"]), ver)
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        self.assertEqual("PASS", mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)["status"])

    def test_pn3c_dialogue_bottom_clip_non_dialogue_immunity_and_no_letterbox(self):
        bottom_clip = _write_png(
            self.base / "dlg-bottom-clip.png", 320, 200,
            lambda x, y: (0, 0, 0) if (y < 20 or y >= 180) else (
                (190, 190, 190) if (125 <= y < 180 and (200 <= x <= 235 or 245 <= x <= 300)) else (45, 50, 45)
            ),
        )
        v_dlg = uiqa.ui_verdict({"path": str(bottom_clip)}, "dialogue", judge=lambda *a, **k: {"status": "PASS"})
        self.assertEqual(("FAIL", "WIDGET_CLIPPED_BY_LETTERBOX"), (v_dlg["status"], v_dlg["reason"]))
        v_inv = uiqa.ui_verdict({"path": str(bottom_clip)}, "inventory", judge=lambda *a, **k: {"status": "PASS"})
        self.assertEqual("PASS", v_inv["status"])
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.mo2 / "mods/ModOps - MCM Presets").mkdir(parents=True, exist_ok=True)
        put(self.mo2 / "mods/ACC/SKSE/Plugins/AlternateConversationCamera.ini", "[Settings]\nbLetterBox=0\n")
        put(self.mo2 / "mods/DMNI/SKSE/Plugins/DialogueMoreNPCInfo.ini", "[Window]\niPosY = 320\n[Mods]\nbHandToHand = false\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+ModOps - MCM Presets\n+ACC\n+DMNI\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n")
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        ov = self.mo2 / "mods/ModOps - MCM Presets/SKSE/Plugins/DialogueMoreNPCInfo.ini"
        if ov.is_file():
            txt = ov.read_text(encoding="utf-8").replace(" ", "")
            self.assertNotIn("iPosY=430", txt)
            self.assertNotIn("bHandToHand=true", txt)

    def test_pn3d_unified_qa_rejects_pid_change_without_fallback(self):
        with self.assertRaisesRegex(RuntimeError, "PID changed"):
            wq.run_unified_qa_session(
                self.ctx,
                boot=lambda: {"status": "PASS", "pid": 4242},
                c1_stage=lambda pid: {"status": "PASS", "pid": pid},
                new_game_stage=lambda pid: {"status": "PASS", "pid": pid},
                return_to_menu=lambda _pid: {"status": "PASS", "pid": 9999, "relaunched": True},
                allow_fallback_relaunch=False,
            )

    def test_pn3e_shipped_catalog_canonical_format_tier1000_and_zero_unresolved_clicks(self):
        cat_path = ROOT / "config" / "modlist-catalog.json"
        raw = cat_path.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        self.assertEqual(modops.catalogue_bytes(doc), raw)
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw)
        enabled = [e for e in doc["entries"] if isinstance(e, dict) and e.get("enabled", True)]
        self.assertEqual(1000, sum(1 for e in enabled if e.get("tier", 1000) == 1000))
        for band in (1000, 1500, 2000, 2500):
            self.assertEqual(band, sum(1 for e in enabled if e.get("tier", 1000) <= band), band)
        # Synthetic negatives fail canonical format / tier-1000 check
        for bad_raw in (
            (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            raw.replace(b"\n", b"\r\n"),
            b"\xef\xbb\xbf" + raw,
        ):
            self.assertNotEqual(modops.catalogue_bytes(doc), bad_raw)
        # Shipped catalog required Nexus entries have 0 url_only and 0 unresolved click cards
        req_nx = [e for e in enabled if e.get("kind") == "nexus"]
        plan = oc.owner_click_plan(required=req_nx)
        self.assertEqual([], plan["url_only"])
        html = oc.render_owner_download_html(plan, lang="zh")
        self.assertNotIn("還找不到確定的檔案", html)
        # Synthetic negative: missing or 0 fileid fails loud in url_only and HTML
        for bad_fid in (None, 0):
            bad_plan = oc.owner_click_plan(required=[self.entry("Broken", kind="nexus", modid=76493, fileid=bad_fid)])
            self.assertEqual(1, len(bad_plan["url_only"]), bad_fid)
            self.assertIn("還找不到確定的檔案", oc.render_owner_download_html(bad_plan, lang="zh"))
        # write_page_with_state filters MASTERLIST_URL_ONLY when modid is already enabled in catalog
        self.ctx.profile_dir.mkdir(exist_ok=True)
        self.catalog([self.entry("ExistingHub", kind="nexus", modid=30885, fileid=1)])
        page = oc.write_page_with_state(
            self.ctx, [],
            compat=[{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 30885, "trigger_plugin": "C.esp", "patch_for": []}],
        )
        self.assertNotIn("還找不到確定的檔案", page.read_text(encoding="utf-8"))

    def test_pn3f_patch_edges_facegen_whole_head_vs_tint_only(self):
        import modops_sort as msort
        put(self.mo2 / "mods/BaseQuest/meshes/actors/character/facegendata/facegeom/q.esm/00000001.nif", b"n")
        put(self.mo2 / "mods/BaseQuest/textures/actors/character/facegendata/facetint/q.esm/00000001.dds", b"t")
        # Full NPC overhaul has its own facegeom heads + extra tint: MUST NOT be inverted below BaseQuest
        put(self.mo2 / "mods/FullNPCOverhaul/meshes/actors/character/facegendata/facegeom/q.esm/00000002.nif", b"n")
        put(self.mo2 / "mods/FullNPCOverhaul/textures/actors/character/facegendata/facetint/q.esm/00000001.dds", b"t")
        # Pure tint-only mod (0 facegeom heads) MUST still sit below BaseQuest
        put(self.mo2 / "mods/TintOnly/textures/actors/character/facegendata/facetint/q.esm/00000001.dds", b"t")
        edges = msort.patch_edges(self.mo2, ["BaseQuest", "FullNPCOverhaul", "TintOnly"])
        self.assertIn("TintOnly", edges.get("BaseQuest", ()))
        self.assertNotIn("FullNPCOverhaul", edges.get("BaseQuest", ()))


class V1104VramAndLocalAiMatrix(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="dbw-v1104-")
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)

    def test_pn4a_cross_engine_dynamic_vram_handoff_and_telemetry(self):
        import modops_hostlock as hl, modops_models as mm
        lock = self.base / "hl" / "host.lock"
        fake_llama = put(self.base / "bin" / "llama-server.exe", b"MZ")
        listing = (
            '"basalt.exe","101","Console","1","10 K"\n'
            '"llama-server.exe","202","Console","1","10 K"\n'
            '"llama-server.exe","303","Console","1","10 K"\n'
            '"llama-server.exe","404","Console","1","10 K"\n'
        )
        cim_out = (
            f'101 D:\\LLM\\basalt.exe serve --port 8001\n'
            f'202 "{fake_llama}" --model="D:\\My Models\\m.gguf" -ngl 99 --port=8080\n'
            f'303 llama-server.exe -m nemotron-decision.gguf -ngl=0 --port 9931\n'
            f'404 "{fake_llama}" -m nemotron-decision-bf16.gguf -ngl 99 --port 8081\n'
        )
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), mock.patch.object(hl.os, "name", "nt"), \
             mock.patch.multiple(hl, _tasklist_csv=lambda: listing, run_hidden=lambda *a, **k: mock.Mock(stdout=cim_out),
                                 query_dxgi_vram_usage=lambda: (512 << 20, 32768 << 20)), \
             mock.patch.object(hl, "terminate_tree") as term:
            stopped, marker = hl.stop_llm_servers(), json.loads(hl.basalt_resume_path().read_text(encoding="utf-8"))
        self.assertEqual(([101, 202, 404], [101, 202, 404], {("basalt", None), ("llama-server", 8080), ("llama-server", 8081)}),
                         (stopped, [c.args[0] for c in term.call_args_list], {(e["id"], e.get("port")) for e in marker["engines"]}))
        for bad_cmd, stem in (("cmd.exe /c basalt.exe", "cmd"), ("llama-server.exe --port 8080 & calc.exe", "llama-server"),
                              ("llama-server.exe --port 8080 > out.txt", "llama-server"), ("llama-server.exe --port %PORT%", "llama-server"),
                              ("vllm.bat --port 8000", "vllm"), ("llama-server.exe --type=renderer --port 8080", "llama-server")):
            self.assertIsNone(hl._parse_safe_cmdline(bad_cmd, stem), bad_cmd)
        fake_py = put(self.base / "bin" / "python.exe", b"MZ")
        with mock.patch.object(hl, "skyrim_live", return_value=False):
            for bad_eng in ({"id": "python", "kind": "cmdline", "argv": [str(fake_py), "-c", "pass"]},
                            {"id": "llama-server", "kind": "cmdline", "argv": [r"\\attacker\share\llama-server.exe"]},
                            {"id": "llama-server", "kind": "cmdline", "argv": [str(fake_llama), "&", "calc.exe"]}):
                self.assertEqual("UNSAFE_ENGINE_EXE", hl._resume_cmdline_engine(bad_eng)["reason"], bad_eng)
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), mock.patch.multiple(
                hl, stop_llm_servers=lambda: [101, 202, 404], launch_floor=lambda: (16 << 30, 12000),
                free_ram_bytes=lambda: 64 << 30, free_vram_mib=lambda: 30000):
            hl.guard_game_launch()
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), mock.patch.object(hl, "skyrim_live", return_value=True):
            self.assertEqual("RESUME_GATED", hl.resume_llm_servers(env={})["reason"])
        spawned, open_ports = [], set()
        def fake_spawn(argv):
            spawned.append(argv)
            if (p := hl._extract_port(argv)): open_ports.add(p)
            return mock.Mock(pid=9999)
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), \
             mock.patch.multiple(hl, skyrim_live=lambda: False, _tasklist_csv=lambda: ""), \
             mock.patch.object(mm, "ensure_executor_server", return_value={"ok": True, "id": "basalt", "started": True}) as ens, \
             mock.patch.multiple(mm, _spawn_detached=fake_spawn, _port_open=lambda p: p in open_ports, probe_local_models=lambda *a, **k: ["m1"]), \
             mock.patch.object(hl.time, "sleep"):
            res, marker_gone = hl.resume_llm_servers(env={}, timeout=10), not hl.basalt_resume_path().exists()
            events = json.loads(hl.vram_handoff_log_path().read_text(encoding="utf-8"))["events"]
        ens.assert_called_once()
        self.assertEqual((True, 2, True, ["YIELD_TO_GAME", "RESUME_AFTER_GAME"], 30000 - 512),
                         (res["ok"], len(spawned), marker_gone, [e["event"] for e in events], events[0]["reclaimed_vram_mib"]))

    def test_pn4b_pi_offline_all_jobs_vision_mode_text_and_warmup(self):
        import modops_models as mm, modops_vision as mv
        home = self.base / "pihome"
        put(home / ".pi/agent/models.json", json.dumps({"providers": {"local-basalt": {
            "baseUrl": "http://127.0.0.1:8001/v1", "api": "openai-completions", "apiKey": "!steal",
            "models": [
                {"id": "text-only-70b", "input": ["text"], "reasoning": True},
                {"id": "mistral-5-nano-uncensored", "input": ["text", "image"], "reasoning": True,
                 "compat": {"supportsReasoningEffort": True, "thinkingFormat": "openai", "evil": "!cmd"},
                 "thinkingLevelMap": {"low": "low", "off": None, "bad": "!x"}},
            ],
        }}}))
        with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home)}):
            m1 = mm._pi_providers()["local-basalt"]["models"][1]
            pi_row = {"name": "pi", "status": "AVAILABLE", "billing": "local", "supports_vision": True,
                      "models": ["local-basalt/text-only-70b", "local-basalt/mistral-5-nano-uncensored"]}
            vis_entries = mm._job_order({}, [pi_row])["vision"]
            pi_vis = next(x for x in vis_entries if x["backend"] == "pi")
        self.assertEqual(({"supportsReasoningEffort": True, "thinkingFormat": "openai"}, {"low": "low", "off": None},
                          "local-basalt/mistral-5-nano-uncensored", True), (
            m1["compat"], m1["thinkingLevelMap"], pi_vis["model"],
            [x["backend"] for x in vis_entries].index("pi") < [x["backend"] for x in vis_entries].index("none")))
        png, pi_exe, seen_args = put(self.base / "shot.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 200), str(put(self.base / "pi.exe", b"MZ")), []
        run_pi = lambda: mv._llm_result(
            "pi", "local-basalt/mistral-5-nano-uncensored", png.read_bytes(), "image/png", "Q", timeout=30, harness_config=mm._PI_HARNESS)
        pi_env = {"USERPROFILE": str(home), "HOME": str(home), "MODOPS_NO_MODEL_CONFIG": "1"}
        ok_p = lambda args, **kw: seen_args.append(list(args)) or {
            "status": "OK", "stdout": b'{"choice":"ok","confidence":0.97,"reason":"clear"}', "stderr": b""}
        with mock.patch.dict(os.environ, pi_env), mock.patch.multiple(
                mm, skyrim_live=lambda: False, _resolve_cli_executable=lambda *a, **k: pi_exe, _process=ok_p):
            vr = run_pi()
        self.assertEqual((True, "ok", "text"), (vr["ok"], vr["answer"]["choice"], seen_args[0][seen_args[0].index("--mode") + 1]))
        with mock.patch.dict(os.environ, pi_env), mock.patch.multiple(
                mm, skyrim_live=lambda: False, _resolve_cli_executable=lambda *a, **k: pi_exe,
                _process=lambda *a, **k: {"status": "OK", "stdout": b'{"type":"error","message":"limit"}', "stderr": b""}), self.assertRaises(ValueError):
            run_pi()
        posts = []
        ens_kw = dict(env={}, port_probe=lambda _p: True, http_get=lambda _u: {"data": [{"id": "served-model-v2"}]}, warmup=True, timeout=10)
        with mock.patch.object(mm, "skyrim_live", return_value=False):
            r = mm.ensure_executor_server(
                "basalt", http_post=lambda u, payload=None, timeout=5: posts.append((u, payload)) or {"choices": [{"text": "ok"}]}, **ens_kw)
            r_err = mm.ensure_executor_server("basalt", http_post=lambda u, payload=None, timeout=5: {"error": "loading"}, **ens_kw)
        with mock.patch.object(mm, "skyrim_live", return_value=True):
            r_live = mm.ensure_executor_server("basalt", env={}, launcher_roots=[self.base], port_probe=lambda _p: False, timeout=0)
        self.assertEqual((True, True, "served-model-v2", 1, None, True), (
            r["ok"], r.get("warmed"), posts[0][1]["model"], posts[0][1]["max_tokens"], r_err.get("warmed"),
            r_live["reason"] in ("LAUNCHER_NOT_FOUND", "GPU_RESERVED_SKYRIM_LIVE")))

    def test_pn5a_universal_future_engines_and_dynamic_launchers(self):
        import modops_models as mm
        # Dynamic Start-*.ps1 discovery for future engines (vLLM / DeepSeek / custom CPU System One)
        ldir = self.base / "launchers"
        put(ldir / "Start-Qwen3-VL-vLLM.ps1", "param([int]$Port = 8010)\n# Model ID: qwen3-vl-32b\n")
        put(ldir / "Start-ExtraDecider-CPU.ps1", "param([int]$Port = 9935)\n# Model ID: decider-v4\n")
        put(ldir / "Start-NoPort.ps1", "Write-Host 'ignore me'\n")
        found = {x["id"]: x for x in mm.discover_launchers(roots=[ldir])}
        self.assertEqual({"qwen3-vl-vllm", "extradecider-cpu"}, set(found))
        self.assertEqual(("executor", 8010, True, False), (found["qwen3-vl-vllm"]["role"], found["qwen3-vl-vllm"]["port"],
                         found["qwen3-vl-vllm"]["supports_vision"], found["qwen3-vl-vllm"]["cpu_only"]))
        self.assertEqual(("decision", 9935, True), (found["extradecider-cpu"]["role"], found["extradecider-cpu"]["port"],
                         found["extradecider-cpu"]["cpu_only"]))
        # ensure_executor_server works on dynamically discovered future engines
        r = mm.ensure_executor_server(
            "qwen3-vl-vllm", env={}, launcher_roots=[ldir],
            port_probe=lambda p: p == 8010, http_get=lambda u: {"data": [{"id": "qwen3-vl-32b"}]},
        )
        self.assertEqual((True, "qwen3-vl-vllm", "qwen3-vl-32b"), (r["ok"], r["id"], r["model"]))
        # Auto-detected local engine serving a vision model (e.g. Ollama qwen3-vl) joins jobs["vision"]
        with mock.patch.object(mm, "skyrim_live", return_value=False), \
             mock.patch.object(mm, "_find", return_value=None), \
             mock.patch.object(mm, "_resolve_cli_executable", return_value=None), \
             mock.patch.object(mm, "probe_local_models", return_value=["qwen3-vl-8b"]):
            det = mm.detect(settings=self.base / "none.json", model_catalog=[], port_probe=lambda p: p == 11434)
        oll = next(b for b in det["backends"] if b["name"] == "provider:ollama")
        self.assertTrue(oll["supports_vision"])
        vis_b = [x["backend"] for x in det["jobs"]["vision"]]
        self.assertIn("provider:ollama", vis_b)
        self.assertLess(vis_b.index("provider:ollama"), vis_b.index("none"))

    def test_pn5b_multi_systemone_start_vote_fallback_and_stop(self):
        import modops_models as mm, modops_systemone as s1
        ldir = self.base / "s1launch"
        put(ldir / "Start-Nemotron-Decision-CPU.ps1", "param([int]$Port = 9931)\n")
        put(ldir / "Start-CustomGuard-CPU.ps1", "param([int]$Port = 9936)\n# Model ID: custom-guard-4b\n")
        started, stopped = [], []
        # start_decision_servers starts ALL discovered System One CPU launchers (built-in + future custom)
        res = s1.start_decision_servers(
            "all", env={}, launcher_roots=[ldir],
            port_probe=lambda p: str(p) in started,
            http_get=lambda u: {"status": "ready"},
            starter=lambda argv, to: started.append(argv[-1]),
        )
        self.assertTrue(res["ok"])
        self.assertEqual({"9931", "9936"}, set(started))
        # stop_decision_server respects ownership when force=False, verifies process & exit when force=True
        netstat_out = "  TCP    [::1]:9936    [::]:0    LISTENING    8844\n"
        with mock.patch.object(s1, "run_hidden", side_effect=[mock.Mock(stdout=netstat_out), mock.Mock(stdout="")]), \
             mock.patch.multiple(s1, _is_s1_pid=lambda _p: True, terminate_tree=stopped.append):
            no_force, forced = (s1.stop_decision_server("customguard-cpu", force=f, launcher_roots=[ldir]) for f in (False, True))
        self.assertEqual(("NOT_OWNED", True, 8844, [8844]), (no_force["reason"], forced["stopped"], forced["pid"], stopped))
        with mock.patch.object(s1, "run_hidden", return_value=mock.Mock(stdout=netstat_out)), \
             mock.patch.multiple(s1, _is_s1_pid=lambda _p: False), mock.patch.object(s1, "terminate_tree") as no_kill:
            refused = s1.stop_decision_server("customguard-cpu", force=True, launcher_roots=[ldir])
        self.assertEqual("UNEXPECTED_PROCESS", refused["reason"])
        no_kill.assert_not_called()
        put(ldir / "Start-Basalt_.ps1", "param([int]$Port = 8099)\n")
        put(ldir / "Start-GpuRunner.ps1", "# Revision 2\n# Runs alongside SystemOne\nparam([int]$Port = 8011)\n")
        dyn = {x["id"]: x for x in mm.discover_launchers(roots=[ldir])}
        self.assertEqual((False, ("executor", False, False), False, True), (
            "basalt" in dyn, (dyn["gpurunner"]["role"], dyn["gpurunner"]["cpu_only"], dyn["gpurunner"]["supports_vision"]),
            mm._model_has_vision("gemma-3-1b-it"), mm._model_has_vision("Llama 4 Scout")))
        def fake_decide(_s, _q, *, prefer=None, **_):
            if prefer == "systemone:9936":
                return {"ok": True, "model": "custom-guard-4b", "answers": {"q": {"choice": "yes", "probabilities": {"yes": 0.94, "no": 0.06}}}}
            return {"ok": False, "reason": "LOCAL_CPU_SERVICE_DOWN", "answers": {}}
        with mock.patch.dict(os.environ, {"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:9936", "MODOPS_NO_MODEL_CONFIG": "0"}), \
             mock.patch.multiple(mm, discover_launchers=lambda **_: [], _port_open=lambda p, **_: p == 9936), \
             mock.patch.multiple(s1, _OFF=set(), decide=fake_decide):
            votes = s1._votes({"x": 1}, {"type": "choice", "criteria": {"yes": "Y", "no": "N"}}, None, ("nemotron-decision", "piccolo-vl"))
        self.assertEqual({"custom-guard-4b": ["yes", 0.94]}, votes)


class Category6V1106Invariants(FakeMO2, unittest.TestCase):
    """v1106: Renewal 100x, Non-PBR rank, double conflict-patch, capacity/CGID/LOD speedups, P-V1106-2/3/6."""

    def test_pn6a_renewal_100x_offline_fallback_veto_quality_and_17104_dll(self):
        old_ts, new_ts = 1_300_000_000, 4_000_000_000
        self.ctx.profile_dir.mkdir(exist_ok=True)
        slots_f = put(self.base / "slots.json", json.dumps({**src._slots_cfg(), "slots": []}))
        ents = [self.entry(n, kind="nexus", modid=m, fileid=f, category=c, file_date_epoch=t, priority=i) for i, (n, m, f, c, t) in enumerate((
            ("QuickLoot EE", 69980, 10, "2 UI, HUD, QoL", old_ts), ("Old Rug", 9101, 20, CAT3, old_ts),
            ("Nordic UI", 49881, 30, "2 UI, HUD, QoL", new_ts), ("Vanilla PBR AIO", 120000, 40, CAT3, new_ts)), 1)]
        self.catalog(ents)
        for rel, b in (("Old Rug/textures/clutter/rug01.dds", b"o"), ("QuickLoot EE/SKSE/Plugins/QuickLootEE.dll", b"MZ")): put(self.mo2 / "mods" / rel, b)
        put(self.ctx.profile_dir / "modlist.txt", "".join(f"+{e['name']}\n" for e in ents))
        mk = lambda m, n, s: {"modId": m, "name": n, "endorsements": 90000, "updatedAt": "2099-01-01", "summary": s}
        nb = {
            "quickloot": [mk(*r) for r in ((120075, "QuickLoot IE", "1.7.104 NG"), (99101, "QuickLoot Old 1.5.97", "1.5.97 only"),
                          (99102, "Dear Diary UI Overhaul", "UI"), (99103, "QuickLoot Bare NG", "CommonLibSSE-NG 1.6.1170+"),
                          (99104, "QuickLoot Negated", "Not yet compatible with 1.7.104"))],
            "rug": [mk(*r) for r in ((9201, "Better Rug 4K PBR", "PBR rug"), (9202, "Umbra - PBR", "rug CC"), (9203, "Potato Textures Rug", "fps"))],
        }
        mf = lambda fid, n, v="1.0", d="": [{"fileId": fid, "name": n, "version": v, "description": d, "category": "MAIN", "date": new_ts}]
        fb = {m: mf(*r) for m, r in ((120075, (1200750, "QuickLoot IE 1.7.104", "3.0")), (99101, (991010, "QL 1.5.97")),
              (99102, (991020, "Dear Diary")), (99103, (991030, "QL NG", "1.7.104")), (99104, (991040, "QL Neg", "1.0", "Broken on 1.7.104")),
              (9201, (92010, "Better Rug 4K PBR", "2.0")), (9202, (92020, "Umbra PBR")), (9203, (92030, "Potato Rug")))}
        cb = {1200750: ["SKSE/Plugins/QuickLootIE.dll"], 991010: ["SKSE/Plugins/QOld.dll"], 991020: ["interface/x.swf"],
              991030: ["SKSE/Plugins/QNg.dll"], 991040: ["SKSE/Plugins/QNeg.dll"],
              **dict.fromkeys((92010, 92020, 92030), ["textures/clutter/rug01.dds"])}
        qfn = lambda q, _v=None: {a: {"nodes": nb["quickloot"] if "quickloot" in b.casefold() else nb["rug"] if "rug" in b.casefold() else []}
                                  for a, b in __import__("re").findall(r"(s\d+):(mods\(.*?\}\s*\})", q)}
        run = lambda cfn=None, sp=slots_f: src.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=sp, query_fn=qfn,
            files_fn=lambda m: fb.get(m, []), contents_fn=cfn or (lambda _m, f: cb.get(f, [])), github_fn=lambda _r: {})
        with mock.patch.object(src, "_says", return_value=None):
            off, no_ov = run(), run(lambda _m, f: ["textures/other/unique.dds"] if f == 92010 else cb.get(f, []))
        op, op_p = off["plan"], off["peers"]
        with mock.patch.object(src, "_says", return_value="no"): vp = run()["plan"]
        import modops_size as msz
        for i in range(4): put(self.mo2 / f"mods/CityBig/textures/architecture/whiterun/w{i}.dds", b"x")
        named_f = put(self.base / "named.json", json.dumps({**src._slots_cfg(), "slots": [
            {"slot_id": "arch-rug", "category": CAT3, "nexus_category": "Models and Textures", "search_terms": ["rug"],
             "known_candidates": [{"id": "old-rug", "modid": 9101, "quality_tier": 1}]}]}))
        with mock.patch.object(src, "_says", return_value="yes"): n_id = run(sp=named_f)["plan"]["arch-rug"]["id"]
        self.assertEqual(("BLOCKED_UNVERIFIED_SOURCE", "nx-120075", "nx-9201", ["nx-9201"], ["nx-120075"], "KEEP_CURRENT",
                          "BLOCKED_UNVERIFIED_SOURCE", "KEEP_CURRENT", ["textures/interface/a.dds"] * 2, False, "nx-9201"), (
            op["stale-69980"]["decision"], op["stale-69980"]["id"], op["stale-9101"]["id"],
            [p["id"] for p in op_p.get("stale-9101", ())], [p["id"] for p in op_p.get("stale-69980", ())],
            no_ov["plan"]["stale-9101"]["decision"], vp["stale-69980"]["decision"], vp["stale-9101"]["decision"],
            [src._norm_asset(p) for p in ("textures/interface/a.dds", "Data/textures/interface/a.dds")],
            any(src._det_replacement_ok(n, "CityBig 4K", "whiterun", [p], {}, self.mo2, (), msz) for n, p in (
                ("CityBig", "textures/architecture/whiterun/other.dds"), ("../CityBig", "textures/architecture/whiterun/w0.dds"))), n_id))

    def test_pn6b_non_pbr_ordering_and_conflict_patch_exclusions(self):
        import modops_sort as ms
        pbr_r, mods = ms.quality_vfs_rank("Whiterun 4K PBR"), self.mo2 / "mods"
        for neg in ("Whiterun - Non-PBR 4K", "Landscape No PBR", "Clutter Without PBR", "Props Not PBR", "Rocks No-PBR",
                    "Non-True-PBR Whiterun", "Skyland (PBR-Free)", "Vanilla PBR AIO (PBR-Free)", "Vanaheimr Landscapes AIO - Non-PBR"):
            self.assertTrue(ms.quality_vfs_rank(neg) >= 3 and ms.quality_vfs_rank(neg) > pbr_r, neg)
        for n in ("Base", "Vanilla PBR AIO", "Whiterun - Non-PBR", "TruePBR Whiterun"): (mods / n).mkdir(parents=True)
        for r, b in (("Base/textures/base.dds", b"0"), ("Vanilla PBR AIO/textures/base.dds", b"1")): put(mods / r, b)
        places = {"Base": (0, ""), "Whiterun - Non-PBR": (0, ""), "Vanilla PBR AIO": (1, ""), "TruePBR Whiterun": (0, "")}
        flat = [m for _, r in ms.group_mods(mods, ["TruePBR Whiterun", "Whiterun - Non-PBR", "Vanilla PBR AIO", "Base"], set(), places) for m in r]
        mk_p = lambda m, n, ml=("Skyrim.esm",): put(mods / f"{m}/{n}", plugin_bytes([], masters=list(ml)))
        p_a, p_d, p_b, p_c = mk_p("A", "A.esp"), mk_p("LOD", "DynDOLOD.esm"), mk_p("B", "B.esp"), mk_p("C", "C.esp", ("Skyrim.esm", "DynDOLOD.esm"))
        fp = lambda o, v: cp.fingerprint(o, v, exclusions={"dyndolod.esm", "dyndolod.esp", "occlusion.esp"})
        v1 = {"a.esp": {"path": p_a}}
        v2, v3 = {**v1, "dyndolod.esm": {"path": p_d}}, {**v1, "b.esp": {"path": p_b}}
        fp_d1 = fp(["A.esp", "DynDOLOD.esm"], v2)
        p_d.write_bytes(plugin_bytes([], masters=["Skyrim.esm", "Update.esm"]))
        vc = {**v2, "c.esp": {"path": p_c}}
        fp_m1 = fp(["DynDOLOD.esm", "C.esp"], vc)
        p_d.write_bytes(plugin_bytes([], masters=["Skyrim.esm", "Update.esm", "Dawnguard.esm"]))
        self.assertTrue(flat.index("Whiterun - Non-PBR") < flat.index("Vanilla PBR AIO") < flat.index("TruePBR Whiterun")
                        and fp_d1 == fp(["A.esp", "DynDOLOD.esm"], v2) and fp(["A.esp"], v1) not in (fp_d1, fp(["A.esp", "B.esp"], v3))
                        and fp_m1 != fp(["DynDOLOD.esm", "C.esp"], vc))

    def test_pn6c_capacity_header_first_cgid_prune_and_install_output_o1(self):
        import modops_autogen as ag, modops_gui_run as gr, modops_stability as st
        prof, mods = self.ctx.profile_dir, self.mo2 / "mods"
        prof.mkdir(exist_ok=True)
        for rel, b in (("LightM/Light.esp", plugin_bytes([], masters=["Skyrim.esm"], flags=0x200)),
                       ("FullM/Full.esp", plugin_bytes([], masters=["Skyrim.esm"])), ("BadM/Corrupt.esp", b"TINY")): put(mods / rel, b)
        put(prof / "modlist.txt", "+LightM\n+FullM\n+BadM\n")
        put(prof / "plugins.txt", "*Light.esp\n*Corrupt.esp\n*Full.esp\n")
        scanned, real_scan = [], st.scan_formids
        with mock.patch.object(st, "scan_formids", side_effect=lambda p: (scanned.append(Path(p).name), real_scan(p))[1]): cap = st.capacity(self.ctx)
        put(self.mo2 / "ModOrganizer.exe", b"MZ")
        gdir, old_t = mods / "Grass Cache/Grass", time.time() - 3600
        os.utime(put(gdir / "tamrielx0y0.cgid", b"\x01\x02\x03\x04live"), (old_t, old_t))
        store, ts_ns = self.mo2 / "modops/grass-cgid-hashes.marshal", int(old_t * 1e9)
        s1, s2 = (str(gdir / "deleted.cgid"), 8, ts_ns, 1), (str(self.base / "gone/x.cgid"), 8, ts_ns, 2)
        put(store, marshal.dumps({s1: "aa" * 32, s2: "bb" * 32}))
        with mock.patch.dict(st._CGID_MEMO, {}, clear=True): got, saved = st._grass_files(gdir), marshal.loads(store.read_bytes())
        snap = lambda *_a, **_k: self.base / "snap"
        inst = lambda d, fp, r=lambda _s: None: gr.install_output(self.ctx, snap, r, d, "DynOut", schema="s", fingerprint=fp, move=True)
        def mkp(n, b, t=None):
            p = put((d := self.base / n) / "meshes/a.nif", b)
            if t: os.utime(p, (t, t))
            return d
        prod1 = mkp("p1", b"same-bytes", 1_700_000_000)
        inst(prod1, "f1")
        tgt_f = mods / "DynOut/meshes/a.nif"
        with mock.patch.object(gr.filecmp, "cmp", side_effect=AssertionError("unexpected byte cmp")): inst(mkp("p2", b"same-bytes"), "f2")
        mt1 = int(tgt_f.stat().st_mtime)
        os.utime(put(tgt_f, b"DIFF-bytes"), (1_750_000_000, 1_750_000_000))
        inst(mkp("p3", b"same-bytes", 1_760_000_000), "f3")
        mt2, prod4, prod5, rest, r_seen = int(tgt_f.stat().st_mtime), mkp("p4", b"pre"), mkp("p5", b"post"), [], []
        def fail_old(fn, exc):
            def wrap(*a, **k):
                if any(str(x).endswith(".modops-old") for x in a[:2]): raise exc
                return fn(*a, **k)
            return wrap
        with mock.patch.object(gr.os, "replace", side_effect=fail_old(gr.os.replace, PermissionError("locked"))), self.assertRaises(PermissionError):
            inst(prod4, "f4", rest.append)
        with mock.patch.object(gr.shutil, "rmtree", side_effect=fail_old(gr.shutil.rmtree, RuntimeError("post"))), self.assertRaises(RuntimeError):
            inst(prod5, "f5", lambda _s: r_seen.append((prod5 / "meshes/a.nif").is_file()))
        rec_j = json.dumps({"schema": "modops.lod-auto.v1", "input_fingerprint": "fp", "files": {}})
        for r, b in (("DynDOLOD Output/DynDOLOD.esm", plugin_bytes([])), *((f"{m}/.modops-autogen.json", rec_j) for m in (
                "TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output"))): put(mods / r, b)
        for r, b in (("modlist.txt", "+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n"), ("plugins.txt", ""),
                     ("modops-lod-auto.json", json.dumps({"status": "CURRENT", "input_fingerprint": "old"}))): put(prof / r, b)
        with mock.patch.multiple(ag, find_tool=lambda *_a, **_k: self.base / "t.exe", ensure_xlodgen=lambda _c: self.base / "x.exe",
                                 stage_standalone_tool=lambda _c, p: p, _tool_due=lambda *_a, **_k: ("own", ""),
                                 write_grass_options=lambda *_a: None, lod_chain_state=lambda *_a: {"complete": True, "missing": [], "present": []}), \
             mock.patch.object(ag.toolpins, "require", side_effect=lambda _k, p, **_: p):
            ag.autogen_lod(self.ctx, {"automation": {"enabled": True}}, ag.Hooks(launch=lambda *_a: None, uia=object()), snapshot=snap, restore=lambda _s: None)
        self.assertEqual((["Full.esp"], {"full": 1, "light": 1}, ["Corrupt.esp"], True, False, False, 1, True, [], 1_700_000_000, 1_760_000_000,
                          True, False, 1, [True], False, True), (
            scanned, cap["counts"], [x["plugin"] for x in cap["issues"]], "tamrielx0y0.cgid" in got, s1 in saved, s2 in saved, len(saved),
            prod1.is_dir(), list(prod1.iterdir()), mt1, mt2, (prod4 / "meshes/a.nif").is_file(), (prod4 / ".modops-autogen.json").exists(),
            len(rest), r_seen, (prod5 / ".modops-autogen.json").exists(), "DynDOLOD Output" in [r["mod"] for r in getattr(self.ctx, "_autogen_fresh", ())]))

    def test_pn6d_zero_payload_and_optional_plugin_exclusions(self):
        import modops_shared as sh, modops_sort as ms
        prof, mods, arc = self.ctx.profile_dir, self.mo2 / "mods", self.base / "doconly.zip"
        prof.mkdir(exist_ok=True)
        with zipfile.ZipFile(arc, "w") as z: z.writestr("readme.txt", "docs only")
        with self.assertRaisesRegex(modops.ModopsError, "NO_GAME_PAYLOAD"):
            modops.install_one(self.ctx, self.entry("EmptyPlug", kind="direct", fileid=7, archive=arc.name, plugins=["EmptyPlug.esp"]), arc)
        for nm, rel in (("EmptyPlug", "readme.txt"), ("TexPlug", "textures/a.dds")):
            put(mods / nm / rel, b"x")
            put(mods / nm / ".modops-install.json", json.dumps({"fileid": 7, "plugins": []}))
        rep = {r["name"]: r["status"] for r in modops.payload_report(self.ctx, [
            self.entry(n, fileid=7, plugins=[f"{n}.esp"]) for n in ("EmptyPlug", "TexPlug")])}
        ent = self.entry("OptMod", kind="nexus", plugins=["Main.esp"], exclude_files=["Optional.esp", "Shared.esp", "optional/Nested.esp"])
        self.assertEqual(({"EmptyPlug": "INCOMPLETE", "TexPlug": "COMPLETE"}, ["Optional.esp", "Shared.esp", "optional/Nested.esp"]),
                         (rep, modops.normalized_exclusions(ent)))
        for bad_ex in (["Main.esp"], ["Base.esm"], ["Light.esl"]):
            with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"): modops.normalized_exclusions({**ent, "exclude_files": bad_ex})
        for rel, b in (("OptMod/Main.esp", b"m"), ("OptMod/Optional.esp", b"o"), ("OptMod/Shared.esp", b"s"), ("OptMod/optional/Nested.esp", b"n"),
                       ("OptMod/.modops-install.json", json.dumps({"excluded": [], "plugins": ["Main.esp", "Optional.esp", "Shared.esp"]})),
                       ("ModB/Shared.esp", b"b")): put(mods / rel, b)
        put(prof / "modlist.txt", "+OptMod\n+ModB\n")
        (prof / "plugins.txt").write_bytes(b"*Main.esp\n*Optional.esp\n*Shared.esp\n*Nested.esp\n*Caf\xe9.esp\n")
        put(prof / "loadorder.txt", "Main.esp\nOptional.esp\nShared.esp\nNested.esp\n")
        modops.adjust_installed(self.ctx, [ent])
        raw_p = (prof / "plugins.txt").read_bytes()
        for rel, b in (("MasterMod/Req.esp", plugin_bytes([])), ("MasterMod/.modops-install.json", json.dumps({"excluded": [], "plugins": ["Req.esp"]})),
                       ("DepMod/Dep.esp", plugin_bytes([], masters=["Req.esp"]))): put(mods / rel, b)
        put(prof / "modlist.txt", "+MasterMod\n+DepMod\n")
        with self.assertRaisesRegex(modops.ModopsError, "EXCLUDE_MASTER_REFERENCED"):
            modops.adjust_installed(self.ctx, [self.entry("MasterMod", kind="nexus", plugins=[], exclude_files=["Req.esp"])])
        for bf, bb in ((0x40000, b"\x01\x02"), (0x40000, b"\x05\0\0\0" + __import__("zlib").compress(b"ab")),
                       (0, b"XXXX\x04\0\x01\0"), (0, b"XXXX\x04\0\x04\0\0\0")):
            with self.assertRaises(ValueError): ms._fields(b"WEAP", bf, bb, skip_xxxx=True)
        sh.qa_table("core")["download_hosts"].append("mutated.invalid")
        self.assertTrue((mods / "OptMod/Optional.esp.mohidden").is_file() and (mods / "OptMod/optional/Nested.esp.mohidden").is_file()
                        and (mods / "MasterMod/Req.esp").is_file() and b"Optional.esp" not in raw_p
                        and all(x in raw_p for x in (b"*Shared.esp", b"*Nested.esp", b"*Caf\xe9.esp"))
                        and "mutated.invalid" not in sh.qa_table("core")["download_hosts"])

    def test_pn6e_v1105_systemone_and_models_edge_cases(self):
        import modops_models as mm, modops_systemone as s1, run_parallel as rp
        fake_nodes = [("remote-s1", "http://10.0.0.5:9931", "m", False), ("nemotron-decision", mm.NEMOTRON_DECISION_URL, "m", False)]
        with mock.patch.object(s1, "_all_s1_nodes", return_value=fake_nodes):
            all_res, one_res, stop_r = s1.stop_decision_servers("all"), s1.stop_decision_server("remote-s1"), s1.stop_decision_servers("remote-s1")
        ldir, started, q_ab = self.base / "s1col", [], {"type": "choice", "criteria": {"a": "A", "b": "B"}}
        for fn, p in (("Start-Collide-CPU.ps1", 9931), ("Start-Clean-CPU.ps1", 9937)): put(ldir / fn, f"param([int]$Port = {p})\n")
        st_res = s1.start_decision_servers("all", env={}, launcher_roots=[ldir], port_probe=lambda p: str(p) in started,
                                           http_get=lambda _u: {"status": "ready"}, starter=lambda argv, _t: started.append(argv[-1]))
        with mock.patch.object(mm, "_port_open", return_value=False) as po:
            open_r = (s1._open_url("http://127.0.0.1"), s1._open_url("http://"))
            po.assert_called_once_with(80)
        calls, ext = [], [("p1", "http://127.0.0.1:9941/", "", None), *((f"p{i}", f"http://127.0.0.1:{9940 + i}", "", True) for i in (2, 3, 4))]
        f_dec = lambda *_a, **k: calls.append(k["prefer"]) or (
            {"ok": True, "model": "m4", "answers": {"q": {"choice": "a", "probabilities": {"a": 0.9, "b": 0.1}}}}
            if k["prefer"] == "p4" else {"ok": False, "answers": {}})
        with mock.patch.multiple(s1, _all_s1_nodes=lambda *a: ext, _OFF=set(), _open_url=lambda _u: True, decide=f_dec), \
             mock.patch.object(mm, "_http_json", return_value={"status": "ok", "model": "C:\\vlad\\qwen3-4b.gguf"}):
            votes = s1._votes({}, q_ab, self.base / "x.png", ("p1", "p2", "p3", "p4"))
        g_llama = lambda u: {"status": "ok"} if u.endswith("/health") else {"data": [{"id": "C:\\vlad\\gemma-3-4b.gguf"}]}
        ensured, dyn_n = [], [*[(i, u, m, i != "nemotron-decision") for i, u, m in mm._s1_nodes()], ("text-dyn", "http://127.0.0.1:9938", "m", False)]
        with mock.patch.multiple(s1, _all_s1_nodes=lambda *a: dyn_n, discover_systemone_nodes=lambda **k: [],
                                 ensure_decision_server=lambda t, **_: ensured.append(t) or {"ok": False, "reason": "DOWN"}), \
             mock.patch.object(mm, "_probe_ports", return_value={9932: False, 30003: False}):
            s1.decide({}, {"q": q_ab}, media=["img.png"], prefer="text-dyn")
        self.assertEqual((True, False, "NOT_LOCAL", False, "NOT_LOCAL", True, ["9937"], [443, 80, None, None, None], (False, False),
                          ["p2", "p3", "p4"], {"m4": ["a", 0.9]}, [False, False, False, True], True, [False, False, False], ["piccolo-vl"]), (
            all_res["ok"] and any(r["id"] == "remote-s1" and r.get("skipped") and r["reason"] == "NOT_LOCAL" for r in all_res["servers"]),
            one_res["ok"], one_res["reason"], stop_r["ok"], stop_r["servers"][0]["reason"], st_res["ok"], started,
            [mm._port(u) for u in ("https://example.invalid/api", "http://127.0.0.1", "http://127.0.0.1:0", "http://", "http://127.0.0.1:abc")],
            open_r, calls, votes, [mm._model_has_vision(m) for m in ("Gemma 3 1B", "gemma_3_1b", "gemma3:1b", "Gemma 3 4B")],
            s1._probe_vision("http://127.0.0.1:9955/", http_get=g_llama),
            [rp._is_stdlib_non_unittest(e, {a: (a, None)}) for e, a in (
                ("doctest.DocTestCase", "doctest"), ("test.support.B", "test"), ("importlib.import_module('x').B", "importlib"))], ensured))
        import modops_translate as tr
        u, _ = tr._usable_fill_dictionary(object(), {"Iron Sword": "鐵劍"})
        r0 = (u._cache_token is not None, tr._ci_lookup("IRON SWORD", u), tr._ci_lookup("No Match Here", u))
        u["Silver Bow"] = "銀弓"
        self.assertEqual((r0, u._cache_token, tr._ci_lookup("SILVER BOW", u)), ((True, "鐵劍", None), None, "銀弓"))


if __name__ == "__main__":
    unittest.main()
