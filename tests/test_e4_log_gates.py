"""E4: Papyrus stack, d3dx9_42 preload, CommunityShaders, CS zh_TW, NGIO grass cache and SKSE co-save log gates."""
import datetime as dt, os, shutil, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_loggates as gates

FIX, ALLOW = ROOT / "tests" / "fixtures" / "loggates_e4", gates.load_allowlists()
FILE_PROBE = r'File "[^"]*" does not exist or is not currently loaded'
ACF_SCRIPTS = "ACFRiftenModCompatibility|ACFFalkreathModCompatibility|ACFModCompatibility"
fixture = lambda name: (FIX / name).read_text(encoding="utf-8")

class Papyrus(unittest.TestCase):
    def test_live_clean_and_allowlist_scoping(self):
        live = fixture("papyrus_live_trim.log")
        row, clean, row2 = gates.gate_papyrus(live, {}), gates.gate_papyrus(fixture("papyrus_clean_trim.log"), ALLOW), gates.gate_papyrus(live, ALLOW)
        one = {"papyrus_stack_allowlist": [{"pattern": FILE_PROBE, "script": "ACFModCompatibility", "reason": "t"}]}
        scoped = {"papyrus_stack_allowlist": [{"pattern": FILE_PROBE, "script": ACF_SCRIPTS, "reason": "t"},
                                              {"pattern": r"Cannot call BlockActivation\(\) on a None object", "script": "KWFBlockActivation", "reason": "t"}]}
        self.assertEqual(("FAIL", "PAPYRUS_STACK_DUMP", 6, 6, "PASS", 0, "FAIL", 6, 1, "FAIL", 5, 6, 1),
                         (row["status"], row["reason"], row["stack_blocks"], row["unlisted_stack_blocks"], clean["status"], clean["stack_blocks"],
                          row2["status"], row2["stack_blocks"], row2["unlisted_stack_blocks"], gates.gate_papyrus(live, one)["status"],
                          gates.gate_papyrus(live, one)["unlisted_stack_blocks"],
                          gates.gate_papyrus(live, {"papyrus_stack_allowlist": [{"pattern": FILE_PROBE, "reason": "t"}]})["unlisted_stack_blocks"],
                          gates.gate_papyrus(live, scoped)["unlisted_stack_blocks"]))
        self.assertTrue(any('File "CFTO.esp"' in l for l in row["evidence"]) and clean["errors"] >= 1)

    def test_scoped_run_blocks(self):
        log = "\n".join(["[11/30/2026 - 09:31:00AM] error:  (FF000E72): does not have any 3d and so cannot be moved to.",
                         "stack:", '\t[ (FF000EB0)].ObjectReference.MoveToNode() - "<native>" Line ?',
                         '\t[ (FF000B0E)].critterMoth.PlaceDummyMarker() - "Critter.psc" Line ?',
                         "[11/30/2026 - 09:31:16AM] error: alias REL_Seeker1 on quest REL_SearchQuest (FE19ED62): Cannot clear a non-optional alias.",
                         "stack:", '\t[alias REL_Seeker1 on quest REL_SearchQuest (FE19ED62)].REL_SeekerScript.Clear() - "<native>" Line ?',
                         '\t[alias REL_Seeker1 on quest REL_SearchQuest (FE19ED62)].REL_SeekerScript.OnDeath() - "REL_SeekerScript.psc" Line ?', ""])
        firefly = "\n".join(["[12/01/2026 - 02:56:51AM] error: Cannot call Master() on a None object, aborting function call",
                             "stack:", '\t[ (FF0010A1)].Firefly.RequestMasterTickIn() - "Critter.psc" Line ?',
                             '\t[ (FF0010A1)].Firefly.OnTranslationFailed() - "Critter.psc" Line ?', ""])
        zia = lambda s: "\n".join(["[12/01/2026 - 01:34:07PM] error: Cannot call GetItemCount() on a None object, aborting function call",
                                   "stack:", f'\t[alias A on quest ZIA (3522932D)].{s}.BladeOwned() - "{s}.psc" Line ?',
                                   f'\t[alias A on quest ZIA (3522932D)].{s}.OnItemAdded() - "{s}.psc" Line ?', ""])
        self.assertEqual(("PASS", 1, 1, "PASS", 1, "PASS", "PASS", 1),
                         (gates.gate_papyrus(log, ALLOW)["status"], gates.gate_papyrus(log.replace("REL_SearchQuest", "OtherQuest"), ALLOW)["unlisted_stack_blocks"],
                          gates.gate_papyrus(log.replace("Cannot clear a non-optional alias", "Cannot call Stop() on a None object"), ALLOW)["unlisted_stack_blocks"],
                          gates.gate_papyrus(firefly, ALLOW)["status"], gates.gate_papyrus(firefly.replace("Firefly", "OtherCritter"), ALLOW)["unlisted_stack_blocks"],
                          gates.gate_papyrus(zia("zbb_v7_aliasscript"), ALLOW)["status"], gates.gate_papyrus(zia("ZSM_V7_AliasScript"), ALLOW)["status"],
                          gates.gate_papyrus(zia("Other_AliasScript"), ALLOW)["unlisted_stack_blocks"]))

    def test_third_party_window_dumps_and_unknown_format(self):
        block = lambda s: "\n".join(["[12/01/2026 - 01:34:07PM] error: Cannot call Foo() on a None object, aborting function call",
                                     "stack:", f'\t[ (FF001234)].{s}.Run() - "{s}.psc" Line ?', ""])
        r = gates.gate_papyrus(block("SomeModScript"), ALLOW)
        w = gates.gate_papyrus(fixture("papyrus_live_trim.log"), ALLOW, since=dt.datetime(2026, 11, 26))
        u = gates.gate_papyrus("no papyrus entries here\n", ALLOW)
        self.assertEqual(("PASS", 1, 0, "FAIL", "FAIL", "UNVERIFIED", "PAPYRUS_NO_ENTRIES_IN_WINDOW", "UNVERIFIED", "PAPYRUS_FORMAT_UNKNOWN"),
                         (r["status"], r["unlisted_stack_blocks"], r["blocking_stack_blocks"], gates.gate_papyrus(block("ModOpsQAScript"), ALLOW)["status"],
                          gates.gate_papyrus(block("SomeModScript") + '\t[ (FF001234)].ModOpsQAHelper.Run() - "ModOpsQAHelper.psc" Line ?\n', ALLOW)["status"],
                          w["status"], w["reason"], u["status"], u["reason"]))
        base = fixture("papyrus_clean_trim.log")
        for line in ("[11/25/2026 - 08:09:00PM] Suspended stack count is over our warning threshold, dumping stacks:",
                     "[11/25/2026 - 08:09:01PM] Dumping stack 4411:",
                     "[11/25/2026 - 08:09:00PM] error: Synthetic test line\nstack:\n\t<unknown self>.Test() - \"T.psc\""):
            self.assertEqual("FAIL", gates.gate_papyrus(base + line + "\n", ALLOW)["status"], line)

class EngineFixesPreload(unittest.TestCase):
    def test_preload_cases(self):
        ok = fixture("d3dx9_42_preload.log")
        r, r2, r3 = gates.gate_d3dx9_preload(ok), gates.gate_d3dx9_preload(ok.replace("\nsuccess\n", "\npreload failed\n")), gates.gate_d3dx9_preload("\n".join(l for l in ok.splitlines() if "registering preload hook" not in l))
        self.assertEqual(("PASS", "D3DX9_PRELOAD_OK", "success", "FAIL", "D3DX9_PRELOAD_FAILED", "UNVERIFIED", "D3DX9_PRELOAD_LINE_NOT_FOUND", "UNVERIFIED"),
                         (r["status"], r["reason"], r["evidence"][1], r2["status"], r2["reason"], r3["status"], r3["reason"],
                          gates.gate_d3dx9_preload(ok.replace("\nsuccess\n", "\nsomething\n"))["status"]))

class CommunityShaders(unittest.TestCase):
    def test_community_shaders_cases(self):
        clean = fixture("cs_clean_trim.log")
        padded = clean.replace("[62712]", "[5612 ]")
        r1, r2, r3, r4 = gates.gate_community_shaders(fixture("cs_live_trim.log")), gates.gate_community_shaders(clean), gates.gate_community_shaders(fixture("cs_unconfirmed_trim.log")), gates.gate_community_shaders(fixture("d3dx9_42_preload.log"))
        rp = gates.gate_community_shaders(padded)
        self.assertEqual(("FAIL", "CS_INIT_OR_COMPILE_ERROR", "PASS", "CS_CLEAN_ACTIVE", "UNVERIFIED", "CS_ACTIVE_NOT_CONFIRMED", "FAIL", "PASS", "CS_CLEAN_ACTIVE", "FAIL", "UNVERIFIED", "CS_FORMAT_UNKNOWN"),
                         (r1["status"], r1["reason"], r2["status"], r2["reason"], r3["status"], r3["reason"],
                          gates.gate_community_shaders(clean + "[20:09:00.000] [62712] [W] Shader compile failed for ImageSpace: test\n")["status"],
                          rp["status"], rp["reason"], gates.gate_community_shaders(padded + "[20:09:00.000] [5612 ] [E] Shader compile failed for ImageSpace: test\n")["status"],
                          r4["status"], r4["reason"]))
        self.assertTrue(any("EFFECTS11" in l for l in r1["evidence"]) and "frame_generation" in r3["detail"] and "upscaler" in r3["detail"])
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(ini=Path(tmp))
            (Path(tmp) / "SKSE").mkdir()
            log = Path(tmp) / "SKSE" / "CommunityShaders.log"
            self.assertFalse(gates.frame_generation_enabled(ctx, None))
            log.write_text(fixture("cs_unconfirmed_trim.log"), encoding="utf-8")
            self.assertFalse(gates.frame_generation_enabled(ctx, None))
            log.write_text(clean, encoding="utf-8")
            self.assertTrue(gates.frame_generation_enabled(ctx, None) and not gates.frame_generation_enabled(ctx, time.time() + 60))

    def test_appended_log_readers_judge_only_the_newest_session(self):
        head = "[10:45:55.780] [26868] [I] CommunityShaders v1-9-1-0\n"
        old = head + "[10:45:56.000] [26868] [E] Failed to create shader resource view\n[10:45:57.000] [26868] [I] [Frame Generation] Frame Generation enabled\n"
        log = old + head + "[11:00:00.000] [26868] [I] [Streamline] DLSS is available\n" + CS_CHT  # session 1: error + FG on; session 2: clean, FG off
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "SKSE").mkdir()
            (Path(tmp) / "SKSE" / "CommunityShaders.log").write_text(log, encoding="utf-8")
            fg = gates.frame_generation_enabled(SimpleNamespace(ini=Path(tmp)), None)
        cs, cht, pl = gates.gate_community_shaders(log), gates.gate_cs_cht(log), gates.parse_log(log)
        self.assertEqual(("UNVERIFIED", "frame_generation", "PASS", False, [], "1-9-1-0"), (cs["status"], cs["detail"], cht["status"], fg, pl["errors"], pl["version"]))
        self.assertEqual(("FAIL", 1), (gates.gate_community_shaders(old)["status"], len(gates.parse_log(old)["errors"])))

class SkseCosave(unittest.TestCase):
    def test_cosave_cases(self):
        text = fixture("skse64_cosave_trim.log")
        bad = text.replace("(7 -> 7)", "(255 -> 255)", 1)
        r = gates.gate_skse_cosave("nothing relevant\n")
        self.assertEqual(([], "PASS", ["(255 -> 255)\tEmbers XD.esm"], "FAIL", "FAIL", "UNVERIFIED", "SKSE_PLUGIN_LIST_NOT_FOUND", "UNVERIFIED", []),
                         (gates.skse_cosave_problems(text), gates.gate_skse_cosave(text)["status"], gates.skse_cosave_problems(bad),
                          gates.gate_skse_cosave(bad)["status"], gates.gate_skse_cosave(text.replace("(7 -> 7)", "(65535 -> 65535)", 1))["status"],
                          r["status"], r["reason"], gates.gate_skse_cosave("")["status"], gates.skse_cosave_problems("")))

CS_CHT = ("[10:45:55.793] [26868] [I] [I18n] Initialized. Locale: en  |  11 available locale(s)  |  2282 fallback keys\n"  # live 1.7.104 CommunityShaders 1.9.1 lines
          "[10:45:55.798] [26868] [I] [I18n] Switched to locale 'zh_TW'.\n"
          "[10:46:22.192] [26868] [W] [I18n] No supplemental CJK font path candidates for locale display 'es': Espa\u00f1ol\n"
          "[10:46:22.223] [26868] [I] [I18n] Rebuilt font atlas with locale glyph support for 'zh_TW'\n")
NGIO = ("[10:45:56:215][info] NGIO-NG v2-0-3-0\n[10:45:56:216][info] Grass Cache Helper NG detected.\n"  # live NGIO-NG 2.0.3 lines
        "[10:46:22:317][info] Grass Cache is Enabled. PrecacheGrass.txt is not detected, assuming normal usage.\n"
        "[10:46:43:511][info] Indexed 61732 grass cache files for 64 worldspaces in 2578.9 ms\n")

class ChtAndGrassRuntime(unittest.TestCase):
    def test_cs_cht_locale_gate(self):
        rows = [gates.gate_cs_cht(t) for t in (CS_CHT, CS_CHT.replace("Switched to locale 'zh_TW'", "Switched to locale 'en'"), CS_CHT.split("[10:46:22.223]")[0],
                                               CS_CHT + "[10:46:22.230] [26868] [W] [I18n] No supplemental CJK font path candidates for locale display 'zh_TW'\n",
                                               CS_CHT + "[10:46:23.000] [26868] [E] Failed to create shader resource view\n", "no timestamps\n")]
        self.assertEqual([("PASS", "CS_CHT_ACTIVE"), ("UNVERIFIED", "CS_CHT_NOT_CONFIRMED"), ("UNVERIFIED", "CS_CHT_NOT_CONFIRMED"), ("FAIL", "CS_CHT_INIT_ERROR"),
                          ("FAIL", "CS_CHT_INIT_ERROR"), ("UNVERIFIED", "CS_FORMAT_UNKNOWN")], [(r["status"], r["reason"]) for r in rows])
        self.assertEqual("locale=zh_TW cjk_atlas=True problems=0", rows[0]["evidence"][0])
        head, dbg = "[10:45:55.780] [26868] [I] CommunityShaders v1-9-1-0\n", "[10:46:23.000] [26868] [D] [I18n] zh_TW shader compile failed, retrying\n"
        bad = CS_CHT + "[10:46:23.000] [26868] [E] Failed to create shader resource view\n"
        self.assertEqual(["PASS", "PASS", "FAIL"], [gates.gate_cs_cht(t)["status"] for t in (CS_CHT + dbg, head + bad + head + CS_CHT, head + CS_CHT + head + bad)])  # [D] lines never fail; only the newest session counts

    def test_grass_cache_gate(self):
        rows = [gates.gate_grass_cache(t) for t in (NGIO, NGIO + "[10:47:00:000][error] Failed to load grass cache file\n", NGIO + "[10:48:00:000][info] Game appears to have frozen\n",
                                                    NGIO.replace("Indexed 61732", "Indexed 0"), NGIO.replace("Grass Cache Helper NG detected.", ""), "")]
        self.assertEqual([("PASS", "GRASS_CACHE_LOADED", "VERIFIED"), ("FAIL", "GRASS_CACHE_RUNTIME_ERROR", "UNVERIFIED"), ("FAIL", "GRASS_CACHE_RUNTIME_ERROR", "UNVERIFIED")]
                         + [("UNVERIFIED", "GRASS_CACHE_NOT_CONFIRMED", "UNVERIFIED")] * 3, [(r["status"], r["reason"], r["runtime_evidence"]) for r in rows])
        self.assertEqual("helper=True enabled=True indexed_files=61732 worldspaces=64 errors=0", rows[0]["evidence"][0])
        failed = NGIO + "[10:47:00:000][error] Failed to load grass cache file\n"
        self.assertEqual(["PASS", "FAIL"], [gates.gate_grass_cache(t)["status"] for t in (failed + NGIO, NGIO + failed)])  # appended NGIO-NG.log: the newest session only

class EvaluateE4(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="e4-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.ini, self.game = self.tmp / "MyGames", self.tmp / "Game"
        for path, name in ((self.ini / "Logs" / "Script" / "Papyrus.0.log", "papyrus_live_trim.log"), (self.ini / "SKSE" / "CommunityShaders.log", "cs_clean_trim.log"),
                           (self.ini / "SKSE" / "skse64.log", "skse64_cosave_trim.log"), (self.game / "d3dx9_42.log", "d3dx9_42_preload.log")):
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIX / name, path)
        self.ctx, self.launched, now = SimpleNamespace(ini=str(self.ini), game=str(self.game)), dt.datetime(2026, 11, 25).timestamp(), time.time()
        for p in self.tmp.rglob("*.log"): os.utime(p, (now, now))
    def test_evaluate_e4_gates_missing_stale_and_error(self):
        rows = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)
        self.assertEqual(("FAIL", "PASS", "PASS", "PASS", True),
                         (rows["papyrus"]["status"], rows["engine_fixes_preload"]["status"], rows["community_shaders"]["status"],
                          rows["skse_cosave"]["status"], all(r["path"] for r in rows.values())))
        (self.game / "d3dx9_42.log").unlink()
        m = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)["engine_fixes_preload"]
        old = self.launched - 10 * 86400
        os.utime(self.ini / "SKSE" / "CommunityShaders.log", (old, old))
        s = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)["community_shaders"]
        self.ctx.ini = None
        self.assertEqual(("UNVERIFIED", "D3DX9_42_LOG_MISSING", "UNVERIFIED", "CS_STALE_LOG", True),
                         (m["status"], m["reason"], s["status"], s["reason"], all(r["status"] == "UNVERIFIED" for r in gates.evaluate_e4(self.ctx, None, allow=ALLOW).values())))

    def test_evaluate_e4_cht_and_grass_rows(self):
        rows = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)
        self.assertEqual((("UNVERIFIED", "GRASS_LOG_MISSING", "UNVERIFIED"), "UNVERIFIED"), ((rows["grass_cache"]["status"], rows["grass_cache"]["reason"], rows["grass_cache"]["runtime_evidence"]), rows["cs_cht"]["status"]))
        (log := self.ini / "SKSE" / "NGIO-NG.log").write_text(NGIO, encoding="utf-8")
        (self.ini / "SKSE" / "CommunityShaders.log").write_text(CS_CHT, encoding="utf-8")
        rows = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)
        self.assertEqual(("PASS", "VERIFIED", "PASS"), (rows["grass_cache"]["status"], rows["grass_cache"]["runtime_evidence"], rows["cs_cht"]["status"]))
        os.utime(log, (old := self.launched - 10 * 86400, old))
        g = gates.evaluate_e4(self.ctx, self.launched, allow=ALLOW)["grass_cache"]
        self.assertEqual(("UNVERIFIED", "GRASS_STALE_LOG", "UNVERIFIED", str(log)), (g["status"], g["reason"], g["runtime_evidence"], g["path"]))
