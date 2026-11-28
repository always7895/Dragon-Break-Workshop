"""Run-24 screenshot regression and bounded refusal recovery; no game/input/network."""
import copy
import hashlib
import json
import struct
import unittest
import zlib
from pathlib import Path
from unittest import mock

import test_save_load_check as helpers
import modops_worldqa as wq

FIXTURE = Path(__file__).parent / "fixtures/save_refused/run24-after-enter.json"


def refused_frame():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def clear_frame(label, **kwargs):
    frame = helpers.sample_frame(label, **kwargs)
    frame["image"]["qa_menu_regions"] = {
        "modal": [60] * 384, "notification": [60] * 240,
        "modal_dark_fraction": 0, "modal_light_fraction": 1, "modal_contrast": 0}
    return frame


class SaveRefusedOffline(unittest.TestCase):
    def setUp(self):
        self.case = helpers.SaveLoadOffline()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_run24_after_enter_fixture_detects_modal_and_notification(self):
        frame = refused_frame()
        preview = FIXTURE.with_name("run24-after-enter.png")
        self.assertEqual(frame["preview_sha256"], hashlib.sha256(preview.read_bytes()).hexdigest())
        proof = wq.save_refusal_proof(frame)
        self.assertTrue(proof["known_modal"])
        self.assertTrue(proof["cannot_save_notification"])
        self.assertTrue(proof["blocked"])
        self.assertFalse(wq.save_refusal_proof(clear_frame("clean"))["blocked"])

    def test_native_combat_or_unrestored_equipment_blocks_save_before_console(self):
        from test_action_qa import ready
        for key in ("in_combat", "equipment_restored"):
            with self.subTest(key=key):
                state = ready()
                state["equipment_restored"] = True
                state[key] = key == "in_combat"
                result = self.case.run_check(pre_save_state=lambda: state)
                self.assertEqual("PRE_SAVE_STATE_UNVERIFIED", result["reason"])
                self.assertEqual([], self.case.sender.commands)
                self.assertEqual([], self.case.sender.keys)

    def test_native_state_timeout_is_unverified_without_save_retry(self):
        def failure():
            raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
        result = self.case.run_check(pre_save_state=failure)
        self.assertEqual(("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED"), (result["status"], result["reason"]))
        self.assertEqual([], self.case.sender.commands)

    def test_save_requires_verified_original_player_state_after_actions(self):
        from test_action_qa import ready
        restored = ready()
        restored.update(restored=True, equipment_restored=True, protected=False,
                        original_protected=False, tutorials_disabled=False, original_tutorials=True)
        for field, value in (("restored", False), ("equipment_restored", False),
                             ("protected", True), ("original_protected", None),
                             ("tutorials_disabled", True), ("original_tutorials", None),
                             ("in_combat", True), ("menu_blocked", True),
                             ("bindings_standard", False)):
            with self.subTest(field=field):
                state = dict(restored, **{field: value})
                result = self.case.run_check(pre_save_state=lambda: state, pre_save_restored=True)
                self.assertEqual("PRE_SAVE_STATE_UNVERIFIED", result["reason"])
                self.assertEqual([], self.case.sender.commands)
        result = self.case.run_check(pre_save_state=lambda: restored, pre_save_restored=True)
        self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED"), (result["status"], result["reason"]))

    def test_combat_readback_is_fresh_for_retry_after_verified_dismissal(self):
        from test_action_qa import ready
        c = self.case
        c.capture = self.recovery_capture()
        calls = []
        def current():
            calls.append(1)
            state = ready()
            state.update(equipment_restored=True, in_combat=len(calls) > 1)
            return state
        result = c.run_check(pre_save_state=current)
        self.assertEqual("PRE_SAVE_STATE_UNVERIFIED", result["reason"])
        self.assertEqual(2, len(calls))
        self.assertEqual(1, len(result["commands"]["save_attempts"]))
        self.assertEqual([], c.sender.commands)

    def test_downscaled_run24_pixels_reach_the_modal_classifier(self):
        data = FIXTURE.with_name("run24-after-enter.png").read_bytes()
        pos, compressed = 8, b""
        while pos < len(data):
            size = struct.unpack_from(">I", data, pos)[0]
            tag, body = data[pos+4:pos+8], data[pos+8:pos+8+size]
            if tag == b"IHDR":
                width, height, depth, color, *_ = struct.unpack(">IIBBBBB", body)
                self.assertEqual((8, 2), (depth, color))
            if tag == b"IDAT":
                compressed += body
            pos += size + 12
        raw = zlib.decompress(compressed)
        stride = width * 3 + 1
        self.assertTrue(all(raw[y*stride] == 0 for y in range(height)))
        rgb = b"".join(raw[y*stride+1:(y+1)*stride] for y in range(height))
        frame = {"path": str(FIXTURE.with_suffix(".png")), "image": wq.frame_metrics(width, height, rgb)}
        self.assertTrue(wq.save_refusal_proof(frame)["modal"])

    def test_real_typed_frame_is_modal_without_cannot_save_notification(self):
        frame = json.loads(FIXTURE.with_name("run24-typed.json").read_text())
        proof = wq.save_refusal_proof(frame)
        self.assertTrue(proof["known_modal"])
        self.assertFalse(proof["cannot_save_notification"])

    def test_run24_blurred_closed_world_uses_proven_console_pair_not_postload_heuristic(self):
        frames = json.loads(FIXTURE.with_name("run24-console.json").read_text())
        c = self.case
        for entered in (False, True):
            with self.subTest(after_enter=entered):
                before = frames["before"]
                closed = frames["closed"] if entered else before
                self.assertFalse(wq._postload_console_panel_proof(closed)["closed"])
                command = {"enter_sent": entered, "refusal_frame": before,
                           "save_refusal": wq.save_refusal_proof(before),
                           "after_enter_console_proof": {"open": True},
                           "console_reference": {"before": before["image"], "open": frames["open"]["image"]}}
                reference = dict(c.closed_world_reference(), frame=before)
                clear = copy.deepcopy(closed)
                clear["image"]["qa_menu_regions"] = clear_frame("clear")["image"]["qa_menu_regions"]
                def capture(label):
                    if label.endswith("before-console-close"):
                        return copy.deepcopy(frames["open"])
                    return copy.deepcopy(closed if label.endswith("before-dismiss") else clear)
                result = wq.dismiss_save_refusal(c.sender, command, capture, c.clock.sleep, reference)
                self.assertTrue(result["closed"], result)
                self.assertEqual(["Escape", "Enter"] if entered else ["Enter"], result["keys"])
                self.assertTrue(result["console_closed_before_dismissal"]["closed"])

    def test_escape_without_proven_console_close_never_sends_modal_enter(self):
        frames = json.loads(FIXTURE.with_name("run24-console.json").read_text())
        command = {"enter_sent": True, "refusal_frame": frames["before"],
                   "save_refusal": wq.save_refusal_proof(frames["before"]),
                   "after_enter_console_proof": {"open": True},
                   "console_reference": {"before": frames["before"]["image"], "open": frames["open"]["image"]}}
        result = wq.dismiss_save_refusal(self.case.sender, command,
            lambda _: copy.deepcopy(frames["open"]), self.case.clock.sleep)
        self.assertFalse(result["closed"])
        self.assertEqual(["Escape"], result["keys"])

    def test_stale_after_enter_console_proof_does_not_authorize_escape(self):
        frames = json.loads(FIXTURE.with_name("run24-console.json").read_text())
        command = {"enter_sent": True, "refusal_frame": frames["before"],
                   "save_refusal": wq.save_refusal_proof(frames["before"]),
                   "after_enter_console_proof": {"open": True},
                   "console_reference": {"before": frames["before"]["image"], "open": frames["open"]["image"]}}
        result = wq.dismiss_save_refusal(self.case.sender, command,
            lambda _: copy.deepcopy(frames["closed"]), self.case.clock.sleep)
        self.assertFalse(result["closed"])
        self.assertEqual([], result["keys"])

    def test_preexisting_modal_is_refused_before_any_console_input(self):
        c = self.case
        command = wq.send_guarded_console_command(
            c.sender, "save " + wq.QA_SAVE_NAME, capture=lambda _: refused_frame(),
            closed_world_reference=c.closed_world_reference(), sleep=c.clock.sleep)
        self.assertEqual("SAVE_REFUSED_BY_GAME", command["reason"])
        self.assertEqual([], c.sender.keys)

    def test_protection_requires_native_setup_without_console_input(self):
        c = self.case
        capture = lambda label: clear_frame(label, console=c.sender.in_console)
        with mock.patch.object(wq.time, "sleep", c.clock.sleep):
            command = wq.protect_qa_player(c.sender, clear_frame("arrival"), capture)
        self.assertEqual("REFUSED", command["status"])
        self.assertEqual([], c.sender.commands)
        self.assertFalse(c.sender.in_console)
        self.assertEqual([], c.sender.keys)

    def test_tgm_has_no_walk_pass_bypass_and_refuses_untrusted_arrival(self):
        c = self.case
        with self.assertRaises(ValueError):
            wq.send_guarded_console_command(c.sender, "tgm", capture=lambda label: clear_frame(label),
                closed_world_reference=c.closed_world_reference(), sleep=c.clock.sleep)
        self.assertEqual([], c.sender.keys)

    def test_real_guarded_scan_sender_keeps_escape_without_modifiers(self):
        c = self.case
        codes = []
        names = {value: key for key, value in wq.SCAN.items()}
        def send(code, up):
            codes.append((code, up))
            if not up:
                c.sender.key(names[code])
        sender = wq.InputSender(4242, foreground_pid=lambda: 4242,
                               send_scan=send, sleep=c.clock.sleep)
        capture = lambda label: clear_frame(label, console=c.sender.in_console)
        with mock.patch.object(wq.time, "sleep", c.clock.sleep):
            outcome = wq.protect_qa_player(sender, clear_frame("arrival"), capture)
        self.assertEqual("REFUSED", outcome["status"])
        self.assertEqual([], c.sender.commands)
        self.assertEqual([], codes)
        sender.key("Escape")
        self.assertEqual((0x01, True), codes[-1])

    def test_play_context_returns_before_any_overrides_or_launch(self):
        self.case.ctx.play = True
        with mock.patch.object(wq, "_stability", side_effect=AssertionError("PLAY must not launch QA")):
            result = wq.live_world_probe(self.case.ctx)
        self.assertEqual("QA_ONLY_VERIFY", result["reason"])

    def test_modal_without_passed_walk_provenance_never_authorizes_menu_input(self):
        c = self.case
        c.capture = self.recovery_capture()
        result = c.run_check(closed_world_reference={})
        self.assertEqual("SAVE_REFUSED_BY_GAME", result["reason"])
        self.assertEqual([], c.sender.keys)

    def recovery_capture(self, *, persistent=False, refuse_after_enter=False):
        c = self.case
        modal = {"active": not refuse_after_enter, "dismissed": False}
        original_key = c.sender.key
        def key(name, hold_ms=80):
            # Escape closes a proven console; Enter dismisses the known modal.
            if name == "Escape":
                c.sender.guard(); c.sender.sent += 1; c.sender.keys.append(name)
                c.sender.in_console = False
            elif name == "Enter" and not c.sender.in_console and modal["active"]:
                c.sender.guard(); c.sender.sent += 1; c.sender.keys.append(name)
                modal["dismissed"] = True
                modal["active"] = persistent
            else:
                original_key(name, hold_ms)
                if name == "Enter" and refuse_after_enter and not modal["dismissed"]:
                    modal["active"] = True
        c.sender.key = key
        def capture(label):
            if label == "save-check-before-load":
                c.sender.ready_for_load = True
            frame = clear_frame(label.removeprefix("retry-"), console=c.sender.in_console)
            if modal["active"]:
                frame["image"]["qa_menu_regions"] = copy.deepcopy(refused_frame()["image"]["qa_menu_regions"])
            return frame
        return capture

    def test_modal_dismissed_once_then_normal_save_load_checks_still_required(self):
        c = self.case
        c.capture = self.recovery_capture()
        result = c.run_check()
        self.assertEqual("PASS", result["status"], result)
        self.assertTrue(result["save_refusal_dismissal"]["closed"])
        self.assertEqual(["Enter"], result["save_refusal_dismissal"]["keys"])
        self.assertEqual(2, len(result["commands"]["save_attempts"]))
        self.assertEqual(["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME], c.sender.commands)

    def test_the_refusal_retry_is_skipped_as_session_budget_when_it_does_not_fit(self):
        # REVIEW-F14d finding 1: after a refusal the second attempt is a whole new save/load
        c = self.case
        c.capture = self.recovery_capture()
        asked = []
        result = c.run_check(second_attempt_fits=lambda: asked.append(1) or False)
        self.assertEqual(("UNVERIFIED", wq.NATIVE_SESSION_BUDGET), (result["status"], result["reason"]))
        self.assertEqual([1], asked)
        self.assertEqual([], c.sender.commands)          # no second save command was typed
        self.assertEqual(1, len(result["commands"]["save_attempts"]))

    def test_the_refusal_retry_runs_when_it_fits(self):
        c = self.case
        c.capture = self.recovery_capture()
        result = c.run_check(second_attempt_fits=lambda: True)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(2, len(result["commands"]["save_attempts"]))

    def test_after_enter_refusal_closes_console_then_dismisses_with_only_escape_enter(self):
        c = self.case
        c.sender.make_save = False
        capture = self.recovery_capture(refuse_after_enter=True)
        def wrapper(label):
            frame = capture(label)
            if label == "save-refusal-closed-confirmed":
                c.sender.make_save = True
            return frame
        c.capture = wrapper
        result = c.run_check()
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(["Escape", "Enter"], result["save_refusal_dismissal"]["keys"])
        self.assertEqual(2, c.sender.commands.count("save " + wq.QA_SAVE_NAME))

    def test_persistent_modal_is_unverified_and_has_no_blind_retry(self):
        c = self.case
        c.capture = self.recovery_capture(persistent=True)
        result = c.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_REFUSED_BY_GAME"), (result["status"], result["reason"]))
        self.assertEqual([], c.sender.commands)
        self.assertEqual(["Enter"], c.sender.keys)

    def test_retry_cannot_bypass_load_signal_gate(self):
        c = self.case
        c.capture = self.recovery_capture()
        result = c.run_check(signal=False)
        self.assertNotEqual("PASS", result["status"])
        self.assertEqual(2, len(result["commands"]["save_attempts"]))

    def test_focus_loss_on_retry_is_unverified_and_never_submits_again(self):
        c = self.case
        capture = self.recovery_capture()
        def wrapper(label):
            frame = capture(label)
            if label == "save-refusal-closed-confirmed":
                c.sender.lose_at = "after_open"
            return frame
        c.capture = wrapper
        result = c.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_REFUSED_BY_GAME"), (result["status"], result["reason"]))
        self.assertEqual([], c.sender.commands)
        self.assertEqual(2, len(result["commands"]["save_attempts"]))

    def test_notification_without_known_modal_does_not_authorize_dismissal(self):
        c = self.case
        frame = clear_frame("notification")
        frame["image"]["qa_menu_regions"]["notification"] = refused_frame()["image"]["qa_menu_regions"]["notification"]
        c.capture = lambda label: frame
        result = c.run_check()
        self.assertEqual("SAVE_REFUSED_BY_GAME", result["reason"])
        self.assertEqual([], c.sender.keys)

    def test_unknown_non_console_menu_is_blocking_without_enter_permission(self):
        c = self.case
        frame = clear_frame("unknown-menu")
        frame["image"]["qa_menu_regions"].update(modal=[1]*384,
            modal_dark_fraction=1, modal_light_fraction=0.05, modal_contrast=30)
        c.capture = lambda label: frame
        result = c.run_check()
        self.assertEqual("SAVE_REFUSED_BY_GAME", result["reason"])
        self.assertEqual([], c.sender.keys)

    def test_missing_region_evidence_after_dismissal_does_not_authorize_retry(self):
        c = self.case
        capture = self.recovery_capture()
        def wrapper(label):
            frame = capture(label)
            if label.startswith("save-refusal-closed"):
                frame["image"]["qa_menu_regions"] = {"modal": []}
            return frame
        c.capture = wrapper
        result = c.run_check()
        self.assertEqual("SAVE_REFUSED_BY_GAME", result["reason"])
        self.assertEqual([], c.sender.commands)
        self.assertEqual(["Enter"], c.sender.keys)

    def test_unrelated_world_after_dismissal_cannot_rebase_the_save_reference(self):
        c = self.case
        capture = self.recovery_capture()
        def wrapper(label):
            frame = capture(label)
            if label.startswith("save-refusal-closed"):
                frame["image"]["grid"] = list(reversed(frame["image"]["grid"]))
            return frame
        c.capture = wrapper
        result = c.run_check()
        self.assertEqual("SAVE_REFUSED_BY_GAME", result["reason"])
        self.assertEqual([], c.sender.commands)


if __name__ == "__main__":
    unittest.main()
