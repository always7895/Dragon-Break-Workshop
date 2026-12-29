import contextlib, io, json, os, random, re, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, po, rbytes, rjson, rtxt, wjson, ae, at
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
        wjson(self.path, {**owner_record(), "purpose": "game test", "token": "t"})
        rng = random.Random(20261223)
        for step in (0, 649, *(rng.uniform(-9e8, 9e8) for _ in range(30))):
            with self.subTest(step=step), po(hl, "_boot_time", self.path.stat().st_mtime + step):
                self.assertIs(False, hl._dead_record(self.path))
        gone = {"pid": os.getpid(), "start": 1, "purpose": "x", "token": "t"}  # the PID was reused
        wjson(self.path, gone)
        ae(gone, hl._dead_record(self.path))

    def test_a_waiting_lock_names_its_holder_once_in_chinese(self):
        wjson(self.path, {**owner_record(), "purpose": "ci-suite", "token": "t"})
        out = io.StringIO()
        with contextlib.redirect_stderr(out), self.assertRaisesRegex(hl.HostLockError, "host lock busy"), hl.held("go", timeout=0.2, poll=0.02): self.fail("must wait")
        self.assertRegex(out.getvalue(), r"\A\[hostlock\] 等待另一個工作結束：ci-suite（最多 \d+ 分鐘）\n\Z")

    def test_a_suite_runs_beside_a_long_go_but_never_beside_the_game(self):
        wjson(self.path, {**owner_record(), "purpose": "modops go", "token": "t"})
        log, run = [], lambda *flags: hl._main(["run", "--timeout", "0", *flags, "ci-suite", "--", "cmd", "/c", "exit 7"])
        done = lambda cmd, **kw: log.append(kw["creationflags"] & hl.subprocess.BELOW_NORMAL_PRIORITY_CLASS) or mock.Mock(returncode=7)  # low priority starved it beside xLODGen
        with contextlib.redirect_stderr(io.StringIO()), po(hl.time, "sleep", se=log.append), po(hl.subprocess, "run", se=done), \
             po(hl, "skyrim_live", se=[True, True, False]): ae((3, 7), (run(), run("--beside")))
        ae(([15, 15, 0], "t"), (log, rjson(self.path)["token"]))

class LaunchFloor(unittest.TestCase):
    def test_every_pc_can_reach_its_own_floor(self):
        for ram, vram in [(189, 32), (32, 16), (64, 24), (16, 8), *((random.Random(i).randint(8, 512), random.Random(-i).randint(4, 96)) for i in range(40))]:
            need_ram, need_vram = hl.launch_floor(ram * GB, vram * 1024)
            with self.subTest(ram=ram, vram=vram):
                at(0 < need_ram <= min(hl.RAM_MIN_BYTES, ram * GB // 2) and 0 < need_vram <= min(hl.VRAM_MIN_MIB, vram * 768))
                with po(hl, "stop_llm_servers", []), po(hl, "launch_floor", (need_ram, need_vram)), \
                     po(hl, "free_ram_bytes", need_ram), po(hl, "free_vram_mib", need_vram): hl.guard_game_launch()
        ae((64 * GB, 24 * 1024), hl.launch_floor(189 * GB, 32 * 1024))  # the owner's PC keeps the measured floor

    def test_other_vendors_are_read_through_dxgi(self):
        with po(hl, "run_hidden", se=FileNotFoundError("nvidia-smi")), po(hl, "query_dxgi_vram_usage", (15 * GB, 16 * GB)):
            ae((15 * 1024, 16 * 1024), (hl.free_vram_mib(), hl._vram_mib("total", 1)))

    def test_the_numbers_are_shown_before_the_downloads(self):
        src = rtxt(ROOT / "tools/modops_bootstrap.py").split("    def prepare(self):", 1)[1]
        self.assertLess(src.index("self.check_pc()"), src.index("self.ops.provision_host("))
        ae([], [k for k, v in boot.owner_texts()["steps"].items() if not re.search("[\u4e00-\u9fff]", v)])  # every owner step is readable

class PlayGuard(unittest.TestCase):
    def play(self, live, comfy, listing=""):
        log, live = [], iter([*live, False])
        with po(hl, "skyrim_live", se=lambda: next(live)), po(hl.time, "sleep"), \
             po(hl, "handoff_gpu_to_skyrim", se=lambda port: log.append("ollama")), po(hl, "_tasklist_csv", listing), \
             po(hl, "_cpu_only_llm_pids", set()), po(hl, "terminate_tree", se=lambda pid, **kw: log.append(pid)), \
             po(hl, "stop_abyss", "abyss stop exit 1"), po(hl, "write_json"), \
             po(hl, "stop_comfy", se=lambda: log.append("comfy") or comfy.pop(0)), po(hl, "resume_llm_servers", se=lambda **kw: log.append("resume")), \
             po(hl, "comfy_online", True), po(hl, "_stop_studio_service", se=lambda *a: log.append(a)), po(hl, "lock_path", self.lock):
            ae(0, hl.guard_play())
        return log

    def test_frees_the_gpu_asks_a_refusing_program_again_and_gives_it_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.lock = Path(tmp) / "host.lock"
            listing = '"abyss.exe","11","","",""\n"llama-server.exe","22","","",""\n'
            want = [33, "ollama", "comfy", 33, "ollama", "comfy", "resume", ("comfy", "start")]  # only basalt (33) and ComfyUI can be started again; 11 and 22 stay and are named
            ae((want, ['resume']),
                (self.play([True] * 4, ['comfy stop exit 1', 'stopped comfy'], listing + '"basalt.exe","33","","",""\n'), self.play([], [])))
            for purpose, log in (("modops go", []), ("suite", ["ollama", "comfy", "resume", ("comfy", "start")])):  # a go owns its game; a suite does not keep the GPU from the owner
                wjson(self.lock, {**owner_record(), "token": "t", "purpose": purpose})
                ae(log, self.play([True], ["stopped comfy"]))
            with po(hl, "guard_play", 0): ae(0, hl._main(["play"]))

class RepositoryWiring(unittest.TestCase):
    def test_workflows_and_first_run_plugin(self):
        ci = rtxt(ROOT / ".github/workflows/ci.yml")
        at("runs-on: windows-latest" in ci and "pull_request" not in ci)
        steps = lambda text: text[text.index("- name: Provision pinned portable Python"):].split("- name: Build SHA")[0].replace("release-suite", "ci-suite").rstrip()
        ae(steps(ci), steps(rtxt(ROOT / ".github/workflows/release.yml")))  # a release proves exactly what CI proved
        src = rtxt(ROOT / "tools/first_run/ModOpsFirstRun.cpp")
        self.assertRegex(src, r"static bool closed = false;\s+if \(closed\) return;")
        at(
            ("PrepareSurvival(); CloseImeOnce();") in (src) and (b"FIRST_RUN_IME_") in (rbytes(ROOT / "tools/first_run/dist/ModOpsFirstRun.dll"))
        )
