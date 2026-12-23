"""Clean machine: a toolkit copy with only the example settings plans inside its own tree."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import fixture  # noqa: F401  a quiet PC
from fixture import CHILD_LIMIT

REPO = Path(__file__).resolve().parents[1]

def listing(folder):
    """Names directly under folder; None when it does not exist. No times: the owner's launcher rewrites its own files there meanwhile."""
    try:
        with fixture.real_host(): return sorted(os.listdir(folder))
    except FileNotFoundError:
        return None

class CleanProfilePlan(unittest.TestCase):
    def test_example_settings_plan_writes_only_inside_the_tree(self):
        with tempfile.TemporaryDirectory(prefix="dbw-clean-") as temp:
            tree = Path(temp) / "DBW"
            ignore = shutil.ignore_patterns("__pycache__", "local-settings.json")
            shutil.copytree(REPO / "tools", tree / "tools", ignore=ignore)
            shutil.copytree(REPO / "config", tree / "config", ignore=ignore)
            shutil.copyfile(tree / "config" / "local-settings.example.json",
                            tree / "config" / "local-settings.json")
            home = {name: tree / "user" / name for name in ("home", "local", "roaming", "temp")}
            for folder in home.values():
                folder.mkdir(parents=True)
            env = {key: value for key, value in os.environ.items() if not key.startswith("MODOPS_")}
            env.update(USERPROFILE=str(home["home"]), HOME=str(home["home"]),
                       LOCALAPPDATA=str(home["local"]), APPDATA=str(home["roaming"]),
                       TEMP=str(home["temp"]), TMP=str(home["temp"]), PYTHONDONTWRITEBYTECODE="1", MODOPS_HOST_LOCK=str(tree / "host.lock"))  # never waits for the owner's running job
            drive_root = Path(Path(temp).resolve().drive + "\\") if os.name == "nt" else Path("/")
            # Owner-path defaults this machine must not touch; DBW-Cache is the only derived
            # default outside the tree (<drive of MO2>\DBW-Cache) and must stay unwritten by plan.
            watched = [REPO, REPO / "config", REPO / "MO2", drive_root / "DBW-Cache"]
            if fixture.OWNER_LOCAL:
                watched.append(Path(fixture.OWNER_LOCAL) / "DragonBreak")
            before = {str(path): listing(path) for path in watched}
            probe = ("import json, sys, argparse; sys.path.insert(0, 'tools'); import modops, modops_lean; "
                     "a = argparse.Namespace(**{k: None for k in ('mo2', 'game_root', 'ini_dir', "
                     "'downloads', 'download_cache', 'backup_dir', 'tools_dir')}, profile='ModOps-Main'); "
                     "c = modops.Context(a); print(json.dumps({k: str(v) for k, v in dict(mo2=c.mo2, "
                     "ini=c.ini, backup=c.backup, tools=c.tools, downloads=c.downloads, "
                     "profile=c.profile_dir, runner=modops_lean.default_runner(c)).items()}))")
            derived = subprocess.run([sys.executable, "-B", "-c", probe], cwd=str(tree), env=env,
                                     text=True, capture_output=True, timeout=CHILD_LIMIT)
            self.assertEqual(0, derived.returncode, derived.stderr)
            for key, value in json.loads(derived.stdout.splitlines()[-1]).items():
                with self.subTest(derived=key):
                    self.assertTrue(Path(value).resolve().is_relative_to(Path(temp).resolve()), value)
            result = subprocess.run(
                [sys.executable, "-B", str(tree / "tools" / "modops.py"), "plan",
                 "--profile", "ModOps-Main"],
                cwd=str(tree), env=env, text=True, encoding="utf-8", errors="replace",
                capture_output=True, timeout=300)
            self.assertEqual(0, result.returncode, result.stdout[-4000:] + result.stderr[-4000:])
            report = tree / "MO2" / "profiles" / "ModOps-Main" / "modops-plan.json"
            reported = [line.split("[plan] Report: ", 1)[1] for line in result.stdout.splitlines()
                        if line.startswith("[plan] Report: ")]
            self.assertEqual(1, len(reported), result.stdout[-2000:])
            self.assertEqual(os.path.normcase(os.path.realpath(report)),
                             os.path.normcase(os.path.realpath(reported[0])))
            self.assertEqual("modops.plan.v1", json.loads(report.read_text(encoding="utf-8"))["schema"])
            for path in watched:
                with self.subTest(outside=str(path)):
                    self.assertEqual(before[str(path)], listing(path))
