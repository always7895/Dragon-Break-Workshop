"""Synthetic MO2 tree for the MCM preset applier. Never touches a real installation."""
import contextlib
import json
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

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


    def test_required_preset_applied_and_effective_read_back(self):
        from fixture import modops
        (self.profile / "modlist.txt").write_text(
            "+" + modops_mcm.MOD_NAME + "\n+Synth\n", encoding="utf-8")
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        entry = report["presets"]["Synth"]
        self.assertEqual("APPLIED", entry["outcome"])
        self.assertTrue(entry["effective_verified"])
        self.assertEqual(str(self.target), entry["effective_path"])
        self.assertEqual([], report["blockers"])
        self.assertTrue(modops.require_mcm_presets(report))

    def test_declared_ui_owner_is_informational_not_a_failure(self):
        from fixture import modops
        owner = "Nordic UI - TrueHUD Patch Style 2 1.2"
        path = self.mo2 / "mods" / owner / "MCM" / "Settings" / "Synth.ini"
        path.parent.mkdir(parents=True)
        path.write_text("[General]\nbOn=7\n", encoding="utf-8")
        (self.profile / "modlist.txt").write_text(
            "+" + owner + "\n+Synth\n", encoding="utf-8")
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"],
                                  "intentional_owners": {"Synth": [owner]}}}
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        entry = report["presets"]["Synth"]
        self.assertEqual("INTENTIONAL_OWNER", entry["outcome"])
        self.assertEqual(owner, entry["provider"])
        self.assertEqual(str(path), entry["provider_path"])
        self.assertEqual([], report["blockers"])
        self.assertTrue(modops.require_mcm_presets(report))
        self.assertFalse(self.target.exists())
        self.assertIn("bOn=7", path.read_text(encoding="utf-8"))

    def _mcm_go_snapshot(self):
        from fixture import modops
        ctx = SimpleNamespace(mo2=self.mo2, profile="Main",
                              profile_dir=self.profile,
                              backup=self.mo2 / "backups",
                              ini=self.mo2 / "ini", game=self.mo2 / "game")
        for directory in (ctx.backup, ctx.ini, ctx.game):
            directory.mkdir(parents=True, exist_ok=True)
        return ctx, modops.snapshot(ctx, mods=[modops_mcm.MOD_NAME])

    def test_required_overwrite_matching_values_remains_effective_in_place(self):
        from fixture import modops
        source = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
        source.parent.mkdir(parents=True)
        original = b"[General]\nbOn=1\nsCap=owner state\n"
        source.write_bytes(original)
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        item = report["presets"]["Synth"]
        self.assertEqual("APPLIED", item["outcome"])
        self.assertEqual("overwrite", item["effective_via"])
        self.assertTrue(item["effective_verified"])
        self.assertEqual(str(source), item["effective_path"])
        self.assertEqual([], report["blockers"])
        self.assertTrue(modops.require_mcm_presets(report))
        self.assertEqual(original, source.read_bytes())
        self.assertFalse(self.target.exists())
        again = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        self.assertEqual("APPLIED", again["presets"]["Synth"]["outcome"])
        self.assertEqual(original, source.read_bytes())

    def test_required_overwrite_adoption_keeps_other_keys_and_snapshot_rolls_back(self):
        from fixture import modops
        (self.profile / "modlist.txt").write_text(
            "+" + modops_mcm.MOD_NAME + "\n+Synth\n", encoding="utf-8")
        source = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
        source.parent.mkdir(parents=True)
        original = (b"[General]\nbOn=9\nsCap=owner choice\n"
                    b"\n[Current]\nsScene=active scene\n"
                    b"[Diagnostics]\nsLoopStatus=running\n")
        source.write_bytes(original)
        untouched = self.mo2 / "overwrite" / "FilterStates.json"
        untouched.write_bytes(b'{"state":"keep"}')
        unrelated = source.with_name("Other.ini")
        unrelated.write_bytes(b"[General]\nbOn=9\n")
        self.target.parent.mkdir(parents=True)
        overlay_before = b"[Overlay]\nsOverlay=existing\n"
        self.target.write_bytes(overlay_before)
        ctx, snap = self._mcm_go_snapshot()
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets,
                       snapshot_dir=snap)
        item = report["presets"]["Synth"]
        self.assertEqual("APPLIED", item["outcome"], item)
        self.assertTrue(item["effective_verified"])
        self.assertFalse(source.exists())
        text = self.target.read_text(encoding="utf-8")
        for saved in ("bOn=1", "sCap=owner choice", "sScene=active scene",
                      "sLoopStatus=running", "sOverlay=existing"):
            self.assertIn(saved, text)
        self.assertIn("General.sCap", item["owner_kept"])
        self.assertIn("Current.sScene", item["owner_kept"])
        receipt = json.loads((self.folder / modops_mcm.RECEIPT).read_text())
        adopted = receipt["presets"]["Synth"]["overwrite_adoption"]
        self.assertEqual(modops_mcm._sha256(original), adopted["sha256"])
        self.assertEqual(original, Path(adopted["snapshot"]).read_bytes())
        self.assertEqual(b'{"state":"keep"}', untouched.read_bytes())
        self.assertEqual(b"[General]\nbOn=9\n", unrelated.read_bytes())
        self.assertEqual([], report["blockers"])
        # Real go failure hook restores both the managed overlay snapshot and
        # the exact adopted overwrite file, not just the MCM receipt.
        quiet(modops.restore_go_failure, ctx, None, snap)
        self.assertEqual(original, source.read_bytes())
        self.assertEqual(overlay_before, self.target.read_bytes())
        self.assertFalse((self.folder / modops_mcm.RECEIPT).exists())
        self.assertEqual(b'{"state":"keep"}', untouched.read_bytes())
        self.assertEqual(b"[General]\nbOn=9\n", unrelated.read_bytes())

    def test_overwrite_adoption_link_and_oversize_fail_closed(self):
        from fixture import modops
        (self.profile / "modlist.txt").write_text(
            "+" + modops_mcm.MOD_NAME + "\n+Synth\n", encoding="utf-8")
        source = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
        source.parent.mkdir(parents=True)
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        ctx, snap = self._mcm_go_snapshot()
        source.write_text("[General]\nbOn=9\n", encoding="utf-8")
        original_link_check = Path.is_symlink
        with mock.patch.object(Path, "is_symlink", autospec=True,
                               side_effect=lambda node: node == source or
                               original_link_check(node)):
            blocked = quiet(modops_mcm.apply, self.mo2, self.profile, presets,
                            snapshot_dir=snap)
        self.assertEqual("OVERWRITE_DRIFT",
                         blocked["presets"]["Synth"]["outcome"])
        self.assertIn("link", blocked["blockers"][0]["reason"])
        self.assertTrue(source.is_file())
        self.assertFalse(self.target.exists())
        source.write_bytes(b"[General]\nbOn=9\n" + b"x" * (64 * 1024))
        oversized = quiet(modops_mcm.apply, self.mo2, self.profile, presets,
                          snapshot_dir=snap)
        self.assertEqual("OVERWRITE_DRIFT",
                         oversized["presets"]["Synth"]["outcome"])
        self.assertIn("64 KiB", oversized["blockers"][0]["reason"])
        self.assertFalse(self.target.exists())
        self.assertTrue(source.is_file())
        with self.assertRaisesRegex(modops.ModopsError, "overwrite.*Synth.ini"):
            modops.require_mcm_presets(oversized)

    def test_failed_overwrite_adoption_keeps_block_and_original_file(self):
        from fixture import modops
        (self.profile / "modlist.txt").write_text(
            "+" + modops_mcm.MOD_NAME + "\n+Synth\n", encoding="utf-8")
        source = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
        source.parent.mkdir(parents=True)
        original = b"[General]\nbOn=9\n[Current]\nsScene=unchanged\n"
        source.write_bytes(original)
        ctx, snap = self._mcm_go_snapshot()
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        normal_write = modops_mcm._write_atomic

        def fail_overlay(path, payload):
            if Path(path) == self.target:
                raise OSError("synthetic disk full during overlay update")
            return normal_write(path, payload)

        with mock.patch.object(modops_mcm, "_write_atomic",
                               side_effect=fail_overlay):
            report = quiet(modops_mcm.apply, self.mo2, self.profile, presets,
                           snapshot_dir=snap)
        self.assertEqual("OVERWRITE_DRIFT", report["presets"]["Synth"]["outcome"])
        self.assertEqual(1, len(report["blockers"]))
        self.assertIn("synthetic disk full", report["blockers"][0]["reason"])
        self.assertEqual(original, source.read_bytes())
        self.assertFalse(self.target.exists())
        with self.assertRaises(modops.ModopsError):
            modops.require_mcm_presets(report)
        # The recorded snapshot itself remains verifiable for later rollback.
        restored = quiet(modops.restore_go_failure, ctx, None, snap)
        self.assertEqual(original, source.read_bytes())

    def test_uninstalled_required_preset_not_applicable_but_missing_keys_failed(self):
        from fixture import modops
        (self.profile / "modlist.txt").write_text(
            "+" + modops_mcm.MOD_NAME + "\n+Synth\n", encoding="utf-8")
        presets = {**self.presets({"bOn": 1}),
                   "Uninstalled": {"General": {"bEnabled": 1}},
                   "__policy__": {"required": ["Synth", "Uninstalled"]}}
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        self.assertEqual("APPLIED", report["presets"]["Synth"]["outcome"])
        self.assertEqual("NOT_APPLICABLE", report["presets"]["Uninstalled"]["outcome"])
        self.assertEqual([], report["blockers"])
        self.assertTrue(modops.require_mcm_presets(report))
        missing = {**self.presets({"bMissing": 1}),
                   "__policy__": {"required": ["Synth"]}}
        rejected = quiet(modops_mcm.apply, self.mo2, self.profile, missing)
        self.assertEqual("FAILED", rejected["presets"]["Synth"]["outcome"])
        self.assertTrue(rejected["blockers"])

    def test_required_overwrite_drift_fails_gate_with_file_path(self):
        from fixture import modops
        path = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"
        path.parent.mkdir(parents=True)
        path.write_text("[General]\nbOn=9\n", encoding="utf-8")
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        self.assertEqual("OVERWRITE_DRIFT", report["presets"]["Synth"]["outcome"])
        self.assertEqual(str(path), report["blockers"][0]["file"])
        self.assertIn("remove or relocate overwrite file", report["blockers"][0]["reason"])
        with self.assertRaisesRegex(modops.ModopsError, "Synth.*overwrite.*Synth.ini"):
            modops.require_mcm_presets(report)
        self.assertEqual("[General]\nbOn=9\n", path.read_text(encoding="utf-8"))
        self.assertFalse(self.target.exists())

    def test_effective_owner_edit_mismatch_fails_readback_gate(self):
        from fixture import modops
        (self.profile / "modlist.txt").write_text(
            "+" + modops_mcm.MOD_NAME + "\n+Synth\n", encoding="utf-8")
        presets = {**self.presets({"bOn": 1}),
                   "__policy__": {"required": ["Synth"]}}
        first = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        self.assertEqual("APPLIED", first["presets"]["Synth"]["outcome"])
        self.target.write_text(
            self.target.read_text(encoding="utf-8").replace("bOn=1", "bOn=9"),
            encoding="utf-8")
        report = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        self.assertEqual("kept", report["presets"]["Synth"]["file"])
        self.assertEqual("FAILED", report["presets"]["Synth"]["outcome"])
        self.assertIn("expected '1'", report["presets"]["Synth"]["reason"])
        self.assertIn("changed in game", report["presets"]["Synth"]["reason"])
        self.assertIn("remove the edited preset line to re-apply",
                      report["presets"]["Synth"]["reason"])
        with self.assertRaisesRegex(modops.ModopsError, "Synth.*expected"):
            modops.require_mcm_presets(report)
        self.assertIn("bOn=9", self.target.read_text(encoding="utf-8"))
        # The message's stated remediation must actually work: deleting the
        # changed preset line reseeds it while retaining unrelated owner keys.
        self.target.write_text(
            self.target.read_text(encoding="utf-8").replace("bOn=9\n", "") +
            "\n[Owner]\nsMemo=keep me\n", encoding="utf-8")
        fixed = quiet(modops_mcm.apply, self.mo2, self.profile, presets)
        self.assertEqual("APPLIED", fixed["presets"]["Synth"]["outcome"])
        self.assertTrue(fixed["presets"]["Synth"]["effective_verified"])
        self.assertIn("bOn=1", self.target.read_text(encoding="utf-8"))
        self.assertIn("sMemo=keep me", self.target.read_text(encoding="utf-8"))

    def test_unknown_provider_and_missing_keys_are_failed(self):
        from fixture import modops
        owner = self.mo2 / "mods" / "Unlisted UI" / "MCM" / "Settings" / "Synth.ini"
        owner.parent.mkdir(parents=True)
        owner.write_text("[General]\nbOn=8\n", encoding="utf-8")
        (self.profile / "modlist.txt").write_text(
            "+Unlisted UI\n+Synth\n", encoding="utf-8")
        report = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets({"bOn": 1}))
        self.assertEqual("FAILED", report["presets"]["Synth"]["outcome"])
        self.assertEqual(1, len(report["blockers"]))
        owner.unlink()
        unknown = quiet(modops_mcm.apply, self.mo2, self.profile,
                        self.presets({"bMissing": 1}))
        self.assertEqual("FAILED", unknown["presets"]["Synth"]["outcome"])
        self.assertEqual(1, len(unknown["blockers"]))

    def test_dry_run_writes_nothing(self):
        report = quiet(modops_mcm.apply, self.mo2, self.profile,
                       self.presets({"bOn": 1}), dry_run=True)
        self.assertEqual("would-write", report["presets"]["Synth"]["file"])
        self.assertFalse(self.folder.exists())


class BundledFirstRunMcmSmoke(unittest.TestCase):
    """No owner-local BTPS files or external download are required for the MCM settings."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="btps-first-run-")
        self.addCleanup(tmp.cleanup)
        self.mo2 = Path(tmp.name) / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        self.profile.mkdir(parents=True)
        (self.mo2 / "mods" / "BTPS").mkdir(parents=True)
        (self.mo2 / "mods" / "BTPS" / "BetterThirdPersonSelection.esp").write_bytes(b"fixture")
        (self.mo2 / "mods" / modops_mcm.MOD_NAME).mkdir(parents=True)
        (self.profile / "modlist.txt").write_text(
            "+ModOps - MCM Presets\n+BTPS\n", encoding="utf-8")
        self.presets = {
            "__policy__": {"required": ["BetterThirdPersonSelection"]},
            "BetterThirdPersonSelection": {
                "General": {"bIsEnabledInThirdPerson": 1,
                            "fMaxInteractionRange": 200.0},
                "Debug": {"bDraw_RayTraces": 0},
            },
        }

    def test_bundled_schema_applied_and_effective_before_launch(self):
        result = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        item = result["presets"]["BetterThirdPersonSelection"]
        self.assertEqual("APPLIED", item["outcome"])
        self.assertTrue(item["effective_verified"])
        self.assertEqual("bundled:config/mcm-bundled-schemas.json#BetterThirdPersonSelection",
                         item["source"])
        target = (self.mo2 / "mods" / modops_mcm.MOD_NAME / "MCM" /
                  "Settings" / "BetterThirdPersonSelection.ini")
        self.assertIn(b"bIsEnabledInThirdPerson=1", target.read_bytes())
        self.assertIn(b"fMaxInteractionRange=200.0", target.read_bytes())
        self.assertFalse(result["blockers"])
        again = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        self.assertEqual("kept", again["presets"]["BetterThirdPersonSelection"]["file"])

    def test_bundled_schema_refuses_unknown_key_instead_of_partial_success(self):
        self.presets["BetterThirdPersonSelection"]["General"]["bImaginaryPrompt"] = 1
        with self.assertRaisesRegex(modops_mcm.MCMPresetError, "schema drift"):
            quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        self.assertFalse((self.mo2 / "mods" / modops_mcm.MOD_NAME /
                          "MCM" / "Settings" / "BetterThirdPersonSelection.ini").exists())

    def test_absent_btps_plugin_does_not_claim_preset_applied(self):
        (self.mo2 / "mods" / "BTPS" / "BetterThirdPersonSelection.esp").unlink()
        result = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        item = result["presets"]["BetterThirdPersonSelection"]
        self.assertEqual("NOT_APPLICABLE", item["outcome"])
        self.assertFalse((self.mo2 / "mods" / modops_mcm.MOD_NAME /
                          "MCM" / "Settings" / "BetterThirdPersonSelection.ini").exists())

    def test_real_installed_defaults_take_precedence_over_bundled_schema(self):
        path = (self.mo2 / "mods" / "BTPS" / "MCM" / "Config" /
                "BetterThirdPersonSelection" / "settings.ini")
        path.parent.mkdir(parents=True)
        path.write_text("[General]\nbIsEnabledInThirdPerson=1\n"
                        "fMaxInteractionRange=200.0\n"
                        "[Debug]\nbDraw_RayTraces=0\n", encoding="utf-8")
        result = quiet(modops_mcm.apply, self.mo2, self.profile, self.presets)
        item = result["presets"]["BetterThirdPersonSelection"]
        self.assertEqual("APPLIED", item["outcome"])
        self.assertTrue(item["source"].startswith("mods/BTPS/MCM/Config"))


class McmProfileOverlaySmoke(unittest.TestCase):
    def test_write_profile_enables_mcm_overlay_with_high_priority(self):
        from fixture import FakeMO2, modops

        class Synthetic(FakeMO2, unittest.TestCase):
            pass

        fixture = Synthetic("runTest")
        fixture.setUp()
        try:
            entry = fixture.entry("Source Mod", kind="local")
            fixture.catalog([entry])
            (fixture.mo2 / "mods" / entry["name"]).mkdir(parents=True)
            (fixture.mo2 / "mods" / modops_mcm.MOD_NAME).mkdir(parents=True)
            fixture.ctx.profile_dir.mkdir(parents=True)
            modops.write_profile(fixture.ctx, [entry])
            lines = (fixture.ctx.profile_dir / "modlist.txt").read_text(
                encoding="utf-8-sig").splitlines()
            self.assertIn("+" + modops_mcm.MOD_NAME, lines)
            self.assertLess(lines.index("+" + modops_mcm.MOD_NAME),
                            lines.index("+" + entry["name"]))
        finally:
            fixture.doCleanups()


class VerifyAppliedSmoke(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mcm-verify-")
        self.addCleanup(temp.cleanup)
        self.mo2 = Path(temp.name) / "MO2"
        self.profile = self.mo2 / "profiles" / "Main"
        self.profile.mkdir(parents=True)
        (self.mo2 / "mods").mkdir()
        (self.mo2 / "overwrite").mkdir()
        (self.profile / "modlist.txt").write_text("+Synth\n", encoding="utf-8")
        cfg = self.mo2 / "mods" / "Synth" / "MCM" / "Config" / "Synth"
        cfg.mkdir(parents=True)
        self.defaults = cfg / "settings.ini"
        self.defaults.write_text(DEFAULTS, encoding="utf-8")
        self.ctx = SimpleNamespace(mo2=self.mo2, profile_dir=self.profile)
        self.presets = {"Synth": {"General": {"bOn": 1}}}
        self.overlay = self.mo2 / "mods" / modops_mcm.MOD_NAME / "MCM" / "Settings" / "Synth.ini"
        self.overwrite = self.mo2 / "overwrite" / "MCM" / "Settings" / "Synth.ini"

    def set_modlist(self, *names):
        self.profile.joinpath("modlist.txt").write_text(
            "".join(f"+{name}\n" for name in names), encoding="utf-8")

    def write_applied(self, presets=None):
        self.set_modlist(modops_mcm.MOD_NAME, "Synth")
        quiet(modops_mcm.apply, self.mo2, self.profile, presets or self.presets)

    def test_equal_values_pass(self):
        self.write_applied()
        result = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual("PASS", result["status"])
        self.assertEqual([], result["differences"])
        self.assertEqual(["Synth"], [c["preset"] for c in result["checked"]])

    def test_different_value_fails_with_difference(self):
        self.write_applied()
        self.overlay.write_text("[General]\nbOn=0\n", encoding="utf-8")
        result = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(1, len(result["differences"]))
        self.assertIn("expected '1', got '0'", result["differences"][0])

    def test_missing_file_fails(self):
        self.set_modlist("Synth")
        result = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual("FAIL", result["status"])
        self.assertIn("no MCM/Settings/Synth.ini provider", result["differences"][0])

    def test_missing_key_fails(self):
        self.write_applied()
        self.overlay.write_text("[General]\nsCap=abc\n", encoding="utf-8")
        result = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual("FAIL", result["status"])
        self.assertIn("missing key", result["differences"][0])

    def test_unknown_key_fails_verification(self):
        self.write_applied()
        presets = {"Synth": {"General": {"bOn": 1, "bGone": 1}}}
        result = modops_mcm.verify_applied(self.ctx, presets)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual({"Synth": ["General.bGone (unknown key)"]}, result["skipped_keys"])
        self.assertIn("bGone", result["differences"][0])

    def test_numbers_compare_numerically(self):
        self.defaults.write_text("[General]\nbOn=0\nfScale=1.0\n", encoding="utf-8")
        presets = {"Synth": {"General": {"fScale": 1.5}}}
        self.write_applied(presets)
        self.overlay.write_text("[General]\nfScale=1.500000\n", encoding="utf-8")
        self.assertEqual("PASS", modops_mcm.verify_applied(self.ctx, presets)["status"])
        self.overlay.write_text("[General]\nfScale=1.6\n", encoding="utf-8")
        self.assertEqual("FAIL", modops_mcm.verify_applied(self.ctx, presets)["status"])

    def test_overwrite_takes_precedence_over_overlay(self):
        self.write_applied()
        self.overwrite.parent.mkdir(parents=True)
        self.overwrite.write_text("[General]\nbOn=0\n", encoding="utf-8")
        result = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual("overwrite", result["checked"][0]["provider"])
        self.assertIn("got '0'", result["differences"][0])

    def test_declared_intentional_owner_is_listed_not_compared(self):
        owner = self.mo2 / "mods" / "Owner" / "MCM" / "Settings"
        owner.mkdir(parents=True)
        (owner / "Synth.ini").write_text("[General]\nbOn=0\n", encoding="utf-8")
        self.set_modlist("Owner", "Synth")
        presets = dict(self.presets, __policy__={"intentional_owners": {"Synth": ["Owner"]}})
        result = modops_mcm.verify_applied(self.ctx, presets)
        self.assertEqual("PASS", result["status"])
        self.assertEqual(["Synth"], [r["preset"] for r in result["intentional_owner"]])

    def test_overlay_winner_is_compared_even_if_listed_as_owner(self):
        self.write_applied()
        self.overlay.write_text("[General]\nbOn=0\n", encoding="utf-8")
        presets = dict(self.presets, __policy__={
            "intentional_owners": {"Synth": [modops_mcm.MOD_NAME]}})
        result = modops_mcm.verify_applied(self.ctx, presets)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual([], result["intentional_owner"])

    def test_not_applicable_preset_alone_is_not_a_pass(self):
        presets = {"Other": {"General": {"bOn": 1}}}
        result = modops_mcm.verify_applied(self.ctx, presets)
        self.assertEqual(["Other"], result["not_applicable"])
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(["no applicable preset to verify"], result["differences"])

    def test_unreadable_defaults_fail_with_difference(self):
        self.defaults.write_text("not an ini file\n", encoding="utf-8")
        result = modops_mcm.verify_applied(self.ctx, self.presets)
        self.assertEqual("FAIL", result["status"])
        self.assertIn("defaults unreadable", result["differences"][0])

    def test_duplicate_preset_key_fails_with_difference(self):
        presets = {"Synth": {"General": {"bOn": 1, "BON": 1}}}
        result = modops_mcm.verify_applied(self.ctx, presets)
        self.assertEqual("FAIL", result["status"])
        self.assertIn("duplicate key", result["differences"][0])

    def test_coverage_splits_defaults_ok_from_unreviewed(self):
        cfg = self.mo2 / "mods" / "Other" / "MCM" / "Config"
        for pid in ("Other", "Third"):
            (cfg / pid).mkdir(parents=True)
            (cfg / pid / "settings.ini").write_text(DEFAULTS, encoding="utf-8")
        self.set_modlist("Other", "Synth")
        presets = {"Synth": {"General": {"bOn": 1}},
                   "__policy__": {"defaults_ok": {"Other": "author defaults kept"}}}
        report = modops_mcm.mcm_coverage(self.ctx, presets)
        self.assertEqual(2, report["mods_with_mcm"])
        self.assertEqual([{"mod": "Other", "mcm_id": "Other",
                           "reason": "author defaults kept"}], report["without_preset_ok"])
        self.assertEqual([{"mod": "Other", "mcm_id": "Third"}],
                         report["without_preset_unreviewed"])
        presets["__policy__"] = {}
        report = modops_mcm.mcm_coverage(self.ctx, presets)
        self.assertEqual([], report["without_preset_ok"])
        self.assertEqual([{"mod": "Other", "mcm_id": "Other"},
                          {"mod": "Other", "mcm_id": "Third"}],
                         report["without_preset_unreviewed"])

    def test_coverage_ignores_config_that_is_a_file(self):
        bad = self.mo2 / "mods" / "Bad" / "MCM"
        bad.mkdir(parents=True)
        (bad / "Config").write_text("not a folder", encoding="utf-8")
        self.set_modlist("Bad", "Synth")
        report = modops_mcm.mcm_coverage(self.ctx, self.presets)
        self.assertEqual({"mods_with_mcm": 1, "without_preset_ok": [],
                          "without_preset_unreviewed": []}, report)


if __name__ == "__main__":
    unittest.main()
