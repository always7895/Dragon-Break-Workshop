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

    def test_empty_lock_is_dead_after_grace_and_live_lock_survives_takeover(self):
        self.path.write_bytes(b"")  # owner died between O_EXCL create and the JSON dump
        with self.assertRaisesRegex(hl.HostLockError, "busy"), hl.held("young", timeout=0.1, poll=0.02):
            self.fail("an empty lock younger than the grace stays")
        os.utime(self.path, (1, 1))
        with hl.held("after-empty", timeout=2, poll=0.02) as token:
            self.assertEqual(token, json.loads(self.path.read_text())["token"])
        live = {**owner_record(), "purpose": "live", "token": "t2"}
        self.path.write_text(json.dumps(live))
        with mock.patch.object(hl, "_dead_record", side_effect=[{"pid": 1}, False, False]), \
                self.assertRaisesRegex(hl.HostLockError, "busy"), hl.held("racer", timeout=0, poll=0.01):
            self.fail("a waiter that judged an older record dead must not take a live lock")
        self.assertEqual(live, json.loads(self.path.read_text()))
        self.assertEqual([self.path], list(self.dir.iterdir()))

    @unittest.skipUnless(os.name == "nt", "named mutex guard is Windows-only")
    def test_third_creator_waits_out_the_takeover_rename_gap(self):
        import threading
        self.path.write_text(json.dumps({"pid": 2**31 - 7, "start": "gone", "token": "dead"}))
        os.utime(self.path, (1, 1))
        real_replace, seen = os.replace, []
        def third():
            with hl._guard(self.path): seen.append(hl._try_create(self.path, "third", "t3"))
        def replace(src, dst):
            real_replace(src, dst)
            (t := threading.Thread(target=third)).start()
            t.join(0.3)
            seen.append((t.is_alive(), self.path.exists()))  # blocked on the guard while path is missing
            self.thread = t
        try:
            with mock.patch.object(hl.os, "replace", side_effect=replace), hl.held("taker", timeout=0, poll=0.01) as token:
                self.thread.join(5)
                won = token == json.loads(self.path.read_text())["token"]
        except hl.HostLockError: won = False  # the third creator got the guard first: it holds, the taker is refused
        self.thread.join(5)
        self.assertEqual([(True, False), not won], seen)  # exactly one holder, and nobody saw the gap
        self.assertEqual([], list(self.dir.glob("*.stale")))

    def test_default_paths_share_the_lock_but_not_the_basalt_marker(self):
        self.assertEqual(self.dir / "resume-basalt.json", hl.basalt_resume_path())
        with mock.patch.dict(os.environ, {"PUBLIC": str(self.dir / "pub"), "LOCALAPPDATA": str(self.dir / "user")}):
            del os.environ[hl.LOCK_ENV]
            self.assertEqual(self.dir / ("pub" if os.name == "nt" else "user") / "Skyrim-ModOps" / "host.lock", hl.lock_path())
            self.assertEqual(self.dir / "user" / "Skyrim-ModOps" / "resume-basalt.json", hl.basalt_resume_path())
            if os.name == "nt":
                del os.environ["PUBLIC"]
                self.assertEqual(Path(r"C:\Users\Public\Skyrim-ModOps\host.lock"), hl.lock_path())

    def test_lock_from_before_this_boot_is_dead_even_when_its_pid_is_in_use(self):
        record = {**owner_record(), "start": "unknown", "token": "crashed"}  # the PID runs, its start time cannot be compared
        self.path.write_text(json.dumps(record))
        self.assertIs(False, hl._dead_record(self.path))
        now = self.path.stat().st_mtime
        with mock.patch.object(hl, "_boot_time", return_value=now + 1): self.assertIs(False, hl._dead_record(self.path))
        with mock.patch.object(hl, "_boot_time", return_value=now + 3):
            self.assertEqual(record, hl._dead_record(self.path))
        if os.name == "nt":
            self.assertLess(hl._boot_time(), now)
            os.utime(self.path, (hl._boot_time() - 60,) * 2)
            with hl.held("after-reboot", timeout=2, poll=0.02) as token: self.assertEqual(token, json.loads(self.path.read_text())["token"])
            self.assertEqual([], list(self.dir.iterdir()))

    @unittest.skipUnless(os.name == "nt", "named mutex guard is Windows-only")
    def test_global_mutex_opens_twice_with_the_shared_sddl_and_synchronizes(self):
        import ctypes
        from ctypes import wintypes
        k32, name = ctypes.WinDLL("kernel32", use_last_error=True), f"Global\\DBW-HostLock-test-{os.getpid()}"
        wait = hl.wapi(k32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
        release, close = (hl.wapi(k32, n, wintypes.BOOL, wintypes.HANDLE) for n in ("ReleaseMutex", "CloseHandle"))
        self.assertEqual({"0x100001"}, {ace.split(";")[2] for ace in hl.MUTEX_SDDL.split("(")[1:]})
        first = hl._create_mutex(k32, name)
        self.addCleanup(close, first)
        # a second process cannot enter until this one releases
        child = "import sys, ctypes; sys.path.insert(0, sys.argv[1]); import modops_hostlock as hl; from ctypes import wintypes as w\n" \
                "k = ctypes.WinDLL('kernel32', use_last_error=True); h = hl._create_mutex(k, sys.argv[2])\n" \
                "print(hl.wapi(k, 'WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)(h, 50))"
        run = lambda: subprocess.run([sys.executable, "-B", "-c", child, str(Path(hl.__file__).parent), name], capture_output=True, text=True, timeout=60).stdout.strip()
        self.assertEqual(0, wait(first, 0))
        try: self.assertEqual("258", run())  # WAIT_TIMEOUT
        finally: self.assertTrue(release(first))
        self.assertEqual("0", run())

    @unittest.skipUnless(os.name == "nt", "named mutex guard is Windows-only")
    def test_guard_is_global_and_fails_closed(self):
        real, names = hl._create_mutex, []
        with mock.patch.object(hl, "_create_mutex", side_effect=lambda k, n: names.append(n) or real(k, n)), hl._guard(self.path): pass
        self.assertRegex(names[0], r"^Global\\DBW-HostLock-[0-9a-f]{32}$")
        with mock.patch.object(hl, "MUTEX_SDDL", "D:P"), self.assertRaisesRegex(hl.HostLockError, "CreateMutexExW error 5"), hl._guard(self.path):  # a held handle keeps the name alive
            import ctypes
            hl._create_mutex(ctypes.WinDLL("kernel32", use_last_error=True), names[0])
        with mock.patch.object(hl, "MUTEX_SDDL", "bad"), self.assertRaisesRegex(hl.HostLockError, "SDDL error"), hl.held("x", timeout=0):
            self.fail("no guard, no lock")
        self.assertFalse(self.path.exists())

    def test_cli_timeout_reaches_held(self):
        for argv, want in ((["run", "suite", "--", "x"], 600), (["run", "--timeout", "1800", "suite", "--", "x", "--timeout", "5"], 1800)):
            with self.subTest(argv=argv), mock.patch.object(hl, "held") as held, mock.patch.object(hl.subprocess, "run", return_value=mock.Mock(returncode=7)) as run:
                self.assertEqual(7, hl._main(argv))
                held.assert_called_once_with("suite", timeout=want)
                self.assertEqual(argv[argv.index("--") + 2:], run.call_args.args[0][1:])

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
        rows = '"basalt.exe","303","Console","1","9 K"\n' + llama_row
        cim = mock.Mock(stdout="303 basalt.exe --gpu\n202 llama-server.exe -m nemotron-decision.gguf -ngl 0 --port 9931\n")
        with mock.patch.object(hl.os, "name", "nt"), mock.patch.object(hl, "_tasklist_csv", return_value=rows), mock.patch.object(hl, "run_hidden", return_value=cim) as rh, \
             mock.patch.object(hl, "terminate_tree") as tm3:
            self.assertEqual([303], hl.stop_llm_servers())  # GPU basalt evicted, CPU Nemotron (-ngl 0) spared
        tm3.assert_called_once_with(303, timeout=30)
        self.assertIn("ProcessId=303 OR ProcessId=202", rh.call_args[0][0][-1])
        with mock.patch.object(hl.os, "name", "nt"), mock.patch.object(hl, "run_hidden", side_effect=OSError("no powershell")):
            self.assertEqual(set(), hl._cpu_only_llm_pids([101, 202]))
        self.assertEqual(set(), hl._cpu_only_llm_pids([]))

    def test_unreadable_process_list_counts_as_a_live_game(self):
        import modops_stability as st
        for kw, want in (({"return_value": {7}}, True), ({"return_value": set()}, False), ({"side_effect": ValueError("no list")}, True)):
            with self.subTest(kw=kw), mock.patch.object(st, "skyrim_pids", **kw): self.assertIs(want, hl.skyrim_live())

    def test_soak_claims_gpu_and_ram_before_popen(self):
        from types import SimpleNamespace
        import modops_stability as st
        ctx = SimpleNamespace(mo2=self.dir, profile="P", profile_dir=self.dir, game=self.dir)
        with mock.patch.object(st, "skyrim_pids", return_value=set()), mock.patch.object(st, "latest_crash", return_value=None), \
                mock.patch.object(st, "require_desktop_lease", return_value=None), mock.patch.object(st, "START_COMMAND", ""), \
                mock.patch.object(st, "stop_owned_skyrim"), mock.patch.object(st.subprocess, "Popen") as popen, \
                mock.patch.object(modops, "game_launch_claim", side_effect=modops.ModopsError("need 24")) as claim:
            self.assertRaisesRegex(modops.ModopsError, "need 24", st.live_soak_probe, ctx)
        claim.assert_called_once_with(ctx)
        popen.assert_not_called()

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
