"""install: fail-closed FOMOD selection, provenance, stock capture and staged install (M02)."""
import configparser
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, skse_dll


def plugin(name, folder, kind="Optional", flag=None):
    flags = f'<conditionFlags><flag name="{flag[0]}">{flag[1]}</flag></conditionFlags>' if flag else ""
    return (f'<plugin name="{name}"><description/><files><folder source="{folder}" destination=""/></files>{flags}'
            f'<typeDescriptor><type name="{kind}"/></typeDescriptor></plugin>')


def typed(name, folder, dependency):
    """An option that is Recommended when `dependency` holds and Optional otherwise."""
    return (f'<plugin name="{name}"><description/><files><folder source="{folder}" destination=""/></files><typeDescriptor>'
            f'<dependencyType><defaultType name="Optional"/><patterns><pattern><dependencies operator="And">{dependency}</dependencies>'
            f'<type name="Recommended"/></pattern></patterns></dependencyType></typeDescriptor></plugin>')


def config(groups, visible="", patterns=""):
    """groups: [(group name, type, [plugin xml])] in one step named 'Main'."""
    body = "".join(f'<group name="{g}" type="{t}"><plugins order="Explicit">{"".join(ps)}</plugins></group>' for g, t, ps in groups)
    return (f'<?xml version="1.0" encoding="utf-8"?><config><moduleName>X</moduleName><installSteps order="Explicit">'
            f'<installStep name="Main">{visible}<optionalFileGroups order="Explicit">{body}</optionalFileGroups></installStep></installSteps>'
            f'{patterns}</config>')


def fomod_dir(tmp, xml):
    root = Path(tmp) / "fomodroot"
    (root / "fomod").mkdir(parents=True)
    (root / "fomod" / "ModuleConfig.xml").write_text(xml, encoding="utf-8")
    return root


class PlanTests(unittest.TestCase):
    def plan(self, xml, choose=(), prefs=None):
        with tempfile.TemporaryDirectory() as tmp:
            return modops.fomod_plan(fomod_dir(tmp, xml), list(choose), prefs)

    def assertAmbiguous(self, xml, choose=(), prefs=None):
        with self.assertRaises(modops.ModopsError) as ctx:
            self.plan(xml, choose, prefs)
        self.assertEqual((ctx.exception.code, ctx.exception.status), ("FOMOD_AMBIGUOUS", "NEEDS_HUMAN"))

    def test_pattern_priority_beats_xml_order(self):
        xml = config([("Runtime", "SelectExactlyOne", [plugin("For 1.7", "a"), plugin("For 1.7.104", "b")])])
        plan = self.plan(xml, ["1.7.104", "1.7.99", "1.7"])
        self.assertEqual(plan[0], ["Main / Runtime / For 1.7.104"])
        self.assertEqual(plan.picks, [{"pick": "Main / Runtime / For 1.7.104", "rule": "choose:1.7.104"}])

    def test_two_options_matching_top_pattern_are_ambiguous(self):
        xml = config([("Runtime", "SelectExactlyOne", [plugin("1.7.104 lite", "a"), plugin("1.7.104 full", "b"), plugin("1.6", "c")])])
        self.assertAmbiguous(xml, ["1.7.104"])

    def test_unmatched_single_choice_is_ambiguous_but_recommended_settles_it(self):
        self.assertAmbiguous(config([("Look", "SelectExactlyOne", [plugin("Red", "a"), plugin("Blue", "b")])]))
        self.assertAmbiguous(config([("Look", "SelectAtMostOne", [plugin("Red", "a"), plugin("Blue", "b")])]))
        plan = self.plan(config([("Look", "SelectExactlyOne", [plugin("Red", "a"), plugin("Blue", "b", "Recommended")])]))
        self.assertEqual(plan.picks, [{"pick": "Main / Look / Blue", "rule": "recommended"}])
        plan = self.plan(config([("Look", "SelectExactlyOne", [plugin("Red", "a"), plugin("Blue", "b", "NotUsable")])]))
        self.assertEqual(plan.picks, [{"pick": "Main / Look / Red", "rule": "only-usable"}])

    def test_group_preference_beats_recommended(self):
        xml = config([("Body Shape", "SelectExactlyOne", [plugin("CBBE Vanilla", "a", "Recommended"), plugin("CBBE Curvy", "b")])])
        prefs = {"preferences": [{"mod_glob": "*CBPC*", "group": "Body Shape", "option_substring": "cbbe curvy"}]}
        self.assertEqual(self.plan(xml, [], prefs).picks, [{"pick": "Main / Body Shape / CBBE Curvy", "rule": "preference:Body Shape=cbbe curvy"}])
        rules = {"fomod_preferences": prefs["preferences"], "fomod_choices": {}}
        self.assertEqual(modops.fomod_prefs(rules, "CBPC 1.6", 1, 2)["preferences"], prefs["preferences"])
        self.assertEqual(modops.fomod_prefs(rules, "Other Mod", 1, 2)["preferences"], [])

    def test_recorded_choice_replays_and_stale_choice_fails(self):
        xml = config([("Look", "SelectExactlyOne", [plugin("Red", "a"), plugin("Blue", "b")])])
        plan = self.plan(xml, [], {"key": "5:6", "recorded": ["Main / Look / Blue"]})
        self.assertEqual(plan.picks, [{"pick": "Main / Look / Blue", "rule": "recorded:5:6"}])
        for stale in (["Main / Look / Green"], ["Main / Gone / Red"]):
            with self.assertRaises(modops.ModopsError) as ctx:
                self.plan(xml, [], {"key": "5:6", "recorded": stale})
            self.assertEqual((ctx.exception.code, ctx.exception.status), ("FOMOD_CHOICE_STALE", "FAIL"))

    def test_file_dependency_is_ambiguous_only_when_it_decides(self):
        visible = '<visible><dependencies operator="And"><fileDependency file="SKSE/Plugins/x.dll" state="Active"/></dependencies></visible>'
        self.assertAmbiguous(config([("Extras", "SelectAny", [plugin("A", "a")])], visible=visible))
        decided = ('<visible><dependencies operator="And"><flagDependency flag="never" value="on"/>'
                   '<fileDependency file="x.esp" state="Active"/></dependencies></visible>')
        self.assertEqual(self.plan(config([("Extras", "SelectAny", [plugin("A", "a")])], visible=decided))[0], [])
        cond = ('<conditionalFileInstalls><patterns><pattern><dependencies operator="And"><fommDependency version="0.13"/>'
                '</dependencies><files><file source="x" destination="x"/></files></pattern></patterns></conditionalFileInstalls>')
        self.assertAmbiguous(config([("Extras", "SelectAll", [plugin("A", "a")])], patterns=cond))

    def test_game_version_conditions_follow_the_runtime(self):
        # Papyrus Extender 6.5.2 recommends its DLL by gameDependency (2026-09-26).
        xml = config([("DLL", "SelectExactlyOne", [typed("For 1.7.104+", "a", '<gameDependency version="1.7"/>'),
                                                    typed("For 1.8", "b", '<gameDependency version="1.8"/>'), plugin("For 1.5.97", "c")])])
        self.assertEqual(self.plan(xml).picks, [{"pick": "Main / DLL / For 1.7.104+", "rule": "recommended"}])
        self.assertAmbiguous(config([("DLL", "SelectExactlyOne", [typed("A", "a", '<gameDependency version="1.7.x"/>'), plugin("B", "b")])]))
        cond = ('<conditionalFileInstalls><patterns><pattern><dependencies operator="And"><gameDependency version="1.6.0"/>'
                '</dependencies><files><file source="x" destination="x"/></files></pattern></patterns></conditionalFileInstalls>')
        self.assertIn(("file", "x", "x"), self.plan(config([("Extras", "SelectAll", [plugin("A", "a")])], patterns=cond))[1])
        self.assertEqual([modops.version_at_least("1.7.104", v) for v in ("1.7", "1.7.104", "1.7.105", "2", "")],
                         [True, True, False, False, None])

    def test_plugin_conditions_follow_the_target_profiles(self):
        # BFCO 3.100.11 recommends each patch when the patched mod's plugin is active (2026-09-26).
        xml = config([("Patches", "SelectAny", [typed("DMCO patch", "a", '<fileDependency file="Dodge_MCO-DXP.esl" state="Active"/>'),
                                                 typed("Bow patch", "b", '<fileDependency file="BowRapidCombo.esp" state="Active"/>')])])
        qa = ({"dodge_mco-dxp.esl", "skyrim.esm"}, {"dodge_mco-dxp.esl", "bowrapidcombo.esp", "skyrim.esm"})
        self.assertEqual(self.plan(xml, [], {"plugin_states": [qa]}).picks, [{"pick": "Main / Patches / DMCO patch", "rule": "recommended"}])
        self.assertEqual(self.plan(xml, [], {"plugin_states": [(set(), set())]}).picks, [])
        self.assertAmbiguous(xml, (), {"plugin_states": [qa, (set(), set())]})  # the profiles disagree
        self.assertAmbiguous(xml)  # no profile known
        self.assertEqual([modops.fomod_plugin_state(n, [qa]) for n in ("Dodge_MCO-DXP.esl", "BowRapidCombo.esp", "Other.esp")],
                         ["Active", "Inactive", "Missing"])
        for unknown in ("ccBGSSSE001-Fish.esm", "SKSE/Plugins/x.dll", "x.dll"):
            self.assertIsNone(modops.fomod_plugin_state(unknown, [qa]), unknown)
        self.assertEqual(modops.fomod_plugin_state("CCOR_Global.esp", [qa]), "Missing")
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"QA": {"plugins": "# MO2\n*A.esp\nB.esp\n"}, "Bare": {"modlist": ""}})
            active, listed = modops.profile_plugin_states(mo2 / "profiles" / "QA")
            self.assertEqual(sorted(active), sorted(["a.esp"] + [m.lower() for m in modops.BASE_MASTERS]))
            self.assertEqual(sorted(listed - active), ["b.esp"])
            self.assertEqual(len(modops.target_plugin_states(mo2, ["QA"])), 1)
            self.assertIsNone(modops.target_plugin_states(mo2, ["QA", "Bare"]))
            self.assertIsNone(modops.target_plugin_states(mo2, None))

    def test_preference_can_take_nothing_from_an_optional_group(self):
        # CoMAP 4.5.0: the owner never installed its caravan markers or config pack (2026-09-26).
        groups = [("Caravans", "SelectAtMostOne", [plugin("Hidden", "a"), plugin("Visible", "b")]),
                  ("Configs", "SelectAny", [plugin("Config Pack", "c", "Recommended")])]
        prefs = {"preferences": [{"mod_glob": "*", "group": "Caravans", "option_substring": None},
                                 {"mod_glob": "*", "group": "configs", "option_substring": None}]}
        plan = self.plan(config(groups), [], prefs)
        self.assertEqual((plan[0], plan[1]), (["Main / Caravans / (none)", "Main / Configs / (none)"], []))
        self.assertEqual([p["rule"] for p in plan.picks], ["preference:Caravans=none", "preference:configs=none"])
        self.assertAmbiguous(config([("Look", "SelectExactlyOne", [plugin("Red", "a"), plugin("Blue", "b")])]), (),
                             {"preferences": [{"mod_glob": "*", "group": "Look", "option_substring": None}]})
        # A preference decides before option types that depend on what is not modelled.
        dll = typed("Needs DLL", "d", '<fileDependency file="SKSE/Plugins/x.dll" state="Active"/>')
        self.assertAmbiguous(config([("Extras", "SelectAtMostOne", [dll, plugin("Plain", "e")])]))
        prefs = {"preferences": [{"mod_glob": "*", "group": "Extras", "option_substring": "plain"}]}
        self.assertEqual(self.plan(config([("Extras", "SelectAtMostOne", [dll, plugin("Plain", "e")])]), [], prefs).picks,
                         [{"pick": "Main / Extras / Plain", "rule": "preference:Extras=plain"}])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.json"
            for value, ok in ((None, True), ("", False), (3, False)):
                path.write_text(json.dumps({"schema": "modops.rules.v1", "fomod_preferences": [
                    {"mod_glob": "CoMAP*", "group": "Configs", "option_substring": value}]}), encoding="utf-8")
                if ok:
                    self.assertIsNone(modops.load_rules(path)["fomod_preferences"][0]["option_substring"])
                else:
                    self.assertRaises(modops.ModopsError, modops.load_rules, path)


def make_archive(path, xml=None, files=None):
    with zipfile.ZipFile(path, "w") as z:
        if xml:
            z.writestr("fomod/ModuleConfig.xml", xml)
        for rel, data in (files or {}).items():
            z.writestr(rel, data)
    return path


LOOK = config([("Look", "SelectExactlyOne", [plugin("Red", "red"), plugin("Blue", "blue")])])
LOOK_FILES = {"red/SKSE/Plugins/Look.ini": "color=red\r\n", "blue/SKSE/Plugins/Look.ini": "color=blue\r\n",
              "blue/SKSE/Plugins/Look.json": "{}", "blue/textures/look.dds": "DDS"}


class InstallTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.mo2 = make_mo2(self.tmp, mods={"Old Look": {"SKSE/Plugins/Look.ini": "color=old\n"}},
                            profiles={"QA": {"modlist": "# h\n+Old Look\n", "plugins": "", "loadorder": ""}})
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "fomod_choices": {"10:20": ["Main / Look / Blue"]}}), encoding="utf-8")
        self.archive = make_archive(self.tmp / "Look-10-2-0.zip", LOOK, LOOK_FILES)
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def install(self, *extra, name="Look 2.0"):
        return run(["--mo2", str(self.mo2), "--rules", str(self.rules), "install", str(self.archive), "--name", name, *extra])

    def leftovers(self):
        """Staging, set-aside and temporary folders left in mods/ or the stock store."""
        return sorted(p.name for folder in (self.mo2 / "mods", self.mo2 / "modops" / "stock") if folder.is_dir()
                      for p in folder.iterdir() if p.name.startswith("."))

    def test_refused_dll_installs_only_when_known_rejected(self):
        # Scrambled Bugs 21 is refused by SKSE 2.3.1 on 1.7.104; Scrambled Updates preloads and patches it (2026-09-26).
        self.archive = make_archive(self.tmp / "Bugs-43532-21.zip", files={"SKSE/Plugins/ScrambledBugs.dll": skse_dll("REJECT", "ScrambledBugs")})
        out = self.tmp / "report.json"
        argv = ["--mo2", str(self.mo2), "--report", str(out), "--rules", str(self.rules), "install", str(self.archive), "--name", "Bugs 21"]
        self.assertEqual(run(argv), 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["findings"][0]["code"], "SKSE_REJECT")
        self.assertFalse((self.mo2 / "mods" / "Bugs 21").exists())
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "known_rejected": ["scrambledbugs.dll"]}), encoding="utf-8")
        self.assertEqual(run(argv), 0)
        self.assertTrue((self.mo2 / "mods" / "Bugs 21" / "SKSE" / "Plugins" / "ScrambledBugs.dll").is_file())
        self.assertIn("KNOWN_REJECTED", [f["code"] for f in json.loads(out.read_text(encoding="utf-8"))["findings"]])

    def test_ambiguous_install_exits_3_and_writes_nothing(self):
        out = self.tmp / "report.json"
        code = run(["--mo2", str(self.mo2), "--report", str(out), "--rules", str(self.rules), "install", str(self.archive), "--name", "Look 2.0",
                    "--modid", "10", "--fileid", "99", "--profile", "QA"])
        self.assertEqual(code, 3)
        self.assertFalse((self.mo2 / "mods" / "Look 2.0").exists())
        self.assertEqual(self.leftovers(), [])
        rep = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((rep["status"], rep["human_actions"][0]["code"]), ("NEEDS_HUMAN", "FOMOD_AMBIGUOUS"))
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_text(encoding="utf-8"), "# h\n+Old Look\n")

    def test_recorded_install_writes_provenance_and_stock(self):
        code = self.install("--modid", "10", "--fileid", "20", "--version", "2.0", "--file-version", "2", "--profile", "QA", "--replace", "Old Look")
        self.assertEqual(code, 0)
        mod = self.mo2 / "mods" / "Look 2.0"
        meta = configparser.ConfigParser(interpolation=None)
        meta.read(mod / "meta.ini", encoding="utf-8")
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.assertEqual((meta["General"]["fileid"], meta["General"]["nexusFileVersion"], meta["General"]["archiveSha256"]), ("20", "2", digest))
        self.assertEqual(meta["modops"]["fomod"], "Main / Look / Blue")
        self.assertEqual(modops.read_meta(mod)["archivesha256"], digest)
        stock = self.mo2 / "modops" / "stock" / "Look 2.0"
        manifest = json.loads((stock / "manifest.json").read_text(encoding="utf-8"))
        installed = {p.relative_to(mod).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in mod.rglob("*")
                     if p.is_file() and p.name != "meta.ini"}
        self.assertEqual((manifest["archive_sha256"], manifest["files"]), (digest, installed))
        self.assertEqual(sorted(p.relative_to(stock / "files").as_posix() for p in (stock / "files").rglob("*") if p.is_file()),
                         ["SKSE/Plugins/Look.ini", "SKSE/Plugins/Look.json"])
        self.assertEqual((stock / "files" / "SKSE/Plugins/Look.ini").read_bytes(), b"color=blue\r\n")
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_text(encoding="utf-8"), "# h\n+Look 2.0\n-Old Look\n")
        self.assertEqual(self.leftovers(), [])

    def test_failure_mid_install_leaves_nothing_behind(self):
        with mock.patch.object(modops, "capture_stock", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.install("--modid", "10", "--fileid", "20", "--profile", "QA")
        self.assertFalse((self.mo2 / "mods" / "Look 2.0").exists())
        self.assertEqual(self.leftovers(), [])
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_text(encoding="utf-8"), "# h\n+Old Look\n")

    def test_failed_profile_edit_rolls_back_folder_stock_and_lists(self):
        code = self.install("--modid", "10", "--fileid", "20", "--profile", "QA", "--replace", "Not There")
        self.assertEqual(code, 1)
        self.assertFalse((self.mo2 / "mods" / "Look 2.0").exists())
        self.assertFalse((self.mo2 / "modops" / "stock" / "Look 2.0").exists())
        self.assertEqual(self.leftovers(), [])

    def test_force_failure_restores_old_folder_and_success_replaces_it(self):
        old = self.mo2 / "mods" / "Old Look"
        before = {p.name: p.read_bytes() for p in old.rglob("*") if p.is_file()}
        with mock.patch.object(modops, "capture_stock", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.install("--modid", "10", "--fileid", "20", "--force", name="Old Look")
        self.assertEqual({p.name: p.read_bytes() for p in old.rglob("*") if p.is_file()}, before)
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.install("--modid", "10", "--fileid", "20", "--force", name="Old Look"), 0)
        self.assertEqual((old / "SKSE" / "Plugins" / "Look.ini").read_bytes(), b"color=blue\r\n")
        self.assertEqual(self.leftovers(), [])

    def test_rollback_that_cannot_put_the_old_folder_back_is_rollback_failed(self):
        real_rename = modops.os.rename

        def rename(src, dst):
            if Path(src).name.startswith(".modops-old-"):
                raise PermissionError("locked by another process")
            return real_rename(src, dst)

        out = self.tmp / "report.json"
        with mock.patch.object(modops, "capture_stock", side_effect=OSError("disk full")), mock.patch.object(modops.os, "rename", rename):
            code = run(["--mo2", str(self.mo2), "--report", str(out), "--rules", str(self.rules), "install", str(self.archive),
                        "--name", "Old Look", "--modid", "10", "--fileid", "20", "--force"])
        self.assertEqual(code, 5)
        rep = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((rep["status"], rep["findings"][-1]["code"]), ("ROLLBACK_FAILED", "ROLLBACK_FAILED"))
        self.assertIn("put back old mods/Old Look", rep["findings"][-1]["detail"])

    def test_mod_name_must_be_one_plain_folder(self):
        for name in ("../Escaped", "a/b", "a\\b", ".hidden", "Trailing.", " Space", "C:x"):
            self.assertEqual(self.install("--modid", "10", "--fileid", "20", name=name), 1, name)
        self.assertEqual(sorted(p.name for p in (self.mo2 / "mods").iterdir()), ["Old Look"])
        self.assertFalse((self.tmp / "Escaped").exists())

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.install("--modid", "10", "--fileid", "20", "--dry-run", "--profile", "QA"), 0)
        self.assertFalse((self.mo2 / "mods" / "Look 2.0").exists())
        self.assertFalse((self.mo2 / "modops").exists())

    def test_existing_folder_without_force_fails(self):
        self.assertEqual(self.install("--modid", "10", "--fileid", "20", name="Old Look"), 1)


if __name__ == "__main__":
    unittest.main()
