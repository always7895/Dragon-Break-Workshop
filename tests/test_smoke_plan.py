import json, os, subprocess, sys, unittest
from fixture import CHILD_LIMIT, FakeMO2, ROOT, modops

class DryRunSmoke(FakeMO2, unittest.TestCase):
    def test_dry_run_catalogue_rules_cmd_and_readme(self):
        self.catalog([self.entry("Simple"), self.entry("Nexus", kind="nexus", modid=99, fileid=77, archive="old-retry.bin")])
        before = {str(p) for p in self.base.rglob("*")}
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC")) and k not in ("CI", "MODOPS_RULES")}
        env.update(MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1", MODOPS_LOCAL_SETTINGS=str(self.base / "absent.json"))
        res = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go", "--profile", "Smoke", "--dry-run", "--catalog", str(self.base / "catalog.json"),
                              "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini)], capture_output=True, text=True, env=env, timeout=CHILD_LIMIT)
        self.assertEqual((0, before), (res.returncode, {str(p) for p in self.base.rglob("*")}), res.stderr)
        data = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        names = {e["name"] for e in data["entries"]}
        self.assertFalse({"Accurate Projectile Collision 2.0.0", "MapMarkerFramework 2.2.2 (CoMAP DLL)"} & names)
        if "Scrambled Updates 1.2.0" in names:
            self.assertIn("Scrambled Bugs 21", names)
        self.assertTrue(all(x.get("enabled", True) or (x.get("keep_installed") is True and x.get("disabled_reason")) or x.get("exclude_reason") for x in data["entries"]))
        self.catalog([self.entry("Auto Input Switch 1.3.1"), self.entry("Regular Mod")])
        self.ctx.rules = {"keep_disabled": [{"mod_glob": "Auto Input Switch*", "reason": "test"}]}
        self.assertEqual(["Regular Mod"], [e["name"] for e in modops.read_catalogue(self.ctx)])
        cmd_b = (ROOT / "go.cmd").read_bytes()
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertTrue(cmd_b.count(b"\n") == cmd_b.count(b"\r\n") <= 7 and b'build.ps1" -IfStale' in cmd_b and b'start "" "%~dp0DragonBreak.exe"' in cmd_b)
        self.assertFalse(b"--console" in cmd_b or b"modops.py" in cmd_b)
        self.assertTrue("VERIFY_PASS" in readme and "--play" not in readme)
