import os
import subprocess
import sys
import unittest
from fixture import FakeMO2, ROOT


class DryRunSmoke(FakeMO2, unittest.TestCase):
    def test_go_dry_run_does_not_write(self):
        self.catalog([self.entry("Simple"), self.entry("Nexus", kind="nexus",
                     modid=99, fileid=77, archive="old-retry.bin")])
        before = set(str(p) for p in self.base.rglob("*"))
        # go refuses a MODOPS_RULES override that differs from config/modops-rules.json.
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("CLAUDE", "ANTHROPIC")) and k not in ("CI", "MODOPS_RULES")}
        env.update(MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1",
                   MODOPS_LOCAL_SETTINGS=str(self.base / "absent.json"))
        cmd = [sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go", "--profile", "Smoke",
               "--dry-run", "--catalog", str(self.base / "catalog.json"), "--mo2", str(self.mo2),
               "--game-root", str(self.game), "--ini-dir", str(self.ini)]
        result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=15)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(before, set(str(p) for p in self.base.rglob("*")))


    def test_catalogue_lists_only_enabled_entries(self):
        import json
        source=ROOT/"config"/"modlist-catalog.json"
        data=json.loads(source.read_text(encoding="utf-8"))
        names={entry["name"] for entry in data["entries"]}
        for gone in ("Accurate Projectile Collision 2.0.0",
                     "MapMarkerFramework 2.2.2 (CoMAP DLL)"):
            self.assertNotIn(gone,names)
        # Scrambled Updates only patches Scrambled Bugs; alone it showed a main-menu message box.
        if "Scrambled Updates 1.2.0" in names:
            self.assertIn("Scrambled Bugs 21", names)
        # Only an owner-disabled row that stays installed (keep_installed) with a reason may be off.
        self.assertTrue(all(x.get("enabled",True) or
                            (x.get("keep_installed") is True and x.get("disabled_reason"))
                            for x in data["entries"]))

    def test_keep_disabled_rule_drops_matching_entries(self):
        from fixture import modops
        self.catalog([self.entry("Auto Input Switch 1.3.1"), self.entry("Regular Mod")])
        self.ctx.rules = {"keep_disabled": [{"mod_glob": "Auto Input Switch*", "reason": "test"}]}
        selected = modops.read_catalogue(self.ctx)
        self.assertEqual(["Regular Mod"], [entry["name"] for entry in selected])

    def test_go_cmd_is_a_minimal_build_then_start_of_the_single_entry(self):
        data = (ROOT / "go.cmd").read_bytes()
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
        self.assertLessEqual(data.count(b"\n"), 7)
        self.assertIn(b"build.ps1\" -IfStale", data)
        self.assertIn(b'start "" "%~dp0DragonBreak.exe"', data)
        self.assertNotIn(b"--console", data)
        self.assertNotIn(b"modops.py", data)

    def test_readme_documents_verify_and_play_modes(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("VERIFY_PASS", readme)
        self.assertIn("`--play`", readme)

if __name__ == "__main__":
    unittest.main()
