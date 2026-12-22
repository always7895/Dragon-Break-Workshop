"""Executable counterexample suite CE-11..CE-22: the M4 live-run bugs, pinned as permanent regressions.

Fixture-heavy cases replay the original pinned test through TestCase.debug() (setUp, body, cleanups),
so each fixture lives in one place; the rest assert the fixed behaviour directly.
"""
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
import fixture  # noqa: F401
from fixture import ROOT
import modops_hardware as hw, modops_sources as src, modops_stability as stab, modops_translate as tr
import modops_uiqa as uiqa, modops_vision as vision, modops_worldqa as wq
import test_c1_ladder as _c1, test_h1_e2e_hooks as _h1, test_m2_config_mcm as _mcm
import test_m4_renewal_and_pipeline as _m4, test_p3_conflict_patch as _cp
import test_save_load_check as _slc, test_smoke_tune as _tune, test_visits_e18 as _e18
LOADED = {"verified": True, "source": "skylink_loaded_world", "reason": "SKYLINK_LOADED_WORLD"}
IED = "CHT - Immersive Equipment Displays - "

class CounterexamplesM4Live(unittest.TestCase):
    def replay(self, mod, *names):
        for name in names:
            cls, meth = name.split(".")
            with self.subTest(name): getattr(mod, cls)(meth).debug()

    def test_ce11_morehud_unknown_spam_q2_esl(self):
        # 4x 不明: AHZShowIngredientWidget=0.0, EDID mismatch refused, OFF keeps the managed dir
        self.replay(_mcm, "GoClassicMcmTests.test_go_compiles_morehud_glob_once_and_retires_it_with_its_master")

    def test_ce12_post_lod_order_drift(self):
        # Run 1c: surgical enable keeps Conflict Patch on top, DynDOLOD > TexGen > xLODGen, disabled plugins off
        self.replay(_h1, "E1FinalVerify.test_run1c_post_lod_enables_outputs_in_place",
                    "E1FinalVerify.test_lod_outputs_rank_by_real_catalogue_below_pinned_layers")

    def test_ce13_visit_dungeon_wrong_cell_coc_retry_fail_closed(self):
        mk = lambda v: {"path": "fake/p.png", "image": {"mean_luma": round((1600.0 + 64 * v) / 144, 2),
                                                        "spread_luma": 10.0, "grid_size": [16, 9],
                                                        "grid": [20.0] * 80 + [float(v)] * 64}}
        # the negated probe read this drifting night console as closed
        self.assertFalse(wq._console_panel_state(mk(15)["image"], mk(28)["image"], mk(36), want_open=True)["open"])
        self.replay(_e18, "Stage.test_retry_refuses_a_drifting_or_shadowed_console")

    def test_ce14_4k_ui_screens_not_blurry(self):
        # 4K frames shrank to 549x309; UI, combat and activate hover now capture at 1280x720
        for label in ("ui-inventory", "ui-mcm-nav-0", "combat-midswing-1", "combat-face-front", "action-activate"):
            w, b = wq.vision_capture_size(label)
            self.assertEqual((1280, 720, True), (w, w * 9 // 16, b <= vision.MAX_IMAGE), label)
        self.assertEqual((wq.VISION_MAX_W, wq.VISION_MAX_B), wq.vision_capture_size("action-third_person"))

    def test_ce15_sunlit_translucent_console_band(self):
        f = _slc.sample_frame
        grid = [55.0] * 64 + [52.0] * 16 + [30.0] * 16 + [10.0] * 16 + [13.7] * 16 + [11.5] * 16
        mic = {"path": "fake/m.png", "image": {"mean_luma": 36.0, "spread_luma": 18.0, "grid_size": [16, 9], "grid": grid}}
        p, pp = wq._console_open_proof(f("b"), mic, mic, LOADED), wq._postload_console_panel_proof(mic)
        self.assertEqual(("darkening", "OPEN_PROOF", False), (p["direction"], p["reason"], pp["panel_detected"]))
        self.assertGreaterEqual(pp["separator_step"], 3.0)
        self.assertTrue(pp["separator_band_ratio"] <= 0.93 and pp["bottom_to_top_ratio"] <= 0.78, pp)
        for name, fn in (("shadow", lambda i, v: v - 10.0), ("brighten", lambda i, v: v + 10.0),
                         ("mixed", lambda i, v: v + 10.0 if i % 2 else v - 10.0)):
            g = _slc._mod_grid(f(name), fn)
            self.assertEqual("CONSOLE_STATE_UNCERTAIN", wq._console_open_proof(f("b"), g, g, LOADED)["reason"], name)

    def test_ce16_mhufb001_shift_jis_smart_quotes(self):
        for raw, txt in ((b"I always said \x81eRelease me\x81f, friend.", "I always said 'Release me', friend."),
                         (b"near Journeyman\x81fs Nook.", "near Journeyman's Nook.")):
            self.assertEqual((txt, False), (tr.decode_text(raw), tr._raw_untrusted(raw, txt)), raw)
        kana = "「アイアンソード」".encode("cp932")
        for raw in (b"I said \x81eHello\x81f \x82\xa0 there friend", b"\x93\xfa\x96\x7b\x8c\xea", kana):
            self.assertTrue(tr._raw_untrusted(raw), raw)

    def test_ce17_update_esm_0x30d2_partial_english_book(self):
        prose = ("The Daedric Scourge of the Archmage Syrabane is one of the most popular relics of myth and fable. "
                 "In Tamriel's ancient history, Syrabane saved all of the continent by judicious use of his ring "
                 "and the power it gave him over the forces of magic and the wills of men.")
        part, en = f"<p>魔族災禍</p>[pagebreak]<p>{prose}</p>", f"<p>Daedric Scourge</p>[pagebreak]<p>{prose}</p>"
        body = "</p>[pagebreak]<p>{0}災禍是大法師賽拉班最受歡迎的神話聖物之一。</p>"
        cn_map, en_map = {7: ("<p>魔族災禍" + body.format("魔族")).encode()}, {7: en.encode()}
        got = tr._repair_string(7, part.encode(), {}, cn_map, en_map)
        self.assertEqual("<p>魔神災禍" + body.format("魔神"), got)
        pages = "".join(f"[pagebreak]<p>第{i}頁，死靈法師之王的故事。</p>" for i in range(15))
        book = "<p>蛆蟲之王 曼尼馬克</p>" + pages + "<p>Mannimarco Arkay</p>"
        en9 = ("<p>King of Worms</p>" + "[pagebreak]<p>Page.</p>" * 15).encode()
        self.assertIsNone(tr._repair_string(9, book.encode(), {}, {9: book.replace("[pagebreak]", "").encode()}, {9: en9}))

    def test_ce18_wrld_parent_not_reasserted_without_children(self):
        self.replay(_cp, "ConflictPatchFinalWinnerTests.test_patch_won_parent_borrowed_not_reasserted")

    def test_ce19_ied_cht_order_and_compass_preset(self):
        entries = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))["entries"]
        prio = {e["name"]: e.get("priority") for e in entries if e["name"].startswith(IED)}
        self.assertLess(prio[IED + "Routine22 Delta"], prio[IED + "Taiwan Traditional Chinese 1.7.4"])
        presets = json.loads((ROOT / "config" / "mcm-presets.json").read_text(encoding="utf-8"))
        self.assertIn("Display", presets["CompassNavigationOverhaul"])

    def test_ce20_rtx5090_c1_fg_rollback_vrr_and_reflex(self):
        r = _c1.Ladder({"ultra": 60}, {"ultra": 90}).go()  # FG frame time above the ratio
        got = (r["status"], r["reason"], r["fg_rollback"], r["selected_fg"], r["fg_ab"]["status"])
        self.assertEqual(("PASS", "C1_PASS_FG_OFF", True, False, "FAIL"), got)
        self.assertEqual((235, 117), (hw.vrr_frame_cap(240, False), hw.vrr_frame_cap(240, True)))
        self.replay(_tune, "TuneSmoke.test_c1_fg_off_winner_caps_vrr_at_refresh_minus_5_with_nvidia_reflex",
                    "TuneSmoke.test_older_cs_without_markers_and_144hz_preset_fg")

    def test_ce21_receipt_gates_mohidden_and_renew(self):
        self.replay(_m4, "PromotionReceiptTests.test_each_gate_rejects_its_own_breach", "BsaPackerTests.test_classify_and_raw",
                    "M4CliTests.test_build_pipeline_renew_impact_and_pack_bsa")

    def test_ce22a_mod_health_verdict_and_diagnosis(self):
        choices = ("mod_healthy", "unknown_spam", "english_or_rawkey", "tofu_glyph", "ui_overlap_or_broken", "visual_artifact")
        self.assertEqual(choices, tuple(uiqa.MOD_HEALTH_CHOICES))
        self.assertEqual(set(choices[1:]), set(uiqa.MOD_HEALTH_DIAGNOSIS))
        self.assertIn("moreHUD AHZShowIngredientWidget", uiqa.MOD_HEALTH_DIAGNOSIS["unknown_spam"]["culprits"])
        calls = []
        for choice in choices:
            def judge(path, q, opts, expected, **kw):
                calls.append((path, opts, expected))
                return {"status": "PASS" if choice == expected else "FAIL", "answer": {"choice": choice, "confidence": 0.9}}
            v = uiqa.mod_health_verdict({"path": "f.png"}, context="container_loot_hover", judge=judge)
            want = (choice, "container_loot_hover", uiqa.MOD_HEALTH_DIAGNOSIS.get(choice))
            self.assertEqual(want, (v["choice"], v["context"], v.get("diagnosis")))
        self.assertEqual(("f.png", uiqa.MOD_HEALTH_CHOICES, "mod_healthy"), calls[0])
        unknown = lambda *a, **k: {"status": "UNVERIFIED", "answer": None}
        low_conf = lambda *a, **k: {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": "unknown_spam", "confidence": 0.25}}
        for v in (uiqa.mod_health_verdict(None, judge=None), uiqa.mod_health_verdict({"path": "f.png"}, judge=unknown), uiqa.mod_health_verdict({"path": "f.png"}, judge=low_conf), uiqa.mod_health_verdict({"path": "f.png"}, judge=lambda *a, **k: None)):
            self.assertEqual(("UNVERIFIED", None), (v["status"], v.get("diagnosis")))
        run_src = (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8")
        # report-only: written once, never read by a gate
        self.assertEqual((1, 0), (run_src.count('res.setdefault("mod_health", {})'), run_src.count('res.get("mod_health")')))

    def test_ce22b_classify_community_url(self):
        cases = {"auto_direct": {"github.com": "github", "gitlab.com": "gitlab", "codeberg.org": "codeberg",
                                 "sourceforge.net": "sourceforge", "downloads.sourceforge.net": "sourceforge",
                                 "www.moddb.com": "moddb", "media.moddb.com": "moddb",
                                 "huggingface.co": "huggingface", "cdn-lfs.hf.co": "huggingface",
                                 "edge.forgecdn.net": "curseforge", "drive.usercontent.google.com": "google_drive"},
                 "nexus_api_or_click": {"www.nexusmods.com": "nexus", "api.nexusmods.com": "nexus",
                                        "cf-files.nexus-cdn.com": "nexus"},
                 "community_click_card": {"www.patreon.com": "patreon", "c10.patreonusercontent.com": "patreon",
                                          "cdn.discordapp.com": "discord", "www.afkmods.com": "afkmods",
                                          "www.reddit.com": "reddit", "www.9damaogames.com": "9dm",
                                          "www.9dmods.com": "9dm", "www.bilibili.com": "bilibili",
                                          "forum.gamer.com.tw": "bahamut", "mega.nz": "mega",
                                          "www.mediafire.com": "mediafire"}}
        for kind, hosts in cases.items():
            for host, plat in hosts.items():
                self.assertEqual((kind, host, plat), src.classify_community_url(f"https://{host.upper()}/a/b.7z"), host)
        for nsfw in ("www.loverslab.com", "arca.live"):
            self.assertEqual(("refused", nsfw, "nsfw_disabled"), src.classify_community_url(f"https://{nsfw}/a"), nsfw)
        self.assertEqual(("auto_direct", "gitlab.com", "gitlab"), src.classify_community_url("https://gitlab.com/a", closure={"hosts": ["GitLab.com"], "owner_page_hosts": [], "nexus_cdn_suffixes": []}))
        for url in ("http://gitlab.com/a", "https://1.2.3.4/a", "https://127.0.0.1/a", "https://[::1]/a", "https://u:p@gitlab.com/a",
                    "https://gitlab.com:8443/a", "https://evil.example/a", "https://gitlab.com.evil.example/a",
                    "https://evilgithub.com/a", "https://github.com.evil.com/a", "https://.nexus-cdn.com/a",
                    "https://evilnexus-cdn.com/a", "https://gitlab.com:x/a"):
            self.assertEqual(("refused", "unlisted"), src.classify_community_url(url)[::2], url)

    def test_ce23_cs20_sparse_settings_user_tune(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mo2, prof, ini, game = root / "mo2", root / "mo2/profiles/ModOps-Main", root / "ini", root / "game"
            for d in (prof, ini, game, root / "bak"): d.mkdir(parents=True, exist_ok=True)
            ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, ini=ini, game=game, profile="ModOps-Main", backups=root / "bak", catalogue=root / "cat.json")
            for rel, txt in (("mods/ef/SKSE/Plugins/EngineFixes.toml", "[Patches]\nbFormCaching = true\n"),
                             ("mods/dt/SKSE/Plugins/SSEDisplayTweaks.ini", "[Render]\nFullscreen = false\n")):
                p = ctx.mo2 / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(txt, encoding="utf-8")
            (ctx.profile_dir / "modlist.txt").write_text("+ef\n+dt\n+cs\n", encoding="utf-8")
            cs_p = ctx.mo2 / "mods" / "cs" / "SKSE" / "Plugins" / "CommunityShaders" / "SettingsUser.json"
            cs_p.parent.mkdir(parents=True, exist_ok=True)
            hw = {"gpu": "NVIDIA GeForce RTX 5090", "refresh_hz": 240, "width": 3840, "height": 2160, "vrr": True}
            cs_p.write_text(json.dumps({"Version": "2-0-6-0", "Upscaling": {"frameLimitMode": 0}}), encoding="utf-8")
            res = stab.tune(ctx, dry_run=True, hardware=hw, preset={})
            self.assertTrue(res["frame_generation"])
            self.assertEqual(117, res["framerate_limit"])
            cs_p.write_text(json.dumps({"Version": "1-9-1-0", "Upscaling": {"frameLimitMode": 0}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                stab.tune(ctx, dry_run=True, hardware=hw, preset={})

    def test_ce24_cs206_whiterun_sunlit_console_open_proof(self):
        # CS 2.0.6 Physical Sky sunlit cobblestone: row 5 drops -52 onto row 4 luma, rows 6-8 drop -127, rows 0-3 unchanged
        b_rows = [138, 112, 77, 57, 65, 114, 152, 110, 165]
        o_rows = [138, 112, 74, 58, 65, 62, 26, 25, 25]
        mk = lambda rows: {"path": "x.png", "image": {"mean_luma": sum(rows) / 9, "spread_luma": 30.0, "grid_size": [16, 9], "grid": [float(v + (c % 4) * 10) for v in rows for c in range(16)], "sample_count": 2304}, "window": {"foreground": True, "visible": True, "minimized": False, "width": 3840, "height": 2160}}
        ok = wq._console_open_proof(mk(b_rows), mk(o_rows), mk(o_rows), LOADED)
        self.assertEqual("OPEN_PROOF", ok["reason"])
        # Uniform global shadow must still be rejected as CONSOLE_STATE_UNCERTAIN
        shad = [max(0, v - 25) for v in b_rows]
        bad = wq._console_open_proof(mk(b_rows), mk(shad), mk(shad), LOADED)
        self.assertEqual("CONSOLE_STATE_UNCERTAIN", bad["reason"])

    def test_ce25_cs_gate_allows_intentional_fg_off_rollback(self):
        import modops_loggates as lg
        sample = "[00:01:00.000] [1] [I] CommunityShaders v2.0.6\n[00:01:01.000] [1] [I] [Upscaling] Installed hooks\n[00:01:02.000] [1] [I] [Streamline] DLSS is available\n"
        self.assertEqual("PASS", lg.gate_community_shaders(sample, expect_fg=False)["status"])
        self.assertEqual("UNVERIFIED", lg.gate_community_shaders(sample, expect_fg=True)["status"])

    def test_ce26_autogen_lod_enables_disabled_texgen_for_dyndolod(self):
        import modops_autogen as ag
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td)
            ml = prof / "modlist.txt"
            ml.write_text("+A\n-TexGen Output - E114\n-DynDOLOD Output - E115\n+B\n", encoding="utf-8")
            self.assertTrue(ag._enable_lod_mod(prof, "TexGen Output - E114"))
            self.assertEqual("+A\n+TexGen Output - E114\n-DynDOLOD Output - E115\n+B\n", ml.read_text(encoding="utf-8"))
            self.assertFalse(ag._enable_lod_mod(prof, "TexGen Output - E114"))

    def test_ce27_cs206_auto_exposure_paused_console_proof(self):
        # CS 2.0.6 eye adaptation raises rows 0-4 by +2.2 while rows 6-8 stay <= 0.4 inside the paused console
        b_rows = [138, 112, 77, 57, 65, 114, 152, 110, 165]
        o_rows = [138, 112, 74, 58, 65, 62, 26, 25, 25]
        p_rows = [140.2, 114.2, 76.2, 60.2, 67.2, 63.3, 26.3, 25.3, 25.3]
        mk = lambda rows: {"path": "x.png", "image": {"mean_luma": sum(rows) / 9, "spread_luma": 30.0, "grid_size": [16, 9], "grid": [float(v + (c % 4) * 10) for v in rows for c in range(16)], "sample_count": 2304}, "window": {"foreground": True, "visible": True, "minimized": False, "width": 3840, "height": 2160}}
        self.assertEqual("OPEN_PROOF", wq._console_open_proof(mk(b_rows), mk(o_rows), mk(p_rows), LOADED)["reason"])
        # Unpaused world moving inside rows 6-8 as well must still be rejected
        mv = [v + 2.0 for v in o_rows]
        self.assertEqual("CONSOLE_STATE_UNCERTAIN", wq._console_open_proof(mk(b_rows), mk(o_rows), mk(mv), LOADED)["reason"])

if __name__ == "__main__":
    unittest.main()
