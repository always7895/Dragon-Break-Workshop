import base64
import contextlib
import copy
import datetime as dt
import hashlib
import http.client
import io
import json
import os
import struct
import threading
import time
import subprocess
import tempfile
import zipfile
import zlib
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_skylink as skylink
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
    def test_qa_ini_overrides_enable_logging_disable_tutorials_without_startup_command(self):
        self.assertEqual({("Papyrus", "bEnableLogging"): "1", ("Interface", "bShowTutorials"): "0"},
                         wq.ini_overrides()["Skyrim.ini"])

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
    """VERIFY-only local DLL/source pin, owned modlist restore, and prune."""

    def setUp(self):
        super().setUp()
        self.source = self.base / "ModOpsQACoc.cpp"
        self.built = self.base / "ModOpsQACoc.dll"
        self.source.write_bytes(b"synthetic pinned plugin source")
        self.built.write_bytes(DLL_BYTES)
        self.pin()
        for patcher in (mock.patch.object(wq, "QA_COC_SOURCE", self.source),
                        mock.patch.object(wq, "QA_COC_BUILT_DLL", self.built),
                        mock.patch.object(stability, "parse_skse_version", return_value=dict(HEADER_OK))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def pin(self, **changes):
        block = {"upstream_commit": wq.QA_COC_UPSTREAM_COMMIT,
                 "commonlib_commit": wq.QA_COC_COMMONLIB_COMMIT,
                 "dll_sha256": hashlib.sha256(DLL_BYTES).hexdigest(),
                 "source_sha256": hashlib.sha256(self.source.read_bytes()).hexdigest()}
        block.update(changes)
        catalogue = {"schema": "modops.modlist-catalog.v1", "entries": []}
        catalogue["qa_tools"] = {wq.COC_TOOL: block}
        modops.write_json(self.base / "catalog.json", catalogue)

    @property
    def mod(self):
        return self.mo2 / "mods" / wq.COC_MOD

    def test_the_mod_is_installed_from_pinned_local_source_and_dll(self):
        info = wq.ensure_qa_mod(self.ctx)
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())
        self.assertEqual([wq.COC_DLL], [str(x.relative_to(self.mod)).replace("\\", "/")
                                        for x in self.mod.rglob("*") if x.is_file()])
        self.assertEqual((wq.COC_MOD, COMMIT), (info["mod"], info["commit"]))
        self.assertEqual(("HEADER_OK", True), (info["header"]["status"], info["header"]["address_library_independent"]))

    def test_a_second_run_repairs_a_tampered_owned_mod(self):
        wq.ensure_qa_mod(self.ctx)
        (self.mod / wq.COC_DLL).write_bytes(b"tampered")
        wq.ensure_qa_mod(self.ctx)
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())

    def test_a_missing_local_build_refuses_before_installing(self):
        self.built.unlink()
        with self.assertRaisesRegex(wq.QaToolError, "missing"):
            wq.ensure_qa_mod(self.ctx)
        self.assertFalse(self.mod.exists())

    def test_a_hash_mismatch_refuses_and_installs_nothing(self):
        for path in (self.source, self.built):
            with self.subTest(path=path):
                genuine = path.read_bytes()
                path.write_bytes(b"not what the catalogue pins")
                with self.assertRaisesRegex(wq.QaToolError, "SHA256 mismatch"):
                    wq.ensure_qa_mod(self.ctx)
                self.assertFalse(self.mod.exists())
                path.write_bytes(genuine)

    def test_a_verify_install_never_downloads_or_uses_network(self):
        with mock.patch.object(modops, "download_verified",
                               side_effect=AssertionError("network prohibited")):
            wq.ensure_qa_mod(self.ctx)
        self.assertEqual(DLL_BYTES, (self.mod / wq.COC_DLL).read_bytes())

    def test_owned_qa_mod_refuses_unpinned_extra_files(self):
        wq.ensure_qa_mod(self.ctx)
        extra = self.mod / "SKSE" / "Plugins" / "extra.dll"
        extra.write_bytes(b"rogue")
        with self.assertRaisesRegex(wq.QaToolError, "unexpected file"):
            wq.ensure_qa_mod(self.ctx)

    def test_a_header_that_does_not_declare_this_runtime_refuses_before_installing(self):
        stability.parse_skse_version.return_value = {
            "status": "HEADER_BAD", "compatible": False, "reason": "declared runtimes exclude the installed runtime"}
        with self.assertRaises(wq.QaToolError) as raised:
            wq.ensure_qa_mod(self.ctx)
        self.assertIn("HEADER_BAD", str(raised.exception))
        self.assertFalse(self.mod.exists())

    def test_a_missing_or_malformed_catalogue_pin_refuses_without_any_install(self):
        for label, changes in (("wrong source commit", {"upstream_commit": "7b27b1c4"}),
                               ("wrong CommonLib", {"commonlib_commit": "wrong"}),
                               ("bad DLL hash", {"dll_sha256": "abc"}),
                               ("bad source hash", {"source_sha256": None})):
            with self.subTest(label=label):
                self.pin(**changes)
                with self.assertRaises(wq.QaToolError):
                    wq.ensure_qa_mod(self.ctx)
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": []})
        with self.assertRaises(wq.QaToolError):
            wq.ensure_qa_mod(self.ctx)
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
        loaded = "plugin ModOpsQACoc.dll (00000001 ModOpsQACoc 01000010) loaded correctly (handle 7)"
        init = "SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n"
        other = "plugin Other.dll (00000001 Other 00000001) loaded correctly (handle 1)\n"
        rejected = "plugin ModOpsQACoc.dll (00000001 ModOpsQACoc 01000010) reported as incompatible during load 0 (handle 0)"
        log = self.ini / "SKSE" / "skse64.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        since = time.time() - 100
        cases = (("loaded", init + "checking plugin C:\\Data\\SKSE\\Plugins\\ModOpsQACoc.dll\n" + loaded + "\n", True),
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

    def popup_sender(self, popups):
        """Skyrim (4242) in front except for `popups` windows of other programs, each in front
        for 3 foreground reads; events record what was sent and which PID was in front."""
        state = {"reads": 0, "popups": list(popups)}
        events = []
        def foreground():
            state["reads"] += 1
            if state["popups"] and state["reads"] % 40 == 0:
                state["popup_left"] = 3
                state["popup_pid"] = state["popups"].pop(0)
            if state.get("popup_left"):
                state["popup_left"] -= 1
                return state["popup_pid"]
            return 4242
        sender = wq.InputSender(4242, foreground_pid=foreground,
                                send_scan=lambda code, up: events.append(("key", code, up, state.get("popup_left"))),
                                send_mouse=lambda dx, dy: events.append(("mouse", dx, dy, state.get("popup_left"))),
                                sleep=lambda s: None)
        return sender, events

    def test_a_brief_popup_pauses_the_walk_and_it_goes_on_when_skyrim_is_back(self):
        sender, events = self.popup_sender([555])
        result = wq.walk_phase(sender, wq.WALK_SECONDS, lambda: False)
        self.assertEqual("DONE", result["status"])
        self.assertFalse(result["refused"])
        self.assertEqual(1, len(result["interruptions"]))
        self.assertEqual(555, result["interruptions"][0]["thief_pid"])
        # every key down was sent while Skyrim was in front
        self.assertFalse([e for e in events if e[0] == "key" and e[2] is False and e[3]])

    def test_more_popups_than_allowed_end_the_walk_as_not_foreground(self):
        sender, _ = self.popup_sender([555] * (wq.WALK_MAX_INTERRUPTIONS + 1))
        result = wq.walk_phase(sender, max(20.0, wq.WALK_SECONDS), lambda: False)
        self.assertEqual("NOT_FOREGROUND", result["status"])
        self.assertEqual(wq.WALK_MAX_INTERRUPTIONS, len(result["interruptions"]))

    def test_a_health_failure_during_a_pause_fails_the_walk(self):
        sender, _ = self.popup_sender([555])
        # the guard counts each refusal: the process "exits" once the popup took the foreground
        result = wq.walk_phase(sender, wq.WALK_SECONDS,
                               lambda: "PROCESS_EXIT" if sender.refused else False)
        self.assertEqual("FAILED", result["status"])
        self.assertEqual("PROCESS_EXIT", result["failure"])
        self.assertEqual([], result["interruptions"])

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
    def test_message_box_requires_exact_native_event(self):
        for lines in ([], ["event=QA_MENU_OPEN_EVENT"], ["menu_blocked=true"],
                      ["event=QA_MESSAGE_BOX_OPEN_EVENT_OTHER"]):
            with self.subTest(lines=lines), mock.patch.object(wq, "_coc_log_lines", return_value=lines):
                self.assertIsNone(wq.message_box_menu_evidence(self.ctx, 1))

    def test_message_box_open_close_and_reopen_events(self):
        opened = "event=QA_MESSAGE_BOX_OPEN_EVENT tid=4"
        closed = "event=QA_MESSAGE_BOX_CLOSE_EVENT tid=4"
        for lines, expected in (([opened], True), ([opened, closed], False),
                                ([closed, opened], True)):
            with self.subTest(lines=lines), mock.patch.object(wq, "_coc_log_lines", return_value=lines):
                value = wq.message_box_menu_evidence(self.ctx, 1)
                self.assertEqual(expected, bool(value))
                if expected:
                    self.assertEqual(opened, value["line"])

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


def dist(options, choice, p):
    """A probability distribution over `options` with `p` on `choice`."""
    rest = (1 - p) / (len(options) - 1)
    return {o: (p if o == choice else rest) for o in options}


def wait_for(condition, timeout=10):
    end = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("timed out waiting for the advisor worker")
        threading.Event().wait(0.005)


class FakeSystemOne:
    """Stands in for studio.systemone.SystemOneClient: state() and evaluate() only."""
    SCREENS = tuple(wq.ADVISOR_QUESTIONS["screen"]["criteria"])
    ACTIONS = tuple(wq.ADVISOR_QUESTIONS["action"]["criteria"])

    def __init__(self, *, status="ready", script=None, gate=None, outcome="answers", **answer):
        self.status, self.gate, self.outcome = status, gate, outcome
        self.defaults = {"screen": "in_world", "screen_p": 0.9, "action": "none", "action_p": 0.9,
                         "render_defect": 0.1, "error_text": 0.1, **answer}
        self.script = list(script or [])
        self.calls = []
        self.started = threading.Event()

    def state(self):
        return self.status

    def evaluate(self, state, questions, images=None):
        self.calls.append({"state": state, "questions": questions, "images": images})
        self.started.set()
        if self.gate:
            self.gate.wait(10)
        if self.outcome == "none":
            return None
        if self.outcome == "raise":
            raise RuntimeError("boom")
        a = {**self.defaults, **(self.script.pop(0) if self.script else {})}
        return {"screen": {"type": "choice", "choice": a["screen"],
                           "probabilities": dist(self.SCREENS, a["screen"], a["screen_p"])},
                "render_defect": {"type": "noul", "noul": a["render_defect"]},
                "error_text": {"type": "noul", "noul": a["error_text"]},
                "action": {"type": "choice", "choice": a["action"],
                           "probabilities": dist(self.ACTIONS, a["action"], a["action_p"])}}


class LiveAdvisorSmoke(unittest.TestCase):
    def advisor(self, client, **kw):
        adv = wq.LiveAdvisor(client, **kw)
        adv.start()
        self.addCleanup(adv.join, 5)
        self.addCleanup(adv.stop)
        return adv

    def judge(self, adv, n=1, path="a.png", **state):
        """Submit one frame and wait until it has been judged (call number `n`)."""
        self.assertTrue(adv.submit(path, {"stage": "walk", "seconds_since_launch": 1.0,
                                          "controller_signal": "menu_settled", "walk_action": None, **state}))
        wait_for(lambda: adv.completed >= n)

    def test_every_call_records_the_questions_state_answers_and_latency(self):
        ticks = iter([0.0, 0.5, 1.0, 3.0]).__next__
        client = FakeSystemOne(script=[{"screen": "loading_screen", "render_defect": 0.25}, {}])
        adv = self.advisor(client, clock=ticks)
        self.judge(adv, 1, "one.png", stage="main_menu_wait", seconds_since_launch=7.5)
        self.judge(adv, 2, "two.png")
        adv.stop()
        adv.join(5)
        evidence = adv.evidence()
        first = evidence["calls"][0]
        self.assertEqual((7.5, "main_menu_wait", "menu_settled", "one.png", 0.5),
                         (first["t"], first["stage"], first["controller_signal"], first["screenshot"],
                          first["latency_s"]))
        self.assertEqual("loading_screen", first["answers"]["screen"]["choice"])
        self.assertAlmostEqual(0.9, first["answers"]["screen"]["probabilities"]["loading_screen"], 4)
        self.assertEqual(0.25, first["answers"]["render_defect"])
        self.assertEqual("none", first["answers"]["action"]["choice"])
        self.assertIsNone(first["action_taken"])
        summary = evidence["summary"]
        self.assertEqual((2, 0, 1.25, 2.0, 0), (summary["calls"], summary["unverified"],
                                                  summary["median_latency_s"], summary["max_latency_s"],
                                                  summary["actions_taken"]))
        asked = client.calls[0]
        self.assertEqual(["one.png"], asked["images"])
        self.assertEqual({"screen": "choice", "render_defect": "noul", "error_text": "noul", "action": "choice"},
                         {k: v["type"] for k, v in asked["questions"].items()})
        self.assertEqual({"main_menu", "loading_screen", "in_world", "message_box", "console_open",
                          "black_or_frozen", "other_window"}, set(asked["questions"]["screen"]["criteria"]))
        self.assertEqual({"none", "wait", wq.ENTER_ACTION}, set(asked["questions"]["action"]["criteria"]))

    def test_only_the_newest_waiting_frame_is_judged_and_older_ones_are_dropped(self):
        gate = threading.Event()
        client = FakeSystemOne(gate=gate)
        adv = self.advisor(client)
        adv.submit("f1.png", {"stage": "walk"})
        wait_for(client.started.is_set)  # f1 is in flight; the next frames queue behind it
        for name in ("f2.png", "f3.png", "f4.png"):
            adv.submit(name, {"stage": "walk"})
        gate.set()
        wait_for(lambda: adv.completed >= 2)
        adv.stop()
        adv.join(5)
        self.assertEqual([["f1.png"], ["f4.png"]], [c["images"] for c in client.calls])
        self.assertEqual(2, adv.evidence()["summary"]["frames_dropped"])

    def test_calls_are_capped_per_run(self):
        client = FakeSystemOne()
        with mock.patch.object(wq, "ADVISOR_MAX_CALLS", 4):
            adv = self.advisor(client)
            accepted = 0
            for i in range(10):
                if adv.submit(f"{i}.png", {"stage": "walk"}):
                    accepted += 1
                    wait_for(lambda: adv.completed >= accepted)
            self.assertFalse(adv.accepting())
        self.assertEqual((4, 4), (accepted, len(client.calls)))
        self.assertEqual(4, adv.evidence()["summary"]["calls"])

    def test_a_service_that_is_not_ready_ends_the_advisor_with_one_unverified_record(self):
        for status in ("down", "busy"):
            with self.subTest(status=status):
                client = FakeSystemOne(status=status)
                adv = self.advisor(client)
                adv.join(5)
                self.assertFalse(adv.submit("a.png", {"stage": "walk"}))
                self.assertFalse(adv.running)
                evidence = adv.evidence()
                self.assertEqual([{"label": "SYSTEMONE_UNVERIFIED", "reason": f"System One is {status}"}],
                                 evidence["calls"])
                summary = evidence["summary"]
                self.assertEqual((False, 0, 0, []), (summary["available"], summary["calls"],
                                                     summary["unverified"], summary["flagged"]))
                self.assertEqual([], client.calls)

    def test_a_client_that_cannot_be_built_is_the_same_as_a_service_that_is_down(self):
        with mock.patch.object(wq, "_studio_client", side_effect=ImportError("no studio")):
            adv = self.advisor(None)
            adv.join(5)
        self.assertEqual("ImportError: no studio", adv.evidence()["calls"][0]["reason"])

    def test_an_unverifiable_answer_is_recorded_per_call_and_never_asks_for_input(self):
        for outcome in ("none", "raise"):
            with self.subTest(outcome=outcome):
                adv = self.advisor(FakeSystemOne(outcome=outcome))
                self.judge(adv)
                self.assertIsNone(adv.claim_enter())
                evidence = adv.evidence()
                self.assertEqual("SYSTEMONE_UNVERIFIED", evidence["calls"][0]["label"])
                self.assertIsNone(evidence["calls"][0]["answers"])
                self.assertEqual((1, 1), (evidence["summary"]["calls"], evidence["summary"]["unverified"]))

    def test_a_malformed_answer_is_unverified(self):
        client = FakeSystemOne()
        client.evaluate = lambda state, questions, images=None: {"screen": {"choice": "in_world"}}
        adv = self.advisor(client)
        self.judge(adv)
        self.assertEqual("SYSTEMONE_UNVERIFIED", adv.evidence()["calls"][0]["label"])

    def test_enter_is_offered_only_when_all_four_conditions_hold(self):
        enter = {"screen": "message_box", "screen_p": 0.9, "action": wq.ENTER_ACTION, "action_p": 0.9}
        cases = (("all hold", {}, True),
                 ("exactly the threshold", {"screen_p": 0.8, "action_p": 0.8}, True),
                 ("action below 0.80", {"action_p": 0.79}, False),
                 ("screen below 0.80", {"screen_p": 0.79}, False),
                 ("action is wait", {"action": "wait"}, False),
                 ("action is none", {"action": "none"}, False),
                 ("screen is in_world", {"screen": "in_world"}, False),
                 ("screen is console_open", {"screen": "console_open"}, False))
        for label, change, offered in cases:
            with self.subTest(label):
                adv = self.advisor(FakeSystemOne(**{**enter, **change}))
                self.judge(adv)
                self.assertEqual(offered, adv.claim_enter() is not None)

    def test_at_most_three_enter_taps_are_ever_offered(self):
        adv = self.advisor(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION))
        for n in range(1, 6):
            self.judge(adv, n)
            record = adv.claim_enter()
            if n <= 3:
                self.assertIsNotNone(record, n)
                adv.confirm_action(record, "ENTER_SENT")
            else:
                self.assertIsNone(record, n)
        self.assertEqual(3, adv.evidence()["summary"]["actions_taken"])

    def test_a_refused_tap_does_not_use_up_the_cap_and_a_claim_is_handed_out_once(self):
        adv = self.advisor(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION))
        self.judge(adv)
        record = adv.claim_enter()
        self.assertIsNone(adv.claim_enter())
        adv.confirm_action(record, "REFUSED_NOT_FOREGROUND")
        evidence = adv.evidence()
        self.assertEqual((0, "REFUSED_NOT_FOREGROUND"), (evidence["summary"]["actions_taken"],
                                                         evidence["calls"][0]["action_taken"]))

    def test_a_newer_frame_without_a_message_box_cancels_the_offer(self):
        client = FakeSystemOne(script=[{"screen": "message_box", "action": wq.ENTER_ACTION}, {}])
        adv = self.advisor(client)
        self.judge(adv, 1)
        self.judge(adv, 2)
        self.assertIsNone(adv.claim_enter())

    def test_a_stale_judgement_is_not_acted_on(self):
        adv = self.advisor(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION))
        self.judge(adv)
        with mock.patch.object(wq, "ADVISOR_ACT_MAX_AGE", -1):
            self.assertIsNone(adv.claim_enter())
        self.assertEqual("STALE_NOT_SENT", adv.evidence()["calls"][0]["action_taken"])

    def test_after_stop_nothing_is_offered_and_after_evidence_nothing_is_taken(self):
        adv = self.advisor(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION))
        self.judge(adv)
        adv.stop()
        self.assertIsNone(adv.claim_enter())
        self.assertFalse(adv.submit("late.png", {"stage": "idle"}))
        adv.join(5)
        adv.evidence()
        self.assertFalse(adv.accepting())
        self.assertFalse(adv.running)

    def test_a_call_that_ends_after_stop_is_kept_but_never_offers_input(self):
        gate = threading.Event()
        client = FakeSystemOne(gate=gate, screen="message_box", action=wq.ENTER_ACTION)
        adv = self.advisor(client)
        adv.submit("a.png", {"stage": "walk"})
        wait_for(client.started.is_set)
        adv.stop()
        gate.set()
        adv.join(5)
        self.assertEqual(1, adv.completed)
        self.assertIsNone(adv.claim_enter())

    def test_a_frame_from_a_stage_outside_the_enter_stages_is_judged_but_never_offers_enter(self):
        adv = self.advisor(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION))
        self.judge(adv, stage="world_wait")
        self.assertIsNone(adv.claim_enter())
        self.assertEqual("message_box", adv.evidence()["calls"][0]["answers"]["screen"]["choice"])

    def test_a_waiting_frame_blocks_capture_and_a_dropped_scratch_frame_is_deleted(self):
        gate = threading.Event()
        client = FakeSystemOne(gate=gate)
        adv = self.advisor(client)
        with tempfile.TemporaryDirectory() as tmp:
            files = {name: Path(tmp) / name for name in ("f1.png", "f2.png", "f3.png", "report.png")}
            for path in files.values():
                path.write_bytes(b"png")
            adv.submit(files["f1.png"], {"stage": "walk"}, scratch=True)
            wait_for(client.started.is_set)  # f1 is in flight and nothing waits: a frame may be taken
            self.assertTrue(adv.wants_frame())
            adv.submit(files["f2.png"], {"stage": "walk"}, scratch=True)
            self.assertFalse(adv.wants_frame())  # f2 waits
            adv.submit(files["f3.png"], {"stage": "walk"}, scratch=True)  # drops f2
            adv.submit(files["report.png"], {"stage": "walk"})  # drops f3; a report screenshot is kept
            gate.set()
            wait_for(lambda: adv.completed >= 2)
            self.assertEqual([str(files["f1.png"]), str(files["report.png"])],
                             [c["images"][0] for c in client.calls])
            self.assertEqual([False, False, True, True],
                             [p.exists() for p in (files["f2.png"], files["f3.png"], files["report.png"],
                                                   files["f1.png"])])
            self.assertEqual(2, adv.evidence()["summary"]["frames_dropped"])

    def test_a_judgement_that_finishes_after_the_limit_from_submission_is_not_acted_on(self):
        gate = threading.Event()  # the frame waits in the worker longer than the limit
        client = FakeSystemOne(gate=gate, screen="message_box", action=wq.ENTER_ACTION)
        with mock.patch.object(wq, "ADVISOR_ACT_MAX_AGE", 0.05):
            adv = self.advisor(client)
            adv.submit("slow.png", {"stage": "walk"})
            wait_for(client.started.is_set)
            time.sleep(0.1)
            gate.set()
            wait_for(lambda: adv.completed >= 1)
            self.assertIsNone(adv.claim_enter())
        self.assertEqual("STALE_NOT_SENT", adv.evidence()["calls"][0]["action_taken"])

    def test_a_scratch_frame_refused_after_stop_is_deleted_and_a_report_shot_is_kept(self):
        adv = self.advisor(FakeSystemOne())
        adv.stop()
        with tempfile.TemporaryDirectory() as tmp:
            scratch, report = Path(tmp) / "scratch.png", Path(tmp) / "report.png"
            scratch.write_bytes(b"png")
            report.write_bytes(b"png")
            self.assertFalse(adv.submit(scratch, {"stage": "walk"}, scratch=True))
            self.assertFalse(adv.submit(report, {"stage": "walk"}))
            self.assertEqual((False, True), (scratch.exists(), report.exists()))

    def test_a_call_still_running_at_the_join_timeout_is_recorded_unverified_and_never_completes_late(self):
        gate = threading.Event()
        client = FakeSystemOne(gate=gate, screen="message_box", action=wq.ENTER_ACTION)
        adv = wq.LiveAdvisor(client)
        adv.start()
        adv.submit("hung.png", {"stage": "walk", "seconds_since_launch": 4.0})
        wait_for(client.started.is_set)
        adv.stop()
        adv.join(0.05)
        evidence = adv.evidence()
        gate.set()  # the late answer arrives after the seal: it is dropped, not recorded
        adv.join(5)
        self.assertEqual(1, adv.completed)  # only the sealed record: the late answer after the seal is dropped
        call = evidence["calls"][0]
        self.assertEqual(("SYSTEMONE_UNVERIFIED", "no answer before the join timeout", "hung.png", 4.0),
                         (call["label"], call["reason"], call["screenshot"], call["t"]))
        self.assertGreater(call["latency_s"], 0)
        self.assertEqual((1, 1, True), (evidence["summary"]["calls"], evidence["summary"]["unverified"],
                                        evidence["summary"]["worker_still_running"]))

    def test_a_tap_interrupted_after_its_key_down_counts_toward_the_cap(self):
        adv = self.advisor(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION))
        for n in range(1, 4):
            self.judge(adv, n)
            record = adv.claim_enter()
            self.assertIsNotNone(record, n)
            adv.confirm_action(record, "ENTER_INTERRUPTED")
        self.judge(adv, 4)
        self.assertIsNone(adv.claim_enter())
        self.assertEqual(3, adv.evidence()["summary"]["actions_taken"])

    def test_a_frame_that_could_not_be_captured_is_counted_by_its_reason(self):
        adv = self.advisor(FakeSystemOne())
        adv.frame_failed("SCREENSHOT_TOO_LARGE")
        adv.frame_failed("SCREENSHOT_TOO_LARGE")
        self.assertEqual({"SCREENSHOT_TOO_LARGE": 2}, adv.evidence()["summary"]["frame_failures"])

    def test_an_advisor_that_never_started_is_reported_unavailable(self):
        evidence = wq.LiveAdvisor(FakeSystemOne()).evidence()
        self.assertEqual((False, 0), (evidence["summary"]["available"], evidence["summary"]["calls"]))

    def test_flagged_calls_need_a_defect_or_error_value_or_an_unexpected_screen_while_in_world(self):
        script = [{"render_defect": 0.6},
                  {"error_text": 0.59},
                  {"screen": "message_box"},
                  {"screen": "black_or_frozen"},
                  {"screen": "other_window"},
                  {"screen": "console_open"},
                  {"error_text": 0.7}]
        signals = ["menu_settled", "world_signal", "menu_settled", "world_signal", "walk_start", "walk_end",
                   "data_loaded"]
        adv = self.advisor(FakeSystemOne(script=script))
        for n, signal in enumerate(signals, 1):
            self.judge(adv, n, f"{n}.png", controller_signal=signal)
        flagged = {f["index"]: f["reasons"] for f in adv.evidence()["summary"]["flagged"]}
        self.assertEqual({0: ["render_defect"], 3: ["screen:black_or_frozen"], 4: ["screen:other_window"],
                          6: ["error_text"]}, flagged)


class CaptureFramesSmoke(unittest.TestCase):
    """capture_window's advisor size path (decimation, size limit, blank frame), with the Win32 calls faked."""

    def capture(self, rgb, width, height, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "frame.png"
        with mock.patch.object(wq.os, "name", "nt"), mock.patch.object(wq, "_thread_dpi_aware"), \
             mock.patch.object(wq, "_skyrim_hwnd", return_value=1), \
             mock.patch.object(wq, "_print_window", return_value=(width, height, rgb)):
            return wq.capture_window(4242, path, **kw), path

    def test_decimation_keeps_every_step_th_pixel_of_each_kept_row(self):
        rgb = bytes(v for y in range(2) for x in range(4) for v in (x, y, 9))
        self.assertEqual((2, 1, bytes((0, 0, 9, 2, 0, 9))), wq._decimate(4, 2, rgb, 2))

    def test_an_odd_width_and_height_round_up_to_the_kept_pixels(self):
        out_w, out_h, data = wq._decimate(5, 4, bytes(5 * 4 * 3), 2)
        self.assertEqual((2, 2, 12), (out_w, out_h, len(data)))

    def test_a_frame_wider_than_the_limit_is_decimated_before_it_is_written(self):
        rgb = bytes(v for y in range(2) for x in range(4) for v in (x, y, 9))
        out, path = self.capture(rgb, 4, 2, max_width=2)
        data = path.read_bytes()
        self.assertEqual(str(path), out["path"])
        self.assertEqual([2, 1], out["size"])
        self.assertEqual([16, 9], out["image"]["grid_size"])
        self.assertEqual(2304, out["image"]["sample_count"])
        self.assertGreater(out["image"]["spread_luma"], 0)
        self.assertEqual((2, 1), (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")))

    def test_a_png_over_the_byte_limit_is_refused_and_no_file_is_written(self):
        rgb = bytes(v for y in range(2) for x in range(4) for v in (x, y, 9))
        out, path = self.capture(rgb, 4, 2, max_bytes=10)
        self.assertEqual("SCREENSHOT_TOO_LARGE", out["error"])
        self.assertFalse(path.exists())

    def test_a_single_colour_frame_is_reported_blank_and_not_written(self):
        out, path = self.capture(bytes([7]) * 12, 2, 2)
        self.assertEqual({"error": "SCREENSHOT_BLANK"}, out)
        self.assertFalse(path.exists())


class AdvisorWiringSmoke(WorldQaSmoke):
    def catalogue(self, **extra):
        modops.write_json(self.base / "catalog.json",
                          {"schema": "modops.modlist-catalog.v1", "entries": [], **extra})

    @staticmethod
    def args_for(**flags):
        import argparse
        return argparse.Namespace(**{"world_review": False, "no_world_review": False, **flags})

    def test_the_catalogue_flag_and_the_two_options_decide_whether_go_uses_the_advisor(self):
        cases = (({"world_qa": {"advisor": True}}, {}, True),
                 ({"world_qa": {"advisor": True}}, {"no_world_review": True}, False),
                 ({"world_qa": {"advisor": True}}, {"world_review": True, "no_world_review": True}, False),
                 ({"world_qa": {"advisor": False}}, {}, False),
                 ({"world_qa": {"advisor": False}}, {"world_review": True}, True),
                 ({}, {}, False),
                 ({}, {"world_review": True}, True))
        for block, flags, expected in cases:
            with self.subTest(block=block, flags=flags):
                self.catalogue(**block)
                self.assertEqual(expected, wq.advisor_wanted(self.ctx, self.args_for(**flags)))

    def test_a_malformed_world_qa_block_is_refused(self):
        for bad in ({"advisor": "yes"}, ["advisor"]):
            with self.subTest(bad=bad):
                self.catalogue(world_qa=bad)
                with self.assertRaises(modops.ModopsError):
                    wq.advisor_wanted(self.ctx, self.args_for())

    def test_go_accepts_no_world_review_and_defaults_both_options_off(self):
        seen = []
        for argv, expected in ((["go"], (False, False)), (["go", "--no-world-review"], (False, True)),
                               (["go", "--world-review"], (True, False))):
            with mock.patch.object(modops, "run_go", lambda args: seen.append(args) or 0):
                modops.main([*argv, "--profile", "Smoke"])
            self.assertEqual(expected, (seen[-1].world_review, seen[-1].no_world_review), argv)


class ProbeFlowSmoke(WorldQaSmoke):
    """live_world_probe against a fake launcher: no game, no MO2, no real input."""

    def test_in_game_message_box_stops_arrival_with_screenshot_without_input(self):
        event = {"open": True, "source": "MessageBoxMenu_open_close_event", "line": "opened"}
        with mock.patch.object(wq, "message_box_menu_evidence", return_value=event), \
             mock.patch.object(wq, "capture_window", return_value={"path": "message.png"}) as capture:
            result, calls = self.run_probe(pids=lambda: {4242}, forbid_win32=True)
        self.assertEqual(("UNVERIFIED", "IN_GAME_MESSAGE_BOX"), (result["status"], result["reason"]))
        self.assertEqual("message.png", result["evidence"]["in_game_message_box"]["screenshot"]["path"])
        self.assertEqual(1, capture.call_count)
        self.assertEqual([], calls["scan"])
        self.assertEqual([], calls["mouse"])
        self.assert_inis_restored()

    def test_in_game_message_box_during_walk_has_its_own_reason(self):
        active = {"open": False}
        with mock.patch.object(wq, "message_box_menu_evidence", side_effect=lambda *_: (
                {"open": True, "source": "MessageBoxMenu_open_close_event", "line": "opened"}
                if active["open"] else None)), \
             mock.patch.object(wq, "capture_window", return_value={"path": "walk-message.png"}):
            result, _ = self.run_probe(pids=lambda: {4242},
                before_walk_hook=lambda: active.update(open=True))
        self.assertEqual("IN_GAME_MESSAGE_BOX", result["reason"])
        self.assertEqual("walk-message.png", result["evidence"]["in_game_message_box"]["screenshot"]["path"])
        self.assert_inis_restored()

    def test_message_box_capture_error_does_not_hide_blocking_reason(self):
        with mock.patch.object(wq, "message_box_menu_evidence", return_value={"open": True}), \
             mock.patch.object(wq, "capture_window", side_effect=OSError("capture denied")):
            result, calls = self.run_probe(pids=lambda: {4242})
        self.assertEqual("IN_GAME_MESSAGE_BOX", result["reason"])
        self.assertIn("capture denied", result["evidence"]["in_game_message_box"]["screenshot"]["error"])
        self.assertEqual([], calls["scan"])
        self.assert_inis_restored()

    def test_message_box_reason_keeps_native_restore_diagnostic(self):
        active = {"open": False}
        with mock.patch.object(wq, "message_box_menu_evidence", side_effect=lambda *_: (
                {"open": True} if active["open"] else None)), \
             mock.patch.object(wq, "capture_window", return_value={"path": "action-message.png"}):
            result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True,
                action_result={"status": "FAIL", "reason": "GAME_HEALTH_FAILED"},
                action_hook=lambda: active.update(open=True), restore_result={"status": "UNVERIFIED"})
        self.assertEqual("IN_GAME_MESSAGE_BOX", result["reason"])
        self.assertEqual("UNVERIFIED", result["qa_player_restore"]["status"])
        self.assertEqual("UNVERIFIED", result["status"])
        self.assert_inis_restored()

    def run_probe(self, *, pids, foreground=4242, signal=True, crash=None, dialog=None, calibrated=False,
                  loaded=True, forbid_win32=False, dump_files=None, stop=None, walk_hook=None, coc=None,
                  qa_error=None, stale=False, mo2_busy=False, coc_failure=None, advisor_client=None,
                  settle=0, idle=0, flip_foreground_on_enter=False, report=False,
                  ime_guard_factory=None, responsive=None, screenshots_override=None, protection_result=None,
                  protection_hook=None, action_result=None, action_hook=None, restore_result=None,
                  restore_hook=None, before_walk_hook=None, probe_kwargs=None, ctx_settings=None,
                  budget=None, native_setup=None):
        calls = {"scan": [], "mouse": []}
        if ctx_settings is not None:
            self.ctx.local_settings = ctx_settings
        if budget is not None:
            self.ctx._go_launch_budget = budget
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

        flip = {"lost": False}  # the foreground moves to another window right after the first Enter key-down

        def foreground_pid():
            return 9999 if flip["lost"] else foreground

        def send_scan(*a):
            calls["scan"].append(a)
            if flip_foreground_on_enter and a == (wq.SCAN["Enter"], False):
                flip["lost"] = True

        class FakeFocus:
            def __init__(self, pid, *, mode="verify"):
                self.pid = pid
                self.events = []

            def is_front(self):
                return foreground_pid() == self.pid

            def wait(self, **_kwargs):
                event = {"lost_t": 0, "back_t": None, "thief_pid": foreground_pid(),
                         "thief_exe": "synthetic.exe", "owner_input": True,
                         "action": "refused", "reason": "owner_input"}
                self.events.append(event)
                return {"back": False, "failure": None, "event": event}

        class FakeImeGuard:
            def __init__(self, pid):
                self.last = {"status": "IME_UNVERIFIED", "pid": pid, "hwnd": None,
                             "error": "FAKE_TEST_ONLY"}

            def ensure(self, *, hwnd=None, refresh=False, retry=False, phase=None):
                return dict(self.last)

        self.protection_calls = []
        self.startup_gate_calls = []
        def protect(*args, **kwargs):
            self.protection_calls.append(args)
            if protection_hook:
                protection_hook()
            return protection_result or {"status": "SENT", "command": "prepare"}

        native_mock = mock.Mock(
            cleanup=mock.Mock(return_value=[]), restore=mock.Mock(
                side_effect=lambda **kw: (restore_hook() if restore_hook else None) or
                restore_result or {"status": "VERIFIED"}))
        if native_setup:
            native_setup(native_mock)
        patches = [
            mock.patch.object(wq, "NativeQAControl", return_value=native_mock),
            mock.patch.object(wq, "run_action_qa", side_effect=lambda *a, **kw:
                              (action_hook() if action_hook else None) or action_result or {"status": "PASS"}),
            mock.patch.object(wq, "protect_qa_player", side_effect=protect),
            # The startup-quiet gate has its own offline tests (test_action_startup_quiet);
            # here the flow only needs it to report a quiet, ready start, in order.
            mock.patch("modops_worldqa_startup.await_action_startup_quiet",
                       side_effect=lambda **kw: self.startup_gate_calls.append(
                           len(self.protection_calls)) or {"status": "PASS"}),
            mock.patch("modops_ime.GameImeGuard", ime_guard_factory or FakeImeGuard),
            mock.patch.object(stability, "FocusRecovery", FakeFocus),
            mock.patch.object(stability, "_skyrim_hwnd", return_value=100),
            mock.patch.object(stability, "_last_input_tick", return_value=1000),
            mock.patch.object(stability, "_foreground_window_info",
                              side_effect=lambda: {"hwnd": 100 if foreground_pid() == 4242 else 200,
                                                   "pid": foreground_pid(),
                                                   "exe": "skyrimse.exe" if foreground_pid() == 4242 else "other.exe",
                                                   "class": "Skyrim" if foreground_pid() == 4242 else "Other",
                                                   "title": "Skyrim Special Edition" if foreground_pid() == 4242 else "Other"}),
            mock.patch.object(wq, "_skyrim_hwnd", return_value=100),
            mock.patch.object(wq, "_foreground_hwnd",
                              side_effect=lambda: 100 if foreground_pid() == 4242 else 200),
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
            mock.patch.object(wq, "WORLD_SETTLE", settle),
            mock.patch.object(wq, "WORLD_TIMEOUT", 0.05),
            mock.patch.object(wq, "DUMP_WAIT", 0.05),
            mock.patch.object(wq, "WORLD_SIGNAL_CALIBRATED", calibrated),
            mock.patch.object(wq, "SignalWatch", FakeWatch),
            mock.patch.object(wq, "_foreground_pid", side_effect=foreground_pid),
            mock.patch.object(wq, "ensure_qa_mod", side_effect=qa_error,
                              return_value={"mod": wq.COC_MOD, "commit": COMMIT, "header": dict(HEADER_OK)}),
            mock.patch.object(wq, "coc_plugin_evidence", return_value=coc or {
                "loaded": True, "line": "plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly "
                "(handle 7)", "rejected_lines": [], "log": "skse64.log"}),
            mock.patch.object(wq, "coc_log_tail", return_value=["tail line"]),
            mock.patch.object(wq, "mo2_running", return_value=mo2_busy),
            mock.patch.object(wq, "coc_command_failure", return_value=coc_failure),
            mock.patch.object(wq, "_send_scan", send_scan),
            mock.patch.object(wq, "_send_mouse", lambda *a: calls["mouse"].append(a)),
        ]
        if responsive is not None:
            patches.append(mock.patch.object(wq, "owned_skyrim_window_hung",
                                             return_value=responsive))
        if forbid_win32:
            patches.append(mock.patch.object(wq.ctypes, "WinDLL", create=True,
                                             side_effect=AssertionError("no Win32 call on this path")))
        if walk_hook or before_walk_hook:
            real_walk = wq.walk_phase

            def walk(*a, **k):
                if before_walk_hook:
                    before_walk_hook()
                out = real_walk(*a, **k)
                if walk_hook:
                    walk_hook()
                return out
            patches.append(mock.patch.object(wq, "walk_phase", walk))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        run = wq.world_qa if report else wq.live_world_probe
        result = run(self.ctx, walk_seconds=7, idle_seconds=idle,
                     screenshots=(advisor_client is not None if screenshots_override is None
                                  else screenshots_override),
                     review=advisor_client is not None, advisor_client=advisor_client,
                     **(probe_kwargs or {}))
        return result, calls

    def test_unreadable_stale_absent_oar_log_does_not_abort_probe(self):
        oar = self.ini/"SKSE/OpenAnimationReplacer.log"
        oar.parent.mkdir(parents=True, exist_ok=True)
        oar.write_text("old FATAL\n", encoding="utf-8")
        os.utime(oar, (1, 1))
        read_bytes = Path.read_bytes
        def read(path):
            if path == oar:
                raise PermissionError("stale absent OAR log denied")
            return read_bytes(path)
        with mock.patch.object(Path, "read_bytes", read):
            result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True)
        self.assertTrue(result["walk"]["actions"])
        self.assertEqual("PASS", result["actions"]["status"])
        error = result["evidence"]["action_log_baseline_errors"][oar.name]
        self.assertEqual("PermissionError", error["type"])
        self.assertEqual("stale absent OAR log denied", error["error"])
        self.assertEqual(str(oar), error["path"])
        self.assert_inis_restored()

    def test_health_protection_is_once_before_walk_and_recorded(self):
        def before_walk():
            self.assertEqual(1, len(self.protection_calls))
        result, _ = self.run_probe(pids=lambda: {4242}, walk_hook=before_walk)
        self.assertEqual(1, len(self.protection_calls))
        self.assertEqual("prepare", result["qa_player_protection"]["command"])
        self.assertEqual([1], self.startup_gate_calls)
        self.assertTrue(result["walk"]["actions"])
        self.assert_inis_restored()

    def test_refused_health_protection_stops_before_walk(self):
        result, _ = self.run_probe(pids=lambda: {4242}, protection_result={"status": "REFUSED"})
        self.assertEqual("QA_PLAYER_PROTECTION_UNVERIFIED", result["reason"])
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertNotIn("walk", result)
        self.assert_inis_restored()

    def test_exit_during_health_protection_keeps_the_crash_reason(self):
        alive = {"value": True}
        result, _ = self.run_probe(pids=lambda: {4242} if alive["value"] else set(),
            protection_result={"status": "REFUSED"}, protection_hook=lambda: alive.update(value=False))
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (result["status"], result["reason"]))
        self.assert_inis_restored()

    def test_action_failure_blocks_world_pass_and_idle(self):
        result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True,
            action_result={"status": "FAIL", "reason": "ACTION_WINDOW_HUNG"})
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("ACTION_QA_ACTION_WINDOW_HUNG", result["reason"])
        self.assertNotIn("walk", result)
        self.assertNotIn("idle_end", [r["event"] for r in result["evidence"]["timeline"]])
        self.assert_inis_restored()

    def test_action_crash_preserves_crash_and_native_restore_failure_blocks_pass(self):
        alive = {"value": True}
        result, _ = self.run_probe(pids=lambda: {4242} if alive["value"] else set(), calibrated=True,
            action_result={"status": "FAIL", "reason": "GAME_HEALTH_FAILED"},
            action_hook=lambda: alive.update(value=False))
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (result["status"], result["reason"]))
        self.assert_inis_restored()

    def test_native_restore_failure_cannot_certify_world(self):
        result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True,
                                  restore_result={"status": "UNVERIFIED"})
        self.assertEqual(("UNVERIFIED", "QA_PLAYER_RESTORE_UNVERIFIED"),
                         (result["status"], result["reason"]))
        # T22: protection stays through walk, idle and the save-check; the full
        # restore runs last, so the walk happened and the failure still blocks PASS.
        self.assertIn("walk", result)
        self.assert_inis_restored()

    def test_failed_restore_never_masks_the_first_failure_reason(self):
        # L1 r15: the finally-block restore overwrote the real reason; it is secondary evidence now.
        result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True,
            action_result={"status": "FAIL", "reason": "ACTION_WINDOW_HUNG"},
            restore_result={"status": "UNVERIFIED", "error": "NATIVE_REPLY_TIMEOUT"})
        self.assertEqual(("UNVERIFIED", "ACTION_QA_ACTION_WINDOW_HUNG"), (result["status"], result["reason"]))
        self.assertEqual("UNVERIFIED", result["qa_player_restore"]["status"])
        self.assertEqual(["QA_PLAYER_RESTORE_UNVERIFIED"], result["secondary_reasons"])

    def test_prepare_actions_walk_then_restore_verified(self):
        order = []
        result, _ = self.run_probe(
            pids=lambda: {4242}, calibrated=True,
            protection_hook=lambda: order.append("prepare"),
            action_hook=lambda: order.append("actions"),
            restore_hook=lambda: order.append("restore"),
            before_walk_hook=lambda: order.append("walk"))
        self.assertEqual(["prepare", "actions", "walk", "restore"], order)
        self.assertEqual("VERIFIED", result["qa_player_restore"]["status"])
        self.assertTrue(result["walk"]["actions"])

    def test_ime_retry_at_responsive_menu_settle_succeeds_before_walk(self):
        import modops_ime as ime

        class FakeBackend:
            def __init__(self):
                self.reads = 0
                self.open = True
                self.messages = []

            def pid_of(self, hwnd):
                return 4242 if hwnd in (100, 200) else None

            def get_context(self, hwnd):
                return None  # the real cross-process path may not expose HIMC

            def default_ime_hwnd(self, hwnd):
                return 200

            def message(self, hwnd, command, value=0, timeout_ms=300):
                self.messages.append((hwnd, command, timeout_ms))
                if command == 5:
                    self.reads += 1
                    if self.reads == 1:
                        raise TimeoutError("loading thread is busy")
                    return int(self.open)
                self.open = False
                return 1

        backend = FakeBackend()
        real_guard = ime.GameImeGuard  # capture before run_probe patches the symbol
        def factory(pid):
            return real_guard(pid, backend=backend,
                                    main_hwnd=lambda _pid: 100)
        result, _ = self.run_probe(
            pids=lambda: {4242},
            ime_guard_factory=factory,
            responsive={"source": "IsHungAppWindow",
                        "window_found": True, "hung": False})
        self.assertEqual("IME_CLOSED", result["ime"]["status"])
        self.assertEqual(2, result["ime"]["attempt_count"])
        self.assertEqual(["first_seen", "menu_settled"],
                         [entry["phase"] for entry in result["ime"]["attempts"]])
        self.assertEqual(["IME_UNVERIFIED", "IME_CLOSED"],
                         [entry["status"] for entry in result["ime"]["attempts"]])
        self.assertEqual(False, result["ime"]["after"])
        self.assertTrue(all(hwnd == 200 and timeout <= 300
                            for hwnd, _, timeout in backend.messages))
        self.assertTrue(result["evidence"]["ime_responsiveness"])
        self.assertEqual("menu_settled",
                         result["evidence"]["ime_responsiveness"][0]["phase"])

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
                          "actions_start", "actions_end", "walk_start", "walk_end", "idle_start", "idle_end"], timeline)
        self.assertIn("launched_at", result["evidence"])
        self.assertEqual({"done": True, "events": []}, result["evidence"]["papyrus"])
        self.assertEqual("forward", result["walk"]["log"][0]["action"])
        self.assertEqual("DONE", result["walk"]["status"])
        self.assert_inis_restored()

    def test_calibrated_signal_and_a_surviving_walk_pass(self):
        result, _calls = self.run_probe(pids=lambda: {4242}, calibrated=True)
        self.assertEqual(("PASS", "ALIVE"), (result["status"], result["reason"]))
        self.assertTrue(result["verified"])

    def test_run_recaptures_occluded_walk_before_idle_and_preserves_all_files(self):
        bright = WorldCalibrationSmoke.synthetic_image(reverse=True)
        dim = copy.deepcopy(bright)
        dim["mean_luma"], dim["spread_luma"] = 5.98, 3.01
        images = {"after-walk": dim, "after-walk-recovery-1": dim,
                  "after-walk-recovery-2": bright}
        def fake_capture(pid, path, **kwargs):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"synthetic screenshot")
            return {"path": str(path), "image": copy.deepcopy(images.get(path.stem, bright)),
                    "size": [64, 36]}
        with mock.patch.object(wq, "capture_window", side_effect=fake_capture):
            result, calls = self.run_probe(pids=lambda: {4242}, calibrated=True,
                                           screenshots_override=True)
        self.assertIn("walk", result, repr(result))
        recovery = result["walk"]["occlusion_recovery"]
        self.assertEqual((True, 2, True),
                         (recovery["triggered"], recovery["attempts"], recovery["recovered"]))
        self.assertEqual(["arrival", "after-walk-occluded-1",
                          "after-walk-occluded-2", "after-walk", "final"],
                         [row["label"] for row in result["screenshots"]])
        self.assertEqual(bright, next(row["image"] for row in result["screenshots"]
                                      if row["label"] == "after-walk"))
        self.assertEqual(2, sum((scan, up) == (wq.SCAN["S"], False)
                                for scan, up in calls["scan"]))
        self.assertTrue(all(Path(row["path"]).is_file() for row in result["screenshots"]))
        self.assertEqual("idle_start", result["evidence"]["calibration"]["samples"][-2]["label"]
                         if len(result["evidence"]["calibration"]["samples"]) >= 2
                         else "idle_start")
        self.assert_inis_restored()

    def test_run_without_screenshots_never_attempts_occlusion_recovery(self):
        with mock.patch.object(wq, "recover_after_walk_occlusion",
                               side_effect=AssertionError("screenshots are disabled")) as recovery:
            result, calls = self.run_probe(pids=lambda: {4242}, calibrated=True,
                                           screenshots_override=False)
        recovery.assert_not_called()
        self.assertNotIn("occlusion_recovery", result["walk"])
        self.assertEqual([], result["screenshots"])
        self.assertNotIn(wq.SCAN["S"], [code for code, up in calls["scan"]])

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

    def test_advisor_evidence_survives_a_raise_inside_the_run_and_the_report_says_aborted(self):
        def boom():
            raise KeyboardInterrupt("walk interrupted")
        with mock.patch.object(modops, "backup_saves"):
            with self.assertRaises(KeyboardInterrupt):
                self.advisor_probe(FakeSystemOne(), report=True, walk_hook=boom)
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual("KeyboardInterrupt: walk interrupted", saved["aborted"])
        self.assertTrue(saved["advisor"]["summary"]["available"])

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
            ("P", "SkyrimSE.exe", "+0D2B8D8"), ("P", "ModOpsQACoc.dll", "+0001234")])), encoding="utf-8")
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

    def advisor_probe(self, client, **kw):
        """run_probe with the live advisor on: screenshots are faked and an extra frame is taken on every
        advise() call (ADVISOR_EVERY 0); `settle`/`idle` give the worker real time to answer."""
        shots = iter(range(1, 100000))
        patches = [mock.patch.object(wq, "ADVISOR_EVERY", 0),
                   mock.patch.object(wq, "capture_window",
                                     lambda pid, path, **_k: {"path": str(path), "size": [1, 1], "n": next(shots)})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return self.run_probe(pids=lambda: {4242}, advisor_client=client, **kw)

    @staticmethod
    def enter_taps(calls, up=False):
        return [a for a in calls["scan"] if a == (wq.SCAN["Enter"], up)]

    def test_a_message_box_answer_makes_at_most_three_guarded_enter_taps(self):
        client = FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION)
        result, calls = self.advisor_probe(client, settle=1.5)
        self.assertEqual(3, len(self.enter_taps(calls)))
        self.assertEqual(3, len(self.enter_taps(calls, up=True)))  # each tap is released
        self.assertEqual(3, result["advisor"]["summary"]["actions_taken"])
        self.assertEqual(3, sum(1 for c in result["advisor"]["calls"] if c["action_taken"] == "ENTER_SENT"))
        self.assertEqual(3, len(result["evidence"]["advisor_input"]))
        self.assertEqual(("UNVERIFIED", "WORLD_UNCALIBRATED"), (result["status"], result["reason"]))
        self.assert_inis_restored()

    def test_a_tap_whose_foreground_is_lost_during_its_hold_is_recorded_as_interrupted(self):
        client = FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION)
        result, calls = self.advisor_probe(client, settle=1.5, flip_foreground_on_enter=True)
        self.assertEqual(1, len(self.enter_taps(calls)))  # only the key-down that went out before the loss
        outcomes = [c["action_taken"] for c in result["advisor"]["calls"] if c["action_taken"]]
        self.assertEqual(1, outcomes.count("ENTER_INTERRUPTED"))
        self.assertEqual(1, result["advisor"]["summary"]["actions_taken"])
        self.assertEqual([True], [e.get("interrupted") for e in result["evidence"]["advisor_input"]])

    def test_no_enter_is_sent_while_skyrim_is_not_foreground_and_the_refusal_is_recorded(self):
        client = FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION)
        result, calls = self.advisor_probe(client, foreground=9999, idle=1.0)
        self.assertEqual([], calls["scan"])
        self.assertEqual(0, result["advisor"]["summary"]["actions_taken"])
        self.assertIn("REFUSED_NOT_FOREGROUND", [c["action_taken"] for c in result["advisor"]["calls"]])
        self.assertEqual("NOT_FOREGROUND", result["reason"])

    def test_no_extra_screenshot_is_taken_while_skyrim_is_not_foreground(self):
        result, _calls = self.advisor_probe(FakeSystemOne(), foreground=9999, idle=0.3)
        taken = [Path(c["screenshot"]).name for c in result["advisor"]["calls"]]
        self.assertTrue(taken)
        self.assertEqual([], [n for n in taken if n.startswith("advisor-")])

    def test_extra_screenshots_go_to_the_advisor_while_skyrim_is_foreground(self):
        client = FakeSystemOne()
        result, _calls = self.advisor_probe(client, settle=0.5)
        names = {Path(c["screenshot"]).name for c in result["advisor"]["calls"]}
        self.assertTrue(any(n.startswith("advisor-") for n in names))
        stages = {c["stage"] for c in result["advisor"]["calls"]}
        self.assertTrue(stages <= {"main_menu_wait", "menu_settle", "world_wait", "world_settle", "walk", "idle"})
        self.assertEqual({"stage", "seconds_since_launch", "controller_signal", "walk_action"},
                         set(client.calls[0]["state"]))

    def test_hostile_answers_never_change_the_status_or_the_reason(self):
        hostile = dict(screen="black_or_frozen", render_defect=0.99, error_text=0.99, action="wait")
        for calibrated, expected in ((False, ("UNVERIFIED", "WORLD_UNCALIBRATED")), (True, ("PASS", "ALIVE"))):
            with self.subTest(calibrated=calibrated):
                result, _calls = self.advisor_probe(FakeSystemOne(**hostile), calibrated=calibrated, idle=0.3)
                self.assertEqual(expected, (result["status"], result["reason"]))
                self.assertTrue(result["advisor"]["summary"]["flagged"])

    def test_a_reassuring_advisor_never_hides_a_crash(self):
        crash = {"log": "x.log", "mtime": 1.0, "suspects": {}}
        result, _calls = self.advisor_probe(FakeSystemOne(), crash=crash, settle=0.3)
        self.assertEqual(("CRASH", "NEW_CRASH_LOG"), (result["status"], result["reason"]))

    def test_a_service_that_is_down_changes_nothing_and_leaves_one_unverified_record(self):
        client = FakeSystemOne(status="down")
        result, calls = self.advisor_probe(client, settle=0.3)
        self.assertEqual(("UNVERIFIED", "WORLD_UNCALIBRATED"), (result["status"], result["reason"]))
        self.assertEqual([], client.calls)
        self.assertEqual([], self.enter_taps(calls))
        self.assertGreater(result["walk"]["actions"], 0)
        self.assertEqual([{"label": "SYSTEMONE_UNVERIFIED", "reason": "System One is down"}],
                         result["advisor"]["calls"])
        self.assertFalse(result["advisor"]["summary"]["available"])
        self.assert_inis_restored()

    def test_the_advisor_is_off_without_review_and_never_built(self):
        with mock.patch.object(wq, "LiveAdvisor", side_effect=AssertionError("no advisor")):
            result, _calls = self.run_probe(pids=lambda: {4242})
        self.assertNotIn("advisor", result)

    def test_the_advisor_is_stopped_before_the_game_is_stopped_and_sends_nothing_afterwards(self):
        order = []
        real_stop = wq.LiveAdvisor.stop

        def stop_advisor(adv):
            order.append("advisor.stop")
            return real_stop(adv)
        game_stop = mock.Mock(side_effect=lambda *_a: order.append("game.stop"))
        with mock.patch.object(wq.LiveAdvisor, "stop", stop_advisor):
            result, calls = self.advisor_probe(FakeSystemOne(screen="message_box", action=wq.ENTER_ACTION),
                                               settle=0.3, stop=game_stop)
        self.assertEqual(["advisor.stop", "game.stop"], order)
        self.assertEqual(len(self.enter_taps(calls)), result["advisor"]["summary"]["actions_taken"])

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
        log = self.ini / "SKSE" / wq.COC_LOG
        log.parent.mkdir(parents=True)
        log.write_text("[info] started\n[error] event=QA_CONSOLE_NOT_READY\n", encoding="utf-8")
        mtime = log.stat().st_mtime
        self.assertEqual("[error] event=QA_CONSOLE_NOT_READY", wq.coc_command_failure(self.ctx, mtime - 1))
        self.assertIsNone(wq.coc_command_failure(self.ctx, mtime + 5))  # an older launch's log
        log.write_text("[info] command sent\n", encoding="utf-8")
        self.assertIsNone(wq.coc_command_failure(self.ctx, 0))
        log.unlink()
        self.assertIsNone(wq.coc_command_failure(self.ctx, 0))

    def skylink_log(self, *lines):
        log = self.ini / "SKSE" / "skse64.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("SKSE64 runtime: initialize\n" + "\n".join(lines) + "\n", encoding="utf-8")

    def skylink_catalogue(self, enabled):
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [],
                                                       "qa_tools": {"skylink": {"enabled": enabled}}})

    def read_skse_log_regardless_of_launch_time(self):
        """The real skse64.log parser with `since` at 0: the fake launch runs in a moment, so the log's
        mtime would otherwise predate the launch."""
        read_plugin = wq.skse_plugin_loaded
        patch = mock.patch.object(wq, "skse_plugin_loaded",
                                  side_effect=lambda ctx, since, marker: read_plugin(ctx, 0, marker))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_skse_log_names_the_skylink_dll_and_a_rejection_line_defeats_it(self):
        loaded = r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)"
        self.skylink_log(loaded)
        self.assertTrue(wq.skse_plugin_loaded(self.ctx, 0, wq.SKYLINK_PLUGIN)["loaded"])
        self.assertFalse(wq.skse_plugin_loaded(self.ctx, 0, "coconload.dll")["loaded"])
        self.skylink_log(loaded, r"SkyrimMCPPlugin.dll failed to load (error 126)")
        self.assertFalse(wq.skse_plugin_loaded(self.ctx, 0, wq.SKYLINK_PLUGIN)["loaded"])

    def test_skylink_is_off_by_default_and_never_reads_the_game(self):
        with mock.patch.object(skylink, "world_state", side_effect=AssertionError("SkyLink is off")) as ws:
            result, _ = self.run_probe(pids=lambda: {4242})
        self.assertEqual({"enabled": False, "plugin": None, "plugin_loaded": False, "samples": []},
                         result["evidence"]["skylink"])
        self.assertEqual(0, ws.call_count)

    def test_enabled_skylink_samples_at_signal_after_walk_and_idle_and_never_changes_the_status(self):
        self.skylink_catalogue(True)
        self.skylink_qa_enabled()
        self.skylink_log(r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)")
        self.read_skse_log_regardless_of_launch_time()
        reply = {"loaded": True, "position": {"x": 1.5, "y": 2.0, "z": 3.0}, "menus": [],
                 "cell": {"name": "", "formId": "00009713"}, "evidence": {}}
        with mock.patch.object(skylink, "world_state", return_value=reply) as ws:
            result, _ = self.run_probe(pids=lambda: {4242})
        sky = result["evidence"]["skylink"]
        self.assertTrue(sky["enabled"] and sky["plugin_loaded"])
        self.assertEqual(["world_signal", "after_walk", "idle"], [s["label"] for s in sky["samples"]])
        self.assertEqual(reply["position"], sky["samples"][0]["position"])
        self.assertEqual(3, ws.call_count)
        self.assertEqual(("UNVERIFIED", "WORLD_UNCALIBRATED"), (result["status"], result["reason"]))

    def test_a_skylink_dll_missing_from_the_log_takes_no_samples(self):
        self.skylink_catalogue(True)
        self.skylink_qa_enabled()
        self.skylink_log(r"plugin SKSE\Plugins\CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly (handle 7)")
        self.read_skse_log_regardless_of_launch_time()
        with mock.patch.object(skylink, "world_state", side_effect=AssertionError("no DLL, no samples")) as ws:
            result, _ = self.run_probe(pids=lambda: {4242})
        sky = result["evidence"]["skylink"]
        self.assertEqual((True, False, []), (sky["enabled"], sky["plugin_loaded"], sky["samples"]))
        self.assertEqual(0, ws.call_count)


    def skylink_qa_enabled(self):
        patch = mock.patch.object(wq, "ensure_skylink_qa",
                                  return_value={"status": "enabled", "mod": wq.SKYLINK_MOD})
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_refused_skylink_install_takes_no_samples_even_when_the_plugin_is_loaded(self):
        self.skylink_catalogue(True)
        self.skylink_log(r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)")
        self.read_skse_log_regardless_of_launch_time()
        with mock.patch.object(skylink, "world_state", side_effect=AssertionError("refused")) as ws:
            result, _ = self.run_probe(pids=lambda: {4242})
        self.assertEqual("refused", result["evidence"]["skylink_qa"]["status"])
        self.assertFalse(result["evidence"]["skylink"]["enabled"])
        self.assertEqual(0, ws.call_count)

    def test_a_sampler_exception_is_recorded_as_evidence_and_never_aborts_the_run(self):
        self.skylink_catalogue(True)
        self.skylink_log(r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)")
        self.read_skse_log_regardless_of_launch_time()
        self.skylink_qa_enabled()
        with mock.patch.object(skylink, "world_state", side_effect=AttributeError("boom")):
            result, _ = self.run_probe(pids=lambda: {4242})
        samples = result["evidence"]["skylink"]["samples"]
        self.assertEqual(["world_signal", "after_walk", "idle"], [s["label"] for s in samples])
        self.assertEqual({("UNVERIFIED", "sampler raised AttributeError")},
                         {(s["status"], s["reason"]) for s in samples})
        self.assertEqual(("UNVERIFIED", "WORLD_UNCALIBRATED"), (result["status"], result["reason"]))

    def test_an_unverified_skylink_sample_never_downgrades_a_calibrated_pass(self):
        self.skylink_catalogue(True)
        self.skylink_log(r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) loaded correctly (handle 9)")
        self.read_skse_log_regardless_of_launch_time()
        self.skylink_qa_enabled()
        unverified = {"status": "UNVERIFIED", "reason": "menu open or paused; world entry unverified", "loaded": False}
        with mock.patch.object(skylink, "world_state", return_value=unverified):
            result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True)
        self.assertEqual(("PASS", "ALIVE"), (result["status"], result["reason"]))
        self.assertEqual(3, len(result["evidence"]["skylink"]["samples"]))

    def test_a_permanent_skylink_enable_in_the_main_profile_is_recorded_as_a_warning(self):
        (self.ctx.profile_dir / "modlist.txt").write_bytes(f"+{wq.SKYLINK_MOD}\n".encode())
        result, _ = self.run_probe(pids=lambda: {4242})
        self.assertTrue(result["evidence"]["skylink_profile_warning"])


    def _s7_budget(self):
        backup = self.ctx.backup / "s7-budget"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "manifest.json").write_text("{}", encoding="utf-8")
        budget = modops.GameLaunchBudget()
        budget.backup = backup

        def details(pids):
            return [{"ProcessId": p, "ParentProcessId": 4242 if p == 5555 else 1,
                     "CreationDate": None, "ExecutablePath": None if p == 5555 else "C:/s.exe",
                     "CommandLine": None if p == 5555 else "s"} for p in pids]
        budget.details_fn = details
        return budget

    def test_s7_wer_clone_in_check_is_a_crash_with_evidence(self):
        budget = self._s7_budget()
        flag = {"clone": False}
        result, _ = self.run_probe(
            pids=lambda: {4242, 5555} if flag["clone"] else {4242}, calibrated=True,
            budget=budget, before_walk_hook=lambda: flag.update(clone=True))
        self.assertEqual(("CRASH", "GAME_CRASH_WER_CLONE"), (result["status"], result["reason"]))
        self.assertEqual(5555, result["wer_clone"][0]["pid"])
        self.assertEqual(4242, result["wer_clone"][0]["parent"])
        self.assertFalse(result["verified"])

    def _s7_cycle_run(self, settings):
        seen = []

        def fake_check(ctx, sender, pid, **kw):
            n = len(seen) + 1
            if kw["history_checkpoint"] is not None:
                kw["history_checkpoint"].clear()
                kw["history_checkpoint"]["cycle"] = n
            seen.append(kw)
            return {"status": "FAIL" if n == 3 else "PASS", "reason": f"R{n}",
                    "timings": {}, "commands": {"save": {"n": n}}}
        with mock.patch.object(wq, "run_save_load_check", side_effect=fake_check),              mock.patch.object(wq, "_qa_history_snapshot", return_value={}),              mock.patch.object(wq, "_restore_qa_history", return_value={"status": "OK"}):
            result, _ = self.run_probe(
                pids=lambda: {4242}, calibrated=True, ctx_settings=settings,
                probe_kwargs={"save_check": True})
        return result, seen

    def test_s7_run_repeats_save_check_with_fresh_state_per_cycle(self):
        result, seen = self._s7_cycle_run({"save_check_cycles": 3})
        self.assertEqual(3, len(seen))
        self.assertEqual(3, len(result["save_check_cycles"]))
        self.assertEqual("R3", result["save_check"]["reason"])
        self.assertIsNot(seen[1]["history_checkpoint"], seen[2]["history_checkpoint"])
        self.assertIsNot(seen[1]["closed_world_reference"], seen[0]["closed_world_reference"])
        self.assertEqual("world_qa_final", seen[1]["closed_world_reference"]["source"])
        self.assertEqual({"n": 3}, result["save_check_history_command"])
        self.assertEqual("SAVE_CHECK_R3", result["reason"])
        self.assertEqual(3, result["diagnostic"]["save_check_cycles"])

    def test_s7_default_cycles_call_once_and_write_no_cycle_list(self):
        result, seen = self._s7_cycle_run({})
        self.assertEqual(1, len(seen))
        self.assertNotIn("save_check_cycles", result)
        self.assertNotIn("diagnostic", result)

    def test_s7_skip_ui_menus_skips_menus_and_mcm_in_run(self):
        import modops_uiqa
        import modops_models
        import modops_actions_extra
        ui = mock.Mock(return_value={"status": "PASS", "phase": "menus"})
        with mock.patch.object(modops_uiqa, "run_ui_checks", ui),              mock.patch.object(modops_models, "detect", return_value={}),              mock.patch.object(modops_uiqa, "camera_group_verdict", return_value={"status": "PASS"}),              mock.patch.object(modops_uiqa, "ui_verdict", return_value={"status": "PASS"}),              mock.patch.object(modops_actions_extra, "run_extra", return_value={"status": "PASS"}),              mock.patch.object(wq, "run_save_load_check", return_value={
                 "status": "PASS", "reason": "OK", "timings": {}, "commands": {}}),              mock.patch.object(wq, "_qa_history_snapshot", return_value={}),              mock.patch.object(wq, "_restore_qa_history", return_value={"status": "OK"}):
            result, _ = self.run_probe(
                pids=lambda: {4242}, calibrated=True, ctx_settings={"skip_ui_menus": True},
                probe_kwargs={"save_check": True, "visual_checks": True})
        ui.assert_not_called()
        self.assertEqual({"status": "SKIPPED_DIAGNOSTIC"}, result["ui_qa"])
        self.assertNotEqual("PASS", result["status"])

    def _visual_run(self, *, camera_verdict, native_setup=None, deadline_s=None, ui_hook=None,
                    session_s=None, save_effect=None, probe_kwargs=None, ui_phases=False,
                    extra_patches=(), run_kwargs=None):
        """visual_checks=True with every vision, UI and save step faked; returns the result.
        session_s: a fake native clock (self.fake_clock["now"]) and a session of that many seconds."""
        import modops_uiqa
        import modops_models
        import modops_actions_extra

        def fake_ui(*a, **kw):
            if ui_hook is not None:
                ui_hook(kw)
            return {"status": "PASS", "phase": kw["phase"] if ui_phases else "menus"}
        patches = [
            mock.patch.object(modops_uiqa, "run_ui_checks", side_effect=fake_ui),
            mock.patch.object(modops_models, "detect", return_value={}),
            mock.patch.object(modops_uiqa, "camera_group_verdict", side_effect=camera_verdict),
            mock.patch.object(modops_uiqa, "ui_verdict", return_value={"status": "PASS"}),
            mock.patch.object(modops_actions_extra, "run_extra", return_value={"status": "PASS"}),
            mock.patch.object(wq, "run_save_load_check", side_effect=save_effect or (lambda *a, **kw: {
                "status": "PASS", "reason": "OK", "timings": {}, "commands": {}})),
            mock.patch.object(wq, "_qa_history_snapshot", return_value={}),
            mock.patch.object(wq, "_restore_qa_history", return_value={"status": "OK"}),
            mock.patch.object(wq, "MAIN_MENU_SIGNAL_WAIT_S", 0.0),  # no rendered-menu event here
            mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0)]  # wait() spins: time.sleep is patched
        self.fake_clock = {"now": 1000.0}
        if session_s is not None:
            patches += [mock.patch.object(wq, "native_now", side_effect=lambda: self.fake_clock["now"]),
                        mock.patch.object(wq, "native_session_end",
                                          side_effect=lambda *_a: self.fake_clock["now"] + session_s)]
        if deadline_s is not None:
            patches.append(mock.patch.object(wq, "native_session_deadline",
                                             side_effect=lambda *_a: time.time() + deadline_s))
        patches += list(extra_patches)
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        result, _ = self.run_probe(pids=lambda: {4242}, calibrated=True, native_setup=native_setup,
                                   probe_kwargs=dict({"save_check": True, "visual_checks": True},
                                                     **(probe_kwargs or {})), **(run_kwargs or {}))
        return result

    def _budget_run(self, *, left_after_menus, save_spends=0.0):
        """Fake clock run: the menu phase leaves `left_after_menus` s of the 900 s session; the
        save-check spends `save_spends` s. Returns (result, events, ui phases/deadlines)."""
        events, ui = [], []

        def setup(native):
            native.request.side_effect = lambda command, **kw: events.append(command) or "req"
            native.restore.side_effect = lambda **kw: events.append("restore") or {"status": "VERIFIED"}

        def ui_hook(kw):
            ui.append((kw["phase"], kw["deadline_s"]))
            if kw["phase"] == "menus":
                self.fake_clock["now"] += 900.0 - left_after_menus

        def save(*a, **kw):
            events.append("save_check")
            self.fake_clock["now"] += save_spends
            return {"status": "PASS", "reason": "OK", "timings": {}, "commands": {}}
        result = self._visual_run(camera_verdict=lambda group, **kw: {"status": "PASS"},
                                  native_setup=setup, ui_hook=ui_hook, session_s=900.0, save_effect=save)
        return result, events, ui

    def test_menu_phase_deadline_comes_from_the_cost_table(self):
        _result, _events, ui = self._budget_run(left_after_menus=800.0)
        later = sum(wq.native_step_cost_s(s) for s in wq.MENUS_LATER_STEPS) + wq.NATIVE_TAIL_S
        self.assertAlmostEqual(900.0 - later, ui[0][1], places=3)

    def test_walk_is_skipped_as_session_budget_and_the_restore_follows(self):
        result, events, _ui = self._budget_run(left_after_menus=60.0)
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (result["status"], result["reason"]))
        self.assertNotIn("walk", result)
        self.assertNotIn("save_check", events)
        self.assertIn("restore", events)
        self.assertEqual("walk_perf", result["evidence"]["native_session_budget"][0]["step"])

    def test_save_check_is_skipped_as_session_budget(self):
        result, events, _ui = self._budget_run(left_after_menus=150.0)
        self.assertIn("walk", result)                    # walk, perf and idle still fit
        self.assertNotIn("save_check", events)
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (result["status"], result["reason"]))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"),
                         (result["save_check"]["status"], result["save_check"]["reason"]))
        self.assertEqual("restore", events[-1])

    def test_mcm_is_skipped_as_session_budget(self):
        result, events, ui = self._budget_run(left_after_menus=500.0, save_spends=300.0)
        self.assertIn("save_check", events)
        self.assertEqual(["menus"], [phase for phase, _d in ui])      # the MCM phase never started
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (result["status"], result["reason"]))
        self.assertEqual("mcm_min", result["evidence"]["native_session_budget"][0]["step"])
        self.assertEqual("restore", events[-1])

    def test_fast_path_runs_every_step_and_the_mcm_budget_keeps_room_for_the_visits(self):
        result, events, ui = self._budget_run(left_after_menus=600.0, save_spends=45.0)
        self.assertIn("save_check", events)
        self.assertEqual(["menus", "mcm"], [phase for phase, _d in ui])
        self.assertAlmostEqual(
            555.0 - wq.native_step_cost_s("visits") - wq.native_step_cost_s("menu_close") - wq.NATIVE_TAIL_S,
            ui[1][1], places=3)
        self.assertNotEqual("NATIVE_SESSION_BUDGET", result["reason"])
        self.assertNotIn("native_session_budget", result["evidence"])

    def _visits_run(self, *, left_after_menus, console_spends=(25.0, 25.0), mcm_spends=100.0,
                    save_spends=45.0, restore_result=None, walk_spends=0.0, capture_spends=0.0,
                    idle_pause=0.0, occluded=False, probe_kwargs=None):
        """Non-smoke `_run` on a fake native clock with the real visit stage: SkyLink and the console
        are faked, the visit loop's own clock and tick advance the same fake clock. Returns
        (result, events) where events holds ("restore", t) and the console commands."""
        import test_visits_e18 as visits_tests
        import modops_combat_qa
        self.skylink_catalogue(True)
        self.skylink_qa_enabled()
        self.skylink_log(r"plugin SKSE\Plugins\SkyrimMCPPlugin.dll (01000000 SkyrimMCPPlugin 01000000) "
                         r"loaded correctly (handle 9)")
        self.read_skse_log_regardless_of_launch_time()
        events, world, mono = [], {"current": "riverwood", "queue": []}, {"t": 0.0}
        spends = iter(console_spends)

        def world_state(pid, timeout=None):
            if world["queue"]:
                world["current"] = world["queue"].pop(0)
            return visits_tests.Driver.CELLS[world["current"]]

        def console(sender, command, *, capture, visit_world_closed):
            events.append(("console", command))
            self.fake_clock["now"] += next(spends, 25.0)
            world["queue"] = ["loading", "whiterun" if "whiterun" in command else "dungeon"]
            return {"status": "SENT", "reason": "COMMAND_SUBMITTED", "keys": 20}
        real_stage = wq.run_visits_stage

        def stage(*a, **kw):
            def tick(seconds):
                self.fake_clock["now"] += seconds
                mono["t"] += seconds
                return False
            return real_stage(*a, **dict(kw, wait=tick, clock=lambda: mono["t"]))

        def setup(native):
            native.request.side_effect = lambda command, **kw: events.append(("native", command)) or "req"
            native.restore.side_effect = lambda **kw: (
                events.append(("restore", self.fake_clock["now"])) or restore_result or {"status": "VERIFIED"})

        def ui_hook(kw):
            self.fake_clock["now"] += (900.0 - left_after_menus) if kw["phase"] == "menus" else mcm_spends

        def save(*a, **kw):
            events.append(("save_check", self.fake_clock["now"]))
            self.fake_clock["now"] += save_spends
            return {"status": "PASS", "reason": "OK", "timings": {}, "commands": {}}

        def capture(pid, path, **kw):
            self.fake_clock["now"] += capture_spends + (idle_pause if Path(path).stem == "final" else 0.0)
            return {"path": str(path), "size": [64, 64], "image": {}}

        def walk(sender, seconds, check, **kw):
            self.fake_clock["now"] += walk_spends
            return {"seconds": 6.0, "actions": 3, "refused": False, "failure": None, "status": "DONE",
                    "log": [], "interruptions": []}
        patches = [mock.patch.object(skylink, "world_state", side_effect=world_state),
                   mock.patch.object(wq, "send_guarded_console_command", side_effect=console),
                   mock.patch.object(wq, "run_visits_stage", side_effect=stage),
                   mock.patch.object(modops_combat_qa, "world_gate", return_value=None),
                   mock.patch.object(wq, "capture_window", side_effect=capture),
                   mock.patch.object(wq, "after_walk_occluded", return_value=occluded)]
        if walk_spends:
            patches.append(mock.patch.object(wq, "walk_phase", side_effect=walk))
        result = self._visual_run(
            camera_verdict=lambda group, **kw: {"status": "PASS"}, native_setup=setup, ui_hook=ui_hook,
            session_s=900.0, deadline_s=3600.0, save_effect=save, ui_phases=True, extra_patches=patches,
            probe_kwargs=probe_kwargs, run_kwargs={"screenshots_override": True})
        return result, events

    def test_fast_vision_path_reaches_pass_with_both_visits_executed(self):
        # REVIEW-F14d finding 4: the whole `_run`, not table arithmetic. Menus leave 551 s of the
        # session; walk/idle, the save-check, the MCM pages and both visits each take their time.
        result, events = self._visits_run(left_after_menus=551.0)
        self.assertEqual(("PASS", "ALIVE"), (result["status"], result["reason"]), result.get("reason"))
        self.assertEqual(["PASS", "PASS"], [result["visits"][k]["status"] for k in ("whiterun", "dungeon")])
        self.assertEqual([("console", "coc whiterunorigin"), ("console", "coc bleakfallsbarrow01")],
                         [e for e in events if e[0] == "console"])
        self.assertEqual("restore", events[-1][0])
        self.assertNotIn("native_session_budget", result["evidence"])
        self.assertEqual("PASS", result["save_check"]["status"])

    def test_a_second_visit_that_does_not_fit_ends_the_run_as_session_budget(self):
        # whiterun spends 260 s: the dungeon visit (and its tail) no longer fits the session
        result, events = self._visits_run(left_after_menus=551.0, console_spends=(260.0, 25.0))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (result["status"], result["reason"]))
        self.assertEqual("PASS", result["visits"]["whiterun"]["status"])
        self.assertEqual(("NOT_RUN", "NATIVE_SESSION_BUDGET"),
                         (result["visits"]["dungeon"]["status"], result["visits"]["dungeon"]["reason"]))
        self.assertEqual([("console", "coc whiterunorigin")], [e for e in events if e[0] == "console"])
        self.assertEqual("restore", events[-1][0])
        self.assertEqual("visit", result["evidence"]["native_session_budget"][0]["step"])

    def test_a_whiterun_visit_that_does_not_fit_makes_the_dungeon_a_budget_skip_too(self):
        # the MCM pages leave too little for even one visit: Whiterun never ran
        result, events = self._visits_run(left_after_menus=551.0, mcm_spends=340.0)
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (result["status"], result["reason"]))
        self.assertEqual([("NOT_RUN", "NATIVE_SESSION_BUDGET")] * 2,
                         [(result["visits"][k]["status"], result["visits"][k]["reason"])
                          for k in ("whiterun", "dungeon")])
        self.assertEqual([], [e for e in events if e[0] == "console"])
        self.assertEqual("restore", events[-1][0])

    def test_a_failed_restore_is_reported_the_same_after_every_budget_skip_point(self):
        # REVIEW-F14d finding 5: walk, save-check, MCM and visit skips all end QA_PLAYER_RESTORE_UNVERIFIED
        for name, kwargs in (("walk", dict(left_after_menus=60.0)),
                             ("save_check", dict(left_after_menus=190.0)),
                             ("mcm", dict(left_after_menus=551.0, save_spends=300.0)),
                             ("visit", dict(left_after_menus=551.0, mcm_spends=340.0))):
            with self.subTest(skip=name):
                result, events = self._visits_run(restore_result={"status": "UNVERIFIED", "error": "X"}, **kwargs)
                self.assertEqual(("UNVERIFIED", "QA_PLAYER_RESTORE_UNVERIFIED"),
                                 (result["status"], result["reason"]))
                self.assertEqual("UNVERIFIED", result["qa_player_restore"]["status"])
                self.assertTrue(result["evidence"]["native_session_budget"])   # the skip itself stays recorded
                self.assertEqual(1, len([e for e in events if e[0] == "restore"]))

    def test_the_worst_walk_and_idle_started_at_the_gate_boundary_restore_before_the_tail(self):
        # REVIEW-F14d finding 1 at `_run` level: the walk uses all three focus pauses (36 s with its
        # own 6 s), the after-walk frame is occluded so all 4 recovery captures run, every capture
        # takes the screenshot limit, the idle loses focus once (10 s inside the final capture), and
        # the walk gate passes with exactly its cost + the tail left.
        with mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0):       # `_visual_run` runs without the extension
            cost = wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle") + wq.NATIVE_TAIL_S
        result, events = self._visits_run(
            left_after_menus=cost + 0.001, walk_spends=wq.WALK_SECONDS + 30.0, capture_spends=wq.CAPTURE_TIMEOUT_S,
            idle_pause=wq.WALK_FOREGROUND_RETURN_S, occluded=True,
            probe_kwargs={"save_check": False})
        self.assertIn("walk", result)                                 # the walk really ran
        self.assertEqual(4, result["walk"]["occlusion_recovery"]["attempts"])
        restore_at = next(e[1] for e in events if e[0] == "restore")
        self.assertLessEqual(restore_at + wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S, 1000.0 + 900.0)
        self.assertGreater(restore_at, 1000.0 + 900.0 - cost + wq.NATIVE_TAIL_S)   # it really consumed the budget
        # the table is tight: dropping the 3 focus pauses from the walk cost breaks the guarantee
        with mock.patch.object(wq, "WALK_MAX_INTERRUPTIONS", 0), mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0):
            thin = wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle") + wq.NATIVE_TAIL_S
        self.assertLess(thin, cost - 29.0)

    def test_slow_vision_never_delays_the_native_equipment_restore(self):
        # A2r3: 14 verdicts were awaited (360 s each) before equipment_restore, which then landed
        # after the plugin's fixed 900 s session. Native steps now run first; the vision wait ends
        # at the session deadline and a pending verdict stays UNVERIFIED.
        import modops_uiqa
        release, events = threading.Event(), []
        self.addCleanup(release.set)

        def slow_camera(group, **kw):
            release.wait(30)
            return {"status": "PASS"}

        def setup(native):
            native.request.side_effect = lambda command, **kw: events.append(command) or "req"
            native.restore.side_effect = lambda **kw: events.append("restore") or {"status": "VERIFIED"}
        begin = time.monotonic()
        result = self._visual_run(camera_verdict=slow_camera, native_setup=setup, deadline_s=0.5)
        self.assertLess(time.monotonic() - begin, 10)
        self.assertEqual("VERIFIED", result["qa_equipment_restore"]["status"])
        self.assertEqual(["equipment_restore", "restore"],
                         [e for e in events if e in ("equipment_restore", "restore")])
        gating = result["camera_qa"][modops_uiqa.CAMERA_GATING_GROUP]
        self.assertEqual("UNVERIFIED", gating["status"])
        self.assertTrue(gating["reason"].startswith("JUDGE_NATIVE_SESSION_DEADLINE:"))
        self.assertEqual(("UNVERIFIED", "VISUAL_OR_ACTION_QA_UNVERIFIED"),
                         (result["status"], result["reason"]))

    def test_vision_jobs_start_only_after_the_menu_phase_and_the_equipment_restore(self):
        # REVIEW-F14r2 finding 3: verdicts submitted before the menus starved the navigation
        # judgments (one System One lock) and computed during the frame-time sample of the walk.
        events = []

        def camera(group, **kw):
            events.append("camera")
            self.assertTrue(callable(kw.get("time_left")))   # bounds the second-frame recheck
            return {"status": "PASS"}

        def setup(native):
            native.request.side_effect = lambda command, **kw: events.append(command) or "req"
        result = self._visual_run(camera_verdict=camera, native_setup=setup,
                                  ui_hook=lambda kw: events.append("ui:" + kw["phase"]))
        self.assertIn("camera", events)
        first_camera = events.index("camera")
        self.assertLess(events.index("ui:menus"), first_camera)
        self.assertLess(events.index("equipment_restore"), first_camera)
        self.assertGreaterEqual(result["evidence"]["vision_jobs_submitted"], 2)

    def test_expired_native_session_at_equipment_restore_is_its_own_reason(self):
        proof = ["...QA_EQUIPMENT_RESTORED_VERIFIED", "...QA_NATIVE_STATE_RESTORED_VERIFIED",
                 "...QA_NATIVE_SESSION_EXPIRED"]

        def setup(native):
            native.await_state.side_effect = wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            native.session_expiry_restore.return_value = proof
        result = self._visual_run(camera_verdict=lambda group, **kw: {"status": "PASS"},
                                  native_setup=setup)
        self.assertEqual(("UNVERIFIED", "QA_NATIVE_SESSION_EXPIRED"), (result["status"], result["reason"]))
        self.assertEqual(proof, result["qa_equipment_restore"]["native_session_expired"])
        self.assertNotIn("walk", result)

    def test_equipment_restore_timeout_without_expiry_stays_restore_unverified(self):
        def setup(native):
            native.await_state.side_effect = wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            native.session_expiry_restore.return_value = None
        result = self._visual_run(camera_verdict=lambda group, **kw: {"status": "PASS"},
                                  native_setup=setup)
        self.assertEqual(("UNVERIFIED", "QA_PLAYER_RESTORE_UNVERIFIED"), (result["status"], result["reason"]))
        self.assertNotIn("native_session_expired", result["qa_equipment_restore"])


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


class SkyLinkQaSmoke(WorldQaSmoke):
    """SkyLink is a QA-only mod: enabled for one launch only when its pinned archive and file verify."""

    def setUp(self):
        super().setUp()
        self.dll = b"fixture SkyrimMCPPlugin bytes"
        self.archive_name = "SkyLink-1.0.0.zip"
        self.archive = self.ctx.downloads / self.archive_name
        self.archive.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(wq.SKYLINK_DLL, self.dll)
        self.skylink_block = {
            "enabled": True, "kind": "nexus", "modid": 175682, "fileid": 735824, "version": "1.0.0",
            "archive": self.archive_name, "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest(),
            "files": {wq.SKYLINK_DLL: hashlib.sha256(self.dll).hexdigest()},
        }
        self.write_catalogue(self.skylink_block)
        self.installed = self.ctx.mo2 / "mods" / wq.SKYLINK_MOD
        header = mock.patch.object(stability, "parse_skse_version", return_value=dict(HEADER_OK))
        header.start()
        self.addCleanup(header.stop)

    def write_catalogue(self, block):
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [],
                                                       "qa_tools": {"skylink": block}})

    def test_a_verified_pinned_archive_installs_skylink_as_a_qa_mod(self):
        result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("enabled", wq.SKYLINK_MOD), (result["status"], result["mod"]))
        self.assertTrue(wq.SKYLINK_MOD.startswith(wq.QA_MOD_PREFIX))
        self.assertEqual(self.dll, (self.installed / wq.SKYLINK_DLL).read_bytes())

    def test_skylink_uses_verified_shared_cache_read_only_when_downloads_missing(self):
        cache = self.base / "shared-archives"
        cache.mkdir()
        cached = cache / self.archive_name
        original = self.archive.read_bytes()
        cached.write_bytes(original)
        self.archive.unlink()
        self.ctx.download_cache = cache
        with mock.patch.object(modops.shutil, "move",
                               side_effect=AssertionError("cache must not be moved")), \
             mock.patch.object(modops, "download_verified",
                               side_effect=AssertionError("cache hit must be offline")):
            result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual(("enabled", wq.SKYLINK_MOD),
                         (result["status"], result["mod"]))
        self.assertEqual(self.dll, (self.installed / wq.SKYLINK_DLL).read_bytes())
        self.assertEqual(original, cached.read_bytes())
        self.assertFalse(self.archive.exists())
        self.assertEqual([self.archive_name], sorted(p.name for p in cache.iterdir()))

    def test_skylink_bad_shared_cache_falls_back_to_pinned_downloads(self):
        cache = self.base / "shared-archives"
        cache.mkdir()
        cached = cache / self.archive_name
        cached.write_bytes(b"wrong shared-cache archive")
        self.ctx.download_cache = cache
        result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual("enabled", result["status"])
        self.assertEqual(self.dll, (self.installed / wq.SKYLINK_DLL).read_bytes())
        self.assertEqual(b"wrong shared-cache archive", cached.read_bytes())

    def test_skylink_bad_shared_cache_without_download_refuses_safely(self):
        cache = self.base / "shared-archives"
        cache.mkdir()
        cached = cache / self.archive_name
        cached.write_bytes(b"wrong shared-cache archive")
        self.archive.unlink()
        self.ctx.download_cache = cache
        result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual("refused", result["status"])
        self.assertIn("archive not in downloads", result["reason"])
        self.assertFalse(self.installed.exists())
        self.assertEqual(b"wrong shared-cache archive", cached.read_bytes())

    def test_a_disabled_or_unpinned_skylink_is_refused_and_installs_nothing(self):
        cases = {
            "disabled": {**self.skylink_block, "enabled": False},
            "truthy but not true": {**self.skylink_block, "enabled": "yes"},
            "no archive pin": {**self.skylink_block, "sha256": None},
            "no file pin": {**self.skylink_block, "files": {wq.SKYLINK_DLL: None}},
            "no archive name": {**self.skylink_block, "archive": None},
            "path in archive name": {**self.skylink_block, "archive": "../SkyLink.zip"},
        }
        for label, block in cases.items():
            with self.subTest(label=label):
                self.write_catalogue(block)
                result = wq.ensure_skylink_qa(self.ctx)
                self.assertEqual("refused", result["status"])
                self.assertFalse(self.installed.exists())
        (self.base / "catalog.json").unlink()
        self.assertEqual("refused", wq.ensure_skylink_qa(self.ctx)["status"])
        self.assertFalse(self.installed.exists())

    def test_an_archive_that_fails_its_pinned_sha256_is_refused_before_extraction(self):
        self.archive.write_bytes(b"tampered archive")
        result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual("refused", result["status"])
        self.assertIn("does not match the pin", result["reason"])
        self.assertFalse(self.installed.exists())

    def test_a_pinned_plugin_that_differs_after_extraction_is_refused_and_not_installed(self):
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(wq.SKYLINK_DLL, b"a different plugin")
        self.write_catalogue({**self.skylink_block,
                              "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest()})
        result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual("refused", result["status"])
        self.assertIn(wq.SKYLINK_DLL, result["reason"])
        self.assertFalse((self.installed / wq.SKYLINK_DLL).exists())

    def test_a_skse_header_that_does_not_declare_this_runtime_is_refused_and_installs_nothing(self):
        bad = {**HEADER_OK, "status": "HEADER_BAD", "compatible": False}
        with mock.patch.object(stability, "parse_skse_version", return_value=bad):
            result = wq.ensure_skylink_qa(self.ctx)
        self.assertEqual("refused", result["status"])
        self.assertFalse(self.installed.exists())

    def test_a_verified_install_removes_files_outside_the_pin(self):
        stale = self.installed / "SKSE" / "Plugins" / "Unpinned.dll"
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"stale")
        self.assertEqual("enabled", wq.ensure_skylink_qa(self.ctx)["status"])
        files = {p.relative_to(self.installed).as_posix() for p in self.installed.rglob("*") if p.is_file()}
        self.assertEqual({wq.SKYLINK_DLL}, files)

    def test_the_pinned_archive_name_is_reported_so_prune_keeps_it(self):
        self.assertEqual(self.archive_name, wq.skylink_pinned_archive(self.ctx))
        self.write_catalogue({**self.skylink_block, "archive": None})
        self.assertIsNone(wq.skylink_pinned_archive(self.ctx))

    def test_a_refused_skylink_is_force_disabled_in_the_launch_modlist(self):
        original = f"+Alpha\n+{wq.SKYLINK_MOD}\n".encode()
        path = self.ctx.profile_dir / "modlist.txt"
        path.write_bytes(original)
        with wq.QaModList(path, [wq.COC_MOD], disable=(wq.SKYLINK_MOD,)):
            text = path.read_bytes()
            self.assertIn(f"-{wq.SKYLINK_MOD}\n".encode(), text)
            self.assertNotIn(f"+{wq.SKYLINK_MOD}\n".encode(), text)
        self.assertEqual(original, path.read_bytes())

    def test_qa_modlist_enables_skylink_above_coc_for_the_launch_and_restores_the_bytes(self):
        original = b"# Mod list\r\n+Alpha\r\n-Beta\r\n+ModOps QA - COC On Load\r\n+Gamma\r\n"
        path = self.ctx.profile_dir / "modlist.txt"
        path.write_bytes(original)
        with wq.QaModList(path, [wq.SKYLINK_MOD, wq.COC_MOD],
                              disable=(wq.LEGACY_COC_MOD,)):
            self.assertEqual(
                f"# Mod list\r\n+{wq.SKYLINK_MOD}\r\n+{wq.COC_MOD}\r\n+Alpha\r\n-Beta\r\n-{wq.LEGACY_COC_MOD}\r\n+Gamma\r\n".encode(),
                path.read_bytes())
        self.assertEqual(original, path.read_bytes())

    def test_a_skylink_plugin_active_outside_the_qa_launch_is_reported_and_never_edited(self):
        path = self.ctx.profile_dir / "modlist.txt"
        self.assertEqual([], wq.skylink_profile_warning(self.ctx))
        path.write_bytes(f"+Alpha\n-{wq.SKYLINK_MOD}\n".encode())
        self.assertEqual([], wq.skylink_profile_warning(self.ctx))
        enabled = f"+Alpha\n+{wq.SKYLINK_MOD}\n".encode()
        path.write_bytes(enabled)
        self.assertTrue(wq.skylink_profile_warning(self.ctx))
        self.assertEqual(enabled, path.read_bytes())

    def test_the_warning_also_covers_a_mod_folder_the_overwrite_and_the_game_data_folder(self):
        self.ctx.profile_dir.joinpath("modlist.txt").write_bytes(b"+Alpha\n")
        for location in (self.ctx.mo2 / "mods" / "Alpha", self.ctx.mo2 / "overwrite", self.ctx.game / "Data"):
            with self.subTest(location=location.relative_to(self.base).as_posix()):
                plugin = location / wq.SKYLINK_DLL
                plugin.parent.mkdir(parents=True, exist_ok=True)
                plugin.write_bytes(b"x")
                self.assertTrue(wq.skylink_profile_warning(self.ctx))
                plugin.unlink()
        self.assertEqual([], wq.skylink_profile_warning(self.ctx))



class WorldQaSmokeRun(WorldQaSmoke):
    def test_one_launch_backs_up_saves_first_and_writes_the_report(self):
        events = []

        def probe(_ctx, **_kwargs):
            events.append("launch")
            return {"reason": "WORLD_UNCALIBRATED", "status": "UNVERIFIED", "evidence": {"x": 1}}
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(modops, "backup_saves", side_effect=lambda _ctx: events.append("backup")):
            result = wq.world_qa(self.ctx, review=False)
        self.assertEqual(["backup", "launch"], events)
        self.assertEqual("modops_qa_coc: WORLD_UNCALIBRATED", wq.attempt_chain(result))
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

    def test_a_probe_that_raises_still_reports_the_run_folder_it_had_started(self):
        with mock.patch.object(modops, "backup_saves"), mock.patch.object(wq, "mo2_running", return_value=False), \
             mock.patch.object(wq, "ensure_qa_mod", side_effect=RuntimeError("probe boom")):
            with self.assertRaises(RuntimeError):
                wq.world_qa(self.ctx, review=False)
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual("RuntimeError: probe boom", saved["aborted"])
        self.assertEqual(str(self.ctx.profile_dir / "modops-worldqa"), str(Path(saved["evidence_dir"]).parent))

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

    def test_an_aborted_run_that_had_passed_is_reported_unverified_and_keeps_its_own_status(self):
        def probe(_ctx, *, holder, **_k):
            holder["res"] = {"status": "PASS", "reason": "ALIVE", "evidence": {}}
            raise wq.RestoreFailed("locked ini")
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(modops, "backup_saves"):
            with self.assertRaises(wq.RestoreFailed):
                wq.world_qa(self.ctx)
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual(("UNVERIFIED", "PASS"), (saved["status"], saved["run_status"]))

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


# Reproducible 16x9 grids from controller run-20261112-030944 PNGs,
# sampled with frame_metrics() and packed as zlib(base64(big-endian u16 * 100)).
# Arrival PNG SHA256 b51bfc8d96bdba706f743b882660841460c9060c4f3bd66f6659d169aeb83b83.
# After-walk PNG SHA256 8334795dea5db29165a8ac38704443f95b1d023e48ffb400a3fe1817a139ede3.
# Final PNG SHA256 a54e025ac84269ac06a0956e063c90f24d5fd3b32751ad6277f9e316a42ed906.
_REAL_RUN1_LUMA = {
    "arrival": (35.88, 41.18,
        "eJwBIAHf/h/QM1IzfToIJCITggdZFIgLAxHSFWMTiBVEEt8K6gu+DqAjmC9qPEcjVAxaHNUETAZTCvYR8g+HE6cRSQ7kD7MDUiJBGEQ6xBdXPzUkFgWXBKQL1w48DHQMWgvECg8M2ARMDmgHvQw1DwohkhJcBRQEUgbKBdwEIAHOBZECvAj8C7INZwoVCLcFcgnXCU0FCAYIBl8GygchBrcFcgaeCrgDkARyBMkHFBB7ChwGiwP7AwEFkQg6DS8KpQqMCPYFMwT7BGUEOQTJFCoMSAmxB7EHmANMBOgOkw8jDHQQmg5oBVIE6AQ5AaMEyQpHCsoH6Qm4CRUKpQ6sECMToRCtDmgGkQZZBAcDIAdyEewMZwy+DbINVBBCDXoOWxEEEKARlL87TcY="),
    "after-walk": (42.19, 26.48,
        "eJwBIAHf/geLB1kICAlgC58O9w42DYANTg82C7IL5Ai3B8QHGwTWBvUJDwwDDBwK/AsDDMUNYQyTCvYLhgs1C8sOgAv9C4wKVA3SDRwLQRHGDKwLjA2GDZMN2AyACUcMhgymC1oMxQzLDhAO0g5oCowNrA0pEkkKNAsPCyIMjAxtDeQOQg4vC58LQQg6C6wMrBHsEFwLcwoCDfEKNAuGCeMM5As7DEII6QqyD2IREQo0DYAT7A9bFDcOsg/xECMNrAz3EsAP/gqfEaAdBxN1FB4UKhpYFeAXcBVdEkMUbw9CFK4TQxbHCkEPoBhkHQEdBx7oGqkfQBUYF0QZ+hi1G+IX2hJ1FjgObhjOGeEXRBw5HEYdJhy2HFIjnyF5Hn4h9iCeIygfcl11UBA="),
    "final": (66.50, 38.92,
        "eJwBIAHf/gqlCsoRsxAQEfIVXRWuFscRzBL4EjARoA2ADNgJ3QUgDBATNxAqESoQhxKIFq4VuhfnFFwU4BNvFFYWnBacEz0UKhnnFj4XMhUkFu0bMhPyFq4ahBSCE64YzhIqEh4V+RcyEboZtRNWFZsRsxPNE/8VRBcAFkQU2hMwEwUXiRgMEPgUUBddF5YY+hCHEsASaBbaEboQ/hUFE+AYfRRvGecW+RVEGUUlNRAQHaocvBlRHgEXyBgGFFwQbheoGWQY1BjCHSAsPSE6IJggmChuIfYiNB1AHSYbthWoHhoPgSBTFMch1iTkLAUk/S26J24x5yC3J40lkyFmLP8j5BywH4sYJR5sKMYk9iO+KioodCr+IHIy9DLuKTYykC/UNJYy9E9XXAY="),
}


def _real_run1_image(label):
    mean, spread, compressed = _REAL_RUN1_LUMA[label]
    unpacked = zlib.decompress(base64.b64decode(compressed))
    assert len(unpacked) == 288  # 144 actual screenshot cell means, hundredths
    grid = [v / 100 for v in struct.unpack(">144H", unpacked)]
    return {"mean_luma": mean, "spread_luma": spread, "grid_size": [16, 9],
            "grid": grid, "sample_count": 2304}


class WorldCalibrationSmoke(WorldQaSmoke):
    """Deterministic in-world gate: synthetic evidence, never a real game run."""

    @staticmethod
    def synthetic_image(reverse=False):
        rgb = bytearray()
        for y in range(36):
            for x in range(64):
                shade = 20 + ((x * 9 + y * 7) % 150)
                value = 230 - shade if reverse else shade
                rgb.extend((value, value, value))
        return wq.frame_metrics(64, 36, bytes(rgb))

    def world_fixture(self):
        epoch = 1700000000.0
        arrival = self.synthetic_image()
        after = self.synthetic_image(reverse=True)
        final = copy.deepcopy(after)
        final["grid"] = [round(value + 0.25, 2) for value in after["grid"]]
        final["mean_luma"] = round(after["mean_luma"] + 0.25, 2)
        world = {
            "crashed": False, "crash": None, "process_alive": True,
            "walk": {"status": "DONE", "refused": False,
                     "actions": 32, "seconds": 40.0},
            "screenshots": [
                {"label": "arrival", "path": "synthetic-arrival.png",
                 "size": [64, 36], "image": arrival},
                {"label": "after-walk", "path": "synthetic-after.png",
                 "size": [64, 36], "image": after},
                {"label": "final", "path": "synthetic-final.png",
                 "size": [64, 36], "image": final}],
            "evidence": {
                "data_loaded": True,
                "launched_at": dt.datetime.fromtimestamp(
                    epoch, dt.timezone.utc).isoformat(),
                "coc_on_load": {"loaded": True, "command_at": epoch + 17},
                "world_signal": "papyrus_activity",
                "papyrus_activity": {
                    "signal": "papyrus_activity", "coc_at": epoch + 17,
                    "burst_at": epoch + 18, "burst_lines": 80,
                    "followup_at": epoch + 40, "followup_delay": 22.0},
                "timeline": [
                    {"t": 12, "event": "data_loaded"},
                    {"t": 42, "event": "world_signal"},
                    {"t": 60, "event": "walk_start"},
                    {"t": 100, "event": "walk_end"},
                    {"t": 140, "event": "idle_end"}],
                "foreground": [{"t": 11, "skyrim": True}],
                "calibration": {"samples": [
                    {"t": 102, "cpu_s": 150}, {"t": 120, "cpu_s": 165},
                    {"t": 140, "cpu_s": 195}],
                    "window": {"source": "IsHungAppWindow",
                               "window_found": True, "hung": False}},
            }}
        return world

    def test_owned_window_is_hung_checked_on_the_skyrim_hwnd(self):
        if os.name != "nt":
            self.skipTest("native IsHungAppWindow is a Windows-only API")
        user32 = mock.Mock()
        user32.IsHungAppWindow.return_value = True
        with mock.patch.object(wq, "_skyrim_hwnd", return_value=1234), \
             mock.patch.object(wq.ctypes, "WinDLL", return_value=user32):
            status = wq.owned_skyrim_window_hung(4321)
        self.assertEqual({"source": "IsHungAppWindow",
                          "window_found": True, "hung": True}, status)
        user32.IsHungAppWindow.assert_called_once_with(1234)
        with mock.patch.object(wq, "_skyrim_hwnd", return_value=None):
            missing = wq.owned_skyrim_window_hung(4321)
        self.assertIsNone(missing["hung"])
        self.assertFalse(missing["window_found"])
        self.assertEqual("SKYRIM_HWND_NOT_FOUND", missing["error"])

    def test_unattended_idle_end_rechecks_exit_and_crash_before_reporting(self):
        # Two-pass deterministic clock: inject faults on the EXACT last
        # health-check iteration, after the normal wait has already returned.
        class Clock:
            value = 0.0
            def monotonic(self):
                self.value += 0.10
                return self.value
            def time(self):
                return 1762000000 + self.value
            def sleep(self, seconds):
                self.value += seconds

        def simulate(*, last_crash=None, last_pid=None, visual=False):
            st = mock.Mock()
            counts = {"crash": 0, "pid": 0}
            def pids():
                counts["pid"] += 1
                if counts["pid"] == 1:
                    return set()  # no Skyrim at the start
                return set() if counts["pid"] == last_pid else {4321}
            def crash(*args, **kwargs):
                counts["crash"] += 1
                return ({"log": "new-crash.log"}
                        if counts["crash"] == last_crash else None)
            st.skyrim_pids.side_effect = pids
            st.latest_crash.side_effect = crash
            st.skyrim_dll_dialog.return_value = None
            st._data_loaded.return_value = True
            st._process_cpu_seconds.side_effect = [1.0, 2.5]
            st._foreground_skyrim.return_value = (False, "owner retained focus")
            focus = mock.Mock()
            focus.is_front.return_value = False
            focus.events = []
            focus.wait.return_value = {
                "back": False, "failure": None, "event": {"action": "refused", "reason": "owner_input"}}
            st.FocusRecovery.return_value = focus
            st.MENU_TIMEOUT, st.MENU_SETTLE = 3, 1
            fake_proc = mock.Mock()
            fake_proc.poll.return_value = 0
            watch = mock.Mock(done=False)
            watch.poll.return_value = False
            watch.evidence.return_value = {"mock": True}
            result = wq._base_result()
            result["evidence"]["skylink_qa"] = {"status": "disabled"}
            signal = {"signal": "papyrus_activity", "verified": False,
                      "burst_lines": 26, "followup_delay": 30}
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(wq, "time", Clock()))
                for attr, value in (("CHECK_EVERY", 0.1), ("WORLD_TIMEOUT", 4),
                                    ("WORLD_SETTLE", 1), ("SAMPLE_EVERY", 9999)):
                    stack.enter_context(mock.patch.object(wq, attr, value))
                for attr, value in (
                        ("SignalWatch", watch), ("InputSender", mock.Mock()),
                        ("coc_plugin_evidence", {"loaded": True}),
                        ("coc_command_failure", None),
                        ("coc_log_tail", []),
                        ("papyrus_activity_signal", signal),
                        ("_foreground_pid", 0),
                        ("calibration_sample", {}),
                        ("skylink_enabled", False)):
                    if attr in ("SignalWatch", "InputSender"):
                        stack.enter_context(mock.patch.object(wq, attr,
                                                              return_value=value))
                    else:
                        stack.enter_context(mock.patch.object(wq, attr,
                                                              return_value=value))
                stack.enter_context(mock.patch.object(wq.subprocess, "Popen",
                                                      return_value=fake_proc))
                stack.enter_context(mock.patch.object(modops, "skyrim_running",
                                                      return_value=True))
                wq._run(self.ctx, st, result, walk_seconds=0, idle_seconds=1,
                        screenshots=False, run_dir=self.base, visual_checks=visual)
            return result, counts

        normal, counts = simulate()
        self.assertEqual("PASS_UNATTENDED", normal["status"])
        full, _ = simulate(visual=True)     # L1 r19: full QA asked, owner kept focus, no row ran
        self.assertEqual(("UNVERIFIED", "FULL_QA_NOT_RUN_FOREGROUND_DENIED"), (full["status"], full["reason"]))
        self.assertFalse(full["verified"])
        self.assertGreater(counts["crash"], 2)
        self.assertGreater(counts["pid"], 2)
        crashing, _ = simulate(last_crash=counts["crash"])
        self.assertEqual(("CRASH", "NEW_CRASH_LOG"),
                         (crashing["status"], crashing["reason"]))
        exited, _ = simulate(last_pid=counts["pid"])
        self.assertEqual(("CRASH", "PROCESS_EXIT"),
                         (exited["status"], exited["reason"]))


    def test_run1_real_grids_prove_shape_separates_walk_from_idle(self):
        data = self.world_fixture()
        for row in data["screenshots"]:
            row["image"] = _real_run1_image(row["label"])
        before, walk, final = [row["image"] for row in data["screenshots"]]
        self.assertAlmostEqual(-0.207310, wq.grid_shape_correlation(before, walk),
                               delta=0.001)
        self.assertAlmostEqual(0.921438, wq.grid_shape_correlation(walk, final),
                               delta=0.001)
        result = wq.evaluate_world_calibration(data)
        self.assertEqual(("PASS", "WORLD_PASS"),
                         (result["status"], result["reason"]))
        # Reviewer M1 variant A: no input, same scene, brightness drift.
        data["screenshots"][0]["image"] = walk
        data["screenshots"][1]["image"] = final
        data["screenshots"][2]["image"] = before
        falsely_large = wq.evaluate_world_calibration(data)
        self.assertTrue(falsely_large["checks"]["walk_grid_changed"]["passed"])
        self.assertFalse(falsely_large["checks"]["walk_shape_changed"]["passed"])
        self.assertEqual("UNVERIFIED", falsely_large["status"])

    def test_brightness_scaled_arrival_does_not_prove_walk(self):
        data = self.world_fixture()
        before = data["screenshots"][0]["image"]
        scaled = copy.deepcopy(before)
        scaled["grid"] = [round(v * 1.15 + 33, 2) for v in before["grid"]]
        scaled["mean_luma"] = round(before["mean_luma"] * 1.15 + 33, 2)
        scaled["spread_luma"] = round(before["spread_luma"] * 1.15, 2)
        data["screenshots"][1]["image"] = scaled
        decision = wq.evaluate_world_calibration(data)
        self.assertTrue(decision["checks"]["walk_grid_changed"]["passed"])
        self.assertGreater(decision["checks"]["walk_shape_changed"]["actual"]
                           ["normalized_grid_correlation"], 0.99)
        self.assertFalse(decision["checks"]["walk_shape_changed"]["passed"])
        self.assertEqual("UNVERIFIED", decision["status"])

    def test_idle_final_identical_or_window_hung_never_pass(self):
        for variant in ("identical", "hung", "missing_hung"):
            with self.subTest(variant=variant):
                data = self.world_fixture()
                if variant == "identical":
                    data["screenshots"][2]["image"] = copy.deepcopy(
                        data["screenshots"][1]["image"])
                    failed = "idle_frame_changed"
                else:
                    calibration = data["evidence"]["calibration"]
                    if variant == "hung":
                        calibration["window"]["hung"] = True
                    else:
                        del calibration["window"]
                    failed = "idle_window_responsive"
                decision = wq.evaluate_world_calibration(data)
                self.assertEqual("UNVERIFIED", decision["status"])
                self.assertFalse(decision["checks"][failed]["passed"])
                self.assertIn(failed.upper(), decision["reason"])
                if variant == "missing_hung":
                    archival = wq.evaluate_world_calibration(
                        data, archival_replay=True)
                    self.assertEqual("PASS", archival["status"])
                    self.assertTrue(archival["checks"][failed]["actual"]
                                    ["historical_replay_exception"])

    def test_idle_four_cpu_seconds_over_sixty_seconds_fails(self):
        data = self.world_fixture()
        data["evidence"]["timeline"][-1]["t"] = 160
        data["evidence"]["calibration"]["samples"] = [
            {"t": 102, "cpu_s": 100},
            {"t": 130, "cpu_s": 102},
            {"t": 160, "cpu_s": 104}]
        check = wq.evaluate_world_calibration(data)["checks"]["idle_cpu_advanced"]
        self.assertFalse(check["passed"])
        self.assertEqual(60.0, check["actual"]["wall_s"])
        self.assertEqual(4.0, check["actual"]["cpu_delta_s"])
        self.assertAlmostEqual(0.0667, check["actual"]["cpu_per_wall_s"],
                               delta=0.0001)

    def test_action_cpu_and_duration_do_not_count_as_idle(self):
        data = self.world_fixture()
        data["evidence"]["timeline"].insert(-1, {"event": "idle_start", "t": 150})
        data["evidence"]["timeline"][-1]["t"] = 210
        data["evidence"]["calibration"]["samples"] = [
            {"t": 100, "cpu_s": 0}, {"t": 140, "cpu_s": 1000},
            {"t": 150, "cpu_s": 1000}, {"t": 210, "cpu_s": 1004}]
        check = wq.evaluate_world_calibration(data)["checks"]["idle_cpu_advanced"]
        self.assertFalse(check["passed"])
        self.assertEqual(60., check["actual"]["wall_s"])
        self.assertEqual(4., check["actual"]["cpu_delta_s"])

    def test_after_walk_and_final_allow_dim_in_world_with_black_floor(self):
        data = self.world_fixture()
        for index in (1, 2):
            frame = data["screenshots"][index]["image"]
            factor = 0.12
            frame["grid"] = [round(v * factor + 0.5 * (index - 1), 2)
                             for v in frame["grid"]]
            frame["mean_luma"] = round(frame["mean_luma"] * factor +
                                       0.5 * (index - 1), 2)
            frame["spread_luma"] = round(frame["spread_luma"] * factor, 2)
        decision = wq.evaluate_world_calibration(data)
        self.assertTrue(decision["checks"]["after_walk_visible"]["passed"])
        self.assertTrue(decision["checks"]["final_visible"]["passed"])
        self.assertEqual("PASS", decision["status"])
        dark = data["screenshots"][2]["image"]
        dark["mean_luma"], dark["spread_luma"] = 0.0, 0.0
        self.assertFalse(wq.evaluate_world_calibration(data)
                         ["checks"]["final_visible"]["passed"])


    def test_calibrated_papyrus_world_pass_all_evidence(self):
        data = self.world_fixture()
        self.assertGreater(wq.grid_luminance_difference(
            data["screenshots"][0]["image"], data["screenshots"][1]["image"]),
            wq.WORLD_MIN_GRID_CHANGE)
        result = wq.evaluate_world_calibration(data)
        self.assertEqual(("PASS", "WORLD_PASS"),
                         (result["status"], result["reason"]))
        self.assertTrue(all(row["passed"] for row in result["checks"].values()))
        self.assertEqual(16, len(result["checks"]))
        self.assertEqual([16, 9], data["screenshots"][0]["image"]["grid_size"])
        self.assertEqual(2304, data["screenshots"][0]["image"]["sample_count"])

    def test_black_or_uniform_arrival_never_passes(self):
        for value in (0, 6, 100):
            with self.subTest(value=value):
                data = self.world_fixture()
                data["screenshots"][0]["image"] = wq.frame_metrics(
                    64, 36, bytes([value, value, value]) * (64 * 36))
                result = wq.evaluate_world_calibration(data)
                self.assertEqual("UNVERIFIED", result["status"])
                self.assertFalse(result["checks"]["arrival_visible"]["passed"])
                self.assertIn("ARRIVAL_VISIBLE", result["reason"])

    def test_identical_and_nearly_identical_walk_frames_fail(self):
        for delta in (0.0, 0.5):
            with self.subTest(delta=delta):
                data = self.world_fixture()
                frame = copy.deepcopy(data["screenshots"][0]["image"])
                frame["grid"] = [v + delta for v in frame["grid"]]
                data["screenshots"][1]["image"] = frame
                result = wq.evaluate_world_calibration(data)
                self.assertFalse(result["checks"]["walk_grid_changed"]["passed"])
                self.assertEqual("UNVERIFIED", result["status"])

    def test_walk_ends_before_the_native_only_perf_extension_and_full_qa_is_never_unattended(self):
        # L1 r21: a regained focus incident during the perf extension was counted as a walk foreground loss
        # (walk_end was marked after the extension) and the full-QA run ended PASS_UNATTENDED.
        src = Path(wq.__file__).read_text(encoding="utf-8")
        body = src[src.index("walk = walk_phase(sender, walk_seconds"):src.index("res[\"walk\"] = {k: walk[k]")]
        self.assertLess(body.index('mark("walk_end")'), body.index('perf_request("perf_sample")'))
        self.assertEqual(1, src.count('mark("walk_end")'))
        self.assertIn('"FULL_QA_ROWS_NOT_RUN"', src)

    def test_refused_walk_is_not_pass(self):
        data = self.world_fixture()
        data["walk"]["refused"] = True
        result = wq.evaluate_world_calibration(data)
        self.assertEqual("PASS_UNATTENDED", result["status"])
        self.assertFalse(result["checks"]["walk_completed"]["passed"])
        self.assertIn("WALK_COMPLETED", result["reason"])

    def test_foreground_lost_mid_walk_even_if_recovered_is_not_pass(self):
        data = self.world_fixture()
        data["evidence"]["foreground"].extend([
            {"t": 83, "skyrim": False}, {"t": 88, "skyrim": True}])
        result = wq.evaluate_world_calibration(data)
        self.assertEqual("PASS_UNATTENDED", result["status"])
        self.assertEqual([83.0],
                         result["checks"]["foreground_entire_walk"]["actual"]["lost_t"])
        self.assertFalse(result["checks"]["foreground_entire_walk"]["passed"])

    def test_a_loss_inside_a_recorded_pause_is_excused_and_passes(self):
        data = self.world_fixture()
        data["evidence"]["foreground"].extend([
            {"t": 83, "skyrim": False}, {"t": 86, "skyrim": True}])
        data["walk"]["interruptions"] = [{"lost_t": 82.6, "back_t": 85.9, "action": "natural",
                                          "walk_action": "forward", "thief_pid": 555}]
        result = wq.evaluate_world_calibration(data)
        self.assertTrue(result["checks"]["foreground_entire_walk"]["passed"])
        self.assertEqual("PASS", result["status"])

    def test_pauses_that_do_not_cover_the_loss_or_run_long_are_not_pass(self):
        cases = {
            "outside": [{"lost_t": 60.0, "back_t": 62.0}],
            "too_long": [{"lost_t": 82.0, "back_t": 82.0 + wq.WALK_FOREGROUND_RETURN_S + 5}],
            "too_many": [{"lost_t": 82.6, "back_t": 85.9}] * (wq.WALK_MAX_INTERRUPTIONS + 1),
            "malformed": [{"lost_t": "x", "back_t": 85.9}, {"lost_t": 82.6, "back_t": 85.9}],
        }
        for name, pauses in cases.items():
            with self.subTest(name=name):
                data = self.world_fixture()
                data["evidence"]["foreground"].extend([
                    {"t": 83, "skyrim": False}, {"t": 86, "skyrim": True}])
                data["walk"]["interruptions"] = pauses
                result = wq.evaluate_world_calibration(data)
                self.assertFalse(result["checks"]["foreground_entire_walk"]["passed"])
                self.assertNotEqual("PASS", result["status"])

    def test_a_pause_does_not_excuse_skyrim_still_lost_at_walk_end(self):
        data = self.world_fixture()
        data["evidence"]["foreground"].append({"t": 83, "skyrim": False})
        data["walk"]["interruptions"] = [{"lost_t": 82.6, "back_t": 85.9}]
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["foreground_entire_walk"]["passed"])

    def test_idle_cpu_flat_not_pass_and_end_sample_required(self):
        for values in ((100, 100, 100), (100, 105, 108)):
            with self.subTest(values=values):
                data = self.world_fixture()
                for sample, value in zip(
                        data["evidence"]["calibration"]["samples"], values):
                    sample["cpu_s"] = value
                if values[-1] != values[0]:
                    data["evidence"]["calibration"]["samples"][-1]["t"] = 130
                result = wq.evaluate_world_calibration(data)
                self.assertFalse(result["checks"]["idle_cpu_advanced"]["passed"])
                self.assertEqual("UNVERIFIED", result["status"])

    def test_new_crash_log_or_dll_dialog_disallows_pass(self):
        for key, value in (("crash", {"log": "new-crash.log"}),
                           ("dialog", {"text": "missing DLL"})):
            with self.subTest(key=key):
                data = self.world_fixture()
                data[key] = value
                result = wq.evaluate_world_calibration(data)
                self.assertFalse(result["checks"]["no_new_crash_or_dialog"]["passed"])
                self.assertEqual("UNVERIFIED", result["status"])

    def test_coc_before_dataloaded_is_unverified(self):
        data = self.world_fixture()
        epoch = dt.datetime.fromisoformat(
            data["evidence"]["launched_at"]).timestamp()
        data["evidence"]["coc_on_load"]["command_at"] = epoch + 5
        data["evidence"]["papyrus_activity"].update(
            coc_at=epoch + 5, burst_at=epoch + 6, followup_at=epoch + 38)
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["coc_after_data_loaded"]["passed"])
        self.assertEqual("UNVERIFIED", result["status"])

    def test_stale_coconload_line_from_previous_launch_is_not_pass(self):
        data = self.world_fixture()
        epoch = dt.datetime.fromisoformat(
            data["evidence"]["launched_at"]).timestamp()
        log = self.ctx.ini / "SKSE" / wq.COC_LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        stale = dt.datetime.fromtimestamp(epoch - 110).strftime("%Y-%m-%d %H:%M:%S")
        log.write_text(f"[{stale}.0] [tid=99] event=COC_SUBMITTED "
                       "command[coc riverwood] execute[true]\n", encoding="utf-8")
        skse = log.with_name("skse64.log")
        fresh = dt.datetime.fromtimestamp(epoch + 17).strftime("%Y-%m-%d %H:%M:%S")
        skse.write_text(f"[{fresh}.0] event=COC_SUBMITTED command[coc riverwood]\n",
                        encoding="utf-8")
        # Old native QA log timestamp is stale; an SKSE log imitation
        # never counts as current COC provenance.
        command = wq.coc_command_time(self.ctx, epoch)
        self.assertEqual(epoch - 110, command)
        data["evidence"]["coc_on_load"]["command_at"] = command
        data["evidence"]["papyrus_activity"].update(
            coc_at=command, burst_at=command + 1, followup_at=command + 30)
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["coc_current_launch"]["passed"])
        self.assertEqual("UNVERIFIED", result["status"])

    def test_main_menu_only_papyrus_log_not_world_signal(self):
        data = self.world_fixture()
        data["evidence"]["papyrus_activity"] = {}
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["papyrus_burst_followup"]["passed"])
        self.assertEqual("UNVERIFIED", result["status"])
        # Reproduce a synthetic main-menu-only Papyrus.0.log: no script lines
        # after COC are allowed to satisfy papyrus_activity_signal.
        papyrus = self.ctx.ini / "Logs" / "Script" / "Papyrus.0.log"
        papyrus.parent.mkdir(parents=True, exist_ok=True)
        since = time.time() - 5
        old = dt.datetime.fromtimestamp(since - 30).strftime("%m/%d/%Y - %I:%M:%S%p")
        papyrus.write_text(f"[{old}] main menu script initialized\n",
                           encoding="utf-8")
        self.assertIsNone(wq.papyrus_activity_signal(self.ctx, since,
                          coc_at=since + 1))

    @staticmethod
    def _quiet_smoke_native_state():
        return {"pid": 4321, "schema": "modops.qa-control.v1", "command": "state",
                "request_id": "a" * 32, "ok": True, "ready": True,
                "control_map_present": True, "movement_controls_enabled": True,
                "menu_blocked": False, "first_person": False, "third_person": True}

    @staticmethod
    def _quiet_smoke_coc(at):
        stamp = dt.datetime.fromtimestamp(at).strftime("%Y-%m-%d %H:%M:%S")
        return {"at": at, "line": f"[{stamp}] [info] event=COC_SUBMITTED command[coc riverwood] execute[true]"}

    def test_quiet_smoke_burst_waits_twenty_seconds_for_guarded_native_readback(self):
        since = float(int(time.time()) - 100)
        command_at, burst_at = since + 17, since + 21
        log = self.ctx.ini / "Logs" / "Script" / "Papyrus.0.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.fromtimestamp(burst_at).strftime("%m/%d/%Y - %I:%M:%S%p")
        log.write_text(f"[{stamp}] a script initialized\n" * 25, encoding="utf-8")
        self.assertIsNone(wq.papyrus_activity_signal(self.ctx, since, coc_at=command_at))
        reply = self._quiet_smoke_native_state()
        command = self._quiet_smoke_coc(command_at)
        read, guard = mock.Mock(return_value=reply), mock.Mock()
        with mock.patch.object(wq, "coc_command_rows", return_value=[command]), \
             mock.patch.object(wq, "require_desktop_lease", return_value=None):
            with mock.patch.object(wq.time, "time", return_value=burst_at + 19.9):
                self.assertIsNone(wq._smoke_papyrus_followup(self.ctx, since, read, guard, 4321))
            read.assert_not_called()
            with mock.patch.object(wq.time, "time", side_effect=[burst_at + 20, burst_at + 20.5]):
                proof = wq._smoke_papyrus_followup(self.ctx, since, read, guard, 4321)
        read.assert_called_once_with()
        refused_read = mock.Mock()
        with mock.patch.object(wq, "coc_command_rows", return_value=[command]), \
             mock.patch.object(wq, "require_desktop_lease", side_effect=wq.DesktopLeaseError("lost lease")), \
             mock.patch.object(wq.time, "time", return_value=burst_at + 20):
            with self.assertRaisesRegex(wq.DesktopLeaseError, "lost lease"):
                wq._smoke_papyrus_followup(self.ctx, since, refused_read, guard, 4321)
        refused_read.assert_not_called()
        self.assertEqual(proof["followup_source"], "native_state")
        self.assertEqual(proof["followup_at"], burst_at + 20.5)
        self.assertEqual(proof["burst_lines"], 25)
        self.assertEqual(proof["native_followup_state"], reply)
        with mock.patch.object(wq, "coc_command_rows", return_value=[command, command]):
            self.assertIsNone(wq._smoke_papyrus_followup(
                self.ctx, since, mock.Mock(side_effect=AssertionError("duplicate COC")),
                mock.Mock(), 4321))

    def test_quiet_smoke_calibration_checks_fresh_state_from_the_same_game(self):
        for field, value in ((None, None), ("pid", 4322), ("menu_blocked", True),
                             ("request_id", "unbound"), ("movement_controls_enabled", False),
                             ("native_followup_started_at", 1700000037),
                             ("native_coc_commands_at_idle", []), ("native_event", "COC_SUBMITTED_FAILED"),
                             ("native_log_timestamp", 1700000016), ("native_recorded_timestamp", 10**400),
                             ("profile_size", 1000),
                             ("profile_size", None), ("profile_size", False)):
            with self.subTest(field=field):
                data = self.world_fixture()
                data["startup"] = {"pid": 4321}
                data["evidence"]["profile_size"] = 0
                activity = data["evidence"]["papyrus_activity"]
                reply = self._quiet_smoke_native_state()
                command = self._quiet_smoke_coc(activity["coc_at"])
                activity.update(followup_source="native_state", native_followup_state=reply,
                                native_followup_started_at=activity["burst_at"] + 20,
                                native_coc_commands_at_idle=[command])
                if field == "native_event":
                    command["line"] = command["line"].replace("COC_SUBMITTED", value)
                elif field == "native_log_timestamp":
                    command["line"] = self._quiet_smoke_coc(value)["line"]
                elif field == "native_recorded_timestamp":
                    command["at"] = value
                elif field == "profile_size":
                    data["evidence"][field] = value
                elif field in ("native_followup_started_at", "native_coc_commands_at_idle"):
                    activity[field] = value
                elif field is not None:
                    reply[field] = value
                decision = wq.evaluate_world_calibration(data)
                self.assertEqual(decision["checks"]["papyrus_burst_followup"]["passed"], field is None)
                self.assertEqual(decision["status"], "PASS" if field is None else "UNVERIFIED")

    def _same_second_smoke_world(self, with_followup=True):
        data = self.world_fixture()
        data["startup"] = {"pid": 4321}
        data["evidence"]["profile_size"] = 0
        activity = data["evidence"]["papyrus_activity"]
        activity["burst_at"] = activity["coc_at"]
        command = self._quiet_smoke_coc(activity["coc_at"])
        if with_followup:
            activity.update(followup_source="native_state",
                            native_followup_state=self._quiet_smoke_native_state(),
                            native_followup_started_at=activity["burst_at"] + 20,
                            native_coc_commands_at_idle=[command])
        return data

    def test_smoke_burst_in_coc_second_passes_with_native_followup(self):
        result = wq.evaluate_world_calibration(self._same_second_smoke_world())
        self.assertTrue(result["checks"]["papyrus_burst_followup"]["passed"])
        self.assertEqual(result["status"], "PASS")

    def test_smoke_burst_in_coc_second_needs_valid_native_followup(self):
        data = self._same_second_smoke_world(with_followup=False)
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["papyrus_burst_followup"]["passed"])
        data = self._same_second_smoke_world()
        data["evidence"]["papyrus_activity"]["native_followup_state"]["pid"] = 4322
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["papyrus_burst_followup"]["passed"])
        data = self._same_second_smoke_world()
        data["evidence"]["profile_size"] = 1000
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["papyrus_burst_followup"]["passed"])

    def test_smoke_native_burst_before_command_still_fails(self):
        data = self._same_second_smoke_world()
        data["evidence"]["papyrus_activity"]["burst_at"] -= 1
        result = wq.evaluate_world_calibration(data)
        self.assertFalse(result["checks"]["papyrus_burst_followup"]["passed"])

    def test_quiet_smoke_replay_cannot_relabel_native_followup_as_script_activity(self):
        for source in (None, "papyrus"):
            with self.subTest(source=source):
                data = self.world_fixture()
                data["startup"] = {"pid": 4321}
                data["evidence"]["profile_size"] = 1000
                activity = data["evidence"]["papyrus_activity"]
                activity.update(native_followup_state=self._quiet_smoke_native_state(),
                                native_followup_started_at=activity["burst_at"] + 20,
                                native_coc_commands_at_idle=[])
                if source is not None:
                    activity["followup_source"] = source
                result = wq.evaluate_world_calibration(data)
                self.assertFalse(result["checks"]["papyrus_burst_followup"]["passed"])
                self.assertEqual(result["status"], "UNVERIFIED")

    def test_same_second_coc_requires_matching_native_world_state(self):
        data = self.world_fixture()
        data['startup'] = {'pid': 4321}
        activity = data['evidence']['papyrus_activity']
        activity['burst_at'] = activity['coc_at']
        reply = {'pid': 4321, 'schema': 'modops.qa-control.v1', 'command': 'state',
                 'request_id': 'a' * 32, 'ok': True, 'ready': True, 'control_map_present': True,
                 'movement_controls_enabled': True, 'menu_blocked': False,
                 'first_person': False, 'third_person': True}
        for change in (None, {'pid': 4322}, {'ready': False}, {'menu_blocked': True},
                       {'movement_controls_enabled': False}, {'third_person': 1}):
            with self.subTest(change=change):
                activity['native_state'] = None if change is None else reply | change
                result = wq.evaluate_world_calibration(data)
                self.assertFalse(result['checks']['papyrus_burst_followup']['passed'])
                self.assertEqual('UNVERIFIED', result['status'])
        activity['native_state'] = reply
        result = wq.evaluate_world_calibration(data)
        self.assertTrue(result['checks']['papyrus_burst_followup']['passed'])
        self.assertEqual('PASS', result['status'])

    def test_absent_capture_and_dead_process_do_not_pass(self):
        for case in ("no_shot", "dead"):
            with self.subTest(case=case):
                data = self.world_fixture()
                if case == "no_shot":
                    data["screenshots"] = []
                else:
                    data["process_alive"] = False
                result = wq.evaluate_world_calibration(data)
                self.assertEqual("UNVERIFIED", result["status"])
                failed = "arrival_visible" if case == "no_shot" else \
                         "process_alive_at_idle_end"
                self.assertFalse(result["checks"][failed]["passed"])

    def test_systemone_advisor_is_always_advisory(self):
        data = self.world_fixture()
        baseline = wq.evaluate_world_calibration(data)
        data["advisor"] = {
            "calls": [{"answers": {"screen": {"choice": "black_or_frozen"}},
                       "error": "synthetic advisor disagrees"}],
            "status": "ERROR", "recommendation": "BLOCK"}
        advisory = wq.evaluate_world_calibration(data)
        self.assertEqual(baseline, advisory)
        self.assertEqual(("PASS", "WORLD_PASS"),
                         (advisory["status"], advisory["reason"]))


class FocusRecoverySmoke(unittest.TestCase):
    """All Win32, clocks and process state injected: never touch real focus."""
    def fixture(self, *, mode="verify"):
        state = {
            "front": {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe",
                      "class": "CASCADIA_HOSTING_WINDOW_CLASS"},
            "last": 100, "uptime": 10000, "alive": True, "attempts": 0,
        }

        class Clock:
            t = 0.0
            callback = None
            def monotonic(self):
                return self.t
            def sleep(self, seconds):
                self.t += seconds
                if self.callback:
                    self.callback(self.t)
        clock = Clock()

        def activate(pid):
            self.assertEqual(4242, pid)
            state["attempts"] += 1
            state["front"] = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}
            return True, None

        recovery = stability.FocusRecovery(
            4242, mode=mode, main_hwnd=lambda _pid: 100,
            foreground=lambda: dict(state["front"]),
            last_input=lambda: state["last"], tick_ms=lambda: state["uptime"],
            activate=activate, alive=lambda _pid: state["alive"],
            clock=clock.monotonic, sleep=clock.sleep)
        return recovery, state, clock

    def test_natural_return_records_event_without_stealing_focus(self):
        recovery, state, clock = self.fixture()
        clock.callback = lambda t: state.update(front={
            "hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}) if t >= .5 else None
        result = recovery.wait(limit_s=3, phase="walk")
        self.assertTrue(result["back"])
        self.assertEqual("natural", result["event"]["action"])
        self.assertEqual("windowsterminal.exe", result["event"]["thief_exe"])
        self.assertEqual(0, state["attempts"])

    def test_quiet_popup_allows_one_attempt_after_one_second(self):
        recovery, state, clock = self.fixture()
        result = recovery.wait(limit_s=3)
        self.assertTrue(result["back"])
        self.assertEqual("recaptured", result["event"]["action"])
        self.assertGreaterEqual(clock.t, 1)
        self.assertEqual(1, state["attempts"])
        self.assertEqual(555, result["event"]["thief_pid"])
        self.assertFalse(result["event"]["owner_input"])

    def test_physical_input_since_loss_refuses_activation(self):
        recovery, state, clock = self.fixture()
        clock.callback = lambda t: state.update(last=110) if t >= .5 else None
        out = recovery.wait(limit_s=2)
        self.assertEqual("refused", out["event"]["action"])
        self.assertEqual("owner_input", out["event"]["reason"])
        self.assertEqual(0, state["attempts"])

    def test_user_input_already_detected_at_loss_refuses_activation(self):
        recovery, state, clock = self.fixture()
        out = recovery.wait(limit_s=1.5, owner_input_at_loss=True)
        self.assertEqual("owner_input", out["event"]["reason"])
        self.assertEqual(0, state["attempts"])

    def test_uac_system_and_unknown_windows_never_recaptured(self):
        for exe, cls in (("consent.exe", "#32770"), ("explorer.exe", "CabinetWClass"),
                         ("credentialuibroker.exe", "CredentialUI"),
                         ("applicationframehost.exe", "ApplicationFrameWindow"),
                         (None, "some_class"), ("windowsterminal.exe", None)):
            recovery, state, _ = self.fixture()
            state["front"].update(exe=exe, **{"class": cls})
            out = recovery.wait(limit_s=2)
            self.assertEqual("refused", out["event"]["action"])
            self.assertEqual(0, state["attempts"])

    def test_same_pid_dialog_is_never_selected_or_recaptured(self):
        recovery, state, _ = self.fixture()
        state["front"] = {"hwnd": 200, "pid": 4242, "exe": "skyrimse.exe", "class": "#32770"}
        out = recovery.wait(limit_s=2)
        self.assertEqual("unsafe_foreground", out["event"]["reason"])
        self.assertEqual(0, state["attempts"])

    def test_rapid_reloss_disables_the_remainder_of_launch(self):
        recovery, state, clock = self.fixture()
        self.assertEqual("recaptured", recovery.wait(limit_s=3)["event"]["action"])
        clock.t += 0.3
        state["front"] = {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe",
                          "class": "terminal"}
        second = recovery.wait(limit_s=1)
        self.assertFalse(second["back"])
        self.assertTrue(recovery.disabled)
        self.assertEqual("rapid_reloss", second["event"]["reason"])
        self.assertEqual(1, state["attempts"])

    def test_fourth_verify_incident_never_attempts_activation(self):
        recovery, state, clock = self.fixture()
        for _ in range(3):
            clock.callback = lambda t: state.update(front={
                "hwnd": 100, "pid": 4242, "exe": "skyrimse.exe",
                "class": "Skyrim"}) if t - int(t) >= .5 else None
            # Simpler explicit return through an injected timer.
            base = clock.t
            clock.callback = lambda t, base=base: state.update(front={
                "hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}) if t >= base + .5 else None
            self.assertTrue(recovery.wait(limit_s=1)["back"])
            state["front"] = {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe",
                              "class": "terminal"}
            clock.t += 3
        clock.callback = None
        fourth = recovery.wait(limit_s=2)
        self.assertEqual("verify_incident_limit", fourth["event"]["reason"])
        self.assertEqual(0, state["attempts"])

    def test_activation_refused_never_loops(self):
        recovery, state, _ = self.fixture()
        def refused(_pid):
            state["attempts"] += 1
            return False, "WINDOWS_REFUSED"
        recovery._activate = refused
        out = recovery.wait(limit_s=2)
        self.assertFalse(out["back"])
        self.assertEqual("WINDOWS_REFUSED", out["event"]["reason"])
        self.assertEqual(1, state["attempts"])

    def test_failed_alt_attempt_keeps_original_failure_not_owner_input(self):
        recovery, state, _clock = self.fixture()
        def refused(_pid):
            state["attempts"] += 1
            state["last"] = 105  # simulated synthetic Alt tap changes the input tick
            return False, "WINDOWS_REFUSED", "alt_tap"
        recovery._activate = refused
        out = recovery.wait(limit_s=3)
        self.assertFalse(out["back"])
        self.assertEqual("WINDOWS_REFUSED", out["event"]["reason"])
        self.assertEqual("alt_tap", out["event"]["activation_input"])
        self.assertFalse(out["event"]["owner_input"])
        self.assertEqual(1, state["attempts"])

    def test_successful_activation_reports_no_input_when_direct(self):
        recovery, state, _ = self.fixture()
        out = recovery.wait(limit_s=3)
        self.assertTrue(out["back"])
        self.assertEqual("none", out["event"]["activation_input"])
        self.assertEqual(1, state["attempts"])

    def test_low_level_activation_tries_no_input_before_one_alt_fallback(self):
        def simulate(*, direct=False, retry=False, interference=None,
                     authorized=True):
            state = {"hwnd": 200, "tick": 100, "calls": 0}
            user32 = mock.Mock()

            def set_front(hwnd):
                self.assertEqual(100, hwnd)
                state["calls"] += 1
                if direct or (retry and state["calls"] == 2):
                    state["hwnd"] = hwnd
                if interference == "foreign_window":
                    state["hwnd"] = 300
                if interference == "physical_input":
                    state["tick"] = 101

            def key(vk, scan, flags, extra):
                self.assertEqual(0x12, vk)
                state["tick"] = 105  # synthetic Alt changes GetLastInputInfo
            user32.SetForegroundWindow.side_effect = set_front
            user32.keybd_event.side_effect = key
            trace = {}
            with mock.patch.object(stability, "_skyrim_hwnd", return_value=100), \
                 mock.patch.object(stability, "_window_pid",
                                   side_effect=lambda h: 4242 if h == 100 else 555), \
                 mock.patch.object(stability, "_foreground_hwnd",
                                   side_effect=lambda: state["hwnd"]), \
                 mock.patch.object(stability, "_last_input_tick",
                                   side_effect=lambda: state["tick"]):
                outcome = stability._foreground_skyrim(4242, trace=trace, user32=user32,
                                                       allow_alt=authorized)
            return outcome, trace, state, user32

        result, trace, state, user32 = simulate(direct=True)
        self.assertEqual((True, None), result)
        self.assertEqual("none", trace["activation_input"])
        self.assertEqual(1, state["calls"])
        user32.keybd_event.assert_not_called()

        # A diagnostic caller without D4 authorization never sends Alt.
        result, trace, state, user32 = simulate(authorized=False)
        self.assertFalse(result[0])
        self.assertEqual("none", trace["activation_input"])
        self.assertEqual(1, state["calls"])
        user32.keybd_event.assert_not_called()

        result, trace, state, user32 = simulate(retry=True)
        self.assertEqual((True, None), result)
        self.assertEqual("alt_tap", trace["activation_input"])
        self.assertEqual(2, state["calls"])
        self.assertEqual([0, 2], [a.args[2] for a in user32.keybd_event.call_args_list])

        result, trace, state, user32 = simulate()
        self.assertFalse(result[0])
        self.assertEqual("alt_tap", trace["activation_input"])
        self.assertEqual(2, state["calls"])
        self.assertEqual(2, user32.keybd_event.call_count)

        for interference in ("foreign_window", "physical_input"):
            with self.subTest(interference=interference):
                result, trace, state, user32 = simulate(interference=interference)
                self.assertFalse(result[0])
                self.assertEqual("none", trace["activation_input"])
                self.assertEqual(1, state["calls"])
                user32.keybd_event.assert_not_called()

    def test_d4_denial_never_invokes_activator_or_alt(self):
        for situation in ("owner", "credential", "appframe", "dialog",
                          "unknown", "disabled", "rapid", "limit"):
            with self.subTest(situation=situation):
                recovery, state, _clock = self.fixture()
                if situation == "credential":
                    state["front"]["exe"] = "credentialuibroker.exe"
                elif situation == "appframe":
                    state["front"]["exe"] = "applicationframehost.exe"
                elif situation == "dialog":
                    state["front"].update(pid=4242, **{"class": "#32770"})
                elif situation == "unknown":
                    state["front"]["exe"] = None
                elif situation == "disabled":
                    recovery.disabled = True
                elif situation == "rapid":
                    recovery._recovered_at = 0.0
                elif situation == "limit":
                    recovery.events = [{}, {}, {}]
                recovery._activate = mock.Mock(
                    side_effect=AssertionError("activator/Alt must never run"))
                out = recovery.wait(limit_s=1.5,
                                    owner_input_at_loss=situation == "owner")
                self.assertFalse(out["back"])
                recovery._activate.assert_not_called()
                self.assertEqual("none", out["event"]["activation_input"])

    def test_process_exit_during_pause_stops_recovery(self):
        recovery, state, clock = self.fixture()
        clock.callback = lambda t: state.update(alive=False) if t >= .5 else None
        out = recovery.wait(limit_s=5)
        self.assertEqual("PROCESS_EXIT", out["failure"])
        self.assertEqual(0, state["attempts"])

    def test_play_guardian_cooldown_and_exit(self):
        recovery, state, clock = self.fixture(mode="play")
        self.assertTrue(recovery.wait(limit_s=3)["back"])
        clock.t += 4
        state["front"] = {"hwnd": 200, "pid": 555, "exe": "windowsterminal.exe",
                          "class": "terminal"}
        out = recovery.wait(limit_s=2)
        self.assertEqual("play_cooldown", out["event"]["reason"])
        self.assertEqual(1, state["attempts"])
        # A thread never outlives its owned game process.
        sequence = iter([{4242}, set()])
        guardian = stability.PlayFocusGuardian(
            4242, recovery=recovery, pids=lambda: next(sequence, set()), poll_s=0)
        guardian.run()
        guardian.stop()
        self.assertIsNone(guardian._thread)

    def test_play_owner_alt_tabs_then_reads_for_120_seconds_one_incident(self):
        recovery, state, clock = self.fixture(mode="play")
        state["front"] = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe",
                          "class": "Skyrim"}
        foreign = {"hwnd": 200, "pid": 555, "exe": "browser.exe",
                   "class": "Chrome_WidgetWin_1"}

        def advance(t):
            state["uptime"] = 10000 + int(t * 1000)
            if t >= 5:
                state["front"] = foreign
                state["last"] = 15000  # real owner input exactly when focus is lost
        clock.callback = advance

        class SimulatedStop:
            def is_set(self):
                return clock.t >= 125

            def wait(self, seconds):
                clock.sleep(max(seconds, .5))

        guardian = stability.PlayFocusGuardian(
            4242, recovery=recovery, pids=lambda: {4242}, poll_s=.5)
        guardian._stop = SimulatedStop()
        guardian.run()  # deterministic fake clock, no threads or real windows
        self.assertGreaterEqual(clock.t, 125)
        self.assertEqual(0, state["attempts"])
        self.assertEqual(1, len(recovery.events))
        self.assertTrue(recovery.events[0]["owner_input"])
        self.assertEqual("owner_input", recovery.events[0]["reason"])
        self.assertEqual("refused", recovery.events[0]["action"])

    def test_play_late_owner_return_closes_the_original_loss_event(self):
        recovery, state, clock = self.fixture(mode="play")
        game = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe", "class": "Skyrim"}
        browser = {"hwnd": 200, "pid": 555, "exe": "browser.exe",
                   "class": "Chrome_WidgetWin_1"}
        state["front"] = game

        def advance(t):
            state["uptime"] = 10000 + int(t * 1000)
            if 5 <= t < 125:
                state["front"], state["last"] = browser, 15000
            elif t >= 125:
                state["front"] = game
        clock.callback = advance

        class FakeStop:
            def is_set(self):
                return clock.t >= 130
            def wait(self, interval):
                clock.sleep(max(.5, interval))

        guardian = stability.PlayFocusGuardian(
            4242, recovery=recovery, pids=lambda: {4242}, poll_s=.5)
        guardian._stop = FakeStop()
        guardian.run()
        self.assertEqual(1, len(recovery.events))
        incident = recovery.events[0]
        self.assertTrue(incident["owner_input"])
        self.assertEqual("owner_input", incident["reason"])
        self.assertEqual("refused", incident["action"])
        self.assertGreaterEqual(incident["back_t"], 125)
        self.assertTrue(incident["returned_after_refusal"])
        self.assertEqual(0, state["attempts"])

    def test_event_memory_caps_at_last_fifty_records(self):
        recovery, state, clock = self.fixture(mode="play")
        state["front"] = {"hwnd": 100, "pid": 4242, "exe": "skyrimse.exe",
                          "class": "Skyrim"}
        for index in range(65):
            clock.t = float(index)
            self.assertTrue(recovery.wait(limit_s=0)["back"])
        self.assertEqual(50, len(recovery.events))
        self.assertEqual(15, recovery.events[0]["lost_t"])
        self.assertEqual(64, recovery.events[-1]["lost_t"])

    def test_hwnd_guard_refuses_same_pid_dialog_and_different_pid(self):
        for foreground_pid, hwnd in ((4242, 200), (9999, 100)):
            events = []
            sender = wq.InputSender(
                4242, foreground_pid=lambda: foreground_pid,
                foreground_hwnd=lambda: hwnd, main_hwnd=lambda _pid: 100,
                last_input=lambda: 101,
                send_scan=lambda code, up: events.append(("key", code, up)),
                send_mouse=lambda dx, dy: events.append(("mouse", dx, dy)),
                sleep=lambda _: None)
            with self.assertRaises(wq.ForegroundLost):
                sender.key("W")
            with self.assertRaises(wq.ForegroundLost):
                sender.mouse(10, 0)
            self.assertEqual([], events)

    def test_held_key_released_when_main_hwnd_loses_focus(self):
        events = []
        state = {"hwnd": 100}
        sender = wq.InputSender(
            4242, foreground_pid=lambda: 4242,
            foreground_hwnd=lambda: state["hwnd"], main_hwnd=lambda _pid: 100,
            last_input=lambda: 101,
            send_scan=lambda code, up: events.append((code, up)),
            send_mouse=lambda *_: None,
            sleep=lambda _: state.update(hwnd=200))
        with self.assertRaises(wq.ForegroundLost):
            sender.key("W", hold_ms=300)
        self.assertEqual([(0x11, False), (0x11, True)], events)


class PerProcessDpiAndForegroundOwnerTests(WorldQaSmoke):
    def test_game_launch_env_sets_highdpiaware_only_on_child_copy(self):
        import modops_shared
        with mock.patch.dict(os.environ, {}, clear=True):
            env = modops_shared.game_launch_env()
            self.assertEqual("HighDpiAware", env["__COMPAT_LAYER"])
            self.assertNotIn("__COMPAT_LAYER", os.environ)
        with mock.patch.dict(os.environ, {"__COMPAT_LAYER": "RunAsInvoker HIGHDPIAWARE"}, clear=True):
            env = modops_shared.game_launch_env()
            self.assertEqual("RunAsInvoker HIGHDPIAWARE", env["__COMPAT_LAYER"])
        env = modops_shared.game_launch_env({"__COMPAT_LAYER": "Win8RTM", "KEEP": "1"})
        self.assertEqual("Win8RTM HighDpiAware", env["__COMPAT_LAYER"])
        self.assertEqual("1", env["KEEP"])

    def test_game_launchers_pass_per_process_highdpiaware_env(self):
        self.ctx._go_launch_budget = mock.Mock(launch_attempts=0, game_pids=set())
        with mock.patch.dict(os.environ, {}, clear=True):
            # 1. modops_worldqa._run
            st = mock.Mock()
            st.skyrim_pids.return_value = set()
            st.latest_crash.return_value = None
            st.stop_owned_skyrim.return_value = []
            mo2 = mock.Mock()
            mo2.poll.return_value = 0
            clock = [0.0]
            def tick():
                clock[0] += 100.0
                return clock[0]
            res = wq._base_result()
            with mock.patch.object(modops, "skyrim_running", return_value=False), \
                 mock.patch.object(wq.subprocess, "Popen", return_value=mo2) as popen_wq, \
                 mock.patch.object(wq.time, "monotonic", side_effect=tick), \
                 mock.patch.object(wq.time, "sleep", return_value=None):
                wq._run(self.ctx, st, res, walk_seconds=0, idle_seconds=0,
                        screenshots=False, run_dir=self.base)
            self.assertEqual("HighDpiAware", popen_wq.call_args.kwargs["env"]["__COMPAT_LAYER"])
            self.assertNotIn("__COMPAT_LAYER", os.environ)

            # 2. modops.launch
            pids = iter((set(), {99}, {99}, set()))
            t = [0.0]
            def mono():
                t[0] += 31.0
                return t[0]
            with mock.patch.object(modops, "skyrim_running", return_value=False), \
                 mock.patch.object(modops, "game_save_backup"), \
                 mock.patch.object(modops, "game_launch_claim"), \
                 mock.patch.object(modops, "game_pid_observed"), \
                 mock.patch.object(wq, "restore_stale_overrides"), \
                 mock.patch.object(wq, "prepare_plain_launch_qa", return_value={}), \
                 mock.patch.object(stability, "skyrim_pids", side_effect=lambda: next(pids, set())), \
                 mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
                 mock.patch.object(stability, "stop_owned_skyrim"), \
                 mock.patch.object(modops.subprocess, "Popen", return_value=mo2) as popen_launch, \
                 mock.patch.object(modops.time, "monotonic", side_effect=mono), \
                 mock.patch.object(modops.time, "sleep", return_value=None):
                self.assertTrue(modops.launch(self.ctx, keep_open=False))
            self.assertEqual("HighDpiAware", popen_launch.call_args.kwargs["env"]["__COMPAT_LAYER"])
            self.assertNotIn("__COMPAT_LAYER", os.environ)

            # 3. modops_stability.live_soak_probe
            with mock.patch.object(stability, "skyrim_pids", return_value=set()), \
                 mock.patch.object(modops, "skyrim_running", return_value=True), \
                 mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
                 mock.patch.object(stability, "latest_crash", return_value=None), \
                 mock.patch.object(stability, "stop_owned_skyrim"), \
                 mock.patch.object(stability, "_data_loaded", return_value=True), \
                 mock.patch.object(stability, "MENU_SETTLE", 0), \
                 mock.patch.object(stability.time, "sleep"), \
                 mock.patch.object(stability.subprocess, "Popen", return_value=mo2) as popen_soak:
                stability.live_soak_probe(self.ctx, minutes=1)
            self.assertEqual("HighDpiAware", popen_soak.call_args.kwargs["env"]["__COMPAT_LAYER"])
            self.assertNotIn("__COMPAT_LAYER", os.environ)

    def test_foreground_loss_records_stealing_window_owner(self):
        self.assertIn("title", stability._foreground_window_info() if os.name == "nt"
                      else {"title": None})
        state = {"front": True, "launched": False, "sleeps": 0}
        st = mock.Mock()
        st.skyrim_pids.side_effect = lambda: {4242} if state["launched"] else set()
        st.skyrim_dll_dialog.return_value = None
        st.latest_crash.return_value = None
        st._data_loaded.side_effect = [False, True]
        st._process_cpu_seconds.return_value = 5.0
        st.MENU_TIMEOUT, st.MENU_SETTLE = 5, 0
        st._foreground_window_info.return_value = {
            "hwnd": 777, "pid": 8888, "exe": "powershell.exe",
            "class": "ConsoleWindowClass", "title": "Windows PowerShell",
        }
        focus = mock.Mock(events=[], is_front=mock.Mock(return_value=False),
                          wait=mock.Mock(return_value={"back": False, "failure": None, "event": {}}))
        st.FocusRecovery.return_value = focus
        watch = mock.Mock(poll=mock.Mock(return_value=False), evidence=mock.Mock(return_value={"done": False, "events": []}))
        mo2 = mock.Mock(poll=mock.Mock(return_value=0))
        res = wq._base_result()
        res["evidence"]["skylink_qa"] = {"status": "disabled"}

        def popen_launch(*_a, **_kw):
            state["launched"] = True
            return mo2

        def fake_sleep(_s):
            state["sleeps"] += 1
            if state["sleeps"] >= 2:
                state["front"] = False

        with mock.patch.object(modops, "skyrim_running", side_effect=lambda: state["launched"]), \
             mock.patch.object(modops, "game_launch_claim"), \
             mock.patch.object(modops, "game_pid_observed"), \
             mock.patch.object(wq.subprocess, "Popen", side_effect=popen_launch), \
             mock.patch.object(wq, "SignalWatch", return_value=watch), \
             mock.patch.object(wq, "InputSender", return_value=mock.Mock()), \
             mock.patch("modops_ime.GameImeGuard", return_value=mock.Mock(last={"status": "IME_CLOSED"}, ensure=mock.Mock(return_value={"status": "IME_CLOSED"}))), \
             mock.patch.object(wq, "_skyrim_hwnd", return_value=100), \
             mock.patch.object(wq, "_foreground_pid", side_effect=lambda: 4242 if state["front"] else 8888), \
             mock.patch.object(wq, "_foreground_hwnd", side_effect=lambda: 100 if state["front"] else 777), \
             mock.patch.object(wq, "coc_plugin_evidence", return_value={"loaded": True}), \
             mock.patch.object(wq, "coc_command_failure", return_value=None), \
             mock.patch.object(wq, "_papyrus_marker", return_value=None), \
             mock.patch.object(wq, "_coc_log_lines", return_value=[]), \
             mock.patch.object(wq, "papyrus_activity_signal", return_value=None), \
             mock.patch.object(wq, "WORLD_TIMEOUT", 0.01), \
             mock.patch.object(wq.time, "sleep", side_effect=fake_sleep):
            wq._run(self.ctx, st, res, walk_seconds=0, idle_seconds=0,
                    screenshots=False, run_dir=self.base)
        fg = res["evidence"]["foreground"]
        self.assertEqual([True, False], [row["skyrim"] for row in fg])
        self.assertEqual(
            {"title": "Windows PowerShell", "pid": 8888, "exe": "powershell.exe",
             "class": "ConsoleWindowClass", "hwnd": 777},
            fg[1]["owner"],
        )


if __name__ == "__main__":
    unittest.main()
