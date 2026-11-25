"""Offline Windows ACL-repair decisions; no real icacls or game invocation."""
import contextlib
import inspect
import io
import subprocess
import unittest
from unittest import mock

from fixture import FakeMO2, modops


class PrivateChtAclSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.folder = self.mo2 / "mods" / "ModOps - CHT Fill"
        self.folder.mkdir()
        self.icacls = self.base / "Windows" / "System32" / "icacls.exe"
        self.icacls.parent.mkdir(parents=True)
        self.icacls.write_bytes(b"test-only-not-executable")

    def invoke(self, *, protected=True, returncode=0):
        detector = mock.Mock(return_value=protected)
        runner = mock.Mock(return_value=subprocess.CompletedProcess(
            ["icacls"], returncode, stdout="processed", stderr="denied"))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = modops.repair_cht_fill_private_acl(
                self.ctx, windows=True, icacls=self.icacls,
                detector=detector, runner=runner)
        return result, detector, runner, output.getvalue()

    def test_only_protected_dacl_invokes_absolute_icacls_and_prints_success(self):
        result, detector, runner, text = self.invoke()
        self.assertTrue(result)
        detector.assert_called_once_with(self.folder)
        runner.assert_called_once_with(
            [str(self.icacls), str(self.folder), "/reset", "/T", "/Q"],
            capture_output=True, text=True, timeout=60, check=False, creationflags=modops.NO_WINDOW)
        self.assertEqual("[cht] reset private ACL on ModOps - CHT Fill\n", text)

    def test_inherited_dacl_never_invokes_reset(self):
        result, detector, runner, text = self.invoke(protected=False)
        self.assertFalse(result)
        detector.assert_called_once_with(self.folder)
        runner.assert_not_called()
        self.assertEqual("", text)

    def test_non_windows_absent_tool_and_absent_folder_skip_without_acl_probes(self):
        detector = mock.Mock(side_effect=AssertionError("must not inspect"))
        runner = mock.Mock(side_effect=AssertionError("must not reset"))
        for windows, icacls, absent in ((False, self.icacls, False),
                                         (True, self.base / "missing.exe", False),
                                         (True, self.icacls, True)):
            if absent:
                self.folder.rmdir()
            with self.subTest(windows=windows, absent=absent):
                self.assertFalse(modops.repair_cht_fill_private_acl(
                    self.ctx, windows=windows, icacls=icacls,
                    detector=detector, runner=runner))
        detector.assert_not_called()
        runner.assert_not_called()

    def test_icacls_failure_warns_and_continues(self):
        result, _, runner, text = self.invoke(returncode=5)
        self.assertFalse(result)
        runner.assert_called_once()
        self.assertIn("[cht] warning: private ACL reset failed:", text)
        self.assertIn("icacls exit 5", text)

    def test_security_descriptor_probe_failure_warns_and_continues(self):
        detector = mock.Mock(side_effect=PermissionError("ACL unavailable"))
        runner = mock.Mock()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertFalse(modops.repair_cht_fill_private_acl(
                self.ctx, windows=True, icacls=self.icacls,
                detector=detector, runner=runner))
        runner.assert_not_called()
        self.assertIn("ACL unavailable", stdout.getvalue())

    def test_go_calls_repair_immediately_before_cht_stage(self):
        source = inspect.getsource(modops.run_go)
        self.assertIn('repair_cht_fill_private_acl(ctx)\n        go_cht_fill(ctx)', source)


if __name__ == "__main__":
    unittest.main()
