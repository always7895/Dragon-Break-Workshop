"""Offline first-run provisioning contracts; no real registry/network/install/launch."""
import configparser
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fixture import ROOT, modops
import modops_bootstrap as boot


def archive_bytes(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


class FakeOps:
    def __init__(self, case):
        self.case = case
        self.events = []
        self.runtime = "1.7.104.0"
        self.vc_installed = False
        self.signature_valid = True
        self.snapshot_fails = False
        self.installer_exit = 0
        self.vc_consent = True
        # Bare-PC probes: a launched game, a healthy pagefile, excluded folders.
        self.program_roots = [case.base / "Program Files", case.base / "Program Files (x86)"]
        self.registry_path = str(case.game)
        self.paging_files = ["?:\\pagefile.sys"]
        self.exclusions = [str(case.base)]

    def program_files(self):
        return [str(path) for path in self.program_roots]

    def game_registry_path(self):
        return self.registry_path

    def pagefile_entries(self):
        return self.paging_files

    def defender_exclusions(self):
        return self.exclusions

    def open_page(self, path, browser=None):
        self.events.append(("open_page", str(path)))

    def steam_roots(self):
        return [self.case.steam]

    def documents(self):
        return self.case.base / "Redirected Documents"

    def downloads(self):
        return self.case.owner_downloads

    def runtime_version(self, exe):
        self.events.append(("version", str(exe)))
        return self.runtime

    def download(self, url, target):
        self.events.append(("download", url))
        target.write_bytes(self.case.payloads[url])

    def extract(self, archive, dest, seven_zip):
        self.events.append(("extract", str(archive)))
        # Fixtures are harmless ZIP bytes, including .7z-named fixtures.
        if archive.suffix == ".zip":
            modops.extract(archive, dest, None)
        else:
            self._zip(archive, dest)

    def _zip(self, archive, dest):
        with zipfile.ZipFile(archive) as source:
            source.extractall(dest)

    def snapshot(self, ctx, files):
        self.events.append(("snapshot", tuple(files)))
        if self.snapshot_fails:
            raise OSError("snapshot refused")
        return modops.snapshot(ctx, game_files=files)

    def vcredist_installed(self, minimum):
        return self.vc_installed

    def confirm_vcredist(self, pin):
        self.events.append(("consent", pin["version"]))
        return self.vc_consent

    def verify_microsoft_signature(self, exe):
        self.events.append(("signature", str(exe)))
        if not self.signature_valid:
            raise boot.BootstrapError("invalid Microsoft signature")

    def install_vcredist(self, exe):
        self.events.append(("installer", str(exe)))
        self.vc_installed = True
        return self.installer_exit


class FreshBootstrapOffline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fresh-bootstrap-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = self.base / "Project"
        self.project.mkdir()
        self.steam = self.base / "Steam"
        self.library = self.base / "Library Two"
        (self.steam / "steamapps").mkdir(parents=True)
        (self.library / "steamapps").mkdir(parents=True)
        self.game = self.library / "steamapps" / "common" / "Skyrim Special Edition"
        self.game.mkdir(parents=True)
        (self.game / "SkyrimSE.exe").write_bytes(b"synthetic game resource fixture")
        (self.game / "Skyrim_Default.ini").write_bytes(b"[General]\nSyntheticDefault=1\n")
        (self.game / "Medium.ini").write_bytes(b"[Display]\nSyntheticPreset=1\n")
        text = ('"libraryfolders" { "0" { "path" ' + json.dumps(str(self.steam)) +
                ' } "1" { "path" ' + json.dumps(str(self.library)) + ' "apps" { "489830" "1" } } }')
        (self.steam / "steamapps" / "libraryfolders.vdf").write_text(text, encoding="utf-8")
        (self.game / "Data").mkdir()
        for master in boot.REQUIRED_MASTERS:
            (self.game / "Data" / master).write_bytes(b"TES4 synthetic master")
        (self.library / "steamapps" / "appmanifest_489830.acf").write_text(
            '"AppState" { "appid" "489830" "installdir" "Skyrim Special Edition" }', encoding="utf-8")
        self.owner_downloads = self.base / "Owner Downloads"
        self.owner_downloads.mkdir()
        self.payloads = {}
        self.pins = {"schema": "dragonbreak.bootstrap-lock.v1", "artifacts": {},
                     "root_packages": [{"artifact": "engine_part2", "files": ["d3dx9_42.dll", "tbb.dll", "tbbmalloc.dll"]}]}
        data = {
            "mo2": ("MO2.7z", archive_bytes({"MO2/ModOrganizer.exe": b"synthetic MO2", "MO2/plugins/example.dll": b"plugin"})),
            "skse": ("skse64_2_03_01.7z", archive_bytes({
                "skse/skse64_loader.exe": b"synthetic loader", "skse/skse64_1_7_104.dll": b"synthetic SKSE DLL",
                "skse/Data/Scripts/BootstrapFake.pex": b"synthetic script"})),
            "engine_part2": ("Part2.7z", archive_bytes({"d3dx9_42.dll": b"preloader", "tbb.dll": b"tbb", "tbbmalloc.dll": b"malloc"})),
            "sevenzip": ("7zr.exe", b"synthetic extractor, never executed"),
            "vcredist": ("VC_redist.x64.exe", b"synthetic Microsoft installer, never executed"),
        }
        for name, (filename, payload) in data.items():
            url = "https://github.com/OfficialPublisher/OfficialProject/releases/download/test/" + filename
            if name == "skse":
                url = "https://www.nexusmods.com/skyrimspecialedition/mods/30379?tab=files"
            self.payloads[url] = payload
            self.pins["artifacts"][name] = {"filename": filename, "version": "1.0.0", "url": url,
                                              "sha256": hashlib.sha256(payload).hexdigest(), "owner_click": name == "skse"}
        self.seed_skse()
        self.ops = FakeOps(self)
        network = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network prohibited in tests"))
        self.addCleanup(network.stop)
        network.start()
        # Temporary fixture roots are deeper than a real short install root;
        # test_t4_credibility covers the MAX_PATH refusal with the real limit.
        relaxed = mock.patch.object(boot, "WINDOWS_MAX_PATH", 32767)
        self.addCleanup(relaxed.stop)
        relaxed.start()

    def seed_skse(self):
        pin = self.pins["artifacts"]["skse"]
        (self.owner_downloads / pin["filename"]).write_bytes(self.payloads[pin["url"]])

    def bootstrap(self):
        return boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke")

    def test_bare_machine_all_provisioning_steps_with_fakes_and_real_snapshots(self):
        owner = self.game / "Saves" / "Owner.ess"
        owner.parent.mkdir()
        owner.write_bytes(b"owner save")
        instance = self.bootstrap()
        result = instance.prepare()
        settings = json.loads((self.project / "config" / "local-settings.json").read_text())
        self.assertEqual((self.game / "Data").resolve(), Path(settings["game_data"]).resolve())
        self.assertEqual((self.project / "MO2").resolve(), Path(settings["mo2_root"]).resolve())
        self.assertEqual(str((self.game / "Data").resolve()), settings["game_data"])
        self.assertEqual(str((self.project / "MO2").resolve()), settings["mo2_root"])
        self.assertEqual("PROVISIONED", result["status"])
        mo2 = Path(settings["mo2_root"])
        self.assertEqual(b"synthetic MO2", (mo2 / "ModOrganizer.exe").read_bytes())
        self.assertTrue((mo2 / "portable.txt").is_file())
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(mo2 / "ModOrganizer.ini")
        self.assertEqual(self.game.resolve(), Path(ini["General"]["gamePath"]).resolve())
        self.assertEqual("Steam", ini["General"]["game_edition"])
        self.assertEqual("false", ini["General"]["first_start"])
        self.assertEqual(self.pins["artifacts"]["mo2"]["version"], ini["General"]["version"])
        self.assertEqual("SKSE", ini["customExecutables"]["1\\title"])
        self.assertEqual((self.game / "skse64_loader.exe").resolve(), Path(ini["customExecutables"]["1\\binary"]).resolve())
        self.assertEqual(b"synthetic loader", (self.game / "skse64_loader.exe").read_bytes())
        self.assertEqual(b"synthetic SKSE DLL", (self.game / "skse64_1_7_104.dll").read_bytes())
        self.assertEqual(b"synthetic script", (self.game / "Data/Scripts/BootstrapFake.pex").read_bytes())
        self.assertEqual(b"preloader", (self.game / "d3dx9_42.dll").read_bytes())
        self.assertTrue((self.game / "tbb.dll").is_file())
        self.assertTrue((self.game / "tbbmalloc.dll").is_file())
        docs = Path(settings["ini_dir"])
        self.assertEqual((self.game / "Skyrim_Default.ini").read_bytes(), (docs / "Skyrim.ini").read_bytes())
        self.assertEqual((self.game / "Medium.ini").read_bytes(), (docs / "SkyrimPrefs.ini").read_bytes())
        self.assertEqual(b"owner save", owner.read_bytes())
        self.assertTrue(self.ops.vc_installed)
        actions = [event[0] for event in self.ops.events]
        self.assertLess(actions.index("signature"), actions.index("installer"))
        roots = [json.loads((Path(p) / "manifest.json").read_text()) for p in result["snapshots"]]
        self.assertTrue(any(any(r["root"] == "game" and r["rel"] == "skse64_loader.exe" for r in s["records"]) for s in roots))
        self.assertTrue(any(any(r["root"] == "game" and r["rel"] == "d3dx9_42.dll" for r in s["records"]) for s in roots))

    def test_wrong_runtime_stops_before_settings_download_or_install(self):
        self.ops.runtime = "1.6.1170.0"
        with self.assertRaisesRegex(boot.BootstrapError, "required 1.7.104"):
            self.bootstrap().prepare()
        self.assertFalse((self.project / "config" / "local-settings.json").exists())
        self.assertEqual(["version"], [e[0] for e in self.ops.events])
        self.assertFalse((self.game / "skse64_loader.exe").exists())

    def test_secondary_steam_library_discovered_without_preconfigured_game_path(self):
        settings_path = self.project / "config" / "local-settings.json"
        self.assertFalse(settings_path.exists())
        self.assertFalse((self.steam / "steamapps" / "appmanifest_489830.acf").exists())
        # Only the primary Steam root is supplied; the secondary library must
        # come from its libraryfolders.vdf, including the app 489830 manifest.
        with mock.patch.object(self.ops, "steam_roots", return_value=[self.steam]) as roots:
            instance = self.bootstrap()
            instance.discover()
        roots.assert_called_once_with()
        self.assertEqual(self.game.resolve(), instance.game.resolve())
        self.assertEqual((self.library / "steamapps" / "common" / "Skyrim Special Edition").resolve(), instance.game.resolve())
        settings = json.loads(settings_path.read_text())
        self.assertEqual(str(self.game.resolve()), settings["game_root"])
        self.assertEqual(str((self.game / "Data").resolve()), settings["game_data"])
        self.assertEqual([("version", str((self.game / "SkyrimSE.exe").resolve()))], self.ops.events)

    def test_settings_defaults_fill_only_absent_keys(self):
        config = self.project / "config"
        config.mkdir()
        existing = {"game_root": str(self.game), "mo2_root": str(self.base / "Custom MO2"),
                    "unknown_owner_setting": {"preserve": True}}
        (config / "local-settings.json").write_text(json.dumps(existing))
        instance = self.bootstrap()
        instance.discover()
        result = json.loads((config / "local-settings.json").read_text())
        for key, value in existing.items():
            self.assertEqual(value, result[key])
        self.assertEqual(str((self.game / "Data").resolve()), result["game_data"])
        self.assertEqual(str((Path(existing["mo2_root"]) / "downloads").resolve()), result["downloads_dir"])

    def test_blank_owner_setting_is_not_silently_overwritten(self):
        config = self.project / "config"
        config.mkdir()
        original = json.dumps({"game_root": str(self.game), "mo2_root": ""})
        file = config / "local-settings.json"
        file.write_text(original)
        with self.assertRaisesRegex(boot.BootstrapError, "mo2_root"):
            self.bootstrap().discover()
        self.assertEqual(original, file.read_text())

    def test_nexus_missing_uses_owner_page_without_download_or_env_instructions(self):
        (self.owner_downloads / self.pins["artifacts"]["skse"]["filename"]).unlink()
        with self.assertRaises(boot.OwnerDownloadsRequired) as refused:
            self.bootstrap().prepare()
        text = refused.exception.page.read_text()
        self.assertIn("nexusmods.com", text)
        self.assertIn("engine_part2", text)
        self.assertIn(self.pins["artifacts"]["skse"]["sha256"], text)
        self.assertNotIn("MODOPS_SKSE_ARCHIVE", text)
        self.assertNotIn("MODOPS_ENGINE_PART2", text)
        self.assertFalse(any(e[0] == "download" and "nexusmods.com" in e[1] for e in self.ops.events))

    def test_wrong_hash_is_never_extracted_or_installed(self):
        instance = self.bootstrap()
        instance.discover()
        self.pins["artifacts"]["mo2"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(boot.BootstrapError, "SHA-256 mismatch"):
            instance.ensure_mo2()
        self.assertFalse(any(e[0] in ("extract", "snapshot") for e in self.ops.events))
        self.assertFalse((instance.context.mo2 / "ModOrganizer.exe").exists())

    def test_snapshot_failure_preserves_existing_root_file(self):
        instance = self.bootstrap()
        instance.discover()
        loader = self.game / "skse64_loader.exe"
        loader.write_bytes(b"owner old loader")
        self.ops.snapshot_fails = True
        with self.assertRaisesRegex(OSError, "snapshot refused"):
            instance.install_root_archive("skse", ["skse64_loader.exe", "skse64_1_7_104.dll"])
        self.assertEqual(b"owner old loader", loader.read_bytes())
        self.assertFalse((self.game / "skse64_1_7_104.dll").exists())

    def test_bad_signature_and_failed_installer_are_not_accepted(self):
        instance = self.bootstrap()
        instance.discover()
        self.ops.signature_valid = False
        with self.assertRaisesRegex(boot.BootstrapError, "signature"):
            instance.ensure_runtime()
        self.assertFalse(any(e[0] == "installer" for e in self.ops.events))
        self.ops.signature_valid = True
        self.ops.installer_exit = 1603
        with self.assertRaisesRegex(boot.BootstrapError, "1603"):
            instance.ensure_runtime()

    def test_runtime_reboot_request_stops_before_go(self):
        instance = self.bootstrap()
        instance.discover()
        self.ops.installer_exit = 3010
        with self.assertRaisesRegex(boot.BootstrapError, "restart"):
            instance.ensure_runtime()

    def test_existing_inis_and_registered_mo2_are_preserved(self):
        instance = self.bootstrap()
        instance.discover()
        instance.context.ini.mkdir(parents=True)
        for name in ("Skyrim.ini", "SkyrimPrefs.ini"):
            (instance.context.ini / name).write_bytes(b"owner INI")
        instance.ensure_inis()
        self.assertFalse(any(e[0] == "snapshot" for e in self.ops.events))
        mo2 = instance.context.mo2
        mo2.mkdir()
        (mo2 / "ModOrganizer.exe").write_bytes(b"owner MO2")
        original = ('[General]\ngameName=Skyrim Special Edition\ngamePath=@ByteArray(' +
                    self.game.as_posix() + ')\ngame_edition=Steam\nfirst_start=false\nversion=2.5.2\n'
                    '[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=' +
                    (self.game / "skse64_loader.exe").as_posix() + '\n')
        (mo2 / "ModOrganizer.ini").write_text(original)
        instance.ensure_mo2()
        instance.configure_mo2()
        self.assertEqual(original, (mo2 / "ModOrganizer.ini").read_text())
        self.assertEqual(b"owner MO2", (mo2 / "ModOrganizer.exe").read_bytes())

    def test_blank_mo2_binding_is_filled_even_with_existing_skse_registration(self):
        instance = self.bootstrap()
        instance.discover()
        mo2 = instance.context.mo2
        mo2.mkdir()
        (mo2 / "ModOrganizer.ini").write_text(
            '[General]\ngameName=\ngamePath=@ByteArray()\nselected_profile=\n'
            'game_edition=\nfirst_start=\nversion=\n'
            '[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=' +
            (self.game / "skse64_loader.exe").as_posix() + '\n')
        instance.configure_mo2()
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(mo2 / "ModOrganizer.ini")
        self.assertEqual(self.game.resolve(), Path(ini["General"]["gamePath"]).resolve())
        self.assertEqual("Smoke", ini["General"]["selected_profile"])
        self.assertEqual("1", ini["customExecutables"]["size"])
        self.assertEqual("Steam", ini["General"]["game_edition"])
        self.assertEqual("false", ini["General"]["first_start"])
        self.assertEqual(self.pins["artifacts"]["mo2"]["version"], ini["General"]["version"])

    def test_registered_bound_mo2_missing_edition_is_repaired(self):
        instance = self.bootstrap()
        instance.discover()
        mo2 = instance.context.mo2
        mo2.mkdir()
        original = ('[General]\ngameName=Skyrim Special Edition\ngamePath=' + self.game.as_posix() +
                    '\nfirst_start=false\nversion=2.5.1\n[customExecutables]\nsize=1\n'
                    '1\\title=SKSE\n1\\binary=' + (self.game / 'skse64_loader.exe').as_posix() + '\n')
        file = mo2 / "ModOrganizer.ini"
        original_bytes = original.replace("\n", "\r\n").encode("utf-8")
        file.write_bytes(original_bytes)
        instance.configure_mo2()
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(file)
        self.assertEqual("Steam", ini["General"]["game_edition"])
        self.assertEqual("2.5.1", ini["General"]["version"])
        self.assertEqual("1", ini["customExecutables"]["size"])
        backup = Path(instance.receipt["snapshots"][-1]) / "bootstrap-ModOrganizer.ini"
        self.assertEqual(original_bytes, backup.read_bytes())
        before = file.read_bytes()
        with mock.patch.object(instance, "_snapshot", side_effect=AssertionError("Unnecessary rewrite")):
            instance.configure_mo2()
        self.assertEqual(before, file.read_bytes())

    def test_registered_steam_mo2_missing_first_run_keys_is_repaired(self):
        instance = self.bootstrap()
        instance.discover()
        mo2 = instance.context.mo2
        mo2.mkdir()
        file = mo2 / "ModOrganizer.ini"
        file.write_text('[General]\ngameName=Skyrim Special Edition\ngame_edition=Steam\ngamePath=' +
                        self.game.as_posix() + '\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=' +
                        (self.game / 'skse64_loader.exe').as_posix() + '\n')
        instance.configure_mo2()
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(file)
        self.assertEqual("Steam", ini["General"]["game_edition"])
        self.assertEqual("false", ini["General"]["first_start"])
        self.assertEqual(self.pins["artifacts"]["mo2"]["version"], ini["General"]["version"])

    def test_conflicting_mo2_edition_refused_before_snapshot_or_write(self):
        instance = self.bootstrap()
        instance.discover()
        mo2 = instance.context.mo2
        mo2.mkdir()
        file = mo2 / "ModOrganizer.ini"
        for edition in ("GOG", "Epic Games", "Epic"):
            with self.subTest(edition=edition):
                original = ('[General]\ngameName=Skyrim Special Edition\ngamePath=' +
                            self.game.as_posix() + '\ngame_edition=' + edition +
                            '\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=' +
                            (self.game / 'skse64_loader.exe').as_posix() + '\n')
                file.write_bytes(original.encode())
                with mock.patch.object(instance, "_snapshot", side_effect=AssertionError("Conflicting instance snapshot")):
                    with self.assertRaisesRegex(boot.BootstrapError, "conflicting game edition"):
                        instance.configure_mo2()
                self.assertEqual(original.encode(), file.read_bytes())

    def test_configured_steam_copy_gets_edition_without_rediscovery(self):
        copied = self.base / "Isolated Steam Copy"
        copied.mkdir()
        shutil.copyfile(self.game / "SkyrimSE.exe", copied / "SkyrimSE.exe")
        config = self.project / "config"
        config.mkdir()
        (config / "local-settings.json").write_text(json.dumps({"game_root": str(copied)}))
        instance = self.bootstrap()
        with mock.patch.object(self.ops, "steam_roots", side_effect=AssertionError("Configured copy must stay isolated")):
            instance.discover()
            instance.configure_mo2()
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(instance.context.mo2 / "ModOrganizer.ini")
        self.assertEqual("Steam", ini["General"]["game_edition"])
        self.assertEqual(copied.resolve(), Path(ini["General"]["gamePath"]).resolve())

    def test_existing_portable_instance_repair_preserves_marker_exact_bytes(self):
        instance = self.bootstrap()
        instance.discover()
        mo2 = instance.context.mo2
        mo2.mkdir()
        marker = mo2 / "portable.txt"
        original = b"owner instance marker\r\n\x00\xffretain exact bytes"
        marker.write_bytes(original)
        profile = instance.context.profile_dir
        profile.mkdir(parents=True)
        (profile / "modlist.txt").write_bytes(b"+Owner mod\n")
        # First cover the real publisher layout, which omits portable.txt.
        instance.ensure_mo2()
        self.assertEqual(original, marker.read_bytes())
        self.assertEqual(b"+Owner mod\n", (profile / "modlist.txt").read_bytes())
        (mo2 / "ModOrganizer.exe").unlink()
        # Also cover a publisher layout that supplies a different marker.
        pin = self.pins["artifacts"]["mo2"]
        payload = archive_bytes({"MO2/ModOrganizer.exe": b"synthetic MO2",
                                 "MO2/portable.txt": b"publisher default marker"})
        self.payloads[pin["url"]] = payload
        pin["sha256"] = hashlib.sha256(payload).hexdigest()
        self.assertFalse((mo2 / "ModOrganizer.exe").exists())
        instance.ensure_mo2()
        self.assertEqual(b"synthetic MO2", (mo2 / "ModOrganizer.exe").read_bytes())
        self.assertEqual(original, marker.read_bytes())
        self.assertEqual(b"+Owner mod\n", (profile / "modlist.txt").read_bytes())
        self.assertTrue(instance.receipt["snapshots"])

    def test_second_prepare_reuses_prerequisites_without_downloads(self):
        self.bootstrap().prepare()
        self.ops.events.clear()
        self.bootstrap().prepare()
        self.assertFalse(any(e[0] in ("download", "extract", "snapshot", "installer") for e in self.ops.events))

    def test_legacy_libraries_and_unsafe_manifest(self):
        (self.steam / "steamapps" / "libraryfolders.vdf").write_text(
            '"LibraryFolders" { "1" ' + json.dumps(str(self.library)) + ' }')
        self.assertEqual(self.game.resolve(), boot.discover_game([self.steam]).resolve())
        (self.library / "steamapps" / "appmanifest_489830.acf").write_text(
            '"AppState" { "appid" "489830" "installdir" "../escape" }')
        with self.assertRaisesRegex(boot.BootstrapError, "Unsafe"):
            boot.discover_game([self.steam])

    def test_production_pins_are_complete_and_python_matches_release(self):
        pins = json.loads(boot.PIN_FILE.read_text())
        self.assertEqual("489830", boot.STEAM_APP_ID)
        self.assertEqual("489830", pins["steam_app_id"])
        for name in ("python", "mo2", "skse", "engine_part2", "sevenzip", "vcredist"):
            self.assertRegex(pins["artifacts"][name]["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(pins["artifacts"][name]["url"].startswith("https://"))
        release = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertIn(pins["artifacts"]["python"]["url"], release)
        self.assertIn(pins["artifacts"]["python"]["sha256"].upper(), release)
        self.assertTrue(pins["artifacts"]["skse"]["owner_click"])


if __name__ == "__main__":
    unittest.main()
