"""S7: WER dump clone is crash evidence, not a second launch; diagnostic-only knobs."""
import contextlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops
import modops_worldqa as wq


def budget(details):
    b = modops.GameLaunchBudget()
    b.backup = Path(".")
    b.launch_attempts = 1
    b.details_fn = details
    return b


def row(pid, parent, path=None):
    return {"ProcessId": pid, "ParentProcessId": parent, "CreationDate": "x",
            "ExecutablePath": path, "CommandLine": None}


class WerClone(unittest.TestCase):
    def test_clone_is_recorded_not_a_violation(self):
        b = budget(lambda pids: [row(p, 100) for p in pids])
        b.observe({100})
        with self.assertRaises(modops.WerCloneObserved) as cm:
            b.observe({100, 200})
        self.assertEqual([{"pid": 200, "parent": 100, "creation": "x"}], cm.exception.records)
        with self.assertRaises(modops.WerCloneObserved):  # every later site fails closed too
            b.observe({100, 200})
        self.assertIsInstance(cm.exception, modops.ModopsError)
        self.assertEqual({100}, b.game_pids)
        self.assertEqual([{"pid": 200, "parent": 100, "creation": "x"}], b.wer_clones)
        self.assertEqual(1, len(b.record()["wer_clones"]))
        b.observe({100})  # the clone is gone: no more failure, evidence stays
        self.assertEqual(1, len(b.wer_clones))

    def test_clone_with_command_line_or_older_than_parent_raises(self):
        def rows(pids, **over):
            out = []
            for p in pids:
                r = row(p, 100)
                if p == 200:
                    r.update(over)
                else:
                    r.update(CreationDate="/Date(2000)/")
                out.append(r)
            return out
        for over in ({"CommandLine": "x"}, {"CreationDate": "/Date(1000)/"}):
            b = budget(lambda pids, over=over: rows(pids, **over))
            b.observe({100})
            with self.assertRaises(modops.ModopsError) as cm:
                b.observe({100, 200})
            self.assertNotIsInstance(cm.exception, modops.WerCloneObserved)
        b = budget(lambda pids: rows(pids, CreationDate="/Date(3000)/"))
        b.observe({100})
        with self.assertRaises(modops.WerCloneObserved):
            b.observe({100, 200})

    def test_late_close_site_records_an_error(self):
        b = budget(lambda pids: [row(p, 100) for p in pids])
        b.observe({100})
        ctx = SimpleNamespace(_go_launch_budget=b)
        st = mock.Mock()
        st.skyrim_pids.return_value = {100, 200}
        out = wq.await_go_skyrim_close(ctx, st, set(), launched_pid=100, timeout_s=0, managed=True)
        self.assertTrue(any("late PID budget violation" in e for e in out["errors"]))

    def test_game_pid_observed_fails_closed_for_launch_boot_loop(self):
        b = budget(lambda pids: [row(p, 100) for p in pids])
        ctx = SimpleNamespace(_go_launch_budget=b)
        modops.game_pid_observed(ctx, {100})
        with self.assertRaises(modops.ModopsError):
            modops.game_pid_observed(ctx, {100, 200})

    def test_non_child_extra_pid_raises(self):
        b = budget(lambda pids: [row(p, 999) for p in pids])
        b.observe({100})
        with self.assertRaises(modops.ModopsError):
            b.observe({100, 200})

    def test_child_with_real_path_raises(self):
        b = budget(lambda pids: [row(p, 100, "C:/Skyrim/SkyrimSE.exe") for p in pids])
        b.observe({100})
        with self.assertRaises(modops.ModopsError):
            b.observe({100, 200})

    def test_failed_lookup_raises(self):
        def boom(pids):
            raise OSError("no powershell")
        for fn in (boom, lambda pids: [{"ProcessId": p, "detail": "UNAVAILABLE"} for p in pids]):
            b = budget(fn)
            b.observe({100})
            with self.assertRaises(modops.ModopsError):
                b.observe({100, 200})

    def test_two_pids_at_once_without_authorized_parent_raise(self):
        b = budget(lambda pids: [row(p, 100) for p in pids])
        with self.assertRaises(modops.ModopsError):
            b.observe({100, 200})

    def test_wer_reason_is_a_crash(self):
        self.assertIn("GAME_CRASH_WER_CLONE", wq.CRASH_REASONS)


class Knobs(unittest.TestCase):
    def knobs(self, **settings):
        return wq.diagnostic_knobs(SimpleNamespace(local_settings=settings))

    def test_defaults(self):
        self.assertEqual((1, False), self.knobs())
        self.assertEqual((1, False), wq.diagnostic_knobs(SimpleNamespace()))
        self.assertEqual((32, True), self.knobs(save_check_cycles=32, skip_ui_menus=True))

    def test_invalid_values_rejected(self):
        for bad in (0, 33, "3", True, 2.0, None, -1):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.knobs(save_check_cycles=bad)
        for bad in (1, "true", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.knobs(skip_ui_menus=bad)

    def test_cycles_stop_at_first_failure(self):
        outcomes = iter([{"status": "PASS", "reason": "OK"}, {"status": "PASS", "reason": "OK"},
                         {"status": "FAIL", "reason": "LOAD_CRASH"}, {"status": "PASS"}])
        outcome, records = wq.run_save_check_cycles(lambda n: next(outcomes), 5)
        self.assertEqual("LOAD_CRASH", outcome["reason"])
        self.assertEqual([1, 2, 3], [r["cycle"] for r in records])
        self.assertEqual(["PASS", "PASS", "FAIL"], [r["status"] for r in records])

    def test_cycles_all_pass_returns_last(self):
        calls = []
        def one(n):
            calls.append(1)
            return {"status": "PASS", "reason": str(len(calls))}
        outcome, records = wq.run_save_check_cycles(one, 3)
        self.assertEqual("3", outcome["reason"])
        self.assertEqual(3, len(records))
        outcome, records = wq.run_save_check_cycles(one, 1)
        self.assertEqual(1, len(records))


class Diagnostic(unittest.TestCase):
    def probe(self, settings, status="PASS"):
        seen = {}
        def fake_run(ctx, st, res, **kw):
            seen.update(kw)
            res.update(status=status, reason="ALIVE" if status == "PASS" else "PROCESS_EXIT",
                       verified=status == "PASS", game_closed=True)
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(profile_dir=Path(tmp), local_settings=settings, play=False, command="go")
            with contextlib.ExitStack() as stack:
                for name, value in (("mo2_running", False), ("restore_stale_overrides", None),
                                    ("skylink_profile_warning", None), ("ini_overrides", {}),
                                    ("ensure_qa_mod", {}), ("ensure_skylink_qa", {"status": "off"}),
                                    ("_stability", mock.Mock()), ("crash_mod_report", None),
                                    ("_qa_history_snapshot", None)):
                    stack.enter_context(mock.patch.object(wq, name, return_value=value))
                stack.enter_context(mock.patch.object(wq, "ProfileFile", lambda *a, **k: contextlib.nullcontext()))
                stack.enter_context(mock.patch.object(wq, "QaModList", lambda *a, **k: contextlib.nullcontext()))
                stack.enter_context(mock.patch.object(wq, "_run", fake_run))
                import modops_autodebug
                stack.enter_context(mock.patch.object(
                    modops_autodebug, "collect", return_value={"probable_mod": "unknown"}))
                with mock.patch("builtins.print") as out:
                    res = wq.live_world_probe(ctx, screenshots=False)
        return res, seen, out

    def test_defaults_change_nothing(self):
        res, seen, out = self.probe({})
        self.assertEqual(("PASS", "ALIVE"), (res["status"], res["reason"]))
        self.assertNotIn("diagnostic", res)
        self.assertEqual((1, False), (seen["save_check_cycles"], seen["skip_ui_menus"]))
        self.assertFalse([c for c in out.call_args_list if "DIAGNOSTIC" in str(c)])

    def test_non_default_knobs_never_pass(self):
        for settings in ({"save_check_cycles": 3}, {"skip_ui_menus": True}):
            res, seen, out = self.probe(settings)
            self.assertEqual(("UNVERIFIED", "DIAGNOSTIC_RUN", False),
                             (res["status"], res["reason"], res["verified"]))
            self.assertIn("diagnostic", res)
            self.assertTrue([c for c in out.call_args_list if "[world] DIAGNOSTIC run:" in str(c)])

    def test_diagnostic_keeps_a_crash(self):
        res, _, _ = self.probe({"save_check_cycles": 2}, status="CRASH")
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (res["status"], res["reason"]))
        self.assertEqual(2, res["diagnostic"]["save_check_cycles"])

    def test_invalid_setting_is_refused_before_launch(self):
        res, seen, _ = self.probe({"save_check_cycles": 0})
        self.assertEqual("QA_DIAGNOSTIC_SETTING_INVALID", res["reason"])
        self.assertEqual({}, seen)


if __name__ == "__main__":
    unittest.main()
