"""S7: WER dump clone is crash evidence, not a second launch; diagnostic-only knobs."""
import contextlib, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops, modops_autodebug, modops_stability, modops_worldqa as wq

def budget(details):
    b = modops.GameLaunchBudget()
    b.backup, b.launch_attempts, b.details_fn = Path("."), 1, details
    return b

row = lambda pid, parent, path=None, **kw: {"ProcessId": pid, "ParentProcessId": parent, "CreationDate": "x", "ExecutablePath": path, "CommandLine": None, **kw}

class WerCloneAndKnobsTests(unittest.TestCase):
    def probe(self, settings, status="PASS"):
        seen = {}
        fake_run = lambda ctx, st, res, **kw: (seen.update(kw), res.update(status=status, reason="ALIVE" if status == "PASS" else "PROCESS_EXIT", verified=status == "PASS", game_closed=True))
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(profile_dir=Path(tmp), ini=Path(tmp), local_settings=settings, play=False, command="go")
            with contextlib.ExitStack() as s:
                for n, v in (("mo2_running", False), ("restore_stale_overrides", None), ("ini_overrides", {}), ("ensure_qa_mod", {}),
                             ("_stability", mock.Mock()), ("crash_mod_report", None), ("_qa_history_snapshot", None)):
                    s.enter_context(mock.patch.object(wq, n, return_value=v))
                s.enter_context(mock.patch.object(wq, "ProfileFile", lambda *a, **k: contextlib.nullcontext()))
                s.enter_context(mock.patch.object(wq, "QaModList", lambda *a, **k: contextlib.nullcontext()))
                s.enter_context(mock.patch.object(wq, "_run", fake_run))
                s.enter_context(mock.patch.object(modops, "game_launch_claim"))  # the real one stops LLM servers
                s.enter_context(mock.patch.object(modops_autodebug, "collect", return_value={"probable_mod": "unknown"}))
                out = s.enter_context(mock.patch("builtins.print"))
                res = wq.live_world_probe(ctx, screenshots=False)
        return res, seen, out

    def test_wer_clone_pid_guards_and_diagnostic_knobs(self):
        self.assertIn("GAME_CRASH_WER_CLONE", wq.CRASH_REASONS)
        b = budget(lambda pids: [row(p, 100) for p in pids])
        b.observe({100})
        with self.assertRaises(modops.WerCloneObserved) as cm:
            b.observe({100, 200})
        self.assertTrue(isinstance(cm.exception, modops.ModopsError) and cm.exception.records == [{"pid": 200, "parent": 100, "creation": "x"}])
        with self.assertRaises(modops.WerCloneObserved):
            b.observe({100, 200})
        b.observe({100})
        self.assertEqual(({100}, [{"pid": 200, "parent": 100, "creation": "x"}], 1), (b.game_pids, b.wer_clones, len(b.record()["wer_clones"])))
        mk_rows = lambda pids, **ov: [row(p, 100, **(ov if p == 200 else {"CreationDate": "/Date(2000)/"})) for p in pids]
        for ov in ({"CommandLine": "x"}, {"CreationDate": "/Date(1000)/"}):
            b2 = budget(lambda pids, ov=ov: mk_rows(pids, **ov))
            b2.observe({100})
            with self.assertRaises(modops.ModopsError) as c2:
                b2.observe({100, 200})
            self.assertNotIsInstance(c2.exception, modops.WerCloneObserved)
        b_ok = budget(lambda pids: mk_rows(pids, CreationDate="/Date(3000)/"))
        b_ok.observe({100})
        with self.assertRaises(modops.WerCloneObserved):
            b_ok.observe({100, 200})
        b_late = budget(lambda pids: [row(p, 100) for p in pids])
        b_late.observe({100})
        out = wq.await_go_skyrim_close(SimpleNamespace(_go_launch_budget=b_late), mock.Mock(skyrim_pids=mock.Mock(return_value={100, 200})), set(), launched_pid=100, timeout_s=0, managed=True)
        self.assertTrue(any("late PID budget violation" in e for e in out["errors"]))
        ctx = SimpleNamespace(_go_launch_budget=budget(lambda pids: [row(p, 100) for p in pids]))
        modops.game_pid_observed(ctx, {100})
        with self.assertRaises(modops.ModopsError):
            modops.game_pid_observed(ctx, {100, 200})
        for fn in (lambda pids: [row(p, 999) for p in pids], lambda pids: [row(p, 100, "C:/Skyrim/SkyrimSE.exe") for p in pids],
                   mock.Mock(side_effect=OSError("no powershell")), lambda pids: [{"ProcessId": p, "detail": "UNAVAILABLE"} for p in pids]):
            bx = budget(fn)
            bx.observe({100})
            with self.assertRaises(modops.ModopsError):
                bx.observe({100, 200})
        with self.assertRaises(modops.ModopsError):
            budget(lambda pids: [row(p, 100) for p in pids]).observe({100, 200})
        knobs = lambda **st: wq.diagnostic_knobs(SimpleNamespace(local_settings=st))
        self.assertEqual(((1, False), (1, False), (32, True)), (knobs(), wq.diagnostic_knobs(SimpleNamespace()), knobs(save_check_cycles=32, skip_ui_menus=True)))
        for bad in (0, 33, "3", True, 2.0, None, -1):
            with self.assertRaises(ValueError):
                knobs(save_check_cycles=bad)
        for bad in (1, "true", None):
            with self.assertRaises(ValueError):
                knobs(skip_ui_menus=bad)
        outcomes = iter([{"status": "PASS", "reason": "OK"}, {"status": "PASS", "reason": "OK"}, {"status": "FAIL", "reason": "LOAD_CRASH"}, {"status": "PASS"}])
        out1, rec1 = wq.run_save_check_cycles(lambda _: next(outcomes), 5)
        calls = []
        one = lambda _: calls.append(1) or {"status": "PASS", "reason": str(len(calls))}
        out2, rec2 = wq.run_save_check_cycles(one, 3)
        self.assertEqual((("LOAD_CRASH", [1, 2, 3], ["PASS", "PASS", "FAIL"]), ("3", 3, 1)),
                         ((out1["reason"], [r["cycle"] for r in rec1], [r["status"] for r in rec1]), (out2["reason"], len(rec2), len(wq.run_save_check_cycles(one, 1)[1]))))
        res, seen, out_p = self.probe({})
        self.assertTrue((res["status"], res["reason"], (seen["save_check_cycles"], seen["skip_ui_menus"]), [c for c in out_p.call_args_list if "DIAGNOSTIC" in str(c)])
                        == ("PASS", "ALIVE", (1, False), []) and "diagnostic" not in res)
        for st in ({"save_check_cycles": 3}, {"skip_ui_menus": True}):
            r, _, o = self.probe(st)
            self.assertTrue((r["status"], r["reason"], r["verified"]) == ("UNVERIFIED", "DIAGNOSTIC_RUN", False)
                            and "diagnostic" in r and [c for c in o.call_args_list if "[world] DIAGNOSTIC run:" in str(c)])
        rc, _, _ = self.probe({"save_check_cycles": 2}, status="CRASH")
        ri, si, _ = self.probe({"save_check_cycles": 0})
        self.assertEqual((("CRASH", "PROCESS_EXIT", 2), ("QA_DIAGNOSTIC_SETTING_INVALID", {})),
                         ((rc["status"], rc["reason"], rc["diagnostic"]["save_check_cycles"]), (ri["reason"], si)))

    def test_skyrim_pids_windows_guard(self):
        fake = lambda *_a, **_kw: SimpleNamespace(returncode=0, stdout='"SkyrimSE.exe","4242","Console","1","1,000 K"\n')
        with mock.patch.object(modops_stability.os, "name", "nt"):
            self.assertEqual({4242}, modops_stability.skyrim_pids(runner=fake))
            self.assertEqual(set(), modops_stability.skyrim_pids(runner=fake, windows=False))
        with mock.patch.object(modops_stability.os, "name", "posix"):
            self.assertEqual(set(), modops_stability.skyrim_pids(runner=fake))
            self.assertEqual({4242}, modops_stability.skyrim_pids(runner=fake, windows=True))
