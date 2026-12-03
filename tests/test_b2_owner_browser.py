"""B2: owner-facing pages open in the configured browser, never a real one in tests."""
import contextlib, io, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops, modops_bootstrap as boot  # noqa: E402

class OpenClickPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.page, self.exe = Path(self.tmp.name) / "page.html", Path(self.tmp.name) / "browser.exe"
        self.page.write_text("x", encoding="utf-8")
        self.exe.write_text("x", encoding="utf-8")
        p = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "DBW_NO_OPEN_PAGES"}, clear=True)
        p.start()
        self.addCleanup(p.stop)

    def run_open(self, browser):
        out = io.StringIO()
        with mock.patch.object(modops.subprocess, "Popen") as popen, mock.patch.object(modops.os, "startfile", mock.Mock(), create=True) as sf, contextlib.redirect_stdout(out):
            return modops.open_click_page(self.page, browser), popen, sf, out.getvalue()

    def test_click_page_and_bootstrap_browser_handling(self):
        res, popen, sf, _ = self.run_open(str(self.exe))
        self.assertEqual((True, 0, [str(self.exe), self.page.resolve().as_uri()], None), (res, sf.call_count, popen.call_args[0][0], popen.call_args[1].get("shell") or None))

        res, popen, sf, _ = self.run_open(None)
        self.assertEqual((True, 0), (res, popen.call_count))
        sf.assert_called_once_with(str(self.page))

        res, popen, sf, out = self.run_open(str(Path(self.tmp.name) / "nope.exe"))
        self.assertEqual((True, 0, 1), (res, popen.call_count, len([ln for ln in out.splitlines() if "WARNING" in ln])))
        sf.assert_called_once_with(str(self.page))

        cmd = Path(self.tmp.name) / "b.cmd"
        cmd.write_text("x", encoding="utf-8")
        old = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, old)
        for val in ("browser.exe", str(cmd)):
            r, po, s, o = self.run_open(val)
            self.assertTrue(r and po.call_count == 0 and "WARNING" in o)
            s.assert_called_once_with(str(self.page))

        odd = Path(self.tmp.name) / "dir é 中" / "page one.html"
        odd.parent.mkdir()
        odd.write_text("x", encoding="utf-8")
        self.page = odd
        _, popen, _, _ = self.run_open(str(self.exe))
        argv = popen.call_args[0][0]
        self.assertEqual((2, odd.resolve().as_uri(), False), (len(argv), argv[1], " " in argv[1]))

        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}):
            r, po, s, _ = self.run_open(str(self.exe))
        self.assertEqual((False, 0, 0), (r, po.call_count, s.call_count))

        with mock.patch.dict(os.environ, {"MODOPS_BROWSER": "C:/env.exe"}):
            self.assertEqual("C:/env.exe", modops.config_value("browser", "MODOPS_BROWSER", {"browser": "C:/s.exe"}))
        self.assertEqual("C:/s.exe", modops.config_value("browser", "MODOPS_BROWSER", {"browser": "C:/s.exe"}))

        target = boot.NativeOps.__new__(boot.NativeOps)
        with mock.patch.object(boot.subprocess, "Popen") as popen, mock.patch.object(boot.webbrowser, "open") as wb:
            boot.NativeOps.open_page(target, self.page, str(self.exe))
            self.assertEqual(([str(self.exe), self.page.resolve().as_uri()], 0), (popen.call_args[0][0], wb.call_count))
            popen.reset_mock()
            boot.NativeOps.open_page(target, self.page, None)
            self.assertEqual(0, popen.call_count)
            wb.assert_called_once_with(self.page.resolve().as_uri())

        out_b = io.StringIO()
        for val in (str(Path(self.tmp.name) / "nope.exe"), "rel.exe"):
            with mock.patch.object(boot.subprocess, "Popen") as popen, mock.patch.object(boot.webbrowser, "open") as wb, contextlib.redirect_stdout(out_b):
                boot.NativeOps.open_page(target, self.page, val)
            self.assertEqual(0, popen.call_count)
            wb.assert_called_once_with(self.page.resolve().as_uri())
        self.assertEqual(2, out_b.getvalue().count("WARNING"))

if __name__ == "__main__":
    unittest.main()
