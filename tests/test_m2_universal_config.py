"""M2-W3 offline suite: universal 7-surface shadow cleanup, MCM Recorder 1.0.7 dual layout, autorun gates, and config closure."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import modops_config_engine as cfg  # noqa: E402
import modops_fastpath as fp  # noqa: E402

SURF = {"skse_config": {"SKSE/Plugins/po3_Tweaks.ini": {"owner": "ModOps Settings",
                                                         "hash": "good"}}}


def mods(*rows):
    return [(m, files) for m, files in rows]


class ShadowCleanupTests(unittest.TestCase):
    def test_overwrite_shadow_is_quarantined_or_merged(self):
        base = mods(("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}))
        r = cfg.plan_shadow_cleanup(SURF, base, {"skse/plugins/PO3_TWEAKS.ini": "bad"})
        self.assertEqual([a["action"] for a in r["actions"]], ["quarantine_overwrite"])
        r = cfg.plan_shadow_cleanup(SURF, base, {"SKSE\\Plugins\\po3_Tweaks.ini": "good"})
        self.assertEqual([a["action"] for a in r["actions"]], ["merge_into_owner"])

    def test_higher_priority_mod_is_hidden_lower_is_ignored(self):
        rows = mods(("Low", {"SKSE/Plugins/po3_Tweaks.ini": "old"}),
                    ("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}),
                    ("Same", {"SKSE/Plugins/po3_Tweaks.ini": "good"}),
                    ("High", {"SKSE/Plugins/po3_Tweaks.ini": "bad"}))
        r = cfg.plan_shadow_cleanup(SURF, rows, {})
        self.assertEqual([(a["action"], a["source"]) for a in r["actions"]],
                         [("hide_in_mod", "High")])
        self.assertEqual(r["status"], "ACTIONS")

    def test_missing_winner_is_restored_and_everyone_above_hidden(self):
        rows = mods(("Other", {"SKSE/Plugins/po3_Tweaks.ini": "bad"}))
        r = cfg.plan_shadow_cleanup(SURF, rows, {})
        self.assertEqual(sorted(a["action"] for a in r["actions"]),
                         ["hide_in_mod", "restore_winner"])

    def test_clean_and_unknown_surface(self):
        rows = mods(("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}))
        self.assertEqual(cfg.plan_shadow_cleanup(SURF, rows, {}),
                         {"status": "CLEAN", "actions": [], "journal": []})
        with self.assertRaisesRegex(ValueError, "unknown config surface"):
            cfg.plan_shadow_cleanup({"registry": {}}, rows, {})


STEPS = [{"page": "General", "option": "Enable", "type": "checkbox", "value": True},
         {"page": "General", "option": "Scale", "type": "slider", "value": 2},
         {"page": "Look", "option": "Theme", "type": "menu", "value": "Dark", "index": 2},
         {"page": "Keys", "option": "Toggle", "type": "keymap", "value": 48},
         {"page": "General", "option": "Debug", "type": "checkbox", "value": False}]


class McmRecorderTests(unittest.TestCase):
    def test_recording_folder_info_and_actions(self):
        out = cfg.synthesize_mcm_recorder("SkyUI", STEPS)
        folder = "McmRecorder/ModOps - SkyUI"
        self.assertEqual(sorted(out), [f"{folder}.json", f"{folder}/SkyUI.json"])
        info = json.loads(out[f"{folder}.json"])
        self.assertEqual((info["autorun"], info["name"]), ("true", "ModOps - SkyUI"))
        self.assertEqual((info["verbose"], info["promptOnFailures"]), (False, False))
        acts = json.loads(out[f"{folder}/SkyUI.json"])
        self.assertEqual([a.get("toggle") for a in acts], ["on", None, None, None, "off"])
        self.assertEqual(acts[1]["slider"], 2.0)
        self.assertEqual((acts[2]["choose"], acts[2]["index"]), ("Dark", 2))
        self.assertEqual((acts[3]["shortcut"], "keymap" in acts[3]), (48, False))  # U-1: Player checks "shortcut"
        self.assertEqual(cfg.recorder_dispatch("SkyUI"), {"mod_event": "McmRecorder_PlayRecording", "recording": "ModOps - SkyUI"})
        self.assertTrue(all(a["mod"] == "SkyUI" for a in acts))

    def test_recording_bytes_are_deterministic_lf_json(self):
        one, two = (cfg.synthesize_mcm_recorder("SkyUI", STEPS) for _ in range(2))
        self.assertEqual(one, two)
        self.assertTrue(all(b.endswith(b"\n") and b"\r" not in b for b in one.values()))

    def test_recording_validation_fails_closed(self):
        bad = [dict(STEPS[0], value=1), dict(STEPS[1], value=True),
               dict(STEPS[1], value=float("nan")), dict(STEPS[2], value=" "),
               dict(STEPS[3], value=0), dict(STEPS[3], value=222), dict(STEPS[3], value=255),
               dict(STEPS[3], value=282), dict(STEPS[3], value=True),
               dict(STEPS[0], type="color"), dict(STEPS[0], option=""),
               dict(STEPS[0], page="")]
        for step in bad:
            with self.assertRaises(ValueError, msg=str(step)):
                cfg.synthesize_mcm_recorder("SkyUI", [step])
        for name in ("../x", "a/b", "", "..", "c:x"):
            with self.assertRaises(ValueError):
                cfg.synthesize_mcm_recorder(name, STEPS)
        with self.assertRaises(ValueError):
            cfg.synthesize_mcm_recorder("SkyUI", [])
        for code in (221, 256, 258, 265, 266, 281):  # U-4: keyboard 1..221, mouse 256..265, gamepad 266..281
            acts = json.loads(cfg.synthesize_mcm_recorder("SkyUI", [dict(STEPS[3], value=code)])["McmRecorder/ModOps - SkyUI/SkyUI.json"])
            self.assertEqual(acts[0]["shortcut"], code)


DESIRED = {"ini": {"Skyrim.ini": {"[General]uGridsToLoad": "5", "[Display]bTAA": True}},
           "mo2": {"modorganizer.ini": {"[General]profile": "ModOps-Main"}},
           "classic_mcm_recorder": {"SkyUI": {"General/Scale": 2.0}}}
LIVE = {"Skyrim.ini": {"[General]uGridsToLoad": "5", "[Display]bTAA": "1"},
        "modorganizer.ini": {"[General]profile": "modops-main"}}
GAME = {"Skyrim.ini": {"[General]uGridsToLoad": 5, "[Display]bTAA": "on"},
        "SkyUI": {"General/Scale": "2.00001"}}


class ConfigClosureTests(unittest.TestCase):
    def test_pass_with_canonical_equivalence(self):
        r = cfg.verify_config_closure(DESIRED, LIVE, GAME)
        self.assertEqual((r["verdict"], r["checked"], r["drifts"]), ("PASS", 4, []))

    def test_drift_reports_key_surface_and_side(self):
        live = {**LIVE, "Skyrim.ini": dict(LIVE["Skyrim.ini"], **{"[Display]bTAA": "0"})}
        game = {**GAME, "Skyrim.ini": dict(GAME["Skyrim.ini"], **{"[General]uGridsToLoad": 7})}
        r = cfg.verify_config_closure(DESIRED, live, game)
        self.assertEqual(r["verdict"], "DRIFT_DETECTED")
        got = {(d["surface"], d["key"], d["where"]) for d in r["drifts"]}
        self.assertEqual(got, {("ini", "[Display]bTAA", "disk"),
                               ("ini", "[General]uGridsToLoad", "ingame")})
        both = cfg.verify_config_closure(DESIRED, live, {**game, "Skyrim.ini": {}})
        self.assertIn(("ini", "[Display]bTAA", "disk+ingame"),
                      {(d["surface"], d["key"], d["where"]) for d in both["drifts"]})

    def test_surface_sides(self):
        r = cfg.verify_config_closure(DESIRED, LIVE, {**GAME, "SkyUI": {}})
        self.assertEqual([(d["surface"], d["where"]) for d in r["drifts"]],
                         [("classic_mcm_recorder", "ingame")])
        r = cfg.verify_config_closure(DESIRED, {**LIVE, "modorganizer.ini": {}}, GAME)
        self.assertEqual([(d["surface"], d["where"]) for d in r["drifts"]], [("mo2", "disk")])
        with self.assertRaises(ValueError):
            cfg.verify_config_closure({"bogus": {}}, {}, {})

    def test_all_seven_surfaces_known(self):
        self.assertEqual(len(cfg.SURFACES), 7)
        for s in cfg.SURFACES:
            self.assertEqual(cfg.verify_config_closure({s: {}}, {}, {})["verdict"], "PASS")


class ConfigHardeningTests(unittest.TestCase):
    def test_flat_recording_alone_fails_layout(self):
        info = json.dumps({"name": "x", "author": "a", "version": "1", "autorun": "true"}).encode()
        self.assertEqual(cfg.validate_recorder_layout({"McmRecorder/x.json": info}),
                         ["MCM_RECORDER_FLAT_LAYOUT:x"])
        self.assertEqual(cfg.validate_recorder_layout({"McmRecorder/x/SkyUI.json": b"[]"}),
                         ["MCM_RECORDER_NO_METADATA:x"])
        both = {"McmRecorder/x.json": info, "McmRecorder/x/SkyUI.json": b"[]"}
        self.assertEqual(cfg.validate_recorder_layout(both), [])
        extra = json.dumps({"name": "x", "author": "a", "version": "1", "autorun": "true", "loop": 1}).encode()
        self.assertEqual(cfg.validate_recorder_layout(dict(both, **{"McmRecorder/x.json": extra})), ["MCM_RECORDER_BAD_METADATA:x"])
        self.assertEqual(cfg.validate_recorder_layout(dict(both, **{"McmRecorder/x.json": b"{}"})),
                         ["MCM_RECORDER_BAD_METADATA:x"])
        self.assertEqual(cfg.validate_recorder_layout({}), ["MCM_RECORDER_EMPTY"])
        self.assertEqual(cfg.validate_recorder_layout({"Scripts/x.json": b"[]"}),
                         ["MCM_RECORDER_FOREIGN_PATH:Scripts/x.json"])
        self.assertEqual(cfg.validate_recorder_layout(cfg.synthesize_mcm_recorder("SkyUI", STEPS)), [])

    def evidence(self, **kw):
        texts = [t for st in STEPS for t in (st["page"], st["option"])] + ["Dark"]
        base = {"registered_mods": ["SkyUI"], "localized_strings": {"SkyUI": texts},
                "papyrus_log": "[01/01] SKI_ConfigManager: Registered SkyUI\n[01/01] Other mod "
                               "warning: unrelated\n",
                "recorder_log": "Playing ModOps - SkyUI\nDone\n",
                "readback": {f"{st['page']}/{st['option']}": st["value"] for st in STEPS}}
        return dict(base, **kw)

    def test_all_four_autorun_gates(self):
        self.assertEqual(cfg.autorun_gates("SkyUI", STEPS, self.evidence()),
                         {"verdict": "PASS", "failures": []})
        cases = {"MCM_NOT_REGISTERED": dict(registered_mods=[]),
                 "MCM_STRING_UNPINNED:Theme": dict(localized_strings={"SkyUI": ["General"]}),
                 "AUTORUN_LOG_WARNING:papyrus_log": dict(papyrus_log="VM is frozen\n"),
                 "AUTORUN_LOG_MISSING:recorder_log": dict(recorder_log=None),
                 "MCM_READBACK_MISMATCH:Keys/Toggle": dict(readback={"Keys/Toggle": 47})}
        for code, change in cases.items():
            got = cfg.autorun_gates("SkyUI", STEPS, self.evidence(**change))
            self.assertEqual(got["verdict"], "FAIL", code)
            self.assertTrue(any(f.startswith(code) for f in got["failures"]), (code, got))
        for line in ("SkyUI: property not found", "McmRecorder: step failed"):
            got = cfg.autorun_gates("SkyUI", STEPS, self.evidence(papyrus_log=line))
            self.assertEqual(got["verdict"], "FAIL", line)
        unpinned = cfg.autorun_gates("SkyUI", STEPS, self.evidence(localized_strings={"SkyUI": [t for st in STEPS for t in (st["page"], st["option"])]}))
        self.assertEqual(unpinned["failures"], ["MCM_STRING_UNPINNED:Dark"])  # menu value must be the pinned CHT string
        noise = "warning: Property X on script SKI_ConfigManager attached to (1A) cannot be initialized because the script no longer contains that property\n"
        self.assertEqual(cfg.autorun_gates("SkyUI", STEPS, self.evidence(papyrus_log=noise))["verdict"], "PASS")
        self.assertEqual(cfg.autorun_gates("SkyUI", STEPS, self.evidence(papyrus_log=noise + "VM is frozen\n"))["verdict"], "FAIL")
        warn = cfg.autorun_gates("SkyUI", STEPS, self.evidence(recorder_log="Warning: option"))
        self.assertIn("AUTORUN_LOG_WARNING:recorder_log:warning: option", warn["failures"])

    def test_partial_layered_patch_is_never_pruned_and_removals_are_journaled(self):
        rows = mods(("ModOps Settings", {"SKSE/Plugins/po3_Tweaks.ini": "good"}),
                    ("Layer", {"SKSE/Plugins/po3_Tweaks.ini": {"hash": "lay", "partial": True}}),
                    ("Full", {"SKSE/Plugins/po3_Tweaks.ini": {"hash": "bad", "partial": False}}))
        r = cfg.plan_shadow_cleanup(SURF, rows, {"SKSE/Plugins/po3_Tweaks.ini": "ow"})
        self.assertEqual([(a["action"], a["source"]) for a in r["actions"]],
                         [("hide_in_mod", "Full"), ("keep_partial_layer", "Layer"),
                          ("quarantine_overwrite", "overwrite")])
        self.assertEqual(r["journal"], [
            {"op": "hide_in_mod", "mod": "Full", "path": "skse/plugins/po3_tweaks.ini", "hash": "bad"},
            {"op": "quarantine_overwrite", "mod": "overwrite", "path": "skse/plugins/po3_tweaks.ini",
             "hash": "ow"}])

    def test_recorder_dual_layout_watched_by_fastpath(self):
        with tempfile.TemporaryDirectory(prefix="dbw-m2w3-") as tmp:
            root = Path(tmp)
            profile_dir, game_dir, mo2_dir = root / "profile", root / "game", root / "mo2"
            data_dir = game_dir / "Data"
            profile_dir.mkdir(parents=True)
            data_dir.mkdir(parents=True)
            (mo2_dir / "overwrite").mkdir(parents=True)
            for rel, payload in cfg.synthesize_mcm_recorder("SkyUI", STEPS).items():
                dest = data_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(payload)
            ctx = SimpleNamespace(profile_dir=profile_dir, game=game_dir, mo2=mo2_dir)
            watched = fp.config_watch(ctx)
            self.assertIn("watch/data/McmRecorder/ModOps - SkyUI.json", watched)
            self.assertIn("watch/data/McmRecorder/ModOps - SkyUI/SkyUI.json", watched)


if __name__ == "__main__":
    unittest.main()
