"""Offline first-run provisioning contracts; no real registry/network/install/launch."""
import configparser, hashlib, io, json, shutil, tempfile, unittest, zipfile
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
        self.case, self.events, self.runtime = case, [], "1.7.104.0"
        self.vc_installed, self.signature_valid, self.snapshot_fails, self.installer_exit, self.vc_consent = False, True, False, 0, True
        self.program_roots = [case.base / "Program Files", case.base / "Program Files (x86)"]
        self.registry_path, self.paging_files, self.exclusions = str(case.game), ["?:\\pagefile.sys"], [str(case.base)]
    def program_files(self): return [str(p) for p in self.program_roots]
    def game_registry_path(self): return self.registry_path
    def pagefile_entries(self): return self.paging_files
    def defender_exclusions(self): return self.exclusions
    def open_page(self, path, browser=None): self.events.append(("open_page", str(path)))
    def steam_roots(self): return [self.case.steam]
    def documents(self): return self.case.base / "Redirected Documents"
    def downloads(self): return self.case.owner_downloads
    def runtime_version(self, exe): return (self.events.append(("version", str(exe))), self.runtime)[1]
    def download(self, url, target, sha256=None): (self.events.append(("download", url)), target.write_bytes(self.case.payloads[url]))
    def extract(self, archive, dest, seven_zip):
        self.events.append(("extract", str(archive)))
        if archive.suffix == ".zip":
            modops.extract(archive, dest, None)
        else:
            with zipfile.ZipFile(archive) as src:
                src.extractall(dest)
    def snapshot(self, ctx, files):
        self.events.append(("snapshot", tuple(files)))
        if self.snapshot_fails:
            raise OSError("snapshot refused")
        return modops.snapshot(ctx, game_files=files)
    def vcredist_installed(self, minimum): return self.vc_installed
    def confirm_vcredist(self, pin): return (self.events.append(("consent", pin["version"])), self.vc_consent)[1]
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
        self.project, self.steam, self.library = self.base / "Project", self.base / "Steam", self.base / "Library Two"
        for d in (self.project, self.steam / "steamapps", self.library / "steamapps"):
            d.mkdir(parents=True)
        self.game = self.library / "steamapps" / "common" / "Skyrim Special Edition"
        (self.game / "Data").mkdir(parents=True)
        for fn, body in (("SkyrimSE.exe", b"synthetic game resource fixture"), ("Skyrim_Default.ini", b"[General]\nSyntheticDefault=1\n"), ("Medium.ini", b"[Display]\nSyntheticPreset=1\n")):
            (self.game / fn).write_bytes(body)
        (self.steam / "steamapps" / "libraryfolders.vdf").write_text( f'"libraryfolders" {{ "0" {{ "path" {json.dumps(str(self.steam))} }} "1" {{ "path" {json.dumps(str(self.library))} "apps" {{ "489830" "1" }} }} }}', encoding="utf-8")
        for master in boot.REQUIRED_MASTERS:
            (self.game / "Data" / master).write_bytes(b"TES4 synthetic master")
        (self.library / "steamapps" / "appmanifest_489830.acf").write_text('"AppState" { "appid" "489830" "installdir" "Skyrim Special Edition" }', encoding="utf-8")
        self.owner_downloads = self.base / "Owner Downloads"
        self.owner_downloads.mkdir()
        self.payloads, self.pins = {}, {"schema": "dragonbreak.bootstrap-lock.v1", "artifacts": {}, "root_packages": [{"artifact": "engine_part2", "files": ["d3dx9_42.dll", "tbb.dll", "tbbmalloc.dll"]}]}
        data = { "mo2": ("MO2.7z", archive_bytes({"MO2/ModOrganizer.exe": b"synthetic MO2", "MO2/plugins/example.dll": b"plugin"})), "skse": ("skse64_2_03_01.7z", archive_bytes({"skse/skse64_loader.exe": b"synthetic loader", "skse/skse64_1_7_104.dll": b"synthetic SKSE DLL", "skse/Data/Scripts/BootstrapFake.pex": b"synthetic script"})), "engine_part2": ("Part2.7z", archive_bytes({"d3dx9_42.dll": b"preloader", "tbb.dll": b"tbb", "tbbmalloc.dll": b"malloc"})), "sevenzip": ("7zr.exe", b"synthetic extractor, never executed"), "vcredist": ("VC_redist.x64.exe", b"synthetic Microsoft installer, never executed"), }
        for name, (filename, payload) in data.items():
            url = ("https://www.nexusmods.com/skyrimspecialedition/mods/30379?tab=files" if name == "skse" else "https://github.com/OfficialPublisher/OfficialProject/releases/download/test/" + filename)
            self.payloads[url] = payload
            self.pins["artifacts"][name] = {"filename": filename, "version": "1.0.0", "url": url, "sha256": hashlib.sha256(payload).hexdigest(), "owner_click": name == "skse"}
        self.seed_skse()
        self.ops = FakeOps(self)
        for p in (mock.patch("urllib.request.urlopen", side_effect=AssertionError("network prohibited in tests")), mock.patch.object(boot, "WINDOWS_MAX_PATH", 32767)):
            self.addCleanup(p.stop)
            p.start()
    def seed_skse(self):
        pin = self.pins["artifacts"]["skse"]
        (self.owner_downloads / pin["filename"]).write_bytes(self.payloads[pin["url"]])
    def bootstrap(self):
        return boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke")
    def _ini(self, path):
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(path)
        return ini
    def test_bare_machine_provisioning_reuse_discovery_and_failures(self):
        owner = self.game / "Saves" / "Owner.ess"
        owner.parent.mkdir()
        owner.write_bytes(b"owner save")
        result = self.bootstrap().prepare()
        settings = json.loads((self.project / "config" / "local-settings.json").read_text())
        self.assertEqual((str((self.game / "Data").resolve()), str((self.project / "MO2").resolve()), "PROVISIONED"), (settings["game_data"], settings["mo2_root"], result["status"]))
        mo2 = Path(settings["mo2_root"])
        self.assertTrue((mo2 / "ModOrganizer.exe").read_bytes() == b"synthetic MO2" and (mo2 / "portable.txt").is_file())
        ini = self._ini(mo2 / "ModOrganizer.ini")
        self.assertEqual((self.game.resolve(), "Steam", "false", self.pins["artifacts"]["mo2"]["version"], "SKSE", (self.game / "skse64_loader.exe").resolve()), (Path(ini["General"]["gamePath"]).resolve(), ini["General"]["game_edition"], ini["General"]["first_start"], ini["General"]["version"], ini["customExecutables"]["1\\title"], Path(ini["customExecutables"]["1\\binary"]).resolve()))
        for rel, exp in (("skse64_loader.exe", b"synthetic loader"), ("skse64_1_7_104.dll", b"synthetic SKSE DLL"), ("Data/Scripts/BootstrapFake.pex", b"synthetic script"), ("d3dx9_42.dll", b"preloader")):
            self.assertEqual(exp, (self.game / rel).read_bytes())
        docs = Path(settings["ini_dir"])
        self.assertTrue((self.game / "tbb.dll").is_file() and (self.game / "tbbmalloc.dll").is_file() and self.ops.vc_installed and (self.game / "Skyrim_Default.ini").read_bytes() == (docs / "Skyrim.ini").read_bytes() and (self.game / "Medium.ini").read_bytes() == (docs / "SkyrimPrefs.ini").read_bytes() and owner.read_bytes() == b"owner save")
        actions = [e[0] for e in self.ops.events]
        self.assertLess(actions.index("signature"), actions.index("installer"))
        roots = [json.loads((Path(p) / "manifest.json").read_text()) for p in result["snapshots"]]
        for rel in ("skse64_loader.exe", "d3dx9_42.dll"):
            self.assertTrue(any(any(r["root"] == "game" and r["rel"] == rel for r in s["records"]) for s in roots))
        self.ops.events.clear()
        self.bootstrap().prepare()
        self.assertFalse(any(e[0] in ("download", "extract", "snapshot", "installer") for e in self.ops.events))
        self.setUp()
        self.ops.runtime = "1.6.1170.0"
        self.assertRaisesRegex(boot.BootstrapError, "required 1.7.104", lambda: self.bootstrap().prepare())
        self.assertTrue(not (self.project / "config" / "local-settings.json").exists() and [e[0] for e in self.ops.events] == ["version"] and not (self.game / "skse64_loader.exe").exists())
        self.setUp()
        sp = self.project / "config" / "local-settings.json"
        self.assertFalse(sp.exists() or (self.steam / "steamapps" / "appmanifest_489830.acf").exists())
        with mock.patch.object(self.ops, "steam_roots", return_value=[self.steam]) as roots:
            inst = self.bootstrap()
            inst.discover()
        roots.assert_called_once_with()
        self.assertEqual((self.game.resolve(), (self.library / "steamapps" / "common" / "Skyrim Special Edition").resolve()), (inst.game.resolve(), inst.game.resolve()))
        st = json.loads(sp.read_text())
        self.assertEqual((str(self.game.resolve()), str((self.game / "Data").resolve()), [("version", str((self.game / "SkyrimSE.exe").resolve()))]), (st["game_root"], st["game_data"], self.ops.events))
        existing = {"game_root": str(self.game), "mo2_root": str(self.base / "Custom MO2"), "unknown_owner_setting": {"preserve": True}}
        sp.write_text(json.dumps(existing))
        self.bootstrap().discover()
        res = json.loads(sp.read_text())
        self.assertTrue(all(res[k] == v for k, v in existing.items()) and (res["game_data"], res["downloads_dir"]) == (str((self.game / "Data").resolve()), str((Path(existing["mo2_root"]) / "downloads").resolve())))
        orig = json.dumps({"game_root": str(self.game), "mo2_root": ""})
        sp.write_text(orig)
        self.assertRaisesRegex(boot.BootstrapError, "mo2_root", lambda: self.bootstrap().discover())
        self.assertEqual(orig, sp.read_text())
        self.setUp()
        (self.owner_downloads / self.pins["artifacts"]["skse"]["filename"]).unlink()
        with self.assertRaises(boot.OwnerDownloadsRequired) as refused:
            self.bootstrap().prepare()
        txt = refused.exception.page.read_text()
        self.assertTrue("nexusmods.com" in txt and "engine_part2" in txt and self.pins["artifacts"]["skse"]["sha256"] in txt and "MODOPS_SKSE_ARCHIVE" not in txt and "MODOPS_ENGINE_PART2" not in txt and not any(e[0] == "download" and "nexusmods.com" in e[1] for e in self.ops.events))
        self.setUp()
        inst = self.bootstrap()
        inst.discover()
        self.pins["artifacts"]["mo2"]["sha256"] = "0" * 64
        self.assertRaisesRegex(boot.BootstrapError, "SHA-256 mismatch", lambda: inst.ensure_mo2())
        self.assertFalse(any(e[0] in ("extract", "snapshot") for e in self.ops.events) or (inst.context.mo2 / "ModOrganizer.exe").exists())
        loader = self.game / "skse64_loader.exe"
        loader.write_bytes(b"owner old loader")
        self.ops.snapshot_fails = True
        self.assertRaisesRegex(OSError, "snapshot refused", lambda: inst.install_root_archive("skse", ["skse64_loader.exe", "skse64_1_7_104.dll"]))
        self.assertEqual((b"owner old loader", False), (loader.read_bytes(), (self.game / "skse64_1_7_104.dll").exists()))
        self.ops.signature_valid = False
        self.assertRaisesRegex(boot.BootstrapError, "signature", lambda: inst.ensure_runtime())
        self.assertFalse(any(e[0] == "installer" for e in self.ops.events))
        self.ops.signature_valid = True
        for code, msg in ((1603, "1603"), (3010, "restart")):
            self.ops.vc_installed, self.ops.installer_exit = False, code
            self.assertRaisesRegex(boot.BootstrapError, msg, lambda: inst.ensure_runtime())
    def test_mo2_ini_repair_isolated_copy_portable_and_pins(self):
        inst = self.bootstrap()
        inst.discover()
        inst.context.ini.mkdir(parents=True)
        for name in ("Skyrim.ini", "SkyrimPrefs.ini"):
            (inst.context.ini / name).write_bytes(b"owner INI")
        inst.ensure_inis()
        self.assertFalse(any(e[0] == "snapshot" for e in self.ops.events))
        mo2 = inst.context.mo2
        mo2.mkdir()
        (mo2 / "ModOrganizer.exe").write_bytes(b"owner MO2")
        skse_bin = (self.game / "skse64_loader.exe").as_posix()
        orig = f"[General]\ngameName=Skyrim Special Edition\ngamePath=@ByteArray({self.game.as_posix()})\ngame_edition=Steam\nfirst_start=false\nversion=2.5.2\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n"
        f = mo2 / "ModOrganizer.ini"
        f.write_text(orig)
        inst.ensure_mo2()
        inst.configure_mo2()
        self.assertEqual((orig, b"owner MO2"), (f.read_text(), (mo2 / "ModOrganizer.exe").read_bytes()))
        f.write_text(f"[General]\ngameName=\ngamePath=@ByteArray()\nselected_profile=\ngame_edition=\nfirst_start=\nversion=\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n")
        inst.configure_mo2()
        ini = self._ini(f)
        self.assertEqual((self.game.resolve(), "Smoke", "1", "Steam", "false", self.pins["artifacts"]["mo2"]["version"]), (Path(ini["General"]["gamePath"]).resolve(), ini["General"]["selected_profile"], ini["customExecutables"]["size"], ini["General"]["game_edition"], ini["General"]["first_start"], ini["General"]["version"]))
        orig_bytes = f"[General]\ngameName=Skyrim Special Edition\ngamePath={self.game.as_posix()}\nfirst_start=false\nversion=2.5.1\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n".replace("\n", "\r\n").encode("utf-8")
        f.write_bytes(orig_bytes)
        inst.configure_mo2()
        ini2 = self._ini(f)
        self.assertEqual(("Steam", "2.5.1", "1", orig_bytes), (ini2["General"]["game_edition"], ini2["General"]["version"], ini2["customExecutables"]["size"], (Path(inst.receipt["snapshots"][-1]) / "bootstrap-ModOrganizer.ini").read_bytes()))
        before = f.read_bytes()
        with mock.patch.object(inst, "_snapshot", side_effect=AssertionError("Unnecessary rewrite")):
            inst.configure_mo2()
        self.assertEqual(before, f.read_bytes())
        f.write_text(f"[General]\ngameName=Skyrim Special Edition\ngame_edition=Steam\ngamePath={self.game.as_posix()}\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n")
        inst.configure_mo2()
        ini3 = self._ini(f)
        self.assertEqual(("Steam", "false", self.pins["artifacts"]["mo2"]["version"]), (ini3["General"]["game_edition"], ini3["General"]["first_start"], ini3["General"]["version"]))
        for ed in ("GOG", "Epic Games", "Epic"):
            with self.subTest(edition=ed):
                bad = f"[General]\ngameName=Skyrim Special Edition\ngamePath={self.game.as_posix()}\ngame_edition={ed}\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n".encode()
                f.write_bytes(bad)
                with mock.patch.object(inst, "_snapshot", side_effect=AssertionError("Conflicting instance snapshot")), self.assertRaisesRegex(boot.BootstrapError, "conflicting game edition"):
                    inst.configure_mo2()
                self.assertEqual(bad, f.read_bytes())
        self.setUp()
        copied = self.base / "Isolated Steam Copy"
        copied.mkdir()
        shutil.copyfile(self.game / "SkyrimSE.exe", copied / "SkyrimSE.exe")
        cfg = self.project / "config"
        cfg.mkdir()
        (cfg / "local-settings.json").write_text(json.dumps({"game_root": str(copied)}))
        inst = self.bootstrap()
        with mock.patch.object(self.ops, "steam_roots", side_effect=AssertionError("Configured copy must stay isolated")):
            inst.discover()
            inst.configure_mo2()
        ini = self._ini(inst.context.mo2 / "ModOrganizer.ini")
        self.assertEqual(("Steam", copied.resolve()), (ini["General"]["game_edition"], Path(ini["General"]["gamePath"]).resolve()))
        self.setUp()
        inst2 = self.bootstrap()
        inst2.discover()
        mo2 = inst2.context.mo2
        mo2.mkdir()
        marker, orig_m, prof = mo2 / "portable.txt", b"owner instance marker\r\n\x00\xffretain exact bytes", inst2.context.profile_dir
        marker.write_bytes(orig_m)
        prof.mkdir(parents=True)
        (prof / "modlist.txt").write_bytes(b"+Owner mod\n")
        inst2.ensure_mo2()
        self.assertEqual((orig_m, b"+Owner mod\n"), (marker.read_bytes(), (prof / "modlist.txt").read_bytes()))
        (mo2 / "ModOrganizer.exe").unlink()
        pin = self.pins["artifacts"]["mo2"]
        payload = archive_bytes({"MO2/ModOrganizer.exe": b"synthetic MO2", "MO2/portable.txt": b"publisher default marker"})
        self.payloads[pin["url"]], pin["sha256"] = payload, hashlib.sha256(payload).hexdigest()
        inst2.ensure_mo2()
        self.assertEqual((b"synthetic MO2", orig_m, b"+Owner mod\n", True), ((mo2 / "ModOrganizer.exe").read_bytes(), marker.read_bytes(), (prof / "modlist.txt").read_bytes(), bool(inst2.receipt["snapshots"])))
        (self.steam / "steamapps" / "libraryfolders.vdf").write_text(f'"LibraryFolders" {{ "1" {json.dumps(str(self.library))} }}')
        self.assertEqual(self.game.resolve(), boot.discover_game([self.steam]).resolve())
        (self.library / "steamapps" / "appmanifest_489830.acf").write_text('"AppState" { "appid" "489830" "installdir" "../escape" }')
        self.assertRaisesRegex(boot.BootstrapError, "Unsafe", lambda: boot.discover_game([self.steam]))
        pins = json.loads(boot.PIN_FILE.read_text())
        self.assertEqual(("489830", "489830"), (boot.STEAM_APP_ID, pins["steam_app_id"]))
        for name in ("python", "mo2", "skse", "engine_part2", "sevenzip", "vcredist"):
            self.assertTrue(bool(__import__("re").match(r"^[0-9a-f]{64}$", pins["artifacts"][name]["sha256"])) and pins["artifacts"][name]["url"].startswith("https://"))
        rel = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertTrue(pins["artifacts"]["python"]["url"] in rel and pins["artifacts"]["python"]["sha256"].upper() in rel and pins["artifacts"]["skse"]["owner_click"])
    def test_onedrive_documents_isolation_preflight(self):
        for p, exp in ((None, False), ("", False), (r"C:\Users\Owner\Documents", False), (r"C:\Users\Owner\OneDriveTemp", False), (r"C:\Temp\onedrive-smoke-1\Docs", False), (r"C:\Users\Owner\OneDrive\Documents", True), ("C:/Users/Owner/onedrive/Documents/My Games", True), (r"C:\Users\Owner\OneDrive - Personal\Documents", True), (Path(r"D:\Users\Owner\OneDrive - Contoso Corp\Documents"), True)):
            self.assertIs(exp, boot.is_onedrive_path(p), p)
        row = lambda rows: next(r for r in rows if r["check"] == "onedrive_documents")
        inst = self.bootstrap()
        inst.discover()
        r_ok = row(inst.preflight())
        self.assertEqual(("OK", None), (r_ok["status"], r_ok["owner_step"]))
        od_docs = self.base / "OneDrive" / "Documents"
        with mock.patch.object(self.ops, "documents", return_value=od_docs):
            self.setUp()
            with mock.patch.object(self.ops, "documents", return_value=od_docs):
                rec = self.bootstrap().prepare()
                r_warn = row(rec["preflight"])
                self.assertEqual(("PROVISIONED", "WARN"), (rec["status"], r_warn["status"]))
                self.assertTrue(all(tok in r_warn["owner_step"] for tok in ("ini_dir", "local-settings.json", "portable.txt", "local_ini=true", "local_saves=true")))
                iso = self.base / "Isolated INIs"
                (self.project / "config" / "local-settings.json").write_text(json.dumps({"game_root": str(self.game), "ini_dir": str(iso)}), encoding="utf-8")
                inst_iso = self.bootstrap()
                inst_iso.discover()
                r_iso = row(inst_iso.preflight())
                self.assertEqual(("OK", None), (r_iso["status"], r_iso["owner_step"]))
                inst_iso.context.profile_dir.mkdir(parents=True, exist_ok=True)
                (inst_iso.context.profile_dir / "settings.ini").write_text("[General]\nlocal_ini=false\nlocal_saves=true\n", encoding="utf-8")
                self.assertEqual("WARN", row(inst_iso.preflight())["status"])
        self.setUp()
        od_ini = self.base / "OneDrive - Personal" / "SkyrimINIs"
        (self.project / "config").mkdir()
        (self.project / "config" / "local-settings.json").write_text(json.dumps({"game_root": str(self.game), "ini_dir": str(od_ini)}), encoding="utf-8")
        inst_od_ini = self.bootstrap()
        inst_od_ini.discover()
        self.assertEqual("WARN", row(inst_od_ini.preflight())["status"])
if __name__ == "__main__":
    unittest.main()
