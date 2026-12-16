"""F14: A2r3 tier-1500 VERIFY ended QA_PLAYER_RESTORE_UNVERIFIED (run 20261127-033305)."""
import concurrent.futures, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_loggates as gates, modops_uiqa as uiqa, modops_worldqa as wq
import test_t20_qa as _flow

QA_LOG = ("[2026-11-27 03:38:05.162] [tid=50916] [info] event=QA_PREPARE_VERIFIED tid=50916\n"
          "[2026-11-27 03:42:57.266] [tid=38424] [info] event=QA_CONTROL_REQUEST_SEEN request=c1b8a611c3934359a21537fa97a2f949 command=state tid=38424\n"
          "[2026-11-27 03:42:57.266] [tid=38424] [info] event=QA_CONTROL_TASK_QUEUED request=c1b8a611c3934359a21537fa97a2f949 seen_to_queue_ms=0 tid=38424\n"
          "[2026-11-27 03:42:57.268] [tid=15532] [info] event=QA_CONTROL_TASK_RUN request=c1b8a611c3934359a21537fa97a2f949 queue_to_run_ms=2 tid=15532\n"
          "[2026-11-27 03:42:57.369] [tid=38424] [info] event=QA_CONTROL_REPLY request=c1b8a611c3934359a21537fa97a2f949 command=state ok=true tid=38424 run_to_publish_ms=100\n"
          "[2026-11-27 03:52:00.264] [tid=10464] [info] event=QA_COMBAT_ACTORS_REMOVED tid=10464\n"
          "[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_EQUIPMENT_RESTORED_VERIFIED tid=10464\n"
          "[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_NATIVE_STATE_RESTORED_VERIFIED tid=10464\n"
          "[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_NATIVE_SESSION_EXPIRED tid=10464\n")
TDM_LOG = ("[03:33:15.118] [58916] [W] Failed to obtain Dodge Framework API\n[03:33:15.118] [58916] [E] Failed to register messaging listener for SmoothCam\n"
           "[03:33:15.118] [58916] [W] SmoothCamAPI::RegisterInterfaceLoaderCallback reported an error\n[03:33:15.118] [58916] [W] Failed to dispatch message to SmoothCam\n"
           "[03:33:15.118] [58916] [W] SmoothCamAPI::RequestInterface reported an error\n[03:33:15.118] [58916] [I] Obtained TrueHUD API - 7ffc879a0d88\n"
           "[03:33:15.118] [58916] [W] Failed to obtain IDRC API\n[03:33:15.118] [58916] [I] Obtained OAR Functions API - 7ffdaa08e290\n")
SKSE_AUTOSAVE = "save name is Autosave2_00000000_0_E59B9AE78AAF_Tamriel_000016_20261126194955_1_1\ncreating co-save\nSaving plugin list:\n\t[00]\tSkyrim.esm\n\t[FE:919]\tModOps - Face Forward.esp\nSaving SKSEDelayFunctorManager data...\ncleared save path\n"
ARMED = "[2026-11-27 03:37:00.227] [tid=73228] [info] event=QA_DATA_LOADED_ARMED tid=73228"
MENU_KEYS = {"I": "inventory_menu_open", "P": "magic_menu_open", "M": "map_menu_open", "J": "journal_menu_open"}
capture_stub = lambda label: {"path": f"fake/{label}.png"}
passing = lambda expected: {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}

class PausingNative(_flow.FakeNative):
    def __init__(self, stuck=False, escape_opens_pause=False):
        super().__init__()
        self.open_flag, self.stuck, self.escape_opens_pause = None, stuck, escape_opens_pause

    def request(self, command, **kw):
        reply = super().request(command, **kw)
        if "menu_blocked" in reply:
            reply = {**reply, **{n: reply.get(n) or (self.open_flag == n) for n in MENU_KEYS.values()}, "menu_blocked": bool(reply.get("menu_blocked") or self.open_flag)}
        return reply

    @property
    def blocked(self):
        return self.request("state")["menu_blocked"]

class PausingSender(_flow.FakeSender):
    def key(self, name, hold_ms=80):
        super().key(name, hold_ms)
        if name in MENU_KEYS:
            self.native.open_flag = MENU_KEYS[name]
        elif name == "Escape":
            if self.native.open_flag is None and self.native.escape_opens_pause:
                self.native.open_flag = "journal_menu_open"
            elif not (self.native.stuck and self.native.open_flag == "journal_menu_open"):
                self.native.open_flag = None

def fixture(stuck=False, escape_opens_pause=False):
    native, sender = PausingNative(stuck=stuck, escape_opens_pause=escape_opens_pause), PausingSender()
    sender.native = native
    return sender, native

class ExpiryAndRestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ini = Path(self.tmp.name)
        (self.ini / "SKSE").mkdir()
        self.log, self.launched = self.ini / "SKSE" / wq.COC_LOG, time.time() - 100

    def control(self):
        native = wq.NativeQAControl(SimpleNamespace(ini=str(self.ini)), 19904, launched_at=self.launched)
        native.started, native.request = True, mock.Mock(side_effect=wq.NativeQAError("NATIVE_REPLY_TIMEOUT"))
        return native

    def test_expiry_proof_and_restore_from_log(self):
        lines = QA_LOG.splitlines()
        older = [l.replace("03:52:00.266", "03:45:00.000") for l in lines[6:8]]
        other = "[2026-11-27 03:52:00.266] [tid=38424] [info] event=QA_CONTROL_REQUEST_SEEN request=x command=state tid=38424"
        self.assertEqual((lines[-3:], None, None, lines[-3:], None),
                         (wq.native_session_expiry_restore(lines), wq.native_session_expiry_restore(QA_LOG.replace("QA_NATIVE_STATE_RESTORED_VERIFIED", "QA_NATIVE_STATE_RESTORE_UNVERIFIED").splitlines()),
                          wq.native_session_expiry_restore(lines[:5] + older + [lines[5], lines[8]]), wq.native_session_expiry_restore(lines[:7] + [other] + lines[7:]), wq.native_session_expiry_restore(lines[:-1])))
        self.log.write_text(QA_LOG, encoding="utf-8")
        out = self.control().restore(alive=lambda: True)
        self.assertTrue((out["status"], out["source"]) == ("VERIFIED", "NATIVE_SESSION_EXPIRY_RESTORE") and "QA_NATIVE_SESSION_EXPIRED" in out["evidence"][-1])
        self.log.write_text("\n".join(lines[:-1]), encoding="utf-8")
        self.assertEqual({"status": "UNVERIFIED", "error": "NATIVE_REPLY_TIMEOUT"}, self.control().restore(alive=lambda: True))
        self.log.write_text(QA_LOG, encoding="utf-8")
        os.utime(self.log, (self.launched - 1000, self.launched - 1000))
        self.assertEqual("UNVERIFIED", self.control().restore(alive=lambda: True)["status"])

class UiBudgetAndMenuCloseTests(unittest.TestCase):
    def run_blocked(self, phase, blocked_label, deadline_s=1.5):
        release, reached = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        sender, native = fixture(escape_opens_pause=(phase == "mcm"))
        def judge(path, prompt, choices, expected, **kw):
            if blocked_label in path:
                reached.set()
                release.wait(30)
            return passing(expected)
        begin = time.monotonic()
        res = uiqa.run_ui_checks(sender, native, capture_stub, judge=judge, health_check=lambda: False, sleep=lambda _: None, phase=phase, deadline_s=deadline_s)
        return res, sender, native, reached, time.monotonic() - begin

    def test_slow_judge_and_session_deadline_cap_ui_budget(self):
        release, started, seen = threading.Event(), threading.Event(), []
        self.addCleanup(release.set)
        sender, native = _flow.FakeSender(), _flow.FakeNative()
        sender.native = native
        capture = lambda lbl: (seen.append(lbl) if lbl.startswith("ui-inventory") else (started.wait(5) if seen else None)) or capture_stub(lbl)
        judge = lambda path, prompt, choices, exp, **kw: (started.set(), release.wait(30)) and passing(exp) if "inventory" in path else passing(exp)
        begin = time.monotonic()
        res = uiqa.run_ui_checks(sender, native, capture, judge=judge, health_check=lambda: False, clock=lambda: 1000.0 if started.is_set() else 0.0, sleep=lambda _: None, phase="menus")
        self.assertTrue(time.monotonic() - begin < 10 and res["status"] == "UNVERIFIED" and next(r for r in res["checks"] if r["name"] == "inventory")["verdict"]["reason"] == "JUDGE_UI_BUDGET_EXCEEDED")
        s2, n2, ticks = _flow.FakeSender(), _flow.FakeNative(), iter(range(0, 10_000))
        s2.native = n2
        r2 = uiqa.run_ui_checks(s2, n2, capture_stub, judge=lambda *a, **k: {"status": "PASS"}, health_check=lambda: False, clock=lambda: float(next(ticks)), sleep=lambda _: None, phase="mcm", deadline_s=2.5)
        self.assertTrue(r2["budget_s"] == 1.5 and r2["status"] == "UNVERIFIED" and "UI_TIME_BUDGET" in r2["reason"])

    def test_navigation_judges_and_rechecks_are_bounded(self):
        res, sender, native, reached, took = self.run_blocked("menus", "skills-nav")
        step = next(n for n in res["navigation"] if n.get("step") == "skills")
        self.assertTrue(reached.is_set() and took < 8 and res["status"] == "UNVERIFIED" and not native.blocked and "Enter" not in sender.keys
                        and (step["verdict"]["reason"], step["choice"]) == ("JUDGE_UI_BUDGET_EXCEEDED", None))
        s_cut, n_cut = fixture()
        r_cut = uiqa.run_ui_checks(s_cut, n_cut, capture_stub, health_check=lambda: False, sleep=lambda _: None, phase="menus", deadline_s=1000.0,
                                   judge=lambda p, q, c, e, **k: {"status": "UNVERIFIED", "reason": "JUDGE_UI_BUDGET_EXCEEDED", "backend": None, "model": None} if "skills-nav" in p else passing(e))
        st_cut = next(n for n in r_cut["navigation"] if n.get("step") == "skills")
        self.assertTrue(not st_cut["enter_sent"] and "Enter" not in s_cut.keys and "UI_TIME_BUDGET" in r_cut["reason"] and not n_cut.blocked)
        rm, sm, nm, r_m, t_m = self.run_blocked("mcm", "mcm-nav-0")
        self.assertTrue(r_m.is_set() and t_m < 8 and rm["status"] == "UNVERIFIED" and not nm.blocked and "CLOSE_UNVERIFIED" not in rm["reason"])
        self.assertEqual(("JUDGE_UI_BUDGET_EXCEEDED", ["Escape", "Down", "Down", "Down", "Down", "Down", "Escape"], {"MCM_NAVIGATION_UNVERIFIED"}),
                         (rm["navigation"][0]["verdict"]["reason"], sm.keys, {c.get("reason") for c in rm["checks"] if c["name"].startswith("mcm_") and not c["name"].endswith("_closed")}))
        for blocked_exp, step_name in (("none", "mcm-row"), ("mod_selected", "mod-0")):
            rel = threading.Event()
            self.addCleanup(rel.set)
            s_b, n_b = fixture(escape_opens_pause=True)
            j_mcm = lambda p, q, c, exp, be=blocked_exp, rl=rel, **k: passing("mcm_open") if exp == "mcm_selected" else ((rl.wait(30), passing(exp))[1] if exp == be else passing(exp))
            b0 = time.monotonic()
            r_b = uiqa.run_ui_checks(s_b, n_b, capture_stub, judge=j_mcm, health_check=lambda: False, sleep=lambda _: None, clock=lambda: 0.0, phase="mcm", deadline_s=1.5)
            self.assertTrue(time.monotonic() - b0 < 8 and not n_b.blocked and "CLOSE_UNVERIFIED" not in r_b["reason"]
                            and next(n for n in r_b["navigation"] if n.get("step") == step_name)["verdict"]["reason"] == "JUDGE_UI_BUDGET_EXCEEDED")
        calls, now = [], [0.0]
        s_sf, n_sf = fixture()
        j_sf = lambda p, q, c, exp, **k: (calls.append(p), (now.__setitem__(0, 1000.0), {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": "other", "confidence": .4}})[1] if "inventory-recheck" not in p else passing(exp))[1]
        r_sf = uiqa.run_ui_checks(s_sf, n_sf, capture_stub, judge=j_sf, health_check=lambda: False, clock=lambda: now[0], sleep=lambda _: None, phase="menus")
        time.sleep(0.5)
        self.assertTrue(calls and not [c for c in calls if "recheck" in c] and next(r for r in r_sf["checks"] if r["name"] == "inventory")["status"] != "PASS" and r_sf["status"] == "UNVERIFIED")
        grp, c_cam, left, c_rc, c_late = {"screenshot": {"path": "a.png"}, "camera_extra_screenshot": {"path": "b.png"}}, [], [100.0], [], []
        o_cam = uiqa.camera_group_verdict(grp, judge=lambda *a, **k: c_cam.append(a) or passing("present"), time_left=lambda: 0.0)
        o_rc = uiqa.camera_group_verdict(grp, judge=lambda p, *a, **k: (c_rc.append(p), left.__setitem__(0, 0.0), {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": "other", "confidence": .4}})[2], time_left=lambda: left[0])
        o_late = wq.before_native_deadline(100.0, lambda: c_late.append(1), clock=lambda: 100.0)
        self.assertEqual((("UNVERIFIED", "JUDGE_NATIVE_SESSION_DEADLINE", []), ("UNVERIFIED", "JUDGE_NATIVE_SESSION_DEADLINE"), ("UNVERIFIED", "JUDGE_NATIVE_SESSION_DEADLINE", []), {"status": "PASS"}),
                         ((o_cam["status"], o_cam["reason"], c_cam), (o_rc["status"], o_rc["recheck_skipped"]), (o_late["status"], o_late["reason"], c_late), wq.before_native_deadline(100.0, lambda: {"status": "PASS"}, clock=lambda: 99.0)))
        self.assertTrue(c_rc and all(p == "a.png" for p in c_rc))

    def test_menu_closed_on_budget_expiry(self):
        for stuck in (False, True):
            s, n = fixture(stuck=stuck)
            r = uiqa.run_ui_checks(s, n, capture_stub, judge=lambda p, q, c, e, **k: passing(e), health_check=lambda: False, sleep=lambda _: None, phase="menus", clock=lambda s=s: 1000.0 if "J" in s.keys else 0.0)
            if not stuck:
                self.assertTrue((r["reason"], s.keys[-1], n.blocked) == ("TimeoutError:UI_TIME_BUDGET", "Escape", False) and ("cleanup_closed", "PASS") in [(c["name"], c["status"]) for c in r["checks"]])
            else:
                self.assertTrue("CLOSE_UNVERIFIED" in r["reason"] and r["status"] == "UNVERIFIED")
        now, (s3, n3), (s4, n4), ticks = [0.0], fixture(), fixture(), iter(range(0, 10_000))
        r3 = uiqa.run_ui_checks(s3, n3, lambda lbl: (now.__setitem__(0, 1000.0) if lbl == "ui-journal" else None) or capture_stub(lbl), judge=lambda p, q, c, e, **k: passing(e), health_check=lambda: False, sleep=lambda _: None, phase="menus", clock=lambda: now[0])
        r4 = uiqa.run_ui_checks(s4, n4, capture_stub, judge=lambda *a, **k: {"status": "PASS"}, health_check=lambda: False, clock=lambda: float(next(ticks)), sleep=lambda _: None, phase="mcm", deadline_s=2.5)
        self.assertTrue(("journal_closed", "PASS") in [(c["name"], c["status"]) for c in r3["checks"]] and not n3.blocked and "CLOSE_UNVERIFIED" not in r3["reason"]
                        and s4.keys[:1] == ["Escape"] and r4["budget_s"] == 1.5 and "UI_TIME_BUDGET" in r4["reason"])

class NativeStepCostAndSessionBudgetTests(unittest.TestCase):
    def test_step_cost_table_and_formulas(self):
        import modops_visits as visits
        req, cap = wq.NATIVE_REQUEST_TIMEOUT_S, wq.CAPTURE_TIMEOUT_S
        wp = req + wq.NATIVE_OCCLUSION_RECOVERY_S + 5 * cap
        v_cost = wq.console_cost_s("coc bleakfallsbarrow01") + wq.FOCUS_RETURN_S + visits.ARRIVAL_TIMEOUT_S + visits.STABLE_S + visits.POLL_S + wq.SKYLINK_TIMEOUT
        self.assertEqual((req + 12, wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S, wp, wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * req + wq.PERF_EXTENSION_MAX_S + wp,
                          wq.IDLE_SECONDS + wq.WALK_FOREGROUND_RETURN_S + cap, req + 2.0, v_cost, len(visits.VISITS) * v_cost),
                         (wq.NATIVE_RESTORE_S, wq.NATIVE_TAIL_S, wq.native_step_cost_s("walk_perf") * 0 + wq.native_step_cost_s("walk_post"), wq.native_step_cost_s("walk_perf"),
                          wq.native_step_cost_s("idle"), wq.native_step_cost_s("perf_yaw"), wq.native_step_cost_s("visit"), wq.native_step_cost_s("visits")))
        self.assertTrue(wq.NATIVE_RESERVE_S >= 20.0 and wq.native_step_cost_s("save_check") >= wq.SAVE_CHECK_GATE_SAVE_S + wq.SAVE_CHECK_GATE_LOAD_S + wq.SAVE_CHECK_POST_SECONDS
                        and wq.SAVE_CHECK_GATE_SAVE_S <= wq.SAVE_CHECK_SAVE_TIMEOUT and wq.SAVE_CHECK_GATE_LOAD_S <= wq.SAVE_CHECK_LOAD_TIMEOUT)
        with mock.patch.object(wq, "PERF_EXTENSION_MAX_S", 0):
            self.assertEqual(wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * req + wp, wq.native_step_cost_s("walk_perf"))
        with mock.patch.object(wq, "WALK_MAX_INTERRUPTIONS", 0), mock.patch.object(wq, "WALK_FOREGROUND_RETURN_S", 0.0):
            self.assertEqual(wq.WALK_SECONDS + 2 * req + wq.PERF_EXTENSION_MAX_S + wp, wq.native_step_cost_s("walk_perf"))
        cmd = "coc whiterunorigin"
        base = wq.console_cost_s(cmd)
        self.assertAlmostEqual(0.6 + 1.5 + 1.0 + 0.04 * (len(cmd) - 1) + 5 * cap, base)
        self.assertAlmostEqual(0.6 + cap, wq.console_cost_s("save x", save=True) - wq.console_cost_s("load x"))
        self.assertGreater(wq.console_cost_s("coc bleakfallsbarrow01"), 4.0)
        with mock.patch.object(wq, "CAPTURE_TIMEOUT_S", 10.0):
            self.assertAlmostEqual(base + 5 * (10.0 - cap), wq.console_cost_s(cmd))
        read = uiqa.CLOSE_READ_TIMEOUT_S
        self.assertEqual(4 * (0.2 + uiqa.CLOSE_POLLS * 0.25 + (1 + uiqa.CLOSE_POLLS) * read) + read, wq.native_step_cost_s("menu_close"))
        with mock.patch.object(uiqa, "CLOSE_READ_TIMEOUT_S", 6.0):
            self.assertAlmostEqual(105.8, wq.native_step_cost_s("menu_close"))
        end, chain = 10_000.0, sum(wq.native_step_cost_s(s) for s in ("walk_perf", "idle", "save_check")) + wq.NATIVE_TAIL_S
        self.assertAlmostEqual(end - sum(wq.native_step_cost_s(s) for s in wq.MENUS_LATER_STEPS) - wq.NATIVE_TAIL_S, wq.NativeSessionBudget(end).deadline_before(*wq.MENUS_LATER_STEPS))
        self.assertTrue("menu_close" in wq.MENUS_LATER_STEPS and wq.native_step_cost_s("save_check") + wq.SAVE_CHECK_SAVE_TIMEOUT < 10_000
                        and chain < wq.NATIVE_SESSION_S and chain + wq.native_step_cost_s("equipment_restore") + wq.native_step_cost_s("menu_close") < wq.NATIVE_SESSION_S)

    def test_session_budget_gates_and_replays(self):
        now = [1000.0]
        mk = lambda: wq.NativeSessionBudget(1900.0, clock=lambda: now[0])
        b = mk()
        self.assertEqual((900.0, 650.0), (b.session_left(), b.session_left(1250.0)))
        now[0] += 400
        self.assertEqual(500.0, b.session_left())
        b, now[0] = mk(), 1900.0 - wq.native_step_cost_s("save_check") - wq.NATIVE_TAIL_S
        self.assertTrue(b.fits("save_check"))
        now[0] += 0.5
        self.assertTrue(not b.fits("save_check") and b.skipped[-1]["step"] == "save_check")
        b, now[0] = mk(), 1900.0 - 410.7
        self.assertTrue(b.fits("save_check") and b.skipped == [] and wq.native_step_cost_s("save_check") + wq.NATIVE_TAIL_S < 310.7)
        b, now[0] = mk(), 1243.0
        now[0] += min(420.0, min(1900.0, b.deadline_before(*wq.MENUS_LATER_STEPS)) - now[0]) + wq.native_step_cost_s("equipment_restore") + wq.native_step_cost_s("menu_close")
        self.assertTrue(b.fits("walk_perf", extra=wq.native_step_cost_s("idle")))
        now[0] += wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle")
        self.assertTrue(not b.fits("save_check") and now[0] + wq.NATIVE_RESTORE_S <= 1900.0 - wq.NATIVE_RESERVE_S + 1e-9)
        b, step = mk(), wq.native_step_cost_s("walk_perf") + wq.native_step_cost_s("idle")
        now[0] = 1900.0 - step - wq.NATIVE_TAIL_S
        self.assertTrue(b.fits("walk_perf", extra=wq.native_step_cost_s("idle")))
        now[0] += (wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * wq.NATIVE_REQUEST_TIMEOUT_S + wq.PERF_EXTENSION_MAX_S
                   + wq.NATIVE_REQUEST_TIMEOUT_S + wq.NATIVE_OCCLUSION_RECOVERY_S + 5 * wq.CAPTURE_TIMEOUT_S + wq.IDLE_SECONDS + wq.WALK_FOREGROUND_RETURN_S + wq.CAPTURE_TIMEOUT_S)
        self.assertTrue(not b.fits("save_check") and now[0] + wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S <= 1900.0 + 1e-9)
        b, extra = mk(), wq.native_step_cost_s("walk_post") + wq.native_step_cost_s("idle")
        now[0] = 1900.0 - (wq.native_step_cost_s("perf_yaw") + extra + wq.NATIVE_TAIL_S)
        self.assertTrue(b.fits("perf_yaw", extra=extra))
        now[0] += 0.5
        self.assertTrue(not b.fits("perf_yaw", extra=extra) and b.skipped[-1]["step"] == "perf_yaw")
        b, now[0] = mk(), 1349.0
        self.assertTrue(b.fits("walk_perf", extra=wq.native_step_cost_s("idle")))
        now[0] += 66
        self.assertTrue(b.fits("save_check"))
        now[0] += 45
        self.assertTrue(b.fits("mcm_min", extra=wq.native_step_cost_s("visits") + wq.native_step_cost_s("menu_close")))
        for _ in range(2):
            now[0] += 40
            self.assertTrue(b.fits("visit"))
        self.assertEqual([], b.skipped)

    def test_session_deadlines_vision_jobs_tdm_and_skse_cosave(self):
        armed = wq.dt.datetime(2026, 11, 27, 3, 37, 0, 227000).timestamp()
        self.assertAlmostEqual(armed + wq.NATIVE_SESSION_S, wq.native_session_end([ARMED], armed - 70))
        self.assertAlmostEqual(armed + wq.NATIVE_SESSION_S - wq.NATIVE_TAIL_S, wq.native_session_deadline([ARMED], armed - 70))
        poster = armed + 531.0  # Run 28: kDataLoaded took 531 s before the deferred poster started
        stamp = wq.dt.datetime.fromtimestamp(poster).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        started = f"[{stamp}] [tid=73228] [info] event=QA_CLOCK_POSTER_STARTED tid=73228"
        self.assertAlmostEqual(poster + wq.NATIVE_SESSION_S, wq.native_session_end([ARMED, started], armed - 70))
        self.assertAlmostEqual(poster + wq.NATIVE_SESSION_S, wq.native_session_end([started, ARMED], armed - 70))
        self.assertAlmostEqual(poster + wq.NATIVE_SESSION_S, wq.native_session_end([started], armed + 5))
        old = wq.dt.datetime.fromtimestamp(armed - 100).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        stale = f"[{old}] [tid=1] [info] event=QA_CLOCK_POSTER_STARTED tid=1"  # previous session's poster, before launch
        self.assertAlmostEqual(armed + wq.NATIVE_SESSION_S, wq.native_session_end([stale, ARMED], armed - 70))
        self.assertAlmostEqual(poster + wq.NATIVE_SESSION_S, wq.native_session_end([stale, ARMED, started], armed - 70))
        for lines, launched in (([], armed - 70), ([ARMED], armed + 5), ([started], poster + 5)):
            self.assertAlmostEqual(launched + wq.NATIVE_SESSION_S, wq.native_session_end(lines, launched))
            self.assertAlmostEqual(launched + wq.NATIVE_SESSION_S - wq.NATIVE_TAIL_S, wq.native_session_deadline(lines, launched))
        done, pending, failed = concurrent.futures.Future(), concurrent.futures.Future(), concurrent.futures.Future()
        done.set_result({"status": "PASS"})
        failed.set_exception(RuntimeError("backend"))
        b0 = time.monotonic()
        out = wq.settle_vision_jobs({"third_person": pending, "first_person": done, "skip": {"status": "X"}}, deadline=100.0, clock=lambda: 101.0)
        self.assertTrue(time.monotonic() - b0 < 5 and pending.cancelled())
        self.assertEqual(({"status": "UNVERIFIED", "reason": "JUDGE_NATIVE_SESSION_DEADLINE:third_person"}, {"status": "PASS"}, {"status": "X"}, "JUDGE_RuntimeError:x"),
                         (out["third_person"], out["first_person"], out["skip"], wq.settle_vision_jobs({"x": failed}, deadline=1e12)["x"]["reason"]))
        al = gates.load_allowlists()
        r_tdm, r_unk = gates.gate_tdm(TDM_LOG, al, {"truedirectionalmovement.dll", "tk_dodge_re.dll", "truehud.dll"}), gates.gate_tdm(TDM_LOG, al, None)
        self.assertEqual(("PASS", "TDM_API_CLEAN", ["[W] Failed to obtain Dodge Framework API"]), (r_tdm["status"], r_tdm["reason"], gates.gate_tdm(TDM_LOG, al, {"dodgeframework.dll"})["api_errors"]))
        self.assertTrue(r_unk["status"] == "REPORTED" and "[W] Failed to obtain IDRC API" in r_unk["api_errors"])
        with tempfile.TemporaryDirectory() as tmp:
            root, prof = Path(tmp), Path(tmp) / "profiles/P"
            prof.mkdir(parents=True)
            (prof / "modlist.txt").write_text("", encoding="utf-8")
            (root / "overwrite/SKSE/Plugins").mkdir(parents=True)
            (root / "overwrite/SKSE/Plugins/DodgeFramework.dll").write_bytes(b"")
            self.assertIn("dodgeframework.dll", gates.enabled_plugin_dlls(SimpleNamespace(profile_dir=prof, mo2=root, game=root / "game")))
        cs = gates.gate_skse_cosave(SKSE_AUTOSAVE)
        self.assertEqual(("UNVERIFIED", "SKSE_PLUGIN_LIST_NOT_FOUND", "no co-save was loaded in this run (1 co-save(s) written)"), (cs["status"], cs["reason"], cs["detail"]))
