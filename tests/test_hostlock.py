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
        with mock.patch.object(hl, "LLM_RECLAIM_WAIT_S", 0), \
                mock.patch.object(hl, "stop_llm_servers", return_value=[101]), \
                mock.patch.object(hl, "free_ram_bytes", return_value=10 * 1024 ** 3), \
                mock.patch.object(hl, "free_vram_mib", return_value=30 * 1024):
            with self.assertRaisesRegex(hl.HostLockError, "free RAM 10.0 GB"):
                hl.guard_game_launch()
        with mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
                mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024 ** 3), \
                mock.patch.object(hl, "free_vram_mib", return_value=24 * 1024):
            hl.guard_game_launch()  # exactly at both floors passes

    def test_low_vram_stops_comfy_then_launch_allowed_when_freed(self):
        settings = self.dir / "local-settings.json"
        settings.write_text(json.dumps({"studio_root": "D:/studio", "studio_python": "py.exe"}))
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), \
                mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
                mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024 ** 3), \
                mock.patch.object(hl, "free_vram_mib", side_effect=[5800, 5800, 24 * 1024]), \
                mock.patch.object(hl.time, "sleep"), \
                mock.patch.object(hl.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            hl.guard_game_launch()  # VRAM recovers on the second poll
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["py.exe", "-X", "utf8", "-m", "studio.services", "stop", "comfy"])
        self.assertEqual(run.call_args.kwargs["cwd"], "D:/studio")
        self.assertEqual(run.call_args.kwargs["timeout"], 120)

    def test_comfy_not_freed_refuses_with_evidence(self):
        settings = self.dir / "local-settings.json"
        settings.write_text(json.dumps({"studio_root": "D:/studio", "studio_python": "py.exe"}))
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), \
                mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
                mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024 ** 3), \
                mock.patch.object(hl, "free_vram_mib", return_value=5800), \
                mock.patch.object(hl.time, "sleep"), \
                mock.patch.object(hl.time, "monotonic", side_effect=[0, 0, 31]), \
                mock.patch.object(hl.subprocess, "run", return_value=mock.Mock(returncode=0)):
            with self.assertRaisesRegex(hl.HostLockError, "free VRAM 5.7 GB.*stopped comfy"):
                hl.guard_game_launch()

    def test_comfy_busy_is_retried_until_stopped_or_bound(self):
        free = [5800, 24 * 1024]
        common = (mock.patch.object(hl, "stop_llm_servers", return_value=[]),
                  mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024 ** 3))
        with common[0], common[1], mock.patch.object(hl, "free_vram_mib", side_effect=free),                 mock.patch.object(hl.time, "sleep") as sleep,                 mock.patch.object(hl, "stop_comfy", side_effect=["comfy stop exit 1", "comfy stop exit 1", "stopped comfy"]) as stop:
            hl.guard_game_launch()
        self.assertEqual(stop.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list[:2]], [hl.COMFY_BUSY_RETRY_S] * 2)
        with common[0], common[1], mock.patch.object(hl, "free_vram_mib", return_value=900),                 mock.patch.object(hl.time, "sleep"),                 mock.patch.object(hl, "stop_comfy", return_value="comfy stop exit 1") as stop:
            with self.assertRaisesRegex(hl.HostLockError, "comfy stop exit 1"):
                hl.guard_game_launch()
        self.assertEqual(stop.call_count, hl.COMFY_BUSY_WAIT_S // hl.COMFY_BUSY_RETRY_S + 1)

    def test_no_comfy_call_without_studio_settings(self):
        partial = self.dir / "partial.json"
        partial.write_text(json.dumps({"studio_root": "D:/studio"}))  # no studio_python
        for settings in (self.dir / "missing.json", partial):
            with self.subTest(settings=settings.name), \
                    mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), \
                    mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
                    mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024 ** 3), \
                    mock.patch.object(hl, "free_vram_mib", return_value=5800), \
                    mock.patch.object(hl.subprocess, "run") as run:
                with self.assertRaisesRegex(hl.HostLockError, "need 24") as ctx:
                    hl.guard_game_launch()
                run.assert_not_called()
                self.assertNotIn("comfy", str(ctx.exception))

    def test_stop_llm_servers_stops_abyss_via_studio_before_terminate(self):
        abyss_row = '"abyss.exe","101","Console","1","131,000 K"\n'
        llama_row = '"llama-server.exe","202","Console","1","9 K"\n'
        with mock.patch.object(hl.subprocess, "run", side_effect=[mock.Mock(stdout=abyss_row), mock.Mock(stdout="")]), \
                mock.patch.object(hl, "stop_abyss", return_value="stopped abyss") as stop_abyss, \
                mock.patch.object(hl, "terminate_tree") as term:
            self.assertEqual(hl.stop_llm_servers(), [101])
        stop_abyss.assert_called_once()
        term.assert_not_called()
        with mock.patch.object(hl.subprocess, "run", side_effect=[mock.Mock(stdout=abyss_row + llama_row), mock.Mock(stdout=llama_row)]), \
                mock.patch.object(hl, "stop_abyss", return_value="stopped abyss") as stop_abyss, \
                mock.patch.object(hl, "terminate_tree") as term:
            self.assertEqual(hl.stop_llm_servers(), [101, 202])
        stop_abyss.assert_called_once()
        term.assert_called_once_with(202, timeout=30)

    def test_guard_game_launch_waits_for_ram_reclaim_after_llm_stop(self):
        with mock.patch.object(hl, "stop_llm_servers", return_value=[101]), \
                mock.patch.object(hl, "free_ram_bytes", side_effect=[20 * 1024 ** 3, 120 * 1024 ** 3]) as ram, \
                mock.patch.object(hl, "free_vram_mib", return_value=30 * 1024), \
                mock.patch.object(hl.time, "sleep") as sleep:
            hl.guard_game_launch()
        self.assertEqual(ram.call_count, 2)
        sleep.assert_called_once_with(2)


if __name__ == "__main__":
    unittest.main()
