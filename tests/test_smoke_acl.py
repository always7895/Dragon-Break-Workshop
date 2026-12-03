import os, stat, unittest
from unittest import mock
from fixture import FakeMO2, modops

class ACLSmoke(FakeMO2, unittest.TestCase):
    def windows_admin(self, elevated):
        for p in (mock.patch.object(modops.sys, "platform", "win32"),
                  mock.patch.object(modops.ctypes, "windll", mock.Mock(shell32=mock.Mock(IsUserAnAdmin=mock.Mock(return_value=elevated))), create=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_staging_inheritance_cleanup_and_outside_guard(self):
        orig_mkdir = os.mkdir
        with mock.patch.object(modops.os, "mkdir", wraps=orig_mkdir) as mkdir, self.assertRaisesRegex(RuntimeError, "failure"):
            with modops.staging_dir(self.mo2 / "mods", ".stage-") as stage:
                self.assertTrue(stage.is_dir())
                (stage / "payload").write_bytes(b"data")
                mkdir.assert_called_once_with(stage)
                raise RuntimeError("failure")
        self.assertFalse(stage.exists())

        with self.assertRaisesRegex(RuntimeError, "original failure"):
            with modops.staging_dir(self.mo2 / "mods", ".stage-") as stage2:
                payload = stage2 / "readonly.dat"
                payload.write_bytes(b"archive data")
                os.chmod(payload, stat.S_IREAD)
                raise RuntimeError("original failure")
        self.assertFalse(stage2.exists())

        outside = self.base / "Outside"
        outside.mkdir()
        with self.assertRaisesRegex(modops.ModopsError, "outside MO2"):
            modops._acl_check_tree(self.ctx, outside)

    def test_acl_repair_receipts_non_elevated_and_reparse(self):
        self.windows_admin(True)
        receipt = self.mo2 / "modops" / "acl-reset.json"
        kw = dict(capture_output=True, text=True, errors="replace", check=False, creationflags=modops.NO_WINDOW)
        with mock.patch.object(modops.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            modops.repair_mod_acls(self.ctx)
        run.assert_called_once_with(["icacls", str(self.mo2 / "mods"), "/reset", "/T", "/C", "/Q"], **kw)
        self.assertEqual({"mods": 0}, modops.load_json(receipt)["exit_codes"])
        receipt.unlink()

        overwrite = self.mo2 / "overwrite"
        overwrite.mkdir()
        with mock.patch.object(modops.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
            modops.repair_mod_acls(self.ctx)
        self.assertEqual([mock.call(["icacls", str(self.mo2 / "mods"), "/reset", "/T", "/C", "/Q"], **kw),
                          mock.call(["icacls", str(overwrite), "/reset", "/T", "/C", "/Q"], **kw)], run.call_args_list)
        data = modops.load_json(receipt)
        self.assertEqual(("modops.acl-reset.v1", {"mods": 0, "overwrite": 0}), (data["schema"], data["exit_codes"]))
        self.assertRegex(data["date"], r"^\d{8}T\d{6}Z$")
        printed.assert_called_once_with("[acl] reset inheritance under mods (one time)")
        receipt.unlink()

        with mock.patch.object(modops.subprocess, "run", side_effect=[mock.Mock(returncode=0), mock.Mock(returncode=5), mock.Mock(returncode=0), mock.Mock(returncode=0)]) as run, mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
            self.assertTrue(not receipt.exists() and "warning" in printed.call_args.args[0])
            modops.repair_mod_acls(self.ctx)
        self.assertEqual((4, {"mods": 0, "overwrite": 0}), (run.call_count, modops.load_json(receipt)["exit_codes"]))
        receipt.unlink()

        marker = self.mo2 / "mods" / "Candidate" / "link"
        marker.mkdir(parents=True)
        orig_rep = modops._acl_reparse_point
        with mock.patch.object(modops, "_acl_reparse_point", side_effect=lambda p: p == marker or orig_rep(p)), mock.patch.object(modops.subprocess, "run") as run, mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
        self.assertTrue(run.call_count == 0 and not receipt.exists() and "reparse point" in printed.call_args.args[0])

        self.windows_admin(False)
        blocked = self.mo2 / "mods" / "Blocked"
        blocked.mkdir()
        orig_scan = os.scandir
        with mock.patch.object(modops.os, "scandir", side_effect=lambda p: (_ for _ in ()).throw(PermissionError("denied")) if str(p) == str(blocked) else orig_scan(p)), \
             mock.patch.object(modops.subprocess, "run") as run, mock.patch("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
        self.assertTrue(run.call_count == 0 and not receipt.exists())
        printed.assert_called_once_with("[acl] 1 folders unreadable; rerun go elevated to repair")

if __name__ == "__main__":
    unittest.main()
