"""E7 hook: go writes the final-winner report and never changes its outcome."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops  # noqa: E402


class FinalEnglishHookTests(unittest.TestCase):
    def _ctx(self, root, dry=False):
        return types.SimpleNamespace(profile_dir=Path(root), dry=dry, profile="P",
                                     _go_report={"mode": "VERIFY"})

    def test_writes_report_and_records_fail(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = self._ctx(root)
            fake = {"ok": False, "counts": {"english_left": 3, "raw_keys": 0,
                                            "translation_file_problems": 0}}
            with mock.patch("modops_finalscan.verify_final_winners", return_value=fake):
                modops.final_english_report(ctx)
            data = json.loads((Path(root) / "modops-finalscan.json").read_text(encoding="utf-8"))
            self.assertEqual(data["counts"]["english_left"], 3)
            self.assertEqual(ctx._go_report["final_english"], "FAIL")

    def test_scan_error_is_recorded_not_raised(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = self._ctx(root)
            with mock.patch("modops_finalscan.verify_final_winners", side_effect=OSError("x")):
                modops.final_english_report(ctx)
            data = json.loads((Path(root) / "modops-finalscan.json").read_text(encoding="utf-8"))
            self.assertFalse(data["ok"])
            self.assertIn("OSError", data["error"])

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(modops.final_english_report(self._ctx(root, dry=True)))
            self.assertFalse((Path(root) / "modops-finalscan.json").exists())

    def test_go_calls_hook_after_e3(self):
        src = Path(modops.__file__).read_text(encoding="utf-8")
        e3 = src.index("outcome = e3_last_step(ctx, outcome)")
        self.assertLess(e3, src.index("final_english_report(ctx)", e3))


if __name__ == "__main__":
    unittest.main()
