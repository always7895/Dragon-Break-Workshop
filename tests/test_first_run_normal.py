"""Offline normal GO/PLAY first-run deployment. No game or MO2 is started."""
import hashlib
import json
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops
import modops_first_run as first_run
from modops_stability import parse_skse_version


class NormalFirstRunSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([])
        self.folder = self.mo2 / "mods" / first_run.MOD_NAME

    def test_pinned_source_and_native_dll_are_exact_and_skse_compatible(self):
        policy = first_run.verify_pin()
        self.assertEqual("ModOpsFirstRun", policy["plugin"])
        self.assertEqual(policy["source_sha256"],
                         hashlib.sha256(first_run.SOURCE.read_bytes()).hexdigest())
        self.assertEqual(policy["dll_sha256"],
                         hashlib.sha256(first_run.DLL.read_bytes()).hexdigest())
        header = parse_skse_version(first_run.DLL)
        self.assertEqual(("HEADER_OK", True), (header["status"], header["compatible"]))

    def test_new_managed_mod_is_exact_idempotent_and_enabled_before_launch(self):
        self.assertEqual("INSTALLED", first_run.install(self.ctx)["status"])
        dll = self.folder / first_run.REL
        before = dll.read_bytes()
        self.assertEqual("EXACT", first_run.install(self.ctx)["status"])
        self.assertEqual(before, dll.read_bytes())
        self.assertEqual(first_run.verify_pin()["dll_sha256"], first_run.sha256(dll))
        modops.write_profile(self.ctx, [self.entry("Other")])
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(
            encoding="utf-8-sig").splitlines()
        self.assertIn("+" + first_run.MOD_NAME, lines)

    def test_preexisting_unowned_mod_is_never_adopted_or_overwritten(self):
        self.folder.mkdir()
        marker = self.folder / "owner.ini"
        marker.write_text("retain", encoding="utf-8")
        with self.assertRaisesRegex(first_run.FirstRunError, "owned receipt"):
            first_run.install(self.ctx)
        self.assertEqual("retain", marker.read_text(encoding="utf-8"))
        self.assertFalse((self.folder / first_run.REL).exists())

    def test_pinned_installed_dll_tamper_is_refused(self):
        first_run.install(self.ctx)
        dll = self.folder / first_run.REL
        dll.write_bytes(b"unexpected")
        with self.assertRaisesRegex(first_run.FirstRunError, "modified"):
            first_run.install(self.ctx)
        self.assertEqual(b"unexpected", dll.read_bytes())

    def _older_component(self, dll_bytes):
        """Simulate an unmodified component installed under an older pin."""
        first_run.install(self.ctx)
        old_sha = hashlib.sha256(dll_bytes).hexdigest()
        (self.folder / first_run.REL).write_bytes(dll_bytes)
        receipt = self.folder / first_run.RECEIPT
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        saved["dll_sha256"] = old_sha
        receipt.write_text(json.dumps(saved), encoding="utf-8")
        return old_sha

    def test_pin_change_upgrades_an_unmodified_older_component(self):
        self._older_component(b"older pinned dll")
        result = first_run.install(self.ctx)
        self.assertEqual("UPGRADED", result["status"])
        dll = self.folder / first_run.REL
        self.assertEqual(first_run.DLL.read_bytes(), dll.read_bytes())
        saved = json.loads((self.folder / first_run.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual(first_run.verify_pin()["dll_sha256"], saved["dll_sha256"])
        self.assertEqual("EXACT", first_run.install(self.ctx)["status"])

    def test_modified_dll_with_older_receipt_is_refused(self):
        self._older_component(b"older pinned dll")
        dll = self.folder / first_run.REL
        dll.write_bytes(b"user edited")
        with self.assertRaisesRegex(first_run.FirstRunError, "modified"):
            first_run.install(self.ctx)
        self.assertEqual(b"user edited", dll.read_bytes())

    def test_same_pin_stays_exact_and_untouched(self):
        first_run.install(self.ctx)
        receipt = (self.folder / first_run.RECEIPT).read_bytes()
        self.assertEqual("EXACT", first_run.install(self.ctx)["status"])
        self.assertEqual(receipt, (self.folder / first_run.RECEIPT).read_bytes())

    def test_source_or_binary_digest_drift_fails_closed(self):
        with mock.patch.object(first_run, "sha256", return_value="0" * 64):
            with self.assertRaisesRegex(first_run.FirstRunError, "pin mismatch"):
                first_run.install(self.ctx)
        self.assertFalse(self.folder.exists())

    def test_native_code_only_suppresses_fresh_off_survival_prompt(self):
        source = first_run.SOURCE.read_text(encoding="utf-8")
        for token in ('kNewGame', 'kDataLoaded', 'kPostLoadGame',
                      'ccQDRSSE001-SurvivalMode.esl', '0x8DF', '0x826',
                      '0x828', 'prompted->value = 1.0f',
                      'enabled->value != 0.0f', 'toggle->value != 0.0f',
                      'AddTask(', 'FIRST_RUN_PLUGIN_INITIALIZED_NORMAL_GO_PLAY'):
            self.assertIn(token, source)
        for unsafe in ('SendInput(', 'MessageBox(', 'ShowMenu(', 'WinExec('):
            self.assertNotIn(unsafe, source)

    def test_go_path_invokes_installer_before_profile_and_game_stage(self):
        source = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        stage = source.split("def run_go(", 1)[1].split("def require_mcm_presets(", 1)[0]
        self.assertLess(stage.index("first_run = install_first_run(ctx)"),
                        stage.index("write_profile(ctx,entries)"))
        self.assertLess(stage.index("write_profile(ctx,entries)"),
                        stage.rindex("outcome = run_one_game_stage(ctx, args, entries)"))
        # The earlier fastpath invocation is separately limited to a
        # successful saved first-run/prelaunch receipt and all safety checks.
        self.assertIn("fastpath_current(ctx, entries, requires_install=requires_install)", stage)
        self.assertIn('touched.append("ModOps - First Run")', stage)
        self.assertIn('ModOps - First Run', source.split("def write_profile(", 1)[1])


if __name__ == "__main__":
    unittest.main()
