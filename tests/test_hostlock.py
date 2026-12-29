import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

from fixture import CHILD_LIMIT, modops, pn, po, put, rjson, wjson, ae, af, at  # noqa: F401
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
        floor = po(hl, "launch_floor", (hl.RAM_MIN_BYTES, hl.VRAM_MIN_MIB))  # the PC running the tests must not decide
        floor.start()
        self.addCleanup(floor.stop)

    def test_lock_holders_and_child_inheritance(self):
        wjson(self.path, {**owner_record(), "purpose": "other", "token": "t1"})
        with self.assertRaisesRegex(hl.HostLockError, "busy"), hl.held("second", timeout=0.1, poll=0.02):
            self.fail("second holder must not enter")
        at(self.path.exists())
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        wjson(self.path, {"pid": dead.pid, "start": None, "purpose": "gone", "token": "old"})
        with hl.held("fresh", timeout=5, poll=0.02) as token:
            ae(rjson(self.path)["token"], token)
        af(self.path.exists())
        with hl.held("suite") as token:
            os.environ[hl.TOKEN_ENV] = token
            try:
                with hl.held("child", timeout=0.1, poll=0.02) as inner:
                    ae(inner, token)
            finally:
                os.environ.pop(hl.TOKEN_ENV, None)
        af(self.path.exists())

    def test_empty_lock_is_dead_after_grace_and_live_lock_survives_takeover(self):
        put(self.path, b"")  # owner died between O_EXCL create and the JSON dump
        with self.assertRaisesRegex(hl.HostLockError, "busy"), hl.held("young", timeout=0.1, poll=0.02):
            self.fail("an empty lock younger than the grace stays")
        os.utime(self.path, (1, 1))
        with hl.held("after-empty", timeout=2, poll=0.02) as token:
            ae(token, rjson(self.path)["token"])
        live = {**owner_record(), "purpose": "live", "token": "t2"}
        wjson(self.path, live)
        with po(hl, "_dead_record", se=[{"pid": 1}, False, False]), \
                self.assertRaisesRegex(hl.HostLockError, "busy"), hl.held("racer", timeout=0, poll=0.01):
            self.fail("a waiter that judged an older record dead must not take a live lock")
        ae((live, [self.path]), (rjson(self.path), list(self.dir.iterdir())))

    @unittest.skipUnless(os.name == "nt", "named mutex guard is Windows-only")
    def test_third_creator_waits_out_the_takeover_rename_gap(self):
        import threading
        wjson(self.path, {"pid": 2**31 - 7, "start": "gone", "token": "dead"})
        os.utime(self.path, (1, 1))
        real_replace = os.replace
        seen = []
        def third():
            with hl._guard(self.path): seen.append(hl._try_create(self.path, "third", "t3"))
        def replace(src, dst):
            real_replace(src, dst)
            (t := threading.Thread(target=third)).start()
            t.join(0.3)
            seen.append((t.is_alive(), self.path.exists()))  # blocked on the guard while path is missing
            self.thread = t
        try:
            with po(hl.os, "replace", se=replace), hl.held("taker", timeout=0, poll=0.01) as token:
                self.thread.join(5)
                won = token == json.loads(self.path.read_text())["token"]
        except hl.HostLockError: won = False  # the third creator got the guard first: it holds, the taker is refused
        self.thread.join(5)
        ae([(True, False), not won], seen)  # exactly one holder, and nobody saw the gap
        ae([], list(self.dir.glob("*.stale")))

    def test_default_paths_share_the_lock_but_not_the_basalt_marker(self):
        ae(self.dir / "resume-basalt.json", hl.basalt_resume_path())
        with mock.patch.dict(os.environ, {"PUBLIC": str(self.dir / "pub"), "LOCALAPPDATA": str(self.dir / "user")}):
            del os.environ[hl.LOCK_ENV]
            ae((self.dir / ('pub' if os.name == 'nt' else 'user') / 'Skyrim-ModOps/host.lock',
                self.dir / 'user/Skyrim-ModOps/resume-basalt.json'),
                (hl.lock_path(), hl.basalt_resume_path()))
            if os.name == "nt":
                del os.environ["PUBLIC"]
                ae(Path(r"C:\Users\Public\Skyrim-ModOps\host.lock"), hl.lock_path())

    def test_lock_from_before_this_boot_is_dead_even_when_its_pid_is_in_use(self):
        record = {**owner_record(), "start": "unknown", "token": "crashed"}  # the PID runs, its start time cannot be compared
        wjson(self.path, record)
        self.assertIs(False, hl._dead_record(self.path))
        now = self.path.stat().st_mtime
        with po(hl, "_boot_time", now + 1): self.assertIs(False, hl._dead_record(self.path))
        with po(hl, "_boot_time", now + 3):
            ae(record, hl._dead_record(self.path))
        if os.name == "nt":
            self.assertLess(hl._boot_time(), now)
            os.utime(self.path, (hl._boot_time() - 60,) * 2)
            with hl.held("after-reboot", timeout=2, poll=0.02) as token: ae(token, rjson(self.path)["token"])
            ae([], list(self.dir.iterdir()))

    @unittest.skipUnless(os.name == "nt", "named mutex guard is Windows-only")
    def test_global_mutex_opens_twice_with_the_shared_sddl_and_synchronizes(self):
        import ctypes
        from ctypes import wintypes
        k32, name = ctypes.WinDLL("kernel32", use_last_error=True), f"Global\\DBW-HostLock-test-{os.getpid()}"
        wait = hl.wapi(k32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
        release, close = (hl.wapi(k32, n, wintypes.BOOL, wintypes.HANDLE) for n in ("ReleaseMutex", "CloseHandle"))
        ae({"0x100001"}, {ace.split(";")[2] for ace in hl.MUTEX_SDDL.split("(")[1:]})
        first = hl._create_mutex(k32, name)
        self.addCleanup(close, first)
        # a second process cannot enter until this one releases
        child = "import sys, ctypes; sys.path.insert(0, sys.argv[1]); import modops_hostlock as hl; from ctypes import wintypes as w\n" \
                "k = ctypes.WinDLL('kernel32', use_last_error=True); h = hl._create_mutex(k, sys.argv[2])\n" \
                "print(hl.wapi(k, 'WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)(h, 50))"
        run = lambda: subprocess.run([sys.executable, "-B", "-c", child, str(Path(hl.__file__).parent), name], capture_output=True, text=True, timeout=CHILD_LIMIT).stdout.strip()
        ae(0, wait(first, 0))
        try: ae("258", run())  # WAIT_TIMEOUT
        finally: at(release(first))
        ae("0", run())

    @unittest.skipUnless(os.name == "nt", "named mutex guard is Windows-only")
    def test_guard_is_global_and_fails_closed(self):
        real = hl._create_mutex
        names = []
        with po(hl, "_create_mutex", se=lambda k, n: names.append(n) or real(k, n)), hl._guard(self.path): pass
        self.assertRegex(names[0], r"^Global\\DBW-HostLock-[0-9a-f]{32}$")
        with pn(hl, "MUTEX_SDDL", "D:P"), self.assertRaisesRegex(hl.HostLockError,
            "CreateMutexExW error 5"), hl._guard(self.path):  # a held handle keeps the name alive
            import ctypes
            hl._create_mutex(ctypes.WinDLL("kernel32", use_last_error=True), names[0])
        with pn(hl, "MUTEX_SDDL", "bad"), self.assertRaisesRegex(hl.HostLockError, "SDDL error"), hl.held("x", timeout=0):
            self.fail("no guard, no lock")
        af(self.path.exists())

    def test_cli_timeout_reaches_held(self):
        for argv, want in ((["run", "suite", "--", "x"], 600), (["run", "--timeout", "1800", "suite", "--", "x", "--timeout", "5"], 1800)):
            with self.subTest(argv=argv), po(hl, "held") as held, po(hl.subprocess, "run", mock.Mock(returncode=7)) as run:
                ae(7, hl._main(argv))
                held.assert_called_once_with("suite", timeout=want)
                ae(argv[argv.index("--") + 2:], run.call_args.args[0][1:])

    def test_llm_servers_and_ram_headroom_guards(self):
        listing = '"abyss.exe","101","Console","1","131,000 K"\n"llama-server.exe","202","Console","1","9 K"\n"Delta-Inference.exe","303","Console","1","4 K"\n"explorer.exe","404","Console","1","1 K"\n'
        ae(hl.llm_pids_from_tasklist(listing), [101, 202, 303])
        with pn(hl, "LLM_RECLAIM_WAIT_S", 0), po(hl, "stop_llm_servers", [101]), \
             po(hl, "free_ram_bytes", 10 * 1024**3), po(hl, "free_vram_mib", 30 * 1024):
            with self.assertRaisesRegex(hl.HostLockError, "free RAM 10.0 GB"):
                hl.guard_game_launch()
        with po(hl, "stop_llm_servers", []), po(hl, "free_ram_bytes", 70 * 1024**3), po(hl, "free_vram_mib", 24 * 1024):
            hl.guard_game_launch()
        with po(hl, "stop_llm_servers", [101]), po(hl, "free_ram_bytes", se=[20 * 1024**3, 120 * 1024**3]) as ram, \
             po(hl, "free_vram_mib", 30 * 1024), po(hl.time, "sleep") as sleep:
            hl.guard_game_launch()
        ae(ram.call_count, 2)
        sleep.assert_called_once_with(2)
        abyss_row = '"abyss.exe","101","Console","1","131,000 K"\n'
        llama_row = '"llama-server.exe","202","Console","1","9 K"\n'
        with po(hl, "_tasklist_csv", se=[abyss_row, ""]), po(hl, "_cpu_only_llm_pids", set()), \
             po(hl, "stop_abyss", "stopped abyss") as sa, po(hl, "terminate_tree") as tm:
            ae(hl.stop_llm_servers(), [101])
        sa.assert_called_once()
        tm.assert_not_called()
        with po(hl, "_tasklist_csv", se=[abyss_row + llama_row, llama_row]), po(hl, "_cpu_only_llm_pids", set()), \
             po(hl, "stop_abyss", "stopped abyss") as sa2, po(hl, "terminate_tree") as tm2:
            ae(hl.stop_llm_servers(), [101, 202])
        import modops_stability as _st
        with pn(hl.os, "name", "nt"), po(_st, "_toolhelp_processes", {101: (1, "abyss.exe"), 202: (1, "llama-server.exe")}) as th:
            ae([101, 202], hl.llm_pids_from_tasklist(hl._tasklist_csv()))
            th.assert_called_once_with(strict=True)
        with pn(hl.os, "name", "nt"), po(_st, "_toolhelp_processes", se=OSError("fail")), po(hl, "run_hidden", mock.Mock(stdout=abyss_row)) as rh:
            ae([101], hl.llm_pids_from_tasklist(hl._tasklist_csv()))
            rh.assert_called_once()
        sa2.assert_called_once()
        tm2.assert_called_once_with(202, timeout=30)
        rows = '"basalt.exe","303","Console","1","9 K"\n' + llama_row
        cim = mock.Mock(stdout="303 basalt.exe --gpu\n202 llama-server.exe -m nemotron-decision.gguf -ngl 0 --port 9931\n")
        with pn(hl.os, "name", "nt"), po(hl, "_tasklist_csv", rows), po(hl, "run_hidden", cim) as rh, \
             po(hl, "terminate_tree") as tm3:
            ae([303], hl.stop_llm_servers())  # GPU basalt evicted, CPU Nemotron (-ngl 0) spared
        tm3.assert_called_once_with(303, timeout=30)
        self.assertIn("ProcessId=303 OR ProcessId=202", rh.call_args[0][0][-1])
        with pn(hl.os, "name", "nt"), po(hl, "run_hidden", se=OSError("no powershell")):
            ae(set(), hl._cpu_only_llm_pids([101, 202]))
        ae(set(), hl._cpu_only_llm_pids([]))

    def test_unreadable_process_list_counts_as_a_live_game(self):
        import modops_stability as st
        for kw, want in (({"return_value": {7}}, True), ({"return_value": set()}, False), ({"side_effect": ValueError("no list")}, True)):
            with self.subTest(kw=kw), mock.patch.object(st, "skyrim_pids", **kw): self.assertIs(want, hl.skyrim_live())

    def test_comfy_vram_reclaim_retry_and_missing_settings(self):
        settings = self.dir / "local-settings.json"
        wjson(settings, {"studio_root": "D:/studio", "studio_python": "py.exe"})
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), po(hl, "stop_llm_servers", []), \
             po(hl, "free_ram_bytes", 70 * 1024**3), po(hl, "free_vram_mib", se=[5800, 5800, 24 * 1024]), \
             po(hl.time, "sleep"), po(hl.subprocess, "run", mock.Mock(returncode=0)) as run:
            hl.guard_game_launch()
        ae((run.call_args.args[0], run.call_args.kwargs["cwd"], run.call_args.kwargs["timeout"]),
                         (["py.exe", "-X", "utf8", "-m", "studio.services", "stop", "comfy"], "D:/studio", 120))
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings)}), po(hl, "stop_llm_servers", []), \
             po(hl, "free_ram_bytes", 70 * 1024**3), po(hl, "free_vram_mib", 5800), \
             po(hl.time, "sleep"), po(hl.time, "monotonic", se=[0, 0, 31]), \
             po(hl.subprocess, "run", mock.Mock(returncode=0)), self.assertRaisesRegex(hl.HostLockError, "free VRAM 5.7 GB.*stopped comfy"):
            hl.guard_game_launch()
        with po(hl, "stop_llm_servers", []), po(hl, "free_ram_bytes", 70 * 1024**3), \
             po(hl, "free_vram_mib", se=[5800, 24 * 1024]), po(hl.time, "sleep") as sleep, \
             po(hl, "stop_comfy", se=["comfy stop exit 1", "comfy stop exit 1", "stopped comfy"]) as stop:
            hl.guard_game_launch()
        ae((stop.call_count, [c.args[0] for c in sleep.call_args_list[:2]]), (3, [hl.COMFY_BUSY_RETRY_S] * 2))
        with po(hl, "stop_llm_servers", []), po(hl, "free_ram_bytes", 70 * 1024**3), \
             po(hl, "free_vram_mib", 900), po(hl.time, "sleep"), \
             po(hl, "stop_comfy", "comfy stop exit 1") as stop2, self.assertRaisesRegex(hl.HostLockError, "comfy stop exit 1"):
            hl.guard_game_launch()
        ae(stop2.call_count, hl.COMFY_BUSY_WAIT_S // hl.COMFY_BUSY_RETRY_S + 1)
        partial = self.dir / "partial.json"
        wjson(partial, {"studio_root": "D:/studio"})
        for st in (self.dir / "missing.json", partial):
            with self.subTest(settings=st.name), mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(st)}), \
                 po(hl, "stop_llm_servers", []), po(hl, "free_ram_bytes", 70 * 1024**3), \
                 po(hl, "free_vram_mib", 5800), po(hl.subprocess, "run") as run2:
                with self.assertRaisesRegex(hl.HostLockError, "need 24") as ctx:
                    hl.guard_game_launch()
                run2.assert_not_called()
                self.assertNotIn("comfy", str(ctx.exception))
