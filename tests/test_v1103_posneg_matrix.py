from __future__ import annotations

import json, marshal, os, struct, sys, tempfile, time, unittest, zipfile, zlib
from pathlib import Path
from types import SimpleNamespace as _NS
from unittest import mock

from _helpers import plugin_bytes as _pb
from fixture import FakeMO2, ROOT, modops, put, write_png as _write_png, pm, pn, po, rbytes, rtxt, wjson, md, ae, af, ain, at
from fixture_ess import make_sse_save
import modops_add as add, modops_bashtags as bt, modops_catalog as cat, modops_conflict_patch as cp, modops_fastpath as fp
import modops_mcm as mcm, modops_owner_click as oc, modops_rules as rules, modops_saves as saves, modops_shared as shared
from modops_shared import hash_file, md5_and_sha256
import modops_size as size, modops_sources as src, modops_translate as tr, modops_uiqa as uiqa, modops_vfs_engine as vfs, modops_worldqa as wq
from test_smoke_compat import OLD_RUNTIME, RUNTIME, pe_dll

FREE_CC = ("ccBGSSSE001-Fish.esm", "ccBGSSSE025-AdvDSGS.esm", "ccBGSSSE037-Curios.esl", "ccQDRSSE001-SurvivalMode.esl")
CAT3 = "3 Textures: landscape, architecture, clutter"
_CAT_S = "modops.modlist-catalog.v1"
_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_n = lambda x: {"name": x} if isinstance(x, str) else x
_puts = lambda root, pairs: [put(root / r, b) for r, b in pairs]
_en = lambda *names: [{"name": n, "enabled": True} for n in names]
_scq = src.screen_candidate_quality


class Category1ScreeningMatrix(unittest.TestCase):

    def test_pn1a_paid_cc_orphans_free_cc_and_lookalikes(self):
        paid_m = (
            ("Creation Club Alternative Armors - Complex Material and PBR", 139065, "ccbgssse050-ba_daedric.esl"),
            ("Alternative Armors Reforged", 183915, "ccbgssse063-ba_ebony.esl"), ("Vigilant Enforcer Reforged", 187133, "ccmtysse002-ve.esl"),
            ("Civil War Champions Reforged", 185524, "ccffbsse001-imperialdragon.esl"), ("CC Horse Armor PBR and CM", 185326, "ccbgssse011-hrsarmrelvn.esl"),
            ("Ghosts of the Tribunal PBR", 170506, "ccasvsse001-almsivi.esm"), ("Chrysamere - PBR", 175824, "ccbgssse007-chrysamere.esl"),
            ("Umbra - PBR and CM", 179779, "ccbgssse016-umbra.esm"), ("Divine Crusader Reforged", 192592, "ccmtysse001-knightsofthenine.esl"),
            ("Nordic Jewelry - PBR and CM", 179715, "ccedhsse001-norjewel.esl"), ("Lord's Mail PBR and CM", 184219, "ccbgssse021-lordsmail.esl"),
            ("Sunder and Wraithguard PBR", 169212, "ccbgssse008-wraithguard.esl"),
            ("Carriage Service for Goldenhills Plantation", 65185, "ccvsvsse004-beafarmer.esl"),
            ("CC Farming - Tweaks Enhancements and Quest Expansion", 69029, "ccvsvsse004-beafarmer.esl"),
            ("Creation Club Backpacks for NPCs", 52565, "ccfsvsse001-backpacks.esl"), ("Fearsome Fists - Overhaul", 59989, "cccbhsse001-gaunt.esl"),
            ("The Gray Cowl Returns - Tweaks", 67439, "ccbgssse020-graycowl.esl"), ("Nix-Hound Retexture", 22480, "ccbgssse035-petnhound.esl"),
            ("Expanded Crossbow Pack Craftable", 30529, "ccffbsse002-crossbowpack.esl"), ("CC Bone Colossus Skeleton Fix", 63167, "ccvsvsse003-necroarts.esl"),
            ("Shadowfoot Sanctum - Tweaks", None, "cceejsse003-hollow.esl"), ("Pets of Skyrim - Overhaul", None, "ccvsvsse002-pets.esl"),
            ("The Cause - Reduced Cut", 66676, "ccbgssse067-daedinv.esm"), ("There Is No (CC) Umbra", 69553, "ccbgssse016-umbra.esm"),
            ("Creation Club Integration - Armours", 29020, "ccbgssse050-ba_daedric.esl"),
        )
        paid_cases = [({"name": nm, **({"modid": m} if m else {})}, cc) for nm, m, cc in paid_m] + [
            ({"name": "Steel Plate PBR", "file_paths": ["meshes/creationclub/bgssse063/cuirass.nif"]}, "ccbgssse063-ba_ebony.esl")]
        for cand, req_cc in paid_cases:
            with self.subTest(name=cand["name"]):
                ae(("ORPHAN_CC_CONTENT", "ORPHAN_CC_CONTENT", None, None), (
                    _scq(cand, [], game_data_plugins=FREE_CC), _scq(cand, [], installed_cc=FREE_CC),
                    _scq(cand, [], game_data_plugins=(*FREE_CC, req_cc)), _scq(cand, [], installed_cc=(*FREE_CC, req_cc))))
        for ok_c in (
            "Creation Club (Rare Curios) - Poison Apple texture swap fix", "Fishing PBR", "Saints and Seducers PBR", "Survival Mode Improved",
            {"name": "Survival Shrines - No Costs", "file_name": "Creation Club - Survival Shrines - No Costs"}, "No More Creation Club News",
            "There is No Umbra - Chapter III", "VIGILANT SE", "VIGILANT(missing lines) - ElevenLabs Voiced",
            "3D Dwemer Sun - Subterranean Object SMIMed - Blackreach - Forgotten Seasons - Myrwatch 0.3.1",
            "See Through Portals and Oblivion Gates - Myrwatch - The Cause - Base Object Swapper",
            {"name": "Staff of Sheogorath (Fully Voiced)", "modid": 16873}, {"name": "Lord's Mail - Armor and Quest", "modid": 22816},
            {"name": "Torches Ignite Oil", "file_name": "Torches Ignite Oil - Shock Edition Arcane Archer Pack Compatibility"},
            {"name": "There is No Umbra - Usable Bittercup", "modid": 128866},
        ):
            ae(None, _scq(_n(ok_c), [], game_data_plugins=FREE_CC), ok_c)

    def test_pn1b_overhaul_and_resource_addons_pos_neg(self):
        base = _en("Campsite", "Nature of the Wild Lands", "Embers XD")
        pairs = (
            ({"name": "ColdSun's Frea - A Visions NPC Replacer", "modid": 134320}, "ColdSun's Visions - Asset Pack"),
            ("FuzzBeed's Resource Addon", "FuzzBeed's Resource Repository"),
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
            ("LOTD PBR Odds and Ends", "Legacy of the Dragonborn SSE"), ("Beyond Skyrim - Bruma PBR", "Beyond Skyrim - Bruma SE"),
            ("Bijin Family - Salt and Wind Textures SE", "Bijin AIO"), ("RS Children - Salt and Wind", "RS Children Overhaul"),
        )
        for cand, bn in pairs:
            c = _n(cand)
            with self.subTest(addon=c["name"]):
                ae(("ORPHAN_PATCH", None), (_scq(c, base, texture_tier="4K"), _scq(c, [*base, *_en(bn)], texture_tier="4K")))
        for adv in (
            {"name": "(NEW) Thogra gra-Mugur - Orc Follower and Quest", "summary": "Features ColdSun high-poly visuals"},
            "Cozy Campfires", "Bijin Skin CBBE 4K", "LOTD Friendly Dungeon", "Legacy of the Dragonborn SSE", "Beyond Skyrim - Bruma SE",
            "RS Children Overhaul", "Bijin Warmaidens SE", "Relationship Dialogue Overhaul - RDO SE",
            {"name": "Durnehviir Enigma -Undying Voice Remake-", "file_name": "Durnehviir Enigma -Undeath- (Full Release)"},
            {"name": "Campfire Fixes - BOS", "modid": 145209}, {"name": "Light a Campfire with Magic", "modid": 132094},
            {"name": "Skunk's xVASynth Cleanup for Fishing - Voiced Narrative", "modid": 74351},
        ):
            ae(None, _scq(_n(adv), base, texture_tier="4K"), adv)
        coin = {"name": "C.O.I.N. - Smelting add-on for your COINS 3", "requires": ["C.O.I.N. - Coins of Interesting Nature 3.5.3"]}
        ae((None, None, "ORPHAN_PATCH", "NON_MOD"), (
            _scq({"name": "Glenmoril Unslaad and the unvoiced parts of Vigilant xVASynth Voiced", "modid": 65959}, [*base, *_en("Unslaad SE")], texture_tier="4K"),
            _scq(coin, [*base, *_en("C.O.I.N. - Coins of Interesting Nature 3.5.3")], texture_tier="4K"),
            _scq(coin, base, texture_tier="4K"), _scq({"name": "xVASynth 3"}, base),
        ))

    def test_pn1c_visual_downgrade_radial_blur_and_pbr_props(self):
        pbr = [{"name": "Vanilla PBR AIO 1.33.1", "enabled": True, "category": CAT3}]
        for nm in ("No more Radial Blur - Performance optimization", "Remove Radial Blur", "Moar FPS", "Paramount - FPS Galore for Newrim",
                   "Remove Underwater Grass", "Riften City Grass Remover - FPS fix", "Remove Dust Fog Smoke Mist Glow", "Street Cleaning - City FPS Helper"):
            ae(("VISUAL_DOWNGRADE", "VISUAL_DOWNGRADE", None), (
                _scq({"name": nm}, pbr, texture_tier="4K"), _scq({"name": nm}, [], texture_tier="4K", has_pbr_stack=False),
                _scq({"name": nm}, [], texture_tier="1K", has_pbr_stack=False)), nm)
        for ok_c in ("Solitude City Gate Remake 4K", "Whiterun Stone Bench 4K", "Windhelm Brazier Overhaul 4K", "Markarth Stone Bridge 4K",
                     {"name": "Vanaheimr - Mines and Caves - Complex Material - PBR", "file_name": "Vanaheimr - Mines and Caves - PBR - 4k"},
                     {"name": "Realistic PBR Footprints", "modid": 140780}):
            ae(None, _scq({**_n(ok_c), "category": CAT3}, pbr, texture_tier="4K"), ok_c)
        for nm in ("Riton Solitude", "Ancient AF Windhelm", "Pfuscher's mods - AIO"):
            ae(None, _scq({"name": nm, "category": CAT3}, [], has_pbr_stack=False), nm)

    def test_pn1d_stack_conflicts_flora_bard_hud_lighting_music_and_dmco(self):
        stack = _en("Freak's Floral Fields 3.2.3", "Nature of the Wild Lands 3.14", "Skyrim's Got Talent - Improve As a Bard",
                    "NORDIC UI - Interface Overhaul", "TrueHUD - HUD Additions", "Lux", "Lux Via",
                    "Music Type Distributor", "BFCO - Attack Behavior Framework")
        stk_c = ("Seasonal Landscapes", "Cathedral Landscapes", "Northern Grass SE", "Origins Of Forest - 3D Forest Grass",
                 "Verdant - A Skyrim Grass Plugin", "QW's Grass Patch - Veydosebrom Regions - Folkvangr - Cathedral",
                 "Happy Little Trees", "Traverse the Ulvenwald - 3.3 - Trees and Forests of Skyrim", "Become a Bard",
                 "Lanterns of Skyrim SE", "Medieval Lanterns of Skyrim", "Tamriel Master Lights", "Relighting Skyrim SE",
                 "Luminosity Lighting Overhaul - The Cathedral Concept")
        ui_c = ("Immersive HUD - iHUD Special Edition", "Less Intrusive HUD II SE - AE", "B.O.O.B.I.E.S (aka Immersive Icons)")
        for nm, want in (*((n, "STACK_CONFLICT") for n in stk_c), *((n, "UI_CONFLICT") for n in ui_c)):
            ae((want, None), (_scq({"name": nm}, stack), _scq({"name": nm}, [], has_pbr_stack=False)), nm)
        for nm in ("Turn of the Seasons", "Shrubs of Snow - Seasons of Skyrim SKSE", "BA Bard Songs",
                   "Super Simple Playable Instruments", "Yggdrasil - World Tree Redux", "Some Quest - Chapter II"):
            ae(None, _scq({"name": nm, "plugins": ["Ok.esp"]}, stack), nm)
        for mus_nm, esp in (("Immersive Music", "Immersive Music.esp"), ("Yggdrasil Music and SoundFX", "Yggdrasil Music.esp"),
                            ("Chapter II - Jeremy Soule Inspired Music v4 ESL", "Chapter II - Soundtrack mod by Dreyma Music.esp"),
                            ("Personalized Music - Skyrim Special Edition", "Personalized Music.esp"),
                            ("Fantasy Soundtrack Project SE", "Fantasy Soundtrack Project.esp"), ("Nyghtfall - Dark Fantasy Music", "NyghtfallMM.esp")):
            ae("STACK_CONFLICT", _scq({"name": mus_nm, "plugins": [esp]}, stack), mus_nm)
        mtd_s = [*stack, {"name": "Soule-like Music - Vanilla Plus Music Type Distributor 1.0", "enabled": True,
                          "plugins": ["Chapter II - Soundtrack mod by Dreyma Music.esp"]}]
        ae((None, None, None, "INCOMPATIBLE_ANIMATION", None, None), (
            _scq({"name": "Chapter II - Jeremy Soule Inspired Music v4 ESL", "plugins": ["Chapter II - Soundtrack mod by Dreyma Music.esp"]}, mtd_s),
            _scq({"name": "Immersive Music", "file_paths": ["Music/explore/a.xwm"]}, stack),
            _scq({"name": "Immersive Music - MTD", "file_paths": ["SKSE/Plugins/MusicTypeDistributor/im.json", "Immersive Music.esp"]}, stack),
            _scq({"name": "Dodge Pack (DMCO | BFCO)", "file_name": "Dodge Pack DMCO"}, stack),
            _scq({"name": "Dodge Pack (DMCO | BFCO)", "file_name": "Dodge Pack - BFCO Version"}, stack),
            _scq({"name": "Dodge Pack (DMCO | BFCO)", "file_name": "Dodge Pack OAR"}, stack),
        ))

    def test_pn1e_pre17_dll_screening_and_dlls_run_pe_headers(self):
        dl = lambda p: {"dll_paths": [f"SKSE/Plugins/{p}"]}
        for cand in (
            {"name": "Dragon War", "modid": 51310, **dl("DragonWar.dll")}, {"name": "Fourth Era Spell-Crafting", "modid": 157287, **dl("EM03SpellCrafting.dll")},
            {"name": "Campfire", "modid": 667, "file_version": "1.12.1SEVR", **dl("StorageUtil.dll")},
            {"name": "Loki's Wade In Water", "modid": 42854, "file_name": "1.5.97", **dl("loki_WadeInWater.dll")},
            {"name": "YASTM", "modid": 56144, "file_name": "YASTM VR (FOMOD)", "dlls": True},
            {"name": "Follower Parkour Plus", "modid": 186033, "file_name": "FollowerParkour VR", "dlls": True},
            {"name": "Regular Quicksave for System Menu for 1.6.1170", "modid": 131701, "dlls": True},
            {"name": "SMP Wind", "modid": 76776, "file_name": "SMP Wind 1170", "dlls": True},
        ):
            ae("INCOMPATIBLE_DLL_RUNTIME", _scq(cand, []), cand["name"])
        for cand in (
            {"name": "Honed Metal", "modid": 61015, "dll_paths": ["HM/Plugins/SE_1.5.97/HonedMetal.dll", "HM/Plugins/AE_1.7.104/Data/SKSE/Plugins/HonedMetal.dll"]},
            {"name": "Hit Where You Aim - Crosshair Accuracy Fix for Arrows and Spells", "modid": 193960,
             "file_version": "1.5.2", "summary": "Fixes crosshair aim for arrows", **dl("HitWhereYouAim.dll")},
            {"name": "Comprehensive Attack Rate Patch - SKSE 1.1.5.1", "modid": 89042, "file_version": "1.1.5.1", **dl("AttackRate.dll")},
            {"name": "Console Plus Plus 1.5.1 1.7.99+", **dl("ConsolePlusPlus.dll")},
            {"name": "Widescreen Scale Removed 1.1.0", "modid": 136793, "summary": "Removes scaling from game version 1.6.1130 onward", **dl("WSR.dll")},
            {"name": "Behavior Data Injector Universal Support 0.13.0.4 AE1170", "modid": 78159, "file_version": "v0.13.0.4", **dl("BehaviorDataInjector.dll")},
            {"name": "Open Animation Replacer - RaySense", "modid": 175498, "file_version": "1.7.104", **dl("RaySense.dll")},
            {"name": "Perfectly Valid Wards", "modid": 153401, "file_version": "1.7.104", **dl("Wards.dll")},
            {"name": "Archery Locational Damage", "modid": 63863, "file_name": "1.6.1170 - 1.7.104", **dl("ALD.dll")},
        ):
            ae(None, _scq(cand, []), cand["name"])
        with tempfile.TemporaryDirectory(prefix="pn1e-dlls-") as td:
            base, ctx = Path(td), _NS(seven_zip=None)
            bad_z, good_z = base / "bad.zip", base / "honed_metal.zip"
            with zipfile.ZipFile(bad_z, "w") as zf:
                for p, n in (("SKSE/Plugins/DragonWar.dll", "DragonWar"), ("SKSE/Plugins/EM03SpellCrafting.dll", "EM03SpellCrafting")):
                    zf.writestr(p, pe_dll(runtimes=(OLD_RUNTIME,), name=n))
            with zipfile.ZipFile(good_z, "w") as zf:
                for p, rt in (("HM/Plugins/SE_1.5.97/SKSE/Plugins/HonedMetal.dll", OLD_RUNTIME), ("HM/Plugins/AE_1.7.104/SKSE/Plugins/HonedMetal.dll", RUNTIME)):
                    zf.writestr(p, pe_dll(runtimes=(rt,), name="HonedMetal"))
            ae((False, True), (add.dlls_run(ctx, bad_z), add.dlls_run(ctx, good_z)))


class Category2PipelineOrderingMatrix(FakeMO2, unittest.TestCase):

    def _cand(self, name, **kw):
        return _D("name kind modid fileid version file_name file_version plugins light category requires cht runtime_evidence why sources archive",
                  name, "nexus", kw.pop("modid", 90001), kw.pop("fileid", 900010), "1.0", f"{name}.7z", "1.0", [], None,
                  "9 Quests, new lands, dungeons, followers", [], None, "1.7.104", "regression test",
                  ["https://www.nexusmods.com/skyrimspecialedition/mods/1"], "") | kw

    def test_pn2a_arc_modid_and_stalled_downloads(self):
        dl = self.ctx.downloads
        for nm, want in (
            ("Honed Metal 61015 1.27 2026-10-01T01-54Z token.7z", "61015"), ("Honed Metal 61015 1 27 2026-10-01T01-54Z token.7z", "61015"),
            ("Cool Mod 61015 1.0 RC 2 Hotfix 2026-12-27T01-54Z tok.7z", "61015"), ("Cool Mod 61015 1.0 Beta 2026-12-27T01-54Z tok.7z", "61015"),
            ("Small Mod 9 1.0 2026-11-05T01-54Z tok.7z", "9"), ("Version 2 Mod 61015 1.0 2026-10-01T01-54Z tok.7z", "61015"),
            ("Honed Metal-61015-1-27-1727747640.7z", "61015"), ("DAC0DA-134405-v1-1-0b-1730000000.7z", "134405"),
        ):
            ae(want, modops._arc_modid(dl / nm), nm)
        override = put(dl / "random_mod.zip", b"z")
        put(dl / "random_mod.zip.meta", "[General]\nmodID=61015\n")
        ae("61015", modops._arc_modid(override))
        for nm in ("Plain 2026-10-01T01-54Z archive.7z", "Mod 01234 1.0 2026-10-01T01-54Z tok.7z", "My Backup 2026.7z", "no_meta.zip",
                   "Personal Report 1040 Final 2026-04-15T09-00.pdf.part", "Personal Report 1040 Final 2026-04-15T09-00.pdf",
                   "report-1040-2026.pdf.crdownload", "report-1040-2026.pdf"):
            ae(None, modops._arc_modid(dl / nm), nm)
        old_t = time.time() - modops.PARTIAL_STALE_SECONDS - 120
        for nm in ("Honed Metal 61015 1.27 2026-10-01T01-54Z token.7z", "Honed Metal-61015-1-27-1727747640.7z", "Plain 2026-10-01T01-54Z archive.7z"):
            for p in (put(dl / nm, b"part"), put(dl / (nm + ".aria2"), b"ctrl")): os.utime(p, (old_t, old_t))
        ae(["Honed Metal 61015 1.27 2026-10-01T01-54Z token.7z", "Honed Metal-61015-1-27-1727747640.7z"],
           sorted(p.name for p in modops.stalled_downloads(self.ctx, set(), {61015, 10})))

    def test_pn2b_dac0da_english_translation_order_and_foreign_page(self):
        tag = {"tags": [{"name": "Translation"}]}
        at(not add.foreign_page({**tag, "name": "DAC0DA - English Translation", "summary": "Translation"})
           and add.foreign_page({**tag, "name": "DAC0DA - Spanish Translation", "summary": "Spanish translation"}))
        base_e = self._cand("DAc0da", modid=134405, fileid=1344050, plugins=["DAc0da.esm"], light=False)
        en_bad = self._cand("DAC0DA - English Translation", modid=135682, fileid=1356820, plugins=["DAc0da.esm"], light=False)
        cat_doc = {"schema": _CAT_S, "entries": [base_e]}
        with self.assertRaises(modops.ModopsError): modops.grow_plan(cat_doc, {"entries": [en_bad]})
        en_ok = {**en_bad, "requires": ["DAc0da"], "patch_for": ["DAc0da"]}
        grown, _a, _u, bud = modops.grow_plan(cat_doc, {"entries": [en_ok]})
        ae(len(modops.BASE_MASTERS) + 1, bud["full"])
        for pair in ([en_ok, base_e], [base_e, en_ok]):
            o = modops.sort_mods(pair)
            at(o.index("DAC0DA - English Translation") < o.index("DAc0da"))
        self.catalog(grown["entries"])
        put(self.ctx.game / "Data/Skyrim.esm", _pb([]))
        for nm in ("DAc0da", "DAC0DA - English Translation"): put(self.mp(nm) / "DAc0da.esm", _pb([], masters=["Skyrim.esm"]))
        md(self.ctx.profile_dir)
        for lang in ("en", "zh"):
            self.ctx.lang = lang
            read = modops.read_catalogue(self.ctx)
            modops.write_profile(self.ctx, read)
            ae(({"DAc0da", "DAC0DA - English Translation"}, 1, 1),
               ({e["name"] for e in read}, rtxt(self.pf("plugins.txt")).count("*DAc0da.esm"), rtxt(self.pf("loadorder.txt")).count("DAc0da.esm")))

    def test_pn2c_retire_superseded_exact_name_and_tier_monotonicity(self):
        sent = self.entry("Sentinel - An Equipment Overhaul", modid=100985, plugins=["Sentinel.esp"])
        ia = self.entry("Immersive Armors 8.1", modid=3479, plugins=["Hothtrooper44_ArmorCompilation.esp"], superseded_by=["Sentinel - An Equipment Overhaul"])
        ia_dep = self.entry("IA Dependent Patch", modid=99911, requires=["Immersive Armors 8.1"])
        ich_ia = self.entry("Improved Closedfaced Helmets Patches - Immersive Armors Patch 2", modid=12405, superseded_by=["Sentinel - An Equipment Overhaul"])
        ich_u = self.entry("Improved Closedfaced Helmets Patches - USSEP patch 2", modid=12405)
        self.catalog([sent, ia, ia_dep, ich_ia, ich_u])
        put(self.ctx.game / "Data/Skyrim.esm", _pb([]))
        rows_i = (("Sentinel - An Equipment Overhaul", "Sentinel.esp", "sent.7z"), ("Immersive Armors 8.1", "Hothtrooper44_ArmorCompilation.esp", "ia81.7z"),
                  ("IA Dependent Patch", "IADep.esp", "iadep.7z"),
                  ("Improved Closedfaced Helmets Patches - Immersive Armors Patch 2", "ICH-IA.esp", "ich-ia.7z"),
                  ("Improved Closedfaced Helmets Patches - USSEP patch 2", "ICH-USSEP.esp", "ich-ussep.7z"))
        for nm, plg, arc in rows_i:
            put(self.mp(nm) / plg, _pb([], masters=["Skyrim.esm"]))
            wjson(self.mp(nm) / ".modops-install.json", {"name": nm, "archive": arc})
            put(self.ctx.downloads / arc, b"archive-bytes")
        md(self.ctx.profile_dir)
        modops.write_text(self.pf("modlist.txt"), "".join(f"+{r[0]}\n" for r in rows_i))
        modops.write_text(self.pf("plugins.txt"), "".join(f"*{r[1]}\n" for r in rows_i))
        ess_p = put(self.pf("saves/Save1.ess"), make_sse_save(full=["Skyrim.esm", "Hothtrooper44_ArmorCompilation.esp"]))
        if hasattr(self.ctx, "_playthrough"): delattr(self.ctx, "_playthrough")
        elive = modops.read_catalogue(self.ctx)
        ks = {e["name"] for e in modops.retire_superseded(self.ctx, elive)}
        at("Immersive Armors 8.1" in ks and "IA Dependent Patch" in ks and "Improved Closedfaced Helmets Patches - Immersive Armors Patch 2" not in ks)
        ess_p.unlink()
        if hasattr(self.ctx, "_playthrough"): delattr(self.ctx, "_playthrough")
        held_ia = [{**e, "save_held": True} if e["name"] == "Immersive Armors 8.1" else e for e in elive]
        ain("Immersive Armors 8.1", {e["name"] for e in modops.retire_superseded(self.ctx, held_ia)})
        entries = modops.read_catalogue(self.ctx)
        ship_f = put(self.base / "fake_root/config/modlist-catalog.json", rbytes(self.ctx.catalogue))
        before_s, orig_c = rbytes(ship_f), self.ctx.catalogue
        with pn(modops, "ROOT", self.base / "fake_root"):
            self.ctx.catalogue = ship_f
            modops.retire_superseded(self.ctx, entries)
        self.ctx.catalogue = orig_c
        self.ctx._selected_catalogue_hash = hash_file(orig_c)
        kept = modops.retire_superseded(self.ctx, entries)
        h_kept = hash_file(orig_c)
        bad_d = self.mp("BadMeta")
        put(bad_d / ".modops-install.json", "[]")
        modops.write_text(self.pf("modlist.txt"), "+Sentinel - An Equipment Overhaul\n+Immersive Armors 8.1\n")
        victims = [p.name for p in vfs.retired_owned_mod_victims(self.ctx, kept)]
        modops.write_text(self.pf("modlist.txt"), "+Sentinel - An Equipment Overhaul\n")
        rec = size.reclaim_retired_mods(self.ctx, ["Immersive Armors 8.1"], dry_run=True)
        rsc = self._cand("RS Children Overhaul", modid=2650, fileid=26500, tier=4000, plugins=["RSkyrimChildren.esm"], light=False)
        rsc_p = self._cand("RS Children Overhaul - Patch Compendium - Shiny hair texture fix", modid=2651, fileid=26510,
                           tier=2000, requires=["RS Children Overhaul"], category="6 NPC and creature appearance, AI, behaviour")
        rd2000 = size.tier_expansion_readiness({"schema": _CAT_S, "entries": [rsc, rsc_p]}, 2000)
        self.catalog([rsc, rsc_p])
        self.ctx.size = 2000
        hoisted, *_ = modops.grow_plan({"schema": _CAT_S, "entries": [rsc]}, {"entries": [rsc_p]})
        ae((before_s, {"Sentinel - An Equipment Overhaul", "Improved Closedfaced Helmets Patches - USSEP patch 2"},
            self.ctx._selected_catalogue_hash, "", str(self.ctx.downloads / "ia81.7z"), [], 4000), (
            rbytes(ship_f), {e["name"] for e in kept}, h_kept, size._meta_archive(bad_d),
            rec["candidates"][0]["archive"], [e["name"] for e in modops.read_catalogue(self.ctx)],
            next(e["tier"] for e in hoisted["entries"] if e["name"] == rsc_p["name"])))
        at("Immersive Armors 8.1" in victims and "Improved Closedfaced Helmets Patches - USSEP patch 2" not in victims and rd2000["missing_dependencies"])

    def test_pn2d_grow_plan_measured_headers_fomod_and_own_list_rebase(self):
        fb = _pb([], masters=["Skyrim.esm"])
        eb = fb[:8] + struct.pack("<I", 0x200) + fb[12:]
        base_r = []
        for i in range(240):
            nm, plg = f"LightMod{i:03d}", f"Light{i:03d}.esp"
            put(self.mp(nm) / plg, eb)
            base_r.append(self.entry(nm, plugins=[plg], light=None))
        self.catalog(base_r)
        cand = self._cand("FomodCore", modid=88881, fileid=888810, plugins=["Core.esp"], light=False,
                          archive_plugin_inventory=[f"Opt{i}.esp" for i in range(12)] + ["Core.esp"])
        doc = {"schema": _CAT_S, "entries": base_r}
        _, _, _, bud = modops.grow_plan(doc, {"entries": [cand]}, ctx=self.ctx)
        ae((len(modops.BASE_MASTERS) + 1, 240, 240), (bud["full"], bud["light"], bud["measured"]))
        with self.assertRaises(modops.ModopsError): modops.grow_plan(doc, {"entries": [cand]}, ctx=None)
        for i in range(240): put(self.mp(f"LightMod{i:03d}") / f"Light{i:03d}.esp", fb)
        with self.assertRaises(modops.ModopsError): modops.grow_plan(doc, {"entries": [cand]}, ctx=self.ctx)
        bm = _D("assumed unreadable safe_esl_candidates errors", 0, 0, 0, [])
        for bad_m in ({**bm, "full": 245, "light": 0, "measured": 245, "projected_full": 245, "projected_light": 0},
                      {**bm, "full": 10, "light": 3801, "measured": 3811, "projected_full": 10, "projected_light": 3801}):
            with self.assertRaises(modops.ModopsError): modops.grow_plan({"schema": _CAT_S, "entries": []}, {"entries": [cand]}, measured=bad_m)
        put(self.mo2 / "ModOrganizer.exe", b"x")
        repo, settings = self.base / "shipped.json", {"mo2_root": str(self.mo2)}
        gh_r = lambda tag, sha: {k: v for k, v in self.entry("M_gh", kind="github", repo="org/mod", tag=tag, sha256=sha, priority=2).items() if v is not None}
        mk_s = lambda m2, gh, ret, extra=(): {"schema": _CAT_S, "entries": [
            self.entry("M1", modid=1, fileid=10, priority=0, why="s1-why"), self.entry("M2", modid=2, priority=1, **m2),
            gh_r(*gh), self.entry("M_retire", modid=4, fileid=40, priority=3, enabled=ret),
            self.entry("M_del", modid=5, fileid=50, priority=4), self.entry("M_down", modid=6, fileid=60, priority=5), *extra]}
        modops.write_catalogue(repo, mk_s({"fileid": 20, "tier": 1000}, ("v1.0", "aa" * 32), True))
        with pn(cat, "REPO", repo.resolve()):
            lp = cat.own_list(repo, self.mo2, settings)
            at(lp.with_name(cat.BASE).is_file())
            ld = modops.load_json(lp)
            ld["entries"][0]["why"] = "owner-local-note"
            ld["entries"] = [e for e in ld["entries"] if e["name"] != "M_del"]
            for e in ld["entries"]:
                if e["name"] == "M_down": e["fileid"] = 0
            ld["entries"].append(self.entry("LocalOnlyMod", modid=999, fileid=9990, priority=9))
            put(lp, modops.catalogue_bytes(ld))
            modops.write_catalogue(repo, mk_s({"fileid": 25, "tier": 1500}, ("v2.0", "bb" * 32), False, (self.entry("M3", modid=3, fileid=30, priority=6),)))
            out_p = cat.own_list(repo, self.mo2, settings)
            res = {e["name"]: e for e in modops.load_json(out_p)["entries"]}
            ch_r = modops.load_json(out_p.with_name(cat.CHANGES))["changes"]["rows"]
            ae(({"M1", "M2", "M_gh", "M_retire", "M_down", "M3", "LocalOnlyMod"}, "owner-local-note", (25, 1500), ("v2.0", "bb" * 32), False, 0), (
                set(res), res["M1"]["why"], (res["M2"]["fileid"], res["M2"]["tier"]), (res["M_gh"]["tag"], res["M_gh"]["sha256"]),
                res["M_retire"]["enabled"], res["M_down"]["fileid"]))
            at("M_gh" not in ch_r and "M_retire" not in ch_r)

    def test_pn2e_conflict_patch_dirs_probes_strings_hash_and_dict_marshal(self):
        r1, r2 = self.base / "r1", self.base / "r2"
        _puts(r1, (("SKSE/Plugins/a.dll", b"1"), ("top.esp", b"1")))
        _puts(r2, (("skse/plugins/A.DLL", b"2"), ("SKSE/Plugins/b.ini", b"2")))
        dfr, rf = bt.DataFileResolver([r1, r2]), cp.RecordingFacts([r1, r2])
        ae((["top.esp"], {"A.DLL", "b.ini"}), (dfr.list_dir(""), set(dfr.list_dir("SKSE/Plugins"))))
        at(rf.files("SKSE/Plugins/b.ini") and not rf.files("SKSE/Plugins/missing.ini") and set(rf.list_dir("SKSE/Plugins")) == {"A.DLL", "b.ini"}
           and rf.checksums("SKSE/Plugins/b.ini") is not None and cp.probes_match(rf.probes, [r1, r2]))
        put(r2 / "SKSE/Plugins/missing.ini", b"new")
        af(cp.probes_match(rf.probes, [r1, r2]))
        (r2 / "SKSE/Plugins/missing.ini").unlink()
        at(cp.probes_match(rf.probes, [r1, r2]))
        put(r2 / "SKSE/Plugins/b.ini", b"changed")
        af(cp.probes_match(rf.probes, [r1, r2]))
        mb, mc = self.base / "m_base", self.base / "m_cht"
        esp_p, str_p = put(mb / "Foo.esp", _pb([])), put(mc / "Strings/Foo_english.strings", b"v1-strings")
        vis = {"foo.esp": {"name": "Foo.esp", "path": esp_p}}
        fp1 = cp.fingerprint(["Foo.esp"], vis, roots=[mc, mb])
        put(str_p, b"v2-strings-changed")
        fp2, fp3 = cp.fingerprint(["Foo.esp"], vis, roots=[mc, mb]), cp.fingerprint(["Foo.esp"], vis, roots=[mb])
        d_bef = cp.rules_digest()
        with mock.patch.dict(bt._TAG_DATA, {"tag_aliases": {**bt._TAG_DATA["tag_aliases"], "_Probe": ["Names"]}}): d_aft = cp.rules_digest()
        at(fp1 != fp2 and fp2 != fp3 and d_bef != d_aft)
        sample = put(self.base / "arc.7z", b"dragon-break-dual-hash" * 100)
        ae((hash_file(sample, "md5"), hash_file(sample, "sha256")), md5_and_sha256(sample))
        fresh_p = put(self.base / "fresh.bin", b"aaaa")
        h_a = hash_file(fresh_p, "sha256")
        with shared._HASH_LOCK: af(any(k[0] == os.path.abspath(fresh_p) for k in shared._HASH_MEMO))
        put(fresh_p, b"bbbb")
        at(h_a != hash_file(fresh_p, "sha256"))
        old_p, torn_p, old_t = put(self.base / "settled.bin", b"1111"), put(self.base / "torn.bin", b"2222"), time.time() - 60
        for p in (old_p, torn_p): os.utime(p, (old_t, old_t))
        h1 = hash_file(old_p, "sha256")
        with shared._HASH_LOCK: at(any(k[0] == os.path.abspath(old_p) and v == h1 for k, v in shared._HASH_MEMO.items()))
        real_stat, calls = os.stat, [0]
        def _mut_stat(p, *a, **kw):
            st = real_stat(p, *a, **kw)
            if os.path.abspath(p) == os.path.abspath(torn_p):
                calls[0] += 1
                if calls[0] >= 2: return os.stat_result((*st[:6], st.st_size + 1, st.st_atime, st.st_mtime, st.st_ctime))
            return st
        with pm("modops_shared.os.stat", se=_mut_stat): hash_file(torn_p, "sha256")
        with shared._HASH_LOCK: af(any(k[0] == os.path.abspath(torn_p) for k in shared._HASH_MEMO))
        md(self.ctx.profile_dir)
        put(self.ctx.game / "Data/Skyrim.esm", _pb([]))
        put(self.mp("ModA/ModA.esp"), _pb([], masters=["Skyrim.esm"]))
        modops.write_text(self.pf("modlist.txt"), "+ModA\n")
        modops.write_text(self.pf("plugins.txt"), "*ModA.esp\n")
        ae("EMPTY", modops.generate_conflict_patch(self.ctx)["status"])
        rp = self.mp(cp.MOD_NAME) / cp.RECEIPT_NAME
        rcpt = modops.load_json(rp)
        at("fast_fp" in rcpt and "tag_probes" in rcpt)
        for k in ("fast_fp", "tag_probes"): rcpt.pop(k)
        modops.write_json(rp, rcpt)
        ae("CURRENT", modops.generate_conflict_patch(self.ctx)["status"])
        bf = modops.load_json(rp)
        at("fast_fp" in bf and "tag_probes" in bf)
        dpath = self.base / "dict_test/modops-translate-dictionary.json"
        md(dpath.parent)
        entries = {f"key_{i:05d}": f"val_{i:05d}_" + ("x" * 40) for i in range(18000)}
        wjson(dpath, {"entries": entries})
        at(dpath.stat().st_size >= (1 << 20))
        tr._DICTIONARY_CACHE.clear()
        loaded, mp = tr.load_dictionary(dpath), dpath.with_suffix(".marshal")
        raw_m = rbytes(mp)
        ae((entries["key_00000"], True, (2, sys.version_info[:2])), (loaded["key_00000"], mp.is_file(), marshal.loads(raw_m)[0][:2]))
        st_d = dpath.stat()
        for bad_b in (raw_m[:max(20, len(raw_m) // 3)], marshal.dumps(((2, sys.version_info[:2], st_d.st_mtime_ns, st_d.st_size), "deadbeef", {"bad": 123}), 4)):
            put(mp, bad_b)
            tr._DICTIONARY_CACHE.clear()
            ae(entries["key_00000"], tr.load_dictionary(dpath)["key_00000"])


class Category3RuntimePackagingMatrix(FakeMO2, unittest.TestCase):

    def test_pn3a_bom_ping_pong_symmetry_and_non_bom_invalidation(self):
        md(self.ctx.profile_dir)
        sdt = put(self.mp("Eng/SKSE/Plugins/SSEDisplayTweaks.ini"), b"[Render]\nFramerateLimit=235\n")
        modops.write_text(self.pf("modlist.txt"), "+Eng\n")
        pl, pf = rules.inputs(self.ctx, "loot"), fp.install_digests(self.ctx)
        for raw in (b"\xef\xbb\xbf[Render]\nFramerateLimit=235\n", b"[Render]\nFramerateLimit=235\n"):
            put(sdt, raw)
            ae((pl, pf), (rules.inputs(self.ctx, "loot"), fp.install_digests(self.ctx)))
        for bad in (b"\xef\xbb\xbf\xef\xbb\xbf[Render]\nFramerateLimit=235\n", b"###[Render]\nFramerateLimit=235\n"):
            put(sdt, bad)
            at(pl != rules.inputs(self.ctx, "loot") and pf != fp.install_digests(self.ctx))

    def test_pn3b_convenient_reading_drifted_verify_fail_and_repair(self):
        md(self.ctx.profile_dir)
        md(self.mp("ModOps - MCM Presets"))
        put(self.mp("ConvRead/Convenient Reading.ini"), "[Interface]\nfBookDistance=87.0000\n")
        modops.write_text(self.pf("modlist.txt"), "+ModOps - MCM Presets\n+ConvRead\n")
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        put(self.mp("ModOps - MCM Presets/Convenient Reading.ini"), "[Interface]\nfBookDistance = 87.0000\n")
        ver = mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        at(ver["status"] == "FAIL" and any("Convenient Reading.ini" in str(d) and "fBookDistance" in str(d) for d in ver["differences"]), ver)
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        ae("PASS", mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)["status"])

    def test_pn3c_dialogue_bottom_clip_non_dialogue_immunity_and_no_letterbox(self):
        bc = _write_png(self.base / "dlg-bottom-clip.png", 320, 200, lambda x, y: (0, 0, 0) if (y < 20 or y >= 180) else (
            (190, 190, 190) if (125 <= y < 180 and (200 <= x <= 235 or 245 <= x <= 300)) else (45, 50, 45)))
        vd = uiqa.ui_verdict({"path": str(bc)}, "dialogue", judge=lambda *a, **k: {"status": "PASS"})
        vi = uiqa.ui_verdict({"path": str(bc)}, "inventory", judge=lambda *a, **k: {"status": "PASS"})
        ae(("FAIL", "WIDGET_CLIPPED_BY_LETTERBOX", "PASS"), (vd["status"], vd["reason"], vi["status"]))
        md(self.ctx.profile_dir)
        md(self.mp("ModOps - MCM Presets"))
        _puts(self.mo2 / "mods", (("ACC/SKSE/Plugins/AlternateConversationCamera.ini", "[Settings]\nbLetterBox=0\n"),
                                  ("DMNI/SKSE/Plugins/DialogueMoreNPCInfo.ini", "[Window]\niPosY = 320\n[Mods]\nbHandToHand = false\n")))
        modops.write_text(self.pf("modlist.txt"), "+ModOps - MCM Presets\n+ACC\n+DMNI\n")
        modops.write_text(self.pf("plugins.txt"), "*Skyrim.esm\n")
        mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        ov = self.mp("ModOps - MCM Presets/SKSE/Plugins/DialogueMoreNPCInfo.ini")
        if ov.is_file():
            txt = rtxt(ov).replace(" ", "")
            at("iPosY=430" not in txt and "bHandToHand=true" not in txt)

    def test_pn3d_unified_qa_rejects_pid_change_without_fallback(self):
        with self.assertRaisesRegex(RuntimeError, "PID changed"):
            wq.run_unified_qa_session(
                self.ctx, boot=lambda: {"status": "PASS", "pid": 4242}, c1_stage=lambda p: {"status": "PASS", "pid": p},
                new_game_stage=lambda p: {"status": "PASS", "pid": p}, return_to_menu=lambda _p: {"status": "PASS", "pid": 9999, "relaunched": True},
                allow_fallback_relaunch=False)

    def test_pn3e_shipped_catalog_canonical_format_tier1000_and_zero_unresolved_clicks(self):
        raw = rbytes(ROOT / "config/modlist-catalog.json")
        doc = json.loads(raw.decode("utf-8"))
        at(modops.catalogue_bytes(doc) == raw and not (raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw))
        en = [e for e in doc["entries"] if isinstance(e, dict) and e.get("enabled", True)]
        ae(1000, sum(1 for e in en if e.get("tier", 1000) == 1000))
        for b in (1000, 1500, 2000, 2500): ae(b, sum(1 for e in en if e.get("tier", 1000) <= b), b)
        for bad_r in ((json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), raw.replace(b"\n", b"\r\n"), b"\xef\xbb\xbf" + raw):
            at(modops.catalogue_bytes(doc) != bad_r)
        plan = oc.owner_click_plan(required=[e for e in en if e.get("kind") == "nexus"])
        at(plan["url_only"] == [] and "還找不到確定的檔案" not in oc.render_owner_download_html(plan, lang="zh"))
        for bf in (None, 0):
            bp = oc.owner_click_plan(required=[self.entry("Broken", kind="nexus", modid=76493, fileid=bf)])
            at(len(bp["url_only"]) == 1 and "還找不到確定的檔案" in oc.render_owner_download_html(bp, lang="zh"), bf)
        md(self.ctx.profile_dir)
        self.catalog([self.entry("ExistingHub", kind="nexus", modid=30885, fileid=1)])
        pg = oc.write_page_with_state(self.ctx, [], compat=[{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 30885, "trigger_plugin": "C.esp", "patch_for": []}])
        af("還找不到確定的檔案" in rtxt(pg))

    def test_pn3f_patch_edges_facegen_whole_head_vs_tint_only(self):
        import modops_sort as msort
        fg, ft = "meshes/actors/character/facegendata/facegeom/q.esm", "textures/actors/character/facegendata/facetint/q.esm"
        _puts(self.mo2 / "mods", ((f"BaseQuest/{fg}/00000001.nif", b"n"), (f"BaseQuest/{ft}/00000001.dds", b"t"),
                                  (f"FullNPCOverhaul/{fg}/00000002.nif", b"n"), (f"FullNPCOverhaul/{ft}/00000001.dds", b"t"),
                                  (f"TintOnly/{ft}/00000001.dds", b"t")))
        ed = msort.patch_edges(self.mo2, ["BaseQuest", "FullNPCOverhaul", "TintOnly"]).get("BaseQuest", ())
        at("TintOnly" in ed and "FullNPCOverhaul" not in ed)


class V1104VramAndLocalAiMatrix(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="dbw-v1104-")
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)

    def test_pn4a_cross_engine_dynamic_vram_handoff_and_telemetry(self):
        import modops_hostlock as hl, modops_models as mm
        lock, fake_l = self.base / "hl/host.lock", put(self.base / "bin/llama-server.exe", b"MZ")
        listing = "".join(f'"{e}","{p}","Console","1","10 K"\n' for e, p in (
            ("basalt.exe", 101), ("llama-server.exe", 202), ("llama-server.exe", 303), ("llama-server.exe", 404)))
        cim = (f'101 D:\\LLM\\basalt.exe serve --port 8001\n202 "{fake_l}" --model="D:\\My Models\\m.gguf" -ngl 99 --port=8080\n'
               f'303 llama-server.exe -m nemotron-decision.gguf -ngl=0 --port 9931\n404 "{fake_l}" -m nemotron-decision-bf16.gguf -ngl 99 --port 8081\n')
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), pn(hl.os, "name", "nt"), \
             mock.patch.multiple(hl, _tasklist_csv=lambda: listing, run_hidden=lambda *a, **k: _NS(stdout=cim),
                                 query_dxgi_vram_usage=lambda: (512 << 20, 32768 << 20)), po(hl, "terminate_tree") as term:
            stopped, marker = hl.stop_llm_servers(), json.loads(hl.basalt_resume_path().read_text("utf-8"))
        ae(([101, 202, 404], [101, 202, 404], {("basalt", None), ("llama-server", 8080), ("llama-server", 8081)}),
           (stopped, [c.args[0] for c in term.call_args_list], {(e["id"], e.get("port")) for e in marker["engines"]}))
        for bad_c, stem in (("cmd.exe /c basalt.exe", "cmd"), ("llama-server.exe --port 8080 & calc.exe", "llama-server"),
                            ("llama-server.exe --port 8080 > out.txt", "llama-server"), ("llama-server.exe --port %PORT%", "llama-server"),
                            ("vllm.bat --port 8000", "vllm"), ("llama-server.exe --type=renderer --port 8080", "llama-server")):
            ae(None, hl._parse_safe_cmdline(bad_c, stem), bad_c)
        fake_py = put(self.base / "bin/python.exe", b"MZ")
        with po(hl, "skyrim_live", False):
            for be in ({"id": "python", "kind": "cmdline", "argv": [str(fake_py), "-c", "pass"]},
                       {"id": "llama-server", "kind": "cmdline", "argv": [r"\\attacker\share\llama-server.exe"]},
                       {"id": "llama-server", "kind": "cmdline", "argv": [str(fake_l), "&", "calc.exe"]}):
                ae("UNSAFE_ENGINE_EXE", hl._resume_cmdline_engine(be)["reason"], be)
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), mock.patch.multiple(
                hl, stop_llm_servers=lambda: [101, 202, 404], launch_floor=lambda: (16 << 30, 12000),
                free_ram_bytes=lambda: 64 << 30, free_vram_mib=lambda: 30000):
            hl.guard_game_launch()
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), po(hl, "skyrim_live", True):
            ae("RESUME_GATED", hl.resume_llm_servers(env={})["reason"])
        spawned, open_p = [], set()
        def fspawn(argv):
            spawned.append(argv)
            if (p := hl._extract_port(argv)): open_p.add(p)
            return _NS(pid=9999)
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(lock)}), mock.patch.multiple(hl, skyrim_live=lambda: False, _tasklist_csv=lambda: ""), \
             po(mm, "ensure_executor_server", {"ok": True, "id": "basalt", "started": True}) as ens, \
             mock.patch.multiple(mm, _spawn_detached=fspawn, _port_open=lambda p: p in open_p, probe_local_models=lambda *a, **k: ["m1"]), po(hl.time, "sleep"):
            res = hl.resume_llm_servers(env={}, timeout=10)
            gone, events = not hl.basalt_resume_path().exists(), json.loads(hl.vram_handoff_log_path().read_text("utf-8"))["events"]
        ens.assert_called_once()
        ae((True, 2, True, ["YIELD_TO_GAME", "RESUME_AFTER_GAME"], 30000 - 512),
           (res["ok"], len(spawned), gone, [e["event"] for e in events], events[0]["reclaimed_vram_mib"]))

    def test_pn4b_pi_offline_all_jobs_vision_mode_text_and_warmup(self):
        import modops_models as mm, modops_vision as mv
        home = self.base / "pihome"
        wjson(home / ".pi/agent/models.json", {"providers": {"local-basalt": {
            "baseUrl": "http://127.0.0.1:8001/v1", "api": "openai-completions", "apiKey": "!steal",
            "models": [{"id": "text-only-70b", "input": ["text"], "reasoning": True},
                       {"id": "mistral-5-nano-uncensored", "input": ["text", "image"], "reasoning": True,
                        "compat": {"supportsReasoningEffort": True, "thinkingFormat": "openai", "evil": "!cmd"},
                        "thinkingLevelMap": {"low": "low", "off": None, "bad": "!x"}}]}}})
        with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home)}):
            m1 = mm._pi_providers()["local-basalt"]["models"][1]
            ve = mm._job_order({}, [{"name": "pi", "status": "AVAILABLE", "billing": "local", "supports_vision": True,
                                     "models": ["local-basalt/text-only-70b", "local-basalt/mistral-5-nano-uncensored"]}])["vision"]
            pi_v = next(x for x in ve if x["backend"] == "pi")
        ae(({"supportsReasoningEffort": True, "thinkingFormat": "openai"}, {"low": "low", "off": None}, "local-basalt/mistral-5-nano-uncensored", True),
           (m1["compat"], m1["thinkingLevelMap"], pi_v["model"], [x["backend"] for x in ve].index("pi") < [x["backend"] for x in ve].index("none")))
        png, pi_e, seen_a = put(self.base / "shot.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 200), str(put(self.base / "pi.exe", b"MZ")), []
        run_pi = lambda: mv._llm_result("pi", "local-basalt/mistral-5-nano-uncensored", rbytes(png), "image/png", "Q", timeout=30, harness_config=mm._PI_HARNESS)
        pe = {"USERPROFILE": str(home), "HOME": str(home), "MODOPS_NO_MODEL_CONFIG": "1"}
        ok_p = lambda a, **kw: seen_a.append(list(a)) or {"status": "OK", "stdout": b'{"choice":"ok","confidence":0.97,"reason":"clear"}', "stderr": b""}
        with mock.patch.dict(os.environ, pe), mock.patch.multiple(mm, skyrim_live=lambda: False, _resolve_cli_executable=lambda *a, **k: pi_e, _process=ok_p):
            vr = run_pi()
        ae((True, "ok", "text"), (vr["ok"], vr["answer"]["choice"], seen_a[0][seen_a[0].index("--mode") + 1]))
        with mock.patch.dict(os.environ, pe), mock.patch.multiple(
                mm, skyrim_live=lambda: False, _resolve_cli_executable=lambda *a, **k: pi_e,
                _process=lambda *a, **k: {"status": "OK", "stdout": b'{"type":"error","message":"limit"}', "stderr": b""}), self.assertRaises(ValueError):
            run_pi()
        posts, ekw = [], dict(env={}, port_probe=lambda _p: True, http_get=lambda _u: {"data": [{"id": "served-model-v2"}]}, warmup=True, timeout=10)
        with po(mm, "skyrim_live", False):
            r = mm.ensure_executor_server("basalt", http_post=lambda u, payload=None, timeout=5: posts.append((u, payload)) or {"choices": [{"text": "ok"}]}, **ekw)
            re_ = mm.ensure_executor_server("basalt", http_post=lambda u, payload=None, timeout=5: {"error": "loading"}, **ekw)
        with po(mm, "skyrim_live", True):
            rl = mm.ensure_executor_server("basalt", env={}, launcher_roots=[self.base], port_probe=lambda _p: False, timeout=0)
        ae((True, True, "served-model-v2", 1, None, True), (
            r["ok"], r.get("warmed"), posts[0][1]["model"], posts[0][1]["max_tokens"], re_.get("warmed"),
            rl["reason"] in ("LAUNCHER_NOT_FOUND", "GPU_RESERVED_SKYRIM_LIVE")))

    def test_pn5a_universal_future_engines_and_dynamic_launchers(self):
        import modops_models as mm
        ldir = self.base / "launchers"
        _puts(ldir, (("Start-Qwen3-VL-vLLM.ps1", "param([int]$Port = 8010)\n# Model ID: qwen3-vl-32b\n"),
                     ("Start-ExtraDecider-CPU.ps1", "param([int]$Port = 9935)\n# Model ID: decider-v4\n"),
                     ("Start-NoPort.ps1", "Write-Host 'ignore me'\n")))
        found = {x["id"]: x for x in mm.discover_launchers(roots=[ldir])}
        r = mm.ensure_executor_server("qwen3-vl-vllm", env={}, launcher_roots=[ldir],
                                      port_probe=lambda p: p == 8010, http_get=lambda u: {"data": [{"id": "qwen3-vl-32b"}]})
        with po(mm, "skyrim_live", False), po(mm, "_find", None), po(mm, "_resolve_cli_executable", None), po(mm, "probe_local_models", ["qwen3-vl-8b"]):
            det = mm.detect(settings=self.base / "none.json", model_catalog=[], port_probe=lambda p: p == 11434)
        oll, vb = next(b for b in det["backends"] if b["name"] == "provider:ollama"), [x["backend"] for x in det["jobs"]["vision"]]
        ae(({"qwen3-vl-vllm", "extradecider-cpu"}, ("executor", 8010, True, False), ("decision", 9935, True),
            (True, "qwen3-vl-vllm", "qwen3-vl-32b"), True), (
            set(found), (found["qwen3-vl-vllm"]["role"], found["qwen3-vl-vllm"]["port"], found["qwen3-vl-vllm"]["supports_vision"], found["qwen3-vl-vllm"]["cpu_only"]),
            (found["extradecider-cpu"]["role"], found["extradecider-cpu"]["port"], found["extradecider-cpu"]["cpu_only"]),
            (r["ok"], r["id"], r["model"]), oll["supports_vision"]))
        at("provider:ollama" in vb and vb.index("provider:ollama") < vb.index("none"))

    def test_pn5b_multi_systemone_start_vote_fallback_and_stop(self):
        import modops_models as mm, modops_systemone as s1
        ldir = self.base / "s1launch"
        _puts(ldir, (("Start-Nemotron-Decision-CPU.ps1", "param([int]$Port = 9931)\n"),
                     ("Start-CustomGuard-CPU.ps1", "param([int]$Port = 9936)\n# Model ID: custom-guard-4b\n")))
        started, stopped = [], []
        res = s1.start_decision_servers("all", env={}, launcher_roots=[ldir], port_probe=lambda p: str(p) in started,
                                        http_get=lambda u: {"status": "ready"}, starter=lambda a, to: started.append(a[-1]))
        at(res["ok"] and set(started) == {"9931", "9936"})
        ns_o = "  TCP    [::1]:9936    [::]:0    LISTENING    8844\n"
        with po(s1, "run_hidden", se=[_NS(stdout=ns_o), _NS(stdout="")]), mock.patch.multiple(s1, _is_s1_pid=lambda _p: True, terminate_tree=stopped.append):
            nf, fc = (s1.stop_decision_server("customguard-cpu", force=f, launcher_roots=[ldir]) for f in (False, True))
        with po(s1, "run_hidden", _NS(stdout=ns_o)), mock.patch.multiple(s1, _is_s1_pid=lambda _p: False), po(s1, "terminate_tree") as nk:
            ref = s1.stop_decision_server("customguard-cpu", force=True, launcher_roots=[ldir])
        nk.assert_not_called()
        _puts(ldir, (("Start-Basalt_.ps1", "param([int]$Port = 8099)\n"),
                     ("Start-GpuRunner.ps1", "# Revision 2\n# Runs alongside SystemOne\nparam([int]$Port = 8011)\n")))
        dyn = {x["id"]: x for x in mm.discover_launchers(roots=[ldir])}
        f_dec = lambda _s, _q, *, prefer=None, **_: ({"ok": True, "model": "custom-guard-4b", "answers": {"q": {"choice": "yes", "probabilities": {"yes": 0.94, "no": 0.06}}}}
                                                     if prefer == "systemone:9936" else {"ok": False, "reason": "LOCAL_CPU_SERVICE_DOWN", "answers": {}})
        with mock.patch.dict(os.environ, {"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:9936", "MODOPS_NO_MODEL_CONFIG": "0"}), \
             mock.patch.multiple(mm, discover_launchers=lambda **_: [], _port_open=lambda p, **_: p == 9936), mock.patch.multiple(s1, _OFF=set(), decide=f_dec):
            votes = s1._votes({"x": 1}, {"type": "choice", "criteria": {"yes": "Y", "no": "N"}}, None, ("nemotron-decision", "piccolo-vl"))
        ae(("NOT_OWNED", True, 8844, [8844], "UNEXPECTED_PROCESS", False, ("executor", False, False), False, True, {"custom-guard-4b": ["yes", 0.94]}), (
            nf["reason"], fc["stopped"], fc["pid"], stopped, ref["reason"], "basalt" in dyn,
            (dyn["gpurunner"]["role"], dyn["gpurunner"]["cpu_only"], dyn["gpurunner"]["supports_vision"]),
            mm._model_has_vision("gemma-3-1b-it"), mm._model_has_vision("Llama 4 Scout"), votes))


class Category6V1106Invariants(FakeMO2, unittest.TestCase):

    def test_pn6a_renewal_100x_offline_fallback_veto_quality_and_17104_dll(self):
        old_ts, new_ts = 1_300_000_000, 4_000_000_000
        md(self.ctx.profile_dir)
        slots_f = wjson(self.base / "slots.json", {**src._slots_cfg(), "slots": []})
        ents = [self.entry(n, kind="nexus", modid=m, fileid=f, category=c, file_date_epoch=t, priority=i) for i, (n, m, f, c, t) in enumerate((
            ("QuickLoot EE", 69980, 10, "2 UI, HUD, QoL", old_ts), ("Old Rug", 9101, 20, CAT3, old_ts),
            ("Nordic UI", 49881, 30, "2 UI, HUD, QoL", new_ts), ("Vanilla PBR AIO", 120000, 40, CAT3, new_ts)), 1)]
        self.catalog(ents)
        _puts(self.mo2 / "mods", (("Old Rug/textures/clutter/rug01.dds", b"o"), ("QuickLoot EE/SKSE/Plugins/QuickLootEE.dll", b"MZ")))
        put(self.pf("modlist.txt"), "".join(f"+{e['name']}\n" for e in ents))
        mk = lambda m, n, s: _D("modId name endorsements updatedAt summary", m, n, 90000, "2099-01-01", s)
        nb = {
            "quickloot": [mk(*r) for r in ((120075, "QuickLoot IE", "1.7.104 NG"), (99101, "QuickLoot Old 1.5.97", "1.5.97 only"),
                                           (99102, "Dear Diary UI Overhaul", "UI"), (99103, "QuickLoot Bare NG", "CommonLibSSE-NG 1.6.1170+"),
                                           (99104, "QuickLoot Negated", "Not yet compatible with 1.7.104"))],
            "rug": [mk(*r) for r in ((9201, "Better Rug 4K PBR", "PBR rug"), (9202, "Umbra - PBR", "rug CC"), (9203, "Potato Textures Rug", "fps"))],
        }
        mf = lambda fid, n, v="1.0", d="": [_D("fileId name version description category date", fid, n, v, d, "MAIN", new_ts)]
        fb = {m: mf(*r) for m, r in ((120075, (1200750, "QuickLoot IE 1.7.104", "3.0")), (99101, (991010, "QL 1.5.97")),
              (99102, (991020, "Dear Diary")), (99103, (991030, "QL NG", "1.7.104")), (99104, (991040, "QL Neg", "1.0", "Broken on 1.7.104")),
              (9201, (92010, "Better Rug 4K PBR", "2.0")), (9202, (92020, "Umbra PBR")), (9203, (92030, "Potato Rug")))}
        cb = {1200750: ["SKSE/Plugins/QuickLootIE.dll"], 991010: ["SKSE/Plugins/QOld.dll"], 991020: ["interface/x.swf"],
              991030: ["SKSE/Plugins/QNg.dll"], 991040: ["SKSE/Plugins/QNeg.dll"], **dict.fromkeys((92010, 92020, 92030), ["textures/clutter/rug01.dds"])}
        qfn = lambda q, _v=None: {a: {"nodes": nb["quickloot"] if "quickloot" in b.casefold() else nb["rug"] if "rug" in b.casefold() else []}
                                  for a, b in __import__("re").findall(r"(s\d+):(mods\(.*?\}\s*\})", q)}
        run = lambda cfn=None, sp=slots_f: src.discover_renewal_spec(
            self.ctx, discover=True, save_mode="clean_save", slots_path=sp, query_fn=qfn,
            files_fn=lambda m: fb.get(m, []), contents_fn=cfn or (lambda _m, f: cb.get(f, [])), github_fn=lambda _r: {})
        with po(src, "_says", None):
            off, no_ov = run(), run(lambda _m, f: ["textures/other/unique.dds"] if f == 92010 else cb.get(f, []))
        op, op_p = off["plan"], off["peers"]
        with po(src, "_says", "no"): vp = run()["plan"]
        for i in range(4): put(self.mo2 / f"mods/CityBig/textures/architecture/whiterun/w{i}.dds", b"x")
        named_f = wjson(self.base / "named.json", {**src._slots_cfg(), "slots": [
            {"slot_id": "arch-rug", "category": CAT3, "nexus_category": "Models and Textures", "search_terms": ["rug"],
             "known_candidates": [{"id": "old-rug", "modid": 9101, "quality_tier": 1}]}]})
        with po(src, "_says", "yes"): n_id = run(sp=named_f)["plan"]["arch-rug"]["id"]
        ae(("BLOCKED_UNVERIFIED_SOURCE", "nx-120075", "nx-9201", ["nx-9201"], ["nx-120075"], "KEEP_CURRENT",
            "BLOCKED_UNVERIFIED_SOURCE", "KEEP_CURRENT", ["textures/interface/a.dds"] * 2, False, "nx-9201"), (
            op["stale-69980"]["decision"], op["stale-69980"]["id"], op["stale-9101"]["id"],
            [p["id"] for p in op_p.get("stale-9101", ())], [p["id"] for p in op_p.get("stale-69980", ())],
            no_ov["plan"]["stale-9101"]["decision"], vp["stale-69980"]["decision"], vp["stale-9101"]["decision"],
            [src._norm_asset(p) for p in ("textures/interface/a.dds", "Data/textures/interface/a.dds")],
            any(src._det_replacement_ok(n, "CityBig 4K", "whiterun", [p], {}, self.mo2, (), size) for n, p in (
                ("CityBig", "textures/architecture/whiterun/other.dds"), ("../CityBig", "textures/architecture/whiterun/w0.dds"))), n_id))

    def test_pn6b_non_pbr_ordering_and_conflict_patch_exclusions(self):
        import modops_sort as ms
        pbr_r, mods = ms.quality_vfs_rank("Whiterun 4K PBR"), self.mo2 / "mods"
        for neg in ("Whiterun - Non-PBR 4K", "Landscape No PBR", "Clutter Without PBR", "Props Not PBR", "Rocks No-PBR",
                    "Non-True-PBR Whiterun", "Skyland (PBR-Free)", "Vanilla PBR AIO (PBR-Free)", "Vanaheimr Landscapes AIO - Non-PBR"):
            at(ms.quality_vfs_rank(neg) >= 3 and ms.quality_vfs_rank(neg) > pbr_r, neg)
        for n in ("Base", "Vanilla PBR AIO", "Whiterun - Non-PBR", "TruePBR Whiterun"): md(mods / n)
        _puts(mods, (("Base/textures/base.dds", b"0"), ("Vanilla PBR AIO/textures/base.dds", b"1")))
        places = {"Base": (0, ""), "Whiterun - Non-PBR": (0, ""), "Vanilla PBR AIO": (1, ""), "TruePBR Whiterun": (0, "")}
        flat = [m for _, r in ms.group_mods(mods, ["TruePBR Whiterun", "Whiterun - Non-PBR", "Vanilla PBR AIO", "Base"], set(), places) for m in r]
        mk_p = lambda m, n, ml=("Skyrim.esm",): put(mods / f"{m}/{n}", _pb([], masters=list(ml)))
        p_a, p_d, p_b, p_c = mk_p("A", "A.esp"), mk_p("LOD", "DynDOLOD.esm"), mk_p("B", "B.esp"), mk_p("C", "C.esp", ("Skyrim.esm", "DynDOLOD.esm"))
        fpf = lambda o, v: cp.fingerprint(o, v, exclusions={"dyndolod.esm", "dyndolod.esp", "occlusion.esp"})
        v1 = {"a.esp": {"path": p_a}}
        v2, v3 = {**v1, "dyndolod.esm": {"path": p_d}}, {**v1, "b.esp": {"path": p_b}}
        fp_d1 = fpf(["A.esp", "DynDOLOD.esm"], v2)
        put(p_d, _pb([], masters=["Skyrim.esm", "Update.esm"]))
        vc = {**v2, "c.esp": {"path": p_c}}
        fp_m1 = fpf(["DynDOLOD.esm", "C.esp"], vc)
        put(p_d, _pb([], masters=["Skyrim.esm", "Update.esm", "Dawnguard.esm"]))
        at(flat.index("Whiterun - Non-PBR") < flat.index("Vanilla PBR AIO") < flat.index("TruePBR Whiterun")
           and fp_d1 == fpf(["A.esp", "DynDOLOD.esm"], v2) and fpf(["A.esp"], v1) == fp_d1
           and fpf(["A.esp"], v1) != fpf(["A.esp", "B.esp"], v3) and fp_m1 != fpf(["DynDOLOD.esm", "C.esp"], vc))

    def test_pn6c_capacity_header_first_cgid_prune_and_install_output_o1(self):
        import modops_autogen as ag, modops_gui_run as gr, modops_stability as st
        prof, mods = self.ctx.profile_dir, self.mo2 / "mods"
        md(prof)
        _puts(mods, (("LightM/Light.esp", _pb([], masters=["Skyrim.esm"], flags=0x200)), ("FullM/Full.esp", _pb([], masters=["Skyrim.esm"])), ("BadM/Corrupt.esp", b"TINY")))
        _puts(prof, (("modlist.txt", "+LightM\n+FullM\n+BadM\n"), ("plugins.txt", "*Light.esp\n*Corrupt.esp\n*Full.esp\n")))
        scanned, rscan = [], st.scan_formids
        with po(st, "scan_formids", se=lambda p: (scanned.append(Path(p).name), rscan(p))[1]): cap = st.capacity(self.ctx)
        put(self.mo2 / "ModOrganizer.exe", b"MZ")
        gdir, old_t = mods / "Grass Cache/Grass", time.time() - 3600
        os.utime(put(gdir / "tamrielx0y0.cgid", b"\x01\x02\x03\x04live"), (old_t, old_t))
        store, ts_ns = self.mo2 / "modops/grass-cgid-hashes.marshal", int(old_t * 1e9)
        s1, s2 = (str(gdir / "deleted.cgid"), 8, ts_ns, 1), (str(self.base / "gone/x.cgid"), 8, ts_ns, 2)
        put(store, marshal.dumps({s1: "aa" * 32, s2: "bb" * 32}))
        with mock.patch.dict(st._CGID_MEMO, {}, clear=True): got, saved = st._grass_files(gdir), marshal.loads(rbytes(store))
        snap = lambda *_a, **_k: self.base / "snap"
        inst = lambda d, f, r=lambda _s: None: gr.install_output(self.ctx, snap, r, d, "DynOut", schema="s", fingerprint=f, move=True)
        def mkp(n, b, t=None):
            p = put((d := self.base / n) / "meshes/a.nif", b)
            if t: os.utime(p, (t, t))
            return d
        p1 = mkp("p1", b"same-bytes", 1_700_000_000)
        inst(p1, "f1")
        tf = mods / "DynOut/meshes/a.nif"
        with po(gr.filecmp, "cmp", se=AssertionError("unexpected byte cmp")): inst(mkp("p2", b"same-bytes"), "f2")
        mt1 = int(tf.stat().st_mtime)
        os.utime(put(tf, b"DIFF-bytes"), (1_750_000_000, 1_750_000_000))
        inst(mkp("p3", b"same-bytes", 1_760_000_000), "f3")
        mt2, p4, p5, rest, r_seen = int(tf.stat().st_mtime), mkp("p4", b"pre"), mkp("p5", b"post"), [], []
        fail_o = lambda fn, exc: lambda *a, **k: (_ for _ in ()).throw(exc) if any(str(x).endswith(".modops-old") for x in a[:2]) else fn(*a, **k)
        with po(gr.os, "replace", se=fail_o(gr.os.replace, PermissionError("locked"))), self.assertRaises(PermissionError): inst(p4, "f4", rest.append)
        with po(gr.shutil, "rmtree", se=fail_o(gr.shutil.rmtree, RuntimeError("post"))), self.assertRaises(RuntimeError): inst(p5, "f5", lambda _s: r_seen.append((p5 / "meshes/a.nif").is_file()))
        rec_j = json.dumps({"schema": "modops.lod-auto.v1", "input_fingerprint": "fp", "files": {}})
        _puts(mods, (("DynDOLOD Output/DynDOLOD.esm", _pb([])), *((f"{m}/.modops-autogen.json", rec_j) for m in ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output"))))
        _puts(prof, (("modlist.txt", "+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n"), ("plugins.txt", ""),
                     ("modops-lod-auto.json", json.dumps({"status": "CURRENT", "input_fingerprint": "old"}))))
        with mock.patch.multiple(ag, find_tool=lambda *_a, **_k: self.base / "t.exe", ensure_xlodgen=lambda _c: self.base / "x.exe",
                                 stage_standalone_tool=lambda _c, p: p, _tool_due=lambda *_a, **_k: ("own", ""),
                                 write_grass_options=lambda *_a: None, lod_chain_state=lambda *_a: {"complete": True, "missing": [], "present": []}), \
             po(ag.toolpins, "require", se=lambda _k, p, **_: p):
            ag.autogen_lod(self.ctx, {"automation": {"enabled": True}}, ag.Hooks(launch=lambda *_a: None, uia=object()), snapshot=snap, restore=lambda _s: None)
        ae((["Full.esp"], {"full": 1, "light": 1}, ["Corrupt.esp"], True, False, False, 1, True, [], 1_700_000_000, 1_760_000_000,
            True, False, 1, [True], False, True), (
            scanned, cap["counts"], [x["plugin"] for x in cap["issues"]], "tamrielx0y0.cgid" in got, s1 in saved, s2 in saved, len(saved),
            p1.is_dir(), list(p1.iterdir()), mt1, mt2, (p4 / "meshes/a.nif").is_file(), (p4 / ".modops-autogen.json").exists(),
            len(rest), r_seen, (p5 / ".modops-autogen.json").exists(), "DynDOLOD Output" in [r["mod"] for r in getattr(self.ctx, "_autogen_fresh", ())]))

    def test_pn6d_zero_payload_and_optional_plugin_exclusions(self):
        import modops_sort as ms
        prof, mods, arc = self.ctx.profile_dir, self.mo2 / "mods", self.base / "doconly.zip"
        md(prof)
        with zipfile.ZipFile(arc, "w") as z: z.writestr("readme.txt", "docs only")
        with self.assertRaisesRegex(modops.ModopsError, "NO_GAME_PAYLOAD"):
            modops.install_one(self.ctx, self.entry("EmptyPlug", kind="direct", fileid=7, archive=arc.name, plugins=["EmptyPlug.esp"]), arc)
        for nm, rel in (("EmptyPlug", "readme.txt"), ("TexPlug", "textures/a.dds")):
            put(mods / nm / rel, b"x")
            wjson(mods / nm / ".modops-install.json", {"fileid": 7, "plugins": []})
        rep = {r["name"]: r["status"] for r in modops.payload_report(self.ctx, [self.entry(n, fileid=7, plugins=[f"{n}.esp"]) for n in ("EmptyPlug", "TexPlug")])}
        ent = self.entry("OptMod", kind="nexus", plugins=["Main.esp"], exclude_files=["Optional.esp", "Shared.esp", "optional/Nested.esp"])
        ae(({"EmptyPlug": "INCOMPLETE", "TexPlug": "COMPLETE"}, ["Optional.esp", "Shared.esp", "optional/Nested.esp"]), (rep, modops.normalized_exclusions(ent)))
        for bx in (["Main.esp"], ["Base.esm"], ["Light.esl"]):
            with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"): modops.normalized_exclusions({**ent, "exclude_files": bx})
        _puts(mods, (("OptMod/Main.esp", b"m"), ("OptMod/Optional.esp", b"o"), ("OptMod/Shared.esp", b"s"), ("OptMod/optional/Nested.esp", b"n"),
                     ("OptMod/.modops-install.json", json.dumps({"excluded": [], "plugins": ["Main.esp", "Optional.esp", "Shared.esp"]})), ("ModB/Shared.esp", b"b")))
        _puts(prof, (("modlist.txt", "+OptMod\n+ModB\n"), ("plugins.txt", b"*Main.esp\n*Optional.esp\n*Shared.esp\n*Nested.esp\n*Caf\xe9.esp\n"),
                     ("loadorder.txt", "Main.esp\nOptional.esp\nShared.esp\nNested.esp\n")))
        modops.adjust_installed(self.ctx, [ent])
        raw_p = rbytes(prof / "plugins.txt")
        _puts(mods, (("MasterMod/Req.esp", _pb([])), ("MasterMod/.modops-install.json", json.dumps({"excluded": [], "plugins": ["Req.esp"]})),
                     ("DepMod/Dep.esp", _pb([], masters=["Req.esp"]))))
        put(prof / "modlist.txt", "+MasterMod\n+DepMod\n")
        with self.assertRaisesRegex(modops.ModopsError, "EXCLUDE_MASTER_REFERENCED"):
            modops.adjust_installed(self.ctx, [self.entry("MasterMod", kind="nexus", plugins=[], exclude_files=["Req.esp"])])
        for bf, bb in ((0x40000, b"\x01\x02"), (0x40000, b"\x05\0\0\0" + zlib.compress(b"ab")), (0, b"XXXX\x04\0\x01\0"), (0, b"XXXX\x04\0\x04\0\0\0")):
            with self.assertRaises(ValueError): ms._fields(b"WEAP", bf, bb, skip_xxxx=True)
        shared.qa_table("core")["download_hosts"].append("mutated.invalid")
        at((mods / "OptMod/Optional.esp.mohidden").is_file() and (mods / "OptMod/optional/Nested.esp.mohidden").is_file()
           and (mods / "MasterMod/Req.esp").is_file() and b"Optional.esp" not in raw_p
           and all(x in raw_p for x in (b"*Shared.esp", b"*Nested.esp", b"*Caf\xe9.esp"))
           and "mutated.invalid" not in shared.qa_table("core")["download_hosts"])

    def test_pn6e_v1105_systemone_and_models_edge_cases(self):
        import modops_models as mm, modops_systemone as s1, run_parallel as rp
        fnodes = [("remote-s1", "http://10.0.0.5:9931", "m", False), ("nemotron-decision", mm.NEMOTRON_DECISION_URL, "m", False)]
        with po(s1, "_all_s1_nodes", fnodes):
            all_r, one_r, stop_r = s1.stop_decision_servers("all"), s1.stop_decision_server("remote-s1"), s1.stop_decision_servers("remote-s1")
        ldir, started, q_ab = self.base / "s1col", [], {"type": "choice", "criteria": {"a": "A", "b": "B"}}
        _puts(ldir, (("Start-Collide-CPU.ps1", "param([int]$Port = 9931)\n"), ("Start-Clean-CPU.ps1", "param([int]$Port = 9937)\n")))
        st_r = s1.start_decision_servers("all", env={}, launcher_roots=[ldir], port_probe=lambda p: str(p) in started,
                                         http_get=lambda _u: {"status": "ready"}, starter=lambda a, _t: started.append(a[-1]))
        with po(mm, "_port_open", False) as po_:
            open_r = (s1._open_url("http://127.0.0.1"), s1._open_url("http://"))
            po_.assert_called_once_with(80)
        calls, ext = [], [("p1", "http://127.0.0.1:9941/", "", None), *((f"p{i}", f"http://127.0.0.1:{9940 + i}", "", True) for i in (2, 3, 4))]
        f_dec = lambda *_a, **k: calls.append(k["prefer"]) or (
            {"ok": True, "model": "m4", "answers": {"q": {"choice": "a", "probabilities": {"a": 0.9, "b": 0.1}}}}
            if k["prefer"] == "p4" else {"ok": False, "answers": {}})
        with mock.patch.multiple(s1, _all_s1_nodes=lambda *a: ext, _OFF=set(), _open_url=lambda _u: True, decide=f_dec), \
             po(mm, "_http_json", {"status": "ok", "model": "C:\\vlad\\qwen3-4b.gguf"}):
            votes = s1._votes({}, q_ab, self.base / "x.png", ("p1", "p2", "p3", "p4"))
        g_l = lambda u: {"status": "ok"} if u.endswith("/health") else {"data": [{"id": "C:\\vlad\\gemma-3-4b.gguf"}]}
        ens, dyn_n = [], [*[(i, u, m, i != "nemotron-decision") for i, u, m in mm._s1_nodes()], ("text-dyn", "http://127.0.0.1:9938", "m", False)]
        with mock.patch.multiple(s1, _all_s1_nodes=lambda *a: dyn_n, discover_systemone_nodes=lambda **k: [],
                                 ensure_decision_server=lambda t, **_: ens.append(t) or {"ok": False, "reason": "DOWN"}), \
             po(mm, "_probe_ports", {9932: False, 30003: False}):
            s1.decide({}, {"q": q_ab}, media=["img.png"], prefer="text-dyn")
        u, _ = tr._usable_fill_dictionary(object(), {"Iron Sword": "鐵劍"})
        r0 = (u._cache_token is not None, tr._ci_lookup("IRON SWORD", u), tr._ci_lookup("No Match Here", u))
        u["Silver Bow"] = "銀弓"
        ae((True, False, "NOT_LOCAL", False, "NOT_LOCAL", True, ["9937"], [443, 80, None, None, None], (False, False),
            ["p2", "p3", "p4"], {"m4": ["a", 0.9]}, [False, False, False, True], True, [False, False, False], ["piccolo-vl"], ((True, "鐵劍", None), None, "銀弓")), (
            all_r["ok"] and any(r["id"] == "remote-s1" and r.get("skipped") and r["reason"] == "NOT_LOCAL" for r in all_r["servers"]),
            one_r["ok"], one_r["reason"], stop_r["ok"], stop_r["servers"][0]["reason"], st_r["ok"], started,
            [mm._port(u_) for u_ in ("https://example.invalid/api", "http://127.0.0.1", "http://127.0.0.1:0", "http://", "http://127.0.0.1:abc")],
            open_r, calls, votes, [mm._model_has_vision(m) for m in ("Gemma 3 1B", "gemma_3_1b", "gemma3:1b", "Gemma 3 4B")],
            s1._probe_vision("http://127.0.0.1:9955/", http_get=g_l),
            [rp._is_stdlib_non_unittest(e, {a: (a, None)}) for e, a in (
                ("doctest.DocTestCase", "doctest"), ("test.support.B", "test"), ("importlib.import_module('x').B", "importlib"))],
            ens, (r0, u._cache_token, tr._ci_lookup("SILVER BOW", u))))
