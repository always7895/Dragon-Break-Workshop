from fixture import pm, po, rjson, at
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import fixture  # noqa: F401  a quiet PC
import modops  # noqa: E402

class FinalEnglishHookTests(unittest.TestCase):
    def test_report_error_dry_run_and_go_hook_order(self):
        self.enterContext(po(modops.modops_rules, "mark"))
        mk = lambda p, dry=False: types.SimpleNamespace(profile_dir=Path(p), mo2=Path(p) / "MO2", dry=dry, profile="P", _go_report={"mode": "VERIFY"})
        with tempfile.TemporaryDirectory() as root:
            c1 = mk(root)
            with pm("modops_finalscan.verify_final_winners", {"ok": False, "counts": {"english_left": 3, "raw_keys": 0, "translation_file_problems": 0}}):
                modops.final_english_report(c1)
            self.assertEqual((3, "FAIL"), (rjson(Path(root) / "modops-finalscan.json")["counts"]["english_left"], c1._go_report["final_english"]))
            with pm("modops_finalscan.verify_final_winners", se=OSError("x")):
                modops.final_english_report(mk(root))
            d2 = rjson(Path(root) / "modops-finalscan.json")
            at(not d2["ok"] and "OSError" in d2["error"])
            d_dir = Path(root) / "dry"
            d_dir.mkdir()
            at((modops.final_english_report(mk(d_dir, dry=True))) is None and not ((d_dir / "modops-finalscan.json").exists()))
