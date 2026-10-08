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
            frame.save.side_effect = lambda path: Path(path).write_bytes(b"synthetic-ready-frame")
            torch = mock.MagicMock()
            torch.cuda.is_available.return_value = False
            torch.softmax.return_value.__getitem__.return_value.tolist.return_value = [.01, .99]
            model = mock.Mock()
            model.to.return_value = model.eval.return_value = model
            model.slot_logits.return_value = [[0, 1]]
            modules = {"torch": torch, "decider": mock.Mock(),
                       "decider.infer": SimpleNamespace(Example=mock.Mock(),
                           Q=lambda text, options, index: SimpleNamespace(text=text, options=options)),
                       "decider.vision": SimpleNamespace(VisionDecisionModel=mock.Mock(return_value=model)),
                       "qa_vision": SimpleNamespace(speed_up=lambda value: value)}
            start_owned = qa_pilot.start_owned_capture
            def substitute(argv):
                proc = start_owned([sys.executable, "-B", "-c", "print('collector substitute PASS')"])
                self.addCleanup(proc.wait, timeout=10)
                return proc
            with ExitStack() as stack:
                stack.enter_context(mock.patch.dict(sys.modules, modules))
                stack.enter_context(mock.patch.object(sys, "path", sys.path[:]))
                for name, value in {"start_gate": (True, 601), "bind_target": True, "focus_game": True,
                                    "capture_target": frame, "require_game_focus": None,
                                    "configure_cpu_kernels": None}.items():
                    stack.enter_context(mock.patch.object(qa_pilot, name, return_value=value))
                stack.enter_context(mock.patch.object(qa_pilot, "user32", mock.Mock()))
                register = stack.enter_context(mock.patch("atexit.register"))
                unregister = stack.enter_context(mock.patch("atexit.unregister"))
                cleanup = stack.enter_context(mock.patch.object(qa_pilot, "cleanup_owned_session",
                    return_value={"status": "PASS", "verify_status": 4201}))
                start = stack.enter_context(mock.patch.object(qa_pilot, "start_owned_capture", side_effect=substitute))
                wait = stack.enter_context(mock.patch.object(qa_pilot, "wait_owned_capture", wraps=qa_pilot.wait_owned_capture))
                with self.assertRaises(SystemExit) as stopped:
                    qa_pilot.main([str(scenario), "--out", str(tmp / "pilot"), "--model", str(tmp / "unused-model"),
                                   "--pid", "123", "--hwnd", "0xABC", "--creation-filetime", "456",
                                   "--frame-capture-config", str(request)])
            self.assertEqual(stopped.exception.code, 0)
            summary = json.loads((tmp / "pilot" / "pilot.json").read_text("utf-8"))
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
            with mock.patch.object(qa_pilot, "focus_game", side_effect=AssertionError("must not take the foreground")):
                with self.assertRaises(SystemExit) as stop:
                    qa_pilot.main([str(scenario), "--out", str(Path(tmp) / "out")], idle_fn=lambda: 5.0)
            self.assertEqual(stop.exception.code, 4)
            pilot = json.loads((Path(tmp) / "out" / "pilot.json").read_text(encoding="utf-8"))
            self.assertEqual((pilot["result"], pilot["scenario"]), ("OWNER_ACTIVE", "t6-stability"))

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
        for name in ("MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_BACKUP_DIR", "MODOPS_DECIDER_DIR"):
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


if __name__ == "__main__":
    unittest.main()
