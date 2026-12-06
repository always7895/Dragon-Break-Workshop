"""Offline menu-stall and PLAY crash-safety regressions; no real launch."""
import base64, contextlib, datetime as dt, io, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import modops
import modops_autodebug as ad, modops_stability as stability, modops_worldqa as wq

_FRAMES = {
    "plain": ("menu-stall-120", "iX6HycStenSVxca/wrixqJWLdFBqaFhNXnqBipGWnGxZTEZLX1xlV1haXG54jJxhEDZSaXlkaHh2bXuDdI5RXAgLKEN2YHN9gnJuVDlXLUQJBAwXWWZtb0kxRDYlDQgxCAUDAgMTExwZIFx4NwsHAgMDAgICAhkeGhouGwcGAwIAAgMCAQEDEBAaFAUEBAMC", 73.63, 62.79),
    "news": ("menu-stall-300", "b2hznZaJZmR2lpWUmJKKfXRvY0xfXVJLV2hqdoaaf1xSS0VJWFVaUlRUVmBmcXhYETJQXmVaXWZlYGhYTl9AMgUJJ0dgVWBna2JgRzpHLj0HAQsPNz8+PS4hKh0UBAIcAQAAAAADAwQEBQ0QBgECAwIAAAAAAAMEBAQIAwEAAQIEAgAAAAAAAgMEAwAAAAAA", 56.87, 54.01),
    "news151": ("menu-stall-151", "b2h0npaJZmV2lpWUl5KKfXRuY01fXVJMV2hqdYWaflxVS0RIWFVaUVRUVmBmcXdZETNPXmVaXmVlYWhYTl9CMwUJJkZhVWBna2JgSDlGKkAHAQsQNT8+PS4gKRwUBQIZAQAAAAADAwQEBQ0QBwECAwIAAAAAAAQEBAQIAwEAAQIEAgAAAAAAAgIEAwAAAAAA", 56.87, 54.04),
}

def live_menu_frame(kind="plain"):
    label, encoded, mean, spread = _FRAMES.get(kind, _FRAMES["plain"])
    cells = list(base64.b64decode(encoded))
    assert len(cells) == 144
    return {"path": f"offline-fixture/{label}.png", "image": {"mean_luma": mean, "spread_luma": spread, "grid_size": [16, 9], "grid": cells}}

def loading_frame():
    return {"path": "offline-fixture/loading.png", "image": {"mean_luma": 79.0, "spread_luma": 40.0, "grid_size": [16, 9], "grid": [(15 + (i * 71 % 145)) for i in range(144)]}}

def console_shaded(frame):
    grid = [max(0, v - 35) if i >= 80 else v * 0.75 for i, v in enumerate(frame["image"]["grid"])]
    frame["image"]["grid"], frame["image"]["mean_luma"] = grid, sum(grid) / len(grid)
    return frame

class MenuStallFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ctx = SimpleNamespace(mo2=root / "MO2", game=root / "game", ini=root / "ini", profile="Smoke",
                                   profile_dir=root / "profile", backup=root / "backups", _go_launch_budget=None)
        for f in (self.ctx.mo2, self.ctx.game, self.ctx.ini, self.ctx.profile_dir, self.ctx.backup):
            f.mkdir(parents=True)
        import modops_hostlock
        for name in ("guard_game_launch", "handoff_gpu_to_skyrim"):
            p = mock.patch.object(modops_hostlock, name, lambda *_a, **_kw: None)
            p.start()
            self.addCleanup(p.stop)

    def simulate(self, screen="menu", *, signal=False, native_arrival=None):
        clock = SimpleNamespace(now=0.0)
        clock.monotonic, clock.time, clock.sleep = lambda: clock.now, lambda: 1762000000.0 + clock.now, lambda s: setattr(clock, "now", clock.now + s)
        game, sent, shots, cpu = {"started": False, "console_open": False, "typed": []}, [], [], {"value": 0}
        class Sender:
            sent, _last_injected_tick = 0, None
            def __init__(self, _pid): pass
            def guard(self): pass
            def key(self, name):
                self.sent += 1
                sent.append(name)
                if name == "Grave": game["console_open"] = not game["console_open"]
                elif name == "Enter":
                    if game["console_open"] and "".join(game["typed"]) == "coc riverwood":
                        game["resend"], game["console_open"] = True, False
                elif game["console_open"]:
                    game["typed"].append(" " if name == "Space" else name.lower())
        def screenshot(pid, path, **kw):
            if screen == "slow_capture" and path.name.startswith("menu-resend-"):
                clock.sleep(1.5)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"offline-fake")
            shots.append(path)
            frame = loading_frame() if screen in ("command_loading", "papyrus_loading") else live_menu_frame("news" if screen in ("news", "news_then_console") else "plain")
            if game["console_open"]:
                console_shaded(frame)
            return {**frame, "path": str(path)}
        def activity(ctx, since, *, coc_at=None, include_coc_second=False):
            if native_arrival is not None and include_coc_second and clock.now >= 35:
                cmd = 1762000005.0
                return {"signal": "papyrus_activity", "verified": False, "coc_at": cmd, "burst_at": cmd, "burst_lines": 568, "followup_at": cmd + 30, "followup_delay": 30}
            if signal and game.get("resend") and clock.now >= 150:
                return {"signal": "papyrus_activity", "verified": False, "coc_at": coc_at, "burst_at": coc_at + 3, "burst_lines": 40, "followup_at": coc_at + 25, "followup_delay": 22}
            return None
        def coc_lines(*a):
            if screen == "command_loading":
                return ["[2026-11-16 04:15:11] event=COC_SUBMITTED command[coc riverwood] execute[true]"]
            ev = ["[2026-11-16 04:15:11] event=QA_DATA_LOADED_ARMED"] if screen == "menu_coc_logged" else []
            if clock.now >= 180 and screen not in ("hung", "papyrus_loading"):
                ev.append("[2026-11-16 04:18:11] event=QA_MENU_NOT_READY timeout_180s")
            if screen == "late_command" and game.get("walked"):
                ev.append(f"[{dt.datetime.fromtimestamp(1762000000 + clock.now - 1):%Y-%m-%d %H:%M:%S}] event=COC_SUBMITTED command[coc riverwood] execute[true]")
            return ev
        st = mock.Mock(latest_crash=mock.Mock(return_value=None), skyrim_dll_dialog=mock.Mock(return_value=None), _data_loaded=mock.Mock(return_value=True), MENU_TIMEOUT=5, MENU_SETTLE=0)
        st.skyrim_pids.side_effect = lambda: {4242} if game["started"] else set()
        st._process_cpu_seconds.side_effect = lambda *a: cpu.update(value=cpu["value"] + 4) or float(cpu["value"])
        st.FocusRecovery.return_value = SimpleNamespace(events=[], is_front=lambda: True)
        res = wq._base_result()
        res["evidence"]["skylink_qa"] = {"status": "disabled"}
        walk = lambda *a, **kw: ((clock.sleep(8), game.__setitem__("walked", True)) if screen == "late_command" else None,
                                  {"seconds": 8.0, "actions": 10, "refused": False, "status": "DONE", "log": [], "interruptions": [], "failure": False})[-1]
        native = mock.Mock(cleanup=mock.Mock(return_value=[]), restore=mock.Mock(return_value={"status": "VERIFIED"}))
        native.request.return_value = {"pid": 4242, "schema": "modops.qa-control.v1", "command": "state", "request_id": "a" * 32, "ok": True, "ready": native_arrival is True,
                                       "control_map_present": True, "movement_controls_enabled": True, "menu_blocked": False, "first_person": False, "third_person": True}
        watch = lambda *a: SimpleNamespace(done=False, poll=lambda: False, evidence=lambda: {"done": False, "events": []})
        ime = lambda pid: SimpleNamespace(last={"status": "IME_CLOSED", "pid": pid}, ensure=lambda **kw: {"status": "IME_CLOSED", "pid": pid})
        with contextlib.ExitStack() as stack:
            for tgt, name, val in (
                    (wq, "time", clock), (modops, "skyrim_running", lambda: game["started"]),
                    (wq.subprocess, "Popen", lambda *a, **kw: game.update(started=True) or mock.Mock(poll=mock.Mock(return_value=0))),
                    (wq, "SignalWatch", watch), (wq, "InputSender", Sender), (wq, "NativeQAControl", mock.Mock(return_value=native)),
                    (wq, "run_action_qa", lambda *a, **kw: {"status": "PASS"}), (wq, "protect_qa_player", lambda *a, **kw: {"status": "SENT", "command": "prepare"}),
                    (wq, "coc_plugin_evidence", lambda *a: {"loaded": True}), (wq, "coc_command_failure", lambda *a: next((l for l in coc_lines() if "event=QA_MENU_NOT_READY" in l), None)),
                    (wq, "skylink_enabled", lambda *a: False), (wq, "_papyrus_marker", lambda *a: (100, 1) if screen == "papyrus_loading" and clock.now >= 30 else None),
                    (wq, "_coc_log_lines", coc_lines), (wq, "owned_skyrim_window_hung", lambda *a: {"source": "IsHungAppWindow", "window_found": True, "hung": screen == "hung"}),
                    (wq, "_foreground_pid", lambda: 4242), (wq, "_foreground_hwnd", lambda: 1234), (wq, "_skyrim_hwnd", lambda _p: 1234),
                    (wq, "capture_window", screenshot), (wq, "papyrus_activity_signal", activity), (wq, "walk_phase", walk),
                    (wq, "recover_after_walk_occlusion", lambda *a, **kw: ({"triggered": False}, False)),
                    (wq, "evaluate_world_calibration", lambda *a, **kw: {"status": "PASS", "reason": "WORLD_PASS", "checks": {}}),
                    (wq, "WORLD_TIMEOUT", 240), (wq, "WORLD_SETTLE", 0), (wq, "SAMPLE_EVERY", 9999), (wq, "CHECK_EVERY", 3)):
                stack.enter_context(mock.patch.object(tgt, name, val))
            stack.enter_context(mock.patch("modops_ime.GameImeGuard", ime))
            stack.enter_context(mock.patch("modops_worldqa_startup.await_action_startup_quiet", lambda **kw: {"status": "PASS"}))
            wq._run(self.ctx, st, res, walk_seconds=8, idle_seconds=5, screenshots=True, run_dir=self.ctx.profile_dir)
        if native_arrival is not None:
            native.request.assert_any_call("state", timeout=1.0)
            native.cleanup.assert_called_once_with()
            if not native_arrival:
                native.restore.assert_not_called()
        return res, sent, shots, clock

    def staged_resend(self, *, news_stage=None):
        keys, captures = [], []
        sender = SimpleNamespace(sent=0, guard=lambda: None)
        sender.key = lambda name: (setattr(sender, "sent", sender.sent + 1), keys.append(name))
        def capture(label):
            captures.append(label)
            st = label.removeprefix("menu-resend-")
            return live_menu_frame("plain") if st == "before" else (live_menu_frame("news") if st == news_stage else console_shaded(live_menu_frame("plain")))
        res = wq.resend_coc_from_menu(sender, menu_frame=live_menu_frame("plain"), capture=capture, sleep=lambda _: None)
        self.assertEqual(sender.sent, len(keys))
        return res, keys, captures

    def manual_world_fixture(self):
        from test_smoke_worldqa import WorldCalibrationSmoke
        world = WorldCalibrationSmoke().world_fixture()
        launch = dt.datetime.fromisoformat(world["evidence"]["launched_at"]).timestamp()
        proof = world["evidence"]
        proof["timeline"] = [{"t": 12, "event": "data_loaded"}, {"t": 13, "event": "menu_settled"}, {"t": 170, "event": "world_signal"}, {"t": 190, "event": "walk_start"}, {"t": 230, "event": "walk_end"}, {"t": 270, "event": "idle_end"}]
        proof["coc_on_load"].update(command_at=None, log_tail=[])
        proof["papyrus_activity"].update(coc_at=launch + 133, burst_at=launch + 137, followup_at=launch + 159)
        for row, new_t in zip(proof["calibration"]["samples"], (232, 250, 270)):
            row["t"] = new_t
        proof["menu_stall_samples"] = [{"t": 133, "since_menu_s": 120, "screen_state": "MAIN_MENU", "window": {"source": "IsHungAppWindow", "window_found": True, "hung": False}}]
        proof["coc_resend"] = {"t": 133, "command_at": launch + 133, "reason": "STILL_AT_MENU after 120 s", "result": {"status": "SENT", "command": "coc riverwood", "keys": len("coc riverwood") + 2}, "coc_log_at_idle_end": {"checked": True, "commands": [], "late_line": None}}
        return world

    def test_resend_flows_and_non_resend_stalls(self):
        expected_keys = ["Grave"] + [("Space" if x == " " else x.upper()) for x in "coc riverwood"] + ["Enter"]
        out, sent, shots, clock = self.simulate(signal=True)
        resend, rows = out["evidence"]["coc_resend"], out["evidence"]["menu_stall_samples"]
        self.assertEqual(("PASS", "WORLD_PASS", "SENT", expected_keys, [30, 60, 90, 120]), (out["status"], out["reason"], resend["result"]["status"], sent, [round(r["since_menu_s"]) for r in rows[:4]]))
        self.assertGreaterEqual(resend["t"] - next(r["t"] for r in out["evidence"]["timeline"] if r["event"] == "menu_settled"), 120)
        self.assertTrue(all(not r["window"]["hung"] and r["cpu_delta_s"] is not None and r["coc_last_line"] is None and r["screen_state"] == "MAIN_MENU" and r["menu_visual"]["unobscured"] and Path(r["screenshot"]["path"]).is_file() for r in rows[:4]))
        self.assertTrue(all(r.get("resend_deferred") == "QA_COC_STILL_ARMED" for r in rows[3:5]) and "QA_MENU_NOT_READY" in rows[-1]["coc_last_line"] and shots and clock.now >= 150)

        out, sent, shots, _ = self.simulate("menu_coc_logged", signal=True)
        rows, r_res = out["evidence"]["menu_stall_samples"], out["evidence"]["coc_resend"]["result"]
        self.assertEqual(("PASS", "WORLD_PASS", "SENT", "COC_SUBMITTED", len("coc riverwood") + 2, 1, 1, "OPEN_PROOF", True),
                         (out["status"], out["reason"], r_res["status"], r_res["reason"], r_res["keys"], sent.count("Grave"), sent.count("Enter"), r_res["console_open_proof"]["reason"], r_res["typed_console_proof"]["open"]))
        self.assertTrue(all(r["screen_state"] == "MAIN_MENU" and "COC_SUBMITTED" not in (r["coc_last_line"] or "") for r in rows))
        self.assertTrue(any("QA_MENU_NOT_READY" in (r["coc_last_line"] or "") for r in rows) and any(p.name == "menu-resend-typed.png" for p in shots))

        out, sent, _, _ = self.simulate("slow_capture", signal=True)
        resend = out["evidence"]["coc_resend"]
        self.assertEqual(("PASS", "WORLD_PASS", out["evidence"]["menu_stall_samples"][5]["t"], "SENT", 1), (out["status"], out["reason"], resend["t"], resend["result"]["status"], sent.count("Enter")))
        self.assertGreater(resend["finished_at"] - resend["t"], 4)

        out, sent, _, _ = self.simulate("late_command", signal=True)
        resend = out["evidence"]["coc_resend"]
        log = resend["coc_log_at_idle_end"]
        self.assertTrue(log["checked"] and len(log["commands"]) == 1 and "command[coc riverwood]" in resend["late_command_line"] and log["commands"][0]["line"] == log["late_line"] and log["commands"][0]["at"] > resend["command_at"] + 1.5 and "Enter" in sent)

        out, sent, _, clock = self.simulate("news")
        rows, r_res = out["evidence"]["menu_stall_samples"], out["evidence"]["coc_resend"]["result"]
        self.assertEqual(("UNVERIFIED", "MAIN_MENU_NEWS_BLOCKING", [], "REFUSED", "MAIN_MENU_NEWS_BLOCKING", 0, 0, "MAIN_MENU"),
                         (out["status"], out["reason"], sent, r_res["status"], r_res["reason"], r_res["keys"], r_res["partial"], out["evidence"]["menu_stall_final"]["screen_state"]))
        self.assertTrue(rows and all(r["screen_state"] == "MAIN_MENU" and r["menu_visual"]["overlay_blocking"] for r in rows) and clock.now < 200)

        for screen, exp_reason in (("hung", "MENU_HUNG"), ("command_loading", "LOADING_STALL"), ("papyrus_loading", "LOADING_STALL")):
            out, sent, _, _ = self.simulate(screen)
            self.assertEqual(("UNVERIFIED", exp_reason, [], False), (out["status"], out["reason"], sent, "coc_resend" in out["evidence"]))
            if screen == "command_loading":
                self.assertTrue(any(r["coc_last_line"] for r in out["evidence"]["menu_stall_samples"]))

        for ready in (False, True):
            out, sent, _, _ = self.simulate("command_loading", native_arrival=ready)
            self.assertEqual(([], False), (sent, "coc_resend" in out["evidence"]))
            self.assertEqual(("PASS", "WORLD_PASS", 4242, "DONE") if ready else ("UNVERIFIED", "LOADING_STALL", False),
                             (out["status"], out["reason"], out["evidence"]["papyrus_activity"]["native_state"]["pid"], out["walk"]["status"]) if ready else (out["status"], out["reason"], "papyrus_activity" in out["evidence"]))

    def test_visual_classification_and_staged_resend_guards(self):
        plain, news, shaded, load = live_menu_frame("plain"), live_menu_frame("news"), console_shaded(live_menu_frame("plain")), loading_frame()
        normal, blocked, proof = wq.menu_stall_visual_proof(plain), wq.menu_stall_visual_proof(news), wq.menu_stall_visual_proof(shaded)
        self.assertEqual(("MAIN_MENU", True, "MAIN_MENU", False, True, "MAIN_MENU", True, False),
                         (normal["state"], normal["unobscured"], blocked["state"], blocked["unobscured"], blocked["overlay_blocking"], proof["state"], proof["overlay_blocking"], proof["unobscured"]))
        self.assertTrue(blocked["grid_delta"] > 16 and 0.96 < blocked["correlation"] < 0.97 and proof["correlation"] > 0.94 and proof["grid_delta"] > 1.0)
        self.assertAlmostEqual(0, normal["grid_delta"], delta=0.5)
        win = {"window_found": True, "hung": False}
        with mock.patch.object(wq, "_coc_log_lines", return_value=["command[coc riverwood] execute[true]"]), mock.patch.object(wq, "_papyrus_marker", return_value=(100, 100)):
            for f in (plain, news, shaded):
                self.assertEqual("MAIN_MENU", wq.classify_menu_stall(self.ctx, 1, None, win, frame=f))
        self.assertNotEqual("MAIN_MENU", wq.menu_stall_visual_proof(load)["state"])
        with mock.patch.object(wq, "_coc_log_lines", return_value=["event=COC_SUBMITTED command[coc riverwood] execute[true]"]), mock.patch.object(wq, "_papyrus_marker", return_value=None):
            self.assertEqual("LOADING_SCREEN", wq.classify_menu_stall(self.ctx, 1, None, win, frame=load))
        self.assertEqual("UNKNOWN", wq.classify_menu_stall(self.ctx, 1, None, {"window_found": False, "hung": None}, frame=plain))
        for kind in ("news151", "news"):
            p = wq.menu_stall_news_overlay_proof(live_menu_frame(kind))
            self.assertTrue(p["matched"] and p["correlation"] >= 0.98 and p["grid_delta"] <= 3.0 and p["source"] == "pinned_20261116_menu_news_300")

        res, keys, _ = self.staged_resend(news_stage=None)
        expected_keys = ["Grave"] + ["Space" if c == " " else c.upper() for c in "coc riverwood"] + ["Enter"]
        self.assertEqual(("SENT", "COC_SUBMITTED", expected_keys, "OPEN_PROOF", True, {"open", "open-paused", "typed"}),
                         (res["status"], res["reason"], keys, res["console_open_proof"]["reason"], res["typed_console_proof"]["open"], set(res["news_overlay_checks"])))
        self.assertTrue(all(not r["matched"] and r["correlation"] is not None and r["grid_delta"] is not None for r in res["news_overlay_checks"].values()))

        for stage, exp_caps in (("open", ["menu-resend-before", "menu-resend-open"]), ("open-paused", ["menu-resend-before", "menu-resend-open", "menu-resend-open-paused"])):
            res, keys, caps = self.staged_resend(news_stage=stage)
            p = res["news_overlay_checks"][stage]
            self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING", ["Grave"], exp_caps, 1, None), (res["status"], res["reason"], keys, caps, res["keys"], res["command_at"]))
            self.assertTrue(p["matched"] and p["correlation"] >= 0.98 and p["grid_delta"] <= 3.0)

        res, keys, caps = self.staged_resend(news_stage="typed")
        self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING", expected_keys[:-1], ["menu-resend-before", "menu-resend-open", "menu-resend-open-paused", "menu-resend-typed"], None, len("coc riverwood") + 1),
                         (res["status"], res["reason"], keys, caps, res["command_at"], res["keys"]))
        self.assertTrue(res["news_overlay_checks"]["typed"]["matched"] and not res["news_overlay_checks"]["open"]["matched"] and not res["news_overlay_checks"]["open-paused"]["matched"])

        seen, sender = [], SimpleNamespace(sent=0, guard=lambda: None, key=lambda _: None)
        out = wq.resend_coc_from_menu(sender, menu_frame=plain, capture=lambda l: seen.append(l) or news)
        self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING", ["menu-resend-before"], 0), (out["status"], out["reason"], seen, sender.sent))
        for frame in (None, load, {"error": "SCREENSHOT_BLANK"}):
            out = wq.resend_coc_from_menu(sender, menu_frame=frame, capture=lambda _: plain)
            self.assertEqual(("REFUSED", "MAIN_MENU_NOT_PROVEN", 0), (out["status"], out["reason"], sender.sent))

    def test_manual_coc_provenance_and_delayed_reload(self):
        world = self.manual_world_fixture()
        dec = wq.evaluate_world_calibration(world)
        self.assertEqual(("PASS", "WORLD_PASS", True, "foreground_guarded_console"),
                         (dec["status"], dec["reason"], all(r["passed"] for r in dec["checks"].values()), dec["checks"]["coc_current_launch"]["actual"]["command_source"]))
        world["walk"]["actions"] = 0
        w0 = wq.evaluate_world_calibration(world)
        self.assertTrue(w0["status"] != "PASS" and not w0["checks"]["walk_completed"]["passed"])
        world["walk"]["actions"] = 32
        world["evidence"]["menu_stall_samples"][0]["window"]["hung"] = True
        self.assertFalse(wq.evaluate_world_calibration(world)["checks"]["coc_current_launch"]["passed"])

        world = self.manual_world_fixture()
        delayed = dt.datetime.fromisoformat(world["evidence"]["launched_at"]).timestamp() + 210
        line = f"[{dt.datetime.fromtimestamp(delayed):%Y-%m-%d %H:%M:%S}] command[coc riverwood] execute[true]"
        resend = world["evidence"]["coc_resend"]
        resend["coc_log_at_idle_end"].update(commands=[{"at": delayed, "line": line}], late_line=line)
        resend["late_command_line"] = line
        dec = wq.evaluate_world_calibration(world)
        self.assertEqual(("UNVERIFIED", "WORLD_CHECK_NO_SECOND_COC", False, line),
                         (dec["status"], dec["reason"], dec["checks"]["no_second_coc"]["passed"], dec["checks"]["no_second_coc"]["actual"]["late_command_line"]))
        resend.pop("coc_log_at_idle_end")
        self.assertFalse(wq.evaluate_world_calibration(world)["checks"]["no_second_coc"]["passed"])
        stamp_line = f"[{dt.datetime.fromtimestamp(1700000210):%Y-%m-%d %H:%M:%S}] event=COC_SUBMITTED command[coc riverwood] execute[true]"
        with mock.patch.object(wq, "_coc_log_lines", return_value=["plugin initialized", stamp_line]):
            self.assertEqual([{"line": stamp_line, "at": 1700000210.0}], wq.coc_command_rows(self.ctx, 1700000000))

class PlayCrashSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ctx = SimpleNamespace(mo2=root / "MO2", game=root / "game", ini=root / "ini", profile="Smoke",
                                   profile_dir=root / "profile", backup=root / "backups", catalogue=root / "catalog.json", _go_report={"mode": "VERIFY"})
        for f in (self.ctx.mo2, self.ctx.game, self.ctx.ini, self.ctx.profile_dir, self.ctx.backup):
            f.mkdir(parents=True)

    def test_verify_quarantine_vs_system_faults_and_play_report_only(self):
        triage = {"faulting_module": "Bad.dll+0x15", "stack_hits": []}
        with mock.patch.object(ad, "_providers", return_value={"bad.dll": "BadMod"}), mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            self.assertEqual("BadMod", ad.select_evidence_culprit(self.ctx, triage))
            for fault in ("ntdll.dll+0x42", "ucrtbase.dll+0x42"):
                t_sys = {"faulting_module": fault, "stack_hits": ["Bad.dll+0x15"]}
                self.assertEqual(("unknown", (False, "NO_EVIDENCE")), (ad.select_evidence_culprit(self.ctx, t_sys), ad.can_quarantine(self.ctx, t_sys["probable_mod"], [])))
            self.assertEqual("unknown", ad.select_evidence_culprit(self.ctx, {"faulting_module": "ucrtbase.dll+0x42", "stack_hits": []}, crash_mapping={"mapping": {"probable_mod": "BadMod", "stack_source": None, "via": "plugin:Bad.esp"}}))

        output, snap = io.StringIO(), self.ctx.backup / "snapshot-before-quarantine"
        with mock.patch.object(ad, "_active_plugin_masters", return_value=(False, "NO_ACTIVE_PLUGIN_DEPENDENT")), \
             mock.patch.object(stability, "_enabled_mod_names", return_value=["BadMod", "Other"]), \
             mock.patch.object(stability, "_quarantine") as mark_dis, mock.patch.object(stability, "_set_mods") as set_mods, \
             mock.patch.object(stability, "_sync_active_plugins_after_isolation"), mock.patch.object(modops, "repair_active_masters"), \
             mock.patch.object(modops, "snapshot", return_value=snap), mock.patch.object(ad, "_active_plugin_names", return_value=[]), contextlib.redirect_stdout(output):
            res = ad.quarantine(self.ctx, triage["probable_mod"], [{"name": "BadMod", "plugins": ["Bad.esp"]}])
        self.assertEqual("QUARANTINED", res["status"])
        mark_dis.assert_called_once_with(self.ctx, ["BadMod"])
        set_mods.assert_called_once_with(self.ctx, ["Other"])
        self.assertTrue(all(s in output.getvalue() for s in (str(snap), "restore --snapshot", "BadMod")))

        self.ctx._go_report, self.ctx._go_rollback_snapshot = {"mode": "PLAY"}, self.ctx.backup / "snapshot-play"
        marker = self.ctx.profile_dir / ".modops-minimal-profile.json"
        marker.write_text("{}", encoding="utf-8")
        os.utime(marker, (100, 100))
        save = self.ctx.profile_dir / "saves" / "Played.ess"
        save.parent.mkdir()
        save.write_bytes(b"save")
        os.utime(save, (200, 200))
        with mock.patch.object(stability, "_quarantine", side_effect=AssertionError("no quarantine")), mock.patch.object(stability, "_set_mods", side_effect=AssertionError("no disable")):
            res = ad.quarantine(self.ctx, "BadMod", [{"name": "BadMod"}])
        report = self.ctx.profile_dir / "modops-play-crash-repair.json"
        self.assertEqual(("REPORT_ONLY", [], True, str(save)), (res["status"], res["auto_disabled"], res["save_protection"]["played_save"], res["save_protection"]["latest_save"]))
        self.assertTrue(str(self.ctx._go_rollback_snapshot) in res["restore_command"] and "BadMod" in report.read_text(encoding="utf-8"))

    def test_plain_launch_qa_guards_and_go_pass_log(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_bytes(f"\ufeff+{wq.COC_MOD}\n+NormalMod\n+{wq.SKYLINK_MOD}\n-Other\n".encode("utf-8"))
        qa = self.ctx.mo2 / "mods" / wq.COC_MOD / wq.COC_DLL
        qa.parent.mkdir(parents=True)
        qa.write_bytes(b"fixture only")
        snapshot = self.ctx.backup / "qa-before-play"
        with mock.patch.object(modops, "snapshot", return_value=snapshot) as snap, mock.patch.object(wq, "ensure_qa_mod", side_effect=AssertionError("forbidden")):
            res = wq.prepare_plain_launch_qa(self.ctx)
        snap.assert_called_once_with(self.ctx)
        text = modlist.read_text(encoding="utf-8-sig")
        self.assertTrue(modlist.read_bytes().startswith(b"\xef\xbb\xbf") and str(snapshot) in res["restore_command"] and all(s in text for s in ("+NormalMod", "-" + wq.COC_MOD, "-" + wq.SKYLINK_MOD)))
        self.assertCountEqual([wq.COC_MOD, wq.SKYLINK_MOD], res["disabled"])

        modlist.write_text("+NormalMod\n+" + wq.COC_MOD + "\n", encoding="utf-8")
        payload = self.ctx.mo2 / "overwrite" / wq.COC_DLL
        payload.parent.mkdir(parents=True)
        payload.write_bytes(b"not a real dll")
        before = modlist.read_bytes()
        with mock.patch.object(modops, "snapshot", side_effect=AssertionError("no snapshot")), self.assertRaisesRegex(modops.ModopsError, "outside owned QA mods"):
            wq.prepare_plain_launch_qa(self.ctx)
        self.assertEqual(before, modlist.read_bytes())

        with mock.patch.object(wq, "restore_stale_overrides"), mock.patch.object(wq, "prepare_plain_launch_qa", side_effect=modops.ModopsError("QA file found")) as gate, \
             mock.patch.object(modops, "game_save_backup", side_effect=AssertionError("no backup")), mock.patch.object(modops.subprocess, "Popen", side_effect=AssertionError("no launch")), \
             self.assertRaisesRegex(modops.ModopsError, "QA file found"):
            modops.launch(self.ctx, keep_open=True, play_session=True)
        gate.assert_called_once_with(self.ctx)

        result = {"status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"}, "profile_restored": True, "game_closed": True, "ime": {"status": "IME_CLOSED"},
                  "evidence": {"coc_resend": {"result": {"status": "SENT"}, "t": 133}}, "attempts": []}
        self.ctx._go_report = {"mode": "VERIFY", "result": "PRELAUNCH", "prune": {"ran": False}}
        self.ctx._go_launch_budget = SimpleNamespace(launch_attempts=1, game_pids={4242}, wer_clones=[])
        output = io.StringIO()
        with mock.patch.object(wq, "advisor_wanted", return_value=False), mock.patch.object(wq, "world_qa", return_value=result), mock.patch.object(modops, "prune"), contextlib.redirect_stdout(output):
            code = modops.run_one_game_stage(self.ctx, SimpleNamespace(), [])
        self.assertEqual((0, "VERIFY_PASS", 133), (code, self.ctx._go_report["result"], self.ctx._go_report["coc_resend"]["t"]))
        self.assertIn("[world] PASS WORLD_PASS (coc resend: menu stall classified as QA trigger artifact)", output.getvalue())

if __name__ == "__main__":
    unittest.main()
