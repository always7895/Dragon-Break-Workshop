import argparse, contextlib, io, json, subprocess, unittest
from unittest import mock
from fixture import FakeMO2, modops, po, wjson, md, ae, ain, at
import modops_worldqa as worldqa, modops_stability as stability
_jl = json.loads
class FakeClock:
    def __init__(self, step=31.0): self.t, self.step, self.intervals = 0.0, step, []
    def now(self): return self.t
    def monotonic(self):
        self.t += self.step
        return self.t
    def sleep(self, seconds):
        self.intervals.append(seconds)
        self.t += seconds
class FakeStop:
    def __init__(self): self.waits = []
    def is_set(self): return False
    def wait(self, seconds): self.waits.append(seconds)
class SingleLaunchSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.catalog([])
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_report = modops._go_verify_record(argparse.Namespace(play=False, no_world_qa=False))
        self.args.play = self.args.no_world_qa = self.args.world_review = self.args.no_world_review = False
        self.args.launch_timeout = 180
        self.popen = mock.Mock(side_effect=AssertionError("a real game must not launch"))
        self.backup = self.ctx.backup / "saves-one"
        md(self.backup)
        wjson(self.backup / "manifest.json", {"schema": "modops.minimal-save-backup.v1", "count": 0})
        self.ctx._go_launch_budget.backup = self.backup
    def world(self, *, status="PASS", startup="PASS", restored=True, closed=True):
        return {"status": status, "reason": "WORLD_PASS" if status == "PASS" else ("NEW_CRASH_LOG" if status == "CRASH" else "WORLD_UNCALIBRATED"), "startup": {"status": startup, "reason": "STARTUP_PASS" if startup == "PASS" else "MAIN_MENU_TIMEOUT"}, "profile_restored": restored, "game_closed": closed, "evidence": {"focus_incidents": [{"action": "natural"}]}, "ime": {"status": "IME_CLOSED"}, "attempts": [{"mode": "coc_on_load", "reason": status}]}
    def invoke(self, world, *, review=False):
        calls = []
        def one_world(ctx, **kwargs):
            calls.append(kwargs)
            at((self.backup / "manifest.json").is_file())
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return world
        with po(worldqa, "world_qa", se=one_world) as run,  po(modops, "launch", se=AssertionError("extra final game launch")),  po(modops,
            "prune") as pruning, po(worldqa, "advisor_wanted", review):
            try:
                code = modops.run_one_game_stage(self.ctx, self.args, [])
                error = None
            except modops.ModopsError as exc:
                code = 1
                error = str(exc)
        return code, error, run, pruning, calls
    def test_verify_pass_failures_wer_and_modes(self):
        code, error, run, prune, calls = self.invoke(self.world())
        self.assertEqual((0, None, 1, {4242}, "VERIFY_PASS", "NOT_RUN_IN_VERIFY", True, True, "IME_CLOSED", False), (code, error, self.ctx._go_launch_budget.launch_attempts, self.ctx._go_launch_budget.game_pids, self.ctx._go_report["result"], self.ctx._go_report["plain_profile_boot"], self.ctx._go_report["profile_restored"], self.ctx._go_report["game_closed"], self.ctx._go_report["ime"]["status"], calls[0]["review"]))
        run.assert_called_once()
        prune.assert_called_once()
        self.setUp()
        def wer_world(ctx, **_kw):
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            ctx._go_launch_budget.wer_clones.append({"pid": 5555, "parent": 4242, "creation": None})
            return self.world()
        with po(worldqa, "world_qa", se=wer_world),  po(modops, "launch", se=AssertionError("extra launch")),  po(modops, "prune") as pruning, po(worldqa,
            "advisor_wanted", False):
            try:
                wcode = modops.run_one_game_stage(self.ctx, self.args, [])
            except modops.ModopsError:
                wcode = 1
        ae((1, "VERIFY_UNVERIFIED"), (wcode, self.ctx._go_report["result"]))
        pruning.assert_not_called()
        for label, kwargs in _jl(
            '[["UNVERIFIED",{"status":"UNVERIFIED"}],["PASS_UNATTENDED",{"status":"PASS_UNATTENDED"}],["CRASH",{"'
            'status":"CRASH"}],["startup",{"startup":"STARTUP_UNVERIFIED"}],["restore",{"restored":false}],["clos'
            'e",{"closed":false}]]'
        ):
            with self.subTest(label=label):
                self.setUp()
                code, error, run, pruning, _ = self.invoke(self.world(**kwargs))
                ae((1, 1), (code, self.ctx._go_launch_budget.launch_attempts))
                ain("NEW_CRASH_LOG", error) if label == "CRASH" else ae("VERIFY_UNVERIFIED", self.ctx._go_report["result"])
                run.assert_called_once()
                pruning.assert_not_called()
        self.setUp()
        code, _, _, _, calls = self.invoke(self.world(), review=True)
        at(((0, True, True)) == ((code, calls[0]["review"], self.ctx._go_report["advisor_enabled"])) and not (worldqa.advisor_wanted(self.ctx,
            argparse.Namespace(world_review=True, no_world_review=True))))
        for mode in ("BOOT_ONLY",):
            with self.subTest(mode=mode):
                self.setUp()
                self.args.no_world_qa = True
                self.ctx._go_report = modops._go_verify_record(self.args)
                pcalls = []
                def fake_launch(ctx, **kwargs):
                    pcalls.append(kwargs)
                    at((self.backup / "manifest.json").is_file())
                    modops.game_launch_claim(ctx)
                    modops.game_pid_observed(ctx, {4242})
                    ctx._last_game_launch = _jl('{"booted":true,"game_closed":true,"ime":{"status":"IME_UNVERIFIED"},"focus_incidents":[]}')
                    return True
                with po(modops, "launch", se=fake_launch),  po(worldqa, "world_qa", se=AssertionError("must not COC")),  po(modops, "prune") as prune:
                    ae(0, modops.run_one_game_stage(self.ctx, self.args, []))
                ae((1, 1, "PASS", "BOOT_ONLY_PASS"), (len(pcalls), self.ctx._go_launch_budget.launch_attempts, self.ctx._go_report["plain_profile_boot"],
                    self.ctx._go_report["result"]))
                prune.assert_not_called()
    def test_budget_backup_preflight_advisor_and_qa_refusal(self):
        (budget := self.ctx._go_launch_budget).claim()
        self.assertRaisesRegex(modops.ModopsError, "second SKSE", lambda: budget.claim())
        budget.observe({4242})
        self.assertRaisesRegex(modops.ModopsError, "multiple Skyrim", lambda: budget.observe({4243}))
        ae(1, budget.launch_attempts)
        self.setUp()
        (b2 := self.ctx._go_launch_budget).backup = None
        self.assertRaisesRegex(modops.ModopsError, "backup", lambda: modops.game_launch_claim(self.ctx))
        ae((0, set()), (b2.launch_attempts, b2.game_pids))
        self.popen.assert_not_called()
        seen = []
        def fake_probe(ctx, *, holder, **kwargs):
            at((ctx._go_launch_budget.backup / "manifest.json").is_file())
            seen.append("backup_checked")
            modops.game_launch_claim(ctx)
            seen.append("popen")
            modops.game_pid_observed(ctx, {4242})
            return self.world()
        with po(worldqa, "live_world_probe", se=fake_probe),  po(modops.subprocess, "Popen", se=AssertionError("no real MO2/Game")):
            worldqa.world_qa(self.ctx, review=False)
        at(((["backup_checked", "popen"], 1, True)) == ((seen, b2.launch_attempts,
            b2.backup.exists())) and (1) == (len([x for x in self.ctx.backup.glob("saves-*/manifest.json") if x.parent != self.backup])))
        self.setUp()
        self.ctx._go_launch_budget.backup = None
        with po(worldqa, "mo2_running", False),  po(worldqa, "ensure_qa_mod", se=worldqa.QaToolError("synthetic missing pin")),  po(modops.subprocess,
            "Popen", se=AssertionError("must not launch")):
            world = worldqa.world_qa(self.ctx)
        ae(("QA_TOOL_REFUSED", 0, []), (world["reason"], self.ctx._go_launch_budget.launch_attempts, sorted(self.ctx._go_launch_budget.game_pids)))
        self.assertIs(False, modops.load_json(modops.ROOT / 'config/modlist-catalog.json')["world_qa"]["advisor"])
        self.catalog([])
        for wr, nwr, exp in ((False, False, False), (True, False, True), (True, True, False)):
            ae(exp, worldqa.advisor_wanted(self.ctx, argparse.Namespace(world_review=wr, no_world_review=nwr)))
    def test_real_launch_wiring_play_and_boot_only(self):
        clock2 = FakeClock()
        pids2 = iter((set(), {99}, {99}, set()))
        with mock.patch.object(modops, "skyrim_running", return_value=False),  mock.patch.object(stability, "skyrim_pids", side_effect=lambda: next(pids2, set())),  mock.patch.object(stability, "skyrim_dll_dialog", return_value=None),  mock.patch.object(stability, "stop_owned_skyrim") as stop,  mock.patch.object(modops.subprocess, "Popen") as popen2,  mock.patch.object(modops.time, "monotonic", side_effect=clock2.monotonic),  mock.patch.object(modops.time, "sleep", side_effect=clock2.sleep):
            popen2.return_value.poll.return_value = 0
            at(modops.launch(self.ctx, keep_open=False))
        ae(1, popen2.call_count)
        stop.assert_called_once_with(set())
        ae((True, True, 1), (self.ctx._last_game_launch["booted"], self.ctx._last_game_launch["game_closed"], self.ctx._go_launch_budget.launch_attempts))
    def test_play_supervision_crash_poll_booted_and_obsolete_flags(self):
        with contextlib.redirect_stdout((out_b := io.StringIO())): code, error, _run, prune, _ = self.invoke(self.world())
        ae((0, None), (code, error))
        prune.assert_called_once()
        lines = out_b.getvalue().splitlines()
        token = "[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)"
        at(
            ([token]) == ([l for l in lines if l.startswith("[launch] BOOTED")])
            and (next(i for i, l in enumerate(lines) if l.startswith("[prune]"))) < (lines.index(token))
        )
        for row in (self.world(status="CRASH"), self.world(status="UNVERIFIED"), self.world(status="PASS_UNATTENDED"), self.world(startup="STARTUP_UNVERIFIED"), self.world(restored=False), self.world(closed=False)):
            with self.subTest(reason=row["reason"], status=row["status"]):
                self.setUp()
                with contextlib.redirect_stdout((out2 := io.StringIO())): self.invoke(row)
                self.assertNotIn("[launch] BOOTED", out2.getvalue())
        self.setUp()
        out3 = io.StringIO()
        with po(worldqa, "world_qa", se=lambda c, **_k: (modops.game_launch_claim(c), modops.game_pid_observed(c, {4242}), self.world())[2]),  po(modops,
            "prune", se=OSError("synthetic disk error")),  po(worldqa, "advisor_wanted", False), contextlib.redirect_stdout(out3):
            self.assertRaisesRegex(OSError, "synthetic disk error", lambda: modops.run_one_game_stage(self.ctx, self.args, []))
        self.assertNotIn("[launch] BOOTED", out3.getvalue())
    def test_late_skyrim_guardian_persistence_close_and_ime_unverified(self):
        for stop_ok in (True, False):
            with self.subTest(stop_succeeds=stop_ok):
                self.setUp()
                state = {"late": False, "stops": 0}
                st = mock.Mock()
                mo2 = mock.Mock()
                clock = FakeClock(50)
                result = worldqa._base_result()
                st.skyrim_pids.side_effect = lambda: {77} if state["late"] else set()
                st.latest_crash.return_value = None
                def stop_owned(orig):
                    ae(set(), orig)
                    state["stops"] += 1
                    if state["stops"] == 2 and stop_ok: state["late"] = False
                    return [77] if state["stops"] == 2 and stop_ok else []
                st.stop_owned_skyrim.side_effect = stop_owned
                mo2.poll.return_value = None
                mo2.wait.side_effect = lambda timeout: state.update(late=True)
                with po(modops, "skyrim_running", False), po(worldqa.subprocess, "Popen", mo2) as popen,  po(worldqa.time, "monotonic",
                    se=clock.monotonic), po(worldqa.time, "sleep", None):
                    worldqa._run(self.ctx, st, result, walk_seconds=0, idle_seconds=0, screenshots=False, run_dir=self.base)
                ae((1, "GAME_NOT_LAUNCHED", 2, [77], {77}, stop_ok), (popen.call_count, result["reason"], state["stops"],
                    result["evidence"]["late_game_pids"], self.ctx._go_launch_budget.game_pids, result["game_closed"]))
                mo2.wait.assert_called_once_with(timeout=10)
                if not stop_ok: ain("Skyrim still running", result["evidence"]["cleanup_error"])
        self.setUp()
        clock = FakeClock()
        budget = self.ctx._go_launch_budget
        st = mock.Mock()
        budget.claim()
        budget.observe({49584})
        st.skyrim_pids.side_effect = [{49584}, {49584}, set()]
        st.stop_owned_skyrim.side_effect = AssertionError("dying PID is not late")
        r1 = worldqa.await_go_skyrim_close(self.ctx, st, set(), launched_pid=49584, clock=clock.now, sleep=clock.sleep)
        ae((True, [], [], [], 3, [0.5, 0.5], {49584}), (r1["game_closed"], r1["late_game_pids"], r1["remaining_pids"], r1["errors"], r1["polls"],
            clock.intervals, budget.game_pids))
        st.stop_owned_skyrim.assert_not_called()
        self.setUp()
        c2 = FakeClock()
        b2 = self.ctx._go_launch_budget
        st2 = mock.Mock()
        b2.claim()
        b2.observe({49584})
        st2.skyrim_pids.side_effect = [{49584, 50000}, {49584}, set()]
        r2 = worldqa.await_go_skyrim_close(self.ctx, st2, set(), launched_pid=49584, clock=c2.now, sleep=c2.sleep)
        at((r2["game_closed"], r2["late_game_pids"], r2["remaining_pids"]) == (True, [50000], []) and any("budget violation" in e for e in r2["errors"]))
        st2.stop_owned_skyrim.assert_called_once_with(set())
        self.setUp()
        c3 = FakeClock()
        b3 = self.ctx._go_launch_budget
        st3 = mock.Mock()
        b3.claim()
        b3.observe({49584})
        st3.skyrim_pids.return_value = {49584}
        r3 = worldqa.await_go_skyrim_close(self.ctx, st3, set(), launched_pid=49584, timeout_s=1.0, clock=c3.now, sleep=c3.sleep)
        ae((False, [49584], [], 3, 1.0), (r3["game_closed"], r3["remaining_pids"], r3["late_game_pids"], r3["polls"], r3["wait_seconds"]))
        st3.stop_owned_skyrim.assert_not_called()
        self.setUp()
        world = self.world()
        world["ime"] = {"status": "IME_UNVERIFIED", "method": "WM_IME_CONTROL_TIMEOUT", "after": None, "error": "TimeoutError: message pump busy", "attempt_count": 3, "attempts": [{"phase": p, "status": "IME_UNVERIFIED"} for p in ("loading", "menu_settled", "arrival")]}
        with contextlib.redirect_stdout((out := io.StringIO())): code, error, _run, pruned, _ = self.invoke(world)
        ae((0, None, "VERIFY_PASS", world["ime"]), (code, error, self.ctx._go_report["result"], self.ctx._go_report["ime"]))
        pruned.assert_called_once()
        ime_lines = [l for l in out.getvalue().splitlines() if l.startswith("[ime] ")]
        at(len(ime_lines) == 1 and "IME_UNVERIFIED" in ime_lines[0] and "attempts=3" in ime_lines[0] and "TimeoutError" in ime_lines[0])
