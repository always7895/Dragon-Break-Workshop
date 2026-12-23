"""W20 X7: the gate 可以從 MO2 直接玩, the `due` contract, and log gates that no longer pass on what they forbid."""
import contextlib, io, itertools, json, os, random, re, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops, modops_audit, modops_done, modops_fastpath, modops_hardware, modops_hostlock, modops_models, modops_tour, modops_loggates as lg, modops_ready as ready, modops_stability, test_e9_done_report as e9
CJK, NOW = re.compile(r"[\u4e00-\u9fff]"), time.time()
class ReadyFixture(unittest.TestCase):
    """A playable install; every breaker below spoils exactly one check."""
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="x7-")))
        self.mo2, self.game = root / "MO2", root / "game"
        self.prof = self.mo2 / "profiles" / "P"
        for folder in (self.prof / "saves", self.mo2 / "mods/Good/SKSE/Plugins", self.mo2 / "overwrite", root / "dl", self.game / "Data", root / "ini"): folder.mkdir(parents=True)
        (loader := self.game / "skse64_loader.exe").write_bytes(b"x")
        for name in ("skse64_1_7_104.dll", "skse64_1_6_1170.dll"): (self.game / name).write_bytes(b"x")
        self.put(self.game / "runtime.version", "1.7.104.0")
        self.put(self.mo2 / "mods/Good/SKSE/Plugins/NGIO-NG.dll", "")
        self.ctx = SimpleNamespace(mo2=self.mo2, profile_dir=self.prof, profile="P", game=self.game, ini=root / "ini", backup=root / "backup", downloads=root / "dl", download_cache=None, catalogue=root / "cat.json", lang="zh")
        self.entries = [{"name": "Good", "kind": "nexus", "modid": 11, "fileid": 1, "tier": 500}, {"name": "Later", "kind": "nexus", "modid": 22, "fileid": 2, "tier": 500}, {"name": "Big", "kind": "nexus", "modid": 33, "fileid": 3, "tier": 4000}]
        self.put(self.ctx.catalogue, {"entries": self.entries})
        self.put(self.mo2 / "mods/Good/.modops-install.json", {"fileid": 1})
        for name, data in {"modops-size.json": {"size": 1000}, "modlist.txt": "+Good\n", "plugins.txt": "*Good.esp\n", "loadorder.txt": "Good.esp\n", "Skyrim.ini": "[Grass]\nfGrassMaxStartFadeDistance=12000\n",
                           "SkyrimPrefs.ini": "[SaveGame]\nfAutosaveEveryXMins=15.0000\n"}.items(): self.put(self.prof / name, data)
        self.put(self.mo2 / "ModOrganizer.ini", f"[General]\nselected_profile=@ByteArray(P)\n[customExecutables]\n1\\title=SKSE\n1\\binary={loader.as_posix()}\n1\\arguments=\n")
        self.procs, self.idle, self.vram, self.free, self.catalogue, self.in_job = {}, 3600, 1 << 20, 1 << 40, "c", False
        self.facts, self.battery, self.full, self.pad, self.sessions, self.stale, self.cpu = {}, False, False, False, {}, "", set()
        born = lambda pid: int((NOW + (3600 if pid == 9 else -3600) + 11644473600) * 1e7)
        for owner, name, fake in ((ready, "inputs", lambda ctx: {"toolkit": "t", "catalogue": self.catalogue, **self.facts}), (ready, "_in_job", lambda pid: self.in_job), (ready, "process_start", born), (modops, "_browser_download_dirs", lambda ctx: []),
                                  (modops_stability, "_toolhelp_processes", lambda *, strict=False: self.procs), (modops_stability, "_last_input_tick", lambda: 0), (modops_hardware, "on_battery", lambda: self.battery), (modops_hardware, "screen_taken", lambda: self.full), (modops_hardware, "gamepad_used", lambda: self.pad), (modops_hardware, "session_of", lambda pid: self.sessions.get(pid, 1)),
                                  (modops_fastpath, "untested", lambda ctx: self.stale), (modops_hostlock, "_cpu_only_llm_pids", lambda pids: self.cpu), (modops_models, "lacking", lambda: ()), (modops_stability, "_tick_ms", lambda: self.idle * 1000),
                                  (modops_hostlock, "lock_path", lambda: root / "host.lock"), (modops_hostlock, "free_vram_mib", lambda: self.vram), (modops_hostlock, "launch_floor", lambda: (0, 24576)), (ready.shutil, "disk_usage", lambda path: SimpleNamespace(free=self.free))): self.enterContext(mock.patch.object(owner, name, fake))
        self.tour("CLEAN")
        self.report()
    def fresh(self, *steps):
        self.doCleanups()
        self.setUp()
        for step in steps: step(self)
    def put(self, path, data): path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    def report(self, status="DONE"):
        self.put(self.prof / "modops-verify.json", {"state_hash": ready.state_hash(self.ctx)})
        self.put(self.prof / "modops-done.json", {"rows": [{"id": "lod", "status": status}], "inputs": {"toolkit": "t", "catalogue": "c"}, "go_started": NOW - 100})
    def input(self, name, was, now):
        self.put(self.prof / "modops-done.json", {**(d := json.loads((self.prof / "modops-done.json").read_text())), "inputs": {**d["inputs"], name: was}})
        self.facts[name] = now
    def tour(self, status, defect="crash", **more):  # a finished tour of this set
        self.put(self.prof / modops_tour.RECEIPT, {"state_hash": ready.state_hash(self.ctx), "stops": {"riften": {"status": status, "zh": "裂谷城", "defects": [defect]}}, **more})
    def ran(self, error=None):
        self.put(self.prof / "modops-verify.json", {"state_hash": ready.state_hash(self.ctx), "error": error})
        os.utime(self.prof / "modops-verify.json", (time.time() + 1,) * 2)
    def archive(self, name, age=90):
        (path := self.ctx.downloads / name).write_bytes(b"PK\x03\x04")
        os.utime(path, (time.time() - age,) * 2)
    BREAKERS = {
        "game_version": lambda s: s.put(s.game / "runtime.version", "1.7.200.0"),
        "done_rows": lambda s: s.report("NOT_DONE"),
        "tested_set": lambda s: (s.put(s.prof / "plugins.txt", "*Good.esp\n*New.esp\n"), s.put(s.prof / "loadorder.txt", "Good.esp\nNew.esp\n")),
        "qa_leftovers": lambda s: s.put(s.prof / "SkyrimPrefs.ini.modops-worldqa", ""),
        "play_settings": lambda s: s.put(s.prof / "Skyrim.ini", "[Grass]\nfGrassMaxStartFadeDistance=7000\n"),
        "mo2_entry": lambda s: (s.game / "skse64_loader.exe").unlink(),
        "load_order": lambda s: s.put(s.prof / "loadorder.txt", "Other.esp\nGood.esp\n"),
        "mo2_process": lambda s: s.procs.update({8: (1, "ModOrganizer.exe")}),
        "newest_save": lambda s: s.put(s.prof / "saves/ModOpsE3.ess", "x"),
        "world_tour": lambda s: s.tour("DEFECT"),
        "install_health": lambda s: s.put(s.prof / "modops-capacity.json", {"over_capacity": True})}
class GateTests(ReadyFixture):
    def test_every_state_blocks_exactly_the_broken_checks_and_says_so_in_chinese(self):
        self.assertEqual(set(ready.CHECKS), set(self.BREAKERS))
        rng = random.Random("x7-gate")
        for broken in [(), *((n,) for n in self.BREAKERS), *(rng.sample(sorted(self.BREAKERS), rng.randint(2, 8)) for _ in range(8))]:
            self.fresh(*(self.BREAKERS[name] for name in sorted(broken, key=lambda n: (n == "load_order", n))))  # done_rows before tested_set: a run reports before the later edit
            got = ready.gate(self.ctx)
            self.assertEqual(({n.upper() for n in broken}, not broken), (set(got["blockers"]), got["ready"]), got)
            self.assertTrue(all(CJK.search(r["zh"]) for r in got["checks"] if not r["ok"]))
    def test_missing_or_unreadable_evidence_never_passes_and_other_leftovers_block(self):
        more = {"DONE_ROWS": [lambda: (self.prof / "modops-done.json").unlink()], "TESTED_SET": [lambda: self.put(self.prof / "modops-verify.json", {"result": "VERIFY_PASS"}), lambda: setattr(self, "stale", "1 input(s) changed, first: install/a.esp")],
                "PLAY_SETTINGS": [lambda: self.put(self.prof / "SkyrimPrefs.ini", "[SaveGame]\nfAutosaveEveryXMins=9999\n"), lambda: (self.prof / "Skyrim.ini").unlink()],
                "MO2_ENTRY": [lambda: (self.mo2 / "ModOrganizer.ini").unlink(), lambda: self.put(self.mo2 / "ModOrganizer.ini", (self.mo2 / "ModOrganizer.ini").read_text().replace("(P)", "(Q)"))],
                "GAME_VERSION": [lambda: (self.game / "skse64_1_7_104.dll").unlink()], "MO2_PROCESS": [lambda p=p: (self.procs.update({2: (0, p), 9: (2, "ModOrganizer.exe")}), setattr(self, "in_job", True)) for p in ("chrome.exe", "nxmhandler.exe", "python.exe")],
                "QA_LEFTOVERS": [lambda: ((self.mo2 / "overwrite/SKSE/Plugins").mkdir(parents=True), self.put(self.mo2 / "overwrite/SKSE/Plugins/ModOpsQACoc.dll", ""))]}
        for blocker, spoil in ((b, f) for b, fs in more.items() for f in fs):
            self.fresh(lambda s: spoil())
            self.assertEqual([blocker], ready.gate(self.ctx)["blockers"])
        self.procs, self.in_job = {1: (0, "explorer.exe"), 9: (1, "ModOrganizer.exe")}, True  # opened after the test, from its own icon
        self.assertNotIn("MO2_PROCESS", ready.gate(self.ctx)["blockers"])
        self.procs = {9: (1, "ModOrganizer.exe")}  # its parent has ended (Explorer was restarted): unknown is no fault
        self.assertNotIn("MO2_PROCESS", ready.gate(self.ctx)["blockers"])
        self.fresh()
        self.put(self.prof / "saves/Save1.ess", "broken")  # the owner's own file: said, never a reason to run
        self.assertTrue((got := ready.gate(self.ctx))["ready"] and "Save1.ess" in "\n".join(ready.gate_lines(got)), got)
    def test_a_changed_file_is_found_and_the_full_scan_is_not_repeated(self):
        plugin, name = self.mo2 / "mods/Good/Good.esp", self.prof / "modops-ready-files.json"
        plugin.write_bytes(b"1")
        with mock.patch.object(modops_fastpath, "untested", return_value="") as scan:
            for change, scans in ((lambda: None, 1), (lambda: None, 1), (lambda: plugin.write_bytes(b"22"), 2), (plugin.unlink, 3), (lambda: self.put(self.mo2 / "mods/Good/meta.ini", "x"), 3), (lambda: self.put(name, {**json.loads(name.read_text()), "at": NOW - 90000}), 4)):
                change()  # the last one: deeper files are read again once a day
                self.assertEqual(("READY", scans), (ready.due(self.ctx)["action"], scan.call_count))
    def test_owner_save_of_an_older_set_only_advises(self):
        self.put(self.prof / "saves/Save1.ess", "x")
        os.utime(self.prof / "saves/Save1.ess", (NOW - 9000, NOW - 9000))
        with mock.patch.object(lg, "_ess_header"): got = ready.gate(self.ctx)
        self.assertTrue(got["ready"] and "請開始新遊戲" in "\n".join(ready.gate_lines(got)))
class DueTests(ReadyFixture):
    HOLDS = {"GAME_RUNNING": lambda s: s.procs.update({5: (1, "SkyrimSE.exe")}), "MO2_OPEN": lambda s: s.procs.update({9: (1, "ModOrganizer.exe")}), "SCREEN_LOCKED": lambda s: s.procs.update({6: (1, "LogonUI.exe")}), "ON_BATTERY": lambda s: setattr(s, "battery", True), "FULL_SCREEN": lambda s: setattr(s, "full", True),
             "OWNER_ACTIVE": lambda s: setattr(s, "idle", 60), "HOST_BUSY": lambda s: s.put(modops_hostlock.lock_path(), modops_hostlock.owner_record()), "DOWNLOADING": lambda s: s.archive("x.7z.part", 5), "DISK_SHORT": lambda s: setattr(s, "free", 1), "GPU_BUSY": lambda s: (setattr(s, "vram", 100), s.procs.update({4: (1, "llama-server.exe")}), setattr(s, "cpu", {4}))}
    TRIGGERS = {**{f"{n.split()[0].upper()}_CHANGED": (lambda s, n=n, v=v: s.input(n, *v)) for n, v in {"language": ("zh", "en"), "size": (1000, 1500), "hardware gpu": ("RTX 4070", "RTX 5090")}.items()}, "GAME_UPDATED": ReadyFixture.BREAKERS["game_version"],
                "NEW_ARCHIVE": lambda s: s.archive("Later mod-22-1-0-1700000000.zip"), "CATALOGUE_CHANGED": lambda s: setattr(s, "catalogue", "d"),
                **{n.upper(): f for n, f in ReadyFixture.BREAKERS.items() if n not in ("mo2_process", "game_version", "world_tour")}}
    def test_every_trigger_with_every_hold(self):
        self.assertEqual({"action": "READY", "reason": "READY", "zh": "可以從 MO2 直接玩了。"}, ready.due(self.ctx))
        rng, triggers = random.Random("x7-due"), itertools.cycle(self.TRIGGERS)
        for why, hold in [*((why, None) for why in self.TRIGGERS), *((next(triggers), hold) for hold in rng.sample([*self.HOLDS] * 2, 2 * len(self.HOLDS)))]:  # each trigger alone, each hold with two of them
            self.fresh(self.TRIGGERS[why], *([self.HOLDS[hold]] if hold else []))
            got = ready.due(self.ctx)
            self.assertEqual((("WAIT", hold) if hold else ("RUN", why), {"action", "reason", "zh"}), ((got["action"], got["reason"]), set(got)), (why, hold))
            self.assertTrue(CJK.search(got["zh"]))
        for name in self.HOLDS:  # nothing to do: no hold turns READY into WAIT
            self.fresh(self.HOLDS[name])
            self.assertEqual("READY", ready.due(self.ctx)["action"], name)
    def later(self, hours):  # moves the memory of `due` into the past
        memo = json.loads((self.prof / "modops-due.json").read_text())
        self.put(self.prof / "modops-due.json", {"runs": [[t - hours * 3600, k] for t, k in memo.get("runs", ())], "checked": memo.get("checked", NOW) - hours * 3600})
    def steps(self, *errors): return [(ready.due(self.ctx)["reason"], self.ran(e))[0] for e in errors]
    def test_two_failed_tries_then_the_cause_and_a_pause(self):
        self.fresh(self.BREAKERS["done_rows"], self.HOLDS["MO2_OPEN"])
        self.assertEqual(["MO2_OPEN"] * 3, self.steps(None, None, None))  # waiting costs no try
        self.procs = {}
        self.assertEqual(["DONE_ROWS", "DONE_ROWS", "TRIES_USED"], self.steps(*["ModopsError: 補丁產生失敗"] * 3))
        self.assertTrue(all(t in ready.due(self.ctx)["zh"] for t in ("補丁產生失敗", "執行報告")))  # one mod is missing too, but that is not the cause
        self.ran("ModopsError: 還缺 Nexus 檔案")
        self.assertIn("還差 1 個 Nexus 下載", ready.due(self.ctx)["zh"])  # Later; Big belongs to a larger size
        self.archive("Later mod-22-1-0-1700000000.zip")
        self.assertEqual(["NEW_ARCHIVE", "NEW_ARCHIVE", "TRIES_USED"], self.steps(None, None, None))
        self.later(13)
        self.assertEqual("NEW_ARCHIVE", ready.due(self.ctx)["reason"])
        for why, then in (("CATALOGUE_CHANGED", "READY"), ("LANGUAGE_CHANGED", "LANGUAGE_CHANGED")):  # a go that found nothing to do did not translate either
            self.fresh(self.TRIGGERS[why])
            self.assertEqual([why, True, then], [ready.due(self.ctx)["reason"], ready.reconfirm(self.ctx)["ready"], ready.due(self.ctx, count=False)["reason"] if then == "READY" else (self.ran(), ready.due(self.ctx)["reason"])[1]])
    def test_a_passing_trouble_is_no_try_and_a_day_has_a_cap(self):
        self.fresh(self.BREAKERS["done_rows"])
        for error in ("URLError: getaddrinfo failed", "HostLockError: game launch refused: free VRAM 6 GB", None):  # None: that go ended before it wrote a report
            self.assertEqual("RUN", ready.due(self.ctx)["action"])
            if error: self.ran(error)
            self.assertEqual("RETRY_LATER", ready.due(self.ctx)["reason"])
            self.later(1.1)
        got = []
        for n in range(8):  # every run changes the set
            self.put(self.prof / "plugins.txt", f"*Good{n}.esp\n")
            got += self.steps(None)
        self.assertEqual(["DAY_LIMIT"] * 3, got[-3:])
        self.later(24)
        self.assertEqual("RUN", ready.due(self.ctx)["action"])
    def test_ready_looks_once_a_week_and_always_says_a_full_disk(self):
        for hours, want in ((0, "READY"), (24 * 6, "READY"), (24 * 2, "WEEKLY_CHECK"), (0, "READY"), (24 * 6, "READY"), (24 * 2, "WEEKLY_CHECK")):  # the look failed or not: again in a week
            if hours: self.later(hours)
            self.assertEqual(want, ready.due(self.ctx)["reason"])
        for name, hold in self.HOLDS.items():
            self.fresh(hold, lambda s: s.put(s.prof / "modops-due.json", {"checked": NOW - 9 * 86400}))
            self.assertEqual("READY", ready.due(self.ctx)["action"], name)
        self.fresh(lambda s: setattr(s, "free", 19 << 30))
        self.assertRegex(ready.due(self.ctx)["zh"], "^可以從 MO2 直接玩了。.*不到 20 GB")
    def test_the_tour_starts_only_when_ready_and_idle_and_its_finding_does_not_lock_it_out(self):
        for steps, want in (([lambda s: s.tour("CLEAN", left=3)], "TOUR"), ([lambda s: s.tour("CLEAN", left=3), self.HOLDS["OWNER_ACTIVE"]], "READY"), ([lambda s: s.tour("CLEAN", left=3), self.BREAKERS["done_rows"]], "DONE_ROWS"),
                            ([lambda s: s.tour("REPAIRING")], "TOUR"), ([lambda s: s.tour("DEFECT")], "WORLD_TOUR")):  # repaired: look again; still wrong: say it
            self.fresh(*steps)
            self.assertEqual(want, ready.due(self.ctx)["reason"])
        self.fresh(lambda s: s.tour("CLEAN", left=3))
        self.assertEqual(["TOUR", "TOUR", "READY"], [ready.due(self.ctx)["action"] for _ in range(3)])  # a tour that never gets anywhere: twice in 12 hours
        self.BREAKERS["done_rows"](self)
        self.assertEqual("DONE_ROWS", ready.due(self.ctx)["reason"])  # a tour is no failed go
        with mock.patch.object(modops_tour, "repairs_pending", return_value=["face_forward"]):
            self.fresh()
            self.assertEqual({"action": "RUN", "reason": "TOUR_REPAIR"}, {k: v for k, v in ready.due(self.ctx).items() if k != "zh"})
    def test_small_false_alarms(self):
        for steps, want in (([self.BREAKERS["mo2_process"]], "MO2_OLD"), ([self.BREAKERS["done_rows"], self.HOLDS["SCREEN_LOCKED"], lambda s: s.sessions.update({6: 2})], "DONE_ROWS"),  # another account's sign-in screen
                            ([self.BREAKERS["done_rows"], lambda s: setattr(s, "pad", True)], "OWNER_ACTIVE"), ([lambda s: s.input("hardware width", 3840, None)], "READY")):  # a sleeping screen is no new screen
            self.fresh(*steps)
            self.assertEqual(want, ready.due(self.ctx)["reason"])
        self.fresh(self.BREAKERS["play_settings"])
        (self.mo2 / "mods/Good/SKSE/Plugins/NGIO-NG.dll").unlink()
        self.assertEqual("READY", ready.due(self.ctx)["action"])  # a list without a grass cache
    def test_only_a_wanted_new_archive_starts_a_run(self):
        for name, age, want in (("Good-11-1-0-1.zip", 90, "READY"), ("Else-99-1-0-1.zip", 90, "READY"), ("Later-22-1-0-1.zip", 9000, "READY"), ("Big-33-1-0-1.zip", 90, "READY"), ("0a1b2c3d", 90, "RUN"), ("Later-22-1-0-1.zip", 5, "WAIT")):
            self.fresh(lambda s: s.archive(name, age))
            self.assertEqual(want, ready.due(self.ctx)["action"], (name, age))
    def test_cli_prints_one_json_line_exits_zero_and_takes_no_host_lock(self):
        for boom in (False, True):
            with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(modops, "Context", side_effect=OSError("disk") if boom else None, return_value=self.ctx): self.assertEqual(0, modops.main(["due", "--profile", "P"]))
            self.assertEqual("CHECK_ERROR" if boom else "READY", json.loads(out.getvalue())["reason"])
        self.assertTrue(modops._skip_hostlock(["modops.py", "due", "--profile", "P"]))
class HonestRowTests(unittest.TestCase):
    def setUp(self):
        self.h = e9.DoneReportTests("run_report")
        self.h.setUp()
        self.addCleanup(self.h.tearDown)
    def world(self, **gates): return {"modops-world.json": {**e9.good_reports()["modops-world.json"], "log_gates": {**e9.e4_wrap(**gates), "rule_triage": {"dead_inis": ["Dead_DISTR.ini"]}}}}
    def test_a_dll_without_version_data_counts_only_beside_a_working_one(self):
        dll = lambda mod, name, st: {"mod": mod, "dll": name, "status": st, "effective": True, "winner": mod}
        for rows, want in (([dll("KCD", "ToggleHud.dll", "NON_PLUGIN")], "NOT_DONE"), ([dll("CL", "msdia140.dll", "NON_PLUGIN"), dll("CL", "CrashLogger.dll", "LOADED")], "DONE"), ([dll("CL", "msdia140.dll", "NON_PLUGIN"), dll("X", "x.dll", "LOADED")], "NOT_DONE")):
            rep = self.h.run_report({"modops-skse-scan.json": {"dlls": rows}, **self.world()})
            self.assertEqual((want, "DONE"), tuple(self.h.row(rep, rid)["status"] for rid in ("skse_inactive", "skse_dlls")))
            self.assertIn("Dead_DISTR.ini", rep["summary_zh"])
    def test_logs_and_rule_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder in ("mods/M", "SKSE"): (root / folder).mkdir(parents=True)
        for name, line, want in (("B", "[info] not needed, stays inactive", "DONE"), ("C", "[warning] functions work", "DONE"), ("A", "[C] X.dll is required. Parry for All will remain disabled.", "NOT_DONE")):  # from the log file to the row
            (root / f"SKSE/{name}.log").write_text(line, encoding="utf-8")
            e4 = lg.evaluate_e4(SimpleNamespace(ini=root, game=root), None, allow={})
            self.assertEqual(want, self.h.row(self.h.run_report(self.world(skse_inactive=e4["skse_inactive"])), "skse_inactive")["status"])
        for name, text in (("modlist.txt", "+M\n"), *((f"mods/M/{ini}_DISTR.ini", "; note\nSpell = 0x1~A.esp\nPerk = 0x2~A.esp\n") for ini in ("All", "Half"))): (root / name).write_text(text, encoding="utf-8")
        (root / lg.E4X_LOGS["spid"]).write_text("".join(f"\t[{i}_DISTR.ini] [0x{n}] (A.esp) FAIL - formID doesn't exist\n" for i, n in (("All", 1), ("All", 2), ("Half", 1))), encoding="utf-8")
        self.assertTrue(len(dead := lg.triage_rule_logs(root, root, root)["dead_inis"]) == 1 and dead[0].startswith("All_DISTR.ini") and dead[0] in lg.summary_lines({"rule_triage": {"dead_inis": dead}})[0])
    def test_script_errors_in_a_loop_or_in_bulk_are_not_done_and_single_ones_are_shown(self):
        head = "[12/23/2026 - 05:00:00PM] "
        error = lambda script, n: f'{head}error: Cannot call Foo() on a None object {n}\nstack:\n\t[q (FF0{n:05X})].{script}.Run() - "{script}.psc" Line ?\n'
        missing = f'{head}Cannot open store for class "GoneScript", missing file?\n{head}error: Script GoneScript cannot be bound to q (01000001) because the script does not exist\n'
        papyrus = lambda text: self.world(papyrus=lg.gate_papyrus(head + "log opened\n" + text, {}))
        row = lambda text, write=False: self.h.row(self.h.run_report(papyrus(text), write=write), "log_papyrus")
        self.assertTrue((first := row(error("OldScript", 1) + missing, True))["status"] == "DONE" and "1 個指令碼檔不存在" in first["warning"] and "OldScript" in first["warning"])
        self.assertEqual("DONE", row(error("OldScript", 77))["status"])  # another form id or number is the same error
        self.assertTrue((other := row(missing.replace("GoneScript", "OtherScript")))["status"] == "DONE" and "多了 1 種" in other["warning"] and "otherscript" in other["warning"].casefold())
        for text in ("".join(error("NewScript", n) for n in range(modops_done.PAPYRUS_LOOP + 1)), "".join(error(f"New{chr(97 + n)}Script", n) for n in range(modops_done.PAPYRUS_NEW + 1))):
            self.assertEqual(["NOT_DONE"] * 2, [row(text, write)["status"] for write in (True, False)])  # a failed run never becomes the baseline
    def test_every_receipt_reaches_the_gate_and_owner_text_is_chinese(self):
        gate, receipts = ready.gate, [n for n in e9.good_reports() if n != "modops-grass-auto.json"]  # grass: judged by the live cache status
        for overrides, go in (({}, "good"), *(({n: {"status": "FAIL", "error": "boom"}}, "good") for n in receipts), (dict.fromkeys(receipts), None)):  # every receipt from good to bad must reach the final gate
            rep = self.h.run_report(overrides, go_report=go, go_started=NOW - 60, from_go=True, gate=gate)
            self.assertEqual(bool(overrides), "DONE_ROWS" in rep["ready"]["blockers"], overrides)
            self.assertEqual([], [(r["id"], r["reason"]) for r in rep["rows"] if not CJK.search(r["reason"]) or r["id"] not in modops_done.LABEL_ZH])
        self.h.write_conflict_receipt(e9.conflict_summary(unpatched={"one_sided": 2, "both_changed": 3}))
        self.assertIn("還有 5 筆衝突沒有補丁", self.h.run_report()["summary_zh"])
        shown = {"pagefile": {}, "mods_enabled": 7, "plugins_enabled": 5, "undecided_menus": ["Menu A", "Menu B"], "size": 4000, "terrain_lod": "terrain LOD of 2026-08-30 is older than 175 of 201 winning landscape textures"}
        self.assertTrue(all(t in modops_done._summary_zh([], "DONE", shown) for t in ("7 個模組、5 個外掛", "2 個模組的設定選單還沒決定", "建於 2026-08-30，201 張地面貼圖中有 175 張更新")))
    def test_a_passed_run_records_the_set_it_tested(self):
        for tested in ("h", ""):  # the hash the launch recorded, never the one of now
            self.h.run_report({"modops-world.json": {**e9.good_reports()["modops-world.json"], "state_hash": tested}}, go_report=(go := e9.good_go_report()))
            self.assertEqual(tested, go["state_hash"])
if __name__ == "__main__": unittest.main()
