"""Offline walk occlusion recovery: real InputSender guards, synthetic frame evidence."""
import copy, tempfile, unittest
from pathlib import Path

from fixture import modops  # noqa: F401
import modops_worldqa as wq, test_smoke_worldqa as fixtures


class WorldOcclusionSmoke(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="world-occlusion-")
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        self.reset_state()

    def reset_state(self):
        self.world = fixtures.WorldCalibrationSmoke().world_fixture()
        self.bright = copy.deepcopy(self.world["screenshots"][1]["image"])
        self.dark = {**copy.deepcopy(self.bright), "mean_luma": 5.98, "spread_luma": 3.01}
        self.events, self.screens, self.front = [], [], {"pid": 4242}
        self.sender = wq.InputSender(
            4242, foreground_pid=lambda: self.front["pid"],
            send_scan=lambda code, up: self.events.append(("scan", code, up, self.front["pid"])),
            send_mouse=lambda dx, dy: self.events.append(("mouse", dx, dy, self.front["pid"])),
            sleep=lambda _: None)

    def shot(self, label, image):
        p = self.folder / f"{label}.png"
        p.write_bytes(b"synthetic screenshot evidence")
        row = {"label": label, "path": str(p), "image": copy.deepcopy(image)}
        self.screens.append(row)
        return row

    def recover(self, images, *, health=None, settle=None):
        it = iter(images[1:])
        return wq.recover_after_walk_occlusion(
            self.sender, self.shot("after-walk", images[0]), lambda lbl: self.shot(lbl, next(it)),
            health or (lambda: False), settle or (lambda _: False))

    def decide(self, *, final=None):
        self.world["screenshots"] = [self.world["screenshots"][0], *self.screens,
                                     {"label": "final", "path": str(self.folder / "final.png"),
                                      "image": copy.deepcopy(final or self.world["screenshots"][2]["image"])}]
        return wq.evaluate_world_calibration(self.world)

    def test_recovery_attempts_calibration_and_non_occluded_noop(self):
        res, failed = self.recover([self.dark, self.dark, self.bright])
        self.assertEqual((False, True, 2, True, ["after-walk-occluded-1", "after-walk-occluded-2", "after-walk"]),
                         (failed, res["triggered"], res["attempts"], res["recovered"], [f["label"] for f in self.screens]))
        self.assertEqual(([f["label"] for f in self.screens], self.bright), ([f["label"] for f in res["frames"]], self.screens[-1]["image"]))
        self.assertTrue(all(Path(r["path"]).is_file() for r in self.screens))
        self.world["walk"]["occlusion_recovery"] = res
        dec = self.decide()
        self.assertEqual(("PASS", "WORLD_PASS", True, True),
                         (dec["status"], dec["reason"], dec["checks"]["after_walk_visible"]["passed"], dec["checks"]["idle_frame_changed"]["passed"]))
        self.assertEqual((2, 20, False),
                         (sum(e[:3] == ("scan", wq.SCAN["S"], False) for e in self.events),
                          sum(e[0] == "mouse" for e in self.events), any(e[-1] != 4242 for e in self.events)))

        self.reset_state()
        r4, f4 = self.recover([self.dark] * 5)
        self.assertEqual((False, True, 4, False, 5, "after-walk", 5),
                         (f4, r4["triggered"], r4["attempts"], r4["recovered"], len(r4["frames"]), self.screens[-1]["label"], len({f["path"] for f in self.screens})))
        d4 = self.decide(final={**copy.deepcopy(self.dark), "mean_luma": 5.93, "spread_luma": 2.94})
        self.assertEqual(("UNVERIFIED", "WORLD_CHECK_FINAL_VISIBLE", True, False, 4),
                         (d4["status"], d4["reason"], d4["checks"]["after_walk_visible"]["passed"],
                          d4["checks"]["final_visible"]["passed"], sum(e[:3] == ("scan", wq.SCAN["S"], False) for e in self.events)))

        self.reset_state()
        init = self.shot("after-walk", self.bright)
        cap = []
        r0, f0 = wq.recover_after_walk_occlusion(self.sender, init, cap.append, lambda: False, lambda _: False)
        self.assertEqual((False, {"triggered": False, "attempts": 0, "frames": [{"label": "after-walk", "mean_luma": self.bright["mean_luma"], "spread_luma": self.bright["spread_luma"]}], "recovered": False}, [], [], 1),
                         (f0, r0, self.events, cap, len(self.screens)))

    def test_invalid_grids_foreground_loss_and_health_guards(self):
        inv = {**copy.deepcopy(self.bright), "grid_size": [16, 8]}
        self.assertEqual((True, True, False),
                         (wq.after_walk_occluded({"path": "test.png", "image": inv}),
                          wq.after_walk_occluded({"error": "SCREENSHOT_BLANK"}),
                          wq.after_walk_occluded({"path": "bright.png", "image": self.bright})))
        ri, fi = self.recover([inv, self.bright])
        self.assertEqual((False, True, 1, True, self.bright), (fi, ri["triggered"], ri["attempts"], ri["recovered"], self.screens[-1]["image"]))

        self.reset_state()
        self.front["pid"] = 999
        rf, ff = self.recover([self.dark])
        self.assertEqual((False, True, 0, True, ["after-walk"], [], 1),
                         (ff, rf["triggered"], rf["attempts"], rf["foreground_lost"], [f["label"] for f in self.screens], self.events, len(rf["frames"])))

        self.reset_state()
        self.sender._send_scan = lambda code, up: (self.events.append(("scan", code, up, self.front["pid"])), self.front.__setitem__("pid", 999) if not up else None)
        rm, fm = self.recover([self.dark])
        self.assertEqual((False, True, 0, [("scan", wq.SCAN["S"], False, 4242), ("scan", wq.SCAN["S"], True, 999)]),
                         (fm, rm["foreground_lost"], rm["attempts"], self.events))

        self.reset_state()
        ch = {"n": 0}
        rh, fh = self.recover([self.dark], health=lambda: (ch.__setitem__("n", ch["n"] + 1) or ch["n"] == 2))
        self.assertEqual((True, 0, ["after-walk"], 1, False),
                         (fh, rh["attempts"], [f["label"] for f in self.screens],
                          sum(e[:3] == ("scan", wq.SCAN["S"], False) for e in self.events), any(e[0] == "mouse" for e in self.events)))

        self.reset_state()
        ev = []
        rs, fs = self.recover([self.dark, self.bright], health=lambda: ev.append("health") and False, settle=lambda s: ev.append(("settle", s)) and False)
        self.assertEqual((False, 1, True, [("settle", 0.5)]), (fs, rs["attempts"], rs["recovered"], [r for r in ev if isinstance(r, tuple)]))
        self.assertGreaterEqual(ev.count("health"), 3)


if __name__ == "__main__":
    unittest.main()
