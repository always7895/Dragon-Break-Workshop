"""The parallel test runner: deterministic partitioning, the fail-closed completeness check, and the real runner against small
synthetic test trees (worker failure, import error, crash, timeout, the same id set as plain discover)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "development" / "run_tests_parallel.py"
_spec = importlib.util.spec_from_file_location("run_tests_parallel_under_test", RUNNER)
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)


def remove_tree_with_retry(path, seconds=10.0, step=0.2):
    """shutil.rmtree with a bounded retry for the Windows race where a just-killed process still holds a file (WinError 32 sharing violation, 5 access denied); still not removable
    after `seconds`: the failure names the path and is never silently left behind."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (32, 5) or time.monotonic() >= deadline:
                raise AssertionError(f"the work folder {path} could not be removed within {seconds} s: {exc}") from exc
            time.sleep(step)


class RemoveTreeTests(unittest.TestCase):
    def test_a_folder_held_open_for_a_moment_is_removed_once_it_is_released(self):
        work = tempfile.mkdtemp()
        held = open(os.path.join(work, "planner.log"), "w")  # open() shares no delete access on Windows: rmtree is refused until it is closed
        timer = threading.Timer(1.0, held.close)
        timer.start()
        try:
            started = time.monotonic()
            remove_tree_with_retry(work, seconds=10.0)
            self.assertFalse(os.path.exists(work))
            self.assertGreaterEqual(time.monotonic() - started, 0.8, "it had to wait for the release")
        finally:  # whatever the helper does (a regression, a mutant), nothing is left in TEMP
            timer.join()
            held.close()
            shutil.rmtree(work, ignore_errors=True)

    def test_a_folder_that_stays_held_fails_with_its_path(self):
        work = tempfile.mkdtemp()
        held = open(os.path.join(work, "planner.log"), "w")
        try:
            with self.assertRaises(AssertionError) as caught:
                remove_tree_with_retry(work, seconds=0.6, step=0.1)
            self.assertIn(work, str(caught.exception))
        finally:
            held.close()
            shutil.rmtree(work, ignore_errors=True)


class RemoveWorkFolderTests(unittest.TestCase):
    """F-runner-2: the runner's own bounded removal of a work folder that a just-killed worker can still hold."""

    def test_a_folder_held_open_for_a_moment_is_removed_once_it_is_released(self):
        work = tempfile.mkdtemp()
        held = open(os.path.join(work, "worker-1.log"), "w")  # open() shares no delete access on Windows: rmtree is refused until it is closed
        timer = threading.Timer(1.0, held.close)
        timer.start()
        try:
            started = time.monotonic()
            self.assertIsNone(runner.remove_work_folder(work, seconds=10.0, step=0.1))
            self.assertFalse(os.path.exists(work))
            self.assertGreaterEqual(time.monotonic() - started, 0.8, "it had to wait for the release")
        finally:
            timer.join()
            held.close()
            shutil.rmtree(work, ignore_errors=True)

    def test_a_folder_that_stays_held_is_reported_with_its_path_after_the_bound_not_swallowed(self):
        work = tempfile.mkdtemp()
        held = open(os.path.join(work, "worker-1.log"), "w")
        try:
            started = time.monotonic()
            problem = runner.remove_work_folder(work, seconds=0.6, step=0.1)
            took = time.monotonic() - started
            self.assertIsInstance(problem, str)
            self.assertIn(work, problem)
            self.assertIn("still held after 0.6 s", problem)
            self.assertTrue(os.path.exists(work), "the failure leaves the folder, it does not hide it")
            self.assertLess(took, 5.0, "the retry is bounded")
        finally:
            held.close()
            shutil.rmtree(work, ignore_errors=True)

    def test_other_errors_and_a_missing_folder_are_not_retried(self):
        work = tempfile.mkdtemp()
        try:
            with mock.patch.object(runner.shutil, "rmtree", side_effect=PermissionError(13, "denied")) as rmtree, \
                    mock.patch.object(runner.time, "sleep") as sleep:
                problem = runner.remove_work_folder(work, seconds=10.0, step=0.1)
            self.assertIn(work, problem)
            self.assertIn("could not be removed", problem)
            self.assertEqual(rmtree.call_count, 1)
            sleep.assert_not_called()
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self.assertIsNone(runner.remove_work_folder(work))  # already gone: nothing to report
        self.assertFalse(os.path.exists(work))


class PartitionTests(unittest.TestCase):
    SIZES = {"m.A": 3, "m.B": 1, "m.C": 2, "n.D": 5, "n.E": 1}

    def test_partition_is_deterministic_and_complete(self):
        weights = {"m.A": 10.0, "m.B": 1.0, "m.C": 4.0, "n.D": 7.0}
        first = runner.partition(self.SIZES, weights, 2)
        self.assertEqual(first, runner.partition(dict(reversed(list(self.SIZES.items()))), weights, 2))
        self.assertEqual(runner.check_partition(self.SIZES, first), [])

    def test_longest_class_first_balances_the_bins(self):
        weights = {"a.A": 9.0, "a.B": 8.0, "a.C": 5.0, "a.D": 4.0, "a.E": 3.0, "a.F": 1.0}
        sizes = {k: 1 for k in weights}
        bins = runner.partition(sizes, weights, 2)
        loads = sorted(sum(weights[c] for c in b) for b in bins)
        self.assertEqual(sum(loads), 30.0)
        self.assertEqual(loads, [14.0, 16.0])  # longest first, deterministic; within the LPT bound

    def test_unknown_class_weighs_one_second_per_test_and_no_file_means_equal_tests(self):
        bins = runner.partition({"x.Big": 10, "x.S1": 1, "x.S2": 1}, {}, 2)
        self.assertEqual(sorted(map(sorted, bins)), [["x.Big"], ["x.S1", "x.S2"]])
        self.assertEqual(runner.load_weights(Path(tempfile.gettempdir()) / "no-such-weights-file.json"), {})

    def test_more_workers_than_classes_and_bad_worker_count(self):
        self.assertEqual(len(runner.partition({"a.A": 1, "a.B": 1}, {}, 8)), 2)
        with self.assertRaises(ValueError):
            runner.partition(self.SIZES, {}, 0)

    def test_a_class_dropped_from_the_partition_fails_the_check(self):
        bins = runner.partition(self.SIZES, {}, 2)
        dropped = [[c for c in b if c != "n.D"] for b in bins]
        self.assertTrue(any("n.D" in p for p in runner.check_partition(self.SIZES, dropped)))
        doubled = [bins[0] + ["n.D"], bins[1] + ["n.D"]]
        self.assertTrue(any("several" in p for p in runner.check_partition(self.SIZES, doubled)))
        extra = [bins[0] + ["z.Z"], bins[1]]
        self.assertTrue(any("not discovered" in p for p in runner.check_partition(self.SIZES, extra)))

    def test_weights_file_ignores_malformed_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.json"
            path.write_text(json.dumps({"a.A": 2, "a.B": -1, "a.C": "x", "a.D": True, "a.E": 0.5}), encoding="utf-8")
            self.assertEqual(runner.load_weights(path), {"a.A": 2.0, "a.E": 0.5})
            path.write_text("[1, 2]", encoding="utf-8")
            self.assertEqual(runner.load_weights(path), {})
            path.write_text("{", encoding="utf-8")
            self.assertEqual(runner.load_weights(path), {})


def result(ran, **kw):
    base = {"ran": list(ran), "failures": 0, "errors": 0, "skipped": 0, "expected_failures": 0, "unexpected_successes": 0, "wall": 0.1}
    base.update(kw)
    return base


class CompletenessTests(unittest.TestCase):
    IDS = ["m.A.test_1", "m.A.test_2", "m.B.test_1"]

    def test_exact_set_passes(self):
        self.assertEqual(runner.check_results(self.IDS, [result(self.IDS[:2]), result(self.IDS[2:])]), [])

    def test_a_missing_id_fails(self):
        problems = runner.check_results(self.IDS, [result(self.IDS[:2]), result([])])
        self.assertTrue(any("did not run" in p and "m.B.test_1" in p for p in problems))

    def test_a_duplicated_id_fails(self):
        problems = runner.check_results(self.IDS, [result(self.IDS), result(self.IDS[:1])])
        self.assertTrue(any("more than once" in p for p in problems))

    def test_an_unexpected_extra_id_fails(self):
        problems = runner.check_results(self.IDS, [result(self.IDS + ["m.C.test_x"])])
        self.assertTrue(any("not discovered" in p for p in problems))

    def test_a_worker_without_a_valid_result_fails(self):
        for bad in (None, {}, {"ran": "x"}, result(self.IDS, failures=-1), result(self.IDS, errors=True), result([1])):
            problems = runner.check_results(self.IDS, [bad, result(self.IDS)])
            self.assertTrue(any("no valid result" in p for p in problems), bad)

    def test_verdict_lines(self):
        ok, line = runner.verdict(runner.totals([result(self.IDS, skipped=2)]), [])
        self.assertEqual((ok, line), (True, "OK (skipped=2)"))
        ok, line = runner.verdict(runner.totals([result(self.IDS, failures=1, errors=2, unexpected_successes=1)]), [])
        self.assertFalse(ok)
        self.assertIn("failures=1", line)
        self.assertIn("errors=2", line)
        self.assertIn("unexpected successes=1", line)
        ok, line = runner.verdict(runner.totals([result(self.IDS)]), ["x"])
        self.assertEqual((ok, line), (False, "FAILED (run problems=1)"))


def write_tree(root, files):
    tests = Path(root) / "tests"
    tests.mkdir()
    for name, body in files.items():
        (tests / name).write_text(textwrap.dedent(body), encoding="utf-8")
    return tests


PASSING = {
    "test_modops_one.py": """
        import unittest
        class A(unittest.TestCase):
            def test_a(self): pass
            def test_b(self): self.assertTrue(True)
        class B(unittest.TestCase):
            @classmethod
            def setUpClass(cls): cls.value = 7
            def test_a(self): self.assertEqual(self.value, 7)
            @unittest.skip("skipped on purpose")
            def test_skipped(self): pass
        """,
    "test_modops_two.py": """
        import unittest
        class C(unittest.TestCase):
            def test_a(self): pass
        class D(unittest.TestCase):
            def test_a(self): pass
            def test_b(self): pass
        """,
    "helper_not_a_test.py": "import unittest\nclass E(unittest.TestCase):\n    def test_never(self): raise SystemExit(9)\n",
}


def shard_file(*modules, **kw):
    data = {"schema": "modops.test-shard-classes.v1", "modules": list(modules), "reason": "synthetic test module with independent classes"}
    data.update(kw)
    return data


def run_runner(tests, *extra, timeout=120):
    proc = subprocess.run([sys.executable, "-B", str(RUNNER), "--start-dir", str(tests), *extra], capture_output=True, timeout=timeout,
                          encoding="utf-8", errors="replace", cwd=str(tests.parent), stdin=subprocess.DEVNULL)
    return proc, proc.stdout + proc.stderr


def discover_ids(tests):
    proc = subprocess.run([sys.executable, "-B", "-c", textwrap.dedent("""
        import sys, unittest
        sys.path.insert(0, sys.argv[1])
        def walk(s):
            for t in s:
                if isinstance(t, unittest.TestSuite): yield from walk(t)
                else: yield t.id()
        print("\\n".join(sorted(walk(unittest.TestLoader().discover(sys.argv[1], pattern="test_modops*.py")))))
        """), str(tests)], capture_output=True, encoding="utf-8", timeout=60)
    return proc.stdout.split()


class RunnerProcessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def tree(self, files, name="t"):
        base = self.root / name
        base.mkdir()
        return write_tree(base, files)

    def test_default_behaviour_equals_discover(self):
        tests = self.tree(PASSING)
        ids, problems = runner.discover(str(tests), "test_modops*.py")
        sys.path[:] = [p for p in sys.path if p != str(tests)]
        self.assertEqual(problems, [])
        self.assertEqual(sorted(ids), discover_ids(tests))
        self.assertEqual(len(ids), 7)
        for workers in ("1", "3"):
            proc, out = run_runner(tests, "--workers", workers)
            self.assertEqual(proc.returncode, 0, out)
            self.assertIn("Ran 7 tests", out)
            self.assertIn("OK (skipped=1)", out)

    def test_a_failing_test_fails_the_run_and_shows_the_worker_log(self):
        files = dict(PASSING, **{"test_modops_three.py": """
            import unittest
            class F(unittest.TestCase):
                def test_boom(self): self.fail("synthetic failure marker")
                def test_error(self): raise RuntimeError("synthetic error marker")
            """})
        proc, out = run_runner(self.tree(files), "--workers", "2")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("FAILED (failures=1, errors=1", out)
        self.assertIn("synthetic failure marker", out)
        self.assertIn("synthetic error marker", out)

    def test_an_import_error_in_discovery_fails_the_run(self):
        proc, out = run_runner(self.tree(dict(PASSING, **{"test_modops_broken.py": "import no_such_module_for_modops_runner\n"})))
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("discovery or import failure", out)
        self.assertIn("FAILED", out)

    def test_no_tests_fails_the_run(self):
        proc, out = run_runner(self.tree({"test_modops_empty.py": "x = 1\n"}))
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("no tests discovered", out)

    def test_a_crashing_worker_fails_the_run(self):
        files = {"test_modops_crash.py": """
            import os, unittest
            class K(unittest.TestCase):
                def test_hard_exit(self): os._exit(23)
            """, "test_modops_fine.py": "import unittest\nclass G(unittest.TestCase):\n    def test_a(self): pass\n"}
        proc, out = run_runner(self.tree(files), "--workers", "2")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("crashed with exit code 23", out)

    def test_a_timeout_fails_the_run(self):
        files = {"test_modops_slow.py": """
            import time, unittest
            class S(unittest.TestCase):
                def test_sleeps(self): time.sleep(60)
            """}
        proc, out = run_runner(self.tree(files), "--workers", "1", "--timeout", "3")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("timed out", out)

    SLEEPER = {"test_modops_slow.py": """
        import time, unittest
        class S(unittest.TestCase):
            def test_sleeps(self): time.sleep(60)
        """}

    def run_main_holding_the_worker_log(self, tests, hold_for, *extra, planner=False):
        """runner.main in this process; right after the workers are done (killed or not) this process opens worker-1.log without delete
        sharing for `hold_for` seconds, as a child of a killed worker can still do: removing the work folder meanwhile fails with
        WinError 32. With planner=True it is planner.log in the planner's folder, right after the planner returned. Returns (exit code,
        output, the held work folder, the number of rmtree calls on it)."""
        import contextlib
        import io
        real_run_workers, real_run_planner, real_rmtree = runner.run_workers, runner.run_planner, shutil.rmtree
        seen, held = {}, []
        calls = []

        def hold(workdir, name):
            seen["workdir"] = workdir
            handle = open(os.path.join(workdir, name), "ab")
            held.append(handle)
            timer = threading.Timer(hold_for, handle.close)
            timer.start()
            held.append(timer)

        def run_workers_then_hold(bins, args, workdir, *a, **kw):
            done = real_run_workers(bins, args, workdir, *a, **kw)
            hold(workdir, "worker-1.log")
            return done

        def run_planner_then_hold(spec, workdir, *a, **kw):
            done = real_run_planner(spec, workdir, *a, **kw)
            hold(workdir, "planner.log")
            return done
        patched = mock.patch.object(runner, "run_planner", run_planner_then_hold) if planner else mock.patch.object(runner, "run_workers", run_workers_then_hold)

        def counting_rmtree(path, *a, **kw):
            calls.append(path)
            return real_rmtree(path, *a, **kw)
        out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8") for _ in range(2))
        cwd, path = os.getcwd(), list(sys.path)
        try:
            os.chdir(tests.parent)
            with patched, mock.patch.object(runner.shutil, "rmtree", counting_rmtree), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = runner.main(["--start-dir", str(tests), *extra])
        finally:
            os.chdir(cwd)
            sys.path[:] = path
            for item in held:
                if isinstance(item, threading.Timer):
                    item.join()
                else:
                    item.close()
        out.flush()
        err.flush()
        text = out.buffer.getvalue().decode("utf-8") + err.buffer.getvalue().decode("utf-8")
        workdir = seen.get("workdir")
        return code, text, workdir, len([c for c in calls if c == workdir])

    def test_a_timed_out_workers_log_held_for_a_moment_does_not_break_the_cleanup(self):
        """F-runner-2: the workers' work folder was a TemporaryDirectory; its cleanup raised WinError 32 on worker-1.log for a killed
        worker and the run died with a traceback before it could report the timeout. It is now removed with a bounded retry."""
        code, out, workdir, rmtree_calls = self.run_main_holding_the_worker_log(self.tree(self.SLEEPER), 1.5, "--workers", "1", "--timeout", "6")
        self.assertEqual(code, 1, out)
        self.assertIn("worker 1 timed out after 6 s", out)  # the planner needs a few seconds of the same budget under load: a worker that sleeps 60 s outlives it
        self.assertIn("FAILED (run problems=", out)
        self.assertNotIn("Traceback", out)
        self.assertNotIn("CLEANUP PROBLEM", out)
        self.assertIsNotNone(workdir)
        self.assertFalse(os.path.exists(workdir), "the work folder is removed")
        self.assertGreater(rmtree_calls, 1, "the first removal was refused while the log was held, and it was retried")

    def test_a_work_folder_that_stays_held_fails_the_run_and_names_it(self):
        """A folder that is still held after the bound is a failed run with its path, never a quiet leftover or a crash."""
        with mock.patch.object(runner, "CLEANUP_WAIT", 0.6), mock.patch.object(runner, "CLEANUP_STEP", 0.1):
            code, out, workdir, rmtree_calls = self.run_main_holding_the_worker_log(self.tree(PASSING), 4.0, "--workers", "1")
        try:
            self.assertEqual(code, 1, out)
            self.assertIn("Ran 7 tests", out)
            self.assertIn("RUN PROBLEM: the work folder ", out)
            self.assertIn("was still held after 0.6 s", out)
            self.assertIn(workdir, out)
            self.assertIn("FAILED (run problems=1,", out)  # the one problem is the folder; the 7 tests themselves passed
            self.assertNotIn("Traceback", out)
        finally:  # the helper has released the log by now; do not leave the folder in TEMP
            remove_tree_with_retry(workdir)

    def test_a_planner_folder_that_stays_held_fails_the_run_and_names_it(self):
        """Repair 1 (P3): the planner's own folder (modops-plan-) gets the same bounded removal and the same failure: without it the leftover
        was dropped from the run's problems and the run went on to pass."""
        with mock.patch.object(runner, "CLEANUP_WAIT", 0.6), mock.patch.object(runner, "CLEANUP_STEP", 0.1):
            code, out, planner_dir, rmtree_calls = self.run_main_holding_the_worker_log(self.tree(PASSING), 4.0, "--workers", "1", planner=True)
        try:
            self.assertIsNotNone(planner_dir)
            self.assertIn("modops-plan-", planner_dir)
            self.assertEqual(code, 1, out)
            self.assertIn("RUN PROBLEM: the work folder ", out)
            self.assertIn(planner_dir, out)
            self.assertIn("was still held after 0.6 s", out)
            self.assertIn("FAILED (run problems=1", out)
            self.assertNotIn("Traceback", out)
            self.assertNotIn("modops-tests-", out, "a run whose planner folder could not be removed starts no worker")
            self.assertGreater(rmtree_calls, 1, "the removal was retried before it was given up")
        finally:  # the helper has released the log by now; do not leave the folder in TEMP
            remove_tree_with_retry(planner_dir)

    def test_serial_classes_run_in_their_own_worker_and_unknown_names_fail(self):
        tests = self.tree(PASSING)
        proc, out = run_runner(tests, "--workers", "2", "--serial-classes", "test_modops_two.D")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("(2 workers)", out)  # module test_modops_two (C and D) is one unit, run in the dedicated worker
        self.assertIn("Ran 7 tests", out)
        proc, out = run_runner(tests, "--serial-classes", "test_modops_two.Nope")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("names no discovered class", out)

    def test_a_stale_weights_file_only_costs_balance(self):
        tests = self.tree(PASSING)
        (tests / "test-weights.json").write_text(json.dumps({"gone.Class": 99, "test_modops_one.A": 5}), encoding="utf-8")
        proc, out = run_runner(tests, "--workers", "2")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("Ran 7 tests", out)

    def test_each_class_runs_in_exactly_one_fresh_process(self):
        files = {"test_modops_proc.py": """
            import os, unittest
            from pathlib import Path
            class P1(unittest.TestCase):
                def test_a(self): Path(os.environ["MARK_DIR"], "p1-%d" % os.getpid()).write_text("x")
                def test_b(self): Path(os.environ["MARK_DIR"], "p1b-%d" % os.getpid()).write_text("x")
            class P2(unittest.TestCase):
                def test_a(self): Path(os.environ["MARK_DIR"], "p2-%d" % os.getpid()).write_text("x")
            """}
        tests = self.tree(files)
        (tests / "test-shard-classes.json").write_text(json.dumps(shard_file("test_modops_proc")), encoding="utf-8")
        marks = self.root / "marks"
        marks.mkdir()
        env = dict(os.environ, MARK_DIR=str(marks))
        proc = subprocess.run([sys.executable, "-B", str(RUNNER), "--start-dir", str(tests), "--workers", "2"], capture_output=True,
                              encoding="utf-8", env=env, cwd=str(tests.parent), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("split modules: test_modops_proc", proc.stdout)  # the listed module is split: one unit per class
        self.assertIn("2 units", proc.stdout)
        self.assertIn("worker 1: 1 units, ", proc.stdout)
        self.assertIn("worker 2: 1 units, ", proc.stdout)
        pids = {p.name.split("-")[0].rstrip("b"): set() for p in marks.iterdir()}
        for p in marks.iterdir():
            pids[p.name.split("-")[0].rstrip("b")].add(p.name.split("-")[1])
        self.assertEqual(len(pids["p1"]), 1)  # a class is never split over processes
        self.assertNotEqual(pids["p1"], pids["p2"])

    def serial(self, tests):
        proc = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_modops*.py"],
                              capture_output=True, encoding="utf-8", errors="replace", cwd=str(tests.parent), timeout=120,
                              stdin=subprocess.DEVNULL)
        return proc, proc.stdout + proc.stderr

    # --- R2 repair: items 1-8 of PLAN-T2-R2-REPAIR-DECISIONS.md ---

    def test_a_nonzero_worker_exit_after_a_complete_passing_result_fails_the_run(self):
        files = {"test_modops_exit.py": """
            import atexit, os, unittest
            class X(unittest.TestCase):
                def test_a(self): atexit.register(os._exit, 1)
            """}
        proc, out = run_runner(self.tree(files), "--workers", "1")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("worker 1 exited with code 1", out)
        self.assertIn("FAILED (run problems=1)", out)

    def test_load_tests_configured_instances_run_in_the_worker_exactly_as_in_serial(self):
        files = {"test_modops_lt.py": """
            import unittest
            class T(unittest.TestCase):
                flag = False
                def test_x(self): self.assertFalse(self.flag)
            def load_tests(loader, suite, pattern):
                t = T("test_x")
                t.flag = True
                return unittest.TestSuite([t])
            """}
        tests = self.tree(files)
        proc, out = self.serial(tests)
        self.assertNotEqual(proc.returncode, 0, out)
        proc, out = run_runner(tests, "--workers", "2")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("FAILED (failures=1", out)

    def test_classes_sharing_module_fixtures_stay_in_one_worker(self):
        files = {"test_modops_modfix.py": """
            import unittest
            STATE = []
            def setUpModule(): STATE.clear()
            def tearDownModule(): assert sorted(STATE) == ["A", "B"], STATE
            class A(unittest.TestCase):
                def test_a(self): STATE.append("A")
            class B(unittest.TestCase):
                def test_a(self): STATE.append("B")
            """, "test_modops_other.py": "import unittest\nclass C(unittest.TestCase):\n    def test_a(self): pass\n"}
        tests = self.tree(files)
        proc, out = self.serial(tests)
        self.assertEqual(proc.returncode, 0, out)
        proc, out = run_runner(tests, "--workers", "3")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("Ran 3 tests", out)
        self.assertIn("(2 workers)", out)  # the module is one unit, so three classes make two units

    def test_fixture_skips_are_covered_and_fixture_errors_still_fail(self):
        files = {"test_modops_skipfix.py": """
            import unittest
            class SkipClass(unittest.TestCase):
                @classmethod
                def setUpClass(cls): raise unittest.SkipTest("class fixture skip")
                def test_a(self): pass
                def test_b(self): pass
            class Fine(unittest.TestCase):
                def test_a(self): pass
            """, "test_modops_skipmod.py": """
            import unittest
            def setUpModule(): raise unittest.SkipTest("module fixture skip")
            class M1(unittest.TestCase):
                def test_a(self): pass
            class M2(unittest.TestCase):
                def test_a(self): pass
                def test_b(self): pass
            """}
        tests = self.tree(files)
        proc, out = self.serial(tests)
        self.assertEqual(proc.returncode, 0, out)
        proc, out = run_runner(tests, "--workers", "3")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("OK (skipped=2)", out)
        self.assertNotIn("did not run", out)
        bad = self.tree({"test_modops_fixerr.py": """
            import unittest
            class Broken(unittest.TestCase):
                @classmethod
                def setUpClass(cls): raise RuntimeError("fixture error marker")
                def test_a(self): pass
            """}, name="bad")
        proc, out = run_runner(bad, "--workers", "2")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("fixture error marker", out)
        self.assertIn("errors=1", out)

    def test_imports_from_the_working_directory_root_work_like_python_m_unittest(self):
        tests = self.tree({"test_modops_root.py": """
            import unittest
            import rootonly_helper_for_modops_runner as helper
            class R(unittest.TestCase):
                def test_a(self): self.assertEqual(helper.VALUE, 42)
            """})
        (tests.parent / "rootonly_helper_for_modops_runner.py").write_text("VALUE = 42\n", encoding="utf-8")
        proc, out = self.serial(tests)
        self.assertEqual(proc.returncode, 0, out)
        proc, out = run_runner(tests, "--workers", "2")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("Ran 1 tests", out)

    def test_worker_logs_are_utf8_and_the_console_never_fails_on_unencodable_text(self):
        tests = self.tree({"test_modops_text.py": r"""
            import unittest
            class U(unittest.TestCase):
                def test_text(self): self.fail("中文訊息 \U0001F600 end")
            """})
        env = dict(os.environ, PYTHONIOENCODING="cp950")
        proc = subprocess.run([sys.executable, "-B", str(RUNNER), "--start-dir", str(tests), "--workers", "1"], capture_output=True,
                              env=env, cwd=str(tests.parent), timeout=120, stdin=subprocess.DEVNULL)
        out = (proc.stdout + proc.stderr).decode("cp950")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("中文訊息", out)
        self.assertIn("\\U0001f600", out)
        self.assertNotIn("?", out.split("AssertionError:")[1].splitlines()[0])

    def test_tree_kill_failure_still_kills_the_worker_and_is_reported(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL)
        self.addCleanup(proc.kill)
        with mock.patch.object(runner, "tree_kill", side_effect=subprocess.TimeoutExpired("taskkill", 30)):
            problems = runner.kill_tree(proc)
        self.assertIsNotNone(proc.poll())
        self.assertTrue(any("tree kill" in p for p in problems), problems)

    def test_a_worker_that_will_not_die_is_reported_without_waiting_forever(self):
        waits = []
        class Stubborn:
            pid = 4242
            def kill(self): pass
            def wait(self, timeout=None):
                waits.append(timeout)
                raise subprocess.TimeoutExpired("x", timeout)
        with mock.patch.object(runner, "tree_kill"), mock.patch.object(runner, "KILL_WAIT", 0.01):
            problems = runner.kill_tree(Stubborn())
        self.assertTrue(any("did not exit" in p for p in problems), problems)
        self.assertEqual(waits, [0.01])  # a positive bound, equal to the patched KILL_WAIT; wait() without it would pass None
        self.assertGreater(waits[0], 0)

    def test_an_exceptional_exit_of_the_parent_cleans_up_the_started_workers(self):
        tests = self.tree({"test_modops_hang.py": """
            import time, unittest
            class H1(unittest.TestCase):
                def test_a(self): time.sleep(60)
            class H2(unittest.TestCase):
                def test_a(self): time.sleep(60)
            """})
        started, real_popen = [], subprocess.Popen
        def popen(*a, **kw):
            if "--worker" not in a[0]:
                return real_popen(*a, **kw)  # taskkill and the like
            if started:
                raise OSError("synthetic start failure")
            started.append(real_popen(*a, **kw))
            return started[0]
        units = {"test_modops_hang.H1": ["test_modops_hang.H1.test_a"], "test_modops_hang.H2": ["test_modops_hang.H2.test_a"]}
        args = mock.Mock(start_dir=str(tests), pattern="test_modops*.py", timeout=60.0)
        with tempfile.TemporaryDirectory() as work, mock.patch.object(runner.subprocess, "Popen", popen):
            self.addCleanup(lambda: started and started[0].kill())
            with self.assertRaises(OSError):
                runner.run_workers([["test_modops_hang.H1"], ["test_modops_hang.H2"]], args, work, units)
        self.assertIsNotNone(started[0].poll())

    def test_a_case_that_never_runs_its_test_fails_the_run_with_the_missing_id(self):
        tests = self.tree({"test_modops_never.py": """
            import unittest
            class Never(unittest.TestCase):
                def run(self, result=None): return result
                def test_a(self): pass
            """})
        proc, out = run_runner(tests, "--workers", "1")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("discovered tests did not run, e.g. test_modops_never.Never.test_a", out)

    def test_a_case_that_runs_twice_fails_the_run_with_the_duplicate_id(self):
        tests = self.tree({"test_modops_twice.py": """
            import unittest
            class Twice(unittest.TestCase):
                def run(self, result=None):
                    super().run(result)
                    return super().run(result)
                def test_a(self): pass
            """})
        proc, out = run_runner(tests, "--workers", "1")
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("tests ran more than once, e.g. test_modops_twice.Twice.test_a", out)

    # --- R3 repair: custom suites run unfiltered, as the serial command does ---

    GUARD = """
        import unittest
        class T(unittest.TestCase):
            def test_ok(self): pass
        class Guard(unittest.TestSuite):
            def run(self, result, debug=False):
                raise RuntimeError("suite validation failed")
        def load_tests(loader, tests, pattern):
            return unittest.TestSuite([Guard(), T("test_ok")])
        """

    MEMBERSHIP = """
        import unittest
        class T1(unittest.TestCase):
            def test_a(self): pass
        class T2(unittest.TestCase):
            def test_a(self): pass
        class Whole(unittest.TestSuite):
            def run(self, result, debug=False):
                if self.countTestCases() != 2:
                    raise RuntimeError("membership changed: %d" % self.countTestCases())
                return super().run(result, debug)
        def load_tests(loader, tests, pattern):
            return unittest.TestSuite([Whole([T1("test_a"), T2("test_a")])])
        """

    def test_an_executable_empty_custom_suite_fails_the_runner_like_the_serial_command(self):
        tests = self.tree({"test_modops_guard.py": self.GUARD})
        serial_proc, out = self.serial(tests)
        self.assertNotEqual(serial_proc.returncode, 0, out)
        for workers in ("1", "2"):
            proc, out = run_runner(tests, "--workers", workers)
            self.assertEqual(proc.returncode, 1, out)
            self.assertIn("FALLBACK: custom suite nodes", out)
            self.assertIn("suite validation failed", out)

    def test_a_membership_dependent_custom_suite_gives_the_serial_outcome(self):
        tests = self.tree({"test_modops_member.py": self.MEMBERSHIP})
        serial_proc, out = self.serial(tests)
        self.assertEqual(serial_proc.returncode, 0, out)
        proc, out = run_runner(tests, "--workers", "2")
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("FALLBACK: custom suite nodes", out)
        self.assertIn("Ran 2 tests", out)
        self.assertIn("(1 workers)", out)

    def test_plain_suites_take_no_fallback(self):
        tests = self.tree(PASSING)
        proc, out = run_runner(tests, "--workers", "3")
        self.assertEqual(proc.returncode, 0, out)
        self.assertNotIn("FALLBACK", out)

    # --- R4 repair: only a plain tree is sharded (allowlist); one enumerator everywhere ---

    INSTANCE_RUN = """
        import unittest
        class T(unittest.TestCase):
            def test_ok(self): pass
        def load_tests(loader, tests, pattern):
            guard = unittest.TestSuite()
            def reject(result, debug=False):
                raise RuntimeError("suite validation failed")
            guard.run = reject
            return unittest.TestSuite([guard, T("test_ok")])
        """

    CALLABLE_LEAF = """
        import os, unittest
        MARK = os.path.join(os.getcwd(), "marker.executed")
        class T(unittest.TestCase):
            def test_ok(self):
                self.assertTrue(os.path.isfile(MARK), "the callable leaf did not execute before the test")
        def load_tests(loader, tests, pattern):
            def marker(result):
                with open(MARK, "w") as f:
                    f.write("x")
            return unittest.TestSuite([marker, T("test_ok")])
        """

    BASE_CONTAINER = """
        import unittest
        class T(unittest.TestCase):
            def test_ok(self): pass
        def load_tests(loader, tests, pattern):
            return unittest.TestSuite([unittest.BaseTestSuite([T("test_ok")])])
        """

    def assert_outcome_equals_serial(self, name, body, expect_ok, expect_ran=None, marker="FALLBACK: custom suite nodes", files=None):
        tests = self.tree(files if files is not None else {"test_modops_case.py": body}, name=name)
        serial_proc, serial_out = self.serial(tests)
        self.assertEqual(serial_proc.returncode == 0, expect_ok, serial_out)
        if (tests.parent / "marker.executed").exists():
            (tests.parent / "marker.executed").unlink()
        for workers in ("1", "4"):
            proc, out = run_runner(tests, "--workers", workers)
            self.assertEqual(proc.returncode == 0, serial_proc.returncode == 0, f"workers={workers}\n{out}")
            self.assertIn(marker, out)
            if expect_ran is not None:
                self.assertIn(f"Ran {expect_ran} test", out)
                self.assertIn("(1 workers)", out)
            if (tests.parent / "marker.executed").exists():
                (tests.parent / "marker.executed").unlink()
        return out

    def test_an_instance_level_run_override_gives_the_serial_failure(self):
        out = self.assert_outcome_equals_serial("inst", self.INSTANCE_RUN, expect_ok=False)
        self.assertIn("suite validation failed", out)

    def test_a_callable_leaf_executes_and_the_run_equals_serial(self):
        self.assert_outcome_equals_serial("call", self.CALLABLE_LEAF, expect_ok=True, expect_ran=1)

    def test_a_base_test_suite_container_counts_its_test_once(self):
        self.assert_outcome_equals_serial("base", self.BASE_CONTAINER, expect_ok=True, expect_ran=1)

    def test_the_guard_subclass_still_fails_with_four_workers(self):
        self.assert_outcome_equals_serial("guard4", self.GUARD, expect_ok=False)

    def test_allowlist_unit(self):
        class Plain(unittest.TestCase):
            def test_a(self): pass
        base = unittest.BaseTestSuite([Plain("test_a")])
        self.assertEqual(runner.custom_nodes(unittest.TestSuite([unittest.TestSuite([Plain("test_a")])])), [])
        self.assertEqual(len(runner.custom_nodes(unittest.TestSuite([base]))), 1)
        self.assertEqual(len(runner.custom_nodes(base)), 1)
        inst = unittest.TestSuite([Plain("test_a")])
        inst.run = lambda result, debug=False: None
        self.assertEqual(len(runner.custom_nodes(unittest.TestSuite([inst]))), 1)
        self.assertEqual([t.id() for t in runner.iter_tests(unittest.TestSuite([base, lambda r: None]))], [Plain("test_a").id()])

    def test_custom_nodes_detection(self):
        class Sub(unittest.TestSuite):
            pass
        class Plain(unittest.TestCase):
            def test_a(self): pass
        self.assertEqual(runner.custom_nodes(unittest.TestSuite([unittest.TestSuite([Plain("test_a")])])), [])
        self.assertEqual(len(runner.custom_nodes(unittest.TestSuite([Sub()]))), 1)
        self.assertEqual(len(runner.custom_nodes(Sub())), 1)
        suite = unittest.TestSuite()
        suite._tests.append(lambda result: None)
        self.assertEqual(len(runner.custom_nodes(suite)), 1)

    # --- R5 repair: only default-loader trees are sharded; fixture skips are covered per episode ---

    TREE = "FALLBACK: tree is not a default-loader tree"

    CLASS_REENTRY = """
        import unittest
        class A(unittest.TestCase):
            setups = 0
            @classmethod
            def setUpClass(cls):
                cls.setups += 1
                if cls.setups == 2:
                    raise RuntimeError("second fixture failed")
            def test_first(self): pass
            def test_second(self): pass
        class B(unittest.TestCase):
            def test_ok(self): pass
        def load_tests(loader, tests, pattern):
            return unittest.TestSuite([A("test_first"), B("test_ok"), A("test_second")])
        """

    MODULE_REENTRY = {
        "helper_mod1.py": """
            import unittest
            COUNT = [0]
            def setUpModule():
                COUNT[0] += 1
                if COUNT[0] == 2:
                    raise RuntimeError("second module fixture failed")
            class X(unittest.TestCase):
                def test_one(self): pass
                def test_two(self): pass
            """,
        "helper_mod2.py": "import unittest\nclass Y(unittest.TestCase):\n    def test_ok(self): pass\n",
        "test_modops_modre.py": """
            import unittest
            import helper_mod1, helper_mod2
            def load_tests(loader, tests, pattern):
                return unittest.TestSuite([helper_mod1.X("test_one"), helper_mod2.Y("test_ok"), helper_mod1.X("test_two")])
            """,
    }

    def skip_tree(self, skip_condition):
        return """
        import unittest
        class A(unittest.TestCase):
            setups = 0
            @classmethod
            def setUpClass(cls):
                cls.setups += 1
                if %s:
                    raise unittest.SkipTest("fixture skip")
            def test_first(self): pass
            def test_second(self): pass
        class B(unittest.TestCase):
            def test_ok(self): pass
        def load_tests(loader, tests, pattern):
            return unittest.TestSuite([A("test_first"), B("test_ok"), A("test_second")])
        """ % skip_condition

    def test_class_fixture_reentry_fails_like_serial_by_fallback(self):
        out = self.assert_outcome_equals_serial("cre", self.CLASS_REENTRY, expect_ok=False, marker=self.TREE)
        self.assertIn("second fixture failed", out)
        self.assertIn("load_tests", out)

    def test_module_fixture_reentry_fails_like_serial_by_fallback(self):
        out = self.assert_outcome_equals_serial("mre", None, expect_ok=False, marker=self.TREE, files=self.MODULE_REENTRY)
        self.assertIn("second module fixture failed", out)

    def test_a_skipped_second_episode_after_an_executed_first_one_passes_like_serial(self):
        self.assert_outcome_equals_serial("sk1", self.skip_tree("cls.setups == 2"), expect_ok=True, expect_ran=2, marker=self.TREE)

    def test_two_skipped_episodes_pass_like_serial(self):
        self.assert_outcome_equals_serial("sk2", self.skip_tree("True"), expect_ok=True, expect_ran=1, marker=self.TREE)

    def test_a_load_tests_that_returns_a_plain_tree_falls_back_and_equals_serial(self):
        body = """
            import unittest
            class T(unittest.TestCase):
                def test_a(self): pass
                def test_b(self): pass
            def load_tests(loader, tests, pattern):
                return unittest.TestSuite([T("test_a"), T("test_b")])
            """
        self.assert_outcome_equals_serial("plainlt", body, expect_ok=True, expect_ran=2, marker=self.TREE)

    def test_a_load_tests_in_a_module_that_contributes_no_tests_still_falls_back(self):
        files = {"helper_lt.py": "def load_tests(loader, tests, pattern):\n    return tests\n",
                 "test_modops_uses.py": "import unittest\nimport helper_lt\nclass T(unittest.TestCase):\n    def test_a(self): pass\n"}
        self.assert_outcome_equals_serial("emptylt", None, expect_ok=True, expect_ran=1, marker=self.TREE, files=files)

    def test_imported_testcase_state_shared_with_a_non_matching_helper_falls_back_and_fails_like_serial(self):
        files = {"helper_shared.py": """
            import unittest
            executed = []
            class A(unittest.TestCase):
                def test_record(self):
                    executed.append("A")
            """,
                 "test_modops_state.py": """
            import unittest
            from helper_shared import A, executed
            class B(unittest.TestCase):
                def test_no_leak(self):
                    self.assertEqual(executed, [])
            """}
        out = self.assert_outcome_equals_serial("prov", None, expect_ok=False, expect_ran=2, marker=self.TREE, files=files)
        self.assertIn("contributes test", out)

    LAZY = """
        import unittest
        executed = []
        class A(unittest.TestCase):
            def test_a(self):
                executed.append("A")
        class B(unittest.TestCase):
            seen_a = False
            def test_b(self):
                self.assertFalse(self.seen_a)
        class Lazy(unittest.TestSuite):
            def __init__(self):
                super().__init__()
                self.built = False
            def __iter__(self):
                if not self.built:
                    test = B("test_b")
                    test.seen_a = bool(executed)
                    self.addTest(test)
                    self.built = True
                return super().__iter__()
        def load_tests(loader, tests, pattern):
            return unittest.TestSuite([A("test_a"), Lazy()])
        """

    def test_a_lazy_suite_is_not_enumerated_before_it_runs_so_the_serial_failure_is_kept(self):
        self.assert_outcome_equals_serial("lazy", self.LAZY, expect_ok=False)

    # --- R9 repair (R8-A): workers start from the invocation environment and cwd, not the parent's post-discovery state ---

    ENV_BODY = """
        import os
        import unittest

        seen = os.environ.get("MODOPS_T2_R8_SEEN")
        os.environ["MODOPS_T2_R8_SEEN"] = "ready"

        class T(unittest.TestCase):
            def test_initial_state(self):
                self.assertEqual(seen, "ready")
        """

    CWD_BODY = """
        import os
        import unittest

        seen = os.getcwd()
        os.makedirs("subdir_r9", exist_ok=True)
        os.chdir("subdir_r9")

        class T(unittest.TestCase):
            def test_initial_cwd(self):
                self.assertEqual(os.path.basename(seen), "subdir_r9")
        """

    LOAD_TESTS = "\n        def load_tests(loader, tests, pattern):\n            return tests\n"

    def test_discovery_time_environment_changes_do_not_reach_the_workers(self):
        self.assertNotIn("MODOPS_T2_R8_SEEN", os.environ)
        for name, body, marker in (("envfb", self.ENV_BODY + self.LOAD_TESTS, self.TREE), ("envsh", self.ENV_BODY, "PLAN:")):
            with self.subTest(name):
                self.assert_outcome_equals_serial(name, textwrap.dedent(body), expect_ok=False, expect_ran=None, marker=marker)

    def test_discovery_time_cwd_changes_do_not_reach_the_workers(self):
        for name, body, marker in (("cwdfb", self.CWD_BODY + self.LOAD_TESTS, self.TREE), ("cwdsh", self.CWD_BODY, "PLAN:")):
            with self.subTest(name):
                self.assert_outcome_equals_serial(name, textwrap.dedent(body), expect_ok=False, expect_ran=None, marker=marker)

    # --- R10 repair (R9-A): inputs are pinned before anything; discovery runs in a planner subprocess, never in the parent ---

    R9A_MODULE = """
        import os
        import unittest
        from pathlib import Path

        os.chdir(Path(__file__).resolve().parents[1] / "other")
        executed = []

        class A(unittest.TestCase):
            def test_a(self):
                executed.append("A")

        class B(unittest.TestCase):
            def test_b(self):
                self.assertEqual(executed, [])
        """

    def run_relative(self, root, *extra):
        """The runner started in `root` with the relative --start-dir tests."""
        proc = subprocess.run([sys.executable, "-B", str(RUNNER), "--start-dir", "tests", *extra], capture_output=True, timeout=120,
                              encoding="utf-8", errors="replace", cwd=str(root), stdin=subprocess.DEVNULL)
        return proc, proc.stdout + proc.stderr

    def test_a_discovery_time_chdir_cannot_redirect_the_shard_declaration(self):  # Astra's exact R9-A layout
        tests = self.tree({"test_modops_state.py": self.R9A_MODULE})
        other = tests.parent / "other" / "tests"
        other.mkdir(parents=True)
        (other / "test-shard-classes.json").write_text(json.dumps(shard_file("test_modops_state", reason="unrelated tree")), encoding="utf-8")
        serial_proc, out = self.serial(tests)
        self.assertNotEqual(serial_proc.returncode, 0, out)
        for workers in ("1", "4"):
            proc, out = self.run_relative(tests.parent, "--workers", workers)
            self.assertEqual(proc.returncode, 1, f"workers={workers}\n{out}")
            self.assertIn("split modules: none", out)
            self.assertIn("PLAN: 1 units", out)
            self.assertIn("failures=1", out)

    def test_the_parent_never_imports_a_test_module(self):
        body = """
            import os, unittest
            from pathlib import Path
            Path(os.environ["MARK_DIR"], "import-%d" % os.getpid()).write_text("x")
            class T(unittest.TestCase):
                def test_a(self): pass
            """
        tests = self.tree({"test_modops_mark.py": body, "test_modops_mark2.py": body.replace("class T", "class T2")})
        marks = self.root / "import-marks"
        marks.mkdir()
        for workers in ("1", "2"):
            for p in marks.iterdir():
                p.unlink()
            proc = subprocess.Popen([sys.executable, "-B", str(RUNNER), "--start-dir", str(tests), "--workers", workers], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", cwd=str(tests.parent),
                                    env=dict(os.environ, MARK_DIR=str(marks)), stdin=subprocess.DEVNULL)
            out, _ = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, out)
            pids = {int(p.name.split("-")[1]) for p in marks.iterdir()}
            self.assertGreaterEqual(len(pids), 2, pids)  # the planner and the workers import the modules
            self.assertNotIn(proc.pid, pids, "the parent process imported a test module")

    def test_a_planner_failure_fails_the_run(self):
        tests = self.tree(PASSING)
        real_popen = subprocess.Popen
        for label, code in (("crash", "import os; os._exit(7)"), ("garbage", "import sys; open(sys.argv[-1], 'w').write('{')"),
                            ("hang", "import time; time.sleep(60)")):
            with self.subTest(label):
                stub = self.root / f"planner_{label}.py"
                stub.write_text(code, encoding="utf-8")
                def popen(cmd, *a, **kw):
                    return real_popen([sys.executable, str(stub), *cmd[3:]] if "--plan-only" in cmd else cmd, *a, **kw)
                work = tempfile.mkdtemp()
                try:
                    with mock.patch.object(runner.subprocess, "Popen", popen):
                        plan, problems = runner.run_planner({"start_dir": str(tests), "pattern": "test_modops*.py", "shard_modules": []},
                                                            work, 3.0, dict(os.environ), str(tests.parent))
                finally:  # the killed planner stub can still hold its planner.log for a moment after run_planner returned (F-runner-1, WinError 32 under load): remove the folder with a bounded retry
                    remove_tree_with_retry(work)
                self.assertIsNone(plan)
                self.assertTrue(problems)
        good = {"schema": runner.PLAN_SCHEMA, "ids": ["a.B.t"], "problems": [], "kind": "tree", "fallback": [], "split": [],
                "units": [["a", ["a.B.t"]]], "unit_classes": [["a", ["a.B"]]], "manifest": {"a.B.t": ["a", "a.B"]}}
        self.assertEqual(runner.validate_plan(good)[3], [])
        for bad in (None, {}, dict(good, schema="x"), dict(good, kind="other"), dict(good, ids=["a.B.other"]), dict(good, manifest={}),
                    dict(good, units=[["a", ["a.B.t"]], ["a", ["a.B.t"]]]), dict(good, unit_classes=[["z", ["a.B"]]])):
            self.assertTrue(runner.validate_plan(bad)[3], bad)

    # --- R11 repair (R10-A): no path from a malformed plan or an empty discovery to OK ---

    def run_main_with_planner_stub(self, tests, stub_code):
        """runner.main in this process with the planner replaced by a stub; returns (exit code, output, launched worker commands)."""
        import contextlib
        import io
        stub = self.root / "planner_stub.py"
        stub.write_text(stub_code, encoding="utf-8")
        real_popen, launched = subprocess.Popen, []
        def popen(cmd, *a, **kw):
            if "--plan-only" in cmd:
                return real_popen([sys.executable, str(stub), *cmd[3:]], *a, **kw)
            launched.append(cmd)
            raise AssertionError("a worker was launched")
        out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8") for _ in range(2))
        cwd, path = os.getcwd(), list(sys.path)
        try:
            os.chdir(tests.parent)
            with mock.patch.object(runner.subprocess, "Popen", popen), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = runner.main(["--start-dir", str(tests), "--workers", "2", "--timeout", "30"])
        finally:
            os.chdir(cwd)
            sys.path[:] = path
        out.flush()
        err.flush()
        return code, out.buffer.getvalue().decode("utf-8") + err.buffer.getvalue().decode("utf-8"), launched

    def test_a_malformed_planner_result_fails_the_run_and_starts_no_worker(self):
        tests = self.tree(PASSING)
        for label, text in (("null", "null"), ("list", "[]"), ("string", '"x"'), ("number", "7"), ("missing-keys", "{}"),
                            ("extra-key", json.dumps({"schema": runner.PLAN_SCHEMA, "ids": [], "problems": [], "kind": "tree", "fallback": [],
                                                      "split": [], "units": [], "unit_classes": [], "manifest": {}, "extra": 1}))):
            with self.subTest(label):
                code, out, launched = self.run_main_with_planner_stub(
                    tests, f"import sys\nopen(sys.argv[-1], 'w').write({text!r})\n")
                self.assertNotEqual(code, 0, out)
                self.assertEqual(launched, [])
                self.assertIn("malformed", out)
                self.assertNotIn("\nOK", out)

    def test_zero_tests_is_never_ok(self):
        empty = self.root / "empty" / "tests"
        empty.mkdir(parents=True)
        proc, out = run_runner(empty, "--workers", "2")
        self.assertNotEqual(proc.returncode, 0, out)
        self.assertIn("zero tests is never OK", out)
        self.assertNotIn("\nOK", out)
        # defence in depth: the completeness check itself fails when nothing started or was covered
        self.assertTrue(runner.check_results([], [result([])]))

    def test_provenance_reasons_unit(self):
        class P(unittest.TestCase):
            def test_a(self): pass
        P.__module__ = "defining_module"
        suite = unittest.TestSuite([P("test_a")])
        self.assertEqual(runner.provenance_reasons(suite, {P("test_a").id(): {"defining_module"}}), [])
        self.assertEqual(len(runner.provenance_reasons(suite, {P("test_a").id(): {"discovery_module"}})), 1)
        self.assertEqual(len(runner.provenance_reasons(suite, {})), 1)
        self.assertEqual(len(runner.provenance_reasons(suite, None)), 1)

    def test_reentry_reasons_unit(self):
        class P(unittest.TestCase):
            def test_a(self): pass
            def test_b(self): pass
        class Q(unittest.TestCase):
            def test_a(self): pass
        Q.__module__ = "other_module_for_reentry"
        self.assertEqual(runner.reentry_reasons(unittest.TestSuite([P("test_a"), P("test_b"), Q("test_a")])), [])
        reasons = runner.reentry_reasons(unittest.TestSuite([P("test_a"), Q("test_a"), P("test_b")]))
        self.assertEqual(len(reasons), 2)  # the class and the module are re-entered
        self.assertTrue(any("class" in r for r in reasons))


class ModuleUnitTests(unittest.TestCase):
    """R6 repair (R5-A): a module is one unit; classes are split only for declared modules; pending module cleanups mean fallback."""

    CLEANUP = """
        import unittest
        executed = []
        def validate_module():
            if len(executed) > 1:
                raise RuntimeError("module validation failed")
        unittest.addModuleCleanup(validate_module)
        class A(unittest.TestCase):
            def test_a(self): executed.append("A")
        class B(unittest.TestCase):
            def test_b(self): executed.append("B")
        """

    STATE = """
        import unittest
        STATE = []
        class A(unittest.TestCase):
            def test_a(self): STATE.append("A")
        class B(unittest.TestCase):
            def test_b(self): self.assertEqual(STATE, ["A"], "class A left no module state behind")
        """

    OTHER = "import unittest\nclass C(unittest.TestCase):\n    def test_a(self): pass\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def listed(self, name, body, shard, other=True):
        base = self.root / name
        base.mkdir()
        files = {"test_modops_unit.py": body}
        if other:  # a second module would run (and so empty) the pending cleanups of the first at the module switch
            files["test_modops_other.py"] = self.OTHER
        tests = write_tree(base, files)
        if shard is not None:
            (tests / "test-shard-classes.json").write_text(shard if isinstance(shard, str) else json.dumps(shard), encoding="utf-8")
        return tests

    def same_outcome(self, tests, expect_ok):
        serial_proc = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_modops*.py"],
                                     capture_output=True, encoding="utf-8", errors="replace", cwd=str(tests.parent), timeout=120,
                                     stdin=subprocess.DEVNULL)
        self.assertEqual(serial_proc.returncode == 0, expect_ok, serial_proc.stdout + serial_proc.stderr)
        outs = []
        for workers in ("1", "4"):
            proc, out = run_runner(tests, "--workers", workers)
            self.assertEqual(proc.returncode == 0, expect_ok, f"workers={workers}\n{out}")
            outs.append(out)
        return outs

    def test_a_pending_module_cleanup_fails_like_serial_even_for_a_listed_module(self):  # (a) Astra's R5-A example
        tests = self.listed("cleanup", self.CLEANUP, shard_file("test_modops_unit"), other=False)
        for out in self.same_outcome(tests, expect_ok=False):
            self.assertIn("FALLBACK: tree is not a default-loader tree", out)
            self.assertIn("pending module cleanups", out)
            self.assertIn("module validation failed", out)

    def test_a_module_that_is_not_listed_stays_one_unit_and_keeps_its_module_state(self):  # (b)
        tests = self.listed("state", self.STATE, None)
        outs = self.same_outcome(tests, expect_ok=True)
        for out in outs:
            self.assertIn("split modules: none", out)
            self.assertNotIn("FALLBACK", out)
        self.assertIn("PLAN: 2 units", outs[1])

    def test_a_listed_module_with_independent_classes_is_split_into_class_units(self):  # (c)
        body = "import unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\nclass B(unittest.TestCase):\n    def test_b(self): pass\n"
        tests = self.listed("split", body, shard_file("test_modops_unit"))
        out = self.same_outcome(tests, expect_ok=True)[1]
        self.assertIn("PLAN: 3 units, split modules: test_modops_unit", out)
        self.assertIn("test_modops_unit.A", out)
        self.assertIn("test_modops_unit.B", out)
        self.assertIn("(3 workers)", out)
        self.assertIn("Ran 3 tests", out)

    def test_a_missing_or_malformed_shard_file_means_no_splitting(self):  # (d)
        good = shard_file("test_modops_unit")
        bad = {"wrong schema": dict(good, schema="modops.test-shard-classes.v2"), "no reason": {k: v for k, v in good.items() if k != "reason"},
               "blank reason": dict(good, reason="  "), "modules not a list": dict(good, modules="test_modops_unit"),
               "module not a string": dict(good, modules=["test_modops_unit", 7]), "not an object": ["test_modops_unit"],
               "not json": "{", "empty": "", "missing": None}
        for label, shard in bad.items():
            with self.subTest(label):
                tests = self.listed("bad-" + label.replace(" ", "-"), self.STATE, shard)
                for out in self.same_outcome(tests, expect_ok=True):
                    self.assertIn("split modules: none", out)

    def test_a_listed_module_with_module_fixtures_is_not_split(self):
        body = """
            import unittest
            STATE = []
            def setUpModule(): STATE.clear()
            def tearDownModule(): assert sorted(STATE) == ["A", "B"], STATE
            class A(unittest.TestCase):
                def test_a(self): STATE.append("A")
            class B(unittest.TestCase):
                def test_b(self): STATE.append("B")
            """
        tests = self.listed("fixlisted", body, shard_file("test_modops_unit"))
        for out in self.same_outcome(tests, expect_ok=True):
            self.assertIn("split modules: none", out)

    def test_load_shard_classes_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.json"
            self.assertEqual(runner.load_shard_classes(path), set())
            path.write_text(json.dumps(shard_file("a", "b")), encoding="utf-8")
            self.assertEqual(runner.load_shard_classes(path), {"a", "b"})
            path.write_text(json.dumps(shard_file("a", schema="x")), encoding="utf-8")
            self.assertEqual(runner.load_shard_classes(path), set())
        committed = Path(__file__).resolve().parent / "test-shard-classes.json"
        self.assertEqual(runner.load_shard_classes(committed), {"test_modops_autopilot", "test_modops_autopilot_runtime", "test_modops_autopilot_recovery", "test_modops_localize"})

    def test_unit_planning_by_module_and_split(self):
        class A(unittest.TestCase):
            def test_1(self): pass
        class B(unittest.TestCase):
            def test_1(self): pass
            def test_2(self): pass
        A.__module__ = B.__module__ = "plan_module_for_runner_tests"
        A.__qualname__, B.__qualname__ = "A", "B"
        suite = unittest.TestSuite([A("test_1"), B("test_1"), B("test_2")])
        units, _classes, _manifest = runner.plan_units(suite)
        self.assertEqual({k: len(v) for k, v in units.items()}, {"plan_module_for_runner_tests": 3})
        split = runner.effective_split(suite, {"plan_module_for_runner_tests", "not_discovered"})
        self.assertEqual(split, ["plan_module_for_runner_tests"])
        units, _classes, _manifest = runner.plan_units(suite, split)
        self.assertEqual({k: len(v) for k, v in units.items()}, {"plan_module_for_runner_tests.A": 1, "plan_module_for_runner_tests.B": 2})
        weights = runner.unit_weights({"m": ["m.A", "m.B"]}, {"m.A": 1, "m.B": 2}, {"m.A": 3.0})
        self.assertEqual(weights, {"m": 5.0})  # a module unit weighs the sum of its classes (an unknown class: one second per test)

    def test_pending_module_cleanup_accessor(self):
        with mock.patch.object(unittest.case, "_module_cleanups", [(print, (), {})]):
            self.assertEqual(runner.pending_module_cleanups(), 1)
            self.assertTrue(runner.cleanup_reasons())
        with mock.patch.object(unittest.case, "_module_cleanups", []):
            self.assertEqual(runner.pending_module_cleanups(), 0)
            self.assertEqual(runner.cleanup_reasons(), [])
        with mock.patch.object(unittest.case, "_module_cleanups", None):
            self.assertIsNone(runner.pending_module_cleanups())
            self.assertTrue(runner.cleanup_reasons())  # an unreadable registry is not trusted

    def test_a_worker_with_pending_cleanups_and_a_sharded_plan_fails_the_run(self):
        tests = self.listed("workercleanup", self.CLEANUP, None, other=False)
        plan = tests.parent / "plan.json"
        plan.write_text(json.dumps({"units": ["test_modops_unit"], "ids": ["test_modops_unit.A.test_a", "test_modops_unit.B.test_b"],
                                    "unfiltered": False, "split": []}), encoding="utf-8")
        proc = subprocess.run([sys.executable, "-B", str(RUNNER), "--worker", str(plan), "--result", str(tests.parent / "r.json"),
                               "--start-dir", str(tests), "--pattern", "test_modops*.py"], capture_output=True, encoding="utf-8",
                              errors="replace", cwd=str(tests.parent), timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("pending module cleanups", proc.stdout)
        self.assertIn("did not select the unfiltered fallback", proc.stdout)


class FixtureCoverageTests(unittest.TestCase):
    MANIFEST = {"m.A.test_1": ("m", "m.A"), "m.A.test_2": ("m", "m.A"), "m.B.test_1": ("m", "m.B"), "n.C.test_1": ("n", "n.C")}
    IDS = list(MANIFEST)

    def check(self, results, assigned):
        return runner.check_results(self.IDS, results, self.MANIFEST, assigned)

    def test_class_and_module_fixture_skips_cover_exactly_their_ids(self):
        results = [result([], fixture_skips=["setUpClass (m.A)"]), result(["m.B.test_1"], fixture_skips=["setUpModule (n)"])]
        assigned = [self.IDS[:2], self.IDS[2:]]
        self.assertEqual(self.check(results, assigned), [])
        results[0]["fixture_skips"] = []
        self.assertTrue(any("did not run" in p for p in self.check(results, assigned)))

    def test_a_fixture_skip_outside_the_assignment_or_naming_nothing_fails(self):
        assigned = [self.IDS[:2], self.IDS[2:]]
        outside = [result(["m.B.test_1"], fixture_skips=["setUpClass (n.C)"]), result([])]
        self.assertTrue(any("outside its assignment" in p for p in self.check(outside, assigned)))
        nothing = [result(self.IDS[:2], fixture_skips=["setUpClass (m.Nope)", "garbage"]), result(self.IDS[2:])]
        self.assertEqual(sum("covers no discovered test" in p for p in self.check(nothing, assigned)), 2)

    def test_a_skip_covers_only_unstarted_tests_and_episodes_do_not_double_count(self):
        assigned = [self.IDS[:2], self.IDS[2:]]
        # first episode executed A.test_1, a later episode skipped: only A.test_2 is covered
        one = [result(["m.A.test_1"], fixture_skips=["setUpClass (m.A)"]), result(self.IDS[2:])]
        self.assertEqual(self.check(one, assigned), [])
        # two skipped episodes of the same class: still each test once
        two = [result([], fixture_skips=["setUpClass (m.A)", "setUpClass (m.A)"]), result(self.IDS[2:])]
        self.assertEqual(self.check(two, assigned), [])
        # a skip that covers a test that nobody ran leaves the other tests missing
        missing = [result(["m.A.test_1"], fixture_skips=["setUpClass (m.A)"]), result([])]
        self.assertTrue(any("did not run" in p for p in self.check(missing, assigned)))
        # a test started twice is still a duplicate
        dup = [result(["m.A.test_1", "m.A.test_1"], fixture_skips=["setUpClass (m.A)"]), result(self.IDS[2:])]
        self.assertTrue(any("more than once" in p for p in self.check(dup, assigned)))

    def test_tests_that_ran_and_were_also_fixture_skipped_count_as_duplicates(self):
        assigned = [self.IDS[:2], self.IDS[2:]]
        both = [result(self.IDS[:2], fixture_skips=["setUpClass (m.A)"]), result(self.IDS[2:])]
        self.assertTrue(any("more than once" in p for p in self.check(both, assigned)))


if __name__ == "__main__":
    unittest.main()
