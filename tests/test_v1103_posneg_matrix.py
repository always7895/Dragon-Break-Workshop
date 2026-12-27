"""v1103 Positive & Negative Regression Matrix (PN-1A..PN-3F + P0/P1/P2 speedup invariants)."""
from __future__ import annotations

import json, marshal, os, struct, sys, tempfile, time, unittest, zipfile, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from _helpers import plugin_bytes
from fixture import FakeMO2, ROOT, modops, put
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


def _write_png(path: Path, w: int, h: int, rgb_fn) -> Path:
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            rows.extend(rgb_fn(x, y))
    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
    path.write_bytes(raw)
    return path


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
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), \
             mock.patch.object(hl.os, "name", "nt"), \
             mock.patch.object(hl, "_tasklist_csv", return_value=listing), \
             mock.patch.object(hl, "run_hidden", return_value=mock.Mock(stdout=cim_out)), \
             mock.patch.object(hl, "terminate_tree") as term, \
             mock.patch.object(hl, "query_dxgi_vram_usage", return_value=(512 << 20, 32768 << 20)):
            stopped = hl.stop_llm_servers()
            marker = json.loads(hl.basalt_resume_path().read_text(encoding="utf-8"))
        # PID 303 (-ngl=0) spared; PID 404 (nemotron WITH -ngl 99 GPU!) killed alongside 101 & 202
        self.assertEqual([101, 202, 404], stopped)
        self.assertEqual([101, 202, 404], [c.args[0] for c in term.call_args_list])
        ports = {(e["id"], e.get("port")) for e in marker["engines"]}
        self.assertEqual({("basalt", None), ("llama-server", 8080), ("llama-server", 8081)}, ports)
        # Negative security: batch/shell injection, .bat, UNC, arbitrary exe all rejected
        for bad_cmd, stem in (
            ("cmd.exe /c basalt.exe", "cmd"),
            ("llama-server.exe --port 8080 & calc.exe", "llama-server"),
            ("llama-server.exe --port 8080 > out.txt", "llama-server"),
            ("llama-server.exe --port %PORT%", "llama-server"),
            ("vllm.bat --port 8000", "vllm"),
            ("llama-server.exe --type=renderer --port 8080", "llama-server"),
        ):
            self.assertIsNone(hl._parse_safe_cmdline(bad_cmd, stem), bad_cmd)
        fake_py = put(self.base / "bin" / "python.exe", b"MZ")
        with mock.patch.object(hl, "skyrim_live", return_value=False):
            for bad_eng in (
                {"id": "python", "kind": "cmdline", "argv": [str(fake_py), "-c", "pass"]},
                {"id": "llama-server", "kind": "cmdline", "argv": [r"\\attacker\share\llama-server.exe"]},
                {"id": "llama-server", "kind": "cmdline", "argv": [str(fake_llama), "&", "calc.exe"]},
            ):
                self.assertEqual("UNSAFE_ENGINE_EXE", hl._resume_cmdline_engine(bad_eng)["reason"], bad_eng)
        # guard_game_launch records YIELD_TO_GAME telemetry
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), \
             mock.patch.object(hl, "stop_llm_servers", return_value=[101, 202, 404]), \
             mock.patch.object(hl, "launch_floor", return_value=(16 << 30, 12000)), \
             mock.patch.object(hl, "free_ram_bytes", return_value=64 << 30), \
             mock.patch.object(hl, "free_vram_mib", return_value=30000):
            hl.guard_game_launch()
        # Negative: resume refused while Skyrim is live
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), mock.patch.object(hl, "skyrim_live", return_value=True):
            self.assertEqual("RESUME_GATED", hl.resume_llm_servers(env={})["reason"])
        # Positive: after Skyrim closes, resumes basalt + both llama-servers (HTTP 200 ready) and logs telemetry
        spawned, open_ports = [], set()
        def fake_spawn(argv):
            spawned.append(argv)
            if (p := hl._extract_port(argv)): open_ports.add(p)
            return mock.Mock(pid=9999)
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), \
             mock.patch.object(hl, "skyrim_live", return_value=False), \
             mock.patch.object(hl, "_tasklist_csv", return_value=""), \
             mock.patch.object(mm, "ensure_executor_server", return_value={"ok": True, "id": "basalt", "started": True}) as ens, \
             mock.patch.object(mm, "_spawn_detached", side_effect=fake_spawn), \
             mock.patch.object(mm, "_port_open", side_effect=lambda p: p in open_ports), \
             mock.patch.object(mm, "probe_local_models", return_value=["m1"]), \
             mock.patch.object(hl.time, "sleep"):
            res = hl.resume_llm_servers(env={}, timeout=10)
            marker_gone = not hl.basalt_resume_path().exists()
            events = json.loads(hl.vram_handoff_log_path().read_text(encoding="utf-8"))["events"]
        self.assertTrue(res["ok"])
        ens.assert_called_once()
        self.assertEqual(2, len(spawned))
        self.assertTrue(marker_gone)
        self.assertEqual(["YIELD_TO_GAME", "RESUME_AFTER_GAME"], [e["event"] for e in events])
        self.assertEqual(30000 - 512, events[0]["reclaimed_vram_mib"])

    def test_pn4b_pi_offline_all_jobs_vision_mode_text_and_warmup(self):
        import modops_models as mm, modops_vision as mv
        home = self.base / "pihome"
        agent = home / ".pi" / "agent"
        put(agent / "models.json", json.dumps({"providers": {"local-basalt": {
            "baseUrl": "http://127.0.0.1:8001/v1", "api": "openai-completions", "apiKey": "!steal",
            "models": [
                {"id": "text-only-70b", "input": ["text"], "reasoning": True},
                {"id": "mistral-5-nano-uncensored", "input": ["text", "image"], "reasoning": True,
                 "compat": {"supportsReasoningEffort": True, "thinkingFormat": "openai", "evil": "!cmd"},
                 "thinkingLevelMap": {"low": "low", "off": None, "bad": "!x"}},
            ],
        }}}))
        with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home)}):
            provs = mm._pi_providers()
            m1 = provs["local-basalt"]["models"][1]
            self.assertEqual({"supportsReasoningEffort": True, "thinkingFormat": "openai"}, m1["compat"])
            self.assertEqual({"low": "low", "off": None}, m1["thinkingLevelMap"])
            # _job_order()["vision"] picks image-capable model, skipping text-only-70b
            pi_row = {"name": "pi", "status": "AVAILABLE", "billing": "local", "supports_vision": True,
                      "models": ["local-basalt/text-only-70b", "local-basalt/mistral-5-nano-uncensored"]}
            vis_entries = mm._job_order({}, [pi_row])["vision"]
            pi_vis = next(x for x in vis_entries if x["backend"] == "pi")
            self.assertEqual("local-basalt/mistral-5-nano-uncensored", pi_vis["model"])
            self.assertLess([x["backend"] for x in vis_entries].index("pi"), [x["backend"] for x in vis_entries].index("none"))
        # pi vision switches --mode json -> --mode text, parses plain JSON, rejects error envelopes
        png = put(self.base / "shot.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 200)
        pi_exe = str(put(self.base / "pi.exe", b"MZ"))
        seen_args = []
        def fake_proc(args, **kw):
            seen_args.append(list(args))
            return {"status": "OK", "stdout": b'{"choice":"ok","confidence":0.97,"reason":"clear"}', "stderr": b""}
        with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home), "MODOPS_NO_MODEL_CONFIG": "1"}), \
             mock.patch.object(mm, "skyrim_live", return_value=False), \
             mock.patch.object(mm, "_resolve_cli_executable", return_value=pi_exe), \
             mock.patch.object(mm, "_process", side_effect=fake_proc):
            vr = mv._llm_result("pi", "local-basalt/mistral-5-nano-uncensored", png.read_bytes(), "image/png", "Q",
                                timeout=30, harness_config=mm._PI_HARNESS)
        self.assertTrue(vr["ok"])
        self.assertEqual("ok", vr["answer"]["choice"])
        self.assertEqual("text", seen_args[0][seen_args[0].index("--mode") + 1])
        # Negative: protocol error envelope raises ValueError instead of silent ok=True
        with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home), "MODOPS_NO_MODEL_CONFIG": "1"}), \
             mock.patch.object(mm, "skyrim_live", return_value=False), \
             mock.patch.object(mm, "_resolve_cli_executable", return_value=pi_exe), \
             mock.patch.object(mm, "_process", return_value={"status": "OK", "stdout": b'{"type":"error","message":"limit"}', "stderr": b""}):
            with self.assertRaises(ValueError):
                mv._llm_result("pi", "local-basalt/mistral-5-nano-uncensored", png.read_bytes(), "image/png", "Q",
                               timeout=30, harness_config=mm._PI_HARNESS)
        # ensure_executor_server(warmup=True): uses live served model ID, verifies choices, gates on skyrim_live
        posts = []
        with mock.patch.object(mm, "skyrim_live", return_value=False):
            r = mm.ensure_executor_server(
                "basalt", env={}, port_probe=lambda p: True,
                http_get=lambda u: {"data": [{"id": "served-model-v2"}]},
                http_post=lambda u, payload=None, timeout=5: posts.append((u, payload)) or {"choices": [{"text": "ok"}]},
                warmup=True, timeout=10,
            )
            r_err = mm.ensure_executor_server(
                "basalt", env={}, port_probe=lambda p: True,
                http_get=lambda u: {"data": [{"id": "served-model-v2"}]},
                http_post=lambda u, payload=None, timeout=5: {"error": "loading"},
                warmup=True, timeout=10,
            )
        self.assertEqual(
            (True, True, "served-model-v2", 1, None),
            (r["ok"], r.get("warmed"), posts[0][1]["model"], posts[0][1]["max_tokens"], r_err.get("warmed")),
        )
        with mock.patch.object(mm, "skyrim_live", return_value=True):
            r_live = mm.ensure_executor_server("basalt", env={}, launcher_roots=[self.base], port_probe=lambda p: False, timeout=0)
        self.assertIn(r_live["reason"], ("LAUNCHER_NOT_FOUND", "GPU_RESERVED_SKYRIM_LIVE"))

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
             mock.patch.object(s1, "_is_s1_pid", return_value=True), \
             mock.patch.object(s1, "terminate_tree", side_effect=stopped.append):
            no_force = s1.stop_decision_server("customguard-cpu", force=False, launcher_roots=[ldir])
            forced = s1.stop_decision_server("customguard-cpu", force=True, launcher_roots=[ldir])
        self.assertEqual(("NOT_OWNED", True, 8844, [8844]), (no_force["reason"], forced["stopped"], forced["pid"], stopped))
        # Negative: unexpected non-SystemOne process holding the port is refused instead of killed
        with mock.patch.object(s1, "run_hidden", return_value=mock.Mock(stdout=netstat_out)), \
             mock.patch.object(s1, "_is_s1_pid", return_value=False), \
             mock.patch.object(s1, "terminate_tree") as no_kill:
            refused = s1.stop_decision_server("customguard-cpu", force=True, launcher_roots=[ldir])
        self.assertEqual("UNEXPECTED_PROCESS", refused["reason"])
        no_kill.assert_not_called()
        # Negative: dynamic launcher cannot shadow built-in IDs, ignore comments (# Revision / # Runs alongside SystemOne)
        put(ldir / "Start-Basalt_.ps1", "param([int]$Port = 8099)\n")
        put(ldir / "Start-GpuRunner.ps1", "# Revision 2\n# Runs alongside SystemOne\nparam([int]$Port = 8011)\n")
        dyn = {x["id"]: x for x in mm.discover_launchers(roots=[ldir])}
        self.assertNotIn("basalt", dyn)
        self.assertEqual(("executor", False, False), (dyn["gpurunner"]["role"], dyn["gpurunner"]["cpu_only"], dyn["gpurunner"]["supports_vision"]))
        self.assertFalse(mm._model_has_vision("gemma-3-1b-it"))
        self.assertTrue(mm._model_has_vision("Llama 4 Scout"))
        # Multi-node fallback in _votes: if primary nemotron-decision is down, live extra System One node still answers
        def fake_decide(state, questions, *, prefer=None, **_):
            if prefer == "nemotron-decision": return {"ok": False, "reason": "LOCAL_CPU_SERVICE_DOWN", "answers": {}}
            if prefer == "systemone:9936":
                return {"ok": True, "model": "custom-guard-4b", "answers": {"q": {"choice": "yes", "probabilities": {"yes": 0.94, "no": 0.06}}}}
            return {"ok": False, "reason": "LOCAL_CPU_SERVICE_DOWN", "answers": {}}
        with mock.patch.dict(os.environ, {"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:9936", "MODOPS_NO_MODEL_CONFIG": "0"}), \
             mock.patch.object(mm, "discover_launchers", return_value=[]), \
             mock.patch.object(mm, "_port_open", side_effect=lambda p: p == 9936), \
             mock.patch.object(s1, "_OFF", set()), \
             mock.patch.object(s1, "decide", side_effect=fake_decide):
            votes = s1._votes({"x": 1}, {"type": "choice", "criteria": {"yes": "Y", "no": "N"}}, None, ("nemotron-decision", "piccolo-vl"))
        self.assertEqual({"custom-guard-4b": ["yes", 0.94]}, votes)


if __name__ == "__main__":
    unittest.main()
