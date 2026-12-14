"""M2 retry, crash-log parsing, Steam preflight, INI seed and net gateway."""
import hashlib, ntpath, os, shutil, sys, tempfile, unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_bootstrap as boot, modops_elevate as el, modops_loggates as lg
import modops_net as net, modops_stability as S1

class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ctx = SimpleNamespace(mo2=self.tmp / "MO2")
        self.jdir = self.tmp / "MO2" / "modops"

    def mkdir(self, name, payload):
        d = self.tmp / name
        d.mkdir(parents=True)
        (d / "f.txt").write_text(payload, encoding="utf-8")
        return d

LOG = """Skyrim SSE v1.6.1170
CrashLoggerSSE v1-17-0-0

Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF71C6CB3A9 {fault}\tmov rcx, [rax+0x08]

SYSTEM SPECS:
\tOS: Windows 11

PROBABLE CALL STACK:
\t[ 0] 0x7FF71C6CB3A9 SkyrimSE.exe+012B3A9
\t[ 1] 0x7FFA1B2C1234 EngineFixes.dll+0012345
\t[ 2] 0x7FFA1B2C9999 po3_Tweaks.dll+0001111
\t[ 3] 0x7FFA1B2CAAAA CommunityShaders.dll+0002222
\t[ 4] 0x7FFA1B2CBBBB usvfs_x64.dll+0003333
{extra}
REGISTERS:
\tRAX 0x1EB4A1C2340      (TESObjectREFR*)
\t\tFormID: 0x0A013BBF
\t\tFile: "{plugin}"
\tRBX 0x1EB4A1C9999      (char*) "meshes\\\\armor\\\\bad\\\\cuirass.nif"

MODULES:
\tBadMod.dll 0x7FFA1B2D0000
"""

def log(fault="SkyrimSE.exe+012B3A9", extra="", plugin="Skyrim.esm"):
    return LOG.format(fault=fault, extra=extra, plugin=plugin)

class CrashTriageTests(unittest.TestCase):
    def test_parse_fields(self):
        p = lg.parse_crashlogger_log(log(extra="\t[ 5] 0x7FFA00000000 BadMod.dll+00ABCDE", plugin="BadMod.esp"))
        self.assertEqual((p["exception"], p["module"], p["rva"]), ("EXCEPTION_ACCESS_VIOLATION", "SkyrimSE.exe", 0x12B3A9))
        self.assertEqual(p["frames"][-1], ("BadMod.dll", 0xABCDE))
        self.assertEqual(len(p["frames"]), 6)
        self.assertEqual((p["formids"], p["files"]), (["0A013BBF"], ["BadMod.esp"]))
        self.assertEqual(len(p["assets"]), 1)
        self.assertFalse(p["device_removed"])

    def test_parse_from_path(self):
        d = Path(tempfile.mkdtemp(prefix="dbw-m2w2-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "crash.log").write_text(log() + "DXGI_ERROR_DEVICE_REMOVED\n", encoding="utf-8")
        self.assertTrue(lg.parse_crashlogger_log(d / "crash.log")["device_removed"])


class C1HardeningTests(TempCase):
    def test_real_process_snapshot_sees_this_python(self):
        names = {n.casefold() for n in S1.running_process_names()}
        self.assertIn(Path(sys.executable).name.casefold(), names)


# M2-W2 offline suite: Steam/host preflight, first-launch INI seed, shader prewarm, and net gateway.

J = ntpath.join
STEAM, LIB = r"C:\Steam", r"D:\SteamLibrary"
GAME = J(LIB, "steamapps", "common", "Skyrim Special Edition")
INI_DIR = r"C:\Users\o\Documents\My Games\Skyrim Special Edition"
ACF_PATH = J(LIB, "steamapps", "appmanifest_489830.acf")
PROFILE = r"D:\MO2\profiles\ModOps-Main"

ACF = ('"AppState"\n{\n "appid" "489830"\n "installdir" "Skyrim Special Edition"\n'
       ' "StateFlags" "4"\n "AutoUpdateBehavior" "1"\n}\n')
LEGACY = ('"LibraryFolders"\n{\n "TimeNextStatsReport" "1"\n "ContentStatsID" "-1"\n'
          ' "1" "D:\\\\SteamLibrary"\n}\n')
MODERN = ('"libraryfolders"\n{\n "0"\n {\n  "path" "C:\\\\Steam"\n  "apps"\n  {\n   "228980" "1"\n'
          '  }\n }\n "1" // second library\n {\n  "path" "D:\\\\SteamLibrary"\n  "apps"\n'
          '  {\n   "489830" "12345"\n  }\n }\n}\n')
FLAGS = {"long_paths_enabled": True, "pagefile_commit_gb": 32, "vcredist_ok": True,
         "dotnet_desktop_ok": True, "controlled_folder_access": 0,
         "documents_path": r"C:\Users\p\Documents"}

def tmpdir():
    return tempfile.TemporaryDirectory(prefix="dbw-m2w2-")

def steam_fs(vdf, lib=LIB, acf_text=ACF):
    game = J(lib, "steamapps", "common", "Skyrim Special Edition")
    files = {J(STEAM, "steamapps", "libraryfolders.vdf"): vdf,
             J(lib, "steamapps", "appmanifest_489830.acf"): acf_text, J(game, "SkyrimSE.exe"): ""}
    return files, game

def run_preflight(files, *, mo2=r"E:\DBW\MO2", tier=1500, flags=None, ver="1.7.104.0",
                  free=None, mounted=None):
    free = {"C:": 50, "D:": 500, "E:": 500} if free is None else free
    return boot.preflight(steam_roots=[STEAM], mo2_root=mo2, tier=tier, flags=flags or FLAGS,
                          read_text=files.get, is_file=files.__contains__,
                          file_version=lambda exe: ver, free_gb=free.get, mounted=mounted)

def row(out, name):
    return next(c for c in out["checks"] if c["check"] == name)

def acf(flags="4", appid="489830", folder="Skyrim Special Edition"):
    return (f'"AppState"\n{{\n "appid" "{appid}"\n "StateFlags" "{flags}"\n'
            f' "installdir" "{folder}"\n}}\n')

def game_fs(**kw):
    return {ACF_PATH: acf(**kw), J(GAME, "SkyrimSE.exe"): "",
            J(GAME, "Skyrim_Default.ini"): "\ufeff[General]\r\nsLanguage=GERMAN\r\n"
                                            "uGridsToLoad=5\r\n\r\n[Display]\r\nfGamma=1\r\n"}

class SteamPreflightTests(unittest.TestCase):
    def test_legacy_numeric_library_found(self):
        files, game = steam_fs(LEGACY)
        self.assertEqual(boot.discover_skyrim([STEAM], read_text=files.get,
                                              is_file=files.__contains__)["game_root"], game)

    def test_modern_path_apps_format_and_escapes(self):
        kv = boot.parse_kv(MODERN)
        self.assertEqual(boot.libraries(kv), [(STEAM, frozenset({"228980"})),
                                              (LIB, frozenset({"489830"}))])
        files, game = steam_fs(MODERN)
        self.assertEqual(run_preflight(files)["settings"]["game_data"], J(game, "Data"))

    def test_parser_rejects_malformed_vdf(self):
        for bad in ('"a" {', '"a" "b" }', '"a" "unterminated', '"a"', '{ "a" "b" }'):
            with self.assertRaises(boot.VdfError, msg=bad):
                boot.parse_kv(bad)
        self.assertEqual(boot.parse_kv('\ufeffa b [$WIN32]\n"c" "x\\"y"'), {"a": "b", "c": 'x"y'})

    def test_ready_verdict_has_no_remediation(self):
        out = run_preflight(steam_fs(LEGACY)[0])
        self.assertEqual((out["status"], out["remediation"]), ("READY", []))
        self.assertEqual([c["check"] for c in out["checks"]], list(boot.ORDER))

    def test_wrong_runtime_blocks(self):
        out = run_preflight(steam_fs(LEGACY)[0], ver="1.6.1170.0")
        self.assertEqual(out["status"], "BLOCKED")
        self.assertEqual(out["remediation"], [boot.STEPS["runtime"]])

    def test_unreadable_version_is_unverified(self):
        out = run_preflight(steam_fs(LEGACY)[0], ver=None)
        self.assertEqual(out["status"], "UNVERIFIED")

    def test_space_sums_roles_on_one_drive(self):
        files = steam_fs(LEGACY)[0]
        ok = run_preflight(files, mo2=r"D:\DBW\MO2", free={"D:": 225})
        self.assertEqual(ok["status"], "READY")
        low = run_preflight(files, mo2=r"D:\DBW\MO2", free={"D:": 224})
        self.assertEqual((low["status"], row(low, "space")["status"]), ("BLOCKED", "FAIL"))
        tier3000 = run_preflight(files, tier=3000, free={"D:": 500, "E:": 400})
        self.assertIn("E: 400/460 GB", row(tier3000, "space")["detail"])
        unknown = run_preflight(files, free={"D:": 500})
        self.assertEqual(row(unknown, "space")["status"], "UNVERIFIED")

    def test_host_flags_fail_in_fixed_order(self):
        flags = dict(FLAGS, long_paths_enabled=False, pagefile_commit_gb=8, vcredist_ok=None)
        out = run_preflight(steam_fs(LEGACY)[0], flags=flags)
        self.assertEqual(out["status"], "BLOCKED")
        self.assertEqual(out["remediation"], [boot.STEPS[k] for k in ("long_paths", "pagefile",
                                                                        "vcredist")])

    def test_missing_or_unsafe_install_not_found(self):
        unsafe = ACF.replace("Skyrim Special Edition", "..\\\\evil")
        for files in (steam_fs(LEGACY, acf_text=unsafe)[0], steam_fs(LEGACY, acf_text=ACF.replace(
                "489830", "72850"))[0], {}):
            out = run_preflight(files)
            self.assertEqual((out["status"], out["settings"]), ("BLOCKED", {}))
            self.assertEqual(out["remediation"][0], boot.STEPS["steam"])

    def test_malformed_library_vdf_is_a_verdict(self):
        files = steam_fs('"libraryfolders" { "1" ')[0]
        out = run_preflight(files)
        self.assertEqual((out["status"], out["checks"][0]["status"]), ("BLOCKED", "FAIL"))
        self.assertIn("malformed Steam VDF", out["checks"][0]["detail"])

    def test_unknown_tier_rejected(self):
        with self.assertRaises(ValueError):
            run_preflight({}, tier=1234)

class SteamHardeningTests(unittest.TestCase):
    def test_registry_roots_normalised_and_deduplicated(self):
        reg = {("HKCU", r"Software\Valve\Steam", "SteamPath"): "c:/program files (x86)/steam",
               ("HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"):
                   r"C:\Program Files (x86)\Steam",
               ("HKLM", r"SOFTWARE\Valve\Steam", "InstallPath"): r"D:\Steam"}
        roots = boot.steam_roots_from_registry(lambda *k: reg.get(k))
        self.assertEqual(roots, [r"c:\program files (x86)\steam", r"D:\Steam"])
        self.assertEqual(boot.steam_roots_from_registry(lambda *k: None), [])

    def test_state_flags_must_be_fully_installed(self):
        files = steam_fs(LEGACY, acf_text=ACF.replace('"StateFlags" "4"', '"StateFlags" "1026"'))[0]
        out = run_preflight(files)
        self.assertEqual((out["status"], out["settings"]), ("BLOCKED", {}))
        self.assertIn("StateFlags 1026", row(out, "steam")["detail"])

    def test_auto_update_must_be_only_on_launch(self):
        for value, status in (("1", "PASS"), ("0", "FAIL"), ("2", "FAIL")):
            acf_text = ACF.replace('"AutoUpdateBehavior" "1"', f'"AutoUpdateBehavior" "{value}"')
            out = run_preflight(steam_fs(LEGACY, acf_text=acf_text)[0])
            self.assertEqual(row(out, "auto_update")["status"], status, value)
        missing = run_preflight(steam_fs(LEGACY, acf_text=ACF.replace(' "AutoUpdateBehavior" "1"\n', ""))[0])
        self.assertEqual(missing["remediation"], [boot.STEPS["auto_update"]])

    def test_escaped_paths_and_unmounted_library(self):
        files, game = steam_fs(MODERN)
        out = run_preflight(files, mounted=lambda d: d != "D:")
        self.assertEqual(out["status"], "BLOCKED")
        self.assertIn("unmounted drive D:", row(out, "steam")["detail"])
        self.assertEqual(run_preflight(files, mounted=lambda d: True)["settings"]["game_root"], game)
        self.assertEqual(boot.libraries(boot.parse_kv(MODERN))[1][0], "D:\\SteamLibrary")

    def test_controlled_folder_access_and_onedrive(self):
        files = steam_fs(LEGACY)[0]
        for cfa, allowed, status in ((1, False, "FAIL"), (1, True, "PASS"), (2, False, "PASS"),
                                     (0, False, "PASS"), (None, False, "UNVERIFIED")):
            flags = dict(FLAGS, controlled_folder_access=cfa, cfa_apps_allowed=allowed)
            self.assertEqual(row(run_preflight(files, flags=flags), "controlled_folder_access")
                             ["status"], status, (cfa, allowed))
        kfm = dict(FLAGS, documents_path=r"C:\Users\p\OneDrive\Documents")
        out = run_preflight(files, flags=kfm)
        self.assertEqual((out["status"], row(out, "onedrive_kfm")["status"]), ("BLOCKED", "FAIL"))
        mo2 = run_preflight(files, mo2=r"C:\Users\p\OneDrive\MO2", free={"C:": 999, "D:": 500})
        self.assertIn("OneDrive\\MO2", row(mo2, "onedrive_kfm")["detail"])
        self.assertEqual(row(run_preflight(files, flags=dict(FLAGS, documents_path=None)),
                             "onedrive_kfm")["status"], "UNVERIFIED")

    def test_flags_from_elevate_feeds_preflight(self):
        files = steam_fs(LEGACY)[0]
        tail = {"controlled_folder_access": 0, "documents_path": r"C:\Users\p\Documents"}
        before = {c: "COMPLIANT" for c in el.ELEVATED_CHECKS} | {"long_paths": "NEEDS_ACTION", "pagefile": "NEEDS_ACTION"}
        blocked = run_preflight(files, flags=boot.flags_from_elevate(before) | tail)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertEqual([c["check"] for c in blocked["checks"] if c["status"] == "FAIL"], ["long_paths", "pagefile"])
        after = {c: "COMPLIANT" for c in el.ELEVATED_CHECKS} | {"long_paths": "SETTLED", "pagefile": "SETTLED"}
        ready = run_preflight(files, flags=boot.flags_from_elevate(after) | tail)
        self.assertEqual((ready["status"], ready["remediation"]), ("READY", []))

class FakeRegistry:
    def __init__(self, value=None, deny=False, sticky=False):
        self.value, self.deny, self.sticky, self.sets = value, deny, sticky, []

    def get(self):
        return self.value

    def set(self, value):
        if self.deny:
            raise PermissionError(5, "Access is denied")
        self.sets.append(value)
        self.value = self.value if self.sticky else value

class IniSeedTests(unittest.TestCase):
    def seed(self, files, hardware=None):
        written = {}
        res = boot.seed_first_launch(library=LIB, ini_dir=INI_DIR, hardware=hardware,
                                     read_text=files.get, is_file=files.__contains__,
                                     write=written.__setitem__, cloud_roots=[],
                                     readonly=lambda p: False, registry=FakeRegistry(),
                                     local_appdata="L", make_dir=lambda p, exist_ok: None)
        return res, written

    def test_verify_install_ok(self):
        fs = game_fs(flags="6")
        self.assertEqual((GAME, None), boot.verify_install(LIB, read_text=fs.get,
                                                            is_file=fs.__contains__))

    def test_stateflags_without_bit4_blocks(self):
        fs = game_fs(flags="1026")
        res, written = self.seed(fs)
        self.assertEqual("BLOCKED_UNINSTALLED", res["verdict"])
        self.assertIn("StateFlags", res["reason"])
        self.assertEqual({}, written)

    def test_wrong_appid_blocks(self):
        res, _ = self.seed(game_fs(appid="72850"))
        self.assertIn("appid", res["reason"])

    def test_unsafe_installdir_blocks(self):
        for folder in ("..", "a\\\\b", "C:x", " "):
            res, _ = self.seed(game_fs(folder=folder))
            self.assertEqual("BLOCKED_UNINSTALLED", res["verdict"], folder)

    def test_missing_exe_and_malformed_acf_block(self):
        fs = game_fs()
        del fs[J(GAME, "SkyrimSE.exe")]
        self.assertIn("SkyrimSE.exe", self.seed(fs)[0]["reason"])
        fs = game_fs()
        fs[ACF_PATH] = '"AppState"\n{\n "appid" "489830"\n'
        self.assertIn("unreadable", self.seed(fs)[0]["reason"])

    def test_missing_default_ini_blocks(self):
        fs = game_fs()
        del fs[J(GAME, "Skyrim_Default.ini")]
        res, written = self.seed(fs)
        self.assertEqual(("BLOCKED_UNINSTALLED", {}), (res["verdict"], written))

    def test_seeds_both_with_resolution_and_subtitles(self):
        res, written = self.seed(game_fs(), {"width": 2560, "height": 1440})
        self.assertEqual(("SEEDED", "2560x1440"), (res["verdict"], res["resolution"]))
        sky = written[J(INI_DIR, "Skyrim.ini")]
        prefs = written[J(INI_DIR, "SkyrimPrefs.ini")]
        self.assertIn("sLanguage=ENGLISH\r\n", sky)
        self.assertNotIn("GERMAN", sky)
        self.assertNotIn("\ufeff", sky)
        self.assertIn("uGridsToLoad=5", sky)
        for line in ("iSize W=2560", "iSize H=1440", "bDialogueSubtitles=1",
                     "bGeneralSubtitles=1", "bBorderless=1"):
            self.assertIn(line + "\r\n", prefs)

    def test_already_present_reads_nothing(self):
        fs = {J(INI_DIR, "Skyrim.ini"): "x", J(INI_DIR, "SkyrimPrefs.ini"): "y"}
        res, written = self.seed(fs)
        self.assertEqual(("ALREADY_PRESENT", {}), (res["verdict"], written))

    def test_only_missing_file_is_seeded(self):
        fs = {**game_fs(), J(INI_DIR, "Skyrim.ini"): "owner"}
        res, written = self.seed(fs)
        self.assertEqual(["SkyrimPrefs.ini"], res["seeded"])
        self.assertEqual([J(INI_DIR, "SkyrimPrefs.ini")], list(written))

    def test_prefs_source_from_game_preset(self):
        fs = {**game_fs(), J(GAME, "Skyrim", "SkyrimPrefs.ini"): "[Display]\nfGamma=1.2\n"}
        _, written = self.seed(fs)
        self.assertIn("fGamma=1.2", written[J(INI_DIR, "SkyrimPrefs.ini")])

    def test_resolution_defaults(self):
        for hw in (None, {}, {"width": "x", "height": 1}, {"width": 100, "height": 100},
                   {"width": 3840}):
            self.assertEqual((1920, 1080), boot.resolution(hw), hw)
        self.assertEqual((3440, 1440), boot.resolution({"width": "3440", "height": 1440}))

    def test_set_ini_replace_insert_append(self):
        text = "[general]\nSLANGUAGE=GERMAN\n\n[Display]\nfGamma=1\n"
        out = boot.set_ini(text, "General", "sLanguage", "ENGLISH")
        self.assertEqual(1, out.count("sLanguage"))
        self.assertIn("sLanguage=ENGLISH", out)
        out = boot.set_ini(out, "Display", "iSize W", "800")
        self.assertLess(out.index("fGamma"), out.index("iSize W"))
        out = boot.set_ini(out, "Interface", "bGeneralSubtitles", "1")
        self.assertTrue(out.endswith("[Interface]\r\nbGeneralSubtitles=1\r\n"))
        self.assertTrue(boot.set_ini("", "A", "b", "1").startswith("[A]"))

    def test_write_atomic_real_file(self):
        with tmpdir() as d:
            path = os.path.join(d, "sub", "Skyrim.ini")
            boot.write_atomic(path, "[A]\r\nb=1\r\n")
            with open(path, "rb") as f:
                self.assertEqual(b"[A]\r\nb=1\r\n", f.read())
            self.assertEqual(["Skyrim.ini"], os.listdir(os.path.dirname(path)))

class IniHardeningTests(unittest.TestCase):
    def seed(self, files, **kw):
        written, made = {}, []
        args = {"library": LIB, "ini_dir": INI_DIR, "read_text": files.get,
                "is_file": files.__contains__, "write": written.__setitem__,
                "cloud_roots": [], "readonly": lambda p: False, "registry": FakeRegistry(),
                "local_appdata": r"C:\Users\o\AppData\Local",
                "make_dir": lambda p, exist_ok: made.append(p)}
        return boot.seed_first_launch(**{**args, **kw}), written, made

    def test_seeds_documents_and_mo2_profile(self):
        fs = {**game_fs(), J(PROFILE, "settings.ini"): "[General]\nLocalSettings=true\n"}
        res, written, made = self.seed(fs, profile_dir=PROFILE)
        self.assertEqual(["Skyrim.ini", "SkyrimPrefs.ini", "profile/Skyrim.ini",
                          "profile/SkyrimPrefs.ini"], res["seeded"])
        self.assertIn("sLanguage=ENGLISH\r\n", written[J(PROFILE, "Skyrim.ini")])
        self.assertEqual(written[J(INI_DIR, "Skyrim.ini")], written[J(PROFILE, "Skyrim.ini")])
        self.assertTrue(res["local_settings"])
        self.assertEqual([J(r"C:\Users\o\AppData\Local", "Skyrim Special Edition")], made)
        fs[J(PROFILE, "settings.ini")] = "[General]\nLocalSettings=false\n"
        self.assertFalse(self.seed(fs, profile_dir=PROFILE)[0]["local_settings"])

    def test_profile_only_missing_is_seeded(self):
        fs = {**game_fs(), J(INI_DIR, "Skyrim.ini"): "a", J(INI_DIR, "SkyrimPrefs.ini"): "b",
              J(PROFILE, "SkyrimPrefs.ini"): "c"}
        res, written, _ = self.seed(fs, profile_dir=PROFILE)
        self.assertEqual((["profile/Skyrim.ini"], [J(PROFILE, "Skyrim.ini")]),
                         (res["seeded"], list(written)))

    def test_onedrive_kfm_blocks_before_any_read(self):
        reads = []
        fs = game_fs()
        cloud = r"C:\Users\o\OneDrive"
        kfm = J(cloud, "Documents", "My Games", "Skyrim Special Edition")
        for ini_dir, profile in ((kfm, None), (INI_DIR, J(cloud, "MO2", "profiles", "P"))):
            res, written, _ = self.seed(fs, ini_dir=ini_dir, profile_dir=profile,
                                        cloud_roots=[cloud.upper()],
                                        read_text=lambda p: reads.append(p))
            self.assertEqual(("BLOCKED_ONEDRIVE", {}), (res["verdict"], written))
        self.assertEqual([], reads)
        self.assertEqual("SEEDED", self.seed(fs, cloud_roots=[r"C:\Users\o\OneDriveX"])[0][
            "verdict"])
        self.assertEqual(["C:/od"], boot.onedrive_roots({"OneDrive": "C:/od", "TEMP": "x"}))

    def test_read_only_ini_blocks(self):
        fs = {**game_fs(), J(INI_DIR, "Skyrim.ini"): "owner"}
        res, written, _ = self.seed(fs, readonly=lambda p: p.endswith("Skyrim.ini"))
        self.assertEqual(("BLOCKED_READ_ONLY_INI", {}), (res["verdict"], written))
        self.assertIn("Skyrim.ini", res["reason"])

    def test_registry_seed_verify_and_elevation(self):
        env = lambda reg, appdata="L": boot.seed_environment(  # noqa: E731
            GAME, registry=reg, local_appdata=appdata, make_dir=lambda p, exist_ok: None)
        reg = FakeRegistry()
        self.assertEqual({"registry": "SEEDED", "appdata": "ENSURED"}, env(reg))
        self.assertEqual([GAME + "\\"], reg.sets)
        same = FakeRegistry(GAME.upper())
        self.assertEqual("PRESENT", env(same)["registry"])
        self.assertEqual([], same.sets)
        self.assertEqual("ELEVATION_REQUIRED", env(FakeRegistry("x", deny=True))["registry"])
        self.assertEqual("VERIFY_FAILED", env(FakeRegistry("x", sticky=True))["registry"])
        self.assertEqual("LOCALAPPDATA_UNSET", env(FakeRegistry(GAME), "")["appdata"])
        res = self.seed(game_fs(), registry=FakeRegistry(deny=True))[0]
        self.assertEqual(("SEEDED", "ELEVATION_REQUIRED"), (res["verdict"], res["registry"]))

    def test_real_readonly_flag(self):
        with tmpdir() as d:
            path = os.path.join(d, "Skyrim.ini")
            self.assertFalse(boot.is_readonly(path))
            with open(path, "w", encoding="utf-8") as f:
                f.write("x")
            os.chmod(path, 0o444)
            try:
                self.assertTrue(boot.is_readonly(path))
            finally:
                os.chmod(path, 0o666)
            self.assertFalse(boot.is_readonly(path))

class FakeResp:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n):
        return self.data[:n]

class FakeOpener:
    def __init__(self, data=b"payload"):
        self.data, self.calls = data, []

    def open(self, req, timeout):
        self.calls.append((req.full_url, timeout))
        return FakeResp(self.data)

HOSTS = ("github.com", "objects.githubusercontent.com")
PIN = hashlib.sha256(b"payload").hexdigest()

class NetGatewayTests(unittest.TestCase):
    def refused(self, code, fn, *a, **kw):
        with self.assertRaises(net.NetRefused) as cm:
            fn(*a, **kw)
        self.assertEqual(code, cm.exception.code)

    def test_check_url_allowlist(self):
        self.assertEqual("github.com", net.check_url("https://github.com/a/b", HOSTS).hostname)
        self.assertEqual(443, net.check_url("https://GitHub.com:443/x", HOSTS).port)
        for url, code in (("https://user:pw@github.com/x", "USERINFO_REFUSED"),
                          ("https://github.com@evil.example/x", "USERINFO_REFUSED"),
                          ("http://github.com/x", "HTTPS_REQUIRED"),
                          ("ftp://github.com/x", "HTTPS_REQUIRED"),
                          ("https://140.82.112.3/x", "RAW_IP_REFUSED"),
                          ("https://[::1]/x", "RAW_IP_REFUSED"),
                          ("https://evil.github.com/x", "HOST_NOT_ALLOWED"),
                          ("https://github.com./x", "HOST_NOT_ALLOWED"),
                          ("https://github.com.evil.example/x", "HOST_NOT_ALLOWED"),
                          ("https://github.com:8443/x", "PORT_REFUSED"),
                          ("https://github.com:99999/x", "URL_MALFORMED"),
                          ("https://[::1/x", "URL_MALFORMED")):
            self.refused(code, net.check_url, url, HOSTS)

    def test_loopback_only(self):
        self.assertEqual(8188, net.check_url("http://127.0.0.1:8188/q", (), loopback=True).port)
        self.assertEqual("::1", net.check_url("http://[::1]:5000/", (), loopback=True).hostname)
        for url in ("http://localhost:8188/q", "https://127.0.0.1:8188/q",
                    "http://127.0.0.1/q", "http://10.0.0.1:80/", "http://u@127.0.0.1:1/"):
            with self.assertRaises(net.NetRefused, msg=url):
                net.check_url(url, (), loopback=True)
        op = FakeOpener(b"{}")
        self.assertEqual(b"{}", net.loopback_get("http://127.0.0.1:8188/queue", opener=op))
        self.refused("LOOPBACK_ONLY", net.loopback_get, "http://evil.example:80/", opener=op)
        self.assertEqual(1, len(op.calls))

    def test_unpinned_artifact_blocked_before_any_open(self):
        op = FakeOpener()
        for pin in (None, "", "abc", "g" * 64, "a" * 63, "a" * 65, 7, b"a" * 64):
            self.refused("UNPINNED_ARTIFACT_BLOCKED", net.fetch, "https://github.com/x",
                         sha256=pin, hosts=HOSTS, opener=op)
        self.refused("HOST_NOT_ALLOWED", net.fetch, "https://evil.example/x", sha256=PIN,
                     hosts=HOSTS, opener=op)
        self.assertEqual([], op.calls)

    def test_fetch_verifies_body_and_size(self):
        op = FakeOpener()
        self.assertEqual(b"payload", net.fetch("https://github.com/x", sha256=PIN.upper(),
                                               hosts=HOSTS, opener=op))
        self.refused("HASH_MISMATCH", net.fetch, "https://github.com/x", sha256="0" * 64,
                     hosts=HOSTS, opener=op)
        self.refused("RESPONSE_TOO_LARGE", net.fetch, "https://github.com/x", sha256=PIN,
                     hosts=HOSTS, opener=op, max_bytes=3)

    def test_redirects_revalidated_and_auth_stripped(self):
        h = net.Redirects(HOSTS)
        req = urllib.request.Request("https://github.com/a", headers={"Authorization": "t"})
        req.add_unredirected_header("Apikey", "k")
        new = h.redirect_request(req, None, 302, "Found", {},
                                 "https://objects.githubusercontent.com/b")
        self.assertNotIn("Authorization", new.headers)
        self.assertNotIn("Apikey", new.unredirected_hdrs)
        same = h.redirect_request(req, None, 302, "Found", {}, "https://github.com/c")
        self.assertEqual("t", same.headers["Authorization"])
        for url, code in (("https://evil.example/x", "HOST_NOT_ALLOWED"),
                          ("http://github.com/x", "HTTPS_REQUIRED")):
            self.refused(code, h.redirect_request, req, None, 302, "Found", {}, url)
        self.refused("REDIRECT_REFUSED", net.Redirects(HOSTS, 0).redirect_request, req, None,
                     302, "Found", {}, "https://github.com/c")

    def test_opener_ignores_system_proxies(self):
        old = os.environ.get("HTTPS_PROXY")
        os.environ["HTTPS_PROXY"] = "http://proxy.example:3128"
        try:
            op, default = net.build_opener(HOSTS), urllib.request.build_opener()
        finally:
            os.environ.pop("HTTPS_PROXY") if old is None else os.environ.update(HTTPS_PROXY=old)
        proxied = lambda o: [h.proxies for h in o.handlers  # noqa: E731
                             if isinstance(h, urllib.request.ProxyHandler)]
        self.assertEqual([], proxied(op))
        self.assertIn("proxy.example", str(proxied(default)))
        self.assertEqual(1, len([h for h in op.handlers if isinstance(h, net.Redirects)]))
