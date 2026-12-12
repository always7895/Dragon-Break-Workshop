"""Host lock: a live holder blocks a second one, a dead holder's lock is cleared, children inherit"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

from fixture import modops  # noqa: F401
import modops_hostlock as hl
from modops_shared import owner_record

class HostLockTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="hostlock-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = self.dir / "host.lock"
        p = mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.path)})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop(hl.TOKEN_ENV, None)

    def test_lock_holders_and_child_inheritance(self):
        self.path.write_text(json.dumps({**owner_record(), "purpose": "other", "token": "t1"}))
        with self.assertRaisesRegex(hl.HostLockError, "busy"), hl.held("second", timeout=0.1, poll=0.02):
            self.fail("second holder must not enter")
        self.assertTrue(self.path.exists())
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.path.write_text(json.dumps({"pid": dead.pid, "start": None, "purpose": "gone", "token": "old"}))
        with hl.held("fresh", timeout=5, poll=0.02) as token:
            self.assertEqual(json.loads(self.path.read_text())["token"], token)
        self.assertFalse(self.path.exists())
        with hl.held("suite") as token:
            os.environ[hl.TOKEN_ENV] = token
            try:
                with hl.held("child", timeout=0.1, poll=0.02) as inner:
                    self.assertEqual(inner, token)
            finally:
                os.environ.pop(hl.TOKEN_ENV, None)
        self.assertFalse(self.path.exists())

    def test_llm_servers_and_ram_headroom_guards(self):
        listing = '"abyss.exe","101","Console","1","131,000 K"\n"llama-server.exe","202","Console","1","9 K"\n"Delta-Inference.exe","303","Console","1","4 K"\n"explorer.exe","404","Console","1","1 K"\n'
        self.assertEqual(hl.llm_pids_from_tasklist(listing), [101, 202, 303])
        with mock.patch.object(hl, "LLM_RECLAIM_WAIT_S", 0), mock.patch.object(hl, "stop_llm_servers", return_value=[101]), \
             mock.patch.object(hl, "free_ram_bytes", return_value=10 * 1024**3), mock.patch.object(hl, "free_vram_mib", return_value=30 * 1024):
            with self.assertRaisesRegex(hl.HostLockError, "free RAM 10.0 GB"):
                hl.guard_game_launch()
        with mock.patch.object(hl, "stop_llm_servers", return_value=[]), mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024**3), mock.patch.object(hl, "free_vram_mib", return_value=24 * 1024):
            hl.guard_game_launch()
        with mock.patch.object(hl, "stop_llm_servers", return_value=[101]), mock.patch.object(hl, "free_ram_bytes", side_effect=[20 * 1024**3, 120 * 1024**3]) as ram, \
             mock.patch.object(hl, "free_vram_mib", return_value=30 * 1024), mock.patch.object(hl.time, "sleep") as sleep:
            hl.guard_game_launch()
        self.assertEqual(ram.call_count, 2)
        sleep.assert_called_once_with(2)
        abyss_row, llama_row = '"abyss.exe","101","Console","1","131,000 K"\n', '"llama-server.exe","202","Console","1","9 K"\n'
        with mock.patch.object(hl, "_tasklist_csv", side_effect=[abyss_row, ""]), \
             mock.patch.object(hl, "stop_abyss", return_value="stopped abyss") as sa, mock.patch.object(hl, "terminate_tree") as tm:
            self.assertEqual(hl.stop_llm_servers(), [101])
        sa.assert_called_once()
        tm.assert_not_called()
        with mock.patch.object(hl, "_tasklist_csv", side_effect=[abyss_row + llama_row, llama_row]), \
             mock.patch.object(hl, "stop_abyss", return_value="stopped abyss") as sa2, mock.patch.object(hl, "terminate_tree") as tm2:
            self.assertEqual(hl.stop_llm_servers(), [101, 202])
        import modops_stability as _st
        with mock.patch.object(hl.os, "name", "nt"), mock.patch.object(_st, "_toolhelp_processes", return_value={101: (1, "abyss.exe"), 202: (1, "llama-server.exe")}) as th:
            self.assertEqual([101, 202], hl.llm_pids_from_tasklist(hl._tasklist_csv()))
            th.assert_called_once_with(strict=True)
        with mock.patch.object(hl.os, "name", "nt"), mock.patch.object(_st, "_toolhelp_processes", side_effect=OSError("fail")), mock.patch.object(hl, "run_hidden", return_value=mock.Mock(stdout=abyss_row)) as rh:
            self.assertEqual([101], hl.llm_pids_from_tasklist(hl._tasklist_csv()))
            rh.assert_called_once()
        sa2.assert_called_once()
        tm2.assert_called_once_with(202, timeout=30)

    def test_comfy_vram_reclaim_retry_and_missing_settings(self):
        settings = self.dir / "local-settings.json"
        settings.write_text(json.dumps({"studio_root": "D:/studio", "studio_python": "py.exe"}))
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
             mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024**3), mock.patch.object(hl, "free_vram_mib", side_effect=[5800, 5800, 24 * 1024]), \
             mock.patch.object(hl.time, "sleep"), mock.patch.object(hl.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            hl.guard_game_launch()
        self.assertEqual((run.call_args.args[0], run.call_args.kwargs["cwd"], run.call_args.kwargs["timeout"]),
                         (["py.exe", "-X", "utf8", "-m", "studio.services", "stop", "comfy"], "D:/studio", 120))
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), mock.patch.object(hl, "stop_llm_servers", return_value=[]), \
             mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024**3), mock.patch.object(hl, "free_vram_mib", return_value=5800), \
             mock.patch.object(hl.time, "sleep"), mock.patch.object(hl.time, "monotonic", side_effect=[0, 0, 31]), \
             mock.patch.object(hl.subprocess, "run", return_value=mock.Mock(returncode=0)), self.assertRaisesRegex(hl.HostLockError, "free VRAM 5.7 GB.*stopped comfy"):
            hl.guard_game_launch()
        with mock.patch.object(hl, "stop_llm_servers", return_value=[]), mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024**3), \
             mock.patch.object(hl, "free_vram_mib", side_effect=[5800, 24 * 1024]), mock.patch.object(hl.time, "sleep") as sleep, \
             mock.patch.object(hl, "stop_comfy", side_effect=["comfy stop exit 1", "comfy stop exit 1", "stopped comfy"]) as stop:
            hl.guard_game_launch()
        self.assertEqual((stop.call_count, [c.args[0] for c in sleep.call_args_list[:2]]), (3, [hl.COMFY_BUSY_RETRY_S] * 2))
        with mock.patch.object(hl, "stop_llm_servers", return_value=[]), mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024**3), \
             mock.patch.object(hl, "free_vram_mib", return_value=900), mock.patch.object(hl.time, "sleep"), \
             mock.patch.object(hl, "stop_comfy", return_value="comfy stop exit 1") as stop2, self.assertRaisesRegex(hl.HostLockError, "comfy stop exit 1"):
            hl.guard_game_launch()
        self.assertEqual(stop2.call_count, hl.COMFY_BUSY_WAIT_S // hl.COMFY_BUSY_RETRY_S + 1)
        partial = self.dir / "partial.json"
        partial.write_text(json.dumps({"studio_root": "D:/studio"}))
        for st in (self.dir / "missing.json", partial):
            with self.subTest(settings=st.name), mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(st)}), \
                 mock.patch.object(hl, "stop_llm_servers", return_value=[]), mock.patch.object(hl, "free_ram_bytes", return_value=70 * 1024**3), \
                 mock.patch.object(hl, "free_vram_mib", return_value=5800), mock.patch.object(hl.subprocess, "run") as run2:
                with self.assertRaisesRegex(hl.HostLockError, "need 24") as ctx:
                    hl.guard_game_launch()
                run2.assert_not_called()
                self.assertNotIn("comfy", str(ctx.exception))
