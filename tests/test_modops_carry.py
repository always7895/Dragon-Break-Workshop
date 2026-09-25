"""carry-over: old-only files move into the new mod only for same-lineage replacements (M05)."""
import json
import tempfile
import unittest
from pathlib import Path

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes

RULES = {"schema": "modops.rules.v1", "replacements": [{"old_glob": "Fuz Ro D*", "new_glob": "Silent Dialogue Universal*",
                                                        "relation": "different"}]}

SMOOTHCAM_OLD = {"SKSE/Plugins/SmoothCam.dll": "old dll", "SKSE/Plugins/SmoothCam.pdb": "pdb", "SKSE/Plugins/SmoothCam.log": "log",
                 "Scripts/SmoothCamMCM.pex": "pex", "SmoothCam.esl": "esl", "SmoothCamExtra.esp": "esp",
                 "SKSE/Plugins/SmoothCam_FocusBones_Default.txt": "bones", "readme.txt": "read me", "fomod/ModuleConfig.xml": "<config/>"}
SMOOTHCAM_NEW = {"SKSE/Plugins/SmoothCam.dll": "new dll"}


class CarryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def mo2(self, mods, meta=None, modlist="", plugins=""):
        return make_mo2(self.tmp, mods=mods, meta=meta, profiles={"QA": {"modlist": modlist, "plugins": plugins, "loadorder": ""}})

    def carry(self, mo2, *args):
        out = self.tmp / "stage.json"
        code = run(["--mo2", str(mo2), "--rules", str(self.rules), "--report", str(out), "carry-over", *args])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def plan(self, mo2, old, new, explicit=None):
        return modops.carry_plan(mo2, old, new, modops.load_rules(self.rules), explicit)

    def test_smoothcam_port_carries_scripts_plugins_and_bones_but_not_binaries(self):
        mo2 = self.mo2({"SmoothCam 1.0": SMOOTHCAM_OLD, "SmoothCam Unofficial Patch 1": SMOOTHCAM_NEW},
                       meta={"SmoothCam 1.0": {"modid": 41252}, "SmoothCam Unofficial Patch 1": {"modid": 99999}},
                       modlist="+SmoothCam Unofficial Patch 1\r\n-SmoothCam 1.0\r\n", plugins="*SmoothCam.esl\r\nSmoothCamExtra.esp\r\n")
        ref = modops.take_snapshot(mo2, ["QA"], self.tmp / "ref")
        (mo2 / "profiles" / "QA" / "plugins.txt").write_bytes(b"")  # reconcile deactivated the old mod's plugins
        plan = self.plan(mo2, "SmoothCam 1.0", "SmoothCam Unofficial Patch 1")
        self.assertEqual((plan["lineage"], plan["lineage_rule"]), ("same", "shares dll:smoothcam.dll"))
        self.assertEqual(sorted(r for r, _, _ in plan["carry"]), ["SKSE/Plugins/SmoothCam_FocusBones_Default.txt", "Scripts/SmoothCamMCM.pex",
                                                                  "SmoothCam.esl", "SmoothCamExtra.esp"])
        self.assertEqual(sorted(plan["never"]), ["SKSE/Plugins/SmoothCam.log", "SKSE/Plugins/SmoothCam.pdb", "fomod/ModuleConfig.xml",
                                                 "readme.txt"])
        code, stage = self.carry(mo2, "--old", "SmoothCam 1.0", "--new", "SmoothCam Unofficial Patch 1", "--apply",
                                 "--reference", str(ref), "--profile", "QA")
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        new = mo2 / "mods" / "SmoothCam Unofficial Patch 1"
        self.assertEqual((new / "Scripts" / "SmoothCamMCM.pex").read_text(), "pex")
        self.assertEqual((new / "SKSE" / "Plugins" / "SmoothCam.dll").read_text(), "new dll")
        self.assertFalse((new / "SKSE" / "Plugins" / "SmoothCam.pdb").exists())
        self.assertFalse((new / "readme.txt").exists())
        self.assertEqual((mo2 / "profiles" / "QA" / "plugins.txt").read_bytes(), b"*SmoothCam.esl\nSmoothCamExtra.esp\n")
        log = json.loads((mo2 / "modops" / "carry" / "SmoothCam Unofficial Patch 1" / "carry-log.json").read_text(encoding="utf-8"))
        self.assertEqual(len(log["entries"]), 4)
        self.assertEqual({e["class"] for e in log["entries"]}, {"CONFIG", "OTHER"})
        before = tree_hashes(mo2)
        code, stage = self.carry(mo2, "--old", "SmoothCam 1.0", "--new", "SmoothCam Unofficial Patch 1", "--apply",
                                 "--reference", str(ref), "--profile", "QA")
        self.assertEqual((code, tree_hashes(mo2)), (0, before))  # idempotent

    def test_payload_interpreter_nemesis_patch_is_carried(self):
        mo2 = self.mo2({"Payload Interpreter": {"SKSE/Plugins/PayloadInterpreter.dll": "a", "Nemesis_Engine/mod/evfmgo/info.ini": "n=1",
                                                "Nemesis_Engine/mod/evfmgo/0_master/#0106.txt": "patch", "LICENSE": "l"},
                        "PayloadInterpreter 1.7.104 Update 2": {"SKSE/Plugins/PayloadInterpreter.dll": "b", "CHANGES-1.7.104-PATCH.md": "c"}})
        code, stage = self.carry(mo2, "--old", "Payload Interpreter", "--new", "PayloadInterpreter 1.7.104 Update 2", "--apply")
        self.assertEqual(code, 0)
        new = mo2 / "mods" / "PayloadInterpreter 1.7.104 Update 2"
        self.assertEqual((new / "Nemesis_Engine" / "mod" / "evfmgo" / "0_master" / "#0106.txt").read_text(), "patch")
        self.assertTrue((new / "Nemesis_Engine" / "mod" / "evfmgo" / "info.ini").is_file())
        self.assertFalse((new / "LICENSE").exists())

    def test_different_mods_carry_nothing(self):
        mods = {"Fuz Ro D-oh 7.0": {"SKSE/Plugins/fuz.dll": "a", "SKSE/Plugins/fuz.ini": "tuned", "Scripts/x.pex": "p"},
                "Silent Dialogue Universal 1.1.4": {"SKSE/Plugins/SilentDialogue.dll": "b"}}
        mo2 = self.mo2(mods)
        before = tree_hashes(mo2)
        code, stage = self.carry(mo2, "--old", "Fuz Ro D-oh 7.0", "--new", "Silent Dialogue Universal 1.1.4", "--apply")
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        self.assertEqual(tree_hashes(mo2), before)
        codes = [f["code"] for f in stage["findings"]]
        self.assertIn("OLD_ONLY_NOT_CARRIED", codes)
        self.assertIn("CONFIG_NOT_CARRIED", codes)  # no stock record, so the owner may have tuned it
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1"}), encoding="utf-8")
        self.assertEqual(self.plan(mo2, "Fuz Ro D-oh 7.0", "Silent Dialogue Universal 1.1.4")["lineage_rule"],
                         "no shared id, DLL, plugin or Nemesis patch")
        # an untouched config (equal to its stock copy) raises no warning
        stock = mo2 / "modops" / "stock" / "Fuz Ro D-oh 7.0"
        stock.mkdir(parents=True)
        digest = modops.sha256_file(mo2 / "mods" / "Fuz Ro D-oh 7.0" / "SKSE" / "Plugins" / "fuz.ini")
        (stock / "manifest.json").write_text(json.dumps({"files": {"SKSE/Plugins/fuz.ini": digest}}), encoding="utf-8")
        self.assertEqual(self.plan(mo2, "Fuz Ro D-oh 7.0", "Silent Dialogue Universal 1.1.4")["config_changed"], [])

    def test_explicit_different_lineage_beats_a_shared_dll(self):
        mo2 = self.mo2({"Fuz Ro D-oh 7.0": {"SKSE/Plugins/shared.dll": "a", "Scripts/x.pex": "p"},
                        "Silent Dialogue Universal 1.1.4": {"SKSE/Plugins/shared.dll": "b"},
                        "Alpha": {"SKSE/Plugins/shared.dll": "a", "Scripts/x.pex": "p"}, "Beta": {"SKSE/Plugins/shared.dll": "b"}})
        self.assertEqual(self.plan(mo2, "Fuz Ro D-oh 7.0", "Silent Dialogue Universal 1.1.4")["lineage"], "different")
        self.assertEqual(self.plan(mo2, "Alpha", "Beta")["lineage"], "same")
        self.assertEqual(self.plan(mo2, "Alpha", "Beta", "different")["lineage_rule"], "list entry")
        report = self.tmp / "install-report.json"
        report.write_text(json.dumps({"schema": "modops.install-report.v1", "dry_run": False, "entries": [
            {"entry": {"name": "Beta", "version": "1", "old": "alpha", "lineage": "different"}, "folder": "Beta", "status": "PASS",
             "replaced": {"QA": "alpha"}}]}), encoding="utf-8")
        before = tree_hashes(mo2)
        code, stage = self.carry(mo2, "--install-report", str(report), "--apply")
        self.assertEqual((code, tree_hashes(mo2)), (0, before))
        self.assertEqual(stage["findings"][-1]["code"], "OLD_ONLY_NOT_CARRIED")

    def test_full_update_that_dropped_a_script_needs_review_but_configs_carry(self):
        mo2 = self.mo2({"Mod 1.0": {"SKSE/Plugins/Mod.dll": "a", "Scripts/gone.pex": "p", "Scripts/kept.pex": "p"},
                        "Mod 2.0": {"SKSE/Plugins/Mod.dll": "b", "Scripts/kept.pex": "p2", "Scripts/brandnew.pex": "n"},
                        "Cfg 1.0": {"SKSE/Plugins/Cfg.dll": "a", "SKSE/Plugins/Cfg.ini": "tuned=1", "Scripts/a.pex": "p"},
                        "Cfg 2.0": {"SKSE/Plugins/Cfg.dll": "b", "Scripts/a.pex": "p", "Scripts/b.pex": "new"}},
                       meta={"Mod 1.0": {"modid": 5}, "Mod 2.0": {"modid": 5}})
        before = tree_hashes(mo2)
        code, stage = self.carry(mo2, "--old", "Mod 1.0", "--new", "Mod 2.0", "--apply")
        self.assertEqual((code, stage["human_actions"][0]["code"]), (3, "CARRY_REVIEW"))
        self.assertIn("Scripts/gone.pex", stage["human_actions"][0]["text"])
        self.assertEqual(tree_hashes(mo2), before)
        code, stage = self.carry(mo2, "--old", "Cfg 1.0", "--new", "Cfg 2.0", "--apply")
        self.assertEqual(code, 0)
        self.assertEqual((mo2 / "mods" / "Cfg 2.0" / "SKSE" / "Plugins" / "Cfg.ini").read_text(), "tuned=1")

    def test_renamed_config_is_routed_not_copied(self):
        mo2 = self.mo2({"Yes Im Sure": {"SKSE/Plugins/YesImSure.dll": "a", "SKSE/Plugins/YesImSure/config.toml": "[Patches]\nX = false\n",
                                        "SKSE/Plugins/YesImSure/license.txt": "l"},
                        "YesImSure NG 1.8": {"SKSE/Plugins/YesImSure.dll": "b", "SKSE/Plugins/YesImSure.pdb": "p",
                                             "SKSE/Plugins/YesImSure.toml": "[Patches]\nX = true\n"}})
        before = tree_hashes(mo2)
        code, stage = self.carry(mo2, "--old", "Yes Im Sure", "--new", "YesImSure NG 1.8", "--apply")
        self.assertEqual((code, tree_hashes(mo2)), (0, before))
        routed = [f for f in stage["findings"] if f["code"] == "CONFIG_ROUTED"]
        self.assertEqual((routed[0]["subject"], routed[0]["detail"]), ("Yes Im Sure/SKSE/Plugins/YesImSure/config.toml",
                                                                        "renamed to SKSE/Plugins/YesImSure.toml; config-merge handles it"))

    def test_a_config_in_another_area_is_carried_not_routed(self):
        mo2 = self.mo2({"Foo 1.0": {"SKSE/Plugins/Foo.dll": "a", "SKSE/Plugins/Foo.ini": "[General]\nbEnabled=1\n",
                                    "MCM/Settings/Foo.ini": "[General]\nbEnabled=0\n"},
                        "Foo 2.0": {"SKSE/Plugins/Foo.dll": "b", "SKSE/Plugins/Foo.ini": "[General]\nbEnabled=1\n"}})
        plan = self.plan(mo2, "Foo 1.0", "Foo 2.0")
        self.assertEqual((plan["routed"], plan["carry"]), ([], [("MCM/Settings/Foo.ini", "CONFIG", "config")]))
        self.assertEqual(modops.config_route("skse/plugins/yesimsure/config.toml", {"skse/plugins/yesimsure.toml": "x",
                                                                                    "mcm/config/yesimsure/config.toml": "y"}),
                         ["skse/plugins/yesimsure.toml"])

    def test_existing_destination_fails_and_writes_nothing(self):
        mo2 = self.mo2({"SmoothCam 1.0": SMOOTHCAM_OLD, "SmoothCam Unofficial Patch 1": SMOOTHCAM_NEW})
        plan = self.plan(mo2, "SmoothCam 1.0", "SmoothCam Unofficial Patch 1")
        (mo2 / "mods" / "SmoothCam Unofficial Patch 1" / "smoothcam.esl").write_text("appeared")
        before = tree_hashes(mo2)
        with self.assertRaises(modops.ModopsError) as ctx:
            modops.apply_carry(mo2, [plan])
        self.assertEqual(ctx.exception.code, "CARRY_CONFLICT")
        self.assertEqual(tree_hashes(mo2), before)

    def test_tracked_rules_seed_the_known_different_replacements(self):
        mo2 = self.mo2({"Scrambled Bugs 1.0": {"SKSE/Plugins/x.dll": "a"}, "Scrambled Updates 1.1.0": {"SKSE/Plugins/x.dll": "b"},
                        "Rumble 1.0.1": {"SKSE/Plugins/y.dll": "a"}, "Modern Haptics 2": {"SKSE/Plugins/y.dll": "b"}})
        rules = modops.load_rules()
        self.assertEqual(len(rules["replacements"]), 3)
        self.assertEqual(modops.lineage(mo2, "Scrambled Bugs 1.0", "Scrambled Updates 1.1.0", rules)[0], "different")
        self.assertEqual(modops.lineage(mo2, "Rumble 1.0.1", "Modern Haptics 2", rules)[0], "different")
        self.assertEqual(modops.lineage(mo2, "Modern Haptics 2", "Rumble 1.0.1", rules)[0], "different")

    def test_documentation_names_match_only_document_files(self):
        never = ["readme.txt", "readme_cn.txt", "license", "LICENSE.md", "CHANGES-1.7.104-PATCH.md", "third_party_notices.txt",
                 "docs/x.pex", "SKSE/Plugins/readme.txt", "fomod/info.xml"]
        game = ["Scripts/NoticeBoardScript.pex", "Scripts/CreditsRoll.pex", "Interface/ChangesMenu.swf", "AuthorsNPC.esp",
                "Scripts/CopyingQuest.pex"]
        for rel in never:
            self.assertEqual(modops.carry_class(rel.lower(), []), "NEVER", rel)
        for rel in game:
            self.assertEqual(modops.carry_class(rel.lower(), []), "OTHER", rel)
        mo2 = self.mo2({"SmoothCam 1.0": SMOOTHCAM_OLD | {"Scripts/NoticeBoardScript.pex": "n"}, "SmoothCam Unofficial Patch 1": SMOOTHCAM_NEW})
        plan = self.plan(mo2, "SmoothCam 1.0", "SmoothCam Unofficial Patch 1")
        self.assertIn(("Scripts/NoticeBoardScript.pex", "OTHER", "partial update"), plan["carry"])

    def test_install_report_folder_outside_mods_is_refused(self):
        mo2 = self.mo2({"Old": {"SKSE/Plugins/x.dll": "a", "Scripts/a.pex": "p"}, "New": {"SKSE/Plugins/x.dll": "b"}})
        (mo2 / "escape").mkdir()
        report = self.tmp / "install-report.json"
        report.write_text(json.dumps({"schema": "modops.install-report.v1", "dry_run": False, "entries": [
            {"entry": {"name": "New", "version": "1", "old": "Old"}, "folder": "../escape", "status": "PASS", "replaced": {}}]}),
            encoding="utf-8")
        before = tree_hashes(mo2)
        code, stage = self.carry(mo2, "--install-report", str(report), "--apply")
        self.assertEqual((code, stage["findings"][0]["code"]), (1, "INSTALL_REPORT_INVALID"))
        self.assertEqual(tree_hashes(mo2), before)

    def test_carry_requires_a_pair(self):
        mo2 = self.mo2({"A": {"a.txt": "x"}})
        self.assertEqual(self.carry(mo2, "--old", "A")[0], 1)
        self.assertEqual(self.carry(mo2, "--old", "A", "--new", "Missing")[1]["findings"][0]["code"], "MOD_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
