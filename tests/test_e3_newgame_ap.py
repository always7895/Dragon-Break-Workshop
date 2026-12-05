"""E3: AP console drive, landing proof from the .ess, dedicated slot, co-save gate, reload."""
import os, struct, sys, tempfile, time, types, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import modops_newgame as ng  # noqa: E402
from fixture_ess import make_sse_save  # noqa: E402

ACTIVE = ["Skyrim.esm", "Update.esm", "AlternatePerspective.esp"]

class Sender:
    def __init__(self): self.keys = []
    def send(self, pid, key): self.keys.append(key)
    def typed(self):
        out, line = [], ""
        for k in self.keys:
            if k == "enter": out, line = [*out, line], ""
            elif k != "grave": line += " " if k == "space" else "." if k == "period" else k if len(k) == 1 else f"<{k}>"
        return out

subrec = lambda tag, p: tag + struct.pack("<H", len(p)) + p
record = lambda kind, fid, body, flags=0: kind + struct.pack("<IIIIHH", len(body), flags, fid, 0, 44, 0) + body
group = lambda lbl, items: (lambda b: b"GRUP" + struct.pack("<I", 24 + len(b)) + lbl + struct.pack("<IIHH", 0, 0, 0, 0) + b)(b"".join(items))
vmad = lambda s: struct.pack("<HHH", 5, 2, 1) + struct.pack("<H", len(s.encode())) + s.encode() + b"\x00\x00\x00"

def make_ap_plugin(path):
    own = 1 << 24
    tes4 = record(b"TES4", 0, subrec(b"HEDR", struct.pack("<fII", 1.7, 3, 0x800)) + subrec(b"MAST", b"Skyrim.esm\0") + subrec(b"DATA", b"\0" * 8))
    acti = record(b"ACTI", own | 0x800, subrec(b"EDID", b"APMenuBase\0") + subrec(b"VMAD", vmad("APOpenStartMenu")))
    menu = record(b"REFR", own | 0x801, subrec(b"NAME", struct.pack("<I", own | 0x800)))
    trig = record(b"REFR", own | 0x802, subrec(b"NAME", struct.pack("<I", 0x10)) + subrec(b"VMAD", vmad("APEnterGameTrigger")))
    cell = record(b"CELL", own | 0x7FF, subrec(b"FULL", b"???\0"))
    path.write_bytes(tes4 + group(b"ACTI", [acti]) + group(b"CELL", [cell, menu, trig]))

class E3(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saves = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
    def ess(self, name="modopsng", location="Whiterun", plugins=None, skse=5):
        (self.saves / (name + ".ess")).write_bytes(make_sse_save(full=plugins or ACTIVE, location=location))
        if skse is not None: (self.saves / (name + ".skse")).write_bytes(b"x" * skse)
        self._tick = getattr(self, "_tick", 0) + 1
        stamp = time.time_ns() + self._tick * 10_000_000
        for p in self.saves.glob(name + ".*"): os.utime(p, ns=(stamp, stamp))
    def owner(self, name, size=7): (self.saves / name).write_bytes(b"o" * size)

    def test_resolve_ap_refs_and_missing(self):
        esp = self.saves / "AlternatePerspective.esp"
        make_ap_plugin(esp)
        order = ["Skyrim.esm", "Update.esm", "Other.esp", "AlternatePerspective.esp"]
        refs = ng.resolve_ap_refs(esp, order)
        self.assertEqual((["03000801"], ["03000802"], "FE000456", "02000801"),
                         (refs["menu"], refs["trigger"], ng.runtime_formid(order, "Other.esp", 0x123456, lambda n: n == "Other.esp"),
                          ng.runtime_formid(order, "AlternatePerspective.esp", 0x801, lambda n: n == "Other.esp")))
        esp.write_bytes(esp.read_bytes().replace(b"APEnterGameTrigger", b"apentergametrigger"))
        refs2 = ng.resolve_ap_refs(esp, ACTIVE)
        self.assertEqual((["02000802"], ["???"]), (refs2["trigger"], refs2["start_cells"]))
        import modops_lstring as _ls
        loc_dir = self.saves / "loc_ap"
        (loc_dir / "Strings").mkdir(parents=True)
        (loc_dir / "Strings" / "AlternatePerspective_English.STRINGS").write_bytes(_ls.build_table([(0x207, "Localized Start".encode("utf-8") + b"\0")]))
        loc_esp = loc_dir / "AlternatePerspective.esp"
        loc_data = bytearray(esp.read_bytes())
        loc_data[8:12] = struct.pack("<I", 0x80)
        loc_esp.write_bytes(bytes(loc_data).replace(subrec(b"FULL", b"???\0"), subrec(b"FULL", struct.pack("<I", 0x207))))
        self.assertEqual(["Localized Start"], ng.resolve_ap_refs(loc_esp, ACTIVE)["start_cells"])
        esp.write_bytes(esp.read_bytes().replace(b"apentergametrigger", b"APEnterGameTriggxx"))
        with self.assertRaises(ng.NewGameError): ng.resolve_ap_refs(esp, ACTIVE)

    def test_landing_from_ess_cases(self):
        self.ess()
        r = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
        self.assertEqual(("PASS", "Whiterun"), (r["status"], r["location"]))
        for loc in ("", "AP Start Cell", "???"):
            self.ess(location=loc)
            r = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
            self.assertEqual(("UNVERIFIED", "STILL_IN_START_CELL"), (r["status"], r["reason"]))
        self.ess(location="Hall of Beginnings")
        self.assertEqual("STILL_IN_START_CELL", ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE, exact=["Hall of Beginnings"])["reason"])
        self.ess(plugins=ACTIVE + ["Gone.esp"])
        r2 = ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)
        self.assertEqual(("FAIL", ["Gone.esp"]), (r2["status"], r2["missing_masters"]))
        self.ess(plugins=["Skyrim.esm"])
        self.assertEqual("AP_NOT_IN_PLUGIN_TABLE", ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)["reason"])
        (self.saves / "modopsng.ess").write_bytes(b"junk")
        self.assertEqual("UNVERIFIED", ng.landing_from_ess(self.saves / "modopsng.ess", ACTIVE)["status"])

    def test_drive_console_and_prove_landing(self):
        sender, hooks = Sender(), []
        ng.drive_ap(sender, 1, {"menu": ["03000801"], "trigger": ["03000802"]}, sleep=lambda _s: None, on_hook=lambda tag, p: hooks.append((tag, p)))
        lines = sender.typed()
        self.assertEqual(["prid 03000801", "activate player"], lines[:2])
        self.assertEqual("<down>", lines[2])
        self.assertEqual([("before_ap_menu", 1), ("ap_menu", 1), ("after_moveto", 1)], hooks)
        self.assertLess(lines.index("prid 03000801"), lines.index("player.moveto 03000802"))
        r_idx = next(i for i, s in enumerate(ng.MENU_STEPS) if s.get("key") == "r")
        chargen = ng.MENU_STEPS[r_idx:]
        self.assertTrue(any(s.get("hook") == "before_chargen" for s in ng.MENU_STEPS[:r_idx]))
        self.assertEqual(["r", "left", "enter", "p", "enter", "left", "enter"], [s["key"] for s in chargen if "key" in s])
        ctx_local = types.SimpleNamespace(ini=self.saves / "docs", profile_dir=self.saves / "prof")
        self.assertEqual(self.saves / "docs" / "Saves", ng.resolve_saves_dir(ctx_local))
        (self.saves / "prof").mkdir()
        (self.saves / "prof" / "settings.ini").write_bytes(b"\xef\xbb\xbf[General]\nname=%s@ByteArray(\\x00)\nLocalSaves=true ; enabled\n")
        self.assertEqual(self.saves / "prof" / "saves", ng.resolve_saves_dir(ctx_local))
        (self.saves / "prof" / "settings.ini").write_text("local_saves = 1 # comment\n", encoding="utf-8")
        self.assertEqual(self.saves / "prof" / "saves", ng.resolve_saves_dir(ctx_local))
        (self.saves / "prof" / "settings.ini").write_text("LocalSaves=false\n", encoding="utf-8")
        self.assertEqual(self.saves / "docs" / "Saves", ng.resolve_saves_dir(ctx_local))
        with self.assertRaises(ng.NewGameError): ng.drive_ap(Sender(), 1, {"menu": ["1"], "trigger": ["2"]}, judge=lambda _s: False, sleep=lambda _s: None)
        s2 = Sender()
        ng.console_save(s2, 1, sleep=lambda _s: None)
        ng.console_load(s2, 1, sleep=lambda _s: None)
        self.assertEqual(["save modopsng", "load modopsng"], s2.typed())
        with self.assertRaises(ng.NewGameError): ng.console_save(s2, 1, "../x")

        s3, clock, locs, seen = Sender(), [0], ["AP Start Cell", "AP Start Cell", "Whiterun"], [0]
        def sleep(sec):
            clock[0] += sec
            saves = [l for l in s3.typed() if l == "save modopsng"]
            while seen[0] < len(saves):
                self.ess(location=locs[min(seen[0], 2)])
                seen[0] += 1
        res = ng.prove_landing(s3, 1, saves_dir=self.saves, active=ACTIVE, deadline=1000, sleep=sleep, now=lambda: clock[0])
        self.assertEqual(("PASS", 3), (res["status"], seen[0]))
        for p in self.saves.glob("modopsng.*"): p.unlink()
        s4, c4, con_open, buf, closes, stray = Sender(), [0], [True], [[]], [0], []
        orig_send = s4.send
        s4.closes = lambda: closes[0]
        def parity_send(pid, key):
            orig_send(pid, key)
            if key == "grave":
                closes[0] += con_open[0]
                con_open[0] = not con_open[0]
                buf[0].clear()
            elif not con_open[0]: stray.append(key)
            elif con_open[0]:
                if key == "enter":
                    if "".join(buf[0]) == "save modopsng": self.ess(location="Helgen Inn")
                    buf[0].clear()
                else: buf[0].append(" " if key == "space" else "." if key == "period" else key)
        s4.send = parity_send
        res4 = ng.prove_landing(s4, 1, saves_dir=self.saves, active=ACTIVE, deadline=1000, sleep=lambda s: c4.__setitem__(0, c4[0] + s), now=lambda: c4[0])
        self.assertEqual(("PASS", "Helgen Inn", [], False), (res4["status"], res4["location"], stray, con_open[0]))
        for p in self.saves.glob("modopsng.*"): p.unlink()
        c2 = [0]
        self.assertEqual(("UNVERIFIED", True, 30), (ng.prove_landing(Sender(), 1, saves_dir=self.saves, active=ACTIVE, deadline=30,
                         sleep=lambda s: c2.__setitem__(0, c2[0] + s), now=lambda: c2[0])["status"],
                         all(0 <= code <= 0x7F for code, _ in ng.SCANCODES.values()),
                         (ng.SCANCODES["up"], ng.SCANCODES["down"], ng.SCANCODES["left"], ng.SCANCODES["right"]) == ((0x48, True), (0x50, True), (0x4B, True), (0x4D, True)) and 30))
        import ctypes
        calls, sent = [], []
        class U32:
            IsIconic = staticmethod(lambda h: calls.append(("iconic", h)) or True)
            ShowWindow = staticmethod(lambda h, n: calls.append(("show", h, n)) or True)
            SetForegroundWindow = staticmethod(lambda h: calls.append(("fg", h)) or True)
            SendInput = staticmethod(lambda n, p, sz: sent.append((p._obj.ki.wVk, p._obj.ki.wScan, p._obj.ki.dwFlags)) or 1)
        with mock.patch.object(ctypes, "WinDLL", return_value=U32), mock.patch.object(ng.time, "sleep"):
            ng.KeySender(lambda _pid: 777).send(1, "up")
        self.assertEqual(([("iconic", 777), ("show", 777, 9), ("fg", 777)], [(0, 0x48, 0x0009), (0, 0x48, 0x000B)]), (calls, sent))

    def test_saves_cosave_ini_and_close_on_error(self):
        self.owner("owner1.ess")
        self.owner("Autosave1.ess")
        self.assertTrue(ng.saves_exist(self.saves))
        before = ng.snapshot_saves(self.saves)
        self.ess()
        self.assertTrue(ng.owner_saves_untouched(before, ng.snapshot_saves(self.saves)))
        self.owner("Save1_X.ess")
        (self.saves / "Save1_X.skse").write_bytes(b"c")
        self.assertEqual(["Save1_X.ess", "Save1_X.skse"], ng.new_cycle_saves(before, ng.snapshot_saves(self.saves)))
        self.owner("Autosave1.ess", 9)
        self.assertFalse(ng.owner_saves_untouched(before, ng.snapshot_saves(self.saves)))

        for p in self.saves.glob("modopsng.*"): p.unlink()
        self.ess(skse=None)
        self.assertEqual("COSAVE_MISSING", ng.cosave_status(self.saves)["reason"])
        self.ess(skse=0)
        self.assertEqual("COSAVE_ZERO_BYTES", ng.cosave_status(self.saves)["reason"])
        self.ess(skse=5)
        self.assertEqual("PASS", ng.cosave_status(self.saves)["status"])

        stub = types.ModuleType("modops_loggates")
        with mock.patch.dict(sys.modules, {"modops_loggates": stub}): self.assertEqual("UNVERIFIED", ng.cosave_log_gate("")["status"])
        stub.skse_cosave_problems = lambda text: [l for l in text.splitlines() if "cosave" in l]
        with mock.patch.dict(sys.modules, {"modops_loggates": stub}):
            self.assertEqual(("PASS", "FAIL"), (ng.cosave_log_gate("ok")["status"], ng.cosave_log_gate("bad cosave")["status"]))

        ini = ng.ini_overrides()["SkyrimPrefs.ini"]
        self.assertEqual(("0", "9999"), (ini[("MAIN", "bSaveOnTravel")], ini[("SaveGame", "fAutosaveEveryXMins")]))

        closed, closed2 = [], []
        r1 = ng.run_ap_cycle({"timeout_seconds": 60}, saves_dir=self.saves, active=ACTIVE, refs={"menu": ["1"], "trigger": ["2"]},
                             launch=lambda: 7, close=closed.append, sender=Sender(), read_skse_log=lambda: "", judge=lambda _s: False, sleep=lambda _s: None)
        boom = type("Boom", (Sender,), {"send": lambda _s, _p, _k: (_ for _ in ()).throw(RuntimeError("boom"))})()
        r2 = ng.run_ap_cycle({}, saves_dir=self.saves, active=ACTIVE, refs={"menu": ["1"], "trigger": ["2"]},
                             launch=lambda: 3, close=closed2.append, sender=boom, read_skse_log=lambda: "", sleep=lambda _s: None)
        self.assertEqual(("FAIL", [7], "FAIL", [3]), (r1["status"], closed, r2["status"], closed2))

    def run_cycle(self, *, skse_after=5, location="Whiterun", gate="ok", touch_owner=False, ap_save=False, hooks=None):
        sender, clock, launches, seen = Sender(), [0], [], [0]
        self.owner("owner1.ess")
        def sleep(seconds):
            clock[0] += seconds
            saves = [l for l in sender.typed() if l == "save modopsng"]
            while seen[0] < len(saves):
                seen[0] += 1
                self.ess(location=location, skse=5 if len(launches) < 2 else skse_after)
                if touch_owner: self.owner("owner1.ess", 99)
                if ap_save:
                    self.owner("Save1_X.ess")
                    (self.saves / "Save1_X.skse").write_bytes(b"c")
        stub = types.ModuleType("modops_loggates")
        if gate == "ok": stub.skse_cosave_problems = lambda _t: []
        with mock.patch.dict(sys.modules, {"modops_loggates": stub}):
            res = ng.run_ap_cycle({"timeout_seconds": 60}, saves_dir=self.saves, active=ACTIVE, refs={"menu": ["1"], "trigger": ["2"]},
                                  launch=lambda: launches.append(1) or len(launches), close=lambda _p: None,
                                  sender=sender, read_skse_log=lambda: "", sleep=sleep, now=lambda: clock[0],
                                  on_hook=None if hooks is None else lambda tag, _p: tag in ("reload_menu", "after_load") and hooks.append((tag, sender.typed()[-1:])))
        return res, launches

    def test_cycle_outcomes(self):
        r_ap, _ = self.run_cycle(ap_save=True)
        self.assertEqual(("PASS", ["Save1_X.ess", "Save1_X.skse"], False, True),
                         (r_ap["status"], r_ap["cycle_saves"], (self.saves / "Save1_X.ess").exists() or (self.saves / "Save1_X.skse").exists(), (self.saves / "owner1.ess").exists()))
        r_ok, l_ok = self.run_cycle(hooks=(hooks := []))
        self.assertEqual(("PASS", 2, True), (r_ok["status"], len(l_ok), r_ok["owner_saves_untouched"]))
        self.assertEqual([("reload_menu", ["save modopsng"]), ("after_load", ["load modopsng"])], hooks)
        for name, kw, exp_status, exp_launches in (("zero_cosave", {"skse_after": 0}, "FAIL", None), ("owner_touch", {"touch_owner": True}, "FAIL", None),
                                                   ("missing_gate", {"gate": "missing"}, "UNVERIFIED", None), ("never_landed", {"location": "AP Start Cell"}, "UNVERIFIED", 1)):
            with self.subTest(name=name):
                res, launches = self.run_cycle(**kw)
                self.assertEqual(exp_status, res["status"])
                if kw.get("touch_owner"): self.assertFalse(res["owner_saves_untouched"])
                if exp_launches is not None: self.assertEqual(exp_launches, len(launches))

if __name__ == "__main__":
    unittest.main()
