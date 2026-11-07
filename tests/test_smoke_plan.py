import os
import subprocess
import sys
import unittest
from fixture import FakeMO2, ROOT


class DryRunSmoke(FakeMO2, unittest.TestCase):
    def test_go_dry_run_has_seventeen_stages_and_no_writes(self):
        self.catalog([self.entry("Simple"), self.entry("Nexus", kind="nexus",
                     modid=99, fileid=77, archive="old-retry.bin")])
        before = set(str(p) for p in self.base.rglob("*"))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC")) and k != "CI"}
        env.update(MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1",
                   MODOPS_LOCAL_SETTINGS=str(self.base / "absent.json"),
                   MODOPS_RULES=str(self.base / "rules.json"))
        cmd = [sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go", "--profile", "Smoke",
               "--dry-run", "--catalog", str(self.base / "catalog.json"), "--mo2", str(self.mo2),
               "--game-root", str(self.game), "--ini-dir", str(self.ini)]
        result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=15)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("11. conflicts", result.stdout)
        self.assertIn("17. launch", result.stdout)
        self.assertIn("nothing written", result.stdout)
        self.assertEqual(before, set(str(p) for p in self.base.rglob("*")))


if __name__ == "__main__":
    unittest.main()
