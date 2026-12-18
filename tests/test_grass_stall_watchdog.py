"""Grass FasterNGIO stall watchdog: a hung run is stopped and resumed into the same --out."""
import contextlib, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture  # noqa: F401,E402
import modops_stability as st  # noqa: E402
class StallProc:
    pid, returncode = 1, 0
    def __init__(self, out, stall, n):
        self.out, self.stall, self.n = out, stall, n
    def poll(self): return None
    def communicate(self, timeout=None):
        if self.stall:
            (self.out / f"partial{self.n}.cgid").write_text("x")
            raise subprocess.TimeoutExpired("mo2", timeout)
        (self.out / f"f{self.n}.cgid").write_text("x")
        (self.out.parent / "fasterngio.exit").write_text("0")
        return "ok", None
class GrassStallTests(unittest.TestCase):
    def run_it(self, stalls, timeout=60):
        with tempfile.TemporaryDirectory() as t:
            run = Path(t)
            out = run / "out"
            out.mkdir()
            (run / "fasterngio.log").write_text("log")
            ctx = mock.Mock(mo2=run, profile="p")
            procs, stopped = iter([StallProc(out, s, i) for i, s in enumerate(stalls)]), []
            with mock.patch.object(st.subprocess, "Popen", side_effect=lambda *a, **k: next(procs)), mock.patch.object(st, "mo2_dialog_guard", contextlib.nullcontext), mock.patch.object(st, "require_desktop_lease"), mock.patch.object(st, "await_helpers_exit"), mock.patch.object(st, "_grass_stop_windows_tree", stopped.append), mock.patch.object(st.os, "killpg", create=True), mock.patch.object(st, "_GRASS_STALL_S", 0.0), mock.patch.object(st, "_GRASS_POLL_S", 0.01):
                try: return st._grass_run_mo2(ctx, "fng.exe", ["--out", str(out)], timeout, run), stopped, sorted(p.name for p in out.iterdir())
                finally: stopped.append("end")
    def test_stall_then_resume(self):
        output, stopped, files = self.run_it([True, False])
        self.assertEqual((files, len(stopped)), (["f1.cgid"], 2))
    def test_no_attempt_after_deadline(self):
        with self.assertRaises(subprocess.TimeoutExpired): self.run_it([True, False], timeout=0)
    def test_no_out_waits_for_deadline(self):
        proc = mock.Mock(communicate=mock.Mock(return_value=("ok", None)))
        self.assertEqual(st._grass_wait(proc, None, st.time.monotonic() + 600), "ok")
        self.assertGreater(proc.communicate.call_args.kwargs["timeout"], st._GRASS_POLL_S)
    def test_gives_up_after_restarts(self):
        with self.assertRaises(st._GrassStall): self.run_it([True] * 6)
if __name__ == "__main__": unittest.main()
