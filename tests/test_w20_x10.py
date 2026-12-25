"""W2-X10: the test suite itself, the rollback and gate lines A13 found untested, and the hidden probes of T1 (restore) and T2 (verdicts)."""
import ast, contextlib, io, json, os, random, re, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture
from fixture import CHILD_LIMIT, FakeMO2, HostProbe, go_stubs, modops, put, zip_file
from _helpers import group, plugin_bytes
import modops_combat_qa as cq, modops_hostlock as hl, modops_models as models, modops_stability as st, modops_vision as vision, modops_worldqa as wq
import test_smoke_worldqa as _wq, test_t8a_combat_qa as _t8a
from test_formal_invariants_proofs import _env

TESTS = sorted(Path(__file__).parent.glob("test_*.py"))

def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a, **k)


class SuiteItself(unittest.TestCase):
    def test_a_test_sees_its_own_programs_and_never_the_owners(self):
        foreign = {4: (1, "ModOrganizer.exe"), 5: (4, "SkyrimSE.exe"), 6: (1, "ollama.exe"), os.getpid(): (1, "python.exe"), 7: (os.getpid(), "tool.exe"), 8: (7, "SkyrimSE.exe")}
        with mock.patch.object(fixture, "_real_processes", lambda *, strict=False: dict(foreign)):
            self.assertEqual({os.getpid(), 7, 8}, set(st._toolhelp_processes(strict=True)))
            del foreign[8]
            self.assertEqual([False] * 4, [modops.skyrim_running(), wq.mo2_running(), hl.skyrim_live(), models.skyrim_live()])
        self.assertEqual((0, 64 * 2**30), (st._u32().GetForegroundWindow(), hl._ram("total_phys")))
        for probe in (lambda: st._u32().SendInput, lambda: subprocess.run(["nvidia-smi"]), hl.free_vram_mib):
            with self.subTest(probe=probe), self.assertRaises(HostProbe): probe()
    def test_a_thread_that_looks_at_the_programs_opens_the_pc_for_no_other(self):
        inside, done, table = threading.Event(), threading.Event(), {4: (1, "ModOrganizer.exe"), os.getpid(): (1, "python.exe")}
        def slow(*, strict=False):
            if threading.current_thread() is other: inside.set(), done.wait(20)
            return dict(table)
        other = threading.Thread(target=lambda: st._toolhelp_processes(strict=True))
        with mock.patch.object(fixture, "_real_processes", slow):
            other.start()
            try: self.assertEqual((True, {os.getpid()}, False), (inside.wait(20), set(st._toolhelp_processes(strict=True)), wq.mo2_running()))
            finally: done.set(), other.join()
            with fixture.real_host(): self.assertTrue(wq.mo2_running())  # opened on purpose it shows everything
    def test_no_test_can_list_change_or_delete_the_owners_files(self):
        own, out = Path(self.enterContext(tempfile.TemporaryDirectory())), next(p for p in (fixture.OWNER_HOME / "Downloads", Path("C:/ProgramData")) if fixture._outside(p, fixture.READ_FOLDERS))  # the home of a service account lies in the readable Windows folder
        put(own / "a", "x").replace(own / "b"), (own / "b").unlink(), (own / "d").mkdir(), shutil.rmtree(own / "d")
        gone, inside = out / "x10-no-such-file.zip", own / "c"
        for name, act in {"list": lambda: os.listdir(out), "glob": lambda: list(out.glob("*")), "write": lambda: gone.write_text(""), "delete": gone.unlink, "folder": gone.mkdir, "tree": lambda: shutil.rmtree(gone),
                          "move in": lambda: os.replace(gone, inside), "move out": lambda: os.replace(put(inside), gone), "link": lambda: os.link(put(inside), gone)}.items():
            with self.subTest(name), self.assertRaises(HostProbe): act()
        self.assertEqual([False] * 2, [Path(os.environ[k]).exists() for k in ("MODOPS_LOCAL_SETTINGS", "MODOPS_BROWSER_DOWNLOADS")])  # what every child process gets
    def test_every_module_uses_the_quiet_pc_and_the_shared_child_limit(self):
        trees = {p.stem: ast.parse(p.read_text(encoding="utf-8-sig")) for p in TESTS}
        uses = {m: {a.name for n in ast.walk(t) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(t) if isinstance(n, ast.ImportFrom)} for m, t in trees.items()}
        reached, grown = {"fixture"}, True
        while grown: reached |= (grown := {m for m, names in uses.items() if names & reached} - reached)
        self.assertEqual([], sorted(set(trees) - reached))
        def first(tree):  # what comes first in a file: the quiet PC or the program, which copies names of the real one when it is loaded
            for n in tree.body:
                for name in ([a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else ()):
                    if name in reached or name.startswith("modops"): return name
        self.assertEqual({}, {m: name for m, t in trees.items() if m != "fixture" and (name := first(t)) and name not in reached})
        self.assertEqual(("modops", "fixture"), tuple(first(ast.parse(text)) for text in ("import os, modops\nimport fixture", "import os\nimport fixture, modops")))
        is_sp = lambda f: (isinstance(f, ast.Name) and f.id == "run_hidden") or (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "subprocess" and f.attr in ("run", "check_output"))
        short = [f"{m}:{n.lineno}" for m, t in trees.items() for n in ast.walk(t) if isinstance(n, ast.Call) and is_sp(n.func)
                 for k in n.keywords if k.arg == "timeout" and isinstance(k.value, ast.Constant) and k.value.value < CHILD_LIMIT]
        self.assertEqual([], short)
    def test_a_test_file_without_tests_is_a_mistake(self):
        empty = lambda text: not re.search(r"(?m)^[ ]+def test\w*\(", text)  # it would pass in silence: one wrong replacement cut 18 tests away
        self.assertEqual((True, False), (empty("import os\nFOREIGN = 1\n"), empty("class A:\n    def test_a(self): pass\n")))
        self.assertEqual([], [p.name for p in Path(__file__).parent.glob("test_*.py") if empty(p.read_text(encoding="utf-8"))])
    def test_a_second_suite_in_one_tree_says_that_it_waits(self):
        code = "import sys, pathlib, run_parallel as r; r._tree_lock(pathlib.Path(sys.argv[1])); print('IN', flush=True); sys.stdin.read()"
        start = lambda tree: self.enterContext(subprocess.Popen([sys.executable, "-B", "-c", code, tree], cwd=Path(__file__).parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
        first = start("one")
        self.assertEqual("IN\n", first.stdout.readline())
        second, other = start("one"), start("two")
        self.assertEqual(("[suite] another suite is running", "IN\n"), (second.stdout.readline()[:32], other.stdout.readline()))
        first.kill()
        self.assertEqual("IN\n", second.stdout.readline())


class WorldVerdicts(unittest.TestCase):
    WORLD = next(c for c in vars(_wq).values() if isinstance(c, type) and "_visits_run" in vars(c))
    def test_confirmed_defect_and_unrestored_history_demote_a_pass(self):
        defect = [{"code": "X", "repair": "cht", "captures": ["a", "b"]}]
        for name, kw, want in (("visual_blocking_defects", {"return_value": []}, "PASS"), ("visual_blocking_defects", {"return_value": defect}, "UNVERIFIED"), ("_restore_qa_history", {"side_effect": OSError("changed")}, "UNVERIFIED")):
            class World(self.WORLD):
                def run_probe(self, **probe):  # innermost: the helper patches the history restore itself
                    with mock.patch.object(wq, name, **kw): return super().run_probe(**probe)
            with self.subTest(name=name, want=want), contextlib.redirect_stdout(io.StringIO()): self.assertEqual(want, _env(self, World)._visits_run(left_after_menus=551.0)[0]["status"])


class RollbackAndGates(FakeMO2, unittest.TestCase):
    def test_go_snapshot_covers_the_game_root(self):
        class Stop(Exception): pass
        seen = {}
        def snap(ctx, **kw):
            seen.update(kw)
            raise Stop
        self.catalog([])
        with contextlib.ExitStack() as s:
            for p in (*go_stubs(self.base), mock.patch.object(modops, "snapshot", snap), mock.patch.object(modops, "file_version", return_value="1.7.104"), mock.patch.object(modops, "require_job_breakaway")): s.enter_context(p)
            self.assertRaises(Stop, quiet, modops.run_go, self.args)
        self.assertLessEqual({"skse64_loader.exe", "skse64_1_7_104.dll", "d3dx9_42.dll"}, set(seen.get("game_files", ())))
    def test_every_ini_comes_back(self):
        before = {n: put(self.ini / n, n).read_bytes() for n in ("Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini", "Mod.ini")}
        snap = quiet(modops.snapshot, self.ctx, include_profile=False)
        for n in before: put(self.ini / n, "changed")
        quiet(modops.restore, snap)
        self.assertEqual(before, {n: (self.ini / n).read_bytes() for n in before})
    def test_a_stale_override_is_put_back_before_any_generator_and_never_stops_them(self):
        self.catalog([])
        self.ctx.profile_dir.mkdir(parents=True)
        order = mock.Mock(**{"restore.side_effect": OSError("locked")})
        with mock.patch.object(wq, "restore_stale_overrides", order.restore), mock.patch.object(modops.autogen, "default_hooks", order.hooks), mock.patch.object(modops, "run_himbo_early", return_value=None):
            self.assertFalse(quiet(modops.run_autogen, self.ctx, []))
        self.assertEqual(["restore", "hooks"], [c[0] for c in order.mock_calls])
    def test_wrong_archive_baseline_and_plugin_limits_stop(self):
        arc = zip_file(self.base / "a.zip", {"A.esp": b"TES4"})
        with self.assertRaisesRegex(modops.ModopsError, "SHA256 mismatch"): modops.install_one(self.ctx, self.entry("A"), arc, expected_sha256="0" * 64)
        self.assertFalse((self.mo2 / "mods/A").exists())
        self.catalog([])
        names = ["A.esl", "B.esl", "C.esm", "D.esm"]
        for n in names: put(self.mo2 / "mods/M" / n, plugin_bytes([group("DIAL", b"")]))
        self.profile_files(modlist="+M\n", plugins="".join(f"*{n}\n" for n in names))
        for limits, over in (({"LIGHT_LIMIT": 2, "FULL_LIMIT": 2}, False), ({"LIGHT_LIMIT": 1}, True), ({"FULL_LIMIT": 1}, True)):
            with self.subTest(limits=limits), mock.patch.multiple(st, **limits): self.assertEqual(over, st.capacity(self.ctx)["over_capacity"])
        missing = {"ready": False, "blockers": [{"name": "Engine Fixes"}], "unverified": []}
        with mock.patch.object(st, "baseline_status", return_value=missing), self.assertRaisesRegex(modops.ModopsError, "stability baseline.*Engine Fixes"): modops.go_gates(SimpleNamespace(ctx=self.ctx, entries=[]))


class RestoreKeepsEverySave(FakeMO2, unittest.TestCase):
    """T1: a restore brings the profile back exactly and never drops a save."""
    def setUp(self):
        super().setUp()
        self.p = self.ctx.profile_dir
        self.profile_files(modlist="+Old\n", plugins="*Old.esp\n")
        self.old = (self.p / "modlist.txt").read_bytes()
        put(self.p / ".modops-minimal-profile.json", json.dumps({"schema": "modops.minimal-profile.v1", "profile": "Smoke"}))
        put(self.p / "saves/S0.ess", "S0")
        put(self.ini / "Skyrim.ini", "old")
        self.enterContext(mock.patch.object(modops, "FILL_LOCK_DELAY", 0))
    def files(self, saves): return {p.relative_to(self.p).as_posix(): p.read_bytes() for p in self.p.rglob("*") if p.is_file() and ("saves" in p.parts) == saves}
    def test_any_history_of_saves(self):
        r = random.Random(20261223)
        for i in range(12):
            before, saves, snap = self.files(False), self.files(True), quiet(modops.snapshot, self.ctx)
            for step in range(r.randrange(1, 7)):
                p = self.p / "saves" / r.choice(("S0.ess", "S1.ess", "deep/S2.ess", f"存檔{i}-{step}.ess"))
                if p.is_file() and r.random() < 0.25: p.unlink()
                else: os.utime(put(p, f"{i}-{step}"), (2e9 + i * 100 + step,) * 2)
            for n in r.sample(("modlist.txt", "stray.json", "modops-worldqa/x.png"), 2): put(self.p / n, "changed")
            live = self.files(True)
            quiet(modops.restore, snap)
            with self.subTest(i=i): self.assertEqual((before, {**saves, **live}), (self.files(False), self.files(True)))
        self.assertEqual(["Smoke"], [p.name for p in self.p.parent.iterdir()])
    def test_a_cut_restore_is_repaired_by_go_and_by_the_next_restore(self):
        snap, old, new = quiet(modops.snapshot, self.ctx), self.p.with_name("Smoke.modops-old"), self.p.with_name("Smoke.modops-new")
        for i, (staged, empty, by_go) in enumerate((s, e, g) for s in (False, True) for e, g in ((False, True), (False, False), (True, False))):
            put(self.p / f"saves/Later{i}.ess", "later")
            want = self.files(True)
            os.replace(self.p, old)
            shutil.rmtree(new, ignore_errors=True)
            if staged: shutil.copytree(old, new, ignore=shutil.ignore_patterns("Later*"))
            if empty: self.p.mkdir()
            quiet(modops.initialize_go_profile_marker, self.ctx) if by_go else quiet(modops.restore, snap)
            with self.subTest(staged=staged, empty=empty, by_go=by_go): self.assertEqual((want, self.old), (self.files(True), (self.p / "modlist.txt").read_bytes()))
    def test_one_locked_file_does_not_stop_the_rest(self):
        snap = quiet(modops.snapshot, self.ctx)
        put(self.p / "saves/After.ess", "after"), put(self.p / "modlist.txt", "+New\n"), put(self.ini / "Skyrim.ini", "new")
        with (self.p / "plugins.txt").open("rb"), contextlib.suppress(modops.ModopsError): quiet(modops.restore, snap)
        self.assertEqual((self.old, b"old", b"after", b"S0"), tuple(p.read_bytes() for p in (self.p / "modlist.txt", self.ini / "Skyrim.ini", self.p / "saves/After.ess", self.p / "saves/S0.ess")))


class NoPassWithoutEvidence(unittest.TestCase):
    """T2: doubts, lone stop events and two sightings of one defect."""
    def test_a_later_model_never_overrules_a_doubt(self):
        r, names, choices = random.Random(7), ("claude-cli", "agy", "omp", "codex-cli"), {"good": "right", "bad": "wrong", "odd": "strange"}
        for i in range(150):
            seq = [None if r.random() < 0.2 else (r.choice(list(choices)), round(r.uniform(0.3, 1.0), 2)) for _ in range(r.randrange(1, 5))]
            left = dict(zip(names, seq))
            listing = {"jobs": {"vision": [{"backend": n, "model": "m"} for n in left]}, "backends": [{"name": n, "status": "AVAILABLE", "models": ["m"]} for n in left]}
            invoke = lambda backend, *_: {"ok": True, "answer": dict(zip(("choice", "confidence", "reason"), (*left[backend], "x")))} if left[backend] else {"ok": False, "error": "BOOM"}
            vision.reset_tripped_backends()
            with mock.patch.object(vision, "_image", return_value=(Path("s.png"), b"png", "image/png")): out = quiet(vision.judge, "s.png", "q", choices, "good", listing=listing, invoke=invoke)
            sure = next((k for k, a in enumerate(seq) if a and a[1] >= vision.THRESHOLD), None)
            good = sure is not None and seq[sure][0] == "good"
            want = "UNVERIFIED" if sure is None or any(a and (a[0] == "good") != good for a in seq[:sure]) else "PASS" if good else "FAIL"
            with self.subTest(seq=seq): self.assertEqual((want, [(a or (None, None)) for a in seq[:len(out["attempts"])]]), (out["status"], [(a.get("choice"), a.get("confidence")) for a in out["attempts"]]))
    def test_a_lone_stop_event_is_no_swing_and_open_rows_are_named(self):
        class LoneStop(_t8a.World):
            def button(self, name, ms, during=None, first_ms=600):
                if name != "left" or not (self.s["right_empty"] or not self.s["right_is_sword"]): return super().button(name, ms, during=during, first_ms=first_ms)
                self.s.update(attack_events=self.s.get("attack_events", 0) + 1, attack_state=0)
                if during: during()
        def run(cls, **fail):
            world = cls(clock := _t8a.Clock(), **fail)
            res = quiet(cq.run_combat, world, world, capture=lambda label: {"path": label}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep)
            return res, {g["name"]: g["status"] for g in res["groups"]}
        for cls, want in ((LoneStop, False), (_t8a.World, True)): self.assertEqual([want] * 2, [run(cls)[1][n] == "PASS" for n in ("two_handed", "unarmed")])
        res, rows = run(_t8a.World, mount=True)
        self.assertEqual("PASS", res["status"])
        for name, status in rows.items(): self.assertEqual(status != "PASS", name.upper() in res["reason"], (name, res["reason"]))
    def test_two_sightings_of_one_defect_block(self):
        health = lambda *choices: {"mod_health": {f"shot{i}": {"status": "FAIL", "choice": c} for i, c in enumerate(choices)}}
        codes = lambda *choices: [d["code"] for d in wq.visual_blocking_defects(health(*choices))]
        self.assertEqual(len(wq.HEALTH_DEFECTS), len({c for choice in wq.HEALTH_DEFECTS for c in codes(choice, choice)}))
        self.assertLessEqual({"visual_artifact", "ui_overlap_or_broken", "tofu_glyph", "unknown_spam"}, set(wq.HEALTH_DEFECTS))
        for choice in wq.HEALTH_DEFECTS: self.assertEqual([], codes(choice) + codes(choice, next(c for c in wq.HEALTH_DEFECTS if c != choice)))


if __name__ == "__main__": unittest.main()
