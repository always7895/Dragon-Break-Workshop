"""B2: owner-facing pages open in the configured browser, never a real one in tests."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import modops  # noqa: E402
import modops_bootstrap as boot  # noqa: E402


class OpenClickPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.page = Path(self.tmp.name) / "page.html"
        self.page.write_text("x", encoding="utf-8")
        self.exe = Path(self.tmp.name) / "browser.exe"
        self.exe.write_text("x", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "DBW_NO_OPEN_PAGES"}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_open(self, browser, startfile=True):
        out = io.StringIO()
        with mock.patch.object(modops.subprocess, "Popen") as popen, \
                mock.patch.object(modops.os, "startfile", mock.Mock(), create=True) as sf, \
                contextlib.redirect_stdout(out):
            result = modops.open_click_page(self.page, browser)
        return result, popen, sf, out.getvalue()

    def test_configured_browser_gets_file_uri(self):
        result, popen, sf, _ = self.run_open(str(self.exe))
        self.assertTrue(result)
        sf.assert_not_called()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [str(self.exe), self.page.resolve().as_uri()])
        self.assertFalse(kwargs.get("shell"))

    def test_no_setting_uses_startfile(self):
        result, popen, sf, _ = self.run_open(None)
        self.assertTrue(result)
        popen.assert_not_called()
        sf.assert_called_once_with(str(self.page))

    def test_missing_browser_warns_and_falls_back(self):
        missing = str(Path(self.tmp.name) / "nope.exe")
        result, popen, sf, out = self.run_open(missing)
        self.assertTrue(result)
        popen.assert_not_called()
        sf.assert_called_once_with(str(self.page))
        self.assertEqual(len([l for l in out.splitlines() if "WARNING" in l]), 1)

    def test_relative_and_cmd_values_rejected(self):
        cmd = Path(self.tmp.name) / "b.cmd"
        cmd.write_text("x", encoding="utf-8")
        old = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, old)
        for value in ("browser.exe", str(cmd)):
            result, popen, sf, out = self.run_open(value)
            self.assertTrue(result)
            popen.assert_not_called()
            sf.assert_called_once_with(str(self.page))
            self.assertIn("WARNING", out)

    def test_page_with_space_and_non_ascii_is_one_uri_argument(self):
        odd = Path(self.tmp.name) / "dir é 中" / "page one.html"
        odd.parent.mkdir()
        odd.write_text("x", encoding="utf-8")
        self.page = odd
        _, popen, _, _ = self.run_open(str(self.exe))
        argv = popen.call_args[0][0]
        self.assertEqual(len(argv), 2)
        self.assertEqual(argv[1], odd.resolve().as_uri())
        self.assertNotIn(" ", argv[1])

    def test_no_open_pages_env_still_honoured(self):
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}):
            result, popen, sf, _ = self.run_open(str(self.exe))
        self.assertFalse(result)
        popen.assert_not_called()
        sf.assert_not_called()

    def test_config_value_env_override(self):
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER": "C:/env.exe"}):
            self.assertEqual(modops.config_value("browser", "MODOPS_BROWSER", {"browser": "C:/s.exe"}), "C:/env.exe")
        self.assertEqual(modops.config_value("browser", "MODOPS_BROWSER", {"browser": "C:/s.exe"}), "C:/s.exe")


class BootstrapOpenPageTests(unittest.TestCase):
    def test_bootstrap_open_page_uses_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "p.html"
            page.write_text("x", encoding="utf-8")
            exe = Path(tmp) / "b.exe"
            exe.write_text("x", encoding="utf-8")
            target = boot.NativeOps.__new__(boot.NativeOps)
            fn = boot.NativeOps.open_page
            with mock.patch.object(boot.subprocess, "Popen") as popen, \
                    mock.patch.object(boot.webbrowser, "open") as wb:
                fn(target, page, str(exe))
                popen.assert_called_once()
                self.assertEqual(popen.call_args[0][0], [str(exe), page.resolve().as_uri()])
                wb.assert_not_called()
                popen.reset_mock()
                fn(target, page, None)
                popen.assert_not_called()
                wb.assert_called_once_with(page.resolve().as_uri())

    def test_bootstrap_missing_browser_warns_and_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "p.html"
            page.write_text("x", encoding="utf-8")
            target = boot.NativeOps.__new__(boot.NativeOps)
            out = io.StringIO()
            for value in (str(Path(tmp) / "nope.exe"), "rel.exe"):
                with mock.patch.object(boot.subprocess, "Popen") as popen,                         mock.patch.object(boot.webbrowser, "open") as wb, contextlib.redirect_stdout(out):
                    boot.NativeOps.open_page(target, page, value)
                popen.assert_not_called()
                wb.assert_called_once_with(page.resolve().as_uri())
            self.assertEqual(out.getvalue().count("WARNING"), 2)


if __name__ == "__main__":
    unittest.main()
