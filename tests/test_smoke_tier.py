"""Smoke selection uses the same safety gates as ordinary sizes."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from fixture import CHILD_LIMIT

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops, modops_requirements, modops_size

class SmokeTierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name) / "profile"
        self.ctx = SimpleNamespace(catalogue=ROOT / "config" / "modlist-catalog.json", profile_dir=self.profile,
                                   mo2=Path(self.tmp.name) / "mo2", rules={}, game=None, size=0, command="go")
        self.catalogue = modops.load_json(self.ctx.catalogue)

    def test_smoke_catalogue_budget_save_check_and_resize(self):
        rows = modops.read_catalogue(self.ctx)
        names = {r["name"] for r in rows}
        self.assertEqual(set(json.loads(modops_size.SMOKE_FILE.read_text(encoding="utf-8"))["entries"]), names)
        self.assertTrue({x["name"] for x in self.catalogue["stability_baseline"] if x["install_kind"] == "mod"} <= names)
        for r in rows:
            with self.subTest(name=r["name"]):
                self.assertTrue(set(r.get("requires", [])) <= names)
                if r["kind"] == "nexus":
                    self.assertTrue(isinstance(r.get("modid"), int) and isinstance(r.get("fileid"), int))
                elif r["kind"] == "github":
                    self.assertRegex(r.get("sha256", ""), r"^[0-9a-f]{64}$")
        tr_row = next(x for x in rows if x["name"] == "Morning Fogs SSE Chinese Translation 1.3.1")
        self.assertTrue("Morning Fogs SSE 1.3.1" in tr_row["requires"] and tr_row["plugins"])
        table = modops_size.tier_budget_table(self.catalogue, max_size=0)
        outside = next(x for x in self.catalogue["entries"] if x["name"] not in names)
        self.assertEqual((0, len(rows), None, "above selected size"), (table[0]["size"], table[0]["entries"], modops_requirements._eligible(rows[0], 0, self.ctx), modops_requirements._eligible(outside, 0, self.ctx)))
        modops._require_smoke_plan(self.ctx, rows)
        with self.assertRaises(modops.ModopsError):
            modops._require_smoke_plan(self.ctx, rows[:-1])
        with patch.object(modops, "plugin_budget", return_value={"full": 245, "light": 0}):
            self.assertTrue(modops_size.tier_budget_table(self.catalogue, max_size=0)[0]["over"])
        args = SimpleNamespace(save_check=False, no_save_check=False, play=False, no_world_qa=False, _smoke=True)
        self.assertTrue(modops._go_save_check_enabled(args, {}))
        args._smoke = False
        self.assertFalse(modops._go_save_check_enabled(args, {}))
        args.no_save_check, args._smoke = True, True
        with self.assertRaisesRegex(modops.ModopsError, "smoke requires save-check"):
            modops._go_save_check_enabled(args, {})
        args._smoke = False
        self.assertFalse(modops._go_save_check_enabled(args, {"save_check": True}))
        self.profile.mkdir()
        modops_size.commit_go_size(self.ctx, self.catalogue)
        self.assertEqual("smoke", json.loads((self.profile / "modops-size.json").read_text())["size"])
        self.ctx.size = None
        self.assertEqual(0, modops_size.selected_size(self.ctx, self.catalogue))
        self.ctx.size = 0
        modops.write_json(self.profile / "modops-size.json", {"schema": "modops.size.v1", "size": 1000})
        self.ctx._playthrough = {"plugins": set(), "key": ["Save1.ess", 1]}  # somebody plays
        out_p = next(p for e in self.catalogue["entries"] if e.get("enabled", True) and e.get("tier", 1000) <= 1000 and e["name"] not in names for p in e.get("plugins", []) if isinstance(p, str))
        with patch("modops_saverefs.newest_save_plugin_sets", return_value=({out_p.casefold()}, False)), contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(modops.ModopsError, "disable save plugins"):
            modops_size.describe_go_resize(self.ctx, self.catalogue, rows)
        (self.profile / "modops-size.json").unlink()
        with patch("modops_saverefs.newest_save_plugin_sets", return_value=({out_p.casefold()}, False)):
            self.assertEqual({"previous": 0, "new": 0, "enabled": [], "disabled": []}, modops_size.describe_go_resize(self.ctx, self.catalogue, rows))
        (self.profile / "modlist.txt").write_text("+SomeMod\n", encoding="utf-8")
        with patch("modops_saverefs.newest_save_plugin_sets", return_value=({out_p.casefold()}, False)), contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(modops.ModopsError, "disable save plugins"):
            modops_size.describe_go_resize(self.ctx, self.catalogue, rows)

    def test_1000_selection_cli_guards_and_verify_gate(self):
        self.ctx.size = 1000
        self.assertEqual((1000, 1000, 0, 1500, "smoke"), (len(modops.read_catalogue(self.ctx)), modops_size.selected_size(self.ctx, self.catalogue), modops_size.parse_size("smoke"), modops_size.parse_size("1500"), modops_size.sizes_json(self.catalogue, 0)["size"]))
        with self.assertRaises(ValueError):
            modops_size.parse_size("0")
        with patch.object(modops_size, "SMOKE_FILE", Path(self.tmp.name) / "missing.json"):
            self.assertEqual(1000, len(modops.read_catalogue(self.ctx)))
        base = [sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go", "--profile", "Smoke", "--mo2", self.tmp.name, "--size", "smoke", "--dry-run"]
        res = subprocess.run(base, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CHILD_LIMIT)
        self.assertTrue(res.returncode == 0 and "DRY-RUN: 14 enabled entries" in res.stdout and "[save-check] enabled by smoke" in res.stdout, res.stderr)
        ref = subprocess.run(base + ["--no-world-qa"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CHILD_LIMIT)
        self.assertTrue(ref.returncode != 0 and "smoke requires world QA" in ref.stdout + ref.stderr)
        profile = Path(self.tmp.name) / "profiles" / "Smoke"
        profile.mkdir(parents=True, exist_ok=True)
        modops.write_json(profile / "modops-size.json", {"schema": "modops.size.v1", "size": "smoke"})
        env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(Path(self.tmp.name) / "missing-settings.json"))
        base2 = [sys.executable, "-B", str(ROOT / "tools" / "modops.py"), "go", "--profile", "Smoke", "--mo2", self.tmp.name, "--dry-run", "--no-save-check"]
        for sel in (("--size", "smoke"), ()):
            with self.subTest(selection=sel):
                r = subprocess.run(base2 + list(sel), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CHILD_LIMIT)
                self.assertTrue(r.returncode != 0 and "smoke requires save-check" in r.stderr and "DRY-RUN" not in r.stdout)
        norm = subprocess.run(base2 + ["--size", "1000"], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CHILD_LIMIT)
        self.assertTrue(norm.returncode == 0 and "DRY-RUN" in norm.stdout and "[save-check] enabled" not in norm.stdout, norm.stderr)
        args = SimpleNamespace(_smoke=True, save_check=False, play=False, no_world_qa=False)
        for st in (None, "FAIL", "UNVERIFIED", "PASS"):
            with self.subTest(status=st):
                rep = modops._go_verify_record(args)
                ctx = SimpleNamespace(_go_report=rep, _go_launch_budget=SimpleNamespace(launch_attempts=1, game_pids={1}, wer_clones=[]))
                world = {"status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"}, "profile_restored": True, "game_closed": True, "evidence": {}, "ime": {"status": "IME_CLOSED"}}
                if st is not None:
                    world["save_check"] = {"status": st, "reason": "test"}
                with patch("modops_worldqa.world_qa", return_value=world) as qa, patch("modops_worldqa.advisor_wanted", return_value=False), \
                     patch("modops_worldqa.advisor_line", return_value=None), patch.object(modops, "prune") as prune:
                    code = modops.run_one_game_stage(ctx, args, [])
                self.assertEqual((True, 0 if st == "PASS" else 1, "VERIFY_PASS" if st == "PASS" else "VERIFY_UNVERIFIED", st == "PASS"),
                                 (qa.call_args.kwargs["save_check"], code, rep["result"], prune.called))
