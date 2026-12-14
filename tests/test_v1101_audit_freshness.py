"""v1.10.1 T2b: doctor blocks play on receipts older than plugins.txt and on unfinished CHT."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2
import modops_audit

RECEIPTS = {"capacity": {"counts": {"full": 136, "light": 953}, "limit_full": 254, "limit_light": 4096, "over_capacity": False},
            "refcount": {"spec_count": 319446, "spec_threshold": 800000}, "done": {"status": "DONE"},
            "finalscan": {"ok": True, "counts": {"english_left": 0}}}


class DoctorFreshness(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.ctx.ini = self.base / "ini"
        (modlist := self.ctx.profile_dir / "modlist.txt").write_text("", encoding="utf-8")
        os.utime(modlist, (2_000_000, 2_000_000))
        self.plugins = self.ctx.profile_dir / "plugins.txt"
        self.plugins.write_text("# comment\n*Skyrim.esm\n", encoding="utf-8")
        os.utime(self.plugins, (2_000_000, 2_000_000))
        for name, data in RECEIPTS.items():
            self.write(name, data, 3_000_000)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MODOPS_CRASH_DIR", None)

    def write(self, name, data, mtime):
        (p := self.ctx.profile_dir / f"modops-{name}.json").write_text(json.dumps(data), encoding="utf-8")
        os.utime(p, (mtime, mtime))

    def play(self):
        rep = self.doctor_rep()
        return rep["ready_to_play"], rep["stale_evidence"]

    def test_doctor_names_evaluated_catalog(self):
        self.assertEqual(str(self.ctx.catalogue), self.doctor_rep()["catalog"])
        self.ctx.catalogue = None
        self.assertIsNone(self.doctor_rep()["catalog"])
        del self.ctx.catalogue
        self.assertIsNone(self.doctor_rep()["catalog"])

    def test_fresh_receipts_and_done_cht_are_ready(self):
        self.assertEqual(({"ready": True, "blockers": []}, []), self.play())
        os.utime(self.plugins, (3_000_000, 3_000_000))  # same second counts as fresh
        self.assertEqual(({"ready": True, "blockers": []}, []), self.play())

    def test_receipt_older_than_plugins_is_stale(self):
        self.write("capacity", RECEIPTS["capacity"], 1_000_000)
        self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, ["capacity"]), self.play())

    def test_missing_receipt_is_stale_only_with_active_plugins(self):
        (self.ctx.profile_dir / "modops-finalscan.json").unlink()
        self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, ["finalscan"]), self.play())
        self.plugins.write_text("Skyrim.esm\n", encoding="utf-8")  # nothing active: absence proves nothing
        os.utime(self.plugins, (2_000_000, 2_000_000))
        self.assertEqual(({"ready": True, "blockers": []}, []), self.play())
        self.plugins.unlink()  # no plugins.txt proves nothing either: a missing receipt is stale again
        self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, ["finalscan"]), self.play())

    def test_no_profile_files_is_not_ready(self):
        self.plugins.unlink()
        for name in RECEIPTS: (self.ctx.profile_dir / f"modops-{name}.json").unlink()
        self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, list(modops_audit.EVIDENCE)), self.play())

    def test_null_values_and_future_mtime_are_stale(self):
        for name, key in (("capacity", "over_capacity"), ("refcount", "spec_count"), ("done", "status"), ("finalscan", "ok")):
            self.write(name, {**RECEIPTS[name], key: None}, 3_000_000)
            self.assertEqual([name], self.play()[1], name)
            self.write(name, RECEIPTS[name], 3_000_000)
        future = (time.time_ns() + 3_600_000_000_000) // 1_000_000_000
        self.write("done", RECEIPTS["done"], future)
        self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, ["done"]), self.play())

    def test_cht_not_done_blocks(self):
        self.write("done", {"status": "NOT_DONE"}, 3_000_000)
        self.assertEqual(({"ready": False, "blockers": ["CHT_NOT_DONE"]}, []), self.play())
        self.assertEqual(["CHT_NOT_DONE", "STALE_EVIDENCE"], modops_audit._ready_to_play(
            {"capacity": {}, "ref_handles": {}, "cht": {"done": "PARTIAL"}, "crash": {}, "save_health": {}, "stale_evidence": ["done"]})["blockers"])

    def test_fresh_but_empty_or_corrupt_receipt_is_stale(self):
        for body in ("{}", "{corrupt", '{"spec_count": true}'):  # bool is an int subclass, never a count
            (p := self.ctx.profile_dir / "modops-refcount.json").write_text(body, encoding="utf-8")
            os.utime(p, (3_000_000, 3_000_000))
            self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, ["refcount"]), self.play())

    def test_unreadable_plugins_fails_closed(self):
        with mock.patch("pathlib.Path.read_text", side_effect=PermissionError("locked")):
            ready, stale = self.play()
        self.assertEqual((False, list(modops_audit.EVIDENCE)), (ready["ready"], stale))
        self.assertIn("STALE_EVIDENCE", ready["blockers"])

    def test_modlist_newer_than_receipts_is_stale(self):
        os.utime(self.ctx.profile_dir / "modlist.txt", (4_000_000, 4_000_000))
        self.assertEqual(({"ready": False, "blockers": ["STALE_EVIDENCE"]}, list(modops_audit.EVIDENCE)), self.play())

    def test_doctor_lines_name_stale_receipts(self):
        rep = self.doctor_rep()
        rep["stale_evidence"], rep["ready_to_play"] = ["capacity", "done"], {"ready": False, "blockers": ["STALE_EVIDENCE"]}
        self.assertIn("stale ['capacity', 'done']", modops_audit.doctor_lines(rep)[0])

    def doctor_rep(self):
        with mock.patch("modops_size.scale_ceiling_report", create=True, new=None):
            return modops_audit.run_doctor(self.ctx, os_audit={})


if __name__ == "__main__":
    unittest.main()
