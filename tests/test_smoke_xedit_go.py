"""A generator that times out takes its whole process tree with it."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, modops
@unittest.skipUnless(os.name == "nt", "Windows process-tree cleanup")
class GeneratorTimeoutSmoke(FakeMO2, unittest.TestCase):
    def test_timeout_terminates_owned_parent_and_grandchild(self):
        parent = self.base / "authored_parent.py"
        marker = self.base / "child.pid"
        parent.write_text("from pathlib import Path\nimport subprocess, sys, time\n" "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(400)'])\n" "ready = Path(sys.argv[1]).with_suffix('.tmp')\nready.write_text(str(child.pid), encoding='ascii')\n" "ready.replace(sys.argv[1])\ntime.sleep(400)\n", encoding="utf-8")
        real_popen, owned, kernel, child_handle = subprocess.Popen, set(), ctypes.WinDLL("kernel32", use_last_error=True), None
        kernel.OpenProcess.restype = ctypes.c_void_p
        self.addCleanup(lambda: [real_popen(["taskkill", "/PID", str(p), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(timeout=CHILD_LIMIT) for p in owned])
        def popen(cmd, *args, **kwargs):
            if Path(cmd[0]).name != "ModOrganizer.exe":
                return real_popen(cmd, *args, **kwargs)
            proc = real_popen([sys.executable, str(parent), str(marker)], cwd=self.base)
            owned.add(proc.pid)
            wait = proc.wait
            def expire(timeout=None):
                nonlocal child_handle
                deadline = time.monotonic() + CHILD_LIMIT
                raw = None
                while time.monotonic() < deadline:
                    if marker.is_file():
                        try:
                            raw = marker.read_text(encoding="ascii")
                            break
                        except PermissionError:
                            pass
                    time.sleep(0.01)
                self.assertTrue(raw is not None, "authored child did not start")
                cpid = int(raw)
                owned.add(cpid)
                child_handle = kernel.OpenProcess(0x00100000, False, cpid)
                self.assertTrue(child_handle)
                self.addCleanup(kernel.CloseHandle, ctypes.c_void_p(child_handle))
                self.assertEqual(258, kernel.WaitForSingleObject(ctypes.c_void_p(child_handle), 0))
                proc.wait = wait
                raise subprocess.TimeoutExpired(cmd, timeout)
            proc.wait = expire
            return proc
        with mock.patch.object(modops.subprocess, "Popen", side_effect=popen), self.assertRaises(modops.ModopsError):
            modops.run_mo2_generator(self.ctx, self.base / "unused.exe", [], "authored fixture")
        self.assertEqual(0, kernel.WaitForSingleObject(ctypes.c_void_p(child_handle), 5000), "generator grandchild survived the owned-tree timeout cleanup")
