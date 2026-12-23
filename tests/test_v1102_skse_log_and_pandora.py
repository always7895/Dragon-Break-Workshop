"""v1.10.2: SKSE log filenames are not failure keywords, stale Pandora ActiveMods codes are turned off."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import fixture  # noqa: F401  a quiet PC
import modops_pandora as pandora  # noqa: E402
import modops_vfs_engine as vfs  # noqa: E402

DRIF = r"E:\mods\Disabled Reference Integrity Fix\SKSE\Plugins\DisabledReferenceIntegrityFix.dll"


def events(text):
    with tempfile.TemporaryDirectory() as root:
        (Path(root) / "SKSE").mkdir()
        (Path(root) / "SKSE" / "skse64.log").write_text(text, encoding="utf-8")
        return [(Path(e["plugin_path"].replace("\\", "/")).name, e["status"]) for e in vfs._read_log(SimpleNamespace(ini=Path(root)), None, [])["events"]]


class SkseLogTests(unittest.TestCase):
    def test_checking_line_with_keyword_in_filename_is_not_rejected(self):
        log = f"SKSE64 runtime: initialize (version = 1.6.1170 01069A00)\nchecking plugin {DRIF}\nchecking plugin E:\\mods\\Typing Mode\\SKSE\\Plugins\\aaaa_TypeMode.dll\n"
        self.assertEqual([], events(log))

    def test_real_disabled_line_still_rejected(self):
        log = f"checking plugin {DRIF}\nplugin {DRIF} (00000001 DRIF 00000001) disabled, address library needs to be updated\n"
        self.assertEqual([("DisabledReferenceIntegrityFix.dll", "REJECTED")], events(log))

    def test_error_and_failed_filenames_do_not_false_positive(self):
        log = "checking plugin ErrorFix.dll\nchecking plugin FailedQuestFix.dll\nchecking plugin IncompatibleFix.dll\nplugin ErrorFix.dll (00000001 x 00000001) loaded correctly\ncouldn't load plugin FailedQuestFix.dll\n"
        self.assertEqual([("ErrorFix.dll", "LOADED"), ("FailedQuestFix.dll", "REJECTED")], events(log))

    def test_only_first_plugin_path_occurrence_is_stripped(self):
        log = "checking plugin Incompatible.dll\nplugin Incompatible.dll (00000001 x 00000001) reported by Incompatible.dll\n"
        self.assertEqual([("Incompatible.dll", "REJECTED")], events(log))


class PandoraStaleTests(unittest.TestCase):
    def test_stale_and_deactivated_codes_absent_from_vfs_are_turned_off(self):
        with tempfile.TemporaryDirectory() as root:
            mods, out = Path(root) / "mods", Path(root) / "out"
            folder = mods / "BFCO" / "Nemesis_Engine" / "mod" / "bfco"
            (folder / "1hm_behavior").mkdir(parents=True)
            (folder / "info.ini").write_text("name=bfco\nauto=\n", encoding="utf-8")
            (out / pandora.ACTIVE_FILE).parent.mkdir(parents=True)
            rows = [{"code": c, "active": True, "priority": i + 1} for i, c in enumerate(("bfco", "bfdodge", "dmac", "SkySA"))]
            (out / pandora.ACTIVE_FILE).write_text(json.dumps(rows), encoding="utf-8")
            plan = pandora.prepare_active_mods(out, mods, ["BFCO"], [], {"deactivate": ["bfdodge"]})
            saved = json.loads((out / pandora.ACTIVE_FILE).read_text(encoding="utf-8"))
            self.assertEqual((["bfco"], True), (plan["active"], plan["changed"]))
            self.assertEqual({"bfco": True, "bfdodge": False, "dmac": False, "SkySA": False}, {r["code"]: r["active"] for r in saved})
            self.assertEqual(["bfco"], pandora.verify_output(out, plan, {"verify": {"bfco": {"graphs": []}}}))

    def run_case(self, rows, spec=None, mods=("BFCO",)):
        with tempfile.TemporaryDirectory() as root:
            mods_dir, out = Path(root) / "mods", Path(root) / "out"
            (mods_dir / "BFCO" / "Nemesis_Engine" / "mod" / "SkySA" / "1hm_behavior").mkdir(parents=True)
            (out / pandora.ACTIVE_FILE).parent.mkdir(parents=True)
            (out / pandora.ACTIVE_FILE).write_text(json.dumps(rows), encoding="utf-8")
            plan = pandora.prepare_active_mods(out, mods_dir, list(mods), [], spec or {})
            return plan, json.loads((out / pandora.ACTIVE_FILE).read_text(encoding="utf-8"))

    def test_engine_builtins_stay_active_when_absent_from_mods(self):
        plan, saved = self.run_case([{"code": "pandora", "active": True, "priority": 1}, {"code": "nemesis", "active": True, "priority": 2}, {"code": "dmac", "active": True, "priority": 3}], mods=())
        self.assertEqual(["nemesis", "pandora"], plan["active"])
        self.assertEqual({"pandora": True, "nemesis": True, "dmac": False}, {r["code"]: r["active"] for r in saved})

    def test_mixed_case_none_code_and_explicit_deactivate(self):
        rows = [{"code": "skysa", "active": True, "priority": 1}, {"code": None, "active": True}, {"code": "Nemesis", "active": True, "priority": 3}, {"code": "OldMod", "active": True, "priority": 4}]
        plan, saved = self.run_case(rows, {"deactivate": ["NEMESIS"]})
        self.assertEqual(["skysa"], plan["active"])
        self.assertEqual({"skysa": True, "Nemesis": False, "OldMod": False}, {r["code"]: r["active"] for r in saved})
        self.assertNotIn("none", plan["active"])


if __name__ == "__main__":
    unittest.main()
