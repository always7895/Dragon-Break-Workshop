import os, stat, unittest
from unittest import mock
from fixture import FakeMO2, modops, pm, pn, po, md, ae, af, at

class ACLSmoke(FakeMO2, unittest.TestCase):
    def windows_admin(self, elevated):
        import modops_win32
        fake = mock.Mock(IsUserAnAdmin=mock.Mock(return_value=elevated))
        for p in (pn(modops.sys, "platform", "win32"), po(modops_win32, "dll", fake)):
            p.start()
            self.addCleanup(p.stop)

    def test_staging_inheritance_cleanup_and_outside_guard(self):
        orig_mkdir = os.mkdir
        with po(modops.os, "mkdir", wraps=orig_mkdir) as mkdir, self.assertRaisesRegex(RuntimeError, "failure"):
            with modops.staging_dir(self.mo2 / "mods", ".stage-") as stage:
                at(stage.is_dir())
                (stage / "payload").write_bytes(b"data")
                mkdir.assert_called_once_with(stage)
                raise RuntimeError("failure")
        af(stage.exists())
        with self.assertRaisesRegex(RuntimeError, "original failure"):
            with modops.staging_dir(self.mo2 / "mods", ".stage-") as stage2:
                payload = stage2 / "readonly.dat"
                payload.write_bytes(b"archive data")
                os.chmod(payload, stat.S_IREAD)
                raise RuntimeError("original failure")
        af(stage2.exists())
        outside = self.base / "Outside"
        outside.mkdir()
        with self.assertRaisesRegex(modops.ModopsError, "outside MO2"):
            modops._acl_check_tree(self.ctx, outside)

    def test_acl_repair_receipts_non_elevated_and_reparse(self):
        self.windows_admin(True)
        receipt = self.mo2 / 'modops/acl-reset.json'
        kw = dict(capture_output=True, text=True, errors="replace", check=False, creationflags=modops.NO_WINDOW)
        with po(modops.subprocess, "run", mock.Mock(returncode=0)) as run:
            modops.repair_mod_acls(self.ctx)
        run.assert_called_once_with(["icacls", str(self.mo2 / "mods"), "/reset", "/T", "/C", "/Q"], **kw)
        ae({"mods": 0}, modops.load_json(receipt)["exit_codes"])
        receipt.unlink()
        overwrite = self.mo2 / "overwrite"
        overwrite.mkdir()
        with po(modops.subprocess, "run", mock.Mock(returncode=0)) as run, pm("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
            modops.repair_mod_acls(self.ctx)
        ae([mock.call(["icacls", str(self.mo2 / "mods"), "/reset", "/T", "/C", "/Q"], **kw),
                          mock.call(["icacls", str(overwrite), "/reset", "/T", "/C", "/Q"], **kw)], run.call_args_list)
        data = modops.load_json(receipt)
        ae(("modops.acl-reset.v1", {"mods": 0, "overwrite": 0}), (data["schema"], data["exit_codes"]))
        self.assertRegex(data["date"], r"^\d{8}T\d{6}Z$")
        printed.assert_called_once_with("[acl] reset inheritance under mods (one time)")
        receipt.unlink()
        with po(modops.subprocess, "run", se=[mock.Mock(returncode=0), mock.Mock(returncode=5), mock.Mock(returncode=0),
            mock.Mock(returncode=0)]) as run, pm("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
            at(not receipt.exists() and "warning" in printed.call_args.args[0])
            modops.repair_mod_acls(self.ctx)
        ae((4, {"mods": 0, "overwrite": 0}), (run.call_count, modops.load_json(receipt)["exit_codes"]))
        receipt.unlink()
        marker = self.mp('Candidate/link')
        md(marker)
        orig_rep = modops._acl_reparse_point
        with po(modops, "_acl_reparse_point", se=lambda p: p == marker or orig_rep(p)), po(modops.subprocess, "run") as run, pm("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
        at(run.call_count == 0 and not receipt.exists() and "reparse point" in printed.call_args.args[0])
        self.windows_admin(False)
        blocked = self.mp('Blocked')
        blocked.mkdir()
        orig_scan = os.scandir
        with po(modops.os, "scandir", se=lambda p: (_ for _ in ()).throw(PermissionError("denied")) if str(p) == str(blocked) else orig_scan(p)), \
             po(modops.subprocess, "run") as run, pm("builtins.print") as printed:
            modops.repair_mod_acls(self.ctx)
        at(run.call_count == 0 and not receipt.exists())
        printed.assert_called_once_with("[acl] 1 folders unreadable; rerun go elevated to repair")
