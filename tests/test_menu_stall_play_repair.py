"""Offline menu-stall and PLAY crash-safety regressions; no real launch."""
import base64
import contextlib
import copy
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import modops
import modops_autodebug as ad
import modops_stability as stability
import modops_worldqa as wq


# Independently pinned 16x9 cell values (rounded to the nearest luminance
# level) from the READ-ONLY live report modops-world.json, 20261116-041427:
# menu-stall-120.png (plain menu background, 73.63 mean) and
# menu-stall-300.png (same menu with Bethesda news + console, 56.87 mean).
# Test fixtures never access E: at test runtime.
_LIVE_MENU_120 = (
    "iX6HycStenSVxca/wrixqJWLdFBqaFhNXnqBipGWnGxZTEZLX1xlV1haXG54jJxh"
    "EDZSaXlkaHh2bXuDdI5RXAgLKEN2YHN9gnJuVDlXLUQJBAwXWWZtb0kxRDYlDQgx"
    "CAUDAgMTExwZIFx4NwsHAgMDAgICAhkeGhouGwcGAwIAAgMCAQEDEBAaFAUEBAMC"
)
_LIVE_NEWS_CONSOLE_300 = (
    "b2hznZaJZmR2lpWUmJKKfXRvY0xfXVJLV2hqdoaaf1xSS0VJWFVaUlRUVmBmcXhY"
    "ETJQXmVaXWZlYGhYTl9AMgUJJ0dgVWBna2JgRzpHLj0HAQsPNz8+PS4hKh0UBAIc"
    "AQAAAAADAwQEBQ0QBgECAwIAAAAAAAMEBAQIAwEAAQIEAgAAAAAAAgMEAwAAAAAA"
)
_LIVE_NEWS_CONSOLE_151 = (
    "b2h0npaJZmV2lpWUl5KKfXRuY01fXVJMV2hqdYWaflxVS0RIWFVaUVRUVmBmcXdZE"
    "TNPXmVaXmVlYWhYTl9CMwUJJkZhVWBna2JgSDlGKkAHAQsQNT8+PS4gKRwUBQIZAQ"
    "AAAAADAwQEBQ0QBwECAwIAAAAAAAQEBAQIAwEAAQIEAgAAAAAAAgIEAwAAAAAA"
)


def live_menu_frame(kind="plain"):
    label, encoded, mean, spread = (
        ("menu-stall-151", _LIVE_NEWS_CONSOLE_151, 56.87, 54.04)
        if kind == "news151" else
        ("menu-stall-300", _LIVE_NEWS_CONSOLE_300, 56.87, 54.01)
        if kind == "news" else
        ("menu-stall-120", _LIVE_MENU_120, 73.63, 62.79))
    cells = list(base64.b64decode(encoded))
    assert len(cells) == 144
    return {"path": "offline-fixture/" + label + ".png",
            "image": {"mean_luma": mean, "spread_luma": spread,
                      "grid_size": [16, 9], "grid": cells}}


def loading_frame():
    """Distinct 3D-object/loading-artwork grid, not the known mountain menu."""
    cells = [(15 + (i * 71 % 145)) for i in range(144)]
    return {"path": "offline-fixture/loading.png",
            "image": {"mean_luma": 79.0, "spread_luma": 40.0,
                      "grid_size": [16, 9], "grid": cells}}



class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1762000000.0 + self.now

    def sleep(self, seconds):
        self.now += seconds


class MenuStallFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ctx = SimpleNamespace(
            mo2=root / "MO2", game=root / "game", ini=root / "ini",
            profile="Smoke", profile_dir=root / "profile",
            backup=root / "backups", _go_launch_budget=None)
        for folder in (self.ctx.mo2, self.ctx.game, self.ctx.ini,
                       self.ctx.profile_dir, self.ctx.backup):
            folder.mkdir(parents=True)
        # game_launch_claim calls the real headroom guard (stops LLM servers, reads VRAM): never here.
        import modops_hostlock
        headroom = mock.patch.object(modops_hostlock, "guard_game_launch", lambda: None)
        headroom.start()
        self.addCleanup(headroom.stop)

    def simulate(self, screen="menu", *, signal=False, native_arrival=None):
        clock = Clock()
        game = {"started": False, "console_open": False, "typed": []}
        sent = []
        shots = []
        cpu = {"value": 0}

        class Watch:
            done = False
            def __init__(self, *args):
                pass
            def poll(self):
                return False
            def evidence(self):
                return {"done": False, "events": []}

        class Sender:
            sent = 0
            _last_injected_tick = None
            def __init__(self, _pid):
                pass
            def guard(self):
                pass
            def key(self, name):
                self.sent += 1
                sent.append(name)
                if name == "Grave":
                    game["console_open"] = not game["console_open"]
                elif name == "Enter":
                    if game["console_open"] and "".join(game["typed"]) == "coc riverwood":
                        game["resend"] = True
                        game["console_open"] = False  # loading closes the console
                elif game["console_open"]:
                    game["typed"].append(" " if name == "Space" else name.lower())

        class Ime:
            def __init__(self, pid):
                self.last = {"status": "IME_CLOSED", "pid": pid}
            def ensure(self, **kwargs):
                return dict(self.last)

        def process_cpu(*args):
            cpu["value"] += 4
            return float(cpu["value"])

        def screenshot(pid, path, **kwargs):
            if screen == "slow_capture" and path.name.startswith("menu-resend-"):
                clock.sleep(1.5)  # guarded GDI frames may require multiple seconds
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"offline-fake")
            shots.append(path)
            if screen in ("command_loading", "papyrus_loading"):
                frame = loading_frame()
            elif screen in ("news", "news_then_console"):
                frame = live_menu_frame("news")
            else:
                frame = live_menu_frame("plain")
            if game["console_open"]:
                # Known clean menu after guarded Grave. The new dark console
                # shades only the bottom rows; its stillness is independently
                # verified by the two post-Grave captures.
                grid = frame["image"]["grid"]
                frame["image"]["grid"] = [
                    max(0, value - 35) if i >= 80 else value * 0.75
                    for i, value in enumerate(grid)]
                frame["image"]["mean_luma"] = (
                    sum(frame["image"]["grid"]) / len(grid))
            frame["path"] = str(path)
            return frame

        def activity(ctx, since, *, coc_at=None, include_coc_second=False):
            if native_arrival is not None and include_coc_second and clock.now >= 35:
                command = 1762000005.0
                return {"signal": "papyrus_activity", "verified": False, "coc_at": command,
                        "burst_at": command, "burst_lines": 568, "followup_at": command + 30,
                        "followup_delay": 30}
            if signal and game.get("resend") and clock.now >= 150:
                return {"signal": "papyrus_activity", "verified": False,
                        "coc_at": coc_at, "burst_at": coc_at + 3,
                        "burst_lines": 40, "followup_at": coc_at + 25,
                        "followup_delay": 22}
            return None

        def papyrus_marker(*args):
            return (100, 1) if screen == "papyrus_loading" and clock.now >= 30 else None

        def coc_lines(*args):
            # The new plugin never permits keyboard rescue while still armed.
            # Synthetic native timeout occurs only after its full 180 s window.
            if screen == "command_loading":
                return ["[2026-11-16 04:15:11] event=COC_SUBMITTED "
                        "command[coc riverwood] execute[true]"]
            events = []
            if screen == "menu_coc_logged":
                events.append("[2026-11-16 04:15:11] event=QA_DATA_LOADED_ARMED")
            if clock.now >= 180 and screen not in ("hung", "papyrus_loading"):
                events.append("[2026-11-16 04:18:11] event=QA_MENU_NOT_READY timeout_180s")
            if screen == "late_command" and game.get("walked"):
                stamp = dt.datetime.fromtimestamp(1762000000 + clock.now - 1).strftime(
                    "%Y-%m-%d %H:%M:%S")
                events.append(f"[{stamp}] event=COC_SUBMITTED "
                              "command[coc riverwood] execute[true]")
            return events

        def coc_failure(*args):
            return next((line for line in coc_lines()
                         if "event=QA_MENU_NOT_READY" in line), None)

        def launch(*args, **kwargs):
            game["started"] = True
            process = mock.Mock()
            process.poll.return_value = 0
            return process

        st = mock.Mock()
        st.skyrim_pids.side_effect = lambda: {4242} if game["started"] else set()
        st.latest_crash.return_value = None
        st.skyrim_dll_dialog.return_value = None
        st._data_loaded.return_value = True
        st._process_cpu_seconds.side_effect = process_cpu
        st.MENU_TIMEOUT, st.MENU_SETTLE = 5, 0
        focus = SimpleNamespace(events=[], is_front=lambda: True)
        st.FocusRecovery.return_value = focus
        res = wq._base_result()
        res["evidence"]["skylink_qa"] = {"status": "disabled"}
        fake_walk = {"seconds": 8.0, "actions": 10, "refused": False,
                     "status": "DONE", "log": [], "interruptions": [], "failure": False}
        def walk(*args, **kwargs):
            if screen == "late_command":
                clock.sleep(8)
                game["walked"] = True
            return dict(fake_walk)
        window = {"source": "IsHungAppWindow", "window_found": True,
                  "hung": screen == "hung"}
        native = mock.Mock(cleanup=mock.Mock(return_value=[]),
                           restore=mock.Mock(return_value={"status": "VERIFIED"}))
        native.request.return_value = {
            "pid": 4242, "schema": "modops.qa-control.v1", "command": "state",
            "request_id": "a" * 32, "ok": True, "ready": native_arrival is True,
            "control_map_present": True, "movement_controls_enabled": True,
            "menu_blocked": False, "first_person": False, "third_person": True,
        }
        with contextlib.ExitStack() as stack:
            for target, name, value in (
                    (wq, "time", clock),
                    (wq.subprocess, "Popen", launch),
                    (modops, "skyrim_running", lambda: game["started"]),
                    (wq, "SignalWatch", Watch),
                    (wq, "InputSender", Sender),
                    (wq, "NativeQAControl", mock.Mock(return_value=native)),
                    (wq, "run_action_qa", lambda *a, **kw: {"status": "PASS"}),
                    (wq, "protect_qa_player", lambda *a, **kw: {"status": "SENT", "command": "prepare"}),
                    (wq, "coc_plugin_evidence", lambda *a: {"loaded": True}),
                    (wq, "coc_command_failure", coc_failure),
                    (wq, "skylink_enabled", lambda *a: False),
                    (wq, "_papyrus_marker", papyrus_marker),
                    (wq, "_coc_log_lines", coc_lines),
                    (wq, "owned_skyrim_window_hung", lambda *a: window),
                    (wq, "_foreground_pid", lambda: 4242),
                    (wq, "_foreground_hwnd", lambda: 1234),
                    (wq, "_skyrim_hwnd", lambda _pid: 1234),
                    (wq, "capture_window", screenshot),
                    (wq, "papyrus_activity_signal", activity),
                    (wq, "walk_phase", walk),
                    (wq, "recover_after_walk_occlusion",
                     lambda *a, **kw: ({"triggered": False}, False)),
                    (wq, "evaluate_world_calibration",
                     lambda *a, **kw: {"status": "PASS",
                                      "reason": "WORLD_PASS", "checks": {}}),
                    (wq, "WORLD_TIMEOUT", 240),
                    (wq, "WORLD_SETTLE", 0),
                    (wq, "SAMPLE_EVERY", 9999),
                    (wq, "CHECK_EVERY", 3),
                    ):
                stack.enter_context(mock.patch.object(target, name, value))
            stack.enter_context(mock.patch("modops_ime.GameImeGuard", Ime))
            # Gate logic is covered offline by test_action_startup_quiet; this flow
            # test only needs a quiet, ready start.
            stack.enter_context(mock.patch(
                "modops_worldqa_startup.await_action_startup_quiet",
                lambda **kw: {"status": "PASS"}))
            wq._run(self.ctx, st, res, walk_seconds=8, idle_seconds=5,
                    screenshots=True, run_dir=self.ctx.profile_dir)
        if native_arrival is not None:
            native.request.assert_any_call("state", timeout=1.0)
            native.cleanup.assert_called_once_with()
            if not native_arrival:
                native.restore.assert_not_called()
        return res, sent, shots, clock

    def test_resend_once_after_120_then_pass_and_samples(self):
        out, sent, shots, clock = self.simulate(signal=True)
        self.assertEqual(("PASS", "WORLD_PASS"), (out["status"], out["reason"]))
        resend = out["evidence"]["coc_resend"]
        self.assertGreaterEqual(resend["t"] - next(
            row["t"] for row in out["evidence"]["timeline"]
            if row["event"] == "menu_settled"), 120)
        self.assertEqual("SENT", resend["result"]["status"])
        self.assertEqual(["Grave"] + [("Space" if x == " " else x.upper())
                         for x in "coc riverwood"] + ["Enter"], sent)
        rows = out["evidence"]["menu_stall_samples"]
        self.assertGreaterEqual(len(rows), 4)
        self.assertEqual([30, 60, 90, 120],
                         [round(row["since_menu_s"]) for row in rows[:4]])
        self.assertTrue(all(row["window"]["hung"] is False and
                            row["cpu_delta_s"] is not None and
                            row["coc_last_line"] is None and
                            row["screen_state"] == "MAIN_MENU" and
                            row["menu_visual"]["unobscured"] is True and
                            Path(row["screenshot"]["path"]).is_file()
                            for row in rows[:4]))
        self.assertTrue(all(row.get("resend_deferred") == "QA_COC_STILL_ARMED"
                            for row in rows[3:5]))
        self.assertIn("QA_MENU_NOT_READY", rows[-1]["coc_last_line"])
        self.assertTrue(shots)
        self.assertGreaterEqual(clock.now, 150)

    def test_live_saved_120_and_300_grids_are_both_main_menu_not_loading(self):
        # Both sets are independent, quantized copies of real saved 16x9
        # luminance grids, not a fixture built from the production signature.
        plain, news = live_menu_frame("plain"), live_menu_frame("news")
        normal = wq.menu_stall_visual_proof(plain)
        blocked = wq.menu_stall_visual_proof(news)
        self.assertEqual("MAIN_MENU", normal["state"])
        self.assertTrue(normal["unobscured"])
        self.assertEqual("MAIN_MENU", blocked["state"])
        self.assertFalse(blocked["unobscured"])
        self.assertTrue(blocked["overlay_blocking"])
        self.assertGreater(blocked["grid_delta"], 16)
        self.assertGreater(blocked["correlation"], 0.96)
        self.assertLess(blocked["correlation"], 0.97)
        self.assertAlmostEqual(0, normal["grid_delta"], delta=0.5)
        window = {"window_found": True, "hung": False}
        with mock.patch.object(wq, "_coc_log_lines", return_value=[
                "command[coc riverwood] execute[true]"]), \
             mock.patch.object(wq, "_papyrus_marker", return_value=(100, 100)):
            for frame in (plain, news):
                self.assertEqual("MAIN_MENU", wq.classify_menu_stall(
                    self.ctx, 1, None, window, frame=frame))

    def test_menu_with_console_overlay_alone_is_still_main_menu(self):
        frame = live_menu_frame("plain")
        grid = frame["image"]["grid"]
        frame["image"]["grid"] = [
            max(0, value - 35) if index >= 80 else value * 0.75
            for index, value in enumerate(grid)]
        frame["image"]["mean_luma"] = (
            sum(frame["image"]["grid"]) / len(grid))
        proof = wq.menu_stall_visual_proof(frame)
        self.assertEqual("MAIN_MENU", proof["state"], proof)
        self.assertTrue(proof["overlay_blocking"])
        self.assertFalse(proof["unobscured"])
        self.assertGreater(proof["correlation"], 0.94)
        self.assertGreater(proof["grid_delta"], 1.0)
        with mock.patch.object(wq, "_coc_log_lines", return_value=[
                "command[coc riverwood] execute[true]"]):
            state = wq.classify_menu_stall(
                self.ctx, 1, None, {"window_found": True, "hung": False},
                frame=frame)
        self.assertEqual("MAIN_MENU", state)

    def test_genuine_loading_grid_remains_loading_after_coc_log(self):
        frame = loading_frame()
        self.assertNotEqual("MAIN_MENU", wq.menu_stall_visual_proof(frame)["state"])
        with mock.patch.object(wq, "_coc_log_lines", return_value=[
                "event=COC_SUBMITTED command[coc riverwood] execute[true]"]), \
             mock.patch.object(wq, "_papyrus_marker", return_value=None):
            self.assertEqual("LOADING_SCREEN", wq.classify_menu_stall(
                self.ctx, 1, None,
                {"window_found": True, "hung": False}, frame=frame))
        self.assertEqual("UNKNOWN", wq.classify_menu_stall(
            self.ctx, 1, None,
            {"window_found": False, "hung": None}, frame=live_menu_frame()))

    def test_logged_coc_but_clean_menu_resends_once_with_proven_console(self):
        out, sent, shots, _ = self.simulate("menu_coc_logged", signal=True)
        self.assertEqual(("PASS", "WORLD_PASS"), (out["status"], out["reason"]))
        rows = out["evidence"]["menu_stall_samples"]
        self.assertTrue(all(r["screen_state"] == "MAIN_MENU" for r in rows))
        self.assertTrue(any("QA_MENU_NOT_READY" in (r["coc_last_line"] or "")
                            for r in rows))
        self.assertTrue(all("COC_SUBMITTED" not in (r["coc_last_line"] or "")
                            for r in rows))
        resend = out["evidence"]["coc_resend"]["result"]
        self.assertEqual(("SENT", "COC_SUBMITTED"),
                         (resend["status"], resend["reason"]))
        self.assertEqual(len("coc riverwood") + 2, resend["keys"])
        self.assertEqual(1, sent.count("Grave"))
        self.assertEqual(1, sent.count("Enter"))
        self.assertTrue(resend["console_open_proof"]["reason"] == "OPEN_PROOF")
        self.assertTrue(resend["typed_console_proof"]["open"])
        self.assertTrue(any(path.name == "menu-resend-typed.png" for path in shots))

    def test_slow_guarded_resend_timestamp_still_authenticates_menu_sample(self):
        out, sent, _, _ = self.simulate("slow_capture", signal=True)
        self.assertEqual(("PASS", "WORLD_PASS"), (out["status"], out["reason"]))
        rows = out["evidence"]["menu_stall_samples"]
        resend = out["evidence"]["coc_resend"]
        self.assertEqual(rows[5]["t"], resend["t"])
        self.assertGreater(resend["finished_at"] - resend["t"], 4)
        self.assertEqual("SENT", resend["result"]["status"])
        self.assertEqual(1, sent.count("Enter"))

    def test_news_and_console_menu_block_resend_without_a_single_key(self):
        out, sent, _, clock = self.simulate("news")
        self.assertEqual(("UNVERIFIED", "MAIN_MENU_NEWS_BLOCKING"),
                         (out["status"], out["reason"]))
        self.assertEqual([], sent)
        rows = out["evidence"]["menu_stall_samples"]
        self.assertTrue(rows)
        self.assertTrue(all(row["screen_state"] == "MAIN_MENU" for row in rows))
        self.assertTrue(all(row["menu_visual"]["overlay_blocking"] for row in rows))
        resend = out["evidence"]["coc_resend"]["result"]
        self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING"),
                         (resend["status"], resend["reason"]))
        self.assertEqual(0, resend["keys"])
        self.assertEqual(0, resend["partial"])
        self.assertLess(clock.now, 200)
        self.assertEqual("MAIN_MENU", out["evidence"]["menu_stall_final"]["screen_state"])

    def test_news_panel_appearing_between_sampling_and_resend_is_refused(self):
        class Sender:
            sent = 0
            def guard(self):
                pass
            def key(self, _key):
                self.sent += 1
        sender = Sender()
        seen = []
        def capture(label):
            seen.append(label)
            return live_menu_frame("news")  # fresh owned-window evidence
        outcome = wq.resend_coc_from_menu(
            sender, menu_frame=live_menu_frame("plain"), capture=capture)
        self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING"),
                         (outcome["status"], outcome["reason"]))
        self.assertEqual(["menu-resend-before"], seen)
        self.assertEqual(0, sender.sent)

    def staged_resend(self, *, news_stage=None):
        """Clean menu before Grave, then a known news or console-only frame."""
        keys, captures = [], []

        class Sender:
            sent = 0

            def guard(self):
                pass

            def key(self, name):
                self.sent += 1
                keys.append(name)

        def capture(label):
            captures.append(label)
            stage = label.removeprefix("menu-resend-")
            if stage == "before":
                return live_menu_frame("plain")
            if stage == news_stage:
                return live_menu_frame("news")
            # Opening the console dims its actual menu, but its visual
            # signature must NOT be confused with Bethesda's news panel.
            frame = live_menu_frame("plain")
            cells = frame["image"]["grid"]
            frame["image"]["grid"] = [
                max(0, value - 35) if index >= 80 else value * 0.75
                for index, value in enumerate(cells)]
            frame["image"]["mean_luma"] = sum(frame["image"]["grid"]) / 144
            return frame

        sender = Sender()
        result = wq.resend_coc_from_menu(
            sender, menu_frame=live_menu_frame("plain"),
            capture=capture, sleep=lambda _: None)
        self.assertEqual(sender.sent, len(keys))
        return result, keys, captures

    def test_live_news_signature_matches_151_and_300_not_console_only(self):
        for kind in ("news151", "news"):
            with self.subTest(kind=kind):
                frame = live_menu_frame(kind)
                proof = wq.menu_stall_news_overlay_proof(frame)
                self.assertTrue(proof["matched"], proof)
                self.assertGreaterEqual(proof["correlation"], 0.98)
                self.assertLessEqual(proof["grid_delta"], 3.0)
                self.assertEqual("pinned_20261116_menu_news_300",
                                 proof["source"])
        outcome, keys, _ = self.staged_resend()
        self.assertEqual("SENT", outcome["status"], outcome)
        for stage in ("open", "open-paused", "typed"):
            proof = outcome["news_overlay_checks"][stage]
            self.assertFalse(proof["matched"], proof)
            self.assertTrue(proof["correlation"] is not None)
            self.assertTrue(proof["grid_delta"] is not None)
        self.assertEqual(1, keys.count("Grave"))
        self.assertEqual(1, keys.count("Enter"))

    def test_news_after_grave_at_open_or_paused_blocks_before_letters(self):
        for stage, expected_captures in (
                ("open", ["menu-resend-before", "menu-resend-open"]),
                ("open-paused", ["menu-resend-before", "menu-resend-open",
                                 "menu-resend-open-paused"])):
            with self.subTest(news_at=stage):
                result, keys, captures = self.staged_resend(news_stage=stage)
                self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING"),
                                 (result["status"], result["reason"]))
                self.assertEqual(["Grave"], keys)  # no letters, no Enter
                self.assertEqual(expected_captures, captures)
                self.assertEqual(1, result["keys"])
                proof = result["news_overlay_checks"][stage]
                self.assertTrue(proof["matched"])
                self.assertGreaterEqual(proof["correlation"], 0.98)
                self.assertLessEqual(proof["grid_delta"], 3.0)
                self.assertIsNone(result["command_at"])

    def test_news_first_appearing_in_typed_frame_blocks_enter(self):
        result, keys, captures = self.staged_resend(news_stage="typed")
        self.assertEqual(("REFUSED", "MAIN_MENU_NEWS_BLOCKING"),
                         (result["status"], result["reason"]))
        self.assertEqual(["Grave"] + [
            "Space" if letter == " " else letter.upper()
            for letter in "coc riverwood"], keys)
        self.assertNotIn("Enter", keys)
        self.assertEqual(["menu-resend-before", "menu-resend-open",
                          "menu-resend-open-paused", "menu-resend-typed"],
                         captures)
        self.assertIsNone(result["command_at"])
        self.assertEqual(len("coc riverwood") + 1, result["keys"])
        self.assertTrue(result["news_overlay_checks"]["typed"]["matched"])
        self.assertFalse(result["news_overlay_checks"]["open"]["matched"])
        self.assertFalse(result["news_overlay_checks"]["open-paused"]["matched"])
        self.assertGreaterEqual(
            result["news_overlay_checks"]["typed"]["correlation"], 0.98)
        self.assertLessEqual(
            result["news_overlay_checks"]["typed"]["grid_delta"], 3.0)

    def test_console_only_open_frames_still_allow_one_coc_resend(self):
        result, keys, _ = self.staged_resend(news_stage=None)
        self.assertEqual(("SENT", "COC_SUBMITTED"),
                         (result["status"], result["reason"]))
        self.assertEqual(["Grave"] + [
            "Space" if letter == " " else letter.upper()
            for letter in "coc riverwood"] + ["Enter"], keys)
        self.assertTrue(result["console_open_proof"]["reason"] == "OPEN_PROOF")
        self.assertTrue(result["typed_console_proof"]["open"])
        self.assertTrue(all(not row["matched"]
                            for row in result["news_overlay_checks"].values()))
        self.assertEqual({"open", "open-paused", "typed"},
                         set(result["news_overlay_checks"]))

    def test_missing_or_unknown_menu_does_not_send_any_keys(self):
        class Sender:
            sent = 0
            def guard(self):
                pass
            def key(self, _key):
                self.sent += 1
        sender = Sender()
        for frame in (None, loading_frame(), {"error": "SCREENSHOT_BLANK"}):
            with self.subTest(frame=bool(frame)):
                outcome = wq.resend_coc_from_menu(
                    sender, menu_frame=frame,
                    capture=lambda _: live_menu_frame("plain"))
                self.assertEqual(("REFUSED", "MAIN_MENU_NOT_PROVEN"),
                                 (outcome["status"], outcome["reason"]))
                self.assertEqual(0, sender.sent)

    def test_late_coc_logged_at_idle_end_after_resend(self):
        # The fake plugin emits its delayed command during the synthetic walk.
        # This verifies the production idle_end re-read, not just a hand-built
        # calibration dictionary (the fake _run calibrator itself always PASS).
        out, sent, _, _ = self.simulate("late_command", signal=True)
        resend = out["evidence"]["coc_resend"]
        log = resend["coc_log_at_idle_end"]
        self.assertTrue(log["checked"])
        self.assertEqual(1, len(log["commands"]))
        self.assertIn("command[coc riverwood]", resend["late_command_line"])
        self.assertEqual(log["commands"][0]["line"], log["late_line"])
        self.assertGreater(log["commands"][0]["at"], resend["command_at"] + 1.5)
        self.assertIn("Enter", sent)

    def test_hung_not_resent(self):
        out, sent, _, _ = self.simulate("hung")
        self.assertEqual(("UNVERIFIED", "MENU_HUNG"), (out["status"], out["reason"]))
        self.assertNotIn("coc_resend", out["evidence"])
        self.assertEqual([], sent)

    def test_loading_screen_not_resent(self):
        for screen in ("command_loading", "papyrus_loading"):
            with self.subTest(screen=screen):
                out, sent, _, _ = self.simulate(screen)
                self.assertEqual(("UNVERIFIED", "LOADING_STALL"),
                                 (out["status"], out["reason"]))
                self.assertNotIn("coc_resend", out["evidence"])
                self.assertEqual([], sent)

    def test_same_second_burst_runs_world_checks_only_after_native_arrival(self):
        for ready in (False, True):
            with self.subTest(ready=ready):
                out, sent, _, _ = self.simulate("command_loading", native_arrival=ready)
                self.assertEqual([], sent)
                self.assertNotIn("coc_resend", out["evidence"])
                if ready:
                    self.assertEqual(("PASS", "WORLD_PASS"), (out["status"], out["reason"]))
                    self.assertEqual(4242, out["evidence"]["papyrus_activity"]["native_state"]["pid"])
                    self.assertEqual("DONE", out["walk"]["status"])
                else:
                    self.assertEqual(("UNVERIFIED", "LOADING_STALL"), (out["status"], out["reason"]))
                    self.assertNotIn("papyrus_activity", out["evidence"])

    def test_command_already_executed_skips_resend(self):
        out, sent, _, _ = self.simulate("command_loading")
        self.assertEqual("LOADING_STALL", out["reason"])
        self.assertNotIn("coc_resend", out["evidence"])
        self.assertTrue(any(row["coc_last_line"] for row in
                            out["evidence"]["menu_stall_samples"]))
        self.assertEqual([], sent)

    def manual_world_fixture(self):
        # Same validated screenshot/CPU fixture, re-timed for an authenticated
        # manual console command after a 120 s menu stall.
        from test_smoke_worldqa import WorldCalibrationSmoke
        world = WorldCalibrationSmoke().world_fixture()
        launch = dt.datetime.fromisoformat(
            world["evidence"]["launched_at"]).timestamp()
        proof = world["evidence"]
        proof["timeline"] = [
            {"t": 12, "event": "data_loaded"},
            {"t": 13, "event": "menu_settled"},
            {"t": 170, "event": "world_signal"},
            {"t": 190, "event": "walk_start"},
            {"t": 230, "event": "walk_end"},
            {"t": 270, "event": "idle_end"}]
        proof["coc_on_load"]["command_at"] = None
        proof["coc_on_load"]["log_tail"] = []
        proof["papyrus_activity"].update(
            coc_at=launch + 133, burst_at=launch + 137,
            followup_at=launch + 159)
        for row, new_t in zip(proof["calibration"]["samples"],
                              (232, 250, 270)):
            row["t"] = new_t
        proof["menu_stall_samples"] = [{
            "t": 133, "since_menu_s": 120,
            "screen_state": "MAIN_MENU",
            "window": {"source": "IsHungAppWindow",
                       "window_found": True, "hung": False}}]
        proof["coc_resend"] = {
            "t": 133, "command_at": launch + 133,
            "reason": "STILL_AT_MENU after 120 s",
            "result": {"status": "SENT", "command": "coc riverwood",
                       "keys": len("coc riverwood") + 2},
            "coc_log_at_idle_end": {"checked": True, "commands": [],
                                    "late_line": None}}
        return world

    def test_manual_coc_provenance_keeps_all_calibration_checks(self):
        world = self.manual_world_fixture()
        proof = world["evidence"]
        decision = wq.evaluate_world_calibration(world)
        self.assertEqual(("PASS", "WORLD_PASS"),
                         (decision["status"], decision["reason"]))
        self.assertTrue(all(row["passed"] for row in decision["checks"].values()))
        self.assertEqual("foreground_guarded_console",
                         decision["checks"]["coc_current_launch"]["actual"]["command_source"])
        # Resend does not bypass even one existing validation, e.g. walk proof.
        world["walk"]["actions"] = 0
        withheld = wq.evaluate_world_calibration(world)
        self.assertNotEqual("PASS", withheld["status"])
        self.assertFalse(withheld["checks"]["walk_completed"]["passed"])
        world["walk"]["actions"] = 32
        proof["menu_stall_samples"][0]["window"]["hung"] = True
        self.assertFalse(wq.evaluate_world_calibration(world)["checks"]["coc_current_launch"]["passed"])


    def test_late_coc_reload_during_walk_blocks_world_pass(self):
        world = self.manual_world_fixture()
        proof = world["evidence"]
        launch = dt.datetime.fromisoformat(proof["launched_at"]).timestamp()
        delayed = launch + 210  # walk_start=190, walk_end=230
        line = (f"[{dt.datetime.fromtimestamp(delayed):%Y-%m-%d %H:%M:%S}] "
                "command[coc riverwood] execute[true]")
        resend = proof["coc_resend"]
        resend["coc_log_at_idle_end"]["commands"] = [
            {"at": delayed, "line": line}]
        resend["coc_log_at_idle_end"]["late_line"] = line
        resend["late_command_line"] = line
        decision = wq.evaluate_world_calibration(world)
        self.assertEqual(("UNVERIFIED", "WORLD_CHECK_NO_SECOND_COC"),
                         (decision["status"], decision["reason"]))
        self.assertFalse(decision["checks"]["no_second_coc"]["passed"])
        self.assertEqual(line, decision["checks"]["no_second_coc"]["actual"]["late_command_line"])
        # Missing idle_end re-read must fail closed; it is not proof of no reload.
        resend.pop("coc_log_at_idle_end")
        self.assertFalse(wq.evaluate_world_calibration(world)["checks"]["no_second_coc"]["passed"])

    def test_coc_log_stamp_parser_preserves_delayed_command_line(self):
        launch = 1700000000
        line = (f"[{dt.datetime.fromtimestamp(launch + 210):%Y-%m-%d %H:%M:%S}] "
                "event=COC_SUBMITTED command[coc riverwood] execute[true]")
        with mock.patch.object(wq, "_coc_log_lines", return_value=[
                "plugin initialized", line]):
            self.assertEqual([{"line": line, "at": float(launch + 210)}],
                             wq.coc_command_rows(self.ctx, launch))

class PlayCrashSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ctx = SimpleNamespace(
            mo2=root / "MO2", game=root / "game", ini=root / "ini",
            profile="Smoke", profile_dir=root / "profile",
            backup=root / "backups", catalogue=root / "catalog.json",
            _go_report={"mode": "VERIFY"})
        for folder in (self.ctx.mo2, self.ctx.game, self.ctx.ini,
                       self.ctx.profile_dir, self.ctx.backup):
            folder.mkdir(parents=True)

    def test_provider_attributed_crash_disables_only_in_verify_and_prints_restore(self):
        triage = {"faulting_module": "Bad.dll+0x15", "stack_hits": []}
        with mock.patch.object(ad, "_providers", return_value={"bad.dll": "BadMod"}), \
             mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            self.assertEqual("BadMod", ad.select_evidence_culprit(self.ctx, triage))
        rows = [{"name": "BadMod", "plugins": ["Bad.esp"]}]
        import modops_stability as st
        output = io.StringIO()
        snap = self.ctx.backup / "snapshot-before-quarantine"
        with mock.patch.object(ad, "_active_plugin_masters",
                               return_value=(False, "NO_ACTIVE_PLUGIN_DEPENDENT")), \
             mock.patch.object(st, "_enabled_mod_names",
                               return_value=["BadMod", "Other"]), \
             mock.patch.object(st, "_quarantine") as mark_disabled, \
             mock.patch.object(st, "_set_mods") as set_mods, \
             mock.patch.object(st, "_sync_active_plugins_after_isolation"), \
             mock.patch.object(modops, "repair_active_masters"), \
             mock.patch.object(modops, "snapshot", return_value=snap), \
             mock.patch.object(ad, "_active_plugin_names", return_value=[]), \
             contextlib.redirect_stdout(output):
            result = ad.quarantine(self.ctx, triage["probable_mod"], rows)
        self.assertEqual("QUARANTINED", result["status"])
        mark_disabled.assert_called_once_with(self.ctx, ["BadMod"])
        set_mods.assert_called_once_with(self.ctx, ["Other"])
        self.assertIn(str(snap), output.getvalue())
        self.assertIn("restore --snapshot", output.getvalue())
        self.assertIn("BadMod", output.getvalue())

    def test_system_fault_and_stack_only_do_not_blame_a_provider(self):
        with mock.patch.object(ad, "_providers", return_value={"bad.dll": "BadMod"}), \
             mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            for fault in ("ntdll.dll+0x42", "ucrtbase.dll+0x42"):
                triage = {"faulting_module": fault,
                          "stack_hits": ["Bad.dll+0x15"]}
                self.assertEqual("unknown",
                                 ad.select_evidence_culprit(self.ctx, triage))
                self.assertEqual((False, "NO_EVIDENCE"),
                                 ad.can_quarantine(self.ctx, triage["probable_mod"], []))
            # A loaded plugin named in the Crash Logger report is not a
            # probable call-stack frame and must never be inferred as culprit.
            context = {"mapping": {"probable_mod": "BadMod",
                                   "stack_source": None, "via": "plugin:Bad.esp"}}
            self.assertEqual("unknown", ad.select_evidence_culprit(
                self.ctx, {"faulting_module": "ucrtbase.dll+0x42", "stack_hits": []},
                crash_mapping=context))

    def test_play_with_newer_save_reports_only_without_disabling(self):
        import os
        self.ctx._go_report = {"mode": "PLAY"}
        self.ctx._go_rollback_snapshot = self.ctx.backup / "snapshot-play"
        marker = self.ctx.profile_dir / ".modops-minimal-profile.json"
        marker.write_text("{}", encoding="utf-8")
        os.utime(marker, (100, 100))
        save = self.ctx.profile_dir / "saves" / "Played.ess"
        save.parent.mkdir()
        save.write_bytes(b"save")
        os.utime(save, (200, 200))
        with mock.patch.object(stability, "_quarantine",
                               side_effect=AssertionError("must not quarantine")), \
             mock.patch.object(stability, "_set_mods",
                               side_effect=AssertionError("must not disable")):
            result = ad.quarantine(self.ctx, "BadMod", [{"name": "BadMod"}])
        self.assertEqual("REPORT_ONLY", result["status"])
        self.assertEqual([], result["auto_disabled"])
        self.assertTrue(result["save_protection"]["played_save"])
        self.assertEqual(str(save), result["save_protection"]["latest_save"])
        self.assertIn(str(self.ctx._go_rollback_snapshot), result["restore_command"])
        report = self.ctx.profile_dir / "modops-play-crash-repair.json"
        self.assertTrue(report.is_file())
        self.assertIn("BadMod", report.read_text(encoding="utf-8"))

    def test_play_disables_only_qa_mods_without_installing_any(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        # The first +QA line is preceded by a UTF-8 BOM in real MO2 profiles.
        modlist.write_bytes(("\ufeff+" + wq.COC_MOD + "\n+NormalMod\n+" +
                             wq.SKYLINK_MOD + "\n-Other\n").encode("utf-8"))
        qa = self.ctx.mo2 / "mods" / wq.COC_MOD / wq.COC_DLL
        qa.parent.mkdir(parents=True)
        qa.write_bytes(b"fixture only")
        snapshot = self.ctx.backup / "qa-before-play"
        with mock.patch.object(modops, "snapshot", return_value=snapshot) as snap, \
             mock.patch.object(wq, "ensure_qa_mod",
                               side_effect=AssertionError("QA install forbidden")):
            result = wq.prepare_plain_launch_qa(self.ctx)
        snap.assert_called_once_with(self.ctx)
        self.assertTrue(modlist.read_bytes().startswith(b"\xef\xbb\xbf"))
        text = modlist.read_text(encoding="utf-8-sig")
        self.assertIn("+NormalMod", text)
        self.assertIn("-" + wq.COC_MOD, text)
        self.assertIn("-" + wq.SKYLINK_MOD, text)
        self.assertIn(str(snapshot), result["restore_command"])
        self.assertCountEqual([wq.COC_MOD, wq.SKYLINK_MOD], result["disabled"])

    def test_qa_loose_dll_fails_closed_before_mutating_profile(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+NormalMod\n+" + wq.COC_MOD + "\n", encoding="utf-8")
        payload = self.ctx.mo2 / "overwrite" / wq.COC_DLL
        payload.parent.mkdir(parents=True)
        payload.write_bytes(b"not a real dll")
        before = modlist.read_bytes()
        with mock.patch.object(modops, "snapshot",
                               side_effect=AssertionError("must not snapshot")):
            with self.assertRaisesRegex(modops.ModopsError, "outside owned QA mods"):
                wq.prepare_plain_launch_qa(self.ctx)
        self.assertEqual(before, modlist.read_bytes())

    def test_plain_launch_checks_qa_before_game_or_save_backup(self):
        with mock.patch.object(wq, "restore_stale_overrides"), \
             mock.patch.object(wq, "prepare_plain_launch_qa",
                               side_effect=modops.ModopsError("QA file found")) as gate, \
             mock.patch.object(modops, "game_save_backup",
                               side_effect=AssertionError("no game backup")), \
             mock.patch.object(modops.subprocess, "Popen",
                               side_effect=AssertionError("no game launch")):
            with self.assertRaisesRegex(modops.ModopsError, "QA file found"):
                modops.launch(self.ctx, keep_open=True, play_session=True)
        gate.assert_called_once_with(self.ctx)

    def test_go_pass_log_distinguishes_authentic_resend(self):
        result = {
            "status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"},
            "profile_restored": True, "game_closed": True,
            "ime": {"status": "IME_CLOSED"},
            "evidence": {"coc_resend": {"result": {"status": "SENT"},
                                       "t": 133}}, "attempts": []}
        report = {"mode": "VERIFY", "result": "PRELAUNCH",
                  "prune": {"ran": False}}
        self.ctx._go_report = report
        self.ctx._go_launch_budget = SimpleNamespace(
            launch_attempts=1, game_pids={4242}, wer_clones=[])
        output = io.StringIO()
        with mock.patch.object(wq, "advisor_wanted", return_value=False), \
             mock.patch.object(wq, "world_qa", return_value=result), \
             mock.patch.object(modops, "prune"), \
             contextlib.redirect_stdout(output):
            code = modops.run_one_game_stage(self.ctx, SimpleNamespace(), [])
        self.assertEqual(0, code)
        self.assertIn("[world] PASS WORLD_PASS (coc resend: menu stall classified as QA trigger artifact)",
                      output.getvalue())
        self.assertEqual("VERIFY_PASS", report["result"])
        self.assertEqual(133, report["coc_resend"]["t"])


if __name__ == "__main__":
    unittest.main()
