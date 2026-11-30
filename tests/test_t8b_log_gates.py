"""T8b: UI language check returns the English text, and the post-run log gates."""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_loggates as gates
import modops_uiqa as ui
import modops_vision as vision

ALLOW = gates.load_allowlists()


def fake_judge(choice, confidence, english=None):
    def judge(path, prompt, options, expected, **kw):
        if expected == "screen_ok":
            return {"status": "PASS", "reason": "VISION_EXPECTED",
                    "answer": {"choice": "screen_ok", "confidence": .95}}
        answer = {"choice": choice, "confidence": confidence}
        if english is not None:
            answer["english_text"] = english
        status = ("UNVERIFIED" if confidence < vision.THRESHOLD else
                  "PASS" if choice == expected else "FAIL")
        return {"status": status, "answer": answer,
                "reason": {"UNVERIFIED": "VISION_LOW_CONFIDENCE", "PASS": "VISION_EXPECTED",
                           "FAIL": "VISION_WRONG_CHOICE"}[status]}
    return judge


class EnglishText(unittest.TestCase):
    CHOICES = {"all_zh": "a", "some_english": "b"}

    def test_normalize_keeps_english_text(self):
        out = vision.normalize({"choice": "some_english", "confidence": .9, "reason": "r",
                                "english_text": ["Destruction", " Bless Home "]}, self.CHOICES)
        self.assertEqual(["Destruction", "Bless Home"], out["english_text"])

    def test_normalize_flattens_newlines(self):
        out = vision.normalize({"choice": "some_english", "confidence": .9, "reason": "r",
                                "english_text": ["A\n[ui] forged\r\nline", "  "]}, self.CHOICES)
        self.assertEqual(["A [ui] forged line"], out["english_text"])

    def test_normalize_without_list_unchanged(self):
        out = vision.normalize({"choice": "all_zh", "confidence": .9, "reason": "r"}, self.CHOICES)
        self.assertNotIn("english_text", out)

    def test_normalize_rejects_bad_shapes(self):
        for bad in ({"choice": "all_zh", "confidence": .9, "reason": "r", "english_text": "x"},
                    {"choice": "all_zh", "confidence": .9, "reason": "r", "english_text": [1]},
                    {"choice": "all_zh", "confidence": .9, "reason": "r", "other": 1}):
            with self.assertRaises(ValueError):
                vision.normalize(bad, self.CHOICES)

    def test_question_asks_for_the_list(self):
        prompts = {k: q for k, q, _c, _e in ui.question_parts("inventory")}
        self.assertIn("english_text", prompts["language"])

    def test_some_english_returns_strings(self):
        out = ui.ui_verdict({"path": "x.png"}, "magic",
                            judge=fake_judge("some_english", .93, ["Destruction", "Bless Home"]))
        self.assertEqual("FAIL", out["status"])
        self.assertEqual(["Destruction", "Bless Home"], out["english_text"])

    def test_all_zh_has_no_strings(self):
        out = ui.ui_verdict({"path": "x.png"}, "magic", judge=fake_judge("all_zh", .93, ["leaked"]))
        self.assertEqual("PASS", out["status"])
        self.assertNotIn("english_text", out)

    def test_threshold_unchanged_low_confidence_stays_unverified(self):
        out = ui.ui_verdict({"path": "x.png"}, "magic",
                            judge=fake_judge("some_english", .5, ["Lantern: Toggle"]))
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual(["Lantern: Toggle"], out["english_text"])

    def test_report_only_language_never_decides_but_lists(self):
        out = ui.ui_verdict({"path": "x.png"}, "magic", report_only=("language",),
                            judge=fake_judge("some_english", .93, ["Travel Lantern"]))
        self.assertEqual("PASS", out["status"])
        self.assertEqual(["Travel Lantern"], out["english_text"])

    def test_log_line_per_failed_screen(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            got = ui.log_english_text("magic", {"status": "FAIL", "english_text": ["A", "B"]})
            ui.log_english_text("map", {"status": "PASS"})
        self.assertEqual(["A", "B"], got)
        self.assertEqual("[ui] English text on screen magic: A | B\n", buf.getvalue())


def write(path, text, mtime=None):
    Path(path).write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


OAR_OK = ("[20:07:16.079] [1] [I] Creating replacement animations for Actors\\Ambient\\Hare\\...\n"
          "[20:07:16.080] [1] [W] Failed to dispatch message to MergeMapper\n")
BDI_OK = ('[20:07:16.218] [1] [W] Fail to Inject a event "Collision_Start" to graph "0_Master.hkb"\n'
          '[20:07:16.218] [1] [W] Fail to Inject a event "Collision_Cancel" to graph "1HM_Behavior.hkb"\n')
PANDORA_OK = (
    "WARN : Validator > defaultfemale~1hm_behavior > Duplicate Event > PIE > Index > 601 > SKIPPED\n"
    "WARN : FNIS Parser > Scan FNIS Animations > horse_rider in defaultmale > FAILED\n"
    "WARN : FNIS Parser > ProcessFNISAnimationsCreature > canine/OpenAnimationReplacer in wolfproject > FAILED\n"
    "WARN : Failed to detect parent process.System.IO.FileNotFoundException: Could not load file or "
    "assembly 'Vanara.PInvoke.Shared, Version=4.2.1.0'\n"
    "INFO : Pandora Mod 2 : BFCO - Attack Behavior - v.1.0.0\n")
TDM_LOG = ("[20:05:51.821] [1] [W] Failed to obtain Dodge Framework API\n"
           "[20:05:51.821] [1] [E] Failed to register messaging listener for SmoothCam\n"
           "[20:05:51.821] [1] [W] SmoothCamAPI::RequestInterface reported an error\n"
           "[20:05:51.821] [1] [W] Failed to obtain IDRC API\n"
           "[20:05:51.821] [1] [I] Obtained TrueHUD API - 7ffc1ae60d88\n")


class LogGates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.launched = time.time() - 100
        self.fresh = time.time() - 10

    def put(self, name, text, mtime=None):
        write(self.dir / name, text, self.fresh if mtime is None else mtime)

    def run_all(self, **kw):
        pandora = self.dir / "Engine.log"
        return gates.evaluate(self.dir, self.launched, allow=ALLOW,
                              pandora_log=pandora if pandora.exists() else None, **kw)

    def good_logs(self):
        self.put("OpenAnimationReplacer.log", OAR_OK)
        self.put("BehaviorDataInjector.log", BDI_OK)
        self.put("TrueDirectionalMovement.log", TDM_LOG)
        write(self.dir / "Engine.log", PANDORA_OK)

    def test_everything_clean(self):
        self.good_logs()
        out = self.run_all(plugins={"truedirectionalmovement.dll", "truehud.dll"})
        self.assertEqual("PASS", out["status"], out)
        self.assertEqual("LOG_GATES_CLEAN", out["reason"])
        self.assertEqual("PASS", out["oar"]["status"])
        self.assertEqual(2, out["bdi"]["allowlisted"])
        self.assertEqual("PANDORA_WARN_ALLOWLISTED", out["pandora"]["reason"])
        self.assertEqual("TDM_API_CLEAN", out["tdm"]["reason"])  # no provider of a failed API installed

    def test_oar_error_line_blocks(self):
        self.good_logs()
        self.put("OpenAnimationReplacer.log", OAR_OK + "[20:07:17.000] [1] [E] Failed to parse config\n")
        out = self.run_all()
        self.assertEqual("OAR_LOG_GATE", out["reason"])
        self.assertEqual(1, out["oar"]["errors"])

    def test_oar_without_replacement_block_blocks(self):
        self.good_logs()
        self.put("OpenAnimationReplacer.log",
                 "[20:07:16.079] [1] [I] Time spent creating replacement animations for X: 5ms\n")
        out = self.run_all()
        self.assertEqual("OAR_LOG_GATE", out["reason"])
        self.assertEqual(0, out["oar"]["replacement_blocks"])

    def test_stale_and_missing_oar_log_block(self):
        self.good_logs()
        self.put("OpenAnimationReplacer.log", OAR_OK, mtime=self.launched - 500)
        self.assertEqual("OAR_LOG_GATE", self.run_all()["reason"])
        (self.dir / "OpenAnimationReplacer.log").unlink()
        out = self.run_all()
        self.assertEqual("LOG_MISSING", out["oar"]["detail"])

    def test_disabled_plugins_are_not_applicable(self):
        out = self.run_all(oar=False, bdi=False, tdm=False)
        self.assertEqual("PASS", out["status"])
        self.assertEqual("N/A", out["oar"]["status"])
        self.assertEqual("N/A", out["pandora"]["status"])

    def test_bdi_new_pair_is_a_regression(self):
        self.good_logs()
        self.put("BehaviorDataInjector.log", BDI_OK
                 + '[20:07:16.300] [1] [W] Fail to Inject a event "BFCO_NewEvent" to graph "0_Master.hkb"\n')
        out = self.run_all()
        self.assertEqual("BDI_LOG_GATE", out["reason"])
        self.assertEqual([{"kind": "event", "event": "BFCO_NewEvent", "graph": "0_Master.hkb"}],
                         out["bdi"]["regressions"])

    def test_bdi_variable_failure_is_a_regression(self):
        self.good_logs()
        self.put("BehaviorDataInjector.log", BDI_OK
                 + '[1] [1] [W] Fail to Inject a variable "BFCO_ComboLocked" to graph "0_Master.hkb"\n')
        out = self.run_all()
        self.assertEqual("BDI_LOG_GATE", out["reason"])
        self.assertEqual("variable", out["bdi"]["regressions"][0]["kind"])

    def test_bdi_event_baseline_does_not_cover_a_variable_of_the_same_name(self):
        self.good_logs()
        self.put("BehaviorDataInjector.log",
                 '[1] [1] [W] Fail to Inject a variable "Collision_Start" to graph "0_Master.hkb"\n')
        self.assertEqual("BDI_LOG_GATE", self.run_all()["reason"])

    def test_bdi_error_and_parser_failure_lines_are_regressions(self):
        for line in ("[1] [1] [E] something broke\n",
                     "[1] [1] [I] DKU_C: Parser#3: Loading failed! -> bad json\n"):
            self.good_logs()
            self.put("BehaviorDataInjector.log", BDI_OK + line)
            out = self.run_all()
            self.assertEqual("BDI_LOG_GATE", out["reason"], line)
            self.assertEqual("error", out["bdi"]["regressions"][0]["kind"])

    def test_bdi_known_event_on_new_graph_is_a_regression(self):
        self.good_logs()
        self.put("BehaviorDataInjector.log",
                 '[1] [1] [W] Fail to Inject a event "Collision_Start" to graph "BrandNew.hkb"\n')
        self.assertEqual("BDI_LOG_GATE", self.run_all()["reason"])

    def test_bdi_case_insensitive_and_duplicates(self):
        self.good_logs()
        self.put("BehaviorDataInjector.log", BDI_OK + BDI_OK.lower())
        out = self.run_all()
        self.assertEqual("PASS", out["status"])
        self.assertEqual(2, out["bdi"]["failures_seen"])

    def test_pandora_unlisted_warn_reported_but_not_blocking(self):
        self.good_logs()
        write(self.dir / "Engine.log", PANDORA_OK + "WARN : Something odd happened > SKIPPED\n")
        out = self.run_all()
        self.assertEqual("PASS", out["status"])
        self.assertEqual("PANDORA_WARN_UNLISTED", out["pandora"]["reason"])
        self.assertEqual(["WARN : Something odd happened > SKIPPED"], out["pandora"]["unlisted"])

    def test_pandora_failed_patch_blocks(self):
        self.good_logs()
        write(self.dir / "Engine.log", PANDORA_OK
              + 'WARN : Dispatcher > Mod "TK Dodge RE" > PackFile "x~y" > Apply > FAILED > Replace Text\n')
        out = self.run_all()
        self.assertEqual("PANDORA_LOG_GATE", out["reason"])
        self.assertEqual(1, len(out["pandora"]["blocking_lines"]))

    def test_pandora_error_line_blocks(self):
        self.good_logs()
        write(self.dir / "Engine.log", PANDORA_OK + "ERROR : Export failed for defaultmale\n")
        out = self.run_all()
        self.assertEqual("PANDORA_LOG_GATE", out["reason"])

    def test_pandora_unknown_fnis_folder_is_not_allowlisted(self):
        row = gates.gate_pandora(
            "WARN : FNIS Parser > Scan FNIS Animations > NewPack in defaultmale > FAILED\n"
            "WARN : FNIS Parser > ProcessFNISAnimationsCreature > troll/openAnimationReplacer in trollproject > FAILED\n",
            ALLOW)
        self.assertEqual(2, row["unlisted_count"])

    def test_pandora_warn_naming_active_patch_code_blocks(self):
        self.good_logs()
        write(self.dir / "Engine.log", PANDORA_OK + "WARN : tkuc could not be applied, FAILED\n")
        out = self.run_all(patch_codes=["tkuc"])
        self.assertEqual("PANDORA_LOG_GATE", out["reason"])

    def test_tdm_other_api_errors_reported_only(self):
        self.good_logs()
        self.put("TrueDirectionalMovement.log", TDM_LOG + "[1] [1] [E] Failed to obtain TrueHUD API\n")
        out = self.run_all()
        self.assertEqual("PASS", out["status"])
        self.assertIn("[E] Failed to obtain TrueHUD API", out["tdm"]["api_errors"])

    def test_live_style_allowlist_covers_every_current_warn_family(self):
        lines = [
            'WARN : Dispatcher > Mod "Assorted Behavior Fixes 3.4" > PackFile "firstperson~0_master" > '
            'Apply > FAILED > Replace Text at #0096/quadVariableValues',
            "WARN : Validator > defaultfemale~1hm_behavior > Duplicate Event > Voice_SpellFire_Event > Index > 574 > SKIPPED",
            "WARN : Validator > defaultfemale~1hm_behavior > Duplicate Event > Collision_AttackEnd > Index > 589 > SKIPPED",
            "WARN : FNIS Parser > Scan FNIS Animations > TKDodge in defaultfemale > FAILED",
            "WARN : FNIS Parser > ProcessFNISAnimationsCreature > draugr/dlc01 in draugrproject > FAILED",
            "WARN : FNISAA to OAR Builder > Missing animation file > meshes/actors/character/animations/"
            "XPMSE/xpe0_mt_sprintforward.hkx> SKIPPED"]
        row = gates.gate_pandora("\n".join(lines) + "\n", ALLOW)
        self.assertEqual(6, row["allowlisted"], row)
        self.assertEqual(0, row["unlisted_count"])

    def test_baseline_file_shape(self):
        pairs = gates.bdi_baseline_pairs(ALLOW)
        self.assertEqual(112, len(pairs))  # 105 character-graph pairs + 7 DraugrBehavior (L1 run 23)
        self.assertTrue(all(reason for reason in pairs.values()))
        self.assertTrue(all(item.get("reason") for item in ALLOW["pandora_warn_allowlist"]))

    def test_summary_lines_only_for_unclean_gates(self):
        self.good_logs()
        self.put("OpenAnimationReplacer.log", OAR_OK + "[1] [1] [E] boom\n")
        lines = gates.summary_lines(self.run_all())
        self.assertTrue(any("log gate oar" in line for line in lines))
        self.assertTrue(any("log gate tdm" in line for line in lines))
        self.assertFalse(any("log gate bdi" in line for line in lines))


class WorldHook(unittest.TestCase):
    def test_crash_and_fail_results_are_left_unchanged(self):
        import modops_worldqa as wq
        fake = {"status": "UNVERIFIED", "reason": "OAR_LOG_GATE", "blockers": ["OAR_LOG_GATE"]}
        orig = gates.evaluate_run
        gates.evaluate_run = lambda ctx, launched_at, **kw: fake
        try:
            for status in ("CRASH", "UNVERIFIED"):
                res = {"status": status, "reason": "KEEP", "game_closed": True}
                with contextlib.redirect_stdout(io.StringIO()):
                    wq._apply_log_gates(object(), res, 1.0, lambda *a, **k: self.fail("no finish"))
                self.assertEqual("KEEP", res["reason"])
                self.assertEqual(fake, res["log_gates"])
        finally:
            gates.evaluate_run = orig

    def test_gate_exception_blocks_a_pass(self):
        import modops_worldqa as wq
        res = {"status": "PASS", "game_closed": True}
        calls = []
        orig = gates.evaluate_run

        def boom(ctx, launched_at, **kw):
            raise TypeError("bad ctx")
        gates.evaluate_run = boom
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                wq._apply_log_gates(object(), res, 1.0,
                                    lambda reason, status=None, **k: calls.append((reason, status)))
        finally:
            gates.evaluate_run = orig
        self.assertEqual([("LOG_GATES_UNVERIFIED", "UNVERIFIED")], calls)

    def test_evaluate_run_never_raises_and_blocks(self):
        out = gates.evaluate_run(object(), 1.0)
        self.assertEqual(["LOG_GATES_UNVERIFIED"], out["blockers"])

    def test_skipped_gates_are_recorded(self):
        import modops_worldqa as wq
        res = {"status": "PASS", "game_closed": False}
        wq._apply_log_gates(object(), res, 5.0, lambda *a, **k: self.fail("no finish"))
        self.assertEqual("GAME_CLOSE_UNVERIFIED", res["log_gates"]["reason"])

    def test_blocking_gate_turns_pass_into_unverified(self):
        import modops_worldqa as wq
        res = {"status": "PASS", "game_closed": True}
        calls = []

        def finish(reason, status=None, **extra):
            calls.append((reason, status))
            res.update(status=status, reason=reason)
        fake = {"status": "UNVERIFIED", "reason": "OAR_LOG_GATE", "blockers": ["OAR_LOG_GATE"]}
        orig = gates.evaluate_run
        gates.evaluate_run = lambda ctx, launched_at, **kw: fake
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                wq._apply_log_gates(object(), res, 123.0, finish)
        finally:
            gates.evaluate_run = orig
        self.assertEqual([("OAR_LOG_GATE", "UNVERIFIED")], calls)
        self.assertEqual(fake, res["log_gates"])

    def test_no_gate_when_never_launched_or_game_still_open(self):
        import modops_worldqa as wq
        for launched, closed in ((0.0, True), (5.0, False)):
            res = {"status": "PASS", "game_closed": closed}
            wq._apply_log_gates(object(), res, launched, lambda *a, **k: self.fail("no finish"))
            self.assertEqual("N/A", res["log_gates"]["status"])


class CatalogueRules(unittest.TestCase):
    def test_six_patches_have_verify_rules(self):
        spec = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        verify = spec["pandora_patches"]["verify"]
        for code in ("abeef", "bseaf", "colisc", "gpma", "slwspr", "tpbgfx"):
            self.assertTrue(verify[code].get("graphs") or verify[code].get("key_strings")
                            or verify[code].get("no_check"), code)

    def test_rules_run_against_a_fake_output(self):
        import modops_pandora as pandora
        spec = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))["pandora_patches"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            blobs = {"0_Master": b"x ABF_EEM x", "mt_behavior": b"MT_DummyState",
                     "DraugrBehavior": b"1HM_MLh_Casting_Blend", "horsebehavior": b"GPMAOffsetBehavior",
                     "weapequip": b"behaviors\\1hm_locomotion.hkx"}
            for stem, blob in blobs.items():
                path = out / "meshes" / "actors" / "character" / "Behaviors" / (stem + ".hkx")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(blob)
            codes = ["abeef", "bseaf", "colisc", "gpma", "slwspr", "tpbgfx"]
            self.assertEqual(codes, pandora.verify_output(out, {"active": codes}, spec))
            (out / "meshes/actors/character/Behaviors/weapequip.hkx").write_bytes(b"nothing")
            with self.assertRaises(pandora.PandoraPatchMissing):
                pandora.verify_output(out, {"active": codes}, spec)

    def test_check_spec_accepts_the_rules_on_real_patch_layouts(self):
        """abeef and tpbgfx keep their graphs only under _1stperson/, which is not a graph folder."""
        import modops_pandora as pandora
        spec = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))["pandora_patches"]
        layouts = {"abeef": ["_1stperson/0_master/#1.txt", "_1stperson/1hm_behavior/#2.txt"],
                   "tpbgfx": ["_1stperson/mt_behavior/#1.txt"],
                   "bseaf": ["mt_behavior/#1.txt"],
                   "colisc": ["draugrbehavior/#1.txt", "animationdatasinglefile/DraugrProject~1/1.txt"],
                   "gpma": ["horsebehavior/#1.txt", "0_master/#2.txt"],
                   "slwspr": ["weapequip/#1.txt"]}
        with tempfile.TemporaryDirectory() as tmp:
            mods = Path(tmp)
            for code, files in layouts.items():
                root = mods / ("Mod " + code) / "Nemesis_Engine" / "mod" / code
                root.mkdir(parents=True)
                (root / "info.ini").write_text("name=" + code + "\nauto=null\n", encoding="utf-8")
                for rel in files:
                    path = root / rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("x", encoding="utf-8")
            patches = pandora.discover_patches(mods, [m.name for m in mods.iterdir()])
            self.assertEqual([], patches["abeef"]["graphs"])
            self.assertEqual([], patches["tpbgfx"]["graphs"])
            errors, unchecked = pandora.check_spec({"active": sorted(layouts), "patches": patches}, spec)
            self.assertEqual([], errors)
            self.assertEqual([], unchecked)
            # the earlier graph rule for abeef is what check_spec refuses
            bad = {"verify": {"abeef": {"graphs": ["0_master"]}}}
            errors, _ = pandora.check_spec({"active": ["abeef"], "patches": patches}, bad)
            self.assertEqual(1, len(errors))


if __name__ == "__main__":
    unittest.main()
