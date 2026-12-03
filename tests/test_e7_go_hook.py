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
    def test_report_error_dry_run_and_go_hook_order(self):
        mk = lambda p, dry=False: types.SimpleNamespace(profile_dir=Path(p), dry=dry, profile="P", _go_report={"mode": "VERIFY"})
        with tempfile.TemporaryDirectory() as root:
            c1 = mk(root)
            with mock.patch("modops_finalscan.verify_final_winners",
                            return_value={"ok": False, "counts": {"english_left": 3, "raw_keys": 0, "translation_file_problems": 0}}):
                modops.final_english_report(c1)
            self.assertEqual((3, "FAIL"), (json.loads((Path(root) / "modops-finalscan.json").read_text(encoding="utf-8"))["counts"]["english_left"], c1._go_report["final_english"]))
            with mock.patch("modops_finalscan.verify_final_winners", side_effect=OSError("x")):
                modops.final_english_report(mk(root))
            d2 = json.loads((Path(root) / "modops-finalscan.json").read_text(encoding="utf-8"))
            self.assertTrue(not d2["ok"] and "OSError" in d2["error"])
            d_dir = Path(root) / "dry"
            d_dir.mkdir()
            self.assertIsNone(modops.final_english_report(mk(d_dir, dry=True)))
            self.assertFalse((d_dir / "modops-finalscan.json").exists())
        src = Path(modops.__file__).read_text(encoding="utf-8")
        e3 = src.index("outcome = e3_last_step(ctx, outcome)")
        self.assertLess(e3, src.index("final_english_report(ctx)", e3))

if __name__ == "__main__":
    unittest.main()
