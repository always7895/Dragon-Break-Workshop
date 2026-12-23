"""M6-C: stale crash logs, benign E4+ notices, save plugin limits, doctor play verdict."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2
import modops_audit
import modops_loggates as lg
import test_m5b_optimize_and_doctor as _m5b
MERGE = "[03:24:08.037] [1] [W] Failed to dispatch message to MergeMapper"
NOT_LOADED = "[03:24:08.040] [1] [E] Plugin Unofficial Patch.esp is not loaded, skipping configs"
BAD_KEY = "[03:24:08.050] [1] [E] Error: invalid key. Key should begin with $."

class CrashStaleness(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.ctx.ini = self.base / "ini"
        (self.ctx.ini / "SKSE").mkdir(parents=True)
        self.log = self.ctx.ini / "SKSE" / "crash-2026-12-06.log"
        self.log.write_text(_m5b.CRASH_NIF, encoding="utf-8")
        os.utime(self.log, (1_000_000, 1_000_000))
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MODOPS_CRASH_DIR", None)
    def report(self, name, data, mtime):
        (p := self.ctx.profile_dir / f"modops-{name}.json").write_text(json.dumps(data), encoding="utf-8")
        os.utime(p, (mtime, mtime))
    def test_since_marks_stale_but_keeps_evidence(self):
        fresh, old = lg.diagnose_crash_log(self.log), lg.diagnose_crash_log(self.log, since=2_000_000)
        self.assertEqual((False, 1_000_000.0, True), (fresh["stale"], fresh["mtime"], old["stale"]))
        self.assertEqual({k: v for k, v in fresh.items() if k != "stale"}, {k: v for k, v in old.items() if k != "stale"})
        self.assertFalse(lg.diagnose_crash_log(self.log, since=500_000)["stale"])
        self.assertEqual("ABSENT", lg.diagnose_crash_log(None, since=1)["status"])
    def test_doctor_crash_is_stale_after_a_clean_run_only(self):
        self.assertFalse(modops_audit._latest_crash(self.ctx)["stale"])  # no run report
        self.report("verify", {"result": "FAILED"}, 2_000_000)
        self.report("done", {"status": "NOT_DONE"}, 2_000_000)
        self.assertFalse(modops_audit._latest_crash(self.ctx)["stale"])  # failed runs prove nothing
        self.report("verify", {"result": "VERIFY_PASS"}, 900_000)
        self.assertFalse(modops_audit._latest_crash(self.ctx)["stale"])  # the crash came after the pass
        self.report("done", {"status": "DONE"}, 2_000_000)
        rep = modops_audit._latest_crash(self.ctx)
        self.assertEqual(("DIAGNOSED", True, "skyrimse.exe"), (rep["status"], rep["stale"], rep["module"].lower()))
        self.assertEqual(2_000_000, modops_audit._last_clean_run(self.ctx))

if __name__ == "__main__": unittest.main()
