"""Offline regression of night-walk grid calibration; no MO2 or game access."""

import statistics
import unittest
from unittest import mock

from fixture import modops  # noqa: F401 - adds the repo tools directory to sys.path
import modops_worldqa as wq


def alternating(low, high):
    return [low, high] * 72


def flipped(grid, count):
    result = list(grid)
    low, high = grid[0], grid[1]
    for index in range(count):
        result[index] = high if grid[index] == low else low
    return result


def image(grid):
    return {"mean_luma": round(statistics.mean(grid), 4),
            "spread_luma": round(statistics.pstdev(grid), 4),
            "grid_size": [16, 9], "grid": list(grid), "sample_count": 2304}


def walk_checks(arrival, after):
    # Other world checks lack evidence by design; exercise the actual grid gate.
    world = {"screenshots": [
        {"label": "arrival", "path": "synthetic-arrival.png", "image": image(arrival)},
        {"label": "after-walk", "path": "synthetic-walk.png", "image": image(after)},
        {"label": "final", "path": "synthetic-final.png", "image": image(after)}]}
    return wq.evaluate_world_calibration(world)["checks"]


class DarkWalkGridOffline(unittest.TestCase):
    def test_night_evidence_delta_11_748_uses_relative_rule(self):
        # Night evidence: delta 11.748, mean luma ~16.8, corr -0.098.
        # Balanced swaps produce the actual delta; inject the measured correlation
        # to test the precise historical decision without external screenshots.
        arrival = alternating(0.0, 33.83424)
        after = flipped(arrival, 50)
        self.assertEqual(11.748, wq.grid_luminance_difference(image(arrival), image(after)))
        with mock.patch.object(wq, "grid_shape_correlation", return_value=-0.098):
            checks = walk_checks(arrival, after)
        self.assertTrue(checks["arrival_visible"]["passed"])
        self.assertTrue(checks["after_walk_visible"]["passed"])
        self.assertTrue(checks["walk_shape_changed"]["passed"])
        gate = checks["walk_grid_changed"]
        self.assertTrue(gate["passed"])
        self.assertEqual("relative", gate["actual"]["rule"])
        self.assertEqual(11.748, gate["actual"]["mean_absolute_grid_delta"])
        self.assertAlmostEqual(0.6944, gate["actual"]["relative_delta"], delta=0.001)

    def test_bright_scene_delta_above_12_uses_absolute_rule(self):
        arrival = alternating(100.0, 140.0)
        after = flipped(arrival, 48)  # delta 13.333, shape correlation 0.333
        checks = walk_checks(arrival, after)
        self.assertTrue(checks["walk_shape_changed"]["passed"])
        gate = checks["walk_grid_changed"]
        self.assertTrue(gate["passed"])
        self.assertEqual("absolute", gate["actual"]["rule"])
        self.assertGreater(gate["actual"]["mean_absolute_grid_delta"], 12.0)

    def test_bright_scene_delta_8_fails(self):
        arrival = alternating(100.0, 140.0)
        after = flipped(arrival, 30)  # delta 8.333, mean 120, shape < 0.6
        checks = walk_checks(arrival, after)
        self.assertTrue(checks["walk_shape_changed"]["passed"])
        self.assertFalse(checks["walk_grid_changed"]["passed"])
        self.assertIsNone(checks["walk_grid_changed"]["actual"]["rule"])
        self.assertLess(checks["walk_grid_changed"]["actual"]["relative_delta"], 0.4)

    def test_dark_identical_and_nearly_identical_fail(self):
        arrival = alternating(0.0, 33.83424)
        for shift in (0.0, 0.5):
            with self.subTest(shift=shift):
                after = [v + shift for v in arrival]
                checks = walk_checks(arrival, after)
                self.assertTrue(checks["arrival_visible"]["passed"])
                self.assertTrue(checks["after_walk_visible"]["passed"])
                self.assertFalse(checks["walk_grid_changed"]["passed"])
                self.assertIsNone(checks["walk_grid_changed"]["actual"]["rule"])

    def test_dark_brightness_drift_with_high_shape_correlation_fails(self):
        arrival = alternating(0.0, 33.83424)
        # Independent +/-8 noise leaves corr ~0.90 despite a raw shift.
        # Relative delta is above 0.4: ONLY the shape gate blocks it.
        after = [v + 11.748 + (8 if index % 4 < 2 else -8)
                 for index, v in enumerate(arrival)]
        checks = walk_checks(arrival, after)
        self.assertTrue(checks["arrival_visible"]["passed"])
        self.assertTrue(checks["after_walk_visible"]["passed"])
        self.assertGreater(checks["walk_shape_changed"]["actual"]["normalized_grid_correlation"], 0.9)
        self.assertFalse(checks["walk_shape_changed"]["passed"])
        gate = checks["walk_grid_changed"]
        self.assertGreater(gate["actual"]["relative_delta"], 0.4)
        self.assertLess(gate["actual"]["mean_absolute_grid_delta"], 12.0)
        self.assertFalse(gate["passed"])
        self.assertIsNone(gate["actual"]["rule"])

    def test_black_arrival_cannot_use_relative_rule(self):
        arrival = [0.0] * 144
        after = alternating(0.0, 33.83424)
        checks = walk_checks(arrival, after)
        self.assertFalse(checks["arrival_visible"]["passed"])
        self.assertTrue(checks["after_walk_visible"]["passed"])
        self.assertFalse(checks["walk_grid_changed"]["passed"])
        self.assertIsNone(checks["walk_grid_changed"]["actual"]["relative_delta"])
        self.assertIsNone(checks["walk_grid_changed"]["actual"]["rule"])


if __name__ == "__main__":
    unittest.main()
