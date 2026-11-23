import os
import stat
import unittest
from unittest import mock

from fixture import FakeMO2, modops


class ACLSmoke(FakeMO2, unittest.TestCase):
    def windows_admin(self, elevated):
        platform = mock.patch.object(modops.sys, "platform", "win32")
        windll = mock.patch.object(modops.ctypes, "windll", mock.Mock(
            shell32=mock.Mock(IsUserAnAdmin=mock.Mock(return_value=elevated))), create=True)
        platform.start()
        windll.start()
        self.addCleanup(platform.stop)
        self.addCleanup(windll.stop)

    def test_staging_inherits_parent_and_cleans_up_on_error(self):
        original_mkdir = os.mkdir
        with mock.patch.object(modops.os, "mkdir", wraps=original_mkdir) as mkdir:
            with self.assertRaisesRegex(RuntimeError, "failure"):
                with modops.staging_dir(self.mo2 / "mods", ".stage-") as stage:
                    self.assertTrue(stage.is_dir())
                    (stage / "payload").write_bytes(b"data")
                    mkdir.assert_called_once_with(stage)
                    raise RuntimeError("failure")
        self.assertFalse(stage.exists())

    def test_staging_removes_read_only_file_after_error(self):
        with self.assertRaisesRegex(RuntimeError, "original failure"):
            with modops.staging_dir(self.mo2 / "mods", ".stage-") as stage:
                payload = stage / "readonly.dat"
                payload.write_bytes(b"archive data")
                os.chmod(payload, stat.S_IREAD)
                raise RuntimeError("original failure")
        self.assertFalse(stage.exists())

    def test_absent_receipt_resets_roots_once_then_skips(self):
        self.windows_admin(True)
        overwrite = self.mo2 / "overwrite"
        overwrite.mkdir()
        receipt = self.mo2 / "modops" / "acl-reset.json"
        with mock.patch.object(modops.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, \
             mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
            modops.repair_mod_acls(self.ctx)
        self.assertEqual([
            mock.call(["icacls", str(self.mo2 / "mods"), "/reset", "/T", "/C", "/Q"],
                      capture_output=True, text=True, errors="replace", check=False, creationflags=modops.NO_WINDOW),
            mock.call(["icacls", str(overwrite), "/reset", "/T", "/C", "/Q"],
                      capture_output=True, text=True, errors="replace", check=False, creationflags=modops.NO_WINDOW),
        ], run.call_args_list)
        data = modops.load_json(receipt)
        self.assertEqual("modops.acl-reset.v1", data["schema"])
        self.assertEqual({"mods": 0, "overwrite": 0}, data["exit_codes"])
        self.assertRegex(data["date"], r"^\d{8}T\d{6}Z$")
        printed.assert_called_once_with("[acl] reset inheritance under mods (one time)")

    def test_missing_overwrite_is_not_invoked(self):
        self.windows_admin(True)
        with mock.patch.object(modops.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            modops.repair_mod_acls(self.ctx)
        run.assert_called_once_with(["icacls", str(self.mo2 / "mods"), "/reset", "/T", "/C", "/Q"],
                                    capture_output=True, text=True, errors="replace", check=False, creationflags=modops.NO_WINDOW)
        self.assertEqual({"mods": 0}, modops.load_json(self.mo2 / "modops" / "acl-reset.json")["exit_codes"])

    def test_nonzero_exit_leaves_no_receipt_and_next_go_retries(self):
        self.windows_admin(True)
        (self.mo2 / "overwrite").mkdir()
        receipt = self.mo2 / "modops" / "acl-reset.json"
        results = [mock.Mock(returncode=0), mock.Mock(returncode=5),
                   mock.Mock(returncode=0), mock.Mock(returncode=0)]
        with mock.patch.object(modops.subprocess, "run", side_effect=results) as run, \
             mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
            self.assertFalse(receipt.exists())
            self.assertIn("warning", printed.call_args.args[0])
            modops.repair_mod_acls(self.ctx)
        self.assertEqual(4, run.call_count)
        self.assertEqual({"mods": 0, "overwrite": 0}, modops.load_json(receipt)["exit_codes"])

    def test_non_elevated_only_reports_unreadable_folders(self):
        self.windows_admin(False)
        blocked = self.mo2 / "mods" / "Blocked"
        blocked.mkdir()
        original_scandir = os.scandir
        def scandir(path):
            if str(path) == str(blocked):
                raise PermissionError("denied")
            return original_scandir(path)
        with mock.patch.object(modops.os, "scandir", side_effect=scandir), \
             mock.patch.object(modops.subprocess, "run") as run, \
             mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
        run.assert_not_called()
        self.assertFalse((self.mo2 / "modops" / "acl-reset.json").exists())
        printed.assert_called_once_with("[acl] 1 folders unreadable; rerun go elevated to repair")

    def test_outside_path_is_refused(self):
        outside = self.base / "Outside"
        outside.mkdir()
        with self.assertRaisesRegex(modops.ModopsError, "outside MO2"):
            modops._acl_check_tree(self.ctx, outside)

    def test_reparse_point_prevents_all_resets(self):
        self.windows_admin(True)
        marker = self.mo2 / "mods" / "Candidate" / "link"
        marker.mkdir(parents=True)
        original = modops._acl_reparse_point
        with mock.patch.object(modops, "_acl_reparse_point", side_effect=lambda p: p == marker or original(p)), \
             mock.patch.object(modops.subprocess, "run") as run, \
             mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
        run.assert_not_called()
        self.assertFalse((self.mo2 / "modops" / "acl-reset.json").exists())
        self.assertIn("reparse point", printed.call_args.args[0])
