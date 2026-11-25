"""Offline T4 reinstall-from-zero contracts: no INIs, short roots and VC++ consent.

Every case uses temporary fixtures and fake operations. Nothing reads or writes
the registry, downloads, installs, or launches MO2 or the game.
"""
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from fixture import ROOT
import modops_bootstrap as boot
import test_fresh_bootstrap as fresh


REAL_MAX_PATH = boot.WINDOWS_MAX_PATH


class _Case(unittest.TestCase):
    def setUp(self):
        # Reuse the bare-machine fixture without importing its TestCase class.
        fresh.FreshBootstrapOffline.setUp(self)

    seed_skse = fresh.FreshBootstrapOffline.seed_skse

    def bootstrap(self):
        return boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke")

    def settings_path(self):
        return self.project / "config" / "local-settings.json"


class NoIniStart(_Case):
    """A Steam install whose launcher never ran has no My Games folder at all."""

    def real_layout(self):
        (self.game / "Medium.ini").unlink()
        (self.game / "Skyrim").mkdir()
        (self.game / "Skyrim" / "SkyrimPrefs.ini").write_bytes(b"[Display]\nSteamDefaultPrefs=1\n")
        for name in ("Low.ini", "Medium.ini", "High.ini", "Ultra.ini"):
            (self.game / name).write_bytes(("[Display]\nPreset=" + name + "\n").encode())

    def test_launcher_never_ran_creates_inis_from_game_defaults(self):
        self.real_layout()
        documents = Path(self.ops.documents())
        self.assertFalse(documents.exists())
        game_before = {p.relative_to(self.game).as_posix(): p.read_bytes()
                       for p in self.game.rglob("*.ini")}
        result = self.bootstrap().prepare()
        ini_dir = documents / "My Games" / "Skyrim Special Edition"
        self.assertEqual("PROVISIONED", result["status"])
        self.assertEqual(str(ini_dir.resolve()), json.loads(self.settings_path().read_text())["ini_dir"])
        self.assertEqual({"Skyrim.ini", "SkyrimPrefs.ini"}, {p.name for p in ini_dir.iterdir()})
        self.assertEqual((self.game / "Skyrim_Default.ini").read_bytes(), (ini_dir / "Skyrim.ini").read_bytes())
        self.assertEqual((self.game / "Skyrim" / "SkyrimPrefs.ini").read_bytes(),
                         (ini_dir / "SkyrimPrefs.ini").read_bytes())
        self.assertEqual({"Skyrim.ini", "SkyrimPrefs.ini"}, {Path(r["copy"]).name for r in result["inis"]})
        self.assertEqual(game_before, {p.relative_to(self.game).as_posix(): p.read_bytes()
                                       for p in self.game.rglob("*.ini")})
        self.assertTrue(result["snapshots"])
        # A second start keeps the now-owned INIs byte for byte.
        (ini_dir / "Skyrim.ini").write_bytes(b"owner edit")
        self.bootstrap().prepare()
        self.assertEqual(b"owner edit", (ini_dir / "Skyrim.ini").read_bytes())

    def test_configured_ini_folder_never_consults_windows_documents(self):
        config = self.project / "config"
        config.mkdir()
        ini_dir = self.base / "Sandbox Documents" / "My Games" / "Skyrim Special Edition"
        (config / "local-settings.json").write_text(json.dumps({"game_root": str(self.game), "ini_dir": str(ini_dir)}))
        with mock.patch.object(self.ops, "documents", side_effect=AssertionError("host Documents consulted")):
            instance = self.bootstrap()
            instance.discover()
            instance.ensure_inis()
        self.assertEqual(ini_dir.resolve(), instance.context.ini)
        self.assertEqual({"Skyrim.ini", "SkyrimPrefs.ini"}, {p.name for p in ini_dir.iterdir()})

    def test_blank_configured_ini_folder_is_still_refused(self):
        config = self.project / "config"
        config.mkdir()
        (config / "local-settings.json").write_text(json.dumps({"game_root": str(self.game), "ini_dir": ""}))
        with self.assertRaisesRegex(boot.BootstrapError, "ini_dir is empty"):
            self.bootstrap().discover()

    def test_empty_owned_ini_folder_is_filled_like_an_absent_one(self):
        instance = self.bootstrap()
        instance.discover()
        instance.context.ini.mkdir(parents=True)
        instance.ensure_inis()
        self.assertEqual({"Skyrim.ini", "SkyrimPrefs.ini"}, {p.name for p in instance.context.ini.iterdir()})

    def test_missing_game_default_refuses_before_any_ini_write(self):
        (self.game / "Skyrim_Default.ini").unlink()
        instance = self.bootstrap()
        instance.discover()
        with self.assertRaisesRegex(boot.BootstrapError, "Skyrim.ini is missing"):
            instance.ensure_inis()
        self.assertFalse(instance.context.ini.exists())
        self.assertFalse(any(e[0] == "snapshot" for e in self.ops.events))


class ShortInstallRoot(_Case):
    def setUp(self):
        super().setUp()
        real = mock.patch.object(boot, "WINDOWS_MAX_PATH", REAL_MAX_PATH)
        self.addCleanup(real.stop)
        real.start()

    def test_limit_boundary_is_exact(self):
        limit = boot.WINDOWS_MAX_PATH - 1
        suffix = 1 + max(boot.DEEPEST_INSTALLED_MOD_PATH,
                         boot.INSTALL_STAGING_PREFIX + boot.DEEPEST_MOD_RELATIVE_PATH)
        allowed = limit - suffix - len("\\mods")
        fits = "C:\\" + "a" * (allowed - 3)
        self.assertEqual(limit, boot.deepest_mod_path_length(fits))
        boot.require_short_install_root(fits)
        with self.assertRaisesRegex(boot.BootstrapError, f"at most {allowed} characters"):
            boot.require_short_install_root(fits + "b")
        self.assertEqual(56, boot.INSTALL_STAGING_PREFIX)

    def test_real_short_roots_are_accepted(self):
        for root in ("C:\\DBW\\MO2", "E:\\DBW-Rehearsal\\mo2", "E:\\Modding\\Skyrim\\MO2"):
            with self.subTest(root=root):
                boot.require_short_install_root(root)

    def test_long_extracted_folder_refused_before_settings_write(self):
        deep = self.base / ("DragonBreak-Workshop-v0.0.0-rc21-" + "x" * 200)
        deep.mkdir()
        instance = boot.Bootstrap(deep, ops=self.ops, pins=self.pins, profile="Smoke")
        with self.assertRaises(boot.BootstrapError) as refused:
            instance.discover()
        message = str(refused.exception)
        self.assertIn("C:\\DBW", message)
        self.assertIn("Windows long-path settings are not changed", message)
        self.assertIn(str((deep / "MO2").resolve()), message)
        self.assertFalse((deep / "config" / "local-settings.json").exists())
        self.assertFalse(any(e[0] in ("download", "snapshot", "installer") for e in self.ops.events))

    def test_long_configured_mo2_root_is_refused_without_rewriting_settings(self):
        config = self.project / "config"
        config.mkdir()
        original = json.dumps({"game_root": str(self.game), "mo2_root": str(self.base / ("m" * 240))})
        (config / "local-settings.json").write_text(original)
        with self.assertRaisesRegex(boot.BootstrapError, "too long"):
            self.bootstrap().discover()
        self.assertEqual(original, (config / "local-settings.json").read_text())


class VisualCppConsent(_Case):
    def runtime_events(self):
        return [e[0] for e in self.ops.events if e[0] in ("consent", "download", "signature", "installer")]

    def test_installed_runtime_never_prompts_or_downloads(self):
        self.ops.vc_installed = True
        instance = self.bootstrap()
        instance.discover()
        instance.ensure_runtime()
        self.assertEqual([], self.runtime_events())

    def test_declined_consent_stops_before_download_signature_or_install(self):
        for answer in (False, None, 0, "yes"):
            with self.subTest(answer=answer):
                self.ops.events.clear()
                self.ops.vc_consent = answer
                instance = self.bootstrap()
                instance.discover()
                with self.assertRaises(boot.BootstrapError) as refused:
                    instance.ensure_runtime()
                self.assertIn(boot.VC_RUNTIME_PAGE, str(refused.exception))
                self.assertIn("owner action required" if answer is None else "declined",
                              str(refused.exception))
                self.assertEqual(["consent"], self.runtime_events())
                self.assertFalse(self.ops.vc_installed)
                self.assertFalse((self.project / ".bootstrap" / "downloads" / "VC_redist.x64.exe").exists())

    def test_consent_precedes_official_download_signature_and_install(self):
        instance = self.bootstrap()
        instance.discover()
        instance.ensure_runtime()
        self.assertEqual(["consent", "download", "signature", "installer"], self.runtime_events())
        self.assertTrue(self.ops.vc_installed)

    def test_already_downloaded_installer_still_requires_consent(self):
        pin = self.pins["artifacts"]["vcredist"]
        (self.owner_downloads / pin["filename"]).write_bytes(self.payloads[pin["url"]])
        self.ops.vc_consent = False
        instance = self.bootstrap()
        instance.discover()
        with self.assertRaisesRegex(boot.BootstrapError, "declined"):
            instance.ensure_runtime()
        self.assertEqual(["consent"], self.runtime_events())

    def test_production_pin_is_the_official_free_microsoft_installer(self):
        pin = json.loads(boot.PIN_FILE.read_text())["artifacts"]["vcredist"]
        self.assertEqual("VC_redist.x64.exe", pin["filename"])
        self.assertTrue(pin["url"].startswith("https://download.visualstudio.microsoft.com/"))
        self.assertTrue(boot.VC_RUNTIME_PAGE.startswith("https://learn.microsoft.com/"))

    def test_native_prompt_maps_only_yes_to_consent(self):
        pin = {"version": "14.44.35211.0"}
        for answer, expected in ((6, True), (7, False), (0, False)):
            with self.subTest(answer=answer):
                user32 = mock.Mock()
                user32.MessageBoxW.return_value = answer
                with mock.patch.object(boot, "_interactive_vcredist_session", return_value=True), \
                        mock.patch.object(boot.ctypes, "WinDLL", create=True, return_value=user32) as dll:
                    self.assertIs(expected, boot.NativeOps().confirm_vcredist(pin))
                dll.assert_called_once_with("user32", use_last_error=True)
                _owner, text, title, flags = user32.MessageBoxW.call_args.args
                self.assertIn("14.44.35211.0", text)
                self.assertIn(boot.VC_RUNTIME_PAGE, text)
                self.assertEqual("Dragon Break Workshop", title)
                self.assertEqual(0x4, flags & 0xF)      # Yes/No
                self.assertEqual(0x100, flags & 0xF00)  # default button is No
    def test_unattended_runtime_requires_owner_action_without_showing_modal(self):
        pin = {"version": "14.44.35211.0"}
        with mock.patch.object(boot, "_interactive_vcredist_session", return_value=False), \
                mock.patch.object(boot.ctypes, "WinDLL", create=True,
                                  side_effect=AssertionError("Unexpected blocking MessageBox")):
            self.assertIsNone(boot.NativeOps().confirm_vcredist(pin))

        self.ops.vc_consent = None
        instance = self.bootstrap()
        instance.discover()
        with self.assertRaisesRegex(boot.BootstrapError, "owner action required") as action:
            instance.ensure_runtime()
        self.assertIn(boot.VC_RUNTIME_PAGE, str(action.exception))
        self.assertEqual(["consent"], self.runtime_events())
        self.assertFalse(self.ops.vc_installed)

    def test_unattended_environment_and_redirected_stdin_prevent_prompt(self):
        with mock.patch.dict(boot.os.environ, {"DBW_UNATTENDED": "1"}, clear=False), \
                mock.patch.object(boot.ctypes, "WinDLL", create=True,
                                  side_effect=AssertionError("Unattended GUI attempted")):
            self.assertFalse(boot._interactive_vcredist_session())
        with mock.patch.dict(boot.os.environ, {"DBW_UNATTENDED": "0", "CI": "1"}, clear=False), \
                mock.patch.object(boot.ctypes, "WinDLL", create=True,
                                  side_effect=AssertionError("CI GUI attempted")):
            self.assertFalse(boot._interactive_vcredist_session())
        env = {k: v for k, v in boot.os.environ.items() if k not in ("CI", "DBW_UNATTENDED")}
        with mock.patch.dict(boot.os.environ, env, clear=True), \
                mock.patch.object(boot.sys, "stdin", object()), \
                mock.patch.object(boot.ctypes, "WinDLL", create=True,
                                  side_effect=AssertionError("Redirected GUI attempted")):
            self.assertFalse(boot._interactive_vcredist_session())

    def test_pythonw_no_stdin_cannot_open_an_unattended_modal(self):
        env = {k: v for k, v in boot.os.environ.items() if k not in ("CI", "DBW_UNATTENDED")}
        with mock.patch.dict(boot.os.environ, env, clear=True), \
                mock.patch.object(boot.sys, "stdin", None), \
                mock.patch.object(boot.ctypes, "WinDLL", create=True,
                                  side_effect=AssertionError("Unattended pythonw modal attempted")):
            self.assertFalse(boot._interactive_vcredist_session())

    def test_nonvisible_window_station_prevents_prompt(self):
        env = {k: v for k, v in boot.os.environ.items() if k not in ("CI", "DBW_UNATTENDED")}
        user32 = mock.Mock()
        user32.GetProcessWindowStation.return_value = 123
        user32.GetUserObjectInformationW.return_value = 0
        with mock.patch.dict(boot.os.environ, env, clear=True), \
                mock.patch.object(boot.sys, "stdin", mock.Mock(isatty=lambda: True)), \
                mock.patch.object(boot.ctypes, "WinDLL", return_value=user32):
            self.assertFalse(boot._interactive_vcredist_session())
        user32.GetUserObjectInformationW.assert_called_once()


class NoSystemSettingCode(unittest.TestCase):
    PATTERN = re.compile(
        r"winreg\.(SetValue|SetValueEx|CreateKey|CreateKeyEx|DeleteKey|DeleteKeyEx|DeleteValue)\b"
        r"|Set-MpPreference|Add-MpPreference|MpCmdRun|New-LocalUser|\bnet\s+(user|localgroup)\b"
        r"|\breg(\.exe)?\s+(add|delete|import)\b|CreateSubKey|DeleteSubKey|Registry\.SetValue"
        r"|(Set|New|Remove)-ItemProperty|LongPathsEnabled", re.IGNORECASE)

    def test_product_has_no_registry_write_defender_or_account_code(self):
        files = [*ROOT.glob("tools/*.py"), *ROOT.glob("tools/*.ps1"), *ROOT.glob("tools/launcher/*.cs"),
                 *ROOT.glob("tools/launcher/*.ps1"), ROOT / "go.cmd"]
        self.assertGreater(len(files), 30)
        hits = [f"{path.name}:{n}" for path in files
                for n, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1)
                if self.PATTERN.search(line)]
        self.assertEqual([], hits)


if __name__ == "__main__":
    unittest.main()
