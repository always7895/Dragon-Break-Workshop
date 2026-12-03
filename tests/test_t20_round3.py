"""T20 round 3: bounded refocus, rendered-menu screenshot, AVIF skill names, native commands."""
import hashlib, json, re, struct, subprocess, sys, tempfile, threading, time as _time, unittest
from pathlib import Path
from unittest import mock
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "tools"), str(HERE)]
import modops_models, modops_refocus as refocus_mod, modops_translate as tr, modops_uiqa as ui, modops_worldqa as wq
from test_t20_ui_flow import FakeNative as UiFakeNative, FakeSender as UiFakeSender

class ForegroundLost(Exception): pass

class FakeStability:
    """Just enough of modops_stability for the refocus policy."""
    FOCUS_UNSAFE_EXES = frozenset({"consent.exe", "logonui.exe"})
    def __init__(self, *, thief=None, accept_on=None, owner_typing=False):
        self.front, self.accept_on, self.owner_typing, self.attempts, self.alt = "other", accept_on, owner_typing, [], []
        self.thief = thief or {"hwnd": 7, "pid": 99, "exe": "chrome.exe", "class": "Chrome_WidgetWin_1", "title": "Claude - Chrome"}
    _skyrim_hwnd = lambda self, pid: 1
    _foreground_hwnd = lambda self: 1 if self.front == "game" else 7
    _foreground_window_info = lambda self: dict(self.thief)
    _last_input_tick = lambda self: 1000
    _tick_ms = lambda self: 1200 if self.owner_typing else 90000
    def _foreground_skyrim(self, pid, *, trace=None, allow_alt=False):
        self.attempts.append(allow_alt)
        if trace is not None: trace["activation_input"] = "alt_tap" if allow_alt else "none"
        if self.accept_on == len(self.attempts):
            self.front = "game"
            return True, None
        return False, "SetForegroundWindow refused"

class RefocusPolicy(unittest.TestCase):
    def make(self, stability, tries=3):
        events = []
        return refocus_mod.make_refocus(1, stability, events=events, tries=tries, sleep=lambda _s: None), events
    def test_refocus_attempts_guards_and_ledger(self):
        s1 = FakeStability(accept_on=2)
        f1, e1 = self.make(s1)
        self.assertEqual((True, "chrome.exe", "Claude - Chrome", 2, True, [False, False]), (f1(), e1[0]["thief_exe"], e1[0]["thief_title"], e1[0]["tries"], e1[0]["regained"], s1.attempts))
        s2 = FakeStability(accept_on=None)
        f2, e2 = self.make(s2)
        self.assertEqual((False, [False, False, True], 3, False, ["none", "none", "alt_tap"]), (f2(), s2.attempts, e2[0]["tries"], e2[0]["regained"], e2[0]["activation_input"]))
        s3 = FakeStability()
        s3.front = "game"
        f3, e3 = self.make(s3)
        self.assertEqual((True, [], []), (f3(), e3, s3.attempts))
        for thief in ({"hwnd": 7, "pid": 99, "exe": "consent.exe", "class": "X", "title": "UAC"}, {"hwnd": 7, "pid": 99, "exe": "app.exe", "class": "#32770", "title": "Dialog"}, {"hwnd": 7, "pid": 99, "exe": None, "class": "X", "title": None}):
            s4 = FakeStability(thief=thief, accept_on=1)
            f4, e4 = self.make(s4)
            self.assertEqual((False, [], "unsafe_foreground"), (f4(), s4.attempts, e4[0]["reason"]), thief)
        s5 = FakeStability(accept_on=1, owner_typing=True)
        f5, e5 = self.make(s5)
        self.assertEqual((False, [], "owner_input"), (f5(), s5.attempts, e5[0]["reason"]))
        s6 = FakeStability()
        f6, e6 = self.make(s6)
        for _ in range(refocus_mod.MAX_EVENTS + 7):
            s6.front, s6.accept_on = "other", len(s6.attempts) + 1
            f6()
        self.assertEqual(refocus_mod.MAX_EVENTS, len(e6))

class FakeSender:
    def __init__(self, lost=1): self.lost, self.guards, self.calls, self.sent = lost, 0, [], 5
    def guard(self):
        self.guards += 1
        if self.lost:
            self.lost -= 1
            raise ForegroundLost("lost")
    key = lambda self, name, ms=80: self.calls.append(name)

class RefocusSenderTests(unittest.TestCase):
    def test_refocus_sender_behaviors(self):
        s1 = FakeSender(lost=1)
        refocus_mod.RefocusSender(s1, lambda: True).guard()
        self.assertEqual(2, s1.guards)
        with self.assertRaises(ForegroundLost): refocus_mod.RefocusSender(FakeSender(lost=5), lambda: False).guard()
        class Broken(FakeSender):
            def guard(self): raise RuntimeError("boom")
        calls = []
        with self.assertRaises(RuntimeError): refocus_mod.RefocusSender(Broken(), lambda: calls.append(1) or True).guard()
        self.assertEqual([], calls)
        s4 = FakeSender(lost=1)
        p4 = refocus_mod.RefocusSender(s4, lambda: True)
        p4.key("Escape", 80)
        self.assertTrue((["Escape"], 5) == (s4.calls, p4.sent) and s4.guards >= 2)
        s5 = FakeSender(lost=9)
        with self.assertRaises(ForegroundLost): refocus_mod.RefocusSender(s5, lambda: False).key("Escape")
        self.assertEqual([], s5.calls)

class MainMenuSignalAndNativeSurface(unittest.TestCase):
    def test_main_menu_signal_and_cpp_surface_and_pins(self):
        slept, shots, order = [], [], []
        self.assertIsNone(wq.main_menu_frame_when_rendered(["event=QA_DATA_LOADED_ARMED tid=1"], lambda: shots.append(1) or {"path": "x"}, settle_s=1.0, sleep=slept.append))
        self.assertEqual(([], []), (slept, shots))
        frame = wq.main_menu_frame_when_rendered(["a", "[info] event=QA_MAIN_MENU_READY tid=2"], lambda: order.append("shot") or {"path": "menu.png"}, settle_s=1.0, sleep=lambda s: order.append(("sleep", s)))
        self.assertEqual(({"path": "menu.png"}, [("sleep", 1.0), "shot"]), (frame, order))
        cpp, src = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8"), (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        hold = int(re.search(r"kMenuSettle = std::chrono::milliseconds\((\d+)\)", cpp).group(1))
        self.assertTrue("Clock::now() - menuReadyAt < kMenuSettle" in cpp and hold / 1000.0 > wq.MAIN_MENU_SETTLE_S + 0.8 and "time.sleep(3.0)" not in src and "MAIN_MENU_SIGNAL_MISSING" in src and "UnlockWord" not in cpp)
        for cmd in ("shout", "equip", "activate"): self.assertTrue(cmd in wq.NativeQAControl.COMMANDS and f'command == "{cmd}"' in cpp and f'command != "{cmd}"' in cpp)
        for needle in ('"shout_equipped"', '"container_menu_open"', '"shield_worn"', '"activate_issued"', "original.addedShout", "original.addedShield", "qaBookRef",
                       "QAItemCount(player, QAShield()) == original.shieldCount", "player->HasShout(QAShout()) == original.knowsShout", "QA_BOOK_WORLD_PLACED", "QA_BOOK_WORLD_NOT_READY",
                       "placed->Is3DLoaded()", "placed->Disable()", "placed->SetDelete(true)", "base->actorEffects->AddShout(shout)", "SetCurrentShoutDirect(player, shout)", "QA_SHOUT_DIAG"):
            self.assertIn(needle, cpp)
        pin = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["qa_tools"]["modops_qa_coc"]
        for rel, key in (("tools/qa_coc/ModOpsQACoc.cpp", "source_sha256"), ("tools/qa_coc/dist/ModOpsQACoc.dll", "dll_sha256")): self.assertEqual(pin[key], hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), rel)

sub = lambda tag, payload: tag.encode() + struct.pack("<H", len(payload)) + payload
z = lambda text: text.encode("utf-8") + b"\0"
record = lambda kind, fid, subs: kind.encode() + struct.pack("<IIIIHH", len(b := b"".join(subs)), 0, fid, 0, 44, 0) + b
group = lambda label, content: b"GRUP" + struct.pack("<I", 24 + len(content)) + label.encode() + struct.pack("<IHHHH", 0, 0, 0, 0, 0) + content

class AvifSkillNames(unittest.TestCase):
    """An overhaul's inline English skill names must reach the Skills menu in CHT."""
    def test_avif_surface_plugin_and_dictionary(self):
        self.assertEqual(("FULL", "DESC"), tr.RECORD_SUBRECORDS["AVIF"])
        subs = [sub("EDID", z("AVDestruction")), sub("FULL", z("Destruction")), sub("DESC", z("The School of Destruction governs fire.")), sub("AVSK", struct.pack("<ffff", 1, 2, 3, 4))]
        hdr = sub("HEDR", struct.pack("<fII", 1.7, 1, 0x800)) + sub("MAST", b"Skyrim.esm\0") + sub("DATA", b"\0" * 8)
        esp = b"TES4" + struct.pack("<IIIIHH", len(hdr), 0, 0, 0, 44, 0) + hdr + group("AVIF", record("AVIF", 0x0000045A, subs))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "Adamant.esp"
            p.write_bytes(esp)
            self.assertEqual({("FULL", "Destruction"), ("DESC", "The School of Destruction governs fire.")}, {(s_, tr.decode_text(v)) for _o, _i, k, s_, _n, v in tr.read_plugin_text(p)["texts"] if k == "AVIF"})
        entries = tr.load_dictionary(ROOT / "config/cht-dictionary.json")
        official = {"Destruction": "毀滅系法術", "Illusion": "幻象系法術", "Restoration": "恢復系法術", "Alteration": "變換系法術", "Conjuration": "召喚系法術", "Enchanting": "附魔術",
                    "One-handed": "單手武器", "Two-handed": "雙手武器", "Archery": "箭術", "Block": "格擋", "Heavy Armor": "重甲", "Light Armor": "輕甲", "Sneak": "潛行", "Lockpicking": "開鎖", "Pickpocket": "扒竊", "Speech": "口才", "Alchemy": "煉金術"}
        for en, zh in official.items(): self.assertEqual(zh, entries.get(en), en)
        self.assertEqual(len(official), len(tr.usable_dictionary({k: entries[k] for k in official})[0]))

class ModelChildWindow(unittest.TestCase):
    def test_model_children_never_open_a_console_window(self):
        seen = {}
        with mock.patch.object(modops_models.subprocess, "Popen", side_effect=lambda *a, **kw: (seen.update(kw), (_ for _ in ()).throw(OSError("not started")))):
            try: modops_models._process(["definitely-not-a-program"], timeout=1)
            except Exception: pass
        if sys.platform == "win32": self.assertTrue((seen["creationflags"] & subprocess.CREATE_NO_WINDOW) and (seen["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP))

class TwoPhaseNative(UiFakeNative):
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
    def setUp(self): self.sender, self.images = UiFakeSender(), []
    def run_ui(self, native, judge):
        self.sender.native = native
        return ui.run_ui_checks(self.sender, native, lambda label: self.images.append(label) or {"path": f"fake/{label}.png"}, judge=judge, health_check=lambda: False, sleep=lambda _s: None)
    def ok_judge(self, native=None):
        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected" and native is not None: native.mcm_mode = True
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        return judge
    def test_ui_round3_cases(self):
        n1 = TwoPhaseNative()
        r1 = self.run_ui(n1, self.ok_judge(n1))
        self.assertEqual(("PASS", 2), (next(c for c in r1["checks"] if c["name"] == "book")["status"], n1.open_requests))
        self.setUp()
        n2 = RefusingNative()
        b2 = next(c for c in self.run_ui(n2, self.ok_judge(n2))["checks"] if c["name"] == "book")
        self.assertEqual(("NATIVE_UNAVAILABLE", "NATIVE_BOOK_OPEN_REFUSED"), (b2["status"], b2["native_reason"]))
        self.setUp()
        n3 = UiFakeNative()
        base3 = self.ok_judge(n3)
        r3 = self.run_ui(n3, lambda p, pr, ch, ex, **kw: {"status": "UNVERIFIED", "answer": {"choice": "row_3", "confidence": .93}} if "mcm_list" in p and "row_3" in ch else base3(p, pr, ch, ex, **kw))
        enters = [i for i, k in enumerate(self.sender.keys) if k == "Enter"]
        self.assertTrue(r3["status"] == "PASS" and self.sender.keys[:enters[-1]].count("Down") >= 3 and next(n for n in r3["navigation"] if n["step"] == "mcm-row")["choice"] == "row_3")
        seen, n4 = [], UiFakeNative()
        b4 = self.ok_judge(n4)
        self.run_ui(n4, lambda p, pr, ch, ex, **kw: (seen.append(len(ch)), b4(p, pr, ch, ex, **kw))[1])
        self.assertLessEqual(max(seen), 12)
        n5, threads = UiFakeNative(), set()
        b5 = self.ok_judge(n5)
        r5 = self.run_ui(n5, lambda p, pr, ch, ex, **kw: ((threads.add(threading.current_thread().name), _time.sleep(0.15)) if ch.get(ex, "").startswith("Correct") else None, b5(p, pr, ch, ex, **kw))[1])
        self.assertTrue(r5["status"] == "PASS" and all(n.startswith("ui-judge") for n in threads) and all(row["verdict"] is not None for row in r5["checks"] if not row["name"].endswith("_closed")))
        n6 = UiFakeNative()
        b6 = self.ok_judge(n6)
        r6 = self.run_ui(n6, lambda p, pr, ch, ex, **kw: (_ for _ in ()).throw(RuntimeError("backend exploded")) if ex == "screen_ok" and "inventory" in str(p) else b6(p, pr, ch, ex, **kw))
        self.assertEqual(("UNVERIFIED", "UNVERIFIED"), (r6["status"], next(c for c in r6["checks"] if c["name"] == "inventory")["status"]))

if __name__ == "__main__":
    unittest.main()
