"""W3-BOOT: what every PC gets, and the first run from an empty Windows with each step missing once and cut once."""
import contextlib, datetime, hashlib, io, itertools, json, os, re, ssl, unittest, urllib.error
from pathlib import Path
from unittest import mock

from fixture import ROOT
import modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw, modops_hostlock as hl, test_fresh_bootstrap as fresh
GIB = 2 ** 30
SCALE = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["scale"]
SMALL = json.loads((ROOT / "config/smoke-tier.json").read_text(encoding="utf-8"))["entries"]
CARDS = [(v, d, g) for (v, d), sizes in {
    (0x10DE, 0x2B85): (8, 12, 16, 24, 32), (0x10DE, 0x1F82): (4, 6), (0x1002, 0x744C): (8, 16, 24), (0x8086, 0xE20B): (0, 6, 12)}.items() for g in sizes]
SCREENS = [(1280, 720, 60), (1920, 1080, 60), (2560, 1440, 144), (3440, 1440, 165), (3840, 2160, 240), (5120, 1440, 240), (7680, 4320, 360)]
def pc(ram=64, card=CARDS[4], screen=SCREENS[4], drives=(("C:", 900, False),), build=26100, arm64=False, hdr=False, on_battery=False):
    vendor, device, vram = card
    raw = {"width": screen[0], "height": screen[1], "refresh_hz": screen[2], "color_space": 12 if hdr else 0}
    backend = mock.Mock(**{"query_target_display.return_value": raw})
    gpu = hw.select_primary_gpu([{"vendor_id": vendor, "device_id": device, "vram_bytes": int(vram * GIB * 0.97) or 128 << 20, "description": "GPU", "driver_version": "1"}])
    return {"ram_gib": ram * 0.96, "gpu": gpu, "display": hw.probe_hdr_display(backend=backend), "drives": [dict(zip(("drive", "free_gib", "hdd"), d)) for d in drives], "build": build, "arm64": arm64, "on_battery": on_battery}
def plan(facts): return hw.plan_pc(facts, scale_cfg=SCALE, free_gib=hw.best_drive(facts["drives"])["free_gib"])

class EveryPc(unittest.TestCase):
    def test_every_pc_that_runs_the_game_gets_a_list_it_can_carry(self):
        presets = {p["name"] for p in json.loads((ROOT / "config/c1-presets.json").read_text(encoding="utf-8"))["presets"]}
        for ram, card, screen, free, hdd, build, hdr in itertools.product((8, 12, 16, 32, 64, 192), CARDS, SCREENS, (60, 180, 900), (False, True), (19045, 26100), (False, True)):
            facts = pc(ram, card, screen, (("C:", free, hdd),), build, hdr=hdr)
            got, key = plan(facts), (ram, card, screen, free, hdd)
            self.assertIsNone(got["refuse"], key)
            _, need_ram, need_vram, disk = next(r for r in hw.SIZE_LADDER if r[0] == got["size"])
            self.assertTrue(ram >= need_ram and card[2] >= need_vram and free >= disk == got["disk_gib"], key)
            self.assertTrue(got["preset"] in presets and got["texture_tier"] in ("1K", "2K", "4K") and got["text"].count("。") == 1, key)
            self.assertEqual("需要" in got["text"], got["size"] < hw.SIZE_LADDER[0][0], got["text"])
            floor = hl.launch_floor(int(facts["ram_gib"] * GIB), facts["gpu"]["vram_bytes"] >> 20)
            self.assertTrue(floor[0] <= facts["ram_gib"] * GIB / 2 and floor[1] < max(1, facts["gpu"]["vram_bytes"] >> 20), key)
            fg = facts["gpu"]["fg_supported"] and screen[2] >= hw.FG_MIN_HZ
            self.assertTrue(30 <= hw.vrr_frame_cap(screen[2], fg) <= screen[2], key)
    def test_more_hardware_never_gets_less(self):
        order = ["low", "medium", "high", "ultra-gi", "ultra"]
        rank = lambda facts: (lambda g: (g["size"], order.index(g["preset"]), g["texture_tier"]))(plan(facts))
        for (a, b), screen in itertools.product(itertools.combinations(sorted(CARDS[:5] + CARDS[-3:-2], key=lambda c: c[2]), 2), SCREENS):
            low, high = rank(pc(16, a, screen)), rank(pc(64, b, screen))
            self.assertTrue(all(x <= y for x, y in zip(low, high)), (a, b, screen))
        self.assertLess(order.index(plan(pc(card=CARDS[4], screen=SCREENS[6]))["preset"]), order.index(plan(pc(card=CARDS[4]))["preset"]))  # 8K costs four times 4K
    def test_a_pc_that_cannot_run_it_hears_why(self):
        for facts, why in ((pc(arm64=True), "ARM"), (pc(build=17000), "太舊"), (pc(ram=6), "記憶體只有 6 GB"), (pc(drives=(("C:", 20, False),)), "只剩 20 GB")): self.assertIn(why, plan(facts)["refuse"])
        self.assertIn("請接上電源", plan(pc(on_battery=True))["text"])
    def test_the_largest_fast_drive_wins(self):
        for drives, want in (((("C:", 100, False), ("D:", 900, False)), "D:"), ((("C:", 300, False), ("D:", 4000, True)), "C:"), ((("C:", 60, False), ("D:", 4000, True)), "D:"), ((("C:", 60, None),), "C:")):
            self.assertEqual(want, hw.best_drive(pc(drives=drives)["drives"])["drive"], drives)
        self.assertIsNone(hw.best_drive([]))
    def test_driver_age_and_reasons_to_wait(self):
        read = lambda hive, key, name: {"DriverVersion": "9", "DriverDate": "1-5-2025"}[name] if key.endswith("0001") else None
        with mock.patch.object(hw, "_reg_read", read):
            self.assertEqual({"date": "2025-01-05", "old": True}, hw.driver_age("9", today=datetime.date(2026, 1, 6)))
            self.assertEqual({}, hw.driver_age("8"))
        http = lambda code: urllib.error.HTTPError("https://x", code, "", {}, None)
        for exc, want in ((urllib.error.URLError(ssl.SSLCertVerificationError()), "時間"), (urllib.error.URLError("x"), "網路"), (ConnectionResetError(), "網路"), (http(503), "網路"), (PermissionError(), "防毒"), (http(404), None), (OSError(28, "full"), None)):
            self.assertRegex(str(boot.offline_reason(exc)), want or "None")

class Cut(BaseException): pass
class NewPc(fresh.FakeOps):
    """A Windows without anything; time passes only while the program waits, and the owner answers what it asks."""
    provision_host = boot.NativeOps.provision_host
    def __init__(self, case):
        super().__init__(case)
        self.calls, self.cut, self.driver, self.blocked, self.net, self.prompts, self.done = 0, None, False, True, 0, [], {"media_pack"}
        self.fast = case.base / "fast"
        self.fast.mkdir()
        self.root, self.version, self.said, self.other_scanner = self.fast / "Steam", "1.7.110.0", [], False
        self.library = self.root
    def __getattribute__(self, name):  # every request to Windows can be the last one before a power cut
        if name in ("download", "open_uri", "open_page", "start", "extract", "snapshot", "set_clipboard", "runtime_version", "pc", "documents", "steam_user", "steam_roots"):
            self.calls += 1
            if self.calls == self.cut: raise Cut(name)
        return object.__getattribute__(self, name)
    def pc(self): return pc(drives=((str(self.fast), 900, False),)) if self.driver else {**pc(drives=()), "gpu": None}
    def smart_app_control(self): return self.blocked
    def steam_roots(self): return [self.root] if (self.root / "steam.exe").is_file() else []
    def start(self, exe): self.user = self.user or 0
    def set_clipboard(self, text): self.clipboard = text
    def vcredist_installed(self, minimum): return "vcredist" in self.done
    def snapshot(self, ctx, files): return (path := self.case.base / "snap", path.mkdir(exist_ok=True))[0]
    def runtime_version(self, exe): return exe.read_text(encoding="utf-8")
    def download(self, url, target, sha256=None):
        self.net += 1
        if self.net % 2: raise urllib.error.URLError("cable pulled")
        super().download(url, target)
    def interactive(self): return True
    def elevate(self, ps1, task_path, sha):
        task = json.loads(Path(task_path).read_text(encoding="utf-8"))
        self.prompts.append(task["actions"])
        self.said.append("UAC")
        if self.other_scanner: return 24
        if "steam" in task["actions"]: (Path(task["steam_dir"]).mkdir(exist_ok=True), (Path(task["steam_dir"]) / "steam.exe").write_bytes(b"x"))
        self.done.update(task["actions"])
        Path(task_path).with_name("result.json").write_text(json.dumps({"schema": el.RESULT_SCHEMA, "run_id": task["run_id"], "steps": {a: {"status": "APPLIED"} for a in task["actions"]}}), encoding="utf-8")
        return 0
    def manifest(self, flags, done=0, depot="old"):
        (self.library / "steamapps" / "appmanifest_489830.acf").write_text(f'"AppState" {{ "appid" "489830" "StateFlags" "{flags}" "installdir" "Skyrim Special Edition" "AutoUpdateBehavior" "0" "BytesDownloaded" "{done}" "BytesToDownload" "100" "InstalledDepots" {{ "489833" {{ "manifest" "{depot}" }} }} }}', encoding="utf-8")
    def later(self, _seconds):
        self.driver, line = True, self.said[-1]
        self.blocked = self.blocked and "智慧型" not in line
        if "登入" in line: self.user = 7
        elif "無法自動安裝" in line: self.done |= {"vcredist", "directx"}
        elif "還沒有開始下載" in line and ("uri", "steam://install/489830") in self.events: self.manifest(1026, 40)
        elif "40%" in line:
            for rel, body in (("SkyrimSE.exe", self.version), ("Skyrim_Default.ini", "[General]\n"), ("Medium.ini", "[Display]\n"), *((f"Data/{m}", "x") for m in (*boot.REQUIRED_MASTERS, boot.VOICES))):
                (path := self.library / boot.GAME_DIR / rel).parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
            (self.library / boot.GAME_DIR / "Data" / boot.TEXTS).write_bytes(b"Skyrim_Chinese.STRINGS")
            self.manifest(4, 100)
        elif "主控台" in line:
            self.case.assertRegex(self.clipboard, r"\Adownload_depot 489830 489833 77\Z")
            (part := self.root / "steamapps/content/app_489830/depot_489833").mkdir(parents=True)
            (part / "SkyrimSE.exe").write_text("1.7.104.0", encoding="utf-8")
        elif "等待你點擊" in line: self.case.seed_skse()

class FirstRun(unittest.TestCase):
    setUp, seed_skse = fresh.FreshBootstrapOffline.setUp, fresh.FreshBootstrapOffline.seed_skse
    def fresh_pc(self):
        FirstRun.setUp(self)
        (self.owner_downloads / self.pins["artifacts"]["skse"]["filename"]).unlink()
        for name in ("steam", "directx"):
            self.pins["artifacts"][name] = {**self.pins["artifacts"]["vcredist"], "filename": name + ".exe", "url": f"https://github.com/x/{name}.exe", "sha256": hashlib.sha256(name.encode()).hexdigest()}
            self.payloads[f"https://github.com/x/{name}.exe"] = name.encode()
        self.pins["game_depots"] = {"489833": {"manifest": "77", "size": 9}}
        self.ops = NewPc(self)
        host = {c: lambda c=c: el._ok(c in self.ops.done) for c in el.ELEVATED_CHECKS}
        real = boot.read_json
        slow = lambda path, **kw: {"scale": SCALE, "entries": [{"name": n, "kind": "nexus", "modid": n, "archive_size_bytes": GIB} for n in SMALL]} if path.name == "modlist-catalog.json" else real(path, **kw)
        states = mock.Mock(**host, interactive=lambda: True, pagefile_plan=lambda: (None, []), is_reparse=lambda p: False)
        for p in (mock.patch.object(el, "NativeHost", return_value=states),
                  mock.patch.object(el, "launch_elevated", self.ops.elevate), mock.patch.object(el, "check_root", lambda p, host=None: str(p)), mock.patch.object(boot, "ensure_dotnet"), mock.patch.object(boot, "read_json", slow)):
            self.addCleanup(p.stop)
            p.start()
    def run_once(self):
        out, say = io.StringIO(), self.ops.said
        with contextlib.redirect_stdout(out), mock.patch("builtins.print", lambda *a, **k: say.append(str(a[0]))):
            run = boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, sleep=self.ops.later)
            return run.prepare(), run
    def test_from_an_empty_windows_with_one_prompt_and_one_sentence_at_a_time(self):
        self.fresh_pc()
        rec, run = self.run_once()
        self.assertEqual(("PROVISIONED", ["smoke", "1500"], [list(c for c in el.ELEVATED_CHECKS if c != "media_pack")]),
                         (rec["status"], run.go_sizes(), self.ops.prompts))
        self.assertLessEqual({"steam", "vcredist", "directx"}, set(self.ops.prompts[0]))  # SkyrimSE.exe cannot start without the last two
        self.assertEqual(1, sum(e[0] == "open_page" for e in self.ops.events))
        self.assertEqual("1.7.104.0", (self.ops.root / boot.GAME_DIR / "SkyrimSE.exe").read_text(encoding="utf-8"))
        self.assertTrue((self.ops.fast / "DBW/MO2/ModOrganizer.exe").is_file())
        lines = [l for l in self.ops.said if l.startswith("[bootstrap]")]
        self.assertEqual([], [l for l in lines if not re.search("[\u4e00-\u9fff]|Owner download required", l)])
        order = [next(i for i, l in enumerate(lines) if word in l) for word in ("顯示卡驅動程式", "智慧型", "1500 模組清單", "第一步：基本清單", "網路中斷", "Owner download", "正在開啟 Steam", "登入", "40%", "主控台", "已找到")]
        self.assertEqual(sorted(order), order)
        self.ops.user, self.ops.events[:] = None, []
        self.assertEqual("PROVISIONED", self.run_once()[0]["status"])
        self.assertFalse({"download", "extract", "open_page"} & {e[0] for e in self.ops.events})
        self.assertIn('"AutoUpdateBehavior" "1"', (self.ops.root / "steamapps/appmanifest_489830.acf").read_text(encoding="utf-8"))
        self.assertEqual(1, len(self.ops.prompts))
    def test_a_cut_at_any_moment_goes_on_with_the_next_start(self):
        self.fresh_pc()
        self.run_once()
        for cut in range(1, self.ops.calls, 5):  # all of them passed once; every fifth keeps it short
            with self.subTest(cut=cut):
                self.fresh_pc()
                self.ops.cut = cut
                self.assertRaises(Cut, self.run_once)
                self.ops.user = None  # Windows restarted
                self.assertEqual("PROVISIONED", self.run_once()[0]["status"])
                self.assertEqual(1, len(self.ops.prompts))
    def new_windows(self):
        """Steam is gone; a game and two installations sit on another drive, the older one with the newer complete test."""
        self.fresh_pc()
        self.ops.driver, self.ops.blocked, self.ops.version = True, False, "1.7.104.0"
        self.ops.library = self.ops.fast / "Games of mine"
        (self.ops.library / "steamapps").mkdir(parents=True)
        self.ops.said.append("40%")
        self.ops.later(0)  # the game with its manifest
        for name, result, age in (("a/tools of mine/MO2", "VERIFY_PASS", 200), ("b/x", "VERIFY_PASS", 900), ("c/y", "VERIFY_UNVERIFIED", 10)):
            (prof := self.ops.fast / name / "profiles" / "ModOps-Main").mkdir(parents=True)
            for rel, body in (("ModOrganizer.exe", "x"), ("mods/A/a.esp", "x"), ("modops/modlist-catalog-4000.json", "{}"),
                              ("profiles/ModOps-Main/modlist.txt", "+A"), ("profiles/ModOps-Main/modops-size.json", '{"size": 4000}'),
                              ("profiles/ModOps-Main/modops-verify.json", json.dumps({"result": result})),
                              ("ModOrganizer.ini", f"[General]\ngameName=Skyrim Special Edition\ngame_edition=Steam\ngamePath=@ByteArray(X:\\\\Gone\\\\Skyrim)\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=X:/Gone/Skyrim/skse64_loader.exe\n")):
                (path := self.ops.fast / name / rel).parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
            os.utime(prof / "modops-verify.json", (10 ** 9 - age, 10 ** 9 - age))
        (self.ops.fast / "backups" / "snapshot-1").mkdir(parents=True)
        (self.ops.fast / "a/tools of mine/MO2/profiles/ModOps-Main/modops-tune.json").write_text(json.dumps({"snapshot": str(self.ops.fast / "backups" / "snapshot-1")}), encoding="utf-8")
        return self.ops.fast / "a/tools of mine/MO2", self.ops.fast / "Games of mine"
    def test_a_new_windows_or_a_moved_program_goes_on_with_the_old_installation(self):
        for settings in ({}, {"mo2_root": "gone/Program/MO2", "backup_dir": "gone/Backups", "language": "zh"}):
            with self.subTest(settings=settings):
                mo2, library = self.new_windows()
                settings = {k: v if k == "language" else str(self.base / v) for k, v in settings.items()}
                (self.project / "config").mkdir()
                (self.project / "config/local-settings.json").write_text(json.dumps(settings), encoding="utf-8")
                rec, run = self.run_once()
                self.assertEqual((mo2.resolve(), (library / boot.GAME_DIR).resolve(), [None]), (run.context.mo2, run.game, run.go_sizes()))
                self.assertEqual((str(mo2 / "modops/modlist-catalog-4000.json"), str(self.ops.fast / "backups")), (run.settings["catalog"], run.settings["backup_dir"]))
                self.assertTrue((library / "steam.exe").is_file())  # the new Steam moves in with its old games
                self.assertFalse([e for e in self.ops.events if e[0] == "download" and "MO2" in e[1]] or [l for l in self.ops.said if "模組清單" in l or "登入" in l])
                ini = (mo2 / "ModOrganizer.ini").read_text(encoding="utf-8")
                self.assertTrue(f"binary={(run.game / 'skse64_loader.exe').as_posix()}" in ini and "Gone" not in ini, ini)
                self.assertEqual(str(self.ops.fast / "backups"), rec["settings"]["backup_dir"])
    def test_a_missing_drive_changes_nothing_and_a_search_always_ends(self):
        self.assertFalse(os.path.exists("Q:\\"))
        for key in ("mo2_root", "backup_dir", "downloads_dir"):
            self.new_windows()
            (path := self.project / "config/local-settings.json").parent.mkdir()
            path.write_text(kept := json.dumps({key: "Q:\\Modding\\X"}), encoding="utf-8")
            clock = iter(range(0, 10 ** 6, 40))
            run = boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, clock=lambda: next(clock), sleep=lambda s: None, wait_seconds=90)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(boot.BootstrapError, "磁碟 Q: 現在讀不到"): run.prepare()
            self.assertEqual((kept, [], False), (path.read_text(encoding="utf-8"), self.ops.prompts, (self.ops.fast / "DBW").exists()))
        defaults = boot.scan_drives.__kwdefaults__
        with mock.patch.dict(defaults, {"clock": iter(range(0, 10 ** 6, 100)).__next__} if "clock" in defaults else {}):  # a disk so slow that every look takes minutes
            self.assertEqual((3, 1), tuple(map(len, boot.scan_drives([self.ops.fast], "ModOps-Main"))))
    def test_steam_is_there_the_game_is_not(self):
        """Permission first, then the download, onto the drive that was judged; other virus scanners get the way that works."""
        for scanner in (False, True):
            self.fresh_pc()
            ops = self.ops
            ops.driver, ops.blocked, ops.version, ops.other_scanner, ops.root, ops.library = True, False, "1.7.104.0", scanner, self.base / "small/Steam", ops.fast / "SteamLibrary"
            (ops.root / "steamapps").mkdir(parents=True)
            (ops.root / "steam.exe").write_bytes(b"x")
            (ops.root / "steamapps/libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t{json.dumps(str(ops.root))}\n\t\t"contentid"\t\t"42"\n\t}}\n}}\n', encoding="utf-8")
            ops.done.add("steam")
            rec, run = self.run_once()
            self.assertEqual(("PROVISIONED", (ops.library / boot.GAME_DIR).resolve(), 1), (rec["status"], run.game, len(ops.prompts)))
            self.assertLess(ops.said.index("UAC"), next(i for i, l in enumerate(ops.said) if "正在開啟 Steam" in l))
            self.assertIn('"42"', (ops.root / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8"))
            self.assertEqual([], [l for l in ops.said if "再試一次" in l])
            self.assertEqual(scanner, {boot.INSTALL_PAGES[n] for n in ("vcredist", "directx")} <= {e[1] for e in ops.events if e[0] == "uri"})
    def test_missing_english_voices_come_from_steam(self):
        for user, uris in ((None, ["steam://validate/489830"]), (7, ["steam://gameproperties/489830", "steam://validate/489830"])):
            self.setUp()
            acf, voices = self.library / "steamapps/appmanifest_489830.acf", self.game / "Data" / boot.VOICES
            acf.write_text('"AppState" { "appid" "489830" "installdir" "Skyrim Special Edition" "UserConfig" { "language" "japanese" } }', encoding="utf-8")
            voices.unlink()
            self.ops.user = user
            with contextlib.redirect_stdout(out := io.StringIO()): self.assertTrue(boot.Bootstrap(self.project, ops=self.ops, pins=self.pins, sleep=lambda s: voices.write_bytes(b"x")).discover())
            self.assertEqual((uris, user is None), ([e[1] for e in self.ops.events if e[0] == "uri"], '"language" "english"' in acf.read_text(encoding="utf-8")))
            self.assertEqual(user is not None, "English" in out.getvalue())
    def test_the_first_evening_starts_small_and_grows(self):
        catalogue = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))
        costs = [boot.click_cost(catalogue, n) for n in (0, 1000, 1500)]
        self.assertTrue(costs == sorted(costs) and costs[0][0] <= 15 and costs[0][1] < 1, costs)  # one short sitting before the first game
        with contextlib.redirect_stdout(io.StringIO()): (run := boot.Bootstrap(self.project, ops=self.ops, pins=self.pins)).prepare()
        size = run.context.profile_dir / "modops-size.json"
        size.parent.mkdir(parents=True, exist_ok=True)
        for saved, want in ((None, ["smoke", "1500"]), ("smoke", ["1500"]), (1500, [None])):  # a cut after the base list still grows
            size.write_text(json.dumps({"size": saved}), encoding="utf-8")
            self.assertEqual(want, run.go_sizes())
    def test_a_game_update_is_undone_without_anybody(self):
        exe = self.game / "SkyrimSE.exe"
        self.ops.runtime_version = lambda path: path.read_text(encoding="utf-8")
        self.ops.attended = lambda: False
        exe.write_text("1.7.110.0", encoding="utf-8")
        repair = lambda: boot.repair_game_version(mock.Mock(profile="ModOps-Main", game=self.game), project=self.project, ops=self.ops, pins=self.pins)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertRegex(repair(), "1.7.110.0.*1.7.104")
            exe.write_text("1.7.104.0", encoding="utf-8")
            boot.Bootstrap(self.project, ops=self.ops, pins=self.pins).prepare()
            exe.write_text("1.7.110.0", encoding="utf-8")
            self.assertEqual(("", ""), (repair(), repair()))
        self.assertEqual(("1.7.104.0", "1.7.110.0"),
                         (exe.read_text(encoding="utf-8"), (self.project / ".bootstrap/game-before/1.7.110.0/SkyrimSE.exe").read_text(encoding="utf-8")))
if __name__ == "__main__": unittest.main()
