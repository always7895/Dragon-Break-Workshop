import contextlib, inspect, io, subprocess, unittest
from unittest import mock
from fixture import FakeMO2, modops, put, md, ae, af, at
class PrivateChtAclSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.folder = self.mp('ModOps - CHT Fill')
        self.folder.mkdir()
        self.icacls = self.base / 'Windows/System32/icacls.exe'
        md(self.icacls.parent)
        put(self.icacls, b"test-only-not-executable")
    def invoke(self, *, protected=True, returncode=0):
        detector = mock.Mock(return_value=protected)
        runner = mock.Mock(return_value=subprocess.CompletedProcess( ["icacls"], returncode, stdout="processed", stderr="denied"))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = modops.repair_cht_fill_private_acl( self.ctx, windows=True, icacls=self.icacls, detector=detector, runner=runner)
        return result, detector, runner, output.getvalue()
    def test_acl_repair_decisions_and_failures(self):
        result, detector, runner, text = self.invoke()
        at(result)
        detector.assert_called_once_with(self.folder)
        runner.assert_called_once_with( [str(self.icacls), str(self.folder), "/reset", "/T", "/Q"], capture_output=True, text=True, timeout=60, check=False, creationflags=modops.NO_WINDOW)
        ae("[cht] reset private ACL on ModOps - CHT Fill\n", text)
        result, detector, runner, text = self.invoke(protected=False)
        af(result)
        detector.assert_called_once_with(self.folder)
        runner.assert_not_called()
        ae("", text)
        result, _, runner, text = self.invoke(returncode=5)
        af(result)
        runner.assert_called_once()
        at(("[cht] warning: private ACL reset failed:") in (text) and ("icacls exit 5") in (text))
        detector = mock.Mock(side_effect=PermissionError("ACL unavailable"))
        runner = mock.Mock()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            af(modops.repair_cht_fill_private_acl( self.ctx, windows=True, icacls=self.icacls, detector=detector, runner=runner))
        runner.assert_not_called()
        self.assertIn("ACL unavailable", stdout.getvalue())
    def test_skip_guards_and_go_ordering(self):
        detector = mock.Mock(side_effect=AssertionError("must not inspect"))
        runner = mock.Mock(side_effect=AssertionError("must not reset"))
        for windows, icacls, absent in ((False, self.icacls, False), (True, self.base / "missing.exe", False), (True, self.icacls, True)):
            if absent:
                self.folder.rmdir()
            with self.subTest(windows=windows, absent=absent):
                af(modops.repair_cht_fill_private_acl( self.ctx, windows=windows, icacls=icacls, detector=detector, runner=runner))
        detector.assert_not_called()
        runner.assert_not_called()
        self.assertRegex(inspect.getsource(modops.go_chinese), r'repair_cht_fill_private_acl\(ctx\)\n +go_cht_fill\(ctx')
