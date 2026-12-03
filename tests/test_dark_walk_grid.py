"""Offline regression of night-walk grid calibration; no MO2 or game access."""
import statistics, unittest
from unittest import mock
from fixture import modops  # noqa: F401
import modops_worldqa as wq


def image(grid):
    return {"mean_luma": round(statistics.mean(grid), 4), "spread_luma": round(statistics.pstdev(grid), 4),
            "grid_size": [16, 9], "grid": list(grid), "sample_count": 2304}


def flipped(grid, count):
    lo, hi = grid[0], grid[1]
    return [(hi if v == lo else lo) if i < count else v for i, v in enumerate(grid)]


def walk_checks(arrival, after):
    shots = [{"label": k, "path": f"synthetic-{k}.png", "image": image(g)}
             for k, g in (("arrival", arrival), ("after-walk", after), ("final", after))]
    return wq.evaluate_world_calibration({"screenshots": shots})["checks"]


class DarkWalkGridOffline(unittest.TestCase):
    def test_night_relative_bright_absolute_drift_and_black_rules(self):
        dark = [0.0, 33.83424] * 72
        after = flipped(dark, 50)
        self.assertEqual(11.748, wq.grid_luminance_difference(image(dark), image(after)))
        with mock.patch.object(wq, "grid_shape_correlation", return_value=-0.098):
            ck = walk_checks(dark, after)
        gate = ck["walk_grid_changed"]
        self.assertTrue(ck["arrival_visible"]["passed"] and ck["after_walk_visible"]["passed"] and ck["walk_shape_changed"]["passed"] and gate["passed"])
        self.assertEqual(("relative", 11.748), (gate["actual"]["rule"], gate["actual"]["mean_absolute_grid_delta"]))
        self.assertAlmostEqual(0.6944, gate["actual"]["relative_delta"], delta=0.001)

        bright = [100.0, 140.0] * 72
        b_ok = walk_checks(bright, flipped(bright, 48))
        self.assertTrue(b_ok["walk_shape_changed"]["passed"] and b_ok["walk_grid_changed"]["passed"])
        self.assertEqual("absolute", b_ok["walk_grid_changed"]["actual"]["rule"])
        self.assertGreater(b_ok["walk_grid_changed"]["actual"]["mean_absolute_grid_delta"], 12.0)

        b_fail = walk_checks(bright, flipped(bright, 30))
        self.assertTrue(b_fail["walk_shape_changed"]["passed"] and not b_fail["walk_grid_changed"]["passed"]
                        and b_fail["walk_grid_changed"]["actual"]["rule"] is None and b_fail["walk_grid_changed"]["actual"]["relative_delta"] < 0.4)

        for shift in (0.0, 0.5):
            c_sh = walk_checks(dark, [v + shift for v in dark])
            self.assertTrue(c_sh["arrival_visible"]["passed"] and c_sh["after_walk_visible"]["passed"]
                            and not c_sh["walk_grid_changed"]["passed"] and c_sh["walk_grid_changed"]["actual"]["rule"] is None)

        drift = walk_checks(dark, [v + 11.748 + (8 if i % 4 < 2 else -8) for i, v in enumerate(dark)])
        dg = drift["walk_grid_changed"]
        self.assertTrue(drift["arrival_visible"]["passed"] and drift["after_walk_visible"]["passed"]
                        and drift["walk_shape_changed"]["actual"]["normalized_grid_correlation"] > 0.9
                        and not drift["walk_shape_changed"]["passed"] and dg["actual"]["relative_delta"] > 0.4
                        and dg["actual"]["mean_absolute_grid_delta"] < 12.0 and not dg["passed"] and dg["actual"]["rule"] is None)

        blk = walk_checks([0.0] * 144, dark)
        self.assertTrue(not blk["arrival_visible"]["passed"] and blk["after_walk_visible"]["passed"]
                        and not blk["walk_grid_changed"]["passed"] and blk["walk_grid_changed"]["actual"]["relative_delta"] is None
                        and blk["walk_grid_changed"]["actual"]["rule"] is None)


if __name__ == "__main__":
    unittest.main()
