"""Offline walk occlusion recovery: real InputSender guards, synthetic frame evidence."""
import copy
import tempfile
import unittest
from pathlib import Path

from fixture import modops
import modops_worldqa as wq
import test_smoke_worldqa as fixtures


class WorldOcclusionSmoke(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="world-occlusion-")
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        self.world = fixtures.WorldCalibrationSmoke().world_fixture()
        self.bright = copy.deepcopy(self.world["screenshots"][1]["image"])
        self.dark = copy.deepcopy(self.bright)
        self.dark["mean_luma"] = 5.98
        self.dark["spread_luma"] = 3.01
        self.events = []
        self.front = {"pid": 4242}
        self.sender = wq.InputSender(
            4242, foreground_pid=lambda: self.front["pid"],
            send_scan=lambda code, up: self.events.append(
                ("scan", code, up, self.front["pid"])),
            send_mouse=lambda dx, dy: self.events.append(
                ("mouse", dx, dy, self.front["pid"])),
            sleep=lambda seconds: None)
        self.screens = []

    def shot(self, label, image):
        path = self.folder / (label + ".png")
        path.write_bytes(b"synthetic screenshot evidence")
        row = {"label": label, "path": str(path), "image": copy.deepcopy(image)}
        self.screens.append(row)
        return row

    def recover(self, images, *, health=None, settle=None):
        initial = self.shot("after-walk", images[0])
        iterator = iter(images[1:])
        def capture(label):
            return self.shot(label, next(iterator))
        return wq.recover_after_walk_occlusion(
            self.sender, initial, capture,
            health if health is not None else lambda: False,
            settle if settle is not None else lambda seconds: False)

    def decide(self, *, final=None):
        self.world["screenshots"] = [
            self.world["screenshots"][0],
            *self.screens,
            {"label": "final", "path": str(self.folder / "final.png"),
             "image": copy.deepcopy(final or self.world["screenshots"][2]["image"])}]
        return wq.evaluate_world_calibration(self.world)

    def test_occluded_twice_then_recovered_on_attempt_two_passes_unchanged_gate(self):
        result, failed = self.recover([self.dark, self.dark, self.bright])
        self.assertFalse(failed)
        self.assertEqual((True, 2, True),
                         (result["triggered"], result["attempts"], result["recovered"]))
        self.assertEqual(["after-walk-occluded-1", "after-walk-occluded-2", "after-walk"],
                         [f["label"] for f in self.screens])
        self.assertEqual([f["label"] for f in self.screens],
                         [f["label"] for f in result["frames"]])
        self.assertEqual(self.bright, self.screens[-1]["image"])
        self.assertTrue(all(Path(row["path"]).is_file() for row in self.screens))
        self.world["walk"]["occlusion_recovery"] = result
        decision = self.decide()
        self.assertEqual(("PASS", "WORLD_PASS"),
                         (decision["status"], decision["reason"]))
        self.assertTrue(decision["checks"]["after_walk_visible"]["passed"])
        self.assertTrue(decision["checks"]["idle_frame_changed"]["passed"])
        self.assertEqual(2, sum(event[:3] == ("scan", wq.SCAN["S"], False)
                                for event in self.events))
        self.assertEqual(20, sum(event[0] == "mouse" for event in self.events))
        self.assertFalse(any(event[-1] != 4242 for event in self.events))

    def test_four_failed_attempts_remain_unverified_on_same_final_visible_gate(self):
        result, failed = self.recover([self.dark] * 5)
        self.assertFalse(failed)
        self.assertEqual((True, 4, False),
                         (result["triggered"], result["attempts"], result["recovered"]))
        self.assertEqual(5, len(result["frames"]))
        self.assertEqual("after-walk", self.screens[-1]["label"])
        self.assertEqual(5, len({f["path"] for f in self.screens}))
        final = copy.deepcopy(self.dark)
        final["mean_luma"], final["spread_luma"] = 5.93, 2.94
        decision = self.decide(final=final)
        self.assertEqual(("UNVERIFIED", "WORLD_CHECK_FINAL_VISIBLE"),
                         (decision["status"], decision["reason"]))
        self.assertTrue(decision["checks"]["after_walk_visible"]["passed"])
        self.assertFalse(decision["checks"]["final_visible"]["passed"])
        self.assertEqual(4, sum(event[:3] == ("scan", wq.SCAN["S"], False)
                                for event in self.events))

    def test_non_occluded_frame_sends_no_recovery_input(self):
        initial = self.shot("after-walk", self.bright)
        captured = []
        result, failed = wq.recover_after_walk_occlusion(
            self.sender, initial, lambda name: captured.append(name),
            lambda: False, lambda seconds: False)
        self.assertFalse(failed)
        self.assertEqual({"triggered": False, "attempts": 0, "frames": [
            {"label": "after-walk", "mean_luma": self.bright["mean_luma"],
             "spread_luma": self.bright["spread_luma"]}], "recovered": False}, result)
        self.assertEqual([], self.events)
        self.assertEqual([], captured)
        self.assertEqual(1, len(self.screens))

    def test_invalid_grid_triggers_but_keeps_last_failing_frame(self):
        invalid = copy.deepcopy(self.bright)
        invalid["grid_size"] = [16, 8]
        self.assertTrue(wq.after_walk_occluded({"path": "test.png", "image": invalid}))
        self.assertTrue(wq.after_walk_occluded({"error": "SCREENSHOT_BLANK"}))
        self.assertFalse(wq.after_walk_occluded(
            {"path": "bright.png", "image": self.bright}))
        result, failed = self.recover([invalid, self.bright])
        self.assertFalse(failed)
        self.assertEqual((True, 1, True),
                         (result["triggered"], result["attempts"], result["recovered"]))
        self.assertEqual(self.bright, self.screens[-1]["image"])

    def test_foreground_lost_before_key_sends_no_input_and_retains_frame(self):
        self.front["pid"] = 999
        result, failed = self.recover([self.dark])
        self.assertFalse(failed)
        self.assertTrue(result["triggered"])
        self.assertEqual(0, result["attempts"])
        self.assertTrue(result["foreground_lost"])
        self.assertEqual(["after-walk"], [f["label"] for f in self.screens])
        self.assertEqual([], self.events)
        self.assertEqual(1, len(result["frames"]))

    def test_foreground_lost_mid_key_only_emergency_key_up_is_sent(self):
        def scan(code, up):
            self.events.append(("scan", code, up, self.front["pid"]))
            if not up:
                self.front["pid"] = 999
        self.sender._send_scan = scan
        result, failed = self.recover([self.dark])
        self.assertFalse(failed)
        self.assertTrue(result["foreground_lost"])
        self.assertEqual(0, result["attempts"])
        self.assertEqual([("scan", wq.SCAN["S"], False, 4242),
                          ("scan", wq.SCAN["S"], True, 999)], self.events)
        self.assertFalse(any(row[0] == "mouse" for row in self.events))

    def test_health_failure_stops_before_turn_or_recapture(self):
        checks = {"calls": 0}
        def unhealthy():
            checks["calls"] += 1
            return checks["calls"] == 2
        result, failed = self.recover(
            [self.dark], health=unhealthy)
        self.assertTrue(failed)
        self.assertEqual(0, result["attempts"])
        self.assertEqual(["after-walk"], [f["label"] for f in self.screens])
        self.assertEqual(1, sum(event[:3] == ("scan", wq.SCAN["S"], False)
                                for event in self.events))
        self.assertFalse(any(event[0] == "mouse" for event in self.events))

    def test_recapture_health_check_and_settle_each_attempt(self):
        events = []
        def check():
            events.append("health")
            return False
        def settle(seconds):
            events.append(("settle", seconds))
            return False
        result, failed = self.recover([self.dark, self.bright],
                                      health=check, settle=settle)
        self.assertFalse(failed)
        self.assertEqual((1, True), (result["attempts"], result["recovered"]))
        self.assertEqual([("settle", 0.5)],
                         [row for row in events if isinstance(row, tuple)])
        self.assertGreaterEqual(events.count("health"), 3)


if __name__ == "__main__":
    unittest.main()
