"""Synthetic MO2 tree for the MCM preset applier. Never touches a real installation."""
import contextlib
import json
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_mcm

DEFAULTS = "[General]\nbOn=0\nsCap=abc\n\n[Debug]\nbDraw=0\n"


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


class McmPresetSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mcm-smoke-")
        self.addCleanup(temp.cleanup)
        self.mo2 = Path(temp.name) / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        self.profile.mkdir(parents=True)
        (self.mo2 / "mods").mkdir()
        (self.mo2 / "overwrite").mkdir()
        (self.profile / "modlist.txt").write_text("+Synth\n", encoding="utf-8")
        cfg = self.mo2 / "mods" / "Synth" / "MCM" / "Config" / "Synth"
        cfg.mkdir(parents=True)
        (cfg / "settings.ini").write_text(DEFAULTS, encoding="utf-8")
        self.folder = self.mo2 / "mods" / modops_mcm.MOD_NAME
        self.target = self.folder / "MCM" / "Settings" / "Synth.ini"

    def presets(self, pairs):
        return {"Synth": {"General": pairs}}

    def test_valid_key_written_with_receipt(self):
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 1}))
        self.assertEqual("written", report["presets"]["Synth"]["file"])
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("[General]", text)
        self.assertIn("bOn=1", text)
        self.assertNotIn("sCap", text)
        receipt = (self.folder / modops_mcm.RECEIPT).read_text(encoding="utf-8")
        self.assertIn(modops_mcm.SCHEMA, receipt)

    def test_unknown_key_skipped_and_never_written(self):
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 1, "bMissing": 1}))
        entry = report["presets"]["Synth"]
        self.assertEqual([{"key": "General.bMissing", "reason": "unknown key"}],
                         entry["skipped_keys"])
        self.assertNotIn("bMissing", self.target.read_text(encoding="utf-8"))

    def test_higher_priority_overwrite_is_respected(self):
        owned = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
        owned.parent.mkdir(parents=True)
        owned.write_text("[General]\nbOn=7\n", encoding="utf-8")
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 1}))
        entry = report["presets"]["Synth"]
        self.assertEqual("skipped", entry["status"])
        self.assertEqual("overwrite", entry["provider"])
        self.assertFalse(self.target.exists())
        self.assertEqual("[General]\nbOn=7\n", owned.read_text(encoding="utf-8"))

    def test_lower_priority_enabled_provider_is_respected(self):
        lower = self.mo2 / "mods" / "Lower" / "MCM" / "Settings"
        lower.mkdir(parents=True)
        (lower / "Synth.ini").write_text("[General]\nbOn=5\n", encoding="utf-8")
        (self.profile / "modlist.txt").write_text("+Synth\n+Lower\n", encoding="utf-8")
        report = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        entry = report["presets"]["Synth"]
        self.assertEqual("skipped", entry["status"])
        self.assertEqual("Lower", entry["provider"])
        self.assertFalse(self.target.exists())

    def test_a_receipt_without_baselines_still_takes_a_preset_change(self):
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        receipt_path = self.folder / modops_mcm.RECEIPT
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        for entry in receipt["presets"].values():
            entry.pop("written")
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 2}))
        self.assertIn("bOn=2", self.target.read_text(encoding="utf-8"))

    def test_second_run_is_idempotent(self):
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        first = self.target.read_bytes()
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 1}))
        self.assertEqual("kept", report["presets"]["Synth"]["file"])
        self.assertEqual("unchanged", report["receipt"])
        self.assertEqual(first, self.target.read_bytes())

    def test_owner_edit_survives_a_preset_change_and_other_keys_follow_it(self):
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1, "sCap": "x"}))
        self.target.write_text(self.target.read_text(encoding="utf-8").replace("bOn=1", "bOn=9"),
                               encoding="utf-8")
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 2, "sCap": "y"}))
        entry = report["presets"]["Synth"]
        self.assertEqual(["General.bOn"], entry["owner_kept"])
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("bOn=9", text)
        self.assertIn("sCap=y", text)

    def test_preset_unchanged_by_owner_is_reseeded_when_the_hash_changes(self):
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        report = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 3}))
        self.assertEqual([], report["presets"]["Synth"]["owner_kept"])
        self.assertIn("bOn=3", self.target.read_text(encoding="utf-8"))

    def test_a_stale_settings_file_is_removed_and_the_receipt_drops_it(self):
        quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertTrue(self.target.is_file())
        report = quiet(modops_mcm.apply, self.mo2, self.profile, {})
        self.assertEqual(["MCM/Settings/Synth.ini"], report["removed"])
        self.assertFalse(self.target.exists())
        receipt = (self.folder / modops_mcm.RECEIPT).read_text(encoding="utf-8")
        self.assertNotIn("Synth.ini", receipt)


    def test_dry_run_writes_nothing(self):
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 1}), dry_run=True)
        self.assertEqual("would-write", report["presets"]["Synth"]["file"])
        self.assertFalse(self.folder.exists())


if __name__ == "__main__":
    unittest.main()
