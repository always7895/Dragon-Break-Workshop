import json
import os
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
            with wq.ProfileIni(ini, wq.ini_overrides("ini")["Skyrim.ini"]):
                text = ini.read_text(encoding="utf-8")
                self.assertIn("sStartingConsoleCommand = coc riverwood", text)
                self.assertIn("bEnableLogging = 1", text)
                self.assertIn("sLanguage=ENGLISH", text)
                raise RuntimeError("probe crashed")
        self.assertEqual(original, ini.read_bytes())
        self.assertEqual([], [p.name for p in ini.parent.glob("*.modops-worldqa*")])

    def test_absent_ini_is_removed_again(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        with wq.ProfileIni(ini, wq.ini_overrides("ini")["Skyrim.ini"]):
            self.assertTrue(ini.is_file())
        self.assertFalse(ini.exists())
        self.assertEqual([], [p.name for p in ini.parent.glob("*.modops-worldqa*")])

    def test_a_killed_run_is_repaired_by_the_next_restore(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        ini.write_bytes(b"[Papyrus]\nbEnableLogging=0\n")  # prefs is absent
        for name, settings in wq.ini_overrides("ini").items():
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
                wq.ProfileIni(ini, wq.ini_overrides("ini")["Skyrim.ini"]).__enter__()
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
                wq.ProfileIni(ini, wq.ini_overrides("ini")["Skyrim.ini"]).__enter__()
        self.assertEqual(["Skyrim.ini"], wq.restore_stale_overrides(self.ctx.profile_dir))
        self.assertEqual(original, ini.read_bytes())


class ScenarioSmoke(unittest.TestCase):
    def test_ini_mode_types_only_coc_riverwood_and_enables_papyrus_logging(self):
        skyrim = wq.ini_overrides("ini")["Skyrim.ini"]
        self.assertEqual("coc riverwood", skyrim[("General", "sStartingConsoleCommand")])
        self.assertEqual("1", skyrim[("Papyrus", "bEnableLogging")])
        self.assertEqual({("General", "sStartingConsoleCommand"), ("Papyrus", "bEnableLogging")}, set(skyrim))

    def test_console_mode_never_sets_the_startup_command(self):
        self.assertNotIn(("General", "sStartingConsoleCommand"), wq.ini_overrides("console")["Skyrim.ini"])

    def test_qa_launch_stops_autosaves_and_never_redirects_the_save_path(self):
        overrides = wq.ini_overrides("ini")
        prefs = overrides["SkyrimPrefs.ini"]
        self.assertEqual("0", prefs[("MAIN", "bSaveOnTravel")])
        self.assertEqual("0", prefs[("MAIN", "bSaveOnRest")])
        self.assertGreater(float(prefs[("SaveGame", "fAutosaveEveryXMins")]), 1000)
        self.assertFalse(any(k[1].casefold() == "slocalsavepath" for s in overrides.values() for k in s))

    def test_startup_command_is_typeable_for_the_keyboard_path(self):
        self.assertTrue(all(ch in wq.TYPE_SCAN for ch in wq.STARTUP_COMMAND.lower()))
        self.assertNotIn(";", wq.STARTUP_COMMAND)


class GuardSmoke(unittest.TestCase):
    def sender(self, foreground, layout=0x0409):
        events, sleeps = [], []
        sender = wq.InputSender(4242, foreground_pid=lambda: foreground, foreground_layout=lambda: layout,
                                send_scan=lambda code, up: events.append(("key", code, up)),
                                send_mouse=lambda dx, dy: events.append(("mouse", dx, dy)),
                                sleep=sleeps.append)
        sender.sleeps = sleeps
        return sender, events

    def test_nothing_is_sent_while_another_window_is_foreground(self):
        sender, events = self.sender(foreground=999)
        for action in (lambda: sender.key("W"), lambda: sender.mouse(100, 0),
                       lambda: sender.chord(["W", "LShift"], 100),
                       lambda: sender.type_text("coc"),
                       lambda: sender.console(["coc riverwood"])):
            with self.assertRaises(wq.ForegroundLost):
                action()
        self.assertEqual([], events)
        self.assertEqual(0, sender.sent)

    def test_nothing_is_sent_when_no_window_is_foreground(self):
        sender, events = self.sender(foreground=None)
        with self.assertRaises(wq.ForegroundLost):
            sender.key("Enter")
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

    def test_typed_character_and_shift_are_released_when_interrupted(self):
        sender, events = self.sender(foreground=4242)
        sender._sleep = mock.Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            sender.type_text("c")
        self.assertEqual([("key", 0x2E, False), ("key", 0x2E, True)], events)
        events.clear()
        with mock.patch.dict(wq.TYPE_SCAN, {"!": (0x02, True)}):
            with self.assertRaises(KeyboardInterrupt):
                sender.type_text("!")
        self.assertEqual([("key", 0x2A, False), ("key", 0x02, False), ("key", 0x02, True), ("key", 0x2A, True)],
                         events)

    def test_focus_lost_mid_chord_start_still_releases_the_pressed_key(self):
        sender, events = self.sender(foreground=4242)
        focus = iter([4242, 999])
        sender._foreground_pid = lambda: next(focus)
        with self.assertRaises(wq.ForegroundLost):
            sender.chord(["W", "LShift"], 100)
        self.assertEqual([("key", 0x11, False), ("key", 0x11, True)], events)

    def test_console_refuses_every_non_english_layout_before_any_key(self):
        for layout in (0x0404, 0x0804, None):  # Chinese (Taiwan, PRC) IME layouts, unknown
            sender, events = self.sender(foreground=4242, layout=layout)
            with self.assertRaises(wq.ImeActive):
                sender.console(["coc riverwood"])
            self.assertEqual([], events)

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

    def test_console_types_under_every_english_layout_and_does_not_close_the_console_again(self):
        for layout in (0x0409, 0x0809, 0x0C09):
            sender, events = self.sender(foreground=4242, layout=layout)
            sender.console(["coc riverwood"])
            downs = [code for _k, code, up in events if not up]
            self.assertEqual(0x29, downs[0])
            self.assertEqual([0x29], [d for d in downs if d == 0x29])  # ~ once: coc closes the console
            self.assertEqual(0x1C, downs[-1])
            self.assertEqual(len(downs), len([e for e in events if e[2]]))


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

    def run_probe(self, *, pids, foreground=4242, layout=0x0409, signal=True, crash=None, mode="ini",
                  dialog=None, calibrated=False, loaded=True, forbid_win32=False, dump_files=None,
                  stop=None, walk_hook=None):
        calls = {"scan": [], "mouse": []}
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
            mock.patch.object(wq, "_foreground_layout", return_value=layout),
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
        result = wq.live_world_probe(self.ctx, mode=mode, walk_seconds=7, idle_seconds=0,
                                     screenshots=False)
        return result, calls

    def assert_inis_restored(self):
        for name in wq.PROFILE_INIS:
            self.assertFalse((self.ctx.profile_dir / name).exists())
        self.assertEqual([], [p.name for p in self.ctx.profile_dir.glob("*.modops-worldqa*")])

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
        labels = {s["label"] for s in result["evidence"]["calibration"]["samples"]}
        self.assertTrue({"menu", "signal", "final"} <= labels)
        self.assertEqual([True], [f["skyrim"] for f in result["evidence"]["foreground"]])
        timeline = [e["event"] for e in result["evidence"]["timeline"]]
        self.assertEqual(["skyrim_started", "data_loaded", "menu_settled", "startup_command_from_ini",
                          "world_signal", "walk_start", "walk_end", "idle_end"], timeline)
        self.assertIn("launched_at", result["evidence"])
        self.assertEqual({"done": True, "events": []}, result["evidence"]["papyrus"])
        self.assertEqual("forward", result["walk"]["log"][0]["action"])
        self.assertEqual("DONE", result["walk"]["status"])
        self.assert_inis_restored()

    def test_calibrated_signal_and_a_surviving_walk_pass(self):
        result, _calls = self.run_probe(pids=lambda: {4242}, calibrated=True)
        self.assertEqual(("PASS", "ALIVE"), (result["status"], result["reason"]))
        self.assertTrue(result["verified"])

    def test_no_signal_is_a_timeout_not_a_crash_and_sends_no_input_in_ini_mode(self):
        result, calls = self.run_probe(pids=lambda: {4242}, signal=False, calibrated=True)
        self.assertEqual(("UNVERIFIED", "WORLD_TIMEOUT"), (result["status"], result["reason"]))
        self.assertFalse(result["crashed"])
        self.assertEqual({"scan": [], "mouse": []}, calls)
        self.assert_inis_restored()

    def test_not_foreground_in_ini_mode_still_waits_for_the_world_and_only_skips_the_walk(self):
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

    def test_console_mode_without_foreground_sends_nothing(self):
        result, calls = self.run_probe(pids=lambda: {4242}, foreground=999, mode="console")
        self.assertEqual("NOT_FOREGROUND", result["reason"])
        self.assertEqual({"scan": [], "mouse": []}, calls)

    def test_console_mode_with_an_ime_layout_sends_nothing(self):
        result, calls = self.run_probe(pids=lambda: {4242}, layout=0x0404, mode="console")
        self.assertEqual(("UNVERIFIED", "IME_ACTIVE"), (result["status"], result["reason"]))
        self.assertEqual({"scan": [], "mouse": []}, calls)

    def test_console_mode_types_the_command_once_without_ini_typing(self):
        result, calls = self.run_probe(pids=lambda: {4242}, mode="console")
        self.assertEqual("WORLD_UNCALIBRATED", result["reason"])
        self.assertEqual(0x29, calls["scan"][0][0])
        typed = [code for code, up in calls["scan"][:30] if not up]  # the console takes exactly 30 events
        self.assertEqual([0x29, 0x2E, 0x18, 0x2E, 0x39, 0x13, 0x17, 0x2F, 0x12, 0x13, 0x11, 0x18, 0x18, 0x20,
                          0x1C], typed)  # ~ c o c <space> r i v e r w o o d Enter, no closing ~
        self.assertNotIn(0x29, [code for code, up in calls["scan"][30:] if not up])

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


class StallEvidenceSmoke(WorldQaSmoke):
    def run_stall(self, foreground):
        """stall_evidence with a sender whose foreground answers come from `foreground` (then the last)."""
        scans, answers = [], list(foreground)
        sender = wq.InputSender(4242, foreground_pid=lambda: answers.pop(0) if len(answers) > 1 else answers[0],
                                foreground_layout=lambda: 0x0409,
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
    def test_stalled_startup_command_retries_with_console_and_backs_up_saves_each_launch(self):
        outcomes = iter([{"reason": "WORLD_TIMEOUT", "status": "UNVERIFIED", "evidence": {}},
                         {"reason": "WORLD_UNCALIBRATED", "status": "UNVERIFIED", "evidence": {"x": 1}}])
        modes = []

        def probe(_ctx, mode, **_k):
            modes.append(mode)
            return dict(next(outcomes))
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(wq, "_foreground_layout", return_value=0x0409), \
             mock.patch.object(modops, "backup_saves") as backup:
            result = wq.world_qa(self.ctx)
        self.assertEqual(["ini", "console"], modes)
        self.assertEqual(2, backup.call_count)
        self.assertEqual("WORLD_UNCALIBRATED", result["reason"])
        self.assertEqual("ini: WORLD_TIMEOUT, console: WORLD_UNCALIBRATED", wq.attempt_chain(result))
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual("WORLD_UNCALIBRATED", saved["reason"])
        self.assertEqual({"x": 1}, saved["attempts"][1]["evidence"])
        self.assertEqual(["modops-world.json"], [p.name for p in self.ctx.profile_dir.glob("modops-world*.json")])

    def test_a_real_crash_or_an_input_refusal_is_not_retried(self):
        for reason, status in (("NEW_CRASH_LOG", "CRASH"), ("NOT_FOREGROUND", "UNVERIFIED"),
                               ("IME_ACTIVE", "UNVERIFIED")):
            modes = []

            def probe(_ctx, mode, **_k):
                modes.append(mode)
                return {"reason": reason, "status": status, "evidence": {}}
            with mock.patch.object(wq, "live_world_probe", probe), \
                 mock.patch.object(modops, "backup_saves"):
                result = wq.world_qa(self.ctx)
            self.assertEqual(["ini"], modes, reason)
            self.assertEqual(status, result["status"])

    def test_the_console_retry_follows_only_a_world_timeout_under_an_english_layout(self):
        for reason, layout, expected in (("WORLD_TIMEOUT", 0x0409, ["ini", "console"]),
                                         ("WORLD_TIMEOUT", 0x0404, ["ini"]),
                                         ("WORLD_TIMEOUT", None, ["ini"]),
                                         ("MAIN_MENU_TIMEOUT", 0x0409, ["ini"])):
            modes = []

            def probe(_ctx, mode, **_k):
                modes.append(mode)
                return {"reason": reason, "status": "UNVERIFIED", "evidence": {}}
            with self.subTest(reason=reason, layout=layout):
                with mock.patch.object(wq, "live_world_probe", probe), \
                     mock.patch.object(wq, "_foreground_layout", return_value=layout), \
                     mock.patch.object(modops, "backup_saves"):
                    result = wq.world_qa(self.ctx)
                self.assertEqual(expected, modes)
                self.assertEqual(len(expected) == 1 and reason == "WORLD_TIMEOUT",
                                 "retry_skipped" in result["attempts"][0])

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

    def test_tune_and_soak_restore_a_stale_override_first_but_a_dry_run_writes_nothing(self):
        import argparse
        ini = self.ctx.profile_dir / "Skyrim.ini"
        original = b"[Papyrus]\nbEnableLogging=0\n"
        seen = []

        def record(*_a, **_k):
            seen.append(ini.read_bytes())
            return {"status": "PASS"}
        for command, dry, restored in (("tune", True, False), ("tune", False, True), ("soak", False, True)):
            ini.write_bytes(original)
            wq.ProfileIni(ini, {("Papyrus", "bEnableLogging"): "1"}).__enter__()  # killed run
            args = argparse.Namespace(**vars(self.args), command=command, fps=None, vrr=None, minutes=1,
                                      qa_save=None)
            args.dry_run = dry
            seen.clear()
            with mock.patch.object(modops, "require_owned_profile"), \
                 mock.patch.object(stability, command, record), \
                 mock.patch("builtins.print"):
                modops.run_scale_command(args)
            self.assertEqual([restored], [seen[0] == original], (command, dry))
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

    def test_an_aborted_world_qa_still_writes_the_attempts_so_far_then_re_raises(self):
        calls = []

        def probe(_ctx, mode, **_k):
            calls.append(mode)
            if len(calls) == 2:
                raise wq.RestoreFailed("locked ini")
            return {"reason": "WORLD_TIMEOUT", "status": "UNVERIFIED", "evidence": {"first": 1}}
        with mock.patch.object(wq, "live_world_probe", probe), \
             mock.patch.object(wq, "_foreground_layout", return_value=0x0409), \
             mock.patch.object(modops, "backup_saves"):
            with self.assertRaises(wq.RestoreFailed):
                wq.world_qa(self.ctx)
        saved = json.loads((self.ctx.profile_dir / "modops-world.json").read_text(encoding="utf-8"))
        self.assertEqual("RestoreFailed: locked ini", saved["aborted"])
        self.assertEqual([{"first": 1}], [a["evidence"] for a in saved["attempts"]])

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
