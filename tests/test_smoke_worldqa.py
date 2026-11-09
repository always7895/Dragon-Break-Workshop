import hashlib
import http.client
import io
import json
import os
import time
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_stability as stability
import modops_worldqa as wq


def frames(rows, tagged=True):
    """Frame rows with the CrashLoggerSSE v1.27.0 format (Analysis.cpp:545-558): index width,
    [P]/[S] tag, 12-digit address, module name right-aligned to the widest name."""
    width = max(len(name) for _tag, name, _off in rows)
    index = len(str(len(rows) - 1))
    out = []
    for i, (tag, name, offset) in enumerate(rows):
        label = f"[{i:>{index}}]" + (f"[{tag}]" if tagged else "")
        out.append(f"\t{label} 0x{0x7FF600000000 + i * 0x1111:012X} {name:>{width}}{offset}")
    return "\n".join(out)


PLUGINS = """PLUGINS:
\tLight: 1\tRegular: 3\tTotal: 4
\t[ 0]     Skyrim.esm
\t[ A]     Patch.esp
\t[ B]     Quest Mod.esp
\t[FE:  1] Light.esl
"""

REGISTERS = """REGISTERS:
\tRAX 0x7FF612345678     (TESObjectREFR*) "Guard" [0x0A001234] ("Patch.esp")
\t\tFormType: Reference (61)
\tRCX 0x0000000000001ABC (FormID 0x1ABC -> TESForm* 0x7FF600001ABC)
\tRDX 0x00007FF600002222 (TESObjectREFR*) "Nested"
\t\t\tFile: "Quest Mod.esp"
\t\t\tFormID: 0xFE001ABC
"""


def crash_log(call_stack, plugins=PLUGINS, registers=REGISTERS):
    return (f"CrashLoggerSSE v1.27.0\n"
            f"Unhandled exception \"EXCEPTION_ACCESS_VIOLATION\" at 0x7FF6A1B2C3D4 SkyrimSE.exe+0D2B8D8\n\n"
            f"SYSTEM SPECS:\n\tOS: Microsoft Windows 11\n\tCPU: Example\n\tDriver: Nvidia.dll+0000AA\n\n"
            f"{call_stack}\n\n{registers}\nSTACK:\n\t[RSP+0] 0x1 Plain\n\n"
            f"MODULES:\n\tSkyrimSE.exe 0x7FF600000000\n\tCool.dll     0x7FFB33330000\n\n{plugins}")


HYBRID = ("CALL STACK ([P]robable / [S]tack scan):\n" + frames([
    ("P", "SkyrimSE.exe", "+0D2B8D8"), ("P", "kernel32.dll", "+0012345"),
    ("S", "Cool.dll", "+0001234"), ("P", "Third.dll", "+000AAAA"), ("S", "Other.dll", "+0000010")]))
CRASH_LOG = crash_log(HYBRID)

# CrashHandler.cpp:1691-1693 then :289: the TIB could not be read.
TIB_FALLBACK = ("CALL STACK (HYBRID):\n\tFAILED TO READ TIB\nPROBABLE CALL STACK:\n" + frames([
    (None, "SkyrimSE.exe", "+0D2B8D8"), (None, "Cool.dll", "+0001234")], tagged=False))
SCAN_ONLY = ("RECONSTRUCTED CALL STACK (STACK SCAN):\n" + frames([
    (None, "SkyrimSE.exe", "+0D2B8D8"), (None, "Cool.dll", "+0001234")], tagged=False))


class WorldQaSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def make_mods(self):
        for mod, files in {"ModA": ["SKSE/Plugins/Cool.dll"],
                           "ModB": ["SKSE/Plugins/cool.dll", "Patch.esp"],
                           "ModC": ["SKSE/Plugins/Other.dll"],
                           "ModD": ["Light.esl"],
                           "ModF": ["optional/Third.dll"],      # not under SKSE/Plugins: never loaded
                           "ModE": ["SKSE/Plugins/Third.dll", "Quest Mod.esp", "Tool.exe"]}.items():
            for rel in files:
                path = self.mo2 / "mods" / mod / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x")
        # highest priority first; ModC is disabled
        modops.write_text(self.ctx.profile_dir / "modlist.txt",
                          "# header\n+ModA\n-ModC\n+ModB\n+ModD\n+ModF\n+ModE\n")


class ProfileIniSmoke(WorldQaSmoke):
    def test_override_applies_inside_and_restores_original_bytes(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        original = "[General]\r\nsLanguage=ENGLISH\r\n\r\n[Papyrus]\r\nbEnableLogging=0\r\n".encode()
        ini.write_bytes(original)
        with self.assertRaises(RuntimeError):
            with wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]):
                text = ini.read_text(encoding="utf-8")
                self.assertNotIn("sStartingConsoleCommand", text)
                self.assertIn("bEnableLogging = 1", text)
                self.assertIn("sLanguage=ENGLISH", text)
                raise RuntimeError("probe crashed")
        self.assertEqual(original, ini.read_bytes())
        self.assertEqual([], [p.name for p in ini.parent.glob("*.modops-worldqa*")])

    def test_absent_ini_is_removed_again(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        with wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]):
            self.assertTrue(ini.is_file())
        self.assertFalse(ini.exists())
        self.assertEqual([], [p.name for p in ini.parent.glob("*.modops-worldqa*")])

    def test_a_killed_run_is_repaired_by_the_next_restore(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        ini.write_bytes(b"[Papyrus]\nbEnableLogging=0\n")  # prefs is absent
        for name, settings in wq.ini_overrides().items():
            wq.ProfileIni(self.ctx.profile_dir / name, settings).__enter__()  # never __exit__: hard kill
        self.assertIn("bEnableLogging = 1", ini.read_text(encoding="utf-8"))
        self.assertTrue(prefs.is_file())
        self.assertEqual(["Skyrim.ini", "SkyrimPrefs.ini"], wq.restore_stale_overrides(self.ctx.profile_dir))
        self.assertEqual(b"[Papyrus]\nbEnableLogging=0\n", ini.read_bytes())
        self.assertFalse(prefs.exists())
        self.assertEqual([], wq.restore_stale_overrides(self.ctx.profile_dir))

    def test_entering_over_a_stale_override_keeps_the_true_original(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        ini.write_bytes(b"[Papyrus]\nbEnableLogging=0\n")
        wq.ProfileIni(ini, {("Papyrus", "bEnableLogging"): "1"}).__enter__()  # killed run
        with wq.ProfileIni(ini, {("General", "sLanguage"): "FRENCH"}):
            self.assertIn("bEnableLogging=0", ini.read_text(encoding="utf-8"))
        self.assertEqual(b"[Papyrus]\nbEnableLogging=0\n", ini.read_bytes())

    def test_a_failed_write_is_rolled_back_and_leaves_no_sidecar(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        original = b"[Papyrus]\nbEnableLogging=0\n"
        ini.write_bytes(original)
        real, failed = Path.write_bytes, []

        def truncating(path, data):
            if path.name == "Skyrim.ini" and not failed:
                failed.append(path)
                real(path, data[:5])  # a half-written ini
                raise OSError("disk full")
            return real(path, data)
        with mock.patch.object(Path, "write_bytes", truncating):
            with self.assertRaises(OSError) as raised:
                wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]).__enter__()
        self.assertNotIsInstance(raised.exception, wq.RestoreFailed)
        self.assertEqual(original, ini.read_bytes())
        self.assertEqual([], [p.name for p in ini.parent.glob("*.modops-worldqa*")])

    def test_a_failed_rollback_is_restore_failed_and_the_sidecar_survives_for_the_next_restore(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        original = b"[Papyrus]\nbEnableLogging=0\n"
        ini.write_bytes(original)
        real = Path.write_bytes

        def broken(path, data):
            if path.name == "Skyrim.ini":
                raise OSError("locked")
            return real(path, data)
        with mock.patch.object(Path, "write_bytes", broken):
            with self.assertRaises(wq.RestoreFailed):
                wq.ProfileIni(ini, wq.ini_overrides()["Skyrim.ini"]).__enter__()
        self.assertEqual(["Skyrim.ini"], wq.restore_stale_overrides(self.ctx.profile_dir))
        self.assertEqual(original, ini.read_bytes())


class ScenarioSmoke(unittest.TestCase):
    def test_the_ini_override_only_enables_papyrus_logging_and_never_sets_a_startup_command(self):
        self.assertEqual({("Papyrus", "bEnableLogging"): "1"}, wq.ini_overrides()["Skyrim.ini"])

    def test_qa_launch_stops_autosaves_and_never_redirects_the_save_path(self):
        overrides = wq.ini_overrides()
        prefs = overrides["SkyrimPrefs.ini"]
        self.assertEqual("0", prefs[("MAIN", "bSaveOnTravel")])
        self.assertEqual("0", prefs[("MAIN", "bSaveOnRest")])
        self.assertGreater(float(prefs[("SaveGame", "fAutosaveEveryXMins")]), 1000)
        self.assertFalse(any(k[1].casefold() == "slocalsavepath" for s in overrides.values() for k in s))


DLL_BYTES = b"MZ fake CocOnLoad.dll"
INI_TEXT = ("[Main]\n;coc location, eg Riverwood\nsCocLocation=\nbAutoExecute=0\nbAutoSetCocLocation=1\n"
            "sSetCocLocationConsoleCommand=SetCocOnLoadLocation to\n\n[LOG]\niMinLevel=1\n")
HEADER_OK = {"status": "HEADER_OK", "compatible": True, "reason": "valid runtime independence declaration",
             "address_library_independent": True, "signature_independent": False,
             "exact_runtime_match": False, "runtime_versions": ["0x01000000", "0x01000000"]}
COMMIT = "7b27b1c44659d5e67e94e733d0800eda02b6ac49"


class QaModSmoke(WorldQaSmoke):
    """The QA-only COC On Load mod: pinned download, modlist/plugins restore, write_profile and prune."""

    def setUp(self):
        super().setUp()
        self.genuine = {wq.COC_DLL: DLL_BYTES, wq.COC_INI: INI_TEXT.encode()}
        self.served = dict(self.genuine)
        self.urls = []
        self.pin()

        def urlopen(request, timeout=None):
            self.urls.append(request.full_url)
            return io.BytesIO(self.served[request.full_url.split("/Data/", 1)[1]])
        for patcher in (mock.patch.object(modops.urllib.request, "urlopen", urlopen),
                        mock.patch.object(stability, "parse_skse_version", return_value=dict(HEADER_OK))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def pin(self, **changes):
        block = {"repo": "Owner/Repo", "commit": COMMIT, "source": "https://example.invalid/",
                 "files": {rel: hashlib.sha256(data).hexdigest() for rel, data in self.genuine.items()}}
        block.update(changes)
        catalogue = {"schema": "modops.modlist-catalog.v1", "entries": []}
        catalogue["qa_tools"] = {wq.COC_TOOL: block}
        modops.write_json(self.base / "catalog.json", catalogue)

    @property
    def mod(self):
        return self.mo2 / "mods" / wq.COC_MOD

    def test_the_mod_is_built_from_the_pinned_commit_with_the_qa_settings_and_the_distributed_keys(self):
        info = wq.ensure_qa_mod(self.ctx)
        base = f"https://raw.githubusercontent.com/Owner/Repo/{COMMIT}/Data/"
        self.assertEqual([base + wq.COC_DLL, base + wq.COC_INI], sorted(self.urls))
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())
        ini = (self.mod / wq.COC_INI).read_text(encoding="utf-8")
        for line in ("sCocLocation = riverwood", "bAutoExecute = 1", "bAutoSetCocLocation = 0",
                     ";coc location, eg Riverwood", "sSetCocLocationConsoleCommand=SetCocOnLoadLocation to",
                     "[LOG]\niMinLevel=1"):
            self.assertIn(line, ini)
        self.assertEqual((wq.COC_MOD, COMMIT), (info["mod"], info["commit"]))
        self.assertEqual(("HEADER_OK", True), (info["header"]["status"], info["header"]["address_library_independent"]))

    def test_a_second_run_uses_the_cache_and_repairs_a_tampered_mod(self):
        wq.ensure_qa_mod(self.ctx)
        fetched = len(self.urls)
        (self.mod / wq.COC_DLL).write_bytes(b"tampered")
        (self.mod / wq.COC_INI).write_text("junk", encoding="utf-8")
        wq.ensure_qa_mod(self.ctx)
        self.assertEqual(fetched, len(self.urls))
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())
        self.assertIn("sCocLocation = riverwood", (self.mod / wq.COC_INI).read_text(encoding="utf-8"))

    def test_a_damaged_cache_entry_is_downloaded_again_not_trusted(self):
        wq.ensure_qa_mod(self.ctx)
        cached = next((self.mo2 / "modops" / "qa-tools").rglob("CocOnLoad.dll"))
        cached.write_bytes(b"damaged")
        (self.mod / wq.COC_DLL).unlink()
        wq.ensure_qa_mod(self.ctx)
        self.assertEqual(3, len(self.urls))
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())

    def test_a_hash_mismatch_refuses_and_installs_nothing(self):
        for rel in (wq.COC_DLL, wq.COC_INI):
            with self.subTest(file=rel):
                self.served[rel] = b"not what the catalogue pins"
                with self.assertRaises(wq.QaToolError) as raised:
                    wq.ensure_qa_mod(self.ctx)
                self.assertIn("SHA256 mismatch", str(raised.exception))
                self.assertFalse(self.mod.exists())
                cache = self.mo2 / "modops" / "qa-tools" / f"{wq.COC_TOOL}-{COMMIT[:12]}"
                self.assertFalse((cache / rel).exists())  # the mismatching file is never cached
                self.assertEqual([], list(cache.rglob("*.part")))
                self.served[rel] = self.genuine[rel]

    def test_a_truncated_or_failed_download_refuses_instead_of_escaping(self):
        for error in (http.client.IncompleteRead(b"ab", 10), http.client.BadStatusLine("x"),
                      ConnectionResetError("reset"), TimeoutError("timed out")):
            with self.subTest(error=type(error).__name__):
                response = mock.MagicMock()
                response.__enter__.return_value.read.side_effect = error
                with mock.patch.object(modops.urllib.request, "urlopen", return_value=response):
                    with self.assertRaises(wq.QaToolError) as raised:
                        wq.ensure_qa_mod(self.ctx)
                self.assertIn(type(error).__name__, str(raised.exception))
                self.assertFalse(self.mod.exists())

    def test_a_header_that_does_not_declare_this_runtime_refuses_before_installing(self):
        stability.parse_skse_version.return_value = {
            "status": "HEADER_BAD", "compatible": False, "reason": "declared runtimes exclude the installed runtime"}
        with self.assertRaises(wq.QaToolError) as raised:
            wq.ensure_qa_mod(self.ctx)
        self.assertIn("HEADER_BAD", str(raised.exception))
        self.assertFalse(self.mod.exists())

    def test_a_missing_or_malformed_catalogue_pin_refuses_without_any_download(self):
        good = {rel: hashlib.sha256(data).hexdigest() for rel, data in self.genuine.items()}
        for label, changes in (("short commit", {"commit": "7b27b1c4"}),
                               ("bad hash", {"files": {**good, wq.COC_DLL: "abc"}}),
                               ("missing file", {"files": {wq.COC_DLL: good[wq.COC_DLL]}}),
                               ("bad repo", {"repo": "../x"})):
            with self.subTest(label):
                self.pin(**changes)
                with self.assertRaises(wq.QaToolError):
                    wq.ensure_qa_mod(self.ctx)
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": []})
        with self.assertRaises(wq.QaToolError):
            wq.ensure_qa_mod(self.ctx)
        self.assertEqual([], self.urls)
        self.assertFalse(self.mod.exists())

    def test_the_qa_line_goes_first_after_the_header_and_replaces_a_leftover_line(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        qa = wq.COC_MOD
        for original, expected in (
                (f"# header\r\n+ModA\r\n-ModC\r\n", f"# header\r\n+{qa}\r\n+ModA\r\n-ModC\r\n"),
                (f"+ModA\n-{qa}\n+ModB\n", f"+{qa}\n+ModA\n+ModB\n"),
                ("# header", f"# header\n+{qa}\n"),
                (f"# header\n+{qa}\n+ModA\n", f"# header\n+{qa}\n+ModA\n")):
            with self.subTest(original=original):
                modlist.write_bytes(original.encode())
                with wq.QaModList(modlist):
                    self.assertEqual(expected, modlist.read_bytes().decode())
                self.assertEqual(original.encode(), modlist.read_bytes())

    def test_an_exception_restores_modlist_and_plugins_even_after_mo2_rewrote_them(self):
        profile = self.ctx.profile_dir
        originals = {"modlist.txt": b"# h\n+ModA\n", "plugins.txt": b"*A.esp\n"}
        for name, data in originals.items():
            (profile / name).write_bytes(data)
        with self.assertRaises(RuntimeError):
            with wq.ProfileFile(profile / "plugins.txt"), wq.QaModList(profile / "modlist.txt"):
                for name in originals:
                    (profile / name).write_bytes(b"MO2 rewrote this")
                raise RuntimeError("probe crashed")
        self.assertEqual(originals, {name: (profile / name).read_bytes() for name in originals})
        self.assertEqual([], [p.name for p in profile.glob("*.modops-worldqa*")])

    def test_a_killed_run_is_repaired_by_the_next_restore_for_modlist_and_plugins(self):
        profile = self.ctx.profile_dir
        originals = {"modlist.txt": b"# h\n+ModA\n", "plugins.txt": b"*A.esp\n"}
        for name, data in originals.items():
            (profile / name).write_bytes(data)
        wq.ProfileFile(profile / "plugins.txt").__enter__()  # never __exit__: hard kill
        wq.QaModList(profile / "modlist.txt").__enter__()
        self.assertIn(wq.COC_MOD, (profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual(["modlist.txt", "plugins.txt"], wq.restore_stale_overrides(profile))
        self.assertEqual(originals, {name: (profile / name).read_bytes() for name in originals})
        self.assertEqual([], wq.restore_stale_overrides(profile))

    def test_a_missing_modlist_is_refused_and_leaves_nothing_behind(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        with self.assertRaises(FileNotFoundError):
            wq.QaModList(modlist).__enter__()
        self.assertFalse(modlist.exists())
        self.assertEqual([], [p.name for p in self.ctx.profile_dir.glob("*.modops-worldqa*")])

    def test_write_profile_never_enables_the_qa_mod_even_when_its_folder_exists(self):
        wq.ensure_qa_mod(self.ctx)
        (self.mo2 / "mods" / "Base").mkdir()
        available, _plugins = modops.write_profile(self.ctx, [self.entry("Base")])
        self.assertEqual(["Base"], available)
        self.assertNotIn(wq.QA_MOD_PREFIX, (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8"))

    def test_prune_keeps_the_qa_mod_and_still_removes_other_unlisted_mods(self):
        wq.ensure_qa_mod(self.ctx)
        for name in ("Keep", "Stray"):
            (self.mo2 / "mods" / name).mkdir()
        with mock.patch("builtins.print"):
            report = modops.prune(self.ctx, [self.entry("Keep")], archives=False)
        self.assertEqual(["Stray"], report["mods"])
        self.assertTrue((self.mod / wq.COC_DLL).is_file())

    def test_the_log_shows_whether_this_launch_loaded_the_plugin(self):
        loaded = "plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly (handle 7)"
        init = "SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n"
        other = "plugin Other.dll (00000001 Other 00000001) loaded correctly (handle 1)\n"
        rejected = "plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) reported as incompatible during load 0 (handle 0)"
        log = self.ini / "SKSE" / "skse64.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        since = time.time() - 100
        cases = (("loaded", init + "checking plugin C:\\Data\\SKSE\\Plugins\\CocOnLoad.dll\n" + loaded + "\n", True),
                 ("absent", init + other, False),
                 ("rejected", init + rejected + "\n", False),
                 ("only the previous launch loaded it", init + loaded + "\n" + init + other, False))
        for label, text, expected in cases:
            with self.subTest(label):
                log.write_text(text, encoding="utf-8")
                result = wq.coc_plugin_evidence(self.ctx, since)
                self.assertEqual(expected, result["loaded"])
                self.assertEqual(loaded if expected else None, result["line"])
        log.write_text(init + rejected + "\n", encoding="utf-8")
        self.assertEqual([rejected], wq.coc_plugin_evidence(self.ctx, since)["rejected_lines"])
        log.write_text(init + loaded + "\n", encoding="utf-8")
        os.utime(log, (since - 50, since - 50))  # written before this launch
        self.assertFalse(wq.coc_plugin_evidence(self.ctx, since)["loaded"])
        log.unlink()
        self.assertFalse(wq.coc_plugin_evidence(self.ctx, since)["loaded"])


class GuardSmoke(unittest.TestCase):
    def sender(self, foreground):
        events, sleeps = [], []
        sender = wq.InputSender(4242, foreground_pid=lambda: foreground,
                                send_scan=lambda code, up: events.append(("key", code, up)),
                                send_mouse=lambda dx, dy: events.append(("mouse", dx, dy)),
                                sleep=sleeps.append)
        sender.sleeps = sleeps
        return sender, events

    def test_nothing_is_sent_while_another_window_is_foreground(self):
        sender, events = self.sender(foreground=999)
        for action in (lambda: sender.key("W"), lambda: sender.mouse(100, 0),
                       lambda: sender.chord(["W", "LShift"], 100)):
            with self.assertRaises(wq.ForegroundLost):
                action()
        self.assertEqual([], events)
        self.assertEqual(0, sender.sent)

    def test_nothing_is_sent_when_no_window_is_foreground(self):
        sender, events = self.sender(foreground=None)
        with self.assertRaises(wq.ForegroundLost):
            sender.key("W")
        self.assertEqual([], events)

    def test_walk_stops_without_input_when_skyrim_is_not_foreground(self):
        sender, events = self.sender(foreground=999)
        result = wq.walk_phase(sender, 30, lambda: False)
        self.assertTrue(result["refused"])
        self.assertEqual(0, result["actions"])
        self.assertEqual([], events)

    def test_the_walk_holds_only_w_and_never_a_modifier_key(self):
        sender, events = self.sender(foreground=4242)
        result = wq.walk_phase(sender, wq.WALK_SECONDS, lambda: False)
        self.assertEqual("DONE", result["status"])
        self.assertEqual({0x11}, {e[1] for e in events if e[0] == "key"})
        self.assertNotIn("sprint", [a["action"] for a in result["log"]])

    def test_key_press_is_followed_by_its_release_for_skyrim(self):
        sender, events = self.sender(foreground=4242)
        sender.key("W")
        self.assertEqual([("key", 0x11, False), ("key", 0x11, True)], events)

    def test_a_long_hold_is_sliced_and_released_as_soon_as_focus_is_lost(self):
        sender, events = self.sender(foreground=4242)
        focus = iter([4242, 4242, 4242, 999])  # press, slice 1, slice 2, then the owner's window
        sender._foreground_pid = lambda: next(focus)
        with self.assertRaises(wq.ForegroundLost):
            sender.chord(["W", "LShift"], 2500)
        self.assertEqual([("key", 0x11, False), ("key", 0x2A, False), ("key", 0x2A, True), ("key", 0x11, True)],
                         events)
        self.assertTrue(all(s <= wq.HOLD_SLICE_MS / 1000 for s in sender.sleeps))
        self.assertEqual(2, len(sender.sleeps))  # the slice that ended in the failed guard was the last

    def test_a_held_key_is_released_on_keyboard_interrupt(self):
        sender, events = self.sender(foreground=4242)
        sender._sleep = mock.Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            sender.key("W", 2500)
        self.assertEqual([("key", 0x11, False), ("key", 0x11, True)], events)

    def test_focus_lost_mid_chord_start_still_releases_the_pressed_key(self):
        sender, events = self.sender(foreground=4242)
        focus = iter([4242, 999])
        sender._foreground_pid = lambda: next(focus)
        with self.assertRaises(wq.ForegroundLost):
            sender.chord(["W", "LShift"], 100)
        self.assertEqual([("key", 0x11, False), ("key", 0x11, True)], events)

    def test_every_key_is_released_even_when_one_release_is_interrupted(self):
        sender, events = self.sender(foreground=4242)

        def send(code, up):
            if up and code == 0x2A:
                raise KeyboardInterrupt  # the first release (LShift) is interrupted
            events.append(("key", code, up))
        sender._send_scan = send
        with self.assertRaises(KeyboardInterrupt):
            sender.chord(["W", "LShift"], 100)
        self.assertEqual([("key", 0x11, False), ("key", 0x2A, False), ("key", 0x11, True)], events)

    def test_a_key_is_released_when_the_interrupt_lands_inside_its_own_send(self):
        sender, events = self.sender(foreground=4242)

        def send(code, up):
            events.append(("key", code, up))
            if not up:
                raise KeyboardInterrupt  # the key went down, the call never returned
        sender._send_scan = send
        with self.assertRaises(KeyboardInterrupt):
            sender.key("W")
        self.assertEqual([("key", 0x11, False), ("key", 0x11, True)], events)


class CrashMappingSmoke(WorldQaSmoke):
    def test_parse_reads_the_real_v1_27_0_call_stack_probable_frames_first(self):
        parsed = wq.parse_crash_log(CRASH_LOG)
        self.assertEqual(["SkyrimSE.exe", "kernel32.dll", "Third.dll", "Cool.dll", "Other.dll"],
                         parsed["stack_modules"])
        self.assertEqual({"SkyrimSE.exe": "P", "kernel32.dll": "P", "Cool.dll": "S", "Third.dll": "P",
                          "Other.dll": "S"}, parsed["stack_sources"])

    def test_parse_follows_the_tib_fallback_and_the_scan_only_section(self):
        for log in (crash_log(TIB_FALLBACK), crash_log(SCAN_ONLY)):
            parsed = wq.parse_crash_log(log)
            self.assertEqual(["SkyrimSE.exe", "Cool.dll"], parsed["stack_modules"])
        self.assertEqual("P", wq.parse_crash_log(crash_log(TIB_FALLBACK))["stack_sources"]["Cool.dll"])
        self.assertEqual("S", wq.parse_crash_log(crash_log(SCAN_ONLY))["stack_sources"]["Cool.dll"])

    def test_parse_lifts_header_form_ids_and_resolves_nested_ones_through_the_plugin_table(self):
        parsed = wq.parse_crash_log(CRASH_LOG)
        self.assertIn({"formid": "0A001234", "plugin": "Patch.esp"}, parsed["formids"])  # "[0x...] (\"x.esp\")"
        self.assertIn({"formid": "FE001ABC", "plugin": "Light.esl"}, parsed["formids"])  # light index 001
        self.assertIn({"formid": "00001ABC", "plugin": "Skyrim.esm"}, parsed["formids"])  # unpadded, 1-8 digits
        self.assertIn("Quest Mod.esp", parsed["plugins"])  # File: "..." field
        self.assertIn("Patch.esp", parsed["plugins"])

    def test_header_form_id_names_its_plugin_without_the_plugin_table(self):
        parsed = wq.parse_crash_log(crash_log(HYBRID, plugins=""))
        self.assertIn({"formid": "0A001234", "plugin": "Patch.esp"}, parsed["formids"])

    def test_system_specs_and_module_tables_never_leak_into_the_stack(self):
        parsed = wq.parse_crash_log(CRASH_LOG)
        self.assertNotIn("Nvidia.dll", parsed["stack_modules"])  # a SYSTEM SPECS row
        self.assertNotIn("Plain", parsed["stack_modules"])  # a STACK: row

    def test_probable_frame_outranks_an_earlier_stack_scan_frame(self):
        self.make_mods()
        mapping = wq.map_crash_to_mods(self.ctx, CRASH_LOG)
        self.assertEqual("ModE", mapping["probable_mod"])  # Third.dll [P]; Cool.dll [S] is only second
        self.assertEqual("dll:Third.dll", mapping["via"])
        self.assertEqual("P", mapping["stack_source"])
        self.assertEqual("ModA", mapping["modules"]["Cool.dll"])  # ModB ships cool.dll but ranks lower
        self.assertIsNone(mapping["modules"]["SkyrimSE.exe"])
        self.assertIsNone(mapping["modules"]["Other.dll"])  # only a disabled mod ships it
        self.assertEqual("ModB", mapping["plugins"]["Patch.esp"])
        self.assertEqual("ModD", mapping["plugins"]["Light.esl"])

    def test_a_stack_scan_only_culprit_is_marked_as_such(self):
        self.make_mods()
        mapping = wq.map_crash_to_mods(self.ctx, crash_log(SCAN_ONLY))
        self.assertEqual("ModA", mapping["probable_mod"])
        self.assertEqual("S", mapping["stack_source"])

    def test_dll_only_counts_under_skse_plugins(self):
        self.make_mods()
        index = wq.ModIndex(self.ctx)
        self.assertEqual("ModE", index.winner("Third.dll"))  # ModF's optional/Third.dll is higher but unloaded
        self.assertEqual("ModE", index.winner("Tool.exe"))
        self.assertEqual("ModE", index.winner("quest mod.ESP"))

    def test_overwrite_outranks_every_mod(self):
        self.make_mods()
        extra = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "Third.dll"
        extra.parent.mkdir(parents=True)
        extra.write_bytes(b"x")
        self.assertEqual("overwrite", wq.map_crash_to_mods(self.ctx, CRASH_LOG)["probable_mod"])

    def test_plugin_formid_names_the_mod_when_the_stack_has_no_mod_dll(self):
        self.make_mods()
        log = (CRASH_LOG.replace("Cool.dll", "ntdll.dll").replace("Third.dll", "ucrtbase.dll")
               .replace("Other.dll", "msvcp140.dll"))
        mapping = wq.map_crash_to_mods(self.ctx, log)
        self.assertEqual("ModB", mapping["probable_mod"])
        self.assertEqual("formid:0A001234:Patch.esp", mapping["via"])


class WorldSignalSmoke(WorldQaSmoke):
    STAMP = "[11/09/2026 - 01:00:00PM] "

    def append(self, text):
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as f:
            f.write(text.encode("utf-8"))

    def test_only_a_freezing_then_thawing_pair_written_after_launch_counts(self):
        watch = wq.SignalWatch(self.ctx, 0)
        self.assertFalse(watch.poll())  # no log yet
        self.append(self.STAMP + "Papyrus log opened (PC)\n")
        self.assertFalse(watch.poll())
        self.append(self.STAMP + "VM is freezing...\n")
        self.assertFalse(watch.poll())
        self.append(self.STAMP + "VM is thawing...\n")
        self.assertTrue(watch.poll())

    def test_thawing_before_freezing_does_not_count(self):
        watch = wq.SignalWatch(self.ctx, 0)
        self.append(self.STAMP + "VM is thawing...\n" + self.STAMP + "VM is freezing...\n")
        self.assertFalse(watch.poll())
        self.append(self.STAMP + "VM is thawing...\n")
        self.assertTrue(watch.poll())

    def test_a_line_split_across_polls_matches_once_it_is_complete_and_only_new_bytes_are_read(self):
        watch = wq.SignalWatch(self.ctx, 0)
        self.append(self.STAMP + "VM is freezing...\n" + self.STAMP + "VM is thaw")
        self.assertFalse(watch.poll())
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        self.assertEqual(log.stat().st_size, watch.offset)
        self.append("ing...\n")
        self.assertTrue(watch.poll())
        self.assertTrue(watch.poll())
        self.assertEqual(log.stat().st_size, watch.offset)
        self.assertEqual(["freezing", "thawing"], [e["marker"] for e in watch.events])

    def test_every_freezing_and_thawing_line_is_kept_as_calibration_evidence(self):
        watch = wq.SignalWatch(self.ctx, 0)
        self.append(self.STAMP + "VM is freezing...\n" + self.STAMP + "VM is thawing...\n"
                    + self.STAMP + "VM is freezing...\n" + self.STAMP + "VM is thawing...\n")
        watch.poll()
        evidence = watch.evidence()
        self.assertTrue(evidence["done"])
        self.assertEqual(4, len(evidence["events"]))
        self.assertEqual(self.STAMP.strip() + " VM is freezing...", evidence["events"][0]["line"])
        self.assertIn("t", evidence["events"][0])

    def test_a_rotated_log_starts_over(self):
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        watch = wq.SignalWatch(self.ctx, 0)
        self.append(self.STAMP + "VM is freezing...\n")
        self.assertFalse(watch.poll())
        log.write_text("x\n", encoding="utf-8")  # smaller than the bytes already read
        self.assertFalse(watch.poll())
        self.append(self.STAMP + "VM is thawing...\n")
        self.assertFalse(watch.poll())  # the freezing line belonged to the log that was rotated away

    def test_a_previous_launchs_log_never_matches(self):
        self.append("VM is freezing...\nVM is thawing...\n")
        log = self.ini / "Logs" / "Script" / "Papyrus.0.log"
        os.utime(log, (1000, 1000))
        self.assertFalse(wq.SignalWatch(self.ctx, 2000).poll())
        self.assertTrue(wq.SignalWatch(self.ctx, 500).poll())

    def test_each_event_carries_the_lines_own_papyrus_timestamp_as_seconds_since_launch(self):
        import datetime as dt
        launched = dt.datetime(2026, 11, 9, 13, 0, 0).timestamp() - 5
        self.append("[11/09/2026 - 01:00:00PM] VM is freezing...\n"
                    "[11/09/2026 - 01:00:42PM] VM is thawing...\n"
                    "VM is freezing...\n")
        os.utime(self.ini / "Logs" / "Script" / "Papyrus.0.log", (launched + 100, launched + 100))
        watch = wq.SignalWatch(self.ctx, launched)
        self.assertTrue(watch.poll())
        self.assertEqual([5.0, 47.0, None], [e["line_t"] for e in watch.events])


class AdvisorySmoke(unittest.TestCase):
    def test_unreachable_system_one_is_unverified(self):
        def down(*_a, **_k):
            raise RuntimeError("WeMM-JEV official BF16 CPU vision service unavailable")
        result = wq.advisory_review("shot.png", reviewer=down)
        self.assertEqual("SYSTEMONE_UNVERIFIED", result["label"])
        self.assertTrue(result["advisory_only"])

    def test_label_is_recorded_verbatim_and_never_becomes_pass(self):
        ok = wq.advisory_review("shot.png", reviewer=lambda *_a, **_k: {
            "status": "REVIEW_REQUIRED", "suggestion": "meets", "probabilities": {"meets": 0.9}})
        self.assertEqual("REVIEW_REQUIRED", ok["label"])
        self.assertTrue(ok["requires_human_approval"])
        forced = wq.advisory_review("shot.png", reviewer=lambda *_a, **_k: {"status": "PASS"})
        self.assertEqual("SYSTEMONE_UNVERIFIED", forced["label"])

    def test_advisory_is_off_unless_asked_for(self):
        import inspect
        self.assertFalse(inspect.signature(wq.live_world_probe).parameters["review"].default)


class ProbeFlowSmoke(WorldQaSmoke):
    """live_world_probe against a fake launcher: no game, no MO2, no real input."""

    def run_probe(self, *, pids, foreground=4242, signal=True, crash=None, dialog=None, calibrated=False,
                  loaded=True, forbid_win32=False, dump_files=None, stop=None, walk_hook=None, coc=None,
                  qa_error=None, stale=False, mo2_busy=False, coc_failure=None):
        calls = {"scan": [], "mouse": []}
        profile = self.ctx.profile_dir
        for name, data in (("modlist.txt", b"# header\n+ModA\n-ModC\n"), ("plugins.txt", b"*A.esp\n")):
            if not (profile / name).exists():
                (profile / name).write_bytes(data)
        self.original_lists = {name: (profile / name).read_bytes() for name in wq.PROFILE_LISTS}
        if stale:  # a killed run left its enable line and the sidecars behind
            wq.ProfileFile(profile / "plugins.txt").__enter__()
            wq.QaModList(profile / "modlist.txt").__enter__()
        self.launch_lists = {}
        popen = mock.Mock()
        popen.return_value.poll.return_value = 0
        self.launches, self.watches, self.polls_at_data_loaded = [], [], []
        self.minidump = mock.Mock(return_value={"path": "skyrim.dmp"})
        launched = {"yes": False}

        class FakeWatch:
            def __init__(self_inner, _ctx, _since):
                self_inner.done = False
                self_inner.polls = 0
                self.watches.append(self_inner)

            def poll(self_inner):
                self_inner.polls += 1
                self_inner.done = signal
                return self_inner.done

            def evidence(self_inner):
                return {"done": self_inner.done, "events": []}

        def skyrim_pids(**_k):
            if not launched["yes"]:
                return set()
            return pids()

        def start(*_a, **_k):
            launched["yes"] = True
            self.launches.append(1)
            self.launch_lists = {name: (profile / name).read_bytes() for name in wq.PROFILE_LISTS}
            return popen.return_value

        def latest_crash(_ctx, after=None):
            return crash if after is not None else None
        patches = [
            mock.patch.object(wq.subprocess, "Popen", side_effect=start),
            mock.patch.object(wq.time, "sleep", lambda _s: None),
            mock.patch.object(modops, "skyrim_running", lambda: launched["yes"]),
            mock.patch.object(stability, "skyrim_pids", skyrim_pids),
            mock.patch.object(stability, "latest_crash", latest_crash),
            mock.patch.object(stability, "_data_loaded", side_effect=lambda *a, **k: (
                self.polls_at_data_loaded.append(self.watches[0].polls if self.watches else None) or loaded)),
            mock.patch.object(stability, "MENU_TIMEOUT", 0.05),
            mock.patch.object(stability, "skyrim_dll_dialog", return_value=dialog),
            mock.patch.object(stability, "_dialog_dlls", return_value=["Bad.dll"]),
            mock.patch.object(stability, "_foreground_skyrim",
                              side_effect=AssertionError("Skyrim must never be activated")),
            mock.patch.object(stability, "_send_thread_dump_hotkey",
                              side_effect=AssertionError("no unguarded hotkey")),
            mock.patch.object(stability, "_stall_evidence",
                              side_effect=AssertionError("the stall evidence is built in the module")),
            mock.patch.object(stability, "_process_cpu_seconds", return_value=1.5),
            mock.patch.object(stability, "_write_minidump", self.minidump),
            mock.patch.object(stability, "_thread_dump_files", side_effect=dump_files, return_value=set()),
            mock.patch.object(stability, "stop_owned_skyrim", stop or mock.Mock()),
            mock.patch.object(stability, "MENU_SETTLE", 0),
            mock.patch.object(wq, "WORLD_SETTLE", 0),
            mock.patch.object(wq, "WORLD_TIMEOUT", 0.05),
            mock.patch.object(wq, "DUMP_WAIT", 0.05),
            mock.patch.object(wq, "WORLD_SIGNAL_CALIBRATED", calibrated),
            mock.patch.object(wq, "SignalWatch", FakeWatch),
            mock.patch.object(wq, "_foreground_pid", return_value=foreground),
            mock.patch.object(wq, "ensure_qa_mod", side_effect=qa_error,
                              return_value={"mod": wq.COC_MOD, "commit": COMMIT, "header": dict(HEADER_OK)}),
            mock.patch.object(wq, "coc_plugin_evidence", return_value=coc or {
                "loaded": True, "line": "plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly "
                "(handle 7)", "rejected_lines": [], "log": "skse64.log"}),
            mock.patch.object(wq, "coc_log_tail", return_value=["tail line"]),
            mock.patch.object(wq, "mo2_running", return_value=mo2_busy),
            mock.patch.object(wq, "coc_command_failure", return_value=coc_failure),
            mock.patch.object(wq, "_send_scan", lambda *a: calls["scan"].append(a)),
            mock.patch.object(wq, "_send_mouse", lambda *a: calls["mouse"].append(a)),
        ]
        if forbid_win32:
            patches.append(mock.patch.object(wq.ctypes, "WinDLL", create=True,
                                             side_effect=AssertionError("no Win32 call on this path")))
        if walk_hook:
            real_walk = wq.walk_phase

            def walk(*a, **k):
                out = real_walk(*a, **k)
                walk_hook()
                return out
            patches.append(mock.patch.object(wq, "walk_phase", walk))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        result = wq.live_world_probe(self.ctx, walk_seconds=7, idle_seconds=0, screenshots=False)
        return result, calls

    def assert_inis_restored(self):
        for name in wq.PROFILE_INIS:
            self.assertFalse((self.ctx.profile_dir / name).exists())
        self.assertEqual([], [p.name for p in self.ctx.profile_dir.glob("*.modops-worldqa*")])
        self.assertEqual(self.original_lists,
                         {name: (self.ctx.profile_dir / name).read_bytes() for name in wq.PROFILE_LISTS})

    def test_reaching_the_signal_is_only_unverified_until_the_signal_is_calibrated(self):
        result, calls = self.run_probe(pids=lambda: {4242})
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("WORLD_UNCALIBRATED", result["reason"])
        self.assertFalse(result["verified"])
        self.assertFalse(result["crashed"])
        self.assertTrue(result["process_alive"])
        self.assertEqual("world", result["stage"])
        self.assertEqual("riverwood", result["cell"])
        self.assertGreater(result["walk"]["actions"], 0)
        self.assertGreaterEqual(result["walk"]["seconds"], 7)
        self.assertTrue(calls["scan"] and calls["mouse"])
        self.assertTrue(result["evidence"]["data_loaded"])
        self.assertTrue(result["evidence"]["coc_on_load"]["loaded"])
        self.assertEqual(["tail line"], result["evidence"]["coc_on_load"]["log_tail"])
        labels = {s["label"] for s in result["evidence"]["calibration"]["samples"]}
        self.assertTrue({"menu", "signal", "final"} <= labels)
        self.assertEqual([True], [f["skyrim"] for f in result["evidence"]["foreground"]])
        timeline = [e["event"] for e in result["evidence"]["timeline"]]
        self.assertEqual(["skyrim_started", "data_loaded", "coc_plugin_loaded", "menu_settled", "world_signal",
                          "walk_start", "walk_end", "idle_end"], timeline)
        self.assertIn("launched_at", result["evidence"])
        self.assertEqual({"done": True, "events": []}, result["evidence"]["papyrus"])
        self.assertEqual("forward", result["walk"]["log"][0]["action"])
        self.assertEqual("DONE", result["walk"]["status"])
        self.assert_inis_restored()

    def test_calibrated_signal_and_a_surviving_walk_pass(self):
        result, _calls = self.run_probe(pids=lambda: {4242}, calibrated=True)
        self.assertEqual(("PASS", "ALIVE"), (result["status"], result["reason"]))
        self.assertTrue(result["verified"])

    def test_no_signal_is_a_timeout_not_a_crash_and_sends_no_input(self):
        result, calls = self.run_probe(pids=lambda: {4242}, signal=False, calibrated=True)
        self.assertEqual(("UNVERIFIED", "WORLD_TIMEOUT"), (result["status"], result["reason"]))
        self.assertFalse(result["crashed"])
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.assert_inis_restored()

    def test_not_foreground_still_waits_for_the_world_and_only_skips_the_walk(self):
        result, calls = self.run_probe(pids=lambda: {4242}, foreground=999, calibrated=True)
        self.assertEqual(("UNVERIFIED", "NOT_FOREGROUND"), (result["status"], result["reason"]))
        self.assertFalse(result["crashed"])
        self.assertFalse(result["verified"])
        self.assertTrue(result["process_alive"])
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.assertEqual("world_signal" in result["evidence"], True)
        self.assertEqual(("NOT_FOREGROUND", True, 0), (result["walk"]["status"], result["walk"]["refused"],
                                                       result["walk"]["actions"]))
        self.assertEqual([False], [f["skyrim"] for f in result["evidence"]["foreground"]])
        self.assert_inis_restored()

    def test_not_foreground_without_the_world_signal_is_still_a_world_timeout(self):
        result, calls = self.run_probe(pids=lambda: {4242}, foreground=999, signal=False, calibrated=True)
        self.assertEqual(("UNVERIFIED", "WORLD_TIMEOUT"), (result["status"], result["reason"]))
        self.assertEqual({"scan": [], "mouse": []}, calls)

    def test_a_crash_while_not_foreground_is_still_a_crash(self):
        alive = {"yes": True}
        result, calls = self.run_probe(pids=lambda: {4242} if alive["yes"] else set(), foreground=999,
                                       walk_hook=lambda: alive.update(yes=False))
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (result["status"], result["reason"]))
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.assert_inis_restored()

    def test_a_process_exit_is_a_crash_that_names_the_probable_mod(self):
        self.make_mods()
        log = self.ini / "SKSE" / "crash-2026-11-09.log"
        log.parent.mkdir(parents=True)
        log.write_text(CRASH_LOG, encoding="utf-8")
        crash = {"log": str(log), "mtime": 1.0, "suspects": {}}
        seen = iter([{4242}])  # visible once at launch, gone at the first health check
        result, _calls = self.run_probe(pids=lambda: next(seen, set()), crash=crash)
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (result["status"], result["reason"]))
        self.assertTrue(result["crashed"])
        self.assertEqual("ModE", result["crash"]["mapping"]["probable_mod"])
        self.assert_inis_restored()

    def test_a_dll_dialog_is_a_crash(self):
        result, _calls = self.run_probe(pids=lambda: {4242}, dialog="Skyrim - missing DLL")
        self.assertEqual(("CRASH", "DLL_DIALOG"), (result["status"], result["reason"]))
        self.assertEqual(["Bad.dll"], result["dlls"])

    def test_a_tasklist_timeout_is_a_driver_failure_not_a_traceback(self):
        calls = iter([{4242}])  # the launch sees the new PID, the first health check times out

        def pids():
            try:
                return next(calls)
            except StopIteration:
                raise subprocess.TimeoutExpired("tasklist", 15)
        result, _calls = self.run_probe(pids=pids)
        self.assertEqual(("UNVERIFIED", "QA_DRIVER_UNVERIFIED"), (result["status"], result["reason"]))
        self.assertFalse(result["crashed"])
        self.assert_inis_restored()

    def test_a_main_menu_stall_never_activates_skyrim_nor_touches_win32_when_it_is_not_foreground(self):
        for foreground in (999, None):
            with self.subTest(foreground=foreground):
                result, calls = self.run_probe(pids=lambda: {4242}, loaded=False, foreground=foreground,
                                               forbid_win32=True)
                stall = result["stall"]
                self.assertEqual(("UNVERIFIED", "MAIN_MENU_TIMEOUT"), (result["status"], result["reason"]))
                self.assertFalse(stall["thread_dump_sent"])
                self.assertIn("thread dump hotkey skipped", stall["thread_dump_skipped"])
                self.assertEqual({"scan": [], "mouse": []}, calls)
                self.assertEqual({"4242": 0.0}, stall["cpu_seconds_in_10s"])
                self.minidump.assert_called_once_with(self.ctx, 4242)
                self.assertEqual({"path": "skyrim.dmp"}, stall["minidump"])
                self.assert_inis_restored()

    def test_a_main_menu_stall_sends_the_thread_dump_chord_only_through_the_guarded_sender(self):
        result, calls = self.run_probe(pids=lambda: {4242}, loaded=False, forbid_win32=True)
        stall = result["stall"]
        self.assertTrue(stall["thread_dump_sent"])
        self.assertEqual([(0x1D, False), (0x2A, False), (0x58, False), (0x58, True), (0x2A, True),
                          (0x1D, True)], calls["scan"])  # Ctrl, Shift, F12 down; released in reverse
        self.assertIn("no new Crash Logger thread dump", stall["errors"][0])
        self.minidump.assert_called_once()

    def test_a_new_thread_dump_replaces_the_minidump(self):
        dump = self.base / "threaddump-1.log"
        seen = []

        def files(_ctx):
            seen.append(1)
            if len(seen) == 1:
                return set()
            dump.write_text("dump", encoding="utf-8")
            os.utime(dump, (9e9, 9e9))
            return {dump}
        result, _calls = self.run_probe(pids=lambda: {4242}, loaded=False, dump_files=files)
        self.assertEqual([str(dump)], result["stall"]["thread_dumps"])
        self.assertIsNone(result["stall"]["minidump"])
        self.minidump.assert_not_called()

    def test_a_failed_override_write_is_reported_and_nothing_is_launched(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        original = b"[Papyrus]\nbEnableLogging=0\n"
        ini.write_bytes(original)
        patch = mock.patch.object(wq.ProfileIni, "__enter__", side_effect=OSError("disk full"))
        patch.start()
        self.addCleanup(patch.stop)
        result, calls = self.run_probe(pids=lambda: {4242})
        self.assertEqual(("UNVERIFIED", "QA_DRIVER_UNVERIFIED", "setup"),
                         (result["status"], result["reason"], result["stage"]))
        self.assertIn("disk full", result["error"])
        self.assertEqual([], self.launches)
        self.assertEqual(original, ini.read_bytes())

    def test_a_failed_restore_propagates_instead_of_being_reported_as_a_result(self):
        patch = mock.patch.object(wq.ProfileIni, "__enter__", side_effect=wq.RestoreFailed("locked"))
        patch.start()
        self.addCleanup(patch.stop)
        with self.assertRaises(wq.RestoreFailed):
            self.run_probe(pids=lambda: {4242})
        self.assertEqual([], self.launches)

    def test_a_timeout_while_stopping_skyrim_keeps_the_result_and_the_restore(self):
        stop = mock.Mock(side_effect=subprocess.TimeoutExpired("taskkill", 20))
        result, _calls = self.run_probe(pids=lambda: {4242}, stop=stop)
        self.assertEqual("WORLD_UNCALIBRATED", result["reason"])
        self.assertIn("TimeoutExpired", result["evidence"]["cleanup_error"])
        self.assert_inis_restored()

    def test_the_papyrus_watch_exists_and_is_polled_before_the_main_menu_is_declared_loaded(self):
        result, _calls = self.run_probe(pids=lambda: {4242})
        self.assertEqual(1, len(self.watches))
        self.assertEqual(1, self.polls_at_data_loaded[0])
        timeline = [e["event"] for e in result["evidence"]["timeline"]]
        self.assertLess(timeline.index("skyrim_started"), timeline.index("data_loaded"))
        self.assertIn("launched_at", result["evidence"])
        self.assertRegex(result["evidence"]["launched_at_local"], r"[+-]\d\d:\d\d$")

    def test_the_qa_mod_is_enabled_for_the_launch_only_and_both_lists_come_back_byte_for_byte(self):
        self.run_probe(pids=lambda: {4242})
        self.assertEqual(f"# header\n+{wq.COC_MOD}\n+ModA\n-ModC\n".encode(), self.launch_lists["modlist.txt"])
        self.assertEqual(self.original_lists["plugins.txt"], self.launch_lists["plugins.txt"])
        self.assert_inis_restored()

    def test_an_exception_in_the_probe_still_restores_modlist_and_plugins(self):
        def boom():
            raise RuntimeError("probe bug")
        with self.assertRaises(RuntimeError):
            self.run_probe(pids=lambda: {4242}, walk_hook=boom)
        self.assert_inis_restored()

    def test_a_stale_qa_modlist_from_a_killed_run_is_repaired_before_this_launch(self):
        self.run_probe(pids=lambda: {4242}, stale=True)
        self.assertEqual(f"# header\n+{wq.COC_MOD}\n+ModA\n-ModC\n".encode(), self.launch_lists["modlist.txt"])
        self.assert_inis_restored()

    def test_a_plugin_missing_from_skse64_log_is_unverified_and_nothing_is_walked(self):
        rejected = ("plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) reported as incompatible during load 0 "
                    "(handle 0)")
        coc = {"loaded": False, "line": None, "rejected_lines": [rejected], "log": "skse64.log"}
        result, calls = self.run_probe(pids=lambda: {4242}, coc=coc)
        self.assertEqual(("UNVERIFIED", "COC_PLUGIN_NOT_LOADED"), (result["status"], result["reason"]))
        self.assertFalse(result["crashed"])
        self.assertTrue(result["process_alive"])
        self.assertEqual("loading", result["stage"])
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.assertEqual([rejected], result["evidence"]["coc_on_load"]["rejected_lines"])
        self.assertEqual(["skyrim_started", "data_loaded"], [e["event"] for e in result["evidence"]["timeline"]])
        self.assertNotIn("world_signal", result["evidence"])
        self.assert_inis_restored()

    def test_a_refused_qa_tool_launches_nothing_and_leaves_the_profile_untouched(self):
        error = wq.QaToolError("SKSE/Plugins/CocOnLoad.dll: SHA256 mismatch")
        result, _calls = self.run_probe(pids=lambda: {4242}, qa_error=error)
        self.assertEqual(("UNVERIFIED", "QA_TOOL_REFUSED", "setup"),
                         (result["status"], result["reason"], result["stage"]))
        self.assertIn("SHA256 mismatch", result["error"])
        self.assertEqual([], self.launches)
        self.assert_inis_restored()

    def test_a_crash_in_the_qa_plugin_names_the_qa_mod(self):
        plugin = self.mo2 / "mods" / wq.COC_MOD / wq.COC_DLL
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"x")
        log = self.ini / "SKSE" / "crash-qa.log"
        log.parent.mkdir(parents=True)
        log.write_text(crash_log("CALL STACK ([P]robable / [S]tack scan):\n" + frames([
            ("P", "SkyrimSE.exe", "+0D2B8D8"), ("P", "CocOnLoad.dll", "+0001234")])), encoding="utf-8")
        crash = {"log": str(log), "mtime": 1.0, "suspects": {}}
        seen = iter([{4242}])
        result, _calls = self.run_probe(pids=lambda: next(seen, set()), crash=crash)
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (result["status"], result["reason"]))
        self.assertEqual(wq.COC_MOD, result["crash"]["mapping"]["probable_mod"])
        self.assert_inis_restored()

    def test_a_running_mo2_ends_the_run_before_any_profile_file_is_touched(self):
        result, calls = self.run_probe(pids=lambda: {4242}, stale=True, mo2_busy=True)
        self.assertEqual(("UNVERIFIED", "MO2_ALREADY_RUNNING", "setup"),
                         (result["status"], result["reason"], result["stage"]))
        self.assertFalse(result["verified"] or result["crashed"])
        self.assertEqual([], self.launches)
        self.assertEqual({"scan": [], "mouse": []}, calls)
        # the killed run's lines and sidecars are exactly as they were: not even the stale restore ran
        self.assertIn(f"+{wq.COC_MOD}\n".encode(), (self.ctx.profile_dir / "modlist.txt").read_bytes())
        self.assertEqual(["modlist.txt.modops-worldqa", "plugins.txt.modops-worldqa"],
                         sorted(p.name for p in self.ctx.profile_dir.glob("*.modops-worldqa*")))

    def test_a_failed_mo2_process_check_is_a_driver_failure_that_touches_nothing(self):
        with mock.patch.object(wq.subprocess, "run", side_effect=subprocess.TimeoutExpired("tasklist", 15)), \
             mock.patch.object(wq.os, "name", "nt"):
            with self.assertRaises(subprocess.TimeoutExpired):
                wq.mo2_running()
        with mock.patch.object(wq, "mo2_running", side_effect=subprocess.TimeoutExpired("tasklist", 15)):
            result = wq.live_world_probe(self.ctx, screenshots=False)
        self.assertEqual(("UNVERIFIED", "QA_DRIVER_UNVERIFIED", "setup"),
                         (result["status"], result["reason"], result["stage"]))
        self.assertEqual([], list(self.ctx.profile_dir.glob("*.modops-worldqa*")))

    def test_mo2_running_reads_the_tasklist_image_name_without_a_console_window(self):
        for out, expected in (("ModOrganizer.exe   4242 Console   1   50,000 K\n", True),
                              ("INFO: No tasks are running which match the specified criteria.\n", False)):
            with mock.patch.object(wq.subprocess, "run", return_value=mock.Mock(stdout=out)) as run, \
                 mock.patch.object(wq.os, "name", "nt"):
                self.assertEqual(expected, wq.mo2_running())
            self.assertEqual(["tasklist", "/FI", "IMAGENAME eq ModOrganizer.exe", "/NH"], run.call_args.args[0])
            self.assertEqual(getattr(subprocess, "CREATE_NO_WINDOW", 0), run.call_args.kwargs["creationflags"])

    def test_a_plugin_that_could_not_deliver_its_command_ends_early_with_its_own_reason(self):
        line = "[2026-11-09 10:00:00] [error] console menu not found"
        result, calls = self.run_probe(pids=lambda: {4242}, signal=False, coc_failure=line)
        self.assertEqual(("UNVERIFIED", "COC_COMMAND_NOT_DELIVERED", "world"),
                         (result["status"], result["reason"], result["stage"]))
        self.assertTrue(result["process_alive"])
        self.assertEqual(line, result["evidence"]["coc_on_load"]["failure_line"])
        self.assertEqual(["tail line"], result["evidence"]["coc_on_load"]["log_tail"])
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.assertNotIn("world_signal", result["evidence"])
        self.assert_inis_restored()

    def test_a_world_signal_outranks_a_logged_command_failure(self):
        result, _calls = self.run_probe(pids=lambda: {4242}, signal=True, coc_failure="empty command")
        self.assertEqual("WORLD_UNCALIBRATED", result["reason"])

    def test_the_coc_log_failure_scan_reads_only_this_launchs_log(self):
        log = self.ini / "SKSE" / "CocOnLoad.log"
        log.parent.mkdir(parents=True)
        log.write_text("[info] started\n[error] msgQueue not found\n[error] empty command\n", encoding="utf-8")
        mtime = log.stat().st_mtime
        self.assertEqual("[error] msgQueue not found", wq.coc_command_failure(self.ctx, mtime - 1))
        self.assertIsNone(wq.coc_command_failure(self.ctx, mtime + 5))  # an older launch's log
        log.write_text("[info] command sent\n", encoding="utf-8")
        self.assertIsNone(wq.coc_command_failure(self.ctx, 0))
        log.unlink()
        self.assertIsNone(wq.coc_command_failure(self.ctx, 0))


class StallEvidenceSmoke(WorldQaSmoke):
    def run_stall(self, foreground):
        """stall_evidence with a sender whose foreground answers come from `foreground` (then the last)."""
        scans, answers = [], list(foreground)
        sender = wq.InputSender(4242, foreground_pid=lambda: answers.pop(0) if len(answers) > 1 else answers[0],
                                send_scan=lambda code, up: scans.append((code, up)), send_mouse=lambda *a: None,
                                sleep=lambda _s: None)
        minidump = mock.Mock(return_value={"path": "skyrim.dmp"})
        with mock.patch.object(wq.time, "sleep", lambda _s: None), \
             mock.patch.object(wq, "DUMP_WAIT", 0.05), \
             mock.patch.object(stability, "_process_cpu_seconds", return_value=1.0), \
             mock.patch.object(stability, "_thread_dump_files", return_value=set()), \
             mock.patch.object(stability, "_write_minidump", minidump), \
             mock.patch.object(stability, "_recent_skse_logs", return_value=[]):
            return wq.stall_evidence(self.ctx, stability, 4242, 0, sender=sender), scans, minidump

    def test_a_chord_interrupted_after_a_key_down_is_flagged_and_still_waits_for_the_dump(self):
        # guard, Ctrl down (guard ok), Shift: focus lost -> Ctrl is down and released again
        stall, scans, _minidump = self.run_stall([4242, 4242, 999])
        self.assertEqual([(0x1D, False), (0x1D, True)], scans)
        self.assertFalse(stall["thread_dump_sent"])
        self.assertTrue(stall["thread_dump_interrupted"])
        self.assertIn("thread dump hotkey interrupted", stall["thread_dump_skipped"])
        self.assertIn("no new Crash Logger thread dump", stall["errors"][0])  # it waited

    def test_a_chord_refused_before_any_key_down_is_skipped_and_does_not_wait(self):
        stall, scans, minidump = self.run_stall([999])
        self.assertEqual([], scans)
        self.assertFalse(stall["thread_dump_interrupted"])
        self.assertIn("thread dump hotkey skipped", stall["thread_dump_skipped"])
        self.assertEqual([], stall["errors"])
        minidump.assert_called_once()


class WorldQaSmokeRun(WorldQaSmoke):
    def test_one_launch_backs_up_saves_first_and_writes_the_report(self):
        launches = []

        def probe(_ctx, **kwargs):
            launches.append(kwargs)
            return {"reason": "WORLD_UNCALIBRATED", "status": "UNVERIFIED", "evidence": {"x": 1}}
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(modops, "backup_saves") as backup:
            result = wq.world_qa(self.ctx, review=False)
        self.assertEqual([{"review": False}], launches)
        self.assertEqual(1, backup.call_count)
        self.assertEqual("coc_on_load: WORLD_UNCALIBRATED", wq.attempt_chain(result))
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual("WORLD_UNCALIBRATED", saved["reason"])
        self.assertEqual({"x": 1}, saved["attempts"][0]["evidence"])
        self.assertEqual(["modops-world.json"], [p.name for p in self.ctx.profile_dir.glob("modops-world*.json")])

    def test_a_world_timeout_a_missing_plugin_or_a_crash_is_never_relaunched(self):
        for reason, status in (("WORLD_TIMEOUT", "UNVERIFIED"), ("COC_PLUGIN_NOT_LOADED", "UNVERIFIED"),
                               ("NOT_FOREGROUND", "UNVERIFIED"), ("NEW_CRASH_LOG", "CRASH")):
            launches = []

            def probe(_ctx, **_k):
                launches.append(1)
                return {"reason": reason, "status": status, "evidence": {}}
            with mock.patch.object(wq, "live_world_probe", probe), \
                 mock.patch.object(modops, "backup_saves"):
                result = wq.world_qa(self.ctx)
            self.assertEqual([1], launches, reason)
            self.assertEqual(status, result["status"])

    def test_crash_message_names_error_dialog_dlls_and_marks_stack_scan_culprits(self):
        tail = "; see modops-world.json and modops-worldqa/"
        self.assertEqual("in-world QA crashed (DLL_DIALOG); error dialog names A.dll, B.dll; "
                         "probable mod: unknown" + tail,
                         wq.crash_message({"reason": "DLL_DIALOG", "dlls": ["A.dll", "B.dll"], "crash": None}))
        mapped = lambda source: {"reason": "NEW_CRASH_LOG", "crash": {"mapping": {
            "probable_mod": "Dynamic String Distributor", "stack_source": source}}}
        self.assertEqual("in-world QA crashed (NEW_CRASH_LOG); probable mod: Dynamic String Distributor"
                         " (stack-scan frame)" + tail, wq.crash_message(mapped("S")))
        self.assertEqual("in-world QA crashed (NEW_CRASH_LOG); probable mod: Dynamic String Distributor"
                         + tail, wq.crash_message(mapped("P")))

    def test_every_profile_writing_command_restores_a_stale_override_first_but_a_dry_run_writes_nothing(self):
        import argparse
        ini = self.ctx.profile_dir / "Skyrim.ini"
        modlist = self.ctx.profile_dir / "modlist.txt"
        modops.write_json(self.ctx.profile_dir / ".modops-minimal-profile.json",
                          {"schema": "modops.minimal-profile.v1", "profile": self.ctx.profile})
        original, modlist_original = b"[Papyrus]\nbEnableLogging=0\n", b"# h\n+ModA\n"
        seen, lists = [], []

        def record(*_a, **_k):
            seen.append(ini.read_bytes())
            lists.append(modlist.read_bytes())
            return {"status": "PASS"}
        for command, dry, restored in (("tune", True, False), ("tune", False, True), ("soak", False, True),
                                       ("capacity", False, True), ("skse-scan", False, True),
                                       ("loot", False, True)):
            ini.write_bytes(original)
            modlist.write_bytes(modlist_original)
            wq.ProfileIni(ini, {("Papyrus", "bEnableLogging"): "1"}).__enter__()  # killed run
            wq.QaModList(modlist).__enter__()
            args = argparse.Namespace(**vars(self.args), command=command, fps=None, vrr=None, minutes=1,
                                      qa_save=None, fix=True, no_provision=True)
            args.dry_run = dry
            seen.clear()
            lists.clear()
            with mock.patch.object(stability, {"loot": "loot_sort"}.get(command, command.replace("-", "_")), record), \
                 mock.patch("builtins.print"):
                modops.run_scale_command(args)
            self.assertEqual([restored], [seen[0] == original], (command, dry))
            self.assertEqual([restored], [lists[0] == modlist_original], (command, dry))
            self.assertEqual(1, len(seen))
            wq.restore_stale_overrides(self.ctx.profile_dir)

    def make_runs(self, *names):
        for name in names:
            (self.ctx.profile_dir / "modops-worldqa" / name).mkdir(parents=True)
            (self.ctx.profile_dir / "modops-worldqa" / name / "arrival.png").write_bytes(b"x")

    def test_only_the_newest_keep_backups_run_folders_survive_a_world_qa(self):
        names = [f"20261101-00000{i}" for i in range(6)]
        self.make_runs(*names)
        (self.ctx.profile_dir / "modops-worldqa" / "notes").mkdir()  # not a run folder: left alone
        with mock.patch.object(wq, "live_world_probe",
                               return_value={"reason": "WORLD_UNCALIBRATED", "status": "UNVERIFIED", "evidence": {}}), \
             mock.patch.object(modops, "backup_saves"):
            wq.world_qa(self.ctx)
        left = sorted(p.name for p in (self.ctx.profile_dir / "modops-worldqa").iterdir())
        self.assertEqual(sorted(names[-modops.KEEP_BACKUPS:] + ["notes"]), left)

    def test_an_aborted_world_qa_still_writes_the_report_then_re_raises(self):
        def probe(_ctx, **_k):
            raise wq.RestoreFailed("locked ini")
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(modops, "backup_saves"):
            with self.assertRaises(wq.RestoreFailed):
                wq.world_qa(self.ctx)
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual("RestoreFailed: locked ini", saved["aborted"])
        self.assertEqual([], saved["attempts"])

    def test_a_failed_save_backup_aborts_with_a_report_and_launches_nothing(self):
        probe = mock.Mock()
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(modops, "backup_saves", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                wq.world_qa(self.ctx)
        probe.assert_not_called()
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual(("OSError: disk full", []), (saved["aborted"], saved["attempts"]))

    def test_restore_deletes_the_override_sidecars_of_every_ini_it_writes_so_the_snapshot_wins(self):
        ini = self.ini / "Skyrim.ini"
        ini.write_bytes(b"[General]\nsLanguage=ENGLISH\n")
        snap = modops.snapshot(self.ctx, include_profile=False)
        ini.write_bytes(b"[Papyrus]\nbEnableLogging=1\n")  # a killed in-world run's override and its sidecars
        for suffix in (wq.BACKUP_SUFFIX, wq.ABSENT_SUFFIX, wq.BACKUP_SUFFIX + ".tmp"):
            (self.ini / f"Skyrim.ini{suffix}").write_bytes(b"[Papyrus]\nbEnableLogging=0\n")
        modops.restore(snap)
        self.assertEqual(b"[General]\nsLanguage=ENGLISH\n", ini.read_bytes())
        self.assertEqual([], [p.name for p in self.ini.glob("*.modops-worldqa*")])
        self.assertEqual([], wq.restore_stale_overrides(self.ini))  # nothing left to "repair" over the snapshot


if __name__ == "__main__":
    unittest.main()
