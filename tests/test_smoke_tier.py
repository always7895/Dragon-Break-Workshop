"""Smoke selection uses the same safety gates as ordinary sizes."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops
import modops_size
import modops_requirements


class SmokeTierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name) / "profile"
        self.ctx = SimpleNamespace(
            catalogue=ROOT / "config" / "modlist-catalog.json", profile_dir=self.profile,
            mo2=Path(self.tmp.name) / "mo2", rules={}, size=0, command="go")
        self.catalogue = modops.load_json(self.ctx.catalogue)

    def test_real_smoke_list_is_pinned_closed_and_has_baseline_and_translation(self):
        rows = modops.read_catalogue(self.ctx)
        names = {row["name"] for row in rows}
        expected = set(json.loads(modops_size.SMOKE_FILE.read_text(encoding="utf-8"))["entries"])
        self.assertEqual(expected, names)
        self.assertTrue({x["name"] for x in self.catalogue["stability_baseline"]
                         if x["install_kind"] == "mod"} <= names)
        for row in rows:
            with self.subTest(name=row["name"]):
                self.assertTrue(set(row.get("requires", [])) <= names)
                if row["kind"] == "nexus":
                    self.assertIsInstance(row.get("modid"), int)
                    self.assertIsInstance(row.get("fileid"), int)
                elif row["kind"] == "github":
                    self.assertRegex(row.get("sha256", ""), r"^[0-9a-f]{64}$")
        translation = next(x for x in rows if x["name"] == "Morning Fogs SSE Chinese Translation 1.3.1")
        self.assertIn("Morning Fogs SSE 1.3.1", translation["requires"])
        self.assertTrue(translation["plugins"])

    def test_budget_and_requirement_eligibility_use_only_smoke_entries(self):
        rows = modops.read_catalogue(self.ctx)
        table = modops_size.tier_budget_table(self.catalogue, max_size=0)
        self.assertEqual(0, table[0]["size"])
        self.assertEqual(len(rows), table[0]["entries"])
        self.assertIsNone(modops_requirements._eligible(rows[0], 0, self.ctx))
        outside = next(x for x in self.catalogue["entries"] if x["name"] not in {r["name"] for r in rows})
        self.assertEqual("above selected size", modops_requirements._eligible(outside, 0, self.ctx))
        modops._require_smoke_plan(self.ctx, rows)
        with self.assertRaises(modops.ModopsError):
            modops._require_smoke_plan(self.ctx, rows[:-1])
        with patch.object(modops, "plugin_budget", return_value={"full": 245, "light": 0}):
            self.assertTrue(modops_size.tier_budget_table(self.catalogue, max_size=0)[0]["over"])

    def test_save_check_defaults_and_profile_round_trip(self):
        args = SimpleNamespace(save_check=False, no_save_check=False, play=False, no_world_qa=False)
        args._smoke = True
        self.assertTrue(modops._go_save_check_enabled(args, {}))
        args._smoke = False
        self.assertFalse(modops._go_save_check_enabled(args, {}))
        args.no_save_check = True
        args._smoke = True
        with self.assertRaisesRegex(modops.ModopsError, "smoke requires save-check"):
            modops._go_save_check_enabled(args, {})
        args._smoke = False
        self.assertFalse(modops._go_save_check_enabled(args, {"save_check": True}))
        self.profile.mkdir()
        modops_size.commit_go_size(self.ctx, self.catalogue)
        self.assertEqual("smoke", json.loads((self.profile / "modops-size.json").read_text())["size"])
        self.ctx.size = None
        self.assertEqual(0, modops_size.selected_size(self.ctx, self.catalogue))

    def test_resize_to_smoke_still_refuses_save_plugin_loss(self):
        self.profile.mkdir()
        modops.write_json(self.profile / "modops-size.json",
                          {"schema": "modops.size.v1", "size": 1000})
        smoke = modops.read_catalogue(self.ctx)
        smoke_names = {e["name"] for e in smoke}
        # Only a plugin present in the previously selected 1000 tier can
        # become disabled when downsizing; future 1500 entries are irrelevant.
        outside = next(p for e in self.catalogue["entries"]
                       if (e.get("enabled", True) and e.get("tier", 1000) <= 1000
                           and e["name"] not in smoke_names)
                       for p in e.get("plugins", []) if isinstance(p, str))
        with patch("modops_saverefs.newest_save_plugin_sets", return_value=({outside.casefold()}, False)):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(modops.ModopsError, "disable save plugins"):
                modops_size.describe_go_resize(self.ctx, self.catalogue, smoke)

    def test_existing_1000_selection_is_unchanged(self):
        self.ctx.size = 1000
        rows = modops.read_catalogue(self.ctx)
        self.assertEqual(1072, len(rows))
        self.assertEqual(1000, modops_size.selected_size(self.ctx, self.catalogue))
        self.assertEqual(0, modops_size.parse_size("smoke"))
        self.assertEqual(1500, modops_size.parse_size("1500"))
        with self.assertRaises(ValueError):
            modops_size.parse_size("0")
        self.assertEqual("smoke", modops_size.sizes_json(self.catalogue, 0)["size"])
        with patch.object(modops_size, "SMOKE_FILE", Path(self.tmp.name) / "missing.json"):
            self.assertEqual(1072, len(modops.read_catalogue(self.ctx)))

    def test_cli_dry_run_and_world_qa_guard(self):
        base = [sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go",
                "--profile", "Smoke", "--mo2", self.tmp.name, "--size", "smoke", "--dry-run"]
        result = subprocess.run(base, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("DRY-RUN: 14 enabled entries", result.stdout)
        self.assertIn("[save-check] enabled by smoke", result.stdout)
        refused = subprocess.run(base + ["--no-world-qa"], capture_output=True, text=True, timeout=60)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn("smoke requires world QA", refused.stdout + refused.stderr)

    def test_no_save_check_rejected_for_explicit_and_saved_smoke(self):
        profile = Path(self.tmp.name) / "profiles" / "Smoke"
        profile.mkdir(parents=True)
        modops.write_json(profile / "modops-size.json", {"schema": "modops.size.v1", "size": "smoke"})
        env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(Path(self.tmp.name) / "missing-settings.json"))
        base = [sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go",
                "--profile", "Smoke", "--mo2", self.tmp.name, "--dry-run", "--no-save-check"]
        for selection in (("--size", "smoke"), ()):
            with self.subTest(selection=selection):
                result = subprocess.run(base + list(selection), env=env, capture_output=True, text=True, timeout=60)
                self.assertNotEqual(0, result.returncode)
                self.assertIn("smoke requires save-check", result.stderr)
                self.assertNotIn("DRY-RUN", result.stdout)
        normal = subprocess.run(base + ["--size", "1000"], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, normal.returncode, normal.stderr)
        self.assertIn("DRY-RUN", normal.stdout)
        self.assertNotIn("[save-check] enabled", normal.stdout)

    def test_smoke_verify_requires_passing_save_check(self):
        args = SimpleNamespace(_smoke=True, save_check=False, play=False, no_world_qa=False)
        for status in (None, "FAIL", "UNVERIFIED", "PASS"):
            with self.subTest(status=status):
                report = modops._go_verify_record(args)
                ctx = SimpleNamespace(_go_report=report,
                                      _go_launch_budget=SimpleNamespace(launch_attempts=1, game_pids={1}, wer_clones=[]))
                world = {"status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"},
                         "profile_restored": True, "game_closed": True, "evidence": {},
                         "ime": {"status": "IME_CLOSED"}}
                if status is not None:
                    world["save_check"] = {"status": status, "reason": "test"}
                with patch("modops_worldqa.world_qa", return_value=world) as qa, \
                     patch("modops_worldqa.advisor_wanted", return_value=False), \
                     patch("modops_worldqa.advisor_line", return_value=None), \
                     patch.object(modops, "prune") as prune:
                    result = modops.run_one_game_stage(ctx, args, [])
                self.assertTrue(qa.call_args.kwargs["save_check"])
                self.assertEqual(0 if status == "PASS" else 1, result)
                self.assertEqual("VERIFY_PASS" if status == "PASS" else "VERIFY_UNVERIFIED", report["result"])
                self.assertEqual(status == "PASS", prune.called)


if __name__ == "__main__":
    unittest.main()
