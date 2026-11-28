"""F13: the fastpath seal is written only after every gate and the final VERIFY passed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_done  # noqa: E402
import modops_fastpath as fp  # noqa: E402

DONE_OK = {"rows": [{"id": "generators", "status": "DONE"}, {"id": "refcount", "status": "DONE"},
                    {"id": "lod", "status": "DONE"}]}


class FinalSealTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="f13-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.profile, game = base / "profile", base / "game"
        for p in (self.profile, game, base / "MO2" / "mods" / "TestMod"):
            p.mkdir(parents=True)
        (base / "MO2" / "mods" / "TestMod" / ".modops-install.json").write_text("{}", encoding="utf-8")
        (game / "SkyrimSE.exe").write_bytes(b"exe")
        (self.profile / "modlist.txt").write_text("+TestMod\n")
        self.report("modops-deleted-records.json", "PASS")
        self.report("modops-lod-gates.json", "PASS")
        (self.profile / "modops-lod-auto.json").write_text('{"input_fingerprint":"a"}', encoding="utf-8")
        self.ctx = SimpleNamespace(mo2=base / "MO2", profile_dir=self.profile, game=game,
                                   _go_report={"result": "VERIFY_PASS"})
        self.entries = [{"name": "TestMod"}]
        self.receipt = self.profile / fp.RECEIPT

    def report(self, name, status):
        (self.profile / name).write_text(json.dumps({"status": status}), encoding="utf-8")

    def final(self, outcome=0, done=DONE_OK):
        return fp.final_seal(self.ctx, self.entries, outcome, done)

    def assertNoSeal(self):
        self.receipt.write_text("stale", encoding="utf-8")  # an older receipt must go too
        self.assertIsNone(self.final(**self.args))
        self.assertFalse(self.receipt.exists())

    def test_healthy_run_seals_and_hits(self):
        self.assertEqual(self.receipt, self.final())
        self.assertTrue(fp.current(self.ctx, self.entries, requires_install=lambda c, e: False))

    def test_every_blocker_leaves_no_seal_and_removes_the_stale_one(self):
        cases = {
            "F2 open row": lambda: {"done": {"rows": [{"id": "generators", "status": "NOT_DONE"}]}},
            "no done report": lambda: {"done": None},
            "F11 FAIL": lambda: self.report("modops-deleted-records.json", "FAIL") or {},
            "F11 UNVERIFIED": lambda: self.report("modops-deleted-records.json", "UNVERIFIED") or {},
            "F11 missing": lambda: (self.profile / "modops-deleted-records.json").unlink() or {},
            "lod row NOT_DONE": lambda: {"done": {"rows": DONE_OK["rows"][:2] + [{"id": "lod", "status": "NOT_DONE"}]}},
            "lod row missing": lambda: {"done": {"rows": DONE_OK["rows"][:2]}},
            "VERIFY outcome": lambda: {"outcome": 1},
            "VERIFY result": lambda: self.ctx._go_report.update(result="POST_VERIFY_FAILED") or {},
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                self.args = change()
                self.assertNoSeal()

    def test_old_pass_gates_file_with_a_non_done_lod_row_blocks_the_seal(self):
        self.assertEqual("PASS", json.loads((self.profile / "modops-lod-gates.json").read_text())["status"])
        self.args = {"done": {"rows": DONE_OK["rows"][:2] + [{"id": "lod", "status": "NOT_DONE"}]}}
        self.assertNoSeal()

    def test_warn_deleted_records_still_seals(self):
        self.report("modops-deleted-records.json", "WARN")
        self.assertEqual(self.receipt, self.final())

    def test_changed_lod_or_grass_receipt_breaks_the_seal(self):
        miss = lambda: not fp.current(self.ctx, self.entries, requires_install=lambda c, e: False)  # noqa: E731
        for name in ("modops-lod-auto.json", "modops-lod-gates.json", "modops-grass-auto.json"):
            with self.subTest(name):
                self.final()
                self.assertFalse(miss())
                (self.profile / name).write_text('{"status":"PASS","changed":1}', encoding="utf-8")
                self.assertTrue(miss())
        self.final()
        self.assertFalse(miss())
        with mock.patch.object(modops_done, "_grass_cache_status", return_value="GENERATED"):
            self.assertTrue(miss())  # the live grass cache status is a seal input


if __name__ == "__main__":
    unittest.main()
