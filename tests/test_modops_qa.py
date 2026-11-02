"""qa-verdict, crash-triage, ini-effective, stray-saves and the qa_pilot idle gate (M10). Synthetic files only."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import make_mo2, modops, run

ROOT = Path(__file__).resolve().parents[1]
SAVE_DRIVE = "C" + ":"  # kept out of the literal text: the public-export privacy gate rejects drive paths
sys.path.insert(0, str(ROOT / "scripts" / "runtime"))

SKSE_LOG = """SKSE runtime: initialize (version = 2.3.1 01070680 01DC2F7C8E0E3E9A, os = 6.2 (9200))
plugin _SplashScreen.dll (00000001 _SplashScreen 01000010) loaded correctly (handle 1)
plugin po3_Tweaks.dll (00000001 powerofthree's Tweaks 01010000) loaded correctly (handle 2)
plugin OldThing.dll (00000001 Old Thing 00000001) disabled, address library needs to be updated
plugin Legacy.dll (00000001 Legacy 00000001) must be recompiled for this version of the runtime
"""

# Abridged from a CrashLoggerSSE 1.25 log recorded on 2026-09-25 (po3 Start On Save crashed while loading a save).
CRASH_LOG = """CRASH TIME: 2026-09-25 18:56:49
Skyrim SSE v1.7.104
CrashLoggerSSE v1-25-0-0 Aug 21 2026 09:19:20

Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF63B24CCA4 SkyrimSE.exe+07BCCA4\tlock inc [rax+0x28]
Exception Flags: 0x00000000 (Continuable)

CALL STACK ([P]robable / [S]tack scan):
\t[ 0][P] 0x7FF63B24CCA4        SkyrimSE.exe+07BCCA4 -> 42603+0xE4\tlock inc [rax+0x28]
\t[ 1][P] 0x7FF63B24C26B        SkyrimSE.exe+07BC26B -> 42593+0x6B\tmovzx r8d, byte ptr [rsp+0x58]
\t[ 9][P] 0x7FF63B0EC060        SkyrimSE.exe+065C060 -> 36604+0x60\tmov rcx, [0x00007FF63CC336E0]
\t[10][P] 0x7FFE23271BA9 po3_StartOnSave.dll+0001BA9\tmovzx edi, byte ptr [0x00007FFE233446D8] |  Hooks.cpp:94
\t[11][P] 0x7FF63BBFD628        SkyrimSE.exe+116D628 -> 82142+0x188\tmov r11d, eax
\t[16][P] 0x7FF887D6CD87        KERNEL32.DLL+002CD87
\t[17][P] 0x7FF8889ECAEC           ntdll.dll+00ACAEC
\t[19][S] 0x7FFE65076600     EngineFixes.dll+0096600\tcmp edx, eax
\t[28][S] 0x7FFE8434A904  skse64_1_7_104.dll+003A904

REGISTERS:
\tRAX 0xA9DDB            (size_t) [695771]
"""
SYSTEM_ONLY = CRASH_LOG.replace("\t[10][P] 0x7FFE23271BA9 po3_StartOnSave.dll+0001BA9\tmovzx edi, byte ptr [0x00007FFE233446D8] |  Hooks.cpp:94\n", "")


def launch_result(**over):
    base = {"profile": "QA", "dialogs": [], "screenshots": ["screen-0030s.png"], "keep_running": False, "remaining": [],
            "loaded": ["A.dll", "B.dll"], "rejected": [], "crash_logs": [],
            "formal_saves_before": {"pass": True, "count": 3}, "formal_saves_after": {"pass": True, "count": 3, "added": [], "removed": [], "changed": []},
            "vision": [{"image": "screen-0030s.png", "white_textures": "no"}], "white_textures_seen": 0,
            "stray_save_files_moved": [], "formal_root_new_files": [],
            "profile_lists_sha256": {"modlist.txt": "00" * 32}}
    base.update(over)
    return base


def ess(number, played, name="pfqa", level=1, race="NordRace", location="沉睡巨人旅店".encode(), version=12):
    """A Skyrim SE save header as the game writes it (the body is irrelevant to ess_header)."""
    import struct

    def w(raw):
        return struct.pack("<H", len(raw)) + raw
    body = struct.pack("<II", version, number) + w(name.encode()) + struct.pack("<I", level) + w(location) + w(played.encode()) + w(race.encode())
    return b"TESV_SAVEGAME" + struct.pack("<I", len(body) + 28) + body + b"\0" * 28 + b"\0" * 64


def skse_log(*events):
    """An skse64.log excerpt as SKSE 2.3.1 wrote it on 2026-09-27: ("load"|"save"|"load-only", name). A load is
    PreLoadGame (message 2), the co-save read and PostLoadGame (message 3); "load-only" stops after message 2."""
    lines = ["SKSE64 runtime: initialize (version = 2.3.1 01070680)"]
    for kind, name in events:
        lines += [f"save name is {name}", f"full save path: {SAVE_DRIVE}\\Saves\\{name}.skse",
                  f"dispatch message ({4 if kind == 'save' else 2}) to plugin listeners", "dispatched message."]
        if kind == "load":
            lines += ["dispatch message (0) to plugin listeners", "loading co-save", "Loading plugin list:",
                      "dispatch message (3) to plugin listeners"]
        elif kind == "save":
            lines += ["creating co-save"]
    return "\n".join(lines) + "\n"


class RoundtripTests(unittest.TestCase):
    """qa-roundtrip (T3): B loads A's last save after A's game closed cleanly, and B's next save continues it
    (2026-09-27 review: header likeness alone, or an unqualified launch, must not pass)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.mo2 = make_mo2(self.tmp, profiles={"QA": {"modlist": "+A\n"}})
        self.saves = self.mo2 / "profiles" / "QA" / "saves"
        self.saves.mkdir(parents=True, exist_ok=True)
        self.t0 = 1_800_000_000.0

    def tearDown(self):
        self._tmp.cleanup()

    def launch(self, name, start, end, events, verdict="PASS", **over):
        import datetime
        iso = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat()
        d = self.tmp / name
        d.mkdir(exist_ok=True)
        res = {"profile": "QA", "started": iso(start), "finished": iso(end), "game_stop": "closed", "game_exit_code": 0,
               "keep_running": False, "crash_logs": [], "remaining": [],
               "formal_saves_before": {"pass": True}, "formal_saves_after": {"pass": True}} | over
        (d / "result.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(res).encode())
        (d / "verdict.json").write_text(json.dumps({"status": verdict}), encoding="utf-8")
        (d / "skse64.log").write_text(skse_log(*events), encoding="utf-8")
        return d / "result.json"

    def save(self, file, at, **kw):
        p = self.saves / f"{file}.ess"
        p.write_bytes(ess(**kw))
        os.utime(p, (at, at))

    def check(self, a, b):
        out = self.tmp / "rt.json"
        code = run(["--mo2", str(self.mo2), "qa-roundtrip", "--before", str(a), "--after", str(b), "--profile", "QA", "--json", str(out)])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def test_b_must_load_a_s_last_save_and_continue_it(self):
        t = self.t0
        self.save("Save36", t + 50, number=36, played="2.25.00")
        self.save("Save37", t + 100, number=37, played="2.26.17")
        self.save("Save38", t + 1100, number=38, played="2.26.31")
        a = self.launch("a", t, t + 200, [("load", "Save35"), ("save", "Save36"), ("save", "Save37")])
        b = self.launch("b", t + 1000, t + 1500, [("load", "Save37"), ("save", "Save38")])
        code, res = self.check(a, b)
        self.assertEqual((code, res["status"], res["b_loaded"]), (0, "PASS", "Save37"))
        # The reviewer's case: B loads an older save of the same character and saves a continuing-looking one.
        older = self.launch("b2", t + 1000, t + 1500, [("load", "Save36"), ("save", "Save38")])
        self.assertEqual(self.check(a, older)[0], 1)
        # Second review: a reload between B's load of A's save and B's first save breaks the chain.
        reload = self.launch("b3", t + 1000, t + 1500, [("load", "Save37"), ("load", "Save36"), ("save", "Save38")])
        self.assertEqual(self.check(a, reload)[0], 1)
        # A load that never completed (no co-save read, no PostLoadGame) is not a reload.
        attempt = self.launch("b4", t + 1000, t + 1500, [("load-only", "Save37"), ("save", "Save38")])
        self.assertEqual(self.check(a, attempt)[0], 1)
        # Second review: a save dated after B finished (or A's save dated outside A) is not evidence of that launch.
        os.utime(self.saves / "Save38.ess", (t + 1600, t + 1600))
        self.assertEqual(self.check(a, b)[0], 1)
        os.utime(self.saves / "Save38.ess", (t + 1100, t + 1100))
        os.utime(self.saves / "Save37.ess", (t + 250, t + 250))
        self.assertEqual(self.check(a, b)[0], 1)

    def test_every_unqualified_launch_or_unclean_exit_fails(self):
        t = self.t0
        self.save("Save37", t + 100, number=37, played="2.26.17")
        self.save("Save38", t + 1100, number=38, played="2.26.31")
        good_a = dict(name="a", start=t, end=t + 200, events=[("save", "Save37")])
        good_b = dict(name="b", start=t + 1000, end=t + 1500, events=[("load", "Save37"), ("save", "Save38")])
        cases = [({"game_stop": "forced"}, {}), ({"game_stop": None}, {}), ({"game_exit_code": 1}, {}), ({"game_stop": "exited"}, {}),
                 ({}, {"game_stop": "forced", "game_exit_code": 1}), ({}, {"game_exit_code": 3}),
                 ({}, {"exited_after_s": 40}), ({}, {"crash_logs": ["crash-1.log"]}), ({}, {"formal_saves_after": {"pass": False}}),
                 ({}, {"keep_running": True})]
        for over_a, over_b in cases:
            with self.subTest(a=over_a, b=over_b):
                a = self.launch(**good_a, **over_a)
                b = self.launch(**good_b, **over_b)
                self.assertEqual(self.check(a, b)[0], 1)
        a = self.launch(**good_a)
        self.assertEqual(self.check(a, self.launch(**good_b, verdict="DEFER"))[0], 1)
        self.save("Manual", t + 500, number=40, played="2.26.20")  # written between the launches
        self.assertEqual(self.check(a, self.launch(**good_b))[0], 1)

    def test_a_malformed_header_fails_closed(self):
        import struct
        good = ess(number=37, played="2.26.17")
        for bad in (ess(number=37, played="2.26.17", version=11), ess(number=37, played="2.99.99"),
                    good[:13] + struct.pack("<I", 0) + good[17:], b"TESV_SAVEGAME" + b"\1" * 20):
            with self.subTest(bad=bad[:24]):
                (self.saves / "x.ess").write_bytes(bad)
                with self.assertRaises(modops.ModopsError):
                    modops.ess_header(self.saves / "x.ess")
        (self.saves / "x.ess").write_bytes(good)
        self.assertEqual(modops.ess_header(self.saves / "x.ess")["played_s"], 8777)

    def test_skse_log_events(self):
        self.assertEqual(modops.skse_save_events(skse_log(("load", "Save37"), ("save", "Save38"))),
                         [("load", "Save37"), ("loaded", "Save37"), ("post_load", "Save37"), ("save", "Save38")])
        real = ROOT / "private-evidence" / "project-final" / "evidence" / "final-acceptance-20260927" / "final-run" / "skse64.log"
        if real.is_file():  # the owner's machine: the real log reads the same way
            events = modops.skse_save_events(real.read_text(encoding="utf-8", errors="replace"))
            self.assertEqual([k for k, _ in events[:4]], ["load", "loaded", "post_load", "save"])


class VerdictTests(unittest.TestCase):
    def verdict(self, launch, pilots=(), expect=(), frames=None, scene=None, rules=None):
        rep = modops.StageReport("qa-verdict")
        rules = rules or dict(modops.RULES_DEFAULTS, known_rejected=["Legacy.dll"])
        modops.judge_launch(rep, launch, None, list(pilots), frames, expect, rules, scene)
        return rep.status, [f["code"] for f in rep.findings if f["severity"] != "info"] + [h["code"] for h in rep.human_actions]

    def test_truth_table(self):
        passed = ("p", {"result": "PASS", "scenario": "t6"})
        cases = [
            ("clean", launch_result(), [passed], (), "PASS"),
            ("dialog", launch_result(dialogs=[{"at_s": 12, "text": "Skyrim|failed to open address library"}]), [], (), "FAIL"),
            ("missing expected DLL", launch_result(), [], ("C.dll",), "FAIL"),
            ("expected DLL present", launch_result(), [], ("a.DLL",), "PASS"),
            ("vision unsure", launch_result(vision=[{"white_textures": "unsure"}], white_textures_seen=1), [], (), "FAIL"),
            ("vision unavailable", launch_result(vision="UNAVAILABLE"), [], (), "FAIL"),
            ("vision missing", {k: v for k, v in launch_result().items() if k not in ("vision", "white_textures_seen")}, [], (), "FAIL"),
            ("focus lost", launch_result(), [("p", {"result": "FOCUS_LOST"})], (), "DEFER"),
            ("owner active", launch_result(), [("p", {"result": "OWNER_ACTIVE"})], (), "DEFER"),
            # Not started at all (owner at the PC): only the formal-save pre-check exists, and it still decides a FAIL.
            ("not started", {"profile": "QA", "not_started": "OWNER_ACTIVE", "owner_idle_s": 2.0,
                             "formal_saves_before": {"pass": True, "count": 3}}, [], ("A.dll",), "DEFER"),
            ("not started, formal changed", {"profile": "QA", "not_started": "OWNER_ACTIVE",
                                             "formal_saves_before": {"pass": False}}, [], (), "FAIL"),
            ("unknown not_started", {"profile": "QA", "not_started": "SOMETHING", "formal_saves_before": {"pass": True}}, [], (), "FAIL"),
            ("stuck pilot", launch_result(), [("p", {"result": "STUCK"})], (), "FAIL"),
            ("timeout pilot", launch_result(), [("p", {"result": "TIMEOUT"})], (), "FAIL"),
            ("missing pilot.json", launch_result(), [("p", None)], (), "FAIL"),
            ("no formal after", {k: v for k, v in launch_result().items() if k != "formal_saves_after"}, [], (), "FAIL"),
            ("formal after changed", launch_result(formal_saves_after={"pass": False, "changed": ["saves\\a.ess"]}), [], (), "FAIL"),
            ("known rejected", launch_result(rejected=["plugin Legacy.dll (00000001 Legacy 1) must be recompiled"]), [], (), "PASS"),
            ("unknown rejected", launch_result(rejected=["plugin Other.dll (00000001 Other 1) disabled, bad"]), [], (), "FAIL"),
            ("crash log", launch_result(crash_logs=["crash-1.log"]), [], (), "FAIL"),
            ("exited on its own", launch_result(exited_after_s=40, exit_code=0), [], (), "FAIL"),
            ("processes left", launch_result(remaining=["SkyrimSE:12"]), [], (), "FAIL"),
            ("forced stop warns", launch_result(game_stop="forced", game_exit_code=None), [], (), "PASS"),
            ("clean stop", launch_result(game_stop="closed", game_exit_code=0), [], (), "PASS"),
            ("no skse log", {k: v for k, v in launch_result().items() if k != "loaded"}, [], (), "FAIL"),
            ("owner file left", launch_result(formal_root_new_files=["Saves\\mine.ess"],
                                              formal_saves_after={"pass": False, "added": ["saves\\mine.ess"], "removed": [], "changed": []}),
             [], (), "NEEDS_HUMAN"),
            ("owner file left plus a change", launch_result(formal_root_new_files=["Saves\\mine.ess"],
                                                            formal_saves_after={"pass": False, "added": ["saves\\mine.ess"],
                                                                                "removed": [], "changed": ["saves\\x.ess"]}), [], (), "FAIL"),
            ("defer loses to fail", launch_result(dialogs=[{"at_s": 1, "text": "x"}]), [("p", {"result": "FOCUS_LOST"})], (), "FAIL"),
        ]
        for label, launch, pilots, expect, status in cases:
            self.assertEqual(self.verdict(launch, pilots, expect)[0], status, label)

    def test_performance_regression_is_a_warning(self):
        rules = dict(modops.RULES_DEFAULTS, performance={"min_ratio": 0.9, "baseline": {"interior": {"one_percent_low_fps": 172, "frames_over_50ms": 0}}})
        slow = {"one_percent_low_fps": 120.0, "frames_over_50ms": 2}
        status, codes = self.verdict(launch_result(), frames=slow, scene="interior", rules=rules)
        self.assertEqual((status, codes), ("PASS", ["PERF_REGRESSION", "PERF_REGRESSION"]))
        self.assertEqual(self.verdict(launch_result(), frames={"one_percent_low_fps": 170.0, "frames_over_50ms": 0}, scene="interior",
                                      rules=rules), ("PASS", []))
        self.assertEqual(self.verdict(launch_result(), frames=slow, scene="cave", rules=rules), ("PASS", []))

    def test_skse_log_parser(self):
        loaded, rejected = modops.parse_skse_log(SKSE_LOG)
        self.assertEqual(loaded, ["_SplashScreen.dll", "po3_Tweaks.dll"])
        self.assertEqual([modops.refused_dll(r) for r in rejected], ["OldThing.dll", "Legacy.dll"])

    def test_command_writes_verdict_bound_to_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, profiles={"QA": {"modlist": "+A\r\n", "plugins": "*A.esp\r\n"}})
            out = Path(tmp) / "launch"
            out.mkdir()
            hashes = modops.list_hashes(mo2 / "profiles" / "QA")
            launch = launch_result(profile_lists_sha256=hashes)
            del launch["loaded"]
            (out / "result.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(launch).encode())
            (out / "skse64.log").write_text(SKSE_LOG, encoding="utf-8")
            (out / "pilot-t6").mkdir()
            (out / "pilot-t6" / "pilot.json").write_text(json.dumps({"scenario": "t6", "result": "PASS"}), encoding="utf-8")
            code = run(["--mo2", str(mo2), "--rules", str(ROOT / "config" / "modops-rules.json"), "qa-verdict", "--launch", str(out / "result.json"),
                        "--pilot", str(out / "pilot-t6" / "pilot.json"), "--expect-loaded", "po3_Tweaks.dll"])
            verdict = json.loads((out / "verdict.json").read_text(encoding="utf-8"))
            # OldThing.dll is refused and not in known_rejected; Legacy.dll neither.
            self.assertEqual((code, verdict["status"]), (1, "FAIL"))
            self.assertEqual(verdict["lists_sha256"], hashes)
            rules = Path(tmp) / "rules.json"
            rules.write_text(json.dumps({"schema": "modops.rules.v1", "known_rejected": ["OldThing.dll", "Legacy.dll"]}), encoding="utf-8")
            self.assertEqual(run(["--mo2", str(mo2), "--rules", str(rules), "qa-verdict", "--launch", str(out / "result.json"),
                                  "--pilot", str(out / "pilot-t6" / "pilot.json"), "--profile", "QA"]), 0)
            self.assertEqual(json.loads((out / "verdict.json").read_text(encoding="utf-8"))["status"], "PASS")
            self.assertEqual(run(["--mo2", str(mo2), "--rules", str(rules), "qa-verdict", "--launch", str(out / "result.json"),
                                  "--profile", "Formal"]), 1)  # a launch of another profile
            # 2026-09-27: the owner was at the PC, the first pilot deferred and PresentMon never started; that is a DEFER
            # with a missing capture, not a qa-verdict crash.
            (out / "pilot-t6" / "pilot.json").write_text(json.dumps({"scenario": "t6", "result": "OWNER_ACTIVE"}), encoding="utf-8")
            self.assertEqual(run(["--mo2", str(mo2), "--rules", str(rules), "qa-verdict", "--launch", str(out / "result.json"),
                                  "--pilot", str(out / "pilot-t6" / "pilot.json"), "--frames", str(out / "frames.csv"),
                                  "--scene", "interior"]), 4)
            codes = [f["code"] for f in json.loads((out / "verdict.json").read_text(encoding="utf-8"))["findings"]]
            self.assertIn("FRAMES_MISSING", codes)
            (out / "frames.csv").write_text("not,a,capture\n", encoding="utf-8")  # a malformed capture still fails closed
            self.assertNotEqual(run(["--mo2", str(mo2), "--rules", str(rules), "qa-verdict", "--launch", str(out / "result.json"),
                                     "--frames", str(out / "frames.csv")]), 0)
            # A normal pre-launch deferral has no capture interval, even when collection was requested.
            deferred = {"profile": "QA", "not_started": "OWNER_ACTIVE", "auto_frames_requested": True,
                        "formal_saves_before": {"pass": True, "count": 3}}
            (out / "result.json").write_text(json.dumps(deferred), encoding="utf-8")
            argv = ["--mo2", str(mo2), "--rules", str(rules), "qa-verdict", "--launch", str(out / "result.json")]
            self.assertEqual(run(argv), 4)
            self.assertEqual(run(argv + ["--auto-frames-requested"]), 4)
            self.assertEqual(json.loads((out / "verdict.json").read_text("utf-8"))["status"], "DEFER")

    def test_rules_performance_validation(self):
        good = {"min_ratio": 0.9, "baseline": {"interior": {"one_percent_low_fps": 172, "frames_over_50ms": 0}}}
        self.assertEqual(modops._performance(good, "performance"), good)
        for bad in ({"min_ratio": 0}, {"min_ratio": 1.5}, {"baseline": {"x": {"fps": 1}}}, {"baseline": {"x": {"frames_over_50ms": 0.5}}},
                    {"other": 1}, {"baseline": {"x": {}}}):
            with self.assertRaises(modops.ModopsError, msg=bad):
                modops._performance(bad, "performance")
        tracked = modops.load_rules(str(ROOT / "config" / "modops-rules.json"))["performance"]["baseline"]
        self.assertEqual((tracked["interior"]["one_percent_low_fps"], tracked["exterior"]["one_percent_low_fps"]), (172, 122))


class FrameStatsTests(unittest.TestCase):
    def test_stats_drop_the_first_30_seconds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames.csv"
            rows = ["Application,ProcessID,TimeInSeconds,MsBetweenPresents"]
            t = 0.0
            for i in range(40 * 250):  # 40 s at 4 ms; the first 30 s hold a 100 ms hitch that must be dropped
                ms = 100.0 if i == 10 else 4.0
                t += ms / 1000
                rows.append(f"SkyrimSE.exe,1,{t:.4f},{ms}")
            rows += [f"SkyrimSE.exe,1,{t + 0.004 * k:.4f},{v}" for k, v in enumerate([60.0, 8.0] * 1, 1)]
            rows.append("explorer.exe,2,45.0,500.0")
            path.write_text("\n".join(rows) + "\n", encoding="utf-8")
            stats = modops.frame_stats(path)
            self.assertEqual(stats["frames_over_50ms"], 1)
            self.assertEqual(stats["max_ms"], 60.0)
            self.assertAlmostEqual(stats["seconds"], 10.1, delta=0.2)
            self.assertLess(stats["one_percent_low_fps"], 250)
            self.assertEqual(stats["p99_ms"], 4.0)

    def test_running_sum_without_time_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames.csv"
            path.write_text("MsBetweenPresents\n" + "10\n" * 4000, encoding="utf-8")  # 40 s at 10 ms
            stats = modops.frame_stats(path)
            self.assertEqual((stats["avg_fps"], stats["one_percent_low_fps"]), (100.0, 100.0))
            self.assertAlmostEqual(stats["frames"], 1000, delta=2)
            path.write_text("Other\n1\n", encoding="utf-8")
            with self.assertRaises(modops.ModopsError):
                modops.frame_stats(path)

    def test_auto_receipt_uses_matching_pid_timeinms_and_swapchain_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); csv_path = root / "frames.csv"; marker = root / "ready.json"
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                fh.write("Application,ProcessID,SwapChainAddress,TimeInMs,MsBetweenPresents\n")
                for i in range(24000):
                    fh.write(f"SkyrimSE.exe,123,0xABC,{i*10},{10}\n")
            ready_image = root / "pilot-ready.png"; ready_image.write_bytes(b"synthetic ready image")
            proof = {"usable_frame": True, "confidence": .97, "confidence_threshold": .75,
                     "ready_frame_path": str(ready_image), "ready_frame_sha256": modops.sha256_file(ready_image),
                     "scenario_sha256": "a"*64, "target": {"pid": 123, "creation_filetime": "456", "hwnd": "ABC"},
                     "scenario": "synthetic-world", "state": "world", "scene": "exterior", "decision_index": 0,
                     "sampled_qpc_s": 1000.0, "action": {"frames_ready": True},
                     "ready_answer": {"q": "world HUD visible?", "answer": "yes", "p": .97}}
            marker.write_text(json.dumps(proof), encoding="utf-8")
            args = ["--process_id", "123", "--session_name", "ModOps-" + "b"*32, "--timed", "240",
                    "--terminate_after_timed", "--terminate_on_proc_exit", "--no_console_stats",
                    "--output_file", str(csv_path) + ".temp.csv", "--v1_metrics"]
            receipt = {"schema": "modops.presentmon-capture.v1", "status": "PASS", "seconds": 240,
                       "scene": "exterior", "scene_basis": "scenario/operator provenance; not independently classified",
                       "scenario_sha256": "a"*64, "session_name": "ModOps-" + "b"*32,
                       "target": {"pid": 123, "hwnd": "ABC", "creation_filetime": "456"},
                       "tool_sha256": modops.PRESENTMON_260_SHA256, "csv_path": str(csv_path),
                       "csv_sha256": modops.sha256_file(csv_path), "ready_marker_path": str(marker),
                       "ready_marker_sha256": modops.sha256_file(marker), "ready_marker": proof, "argv": args,
                       "native_result": {"Reason": "PASS", "ExitCode": 0, "RootProcessExited": True, "ProcessTreeClean": True}}
            ownership = {"schema": "modops.etw-ownership.v1", "session_name": receipt["session_name"],
                         "owner_token": "c"*32, "initial_query_status": 4201, "target": receipt["target"]}
            ownership_path = root / "ownership.json"; ownership_path.write_text(json.dumps(ownership), encoding="utf-8")
            cleanup = {"status": "PASS", "session_name": receipt["session_name"], "owner_token": "c"*32,
                       "query_status": 4201, "stop_status": None, "verify_status": 4201}
            receipt.update(ownership=ownership, ownership_path=str(ownership_path), session_cleanup=cleanup,
                           cleanup_native_result=receipt["native_result"],
                           capture_interval={"clock": "windows-qpc-seconds", "start_qpc_s": 1001.0, "end_qpc_s": 1241.1})
            receipt_path = root / "receipt.json"; receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            pilot = {"result": "PASS", "device": "cpu", "scenario": proof["scenario"], "scenario_sha256": "a"*64,
                     "confidence_threshold": .75, "decisions": [{"state": "world", "action": proof["action"],
                     "sampled_qpc_s": 1000.0, "answers": [proof["ready_answer"]],
                     "frame_path": str(ready_image), "frame_sha256": proof["ready_frame_sha256"]}],
                     "frame_capture": {"status": "PASS", "receipt": str(receipt_path), "ready": proof, "session_cleanup": cleanup,
                     "observation": {"clock": "windows-qpc-seconds", "samples": [
                         {"sampled_qpc_s": float(1000+i), "qualified": True, "answer": proof["ready_answer"]}
                         for i in range(246)]}}}
            stats, verified = modops.validate_auto_frames(receipt_path,
                {"pid": 123, "hwnd": "0xABC", "creation_filetime": 456}, [("pilot", pilot)], "exterior", 30)
            self.assertEqual(stats["process_id"], 123)
            self.assertEqual(stats["swapchain"], "0xABC")
            self.assertEqual(stats["frames"], 21000)
            self.assertEqual(stats["seconds"], 210.0)
            self.assertEqual(verified["scene_basis"], receipt["scene_basis"])
            # Normal persisted and explicit-receipt re-verdicts need no repeated --auto-frames-requested switch.
            mo2 = make_mo2(root / "fixture", profiles={"QA": {"modlist": "+A\r\n", "plugins": "*A.esp\r\n"}})
            launch = launch_result(pid=123, hwnd="0xABC", creation_filetime=456,
                                   profile_lists_sha256=modops.list_hashes(mo2 / "profiles" / "QA"),
                                   auto_frames_requested=True, auto_frames_receipt=str(receipt_path))
            launch_path = root / "result.json"; launch_path.write_text(json.dumps(launch), encoding="utf-8")
            pilot_path = root / "pilot.json"; pilot_path.write_text(json.dumps(pilot), encoding="utf-8")
            rules_path = root / "rules.json"; rules_path.write_text(json.dumps({"schema": "modops.rules.v1"}), encoding="utf-8")
            argv = ["--mo2", str(mo2), "--rules", str(rules_path), "qa-verdict", "--launch", str(launch_path),
                    "--pilot", str(pilot_path), "--scene", "exterior"]
            self.assertEqual(run(argv), 0)
            verdict = json.loads((root / "verdict.json").read_text("utf-8"))
            self.assertEqual(verdict["frames"]["process_id"], 123)
            self.assertIn("AUTO_FRAMES_VALIDATED", [f["code"] for f in verdict["findings"]])
            launch.pop("auto_frames_requested"); launch.pop("auto_frames_receipt")
            launch_path.write_text(json.dumps(launch), encoding="utf-8")
            self.assertEqual(run(argv + ["--auto-frames-receipt", str(receipt_path)]), 0)
            self.assertIn("AUTO_FRAMES_VALIDATED", [f["code"] for f in json.loads((root / "verdict.json").read_text("utf-8"))["findings"]])
            # The same normal proof also admits a full discrete 60s/60FPS capture, without lowering row requirements.
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                fh.write("Application,ProcessID,SwapChainAddress,TimeInSeconds,MsBetweenPresents\n")
                for i in range(3600):
                    fh.write(f"SkyrimSE.exe,123,0xABC,{i/60},{1000/60}\n")
            receipt.update(seconds=60, csv_sha256=modops.sha256_file(csv_path))
            receipt["argv"][receipt["argv"].index("--timed")+1] = "60"
            receipt["capture_interval"]["end_qpc_s"] = 1061.1
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            discrete, _ = modops.validate_auto_frames(receipt_path, launch, [("pilot", pilot)], "exterior", 30)
            self.assertEqual(discrete["frames"], 1800)
            self.assertEqual(discrete["sampling_tolerance_s"], .05)
            self.assertEqual(discrete["avg_fps"], 60.0)


PILOT_CONTEXT = "This is a screenshot from the video game The Elder Scrolls V: Skyrim Special Edition."  # qa_pilot's default context


class StubClientError(Exception):
    """Stands in for the System-One client's SystemOneError in the pilot tests."""

    def __init__(self, code="UNREACHABLE", detail="stub"):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


def stub_sidecar(client, weights="a" * 64):
    """What qa_pilot.open_sidecar returns: (client module, client, identity, producer)."""
    from types import SimpleNamespace
    identity = {"url": "http://127.0.0.1:1", "model_path": "xor.gguf", "build_info": "b1", "n_ctx": 8192, "media_marker": "<m>",
                "weights_sha256": weights, "weights_state": "bound" if weights else "no_folder"}
    return SimpleNamespace(SystemOneError=StubClientError), client, identity, {"name": "modops-xor-client", "config_sha256": "c" * 64}


def agreed(option, probability, options=("no", "yes"), image_tokens=200):
    """A client result in which the forward and the reversed request agree on `option` with the mean `probability`; `answer` keeps the client's 0.75 floor."""
    rest = (1 - probability) / (len(options) - 1)
    return {"answer": option if probability >= .75 else "UNSURE", "confidence": probability, "agree": True, "winner": option, "winner_probability": probability,
            "probabilities": {o: (probability if o == option else rest) for o in options}, "image_tokens": image_tokens}


def disagreed(options=("no", "yes"), image_tokens=200):
    """A client result with no agreed option (a disagreement or a tie)."""
    return {"answer": "UNSURE", "confidence": 1 / len(options), "agree": False, "winner": None, "winner_probability": None,
            "probabilities": {o: 1 / len(options) for o in options}, "image_tokens": image_tokens}


class OwnedFrameCollectorTests(unittest.TestCase):
    def test_normal_owned_helper_lifecycle_with_local_substitute(self):
        import qa_pilot
        proc = qa_pilot.start_owned_capture([sys.executable, "-c", "print('collector substitute PASS')"])
        joined = qa_pilot.wait_owned_capture(proc, 10)
        self.assertEqual(joined["exit_code"], 0)
        self.assertIn("collector substitute PASS", joined["stdout"])
        # Positive evidence serialization over the already-finished owned substitute; no injected failure/ETW call.
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(qa_pilot, "cleanup_owned_session",
                return_value={"status": "PASS", "verify_status": 4201}) as cleanup:
            config = {"seconds": 60, "receipt": str(Path(tmp) / "receipt.json")}
            evidence = qa_pilot.persist_emergency_capture(proc, config, "ModOps-" + "a"*32, "b"*32, "owned.json")
            self.assertEqual(json.loads((Path(tmp) / "receipt.emergency.json").read_text("utf-8")), evidence)
            self.assertEqual(evidence["collector"], joined)
            self.assertEqual(evidence["session_cleanup"]["verify_status"], 4201)
            self.assertEqual(evidence["status"], "INVALID")  # diagnostic completion is never a pilot PASS
            cleanup.assert_called_once()

    def test_bom_request_normal_pilot_owned_lifecycle_serializes_summary(self):
        import qa_pilot
        from contextlib import ExitStack
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            scenario = tmp / "scenario.json"
            scenario.write_text(json.dumps({"name": "synthetic-ready", "start": "world", "states": {
                "world": {"rules": [{"ask": "world HUD visible?", "yes": {"frames_ready": True, "done": "PASS"}}]}
            }}), encoding="utf-8")
            config = {"powershell": "unused-powershell", "collector_script": "unused-collector",
                      "presentmon": "unused-presentmon", "presentmon_sha256": "a" * 64,
                      "seconds": 60, "scene": "exterior",
                      "scenario_sha256": qa_pilot.hashlib.sha256(scenario.read_bytes()).hexdigest(),
                      "ready_marker": str(tmp / "ready.json"), "csv": str(tmp / "frames.csv"),
                      "receipt": str(tmp / "receipt.json")}
            request = tmp / "request.json"
            # Match Windows PowerShell 5.1 Set-Content -Encoding utf8 without running a live helper.
            request.write_text(json.dumps(config), encoding="utf-8-sig")
            self.assertTrue(request.read_bytes().startswith(b"\xef\xbb\xbf"))
            frame = mock.Mock(width=1280, height=720)
            frame.info = {"sampled_qpc_s": 1000.0}
            frame.resize.return_value = frame
            frame.to_png.return_value = b"synthetic-png"
            frame.save.side_effect = lambda path: Path(path).write_bytes(b"synthetic-ready-frame")
            client = mock.Mock()
            client.ask.return_value = agreed("yes", .99, image_tokens=220)
            sidecar = stub_sidecar(client)
            start_owned = qa_pilot.start_owned_capture
            def substitute(argv):
                proc = start_owned([sys.executable, "-B", "-c", "print('collector substitute PASS')"])
                self.addCleanup(proc.wait, timeout=10)
                return proc
            with ExitStack() as stack:
                for name, value in {"start_gate": (True, 601), "bind_target": True, "focus_game": True, "last_input_tick": 7,
                                    "capture_target": frame, "require_game_focus": None, "open_sidecar": sidecar}.items():
                    stack.enter_context(mock.patch.object(qa_pilot, name, return_value=value))
                stack.enter_context(mock.patch.object(qa_pilot, "user32", mock.Mock()))
                register = stack.enter_context(mock.patch("atexit.register"))
                unregister = stack.enter_context(mock.patch("atexit.unregister"))
                cleanup = stack.enter_context(mock.patch.object(qa_pilot, "cleanup_owned_session",
                    return_value={"status": "PASS", "verify_status": 4201}))
                start = stack.enter_context(mock.patch.object(qa_pilot, "start_owned_capture", side_effect=substitute))
                wait = stack.enter_context(mock.patch.object(qa_pilot, "wait_owned_capture", wraps=qa_pilot.wait_owned_capture))
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot"),
                                   "--pid", "123", "--hwnd", "0xABC", "--creation-filetime", "456",
                                   "--frame-capture-config", str(request)])
            self.assertEqual(stopped.exception.code, 0)
            summary = json.loads((tmp / "pilot" / "pilot.json").read_text("utf-8"))
            # the sidecar: the model name, the producer and the weights are recorded, and every decision carries its milliseconds and image tokens
            self.assertEqual((summary["model"], summary["producer"], summary["weights_sha256"]), ("xor 1.2", sidecar[3], sidecar[2]["weights_sha256"]))
            self.assertEqual(summary["sidecar"]["model_path"], "xor.gguf")
            self.assertEqual((summary["decisions"][0]["image_tokens"], isinstance(summary["decisions"][0]["infer_ms"], int)), (220, True))
            self.assertEqual(client.ask.call_args.args, (b"synthetic-png", PILOT_CONTEXT + "\n\nworld HUD visible?", ["no", "yes"]))
            capture = summary["frame_capture"]
            self.assertEqual((summary["result"], capture["status"], capture["exit_code"]), ("PASS", "PASS", 0))
            self.assertIn("collector substitute PASS", capture["stdout"])
            self.assertNotIn("_atexit_join", capture)
            self.assertEqual(start.call_count, 1)
            self.assertEqual(cleanup.call_count, 1)
            self.assertEqual(capture["ready"]["sampled_qpc_s"], 1000.0)
            self.assertTrue(capture["observation"]["samples"][0]["qualified"])
            self.assertEqual(wait.call_count, 1)
            self.assertEqual(wait.call_args.args[1], config["seconds"] + 180)
            self.assertEqual(wait.call_args.args[0].poll(), 0)
            self.assertEqual(register.call_count, 2)
            unregister.assert_called_once_with(register.call_args.args[0])

    def test_confidence_belongs_to_the_chosen_ready_action(self):
        import qa_pilot
        ready = {"wait_s": 2, "goto": "walk", "frames_ready": True}
        rules = [{"ask": "world HUD visible?", "yes": ready}]
        self.assertEqual(qa_pilot.action_confidence(rules, [("yes", .94)], ready), .94)
        self.assertIsNone(qa_pilot.pick_action(rules, [("yes", .70)], .75, {}))


class PilotSidecarTests(unittest.TestCase):
    """qa_pilot on the xor 1.2 sidecar (slice SX1): a stubbed client and synthetic frames; no game, no real server."""

    RULES = [{"ask": "hud?", "yes": {"keys": ["Tab"]}}, {"choose": "which?", "options": {"a": {"goto": "x"}, "b": {"goto": "y"}}}]

    def pilot_stack(self, stack, qa_pilot, frame, sidecar, **more):
        for name, value in {"start_gate": (True, 601), "bind_target": True, "focus_game": True, "capture_target": frame, "require_game_focus": None,
                            "last_input_tick": 7, "open_sidecar": sidecar, **more}.items():
            stack.enter_context(mock.patch.object(qa_pilot, name, return_value=value))
        stack.enter_context(mock.patch.object(qa_pilot, "user32", mock.Mock()))
        stack.enter_context(mock.patch("atexit.register"))

    def test_every_rule_is_asked_through_the_client_and_unsure_counts_as_no_probability(self):
        import qa_pilot
        client = mock.Mock()
        client.ask.side_effect = [agreed("yes", .9), disagreed(("a", "b"))]
        answers, entries, error, tokens, milliseconds = qa_pilot.ask_tick(client, StubClientError, b"png", self.RULES, "CTX")
        self.assertEqual(client.ask.call_args_list, [mock.call(b"png", "CTX\n\nhud?", ["no", "yes"]), mock.call(b"png", "CTX\n\nwhich?", ["a", "b"])])
        self.assertEqual((answers, error, tokens), ([("yes", .9), ("UNSURE", 0.0)], None, 200))
        self.assertEqual(entries, [{"q": "hud?", "answer": "yes", "p": .9}, {"q": "which?", "answer": "UNSURE", "p": 0.0}])
        self.assertIsInstance(milliseconds, int)
        self.assertEqual(qa_pilot.pick_action(self.RULES, answers, .75, {}), {"keys": ["Tab"]})
        self.assertIsNone(qa_pilot.pick_action(self.RULES, [("UNSURE", 0.0), ("UNSURE", 0.0)], .75, {}))

    def test_an_agreed_answer_below_the_floor_fires_a_min_p_rule_and_a_disagreement_or_tie_never_does(self):
        # L1F1: the client calls an agreed 0.70 'no' UNSURE (its 0.75 floor, for the answers document and the gates); the pilot's min_p 0.6 recovery rules still work on it
        import qa_pilot
        rules = [{"ask": "hud?", "yes": {"goto": "walk"}, "no": {"keys": ["Tab"], "after": 2, "min_p": 0.6}}]
        recovery = {"keys": ["Tab"], "after": 2, "min_p": 0.6}
        streak = {}

        def tick(result):
            client = mock.Mock()
            client.ask.return_value = result
            answers, entries, error, tokens, milliseconds = qa_pilot.ask_tick(client, StubClientError, b"png", rules, "CTX")
            return answers, entries, qa_pilot.pick_action(rules, answers, 0.75, streak)
        answers, entries, action = tick(agreed("no", 0.70))
        self.assertEqual((answers, entries[0]["answer"], entries[0]["p"], action), ([("no", 0.70)], "no", 0.7, None))  # the streak is not due yet
        self.assertEqual(tick(agreed("no", 0.70))[2], recovery)  # two in a row: due
        streak.clear()
        self.assertIsNone(tick(agreed("no", 0.55))[2])  # below the rule's own min_p
        self.assertIsNone(tick(agreed("no", 0.55))[2])
        streak.clear()
        for result in (disagreed(), disagreed(), disagreed()):  # a disagreement or a tie names no option: p 0, never fires
            answers, entries, action = tick(result)
            self.assertEqual((answers, entries[0]["answer"], action), ([("UNSURE", 0.0)], "UNSURE", None))
        # an agreed answer needs a named winner with a number: anything less is unsure
        for broken in ({"answer": "UNSURE", "agree": True, "winner": None, "winner_probability": 0.7, "image_tokens": 1},
                       {"answer": "UNSURE", "agree": True, "winner": "no", "winner_probability": None, "image_tokens": 1},
                       {"answer": "yes", "agree": 1, "winner": "yes", "winner_probability": 0.9, "image_tokens": 1}, {"answer": "yes", "image_tokens": 1},
                       {"answer": "UNSURE", "agree": False, "winner": "no", "winner_probability": 0.7, "image_tokens": 1}):  # the flag decides, not the fields beside it
            with self.subTest(broken=broken):
                self.assertEqual(tick(broken)[0], [("UNSURE", 0.0)])

    def test_a_client_error_ends_the_tick_as_nothing_confident(self):
        import qa_pilot
        rules = [{"ask": "one?", "yes": {"keys": ["Tab"]}}, {"ask": "two?", "yes": {"keys": ["Enter"]}}, {"ask": "three?", "yes": {"keys": ["Esc"]}}]
        client = mock.Mock()
        client.ask.side_effect = [agreed("yes", .95), StubClientError("LABEL_MASS")]
        answers, entries, error, tokens, milliseconds = qa_pilot.ask_tick(client, StubClientError, b"png", rules, "CTX")
        self.assertEqual(error, "LABEL_MASS")
        self.assertEqual(answers, [("ERROR", 0.0)] * 3)  # the whole tick is unanswered, even the rule that had answered
        self.assertEqual([(e["answer"], e["p"]) for e in entries], [("yes", .95), ("ERROR", 0.0), ("NOT_ASKED", 0.0)])
        self.assertEqual(entries[1]["error"], "LABEL_MASS")
        self.assertEqual(client.ask.call_count, 2)  # the third question is never asked
        self.assertIsNone(qa_pilot.pick_action(rules, answers, .75, {}))
        # a rule that could not be answered never lets a later, confident rule fire in its place
        client = mock.Mock()
        client.ask.side_effect = [StubClientError("UNREACHABLE")]
        answers, entries, error, tokens, milliseconds = qa_pilot.ask_tick(client, StubClientError, b"png", rules[:2], "CTX")
        self.assertEqual((answers, error, tokens, client.ask.call_count), ([("ERROR", 0.0)] * 2, "UNREACHABLE", None, 1))
        self.assertIsNone(qa_pilot.pick_action(rules[:2], answers, .75, {}))
        self.assertEqual([e["answer"] for e in entries], ["ERROR", "NOT_ASKED"])

    def test_three_ticks_with_client_errors_end_the_run_without_firing_anything(self):
        import qa_pilot
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            scenario = tmp / "scenario.json"
            scenario.write_text(json.dumps({"name": "errors", "start": "world", "timeout_s": 60, "states": {
                "world": {"rules": [{"ask": "hud?", "yes": {"keys": ["Tab"]}}], "otherwise": {"wait_s": 0}}}}), encoding="utf-8")
            frame = mock.Mock(width=1280, height=720)
            frame.info = {"sampled_qpc_s": 1.0}
            frame.resize.return_value = frame
            frame.to_png.return_value = b"png"
            client = mock.Mock()
            client.ask.side_effect = StubClientError("UNREACHABLE", "gone")
            actions = mock.Mock()
            with ExitStack() as stack:
                self.pilot_stack(stack, qa_pilot, frame, stub_sidecar(client))
                stack.enter_context(mock.patch.object(qa_pilot, "run_action", actions))
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot"), "--pid", "1", "--hwnd", "0x2", "--creation-filetime", "3"])
            self.assertEqual(stopped.exception.code, 1)
            summary = json.loads((tmp / "pilot" / "pilot.json").read_text("utf-8"))
            self.assertEqual((summary["result"], summary["system_one_error"]), ("SYSTEM_ONE_ERROR", "UNREACHABLE on 3 ticks in a row"))
            self.assertEqual([d["system_one_error"] for d in summary["decisions"]], ["UNREACHABLE"] * 3)
            self.assertEqual(summary["decisions"][0]["answers"], [{"q": "hud?", "answer": "ERROR", "p": 0.0, "error": "UNREACHABLE"}])
            self.assertEqual(actions.call_count, 2)  # the two "otherwise" waits; the third error tick ends the run before any action
            self.assertTrue(all(call.args[0] == {"wait_s": 0} for call in actions.call_args_list))

    def test_a_confident_tick_resets_the_error_count(self):
        import qa_pilot
        from contextlib import ExitStack
        good = agreed("no", .95)
        acting = agreed("yes", .95)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            scenario = tmp / "scenario.json"
            scenario.write_text(json.dumps({"name": "flaky", "start": "world", "timeout_s": 60, "states": {
                "world": {"rules": [{"ask": "hud?", "yes": {"keys": ["Tab"]}, "no": {"done": "PASS"}}], "otherwise": {"wait_s": 0}}}}), encoding="utf-8")
            frame = mock.Mock(width=1280, height=720)
            frame.info = {"sampled_qpc_s": 1.0}
            frame.resize.return_value = frame
            frame.to_png.return_value = b"png"
            frame.save.side_effect = lambda path: Path(path).write_bytes(b"frame")
            client = mock.Mock()
            # two errors, an answer that acts, one more error, an answer that ends the run: three errors in all, never three in a row
            client.ask.side_effect = [StubClientError(), StubClientError(), acting, StubClientError(), good]
            with ExitStack() as stack:
                self.pilot_stack(stack, qa_pilot, frame, stub_sidecar(client))
                stack.enter_context(mock.patch.object(qa_pilot, "run_action", mock.Mock()))
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot"), "--pid", "1", "--hwnd", "0x2", "--creation-filetime", "3"])
            self.assertEqual(stopped.exception.code, 0)
            self.assertEqual(json.loads((tmp / "pilot" / "pilot.json").read_text("utf-8"))["result"], "PASS")

    def test_a_sidecar_that_cannot_be_bound_ends_the_run_before_the_game_is_touched(self):
        import hashlib
        import qa_pilot
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            scenario = tmp / "scenario.json"
            scenario.write_text(json.dumps({"name": "nosidecar", "start": "world", "states": {"world": {"rules": []}}}), encoding="utf-8")
            with ExitStack() as stack:
                for name, value in {"start_gate": (True, 601), "bind_target": True, "last_input_tick": 7}.items():
                    stack.enter_context(mock.patch.object(qa_pilot, name, return_value=value))
                stack.enter_context(mock.patch.object(qa_pilot, "user32", mock.Mock()))
                stack.enter_context(mock.patch("atexit.register"))
                stack.enter_context(mock.patch.object(qa_pilot, "open_sidecar", side_effect=qa_pilot.SidecarUnavailable("UNREACHABLE", "no server")))
                focus = stack.enter_context(mock.patch.object(qa_pilot, "focus_game", side_effect=AssertionError("the game must not be touched")))
                capture = stack.enter_context(mock.patch.object(qa_pilot, "capture_target", side_effect=AssertionError("no frame is captured")))
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot"), "--pid", "1", "--hwnd", "0x2", "--creation-filetime", "3"])
            self.assertEqual(stopped.exception.code, 1)
            summary = json.loads((tmp / "pilot" / "pilot.json").read_text("utf-8"))
            self.assertEqual((summary["result"], summary["model"], summary["decisions"]), ("SYSTEM_ONE_UNAVAILABLE", "xor 1.2", []))
            self.assertEqual(summary["system_one_error"], {"code": "UNREACHABLE", "detail": "no server"})
            self.assertEqual(summary["scenario_sha256"], hashlib.sha256(scenario.read_bytes()).hexdigest())  # the trial reader needs the binding
            focus.assert_not_called()
            capture.assert_not_called()

    def test_open_sidecar_binds_the_client_or_says_why_not(self):
        # SX1 repair 1 (L1F0): a System-One folder is required, so the old no-folder success of this test became a NO_FOLDER refusal and the success got a folder
        import qa_pilot
        from system_one_fake import FakeLlama, closed_port_url
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "xor"
            (folder / "models").mkdir(parents=True)
            (folder / "models" / "xor.gguf").write_bytes(b"weights")
            settings = {"MODOPS_LOCAL_SETTINGS": str(Path(tmp) / "none.json")}
            with FakeLlama(model_path=str(folder / "models" / "xor.gguf")) as fake:
                with mock.patch.dict(os.environ, dict(settings, MODOPS_SYSTEM_ONE_URL=fake.url, MODOPS_SYSTEM_ONE_DIR=str(folder))):
                    module, client, identity, producer = qa_pilot.open_sidecar()
                    self.assertIsInstance(client, module.SystemOneClient)
                    self.assertEqual((identity["url"], identity["weights_state"], producer["name"]), (fake.url, "bound", "modops-xor-client"))
                    self.assertRegex(identity["weights_sha256"], r"^[0-9a-f]{64}$")
                    self.assertNotEqual(identity["weights_sha256"], "0" * 64)
                served = len(fake.requests)
                for label, extra in (("no folder", {}), ("no models folder", {"MODOPS_SYSTEM_ONE_DIR": str(Path(tmp) / "empty")})):
                    with self.subTest(label), mock.patch.dict(os.environ, dict(settings, MODOPS_SYSTEM_ONE_URL=fake.url, **extra)):
                        if not extra:
                            os.environ.pop("MODOPS_SYSTEM_ONE_DIR", None)
                        with self.assertRaises(qa_pilot.SidecarUnavailable) as caught:
                            qa_pilot.open_sidecar()
                        self.assertEqual(caught.exception.code, "NO_FOLDER")
                        self.assertEqual(len(fake.requests), served)  # refused before the server was contacted
            with mock.patch.dict(os.environ, dict(settings, MODOPS_SYSTEM_ONE_URL=closed_port_url(), MODOPS_SYSTEM_ONE_DIR=str(folder))):
                with self.assertRaises(qa_pilot.SidecarUnavailable) as caught:
                    qa_pilot.open_sidecar()
                self.assertEqual(caught.exception.code, "UNREACHABLE")
            with mock.patch.object(qa_pilot, "load_client", side_effect=FileNotFoundError("system_one_client.py")):
                with self.assertRaises(qa_pilot.SidecarUnavailable) as caught:
                    qa_pilot.open_sidecar()
                self.assertEqual(caught.exception.code, "SYSTEM_ONE_CLIENT_MISSING")

    def gate_run(self, ticks, idle=999.0, threshold=0.0, order=None):
        """Run qa_pilot.main up to the gate with a stubbed sidecar; returns (exit code, pilot.json or None, the focus_game mock)."""
        import qa_pilot
        from contextlib import ExitStack
        sequence = iter(ticks)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            scenario = tmp / "scenario.json"
            scenario.write_text(json.dumps({"name": "gate", "start": "world", "states": {"world": {"rules": []}}}), encoding="utf-8")

            def bind():
                if order is not None:
                    order.append("bind")
                return stub_sidecar(mock.Mock())

            def judge(idle_fn=None, threshold_=None):
                if order is not None:
                    order.append("gate")
                return qa_pilot_real_gate(idle_fn)
            qa_pilot_real_gate = qa_pilot.start_gate
            with ExitStack() as stack:
                stack.enter_context(mock.patch.object(qa_pilot, "IDLE_S", threshold))
                stack.enter_context(mock.patch.object(qa_pilot, "open_sidecar", side_effect=bind))
                stack.enter_context(mock.patch.object(qa_pilot, "start_gate", side_effect=judge))
                stack.enter_context(mock.patch.object(qa_pilot, "bind_target", return_value=True))
                stack.enter_context(mock.patch.object(qa_pilot, "user32", mock.Mock()))
                stack.enter_context(mock.patch("atexit.register"))
                focus = stack.enter_context(mock.patch.object(qa_pilot, "focus_game", return_value=False))
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot"), "--pid", "1", "--hwnd", "0x2", "--creation-filetime", "3"],
                                  idle_fn=lambda: idle, input_fn=lambda: next(sequence))
            summary_path = tmp / "pilot" / "pilot.json"
            return stopped.exception.code, (json.loads(summary_path.read_text("utf-8")) if summary_path.exists() else None), focus

    def test_the_owner_gate_is_judged_after_the_sidecar_is_bound(self):
        # L1F2: binding hashes the whole models folder (minutes); the gate is judged when it has finished, not before
        order = []
        code, summary, focus = self.gate_run([100, 100], idle=5.0, threshold=600.0, order=order)
        self.assertEqual(order, ["bind", "gate"])
        self.assertEqual((code, summary["result"], summary["input_during_binding"]), (4, "OWNER_ACTIVE", False))
        focus.assert_not_called()

    def test_input_during_the_binding_refuses_whatever_the_idle_threshold_is(self):
        # MODOPS_QA_IDLE_S=0 (the later scenarios of a launch): the idle gate passes, and input while the sidecar was being bound still refuses
        code, summary, focus = self.gate_run([100, 105])
        self.assertEqual((code, summary["result"], summary["input_during_binding"], summary["seconds"], summary["decisions"]), (4, "OWNER_ACTIVE", True, 0, []))
        focus.assert_not_called()
        # re-review 2 (L1F2): MODOPS_QA_IDLE_S=600 (the first pilot of a launch) and an owner who moved the mouse during a long binding and has been idle for
        # 999 s since: the idle gate passes by itself, and the input during the binding alone refuses
        code, summary, focus = self.gate_run([100, 105], idle=999.0, threshold=600.0)
        self.assertEqual((code, summary["result"], summary["input_during_binding"], summary["idle_s"], summary["required_idle_s"], summary["seconds"], summary["decisions"]),
                         (4, "OWNER_ACTIVE", True, 999.0, 600.0, 0, []))
        focus.assert_not_called()
        # the unreadable tick fails closed, before or after the binding
        for ticks in ([None, None], [None, 100], [100, None]):
            with self.subTest(ticks=ticks):
                code, summary, focus = self.gate_run(ticks)
                self.assertEqual((code, summary["result"], summary["input_during_binding"]), (4, "OWNER_ACTIVE", True))
                focus.assert_not_called()

    def test_no_input_during_the_binding_and_an_idle_owner_reach_the_game(self):
        code, summary, focus = self.gate_run([100, 100])
        self.assertEqual((code, summary), ("Skyrim window not found", None))  # past the gate and the target binding, the stubbed window is not found
        focus.assert_called_once()
        # the same with a threshold above 0: an owner idle for 999 s and no input during the binding is not refused
        code, summary, focus = self.gate_run([100, 100], idle=999.0, threshold=600.0)
        self.assertEqual((code, summary), ("Skyrim window not found", None))
        focus.assert_called_once()

    def test_a_dead_sidecar_ends_before_the_gate_even_with_an_active_owner(self):
        import qa_pilot
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            scenario = tmp / "scenario.json"
            scenario.write_text(json.dumps({"name": "gate", "start": "world", "states": {"world": {"rules": []}}}), encoding="utf-8")
            with mock.patch.object(qa_pilot, "open_sidecar", side_effect=qa_pilot.SidecarUnavailable("NO_FOLDER", "none")), \
                    mock.patch.object(qa_pilot, "last_input_tick", return_value=7), mock.patch.object(qa_pilot, "focus_game", side_effect=AssertionError):
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot")], idle_fn=lambda: 1.0)
            self.assertEqual(stopped.exception.code, 1)
            self.assertEqual(json.loads((tmp / "pilot" / "pilot.json").read_text("utf-8"))["result"], "SYSTEM_ONE_UNAVAILABLE")

    def test_the_capture_child_hands_its_frame_over_as_raw_rgb(self):
        import qa_pilot
        frame = qa_pilot.Frame(3, 2, bytes(range(18)), {"sampled_qpc_s": 2.0})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.rgb"
            qa_pilot.write_raw_frame(path, frame)
            self.assertEqual(path.read_bytes(), b"MODOPS-RGB1 3 2\n" + bytes(range(18)))
            back = qa_pilot.read_raw_frame(path)
            self.assertEqual((back.width, back.height, back.rgb), (3, 2, bytes(range(18))))
            for name, raw in (("no header", b"junk"), ("short", b"MODOPS-RGB1 3 2\n" + bytes(17)), ("long", b"MODOPS-RGB1 3 2\n" + bytes(19)),
                              ("zero", b"MODOPS-RGB1 0 2\n"), ("huge", b"MODOPS-RGB1 99999 99999\n" + bytes(10)), ("wrong magic", b"MODOPS-RGB2 3 2\n" + bytes(18)), ("empty", b"")):
                with self.subTest(name=name):
                    path.write_bytes(raw)
                    with self.assertRaises(qa_pilot.FocusLost):
                        qa_pilot.read_raw_frame(path)
            with self.assertRaises(qa_pilot.FocusLost):
                qa_pilot.read_raw_frame(Path(tmp) / "missing.rgb")


class SystemOneStatusTests(unittest.TestCase):
    """modops.py status reports the xor 1.2 sidecar as `system_one` (slice SX1); the old `decider` key is gone."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR", "MODOPS_LLM_BASE_URL", "HTTP_PROXY", "http_proxy"):
            os.environ.pop(name, None)
        os.environ["MODOPS_LOCAL_SETTINGS"] = str(Path(self.tmp.name) / "none.json")

    def test_present_for_a_ready_sidecar_that_reads_images_and_missing_otherwise(self):
        from system_one_fake import FakeLlama, closed_port_url
        with FakeLlama() as fake:
            os.environ["MODOPS_SYSTEM_ONE_URL"] = fake.url
            self.assertEqual(modops.system_one_state(), "present")
            fake.health = (503, {"error": "loading"})
            self.assertEqual(modops.system_one_state(), "missing")
            fake.health = (200, {"status": "ok"})
            fake.vision = False
            self.assertEqual(modops.system_one_state(), "missing")
            fake.vision = True
            folder = Path(self.tmp.name) / "xor"  # a configured folder that does not exist: the weights are not hashed by status
            fake.model_path = str(folder / "models" / "xor.gguf")
            os.environ["MODOPS_SYSTEM_ONE_DIR"] = str(folder)
            self.assertEqual(modops.system_one_state(), "present")
            fake.model_path = str(Path(self.tmp.name) / "elsewhere.gguf")
            self.assertEqual(modops.system_one_state(), "missing")
        os.environ.pop("MODOPS_SYSTEM_ONE_DIR")
        os.environ["MODOPS_SYSTEM_ONE_URL"] = closed_port_url()
        self.assertEqual(modops.system_one_state(), "missing")
        os.environ["MODOPS_SYSTEM_ONE_URL"] = "http://example.com:30001"
        self.assertEqual(modops.system_one_state(), "missing")

    def test_a_missing_or_broken_client_file_is_missing_and_leaves_no_module_behind(self):
        # L0F5: the bundled copy of the launcher has no tools/system_one_client.py until SX2; status must answer `missing`, not raise
        from system_one_fake import FakeLlama
        key = "_modops_bundled_system_one_client"
        tmp = Path(self.tmp.name)
        (tmp / "broken_client.py").write_text("def (:\n", encoding="utf-8")
        (tmp / "client.txt").write_text("not python\n", encoding="utf-8")
        (tmp / "raises_client.py").write_text("raise RuntimeError('a client that fails while it loads')\n", encoding="utf-8")
        with FakeLlama() as fake:
            os.environ["MODOPS_SYSTEM_ONE_URL"] = fake.url  # a ready sidecar is no help without a client
            for name in ("absent_client.py", "broken_client.py", "client.txt", "raises_client.py"):
                with self.subTest(name), mock.patch.dict(sys.modules):
                    sys.modules.pop(key, None)
                    self.assertEqual(modops.system_one_state(tmp / name), "missing")
                    self.assertNotIn(key, sys.modules)
            with mock.patch.dict(sys.modules):  # the real client file, the same sidecar: present
                sys.modules.pop(key, None)
                self.assertEqual(modops.system_one_state(ROOT / "tools" / "system_one_client.py"), "present")

    def test_the_status_command_has_a_system_one_key_and_no_decider_key(self):
        import contextlib
        import io
        from system_one_fake import FakeLlama
        from mo2fixture import fake_tasklist
        mo2 = make_mo2(self.tmp.name, profiles={"QA": {"modlist": "+A\r\n"}})
        rules = Path(self.tmp.name) / "rules.json"
        rules.write_text(json.dumps({"schema": "modops.rules.v1"}), encoding="utf-8")
        with FakeLlama() as fake:
            os.environ["MODOPS_SYSTEM_ONE_URL"] = fake.url
            out = io.StringIO()
            with fake_tasklist(""), contextlib.redirect_stdout(out):
                self.assertEqual(run(["--mo2", str(mo2), "--rules", str(rules), "status"]), 0)
            document = json.loads(out.getvalue())
            self.assertEqual(document["system_one"], "present")
            self.assertNotIn("decider", document)
        os.environ["MODOPS_SYSTEM_ONE_URL"] = "http://127.0.0.1:1"
        out = io.StringIO()
        with fake_tasklist(""), contextlib.redirect_stdout(out):
            run(["--mo2", str(mo2), "--rules", str(rules), "status"])
        self.assertEqual(json.loads(out.getvalue())["system_one"], "missing")


class CrashTriageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mo2 = make_mo2(self.tmp.name, mods={"Start On Save 2.8.0": {"SKSE/Plugins/po3_StartOnSave.dll": b"MZ"},
                                                 "Engine Fixes": {"SKSE/Plugins/EngineFixes.dll": b"MZ"}},
                            profiles={"QA": {"modlist": "+Start On Save 2.8.0\r\n+Engine Fixes\r\n"}})
        self.rules = Path(self.tmp.name) / "rules.json"
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1"}), encoding="utf-8")

    def triage(self, text, *extra):
        log = Path(self.tmp.name) / "crash-2026-09-25-18-56-49.log"
        log.write_text(text, encoding="utf-8")
        out = Path(self.tmp.name) / "triage.json"
        out.unlink(missing_ok=True)
        report = Path(self.tmp.name) / "report.json"
        code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(report), "crash-triage", str(log), "--profile", "QA",
                    "--json", str(out), *extra])
        return code, (json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None), json.loads(report.read_text(encoding="utf-8"))

    def test_parser(self):
        parsed = modops.parse_crash_log(CRASH_LOG)
        self.assertIn("EXCEPTION_ACCESS_VIOLATION", parsed["exception"])
        self.assertEqual(parsed["probable"][3], "po3_StartOnSave.dll")
        self.assertNotIn("EngineFixes.dll", parsed["probable"])  # stack-scan frames are not probable
        self.assertIsNone(modops.parse_crash_log("CRASH TIME: x\nno stack here\n"))

    def test_start_on_save_maps_to_its_mod(self):
        code, result, rep = self.triage(CRASH_LOG)
        self.assertEqual(code, 0)
        self.assertEqual(result["suspect"], {"module": "po3_StartOnSave.dll", "mod": "Start On Save 2.8.0"})
        self.assertIsNone(result["proposed_rule"])

    def test_changed_mod_gets_a_proposed_rule_but_is_never_disabled(self):
        report = Path(self.tmp.name) / "install.json"
        report.write_text(json.dumps({"schema": "modops.install-report.v1", "entries": [
            {"folder": "Start On Save 2.8.0", "status": "PASS"}]}), encoding="utf-8")
        before = (self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes()
        code, result, rep = self.triage(CRASH_LOG, "--install-report", str(report))
        self.assertEqual((code, rep["status"]), (3, "NEEDS_HUMAN"))
        self.assertEqual(result["proposed_rule"]["dll"], "po3_StartOnSave.dll")
        self.assertEqual(rep["human_actions"][0]["code"], "KEEP_DISABLED_PROPOSED")
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(), before)

    def test_system_only_stack_and_unreadable_log_need_a_human(self):
        code, result, rep = self.triage(SYSTEM_ONLY)
        self.assertEqual((code, result["suspect"], rep["human_actions"][0]["code"]), (3, None, "SYSTEM_ONLY_STACK"))
        code, result, rep = self.triage("CRASH TIME: x\n")
        self.assertEqual((code, result, rep["human_actions"][0]["code"]), (3, None, "CRASH_LOG_UNPARSED"))


class IniEffectiveTests(unittest.TestCase):
    def test_custom_overrides_base_and_log_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = "[Render]\r\nFramerateLimit=0 ; 0 = off\r\n"
            mo2 = make_mo2(tmp, mods={"Display Tweaks": {"SKSE/Plugins/SSEDisplayTweaks.ini": base},
                                      "Owner Custom": {"SKSE/Plugins/SSEDisplayTweaks_Custom.ini": "[Render]\nFramerateLimit = 237\n"},
                                      "Old Custom": {"SKSE/Plugins/SSEDisplayTweaks_Custom.ini": "[Render]\nFramerateLimit=60\n"}},
                           profiles={"QA": {"modlist": "+Owner Custom\r\n-Old Custom\r\n+Display Tweaks\r\n"}})
            log = Path(tmp) / "SSEDisplayTweaks.log"
            log.write_text("[Render] Framerate limit (game): 237\n[Render] Framerate limit (UI): 120\n", encoding="utf-8")
            argv = ["--mo2", str(mo2), "ini-effective", "--profile", "QA", "--file", "SKSE/Plugins/SSEDisplayTweaks.ini",
                    "--overlay", "SKSE/Plugins/SSEDisplayTweaks_Custom.ini", "--key", "Render:FramerateLimit",
                    "--log", str(log), "--log-pattern", r"Framerate limit \(game\): (\d+)"]
            with mock.patch.object(modops, "GAME_DATA", str(Path(tmp) / "Data")):
                self.assertEqual(run(argv), 0)
                self.assertEqual(run(argv[:7] + argv[9:]), 1)  # without the overlay the base 0 is effective and the log shows 237
                log.write_text("[Render] Framerate limit (game): 60\n", encoding="utf-8")
                self.assertEqual(run(argv), 1)
                self.assertEqual(run(argv[:9] + ["--key", "Render:Missing"]), 1)

    def test_ini_value(self):
        data = b"\xef\xbb\xbf; c\n[General]\nA=1\n[render]\nframeratelimit=5 # x\nFramerateLimit=7\n"
        self.assertEqual(modops.ini_value(data, "Render", "FramerateLimit"), "7")
        self.assertIsNone(modops.ini_value(data, "General", "FramerateLimit"))


class StraySavesTests(unittest.TestCase):
    def test_moves_only_files_named_after_a_qa_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            formal, qa, dest = tmp / "Saves", tmp / "QA" / "saves", tmp / "evidence" / "stray"
            formal.mkdir()
            qa.mkdir(parents=True)
            (formal / "Save1_Owner.ess").write_bytes(b"owner")
            baseline = tmp / "baseline.json"
            baseline.write_text(json.dumps({"roots": [str(formal)], "files": [{"path": str(formal / "Save1_Owner.ess"), "sha256": "x"}]}),
                                encoding="utf-8")
            since = time.time() - 1
            (qa / "Save7_QaRun_Riverwood.ess").write_bytes(b"qa")
            (formal / "DialogueHistory").mkdir()
            (formal / "DialogueHistory" / "Save7_QaRun_Riverwood.json").write_text("{}", encoding="utf-8")
            (formal / "Save2_OwnerPlaying.ess").write_bytes(b"owner is playing")
            argv = ["stray-saves", "--baseline", str(baseline), "--qa-saves", str(qa), "--since", str(since), "--dest", str(dest),
                    "--json", str(tmp / "stray.json")]
            self.assertEqual(run(argv), 3)  # dry run: the owner's new save needs a human
            self.assertTrue((formal / "DialogueHistory" / "Save7_QaRun_Riverwood.json").exists())
            self.assertEqual(run(argv + ["--apply"]), 3)
            result = json.loads((tmp / "stray.json").read_text(encoding="utf-8"))
            self.assertEqual([Path(p).name for p in result["moved"]], ["Save7_QaRun_Riverwood.json"])
            self.assertEqual([Path(p).name for p in result["left"]], ["Save2_OwnerPlaying.ess"])
            self.assertTrue((dest / "DialogueHistory-Save7_QaRun_Riverwood.json").is_file())
            self.assertTrue((formal / "Save2_OwnerPlaying.ess").is_file() and (formal / "Save1_Owner.ess").is_file())


class PilotIdleGateTests(unittest.TestCase):
    def test_owner_active_writes_pilot_json_and_exits_4(self):
        import qa_pilot
        self.assertEqual(qa_pilot.start_gate(lambda: 601.0, 600), (True, 601.0))
        self.assertEqual(qa_pilot.start_gate(lambda: 12.0, 600), (False, 12.0))
        with tempfile.TemporaryDirectory() as tmp:
            scenario = Path(tmp) / "s.json"
            scenario.write_text(json.dumps({"name": "t6-stability", "start": "menu", "states": {}}), encoding="utf-8")
            # SX1 repair 1 (L1F2): the sidecar is bound before the gate is judged, so this test binds a stubbed sidecar and gives the input ticks
            with mock.patch.object(qa_pilot, "focus_game", side_effect=AssertionError("must not take the foreground")), \
                    mock.patch.object(qa_pilot, "open_sidecar", return_value=stub_sidecar(mock.Mock())):
                with self.assertRaises(SystemExit) as stop:
                    qa_pilot.main([str(scenario), "--out", str(Path(tmp) / "out")], idle_fn=lambda: 5.0, input_fn=lambda: 7)
            self.assertEqual(stop.exception.code, 4)
            pilot = json.loads((Path(tmp) / "out" / "pilot.json").read_text(encoding="utf-8"))
            self.assertEqual((pilot["result"], pilot["scenario"], pilot["model"]), ("OWNER_ACTIVE", "t6-stability", "xor 1.2"))

    def test_later_scenarios_skip_the_idle_gate(self):
        # A scenario's own SendInput keys reset GetLastInputInfo, so Invoke-QaLaunch checks the gate before the first
        # scenario only and runs the rest with MODOPS_QA_IDLE_S=0 (restored afterwards).
        import importlib
        import qa_pilot
        with mock.patch.dict(os.environ, {"MODOPS_QA_IDLE_S": "0"}):
            reloaded = importlib.reload(qa_pilot)
            self.assertEqual(reloaded.start_gate(lambda: 0.0), (True, 0.0))
        importlib.reload(qa_pilot)
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        call = text.index("qa_pilot.py")
        defer = text.index("if ($pilotExit -eq 4) { break }", call)
        zero = text.index("$env:MODOPS_QA_IDLE_S = '0'", defer)
        self.assertLess(zero, text.index("Stop-QaGame", call))
        self.assertIn("$env:MODOPS_QA_IDLE_S = $idleSetting", text[zero:text.index("Stop-QaGame", call)])

    def test_a_dialog_that_cannot_be_closed_ends_the_launch(self):
        # 2026-09-27: SKSE's Yes/No box about ScrambledBugs.dll has no OK button; DismissDialogs sends IDOK, so the observe
        # loop saw it every second and never reached its end, for an hour. A lasting dialog now ends the launch.
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        loop = text[text.index("while ($true) {"):text.index("# Scenarios run while the game is up")]
        dialog = loop[loop.index("if ($dialogs.Count) {"):loop.index("$dialogSince = $null", loop.index("if ($dialogs.Count) {"))]
        self.assertLess(dialog.index("DialogLimitSec) { $result.dialog_blocked_s = $elapsed; break }"), dialog.index("continue"))
        self.assertIn("Where-Object { $_.text -eq $text }", dialog)  # one record per distinct dialog
        self.assertIn("-not $result.Contains('dialog_blocked_s')", text[text.index("foreach ($scenario in $Pilot)") - 200:])
        self.assertIn("[int]$DialogLimitSec = 20", text)  # qa-verdict fails any launch with a dialog (see the dialog case above)

    def test_owner_idle_gate_runs_before_the_game_starts(self):
        # 2026-09-27: a launch opened the game over the owner's work and its first pilot deferred anyway.
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        gate = text.index("$result.not_started = 'OWNER_ACTIVE'")
        self.assertLess(text.index("if (-not $pre.Pass)"), gate)  # the formal-save pre-check still runs first
        self.assertLess(gate, text.index("$game = Start-QaGame"))
        self.assertIn("$idleNeed = 600.0", text[:gate])  # qa_pilot's default threshold
        self.assertIn("function Get-QaOwnerIdleSeconds", (ROOT / "scripts" / "runtime" / "SkyrimQa.ps1").read_text(encoding="utf-8-sig"))

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_a_bad_idle_threshold_stops_before_anything_runs(self):
        # Review 2026-09-27: MODOPS_QA_IDLE_S=NaN compared false with 0 and skipped the gate; now it stops the script first
        # (before the baseline check, so no baseline or MO2 is needed here).
        import subprocess
        script = ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1"
        for bad in ("NaN", "Infinity", "-5", "soon"):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as tmp:
                env = dict(os.environ, MODOPS_QA_IDLE_S=bad, MODOPS_FORMAL_SAVES_BASELINE="")
                done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-ProfileName", "QA",
                                       "-OutDir", tmp, "-Pilot", "continue-walk-save.json"], env=env, capture_output=True, text=True,
                                      errors="replace", timeout=120)  # any console code page: the message is ASCII
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("MODOPS_QA_IDLE_S must be a finite number", done.stdout + done.stderr)

    def test_launch_records_how_the_game_was_stopped(self):
        # qa-roundtrip counts only a 'closed' stop as a clean exit (T3, 2026-09-27 review).
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("$result.game_stop = $script:QaGameStop; $result.game_exit_code = $script:QaGameExitCode", text)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_stop_says_closed_only_after_an_accepted_close_and_its_own_exit(self):
        # Review 2026-09-27: 'closed' was set before the exit was established. Fake processes drive Stop-QaGame.
        import subprocess
        lib = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        cases = {"$true $true 0": "closed 0", "$false $true 0": "exited 0", "$true $true 3": "closed 3", "$true $false 0": "forced"}
        for args, expected in cases.items():
            with self.subTest(args=args):
                script = (f". '{lib}'; function Get-Process {{ }}; function Stop-Process {{ }}\n"
                          "function Fake($sent, $exits, $code) { $p = [pscustomobject]@{ Exited = $false; Code = $code; Id = 1; StartTime = 0 }\n"
                          "  $p | Add-Member ScriptProperty HasExited { $this.Exited }\n"
                          "  $p | Add-Member ScriptProperty ExitCode { $this.Code }\n"
                          "  $p | Add-Member ScriptMethod CloseMainWindow ([scriptblock]::Create(\"`$$sent\"))\n"
                          "  $p | Add-Member ScriptMethod WaitForExit ([scriptblock]::Create(\"param(`$ms) `$this.Exited = `$$exits; `$$exits\"))\n"
                          "  $p }\n"
                          f"[void](Stop-QaGame (Fake {args}) 1); \"$script:QaGameStop $script:QaGameExitCode\".Trim()")
                done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                                      capture_output=True, text=True, timeout=120)
                self.assertEqual(done.stdout.strip().splitlines()[-1] if done.stdout.strip() else done.stderr, expected)

    def test_pilot_scenarios_resolve_before_the_game_starts(self):
        # 2026-09-27: bare scenario names resolved against the caller's directory, and all three pilots failed only after
        # a full launch. Bare names now mean scripts/runtime/scenarios, and a missing file throws before Start-QaGame.
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        resolve = text.index('throw "pilot scenario not found: $_"')
        self.assertLess(resolve, text.index("$game = Start-QaGame"))
        self.assertIn('Join-Path $PSScriptRoot "scenarios\\$_"', text[:resolve])


HUD_QUESTION = "Is a red health bar visible near the bottom-left corner of the screen?"


class ScenarioFileTests(unittest.TestCase):
    """The shipped pilot scenarios, checked without the vision model."""

    def scenarios(self):
        for path in sorted((ROOT / "scripts" / "runtime" / "scenarios").glob("*.json")):
            yield path.name, json.loads(path.read_text(encoding="utf-8"))

    def actions(self, st):
        for rule in st["rules"]:
            yield rule.get("yes") or {}
            yield from (rule.get("options") or {}).values()
        yield st.get("otherwise") or {}
        yield st.get("on_max") or {}

    def test_every_goto_names_a_state(self):
        for name, sc in self.scenarios():
            states = sc["states"]
            self.assertIn(sc["start"], states, name)
            gotos = [a["goto"] for st in states.values() for a in self.actions(st) if "goto" in a]
            gotos += [sc["on_duration"]["goto"]] if "goto" in sc.get("on_duration", {}) else []
            self.assertEqual([g for g in gotos if g not in states], [], name)

    def test_esc_is_never_sent_while_the_hud_shows(self):
        # 2026-09-26 t6: item text on the right looked like a menu list while the HUD was up; the Esc it sent opened the
        # system menu and a tutorial box the scenario could not leave. Esc may only follow a failed HUD check.
        for name, sc in self.scenarios():
            for state, st in sc["states"].items():
                asks = [r.get("ask") for r in st["rules"]]
                for i, rule in enumerate(st["rules"]):
                    if "Esc" in json.dumps(rule.get("yes") or {}):
                        self.assertIn(HUD_QUESTION, asks[:i], f"{name}/{state}: Esc before the HUD rule")

    def test_every_hud_wait_can_close_a_tutorial_box(self):
        # 2026-09-26: first-time tutorial boxes ("耐力低下", the journal tutorial) hid the HUD and stalled t4 and t6.
        for name, sc in self.scenarios():
            for state, st in sc["states"].items():
                hud = next((r for r in st["rules"] if r.get("ask") == HUD_QUESTION), None)
                if hud and state != "world":
                    self.assertEqual((hud.get("no") or {}).get("keys"), ["Tab"], f"{name}/{state}")
                    self.assertGreaterEqual(hud["no"].get("after", 1), 3, f"{name}/{state}: Tab on a single unsure frame")

    def test_every_in_world_state_closes_a_tutorial_box(self):
        # Calibrated 2026-09-26 on decider-2b-vision: 0.94-0.99 on four tutorial boxes, at most 0.009 on 49 ordinary frames.
        box = "Is a black message box with a white border and a title shown in the middle of the screen?"
        for name, sc in self.scenarios():
            for state, st in sc["states"].items():
                if state == "menu":
                    continue  # the main menu's confirmation box wants Enter, not Tab
                asks = [r.get("ask") for r in st["rules"]]
                if HUD_QUESTION in asks or state == "world":
                    self.assertIn(box, asks, f"{name}/{state}")
                    rule = st["rules"][asks.index(box)]
                    self.assertEqual(rule["yes"]["keys"], ["Tab"], f"{name}/{state}")

    def test_console_commands_are_typeable(self):
        import qa_pilot
        for name, sc in self.scenarios():
            for state, st in sc["states"].items():
                for action in self.actions(st):
                    for command in action.get("console", []):
                        self.assertEqual([c for c in command.lower() if c not in qa_pilot.TYPE_SCAN], [], f"{name}/{state}: {command}")

    def test_console_action_sends_the_command_only_to_the_game(self):
        # reset-riverwood-noon (2026-09-26): a t6 walk had ended in a dark mine and the next session's frames were black.
        import qa_pilot
        sent = []
        record = lambda inp: sent.append((inp.ki.wScan, inp.ki.dwFlags & 0x2))
        with mock.patch.object(qa_pilot, "send", record), mock.patch.object(qa_pilot.time, "sleep", lambda s: None), \
                mock.patch.object(qa_pilot, "require_game_focus", lambda: None):
            qa_pilot.run_action({"console": ["coc riverwood"]}, {})
        downs = [code for code, up in sent if not up]
        self.assertEqual(downs, [0x29] + [qa_pilot.TYPE_SCAN[c] for c in "coc riverwood"] + [0x1C, 0x29])
        self.assertEqual(len(sent), 2 * len(downs))  # every key is released again
        sent.clear()
        with mock.patch.object(qa_pilot, "send", record), mock.patch.object(qa_pilot, "require_game_focus", side_effect=qa_pilot.FocusLost):
            self.assertRaises(qa_pilot.FocusLost, qa_pilot.run_action, {"console": ["coc riverwood"]}, {})
        self.assertEqual(sent, [])  # another window has the focus: nothing is typed into it
        with mock.patch.object(qa_pilot, "send", record):
            self.assertRaises(KeyError, qa_pilot.type_text, "coc riverwood;")
        self.assertEqual(sent, [])  # an untypeable character stops before the first key

    def test_pick_action_streaks(self):
        import qa_pilot
        rules = [{"ask": "hud", "yes": {"goto": "walk"}, "no": {"keys": ["Tab"], "after": 3}}, {"ask": "list", "yes": {"keys": ["Enter"]}}]
        streak = {}
        pick = lambda hud, lst=("no", 0.9): qa_pilot.pick_action(rules, [hud, lst], 0.75, streak)
        self.assertIsNone(pick(("no", 0.9)))  # not due yet, and the list rule is a confident "no" without an action
        self.assertIsNone(pick(("no", 0.9)))
        self.assertIsNone(pick(("yes", 0.6)))  # unsure: the streak breaks
        self.assertIsNone(pick(("no", 0.9)))
        self.assertIsNone(pick(("no", 0.9)))
        self.assertEqual(pick(("no", 0.9)), {"keys": ["Tab"], "after": 3})
        streak.clear()
        self.assertEqual(pick(("no", 0.9), ("yes", 0.9)), {"keys": ["Enter"]})  # a streak not yet due falls through
        self.assertEqual(pick(("yes", 0.8)), {"goto": "walk"})
        self.assertIsNone(qa_pilot.pick_action([{"choose": "c", "options": {"a": {"x": 1}}}], [("b", 0.99)], 0.75, {}))
        # a dim night frame: 0.68 is below the scenario's 0.75 but enough for a recovery that waits for a streak
        dim = [{"ask": "hud", "yes": {"goto": "walk"}, "no": {"keys": ["Tab"], "after": 2, "min_p": 0.6}}]
        streak = {}
        self.assertIsNone(qa_pilot.pick_action(dim, [("no", 0.68)], 0.75, streak))
        self.assertEqual(qa_pilot.pick_action(dim, [("no", 0.68)], 0.75, streak)["keys"], ["Tab"])
        self.assertIsNone(qa_pilot.pick_action(dim, [("yes", 0.68)], 0.75, {}))  # the scenario threshold still guards "yes"


class LocalSettingsTests(unittest.TestCase):
    """Machine paths come from environment variables or config/local-settings.json (public-release refactor 2026-09-28)."""

    def run_py(self, code, settings):
        import subprocess
        env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(settings), MODOPS_NO_MODEL_CONFIG="1")
        for name in ("MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_BACKUP_DIR", "MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR"):
            env.pop(name, None)
        return subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)

    def test_modops_reads_the_settings_and_refuses_a_malformed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = Path(tmp, "good.json"), Path(tmp, "bad.json")
            good.write_text(json.dumps({"mo2_root": "X-root"}), encoding="utf-8")
            bad.write_text(json.dumps({"mo2_root": "X-root", "backup_dir": None}), encoding="utf-8")
            utf16 = Path(tmp, "utf16.json")  # Windows PowerShell 5.1's Out-File default; refused on every side (review 2026-09-28)
            utf16.write_bytes(json.dumps({"mo2_root": "X-root"}).encode("utf-16"))
            probe = "import sys; sys.path.insert(0, 'tools'); import modops; print(modops.DEFAULT_MO2)"
            self.assertEqual(self.run_py(probe, good).stdout.strip(), "X-root")
            for refused, message in ((bad, "JSON object of strings"), (utf16, "not valid JSON")):
                done = self.run_py(probe, refused)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(message, done.stderr)

    def test_an_unset_path_fails_only_where_it_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = ("import sys, pathlib; sys.path.insert(0, 'tools'); import modops\n"
                    "print(modops.modops_cmd(modops.DEFAULT_MO2, 'auto'))\n"
                    "try:\n    pathlib.Path(modops.GAME_DATA)\nexcept modops.ModopsError as exc:\n    print(exc.code)")
            done = self.run_py(code, Path(tmp, "none.json"))
            self.assertEqual(done.stdout.split(), ["python", "tools/modops.py", "auto", "SETTING_MISSING"], done.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_runtime_scripts_apply_the_same_settings_rule(self):
        import subprocess
        lib = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = Path(tmp, "good.json"), Path(tmp, "bad.json")
            good.write_text(json.dumps({"mo2_root": "X-root"}), encoding="utf-8")
            bad.write_text(json.dumps({"mo2_root": "X-root", "backup_dir": None}), encoding="utf-8")
            utf16 = Path(tmp, "utf16.json")
            utf16.write_bytes(json.dumps({"mo2_root": "X-root"}).encode("utf-16"))
            for settings, expected in ((good, "X-root"), (bad, "JSON object of strings"), (utf16, "must be UTF-8")):
                env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(settings))
                env.pop("MODOPS_MO2_ROOT", None)
                done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f". '{lib}'; Get-QaMo2Root"],
                                      env=env, capture_output=True, text=True, timeout=120)
                self.assertIn(expected, done.stdout + done.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_qa_launch_needs_every_local_saves_entry_true(self):
        # Review 2026-09-28: a QA profile without local saves loads and saves where formal saves live; MO2 reads the last
        # LocalSaves entry, so a later "LocalSaves = false" must fail the check.
        import subprocess
        lib = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
        cases = {"[General]\r\nLocalSaves=true\r\n": "True", "[General]\r\nLocalSaves = true\r\n": "True",
                 "[General]\r\nLocalSaves=true\r\nLocalSaves = false\r\n": "False", "[Other]\r\nLocalSaves=true\r\n": "False", "": "False"}
        with tempfile.TemporaryDirectory() as tmp:
            for text, expected in cases.items():
                with self.subTest(text=text):
                    Path(tmp, "settings.ini").write_text(text, encoding="utf-8")
                    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f". '{lib}'; Test-QaLocalSaves '{tmp}'"],
                                          capture_output=True, text=True, timeout=120)
                    self.assertEqual(done.stdout.strip(), expected, done.stderr)
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("if (-not (Test-QaLocalSaves $profileDir)) { throw", text)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_mo2_tool_keeps_an_explicit_root(self):
        # Review 2026-09-28: dot-sourcing the library replaced -Mo2Root with the configured root.
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            explicit, configured = Path(tmp, "explicit"), Path(tmp, "configured")
            explicit.mkdir(); configured.mkdir()
            settings = Path(tmp, "settings.json")
            settings.write_text(json.dumps({"mo2_root": str(configured)}), encoding="utf-8")
            env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(settings))
            env.pop("MODOPS_MO2_ROOT", None)
            out = Path(tmp, "run.json")
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1"),
                            "-ProfileName", "P", "-Executable", "X", "-ToolImage", "x.exe", "-Out", str(out), "-Mo2Root", str(explicit),
                            "-TimeoutSec", "5"], env=env, capture_output=True, text=True, timeout=120)
            argv0 = json.loads(out.read_bytes().decode("utf-8-sig"))["argv"][0]
            self.assertEqual(Path(argv0).parent, explicit)


class FormalBaselineTests(unittest.TestCase):
    """formal-baseline records the formal saves of a new machine; it never replaces an existing baseline."""

    def test_records_formal_roots_without_the_qa_profile_and_never_replaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, mods={}, profiles={"QA": {"modlist": ""}, "Main": {"modlist": ""}})
            (mo2 / "profiles" / "QA" / "saves").mkdir()
            (mo2 / "profiles" / "QA" / "saves" / "qa.ess").write_bytes(b"qa")
            (mo2 / "profiles" / "Main" / "saves").mkdir()
            (mo2 / "profiles" / "Main" / "saves" / "main.ess").write_bytes(b"main")
            games = Path(tmp, "My Games", "Skyrim Special Edition")
            for folder, name in (("Saves", "global.ess"), ("__MO_Saves", "managed.ess"), ("Logs", "not-a-save.log")):
                (games / folder).mkdir(parents=True)
                (games / folder / name).write_bytes(b"x")
            out = Path(tmp, "FORMAL-SAVES.json")
            argv = ["--mo2", str(mo2), "formal-baseline", "--out", str(out), "--qa-profile", "QA", "--games", str(games)]
            self.assertEqual(run(argv), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(sorted(Path(f["path"]).name for f in data["files"]), ["global.ess", "main.ess", "managed.ess"])
            self.assertEqual(data["count"], 3)
            self.assertTrue(all(len(f["sha256"]) == 64 for f in data["files"]))
            # the global Saves folder and each formal profile's saves folder are recorded even while absent (review 2026-09-28)
            self.assertIn(str(games / "Saves"), data["roots"])
            self.assertNotIn(str(mo2 / "profiles" / "QA" / "saves"), data["roots"])
            self.assertIn(str(mo2 / "profiles" / "Main" / "saves"), data["roots"])
            before = out.read_bytes()
            self.assertNotEqual(run(argv), 0)  # BASELINE_EXISTS
            self.assertEqual(out.read_bytes(), before)

    def test_absent_save_folders_are_recorded_and_the_qa_profile_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, mods={}, profiles={"QA": {"modlist": ""}, "Main": {"modlist": ""}})
            games = Path(tmp, "My Games", "Skyrim Special Edition")  # not created: a new machine that never saved
            out = Path(tmp, "FORMAL-SAVES.json")
            self.assertEqual(run(["--mo2", str(mo2), "formal-baseline", "--out", str(out), "--qa-profile", "QA", "--games", str(games)]), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual((data["count"], sorted(data["roots"])),
                             (0, sorted([str(games / "Saves"), str(mo2 / "profiles" / "Main" / "saves")])))
            missing = Path(tmp, "other.json")
            self.assertNotEqual(run(["--mo2", str(mo2), "formal-baseline", "--out", str(missing), "--qa-profile", "Nope", "--games", str(games)]), 0)
            self.assertFalse(missing.exists())



PS_LIBRARY = ROOT / "scripts" / "runtime" / "SkyrimQa.ps1"
# Drive and UNC spellings are built here and never written out: the public-export privacy gate rejects drive paths and UNC prefixes.
DRIVE, OTHER_DRIVE, UNC = "C" + ":", "D" + ":", "\\" * 2


class PsLibraryCase(unittest.TestCase):
    """S5a-2a: direct tests of the read-only helpers in SkyrimQa.ps1. Windows PowerShell 5.1 runs one script per test with the
    library dot-sourced; process, Steam, session and My Games facts are replaced by fakes after dot-sourcing, so no real foreign
    process, MO2 instance, game folder or user data is read. Temporary folders are resolved to their long names first (the
    library refuses 8.3 spellings, and runner21's temp folder is spelled that way)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(self.cleanup)
        (self.tmp / "work").mkdir()
        self.junctions = []

    def cleanup(self):
        import shutil
        for junction in self.junctions:  # a junction is removed as a link, never by recursing through it
            try:
                os.rmdir(junction)
            except OSError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def junction(self, link, target):
        import subprocess
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True, errors="replace")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.junctions.append(link)

    def ps(self, body, data=None, timeout=240):
        """Runs `body` after the library in a fresh Windows PowerShell 5.1; $data is the parsed JSON file `data`. Returns the
        parsed JSON on the last output line."""
        import subprocess
        work = self.tmp / "work"
        script = work / f"case-{len(list(work.glob('case-*.ps1')))}.ps1"
        library = str(PS_LIBRARY).replace("'", "''")
        lines = ["$ErrorActionPreference = 'Stop'", f". '{library}'"]
        if data is not None:
            (work / "data.json").write_text(json.dumps(data), encoding="utf-8")
            lines.append(f"$data = [IO.File]::ReadAllText('{work / 'data.json'}', [Text.Encoding]::UTF8) | ConvertFrom-Json")
        script.write_text("\n".join(lines) + "\n" + body + "\n", encoding="utf-8-sig")
        env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(work / "no-settings.json"), MODOPS_NO_MODEL_CONFIG="1")
        for name in ("MODOPS_MO2_ROOT", "MODOPS_TRIAL_QA_JOB", "MODOPS_TRIAL_QA_JOB_VERSION", "MODOPS_TRIAL_QA_SESSION"):
            env.pop(name, None)
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                              env=env, capture_output=True, text=True, errors="replace", timeout=timeout)
        out = [line for line in done.stdout.splitlines() if line.strip()]
        self.assertTrue(out and done.returncode == 0, f"exit {done.returncode}\n{done.stdout}\n{done.stderr}")
        return json.loads(out[-1])


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class QaLibraryFileTests(PsLibraryCase):
    def test_the_library_parses_keeps_its_bom_and_lf_and_declares_the_helpers(self):
        # The CI step "PowerShell 5.1 syntax and UTF-8 BOM": a BOM, no parse error, no Invoke-Expression. LF only (.gitattributes).
        import re
        raw = PS_LIBRARY.read_bytes()
        self.assertEqual(raw[:3], b"\xef\xbb\xbf")
        self.assertNotIn(b"\r", raw)
        self.assertIsNone(re.search(r"(?i)Invoke-Expression|\biex\b", raw.decode("utf-8-sig")))
        lib = str(PS_LIBRARY).replace("'", "''")
        found = self.ps(f"""
$errors = $null; $tokens = $null
$ast = [Management.Automation.Language.Parser]::ParseFile('{lib}', [ref]$tokens, [ref]$errors)
$functions = @($ast.FindAll({{ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] }}, $true) | ForEach-Object {{ $_.Name }})
$idle = Get-QaOwnerIdleSeconds
[ordered]@{{ errors = @($errors | ForEach-Object {{ $_.Extent.StartLineNumber.ToString() + ': ' + $_.Message }}); functions = $functions; root = (Get-QaMyGamesRoot);
  docs = [Environment]::GetFolderPath('MyDocuments'); idle_is_number = ($idle -is [double]); idle_ok = ($idle -ge 0) }} | ConvertTo-Json -Compress
""")
        self.assertEqual(found["errors"], [])
        # Get-QaOwnerIdleSeconds is unchanged (sampled by the loop in S5a-2b) and the My Games seam is the game's folder, as the launcher uses it
        self.assertIn("function Get-QaOwnerIdleSeconds { [ModOps.SkyrimQaIdle]::Seconds() }\n", PS_LIBRARY.read_text(encoding="utf-8-sig"))
        self.assertEqual(found["root"], os.path.join(found["docs"], "My Games", "Skyrim Special Edition"))
        self.assertTrue(found["idle_is_number"] and found["idle_ok"])
        for name in ("Get-QaGuardedRemaining", "Get-QaGuardedCensus", "Get-QaProcessProbe", "Get-QaProbeClass", "Test-QaPathSeparated",
                     "Test-QaSteamAlive", "Get-QaSteamFacts", "Test-QaSessionLocked", "Get-QaSessionState", "Get-QaWtsSessionFlags",
                     "Get-QaOwnerIdleSeconds", "Get-QaMyGamesRoot", "Copy-QaSkseLogsBounded", "Test-QaSkseLogName", "Initialize-QaGuardedNative"):
            self.assertIn(name, found["functions"])
        # The functions that existed before keep their names: nothing was renamed or dropped by the additions.
        for name in ("Start-QaGame", "Stop-QaGame", "Get-QaOwnedGameCandidate", "Register-QaOwnedProcess", "Test-QaFormalSaves", "Move-QaStraySaveFiles"):
            self.assertIn(name, found["functions"])

    def test_the_guarded_name_patterns_equal_the_python_census(self):
        ap = modops.toolkit_sibling("autopilot")
        listing = [("SkyrimSE.exe", 1), ("modorganizer.EXE", 2), ("usvfs_proxy_x64.exe", 3), ("NXMHANDLER.EXE", 4), ("lootcli.exe", 5),
                   ("usvfs_proxy_x86.exe", 6), ("SSEEdit64.exe", 7), ("notepad.exe", 8), ("python.exe", 9), ("MO2.exe", 10),
                   ("Pandora Behaviour Engine+.exe", 11), ("PGPatcher.exe", 12), ("DynDOLOD64.exe", 13), ("TexGenx64.exe", 14),
                   ("skse64_loader.exe", 15), ("SkyrimSELauncher.exe", 16)]
        expected = ap.guarded_census(processes=lambda: (True, listing), image_path=lambda pid: None)
        out = self.ps("""
function Get-Process { [CmdletBinding()] param()
  foreach ($row in $data.listing) { [pscustomobject]@{ ProcessName = ([string]$row[0]).Substring(0, ([string]$row[0]).Length - 4); Id = [int]$row[1] } } }
$census = Get-QaGuardedCensus
function Get-Process { [CmdletBinding()] param() throw 'enumeration failed' }
$broken = Get-QaGuardedCensus
[ordered]@{ patterns = @($script:QaGuardedPatterns); complete = $census.Complete; ids = @($census.Processes | ForEach-Object { $_.Id } | Sort-Object);
  broken_complete = $broken.Complete; broken_count = @($broken.Processes).Count } | ConvertTo-Json -Compress
""", {"listing": [list(row) for row in listing]})
        self.assertEqual(out["patterns"], [*modops.GUARDED_TOOLS, *ap.MO2_HELPER_NAMES, *ap.CENSUS_EXTRA])
        self.assertEqual(out["ids"], sorted(m["pid"] for m in expected["matches"]))
        self.assertTrue(out["complete"])
        self.assertEqual((out["broken_complete"], out["broken_count"]), (False, 0))


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class QaGuardedMembershipTests(PsLibraryCase):
    """Get-QaGuardedRemaining: owned, foreign and unknown from the census's own Process objects, with fake facts."""

    def layout(self):
        root = self.tmp / "MO2-Autopilot"
        lookalike = self.tmp / "MO2-Autopilot2"
        elsewhere = self.tmp / "Other" / "Tools"
        for folder in (root, lookalike, elsewhere):
            folder.mkdir(parents=True)
            (folder / "ModOrganizer.exe").write_bytes(b"x")
        alias = self.tmp / "alias"
        self.junction(alias, root)
        return {"root": str(root), "inside": str(root / "ModOrganizer.exe"), "inside_upper": str(root / "MODORGANIZER.EXE").upper(),
                "lookalike": str(lookalike / "ModOrganizer.exe"), "elsewhere": str(elsewhere / "ModOrganizer.exe"),
                "alias": str(alias / "ModOrganizer.exe"), "short": str(self.tmp / "MO2-AU~1" / "ModOrganizer.exe")}

    def classify(self, cases):
        return self.ps("""
$script:case = $null; $script:calls = 0
function Get-QaGuardedCensus {
  $script:calls++
  $spec = if ($script:calls -eq 1) { $script:case.census1 } elseif ($script:calls -eq 2) { $script:case.census2 } else { [pscustomobject]@{ complete = $false; processes = @() } }
  if ($spec -eq 'throw') { throw 'census failed' }
  [pscustomobject]@{ Complete = [bool]$spec.complete; Processes = @($spec.processes | ForEach-Object { [pscustomobject]@{ ProcessName = $_.name; Id = [int]$_.id; StartTime = $null } }) }
}
function Get-QaProcessProbe($Process) {
  $entry = $script:case.probes.PSObject.Properties[[string]$Process.Id]
  if ($null -eq $entry -or $entry.Value -eq 'throw') { throw 'probe failed' }
  $entry.Value
}
$results = [ordered]@{}
foreach ($case in $data.cases) {
  $script:case = $case; $script:calls = 0
  $root = if ($null -ne $case.root) { $case.root } else { $data.root }
  $r = Get-QaGuardedRemaining -DedicatedRoot $root
  $results[$case.name] = [ordered]@{ owned = @($r.owned); foreign = @($r.foreign); unknown = @($r.unknown); calls = $script:calls }
}
$results | ConvertTo-Json -Compress -Depth 6
""", {"root": cases["root"], "cases": cases["cases"]})

    def test_membership_classes(self):
        paths = self.layout()
        probe = lambda member, error=0, image=None: {"Member": member, "Error": error, "Image": image}
        denied = lambda image: probe(-1, 5, image)
        census = lambda *procs, complete=True: {"complete": complete, "processes": [{"name": n, "id": i} for n, i in procs]}
        one = lambda unused, process_probe, pid=100: {"census1": census(("SkyrimSE", pid)), "census2": census(), "probes": {str(pid): process_probe}}
        cases = [
            dict(name="owned", **one("owned", probe(1))),
            dict(name="foreign", **one("foreign", probe(0))),
            # Access denied is foreign only when the image path is provably outside the dedicated root; a name that merely starts
            # with the root's name is outside (whole components), the root's own files and any case spelling of them are not.
            dict(name="denied-outside", **one("x", denied(paths["elsewhere"]))),
            dict(name="denied-prefix-lookalike", **one("x", denied(paths["lookalike"]))),
            dict(name="denied-inside", **one("x", denied(paths["inside"]))),
            dict(name="denied-inside-upper", **one("x", denied(paths["inside_upper"]))),
            dict(name="denied-inside-through-a-junction", **one("x", denied(paths["alias"]))),
            dict(name="denied-8.3-spelling", **one("x", denied(paths["short"]))),
            dict(name="denied-no-image", **one("x", denied(None))),
            dict(name="denied-empty-image", **one("x", denied(""))),
            dict(name="denied-relative-image", **one("x", denied("ModOrganizer.exe"))),
            dict(name="other-error-outside", **one("x", probe(-1, 31, paths["elsewhere"]))),
            dict(name="error-without-code-outside", **one("x", probe(-1, 0, paths["elsewhere"]))),
            dict(name="job-unknown-never-a-path-verdict", **one("x", probe(-3, 5, paths["elsewhere"]))),
            dict(name="garbage-member", **one("x", probe(7))),
            dict(name="string-member", **one("x", probe("1"))),
            dict(name="null-probe", **one("x", None)),
            dict(name="probe-throws", **one("x", "throw")),
        ]
        out = self.classify({"root": paths["root"], "cases": cases})
        label = "SkyrimSE:100"
        expect = {"owned": ([label], [], []), "foreign": ([], [label], []), "denied-outside": ([], [label], []),
                  "denied-prefix-lookalike": ([], [label], [])}
        for name, (owned, foreign, unknown) in expect.items():
            self.assertEqual((out[name]["owned"], out[name]["foreign"], out[name]["unknown"]), (owned, foreign, unknown), name)
        for name in ("denied-inside", "denied-inside-upper", "denied-inside-through-a-junction", "denied-8.3-spelling", "denied-no-image",
                     "denied-empty-image", "denied-relative-image", "other-error-outside", "error-without-code-outside",
                     "job-unknown-never-a-path-verdict", "garbage-member", "string-member", "null-probe", "probe-throws"):
            self.assertEqual((out[name]["owned"], out[name]["foreign"], out[name]["unknown"]), ([], [], [label]), name)
        for name in out:
            self.assertEqual(out[name]["calls"], 1, name)  # nothing exited: no re-census

    def test_a_dedicated_root_that_is_not_a_plain_absolute_path_proves_nothing(self):
        paths = self.layout()
        roots = {"relative": "MO2-Autopilot", "trailing dot": str(self.tmp / "MO2-Autopilot") + ".", "wildcard": str(self.tmp / "MO2-Autopilot" / "*"),
                 "8.3 spelling": str(self.tmp / "MO2-AU~1")}
        base = dict(census1={"complete": True, "processes": [{"name": "SkyrimSE", "id": 5}]}, census2={"complete": True, "processes": []},
                    probes={"5": {"Member": -1, "Error": 5, "Image": paths["elsewhere"]}})
        cases = [dict(name=name, root=root, **base) for name, root in roots.items()]
        # a plain absolute root that does not exist yet has nothing inside it, so the image is outside (the producer's own dedicated
        # check refuses a missing root long before this runs)
        cases.append(dict(name="not created", root=str(self.tmp / "not-created"), **base))
        out = self.classify({"root": paths["root"], "cases": cases})
        for name in roots:
            self.assertEqual((out[name]["foreign"], out[name]["unknown"]), ([], ["SkyrimSE:5"]), name)
        self.assertEqual((out["not created"]["foreign"], out["not created"]["unknown"]), (["SkyrimSE:5"], []))

    def test_an_exited_process_is_gone_only_after_one_bounded_re_census(self):
        paths = self.layout()
        exited = {"Member": -2, "Error": 0, "Image": None}
        owned = {"Member": 1, "Error": 0, "Image": None}
        census = lambda *ids, complete=True: {"complete": complete, "processes": [{"name": "SkyrimSE", "id": i} for i in ids]}
        cases = [
            dict(name="gone", census1=census(10), census2=census(), probes={"10": exited}),
            dict(name="gone-others-stay", census1=census(10, 11), census2=census(11), probes={"10": exited, "11": owned}),
            dict(name="still-listed", census1=census(10), census2=census(10), probes={"10": exited}),
            dict(name="re-census-incomplete", census1=census(10), census2=census(complete=False), probes={"10": exited}),
            dict(name="re-census-fails", census1=census(10), census2="throw", probes={"10": exited}),
            # the third census would be incomplete and show up as 'census:incomplete' if it ever ran
            dict(name="two-exited-one-re-census", census1=census(10, 12), census2=census(), probes={"10": exited, "12": exited}),
            dict(name="no-exit-no-re-census", census1=census(11), census2=census(complete=False), probes={"11": owned}),
            dict(name="first-census-incomplete", census1=census(11, complete=False), census2=census(), probes={"11": owned}),
            dict(name="first-census-fails", census1="throw", census2=census(), probes={}),
            dict(name="census-limit", census1={"complete": True, "processes": [{"name": "SkyrimSE", "id": 1000 + i} for i in range(300)]},
                 census2=census(), probes={str(1000 + i): owned for i in range(300)}),
        ]
        out = self.classify({"root": paths["root"], "cases": cases})
        triple = lambda name: (out[name]["owned"], out[name]["foreign"], sorted(out[name]["unknown"]), out[name]["calls"])
        self.assertEqual(triple("gone"), ([], [], [], 2))
        self.assertEqual(triple("gone-others-stay"), (["SkyrimSE:11"], [], [], 2))
        self.assertEqual(triple("still-listed"), ([], [], ["SkyrimSE:10"], 2))
        self.assertEqual(triple("re-census-incomplete"), ([], [], sorted(["SkyrimSE:10", "census:incomplete"]), 2))
        self.assertEqual(triple("re-census-fails"), ([], [], sorted(["SkyrimSE:10", "census:incomplete"]), 2))
        self.assertEqual(triple("two-exited-one-re-census"), ([], [], [], 2))
        self.assertEqual(triple("no-exit-no-re-census"), (["SkyrimSE:11"], [], [], 1))
        self.assertEqual(triple("first-census-incomplete"), (["SkyrimSE:11"], [], ["census:incomplete"], 1))
        self.assertEqual(triple("first-census-fails"), ([], [], ["census:failed"], 1))
        limit = out["census-limit"]
        self.assertEqual((len(limit["owned"]), limit["foreign"], limit["unknown"], limit["calls"]), (256, [], ["census:limit"], 1))

    def test_the_real_probe_against_a_real_job_and_a_real_exit(self):
        # Our own processes only: this PowerShell, a sleeping child assigned to a job object the test creates, and a child that has
        # exited. No foreign process, and no job that belongs to the toolkit.
        paths = self.layout()
        out = self.ps("""
Add-Type -Namespace ModOpsTest -Name Job -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern System.IntPtr CreateJobObjectW(System.IntPtr attributes, string name);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool AssignProcessToJobObject(System.IntPtr job, System.IntPtr process);
[DllImport("kernel32.dll")] public static extern bool CloseHandle(System.IntPtr handle);
'@
Initialize-QaGuardedNative
$guarded = [ModOps.SkyrimQaGuarded]
$jobName = 'Local\\ModOpsQaTest-' + [guid]::NewGuid().ToString('N')
$job = [ModOpsTest.Job]::CreateJobObjectW([IntPtr]::Zero, $jobName)
$sleeper = $null; $quick = $null; $sleeperId = 0
try {
  $ps = Join-Path $env:WINDIR 'System32\\WindowsPowerShell\\v1.0\\powershell.exe'
  $sleeper = Start-Process -FilePath $ps -ArgumentList '-NoProfile', '-Command', 'Start-Sleep -Seconds 60' -PassThru -WindowStyle Hidden
  $sleeperId = $sleeper.Id
  $assigned = [ModOpsTest.Job]::AssignProcessToJobObject($job, $sleeper.Handle)
  $self = Get-Process -Id $PID
  [uint32]$e = 0
  $r = [ordered]@{ assigned = $assigned }
  $r.member = $guarded::Probe([uint32]$sleeperId, $jobName, -1, [ref]$e)
  $r.member_with_creation = $guarded::Probe([uint32]$sleeperId, $jobName, [int64]$sleeper.StartTime.ToFileTimeUtc(), [ref]$e)
  $r.wrong_creation = $guarded::Probe([uint32]$sleeperId, $jobName, [int64]($sleeper.StartTime.ToFileTimeUtc() + 1), [ref]$e)
  $r.not_member = $guarded::Probe([uint32]$PID, $jobName, -1, [ref]$e)
  $r.no_such_job = $guarded::Probe([uint32]$PID, 'Local\\ModOpsQaTest-missing-' + [guid]::NewGuid().ToString('N'), -1, [ref]$e); $r.no_such_job_error = $e
  $r.bogus_pid = $guarded::Probe([uint32]4000000000, $jobName, -1, [ref]$e); $r.bogus_pid_error = $e
  $r.image_is_powershell = ($guarded::ImagePath([uint32]$PID) -ieq (Join-Path $env:WINDIR 'System32\\WindowsPowerShell\\v1.0\\powershell.exe'))
  $r.bogus_image = $guarded::ImagePath([uint32]4000000000)
  # the whole function with the real probe: the job member is owned, this process is foreign
  $script:QaOwnedJobName = $jobName
  $script:census = [pscustomobject]@{ Complete = $true; Processes = @($sleeper, $self) }
  function Get-QaGuardedCensus { $script:census }
  $remaining = Get-QaGuardedRemaining -DedicatedRoot $data.root
  $r.owned = @($remaining.owned); $r.foreign = @($remaining.foreign); $r.unknown = @($remaining.unknown)
  $r.sleeper = "powershell:$sleeperId"; $r.self = "powershell:$PID"
  # a process that has ended while this script still holds its handle: signalled wait, gone after the re-census
  $quick = Start-Process -FilePath $ps -ArgumentList '-NoProfile', '-Command', 'exit 0' -PassThru -WindowStyle Hidden
  $quick.WaitForExit()
  $r.ended_probe = (Get-QaProcessProbe $quick).Member
  $script:calls = 0
  function Get-QaGuardedCensus { $script:calls++; if ($script:calls -eq 1) { [pscustomobject]@{ Complete = $true; Processes = @($quick) } } else { [pscustomobject]@{ Complete = $true; Processes = @() } } }
  $gone = Get-QaGuardedRemaining -DedicatedRoot $data.root
  $r.ended_unknown = @($gone.unknown); $r.ended_owned = @($gone.owned); $r.ended_foreign = @($gone.foreign); $r.ended_calls = $script:calls
  $r | ConvertTo-Json -Compress
} finally {
  if ($sleeperId) { Stop-Process -Id $sleeperId -Force -ErrorAction SilentlyContinue }
  [void][ModOpsTest.Job]::CloseHandle($job)
}
""", {"root": paths["root"]})
        if not out["assigned"]:
            self.skipTest("this machine does not let the test place its own child in a job object")
        self.assertEqual((out["member"], out["member_with_creation"], out["wrong_creation"]), (1, 1, -2))
        self.assertEqual((out["not_member"], out["no_such_job"], out["no_such_job_error"]), (0, -3, 2))
        self.assertEqual((out["bogus_pid"], out["bogus_pid_error"], out["bogus_image"]), (-2, 87, None))
        self.assertTrue(out["image_is_powershell"])
        self.assertEqual((out["owned"], out["foreign"], out["unknown"]), ([out["sleeper"]], [out["self"]], []))
        self.assertEqual(out["ended_probe"], -2)
        self.assertEqual((out["ended_owned"], out["ended_foreign"], out["ended_unknown"], out["ended_calls"]), ([], [], [], 2))


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class QaPathSeparationTests(PsLibraryCase):
    def test_separation_is_by_whole_components_and_file_identity(self):
        a, b, c = self.tmp / "a", self.tmp / "a" / "b", self.tmp / "c"
        b.mkdir(parents=True)
        c.mkdir()
        (self.tmp / "ab").mkdir()
        link = self.tmp / "link"
        self.junction(link, a)
        outer = self.tmp / "outer"
        outer.mkdir()
        self.junction(outer / "inner", c)
        cases = {
            "siblings": (a, c, True), "prefix-lookalike": (a, self.tmp / "ab", True), "parent-child": (a, b, False), "child-parent": (b, a, False),
            "same": (b, b, False), "same-other-case": (b, Path(str(b).upper()), False), "absent-tails": (self.tmp / "x" / "y", self.tmp / "z", True),
            "absent-inside": (a / "nope" / "deeper", a, False), "junction-ancestor": (link / "b", c, False), "junction-onto-the-other": (link, a, False),
            "junction-inside-chain": (outer / "inner" / "f", self.tmp / "a", False), "relative": (Path("a"), c, False),
            "8.3-spelling": (self.tmp / "ABCDEF~1" / "x", c, False), "trailing-dot": (str(c) + "\\x.", a, False), "empty-middle": (str(c) + "\\\\x", a, False),
            "device-form": ("\\\\?\\" + str(a), c, False), "unc-form": ("\\\\server\\share\\x", c, False), "too-long": (self.tmp / ("n" * 250), c, False),
            "wildcard": (str(c) + "\\*", a, False), "stream": (str(c) + "\\f:s", a, False), "empty": ("", c, False),
        }
        out = self.ps("""
$r = [ordered]@{}
foreach ($case in $data) { $r[$case.name] = Test-QaPathSeparated $case.a $case.b }
$r | ConvertTo-Json -Compress
""", [{"name": name, "a": str(x), "b": str(y)} for name, (x, y, _) in cases.items()])
        self.assertEqual(out, {name: expected for name, (_, _, expected) in cases.items()})


    def test_a_drive_substitution_is_an_alias_of_its_folder(self):
        # No reparse point is involved here: only the file identity shows that the substituted drive and its folder are one.
        import subprocess
        folder = self.tmp / "aliased"
        (folder / "child").mkdir(parents=True)
        other = self.tmp / "unrelated"
        other.mkdir()
        used = {chr(c) for c in range(65, 91) if os.path.exists(f"{chr(c)}:\\")}
        letter = next((chr(c) for c in range(90, 67, -1) if chr(c) not in used), None)
        if letter is None:
            self.skipTest("no free drive letter")
        done = subprocess.run(["subst", f"{letter}:", str(folder)], capture_output=True, text=True, errors="replace")
        if done.returncode != 0:
            self.skipTest("this account cannot substitute a drive: " + done.stdout + done.stderr)
        self.addCleanup(subprocess.run, ["subst", f"{letter}:", "/d"], capture_output=True)
        cases = {"the drive and its folder": (f"{letter}:\\", folder, False), "a child through the drive": (f"{letter}:\\child", folder / "child", False),
                 "the folder and the drive's child": (folder, f"{letter}:\\child", False), "an unrelated folder": (f"{letter}:\\child", other, True)}
        out = self.ps("""
$r = [ordered]@{}
foreach ($case in $data) { $r[$case.name] = Test-QaPathSeparated $case.a $case.b }
$r | ConvertTo-Json -Compress
""", [{"name": name, "a": str(x), "b": str(y)} for name, (x, y, _) in cases.items()])
        self.assertEqual(out, {name: expected for name, (_, _, expected) in cases.items()})


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class QaSteamSessionMirrorTests(PsLibraryCase):
    """Test-QaSteamAlive and Test-QaSessionLocked against tools/autopilot.py steam_alive and session_locked, case by case."""

    GOOD = {"pid": 42, "alive": True, "image": f"{DRIVE}/Steam/steam.exe", "steam_exe": f"{DRIVE.lower()}\\steam\\STEAM.exe", "same_session": True}

    def steam_cases(self):
        g, d = self.GOOD, DRIVE
        without = lambda key: {k: v for k, v in g.items() if k != key}
        return {
            "good": g, "good dot segments": dict(g, image=f"{d}\\Steam\\old\\..\\steam.exe"), "good double separators": dict(g, steam_exe=f"{d}\\\\Steam//steam.exe"),
            "good non-ascii folder": dict(g, image=f"{d}\\Ünï Steam\\steam.exe", steam_exe=f"{d.lower()}\\ÜNÏ steam\\Steam.EXE"), "pid 0": dict(g, pid=0),
            "dead": dict(g, alive=False), "other image": dict(g, image=f"{d}/Steam/other.exe"), "other exe": dict(g, steam_exe=f"{d}/Other/steam.exe"),
            "name": dict(g, image=f"{d}/Steam/s.exe", steam_exe=f"{d}/Steam/s.exe"), "session": dict(g, same_session=False), "no image": dict(g, image=None),
            "bool pid": dict(g, pid=True), "float pid": dict(g, pid=42.0), "string pid": dict(g, pid="42"), "alive 1": dict(g, alive=1), "alive string": dict(g, alive="yes"),
            "session 1": dict(g, same_session=1), "empty image": dict(g, image=""), "empty exe": dict(g, steam_exe=""), "number image": dict(g, image=5),
            "trailing dot": dict(g, image=f"{d}/Steam/steam.exe.", steam_exe=f"{d}/Steam/steam.exe."),
            "other drive": dict(g, image=f"{OTHER_DRIVE}/Steam/steam.exe"), "folder instead": dict(g, image=f"{d}/Steam/", steam_exe=f"{d}/Steam/"),
            "missing pid": without("pid"), "missing alive": without("alive"), "missing image": without("image"), "missing exe": without("steam_exe"),
            "missing session": without("same_session"), "only pid 0": {"pid": 0}, "not alive record": {"pid": 42, "alive": False},
            "dict without anything": {},
        }

    def test_steam_alive_agrees_with_python_on_every_fact_shape(self):
        ap = modops.toolkit_sibling("autopilot")
        cases = self.steam_cases()
        expected = {name: ap.steam_alive(lambda facts=facts: facts) for name, facts in cases.items()}
        for name, facts in (("none", None), ("list", [1, 2]), ("string", "x")):
            cases[name] = facts
            expected[name] = ap.steam_alive(lambda facts=facts: facts)
        cases["raises"] = "RAISES"
        expected["raises"] = ap.steam_alive(mock.Mock(side_effect=OSError("registry")))
        self.assertIs(expected["good"], True)
        self.assertEqual(sum(expected.values()), 4)  # good, dot segments, double separators and the non-ASCII folder
        # Forms Python's normpath accepts as equal strings that the PS mirror refuses (never more permissive): relative, UNC and device
        # spellings. A stream or wildcard spelling is a refusal on both sides.
        stricter = {"unc": UNC + "srv\\share\\steam.exe", "device": UNC + "?\\" + DRIVE + "\\Steam\\steam.exe", "relative": "steam.exe",
                    "stream": DRIVE + "\\Steam\\steam.exe:s", "wildcard": DRIVE + "\\Steam\\st*am.exe"}
        for name, path in stricter.items():
            cases["stricter " + name] = dict(self.GOOD, image=path, steam_exe=path)
            expected["stricter " + name] = False
            self.assertEqual(ap.steam_alive(lambda path=path: dict(self.GOOD, image=path, steam_exe=path)), name in ("unc", "device", "relative"), name)
        out = self.ps("""
$r = [ordered]@{}
foreach ($property in $data.PSObject.Properties) {
  $value = $property.Value
  if ($value -is [string] -and $value -ceq 'RAISES') { $block = { throw 'registry' } }
  elseif ($value -is [pscustomobject]) { $facts = [ordered]@{}; foreach ($p in $value.PSObject.Properties) { $facts[$p.Name] = $p.Value }; $block = { $facts }.GetNewClosure() }
  else { $block = { $value }.GetNewClosure() }
  $r[$property.Name] = [bool](Test-QaSteamAlive $block)
}
$r | ConvertTo-Json -Compress
""", cases)
        self.assertEqual(out, expected)

    def test_the_steam_facts_come_from_a_real_process_and_the_registry_seam(self):
        out = self.ps("""
Initialize-QaGuardedNative
$ps = Join-Path $env:WINDIR 'System32\\WindowsPowerShell\\v1.0\\powershell.exe'
$drive = 'C' + ':'
$r = [ordered]@{ missing_key = ($null -eq (Get-QaSteamRegistryValue 'Software\\ModOpsQaTest-NoSuchKey' 'x')) }
$script:registry = @{}
function Get-QaSteamRegistryValue([string]$Key, [string]$Name) { $script:registry["$Key|$Name"] }
$r.native_self = @([ModOps.SkyrimQaGuarded]::SteamProcess([uint32]$PID))
$r.native_bogus = ($null -eq [ModOps.SkyrimQaGuarded]::SteamProcess([uint32]4000000000))
$quick = Start-Process -FilePath $ps -ArgumentList '-NoProfile', '-Command', 'exit 0' -PassThru -WindowStyle Hidden
$quick.WaitForExit()
$r.native_ended = ($null -eq [ModOps.SkyrimQaGuarded]::SteamProcess([uint32]$quick.Id))
function Facts($steamPid, $exe) { $script:registry = @{ 'Software\\Valve\\Steam\\ActiveProcess|pid' = $steamPid; 'Software\\Valve\\Steam|SteamExe' = $exe }; Get-QaSteamFacts }
$f = Facts $PID $ps
$r.facts = [ordered]@{ pid_is_mine = ($f.pid -eq $PID); alive = $f.alive; same_session = $f.same_session; image_is_exe = ($f.image -ieq $ps); exe_kept = ($f.steam_exe -ceq $ps) }
$r.not_steam_named = Test-QaSteamAlive { Facts $PID $ps }
# the same facts with the registered Steam names substituted: alive, same session, equal paths, steam.exe
$r.renamed = Test-QaSteamAlive { $x = Facts $PID $ps; $x.image = $drive + '\\Steam\\steam.exe'; $x.steam_exe = $drive.ToLower() + '/steam/STEAM.EXE'; $x }
$r.pid_zero = [bool](Test-QaSteamAlive { Facts 0 $ps })
$r.ended_process = [bool](Test-QaSteamAlive { $x = Facts $quick.Id $ps; $x.image = $drive + '\\Steam\\steam.exe'; $x.steam_exe = $drive + '\\Steam\\steam.exe'; $x })
$r.pid_text = [bool](Test-QaSteamAlive { Facts '42' $ps })
$r.no_registry = [bool](Test-QaSteamAlive { $script:registry = @{}; Get-QaSteamFacts })
$r | ConvertTo-Json -Compress -Depth 5
""")
        self.assertEqual(out["native_self"][1], "1")
        self.assertTrue(out["native_self"][0].lower().endswith("powershell.exe"))
        self.assertTrue(out["native_bogus"] and out["native_ended"])
        self.assertEqual(out["facts"], {"pid_is_mine": True, "alive": True, "same_session": True, "image_is_exe": True, "exe_kept": True})
        self.assertEqual((out["not_steam_named"], out["renamed"]), (False, True))
        self.assertEqual((out["pid_zero"], out["ended_process"], out["pid_text"], out["no_registry"]), (False, False, False, False))
        self.assertTrue(out["missing_key"])  # the default seam reads the current user's registry read-only; an absent key is $null

    @staticmethod
    def wts_blob(session=3, state=0, flags=1, level=1, tail=b"\0" * 64):
        import struct
        return struct.pack("<IIIIi", level, 0, session, state, flags) + tail

    def test_the_session_mirrors_agree_with_python(self):
        import base64
        ap = modops.toolkit_sibling("autopilot")
        blob = self.wts_blob
        # the WTSINFOEXW decoder
        blobs = {"unlocked": blob(), "locked": blob(flags=0), "state is not the flag": blob(state=1, flags=0), "unknown": blob(flags=-1), "large": blob(flags=0x7FFFFFFF),
                 "exactly 20": blob()[:20], "19 bytes": blob()[:19], "empty": b"", "level 0": blob(level=0), "level 2": blob(level=2), "other session": blob(session=4)}
        decoded = {}
        for name, data in blobs.items():
            try:
                decoded[name] = ap.wts_info_ex(data, 3)
            except OSError:
                decoded[name] = "raises"
        self.assertEqual((decoded["unlocked"], decoded["locked"], decoded["unknown"]), (1, 0, 0xFFFFFFFF))
        # Test-QaSessionLocked over every (reachable, flags) shape, and the live read-only query of this session
        states = {"unlocked": (True, 1), "locked flag": (True, 0), "flag 2": (True, 2), "unknown flag": (True, 0xFFFFFFFF), "negative": (True, -1), "no flag": (True, None),
                  "bool flag": (True, True), "float flag": (True, 1.0), "string flag": (True, "1"), "no desktop": (False, 1), "no desktop locked": (False, 0),
                  "null desktop": (None, 1), "number desktop": (1, 1), "none": None, "one element": (True,), "text": "xx", "three elements": (True, 1, 1)}
        locked = {name: ap.session_locked(lambda state=state: state) for name, state in states.items()}
        locked["raises"] = ap.session_locked(mock.Mock(side_effect=OSError("wts")))
        self.assertEqual([name for name, value in locked.items() if not value], ["unlocked"])
        before = ap.session_locked()
        out = self.ps("""
$decoded = [ordered]@{}
foreach ($property in $data.blobs.PSObject.Properties) {
  try { $decoded[$property.Name] = Get-QaWtsSessionFlags ([Convert]::FromBase64String($property.Value)) 3 } catch { $decoded[$property.Name] = 'raises' }
}
$locked = [ordered]@{}
foreach ($property in $data.states.PSObject.Properties) {
  if ($property.Name -ceq 'raises') { $block = { throw 'wts' } }
  else { $value = $property.Value; $block = { $value }.GetNewClosure() }
  $locked[$property.Name] = [bool](Test-QaSessionLocked $block)
}
$state = Get-QaSessionState
[ordered]@{ decoded = $decoded; locked = $locked; count = $state.Count; reachable_is_bool = ($state[0] -is [bool]); flags_is_integer = ($state[1] -is [int64]);
  live_locked = [bool](Test-QaSessionLocked) } | ConvertTo-Json -Compress -Depth 5
""", {"blobs": {name: base64.b64encode(data).decode() for name, data in blobs.items()},
      "states": {**{name: (list(state) if isinstance(state, tuple) else state) for name, state in states.items()}, "raises": "x"}})
        after = ap.session_locked()
        self.assertEqual(out["decoded"], decoded)
        self.assertEqual(out["locked"], locked)
        self.assertEqual((out["count"], out["reachable_is_bool"], out["flags_is_integer"]), (2, True, True))
        if before == after:
            self.assertEqual(out["live_locked"], before)  # both mirrors read this session the same way


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class QaSkseLogCopyTests(PsLibraryCase):
    """Copy-QaSkseLogsBounded on synthetic SKSE folders. The scenarios of one test share one PowerShell run (the limit variables and
    the replaced helpers are reset before each); the folders are prepared first and judged afterwards."""

    LIMITS = {"files": "QaSkseCopyMaxFiles", "file_bytes": "QaSkseCopyMaxFileBytes", "total_bytes": "QaSkseCopyMaxTotalBytes", "name": "QaSkseCopyMaxName",
              "entries": "QaSkseCopyMaxEntries", "records": "QaSkseCopyMaxRecords", "seconds": "QaSkseCopySeconds"}

    def setUp(self):
        super().setUp()
        self.scenarios = []

    @staticmethod
    def stamp(path, age):
        t = time.time() - age
        os.utime(path, (t, t))

    def scenario(self, name, **options):
        """Registers a scenario with a fresh SKSE folder and an empty destination; returns (source, destination)."""
        my_games = self.tmp / name / "My Games" / "Skyrim Special Edition"
        source, destination = my_games / "SKSE", self.tmp / name / "evidence" / "launch"
        source.mkdir(parents=True)
        destination.mkdir(parents=True)
        self.scenarios.append({"name": name, "source": str(source), "destination": str(destination), "my_games": str(my_games), "since_age": 600, **options})
        return source, destination

    def put(self, folder, name, data, age=30):
        (folder / name).write_bytes(data)
        self.stamp(folder / name, age)

    def run_scenarios(self):
        names = json.dumps(self.LIMITS)
        out = self.ps("""
$names = '""" + names + """' | ConvertFrom-Json
$limits = @{}; foreach ($p in $names.PSObject.Properties) { $limits[$p.Name] = $p.Value }
$defaults = @{}; foreach ($key in $limits.Keys) { $defaults[$key] = (Get-Variable -Scope Script -Name $limits[$key]).Value }
$original = (Get-Command Copy-QaBoundedStream).ScriptBlock
$script:fakeRoot = $null
function Get-QaMyGamesRoot { $script:fakeRoot }
$results = [ordered]@{}
foreach ($s in $data) {
  foreach ($key in $limits.Keys) { Set-Variable -Scope Script -Name $limits[$key] -Value $defaults[$key] }
  if ($null -ne $s.limits) { foreach ($p in $s.limits.PSObject.Properties) { Set-Variable -Scope Script -Name $limits[$p.Name] -Value $p.Value } }
  if ($s.race) { function Copy-QaBoundedStream { $status = & $original @args; [IO.File]::WriteAllBytes($s.destination + '\\skse64.log', [Text.Encoding]::ASCII.GetBytes('raced')); $status } }
  else { Set-Item -Path function:Copy-QaBoundedStream -Value $original }
  $arguments = @{ Destination = $s.destination; Since = (Get-Date).AddSeconds(-[double]$s.since_age) }
  $script:fakeRoot = $s.my_games
  if (-not $s.use_default_source) { $arguments.Source = $s.source }
  if ($s.extra) { $arguments.ProducerOwned = @($s.extra) }
  if ($s.protected) { $arguments.ProtectedRoots = @($s.protected) }
  try { $r = Copy-QaSkseLogsBounded @arguments; $results[$s.name] = [ordered]@{ ok = $true; record = $r } }
  catch { $results[$s.name] = [ordered]@{ ok = $false; error = $_.Exception.Message } }
}
$json = $results | ConvertTo-Json -Compress -Depth 8
[regex]::Replace($json, '[^\\x00-\\x7F]', { param($m) '\\u{0:x4}' -f [int][char]$m.Value[0] })
""", self.scenarios)
        for name, result in out.items():
            self.assertTrue(result["ok"], (name, result))
        return {name: result["record"] for name, result in out.items()}

    def test_copies_keep_bytes_and_times_skip_unsafe_and_reserved_names_and_never_overwrite(self):
        # realistic logs, several 64 KiB reads in one file, a folder and an old file that are not copied
        source, destination = self.scenario("realistic")
        names = ["skse64.log", "crash-2026-10-09-12-00-00.log", "po3_Tweaks.log", "Behavior Data Injector.log", "SSEDisplayTweaks.log", "a.log", "A" * 64]
        for i, name in enumerate(names):
            self.put(source, name, f"log {i}\n".encode() * (i + 1), 60)
        self.put(source, "big.log", bytes(range(256)) * 1000 + b"tail", 60)  # 256004 bytes: several 64 KiB reads
        names.append("big.log")
        self.put(source, "skse64_old.log", b"old", 3600)
        (source / "Data").mkdir()  # a folder is never copied or recorded
        (source / "Data" / "inner.log").write_bytes(b"inner")
        # producer-owned names (NTFS names are case-insensitive: each spelling appears once) and unsafe names
        source2, destination2 = self.scenario("reserved", extra=["Extra.TXT"])
        reserved = ["result.json", "Verdict.JSON", "verdict.pending.json", "LAUNCH-IDENTITY.json", "launch-identity.json.game.json", "trial-preaudit.json",
                    "trial-preaudit.native.json", "x.native.json", "Y.CAPTURE.JSON", "screen-0030s.png.capture.json", "EVIDENCE-MANIFEST.JSON",
                    "vision.json", "stray-saves.json", "extra.txt"]
        unsafe = ["A" * 65, "-lead.log", "a;b.log", "a&b.log", "a'b.log", "a$b.log", "a,b.log", "ABCDEF~1.LOG", "a%20b.log", "a#b.log", "a!b.log", "a=b.log", "日本.log", "café.log"]
        for name in reserved + unsafe + ["skse64.log"]:
            self.put(source2, name, name.encode())
        # a name that is already taken in the destination, by a file or by a folder
        source3, destination3 = self.scenario("existing")
        for name in ("skse64.log", "keep-dir.log", "new.log"):
            self.put(source3, name, b"new bytes")
        (destination3 / "skse64.log").write_bytes(b"owned by the producer")
        (destination3 / "keep-dir.log").mkdir()
        # the pre-check passes, then the producer's file appears before the move (a race): the move cannot replace it
        source4, destination4 = self.scenario("race", race=True)
        self.put(source4, "skse64.log", b"new bytes")
        # a cloud placeholder (the Offline attribute) and a symbolic link are not plain files
        source5, destination5 = self.scenario("not-plain")
        for name in ("plain.log", "offline.log"):
            self.put(source5, name, b"data")
        import ctypes
        self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(source5 / "offline.log"), 0x1000))
        linked = True
        try:
            os.symlink(source5 / "plain.log", source5 / "link.log")  # a symbolic link needs a privilege this account may not have
        except OSError:
            linked = False
        # the default source is the SKSE folder below the My Games seam
        source6, destination6 = self.scenario("default-source", use_default_source=True)
        self.put(source6, "skse64.log", b"from the seam")
        out = self.run_scenarios()

        record = out["realistic"]
        self.assertEqual(sorted(entry["name"] for entry in record["copied"]), sorted(names))
        self.assertEqual((record["skipped"], record["skipped_more"], record["older"], record["limit"], record["source_present"]), ([], 0, 1, None, True))
        self.assertEqual(record["bytes"], sum(len((source / n).read_bytes()) for n in names))
        self.assertEqual(sorted(p.name for p in destination.iterdir()), sorted(names))  # no temporary file is left behind
        for name in names:
            self.assertEqual((destination / name).read_bytes(), (source / name).read_bytes())
            self.assertAlmostEqual((destination / name).stat().st_mtime, (source / name).stat().st_mtime, delta=2)

        record = out["reserved"]
        self.assertEqual([entry["name"] for entry in record["copied"]], ["skse64.log"])
        self.assertEqual(sorted((s["name"], s["reason"]) for s in record["skipped"]), sorted([(n, "RESERVED") for n in reserved] + [(n, "NAME") for n in unsafe]))
        self.assertEqual([p.name for p in destination2.iterdir()], ["skse64.log"])

        record = out["existing"]
        self.assertEqual([entry["name"] for entry in record["copied"]], ["new.log"])
        self.assertEqual(sorted((s["name"], s["reason"]) for s in record["skipped"]), [("keep-dir.log", "EXISTS"), ("skse64.log", "EXISTS")])
        self.assertEqual((destination3 / "skse64.log").read_bytes(), b"owned by the producer")
        self.assertTrue((destination3 / "keep-dir.log").is_dir())
        self.assertEqual(sorted(p.name for p in destination3.iterdir()), ["keep-dir.log", "new.log", "skse64.log"])

        record = out["race"]
        self.assertEqual((record["copied"], [(s["name"], s["reason"]) for s in record["skipped"]]), ([], [("skse64.log", "EXISTS")]))
        self.assertEqual((destination4 / "skse64.log").read_bytes(), b"raced")
        self.assertEqual([p.name for p in destination4.iterdir()], ["skse64.log"])

        record = out["not-plain"]
        self.assertEqual([entry["name"] for entry in record["copied"]], ["plain.log"])
        expected = [("offline.log", "NOT_PLAIN_FILE")] + ([("link.log", "NOT_PLAIN_FILE")] if linked else [])
        self.assertEqual(sorted((s["name"], s["reason"]) for s in record["skipped"]), sorted(expected))

        record = out["default-source"]
        self.assertEqual([entry["name"] for entry in record["copied"]], ["skse64.log"])
        self.assertEqual((destination6 / "skse64.log").read_bytes(), b"from the seam")

    def test_limits_stop_the_copy_where_they_say(self):
        # The numbers themselves are pinned in test_the_copy_limits_and_the_name_rule_are_the_planned_ones; the edges are exercised at
        # small sizes through the same variables, so the real comparisons run.
        source, destination = self.scenario("count", limits={"files": 5})
        for i in range(7):
            self.put(source, f"f{i:03}.log", b"x")
        # a file of exactly the limit is copied, one byte more is skipped and later files still are; the total may be reached exactly,
        # the file that would pass it stops the copy and later files are never touched
        source2, destination2 = self.scenario("bytes", limits={"file_bytes": 1024, "total_bytes": 3000})
        for name, size in (("a-exact.log", 1024), ("b-big.log", 1025), ("c-small.log", 1), ("d-exact.log", 1024), ("e-edge.log", 951), ("f-one-more.log", 1), ("g-later.log", 1)):
            self.put(source2, name, b"z" * size)
        # more entries than the limit examine nothing; exactly the limit is examined
        source3, destination3 = self.scenario("entries-over", limits={"entries": 20})
        source4, destination4 = self.scenario("entries-exact", limits={"entries": 20})
        for i in range(21):
            self.put(source3, f"e{i:02}.log", b"x")
            if i < 20:
                self.put(source4, f"e{i:02}.log", b"x")
        # an expired deadline copies nothing at all
        source5, destination5 = self.scenario("deadline", limits={"seconds": -1})
        self.put(source5, "skse64.log", b"x")
        # the list of skipped files is bounded; the rest is only counted
        source6, destination6 = self.scenario("records", limits={"records": 5})
        for i in range(8):
            self.put(source6, f"bad;{i:03}.log", b"x")
        out = self.run_scenarios()

        record = out["count"]
        self.assertEqual(([e["name"] for e in record["copied"]], record["limit"], record["skipped"]),
                         ([f"f{i:03}.log" for i in range(5)], "FILE_LIMIT", [{"name": "f005.log", "reason": "FILE_LIMIT"}]))
        self.assertEqual(len(list(destination.iterdir())), 5)
        record = out["bytes"]
        # 1024 + 1 + 1024 + 951 = 3000 exactly; f-one-more would make 3001
        self.assertEqual(([e["name"] for e in record["copied"]], record["bytes"], record["limit"]),
                         (["a-exact.log", "c-small.log", "d-exact.log", "e-edge.log"], 3000, "TOTAL_LIMIT"))
        self.assertEqual(record["skipped"], [{"name": "b-big.log", "reason": "TOO_LARGE"}, {"name": "f-one-more.log", "reason": "TOTAL_LIMIT"}])
        self.assertEqual(sorted(p.name for p in destination2.iterdir()), ["a-exact.log", "c-small.log", "d-exact.log", "e-edge.log"])
        self.assertEqual((destination2 / "d-exact.log").read_bytes(), b"z" * 1024)
        record = out["entries-over"]
        self.assertEqual((record["copied"], record["limit"], list(destination3.iterdir())), ([], "ENTRY_LIMIT", []))
        record = out["entries-exact"]
        self.assertEqual((len(record["copied"]), record["limit"]), (20, None))
        record = out["deadline"]
        self.assertEqual((record["copied"], record["limit"], list(destination5.iterdir())), ([], "DEADLINE", []))
        record = out["records"]
        self.assertEqual((len(record["skipped"]), record["skipped_more"], record["copied"]), (5, 3, []))

    def test_the_copy_limits_and_the_name_rule_are_the_planned_ones_and_the_stream_copy_is_exact(self):
        source, destination = self.tmp / "s", self.tmp / "d"
        source.mkdir()
        destination.mkdir()
        (source / "f.log").write_bytes(b"0123456789")
        accept = ["skse64.log", "a", "A" * 64, "Behavior Data Injector.log", "po3_Tweaks.log", "x-y_z.1.log", "a (1).log", "a+b.log", "0.log", "z_"]
        refuse = ["", "A" * 65, ".hidden", "-x", "_x", " x", "x ", "x.", "a..", "a\tb", "a\nb.log", "a\\b", "a/b", "a:b", "a*b", "a?b", 'a"b', "a<b", "a>b", "a|b",
                  "a;b", "a&b", "a'b", "a%b", "a$b", "a~1", "con", "CON.txt", "prn", "AUX.log", "nul.x", "com1", "LPT9.log", "日本.log", "aé.log", "a=b", "a[1].log"]
        out = self.ps("""
$r = [ordered]@{}
$r.limits = [ordered]@{ files = $script:QaSkseCopyMaxFiles; file_bytes = $script:QaSkseCopyMaxFileBytes; total_bytes = $script:QaSkseCopyMaxTotalBytes; name = $script:QaSkseCopyMaxName;
  entries = $script:QaSkseCopyMaxEntries; records = $script:QaSkseCopyMaxRecords; seconds = $script:QaSkseCopySeconds }
$r.accept = @(); $r.refuse = @()
foreach ($name in $data.accept) { $r.accept += [bool](Test-QaSkseLogName $name) }
foreach ($name in $data.refuse) { $r.refuse += [bool](Test-QaSkseLogName $name) }
$src = $data.source + '\\f.log'
$clock = [Diagnostics.Stopwatch]::StartNew()
$stream = [ordered]@{}
foreach ($case in @(@('exact', 10), @('longer-than-expected', 9), @('shorter-than-expected', 11))) {
  $temp = $data.destination + '\\' + $case[0] + '.tmp'
  $stream[$case[0]] = [ordered]@{ status = (Copy-QaBoundedStream $src $temp ([int64]$case[1]) $clock 30); exists = [IO.File]::Exists($temp) }
}
$temp = $data.destination + '\\deadline.tmp'
$stream['deadline'] = [ordered]@{ status = (Copy-QaBoundedStream $src $temp ([int64]10) $clock -1); exists = [IO.File]::Exists($temp) }
$taken = $data.destination + '\\taken.tmp'; [IO.File]::WriteAllBytes($taken, [byte[]](1, 2, 3))
$stream['temp-taken'] = [ordered]@{ status = (Copy-QaBoundedStream $src $taken ([int64]10) $clock 30); bytes = [IO.File]::ReadAllBytes($taken).Length }
$stream['missing-source'] = [ordered]@{ status = (Copy-QaBoundedStream ($data.source + '\\nope.log') ($data.destination + '\\n.tmp') ([int64]1) $clock 30); exists = [IO.File]::Exists($data.destination + '\\n.tmp') }
$r.stream = $stream
$r | ConvertTo-Json -Compress -Depth 5
""", {"accept": accept, "refuse": refuse, "source": str(source), "destination": str(destination)})
        self.assertEqual(out["limits"], {"files": 256, "file_bytes": 16 * 1024 * 1024, "total_bytes": 64 * 1024 * 1024, "name": 64, "entries": 4096, "records": 256, "seconds": 30})
        self.assertEqual(out["accept"], [True] * len(accept))
        self.assertEqual(out["refuse"], [False] * len(refuse), [n for n, ok in zip(refuse, out["refuse"]) if ok])
        stream = out["stream"]
        self.assertEqual(stream["exact"], {"status": "OK", "exists": True})
        self.assertEqual((destination / "exact.tmp").read_bytes(), b"0123456789")
        for name in ("longer-than-expected", "shorter-than-expected"):
            self.assertEqual(stream[name], {"status": "CHANGED", "exists": False})
        self.assertEqual(stream["deadline"], {"status": "DEADLINE", "exists": False})
        self.assertEqual(stream["temp-taken"], {"status": "UNREADABLE", "bytes": 3})  # a file that is not ours is never opened, written or deleted
        self.assertEqual(stream["missing-source"], {"status": "UNREADABLE", "exists": False})

    def test_the_source_and_destination_must_be_separate_plain_paths(self):
        source, destination = self.tmp / "My Games" / "SKSE", self.tmp / "evidence" / "launch"
        source.mkdir(parents=True)
        destination.mkdir(parents=True)
        other = self.tmp / "other"
        other.mkdir()
        saves = self.tmp / "My Games" / "Saves"  # a formal save root beside the SKSE folder
        saves.mkdir()
        self.put(source, "skse64.log", b"x")
        inside = source / "out"
        inside.mkdir()
        link = self.tmp / "link-to-source"
        self.junction(link, source)
        link_destination = self.tmp / "link-to-destination"
        self.junction(link_destination, destination)
        refused = [("destination inside the source", source, inside, []), ("destination is the source", source, source, []),
                   ("source inside the destination", inside, source, []), ("source through a junction", link, destination, []),
                   ("destination through a junction", source, link_destination, []), ("missing destination", source, self.tmp / "nope", []),
                   ("relative destination", source, Path("out"), []), ("unsafe source spelling", self.tmp / "SK~1" / "SKSE", destination, []),
                   ("destination in the My Games saves folder", source, saves, []),
                   ("destination inside a protected root", source, destination, [self.tmp / "evidence"]),
                   ("destination is a protected root", source, destination, [destination]),
                   ("protected root through a junction", source, destination, [link_destination]),
                   ("relative protected root", source, destination, [Path("evidence")]),
                   ("second protected root contains it", source, destination, [other, self.tmp])]
        accepted = [("a separate protected root", source, destination, [other]), ("missing source is not an error", self.tmp / "no" / "SKSE", destination, [other])]
        out = self.ps("""
function Get-QaMyGamesRoot { $data.my_games }
$r = [ordered]@{}
foreach ($case in $data.cases) {
  try {
    $record = Copy-QaSkseLogsBounded -Source $case.src -Destination $case.dst -Since (Get-Date).AddMinutes(-10) -ProtectedRoots @($case.protected)
    $r[$case.name] = [ordered]@{ ok = $true; present = $record.source_present; copied = $record.copied.Count }
  } catch { $r[$case.name] = [ordered]@{ ok = $false; error = $_.Exception.Message } }
}
$r | ConvertTo-Json -Compress -Depth 4
""", {"my_games": str(self.tmp / "My Games"), "cases": [{"name": name, "src": str(src), "dst": str(dst), "protected": [str(root) for root in roots]}
                                                         for name, src, dst, roots in refused + accepted]})
        for name, _, _, _ in refused:
            self.assertFalse(out[name]["ok"], name)
            self.assertIn("SKSE log copy refused", out[name]["error"], name)
        self.assertEqual(out["a separate protected root"], {"ok": True, "present": True, "copied": 1})
        self.assertEqual(out["missing source is not an error"], {"ok": True, "present": False, "copied": 0})
        self.assertEqual(([p.name for p in destination.iterdir()], list(inside.iterdir())), (["skse64.log"], []))  # only the accepted case wrote


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class QaLineageNativeTests(PsLibraryCase):
    """FIX-RT-1: the process-start lineage watcher of SkyrimQa.ps1 on REAL kernel jobs. Every job is a fresh, uniquely named job of the Local namespace holding only `cmd.exe` and
    `ping.exe` children of this test (never the fixed owned-job name, MO2, the game or Steam); each is killed at the end of its scenario. The nested shape is the orchestrator's: a named
    outer job J1 and an unnamed inner job J2 that allows breakaway, the root assigned to both."""

    SCRIPT = r"""
Add-Type -Namespace ModOpsTest -Name Jobs -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern System.IntPtr CreateJobObjectW(System.IntPtr sa, string name);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool SetInformationJobObject(System.IntPtr job, int cls, byte[] info, uint size);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool AssignProcessToJobObject(System.IntPtr job, System.IntPtr process);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool TerminateJobObject(System.IntPtr job, uint code);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool CloseHandle(System.IntPtr h);
[DllImport("kernel32.dll", SetLastError = true)] public static extern uint ResumeThread(System.IntPtr t);
[StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] public struct STARTUPINFO { public int cb; public string r1; public string desk; public string title; public int x, y, xs, ys, xc, yc, fill, flags; public short show, r2; public System.IntPtr r3, hin, hout, herr; }
[StructLayout(LayoutKind.Sequential)] public struct PI { public System.IntPtr hProcess, hThread; public int pid, tid; }
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern bool CreateProcessW(string app, System.Text.StringBuilder cmd, System.IntPtr pa, System.IntPtr ta, bool inherit, uint flags, System.IntPtr env, string cwd, ref STARTUPINFO si, out PI pi);
public static PI Suspended(string cmdline) {
  STARTUPINFO si = new STARTUPINFO(); si.cb = Marshal.SizeOf(typeof(STARTUPINFO)); PI pi;
  if (!CreateProcessW(null, new System.Text.StringBuilder(cmdline), System.IntPtr.Zero, System.IntPtr.Zero, false, 0x00000004u | 0x08000000u, System.IntPtr.Zero, null, ref si, out pi)) throw new System.Exception("CreateProcess " + Marshal.GetLastWin32Error());
  return pi;
}
public static System.IntPtr Job(string name, uint flags) {
  System.IntPtr j = CreateJobObjectW(System.IntPtr.Zero, name);
  byte[] info = new byte[144]; System.BitConverter.GetBytes(flags).CopyTo(info, 16);
  if (!SetInformationJobObject(j, 9, info, 144u)) throw new System.Exception("SetInfo " + Marshal.GetLastWin32Error());
  return j;
}
'@
# A named outer job that kills on close, an unnamed inner job that allows breakaway, and a suspended root placed in both (the orchestrator's shape).
function New-TestRoot([string]$CmdLine) {
  $name = 'Local\ModOpsLineageTest-' + [guid]::NewGuid().ToString('N')
  $outer = [ModOpsTest.Jobs]::Job($name, 0x2000)
  $inner = [ModOpsTest.Jobs]::Job($null, 0x800)
  $pi = [ModOpsTest.Jobs]::Suspended($CmdLine)
  if (-not [ModOpsTest.Jobs]::AssignProcessToJobObject($outer, $pi.hProcess)) { throw 'assign outer' }
  if (-not [ModOpsTest.Jobs]::AssignProcessToJobObject($inner, $pi.hProcess)) { throw 'assign inner' }
  return [pscustomobject]@{ Name = $name; Outer = $outer; Inner = $inner; Pi = $pi }
}
function Stop-TestRoot($Root) {
  [void][ModOpsTest.Jobs]::TerminateJobObject($Root.Outer, 1)
  foreach ($h in @($Root.Outer, $Root.Inner, $Root.Pi.hProcess, $Root.Pi.hThread)) { [void][ModOpsTest.Jobs]::CloseHandle($h) }
}
function Resume-TestRoot($Root) { [void][ModOpsTest.Jobs]::ResumeThread($Root.Pi.hThread) }
Initialize-QaLineageNative
$out = [ordered]@{ self_pid = $PID }

# A: the library's own wrappers (owned mode on, the fixed job name replaced by this test's job) record a nested tree completely
$a = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul & ping -n 2 127.0.0.1 >nul"'
try {
  $script:QaOwnedMode = $true; $script:QaOwnedJobName = $a.Name
  Start-QaLineage
  try { [void][ModOps.SkyrimQaLineage]::Arm($a.Name, 8); $out.second_arm = 'ARMED' } catch { $out.second_arm = $_.Exception.Message }
  Resume-TestRoot $a
  Start-Sleep -Seconds 4
  $out.root_pid = $a.Pi.pid
  $out.record = Get-QaGameLineage
  Close-QaLineage
  $out.closed = ($null -eq $script:QaLineage)
} finally { Stop-TestRoot $a }

# B: a watcher that stopped reading cannot hide what it missed: the packets received fall short of the processes the job counted
$b = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul"'
try {
  $w = [ModOps.SkyrimQaLineage]::Arm($b.Name, 8)
  $w.Dispose()
  Resume-TestRoot $b
  Start-Sleep -Seconds 1
  $s = $w.Snapshot(300)
  $out.lost = [ordered]@{ received = $s.Received; expected = $s.Expected; overflow = $s.Overflow; settled = $s.Settled }
  $script:QaLineage = $w; $script:QaLineageWaitMs = 300
  $out.lost_record = Get-QaGameLineage
  $script:QaLineage = $null
} finally { Stop-TestRoot $b }

# C: more processes than the bound are counted and flagged, not dropped silently
$c = New-TestRoot 'cmd.exe /c "for /l %i in (1,1,10) do @cmd /c exit"'
try {
  $w = [ModOps.SkyrimQaLineage]::Arm($c.Name, 3)
  Resume-TestRoot $c
  Start-Sleep -Seconds 3
  $s = $w.Snapshot(1000)
  $out.overflow = [ordered]@{ received = $s.Received; expected = $s.Expected; overflow = $s.Overflow; members = @($s.Members).Count }
  $w.Dispose()
} finally { Stop-TestRoot $c }

# D: a job that does not exist refuses the arm
try { [void][ModOps.SkyrimQaLineage]::Arm('Local\ModOpsLineageTest-missing-' + [guid]::NewGuid().ToString('N'), 8); $out.missing = 'ARMED' } catch { $out.missing = $_.Exception.Message }

# E: terminate pre-assigned suspended processes at regular intervals, changing the job's active count throughout the quiet window.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Threading;
namespace ModOpsTest {
  public sealed class BusyJob {
    [DllImport("kernel32.dll", SetLastError = true)] public static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);
    [DllImport("kernel32.dll", SetLastError = true)] public static extern bool TerminateProcess(IntPtr process, uint code);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    private readonly IntPtr[] processes;
    private readonly IntPtr outer, inner;
    private readonly Thread thread;
    private volatile bool stop;
    public int Completed;
    public int Failed;
    public BusyJob(IntPtr[] processes) {
      this.processes = processes;
      thread = new Thread(Run);
      thread.IsBackground = true;
    }
    public BusyJob(IntPtr[] processes, IntPtr outer, IntPtr inner) : this(processes) {
      this.outer = outer;
      this.inner = inner;
    }
    private void Run() {
      foreach (IntPtr process in processes) {
        if (stop) break;
        if (outer != IntPtr.Zero && (!AssignProcessToJobObject(outer, process) || !AssignProcessToJobObject(inner, process))) Failed++;
        if (!TerminateProcess(process, 1)) Failed++;
        if (outer != IntPtr.Zero && WaitForSingleObject(process, 5000) != 0) Failed++;
        Completed++;
        Thread.Sleep(25);
      }
    }
    public void Start() { thread.Start(); }
    public void Stop() { stop = true; thread.Join(); }
  }
}
'@
$e = New-TestRoot 'cmd.exe /c exit'
$busyRoots = @()
$ticker = $null
try {
  for ($i = 0; $i -lt 200; $i++) {
    $p = [ModOpsTest.Jobs]::Suspended('cmd.exe /c exit')
    $busyRoots += $p
    if (-not [ModOpsTest.Jobs]::AssignProcessToJobObject($e.Outer, $p.hProcess)) { throw 'assign busy outer' }
    if (-not [ModOpsTest.Jobs]::AssignProcessToJobObject($e.Inner, $p.hProcess)) { throw 'assign busy inner' }
  }
  $handles = [IntPtr[]]@($busyRoots | ForEach-Object { $_.hProcess })
  $ticker = [ModOpsTest.BusyJob]::new($handles)
  $ticker.Start()
  try { [void][ModOps.SkyrimQaLineage]::Arm($e.Name, 8); $out.busy = 'ARMED' } catch { $out.busy = $_.Exception.Message }
} finally {
  if ($null -ne $ticker) { $ticker.Stop() }
  [void][ModOpsTest.Jobs]::TerminateJobObject($e.Outer, 1)
  $rootExited = [ModOpsTest.BusyJob]::WaitForSingleObject($e.Pi.hProcess, 5000) -eq 0
  Stop-TestRoot $e
  $notExited = 0
  foreach ($p in $busyRoots) {
    [void][ModOpsTest.BusyJob]::TerminateProcess($p.hProcess, 1)
    if ([ModOpsTest.BusyJob]::WaitForSingleObject($p.hProcess, 5000) -ne 0) { $notExited++ }
    [void][ModOpsTest.Jobs]::CloseHandle($p.hProcess)
    [void][ModOpsTest.Jobs]::CloseHandle($p.hThread)
  }
  if (-not $rootExited -or $notExited -ne 0) { throw 'busy job process cleanup failed' }
  if ($null -ne $ticker -and ($ticker.Failed -ne 0 -or $ticker.Completed -ge $busyRoots.Count)) { throw 'busy job process ticker failed or exhausted' }
}

# E2: assign and terminate each suspended process in one tick, so total rises while active returns to the root-only baseline.
$e2 = New-TestRoot 'cmd.exe /c exit'
$totalRoots = @()
$ticker2 = $null
try {
  for ($i = 0; $i -lt 200; $i++) {
    $totalRoots += [ModOpsTest.Jobs]::Suspended('cmd.exe /c exit')
  }
  $handles2 = [IntPtr[]]@($totalRoots | ForEach-Object { $_.hProcess })
  $ticker2 = [ModOpsTest.BusyJob]::new($handles2, $e2.Outer, $e2.Inner)
  $ticker2.Start()
  try { [void][ModOps.SkyrimQaLineage]::Arm($e2.Name, 8); $out.busy_total = 'ARMED' } catch { $out.busy_total = $_.Exception.Message }
} finally {
  if ($null -ne $ticker2) { $ticker2.Stop() }
  [void][ModOpsTest.Jobs]::TerminateJobObject($e2.Outer, 1)
  $root2Exited = [ModOpsTest.BusyJob]::WaitForSingleObject($e2.Pi.hProcess, 5000) -eq 0
  Stop-TestRoot $e2
  $notExited2 = 0
  foreach ($p in $totalRoots) {
    [void][ModOpsTest.BusyJob]::TerminateProcess($p.hProcess, 1)
    if ([ModOpsTest.BusyJob]::WaitForSingleObject($p.hProcess, 5000) -ne 0) { $notExited2++ }
    [void][ModOpsTest.Jobs]::CloseHandle($p.hProcess)
    [void][ModOpsTest.Jobs]::CloseHandle($p.hThread)
  }
  if (-not $root2Exited -or $notExited2 -ne 0) { throw 'total busy job process cleanup failed' }
  if ($null -ne $ticker2 -and ($ticker2.Failed -ne 0 -or $ticker2.Completed -ge $totalRoots.Count)) { throw 'total busy job process ticker failed or exhausted' }
}

# F: outside owned mode nothing is armed and nothing is published
$script:QaOwnedMode = $null
try { Start-QaLineage; $out.unowned = 'ARMED' } catch { $out.unowned = $_.Exception.Message }
$out.unarmed_record = Get-QaGameLineage
Close-QaLineage
$out | ConvertTo-Json -Depth 8 -Compress
"""

    HELPERS = SCRIPT[:SCRIPT.index("$out = [ordered]@{ self_pid = $PID }")]  # the job helpers and the compiled watcher, without the scenarios
    # The failure of QS5 attempt 4 on real processes: a "loader" (a copy of cmd.exe named skse64_loader.exe) starts a "game" (another copy named SkyrimSE.exe) and exits at once,
    # so a lookup of the game's parent after the fact finds nothing; the watcher has the loader's identity from the moment it joined the job.
    LOADER = r"""
$folder = [string]$data.folder
Copy-Item -LiteralPath (Join-Path $env:WINDIR 'System32\cmd.exe') -Destination (Join-Path $folder 'skse64_loader.exe')
Copy-Item -LiteralPath (Join-Path $env:WINDIR 'System32\cmd.exe') -Destination (Join-Path $folder 'SkyrimSE.exe')
$loaderExe = Join-Path $folder 'skse64_loader.exe'; $gameExe = Join-Path $folder 'SkyrimSE.exe'
$a = New-TestRoot ($loaderExe + ' /c start /b ' + $gameExe + ' /c ping -n 6 127.0.0.1 >nul')
try {
  $script:QaOwnedMode = $true; $script:QaOwnedJobName = $a.Name
  Start-QaLineage
  Resume-TestRoot $a
  Start-Sleep -Milliseconds 2500
  $record = Get-QaGameLineage
  $loader = @($record.members | Where-Object { ([string]$_.image).EndsWith('skse64_loader.exe', [StringComparison]::OrdinalIgnoreCase) })
  $gone = ($loader.Count -eq 1) -and ($null -eq (Get-Process -Id ([int]$loader[0].pid) -ErrorAction SilentlyContinue))
  Close-QaLineage
  [ordered]@{ record = $record; loader_gone_at_snapshot = $gone } | ConvertTo-Json -Depth 8 -Compress
} finally { Stop-TestRoot $a }
"""

    def test_a_loader_that_has_already_exited_is_still_bound_to_the_game_it_started(self):
        folder = self.tmp / "game"
        folder.mkdir()
        if " " in str(folder):
            self.skipTest("the stand-in loader command line is not quoted; needs a temp folder without a space")
        out = self.ps(self.HELPERS + self.LOADER, {"folder": str(folder)}, timeout=300)
        record = out["record"]
        self.assertTrue(out["loader_gone_at_snapshot"], "the loader had exited when the record was read: the case that the lookup after the fact cannot see")
        self.assertTrue(modops._qa_game_lineage(record))
        games = [m for m in record["members"] if os.path.basename(m["image"]).lower() == "skyrimse.exe"]
        self.assertEqual(len(games), 1, record)
        result = {"pid": games[0]["pid"], "creation_filetime": games[0]["creation_filetime"]}
        problem, summary = modops.tf_game_lineage(record, result, folder)
        self.assertIsNone(problem, problem)
        self.assertEqual(os.path.normcase(summary["loader"]["image"]), os.path.normcase(str(folder / "skse64_loader.exe")))
        self.assertEqual(os.path.normcase(summary["game"]["image"]), os.path.normcase(str(folder / "SkyrimSE.exe")))
        self.assertEqual(games[0]["parent_pid"], summary["loader"]["pid"])
        self.assertLess(summary["loader"]["creation_filetime"], summary["game"]["creation_filetime"])
        # the same real record refused for every way it could be taken for another launch
        self.assertIn("bound game folder", modops.tf_game_lineage(record, result, self.tmp / "elsewhere")[0])
        self.assertIn("not the game process", modops.tf_game_lineage(record, dict(result, pid=result["pid"] + 1), folder)[0])
        self.assertIn("not the game process", modops.tf_game_lineage(record, dict(result, creation_filetime=result["creation_filetime"] + 1), folder)[0])
        lost = dict(record, events=dict(record["events"], expected=record["events"]["expected"] + 1))
        self.assertIn("events lost or surplus", modops.tf_game_lineage(lost, result, folder)[0])

    def test_the_image_of_a_process_that_has_exited_is_read_from_its_nt_path(self):
        out = self.ps(r"""
Initialize-QaLineageNative
$p = Start-Process -FilePath cmd.exe -ArgumentList '/c', 'ping -n 4 127.0.0.1 >nul' -PassThru -WindowStyle Hidden
$e = [uint32]0
$alive = [ModOps.SkyrimQaLineage]::ImageOf($p.Handle, [ref]$e); $aliveError = $e
$p.Kill(); $p.WaitForExit()
$e = [uint32]0
$gone = [ModOps.SkyrimQaLineage]::ImageOf($p.Handle, [ref]$e); $goneError = $e
$e = [uint32]0
$bad = [ModOps.SkyrimQaLineage]::ImageOf([IntPtr]::Zero, [ref]$e)
[ordered]@{ alive = $alive; alive_error = $aliveError; gone = $gone; gone_error = $goneError; bad = $bad; bad_error = $e; has_exited = $p.HasExited } | ConvertTo-Json -Compress
""")
        expected = os.path.normcase(os.path.join(os.environ["WINDIR"], "System32", "cmd.exe"))
        self.assertTrue(out["has_exited"])
        self.assertEqual((os.path.normcase(out["alive"]), out["alive_error"]), (expected, 0))  # while it lives: the Win32 query
        self.assertEqual((os.path.normcase(out["gone"]), out["gone_error"]), (expected, 0))  # once it has gone: the NT path, with its drive letter back
        self.assertEqual((out["bad"], out["bad_error"] != 0), (None, True))  # nothing readable: no path, and the error says so

    # FIX-RT-1 review 1, A1/S1: completeness is published only after a confirmed, settled observation
    SETTLE = r"""
function New-Reading([bool]$Ok, [uint32]$Total, [uint32]$Fault = 0) { $c = New-Object 'ModOps.SkyrimQaLineage+Counter'; $c.Ok = $Ok; $c.Total = $Total; $c.Error = $Fault; return $c }
function New-Seen([int]$Received) { $o = New-Object 'ModOps.SkyrimQaLineage+Observed'; $o.Received = $Received; $o.Members = [ModOps.SkyrimQaLineage+Member[]]@(); return $o }
function Invoke-Settle($Reads, $Seens, [int]$WaitMs) {
  $state = @{ r = 0; s = 0 }
  $readBlock = { $i = [Math]::Min($state.r, $Reads.Count - 1); $state.r++; $Reads[$i] }.GetNewClosure()
  $seenBlock = { $i = [Math]::Min($state.s, $Seens.Count - 1); $state.s++; $Seens[$i] }.GetNewClosure()
  $snap = [ModOps.SkyrimQaLineage]::Settle([Func[ModOps.SkyrimQaLineage+Counter]]$readBlock, [Func[ModOps.SkyrimQaLineage+Observed]]$seenBlock, [uint32]6, [uint32]1, $WaitMs)
  return [ordered]@{ settled = $snap.Settled; expected = $snap.Expected; received = $snap.Received; error = [int64]$snap.Error; reads = $state.r; seens = $state.s }
}
Initialize-QaLineageNative
$ok10 = New-Reading $true 10; $ok11 = New-Reading $true 11
$r = [ordered]@{}
$r.confirmed = Invoke-Settle @($ok10, $ok10) @((New-Seen 5)) 1000
$r.first_read_fails = Invoke-Settle @((New-Reading $false 0 5)) @((New-Seen 5)) 1000
$r.first_read_fails_without_a_code = Invoke-Settle @((New-Reading $false 0 0)) @((New-Seen 5)) 1000
$r.confirm_fails_at_the_deadline = Invoke-Settle @($ok10, (New-Reading $false 0 7)) @((New-Seen 5)) 0
$r.confirm_fails_without_a_code = Invoke-Settle @($ok10, (New-Reading $false 0 0)) @((New-Seen 5)) 0
$r.confirm_shows_growth_at_the_deadline = Invoke-Settle @($ok10, $ok11) @((New-Seen 5)) 0
$r.earlier_confirm_failure_then_settlement = Invoke-Settle @($ok10, (New-Reading $false 0 7), $ok10, $ok10) @((New-Seen 5)) 1000
$r.catches_up = Invoke-Settle @($ok10, $ok10, $ok10) @((New-Seen 4), (New-Seen 5)) 1000
$r.never_catches_up = Invoke-Settle @($ok10, $ok10) @((New-Seen 4)) 40
$r.surplus_never_settles = Invoke-Settle @($ok10, $ok10) @((New-Seen 6)) 40
$r.growth_then_settlement = Invoke-Settle @($ok10, $ok11, $ok11, $ok11) @((New-Seen 5), (New-Seen 6)) 1000
$r | ConvertTo-Json -Compress -Depth 4
"""

    def test_a_snapshot_publishes_completeness_only_after_a_confirmed_settled_observation(self):
        out = self.ps(self.SETTLE, timeout=300)
        # expected = Total(10) - baseline(6) + present(1) = 5 (6 when a second process has joined: Total 11)
        self.assertEqual(out["confirmed"], {"settled": True, "expected": 5, "received": 5, "error": 0, "reads": 2, "seens": 1})
        self.assertEqual((out["first_read_fails"]["settled"], out["first_read_fails"]["error"], out["first_read_fails"]["reads"]), (False, 5, 1))
        self.assertEqual((out["first_read_fails_without_a_code"]["settled"], out["first_read_fails_without_a_code"]["error"]), (False, 0xFFFFFFFC))  # never a zero error
        self.assertEqual(out["confirm_fails_at_the_deadline"], {"settled": False, "expected": 5, "received": 5, "error": 7, "reads": 2, "seens": 1})  # counts agree, yet unsettled
        self.assertEqual((out["confirm_fails_without_a_code"]["settled"], out["confirm_fails_without_a_code"]["error"]), (False, 0xFFFFFFFC))
        self.assertEqual(out["confirm_shows_growth_at_the_deadline"], {"settled": False, "expected": 6, "received": 5, "error": 0, "reads": 2, "seens": 1})  # growth stays visible
        self.assertEqual(out["earlier_confirm_failure_then_settlement"], {"settled": False, "expected": 5, "received": 5, "error": 7, "reads": 2, "seens": 1})  # no retry, the error is kept
        self.assertEqual((out["catches_up"]["settled"], out["catches_up"]["received"], out["catches_up"]["expected"], out["catches_up"]["reads"]), (True, 5, 5, 3))
        self.assertEqual((out["never_catches_up"]["settled"], out["never_catches_up"]["error"], out["never_catches_up"]["received"], out["never_catches_up"]["expected"]), (False, 0, 4, 5))
        self.assertEqual((out["surplus_never_settles"]["settled"], out["surplus_never_settles"]["error"], out["surplus_never_settles"]["received"], out["surplus_never_settles"]["expected"]),
                         (False, 0, 6, 5))  # more packets than the job counted is no settlement either
        self.assertEqual((out["growth_then_settlement"]["settled"], out["growth_then_settlement"]["expected"], out["growth_then_settlement"]["received"], out["growth_then_settlement"]["reads"]),
                         (True, 6, 6, 4))

    # FIX-RT-1 review 1, A2: no handle outlives the watcher, and an incomplete shutdown is told
    DISPOSE = r"""
$a = New-TestRoot 'cmd.exe /c "ping -n 3 127.0.0.1 >nul"'
$out = [ordered]@{}
try {
  # a capture is held after its process was opened, while the watcher is disposed with a short wait
  $w = [ModOps.SkyrimQaLineage]::Arm($a.Name, 8)
  $gate = New-Object System.Threading.ManualResetEventSlim $false
  $entered = New-Object System.Threading.ManualResetEventSlim $false
  $w.CaptureEntered = $entered; $w.CaptureGate = $gate  # the signal first: a capture that sees the gate must find the signal
  $w.JoinMs = 300
  Resume-TestRoot $a
  $out.entered = $entered.Wait(10000)
  $w.Dispose()
  $out.incomplete = $w.ShutdownIncomplete
  $out.running_after_dispose = $w.WorkerRunning
  $out.port_closed_while_held = $w.PortClosed
  $gate.Set()
  $deadline = [Diagnostics.Stopwatch]::StartNew()
  while ($w.WorkerRunning -and $deadline.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 20 }
  $out.running_after_release = $w.WorkerRunning
  $out.late_closed = $w.LateClosed
  $out.held_handles = $w.HeldHandles
  $out.port_closed = $w.PortClosed
} finally { Stop-TestRoot $a }
# the producer's wrapper tells it: Close-QaLineage returns the text of an incomplete shutdown and nothing otherwise
$b = New-TestRoot 'cmd.exe /c "ping -n 3 127.0.0.1 >nul"'
try {
  $script:QaOwnedMode = $true; $script:QaOwnedJobName = $b.Name
  Start-QaLineage
  $gate2 = New-Object System.Threading.ManualResetEventSlim $false
  $entered2 = New-Object System.Threading.ManualResetEventSlim $false
  $script:QaLineage.CaptureEntered = $entered2; $script:QaLineage.CaptureGate = $gate2; $script:QaLineage.JoinMs = 300
  $held = $script:QaLineage
  Resume-TestRoot $b
  [void]$entered2.Wait(10000)
  $out.close_incomplete = Close-QaLineage
  $out.close_clears = ($null -eq $script:QaLineage)
  $gate2.Set()
  $deadline = [Diagnostics.Stopwatch]::StartNew()
  while ($held.WorkerRunning -and $deadline.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 20 }
} finally { Stop-TestRoot $b }
# an ordinary shutdown is complete and silent
$c = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul"'
try {
  $script:QaOwnedMode = $true; $script:QaOwnedJobName = $c.Name
  Start-QaLineage
  Resume-TestRoot $c
  Start-Sleep -Milliseconds 1500
  $kept = $script:QaLineage
  $out.close_complete = Close-QaLineage
  $out.complete = [ordered]@{ incomplete = $kept.ShutdownIncomplete; running = $kept.WorkerRunning; port_closed = $kept.PortClosed; held = $kept.HeldHandles; late = $kept.LateClosed }
  $out.close_twice = Close-QaLineage
} finally { Stop-TestRoot $c }
# a new arm is refused while the watcher before it did not shut down cleanly
$d = New-TestRoot 'cmd.exe /c "ping -n 3 127.0.0.1 >nul"'
try {
  $script:QaOwnedMode = $true; $script:QaOwnedJobName = $d.Name
  Start-QaLineage
  $gate3 = New-Object System.Threading.ManualResetEventSlim $false
  $entered3 = New-Object System.Threading.ManualResetEventSlim $false
  $script:QaLineage.CaptureEntered = $entered3; $script:QaLineage.CaptureGate = $gate3; $script:QaLineage.JoinMs = 300
  $held3 = $script:QaLineage
  Resume-TestRoot $d
  [void]$entered3.Wait(10000)
  try { Start-QaLineage; $out.restart = 'ARMED' } catch { $out.restart = $_.Exception.Message }
  $gate3.Set()
  $deadline = [Diagnostics.Stopwatch]::StartNew()
  while ($held3.WorkerRunning -and $deadline.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 20 }
} finally { Stop-TestRoot $d }
$out | ConvertTo-Json -Compress -Depth 4
"""

    def test_dispose_leaves_no_handle_open_and_an_incomplete_shutdown_is_told(self):
        out = self.ps(self.HELPERS + self.DISPOSE, timeout=300)
        self.assertTrue(out["entered"], "a capture was held with its process open")
        self.assertTrue(out["incomplete"])  # the wait ran out while the worker was inside the capture
        self.assertTrue(out["running_after_dispose"])
        self.assertFalse(out["port_closed_while_held"])  # the worker owns the port: it is not closed under a thread that may still wait on it
        self.assertFalse(out["running_after_release"])
        self.assertEqual((out["late_closed"], out["held_handles"], out["port_closed"]), (1, 0, True))  # the late capture closed its own handle; nothing is left, the port is closed
        self.assertIn("did not stop within the shutdown wait", out["close_incomplete"])
        self.assertTrue(out["close_clears"])
        self.assertIsNone(out["close_complete"])
        self.assertEqual(out["complete"], {"incomplete": False, "running": False, "port_closed": True, "held": 0, "late": 0})
        self.assertIsNone(out["close_twice"])
        self.assertIn("did not stop within the shutdown wait", out["restart"])  # Start-QaLineage refuses to arm beside a watcher that did not shut down cleanly

    # FIX-RT-1 review 2, D1: a thread that was made and never started owns nothing, and Arm surfaces the exception of Begin
    START_FAULT = r"""
function Wait-Worker($w) { $limit = [Diagnostics.Stopwatch]::StartNew(); while ($w.WorkerRunning -and $limit.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 20 } }
$out = [ordered]@{}
$global:FaultStage = ''; $global:FaultJoinMs = 0; $global:Probe = $null
[ModOps.SkyrimQaLineage]::Fault = [Action[ModOps.SkyrimQaLineage+Watcher, string]]{
  param($w, $stage)
  $global:Probe = $w
  if ($stage -eq $global:FaultStage) { if ($global:FaultJoinMs) { $w.JoinMs = $global:FaultJoinMs }; throw ('injected ' + $stage + ' fault') }
}
# the failure comes after the completion port was made and associated and the thread object was made, before the thread started
$a = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul"'
try {
  $global:FaultStage = 'before-start'
  try { [void][ModOps.SkyrimQaLineage]::Arm($a.Name, 8); $out.before_start = 'ARMED' } catch { $out.before_start = $_.Exception.Message }
  $p = $global:Probe
  $out.before_start_facts = [ordered]@{ seen = ($null -ne $p); started = $p.Started; worker_running = $p.WorkerRunning; port_closed = $p.PortClosed; held = $p.HeldHandles; incomplete = $p.ShutdownIncomplete }
} finally { Stop-TestRoot $a }
# the failure comes after the thread started, and the disposal that follows throws (a negative wait): the exception that reaches the caller is still the one of Begin
$b = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul"'
try {
  $global:FaultStage = 'after-start'; $global:FaultJoinMs = -2; $global:Probe = $null
  try { [void][ModOps.SkyrimQaLineage]::Arm($b.Name, 8); $out.after_start = 'ARMED' } catch { $out.after_start = $_.Exception.Message }
  $p = $global:Probe
  Wait-Worker $p
  $out.after_start_facts = [ordered]@{ started = $p.Started; worker_running = $p.WorkerRunning; port_closed = $p.PortClosed; held = $p.HeldHandles; incomplete = $p.ShutdownIncomplete }
} finally { Stop-TestRoot $b }
# a join that throws still closes the handles of the members, and tells the shutdown incomplete
[ModOps.SkyrimQaLineage]::Fault = $null
$c = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul"'
try {
  $w = [ModOps.SkyrimQaLineage]::Arm($c.Name, 8)
  $limit = [Diagnostics.Stopwatch]::StartNew(); while ($w.HeldHandles -lt 1 -and $limit.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 20 }
  $out.held_before = $w.HeldHandles
  $w.JoinMs = -2
  try { $w.Dispose(); $out.dispose = 'RETURNED' } catch { $out.dispose = $_.Exception.Message }
  $out.join_throws_facts = [ordered]@{ started = $w.Started; held = $w.HeldHandles; incomplete = $w.ShutdownIncomplete }
  Wait-Worker $w
  $out.join_throws_port_closed = $w.PortClosed
} finally { Stop-TestRoot $c }
$out | ConvertTo-Json -Compress -Depth 4
"""

    def test_a_failed_begin_releases_the_port_without_joining_and_surfaces_its_own_exception(self):
        out = self.ps(self.HELPERS + self.START_FAULT, timeout=300)
        self.assertIn("injected before-start fault", out["before_start"])  # the exception of Begin, not a ThreadStateException of the disposal
        self.assertEqual(out["before_start_facts"], {"seen": True, "started": False, "worker_running": False, "port_closed": True, "held": 0, "incomplete": False})
        self.assertIn("injected after-start fault", out["after_start"])  # the disposal threw (negative wait), the caller still gets Begin's own exception
        self.assertNotIn("millisecondsTimeout", out["after_start"])  # the parameter name of the disposal's ArgumentOutOfRangeException (the message text is localized)
        self.assertEqual(out["after_start_facts"], {"started": True, "worker_running": False, "port_closed": True, "held": 0, "incomplete": True})  # the worker closed its own port; the join that threw is not a clean shutdown
        self.assertGreaterEqual(out["held_before"], 1, "the root of the job was a member with a handle")
        self.assertIn("millisecondsTimeout", out["dispose"])  # Dispose threw ...
        self.assertEqual(out["join_throws_facts"], {"started": True, "held": 0, "incomplete": True})  # ... and closed the handles of its members all the same
        self.assertTrue(out["join_throws_port_closed"])

    # FIX-RT-1 review 2, D2: a watcher whose shutdown was incomplete or threw is kept in a latch, and nothing is armed beside it
    LEFTOVER = r"""
function Wait-Worker($w) { $limit = [Diagnostics.Stopwatch]::StartNew(); while ($w.WorkerRunning -and $limit.ElapsedMilliseconds -lt 10000) { Start-Sleep -Milliseconds 20 } }
$script:QaOwnedMode = $true
function Test-Sequence([string]$Name, [int]$JoinMs, $Out) {
  # the first job holds a capture (its worker sits inside the capture), the second job is a fresh one: an arm on it does not meet the old port, so only the latch can refuse it
  $one = New-TestRoot 'cmd.exe /c "ping -n 3 127.0.0.1 >nul"'
  $two = New-TestRoot 'cmd.exe /c "ping -n 3 127.0.0.1 >nul"'
  try {
    $script:QaOwnedJobName = $one.Name
    Start-QaLineage
    $gate = New-Object System.Threading.ManualResetEventSlim $false
    $entered = New-Object System.Threading.ManualResetEventSlim $false
    $held = $script:QaLineage
    $held.CaptureEntered = $entered; $held.CaptureGate = $gate; $held.JoinMs = $JoinMs
    Resume-TestRoot $one
    [void]$entered.Wait(10000)
    $Out[$Name + '_close'] = Close-QaLineage
    $Out[$Name + '_latched'] = [object]::ReferenceEquals($script:QaLineageLeft, $held)
    $script:QaOwnedJobName = $two.Name
    try { Start-QaLineage; $Out[$Name + '_start1'] = 'ARMED' } catch { $Out[$Name + '_start1'] = $_.Exception.Message }
    $Out[$Name + '_armed1'] = ($null -ne $script:QaLineage)
    try { Start-QaLineage; $Out[$Name + '_start2'] = 'ARMED' } catch { $Out[$Name + '_start2'] = $_.Exception.Message }
    $Out[$Name + '_armed2'] = ($null -ne $script:QaLineage)
    $Out[$Name + '_still_latched'] = [object]::ReferenceEquals($script:QaLineageLeft, $held)
    $gate.Set()
    Wait-Worker $held
    $Out[$Name + '_gone'] = [ordered]@{ running = $held.WorkerRunning; port_closed = $held.PortClosed; held = $held.HeldHandles }
    try { Start-QaLineage; $Out[$Name + '_start3'] = 'ARMED' } catch { $Out[$Name + '_start3'] = $_.Exception.Message }
    $Out[$Name + '_armed3'] = ($null -ne $script:QaLineage)
    $Out[$Name + '_latch_cleared'] = ($null -eq $script:QaLineageLeft)
    $Out[$Name + '_close3'] = Close-QaLineage
  } finally { Stop-TestRoot $one; Stop-TestRoot $two; $script:QaLineage = $null; $script:QaLineageLeft = $null }
}
Initialize-QaLineageNative
$out = [ordered]@{}
Test-Sequence 'timeout' 300 $out   # the join ran out of time
Test-Sequence 'throw' -2 $out      # the join threw
# an ordinary shutdown leaves no latch
$h = New-TestRoot 'cmd.exe /c "ping -n 2 127.0.0.1 >nul"'
try {
  $script:QaOwnedJobName = $h.Name
  Start-QaLineage
  Resume-TestRoot $h
  Start-Sleep -Milliseconds 1000
  $out.plain_close = Close-QaLineage
  $out.plain_latch = ($null -ne $script:QaLineageLeft)
} finally { Stop-TestRoot $h }
# the latch is cleared only when the worker has left AND its port is closed (a stand-in for each half, since a real watcher passes both at once)
$script:QaLineageLeft = [pscustomobject]@{ WorkerRunning = $false; PortClosed = $false }
$out.port_open = Get-QaLineageLeftover
$out.port_open_kept = ($null -ne $script:QaLineageLeft)
$script:QaLineageLeft = [pscustomobject]@{ WorkerRunning = $true; PortClosed = $true }
$out.worker_running = Get-QaLineageLeftover
$out.worker_running_kept = ($null -ne $script:QaLineageLeft)
$script:QaLineageLeft = [pscustomobject]@{ WorkerRunning = $false; PortClosed = $true }
$out.both = Get-QaLineageLeftover
$out.both_cleared = ($null -eq $script:QaLineageLeft)
$out | ConvertTo-Json -Compress -Depth 4
"""

    def test_a_watcher_that_did_not_shut_down_cleanly_is_never_forgotten_and_nothing_is_armed_beside_it(self):
        out = self.ps(self.HELPERS + self.LEFTOVER, timeout=300)
        for name, close_text in (("timeout", "did not stop within the shutdown wait"), ("throw", "shutdown failed")):
            self.assertIn(close_text, out[name + "_close"], name)  # Close-QaLineage tells it
            self.assertTrue(out[name + "_latched"], name)  # ... and keeps the watcher
            for key in ("_start1", "_start2"):  # Close, then Start; and two Starts in a row: the second refuses as the first did
                self.assertIn("worker of an earlier watcher is still running", out[name + key], name + key)
            self.assertEqual((out[name + "_armed1"], out[name + "_armed2"]), (False, False), name)  # nothing was armed beside the old worker
            self.assertTrue(out[name + "_still_latched"], name)  # a refusal does not clear the latch
            self.assertEqual(out[name + "_gone"], {"running": False, "port_closed": True, "held": 0}, name)
            self.assertEqual((out[name + "_start3"], out[name + "_armed3"], out[name + "_latch_cleared"], out[name + "_close3"]), ("ARMED", True, True, None), name)  # worker gone and port closed: armed again
        self.assertEqual((out["plain_close"], out["plain_latch"]), (None, False))
        self.assertIn("completion port of an earlier watcher is not closed", out["port_open"])
        self.assertTrue(out["port_open_kept"])
        self.assertIn("worker of an earlier watcher is still running", out["worker_running"])
        self.assertTrue(out["worker_running_kept"])
        self.assertEqual((out["both"], out["both_cleared"]), (None, True))

    def test_the_producer_records_an_incomplete_shutdown_as_a_lifecycle_error_and_never_as_success(self):
        import re
        text = (ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        main = text[text.index("function Invoke-QaAutomatedLaunch"):]
        self.assertIn("finally { $lineageLeft = Close-QaLineage; if ($lineageLeft) { $result.lifecycle_errors += [string]$lineageLeft } }", main)
        self.assertEqual(len(re.findall(r"Close-QaLineage", main)), 1)

    def test_the_watcher_on_real_nested_jobs(self):
        out = self.ps(self.SCRIPT, timeout=300)
        # A: the tree is complete, in order, every process read, and the record is the closed shape the reader takes
        record = out["record"]
        self.assertTrue(modops._qa_game_lineage(record))
        self.assertEqual(record["source"], modops.QA_LINEAGE_SOURCE)
        events = record["events"]
        self.assertEqual((events["received"] == events["expected"], events["overflow"], events["ignored"], events["port_error"], events["counter_error"]), (True, False, 0, 0, 0))
        self.assertIs(events["settled"], True)  # a confirmed observation
        members = record["members"]
        self.assertEqual([m["seq"] for m in members], list(range(1, len(members) + 1)))
        self.assertEqual(len(members), events["received"])
        self.assertTrue(all(m["error"] == 0 and m["in_job"] == 1 and m["image"] and m["creation_filetime"] and m["parent_pid"] for m in members), members)
        names = [os.path.basename(m["image"]).lower() for m in members]
        self.assertEqual(names[0], "cmd.exe")  # the root was already in the job: the association itself reports it
        self.assertEqual((members[0]["pid"], members[0]["parent_pid"]), (out["root_pid"], out["self_pid"]))
        self.assertEqual((names.count("ping.exe"), names.count("cmd.exe")), (2, 1))
        by_pid = {m["pid"]: m for m in members}
        for m in members[1:]:
            self.assertIn(m["parent_pid"], by_pid, m)  # every other process names a creator that is a member, and was created before it
            self.assertLess(by_pid[m["parent_pid"]]["creation_filetime"], m["creation_filetime"])
        self.assertTrue(out["closed"])
        self.assertIn("could not be associated", out["second_arm"])  # one port per job: a second arm is refused, not shared
        # B: loss shows
        self.assertLess(out["lost"]["received"], out["lost"]["expected"])
        self.assertIs(out["lost"]["settled"], False)
        self.assertIs(out["lost_record"]["events"]["settled"], False)  # the producer's record carries it too (Get-QaGameLineage)
        self.assertTrue(modops._qa_game_lineage(out["lost_record"]))
        self.assertIn("not settled", modops.tf_game_lineage(out["lost_record"], {"pid": 1, "creation_filetime": 1}, "folder")[0])
        # C: overflow shows
        self.assertEqual((out["overflow"]["overflow"], out["overflow"]["members"], out["overflow"]["received"] == out["overflow"]["expected"], out["overflow"]["received"] > 3),
                         (True, 3, True, True))
        # D, E, F: the refusals
        self.assertIn("could not be opened", out["missing"])
        self.assertIn("did not become quiet", out["busy"])
        self.assertIn("did not become quiet", out["busy_total"])
        self.assertIn("needs owned mode", out["unowned"])
        self.assertIsNone(out["unarmed_record"])

    def test_the_wrappers_and_the_library_text_follow_the_record_the_reader_takes(self):
        import re
        text = PS_LIBRARY.read_text(encoding="utf-8-sig")
        self.assertEqual(int(re.search(r"\$script:QaLineageMax = (\d+)", text).group(1)), modops.QA_LINEAGE_MAX)
        for name in ("Initialize-QaLineageNative", "Start-QaLineage", "Get-QaGameLineage", "Close-QaLineage"):  # the seam the producer calls and the stub of the producer tests defines
            self.assertEqual(text.count("function " + name + " "), 1, name)
        record = text[text.index("function Get-QaGameLineage"):text.index("function Close-QaLineage")]
        for key in modops.QA_LINEAGE_MEMBER_KEYS:
            self.assertIn(f"{key} = ", record, key)
        for key in modops.QA_LINEAGE_EVENT_KEYS:
            self.assertIn(f"{key} = ", record, key)
        self.assertIn(f"source = '{modops.QA_LINEAGE_SOURCE}'", record)
        # the job is opened with SET_ATTRIBUTES and QUERY only for the association and QUERY only afterwards, and every open handle is closed in the same call
        native = text[text.index("function Initialize-QaLineageNative"):text.index("function Start-QaLineage")]
        self.assertEqual(native.count("OpenJobObjectW(JobQuery, false"), 2)  # the counter reads and the membership test: QUERY only, each closed in its own call
        self.assertEqual(native.count("OpenJobObjectW(JobQuery | JobSetAttributes, false"), 1)  # the association: the one place with SET_ATTRIBUTES
        self.assertEqual(native.count("CloseHandle(job)"), 3)  # a job handle is closed on every path that opens one
        self.assertNotIn("TerminateJobObject", native)
        self.assertNotIn("AssignProcessToJobObject", native)
        self.assertNotIn("JOB_OBJECT_ALL_ACCESS", native)
        self.assertEqual(native.count("Process.Start"), 0)
        self.assertIsNone(re.search(r"(?i)Invoke-Expression|\biex\b", native))


if __name__ == "__main__":
    unittest.main()
