"""M2 bootstrap UAC scratch flow, PowerShell helpers, hardware/display/upscaler plans and audio device checks."""
import ast, base64, contextlib, ctypes, hashlib, itertools, json, os, random, re, shutil, subprocess, sys
import tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_audio as au, modops_elevate as el, modops_hardware as hw

# W-M2-1 OD-1A: single UAC helper. Offline: no real UAC, no registry writes.
TOOLS = Path(__file__).resolve().parents[1] / "tools"

LANE = Path(__file__).resolve().parents[2]
PS1 = TOOLS / "bootstrap-elevated.ps1"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

class FakeHost:
    def __init__(self, **states):
        self.states = {c: "COMPLIANT" for c in el.ELEVATED_CHECKS} | states
        self.reparse, self.fixed, self.tty = set(), True, True
    def __getattr__(self, name):
        if name in el.ELEVATED_CHECKS:
            return lambda: self.states[name]
        raise AttributeError(name)
    def drive_fixed(self, s): return self.fixed
    def is_reparse(self, p): return str(p) in self.reparse
    def interactive(self): return self.tty
    def pagefile_plan(self): return self.states["pagefile"], [r"C:\pagefile.sys 16384 32768"]

def defender_pick_cases(case, pick):
    """Shared by the ps1 and Python pickers: numeric version then revision; -evil, a.b.c.d.e and junctions never win."""
    import _winapi
    case.plat, case.fallback = plat, fallback = case.root / "Platform", case.root / "Windows Defender" / "MpCmdRun.exe"
    for name in ("4.18.9.0", "4.18.26090.9-0", "4.18.26100.4-0", "4.18.26100.4-1", "4.18.26100.4-evil", "4.18.30000.1.1"):
        (plat / name).mkdir(parents=True)
        (plat / name / "MpCmdRun.exe").write_bytes(b"MZ")
    for link in ("4.18.99999.1-9", "CurrentVersion"):
        _winapi.CreateJunction(str(plat / "4.18.26100.4-evil"), str(plat / link))
    fallback.parent.mkdir()
    fallback.write_bytes(b"MZ")
    for want in ("4.18.26100.4-1", "4.18.26100.4-0", "4.18.26090.9-0", "4.18.9.0"):
        case.assertEqual([str(plat / want / "MpCmdRun.exe")], pick(), want)
        shutil.rmtree(plat / want)
    case.assertEqual([str(fallback)], pick())
    case.fallback = case.root / "missing.exe"
    case.assertEqual([], pick())

class ScratchCase(unittest.TestCase):
    """Roots must sit outside TEMP, so scratch lives in the lane folder."""
    @staticmethod
    def _clean_scratch():
        with contextlib.suppress(OSError): (LANE / ".scratch").rmdir()

    def setUp(self):
        el._LATCH.clear()
        (LANE / ".scratch").mkdir(exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=LANE / ".scratch"))
        self.addCleanup(self._clean_scratch)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(el._LATCH.clear)
        for d in ("proj/config", "game", "mo2", "backup", "proj/.bootstrap/downloads"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        r = {k: str(self.root / v) for k, v in (("game_root", "game"), ("mo2_root", "mo2"), ("backup_dir", "backup"))}
        (self.root / "proj/config/local-settings.json").write_text(json.dumps(r), encoding="utf-8")
        self.b = SimpleNamespace(project_root=str(self.root / "proj"), cache_root=None, installers={}, **r)

    def receipt(self):
        return json.loads((self.root / "proj/.bootstrap/elevation-receipt.json").read_text(encoding="utf-8"))

class PlanProperties(unittest.TestCase):
    def test_single_prompt_and_idempotence_exhaustive(self):
        rng = random.Random(20261204)
        for combo in itertools.product(el.STATES, repeat=len(el.ELEVATED_CHECKS)):
            state = dict(zip(el.ELEVATED_CHECKS, combo))
            plan = el.plan_actions(state)
            self.assertEqual([c for c in el.ELEVATED_CHECKS if state[c] == "MISSING"], plan)
            self.assertEqual(1 if plan else 0, el.prompt_count(plan))
            self.assertTrue(set(plan) <= el.ALLOWED_ACTIONS)
            outcome = {c: rng.choice(("COMPLIANT", "SETTLED")) for c in plan}
            self.assertEqual([], el.plan_actions(el.apply_plan(state, outcome)))

    def test_pagefile_target_formula(self):
        for ram in range(2048, 262145, 1024):
            init, top = el.pagefile_target(ram)
            self.assertTrue(init % 1024 == 0 and top % 1024 == 0, ram)
            self.assertTrue(4096 <= init <= top and top >= 20480 and ram + top >= 49152, ram)
        self.assertEqual((20480, 40960), el.pagefile_target(8192))
        self.assertEqual((16384, 32768), el.pagefile_target(16384))
        self.assertEqual((10240, 20480), el.pagefile_target(65536))

    def test_pagefile_plan_never_shrinks_and_keeps_other_drives(self):
        rng = random.Random(20261204)
        for _ in range(250):
            ram = rng.randrange(4096, 65536, 1024)
            cur = [rng.randrange(1024, 8192), rng.randrange(8192, 16384)]
            other = f"E:\\pagefile.sys {rng.randrange(1024, 4096)} 4096"
            state, rows = el.pagefile_plan([other, f"C:\\pagefile.sys {cur[0]} {cur[1]}"], ram, 10**6)
            if state == "COMPLIANT":
                self.assertGreaterEqual(4096 + cur[1], el.pagefile_target(ram)[1])
                continue
            self.assertEqual("MISSING", state)
            self.assertEqual(other, rows[0])
            new = [int(v) for v in rows[1].split()[1:]]
            self.assertTrue(new[0] >= cur[0] and new[1] >= cur[1] and new[0] <= new[1])

    def test_pagefile_plan_states(self):
        self.assertEqual(("UNVERIFIED", None), el.pagefile_plan(None, 16384, 10**6))
        self.assertEqual("COMPLIANT", el.pagefile_plan([r"?:\pagefile.sys"], 8192, 0)[0])
        self.assertEqual("COMPLIANT", el.pagefile_plan([r"C:\pagefile.sys 0 0"], 8192, 0)[0])
        self.assertEqual("SETTLED", el.pagefile_plan([r"C:\pagefile.sys 1024 2048"], 8192, 20000)[0])
        self.assertEqual("MISSING", el.pagefile_plan([], 8192, 10**6)[0])

class RootContainment(ScratchCase):
    def test_bad_roots_rejected_before_any_prompt(self):
        host, temp = FakeHost(), os.environ.get("TEMP", r"C:\Windows\Temp")
        bad = ["relative\\x", r"\\server\share\x", "\\\\?\\C:\\x", "C:\\", r"C:\Program Files\x",
               r"C:\ProgramData\x", temp + r"\x", r"C:\Users", os.environ["USERPROFILE"], r"C:\a*b",
               r"C:\%TEMP%\x", r"C:\a\..\b", "C:\\a\\", "", None]
        for path in bad:
            with self.assertRaises(el.ElevationError, msg=path) as cm:
                el.check_root(path, host=host)
            self.assertEqual(20, cm.exception.code)
        self.assertEqual(self.b.game_root, el.check_root(self.b.game_root, host=host))
        host.reparse.add(str(Path(self.b.game_root).parent))
        self.assertRaises(el.ElevationError, el.check_root, self.b.game_root, host=host)
        host.reparse.clear()
        host.fixed = False
        self.assertRaises(el.ElevationError, el.check_root, self.b.game_root, host=host)
        with mock.patch.dict(os.environ, {"USERPROFILE": r"C:\Windows\ServiceProfiles\NetworkService"}):
            with self.assertRaises(el.ElevationError) as cm:
                el.check_root(r"C:\Users", host=host)
            self.assertEqual(20, cm.exception.code)

    def test_native_host_accepts_lane_scratch(self):
        self.assertEqual(self.b.mo2_root, el.check_root(self.b.mo2_root))

    def test_installer_pin_mismatch_is_exit_21_with_zero_launches(self):
        exe = self.root / "proj/.bootstrap/downloads/vc_redist.x64.exe"
        exe.write_bytes(b"MZ installer")
        good = hashlib.sha256(exe.read_bytes()).hexdigest()
        calls = []
        for sha, name in ((good[:-1] + ("0" if good[-1] != "0" else "1"), exe.name), (good, "other.exe")):
            self.b.installers = {"vcredist": {"path": str(exe), "sha256": sha, "filename": name}}
            rec = el.run(self.b, host=FakeHost(vcredist="MISSING"), launcher=lambda *a: calls.append(a))
            self.assertEqual(("FAILED", 21), (rec["status"], rec["exit_code"]))
        self.assertEqual([], calls)
        self.b.installers = {"vcredist": {"path": str(exe), "sha256": good, "filename": exe.name}}
        task = el.build_task(self.b, ["vcredist", "pagefile"], FakeHost())
        self.assertEqual([{"check": "vcredist", "path": str(exe), "sha256": good, "filename": exe.name}], task["installers"])
        self.assertFalse({"stage_dir", "stage_root"} & set(task))

class RunFlow(ScratchCase):
    def test_compliant_or_unattended_never_prompts(self):
        calls = []
        rec = el.run(self.b, host=FakeHost(pagefile="SETTLED", wer="NOT_APPLICABLE"), launcher=lambda *a: calls.append(a))
        self.assertEqual(("ALREADY_COMPLIANT", 0), (rec["status"], rec["uac_prompts"]))
        host = FakeHost(long_paths="MISSING")
        host.tty = False
        rec = el.run(self.b, host=host, launcher=lambda *a: calls.append(a))
        self.assertEqual(("ELEVATION_REQUIRED_NONINTERACTIVE", 0, 22), (rec["status"], rec["uac_prompts"], rec["exit_code"]))
        self.assertEqual([], calls)
        self.assertEqual("ELEVATION_REQUIRED_NONINTERACTIVE", self.receipt()["status"])

    def launch_with(self, host, steps, code=0, run_id=None, after=None):
        def launcher(ps1, task_path, sha):
            self.assertEqual(hashlib.sha256(Path(task_path).read_bytes()).hexdigest(), sha)
            task = json.loads(Path(task_path).read_text(encoding="utf-8"))
            res = {"schema": el.RESULT_SCHEMA, "run_id": run_id or task["run_id"], "steps": steps, "reboot_reasons": []}
            Path(task_path).with_name("result.json").write_text(json.dumps(res), encoding="utf-8")
            host.states.update(after or {})
            return code
        return el.run(self.b, host=host, launcher=launcher)

    def test_spoofed_applied_without_postcondition_is_downgraded(self):
        host = FakeHost(long_paths="MISSING", wer="MISSING")
        applied = {"long_paths": {"status": "APPLIED"}, "wer": {"status": "APPLIED"}}
        rec = self.launch_with(host, applied, after={"long_paths": "COMPLIANT"})
        self.assertEqual("APPLIED", rec["actions"]["long_paths"]["status"])
        self.assertEqual("FAILED_POSTCONDITION", rec["actions"]["wer"]["status"])
        self.assertEqual(("PARTIAL", 1), (rec["status"], rec["uac_prompts"]))
        run_dir = Path(rec["rollback_file"]).parent
        self.assertEqual(["rollback.json"], sorted(p.name for p in run_dir.iterdir()))

    def test_result_from_another_run_is_ignored_and_declined_maps(self):
        host = FakeHost(long_paths="MISSING")
        rec = self.launch_with(host, {"long_paths": {"status": "APPLIED"}}, run_id="0" * 32)
        self.assertEqual("NOT_RUN", rec["actions"]["long_paths"]["status"])
        self.assertEqual("DECLINED", self.launch_with(FakeHost(wer="MISSING"), {}, code=22)["status"])
        self.assertEqual("REBOOT_REQUIRED", self.launch_with(FakeHost(wer="MISSING"), {}, code=10)["status"])
        self.assertEqual("FAILED_TIMEOUT", self.launch_with(FakeHost(wer="MISSING"), {}, code=el.EXIT_TIMEOUT)["status"])

    def test_second_prompt_refused_by_latch(self):
        el._LATCH.append("first")
        with self.assertRaises(el.ElevationError) as cm:
            el.install_single(r"C:\x\vc_redist.x64.exe")
        self.assertEqual(22, cm.exception.code)

    def test_unpinned_installers_are_skipped_not_fatal(self):
        seen = []
        host = FakeHost(dotnet_desktop="MISSING", long_paths="MISSING")
        def launcher(ps1, task_path, sha):
            task = json.loads(Path(task_path).read_text(encoding="utf-8"))
            seen.append((task["actions"], task["installers"]))
            res = {"schema": el.RESULT_SCHEMA, "run_id": task["run_id"], "steps": {"long_paths": {"status": "APPLIED"}}}
            Path(task_path).with_name("result.json").write_text(json.dumps(res), encoding="utf-8")
            host.states["long_paths"] = "COMPLIANT"
            return 0
        rec = el.run(self.b, host=host, launcher=launcher)
        self.assertEqual([(["long_paths"], [])], seen)
        self.assertEqual(("PARTIAL", 1, "OWNER_PIN_REQUIRED", "APPLIED"),
                         (rec["status"], rec["uac_prompts"], rec["actions"]["dotnet_desktop"]["status"], rec["actions"]["long_paths"]["status"]))
        self.assertEqual("COMPLIANT", rec["state"]["long_paths"])
        calls = []
        rec = el.run(self.b, host=FakeHost(vcredist="MISSING", dotnet_desktop="MISSING"), launcher=lambda *a: calls.append(a))
        self.assertEqual(("OWNER_PIN_REQUIRED", 21, 0, []), (rec["status"], rec["exit_code"], rec["uac_prompts"], calls))
        self.assertEqual({"vcredist": {"status": "OWNER_PIN_REQUIRED"}, "dotnet_desktop": {"status": "OWNER_PIN_REQUIRED"}}, rec["actions"])
        with self.assertRaises(KeyError): el.build_task(self.b, ["vcredist"], FakeHost())  # direct callers stay strict

    def test_unreadable_defender_trusts_this_runs_result(self):
        class Win11Host(el.NativeHost):
            def __init__(self, bootstrap, extra=None):
                super().__init__(bootstrap)
                self.extra = extra or {}
            def __getattribute__(self, name):
                if name in el.ELEVATED_CHECKS and name != "defender_exclusions":
                    extra = object.__getattribute__(self, "extra")
                    return lambda: extra.get(name, "COMPLIANT")
                return object.__getattribute__(self, name)
            def interactive(self): return True
        def defender(stdout):
            return mock.patch.object(el.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout, ""))
        def launcher(ps1, task_path, sha):
            task = json.loads(Path(task_path).read_text(encoding="utf-8"))
            res = {"schema": el.RESULT_SCHEMA, "run_id": task["run_id"], "steps": {c: {"status": "APPLIED"} for c in task["actions"]}}
            Path(task_path).with_name("result.json").write_text(json.dumps(res), encoding="utf-8")
            host.extra.update({c: "COMPLIANT" for c in task["actions"] if c != "defender_exclusions"})
            return 0
        host = Win11Host(self.b)
        with defender("MODE=Normal|True\nN/A: Must be an administrator to view exclusions\n"):
            rec1 = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("PROVISIONED", "APPLIED", "COMPLIANT", None), (rec1["status"], rec1["actions"]["defender_exclusions"]["status"],
                                                                               rec1["state"]["defender_exclusions"], host._pending_receipt))
            rec2 = el.run(self.b, host=host, launcher=launcher)
            rec3 = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("ALREADY_COMPLIANT", 0, rec1["rollback_file"], "APPLIED"),
                             (rec2["status"], rec2["uac_prompts"], rec2["rollback_file"], rec2["actions"]["defender_exclusions"]["status"]))
            self.assertEqual(("ALREADY_COMPLIANT", 0, rec1["rollback_file"], rec1["exclusion_roots"], "APPLIED"),
                             (rec3["status"], rec3["uac_prompts"], rec3["rollback_file"], rec3["exclusion_roots"], rec3["actions"]["defender_exclusions"]["status"]))
        (self.root / "proj/.bootstrap/elevation-receipt.json").unlink()
        with defender("MODE=Normal|True\nC:\\Elsewhere\n"):
            rec = el.run(self.b, host=Win11Host(self.b), launcher=launcher)
        self.assertEqual(("PARTIAL", "FAILED_POSTCONDITION", "MISSING"), (rec["status"], rec["actions"]["defender_exclusions"]["status"], rec["state"]["defender_exclusions"]))

    def test_win11_defender_and_rollback_survive_early_returns_and_partial_followup(self):
        class Win11Host(el.NativeHost):
            def __init__(self, bootstrap, extra):
                super().__init__(bootstrap)
                self.extra, self.tty = extra, True
            def __getattribute__(self, name):
                if name in el.ELEVATED_CHECKS and name != "defender_exclusions":
                    extra = object.__getattribute__(self, "extra")
                    return lambda: extra.get(name, "COMPLIANT")
                return object.__getattribute__(self, name)
            def interactive(self): return self.tty
        extra, prompts, outcome = {"dotnet_desktop": "MISSING"}, [], [0]
        host = Win11Host(self.b, extra)
        def launcher(ps1, task_path, sha):
            task = json.loads(Path(task_path).read_text(encoding="utf-8"))
            prompts.append(task["actions"])
            code = outcome[0]
            if code in (0, 10, 21, 23, 24):  # Step 0 writes non-empty rollback.json before Step 1 (Install-Runtimes) runs
                Path(task_path).with_name("rollback.json").write_text('{"schema":"dragonbreak.elevation-rollback.v1"}', encoding="utf-8")
            steps = {c: {"status": "APPLIED"} for c in task["actions"]} if code in (0, 10) else {}
            Path(task_path).with_name("result.json").write_text(json.dumps({"schema": el.RESULT_SCHEMA, "run_id": task["run_id"], "steps": steps}), encoding="utf-8")
            if code in (0, 10):
                extra.update({c: "COMPLIANT" for c in task["actions"] if c != "defender_exclusions"})
            return code
        with mock.patch.object(el.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "MODE=Normal|True\nN/A\n", "")):
            r1 = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("PARTIAL", "APPLIED", "OWNER_PIN_REQUIRED"), (r1["status"], r1["actions"]["defender_exclusions"]["status"], r1["actions"]["dotnet_desktop"]["status"]))
            # Unpinned-only and non-interactive early returns keep prior defender proof and rollback_file intact.
            r_unpinned = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("OWNER_PIN_REQUIRED", r1["rollback_file"], "APPLIED"),
                             (r_unpinned["status"], r_unpinned["rollback_file"], r_unpinned["actions"]["defender_exclusions"]["status"]))
            host.tty = False
            r_nonint = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("ELEVATION_REQUIRED_NONINTERACTIVE", r1["rollback_file"], "APPLIED"),
                             (r_nonint["status"], r_nonint["rollback_file"], r_nonint["actions"]["defender_exclusions"]["status"]))
            host.tty = True
            exe = self.root / "proj/.bootstrap/downloads/dotnet-desktop.exe"
            exe.write_bytes(b"MZ")
            self.b.installers = {"dotnet_desktop": {"path": str(exe), "sha256": hashlib.sha256(b"MZ").hexdigest(), "filename": exe.name}}
            for fail_code in (22, 21, 23, 24):
                outcome[0] = fail_code
                rf = el.run(self.b, host=host, launcher=launcher)
                self.assertEqual((r1["rollback_file"], "APPLIED"), (rf["rollback_file"], rf["actions"]["defender_exclusions"]["status"]), fail_code)
            outcome[0] = 0
            r2 = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("PROVISIONED", "COMPLIANT", "APPLIED", r1["rollback_file"]),
                             (r2["status"], r2["state"]["defender_exclusions"], r2["actions"]["defender_exclusions"]["status"], r2["rollback_file"]))
            self.assertEqual(["defender_exclusions"], prompts[0])
            self.assertEqual(["dotnet_desktop"], prompts[-1])
            r3 = el.run(self.b, host=host, launcher=launcher)
            self.assertEqual(("ALREADY_COMPLIANT", 0, r1["rollback_file"]), (r3["status"], r3["uac_prompts"], r3["rollback_file"]))

    def test_corrupt_receipt_never_crashes_or_carries_rootless_defender(self):
        na = ["MODE=Normal|True", "N/A: Must be an administrator to view exclusions"]
        for bad in ([], "corrupt", {"exclusion_roots": 123, "actions": {"defender_exclusions": {"status": "APPLIED"}}},
                    {"exclusion_roots": [123], "actions": {"defender_exclusions": {"status": "APPLIED"}}},
                    {"exclusion_roots": None, "actions": {"defender_exclusions": {"status": "APPLIED"}}},
                    {"exclusion_roots": [], "actions": {"defender_exclusions": {"status": "APPLIED"}}}):
            self.assertEqual("MISSING", el.exclusion_state(na, [self.b.game_root, self.b.mo2_root], bad), bad)
            carried = el._carry_prior({"status": "ALREADY_COMPLIANT", "actions": {}}, bad)
            self.assertNotIn("defender_exclusions", carried["actions"], bad)
        rp = self.root / "proj/.bootstrap/elevation-receipt.json"
        for raw_bad in (b"[]", b'{"exclusion_roots": 123, "actions": {"defender_exclusions": {"status": "APPLIED"}}, "rollback_file": ""}'):
            rp.write_bytes(raw_bad)
            with mock.patch.object(el.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "MODE=Normal|True\nN/A\n", "")):
                host = FakeHost(long_paths="COMPLIANT")
                host.tty = False
                host.defender_exclusions = el.NativeHost(self.b).defender_exclusions
                st = el.probe(self.b, host=host)
                self.assertEqual("MISSING", st["defender_exclusions"])
                rec = el.run(self.b, host=host, launcher=lambda *a: 22)
                self.assertNotIn("rollback_file", rec)
                self.assertNotIn("exclusion_roots", rec)
                self.assertNotIn("defender_exclusions", rec["actions"])

class DefenderAndScan(unittest.TestCase):
    def test_exclusion_state(self):
        roots = [r"E:\Game", r"E:\MO2"]
        ok = ["MODE=Normal|True", r"E:\Game", "E:\\"]
        self.assertEqual("COMPLIANT", el.exclusion_state(ok, roots, None))
        self.assertEqual("MISSING", el.exclusion_state(["MODE=Normal|True", r"E:\Game"], roots, None))
        self.assertEqual("NOT_APPLICABLE", el.exclusion_state(["MODE=Passive|True"], roots, None))
        self.assertEqual("UNVERIFIED", el.exclusion_state([], roots, None))
        na = ["MODE=Normal|True", "N/A: Must be an administrator to view exclusions"]
        last = lambda s, r=roots: {"exclusion_roots": r, "actions": {"defender_exclusions": {"status": s}}}
        self.assertEqual("COMPLIANT", el.exclusion_state(na, roots, last("APPLIED")))
        self.assertEqual("SETTLED", el.exclusion_state(na, roots, last("BLOCKED_BY_POLICY")))
        self.assertEqual("MISSING", el.exclusion_state(na, roots, last("APPLIED", [r"E:\Other"])))
        self.assertEqual("MISSING", el.exclusion_state(na, roots, None))

    def test_scan_files_fails_closed_without_scanner(self):
        self.assertEqual("BINARY_SOURCE_REFUSED_D9", el.scan_files(["a.dll"])["status"])
        self.assertEqual("CLEAN", el.scan_files(["a.dll"], scanner=lambda p: 0)["status"])
        self.assertEqual("BINARY_SOURCE_REFUSED_D9", el.scan_files(["a.dll", "b.dll"], scanner=lambda p: p.name == "b.dll")["status"])
        self.assertEqual("BINARY_SOURCE_REFUSED_D9", el.scan_files([], scanner=lambda p: 0)["status"])

class StaticScope(unittest.TestCase):
    """Local mirror of the addendum section 2.6 test_t4_credibility rules."""
    BANS = re.compile(r"Invoke-Expression|\biex\b|ScriptBlock\]::Create|Add-Type|-EncodedCommand|Restart-Computer|Stop-Computer|\bshutdown(\.exe)?\b|-Exclusion(Process|Extension|IpAddress)|Disable(RealtimeMonitoring|BehaviorMonitoring|IOAVProtection|ScriptScanning|IntrusionPreventionSystem|ArchiveScanning)", re.I)
    KEYS = {r"HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management", r"HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem",
            r"HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting", r"HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe",
            r"HKLM:\SOFTWARE\WOW6432Node\Bethesda Softworks\Skyrim Special Edition"}  # B-1 Installed Path
    GLOBAL = re.compile(r"winreg\.(SetValue|SetValueEx|CreateKey|CreateKeyEx|DeleteKey|DeleteKeyEx|DeleteValue)\b|Set-MpPreference|Add-MpPreference|MpCmdRun|New-LocalUser|\bnet\s+(user|localgroup)\b|\breg(\.exe)?\s+(add|delete|import)\b|CreateSubKey|DeleteSubKey|Registry\.SetValue|(Set|New|Remove)-ItemProperty|LongPathsEnabled|\bfsutil(\.exe)?[\"',\s]+(behavior[\"',\s]+set|8dot3name[\"',\s]+(set|strip))\b|\bpowercfg(\.exe)?[\"',\s]+[/-](setactive|duplicatescheme|delete)\b", re.I)
    EXEMPT = {"bootstrap-elevated.ps1": re.compile(r"\b(Set|New|Remove)-ItemProperty\b|\bAdd-MpPreference\b|MpCmdRun|LongPathsEnabled", re.I), "modops_elevate.py": re.compile(r"LongPathsEnabled"), "modops_bootstrap.py": re.compile(r"LongPathsEnabled|winreg\.(CreateKeyEx|SetValueEx)\b"),
              "modops_hardware.py": re.compile(r"winreg\.(CreateKeyEx|SetValueEx|DeleteValue)\b|\bfsutil(\.exe)?[\"',\s]+(behavior[\"',\s]+set|8dot3name[\"',\s]+(set|strip))\b|\bpowercfg(\.exe)?[\"',\s]+[/-](setactive|duplicatescheme|delete)\b", re.I)}  # M5-B optimize --apply: OS_REG_WRITABLE values in _reg_write only, snapshot first

    def test_helper_scope(self):
        raw = PS1.read_bytes()
        text = raw.decode("utf-8-sig")
        lines = text.splitlines()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and b";" not in raw)
        self.assertEqual([], [n for n, l in enumerate(lines, 1) if self.BANS.search(l)])
        self.assertLessEqual(set(re.findall(r"HK[A-Z]{2,4}:\\[^'\"\n]+", text)), self.KEYS)
        for l in lines:
            if re.search(r"(?i)\b(Set|New|Remove)-ItemProperty\b", l):
                self.assertRegex(l, r"-LiteralPath \$Key(Memory|FileSystem|Wer|WerDumps|Bethesda)\b")
            if re.search(r"(?i)\b(Add|Remove)-MpPreference\b", l):
                self.assertRegex(l, r"(?i)-ExclusionPath \$")
        first = min(n for n, l in enumerate(lines) if re.search(r"(?i)\b(Set|New)-ItemProperty\b|\bAdd-MpPreference\b|\bStart-Process\b", l))
        self.assertLess(max(n for n, l in enumerate(lines) if "$ValidateOnly" in l and "exit" in l), first)
        files = sorted(TOOLS.glob("*.py")) + [PS1]
        strip = lambda p, l: self.EXEMPT[p.name].sub("", l) if p.name in self.EXEMPT else l
        hits = [f"{p.name}:{n}" for p in files for n, l in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), 1) if self.GLOBAL.search(strip(p, l))]
        self.assertEqual([], hits)
        self.assertEqual(["modops_bootstrap.py", "modops_elevate.py"], [p.name for p in sorted(TOOLS.glob("*.py")) if '"runas"' in p.read_text(encoding="utf-8")])
        boot_src = (TOOLS / "modops_bootstrap.py").read_text(encoding="utf-8")
        boot_tree = ast.parse(boot_src)
        reg_cls = next(n for n in boot_tree.body if isinstance(n, ast.ClassDef) and n.name == "BethesdaRegistry")
        allowed_calls = {id(c) for c in ast.walk(reg_cls) if isinstance(c, ast.Call)}
        bad_reg_calls = [
            node.lineno for node in ast.walk(boot_tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "winreg"
            and node.func.attr in ("CreateKeyEx", "SetValueEx") and id(node) not in allowed_calls
        ]
        self.assertEqual([], bad_reg_calls)
        hw_tree = ast.parse((TOOLS / "modops_hardware.py").read_text(encoding="utf-8"))
        is_w = lambda c: isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name) and c.func.value.id == "winreg" and c.func.attr in ("CreateKeyEx", "SetValueEx", "DeleteValue")
        inside = {id(c) for f in ast.walk(hw_tree) if isinstance(f, ast.FunctionDef) and f.name == "_reg_write" for c in ast.walk(f)}
        self.assertTrue(inside)
        self.assertEqual([], [c.lineno for c in ast.walk(hw_tree) if is_w(c) and id(c) not in inside])  # every registry write, at any depth, passes the OS_REG_WRITABLE check
        self.assertEqual({hw.OS_REGISTRY[k][:3] for k in ("game_mode", "game_dvr", "mpo")}, hw.OS_REG_WRITABLE)
        boot_mod = __import__("modops_bootstrap")
        self.assertEqual(r"SOFTWARE\Bethesda Softworks\Skyrim Special Edition", boot_mod.BethesdaRegistry.KEY)
        self.assertEqual("Installed Path", boot_mod.BethesdaRegistry.NAME)

@unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell 5.1 only")
class Ps1ValidateOnly(ScratchCase):
    def ps1(self, task, sha=None):
        run_dir = self.root / "proj/.bootstrap/elevate" / task["run_id"]
        run_dir.mkdir(parents=True, exist_ok=True)
        data = json.dumps(task).encode()
        (run_dir / "task.json").write_bytes(data)
        (run_dir / "result.json").write_bytes(b"")
        args = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(PS1),
                "-TaskFile", str(run_dir / "task.json"), "-TaskSha256", sha or hashlib.sha256(data).hexdigest(), "-ValidateOnly"]
        code = subprocess.run(args, capture_output=True, timeout=120, creationflags=NO_WINDOW).returncode
        res = json.loads((run_dir / "result.json").read_text(encoding="utf-8-sig") or "{}")
        return code, res.get("reason")

    def test_validation_vectors_exit_20_before_mutation(self):
        task = el.build_task(self.b, ["long_paths", "wer"], FakeHost())
        self.assertEqual((20, "GAME_VERSION"), self.ps1(task))
        self.assertEqual((20, "HASH_MISMATCH"), self.ps1(task, sha="0" * 64))
        self.assertEqual((20, "TASK_KEYS"), self.ps1({**task, "extra": 1}))
        self.assertEqual((20, "TASK_ACTIONS"), self.ps1({**task, "actions": ["wer", "long_paths"]}))
        self.assertEqual((20, "UNSAFE_ROOT"), self.ps1({**task, "game_root": os.environ["ProgramFiles"] + r"\Skyrim"}))
        self.assertEqual((20, "TASK_KEYS"), self.ps1({**task, "stage_dir": str(self.root)}))

    def test_cache_check_survives_strict_mode_without_download_cache_dir(self):
        lines = [l for l in PS1.read_text(encoding="utf-8-sig").splitlines() if l.lstrip().startswith(("$CfgCache =", "$CacheOk ="))]
        self.assertEqual(2, len(lines))
        for name in ("DBW-Cache", "other"):
            (self.root / name).mkdir()
            (self.root / name / "dbw-cache-index.json").write_text("{}", encoding="utf-8")
        script = self.root / "cache.ps1"
        body = ["Set-StrictMode -Version 2.0", "$ErrorActionPreference = 'Stop'", "$Settings = $env:S | ConvertFrom-Json",
                "$Task = [pscustomobject]@{ cache_root = $env:C }"] + lines + ["[string][bool]$CacheOk"]
        script.write_text("\n".join(body) + "\n", encoding="utf-8-sig")
        def ok(settings, cache):
            out = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                                 capture_output=True, text=True, timeout=120, env={**os.environ, "S": json.dumps(settings), "C": str(self.root / cache)}, creationflags=NO_WINDOW)
            self.assertEqual(0, out.returncode, out.stderr)
            return out.stdout.strip()
        self.assertEqual(("True", "False", "True"), (ok({"game_root": "g"}, "DBW-Cache"), ok({"game_root": "g"}, "other"),
                                                     ok({"download_cache_dir": str(self.root / "other")}, "other")))

PS_HELPER = r"""$ErrorActionPreference = 'Stop'
$env:PSModulePath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\Modules'
$e = $null
$t = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($env:DBW_PS1, [ref]$t, [ref]$e)
$defs = $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -or ($n -is [Management.Automation.Language.AssignmentStatementAst] -and @('$MsSigners', '$MsRoots') -contains $n.Left.Extent.Text) }, $false)
. ([scriptblock]::Create((@($defs) | ForEach-Object { $_.Extent.Text }) -join "`n"))
"""

class ElevatedStub(unittest.TestCase):
    SRC, TASK = r"C:\proj\m2\tools\bootstrap-elevated.ps1", r"C:\proj\.bootstrap\elevate\r1\task.json"

    def stub(self, src=SRC, **kw):
        args = el.elevated_args(src, "a" * 64, self.TASK, "b" * 64, **kw)
        head, _, blob = args.rpartition(" ")
        self.assertEqual("-NoProfile -NoLogo -NonInteractive -ExecutionPolicy Bypass -EncodedCommand", head)
        return base64.b64decode(blob).decode("utf-16-le")

    def test_stub_seals_hashes_then_runs_only_the_copy(self):
        s = self.stub()
        for need in ("[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($rng)",
                     "$dir = Join-Path $env:SystemRoot ('Temp\\dbw-' +", "if (Test-Path -LiteralPath $dir) { exit 26 }",
                     "SetSecurityDescriptorSddlForm('O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')",
                     "[IO.Directory]::CreateDirectory($dir, $sec)", "$sids -cne 'S-1-5-18,S-1-5-32-544'", "{ $code = 27 }",
                     "Copy-Item -LiteralPath 'C:\\proj\\m2\\tools\\bootstrap-elevated.ps1' -Destination $ps1",
                     "-cne '" + "a" * 64 + "') { $code = 25 }",
                     "& $ps1 -TaskFile 'C:\\proj\\.bootstrap\\elevate\\r1\\task.json' -TaskSha256 " + "b" * 64 + " -SealedDir $dir",
                     "$env:PATHEXT = '.COM;.EXE'", "$env:PATH = \"$env:SystemRoot\\System32;",
                     "Remove-Item -LiteralPath $dir -Recurse -Force"):
            self.assertIn(need, s)
        for banned in ("ProgramData", ";;;BU", ";;;CO", ";;;WD", ";;;AU", "-File ", "-Rollback", "Invoke-Expression"):
            self.assertNotIn(banned, s)
        self.assertNotRegex(s, r"@[A-Z]+@")
        self.assertLess(s.index("exit 26"), s.index("CreateDirectory"))
        self.assertLess(s.index("$code = 27"), s.index("Copy-Item"))
        self.assertLess(s.index("$code = 25"), s.index("& $ps1"))
        self.assertIn("-SealedDir $dir -Rollback", self.stub(rollback=True))

    def test_quoting_and_input_validation(self):
        self.assertIn("-LiteralPath 'C:\\it''s\\x.ps1'", self.stub(src=r"C:\it's\x.ps1"))
        for bad in (r'C:\a"b\x.ps1', "relative\\x.ps1", "C:\\a\r\nb.ps1", "C:\\%TEMP%\\x.ps1"):
            self.assertRaises(el.ElevationError, el.elevated_args, bad, "a" * 64, self.TASK, "b" * 64)
        for sha in ("A" * 64, "z" * 64, "a" * 63, "a" * 64 + "; x"):
            self.assertRaises(el.ElevationError, el.elevated_args, self.SRC, sha, self.TASK, "b" * 64)
            self.assertRaises(el.ElevationError, el.elevated_args, self.SRC, "a" * 64, self.TASK, sha)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_launch_uses_system32_powershell_and_fresh_ps1_hash(self):
        exe, calls = el.powershell_exe(), []
        self.assertTrue(exe.is_file())
        self.assertEqual(("system32", "windowspowershell", "v1.0", "powershell.exe"), tuple(x.casefold() for x in exe.parts[-4:]))
        with mock.patch.object(el, "_shell_execute", lambda f, p: calls.append((f, p)) or 0):
            self.assertEqual(0, el.launch_elevated(el.PS1, Path(self.TASK), "b" * 64))
        self.assertEqual(exe, calls[0][0])
        self.assertIn(hashlib.sha256(el.PS1.read_bytes()).hexdigest(), base64.b64decode(calls[0][1].split()[-1]).decode("utf-16-le"))

class Probes(ScratchCase):
    def test_injected_probes_and_unverified_dotnet(self):
        h = el.NativeHost(self.b, vcredist_ok=lambda: True, dotnet_desktop_ok=lambda: False, interactive_hook=lambda: True)
        self.assertEqual(("COMPLIANT", "MISSING", True), (h.vcredist(), h.dotnet_desktop(), h.interactive()))
        for which, run, want in ((None, None, "UNVERIFIED"), ("dotnet.exe", (1, ""), "UNVERIFIED"), ("dotnet.exe", (0, "Microsoft.NETCore.App 8.0.1 [x]\n"), "MISSING"),
                                 ("dotnet.exe", (0, "Microsoft.WindowsDesktop.App 8.0.1 [C:/dotnet]\n"), "COMPLIANT")):  # B-2 real probe, absent dotnet stays UNVERIFIED
            with mock.patch.object(el.shutil, "which", return_value=which), mock.patch.object(el.subprocess, "run", return_value=SimpleNamespace(returncode=(run or (0, ""))[0], stdout=(run or (0, ""))[1])):
                self.assertEqual(want, el.NativeHost(self.b, vcredist_ok=lambda: True).dotnet_desktop())
        self.assertIs(el.vcredist_registry_ok, el.NativeHost(self.b).vc)
        self.assertIsInstance(el.vcredist_registry_ok(), bool)

    def test_test_runner_is_never_interactive(self):
        self.assertTrue(el.under_test_runner())
        self.assertFalse(el.console_interactive())
        host, calls = FakeHost(vcredist="MISSING"), []
        host.interactive = el.NativeHost(self.b).interactive
        rec = el.run(self.b, host=host, launcher=lambda *a: calls.append(a))
        self.assertEqual(("ELEVATION_REQUIRED_NONINTERACTIVE", 22, []), (rec["status"], rec["exit_code"], calls))
        with mock.patch.dict(sys.modules), mock.patch.dict(os.environ):
            for name in ("unittest", "pytest"):
                sys.modules.pop(name, None)
            os.environ.pop("PYTEST_CURRENT_TEST", None)
            self.assertFalse(el.under_test_runner())
            os.environ["PYTEST_CURRENT_TEST"] = "x"
            self.assertTrue(el.under_test_runner())

    @unittest.skipUnless(os.name == "nt", "Windows window stations only")
    def test_console_interactive_needs_visible_station_and_no_unattended_flags(self):
        def station(visible):
            def info(handle, index, buf, size, need):
                buf[2] = visible
                return 1
            return SimpleNamespace(GetProcessWindowStation=lambda: 7, GetUserObjectInformationW=info)
        tty = SimpleNamespace(isatty=lambda: True)
        clean = {k: v for k, v in os.environ.items() if k.upper() not in ("CI", "GITHUB_ACTIONS", "DBW_UNATTENDED")}
        with mock.patch.object(el, "under_test_runner", return_value=False), mock.patch.object(el.sys, "stdin", tty), mock.patch.dict(os.environ, clean, clear=True):
            with mock.patch.object(el.ctypes, "WinDLL", return_value=station(1)):
                self.assertTrue(el.console_interactive())
                for env in ({"DBW_UNATTENDED": "1"}, {"DBW_UNATTENDED": "Yes"}, {"CI": "true"}, {"GITHUB_ACTIONS": "true"}):
                    with mock.patch.dict(os.environ, env):
                        self.assertFalse(el.console_interactive(), env)
                with mock.patch.dict(os.environ, {"CI": "0", "DBW_UNATTENDED": "0"}):
                    self.assertTrue(el.console_interactive())
            with mock.patch.object(el.ctypes, "WinDLL", return_value=station(0)):
                self.assertFalse(el.console_interactive())
            with mock.patch.object(el.ctypes, "WinDLL", side_effect=OSError):
                self.assertFalse(el.console_interactive())

    def test_hardlinked_or_reparse_installer_source_refused(self):
        exe = self.root / "proj/.bootstrap/downloads/vc_redist.x64.exe"
        exe.write_bytes(b"MZ installer")
        self.b.installers = {"vcredist": {"path": str(exe), "sha256": hashlib.sha256(exe.read_bytes()).hexdigest(), "filename": exe.name}}
        os.link(exe, self.root / "elsewhere.exe")
        host = FakeHost()
        with self.assertRaisesRegex(el.ElevationError, "INSTALLER_SOURCE_REFUSED") as cm:
            el.build_task(self.b, ["vcredist"], host)
        self.assertEqual(21, cm.exception.code)
        (self.root / "elsewhere.exe").unlink()
        host.reparse.add(str(exe))
        self.assertRaisesRegex(el.ElevationError, "INSTALLER_SOURCE_REFUSED", el.build_task, self.b, ["vcredist"], host)
        host.reparse.clear()
        self.assertEqual(str(exe), el.build_task(self.b, ["vcredist"], host)["installers"][0]["path"])

@unittest.skipUnless(os.name == "nt", "junctions are Windows only")
class DefenderPlatformPick(ScratchCase):
    def test_python_twin_matches_ps1_pick(self):
        defender_pick_cases(self, lambda: [str(p) for p in [el.defender_scanner(self.plat, self.fallback)] if p])

@unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell 5.1 only")
class Ps1Functions(ScratchCase):
    """Functions lifted out of the ps1 AST and run unelevated; nothing here needs or asks for UAC."""
    def ps(self, body, **env):
        script = self.root / "helper.ps1"
        script.write_text(PS_HELPER + body + "\n", encoding="utf-8-sig")
        out = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                             capture_output=True, text=True, timeout=120, env={**os.environ, "DBW_PS1": str(PS1), **env}, creationflags=NO_WINDOW)
        self.assertEqual(0, out.returncode, out.stderr)
        return [l.strip() for l in out.stdout.splitlines() if l.strip()]

    def test_link_count_and_reparse(self):
        import _winapi
        f = self.root / "a.exe"
        f.write_bytes(b"MZ")
        self.assertEqual(["1", "False"], self.ps("Get-LinkCount $env:F\nTest-Reparse $env:F", F=str(f)))
        os.link(f, self.root / "b.exe")
        _winapi.CreateJunction(str(self.root / "game"), str(self.root / "jn"))
        got = self.ps("Get-LinkCount $env:F\nGet-LinkCount $env:M\nTest-Reparse $env:J", F=str(f), M=str(self.root / "nope.exe"), J=str(self.root / "jn"))
        self.assertEqual(["2", "-1", "True"], got)

    def test_defender_platform_pick_is_strict(self):
        pick = lambda: self.ps("Get-DefenderScanner $env:P $env:FB", P=str(self.plat), FB=str(self.fallback))
        defender_pick_cases(self, lambda: [str(p) for p in pick()])

    def test_scan_verdict_fails_closed_on_any_nonzero_exit(self):
        got = self.ps("Get-ScanVerdict 0\nGet-ScanVerdict 2\nGet-ScanVerdict -2141175796\nGet-ScanVerdict 1")
        self.assertEqual(["CLEAN"] + ["DEFENDER_SCAN_UNAVAILABLE"] * 3, got)

    def test_signature_needs_microsoft_signer_and_root(self):
        fsutil = Path(os.environ["SystemRoot"], "System32", "fsutil.exe")
        fake = self.root / "unsigned.exe"
        fake.write_bytes(b"MZ" + b"\0" * 64)
        body = "Test-Signed $env:A\nTest-Signed $env:B\nTest-Signed $env:C\n"
        body += "Test-MsRoot (Get-AuthenticodeSignature -LiteralPath $env:A).SignerCertificate\n"
        # A trusted non-Microsoft root builds a complete chain, so only the thumbprint pin can refuse it.
        body += "$roots = @(Get-ChildItem Cert:\\LocalMachine\\Root | Where-Object { $_.NotAfter -gt (Get-Date) })\n"
        body += "Test-MsRoot ($roots | Where-Object { $_.Subject -match 'DigiCert' } | Select-Object -First 1)\n"
        body += "Test-MsRoot ($roots | Where-Object { $_.Thumbprint -ceq '8F43288AD272F3103B6FB1428485EA3014C0BCFE' })\nTest-MsRoot $null"
        got = self.ps(body, A=str(fsutil), B=str(fake), C=sys.executable)
        self.assertEqual(["True", "False", "False", "True", "False", "True", "False"], got)

    def test_sealed_dir_check_refuses_anything_not_made_by_the_stub(self):
        fake = os.path.join(os.environ["SystemRoot"], "Temp", "dbw-" + "0" * 32)
        got = self.ps("Test-SealedDir $env:A\nTest-SealedDir $env:B\nTest-SealedDir ''", A=str(self.root), B=fake)
        self.assertEqual(["False"] * 3, got)

    def test_stub_parses_under_ps51(self):
        stub = self.root / "stub.ps1"
        stub.write_text(base64.b64decode(el.elevated_args(PS1, "a" * 64, ElevatedStub.TASK, "b" * 64, rollback=True).split()[-1]).decode("utf-16-le"), encoding="utf-8-sig")
        body = "$pe = $null\n$pt = $null\n[void][Management.Automation.Language.Parser]::ParseFile($env:S, [ref]$pt, [ref]$pe)\n$pe.Count"
        self.assertEqual(["0"], self.ps(body, S=str(stub)))

    def test_defender_probe_runs_system_powershell_without_inherited_module_path(self):
        seen = {}
        def fake_run(args, **kw):
            seen.update(args=args, env=kw["env"])
            return subprocess.CompletedProcess(args, 0, "MODE=Normal|True\n" + str(self.root / "game") + "\n" + str(self.root / "mo2") + "\n", "")
        with mock.patch.dict(os.environ, {"PSModulePath": r"C:\Program Files\PowerShell\7\Modules"}), mock.patch.object(el.subprocess, "run", fake_run):
            self.assertEqual("COMPLIANT", el.NativeHost(self.b).defender_exclusions())
        self.assertEqual(el.powershell_exe(), Path(seen["args"][0]))
        self.assertFalse([k for k in seen["env"] if k.upper() == "PSMODULEPATH"])

class SealedScope(unittest.TestCase):
    def test_no_pre_uac_staging_and_sealed_execution_order(self):
        src = (TOOLS / "modops_elevate.py").read_text(encoding="utf-8")
        self.assertEqual([], [w for w in ("DragonBreakWorkshop", "bootstrap_stage", "STAGE_ROOT", "stage_dir", '-File "') if w in src])
        text = PS1.read_text(encoding="utf-8-sig")
        self.assertNotRegex(text, r"(?i)ProgramData.DragonBreak|icacls|stage_dir|Lock-Dir")
        lines = text.splitlines()
        seal = next(n for n, l in enumerate(lines) if "UNSEALED_SCRIPT" in l)
        self.assertIn("if (-not (Test-SealedDir $SealedDir) -or (Split-Path -Parent $PSCommandPath) -cne $SealedDir)", lines[seal])
        validate = max(n for n, l in enumerate(lines) if "$ValidateOnly" in l and "exit" in l)
        mutate = min(n for n, l in enumerate(lines) if l.startswith(("$Code = ", "if ($Rollback)", "$RollbackFile")))
        self.assertTrue(validate < seal < mutate, (validate, seal, mutate))
        body = text[text.index("function Install-Runtimes"):text.index("\nif ($Rollback) {")]
        order = [body.index(k) for k in ("Test-Reparse $i.path", "Get-LinkCount $i.path) -ne 1", "Join-Path $SealedDir", "Copy-Item",
                                         "Get-FileHash -LiteralPath $f", "Test-Signed $f", "Invoke-PayloadScan $f", "-ne 'CLEAN'", "Start-Process -FilePath $s[1]")]
        self.assertEqual(sorted(order), order)

# W-M2-2 hardware probe: adapter choice, HDR/aspect, data-driven tiers, upscaler plan.
GIB = 2**30
SCALE = {"texture_tiers": {"4K": {"min_vram_gib": 20, "min_display_height": 2160}, "2K": {"min_vram_gib": 10}}}

def adapter(vendor, device, vram_gib, desc, flags=0, luid=(0, 1)):
    return {"vendor_id": vendor, "device_id": device, "vram_bytes": int(vram_gib * GIB), "description": desc, "flags": flags, "luid": list(luid)}

BASIC = adapter(0x1414, 0x8C, 0, "Microsoft Basic Render Driver", flags=0x2, luid=(0, 9))
IGPU = adapter(0x1002, 0x13C0, 0.125, "AMD Radeon(TM) Graphics", luid=(0, 8))

class FakeBackend:
    def __init__(self, adapters, display, ram=32 * GIB):
        self.adapters, self.display, self.ram = adapters, display, ram
    def enum_high_perf_adapters(self): return list(self.adapters)
    def query_target_display(self, luid): return dict(self.display)
    def system_memory_bytes(self): return self.ram

class AdapterSelection(unittest.TestCase):
    def test_shuffled_adapters_pick_dgpu_and_method(self):
        rng = random.Random(20261204)
        cases = [(adapter(0x10DE, 0x2B85, 32, "NVIDIA GeForce RTX 5090"), "nvidia", 3, "dlss_g"),
                 (adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090"), "nvidia", 3, "dlss_g"),
                 (adapter(0x1002, 0x744C, 16, "AMD Radeon RX 7900"), "amd", 2, "fsr_fg"),
                 (adapter(0x8086, 0x56A0, 8, "Intel Arc A770"), "intel", 1, "xess_fg"),
                 (adapter(0x8086, 0x56A5, 4, "Intel Arc A380"), "intel", 0, "none"),
                 (adapter(0x10DE, 0x2184, 6, "NVIDIA GeForce GTX 1660"), "nvidia", 0, "none"),
                 (adapter(0x1AE0, 0x1, 8, "Unknown GPU"), "generic", 0, "none")]
        for dgpu, vendor, method, fg in cases:
            for _ in range(50):
                pool = [BASIC, IGPU, dgpu]
                rng.shuffle(pool)
                got = hw.select_primary_gpu(pool)
                self.assertEqual((dgpu["description"], vendor, method, fg), (got["description"], got["vendor"], got["upscale_method"], got["fg_family"]))
                self.assertEqual(dgpu["vram_bytes"], got["vram_bytes"])

    def test_software_only_and_real_gpu_flags(self):
        with self.assertRaises(hw.HardwareError):
            hw.select_primary_gpu([BASIC, adapter(0x10DE, 0x2B85, 24, "WARP", flags=0x2)])
        # Real RTX 5090 reports flags 0x2C (ACG_COMPATIBLE 0x4 set): must not be treated as software.
        self.assertEqual("nvidia", hw.select_primary_gpu([BASIC, adapter(0x10DE, 0x2B85, 32, "NVIDIA GeForce RTX 5090", flags=0x2C)])["vendor"])

    def test_proxy_conflict_disables_frame_generation(self):
        got = hw.select_primary_gpu([adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090")], proxy_report={"status": "FAIL"})
        self.assertTrue(got["proxy_conflict"])
        self.assertFalse(got["fg_supported"])

class DisplayAndTiers(unittest.TestCase):
    def test_aspect_classes(self):
        for (wdt, hgt), name, fov in (((1920, 1200), "16:10", None), ((2560, 1440), "16:9", None), ((3840, 2160), "16:9", None),
                                      ((3440, 1440), "21:9", 95.0), ((2560, 1080), "21:9", 95.0), ((5120, 1440), "32:9", 105.0), ((1024, 768), "other", None)):
            got = hw.classify_aspect_ratio(wdt, hgt)
            self.assertEqual((name, fov), (got["aspect"], got["fov_world"]), (wdt, hgt))
            self.assertEqual(name in ("21:9", "32:9"), got["ultrawide_patches"])

    def test_hdr_and_sdr_white(self):
        b = FakeBackend([], {"width": 3840, "height": 2160, "refresh_hz": 144, "color_space": 12, "max_luminance": 0.0, "sdr_white_raw": 2540})
        d = hw.probe_hdr_display(backend=b)
        self.assertEqual((True, 1000.0, 203.2), (d["hdr_active"], d["peak_nits"], d["sdr_white_nits"]))
        b.display.update(color_space=0, sdr_white_raw=0, max_luminance=300.0)
        d = hw.probe_hdr_display(backend=b)
        self.assertEqual((False, False, 80.0, 80.0), (d["hdr_active"], d["hdr_supported"], d["peak_nits"], d["sdr_white_nits"]))
        self.assertEqual(203.0, hw.probe_hdr_display(backend=FakeBackend([], {"color_space": 12}))["sdr_white_nits"])

    def test_texture_tiers_come_from_catalogue_data(self):
        tier = lambda gib, h, cfg=SCALE: hw.recommend_tiers({"vram_bytes": gib * GIB}, {"height": h}, 64 * GIB, 500 * GIB, scale_cfg=cfg)
        self.assertEqual(("4K", False), tuple(tier(20, 2160)[k] for k in ("texture_tier", "needs_low_vram_pass")))
        self.assertEqual("2K", tier(24, 1440)["texture_tier"])
        self.assertEqual("2K", tier(16, 2160)["texture_tier"])
        self.assertEqual(("1K", True), tuple(tier(8, 2160)[k] for k in ("texture_tier", "needs_low_vram_pass")))
        self.assertEqual(("1K", False), tuple(tier(9, 1080)[k] for k in ("texture_tier", "needs_low_vram_pass")))
        moved = {"texture_tiers": {"4K": {"min_vram_gib": 16, "min_display_height": 1440}, "2K": {"min_vram_gib": 6}}}
        self.assertEqual("4K", tier(16, 1440, moved)["texture_tier"])
        self.assertEqual("2K", tier(8, 1080, moved)["texture_tier"])
        with self.assertRaises(KeyError):
            tier(32, 2160, {})

    def test_size_tiers(self):
        size = lambda ram, vram, disk: hw.recommend_tiers({"vram_bytes": vram * GIB}, {"height": 1440}, ram * GIB, disk * GIB, scale_cfg=SCALE)["size_tier"]
        self.assertEqual((1500, 1000, 1000, "smoke", "smoke", "smoke"), (size(32, 12, 300), size(32, 12, 160), size(16, 6, 150), size(16, 6, 149), size(16, 6, 0), size(8, 6, 500)))
        self.assertTrue(all(disk > 0 for *_, disk in hw.SIZE_RULES))

    def test_repo_catalogue_shape_when_available(self):
        cat = Path(r"D:\t\dbw-plan\wt-P8-R22\config\modlist-catalog.json")
        if not cat.is_file():
            self.skipTest("wt-P8-R22 catalogue not present")
        scale = json.loads(cat.read_text(encoding="utf-8"))["scale"]
        self.assertEqual("2K", hw.recommend_tiers({"vram_bytes": 16 * GIB}, {"height": 2160}, 0, 0, scale_cfg=scale)["texture_tier"])

class UpscalerPlan(unittest.TestCase):
    def test_refresh_fg_matrix(self):
        for hz in (60, 120, 144, 165, 240):
            for vrr in (True, False):
                for conflict in (True, False):
                    for family in ("dlss_g", "none"):
                        rep = {"gpu": {"vendor": "nvidia", "vendor_id": 0x10DE, "upscale_method": 3, "fg_family": family, "proxy_conflict": conflict},
                               "display": {"refresh_hz": hz, "height": 1440}}
                        plan = hw.resolve_upscaler_plan(rep, vrr=vrr)
                        fg = hz >= 200 and family != "none" and not conflict
                        self.assertEqual(fg, plan["fg"], (hz, vrr, conflict, family))
                        want = (hz // 2 - 3 if vrr else hz // 2) if fg else (hz - (5 if hz >= 200 else 3) if vrr else hz)  # = tune(): 240 Hz VRR FG off 235
                        self.assertEqual(want, plan["fps_limit"], (hz, vrr, conflict, family))
                        self.assertEqual("DLSS", plan["method_name"])
        rep = {"gpu": {"upscale_method": 0, "fg_family": "none"}, "display": {"refresh_hz": 0}}
        self.assertEqual((None, False, "TAA"), tuple(hw.resolve_upscaler_plan(rep)[k] for k in ("fps_limit", "fg", "method_name")))
        rep["display"]["refresh_hz"] = 144
        self.assertEqual(90, hw.resolve_upscaler_plan(rep, fps_override=90)["fps_limit"])

class ReportAndLive(unittest.TestCase):
    def test_report_written_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp, "catalog.json")
            cat.write_text(json.dumps({"scale": SCALE}), encoding="utf-8")
            b = FakeBackend([BASIC, IGPU, adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090")],
                            {"width": 3440, "height": 1440, "refresh_hz": 175, "color_space": 0, "max_luminance": 450.0, "sdr_white_raw": 0})
            with mock.patch.object(hw.shutil, "disk_usage", return_value=SimpleNamespace(free=500 * hw.GIB)):
                rep = hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir=tmp, game=None), backend=b)
            self.assertEqual(rep, json.loads(Path(tmp, "modops-hardware-report.json").read_text(encoding="utf-8")))
            # 3440x1440 is 4.95 MP and the 4090 has 24 GiB: the ultrawide rule makes it 4K-class (was 2K by height alone).
            self.assertEqual(("21:9", "4K", 1500), (rep["display"]["aspect"], rep["recommendations"]["texture_tier"], rep["recommendations"]["size_tier"]))
            self.assertEqual(["modops-hardware-report.json", "catalog.json"][::-1], sorted(os.listdir(tmp)))

    @unittest.skipUnless(os.name == "nt", "DXGI is Windows-only")
    def test_live_dxgi_probe_is_read_only_and_sane(self):
        b = hw.DxgiDisplayBackend()
        adapters = hw.probe_dxgi_adapters(backend=b)
        self.assertTrue(adapters)
        self.assertTrue(all(a["vram_bytes"] >= 0 and len(a["luid"]) == 2 for a in adapters))
        gpu = hw.select_primary_gpu(adapters)
        disp = hw.probe_hdr_display(gpu["luid"], backend=b)
        sid = ctypes.c_ulong(1)
        self.assertTrue(ctypes.WinDLL("kernel32").ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)))
        if sid.value != 0:
            self.assertGreater(disp["width"] * disp["height"], 0)
        else:
            self.assertTrue(disp["width"] >= 0 and disp["height"] >= 0 and disp["aspect"] in ("other", "16:9", "21:9", "32:9", "16:10"))
        self.assertGreater(b.system_memory_bytes(), GIB)

    def test_ccd_physical_resolution_overrides_dpi_virtualized_rect(self):
        real_desc = hw.OUTPUT_DESC1(name=r"\\.\DISPLAY1", rect=hw.w.RECT(0, 0, 2560, 1440), attached=1, color_space=12, max_lum=1000.0)
        b = hw.DxgiDisplayBackend()
        b._adapters = lambda: [(0, 1)]
        fill = lambda _o6, p: (ctypes.memmove(p, ctypes.byref(real_desc), ctypes.sizeof(real_desc)), 0)[1]
        com_fn = lambda _p, slot, *a: fill if slot == 27 else (lambda _a, j, _o: 0 if j == 0 else -1) if slot == 7 else (lambda *_a: 0)
        with mock.patch.object(hw, "_release", return_value=None), mock.patch.object(hw, "_com", side_effect=com_fn):
            with mock.patch.object(hw, "_ccd", return_value={((0, 0), r"\\.\DISPLAY1"): (240, 2540, 3840, 2160)}):
                disp = hw.probe_hdr_display(backend=b)
                self.assertEqual((3840, 2160, 240), (disp["width"], disp["height"], disp["refresh_hz"]))
                self.assertEqual("4K", hw.recommend_tiers({"vram_bytes": 32 * GIB}, disp, 64 * GIB, 500 * GIB, scale_cfg=SCALE)["texture_tier"])
            with mock.patch.object(hw, "_ccd", return_value={((0, 0), r"\\.\DISPLAY1"): (240, 2540)}):
                disp2 = hw.probe_hdr_display(backend=b)
                self.assertEqual((2560, 1440), (disp2["width"], disp2["height"]))

def out(name, left=0, top=0):
    return SimpleNamespace(name=name, rect=SimpleNamespace(left=left, top=top))

class RtCoresAndOutputs(unittest.TestCase):
    def test_rt_cores_by_device_id_not_name(self):
        rt = lambda dev, desc, **kw: hw.has_rt_cores({"device_id": dev, "description": desc, **kw})  # noqa: E731
        for dev, desc in ((0x24B0, "NVIDIA RTX A4000"), (0x26B5, "NVIDIA L40"), (0x1F08, "NVIDIA GeForce RTX 2060"),
                          (0x2B85, "NVIDIA GeForce RTX 5090")):
            self.assertTrue(rt(dev, desc), desc)
        for dev, desc in ((0x2182, "NVIDIA GeForce GTX 1660 Ti"), (0x1F82, "NVIDIA GeForce GTX 1650"), (0x1FB0, "NVIDIA T1000"),
                          (0x21C4, "NVIDIA GeForce 1660 SUPER"), (0x1F0A, "NVIDIA GeForce GTX 1650"), (0x1B80, "NVIDIA GeForce GTX 1080")):
            self.assertFalse(rt(dev, desc), desc)
        self.assertFalse(rt(0x2B85, "NVIDIA GeForce RTX 5090", rt_tier=0))
        self.assertTrue(rt(0x2182, "NVIDIA GeForce GTX 1660 Ti", rt_tier=11))
        l40 = hw.select_primary_gpu([BASIC, adapter(0x10DE, 0x26B5, 48, "NVIDIA L40")])
        self.assertEqual(("nvidia", 3, "dlss_g"), (l40["vendor"], l40["upscale_method"], l40["fg_family"]))

    def test_output_follows_the_selected_adapter(self):
        igpu, dgpu = (0, 8), (0, 1)
        outs = [(igpu, out(r"\\.\DISPLAY1")), (dgpu, out(r"\\.\DISPLAY3", 2560)), (dgpu, out(r"\\.\DISPLAY2", -1920))]
        self.assertEqual(r"\\.\DISPLAY3", hw.pick_output(outs, [0, 1])[1].name)
        self.assertEqual(r"\\.\DISPLAY1", hw.pick_output(outs, None)[1].name)
        self.assertEqual(r"\\.\DISPLAY1", hw.pick_output(outs, [0, 99])[1].name)
        both = [(dgpu, out(r"\\.\DISPLAY2", -1920)), (dgpu, out(r"\\.\DISPLAY4"))]
        self.assertEqual(r"\\.\DISPLAY4", hw.pick_output(both, (0, 1))[1].name)

    def test_ccd_join_by_luid_and_name(self):
        ccd = {((0, 1), r"\\.\DISPLAY1"): (144, 0, 0, 0), ((0, 8), r"\\.\DISPLAY2"): (60, 0, 0, 0)}
        self.assertEqual(144, hw.ccd_row(ccd, (0, 1), r"\\.\DISPLAY1")[0])
        self.assertEqual(60, hw.ccd_row(ccd, None, r"\\.\DISPLAY2")[0])
        self.assertEqual(60, hw.ccd_row(ccd, [0, 1], r"\\.\DISPLAY2")[0])
        self.assertEqual((0, 0, 0, 0), hw.ccd_row(ccd, (0, 1), r"\\.\DISPLAY9"))
        dup = {((0, 1), "D1"): (144, 0, 0, 0), ((0, 8), "D1"): (60, 0, 0, 0)}  # the LUID decides when a name repeats
        self.assertEqual((60, 144), (hw.ccd_row(dup, (0, 8), "D1")[0], hw.ccd_row(dup, (0, 1), "D1")[0]))

    def test_ccd_retries_insufficient_buffer_four_times(self):
        def run(codes, size_rc=0):
            calls = {"sizes": 0, "query": 0}
            def sizes(flags, np, nm):
                calls["sizes"] += 1
                return size_rc
            def query(*args):
                calls["query"] += 1
                return codes[min(calls["query"], len(codes)) - 1]
            return hw._ccd(sizes=sizes, query=query, info=lambda p: 1), calls
        self.assertEqual(({}, {"sizes": 4, "query": 4}), run([122] * 9))
        self.assertEqual(({}, {"sizes": 3, "query": 3}), run([122, 122, 0]))
        self.assertEqual(({}, {"sizes": 1, "query": 1}), run([87]))
        self.assertEqual(({}, {"sizes": 1, "query": 0}), run([0], size_rc=87))

class UltrawideCapsAndHdr(unittest.TestCase):
    def tier(self, gib, w, h, cfg=SCALE, ram=64, hdd=None):
        return hw.recommend_tiers({"vram_bytes": gib * GIB}, {"width": w, "height": h}, ram * GIB, 500 * GIB, scale_cfg=cfg, storage_hdd=hdd)

    def test_ultrawide_pixel_area_counts_as_4k(self):
        self.assertEqual("4K", self.tier(24, 3440, 1440)["texture_tier"])
        self.assertEqual("4K", self.tier(20, 5120, 1440)["texture_tier"])
        self.assertEqual("2K", self.tier(24, 2560, 1440)["texture_tier"])
        self.assertEqual("4K", self.tier(24, 3440, 1439)["texture_tier"])  # 4,950,160 px
        self.assertEqual("2K", self.tier(24, 3440, 1438)["texture_tier"])  # 4,946,720 px
        moved = {"texture_tiers": {"4K": {"min_vram_gib": 16, "min_display_height": 2160}, "2K": {"min_vram_gib": 6}}}
        self.assertEqual("2K", self.tier(16, 3440, 1440, moved)["texture_tier"])
        self.assertEqual("4K", self.tier(20, 3440, 1440, moved)["texture_tier"])

    def test_resource_caps(self):
        cap = lambda **kw: (lambda r: (r["recommended_max_tier"], r["tier_caps"]))(self.tier(**{"gib": 24, "w": 2560, "h": 1440, **kw}))  # noqa: E731
        self.assertEqual((None, []), cap())
        self.assertEqual((2000, ["RAM_16GIB_OR_LESS"]), cap(ram=16))
        self.assertEqual((None, []), cap(ram=17))
        self.assertEqual((2500, ["HDD_STORAGE"]), cap(hdd=True))
        self.assertEqual((None, []), cap(hdd=False))
        self.assertEqual((2000, ["VRAM_BELOW_8GIB"]), cap(gib=6))
        self.assertEqual((2000, ["RAM_16GIB_OR_LESS", "HDD_STORAGE"]), cap(ram=16, hdd=True))
        self.assertTrue(all(c < 2500 for c in (hw.TIER_CAPS["RAM_16GIB_OR_LESS"], hw.TIER_CAPS["VRAM_BELOW_8GIB"])))
        self.assertLess(hw.TIER_CAPS["HDD_STORAGE"], 3000)

    def test_auto_hdr_policy_and_registry_parse(self):
        hdr, sdr = {"hdr_active": True}, {"hdr_active": False}
        self.assertEqual("CONFLICT", hw.auto_hdr_policy(hdr, cs_hdr=True, autohdr=True)["status"])
        self.assertEqual("DISABLE_AUTOHDR_FOR_SKYRIMSE", hw.auto_hdr_policy(hdr, cs_hdr=True, autohdr=None)["action"])
        self.assertEqual(("CS_HDR", None), tuple(hw.auto_hdr_policy(hdr, cs_hdr=True, autohdr=False).values()))
        self.assertEqual("AUTOHDR", hw.auto_hdr_policy(hdr, cs_hdr=False, autohdr=True)["status"])
        self.assertEqual("SDR_DESKTOP", hw.auto_hdr_policy(sdr, cs_hdr=True, autohdr=True)["status"])
        exe = r"E:\SteamLibrary\steamapps\common\Skyrim Special Edition\SkyrimSE.exe"
        glob = {"directxuserglobalsettings": "SwapEffectUpgradeEnable=1;AutoHDREnable=1;"}
        self.assertTrue(hw.read_autohdr(exe, values=glob))
        self.assertFalse(hw.read_autohdr(exe, values={**glob, exe.casefold(): "AppStatus=1;AutoHDREnable=0;"}))
        self.assertTrue(hw.read_autohdr(exe.upper(), values={exe.casefold(): "AppStatus=1;AutoHDREnable=2097;"}))
        self.assertFalse(hw.read_autohdr(None, values={"directxuserglobalsettings": "SwapEffectUpgradeEnable=1;"}))
        self.assertIsNone(hw.read_autohdr(exe, values={}))

    def test_report_carries_storage_and_auto_hdr(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp, "catalog.json")
            cat.write_text(json.dumps({"scale": SCALE}), encoding="utf-8")
            b = FakeBackend([adapter(0x10DE, 0x2B85, 24, "NVIDIA GeForce RTX 4090")], {"width": 3440, "height": 1440, "refresh_hz": 175, "color_space": 12})
            b.storage_is_hdd, b.autohdr_enabled = (lambda p: True), (lambda exe: True)
            rep = hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir=tmp, game=None, cs_hdr=True), backend=b, write=False)
            self.assertEqual((True, 2500, "4K", "CONFLICT"), (rep["system"]["storage_hdd"], rep["recommendations"]["recommended_max_tier"],
                                                               rep["recommendations"]["texture_tier"], rep["auto_hdr"]["status"]))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_live_storage_autohdr_and_ccd_keys(self):
        b = hw.DxgiDisplayBackend()
        self.assertIn(b.storage_is_hdd(os.environ.get("SystemDrive", "C:") + "\\"), (True, False, None))
        self.assertIn(b.autohdr_enabled(), (True, False, None))
        self.assertTrue(all(isinstance(k, tuple) and len(k) == 2 and len(k[0]) == 2 for k in hw._ccd()))

class M3HardwareFixes(unittest.TestCase):
    def test_dlss_g_only_on_ada_and_blackwell(self):
        for dev, desc, fg in ((0x2204, "NVIDIA GeForce RTX 3090", "fsr_fg"), (0x1E07, "NVIDIA GeForce RTX 2080 Ti", "fsr_fg"),
                              (0x24B0, "NVIDIA RTX A4000", "fsr_fg"), (0x2684, "NVIDIA GeForce RTX 4090", "dlss_g"),
                              (0x2B85, "NVIDIA GeForce RTX 5090", "dlss_g")):
            got = hw.select_primary_gpu([BASIC, adapter(0x10DE, dev, 24, desc)])
            self.assertEqual(("nvidia", 3, fg, True), (got["vendor"], got["upscale_method"], got["fg_family"], got["fg_supported"]), desc)

    def test_disk_and_storage_probe_the_mo2_drive_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp, "catalog.json")
            cat.write_text(json.dumps({"scale": SCALE}), encoding="utf-8")
            b, seen = FakeBackend([adapter(0x10DE, 0x2684, 24, "NVIDIA GeForce RTX 4090")], {"width": 2560, "height": 1440}), []
            b.storage_is_hdd = lambda p: seen.append(("hdd", p)) or False
            usage = lambda p: seen.append(("free", p)) or SimpleNamespace(free=500 * GIB)  # noqa: E731
            with mock.patch.object(hw.shutil, "disk_usage", side_effect=usage):
                hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir="P:/prof", game="G:/game", mo2="M:/mo2"), backend=b, write=False)
                self.assertEqual([("free", "M:/mo2"), ("hdd", "M:/mo2")], seen)
                seen.clear()
                hw.build_hardware_report(SimpleNamespace(catalogue=str(cat), profile_dir="P:/prof", game="G:/game"), backend=b, write=False)
                self.assertEqual([("free", "P:/prof"), ("hdd", "P:/prof")], seen)

    def test_ultrawide_pixel_area_sets_balanced_quality(self):
        plan = lambda wdt, hgt: hw.resolve_upscaler_plan({"gpu": {"upscale_method": 3, "fg_family": "dlss_g"}, "display": {"width": wdt, "height": hgt, "refresh_hz": 60}})["quality_mode"]  # noqa: E731
        self.assertEqual(("balanced", "balanced", "balanced", "quality", "quality"), (plan(3840, 2160), plan(3440, 1440), plan(5120, 1440), plan(2560, 1440), plan(3440, 1438)))
        self.assertEqual(4_950_000, hw.UW_4K_PIXELS)

    def test_dxgi_vram_probe_and_safe_fallback(self):
        desc = {0: hw.ADAPTER_DESC3(vendor=0x1414, vram=0, flags=0x2), 1: hw.ADAPTER_DESC3(vendor=0x10DE, vram=24 * GIB), 2: hw.ADAPTER_DESC3(vendor=0x8086, vram=GIB)}
        info = {i: (ctypes.c_uint64 * 4)(20 * GIB, 5 * GIB, 0, 0) for i in (0, 1)} | {2: (ctypes.c_uint64 * 4)(2 * GIB, GIB, 0, 0)}
        fill = lambda src: lambda ad, *a: (ctypes.memmove(a[-1], ctypes.byref(src[ad]), ctypes.sizeof(src[ad])), 0)[1]  # noqa: E731
        backend = SimpleNamespace(_adapters=lambda: [(i, i) for i in (2, 0, 1)])
        with mock.patch.object(hw, "_com", side_effect=lambda _p, slot, *a: fill(desc if slot == 18 else info)):
            self.assertEqual((15 * GIB, 24 * GIB), hw.query_dxgi_vram_usage(backend=backend))  # Budget < dedicated: total is the card
            info[1][0] = 30 * GIB  # Budget > dedicated (shared memory counted): total follows the budget
            self.assertEqual((25 * GIB, 30 * GIB), hw.query_dxgi_vram_usage(backend=backend))
        def broken():
            raise hw.HardwareError("DXGI_FACTORY6_UNAVAILABLE")
        self.assertIsNone(hw.query_dxgi_vram_usage(backend=SimpleNamespace(_adapters=broken)))
        self.assertIsNone(hw.query_dxgi_vram_usage(backend=SimpleNamespace(_adapters=lambda: [])))
        live = hw.query_dxgi_vram_usage()
        self.assertTrue(live is None or (len(live) == 2 and 0 <= live[0] <= live[1]), live)

# W-M2-4 WN-13: 4-state WASAPI classifier and caller-STA safety.
def fake(**info):
    return lambda: info

class Classifier(unittest.TestCase):
    def test_four_states(self):
        cases = [({"rate": 48000, "name": "Speakers (Realtek)"}, False, "PASS"),
                 ({"rate": 44100, "name": "Headphones"}, True, "PASS"),
                 ({"rate": 48000, "name": "Remote Audio"}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 48000, "name": "CABLE Input (VB-Audio Virtual Cable)"}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 48000, "name": "Speakers", "remote": True}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 32000, "name": "Speakers"}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 96000, "name": "Speakers"}, False, "FAIL_UNSAFE_SAMPLE_RATE"),
                 ({"rate": 192000, "name": "Remote Audio", "remote": True}, True, "FAIL_UNSAFE_SAMPLE_RATE"),
                 ({"hr": 0x80070490}, False, "WARN_VIRTUAL_OR_RDP"),
                 ({"hr": 0x80070490}, True, "FAIL_NO_RENDER_ENDPOINT"),
                 ({"hr": 0x88890004}, True, "FAIL_NO_RENDER_ENDPOINT")]
        for info, live, want in cases:
            got = au.probe_default_audio_format(backend=fake(**info), live_launch=live)
            self.assertEqual(want, got["state"], (info, live))
            self.assertIn(got["state"], au.AUDIO_STATES)
        self.assertEqual("AUDIO_SAMPLE_RATE_ABOVE_48KHZ", au.probe_default_audio_format(backend=fake(rate=384000))["code"])
        self.assertEqual("AUDIO_NO_RENDER_ENDPOINT", au.probe_default_audio_format(backend=fake(hr=1), live_launch=True)["code"])

@unittest.skipUnless(os.name == "nt", "WASAPI is Windows-only")
class LiveWasapi(unittest.TestCase):
    def test_live_probe_returns_a_state(self):
        self.assertIn(au.probe_default_audio_format()["state"], au.AUDIO_STATES)

    def test_caller_sta_survives_rpc_e_changed_mode(self):
        ole, out = ctypes.WinDLL("ole32"), {}
        ole.CoInitializeEx.argtypes, ole.CoInitializeEx.restype = [ctypes.c_void_p, ctypes.c_uint32], ctypes.c_long
        ole.CoUninitialize.argtypes, ole.CoUninitialize.restype = [], None
        def worker():
            out["sta"] = ole.CoInitializeEx(None, 2) & 0xFFFFFFFF
            out["info"] = au._wasapi()
            out["again"] = ole.CoInitializeEx(None, 2) & 0xFFFFFFFF
            for _ in range(2):
                ole.CoUninitialize()
        t = threading.Thread(target=worker)
        t.start()
        t.join(30)
        self.assertEqual(0, out["sta"])
        self.assertIn("rate", out["info"])
        self.assertEqual(1, out["again"], "the caller's STA must still be initialized (S_FALSE)")

def fake_ole(init, create=0x80070490):
    calls = []
    def fn(name, result=0):
        def f(*args):
            calls.append(name)
            return result
        return f
    ole = SimpleNamespace(CoInitializeEx=fn("init", init), CoCreateInstance=fn("create", create), CoUninitialize=fn("uninit"),
                          CoTaskMemFree=fn("free"), PropVariantClear=fn("clear"))
    return ole, calls

class ComLifetime(unittest.TestCase):
    """Fake ole32: CoCreateInstance fails, so no vtable is ever touched; only the init/uninit pairing is checked."""
    def run_with(self, init, create=0x80070490):
        ole, calls = fake_ole(init, create)
        return au._wasapi(ole=ole, user32=SimpleNamespace(GetSystemMetrics=lambda i: 0)), calls

    def test_s_ok_and_s_false_are_uninitialized(self):
        for init in (au.S_OK, au.S_FALSE):
            info, calls = self.run_with(init)
            self.assertEqual((["init", "create", "uninit"], "NO_DEFAULT_ENDPOINT"), (calls, info["endpoint"]))

    def test_changed_mode_never_uninitializes(self):
        info, calls = self.run_with(au.RPC_E_CHANGED_MODE)
        self.assertEqual(["init", "create"], calls)
        self.assertEqual(au.E_NOTFOUND, info["hr"])

    def test_com_failure_returns_before_any_call(self):
        info, calls = self.run_with(0x8000FFFF)
        self.assertEqual((["init"], "COM_UNAVAILABLE"), (calls, info["endpoint"]))

    def test_invalidated_hdmi_endpoint_is_named(self):
        info, calls = self.run_with(au.S_OK, au.AUDCLNT_E_DEVICE_INVALIDATED)
        self.assertEqual(("ENDPOINT_INVALIDATED", "uninit"), (info["endpoint"], calls[-1]))
        got = au.probe_default_audio_format(backend=lambda: info, live_launch=True)
        self.assertEqual(("FAIL_NO_RENDER_ENDPOINT", "ENDPOINT_INVALIDATED"), (got["state"], got["reason"]))
        old = au.probe_default_audio_format(backend=fake(hr=au.E_NOTFOUND))
        self.assertEqual(("WARN_VIRTUAL_OR_RDP", "NO_DEFAULT_ENDPOINT"), (old["state"], old["reason"]))
        self.assertIsNone(au.probe_default_audio_format(backend=fake(rate=48000, name="Speakers"))["reason"])
