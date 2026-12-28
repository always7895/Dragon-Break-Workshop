"""Offline T4 reinstall-from-zero contracts: no INIs and short roots."""
import json, re, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT
import modops_bootstrap as boot
import test_fresh_bootstrap as fresh

REAL_MAX_PATH = boot.WINDOWS_MAX_PATH

class _Case(unittest.TestCase):
    def setUp(self): fresh.FreshBootstrapOffline.setUp(self)
    seed_skse = fresh.FreshBootstrapOffline.seed_skse
    def bootstrap(self): return boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke")
    def settings_path(self): return self.project / "config" / "local-settings.json"

class NoIniStart(_Case):
    def real_layout(self):
        (self.game / "Medium.ini").unlink()
        (self.game / "Skyrim").mkdir()
        (self.game / "Skyrim" / "SkyrimPrefs.ini").write_bytes(b"[Display]\nSteamDefaultPrefs=1\n")
        for name in ("Low.ini", "Medium.ini", "High.ini", "Ultra.ini"): (self.game / name).write_bytes(f"[Display]\nPreset={name}\n".encode())
    def test_launcher_never_ran_creates_inis_from_game_defaults(self):
        self.real_layout()
        documents = Path(self.ops.documents())
        self.assertFalse(documents.exists())
        game_before = {p.relative_to(self.game).as_posix(): p.read_bytes() for p in self.game.rglob("*.ini")}
        result = self.bootstrap().prepare()
        ini_dir = documents / "My Games" / "Skyrim Special Edition"
        self.assertEqual(("PROVISIONED", str(ini_dir.resolve()), {"Skyrim.ini", "SkyrimPrefs.ini"}, True, True,
                          {"Skyrim.ini", "SkyrimPrefs.ini"}, game_before),
                         (result["status"], json.loads(self.settings_path().read_text())["ini_dir"], {p.name for p in ini_dir.iterdir()},
                          "SyntheticDefault=1" in (ini_dir / "Skyrim.ini").read_text(encoding="utf-8"), "SteamDefaultPrefs=1" in (ini_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"),
                          {Path(r).name for r in result["inis"]}, {p.relative_to(self.game).as_posix(): p.read_bytes() for p in self.game.rglob("*.ini")}))
        self.assertTrue(result["snapshots"])
        (ini_dir / "Skyrim.ini").write_bytes(b"owner edit")
        self.bootstrap().prepare()
        self.assertEqual(b"owner edit", (ini_dir / "Skyrim.ini").read_bytes())

    def test_configured_empty_and_missing_ini_behaviors(self):
        config = self.project / "config"
        config.mkdir()
        ini_dir = self.base / "Sandbox Documents" / "My Games" / "Skyrim Special Edition"
        (config / "local-settings.json").write_text(json.dumps({"game_root": str(self.game), "ini_dir": str(ini_dir)}))
        with mock.patch.object(self.ops, "documents", side_effect=AssertionError("host Documents consulted")):
            inst = self.bootstrap()
            inst.discover()
            inst.ensure_inis()
        self.assertEqual((ini_dir.resolve(), {"Skyrim.ini", "SkyrimPrefs.ini"}), (inst.context.ini, {p.name for p in ini_dir.iterdir()}))
        (config / "local-settings.json").write_text(json.dumps({"game_root": str(self.game), "ini_dir": ""}))
        with self.assertRaisesRegex(boot.BootstrapError, "ini_dir 是空的"): self.bootstrap().discover()
        (config / "local-settings.json").unlink()
        inst2 = self.bootstrap()
        inst2.discover()
        inst2.context.ini.mkdir(parents=True)
        inst2.ensure_inis()
        self.assertEqual({"Skyrim.ini", "SkyrimPrefs.ini"}, {p.name for p in inst2.context.ini.iterdir()})
        self.setUp()
        (self.game / "Skyrim_Default.ini").unlink()
        inst3 = self.bootstrap()
        inst3.discover()
        with self.assertRaisesRegex(boot.BootstrapError, "Skyrim.ini is missing"): inst3.ensure_inis()
        self.assertFalse(inst3.context.ini.exists() or any(e[0] == "snapshot" for e in self.ops.events))

class ShortInstallRoot(_Case):
    def setUp(self):
        super().setUp()
        real = mock.patch.object(boot, "WINDOWS_MAX_PATH", REAL_MAX_PATH)
        self.addCleanup(real.stop)
        real.start()
    def test_limit_boundary_and_real_short_roots(self):
        limit = boot.WINDOWS_MAX_PATH - 1
        allowed = limit - (1 + max(boot.DEEPEST_INSTALLED_MOD_PATH, boot.INSTALL_STAGING_PREFIX + boot.DEEPEST_MOD_RELATIVE_PATH)) - len("\\mods")
        fits = "C:\\" + "a" * (allowed - 3)
        self.assertEqual((limit, 56), (boot.deepest_mod_path_length(fits), boot.INSTALL_STAGING_PREFIX))
        boot.require_short_install_root(fits)
        with self.assertRaisesRegex(boot.BootstrapError, "太長.*DBW"): boot.require_short_install_root(fits + "b")
        for root in ("C:\\DBW\\MO2", "X:\\DBW-Rehearsal\\mo2", "X:\\Games\\Skyrim\\MO2"):
            with self.subTest(root=root): boot.require_short_install_root(root)
    def test_long_roots_refused_without_writing_settings(self):
        deep = self.base / ("DragonBreak-Workshop-v0.0.0-rc21-" + "x" * 200)
        deep.mkdir()
        with self.assertRaises(boot.BootstrapError) as refused: boot.Bootstrap(deep, ops=self.ops, pins=self.pins, profile="Smoke").discover()
        msg = str(refused.exception)
        self.assertRegex(msg, r"太長.*C:\\DBW")  # says what to do, not which setting
        self.assertFalse((deep / "config" / "local-settings.json").exists() or any(e[0] in ("download", "snapshot", "installer") for e in self.ops.events))
        config = self.project / "config"
        config.mkdir()
        original = json.dumps({"game_root": str(self.game), "mo2_root": str(self.base / ("m" * 240))})
        (config / "local-settings.json").write_text(original)
        with self.assertRaisesRegex(boot.BootstrapError, "路徑太長"): self.bootstrap().discover()
        self.assertEqual(original, (config / "local-settings.json").read_text())

class NoSystemSettingCode(unittest.TestCase):
    PATTERN = re.compile(r"winreg\.(SetValue|SetValueEx|CreateKey|CreateKeyEx|DeleteKey|DeleteKeyEx|DeleteValue)\b|Set-MpPreference|Add-MpPreference|MpCmdRun|New-LocalUser|\bnet\s+(user|localgroup)\b|\breg(\.exe)?\s+(add|delete|import)\b|CreateSubKey|DeleteSubKey|Registry\.SetValue|(Set|New|Remove)-ItemProperty|LongPathsEnabled|\bfsutil(\.exe)?[\"',\s]+(behavior[\"',\s]+set|8dot3name[\"',\s]+(set|strip))\b|\bpowercfg(\.exe)?[\"',\s]+[/-](setactive|duplicatescheme|delete)\b", re.IGNORECASE)
    EXEMPT = {"modops_selfupdate.py": re.compile(r"MpCmdRun"),  # -Scan -DisableRemediation only: reads files, changes nothing in Defender
              "bootstrap-elevated.ps1": re.compile(r"\b(Set|New|Remove)-ItemProperty\b|\bAdd-MpPreference\b|MpCmdRun|LongPathsEnabled|\bfsutil(\.exe)?[\"',\s]+(behavior[\"',\s]+set|8dot3name[\"',\s]+(set|strip))\b", re.I), "modops_elevate.py": re.compile(r"LongPathsEnabled"), "modops_bootstrap.py": re.compile(r"LongPathsEnabled|winreg\.(CreateKeyEx|SetValueEx)\b"),
              "modops_hardware.py": re.compile(r"winreg\.(CreateKeyEx|SetValueEx|DeleteValue)\b|\bfsutil(\.exe)?[\"',\s]+(behavior[\"',\s]+set|8dot3name[\"',\s]+(set|strip))\b|\bpowercfg(\.exe)?[\"',\s]+[/-](setactive|duplicatescheme|delete)\b", re.I)}  # M5-B optimize --apply, snapshot first
    def test_product_has_no_registry_write_defender_or_account_code(self):
        files = [*ROOT.glob("tools/*.py"), *ROOT.glob("tools/*.ps1"), *ROOT.glob("tools/launcher/*.cs"), *ROOT.glob("tools/launcher/*.ps1"), ROOT / "go.cmd"]
        self.assertGreater(len(files), 30)
        strip = lambda p, l: self.EXEMPT[p.name].sub("", l) if p.name in self.EXEMPT else l
        self.assertEqual([], [f"{p.name}:{n}" for p in files for n, l in enumerate(p.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1) if self.PATTERN.search(strip(p, l))])
