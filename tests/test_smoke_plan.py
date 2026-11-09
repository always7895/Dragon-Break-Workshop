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


    def test_catalogue_lists_only_enabled_entries(self):
        import json
        source=ROOT/"config"/"modlist-catalog.json"
        data=json.loads(source.read_text(encoding="utf-8"))
        names={entry["name"] for entry in data["entries"]}
        for gone in ("Accurate Projectile Collision 2.0.0",
                     "MapMarkerFramework 2.2.2 (CoMAP DLL)", "Scrambled Bugs 21"):
            self.assertNotIn(gone,names)
        self.assertEqual(389,len(data["entries"]))
        self.assertTrue(all(x.get("enabled",True) for x in data["entries"]))

    def test_auto_input_switch_disabled_by_current_rule(self):
        import json
        from fixture import modops
        self.catalog([self.entry("Auto Input Switch 1.3.1"), self.entry("Regular Mod")])
        self.ctx.rules = json.loads((ROOT / "config" / "modops-rules.json").read_text(encoding="utf-8"))
        selected = modops.read_catalogue(self.ctx)
        self.assertEqual(["Regular Mod"], [entry["name"] for entry in selected])

    def test_go_cmd_pauses_only_on_failed_game_launch(self):
        data=(ROOT/"go.cmd").read_bytes()
        self.assertTrue(data.endswith(b"if errorlevel 1 pause\r\n"))
        self.assertEqual(data.count(b"\n"),data.count(b"\r\n"))
        self.assertIn(b"python -B -u tools\\modops.py go --profile ModOps-Main\r\n",data)

    def test_readme_catalogue_counts_and_soak_statuses_match(self):
        import json
        catalogue=json.loads((ROOT/"config"/"modlist-catalog.json").read_text(encoding="utf-8"))
        readme=(ROOT/"README.md").read_text(encoding="utf-8")
        self.assertIn("**389 entries**",readme)
        self.assertIn("**13-component mandatory stability baseline**",readme)
        self.assertEqual(13,len(catalogue["stability_baseline"]))
        self.assertIn("Soak status **PASS**",readme)
        self.assertIn("**BOOTED**",readme)

if __name__ == "__main__":
    unittest.main()
