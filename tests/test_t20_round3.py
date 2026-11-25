"""T20 round 3: bounded refocus, rendered-menu screenshot, AVIF skill names, native commands."""
import json
import re
import struct
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))

import modops_refocus as refocus_mod
import modops_translate as tr
import modops_worldqa as wq


class ForegroundLost(Exception):
    pass


class FakeStability:
    """Just enough of modops_stability for the refocus policy."""
    FOCUS_UNSAFE_EXES = frozenset({"consent.exe", "logonui.exe"})

    def __init__(self, *, thief=None, accept_on=None, owner_typing=False):
        self.front = "other"
        self.thief = thief or {"hwnd": 7, "pid": 99, "exe": "chrome.exe",
                               "class": "Chrome_WidgetWin_1", "title": "Claude - Chrome"}
        self.accept_on = accept_on          # activation attempt that works
        self.owner_typing = owner_typing
        self.attempts = []
        self.alt = []

    def _skyrim_hwnd(self, pid):
        return 1

    def _foreground_hwnd(self):
        return 1 if self.front == "game" else 7

    def _foreground_window_info(self):
        return dict(self.thief)

    def _last_input_tick(self):
        return 1000

    def _tick_ms(self):
        return 1200 if self.owner_typing else 90000

    def _foreground_skyrim(self, pid, *, trace=None, allow_alt=False):
        self.attempts.append(allow_alt)
        if trace is not None:
            trace["activation_input"] = "alt_tap" if allow_alt else "none"
        if self.accept_on == len(self.attempts):
            self.front = "game"
            return True, None
        return False, "SetForegroundWindow refused"


class RefocusPolicy(unittest.TestCase):
    def make(self, stability, tries=3):
        events = []
        func = refocus_mod.make_refocus(1, stability, events=events, tries=tries,
                                        sleep=lambda _s: None)
        return func, events

    def test_records_thief_process_and_title_and_regains(self):
        stab = FakeStability(accept_on=2)
        func, events = self.make(stab)
        self.assertTrue(func())
        self.assertEqual("chrome.exe", events[0]["thief_exe"])
        self.assertEqual("Claude - Chrome", events[0]["thief_title"])
        self.assertEqual(2, events[0]["tries"])
        self.assertTrue(events[0]["regained"])
        self.assertEqual([False, False], stab.attempts)   # no Alt before the last try

    def test_at_most_three_tries_and_alt_only_on_the_last(self):
        stab = FakeStability(accept_on=None)
        func, events = self.make(stab)
        self.assertFalse(func())
        self.assertEqual([False, False, True], stab.attempts)
        self.assertEqual(3, events[0]["tries"])
        self.assertFalse(events[0]["regained"])
        self.assertEqual(["none", "none", "alt_tap"], events[0]["activation_input"])

    def test_already_foreground_needs_no_event(self):
        stab = FakeStability()
        stab.front = "game"
        func, events = self.make(stab)
        self.assertTrue(func())
        self.assertEqual([], events)
        self.assertEqual([], stab.attempts)

    def test_never_touches_unsafe_or_dialog_foreground(self):
        for thief in ({"hwnd": 7, "pid": 99, "exe": "consent.exe", "class": "X", "title": "UAC"},
                      {"hwnd": 7, "pid": 99, "exe": "app.exe", "class": "#32770", "title": "Dialog"},
                      {"hwnd": 7, "pid": 99, "exe": None, "class": "X", "title": None}):
            stab = FakeStability(thief=thief, accept_on=1)
            func, events = self.make(stab)
            self.assertFalse(func(), thief)
            self.assertEqual([], stab.attempts)
            self.assertEqual("unsafe_foreground", events[0]["reason"])

    def test_never_fights_the_owner_typing(self):
        stab = FakeStability(accept_on=1, owner_typing=True)
        func, events = self.make(stab)
        self.assertFalse(func())
        self.assertEqual([], stab.attempts)
        self.assertEqual("owner_input", events[0]["reason"])

    def test_event_ledger_is_bounded(self):
        stab = FakeStability()
        func, events = self.make(stab)
        for _ in range(refocus_mod.MAX_EVENTS + 7):
            stab.front = "other"
            stab.accept_on = len(stab.attempts) + 1
            func()
        self.assertEqual(refocus_mod.MAX_EVENTS, len(events))


class FakeSender:
    def __init__(self, lost=1):
        self.lost = lost
        self.guards = 0
        self.calls = []
        self.sent = 5

    def guard(self):
        self.guards += 1
        if self.lost:
            self.lost -= 1
            raise ForegroundLost("lost")

    def key(self, name, ms=80):
        self.calls.append(name)


class RefocusSenderTests(unittest.TestCase):
    def test_guard_retries_once_after_a_successful_refocus(self):
        sender = FakeSender(lost=1)
        proxy = refocus_mod.RefocusSender(sender, lambda: True)
        proxy.guard()
        self.assertEqual(2, sender.guards)

    def test_failed_refocus_reraises_the_foreground_loss(self):
        sender = FakeSender(lost=5)
        proxy = refocus_mod.RefocusSender(sender, lambda: False)
        with self.assertRaises(ForegroundLost):
            proxy.guard()

    def test_other_errors_pass_through_untouched(self):
        class Broken(FakeSender):
            def guard(self):
                raise RuntimeError("boom")
        calls = []
        proxy = refocus_mod.RefocusSender(Broken(), lambda: calls.append(1) or True)
        with self.assertRaises(RuntimeError):
            proxy.guard()
        self.assertEqual([], calls)

    def test_input_methods_are_guarded_first_and_attributes_pass_through(self):
        sender = FakeSender(lost=1)
        proxy = refocus_mod.RefocusSender(sender, lambda: True)
        proxy.key("Escape", 80)
        self.assertEqual(["Escape"], sender.calls)
        self.assertEqual(5, proxy.sent)
        self.assertGreaterEqual(sender.guards, 2)

    def test_key_is_not_sent_when_focus_cannot_be_regained(self):
        sender = FakeSender(lost=9)
        proxy = refocus_mod.RefocusSender(sender, lambda: False)
        with self.assertRaises(ForegroundLost):
            proxy.key("Escape")
        self.assertEqual([], sender.calls)


class MainMenuSignal(unittest.TestCase):
    def test_no_native_signal_means_no_capture_and_no_timer(self):
        slept, shots = [], []
        frame = wq.main_menu_frame_when_rendered(
            ["event=QA_DATA_LOADED_ARMED tid=1"], lambda: shots.append(1) or {"path": "x"},
            settle_s=1.0, sleep=slept.append)
        self.assertIsNone(frame)
        self.assertEqual(([], []), (slept, shots))

    def test_capture_happens_after_the_event_and_the_settle(self):
        order = []
        frame = wq.main_menu_frame_when_rendered(
            ["a", "[info] event=QA_MAIN_MENU_READY tid=2"],
            lambda: order.append("shot") or {"path": "menu.png"},
            settle_s=1.0, sleep=lambda s: order.append(("sleep", s)))
        self.assertEqual({"path": "menu.png"}, frame)
        self.assertEqual([("sleep", 1.0), "shot"], order)

    def test_settle_is_shorter_than_the_plugin_console_hold(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        hold = int(re.search(r"kMenuSettle = std::chrono::milliseconds\((\d+)\)", cpp).group(1))
        self.assertIn("Clock::now() - menuReadyAt < kMenuSettle", cpp)
        self.assertGreater(hold / 1000.0, wq.MAIN_MENU_SETTLE_S + 0.8)

    def test_world_flow_has_no_blind_main_menu_sleep(self):
        source = (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        self.assertNotIn("time.sleep(3.0)", source)
        self.assertIn("MAIN_MENU_SIGNAL_MISSING", source)


class NativeSurface(unittest.TestCase):
    def test_new_commands_are_allowed_on_both_sides(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for command in ("shout", "equip", "activate"):
            self.assertIn(command, wq.NativeQAControl.COMMANDS)
            self.assertIn('command == "%s"' % command, cpp)
            self.assertIn('command != "%s"' % command, cpp)
        for field in ("shout_equipped", "container_menu_open", "shield_worn", "activate_issued"):
            self.assertIn('"%s"' % field, cpp)

    def test_native_restore_covers_every_new_change(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ("original.addedShout", "original.addedShield", "qaBookRef",
                       "QAItemCount(player, QAShield()) == original.shieldCount",
                       "player->HasShout(QAShout()) == original.knowsShout"):
            self.assertIn(needle, cpp)

    def test_book_is_placed_first_and_activated_by_the_next_request(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ("QA_BOOK_WORLD_PLACED", "QA_BOOK_WORLD_NOT_READY", "placed->Is3DLoaded()",
                       "placed->Disable()", "placed->SetDelete(true)"):
            self.assertIn(needle, cpp)

    def test_shout_has_a_spell_list_fallback_and_a_readable_diagnostic(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ("base->actorEffects->AddShout(shout)", "SetCurrentShoutDirect(player, shout)",
                       "QA_SHOUT_DIAG"):
            self.assertIn(needle, cpp)
        self.assertNotIn("UnlockWord", cpp)   # a taught word cannot be taken back from the save

    def test_catalogue_pins_the_current_native_files(self):
        import hashlib
        pin = json.loads((ROOT / "config/modlist-catalog.json").read_text(
            encoding="utf-8"))["qa_tools"]["modops_qa_coc"]
        for rel, key in (("tools/qa_coc/ModOpsQACoc.cpp", "source_sha256"),
                         ("tools/qa_coc/dist/ModOpsQACoc.dll", "dll_sha256")):
            self.assertEqual(pin[key], hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), rel)


def sub(tag, payload):
    return tag.encode() + struct.pack("<H", len(payload)) + payload


def z(text):
    return text.encode("utf-8") + b"\0"


def record(kind, form_id, subs):
    body = b"".join(subs)
    return kind.encode() + struct.pack("<IIIIHH", len(body), 0, form_id, 0, 44, 0) + body


def group(label, content):
    return (b"GRUP" + struct.pack("<I", 24 + len(content)) + label.encode()
            + struct.pack("<IHHHH", 0, 0, 0, 0, 0) + content)


class AvifSkillNames(unittest.TestCase):
    """An overhaul's inline English skill names must reach the Skills menu in CHT."""

    def avif_plugin(self):
        subs = [sub("EDID", z("AVDestruction")), sub("FULL", z("Destruction")),
                sub("DESC", z("The School of Destruction governs fire.")),
                sub("AVSK", struct.pack("<ffff", 1, 2, 3, 4))]
        header = sub("HEDR", struct.pack("<fII", 1.7, 1, 0x800)) + sub("MAST", b"Skyrim.esm\0") + sub("DATA", b"\0" * 8)
        tes4 = b"TES4" + struct.pack("<IIIIHH", len(header), 0, 0, 0, 44, 0) + header
        return tes4 + group("AVIF", record("AVIF", 0x0000045A, subs))

    def test_avif_text_is_a_scanned_surface(self):
        self.assertEqual(("FULL", "DESC"), tr.RECORD_SUBRECORDS["AVIF"])

    def test_inline_avif_text_is_read_and_replaced_in_the_fill_record(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Adamant.esp"
            path.write_bytes(self.avif_plugin())
            texts = {(sub_, tr.decode_text(value)) for _o, _i, kind, sub_, _n, value
                     in tr.read_plugin_text(path)["texts"] if kind == "AVIF"}
            self.assertEqual({("FULL", "Destruction"),
                              ("DESC", "The School of Destruction governs fire.")}, texts)

    def test_shipped_dictionary_has_every_adamant_skill_name(self):
        entries = tr.load_dictionary(ROOT / "config/cht-dictionary.json")
        official = {"Destruction": "毀滅系法術", "Illusion": "幻象系法術", "Restoration": "恢復系法術",
                    "Alteration": "變換系法術", "Conjuration": "召喚系法術", "Enchanting": "附魔術",
                    "One-handed": "單手武器", "Two-handed": "雙手武器", "Archery": "箭術",
                    "Block": "格擋", "Heavy Armor": "重甲", "Light Armor": "輕甲",
                    "Sneak": "潛行", "Lockpicking": "開鎖", "Pickpocket": "扒竊",
                    "Speech": "口才", "Alchemy": "煉金術"}
        for english, chinese in official.items():
            self.assertEqual(chinese, entries.get(english), english)
        usable, rejected = tr.usable_dictionary({k: entries[k] for k in official})
        self.assertEqual(len(official), len(usable), rejected)


class ModelChildWindow(unittest.TestCase):
    def test_model_children_never_open_a_console_window(self):
        """A console child window steals the foreground from the game under test."""
        import subprocess
        from unittest import mock
        import modops_models
        seen = {}

        def refuse(*args, **kwargs):
            seen.update(kwargs)
            raise OSError("not started")
        with mock.patch.object(modops_models.subprocess, "Popen", side_effect=refuse):
            try:
                modops_models._process(["definitely-not-a-program"], timeout=1)
            except Exception:
                pass
        if sys.platform == "win32":
            self.assertTrue(seen["creationflags"] & subprocess.CREATE_NO_WINDOW)
            self.assertTrue(seen["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP)


import threading
import time as _time
import modops_uiqa as ui
from test_t20_ui_flow import FakeNative as UiFakeNative, FakeSender as UiFakeSender


class TwoPhaseNative(UiFakeNative):
    """open_book only places a copy first; the second request activates it."""
    def __init__(self):
        super().__init__(book=True)
        self.open_requests = 0

    def request(self, command, **kw):
        if command == "open_book":
            self.open_requests += 1
            self.calls.append(command)
            self.opened = self.open_requests >= 2
            return {"ok": True}
        return super().request(command, **kw)


class RefusingNative(UiFakeNative):
    def request(self, command, **kw):
        if command == "open_book":
            self.calls.append(command)
            return {"ok": False}
        return super().request(command, **kw)


class UiRound3(unittest.TestCase):
    def setUp(self):
        self.sender = UiFakeSender()
        self.images = []

    def run_ui(self, native, judge):
        self.sender.native = native
        return ui.run_ui_checks(
            self.sender, native, lambda label: self.images.append(label) or {"path": "fake/" + label + ".png"},
            judge=judge, health_check=lambda: False, sleep=lambda _s: None)

    def ok_judge(self, native=None):
        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected" and native is not None:
                native.mcm_mode = True
            return {"status": "PASS", "backend": "fake",
                    "answer": {"choice": expected, "confidence": .97}}
        return judge

    def test_book_second_request_activates_the_placed_copy(self):
        native = TwoPhaseNative()
        result = self.run_ui(native, self.ok_judge(native))
        book = next(c for c in result["checks"] if c["name"] == "book")
        self.assertEqual("PASS", book["status"], book)
        self.assertEqual(2, native.open_requests)

    def test_refused_book_keeps_its_documented_native_reason(self):
        native = RefusingNative()
        result = self.run_ui(native, self.ok_judge(native))
        book = next(c for c in result["checks"] if c["name"] == "book")
        self.assertEqual("NATIVE_UNAVAILABLE", book["status"])
        self.assertEqual("NATIVE_BOOK_OPEN_REFUSED", book["native_reason"])

    def test_mcm_goes_to_the_first_chinese_named_mod_row(self):
        native = UiFakeNative()
        base = self.ok_judge(native)

        def judge(path, prompt, choices, expected, **kw):
            if "mcm_list" in path and "row_3" in choices:
                return {"status": "UNVERIFIED", "answer": {"choice": "row_3", "confidence": .93}}
            return base(path, prompt, choices, expected, **kw)
        result = self.run_ui(native, judge)
        self.assertEqual("PASS", result["status"], result)
        enters = [i for i, k in enumerate(self.sender.keys) if k == "Enter"]
        before_mod_enter = self.sender.keys[:enters[-1]]
        self.assertGreaterEqual(before_mod_enter.count("Down"), 3)
        row = next(n for n in result["navigation"] if n["step"] == "mcm-row")
        self.assertEqual("row_3", row["choice"])

    def test_row_choices_stay_within_the_vision_limit(self):
        seen = []
        native = UiFakeNative()
        base = self.ok_judge(native)

        def judge(path, prompt, choices, expected, **kw):
            seen.append(len(choices))
            return base(path, prompt, choices, expected, **kw)
        self.run_ui(native, judge)
        self.assertLessEqual(max(seen), 12)

    def test_passive_verdicts_run_in_parallel_and_are_all_recorded(self):
        native = UiFakeNative()
        base = self.ok_judge(native)
        threads = set()

        def slow(path, prompt, choices, expected, **kw):
            if choices.get(expected, "").startswith("Correct"):
                threads.add(threading.current_thread().name)
                _time.sleep(0.15)
            return base(path, prompt, choices, expected, **kw)
        result = self.run_ui(native, slow)
        self.assertEqual("PASS", result["status"], result)
        self.assertTrue(all(name.startswith("ui-judge") for name in threads), threads)
        for row in result["checks"]:
            if not row["name"].endswith("_closed"):
                self.assertIsNotNone(row["verdict"], row)

    def test_a_crashing_judge_is_unverified_not_an_exception(self):
        native = UiFakeNative()
        base = self.ok_judge(native)

        def broken(path, prompt, choices, expected, **kw):
            if expected == "screen_ok" and "inventory" in str(path):
                raise RuntimeError("backend exploded")
            return base(path, prompt, choices, expected, **kw)
        result = self.run_ui(native, broken)
        self.assertEqual("UNVERIFIED", result["status"])
        inventory = next(c for c in result["checks"] if c["name"] == "inventory")
        self.assertEqual("UNVERIFIED", inventory["status"])


if __name__ == "__main__":
    unittest.main()
