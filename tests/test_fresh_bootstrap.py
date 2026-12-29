import configparser, hashlib, io, json, shutil, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import ROOT, modops, pm, pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, at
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
        self.snapshot_fails, self.locked, self.user = False, [], None
    def pc(self): return {"ram_gib": 64, "gpu": {"vram_bytes": 24 << 30}, "display": {"width": 2560, "height": 1440}, "drives": [], "build": 26100, "arm64": False, "on_battery": False}
    def smart_app_control(self): return False
    def writable(self, folder): return not boot.under_any(folder, self.locked)
    def steam_user(self): return self.user
    def attended(self): return True
    def open_uri(self, uri): self.events.append(("uri", uri))
    def provision_host(self, b): return (self.events.append(("host", b.steam_dir())), {"elevation": "PROVISIONED"})[1]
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
class FreshBootstrapOffline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fresh-bootstrap-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project, self.steam, self.library = self.base / "Project", self.base / "Steam", self.base / "Library Two"
        for d in (self.project, self.steam / "steamapps", self.library / "steamapps"):
            md(d)
        self.game = self.library / 'steamapps/common/Skyrim Special Edition'
        md(self.game / "Data")
        for fn, body in (("SkyrimSE.exe", b"synthetic game resource fixture"), ("Skyrim_Default.ini", b"[General]\nSyntheticDefault=1\n"), ("Medium.ini", b"[Display]\nSyntheticPreset=1\n")):
            put(self.game / fn, body)
        (self.steam / "steamapps" / "libraryfolders.vdf").write_text( f'"libraryfolders" {{ "0" {{ "path" {json.dumps(str(self.steam))} }} "1" {{ "path" {json.dumps(str(self.library))} "apps" {{ "489830" "1" }} }} }}', "utf-8")
        for master in (*boot.REQUIRED_MASTERS, boot.VOICES):
            put(self.game / "Data" / master, b"TES4 synthetic master")
        put(self.library / 'steamapps/appmanifest_489830.acf', '"AppState" { "appid" "489830" "installdir" "Skyrim Special Edition" }')
        put(self.game / "Data" / boot.TEXTS, b"BSA strings\0skyrim_chinese.strings")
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
        for p in (pm("urllib.request.urlopen", se=AssertionError("network prohibited in tests")), pn(boot, "WINDOWS_MAX_PATH", 32767)):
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
        owner = self.game / 'Saves/Owner.ess'
        owner.parent.mkdir()
        put(owner, b"owner save")
        result = self.bootstrap().prepare()
        settings = rjson(self.project / 'config/local-settings.json')
        ae((str((self.game / "Data").resolve()), str((self.project / "MO2").resolve()), "PROVISIONED"), (settings["game_data"], settings["mo2_root"],
            result["status"]))
        mo2 = Path(settings["mo2_root"])
        at(rbytes(mo2 / "ModOrganizer.exe") == b"synthetic MO2" and (mo2 / "portable.txt").is_file())
        ini = self._ini(mo2 / "ModOrganizer.ini")
        ae((self.game.resolve(), "Steam", "false", self.pins["artifacts"]["mo2"]["version"], "SKSE", (self.game / "skse64_loader.exe").resolve()),
            (Path(ini["General"]["gamePath"]).resolve(), ini["General"]["game_edition"], ini["General"]["first_start"], ini["General"]["version"],
            ini["customExecutables"]["1\\title"], Path(ini["customExecutables"]["1\\binary"]).resolve()))
        for rel, exp in (("skse64_loader.exe", b"synthetic loader"), ("skse64_1_7_104.dll", b"synthetic SKSE DLL"), ("Data/Scripts/BootstrapFake.pex", b"synthetic script"), ("d3dx9_42.dll", b"preloader")):
            ae(exp, rbytes(self.game / rel))
        docs = Path(settings["ini_dir"])
        seeded = [rtxt(docs / n) for n in ("Skyrim.ini", "SkyrimPrefs.ini")]
        at(all(s in seeded[0] for s in ("SyntheticDefault=1", "sLanguage=ENGLISH")) and all(s in seeded[1] for s in ("SyntheticPreset=1", "iSize W=2560",
            "iSize H=1440", "bBorderless=1")))
        at((self.game / "tbb.dll").is_file() and (self.game / "tbbmalloc.dll").is_file() and rbytes(owner) == b"owner save")
        actions = [e[0] for e in self.ops.events]
        self.assertLess(actions.index("host"), actions.index("extract"))  # rights first, then everything else
        roots = [rjson(Path(p) / "manifest.json") for p in result["snapshots"]]
        for rel in ("skse64_loader.exe", "d3dx9_42.dll"):
            at(any(any(r["root"] == "game" and r["rel"] == rel for r in s["records"]) for s in roots))
        self.ops.events.clear()
        self.bootstrap().prepare()
        af(any(e[0] in ("download", "extract", "snapshot", "installer") for e in self.ops.events))
        self.setUp()
        self.ops.runtime = "1.6.1170.0"
        self.assertRaisesRegex(boot.BootstrapError, "需要 1.7.104", lambda: self.bootstrap().prepare())
        self.assertTrue(not (self.project / "config" / "local-settings.json").exists() and [e[0] for e in self.ops.events] == ["version"] and not (self.game / "skse64_loader.exe").exists())
        self.setUp()
        sp = self.project / 'config/local-settings.json'
        af(sp.exists() or (self.steam / 'steamapps/appmanifest_489830.acf').exists())
        with po(self.ops, "steam_roots", [self.steam]) as roots:
            inst = self.bootstrap()
            inst.discover()
        roots.assert_called_once_with()
        ae((self.game.resolve(), (self.library / 'steamapps/common/Skyrim Special Edition').resolve()), (inst.game.resolve(),
            inst.game.resolve()))
        st = rjson(sp)
        ae((str(self.game.resolve()), str((self.game / "Data").resolve()), [("version", str((self.game / "SkyrimSE.exe").resolve()))]), (st["game_root"],
            st["game_data"], self.ops.events))
        existing = {"game_root": str(self.game), "mo2_root": str(self.base / "Custom MO2"), "unknown_owner_setting": {"preserve": True}}
        wjson(sp, existing)
        self.bootstrap().discover()
        res = rjson(sp)
        at(all(res[k] == v for k, v in existing.items()) and (res["game_data"], res["downloads_dir"]) == (str((self.game / "Data").resolve()),
            str((Path(existing["mo2_root"]) / "downloads").resolve())))
        orig = json.dumps({"game_root": str(self.game), "mo2_root": ""})
        put(sp, orig)
        self.assertRaisesRegex(boot.BootstrapError, "mo2_root", lambda: self.bootstrap().discover())
        ae(orig, rtxt(sp))
        self.setUp()
        (self.owner_downloads / self.pins["artifacts"]["skse"]["filename"]).unlink()
        clock = iter(range(0, 99))
        with self.assertRaisesRegex(boot.BootstrapError, "再按「再試一次」，會從這一步接續"):
            boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, profile="Smoke", clock=lambda: next(clock), sleep=lambda s: None, wait_seconds=3).prepare()
        page = next(e[1] for e in self.ops.events if e[0] == "open_page")
        txt = rtxt(Path(page))
        self.assertTrue("nexusmods.com" in txt and self.pins["artifacts"]["skse"]["sha256"] in txt and not any(e[0] == "download" and "nexusmods.com" in e[1] for e in self.ops.events))
        self.setUp()
        inst = self.bootstrap()
        inst.discover()
        self.pins["artifacts"]["mo2"]["sha256"] = "0" * 64
        self.assertRaisesRegex(boot.BootstrapError, "SHA-256 mismatch", lambda: inst.ensure_mo2())
        af(any(e[0] in ("extract", "snapshot") for e in self.ops.events) or (inst.context.mo2 / "ModOrganizer.exe").exists())
        loader = self.game / "skse64_loader.exe"
        put(loader, b"owner old loader")
        self.ops.snapshot_fails = True
        self.assertRaisesRegex(OSError, "snapshot refused", lambda: inst.install_root_archive("skse", ["skse64_loader.exe", "skse64_1_7_104.dll"]))
        ae((b"owner old loader", False), (rbytes(loader), (self.game / "skse64_1_7_104.dll").exists()))
    def test_mo2_ini_repair_isolated_copy_portable_and_pins(self):
        inst = self.bootstrap()
        inst.discover()
        md(inst.context.ini)
        for name in ("Skyrim.ini", "SkyrimPrefs.ini"):
            put(inst.context.ini / name, b"owner INI")
        inst.ensure_inis()
        af(any(e[0] == "snapshot" for e in self.ops.events))
        mo2 = inst.context.mo2
        mo2.mkdir()
        put(mo2 / "ModOrganizer.exe", b"owner MO2")
        skse_bin = (self.game / "skse64_loader.exe").as_posix()
        orig = f"[General]\ngameName=Skyrim Special Edition\ngamePath=@ByteArray({self.game.as_posix()})\ngame_edition=Steam\nfirst_start=false\nversion=2.5.2\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n[DialogChoices]\nsteamQuery\\skse64_loader.exe=65536\n"  # the owner answered No once: kept
        f = mo2 / "ModOrganizer.ini"
        put(f, orig)
        inst.ensure_mo2()
        inst.configure_mo2()
        ae((orig, b"owner MO2"), (f.read_text(), rbytes(mo2 / "ModOrganizer.exe")))
        f.write_text(f"[General]\ngameName=\ngamePath=@ByteArray()\nselected_profile=\ngame_edition=\nfirst_start=\nversion=\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n")
        inst.configure_mo2()
        ini = self._ini(f)
        ae("16384", ini["DialogChoices"]["steamQuery\\skse64_loader.exe"])  # QMessageBox::Yes: MO2 starts Steam without asking
        self.assertEqual((self.game.resolve(), "Smoke", "1", "Steam", "false", self.pins["artifacts"]["mo2"]["version"]), (Path(ini["General"]["gamePath"]).resolve(), ini["General"]["selected_profile"], ini["customExecutables"]["size"], ini["General"]["game_edition"], ini["General"]["first_start"], ini["General"]["version"]))
        orig_bytes = f"[General]\ngameName=Skyrim Special Edition\ngamePath={self.game.as_posix()}\nfirst_start=false\nversion=2.5.1\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n".replace("\n", "\r\n").encode("utf-8")
        put(f, orig_bytes)
        inst.configure_mo2()
        ini2 = self._ini(f)
        ae(("Steam", "2.5.1", "1", orig_bytes), (ini2["General"]["game_edition"], ini2["General"]["version"], ini2["customExecutables"]["size"],
            (Path(inst.receipt["snapshots"][-1]) / "bootstrap-ModOrganizer.ini").read_bytes()))
        before = f.read_bytes()
        with po(inst, "_snapshot", se=AssertionError("Unnecessary rewrite")):
            inst.configure_mo2()
        ae(before, f.read_bytes())
        f.write_text(f"[General]\ngameName=Skyrim Special Edition\ngame_edition=Steam\ngamePath={self.game.as_posix()}\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n")
        inst.configure_mo2()
        ini3 = self._ini(f)
        ae(("Steam", "false", self.pins["artifacts"]["mo2"]["version"]), (ini3["General"]["game_edition"], ini3["General"]["first_start"],
            ini3["General"]["version"]))
        for ed in ("GOG", "Epic Games", "Epic"):
            with self.subTest(edition=ed):
                bad = f"[General]\ngameName=Skyrim Special Edition\ngamePath={self.game.as_posix()}\ngame_edition={ed}\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary={skse_bin}\n".encode()
                put(f, bad)
                with po(inst, "_snapshot", se=AssertionError("Conflicting instance snapshot")), self.assertRaisesRegex(boot.BootstrapError,
                    "conflicting game edition"):
                    inst.configure_mo2()
                ae(bad, f.read_bytes())
        self.setUp()
        copied = self.base / "Isolated Steam Copy"
        copied.mkdir()
        shutil.copytree(self.game, copied, dirs_exist_ok=True)
        cfg = self.project / "config"
        cfg.mkdir()
        wjson(cfg / "local-settings.json", {"game_root": str(copied)})
        inst = self.bootstrap()
        with po(self.ops, "steam_roots", se=AssertionError("Configured copy must stay isolated")):
            inst.discover()
            inst.configure_mo2()
        ini = self._ini(inst.context.mo2 / "ModOrganizer.ini")
        ae(("Steam", copied.resolve()), (ini["General"]["game_edition"], Path(ini["General"]["gamePath"]).resolve()))
        self.setUp()
        inst2 = self.bootstrap()
        inst2.discover()
        mo2 = inst2.context.mo2
        mo2.mkdir()
        marker = mo2 / "portable.txt"
        orig_m = b"owner instance marker\r\n\x00\xffretain exact bytes"
        prof = inst2.context.profile_dir
        put(marker, orig_m)
        md(prof)
        put(prof / "modlist.txt", b"+Owner mod\n")
        inst2.ensure_mo2()
        ae((orig_m, b"+Owner mod\n"), (rbytes(marker), rbytes(prof / "modlist.txt")))
        (mo2 / "ModOrganizer.exe").unlink()
        pin = self.pins["artifacts"]["mo2"]
        payload = archive_bytes({"MO2/ModOrganizer.exe": b"synthetic MO2", "MO2/portable.txt": b"publisher default marker"})
        self.payloads[pin["url"]], pin["sha256"] = payload, hashlib.sha256(payload).hexdigest()
        inst2.ensure_mo2()
        ae((b"synthetic MO2", orig_m, b"+Owner mod\n", True), (rbytes(mo2 / "ModOrganizer.exe"), rbytes(marker), rbytes(prof / "modlist.txt"),
            bool(inst2.receipt["snapshots"])))
        put(self.steam / 'steamapps/libraryfolders.vdf', f'"LibraryFolders" {{ "1" {json.dumps(str(self.library))} }}')
        ae(self.game.resolve(), boot.discover_game([self.steam]).resolve())
        put(self.library / 'steamapps/appmanifest_489830.acf', '"AppState" { "appid" "489830" "installdir" "../escape" }')
        self.assertIsNone(boot.discover_game([self.steam]))
        pins = rjson(boot.PIN_FILE)
        ae(("489830", "489830"), (boot.STEAM_APP_ID, pins["steam_app_id"]))
        for name in ("python", "mo2", "skse", "engine_part2", "sevenzip", "vcredist", "directx", "steam"):
            at(bool(__import__("re").match(r"^[0-9a-f]{64}$", pins["artifacts"][name]["sha256"])) and pins["artifacts"][name]["url"].startswith("https://"))
        rel = rtxt(ROOT / ".github/workflows/release.yml")
        at(pins["artifacts"]["python"]["url"] in rel and pins["artifacts"]["python"]["sha256"].upper() in rel and pins["artifacts"]["skse"]["owner_click"])
