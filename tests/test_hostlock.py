"""Host lock: a live holder blocks a second one, a dead holder's lock is cleared, children inherit
the token, LLM servers are matched by image name, and a launch needs RAM and VRAM headroom."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops  # noqa: F401  (puts tools/ on sys.path)
import modops_hostlock as hl
from modops_shared import owner_record


class HostLockTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="hostlock-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = self.dir / "host.lock"
        patch = mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.path)})
        patch.start()
        self.addCleanup(patch.stop)
        for key in (hl.TOKEN_ENV,):
            os.environ.pop(key, None)

    def test_live_holder_blocks_second_holder(self):
        self.path.write_text(json.dumps({**owner_record(), "purpose": "other", "token": "t1"}))
        with self.assertRaisesRegex(hl.HostLockError, "busy"):
            with hl.held("second", timeout=0.1, poll=0.02):
                self.fail("second holder must not enter")
        self.assertTrue(self.path.exists())  # the live holder's lock is untouched

    def test_dead_holder_lock_is_cleared(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.path.write_text(json.dumps({"pid": dead.pid, "start": None, "purpose": "gone",
                                         "token": "old"}))
        with hl.held("fresh", timeout=5, poll=0.02) as token:
            self.assertEqual(json.loads(self.path.read_text())["token"], token)
        self.assertFalse(self.path.exists())  # released by its own holder

    def test_child_inherits_token_without_retaking(self):
        with hl.held("suite") as token:
            os.environ[hl.TOKEN_ENV] = token
            try:
                with hl.held("child", timeout=0.1, poll=0.02) as inner:
                    self.assertEqual(inner, token)
            finally:
                os.environ.pop(hl.TOKEN_ENV, None)
        self.assertFalse(self.path.exists())

    def test_llm_servers_matched_by_image_name(self):
        listing = ('"abyss.exe","101","Console","1","131,000 K"\n'
                   '"llama-server.exe","202","Console","1","9 K"\n'
                   '"Delta-Inference.exe","303","Console","1","4 K"\n'
                   '"explorer.exe","404","Console","1","1 K"\n')
        self.assertEqual(hl.llm_pids_from_tasklist(listing), [101, 202, 303])

    def test_launch_refused_without_headroom(self):
        with mock.patch.object(hl, "stop_llm_servers", return_value=[101]), \
                mock.patch.object(hl, "free_ram_bytes", return_value=10 * 1024 ** 3), \
                mock.patch.object(hl, "free_vram_mib", return_value=30 * 1024):
            with self.assertRaisesRegex(hl.HostLockError, "free RAM 10.0 GB"):
                hl.guard_game_launch()
        with mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
                mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024 ** 3), \
                mock.patch.object(hl, "free_vram_mib", return_value=24 * 1024):
            hl.guard_game_launch()  # exactly at both floors passes


if __name__ == "__main__":
    unittest.main()
