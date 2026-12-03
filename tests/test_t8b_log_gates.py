"""T8b: UI language check returns the English text, and the post-run log gates."""
import contextlib, io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_loggates as gates, modops_pandora as pandora, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq  # noqa: E402

ALLOW = gates.load_allowlists()
OAR_OK = ("[20:07:16.079] [1] [I] Creating replacement animations for Actors\\Ambient\\Hare\\...\n"
          "[20:07:16.080] [1] [W] Failed to dispatch message to MergeMapper\n")
BDI_OK = ('[20:07:16.218] [1] [W] Fail to Inject a event "Collision_Start" to graph "0_Master.hkb"\n'
          '[20:07:16.218] [1] [W] Fail to Inject a event "Collision_Cancel" to graph "1HM_Behavior.hkb"\n')
PANDORA_OK = ("WARN : Validator > defaultfemale~1hm_behavior > Duplicate Event > PIE > Index > 601 > SKIPPED\n"
              "WARN : FNIS Parser > Scan FNIS Animations > horse_rider in defaultmale > FAILED\n"
              "WARN : FNIS Parser > ProcessFNISAnimationsCreature > canine/OpenAnimationReplacer in wolfproject > FAILED\n"
              "WARN : Failed to detect parent process.System.IO.FileNotFoundException: Could not load file or assembly 'Vanara.PInvoke.Shared, Version=4.2.1.0'\n"
              "INFO : Pandora Mod 2 : BFCO - Attack Behavior - v.1.0.0\n")
TDM_LOG = ("[20:05:51.821] [1] [W] Failed to obtain Dodge Framework API\n[20:05:51.821] [1] [E] Failed to register messaging listener for SmoothCam\n"
           "[20:05:51.821] [1] [W] SmoothCamAPI::RequestInterface reported an error\n[20:05:51.821] [1] [W] Failed to obtain IDRC API\n"
           "[20:05:51.821] [1] [I] Obtained TrueHUD API - 7ffc1ae60d88\n")

def fake_judge(choice, confidence, english=None):
    def judge(path, prompt, options, expected, **kw):
        if expected == "screen_ok":
            return {"status": "PASS", "reason": "VISION_EXPECTED", "answer": {"choice": "screen_ok", "confidence": .95}}
        st = "UNVERIFIED" if confidence < vision.THRESHOLD else "PASS" if choice == expected else "FAIL"
        return {"status": st, "answer": {"choice": choice, "confidence": confidence, **({"english_text": english} if english is not None else {})},
                "reason": {"UNVERIFIED": "VISION_LOW_CONFIDENCE", "PASS": "VISION_EXPECTED", "FAIL": "VISION_WRONG_CHOICE"}[st]}
    return judge

class LogGatesAndVisionTests(unittest.TestCase):
    CHOICES = {"all_zh": "a", "some_english": "b"}
    def test_vision_english_text_and_world_hook(self):
        self.assertEqual((["Destruction", "Bless Home"], ["A [ui] forged line"], False),
                         (vision.normalize({"choice": "some_english", "confidence": .9, "reason": "r", "english_text": ["Destruction", " Bless Home "]}, self.CHOICES)["english_text"],
                          vision.normalize({"choice": "some_english", "confidence": .9, "reason": "r", "english_text": ["A\n[ui] forged\r\nline", "  "]}, self.CHOICES)["english_text"],
                          "english_text" in vision.normalize({"choice": "all_zh", "confidence": .9, "reason": "r"}, self.CHOICES)))
        for bad in ({"english_text": "x"}, {"english_text": [1]}, {"other": 1}):
            with self.assertRaises(ValueError):
                vision.normalize({"choice": "all_zh", "confidence": .9, "reason": "r", **bad}, self.CHOICES)
        self.assertIn("english_text", {k: q for k, q, _c, _e in ui.question_parts("inventory")}["language"])
        o1 = ui.ui_verdict({"path": "x.png"}, "magic", judge=fake_judge("some_english", .93, ["Destruction", "Bless Home"]))
        o2 = ui.ui_verdict({"path": "x.png"}, "magic", judge=fake_judge("all_zh", .93, ["leaked"]))
        o3 = ui.ui_verdict({"path": "x.png"}, "magic", judge=fake_judge("some_english", .5, ["Lantern: Toggle"]))
        o4 = ui.ui_verdict({"path": "x.png"}, "magic", report_only=("language",), judge=fake_judge("some_english", .93, ["Travel Lantern"]))
        self.assertEqual((("FAIL", ["Destruction", "Bless Home"]), ("PASS", False), ("UNVERIFIED", ["Lantern: Toggle"]), ("PASS", ["Travel Lantern"])),
                         ((o1["status"], o1["english_text"]), (o2["status"], "english_text" in o2), (o3["status"], o3["english_text"]), (o4["status"], o4["english_text"])))
        with contextlib.redirect_stdout(buf := io.StringIO()):
            got = ui.log_english_text("magic", {"status": "FAIL", "english_text": ["A", "B"]})
            ui.log_english_text("map", {"status": "PASS"})
        self.assertEqual((["A", "B"], "[ui] English text on screen magic: A | B\n"), (got, buf.getvalue()))
        fake = {"status": "UNVERIFIED", "reason": "OAR_LOG_GATE", "blockers": ["OAR_LOG_GATE"]}
        with mock.patch.object(gates, "evaluate_run", return_value=fake), contextlib.redirect_stdout(io.StringIO()):
            for status in ("CRASH", "UNVERIFIED"):
                res = {"status": status, "reason": "KEEP", "game_closed": True}
                wq._apply_log_gates(object(), res, 1.0, lambda *a, **k: self.fail("no finish"))
                self.assertEqual(("KEEP", fake), (res["reason"], res["log_gates"]))
            res_p, calls_p = {"status": "PASS", "game_closed": True}, []
            wq._apply_log_gates(object(), res_p, 123.0, lambda r, status=None, **e: calls_p.append((r, status)) or res_p.update(status=status, reason=r))
            self.assertEqual(([("OAR_LOG_GATE", "UNVERIFIED")], fake), (calls_p, res_p["log_gates"]))
        calls_e = []
        with mock.patch.object(gates, "evaluate_run", side_effect=TypeError("bad ctx")), contextlib.redirect_stdout(io.StringIO()):
            wq._apply_log_gates(object(), {"status": "PASS", "game_closed": True}, 1.0, lambda r, status=None, **k: calls_e.append((r, status)))
        res_open, res_zero = {"status": "PASS", "game_closed": False}, {"status": "PASS", "game_closed": True}
        wq._apply_log_gates(object(), res_open, 5.0, lambda *a, **k: self.fail("no finish"))
        wq._apply_log_gates(object(), res_zero, 0.0, lambda *a, **k: self.fail("no finish"))
        self.assertEqual(([("LOG_GATES_UNVERIFIED", "UNVERIFIED")], ["LOG_GATES_UNVERIFIED"], ("N/A", "GAME_CLOSE_UNVERIFIED"), "N/A"),
                         (calls_e, gates.evaluate_run(object(), 1.0)["blockers"], (res_open["log_gates"]["status"], res_open["log_gates"]["reason"]), res_zero["log_gates"]["status"]))

    def test_oar_bdi_pandora_tdm_and_catalogue_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, launched, fresh = Path(tmp), time.time() - 100, time.time() - 10
            put = lambda nm, txt, mt=None: (p := d / nm, p.write_text(txt, encoding="utf-8"), os.utime(p, (fresh if mt is None else mt, fresh if mt is None else mt)))
            run_all = lambda **kw: gates.evaluate(d, launched, allow=ALLOW, pandora_log=(d / "Engine.log") if (d / "Engine.log").exists() else None, **kw)
            good_logs = lambda: (put("OpenAnimationReplacer.log", OAR_OK), put("BehaviorDataInjector.log", BDI_OK), put("TrueDirectionalMovement.log", TDM_LOG), (d / "Engine.log").write_text(PANDORA_OK, encoding="utf-8"))
            na = run_all(oar=False, bdi=False, tdm=False)
            self.assertEqual(("PASS", "N/A", "N/A"), (na["status"], na["oar"]["status"], na["pandora"]["status"]))
            good_logs()
            clean = run_all(plugins={"truedirectionalmovement.dll", "truehud.dll"})
            self.assertEqual(("PASS", "LOG_GATES_CLEAN", "PASS", 2, "PANDORA_WARN_ALLOWLISTED", "TDM_API_CLEAN"),
                             (clean["status"], clean["reason"], clean["oar"]["status"], clean["bdi"]["allowlisted"], clean["pandora"]["reason"], clean["tdm"]["reason"]))
            put("OpenAnimationReplacer.log", OAR_OK + "[20:07:17.000] [1] [E] Failed to parse config\n")
            e_oar = run_all()
            slines = gates.summary_lines(e_oar)
            self.assertTrue((e_oar["reason"], e_oar["oar"]["errors"]) == ("OAR_LOG_GATE", 1) and any("log gate oar" in x for x in slines)
                            and any("log gate tdm" in x for x in slines) and not any("log gate bdi" in x for x in slines))
            put("OpenAnimationReplacer.log", "[20:07:16.079] [1] [I] Time spent creating replacement animations for X: 5ms\n")
            self.assertEqual(("OAR_LOG_GATE", 0), (run_all()["reason"], run_all()["oar"]["replacement_blocks"]))
            put("OpenAnimationReplacer.log", OAR_OK, launched - 500)
            self.assertEqual("OAR_LOG_GATE", run_all()["reason"])
            (d / "OpenAnimationReplacer.log").unlink()
            self.assertEqual("LOG_MISSING", run_all()["oar"]["detail"])
            good_logs()
            put("BehaviorDataInjector.log", BDI_OK + '[20:07:16.300] [1] [W] Fail to Inject a event "BFCO_NewEvent" to graph "0_Master.hkb"\n')
            b1 = run_all()
            self.assertEqual(("BDI_LOG_GATE", [{"kind": "event", "event": "BFCO_NewEvent", "graph": "0_Master.hkb"}]), (b1["reason"], b1["bdi"]["regressions"]))
            for bdi_bad, kind in (('[1] [1] [W] Fail to Inject a variable "BFCO_ComboLocked" to graph "0_Master.hkb"\n', "variable"),
                                  ('[1] [1] [W] Fail to Inject a variable "Collision_Start" to graph "0_Master.hkb"\n', "variable"),
                                  ("[1] [1] [E] something broke\n", "error"), ("[1] [1] [I] DKU_C: Parser#3: Loading failed! -> bad json\n", "error"),
                                  ('[1] [1] [W] Fail to Inject a event "Collision_Start" to graph "BrandNew.hkb"\n', "event")):
                put("BehaviorDataInjector.log", BDI_OK + bdi_bad)
                r = run_all()
                self.assertEqual(("BDI_LOG_GATE", kind), (r["reason"], r["bdi"]["regressions"][0]["kind"]))
            put("BehaviorDataInjector.log", BDI_OK + BDI_OK.lower())
            self.assertEqual(("PASS", 2), (run_all()["status"], run_all()["bdi"]["failures_seen"]))
            good_logs()
            (d / "Engine.log").write_text(PANDORA_OK + "WARN : Something odd happened > SKIPPED\n", encoding="utf-8")
            pw = run_all()
            self.assertEqual(("PASS", "PANDORA_WARN_UNLISTED", ["WARN : Something odd happened > SKIPPED"]), (pw["status"], pw["pandora"]["reason"], pw["pandora"]["unlisted"]))
            for pbad, kw in ((PANDORA_OK + 'WARN : Dispatcher > Mod "TK Dodge RE" > PackFile "x~y" > Apply > FAILED > Replace Text\n', {}),
                             (PANDORA_OK + "ERROR : Export failed for defaultmale\n", {}), (PANDORA_OK + "WARN : tkuc could not be applied, FAILED\n", {"patch_codes": ["tkuc"]})):
                (d / "Engine.log").write_text(pbad, encoding="utf-8")
                self.assertEqual("PANDORA_LOG_GATE", run_all(**kw)["reason"])
            good_logs()
            put("TrueDirectionalMovement.log", TDM_LOG + "[1] [1] [E] Failed to obtain TrueHUD API\n")
            td = run_all()
            self.assertTrue(td["status"] == "PASS" and "[E] Failed to obtain TrueHUD API" in td["tdm"]["api_errors"])
            self.assertEqual(2, gates.gate_pandora("WARN : FNIS Parser > Scan FNIS Animations > NewPack in defaultmale > FAILED\nWARN : FNIS Parser > ProcessFNISAnimationsCreature > troll/openAnimationReplacer in trollproject > FAILED\n", ALLOW)["unlisted_count"])
            live = gates.gate_pandora("\n".join([
                'WARN : Dispatcher > Mod "Assorted Behavior Fixes 3.4" > PackFile "firstperson~0_master" > Apply > FAILED > Replace Text at #0096/quadVariableValues',
                "WARN : Validator > defaultfemale~1hm_behavior > Duplicate Event > Voice_SpellFire_Event > Index > 574 > SKIPPED",
                "WARN : Validator > defaultfemale~1hm_behavior > Duplicate Event > Collision_AttackEnd > Index > 589 > SKIPPED",
                "WARN : FNIS Parser > Scan FNIS Animations > TKDodge in defaultfemale > FAILED",
                "WARN : FNIS Parser > ProcessFNISAnimationsCreature > draugr/dlc01 in draugrproject > FAILED",
                "WARN : FNISAA to OAR Builder > Missing animation file > meshes/actors/character/animations/XPMSE/xpe0_mt_sprintforward.hkx> SKIPPED"]) + "\n", ALLOW)
            pairs = gates.bdi_baseline_pairs(ALLOW)
            self.assertTrue((live["allowlisted"], live["unlisted_count"], len(pairs)) == (6, 0, 112) and all(pairs.values()) and all(i.get("reason") for i in ALLOW["pandora_warn_allowlist"]))
            spec = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["pandora_patches"]
            codes = ["abeef", "bseaf", "colisc", "gpma", "slwspr", "tpbgfx"]
            self.assertTrue(all(spec["verify"][c].get("graphs") or spec["verify"][c].get("key_strings") or spec["verify"][c].get("no_check") for c in codes))
            out = d / "out"
            for stem, blob in {"0_Master": b"x ABF_EEM x", "mt_behavior": b"MT_DummyState", "DraugrBehavior": b"1HM_MLh_Casting_Blend", "horsebehavior": b"GPMAOffsetBehavior", "weapequip": b"behaviors\\1hm_locomotion.hkx"}.items():
                (out / "meshes/actors/character/Behaviors").mkdir(parents=True, exist_ok=True)
                (out / "meshes/actors/character/Behaviors" / (stem + ".hkx")).write_bytes(blob)
            self.assertEqual(codes, pandora.verify_output(out, {"active": codes}, spec))
            (out / "meshes/actors/character/Behaviors/weapequip.hkx").write_bytes(b"nothing")
            with self.assertRaises(pandora.PandoraPatchMissing):
                pandora.verify_output(out, {"active": codes}, spec)
            mods = d / "mods"
            layouts = {"abeef": ["_1stperson/0_master/#1.txt", "_1stperson/1hm_behavior/#2.txt"], "tpbgfx": ["_1stperson/mt_behavior/#1.txt"],
                       "bseaf": ["mt_behavior/#1.txt"], "colisc": ["draugrbehavior/#1.txt", "animationdatasinglefile/DraugrProject~1/1.txt"],
                       "gpma": ["horsebehavior/#1.txt", "0_master/#2.txt"], "slwspr": ["weapequip/#1.txt"]}
            for code, files in layouts.items():
                rt = mods / ("Mod " + code) / "Nemesis_Engine/mod" / code
                rt.mkdir(parents=True)
                (rt / "info.ini").write_text(f"name={code}\nauto=null\n", encoding="utf-8")
                for rel in files:
                    (rt / rel).parent.mkdir(parents=True, exist_ok=True)
                    (rt / rel).write_text("x", encoding="utf-8")
            patches = pandora.discover_patches(mods, [m.name for m in mods.iterdir()])
            self.assertEqual((([], []), ([], []), 1), ((patches["abeef"]["graphs"], patches["tpbgfx"]["graphs"]),
                             pandora.check_spec({"active": sorted(layouts), "patches": patches}, spec),
                             len(pandora.check_spec({"active": ["abeef"], "patches": patches}, {"verify": {"abeef": {"graphs": ["0_master"]}}})[0])))

if __name__ == "__main__":
    unittest.main()
