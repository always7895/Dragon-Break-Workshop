"""F14: A2r3 tier-1500 VERIFY ended QA_PLAYER_RESTORE_UNVERIFIED (run 20261127-033305).

Recorded cause: claude-cli QUOTA_EXHAUSTED -> CPU System One verdicts of 240-520 s; the menu
phase waited for them (ui_qa elapsed 1172 s, budget 420 s) while ModOpsQACoc's fixed 900 s
control session expired at 03:52:00 after restoring the player itself. The later
equipment_restore request got NATIVE_REPLY_TIMEOUT. Lines below are copied from that run's
ModOpsQACoc.log, TrueDirectionalMovement.log and skse64.log.
"""
import concurrent.futures
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_loggates as gates
import modops_uiqa as uiqa
import modops_worldqa as wq
import test_t20_ui_flow as _flow

QA_LOG = """\
[2026-11-27 03:38:05.162] [tid=50916] [info] event=QA_PREPARE_VERIFIED tid=50916
[2026-11-27 03:42:57.266] [tid=38424] [info] event=QA_CONTROL_REQUEST_SEEN request=c1b8a611c3934359a21537fa97a2f949 command=state tid=38424
[2026-11-27 03:42:57.266] [tid=38424] [info] event=QA_CONTROL_TASK_QUEUED request=c1b8a611c3934359a21537fa97a2f949 seen_to_queue_ms=0 tid=38424
[2026-11-27 03:42:57.268] [tid=15532] [info] event=QA_CONTROL_TASK_RUN request=c1b8a611c3934359a21537fa97a2f949 queue_to_run_ms=2 tid=15532
[2026-11-27 03:42:57.369] [tid=38424] [info] event=QA_CONTROL_REPLY request=c1b8a611c3934359a21537fa97a2f949 command=state ok=true tid=38424 run_to_publish_ms=100
[2026-11-27 03:52:00.264] [tid=10464] [info] event=QA_COMBAT_ACTORS_REMOVED tid=10464
[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_EQUIPMENT_RESTORED_VERIFIED tid=10464
[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_NATIVE_STATE_RESTORED_VERIFIED tid=10464
[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_NATIVE_SESSION_EXPIRED tid=10464
"""

TDM_LOG = """\
[03:33:15.118] [58916] [W] Failed to obtain Dodge Framework API
[03:33:15.118] [58916] [E] Failed to register messaging listener for SmoothCam
[03:33:15.118] [58916] [W] SmoothCamAPI::RegisterInterfaceLoaderCallback reported an error
[03:33:15.118] [58916] [W] Failed to dispatch message to SmoothCam
[03:33:15.118] [58916] [W] SmoothCamAPI::RequestInterface reported an error
[03:33:15.118] [58916] [I] Obtained TrueHUD API - 7ffc879a0d88
[03:33:15.118] [58916] [W] Failed to obtain IDRC API
[03:33:15.118] [58916] [I] Obtained OAR Functions API - 7ffdaa08e290
"""

SKSE_AUTOSAVE = """\
save name is Autosave2_00000000_0_E59B9AE78AAF_Tamriel_000016_20261126194955_1_1
creating co-save
Saving plugin list:
\t[00]\tSkyrim.esm
\t[FE:919]\tModOps - Face Forward.esp
Saving SKSEDelayFunctorManager data...
cleared save path
"""


class ExpiryProof(unittest.TestCase):
    def test_recorded_expiry_restore_is_proof(self):
        proof = wq.native_session_expiry_restore(QA_LOG.splitlines())
        self.assertEqual(QA_LOG.splitlines()[-3:], proof)

    def test_unverified_state_restore_is_no_proof(self):
        text = QA_LOG.replace("QA_NATIVE_STATE_RESTORED_VERIFIED", "QA_NATIVE_STATE_RESTORE_UNVERIFIED")
        self.assertIsNone(wq.native_session_expiry_restore(text.splitlines()))

    def test_expiry_without_its_own_restore_is_no_proof(self):
        # RestoreAll() logs nothing when nothing was captured; an older restore on the same
        # thread minutes earlier must not stand in for it.
        lines = QA_LOG.splitlines()
        older = [line.replace("03:52:00.266", "03:45:00.000") for line in lines[6:8]]
        text = lines[:5] + older + [lines[5], lines[8]]
        self.assertIsNone(wq.native_session_expiry_restore(text))

    def test_other_thread_lines_do_not_interleave_the_proof(self):
        lines = QA_LOG.splitlines()
        other = "[2026-11-27 03:52:00.266] [tid=38424] [info] event=QA_CONTROL_REQUEST_SEEN request=x command=state tid=38424"
        text = lines[:7] + [other] + lines[7:]
        self.assertEqual(lines[-3:], wq.native_session_expiry_restore(text))

    def test_no_expiry_no_proof(self):
        self.assertIsNone(wq.native_session_expiry_restore(QA_LOG.splitlines()[:-1]))


class RestoreAfterExpiry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ini = Path(self.tmp.name)
        (self.ini / "SKSE").mkdir()
        self.log = self.ini / "SKSE" / wq.COC_LOG
        self.launched = time.time() - 100

    def control(self):
        native = wq.NativeQAControl(SimpleNamespace(ini=str(self.ini)), 19904, launched_at=self.launched)
        native.started = True

        def timeout(command, **kw):
            raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
        native.request = timeout
        return native

    def test_expired_session_restore_is_verified_from_plugin_log(self):
        self.log.write_text(QA_LOG, encoding="utf-8")
        out = self.control().restore(alive=lambda: True)
        self.assertEqual("VERIFIED", out["status"])
        self.assertEqual("NATIVE_SESSION_EXPIRY_RESTORE", out["source"])
        self.assertIn("QA_NATIVE_SESSION_EXPIRED", out["evidence"][-1])

    def test_timeout_without_expiry_stays_unverified(self):
        self.log.write_text("\n".join(QA_LOG.splitlines()[:-1]), encoding="utf-8")
        out = self.control().restore(alive=lambda: True)
        self.assertEqual({"status": "UNVERIFIED", "error": "NATIVE_REPLY_TIMEOUT"}, out)

    def test_log_of_an_earlier_launch_is_ignored(self):
        self.log.write_text(QA_LOG, encoding="utf-8")
        old = self.launched - 1000
        os.utime(self.log, (old, old))
        self.assertEqual("UNVERIFIED", self.control().restore(alive=lambda: True)["status"])


class UiBudgetBoundsVerdictWait(unittest.TestCase):
    def test_slow_judge_ends_at_the_budget_not_after_judge_timeout(self):
        release, started = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        sender, native = _flow.FakeSender(), _flow.FakeNative()
        sender.native = native
        seen_inventory = []

        def capture(label):
            if label.startswith("ui-inventory"):
                seen_inventory.append(label)
            elif seen_inventory:
                started.wait(5)
            return {"path": "fake/" + label + ".png"}

        def judge(path, prompt, choices, expected, **kw):
            if "inventory" in path:
                started.set()
                release.wait(30)
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}

        begin = time.monotonic()
        result = uiqa.run_ui_checks(sender, native, capture, judge=judge, health_check=lambda: False,
                                    clock=lambda: 1000.0 if started.is_set() else 0.0,
                                    sleep=lambda s: None, phase="menus")
        self.assertLess(time.monotonic() - begin, 10)
        self.assertEqual("UNVERIFIED", result["status"])
        row = next(r for r in result["checks"] if r["name"] == "inventory")
        self.assertEqual("JUDGE_UI_BUDGET_EXCEEDED", row["verdict"]["reason"])

    def test_native_session_deadline_caps_the_ui_budget(self):
        sender, native = _flow.FakeSender(), _flow.FakeNative()
        sender.native = native
        ticks = iter(range(0, 10_000))
        result = uiqa.run_ui_checks(sender, native, lambda label: {"path": "fake/" + label + ".png"},
                                    judge=lambda *a, **k: {"status": "PASS"}, health_check=lambda: False,
                                    clock=lambda: float(next(ticks)), sleep=lambda s: None,
                                    phase="mcm", deadline_s=2.5)
        # Deadline counted from the call (tick 0); the phase starts at tick 1: 1.5 s left, not 420.
        self.assertEqual(1.5, result["budget_s"])
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertIn("UI_TIME_BUDGET", result["reason"])


MENU_KEYS = {"I": "inventory_menu_open", "P": "magic_menu_open", "M": "map_menu_open",
             "J": "journal_menu_open"}


class PausingNative(_flow.FakeNative):
    """FakeNative whose native menu flags follow the keys: a menu key (or Escape in the live
    world, the pause menu) blocks the game until Escape closes it. stuck=True: Escape never closes."""

    def __init__(self, stuck=False, escape_opens_pause=False):
        super().__init__()
        self.open_flag = None
        self.stuck = stuck                      # Escape cannot close the Journal/pause menu
        self.escape_opens_pause = escape_opens_pause   # Escape in the live world opens it

    def request(self, command, **kw):
        reply = super().request(command, **kw)
        if "menu_blocked" in reply:
            flags = {name: (self.open_flag == name) for name in MENU_KEYS.values()}
            reply = dict(reply, **{k: reply.get(k) or v for k, v in flags.items()})
            reply["menu_blocked"] = bool(reply.get("menu_blocked") or self.open_flag)
        return reply

    @property
    def blocked(self):
        return self.request("state")["menu_blocked"]


class PausingSender(_flow.FakeSender):
    def key(self, name, hold_ms=80):
        super().key(name, hold_ms)
        native = self.native
        if name in MENU_KEYS:
            native.open_flag = MENU_KEYS[name]
        elif name == "Escape":
            if native.open_flag is None and native.escape_opens_pause:
                native.open_flag = "journal_menu_open"
            elif not (native.stuck and native.open_flag == "journal_menu_open"):
                native.open_flag = None


def fixture(stuck=False, escape_opens_pause=False):
    native = PausingNative(stuck=stuck, escape_opens_pause=escape_opens_pause)
    sender = PausingSender()
    sender.native = native
    return sender, native


def capture_stub(label):
    return {"path": "fake/" + label + ".png"}


def passing(expected):
    return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}


class NavigationJudgeIsBounded(unittest.TestCase):
    """REVIEW-F14r2 finding 1: synchronous navigation judge() calls ran outside the UI budget."""

    def run_blocked(self, phase, blocked_label, deadline_s=1.5):
        release, reached = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        sender, native = fixture(escape_opens_pause=(phase == "mcm"))

        def judge(path, prompt, choices, expected, **kw):
            if blocked_label in path:
                reached.set()
                release.wait(30)   # a vision backend queued behind _SYSTEMONE_LOCK
            return passing(expected)

        begin = time.monotonic()
        result = uiqa.run_ui_checks(sender, native, capture_stub, judge=judge,
                                    health_check=lambda: False, sleep=lambda s: None,
                                    phase=phase, deadline_s=deadline_s)
        return result, sender, native, reached, time.monotonic() - begin

    def test_skills_navigation_judge_cannot_outlast_the_menu_budget(self):
        result, sender, native, reached, took = self.run_blocked("menus", "skills-nav")
        self.assertTrue(reached.is_set(), "the blocked skills-nav judgment was never reached")
        self.assertLess(took, 8)
        self.assertEqual("UNVERIFIED", result["status"])
        step = next(n for n in result["navigation"] if n.get("step") == "skills")
        self.assertEqual("JUDGE_UI_BUDGET_EXCEEDED", step["verdict"]["reason"])
        self.assertIsNone(step["choice"])           # never a navigation answer
        self.assertNotIn("Enter", sender.keys)      # and no Enter without one
        self.assertFalse(native.blocked)            # the tween menu was closed again

    def test_skills_budget_cut_verdict_sends_no_key_even_with_budget_left(self):
        # REVIEW-F14r3 MINOR 2: a cut verdict that returns marginally early must not fall into Enter.
        sender, native = fixture()

        def judge(path, prompt, choices, expected, **kw):
            if "skills-nav" in path:
                return {"status": "UNVERIFIED", "reason": "JUDGE_UI_BUDGET_EXCEEDED",
                        "backend": None, "model": None}
            return passing(expected)
        result = uiqa.run_ui_checks(sender, native, capture_stub, judge=judge,
                                    health_check=lambda: False, sleep=lambda s: None,
                                    phase="menus", deadline_s=1000.0)
        step = next(n for n in result["navigation"] if n.get("step") == "skills")
        self.assertFalse(step["enter_sent"])
        self.assertNotIn("Enter", sender.keys)
        self.assertIn("UI_TIME_BUDGET", result["reason"])
        self.assertFalse(native.blocked)            # the tween menu is closed by the cleanup

    def test_mcm_navigation_judge_cannot_outlast_the_mcm_budget(self):
        result, sender, native, reached, took = self.run_blocked("mcm", "mcm-nav-0")
        self.assertTrue(reached.is_set())
        self.assertLess(took, 8)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("JUDGE_UI_BUDGET_EXCEEDED", result["navigation"][0]["verdict"]["reason"])
        self.assertEqual(["Escape", "Escape"], sender.keys)   # open pause menu, then close it
        self.assertFalse(native.blocked)
        self.assertNotIn("CLOSE_UNVERIFIED", result["reason"])
        self.assertEqual({"MCM_NAVIGATION_UNVERIFIED"},
                         {c.get("reason") for c in result["checks"] if c["name"].startswith("mcm_")
                          and not c["name"].endswith("_closed")})

    def run_mcm_with_blocked(self, blocked_expected):
        release = threading.Event()
        self.addCleanup(release.set)
        sender, native = fixture(escape_opens_pause=True)

        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected":
                return passing("mcm_open")      # the list is already open: no Enter needed
            if expected == blocked_expected:
                release.wait(30)
            return passing(expected)

        begin = time.monotonic()
        # clock frozen: the budget no longer depends on real time. The overall status was the flaky part:
        # on a fast host every required check finished inside 1.5 s, so the cut row choice did not block PASS.
        result = uiqa.run_ui_checks(sender, native, capture_stub, judge=judge,
                                    health_check=lambda: False, sleep=lambda s: None,
                                    clock=lambda: 0.0, phase="mcm", deadline_s=1.5)
        self.assertLess(time.monotonic() - begin, 8)
        self.assertFalse(native.blocked)
        self.assertNotIn("CLOSE_UNVERIFIED", result["reason"])
        return result

    def test_mcm_row_choice_judge_is_bounded(self):
        result = self.run_mcm_with_blocked("none")
        step = next(n for n in result["navigation"] if n.get("step") == "mcm-row")
        self.assertEqual("JUDGE_UI_BUDGET_EXCEEDED", step["verdict"]["reason"])

    def test_mcm_mod_select_judge_is_bounded(self):
        result = self.run_mcm_with_blocked("mod_selected")
        step = next(n for n in result["navigation"] if n.get("step") == "mod-0")
        self.assertEqual("JUDGE_UI_BUDGET_EXCEEDED", step["verdict"]["reason"])

    def test_no_second_frame_judgment_starts_after_the_budget(self):
        calls = []
        sender, native = fixture()
        now = [0.0]

        def judge(path, prompt, choices, expected, **kw):
            calls.append(path)
            if "inventory-recheck" not in path:
                now[0] = 1000.0                       # the budget runs out during the first judgment
                return {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE",
                        "answer": {"choice": "other", "confidence": .4}}
            return passing(expected)

        result = uiqa.run_ui_checks(sender, native, capture_stub, judge=judge, health_check=lambda: False,
                                    clock=lambda: now[0], sleep=lambda s: None, phase="menus")
        time.sleep(0.5)   # let the pool worker finish its first judgment and take its decision
        self.assertTrue(calls, "the first judgment never ran")
        self.assertFalse([c for c in calls if "recheck" in c], calls)
        row = next(r for r in result["checks"] if r["name"] == "inventory")
        self.assertNotEqual("PASS", row["status"])
        self.assertEqual("UNVERIFIED", result["status"])

    def test_camera_group_without_time_left_never_calls_the_judge(self):
        calls = []

        def judge(*a, **k):
            calls.append(a)
            return passing("present")

        group = {"screenshot": {"path": "a.png"}, "camera_extra_screenshot": {"path": "b.png"}}
        out = uiqa.camera_group_verdict(group, judge=judge, time_left=lambda: 0.0)
        self.assertEqual(("UNVERIFIED", "JUDGE_NATIVE_SESSION_DEADLINE"), (out["status"], out["reason"]))
        self.assertEqual([], calls)

    def test_camera_recheck_is_skipped_when_time_runs_out_after_the_first_frame(self):
        left, calls = [100.0], []

        def judge(path, prompt, choices, expected, **kw):
            calls.append(path)
            left[0] = 0.0
            return {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE",
                    "answer": {"choice": "other", "confidence": .4}}

        group = {"screenshot": {"path": "a.png"}, "camera_extra_screenshot": {"path": "b.png"}}
        out = uiqa.camera_group_verdict(group, judge=judge, time_left=lambda: left[0])
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("JUDGE_NATIVE_SESSION_DEADLINE", out["recheck_skipped"])
        self.assertTrue(calls and all(p == "a.png" for p in calls), calls)

    def test_late_started_vision_job_never_calls_the_backend(self):
        calls = []
        out = wq.before_native_deadline(100.0, lambda: calls.append(1), clock=lambda: 100.0)
        self.assertEqual(("UNVERIFIED", "JUDGE_NATIVE_SESSION_DEADLINE"), (out["status"], out["reason"]))
        self.assertEqual([], calls)
        self.assertEqual({"status": "PASS"}, wq.before_native_deadline(
            100.0, lambda: {"status": "PASS"}, clock=lambda: 99.0))


class MenuIsClosedWhenTheBudgetExpires(unittest.TestCase):
    """REVIEW-F14r2 finding 2: budget expiry must not leave a pausing menu open."""

    def expire_after_journal_key(self, stuck=False):
        sender, native = fixture(stuck=stuck)
        result = uiqa.run_ui_checks(
            sender, native, capture_stub, judge=lambda p, q, c, e, **k: passing(e),
            health_check=lambda: False, sleep=lambda s: None, phase="menus",
            clock=lambda: 1000.0 if "J" in sender.keys else 0.0)
        return result, sender, native

    def test_budget_expiry_with_an_open_menu_closes_it(self):
        result, sender, native = self.expire_after_journal_key()
        self.assertEqual("TimeoutError:UI_TIME_BUDGET", result["reason"])
        self.assertEqual("Escape", sender.keys[-1])
        self.assertFalse(native.blocked)
        self.assertIn(("cleanup_closed", "PASS"),
                      [(c["name"], c["status"]) for c in result["checks"]])

    def test_unconfirmed_closure_is_reported_as_close_unverified(self):
        result, sender, native = self.expire_after_journal_key(stuck=True)
        self.assertIn("CLOSE_UNVERIFIED", result["reason"])
        self.assertEqual("UNVERIFIED", result["status"])

    def test_close_menu_is_not_blocked_by_an_expired_budget(self):
        # The budget runs out right after the menu was photographed: the close still happens.
        now = [0.0]
        sender, native = fixture()

        def capture(label):
            if label == "ui-journal":
                now[0] = 1000.0
            return capture_stub(label)

        result = uiqa.run_ui_checks(sender, native, capture, judge=lambda p, q, c, e, **k: passing(e),
                                    health_check=lambda: False, sleep=lambda s: None, phase="menus",
                                    clock=lambda: now[0])
        self.assertIn(("journal_closed", "PASS"),
                      [(c["name"], c["status"]) for c in result["checks"]])
        self.assertFalse(native.blocked)
        self.assertNotIn("CLOSE_UNVERIFIED", result["reason"])

    def test_session_deadline_cap_closes_the_pause_menu(self):
        sender, native = fixture()
        ticks = iter(range(0, 10_000))
        result = uiqa.run_ui_checks(sender, native, capture_stub, judge=lambda *a, **k: {"status": "PASS"},
                                    health_check=lambda: False, clock=lambda: float(next(ticks)),
                                    sleep=lambda s: None, phase="mcm", deadline_s=2.5)
        self.assertEqual(["Escape"], sender.keys[:1])
        self.assertEqual(1.5, result["budget_s"])
        self.assertIn("UI_TIME_BUDGET", result["reason"])


class NativeStepCostTable(unittest.TestCase):
    """REVIEW-F14r3 (F14d): one cost table derived from the real timeout constants."""

    def test_restore_is_derived_from_the_request_timeout_plus_the_state_wait(self):
        self.assertEqual(wq.NATIVE_REQUEST_TIMEOUT_S + 12, wq.NATIVE_RESTORE_S)
        self.assertEqual(wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S, wq.NATIVE_TAIL_S)
        self.assertGreaterEqual(wq.NATIVE_RESERVE_S, 20.0)

    def test_costs_follow_the_module_constants(self):
        import modops_visits as visits
        req, cap = wq.NATIVE_REQUEST_TIMEOUT_S, wq.CAPTURE_TIMEOUT_S
        walk_post = req + wq.NATIVE_OCCLUSION_RECOVERY_S + 5 * cap
        self.assertEqual(walk_post, wq.native_step_cost_s("walk_post"))
        # every real wait of the walk: 3 focus pauses, perf_start + perf_sample, the 40 s extension
        self.assertEqual(wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * req
                         + wq.PERF_EXTENSION_MAX_S + walk_post, wq.native_step_cost_s("walk_perf"))
        self.assertEqual(wq.IDLE_SECONDS + wq.WALK_FOREGROUND_RETURN_S + cap, wq.native_step_cost_s("idle"))
        self.assertEqual(req + 2.0, wq.native_step_cost_s("perf_yaw"))
        self.assertGreaterEqual(wq.native_step_cost_s("save_check"),
                                wq.SAVE_CHECK_GATE_SAVE_S + wq.SAVE_CHECK_GATE_LOAD_S
                                + wq.SAVE_CHECK_POST_SECONDS)
        self.assertLessEqual(wq.SAVE_CHECK_GATE_SAVE_S, wq.SAVE_CHECK_SAVE_TIMEOUT)
        self.assertLessEqual(wq.SAVE_CHECK_GATE_LOAD_S, wq.SAVE_CHECK_LOAD_TIMEOUT)
        visit = (wq.console_cost_s("coc bleakfallsbarrow01") + wq.FOCUS_RETURN_S + visits.ARRIVAL_TIMEOUT_S
                 + visits.STABLE_S + visits.POLL_S + wq.SKYLINK_TIMEOUT)
        self.assertEqual(visit, wq.native_step_cost_s("visit"))
        self.assertEqual(len(visits.VISITS) * visit, wq.native_step_cost_s("visits"))
        with mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0):
            self.assertEqual(wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S
                             + 2 * req + walk_post, wq.native_step_cost_s("walk_perf"))
        with mock.patch.object(wq, "WALK_MAX_INTERRUPTIONS", 0), mock.patch.object(wq, "WALK_FOREGROUND_RETURN_S", 0.0):
            self.assertEqual(wq.WALK_SECONDS + 2 * req + wq.PERF_EXTENSION_MAX_S + walk_post,
                             wq.native_step_cost_s("walk_perf"))

    def test_the_visit_console_is_derived_from_its_sleeps_and_captures_not_guessed(self):
        # send_guarded_console_command: 0.6 + 1.5 + 1.0 s of sleeps, 0.04 s per typed gap, 5 proof
        # captures (6 for a save, which also sleeps 0.6 s to close and captures the closed frame)
        cap = wq.CAPTURE_TIMEOUT_S
        command = "coc whiterunorigin"
        self.assertAlmostEqual(0.6 + 1.5 + 1.0 + 0.04 * (len(command) - 1) + 5 * cap,
                               wq.console_cost_s(command))
        self.assertAlmostEqual(0.6 + cap, wq.console_cost_s("save x", save=True) - wq.console_cost_s("load x"))
        self.assertGreater(wq.console_cost_s("coc bleakfallsbarrow01"), 4.0)   # the old guess
        base = wq.console_cost_s(command)
        with mock.patch.object(wq, "CAPTURE_TIMEOUT_S", 10.0):          # a slower screenshot limit is counted
            self.assertAlmostEqual(base + 5 * (10.0 - cap), wq.console_cost_s(command))

    def test_the_menu_close_after_a_budget_expiry_is_counted_by_its_exact_formula(self):
        import modops_uiqa
        read = modops_uiqa.CLOSE_READ_TIMEOUT_S
        self.assertEqual(4 * (0.2 + modops_uiqa.CLOSE_POLLS * 0.25 + (1 + modops_uiqa.CLOSE_POLLS) * read) + read,
                         wq.native_step_cost_s("menu_close"))
        with mock.patch.object(modops_uiqa, "CLOSE_READ_TIMEOUT_S", 6.0):
            # with the full request timeout the bound is the reviewer's 105.8 s
            self.assertAlmostEqual(105.8, wq.native_step_cost_s("menu_close"))
        end = 10_000.0
        self.assertAlmostEqual(
            end - sum(wq.native_step_cost_s(s) for s in wq.MENUS_LATER_STEPS) - wq.NATIVE_TAIL_S,
            wq.NativeSessionBudget(end).deadline_before(*wq.MENUS_LATER_STEPS))
        self.assertIn("menu_close", wq.MENUS_LATER_STEPS)

    def test_the_refusal_retry_and_every_diagnostic_cycle_are_gated_not_counted(self):
        # The table holds ONE save/load attempt; the second attempt after a refusal and each extra
        # diagnostic cycle must pass fits("save_check") on their own.
        self.assertLess(wq.native_step_cost_s("save_check") + wq.SAVE_CHECK_SAVE_TIMEOUT, 10_000)
        chain = sum(wq.native_step_cost_s(s) for s in ("walk_perf", "idle", "save_check")) + wq.NATIVE_TAIL_S
        self.assertLess(chain + wq.native_step_cost_s("equipment_restore") + wq.native_step_cost_s("menu_close"),
                        wq.NATIVE_SESSION_S)

    def test_a_fully_worst_case_chain_after_the_menus_still_ends_before_the_session(self):
        # walk/perf + idle + save-check + restore + reserve is the longest run that gets past the gates
        chain = sum(wq.native_step_cost_s(s) for s in ("walk_perf", "idle", "save_check")) + wq.NATIVE_TAIL_S
        self.assertLess(chain, wq.NATIVE_SESSION_S)


class SessionBudgetGate(unittest.TestCase):
    """session_left(now) and the skip decision, on a fake clock."""

    def setUp(self):
        self.now = [1000.0]
        self.budget = wq.NativeSessionBudget(1000.0 + 900.0, clock=lambda: self.now[0])

    def test_session_left_is_session_end_minus_now(self):
        self.assertEqual(900.0, self.budget.session_left())
        self.assertEqual(650.0, self.budget.session_left(1250.0))
        self.now[0] += 400
        self.assertEqual(500.0, self.budget.session_left())

    def test_a_step_fits_only_with_its_own_cost_and_the_tail(self):
        step = wq.native_step_cost_s("save_check")
        self.now[0] = 1000.0 + 900.0 - step - wq.NATIVE_TAIL_S      # exactly enough
        self.assertTrue(self.budget.fits("save_check"))
        self.now[0] += 0.5
        self.assertFalse(self.budget.fits("save_check"))
        self.assertEqual("save_check", self.budget.skipped[-1]["step"])

    def test_replay_of_run_32_keeps_the_save_check_gate_open_with_410_seconds_left(self):
        # modops-world.json 20261201-114359: combat ended armed+389, idle ended with 410.7 s left and the
        # gate needed 462.5 s (hang timeouts counted); a healthy game needs about 45 s for the save/load.
        self.now[0] = 1000.0 + 900.0 - 410.7
        self.assertTrue(self.budget.fits("save_check"))
        self.assertEqual([], self.budget.skipped)
        self.assertLess(wq.native_step_cost_s("save_check") + wq.NATIVE_TAIL_S, 410.7 - 100.0)

    def test_replay_of_run_20261127_033305_restores_before_session_end_minus_reserve(self):
        # Recorded timeline: combat ends armed+243 and a CPU-System-One menu phase spends its whole
        # budget. Every gate then decides on the fake clock.
        armed, end = 1000.0, 1900.0
        budget = wq.NativeSessionBudget(end, clock=lambda: self.now[0])
        self.now[0] = armed + 243
        menus_end = min(end - 0, budget.deadline_before(*wq.MENUS_LATER_STEPS))
        menus_spent = min(420.0, menus_end - self.now[0])             # UI_BUDGET_S cap
        self.now[0] += menus_spent
        self.now[0] += wq.native_step_cost_s("equipment_restore") + wq.native_step_cost_s("menu_close")  # worst case
        self.assertTrue(budget.fits("walk_perf", extra=wq.native_step_cost_s("idle")))
        self.now[0] += wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle")   # worst case
        self.assertFalse(budget.fits("save_check"))                    # skipped, UNVERIFIED NATIVE_SESSION_BUDGET
        self.assertLessEqual(self.now[0] + wq.NATIVE_RESTORE_S, end - wq.NATIVE_RESERVE_S + 1e-9)

    def test_worst_case_walk_and_idle_started_at_the_gate_boundary_leave_the_tail(self):
        # REVIEW-F14d finding 1: 3 walk focus pauses + 1 idle focus pause + the slow captures
        step = wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle")
        self.now[0] = 1000.0 + 900.0 - step - wq.NATIVE_TAIL_S      # the walk gate passes exactly
        self.assertTrue(self.budget.fits("walk_perf", extra=wq.native_step_cost_s("idle")))
        worst = (wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S
                 + 2 * wq.NATIVE_REQUEST_TIMEOUT_S + wq.PERF_EXTENSION_MAX_S
                 + wq.NATIVE_REQUEST_TIMEOUT_S + wq.NATIVE_OCCLUSION_RECOVERY_S + 5 * wq.CAPTURE_TIMEOUT_S  # after-walk frames
                 + wq.IDLE_SECONDS + wq.WALK_FOREGROUND_RETURN_S + wq.CAPTURE_TIMEOUT_S)            # idle + pause + final
        self.now[0] += worst
        self.assertFalse(self.budget.fits("save_check"))
        self.assertLessEqual(self.now[0] + wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S, 1900.0 + 1e-9)

    def test_the_perf_extension_stops_when_the_rest_of_the_walk_would_not_fit(self):
        extra = wq.native_step_cost_s("walk_post") + wq.native_step_cost_s("idle")
        need = wq.native_step_cost_s("perf_yaw") + extra + wq.NATIVE_TAIL_S
        self.now[0] = 1000.0 + 900.0 - need
        self.assertTrue(self.budget.fits("perf_yaw", extra=extra))
        self.now[0] += 0.5
        self.assertFalse(self.budget.fits("perf_yaw", extra=extra))
        self.assertEqual("perf_yaw", self.budget.skipped[-1]["step"])

    def test_fast_vision_path_keeps_every_gate_open(self):
        # Passing runs: menus 106 s after combat at armed+243, walk/perf/idle ~60 s, save-check ~45 s.
        self.now[0] = 1000.0 + 243 + 106
        self.assertTrue(self.budget.fits("walk_perf", extra=wq.native_step_cost_s("idle")))
        self.now[0] += 66
        self.assertTrue(self.budget.fits("save_check"))
        self.now[0] += 45
        self.assertTrue(self.budget.fits("mcm_min", extra=wq.native_step_cost_s("visits")
                                         + wq.native_step_cost_s("menu_close")))
        self.now[0] += 40
        self.assertTrue(self.budget.fits("visit"))
        self.now[0] += 40
        self.assertTrue(self.budget.fits("visit"))
        self.assertEqual([], self.budget.skipped)


ARMED = "[2026-11-27 03:37:00.227] [tid=73228] [info] event=QA_DATA_LOADED_ARMED tid=73228"


class NativeSessionDeadline(unittest.TestCase):
    def test_session_end_is_armed_time_plus_900_and_the_vision_deadline_keeps_the_tail(self):
        armed = wq.dt.datetime(2026, 11, 27, 3, 37, 0, 227000).timestamp()
        self.assertAlmostEqual(armed + wq.NATIVE_SESSION_S, wq.native_session_end([ARMED], armed - 70))
        self.assertAlmostEqual(armed + wq.NATIVE_SESSION_S - wq.NATIVE_TAIL_S,
                               wq.native_session_deadline([ARMED], armed - 70))

    def test_missing_or_older_arm_line_falls_back_to_the_earlier_launch_time(self):
        armed = wq.dt.datetime(2026, 11, 27, 3, 37, 0, 227000).timestamp()
        for lines, launched in (([], armed - 70), ([ARMED], armed + 5)):
            self.assertAlmostEqual(launched + wq.NATIVE_SESSION_S, wq.native_session_end(lines, launched))
            self.assertAlmostEqual(launched + wq.NATIVE_SESSION_S - wq.NATIVE_TAIL_S,
                                   wq.native_session_deadline(lines, launched))

    def test_pending_verdicts_end_unverified_at_the_deadline(self):
        done, pending = concurrent.futures.Future(), concurrent.futures.Future()
        done.set_result({"status": "PASS"})
        begin = time.monotonic()
        out = wq.settle_vision_jobs({"third_person": pending, "first_person": done, "skip": {"status": "X"}},
                                    deadline=100.0, clock=lambda: 101.0)
        self.assertLess(time.monotonic() - begin, 5)
        self.assertEqual({"status": "UNVERIFIED", "reason": "JUDGE_NATIVE_SESSION_DEADLINE:third_person"},
                         out["third_person"])
        self.assertTrue(pending.cancelled())
        self.assertEqual({"status": "PASS"}, out["first_person"])  # finished verdicts still count
        self.assertEqual({"status": "X"}, out["skip"])

    def test_judge_error_is_unverified(self):
        failed = concurrent.futures.Future()
        failed.set_exception(RuntimeError("backend"))
        out = wq.settle_vision_jobs({"x": failed}, deadline=1e12)
        self.assertEqual("JUDGE_RuntimeError:x", out["x"]["reason"])


class TdmOptionalIntegrations(unittest.TestCase):
    def test_recorded_lines_clean_when_no_provider_is_installed(self):
        row = gates.gate_tdm(TDM_LOG, gates.load_allowlists(),
                             {"truedirectionalmovement.dll", "tk_dodge_re.dll", "truehud.dll"})
        self.assertEqual(("PASS", "TDM_API_CLEAN"), (row["status"], row["reason"]))

    def test_installed_provider_failure_is_reported(self):
        row = gates.gate_tdm(TDM_LOG, gates.load_allowlists(), {"dodgeframework.dll"})
        self.assertEqual(["[W] Failed to obtain Dodge Framework API"], row["api_errors"])

    def test_unknown_plugins_drop_nothing(self):
        row = gates.gate_tdm(TDM_LOG, gates.load_allowlists(), None)
        self.assertEqual("REPORTED", row["status"])
        self.assertIn("[W] Failed to obtain IDRC API", row["api_errors"])

    def test_provider_in_mo2_overwrite_counts_as_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = root / "profiles" / "P"
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("", encoding="utf-8")
            plugins = root / "overwrite" / "SKSE" / "Plugins"
            plugins.mkdir(parents=True)
            (plugins / "DodgeFramework.dll").write_bytes(b"")
            ctx = SimpleNamespace(profile_dir=profile, mo2=root, game=root / "game")
            self.assertIn("dodgeframework.dll", gates.enabled_plugin_dlls(ctx))


class SkseCosaveWithoutLoad(unittest.TestCase):
    def test_autosave_only_run_names_the_missing_load(self):
        row = gates.gate_skse_cosave(SKSE_AUTOSAVE)
        self.assertEqual(("UNVERIFIED", "SKSE_PLUGIN_LIST_NOT_FOUND"), (row["status"], row["reason"]))
        self.assertEqual("no co-save was loaded in this run (1 co-save(s) written)", row["detail"])


if __name__ == "__main__":
    unittest.main()
