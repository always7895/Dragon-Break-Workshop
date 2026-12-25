"""W20 X8: host lock truth, a launch floor for every PC, GPU guard for play from MO2, first-run plugin and CI trigger."""
import contextlib, io, json, os, random, re, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT
import modops_bootstrap as boot, modops_hostlock as hl
from modops_shared import owner_record

GB = 1 << 30

class HostLockTruth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="x8-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "host.lock"
        env = mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(hl.TOKEN_ENV, None)

    def test_no_clock_makes_a_living_holder_dead(self):
        self.path.write_text(json.dumps({**owner_record(), "purpose": "game test", "token": "t"}), encoding="utf-8")
        rng = random.Random(20261223)
        for step in (0, 649, *(rng.uniform(-9e8, 9e8) for _ in range(30))):
            with self.subTest(step=step), mock.patch.object(hl, "_boot_time", return_value=self.path.stat().st_mtime + step):
                self.assertIs(False, hl._dead_record(self.path))
        gone = {"pid": os.getpid(), "start": 1, "purpose": "x", "token": "t"}  # the PID was reused
        self.path.write_text(json.dumps(gone), encoding="utf-8")
        self.assertEqual(gone, hl._dead_record(self.path))

    def test_a_waiting_lock_names_its_holder_once_in_chinese(self):
        self.path.write_text(json.dumps({**owner_record(), "purpose": "ci-suite", "token": "t"}), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stderr(out), self.assertRaisesRegex(hl.HostLockError, "host lock busy"), hl.held("go", timeout=0.2, poll=0.02): self.fail("must wait")
        self.assertRegex(out.getvalue(), r"\A\[hostlock\] 等待另一個工作結束：ci-suite（最多 \d+ 分鐘）\n\Z")

    def test_a_suite_runs_beside_a_long_go_but_never_beside_the_game(self):
        """2026-12-24: CI waited behind a go of several hours and would have failed without running one test."""
        self.path.write_text(json.dumps({**owner_record(), "purpose": "modops go", "token": "t"}), encoding="utf-8")
        log, run = [], lambda *flags: hl._main(["run", "--timeout", "0", *flags, "ci-suite", "--", "cmd", "/c", "exit 7"])
        done = lambda cmd, **kw: log.append(kw["creationflags"] & hl.subprocess.BELOW_NORMAL_PRIORITY_CLASS) or mock.Mock(returncode=7)  # low priority starved it beside xLODGen
        with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(hl.time, "sleep", side_effect=log.append), mock.patch.object(hl.subprocess, "run", side_effect=done), \
             mock.patch.object(hl, "skyrim_live", side_effect=[True, True, False]): self.assertEqual((3, 7), (run(), run("--beside")))
        self.assertEqual(([15, 15, 0], "t"), (log, json.loads(self.path.read_text(encoding="utf-8"))["token"]))

class LaunchFloor(unittest.TestCase):
    def test_every_pc_can_reach_its_own_floor(self):
        for ram, vram in [(189, 32), (32, 16), (64, 24), (16, 8), *((random.Random(i).randint(8, 512), random.Random(-i).randint(4, 96)) for i in range(40))]:
            need_ram, need_vram = hl.launch_floor(ram * GB, vram * 1024)
            with self.subTest(ram=ram, vram=vram):
                self.assertTrue(0 < need_ram <= min(hl.RAM_MIN_BYTES, ram * GB // 2) and 0 < need_vram <= min(hl.VRAM_MIN_MIB, vram * 768))
                with mock.patch.object(hl, "stop_llm_servers", return_value=[]), mock.patch.object(hl, "launch_floor", return_value=(need_ram, need_vram)), \
                     mock.patch.object(hl, "free_ram_bytes", return_value=need_ram), mock.patch.object(hl, "free_vram_mib", return_value=need_vram): hl.guard_game_launch()
        self.assertEqual((64 * GB, 24 * 1024), hl.launch_floor(189 * GB, 32 * 1024))  # the owner's PC keeps the measured floor

    def test_other_vendors_are_read_through_dxgi(self):
        with mock.patch.object(hl, "run_hidden", side_effect=FileNotFoundError("nvidia-smi")), mock.patch.object(hl, "query_dxgi_vram_usage", return_value=(15 * GB, 16 * GB)):
            self.assertEqual((15 * 1024, 16 * 1024), (hl.free_vram_mib(), hl._vram_mib("total", 1)))

    def test_the_numbers_are_shown_before_the_downloads(self):
        src = (ROOT / "tools/modops_bootstrap.py").read_text(encoding="utf-8").split("    def prepare(self):", 1)[1]
        self.assertLess(src.index("self.check_pc()"), src.index("self.ops.provision_host("))
        self.assertEqual([], [k for k, v in boot.owner_texts()["steps"].items() if not re.search("[\u4e00-\u9fff]", v)])  # every owner step is readable

class PlayGuard(unittest.TestCase):
    def play(self, live, comfy, listing=""):
        log, live = [], iter([*live, False])
        with mock.patch.object(hl, "skyrim_live", side_effect=lambda: next(live)), mock.patch.object(hl.time, "sleep"), \
             mock.patch.object(hl, "handoff_gpu_to_skyrim", side_effect=lambda port: log.append("ollama")), mock.patch.object(hl, "_tasklist_csv", return_value=listing), \
             mock.patch.object(hl, "_cpu_only_llm_pids", return_value=set()), mock.patch.object(hl, "terminate_tree", side_effect=lambda pid, **kw: log.append(pid)), \
             mock.patch.object(hl, "stop_abyss", return_value="abyss stop exit 1"), mock.patch.object(hl, "write_json"), \
             mock.patch.object(hl, "stop_comfy", side_effect=lambda: log.append("comfy") or comfy.pop(0)), mock.patch.object(hl, "resume_llm_servers", side_effect=lambda **kw: log.append("resume")), \
             mock.patch.object(hl, "comfy_online", return_value=True), mock.patch.object(hl, "_stop_studio_service", side_effect=lambda *a: log.append(a)), mock.patch.object(hl, "lock_path", return_value=self.lock):
            self.assertEqual(0, hl.guard_play())
        return log

    def test_frees_the_gpu_asks_a_refusing_program_again_and_gives_it_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.lock = Path(tmp) / "host.lock"
            listing = '"abyss.exe","11","","",""\n"llama-server.exe","22","","",""\n'
            want = [33, "ollama", "comfy", 33, "ollama", "comfy", "resume", ("comfy", "start")]  # only basalt (33) and ComfyUI can be started again; 11 and 22 stay and are named
            self.assertEqual(want, self.play([True] * 4, ["comfy stop exit 1", "stopped comfy"], listing + '"basalt.exe","33","","",""\n'))
            self.assertEqual(["resume"], self.play([], []))
            for purpose, log in (("modops go", []), ("suite", ["ollama", "comfy", "resume", ("comfy", "start")])):  # a go owns its game; a suite does not keep the GPU from the owner
                self.lock.write_text(json.dumps({**owner_record(), "token": "t", "purpose": purpose}), encoding="utf-8")
                self.assertEqual(log, self.play([True], ["stopped comfy"]))
            with mock.patch.object(hl, "guard_play", return_value=0): self.assertEqual(0, hl._main(["play"]))

class RepositoryWiring(unittest.TestCase):
    def test_workflows_and_first_run_plugin(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertTrue("runs-on: windows-latest" in ci and "pull_request" not in ci)
        steps = lambda text: text[text.index("- name: Provision pinned portable Python"):].split("- name: Build SHA")[0].replace("release-suite", "ci-suite").rstrip()
        self.assertEqual(steps(ci), steps((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")))  # a release proves exactly what CI proved
        src = (ROOT / "tools/first_run/ModOpsFirstRun.cpp").read_text(encoding="utf-8")
        self.assertRegex(src, r"static bool closed = false;\s+if \(closed\) return;")
        self.assertIn("PrepareSurvival(); CloseImeOnce();", src)
        self.assertIn(b"FIRST_RUN_IME_", (ROOT / "tools/first_run/dist/ModOpsFirstRun.dll").read_bytes())

if __name__ == "__main__": unittest.main()
