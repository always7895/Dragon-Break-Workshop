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

    def test_newgame_data_loaded_wait_floor_is_menu_timeout(self):  # Run 28: kDataLoaded took 531 s at --size 4000
        import inspect, modops, modops_stability as st
        src = inspect.getsource(modops.go_ap_cycle)
        self.assertIn("max(MENU_TIMEOUT, int(spec.get(\"launch_timeout\", 180)))", src)
        self.assertNotIn("max(180,", src)
        self.assertIn("launch(ctx, timeout=int(spec.get(\"launch_timeout\", 180))", src)
        self.assertEqual(900, st.MENU_TIMEOUT)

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

class TeardownAndRetryTests(unittest.TestCase):
    def setUp(self):
        import fixture as _fx
        self._fx = type("_Case", (_fx.FakeMO2, unittest.TestCase), {"runTest": lambda _s: None})()
        self._fx.setUp()
        self.addCleanup(self._fx.doCleanups)
    def test_mo2_teardown_and_ap_cycle_retry_contract(self):
        import argparse, subprocess
        import modops
        import modops_stability as st
        import modops_worldqa as wq
        case = self._fx
        case.catalog([])
        case.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        t = [0.0]
        def advance(dt):
            t[0] += dt
        seq1 = iter([["ModOrganizer.exe", "usvfs_proxy_x64.exe"], ["usvfs_proxy_x64.exe"], []])
        sleeps1 = []
        with mock.patch.object(modops, "terminate_tree") as kill_fn:
            res1 = modops._wait_mo2_teardown(888, 1234, timeout=5.0, processes=lambda: next(seq1, []), start_fn=lambda _p: 1234, sleep=lambda s: (sleeps1.append(s), advance(s)), monotonic=lambda: t[0])
        self.assertEqual([], res1)
        self.assertEqual([0.5, 0.5], sleeps1)
        kill_fn.assert_not_called()
        t[0] = 0.0
        killed = [False]
        with mock.patch.object(modops, "terminate_tree", side_effect=lambda *_a, **_kw: killed.__setitem__(0, True)) as kill_fn:
            res2 = modops._wait_mo2_teardown(888, 1234, timeout=1.0, processes=lambda: [] if killed[0] else ["ModOrganizer.exe"], start_fn=lambda _p: 1234, sleep=advance, monotonic=lambda: t[0])
        self.assertEqual([], res2)
        kill_fn.assert_called_once_with(888, timeout=15)
        for label, st_val, fn_val, procs in (
            ("pid_reuse", 1234, 9999, lambda: ["ModOrganizer.exe"]),
            ("none_start", None, 1234, lambda: ["ModOrganizer.exe"]),
            ("unknown_start", "unknown", "unknown", lambda: ["ModOrganizer.exe"]),
            ("no_mo2", 1234, 1234, lambda: ["usvfs_proxy_x64.exe"]),
        ):
            with self.subTest(case=label), mock.patch.object(modops, "terminate_tree") as kill_fn:
                t[0] = 0.0
                res = modops._wait_mo2_teardown(888, st_val, timeout=0.5, processes=procs, start_fn=lambda _p, v=fn_val: v, sleep=advance, monotonic=lambda: t[0])
                self.assertTrue(res)
                kill_fn.assert_not_called()
        t[0] = 0.0
        with mock.patch.object(modops, "terminate_tree") as kill_fn:
            self.assertEqual(["process_probe_error"], modops._wait_mo2_teardown(888, 1234, timeout=0.5, processes=lambda: (_ for _ in ()).throw(OSError("busy")), start_fn=lambda _p: 1234, sleep=advance, monotonic=lambda: t[0]))
        kill_fn.assert_not_called()
        for exc in (OSError("denied"), subprocess.TimeoutExpired("taskkill", 15)):
            t[0] = 0.0
            with self.subTest(exc=type(exc).__name__), mock.patch.object(modops, "terminate_tree", side_effect=exc) as kill_fn:
                res = modops._wait_mo2_teardown(888, 1234, timeout=0.5, processes=lambda: ["ModOrganizer.exe"], start_fn=lambda _p: 1234, sleep=advance, monotonic=lambda: t[0])
                self.assertEqual(["modorganizer.exe"], res)
                kill_fn.assert_called_once_with(888, timeout=15)
        ctx = case.ctx
        b_e3 = ctx.backup / "saves-e3"
        b_e3.mkdir(parents=True, exist_ok=True)
        (b_e3 / "manifest.json").write_text('{"schema": "modops.minimal-save-backup.v1", "count": 0}', encoding="utf-8")
        verify_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget = verify_budget
        ctx._go_report = modops._go_verify_record(argparse.Namespace(play=False, no_world_qa=False))
        cat_spec = {"enabled": True, "launch_timeout": 10}
        prefs_path = ctx.profile_dir / "SkyrimPrefs.ini"
        prefs_path.write_text("[MAIN]\nbSaveOnPause=1\n", encoding="utf-8")
        ap = case.base / "AlternatePerspective.esp"
        ap.write_bytes(b"")
        wait_calls = []
        close_order = []
        wait_seq = [[]]
        def fake_wait(mo2_pid=None, mo2_start=None, *, timeout=30.0, **_kw):
            wait_calls.append((mo2_pid, mo2_start, timeout))
            close_order.append(("wait", mo2_pid, mo2_start))
            return wait_seq.pop(0) if wait_seq else []
        def fake_stop(orig):
            close_order.append(("stop", orig))
            return []
        cycle_calls = [0]
        def launch_two_stage(c, **_kw):
            cycle_calls[0] += 1
            n = cycle_calls[0]
            c._go_launch_budget.backup = b_e3
            c._go_launch_budget.claim()
            if n == 1:
                c._last_game_launch = {"mo2_pid": 701, "mo2_start": 101, "booted": True, "game_pids": [901]}
                c._go_launch_budget.observe({901})
                return True
            if n == 2:
                c._last_game_launch = {"mo2_pid": 702, "mo2_start": None, "booted": False, "game_pids": []}
                raise modops.ModopsError("[launch] SkyrimSE.exe not observed; crash: none")
            c._last_game_launch = {"mo2_pid": 703, "mo2_start": 103, "booted": True, "game_pids": [902]}
            c._go_launch_budget.observe({902})
            return True
        def two_stage_cycle(spec, *, launch, close, **_kw):
            try:
                p1 = launch()
                close(p1)
                p2 = launch()
                close(p2)
                return {"status": "PASS"}
            except Exception as exc:
                return {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=fake_wait), \
             mock.patch.object(st, "stop_owned_skyrim", side_effect=fake_stop), \
             mock.patch.object(st, "skyrim_pids", side_effect=[{901}, {902}]), \
             mock.patch.object(st, "_data_loaded", return_value=True), \
             mock.patch.object(st, "latest_crash", return_value=None), \
             mock.patch("modops_ime.GameImeGuard") as ime_cls, \
             mock.patch.object(modops, "launch", side_effect=launch_two_stage) as launch_mock, \
             mock.patch.object(modops.time, "sleep") as sleep_fn:
            ime_cls.return_value.ensure.return_value = {"status": "IME_CLOSED"}
            ev = modops.go_ap_cycle(ctx, cycle=two_stage_cycle, spec=cat_spec)
        self.assertEqual("PASS", ev["status"])
        self.assertEqual(3, launch_mock.call_count)
        self.assertIs(ctx._go_launch_budget, verify_budget)
        self.assertEqual({"launch_attempts": 3, "game_pids": [901, 902], "retries": 1}, ctx._go_report["new_game_e3_launch"])
        self.assertEqual([("wait", None, None), ("stop", set()), ("wait", 701, 101), ("wait", None, None), ("wait", 702, None), ("stop", set()), ("wait", 703, 103)], close_order)
        self.assertIn(mock.call(3.0), sleep_fn.call_args_list)
        def fail_once_assert(fn, *, crash_val=None, blocked=False):
            wait_calls.clear()
            wait_seq[:] = [[], ["usvfs_proxy_x64.exe"]] if blocked else []
            with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
                 mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
                 mock.patch.object(modops, "_wait_mo2_teardown", side_effect=fake_wait), \
                 mock.patch.object(st, "latest_crash", return_value=crash_val), \
                 mock.patch.object(modops, "launch", side_effect=fn) as lm, \
                 mock.patch.object(modops.time, "sleep"):
                res = modops.go_ap_cycle(ctx, cycle=two_stage_cycle, spec=cat_spec)
            self.assertEqual("FAIL", res["status"])
            self.assertEqual(1, lm.call_count)
            self.assertIs(ctx._go_launch_budget, verify_budget)
            return res
        fail_once_assert(lambda c, **_kw: (setattr(c, "_last_game_launch", {"mo2_pid": 703, "mo2_start": None, "booted": False, "game_pids": [903]}), (_ for _ in ()).throw(modops.ModopsError("[launch] SkyrimSE.exe exited during 60 s boot check: crash"))))
        fail_once_assert(lambda c, **_kw: (setattr(c, "_last_game_launch", {"mo2_pid": 704, "mo2_start": None, "booted": False, "game_pids": []}), (_ for _ in ()).throw(modops.ModopsError("[launch] SkyrimSE.exe not observed; crash: recent.log"))), crash_val={"log": "recent.log"})
        fail_once_assert(lambda c, **_kw: (setattr(c, "_last_game_launch", {"mo2_pid": 705, "mo2_start": 105, "booted": False, "game_pids": []}), (_ for _ in ()).throw(modops.ModopsError("[launch] SkyrimSE.exe not observed; crash: none"))), blocked=True)
        wait_calls.clear()
        wait_seq.clear()
        def launch_always_missed(c, **_kw):
            c._go_launch_budget.backup = b_e3
            c._go_launch_budget.claim()
            c._last_game_launch = {"mo2_pid": 710 + launch_miss.call_count, "mo2_start": None, "booted": False, "game_pids": []}
            raise modops.ModopsError("[launch] SkyrimSE.exe not observed; crash: none")
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=fake_wait), \
             mock.patch.object(st, "latest_crash", return_value=None), \
             mock.patch.object(modops, "launch", side_effect=launch_always_missed) as launch_miss, \
             mock.patch.object(modops.time, "sleep"):
            ev_miss = modops.go_ap_cycle(ctx, cycle=two_stage_cycle, spec=cat_spec)
        self.assertEqual(("FAIL", 2, {"launch_attempts": 2, "game_pids": [], "retries": 1}), (ev_miss["status"], launch_miss.call_count, ctx._go_report["new_game_e3_launch"]))
        self.assertIn((711, None, 30.0), wait_calls)
        self.assertIn((712, None, 30.0), wait_calls)
        def launch_claim_then_preclaim_fail(c, **_kw):
            if launch_pre.call_count == 1:
                c._go_launch_budget.backup = b_e3
                c._go_launch_budget.claim()
                c._last_game_launch = {"mo2_pid": 720, "mo2_start": None, "booted": False, "game_pids": []}
                raise modops.ModopsError("[launch] SkyrimSE.exe not observed; crash: none")
            raise modops.ModopsError("[launch] SkyrimSE.exe already running; refusing second launch")
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=fake_wait), \
             mock.patch.object(st, "latest_crash", return_value=None), \
             mock.patch.object(modops, "launch", side_effect=launch_claim_then_preclaim_fail) as launch_pre, \
             mock.patch.object(modops.time, "sleep"):
            modops.go_ap_cycle(ctx, cycle=two_stage_cycle, spec=cat_spec)
        self.assertEqual({"launch_attempts": 1, "game_pids": [], "retries": 1}, ctx._go_report["new_game_e3_launch"])
        events = []
        orig_restore = wq.restore_stale
        def watch_restore(path):
            res = orig_restore(path)
            if res:
                events.append(("restore", Path(path).name))
            return res
        def wait_record(mo2_pid=None, mo2_start=None, *, timeout=30.0, **_kw):
            events.append(("drain", mo2_pid, mo2_start))
            return []
        def launch_lease_err(c, **_kw):
            c._last_game_launch = {"mo2_pid": 730, "mo2_start": 600, "booted": False, "game_pids": []}
            raise modops.DesktopLeaseError("lease lost")
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=wait_record), \
             mock.patch.object(wq, "restore_stale", side_effect=watch_restore), \
             mock.patch.object(modops, "launch", side_effect=launch_lease_err):
            with self.assertRaises(modops.DesktopLeaseError):
                modops.go_ap_cycle(ctx, cycle=lambda _s, *, launch, **_kw: launch(), spec=cat_spec)
        self.assertIs(ctx._go_launch_budget, verify_budget)
        self.assertIn(("drain", 730, 600), events)
        self.assertLess(events.index(("drain", 730, 600)), next(i for i, e in enumerate(events) if e[0] == "restore"))
        events.clear()
        def stop_record(orig):
            events.append(("stop", orig))
            return []
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=wait_record), \
             mock.patch.object(st, "stop_owned_skyrim", side_effect=stop_record), \
             mock.patch.object(st, "skyrim_pids", side_effect=ValueError("snapshot fail")), \
             mock.patch.object(wq, "restore_stale", side_effect=watch_restore), \
             mock.patch.object(modops, "launch", side_effect=lambda c, **_kw: setattr(c, "_last_game_launch", {"mo2_pid": 740, "mo2_start": 700, "booted": True, "game_pids": [940]}) or True):
            with self.assertRaises(ValueError):
                modops.go_ap_cycle(ctx, cycle=lambda _s, *, launch, **_kw: launch(), spec=cat_spec)
        self.assertIs(ctx._go_launch_budget, verify_budget)
        restore_idx = next(i for i, e in enumerate(events) if e[0] == "restore")
        self.assertTrue(events.index(("stop", set())) < events.index(("drain", 740, 700)) < restore_idx)
        events.clear()
        def post_launch_raise(_s, *, launch, **_kw):
            launch()
            raise modops.DesktopLeaseError("post-launch")
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=wait_record), \
             mock.patch.object(st, "stop_owned_skyrim", side_effect=stop_record), \
             mock.patch.object(st, "skyrim_pids", side_effect=[{941}]), \
             mock.patch.object(st, "_data_loaded", return_value=True), \
             mock.patch.object(wq, "restore_stale", side_effect=watch_restore), \
             mock.patch("modops_ime.GameImeGuard") as ime_cls, \
             mock.patch.object(modops.time, "sleep"), \
             mock.patch.object(modops, "launch", side_effect=lambda c, **_kw: setattr(c, "_last_game_launch", {"mo2_pid": 741, "mo2_start": 701, "booted": True, "game_pids": [941]}) or True):
            ime_cls.return_value.ensure.return_value = {"status": "IME_CLOSED"}
            with self.assertRaises(modops.DesktopLeaseError):
                modops.go_ap_cycle(ctx, cycle=post_launch_raise, spec=cat_spec)
        self.assertIs(ctx._go_launch_budget, verify_budget)
        restore_idx = next(i for i, e in enumerate(events) if e[0] == "restore")
        self.assertTrue(events.index(("stop", set())) < events.index(("drain", 741, 701)) < restore_idx)
        events.clear()
        stop_attempts = [0]
        def flaky_stop(orig):
            stop_attempts[0] += 1
            events.append(("stop", orig, stop_attempts[0]))
            if stop_attempts[0] == 1:
                raise ValueError("tasklist hiccup")
            return []
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=wait_record), \
             mock.patch.object(st, "stop_owned_skyrim", side_effect=flaky_stop), \
             mock.patch.object(st, "skyrim_pids", side_effect=[{942}]), \
             mock.patch.object(st, "_data_loaded", return_value=True), \
             mock.patch.object(wq, "restore_stale", side_effect=watch_restore), \
             mock.patch("modops_ime.GameImeGuard") as ime_cls, \
             mock.patch.object(modops.time, "sleep"), \
             mock.patch.object(modops, "launch", side_effect=lambda c, **_kw: setattr(c, "_last_game_launch", {"mo2_pid": 742, "mo2_start": 702, "booted": True, "game_pids": [942]}) or True):
            ime_cls.return_value.ensure.return_value = {"status": "IME_CLOSED"}
            with self.assertRaises(ValueError):
                modops.go_ap_cycle(ctx, cycle=lambda _s, *, launch, close, **_kw: close(launch()), spec=cat_spec)
        self.assertEqual(2, stop_attempts[0])
        self.assertIs(ctx._go_launch_budget, verify_budget)
        restore_idx = next(i for i, e in enumerate(events) if e[0] == "restore")
        self.assertTrue(events.index(("stop", set(), 2)) < events.index(("drain", 742, 702)) < restore_idx)
        events.clear()
        reenter_n = [0]
        def launch_reenter(c, **_kw):
            reenter_n[0] += 1
            events.append(("launch_call", reenter_n[0]))
            if reenter_n[0] == 1:
                c._last_game_launch = {"mo2_pid": 743, "mo2_start": 703, "booted": True, "game_pids": [943]}
            else:
                c._last_game_launch = {"mo2_pid": 745, "mo2_start": 705, "booted": True, "game_pids": [945]}
            return True
        def reenter_cycle(_s, *, launch, close, **_kw):
            launch()
            close(launch())
            return {"status": "PASS"}
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=wait_record), \
             mock.patch.object(st, "stop_owned_skyrim", side_effect=stop_record), \
             mock.patch.object(st, "skyrim_pids", side_effect=[{943}, {945}]), \
             mock.patch.object(st, "_data_loaded", return_value=True), \
             mock.patch("modops_ime.GameImeGuard") as ime_cls, \
             mock.patch.object(modops.time, "sleep"), \
             mock.patch.object(modops, "launch", side_effect=launch_reenter):
            ime_cls.return_value.ensure.return_value = {"status": "IME_CLOSED"}
            ev_reenter = modops.go_ap_cycle(ctx, cycle=reenter_cycle, spec=cat_spec)
        self.assertEqual("PASS", ev_reenter["status"])
        self.assertTrue(events.index(("launch_call", 1)) < events.index(("stop", set())) < events.index(("drain", 743, 703)) < events.index(("launch_call", 2)) < events.index(("drain", 745, 705)))
        events.clear()
        wait_n = [0]
        def interrupt_wait(mo2_pid=None, mo2_start=None, *, timeout=30.0, **_kw):
            wait_n[0] += 1
            events.append(("drain", mo2_pid, mo2_start, wait_n[0]))
            if wait_n[0] == 2:
                raise KeyboardInterrupt()
            return []
        with mock.patch.object(modops, "_esl_lookup", lambda _c: (lambda _n: False, {"alternateperspective.esp": (ap, "AP")})), \
             mock.patch("modops_newgame.resolve_ap_refs", return_value={"menu": ["1"], "trigger": ["2"], "start_cells": []}), \
             mock.patch.object(modops, "_wait_mo2_teardown", side_effect=interrupt_wait), \
             mock.patch.object(st, "stop_owned_skyrim", side_effect=stop_record), \
             mock.patch.object(st, "skyrim_pids", side_effect=[{944}]), \
             mock.patch.object(st, "_data_loaded", return_value=True), \
             mock.patch.object(wq, "restore_stale", side_effect=watch_restore), \
             mock.patch("modops_ime.GameImeGuard") as ime_cls, \
             mock.patch.object(modops.time, "sleep"), \
             mock.patch.object(modops, "launch", side_effect=lambda c, **_kw: setattr(c, "_last_game_launch", {"mo2_pid": 744, "mo2_start": 704, "booted": True, "game_pids": [944]}) or True):
            ime_cls.return_value.ensure.return_value = {"status": "IME_CLOSED"}
            with self.assertRaises(KeyboardInterrupt):
                modops.go_ap_cycle(ctx, cycle=lambda _s, *, launch, close, **_kw: close(launch()), spec=cat_spec)
        self.assertIs(ctx._go_launch_budget, verify_budget)
        restore_idx = next(i for i, e in enumerate(events) if e[0] == "restore")
        self.assertTrue(events.index(("drain", 744, 704, 2)) < events.index(("drain", 744, 704, 3)) < restore_idx)
        ctx._go_launch_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget.backup = b_e3
        fake_mo2 = mock.Mock(pid=4321)
        fake_mo2.poll.side_effect = [None, None, 1, 1]
        clock = [0.0]
        def tick():
            clock[0] += 6.0
            return clock[0]
        with mock.patch.object(wq, "restore_stale_overrides"), \
             mock.patch.object(wq, "prepare_plain_launch_qa", return_value={"status": "OK"}), \
             mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(st, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "game_save_backup"), \
             mock.patch.object(modops, "require_desktop_lease", return_value=None), \
             mock.patch.object(modops, "process_start", return_value=9988), \
             mock.patch.object(modops.subprocess, "Popen", return_value=fake_mo2), \
             mock.patch.object(modops, "terminate_tree", side_effect=OSError("tree locked")) as kill_mo2, \
             mock.patch.object(modops.time, "monotonic", side_effect=tick), \
             mock.patch.object(modops.time, "sleep"):
            with self.assertRaisesRegex(modops.ModopsError, r"SkyrimSE\.exe not observed"):
                modops.launch(ctx, timeout=5, keep_open=True, keep_profile_overrides=True)
        kill_mo2.assert_called_once_with(4321, timeout=15)
        fake_mo2.kill.assert_called_once_with()
        fake_mo2.wait.assert_called_once_with(timeout=10)
        self.assertIsNone(ctx._last_game_launch["mo2_start"])
        ctx._go_launch_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget.backup = b_e3
        still_mo2 = mock.Mock(pid=4324)
        still_mo2.poll.return_value = None
        still_mo2.wait.side_effect = subprocess.TimeoutExpired("mo2", 10)
        clock[0] = 0.0
        with mock.patch.object(wq, "restore_stale_overrides"), \
             mock.patch.object(wq, "prepare_plain_launch_qa", return_value={"status": "OK"}), \
             mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(st, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "game_save_backup"), \
             mock.patch.object(modops, "require_desktop_lease", return_value=None), \
             mock.patch.object(modops, "process_start", return_value=9991), \
             mock.patch.object(modops.subprocess, "Popen", return_value=still_mo2), \
             mock.patch.object(modops, "terminate_tree", side_effect=OSError("tree locked")) as kill_still, \
             mock.patch.object(modops.time, "monotonic", side_effect=tick), \
             mock.patch.object(modops.time, "sleep"):
            with self.assertRaisesRegex(modops.ModopsError, r"SkyrimSE\.exe not observed"):
                modops.launch(ctx, timeout=5, keep_open=True, keep_profile_overrides=True)
        kill_still.assert_called_once_with(4324, timeout=15)
        still_mo2.kill.assert_called_once_with()
        still_mo2.wait.assert_called_once_with(timeout=10)
        self.assertEqual(9991, ctx._last_game_launch["mo2_start"])
        ctx._go_launch_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget.backup = b_e3
        exited_mo2 = mock.Mock(pid=4322)
        exited_mo2.poll.return_value = 0
        clock[0] = 0.0
        with mock.patch.object(wq, "restore_stale_overrides"), \
             mock.patch.object(wq, "prepare_plain_launch_qa", return_value={"status": "OK"}), \
             mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(st, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "game_save_backup"), \
             mock.patch.object(modops, "require_desktop_lease", return_value=None), \
             mock.patch.object(modops, "process_start", return_value=9989), \
             mock.patch.object(modops.subprocess, "Popen", return_value=exited_mo2), \
             mock.patch.object(modops, "terminate_tree") as kill_neg, \
             mock.patch.object(modops.time, "monotonic", side_effect=tick), \
             mock.patch.object(modops.time, "sleep"):
            with self.assertRaisesRegex(modops.ModopsError, r"SkyrimSE\.exe not observed"):
                modops.launch(ctx, timeout=5, keep_open=True, keep_profile_overrides=True)
        kill_neg.assert_not_called()
        exited_mo2.kill.assert_not_called()
        ctx._go_launch_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget.backup = b_e3
        play_mo2 = mock.Mock(pid=4323)
        play_mo2.poll.return_value = None
        play_pids = iter([set(), {55}, {55}])
        owned_mock = mock.Mock(pid=55)
        owned_mock.launch_identities.return_value = {}
        guard_mock = mock.Mock()
        guard_mock.lease_lost = False
        guard_mock.start.return_value = guard_mock
        guard_mock.stop.return_value = []
        guard_mock.evidence.return_value = None
        ime_mock = mock.Mock(last={"status": "IME_CLOSED"})
        ime_mock.ensure.return_value = {"status": "IME_CLOSED"}
        t_play = [0.0]
        def tick_play():
            t_play[0] += 31.0
            return t_play[0]
        with mock.patch.object(wq, "restore_stale_overrides"), \
             mock.patch.object(wq, "prepare_plain_launch_qa", return_value={"status": "OK"}), \
             mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(st, "skyrim_pids", side_effect=lambda: next(play_pids, {55})), \
             mock.patch.object(st, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(st, "ManagedSkyrimProcess", return_value=owned_mock), \
             mock.patch.object(st, "_skyrim_hwnd", return_value=55), \
             mock.patch.object(st, "PlayFocusGuardian", return_value=guard_mock), \
             mock.patch("modops_ime.GameImeGuard", return_value=ime_mock), \
             mock.patch.object(modops, "game_save_backup"), \
             mock.patch.object(modops, "require_desktop_lease", side_effect=lambda b: (_ for _ in ()).throw(modops.DesktopLeaseError("play lease")) if b == "play_observe" else "lease"), \
             mock.patch.object(modops, "process_start", return_value=9990), \
             mock.patch.object(modops.subprocess, "Popen", return_value=play_mo2), \
             mock.patch.object(modops, "terminate_tree") as kill_play, \
             mock.patch.object(modops.time, "monotonic", side_effect=tick_play), \
             mock.patch.object(modops.time, "sleep"):
            self.assertFalse(modops.launch(ctx, timeout=100, keep_open=True, play_session=True))
        kill_play.assert_not_called()
        play_mo2.kill.assert_not_called()
        owned_mock.stop.assert_not_called()
