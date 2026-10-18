"""S5a-0a: dedicated-instance identity, U1, formal-baseline refusal and shared helpers. Synthetic folders only.

Nothing here launches MO2 or the game, writes the real marker, or touches a real instance, formal save or baseline.
The tests that write a marker stand in for the launcher, in a throw-away folder.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import textwrap
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot as apt
import test_modops_autonomy_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]
ap = apt.ap


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DedicatedFixture(unittest.TestCase):
    """tmp/MO2-Autopilot (dedicated), tmp/MO2 (the 'real' instance, a prefix sibling), tmp/Game, tmp/baseline."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.real, self.game, self.saves = self.tmp / "MO2", self.tmp / "Game", self.tmp / "saves"
        for folder in (self.real / "mods", self.real / "profiles", self.game / "Data", self.saves):
            folder.mkdir(parents=True)
        (self.game / "skse64_loader.exe").write_bytes(b"skse")
        self.baseline = self.tmp / "baseline" / "FORMAL-SAVES.json"
        self.baseline.parent.mkdir()
        self.baseline.write_text(json.dumps({"roots": [str(self.saves)], "count": 0, "files": []}), encoding="utf-8")
        self.target = self.tmp / "MO2-Autopilot"
        for rel, data in {"ModOrganizer.exe": b"mo2", "uibase.dll": b"ui", "usvfs_x64.dll": b"vfs", "plugins/a.py": b"x = 1",
                          "plugins/__pycache__/a.pyc": b"cache", "dlls/d.dll": b"d", "platforms/q.dll": b"q", "portable.txt": b"",
                          "mods/.keep": None}.items():
            if data is None:
                continue
            path = self.target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.target / "mods").mkdir()
        (self.target / "profiles").mkdir()
        (self.target / "modops").mkdir()
        self.write_ini()
        self.toolkit = self.tmp / "toolkit"  # checkout mode: private evidence exists, so the baseline is FORMAL_BASELINE
        (self.toolkit / "private-evidence").mkdir(parents=True)
        for patch in (mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.target)),
                      mock.patch.object(modops, "DEDICATED_TOOLKIT_ROOT", self.toolkit),
                      mock.patch.object(modops, "DEFAULT_MO2", str(self.real)),
                      mock.patch.object(modops, "GAME_DATA", str(self.game / "Data")),
                      mock.patch.object(modops, "FORMAL_BASELINE", self.baseline)):
            patch.start()
            self.addCleanup(patch.stop)

    def write_ini(self, extra="", skse=True, settings="", general=""):
        game = str(self.game).replace("\\", "\\\\")
        exe = ""
        if skse:
            exe = ("\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=" + str(self.game / "skse64_loader.exe").replace("\\", "/")
                   + "\n1\\arguments=\n1\\workingDirectory=\n")
        text = f"[General]\ngamePath=@ByteArray({game}){general}\n" + (f"[Settings]\n{settings}\n" if settings else "") + exe + extra
        (self.target / "ModOrganizer.ini").write_text(text, encoding="utf-8", newline="\n")

    def check(self, **kw):
        return modops.dedicated_check(self.target, **kw)

    def mark(self):
        """Stand in for the launcher: write the marker from a fresh for-mark check."""
        result = self.check(for_mark=True)
        self.assertTrue(result["ok"], result["failure"])
        (self.target / "modops" / "dedicated-instance.json").write_text(json.dumps(result["marker"]), encoding="utf-8")
        return result["marker"]

    def pending(self, kind="file"):
        path = self.target / "modops" / "launch-restore-pending.json"
        if kind == "file":
            path.write_text("{}", encoding="utf-8")
        else:
            path.mkdir()
        return path

    def failure(self, result):
        self.assertFalse(result["ok"], result)
        return result["failure"]["row"], result["failure"]["code"]


class MarkingTests(DedicatedFixture):
    def test_first_marking_captures_without_comparing_and_returns_decimal_strings(self):
        result = self.check(for_mark=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual([r["row"] for r in result["rows"]],
                         ["U1", "P3", "P4", "P5", "P6", "P8", "P9", "P10", "P11", "P12", "P13", "P14", "P15", "P16", "P17"])
        self.assertTrue(all(r["result"] == "PASS" for r in result["rows"]))
        marker = result["marker"]
        self.assertEqual(set(marker), {"schema", "root", "root_id", "real_instance", "portable_sha256", "program"})
        self.assertEqual(marker["root"], str(self.target))
        self.assertEqual(marker["real_instance"], str(self.real))
        self.assertTrue(all(isinstance(v, str) and v.isdigit() for v in marker["root_id"]))
        st = os.lstat(self.target)
        self.assertEqual(marker["root_id"], [str(st.st_dev), str(st.st_ino)])
        self.assertEqual(marker["portable_sha256"], sha(b""))
        paths = [f["path"] for f in marker["program"]["files"]]
        self.assertEqual(paths, ["dlls/d.dll", "ModOrganizer.exe", "platforms/q.dll", "plugins/a.py", "uibase.dll", "usvfs_x64.dll"])
        self.assertNotIn("plugins/__pycache__/a.pyc", paths)
        self.assertEqual(marker["program"]["count"], 6)
        self.assertEqual(marker["program"]["bytes"], sum(f["bytes"] for f in marker["program"]["files"]))
        self.assertFalse((self.target / "modops" / "dedicated-instance.json").exists(), "the check never writes the marker")

    def test_duplicate_marking_is_refused_and_ordinary_check_needs_the_marker(self):
        row, code = self.failure(self.check())
        self.assertEqual((row, code), ("P8", "RUNTIME_DEDICATED_MARKER_INVALID"))
        self.mark()
        self.assertTrue(self.check()["ok"])
        self.assertEqual(self.failure(self.check(for_mark=True)), ("P8", "RUNTIME_DEDICATED_ALREADY_MARKED"))

    def test_ordinary_check_compares_both_observations_with_the_marker(self):
        marker = self.mark()
        (self.target / "portable.txt").write_bytes(b"changed")
        self.assertEqual(self.failure(self.check()), ("P9", "RUNTIME_PORTABLE_UNPROVEN"))
        (self.target / "portable.txt").write_bytes(b"")
        self.assertTrue(self.check()["ok"])
        (self.target / "uibase.dll").write_bytes(b"UI")  # one file: bound per file
        self.assertEqual(self.failure(self.check()), ("P10", "RUNTIME_PROGRAM_CHANGED"))
        (self.target / "uibase.dll").write_bytes(b"ui")
        (self.target / "platforms" / "extra.dll").write_bytes(b"x")  # one more file: bound in total
        self.assertEqual(self.failure(self.check()), ("P10", "RUNTIME_PROGRAM_CHANGED"))
        (self.target / "platforms" / "extra.dll").unlink()
        self.assertTrue(self.check()["ok"])
        self.assertEqual(self.mark_path_marker(), marker)

    def mark_path_marker(self):
        return json.loads((self.target / "modops" / "dedicated-instance.json").read_text(encoding="utf-8"))

    def test_marker_validation_is_strict(self):
        marker = self.mark()
        path = self.target / "modops" / "dedicated-instance.json"
        other = self.tmp / "elsewhere"
        other.mkdir()
        cases = {
            "schema": dict(marker, schema="modops.dedicated-instance.v0"),
            "extra key": dict(marker, extra=1),
            "root": dict(marker, root=str(other)),
            "root_id": dict(marker, root_id=["1", "2"]),
            "integer root_id": dict(marker, root_id=[int(marker["root_id"][0]), int(marker["root_id"][1])]),
            "real_instance": dict(marker, real_instance=str(other)),
            "portable": dict(marker, portable_sha256="0" * 64),
            "total": dict(marker, program=dict(marker["program"], sha256="0" * 64)),
            "count": dict(marker, program=dict(marker["program"], count=99)),
        }
        for name, doc in cases.items():
            with self.subTest(name):
                path.write_text(json.dumps(doc), encoding="utf-8")
                row, code = self.failure(self.check())
                self.assertEqual((row, code), ("P8" if name != "portable" else "P9", "RUNTIME_DEDICATED_MARKER_INVALID" if name != "portable" else "RUNTIME_PORTABLE_UNPROVEN"))
        program = marker["program"]
        types_ = {
            "float count": dict(marker, program=dict(program, count=float(program["count"]))),
            "float bytes": dict(marker, program=dict(program, bytes=float(program["bytes"]))),
            "bool count": dict(marker, program=dict(program, count=True)),
            "string bytes": dict(marker, program=dict(program, bytes=str(program["bytes"]))),
            "negative bytes": dict(marker, program=dict(program, bytes=-1)),
            "huge count": dict(marker, program=dict(program, count=modops.DEDICATED_MANIFEST_FILES + 1)),
            "float file bytes": dict(marker, program=dict(program, files=[dict(program["files"][0], bytes=float(program["files"][0]["bytes"]))]
                                                          + program["files"][1:])),
            "file bytes beyond the limit": dict(marker, program=dict(program, bytes=modops.DEDICATED_MANIFEST_BYTES + 1)),
        }
        one = [{"path": "ModOrganizer.exe", "bytes": 1, "sha256": "0" * 64}]  # True == 1: only an exact int type refuses these
        types_["bool count and bytes"] = dict(marker, program={"files": one, "count": True, "bytes": True,
                                                                "sha256": hashlib.sha256(modops._dedicated_canonical(one)).hexdigest()})
        for name, doc in types_.items():
            with self.subTest(name):
                path.write_text(json.dumps(doc), encoding="utf-8")
                self.assertEqual(self.failure(self.check()), ("P8", "RUNTIME_DEDICATED_MARKER_INVALID"))
        good = json.dumps(marker)
        raw_cases = {
            "duplicate key": good.replace('"schema"', '"schema": "x", "schema"', 1),
            "NaN": good.replace('"count": %d' % program["count"], '"count": NaN', 1),
            "Infinity": good.replace('"count": %d' % program["count"], '"count": Infinity', 1),
            "float form": good.replace('"count": %d' % program["count"], '"count": %d.0' % program["count"], 1),
            "exponent form": good.replace('"count": %d' % program["count"], '"count": %de0' % program["count"], 1),
        }
        for name, text in raw_cases.items():
            with self.subTest(name):
                self.assertNotEqual(text, good)
                path.write_text(text, encoding="utf-8")
                self.assertEqual(self.failure(self.check()), ("P8", "RUNTIME_DEDICATED_MARKER_INVALID"))
        path.write_bytes(b"{not json")
        self.assertEqual(self.failure(self.check()), ("P8", "RUNTIME_DEDICATED_MARKER_INVALID"))
        path.write_text(json.dumps(marker), encoding="utf-8")
        self.assertTrue(self.check()["ok"])
        path.unlink()
        path.mkdir()  # not a plain file
        self.assertEqual(self.failure(self.check()), ("P8", "RUNTIME_DEDICATED_MARKER_INVALID"))


class RowTests(DedicatedFixture):
    def test_each_row_refuses_with_its_own_code(self):
        self.mark()
        saved = (self.target / "ModOrganizer.ini").read_bytes()

        def settings(name, value):
            return mock.patch.object(modops, name, value)
        cases = [
            ("P3", "RUNTIME_DEDICATED_NOT_CONFIGURED", lambda: settings("AUTOPILOT_MO2_ROOT", modops.MissingSetting("E", "k"))),
            ("P4", "RUNTIME_TARGET_NOT_DEDICATED", lambda: settings("AUTOPILOT_MO2_ROOT", str(self.tmp / "MO2-Autopilot2"))),
            ("P5", "RUNTIME_SETTING_MISSING", lambda: settings("GAME_DATA", modops.MissingSetting("E", "k"))),
            ("P5", "RUNTIME_SETTING_MISSING", lambda: settings("DEFAULT_MO2", modops.MissingSetting("E", "k"))),
            ("P6", "RUNTIME_TARGET_IS_REAL_INSTANCE", lambda: settings("DEFAULT_MO2", str(self.target.parent))),
            ("P6", "RUNTIME_TARGET_IS_REAL_INSTANCE", lambda: settings("DEFAULT_MO2", str(self.target))),
            ("P6", "RUNTIME_TARGET_IS_REAL_INSTANCE", lambda: settings("DEFAULT_MO2", str(self.target / "mods"))),
            ("P11", "RUNTIME_TARGET_HOLDS_FORMAL_SAVES", lambda: self.rewrite_baseline([str(self.target / "mods")])),
            ("P11", "RUNTIME_TARGET_HOLDS_FORMAL_SAVES", lambda: self.rewrite_baseline([str(self.tmp)])),
            ("P11", "RUNTIME_FORMAL_BASELINE_MISSING", lambda: settings("FORMAL_BASELINE", self.tmp / "absent.json")),
            ("P12", "RUNTIME_TARGET_HAS_OWNER_PROFILE", lambda: self.make_dir("profiles", modops.load_rules()["qa_profile"].upper())),
            ("P13", "RUNTIME_MO2_PATHS_CUSTOM", lambda: self.ini_with(settings="download_directory=D:/x")),
            ("P13", "RUNTIME_MO2_PATHS_CUSTOM", lambda: self.ini_with(settings="profile_directory=%BASE_DIR%/p")),
            ("P13", "RUNTIME_MO2_PATHS_CUSTOM", lambda: self.ini_with(settings="use_steam_to_start=true")),
            ("P13", "RUNTIME_MO2_PATHS_CUSTOM", lambda: self.ini_with(general="\nnote=%BASE_DIR%")),
            ("P14", "RUNTIME_GAME_DATA_MISMATCH", lambda: settings("GAME_DATA", str(self.tmp / "Other" / "Data"))),
            ("P15", "RUNTIME_SKSE_EXECUTABLE_INVALID", lambda: self.ini_with(skse=False)),
            ("P16", "RUNTIME_DEDICATED_INSTANCE_IMPURE", lambda: self.make_dir("mods", "Stray Mod")),
            ("P16", "RUNTIME_DEDICATED_INSTANCE_IMPURE", lambda: self.make_dir("profiles", "Mine", "saves")),
            ("P17", "RUNTIME_INSTANCE_NOT_CLEAN", lambda: self.make_dir("overwrite", "x")),
            ("P17", "RUNTIME_INSTANCE_NOT_CLEAN", lambda: self.make_dir("webcache", "x")),
            ("P17", "RUNTIME_INSTANCE_NOT_CLEAN", lambda: self.make_dir("crashDumps", "x")),
            ("P17", "RUNTIME_INSTANCE_NOT_CLEAN", lambda: self.many_logs(65)),
            ("U1", "AUTOPILOT_LAUNCH_RESTORE_PENDING", lambda: self.pending()),
        ]
        for row, code, change in cases:
            with self.subTest(row=row, code=code, change=change.__code__.co_firstlineno):
                (self.target / "ModOrganizer.ini").write_bytes(saved)
                for sub in ("mods", "profiles", "overwrite", "webcache", "crashDumps", "logs"):
                    shutil.rmtree(self.target / sub, ignore_errors=True)
                    if sub in ("mods", "profiles"):
                        (self.target / sub).mkdir()
                pend = self.target / "modops" / "launch-restore-pending.json"
                if pend.exists():
                    pend.unlink()
                self.baseline.write_text(json.dumps({"roots": [str(self.saves)]}), encoding="utf-8")
                ctx = change()
                if hasattr(ctx, "__enter__") and not isinstance(ctx, Path):
                    with ctx:
                        self.assertEqual(self.failure(self.check()), (row, code))
                else:
                    self.assertEqual(self.failure(self.check()), (row, code))
        (self.target / "ModOrganizer.ini").write_bytes(saved)
        for sub in ("overwrite", "webcache", "crashDumps", "logs"):
            shutil.rmtree(self.target / sub, ignore_errors=True)
        for p in (self.target / "mods", self.target / "profiles"):
            shutil.rmtree(p, ignore_errors=True)
            p.mkdir()
        (self.target / "modops" / "launch-restore-pending.json").unlink(missing_ok=True)
        self.baseline.write_text(json.dumps({"roots": [str(self.saves)]}), encoding="utf-8")
        self.assertTrue(self.check()["ok"], self.check()["failure"])

    def rewrite_baseline(self, roots):
        self.baseline.write_text(json.dumps({"roots": roots}), encoding="utf-8")

    def make_dir(self, *parts):
        path = self.target.joinpath(*parts)
        path.mkdir(parents=True)
        if parts[0] in ("overwrite", "webcache", "crashDumps"):
            (path / "f").write_bytes(b"x")

    def many_logs(self, n):
        (self.target / "logs").mkdir()
        for i in range(n):
            (self.target / "logs" / f"{i}.log").write_bytes(b"x")

    def ini_with(self, **kw):
        self.write_ini(**kw)

    def test_first_failure_wins_and_later_rows_are_not_evaluated(self):
        self.mark()
        (self.target / "portable.txt").write_bytes(b"x")
        (self.target / "overwrite").mkdir()
        (self.target / "overwrite" / "f").write_bytes(b"x")
        result = self.check()
        self.assertEqual([r["result"] for r in result["rows"]][:7], ["PASS"] * 6 + ["FAIL"])
        self.assertEqual({r["result"] for r in result["rows"][7:]}, {"NOT_EVALUATED"})

    def test_program_manifest_refuses_a_missing_executable_and_oversize(self):
        with mock.patch.object(modops, "DEDICATED_MANIFEST_FILES", 3):
            self.assertEqual(self.failure(self.check(for_mark=True))[0], "P10")
        with mock.patch.object(modops, "DEDICATED_MANIFEST_BYTES", 3):
            self.assertEqual(self.failure(self.check(for_mark=True))[0], "P10")
        (self.target / "ModOrganizer.exe").unlink()
        self.assertEqual(self.failure(self.check(for_mark=True))[0], "P10")

    def test_skse_executable_must_be_exactly_the_game_loader(self):
        self.mark()
        for text in ("1\\title=SKSE\n1\\binary=" + str(self.tmp / "evil.exe").replace("\\", "/") + "\n1\\arguments=\n1\\workingDirectory=\n",
                     "1\\title=SKSE\n1\\binary=" + str(self.game / "skse64_loader.exe").replace("\\", "/") + "\n1\\arguments=-x\n1\\workingDirectory=\n",
                     "1\\title=SKSE\n1\\binary=" + str(self.game / "skse64_loader.exe").replace("\\", "/") + "\n1\\arguments=\n1\\workingDirectory=" + str(self.tmp).replace("\\", "/") + "\n",
                     "1\\title=skse\n1\\binary=" + str(self.game / "skse64_loader.exe").replace("\\", "/") + "\n1\\arguments=\n1\\workingDirectory=\n"):
            with self.subTest(text=text[:30]):
                game = str(self.game).replace("\\", "\\\\")
                (self.target / "ModOrganizer.ini").write_text(f"[General]\ngamePath=@ByteArray({game})\n[customExecutables]\nsize=1\n" + text, encoding="utf-8")
                self.assertEqual(self.failure(self.check()), ("P15", "RUNTIME_SKSE_EXECUTABLE_INVALID"))


class ContainmentTests(DedicatedFixture):
    def test_prefix_sharing_siblings_do_not_contain_each_other(self):
        for a, b in (("MO2", "MO2-Autopilot"), ("MO2-Autopilot", "MO2-Autopilot2")):
            (self.tmp / a).mkdir(exist_ok=True)
            (self.tmp / b).mkdir(exist_ok=True)
            self.assertFalse(modops.dedicated_overlap(self.tmp / a, self.tmp / b), (a, b))
            self.assertFalse(modops.dedicated_overlap(self.tmp / b, self.tmp / a), (a, b))
        self.assertTrue(modops.dedicated_overlap(self.tmp / "MO2", self.tmp / "MO2" / "mods"))
        self.assertTrue(modops.dedicated_overlap(self.tmp / "MO2" / "mods", self.tmp / "MO2"))
        self.assertTrue(modops.dedicated_overlap(str(self.tmp / "MO2").upper(), self.tmp / "mo2"))
        self.assertTrue(modops.dedicated_overlap(self.tmp / "MO2" / ".." / "MO2", self.tmp / "MO2"))

    def test_sibling_real_instance_with_a_shared_prefix_passes_p6_and_p4_is_exact(self):
        self.assertTrue(self.check(for_mark=True)["ok"])
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.tmp / "MO2")):
            self.assertEqual(self.failure(self.check())[0], "P4")


class FormalBaselineTests(DedicatedFixture):
    def args(self, mo2, out=None):
        return types.SimpleNamespace(out=str(out or self.tmp / "out" / "b.json"), qa_profile="QA", mo2=str(mo2), games=str(self.tmp / "games"), rules=None)

    def test_dedicated_instance_marker_and_pending_refuse_the_baseline(self):
        (self.real / "profiles" / "QA").mkdir()
        (self.tmp / "games").mkdir()
        quiet(modops.cmd_formal_baseline, self.args(self.real))  # unrelated instance: unchanged behaviour
        self.assertTrue((self.tmp / "out" / "b.json").exists())
        (self.tmp / "out" / "b.json").unlink()
        for mo2 in (self.target, self.target / "mods", self.target.parent):
            with self.subTest(mo2=str(mo2)), self.assertRaises(modops.ModopsError) as caught:
                quiet(modops.cmd_formal_baseline, self.args(mo2))
            self.assertEqual(caught.exception.code, "FORMAL_BASELINE_DEDICATED_INSTANCE")
        other = self.tmp / "Other"
        (other / "modops").mkdir(parents=True)
        (other / "modops" / "dedicated-instance.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(modops.ModopsError) as caught:
            quiet(modops.cmd_formal_baseline, self.args(other))
        self.assertEqual(caught.exception.code, "FORMAL_BASELINE_DEDICATED_INSTANCE")
        (other / "modops" / "dedicated-instance.json").unlink()
        (other / "modops" / "launch-restore-pending.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(modops.ModopsError) as caught:
            quiet(modops.cmd_formal_baseline, self.args(other))
        self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")
        self.assertFalse((self.tmp / "out" / "b.json").exists())

    def test_prefix_sibling_of_the_dedicated_instance_is_not_refused(self):
        sibling = self.tmp / "MO2-Autopilot2"
        (sibling / "profiles" / "QA").mkdir(parents=True)
        (self.tmp / "games").mkdir()
        quiet(modops.cmd_formal_baseline, self.args(sibling))
        self.assertTrue((self.tmp / "out" / "b.json").exists())


class PendingMarkerTests(DedicatedFixture):
    def test_u1_in_both_check_modes_for_every_entry_kind(self):
        self.mark()
        for kind in ("file", "dir"):
            with self.subTest(kind=kind):
                path = self.pending(kind)
                for for_mark in (False, True):
                    self.assertEqual(self.failure(self.check(for_mark=for_mark)), ("U1", "AUTOPILOT_LAUNCH_RESTORE_PENDING"))
                with self.assertRaises(modops.ModopsError) as caught:
                    quiet(modops.cmd_dedicated_instance, types.SimpleNamespace(action="check", target=str(self.target), for_mark=False, json=None, out=None))
                self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")
                shutil.rmtree(path) if kind == "dir" else path.unlink()
        self.assertTrue(self.check()["ok"])

    def test_unreadable_entry_counts_as_pending(self):
        with mock.patch.object(modops.os, "lstat", side_effect=PermissionError("denied")):
            self.assertTrue(modops.launch_restore_pending(self.target))
        self.assertFalse(modops.launch_restore_pending(self.target))
        self.assertFalse(modops.launch_restore_pending(self.tmp / "no-such-folder"))

    def test_install_lease_refuses_while_pending_and_is_unchanged_without(self):
        mo2 = apt.make_mo2(self.tmp / "ni")
        ctx = types.SimpleNamespace(mo2=mo2, root=mo2 / "modops" / "new-installs" / "0123456789ab", install_id="0123456789ab")
        (mo2 / "modops").mkdir()
        (mo2 / "modops" / "launch-restore-pending.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ni_lock(ctx)
        self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")
        self.assertFalse((mo2 / "modops" / "new-installs").exists(), "nothing was changed")
        (mo2 / "modops" / "launch-restore-pending.json").unlink()
        lock = modops.ni_lock(ctx)
        self.assertTrue(lock.is_file())
        modops.ni_unlock(ctx, lock)

    CHILD = textwrap.dedent("""
        import os, sys
        from pathlib import Path
        real = os.path.normcase(os.path.abspath(sys.argv[1]))

        def hook(event, args):
            if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
                if os.path.normcase(os.path.abspath(os.fsdecode(args[0]))) == real:
                    sys.stderr.write("REAL-FORMAL-BASELINE-OPENED")
                    os._exit(97)
        sys.addaudithook(hook)
        sys.path.insert(0, sys.argv[2])
        import modops
        modops.FORMAL_BASELINE = Path(sys.argv[3])
        modops.DEDICATED_TOOLKIT_ROOT = Path(sys.argv[4])
        sys.argv = ["modops.py"] + sys.argv[5:]
        modops.main()
    """)

    def test_cli_check_runs_against_a_sandbox_and_never_opens_the_real_baseline(self):
        env = dict(os.environ, MODOPS_AUTOPILOT_MO2_ROOT=str(self.target), MODOPS_MO2_ROOT=str(self.real), MODOPS_GAME_DATA=str(self.game / "Data"),
                   MODOPS_NO_MODEL_CONFIG="1", MODOPS_LOCAL_SETTINGS=str(self.tmp / "none.json"))
        real_baseline = ROOT / "private-evidence/project-final/runtime-preflight/FORMAL-SAVES.json"
        out = self.tmp / "evidence" / "check.json"
        run = subprocess.run([sys.executable, "-B", "-c", self.CHILD, str(real_baseline), str(ROOT / "tools"), str(self.baseline), str(self.toolkit),
                              "dedicated-instance", "check", "--target", str(self.target), "--for-mark", "--json", str(out)],
                             capture_output=True, text=True, env=env, timeout=120)
        self.assertNotIn("REAL-FORMAL-BASELINE-OPENED", run.stderr)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(doc["ok"], doc)  # the complete successful result, P11 included
        self.assertTrue(all(r["result"] == "PASS" for r in doc["rows"]))
        self.assertFalse((self.target / "modops" / "dedicated-instance.json").exists())

    def test_the_guard_really_stops_a_child_that_opens_the_real_baseline(self):
        probe = ROOT / "tests" / "mo2fixture.py"  # any existing file stands in for "the real baseline" to prove the hook fires
        done = subprocess.run([sys.executable, "-B", "-c", textwrap.dedent("""
            import os, sys
            real = os.path.normcase(os.path.abspath(sys.argv[1]))
            sys.addaudithook(lambda event, args: (event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike))
                                                  and os.path.normcase(os.path.abspath(os.fsdecode(args[0]))) == real and os._exit(97)))
            open(sys.argv[1], "rb").read(1)
        """), str(probe)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 97)


class ProgramScopeTests(DedicatedFixture):
    """P10: only __pycache__ under plugins/** is left out; dlls/ and platforms/ are complete."""

    def changed(self, rel, data=b"x"):
        path = self.target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_cache_exclusion_is_limited_to_the_plugins_tree(self):
        self.mark()
        self.changed("plugins/__pycache__/b.pyc")  # excluded: under plugins/**
        self.changed("plugins/deep/__pycache__/c.pyc")
        self.assertTrue(self.check()["ok"])
        self.assertNotIn("plugins/deep/__pycache__/c.pyc", [f["path"] for f in modops.dedicated_program_manifest(self.target)["files"]])
        for rel in ("dlls/__pycache__/x.dll", "platforms/__pycache__/x.dll", "dlls/sub/__pycache__/y.dll"):
            with self.subTest(add=rel):
                path = self.changed(rel)
                self.assertEqual(self.failure(self.check()), ("P10", "RUNTIME_PROGRAM_CHANGED"))
                self.assertIn(rel, [f["path"] for f in modops.dedicated_program_manifest(self.target)["files"]])
                path.unlink()
                self.assertTrue(self.check()["ok"])

    def test_modification_addition_and_removal_beneath_dlls_and_platforms_change_the_manifest(self):
        for rel in ("dlls/__pycache__/x.dll", "platforms/__pycache__/x.dll"):
            self.changed(rel, b"one")
        self.mark()
        self.assertTrue(self.check()["ok"])
        for rel in ("dlls/__pycache__/x.dll", "platforms/__pycache__/x.dll", "dlls/d.dll", "platforms/q.dll"):
            with self.subTest(modify=rel):
                path = self.target / rel
                original = path.read_bytes()
                path.write_bytes(original + b"!")
                self.assertEqual(self.failure(self.check()), ("P10", "RUNTIME_PROGRAM_CHANGED"))
                path.write_bytes(original)
                self.assertTrue(self.check()["ok"])
            with self.subTest(remove=rel):
                path = self.target / rel
                original = path.read_bytes()
                path.unlink()
                self.assertEqual(self.failure(self.check()), ("P10", "RUNTIME_PROGRAM_CHANGED"))
                path.write_bytes(original)
                self.assertTrue(self.check()["ok"])


class ManifestLimitTests(DedicatedFixture):
    class Endless:
        """A scandir that never ends: it proves the limit stops the enumeration, not a later check of a finished list."""
        def __init__(self, limit=100000):
            self.n, self.limit = 0, limit

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __iter__(self):
            return self

        def __next__(self):
            self.n += 1
            if self.n > self.limit:
                raise AssertionError("the enumeration was not bounded")
            return types.SimpleNamespace(name=f"e{self.n}", stat=lambda follow_symlinks=False: os.lstat(ROOT))

    def test_entry_limit_stops_an_endless_listing_during_enumeration(self):
        endless = self.Endless()
        with mock.patch.object(modops, "DEDICATED_MANIFEST_ENTRIES", 50), mock.patch.object(modops.os, "scandir", return_value=endless):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_program_manifest(self.target)
        self.assertEqual(caught.exception.code, "DEDICATED_PROGRAM_UNBOUNDED")
        self.assertEqual(endless.n, 51)

    def test_tree_entry_limit_stops_an_endless_listing_during_enumeration(self):
        endless, real = self.Endless(), modops.os.scandir
        norm = lambda path: modops.os.path.normcase(str(path)).replace(chr(92) * 2 + "?" + chr(92), "")  # H2b: only the target's own listing is endless; the root-down ancestry walks list the real folders

        def scandir(path, *args, **kwargs):
            return endless if norm(path) == norm(self.target) else real(path, *args, **kwargs)
        with mock.patch.object(modops, "DEDICATED_TREE_ENTRIES", 50), mock.patch.object(modops.os, "scandir", scandir):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_tree(self.target, self.tmp / "evidence" / "t.json")
        self.assertEqual(caught.exception.code, "DEDICATED_TREE_LIMIT")
        self.assertEqual(endless.n, 51)

    def test_expired_clock_refuses_listing_and_hashing(self):
        with mock.patch.object(modops, "DEDICATED_MANIFEST_SECONDS", -1):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_program_manifest(self.target)
        self.assertEqual(caught.exception.code, "DEDICATED_PROGRAM_UNBOUNDED")
        with mock.patch.object(modops, "DEDICATED_TREE_SECONDS", -1):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_tree(self.target, self.tmp / "evidence" / "t.json")
        self.assertEqual(caught.exception.code, "DEDICATED_TREE_LIMIT")

    def test_the_hashing_deadline_covers_an_empty_file_and_the_final_return(self):
        empty, one = self.tmp / "empty.bin", self.tmp / "one.bin"
        empty.write_bytes(b"")
        one.write_bytes(b"x")

        def refuse(why):
            raise AssertionError(why)
        for path, size, ticks, expected in ((empty, 0, [0.0, 5.0], "time"),         # after the (only, empty) read
                                            (empty, 0, [0.0, 0.0, 5.0], "time"),    # at the final return
                                            (one, 1, [0.0, 0.0, 0.0, 5.0], "time"),  # after the last chunk and EOF, at the final return
                                            (empty, 0, [5.0], "time")):              # before the open
            with self.subTest(path=path.name, ticks=ticks):
                clock = iter(ticks)
                with mock.patch.object(modops.time, "monotonic", side_effect=lambda: next(clock)):
                    with self.assertRaises(AssertionError) as caught:
                        modops._dedicated_hash(path, size, 10, 1.0, refuse)
                self.assertIn(expected, str(caught.exception))
        self.assertEqual(modops._dedicated_hash(empty, 0, 10, time.monotonic() + 60, refuse), sha(b""))

    def test_a_growing_file_is_refused_while_it_is_hashed(self):
        class Growing:
            n = 0

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, size):
                Growing.n += 1
                return b"x" * 10 if Growing.n < 1000 else b""
        with mock.patch.object(modops, "open", side_effect=lambda *a, **k: Growing(), create=True):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_program_manifest(self.target)
            self.assertEqual(caught.exception.code, "DEDICATED_PROGRAM_UNBOUNDED")
            self.assertLess(Growing.n, 5, "stopped at the first chunk beyond the size, not at the end of the stream")
            Growing.n = 0
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_tree(self.target, self.tmp / "evidence" / "t.json")
            self.assertEqual(caught.exception.code, "DEDICATED_TREE_LIMIT")

    def test_a_file_that_grows_after_its_last_chunk_is_refused(self):
        real_open = open

        def tamper(path, mode="r", *a, **k):
            fh = real_open(path, mode, *a, **k)

            class Wrapper:
                def __enter__(self):
                    fh.__enter__()
                    return self

                def __exit__(self, *exc):
                    return fh.__exit__(*exc)

                def read(self, size):
                    data = fh.read(size)
                    if not data:
                        with real_open(path, "ab") as more:
                            more.write(b"late")
                    return data
            return Wrapper()
        with mock.patch.object(modops, "open", side_effect=tamper, create=True):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_program_manifest(self.target)
        self.assertEqual(caught.exception.code, "DEDICATED_PROGRAM_UNBOUNDED")

    # ---- deadlines: the clock is checked around every enumeration, during per-entry metadata and before each return

    class Clock:
        def __init__(self):
            self.expired = False

        def __call__(self):
            return 1e9 if self.expired else 0.0

    def expiring(self, clock, exit_of=None, stat_of=None):
        """os.scandir whose folder named `exit_of` expires the clock when its enumeration ends, and whose entry `stat_of` expires it after stat."""
        real = os.scandir

        class Proxy:
            def __init__(self, entry):
                self.entry, self.name = entry, entry.name

            def stat(self, follow_symlinks=True):
                result = self.entry.stat(follow_symlinks=follow_symlinks)
                if self.name == stat_of:
                    clock.expired = True
                return result

        def wrapped(path):
            context = real(path)
            folder = os.path.basename(str(path).rstrip("\\/"))

            class Wrapper:
                def __enter__(self):
                    self.it = context.__enter__()
                    return self

                def __iter__(self):
                    return (Proxy(e) for e in self.it)

                def __exit__(self, *exc):
                    result = context.__exit__(*exc)
                    if folder == exit_of:
                        clock.expired = True
                    return result
            return Wrapper()
        return mock.patch.object(modops.os, "scandir", side_effect=wrapped)

    def expect_limit(self, call, code):
        with self.assertRaises(modops.ModopsError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)

    def deadline_fixture(self):
        (self.target / "dlls" / "zz-empty").mkdir()
        (self.target / "webcache").mkdir()
        (self.target / "webcache" / "a.bin").write_bytes(b"a")
        (self.target / "webcache" / "z-last.bin").write_bytes(b"z")

    def test_manifest_and_tree_check_the_clock_around_enumeration_metadata_and_return(self):
        self.deadline_fixture()
        out = self.tmp / "evidence" / "t.json"
        manifest = lambda: modops.dedicated_program_manifest(self.target)
        tree = lambda: modops.dedicated_tree(self.target, out)
        for name, call, code in (("manifest", manifest, "DEDICATED_PROGRAM_UNBOUNDED"), ("tree", tree, "DEDICATED_TREE_LIMIT")):
            clock = self.Clock()
            with mock.patch.object(modops.time, "monotonic", side_effect=clock):
                call()  # control: a live clock changes nothing
            cases = (("final empty directory", dict(exit_of="zz-empty")), ("the listing of the target ends", dict(exit_of=self.target.name)),
                     ("stat of a program file", dict(stat_of="d.dll")), ("stat of a top-level entry", dict(stat_of="webcache")))
            for label, kw in cases:
                with self.subTest(name=name, case=label):
                    clock = self.Clock()
                    with mock.patch.object(modops.time, "monotonic", side_effect=clock), self.expiring(clock, **kw):
                        self.expect_limit(call, code)
        # the stat of a webcache file (never hashed). Not the final step here: the walk pops webcache first (LIFO) and still lists the other
        # folders afterwards, whose own enumeration checks notice; test_tree_clock_expiring_during_the_stat_of_the_last_webcache_file_is_final
        # pins the metadata and return checks on a target where webcache really is last (F-0a-1)
        clock = self.Clock()
        with mock.patch.object(modops.time, "monotonic", side_effect=clock), self.expiring(clock, stat_of="z-last.bin"):
            self.expect_limit(tree, "DEDICATED_TREE_LIMIT")
        self.assertFalse(out.exists(), "nothing was published")

    def test_tree_clock_expiring_during_the_stat_of_the_last_webcache_file_is_final(self):
        """F-0a-1: a target whose only entry is webcache/, so it is the last folder the walk lists. Its files are never hashed and no
        folder is listed afterwards, so the only checks left after the last stat are the per-entry metadata check and the one before the
        return; with the clock checked only while entries are counted, the expiry would go unnoticed and a result would be built."""
        shutil.rmtree(self.target)
        (self.target / "webcache").mkdir(parents=True)
        (self.target / "webcache" / "a.bin").write_bytes(b"a")
        (self.target / "webcache" / "z-last.bin").write_bytes(b"z")
        out = self.tmp / "evidence" / "t.json"
        clock = self.Clock()
        with mock.patch.object(modops.time, "monotonic", side_effect=clock):
            doc = modops.dedicated_tree(self.target, out)  # control: a live clock changes nothing
        self.assertEqual([e["path"] for e in doc["entries"]], ["webcache", "webcache/a.bin", "webcache/z-last.bin"])
        self.assertEqual(doc["hashed_bytes"], 0)
        clock = self.Clock()
        with mock.patch.object(modops.time, "monotonic", side_effect=clock), self.expiring(clock, stat_of="z-last.bin"):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_tree(self.target, out)
        self.assertEqual(caught.exception.code, "DEDICATED_TREE_LIMIT")
        self.assertIn("time limit", str(caught.exception))
        self.assertFalse(out.exists(), "nothing was published")

    def test_manifest_and_tree_check_the_clock_immediately_before_returning(self):
        self.deadline_fixture()
        clock = self.Clock()
        real = modops._dedicated_canonical

        def canonical(value):
            clock.expired = True
            return real(value)
        with mock.patch.object(modops.time, "monotonic", side_effect=clock), mock.patch.object(modops, "_dedicated_canonical", side_effect=canonical):
            self.expect_limit(lambda: modops.dedicated_program_manifest(self.target), "DEDICATED_PROGRAM_UNBOUNDED")
        clock = self.Clock()
        real_len = len

        def measuring(value):  # the one len() of a list of tree rows is the result being built
            if isinstance(value, list) and value and isinstance(value[0], dict) and "kind" in value[0]:
                clock.expired = True
            return real_len(value)
        with mock.patch.object(modops.time, "monotonic", side_effect=clock), mock.patch.object(modops, "len", side_effect=measuring, create=True):
            self.expect_limit(lambda: modops.dedicated_tree(self.target, self.tmp / "evidence" / "t2.json"), "DEDICATED_TREE_LIMIT")

    def test_tree_byte_limit_is_enforced_before_and_during_hashing(self):
        with mock.patch.object(modops, "DEDICATED_TREE_HASH_BYTES", 3), self.assertRaises(modops.ModopsError) as caught:
            modops.dedicated_tree(self.target, self.tmp / "evidence" / "t.json")
        self.assertEqual(caught.exception.code, "DEDICATED_TREE_LIMIT")
        self.assertFalse((self.tmp / "evidence").exists(), "nothing was written")


class ReceiptProofTests(unittest.TestCase):
    """P16 against a genuine synthetic installer receipt (built by the installer through the existing pipeline fixtures)."""

    def setUp(self):
        self.inst = pipe.InstallAuditTests("test_pipeline_through_install_and_audit_including_required_only")
        self.inst.setUp()
        self.addCleanup(self.inst.doCleanups)
        with contextlib.redirect_stdout(io.StringIO()):
            self.inst.prepare()
            self.receipt = self.inst.install()
        self.mo2 = self.inst.mo2.resolve()
        self.path = self.inst.receipt_path
        self.original = self.path.read_bytes()
        self.iid = self.receipt["install_id"]
        self.folders = [self.mo2 / "mods" / m["folder"] for m in self.receipt["mods"]]
        self.profile = self.mo2 / "profiles" / self.receipt["profile"]["name"]

    def p16(self):
        return modops.dedicated_check(self.mo2, only=("P16",))

    def write(self, doc):
        self.path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")

    def impure(self):
        result = self.p16()
        self.assertFalse(result["ok"], result)
        self.assertEqual((result["failure"]["row"], result["failure"]["code"]), ("P16", "RUNTIME_DEDICATED_INSTANCE_IMPURE"))

    def test_a_genuine_receipt_proves_its_mods_and_its_trial_profile_with_saves(self):
        self.assertIsNone(modops.audit_receipt_problem(self.receipt, self.mo2, self.iid, allow_automated=True))
        self.assertTrue(self.p16()["ok"], self.p16())
        (self.profile / "saves").mkdir(exist_ok=True)
        self.assertTrue(self.p16()["ok"], "the pipeline's own trial profile may hold saves")
        (self.mo2 / "mods" / "Stray Mod").mkdir()
        self.impure()

    def test_malformed_foreign_and_unauthentic_receipts_prove_nothing(self):
        (self.profile / "saves").mkdir(exist_ok=True)
        good = json.loads(self.original)
        other = self.mo2.parent / "OtherMO2"
        text = self.original.decode("utf-8")
        mutate = {
            "mods null": dict(good, mods=None),
            "mods empty": dict(good, mods=[]),
            "extra key": dict(good, extra=1),
            "missing key": {k: v for k, v in good.items() if k != "gaps"},
            "foreign target": dict(good, target=dict(good["target"], mo2=str(other))),
            "foreign id": dict(good, install_id="0123456789ab"),
            "owner-reviewed": dict(good, catalogue=dict(good["catalogue"], qualification="owner-reviewed")),
            "review kind": dict(good, review=dict(good["review"], kind="owner")),
            "review untrusted": dict(good, review=dict(good["review"], trial_only=False)),
            "partial": dict(good, status="PARTIAL"),
            "accepted": dict(good, accepted=True),
            "wrong mod folder": dict(good, mods=[dict(good["mods"][0], folder="Pretty Mod -nm-" + self.iid)] + good["mods"][1:]),
            "wrong dir_id": dict(good, mods=[dict(good["mods"][0], dir_id=[1, 2])] + good["mods"][1:]),
            "wrong profile id": dict(good, profile=dict(good["profile"], dir_id=[1, 2])),
            "minimal": {"schema": modops.NI_RECEIPT, "status": "COMPLETE", "install_id": self.iid, "catalogue": {"qualification": "automated-policy"},
                        "profile": {"name": good["profile"]["name"]}, "mods": [{"folder": m["folder"]} for m in good["mods"]]},
            "duplicate key": text.replace('"status"', '"status": "COMPLETE", "status"', 1),
            "NaN": text.replace('"attempt"', '"x": NaN, "attempt"', 1),
        }
        for name, doc in mutate.items():
            with self.subTest(name):
                self.write(doc)
                self.impure()
        self.path.write_bytes(self.original)
        self.assertTrue(self.p16()["ok"])
        self.path.write_bytes(b"{")
        self.impure()
        self.path.write_bytes(self.original)

    def test_a_replaced_folder_no_longer_matches_the_recorded_identity(self):
        folder = self.folders[0]
        aside = folder.with_name(folder.name + ".aside")
        shutil.copytree(folder, aside)
        shutil.rmtree(folder)
        aside.rename(folder)  # same files, another folder object
        self.impure()

    def test_names_are_published_atomically_only_after_the_whole_receipt_validated(self):
        good = json.loads(self.original)
        self.write(dict(good, mods=None))  # the profile name is readable, the mods are not
        (self.profile / "saves").mkdir(exist_ok=True)
        self.impure()  # the profile is not blessed by a receipt that did not validate


class TreeTests(DedicatedFixture):
    def test_tree_hashes_files_records_webcache_by_name_and_size_only(self):
        (self.target / "webcache").mkdir()
        (self.target / "webcache" / "secret.bin").write_bytes(b"cookie")
        (self.target / "logs").mkdir()
        (self.target / "logs" / "mo.log").write_bytes(b"log")
        out = self.tmp / "evidence" / "tree.json"
        opened = []
        real_open = modops._dedicated_hash

        def spy(path, *rest):
            opened.append(str(path))
            return real_open(path, *rest)
        with mock.patch.object(modops, "_dedicated_hash", side_effect=spy):
            doc = modops.dedicated_tree(self.target, out)
        self.assertFalse(any("webcache" in p for p in opened))
        by = {e["path"]: e for e in doc["entries"]}
        self.assertEqual(by["webcache/secret.bin"]["bytes"], 6)
        self.assertNotIn("sha256", by["webcache/secret.bin"])
        self.assertEqual(by["logs/mo.log"]["sha256"], sha(b"log"))
        self.assertEqual(doc["schema"], modops.DEDICATED_TREE_SCHEMA)
        before = sorted(p.name for p in self.target.iterdir())
        quiet(modops.cmd_dedicated_instance, types.SimpleNamespace(action="tree", target=str(self.target), for_mark=False, json=None, out=str(out)))
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["count"], doc["count"])
        self.assertEqual(sorted(p.name for p in self.target.iterdir()), before)
        with self.assertRaises(modops.ModopsError) as caught:  # create-only: an existing file is never replaced
            quiet(modops.cmd_dedicated_instance, types.SimpleNamespace(action="tree", target=str(self.target), for_mark=False, json=None, out=str(out)))
        self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")

    def test_tree_refuses_the_real_instance_an_inside_output_and_a_limit(self):
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.real)):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_tree(self.real, self.tmp / "t.json")
            self.assertEqual(caught.exception.code, "RUNTIME_TARGET_IS_REAL_INSTANCE")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.dedicated_tree(self.target, self.target / "tree.json")
        self.assertEqual(caught.exception.code, "DEDICATED_TREE_OUT_INSIDE")
        with mock.patch.object(modops, "DEDICATED_TREE_ENTRIES", 2), self.assertRaises(modops.ModopsError) as caught:
            modops.dedicated_tree(self.target, self.tmp / "t.json")
        self.assertEqual(caught.exception.code, "DEDICATED_TREE_LIMIT")


class AutopilotU1Tests(apt.ProtectionFixture):
    def test_pending_marker_stops_an_unflagged_run_before_anything_else(self):
        self.inspect_preflight()  # no marker: the run is inspected as before
        marker = self.mo2 / "modops" / "launch-restore-pending.json"
        marker.parent.mkdir(exist_ok=True)
        marker.write_text("{}", encoding="utf-8")
        exc = self.stopped("AUTOPILOT_LAUNCH_RESTORE_PENDING", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.assertNotIn("AUTOPILOT_LAUNCH_RESTORE_PENDING", ap.SERIES_RETRYABLE if hasattr(ap, "SERIES_RETRYABLE") else ())
        marker.unlink()
        marker.mkdir()  # any entry kind
        self.stopped("AUTOPILOT_LAUNCH_RESTORE_PENDING", self.inspect_preflight)

    def test_u1_refusal_through_run_downloads_is_the_documented_early_refusal_and_its_code_is_summarisable(self):
        marker = self.mo2 / "modops" / "launch-restore-pending.json"
        marker.parent.mkdir(exist_ok=True)
        marker.write_text("{}", encoding="utf-8")
        summary = self.root / "summary.json"
        result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", report=str(summary))
        self.assertEqual((result["phase"], result["terminal"], result["exit"], result["code"]), ("REFUSED", "HARD_STOP", 1, "AUTOPILOT_LAUNCH_RESTORE_PENDING"))
        # U1 refuses inside the preflight, before any complete destination guard exists: no summary file, as documented for early refusals.
        self.assertEqual(result["summary"], "NOT_WRITTEN")
        self.assertFalse(summary.exists())
        self.assertEqual(list(self.run.rglob("*")) if self.run.exists() else [], [])  # nothing written for the run
        # The code is nevertheless a valid summary code in Python and in the launcher copy.
        doc = ap.summary_document(dict(result, details=None, formal_saves={"status": "PASS"}, formal_baseline_source="checkout", run_reusable=False))
        self.assertEqual(doc["code"], "AUTOPILOT_LAUNCH_RESTORE_PENDING")
        self.assertIn("AUTOPILOT_LAUNCH_RESTORE_PENDING", ap.SUMMARY_CODES)
        self.assertIn('"AUTOPILOT_LAUNCH_RESTORE_PENDING"', (ROOT / "tools/Launcher/AutopilotRun.cs").read_text(encoding="utf-8"))


class HelperTests(unittest.TestCase):
    def test_budget_constants(self):
        self.assertEqual(ap.RUNTIME_STAGE_MIN, 60 + 1800 + 15 + 7 + 120 + 60 + 300 + 300 + 120 + 18)
        self.assertEqual((ap.RUNTIME_STAGE_MIN, ap.PREAUDIT_SECONDS, ap.PRODUCER_TIMEOUT, ap.PIN_DEADLINE, ap.RESTORE_WAIT, ap.RESTORE_BUDGET),
                         (2800, 600, 1800, 60, 300, 300))

    def census(self, complete=True, listing=(), image=None):
        return ap.guarded_census(processes=lambda: (complete, list(listing)), image_path=image or (lambda pid: None))

    def test_census_matches_names_and_helpers_case_insensitively(self):
        listing = [("SkyrimSE.exe", 1), ("modorganizer.EXE", 2), ("usvfs_proxy_x64.exe", 3), ("NXMHANDLER.EXE", 4), ("lootcli.exe", 5),
                   ("usvfs_proxy_x86.exe", 6), ("SSEEdit64.exe", 7), ("notepad.exe", 8), ("python.exe", 9), ("MO2.exe", 10)]
        result = self.census(listing=listing)
        self.assertEqual(sorted(m["pid"] for m in result["matches"]), [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(set(result["matches"][0]), {"name", "pid"})
        self.assertTrue(result["complete"])
        self.assertTrue(ap.census_present(result))
        self.assertFalse(ap.census_present(self.census(listing=[("notepad.exe", 1)])))

    def test_incomplete_snapshot_counts_as_present(self):
        result = self.census(complete=False, listing=[("notepad.exe", 1)])
        self.assertFalse(result["complete"])
        self.assertEqual(result["matches"], [])
        self.assertTrue(ap.census_present(result))
        failing = ap.guarded_census(processes=mock.Mock(side_effect=OSError("snapshot")))
        self.assertTrue(ap.census_present(failing))

    def test_unqueryable_image_path_never_changes_the_verdict(self):
        def refuse(pid):
            raise PermissionError("denied")
        result = self.census(listing=[("SkyrimSE.exe", 7), ("notepad.exe", 8)], image=refuse)
        self.assertEqual([m["pid"] for m in result["matches"]], [7])
        self.assertEqual(result["paths"], {7: None})
        self.assertTrue(ap.census_present(result))
        queried = []
        self.census(listing=[("SkyrimSE.exe", 7), ("notepad.exe", 8)], image=lambda pid: queried.append(pid))
        self.assertEqual(queried, [7], "paths are queried for matching PIDs only")
        self.assertFalse(ap.census_present(self.census(listing=[("notepad.exe", 8)], image=refuse)))

    def test_steam_alive_requires_every_fact_and_any_error_means_not_alive(self):
        good = {"pid": 42, "alive": True, "image": "C:/Steam/steam.exe", "steam_exe": "c:\\steam\\STEAM.exe", "same_session": True}
        self.assertTrue(ap.steam_alive(lambda: good))
        for name, change in (("pid", {"pid": 0}), ("dead", {"alive": False}), ("other image", {"image": "C:/Steam/other.exe"}),
                             ("other exe", {"steam_exe": "C:/Other/steam.exe"}), ("name", {"image": "C:/Steam/s.exe", "steam_exe": "C:/Steam/s.exe"}),
                             ("session", {"same_session": False}), ("no image", {"image": None}), ("bool pid", {"pid": True})):
            with self.subTest(name):
                self.assertFalse(ap.steam_alive(lambda change=change: dict(good, **change)))
        self.assertFalse(ap.steam_alive(mock.Mock(side_effect=OSError("registry"))))
        self.assertFalse(ap.steam_alive(lambda: None))
        with mock.patch.object(ap, "steam_facts", side_effect=FileNotFoundError):
            self.assertFalse(ap.steam_alive())


class OutputGuardTests(DedicatedFixture):
    """Every dedicated-instance output is a create-only evidence file outside the protected folders."""

    def setUp(self):
        super().setUp()
        self.roam = self.tmp / "roam"
        self.settings = self.tmp / "cfg" / "local-settings.json"
        autonomy = modops.toolkit_sibling("autonomy")
        for patch in (mock.patch.object(autonomy, "_roaming_appdata", return_value=self.roam),
                      mock.patch.object(autonomy, "_local_appdata", return_value=self.tmp / "local"),
                      mock.patch.object(modops, "LOCAL_SETTINGS", self.settings),
                      mock.patch.object(modops, "documents_dir", return_value=self.tmp / "documents")):
            patch.start()
            self.addCleanup(patch.stop)
        self.pending_path = self.target / "modops" / "launch-restore-pending.json"
        self.pending_path.write_bytes(b'{"keep": 1}')
        self.pending_before = self.pending_path.read_bytes()
        self.evidence = self.toolkit / "private-evidence" / "reviews"

    def protected(self):
        return {
            "pending marker": self.pending_path,
            "dedicated marker": self.target / "modops" / "dedicated-instance.json",
            "inside the instance": self.target / "out.json",
            "real instance": self.real / "out.json",
            "game": self.game / "out.json",
            "game data": self.game / "Data" / "out.json",
            "consent": self.roam / "SkyrimModOps" / "autonomy-consent.json",
            "local settings": self.settings,
            "formal baseline": self.baseline,
            "baseline folder": self.baseline.parent / "new.json",
            "baseline root": self.saves / "out.json",
            "project-final": self.toolkit / "private-evidence" / "project-final" / "out.json",
            "my games": self.tmp / "documents" / "My Games" / "Skyrim Special Edition" / "Saves" / "out.json",
        }

    def ns(self, **kw):
        return types.SimpleNamespace(**dict(dict(action="check", target=str(self.target), for_mark=False, json=None, out=None, report=None), **kw))

    def assert_refused(self, name, path, existed):
        if existed:
            self.assertTrue(path.exists(), name)
        else:
            self.assertFalse(path.exists(), name)

    def test_check_json_refuses_every_protected_destination_before_evaluation(self):
        for name, path in self.protected().items():
            with self.subTest(name):
                existed = path.exists()
                before = path.read_bytes() if existed else None
                with mock.patch.object(modops, "dedicated_check", side_effect=AssertionError("evaluated before the guard")):
                    with self.assertRaises(modops.ModopsError) as caught:
                        quiet(modops.cmd_dedicated_instance, self.ns(json=str(path)))
                self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
                self.assert_refused(name, path, existed)
                self.assertEqual(path.read_bytes() if existed else None, before)
        self.assertEqual(self.pending_path.read_bytes(), self.pending_before, "the pending recovery record is untouched")

    def test_tree_out_refuses_every_protected_destination(self):
        self.pending_path.unlink()
        for name, path in self.protected().items():
            with self.subTest(name):
                existed = path.exists()
                with self.assertRaises(modops.ModopsError) as caught:
                    quiet(modops.cmd_dedicated_instance, self.ns(action="tree", out=str(path)))
                self.assertIn(caught.exception.code, ("DEDICATED_OUTPUT_UNSAFE", "DEDICATED_TREE_OUT_INSIDE"))
                self.assert_refused(name, path, existed)

    def test_generic_report_is_guarded_and_never_falls_back_to_the_plain_writer(self):
        for name, path in self.protected().items():
            with self.subTest(name):
                existed = path.exists()
                before = path.read_bytes() if existed else None
                with self.assertRaises(SystemExit) as caught, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    modops.main(["--report", str(path), "dedicated-instance", "check", "--target", str(self.target), "--for-mark"])
                self.assertNotEqual(caught.exception.code, 0)
                self.assert_refused(name, path, existed)
                self.assertEqual(path.read_bytes() if existed else None, before)
        self.assertEqual(self.pending_path.read_bytes(), self.pending_before)

    def test_evidence_destinations_are_created_once_and_never_replaced(self):
        self.pending_path.unlink()
        out, report, tree_out = self.evidence / "check.json", self.tmp / "elsewhere" / "report.json", self.evidence / "tree.json"
        quiet(modops.cmd_dedicated_instance, self.ns(json=str(out), for_mark=True))
        self.assertTrue(json.loads(out.read_text(encoding="utf-8"))["ok"])
        with self.assertRaises(modops.ModopsError) as caught:
            quiet(modops.cmd_dedicated_instance, self.ns(json=str(out), for_mark=True))
        self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
        quiet(modops.cmd_dedicated_instance, self.ns(action="tree", out=str(tree_out)))
        self.assertGreater(json.loads(tree_out.read_text(encoding="utf-8"))["count"], 0)
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stdout(io.StringIO()):
            modops.main(["--report", str(report), "dedicated-instance", "check", "--target", str(self.target), "--for-mark"])
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["status"], "PASS")

    def test_a_destination_that_appears_during_evaluation_is_not_replaced(self):
        self.pending_path.unlink()
        out = self.evidence / "raced.json"
        real_check = modops.dedicated_check

        def racing(*a, **k):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"raced")
            return real_check(*a, **k)
        with mock.patch.object(modops, "dedicated_check", side_effect=racing), self.assertRaises(modops.ModopsError) as caught:
            quiet(modops.cmd_dedicated_instance, self.ns(json=str(out), for_mark=True))
        self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
        self.assertEqual(out.read_bytes(), b"raced")

    def test_a_junction_in_the_destination_ancestry_refuses(self):
        self.pending_path.unlink()
        alias = self.tmp / "Alias"
        junction(self, alias, self.target)
        for path in (alias / "modops" / "launch-restore-pending.json", alias / "out.json"):
            with self.subTest(path=path.name), self.assertRaises(modops.ModopsError) as caught:
                quiet(modops.cmd_dedicated_instance, self.ns(json=str(path), for_mark=True))
            self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
        self.assertFalse((self.target / "out.json").exists())

    def test_an_unresolvable_baseline_refuses_every_output(self):
        self.pending_path.unlink()
        self.baseline.write_text("{", encoding="utf-8")
        with self.assertRaises(modops.ModopsError) as caught:
            quiet(modops.cmd_dedicated_instance, self.ns(json=str(self.evidence / "c.json")))
        self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
        self.assertFalse((self.evidence / "c.json").exists())


def junction(case, link, dest):
    """A directory junction link -> dest, or skip the test when the platform cannot make one."""
    if os.name != "nt":
        case.skipTest("junctions are a Windows reparse point")
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(dest)], capture_output=True, text=True)
    if done.returncode != 0:
        case.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
    case.addCleanup(lambda: os.rmdir(link) if os.path.lexists(link) else None)


class AliasContainmentTests(DedicatedFixture):
    def test_a_junction_ancestor_into_the_real_instance_is_not_separation(self):
        alias = self.tmp / "Alias"
        junction(self, alias, self.real / "mods")
        trial = alias / "TrialInstance"
        self.assertFalse(modops.dedicated_overlap(self.tmp / "ElsewhereTrial", self.real), "a plain absent sibling is separate")
        self.assertTrue(modops.dedicated_overlap(trial, self.real), "absent leaf below a junction into the real instance")
        self.assertTrue(modops.dedicated_overlap(self.real, trial))
        (self.real / "mods" / "Trial").mkdir()
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(alias / "Trial")):
            self.assertEqual(self.failure(modops.dedicated_check(alias / "Trial")), ("P6", "RUNTIME_TARGET_IS_REAL_INSTANCE"))

    def test_a_junction_below_the_formal_baseline_operations_refuses_too(self):
        alias = self.tmp / "AliasMo2"
        junction(self, alias, self.target)
        with self.assertRaises(modops.ModopsError) as caught:
            modops.formal_baseline_dedicated_refusal(alias)
        self.assertEqual(caught.exception.code, "FORMAL_BASELINE_DEDICATED_INSTANCE")

    def test_an_identity_query_error_or_denied_folder_is_not_separation(self):
        self.assertFalse(modops.dedicated_overlap(self.target, self.real / "mods"))
        real_lstat = os.lstat

        def denied(path, *a, **k):
            if str(path).rstrip("\\").lower().endswith("mo2\\mods"):
                raise PermissionError("denied")
            return real_lstat(path, *a, **k)
        with mock.patch.object(modops.os, "lstat", side_effect=denied):
            self.assertTrue(modops.dedicated_overlap(self.target, self.real / "mods"))
            self.assertTrue(modops.dedicated_overlap(self.real / "mods" / "x", self.target))
        with mock.patch.object(modops, "_dedicated_chain", return_value=None):
            self.assertTrue(modops.dedicated_overlap(self.target, self.real))

    def test_absent_tails_and_plain_siblings_still_separate(self):
        self.assertFalse(modops.dedicated_overlap(self.tmp / "New1" / "a" / "b", self.tmp / "New2" / "c"))
        self.assertFalse(modops.dedicated_overlap(self.target, self.real))
        self.assertTrue(modops.dedicated_overlap(self.target / "not" / "yet", self.target))


class QSettingsTests(DedicatedFixture):
    """P13 on the interpreted QSettings sections, keys and values."""

    def p13(self, text):
        (self.target / "ModOrganizer.ini").write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        return modops.dedicated_check(self.target, only=("P13",))

    def refused(self, text):
        result = self.p13(text)
        self.assertFalse(result["ok"], text)
        self.assertEqual(result["failure"]["code"], "RUNTIME_MO2_PATHS_CUSTOM", text)

    def test_percent_encoded_keys_are_decoded_before_the_suffix_and_steam_checks(self):
        for text in ("[Settings]\ndownload%5Fdirectory=D:/x\n", "[Settings]\ndownload%5fdirectory=D:/x\n", "[Settings]\ndownload%U005Fdirectory=D:/x\n",
                     "[Settings]\nuse%5Fsteam%5Fto%5Fstart=true\n", "[Settings]\nSteam%5FPath=C:/s\n", "[%53ettings]\nbase_directory=D:/b\n",
                     "[General]\nSettings\\download_directory=D:/x\n", "[Settings]\nprofiles_directory=D:/p\n", "Settings\\mod_directory=D:/m\n"):
            with self.subTest(text=text):
                self.refused(text)

    def test_encoded_and_wrapped_macro_values_are_decoded_before_the_macro_check(self):
        for text in ("[General]\nnote=\\045BASE_DIR\\045/p\n", "[General]\nnote=%BASE_DIR\\0451/p\n", "[General]\nnote=\\x25\"BASE_DIR\"\\x25\n",
                     "[General]\nnote=@ByteArray(%BASE_DIR%/x)\n", "[General]\nnote=\"%base_dir%\"\n", "[General]\nnote=a,%BASE_DIR%/x\n",
                     "[General]\nnote=@Variant(\\0\\0\\0\\n%BASE_DIR%)\n", "[Settings]\nprofile_directory=%BASE_DIR%/p\n",
                     "[General]\nnote=@Variant(\\x25\\0B\\0A\\0S\\0E\\0_\\0D\\0I\\0R\\0%\\0)\n"):
            with self.subTest(text=text):
                self.refused(text)

    def test_unsupported_or_ambiguous_forms_refuse_instead_of_being_discarded(self):
        for text in ("[General]\nthis line is garbage\n", "[General]\n=value\n", "[Settings\nx=1\n", "[Se]ttings]\nx=1\n", "[General]\nbad%ZZ=1\n",
                     "[General]\nkey=\\q\n", "[General]\nkey=value\\\n", "[General]\nkey=\"unterminated\n",                     "[General]\nkey=\\x\n", "[General]\nkey=a\rb\n", b"[General]\nkey=\x00\n", b"[General]\nkey=\xff\n",
                     "[General]\nkey=\\x110000\n", "[General]\nkey=\\x" + "F" * 40 + "\n"):  # an out-of-range escape is the strict parser's refusal, not a crash
            with self.subTest(text=text):
                result = self.p13(text)
                self.assertFalse(result["ok"], text)
                self.assertEqual(result["failure"]["code"], "RUNTIME_MO2_PATHS_CUSTOM")
                self.assertIn("cannot be proven", result["failure"]["detail"])

    def refused_by_the_rule(self, text):
        """Refused for the rule itself (a stored choice, an odd section name), not because the parser could not prove the text."""
        result = self.p13(text)
        self.assertFalse(result["ok"], text)
        self.assertEqual(result["failure"]["code"], "RUNTIME_MO2_PATHS_CUSTOM", text)
        self.assertNotIn("cannot be proven", result["failure"]["detail"], text)

    STEAM_CHOICE_TEXTS = ("[DialogChoices]\nsteamQuery=1\n",
                          "[DialogChoices]\nsteamQuery\\skse64_loader.exe=1\n",  # QSettings' INI spelling of steamQuery/skse64_loader.exe
                          "[DialogChoices]\nsteamAdminQuery=1\n",
                          "[DialogChoices]\nSteamQuery=1\n",  # a casing variant
                          "[General]\nDialogChoices\\steamQuery=1\n",
                          "DialogChoices\\steamQuery=1\n",  # the same line before any section header
                          "[DialogChoices\\steamQuery]\nskse64_loader.exe=1\n",
                          "[%44ialogChoices]\nsteamQuery=1\n",  # a percent-encoded header
                          "[dialogchoices]\nsteamQuery=1\n")  # a lowercase header
    ODD_SECTION_TEXTS = ("[ DialogChoices ]\nsteamQuery=1\n", "[ Settings ]\ndownload_directory=D:/x\n",
                         "[\x0bDialogChoices]\nsteamQuery=1\n", "[\x0cSettings]\ndownload_directory=D:/x\n",  # a raw vertical tab and form feed byte
                         "[%A0Foo]\nx=1\n",  # a leading no-break space: only Python's default strip() removes it (the whitespace clause)
                         "[Foo%01Bar]\nx=1\n", "[Foo%7F]\nx=1\n",  # an inner control character and a trailing DEL, which strip() keeps (the control clause)
                         "[DialogChoices ]\nsteamQuery=1\n", "[Foo%A0]\nx=1\n")  # trailing whitespace only: an lstrip-only rule lets these through
    PASSING_CHOICE_TEXTS = ("[DialogChoices]\nrestartQuery=1\n", "[DialogChoices]\nconfirmQuery\\file.exe=1\n", "[Foo%20Bar]\nx=1\n")

    def test_s5a_job_a_stored_steam_choice_in_dialogchoices_is_refused_under_every_qsettings_spelling(self):
        """S5a-JOB test 9 (stored choice): MO2 2.5.2 remembers a box answer as DialogChoices/<window name>[/<file name>]; P13 matches the decoded, casefolded full key."""
        for text in self.STEAM_CHOICE_TEXTS:
            with self.subTest(text=text):
                self.refused_by_the_rule(text)

    def test_s5a_job_a_section_name_that_qt_may_read_differently_is_refused(self):
        """S5a-JOB test 9 (section names): the parser keeps whitespace and control characters inside the brackets verbatim; Qt may trim them, so the name that the
        matches see is not the one Qt reads. Refused: a name that differs from Python's strip() (a case per clause) or holds a character below 0x20 or DEL."""
        for text in self.ODD_SECTION_TEXTS:
            with self.subTest(text=text):
                self.refused_by_the_rule(text)

    def test_s5a_job_dialogchoices_without_steam_and_a_plain_space_in_a_section_name_still_pass(self):
        for text in self.PASSING_CHOICE_TEXTS:
            with self.subTest(text=text):
                result = self.p13(text)
                self.assertTrue(result["ok"], (text, result))

    def test_s5a_otf_the_stored_steam_answer_helper_is_p13s_rule_over_the_same_texts(self):
        """F-s5a-otf-steam: observe-trial-feedback's launch gate uses modops.stored_steam_answer, which shares dedicated_steam_choice_key and dedicated_section_odd with P13. Every
        text P13 refuses for the stored Steam answer or for an odd section name is found, every text it passes for them is not, and an INI the strict parser refuses raises."""
        for text in (*self.STEAM_CHOICE_TEXTS, *self.ODD_SECTION_TEXTS):
            with self.subTest(refused=text):
                self.assertIsNotNone(modops.stored_steam_answer(text.encode("utf-8")), text)
        for text in (*self.PASSING_CHOICE_TEXTS, "[General]\ngamePath=@ByteArray(x)\n", ""):
            with self.subTest(passed=text):
                self.assertIsNone(modops.stored_steam_answer(text.encode("utf-8")), text)
        for text in (b"[General]\nthis line is garbage\n", b"[General]\nkey=\x00\n", b"[General]\nkey=\xff\n", b"[Settings\nx=1\n",
                     b"[General]\nkey=\\x110000\n", b"[General]\nkey=\\x" + b"F" * 40 + b"\n"):  # the last two used to be an OverflowError
            with self.subTest(unparsable=text), self.assertRaises(ValueError):
                modops.stored_steam_answer(text)
        for text in (b"[General]\nkey=\\x41\n", b"[General]\nkey=\\x10FFFF\n", b"[General]\nkey=\\101\n"):  # in range: still parsed
            with self.subTest(parsed=text):
                self.assertIsNone(modops.stored_steam_answer(text))
        found = modops.stored_steam_answer(b"[DialogChoices]\nsteamQuery=1\n")
        self.assertEqual(found, "['DialogChoices'] 'steamQuery'")
        self.assertEqual(modops.stored_steam_answer(b"[ Foo ]\nx=1\n"), "[' Foo ']")

    @staticmethod
    def ini_variant(raw: bytes) -> str:
        return "@Variant(" + "".join("\\%03o" % b for b in raw) + ")"

    @staticmethod
    def qstr(text):  # QDataStream QString: 4-byte big-endian length in bytes, then UTF-16BE
        data = text.encode("utf-16-be")
        return struct.pack(">I", len(data)) + data

    def qvariant(self, kind, payload, null=True):
        return struct.pack(">I", kind) + (b"\0" if null else b"") + payload

    def test_astra_exact_big_endian_variant_fixture_refuses(self):
        self.refused("[General]\nnote=@Variant(\\0\\0\\0\\n\\0\\0\\0\\x14\\0%\\0B\\0A\\0S\\0E\\0_\\0D\\0I\\0R\\0%)\n")

    def test_macros_inside_qdatastream_payloads_are_found(self):
        macro = "%BASE_DIR%/mods"
        string = self.qvariant(10, self.qstr(macro))
        listing = self.qvariant(11, struct.pack(">I", 2) + self.qstr("fine") + self.qstr(macro))
        vlist = self.qvariant(9, struct.pack(">I", 2) + self.qvariant(2, struct.pack(">i", 7)) + string)
        vmap = self.qvariant(8, struct.pack(">I", 1) + self.qstr("key") + vlist)
        nested = self.qvariant(8, struct.pack(">I", 1) + self.qstr("outer") + vmap)
        bytearray_ = self.qvariant(12, struct.pack(">I", len(macro)) + macro.encode("latin-1"))
        utf8 = self.qvariant(12, struct.pack(">I", len(macro)) + macro.encode("utf-8"))
        little = self.qvariant(10, struct.pack("<I", 30) + macro.encode("utf-16-le"))
        cases = {"QString": string, "QStringList": listing, "QVariantList": vlist, "QVariantMap": vmap, "nested map": nested,
                 "QByteArray": bytearray_, "UTF-8": utf8, "UTF-16LE": little, "no null flag (Astra)": self.qvariant(10, self.qstr(macro), null=False),
                 "odd alignment": b"\x01" + string, "odd alignment LE": b"\x01" + little,
                 "odd LE bare": b"\x7f" + macro.encode("utf-16-le"), "odd BE bare": b"\x7f" + macro.encode("utf-16-be"),
                 "odd BE": b"\x01" +self.qvariant(10, self.qstr(macro), null=False),
                 "odd LE": b"\x01" + self.qvariant(10, struct.pack("<I", 30) + macro.encode("utf-16-le"), null=False), "lower case": self.qvariant(10, self.qstr(macro.lower()))}
        for name, raw in cases.items():
            with self.subTest(name):
                self.refused("[Widgets]\nstate=%s\n" % self.ini_variant(raw))

    def test_legitimate_widget_variants_still_pass(self):
        ints = self.qvariant(9, struct.pack(">I", 3) + b"".join(self.qvariant(2, struct.pack(">i", n)) for n in (1, 405, 7)))
        for name, raw in {"ints": ints, "string": self.qvariant(10, self.qstr("Paper Dark")), "list": self.qvariant(11, struct.pack(">I", 1) + self.qstr("a/b")),
                          "empty": b"", "short": b"\0"}.items():
            with self.subTest(name):
                self.assertTrue(self.p13("[Widgets]\nstate=%s\n" % self.ini_variant(raw))["ok"])

    def test_geometry_forms_are_opaque_non_path_values(self):
        for value in ("@Size(1 2)", "@Size(-10 20)", "@Point(0 -5)", "@Rect(0 0 800 600)", "@Rect(-1 -2 3 4)"):
            with self.subTest(value=value):
                self.assertTrue(self.p13("[Widgets]\nwindow=%s\n" % value)["ok"])
                self.assertEqual(modops._qt_value(value), [""], "never a path and never a macro")
        for value in ("@Size(1,2)", "@Size(1 2 3)", "@Size(1  2)", "@Size( 1 2)", "@Size(1 2) x", "@Size(1.5 2)", "@Point(1)", "@Rect(a b c d)",
                      "@Rect(1 2 3)", "@Rect(1 2 3 4 5)", "@Unknown(1)", "@Size(1 2", "@size(1 2)"):
            with self.subTest(value=value):
                result = self.p13("[Widgets]\nwindow=%s\n" % value)
                self.assertFalse(result["ok"], value)
                self.assertIn("cannot be proven", result["failure"]["detail"])
        for key in ("download_directory", "steam_path"):  # a geometry value never satisfies a path key
            self.refused("[Settings]\n%s=@Size(1 2)\n" % key)

    def test_a_real_looking_modorganizer_ini_passes(self):
        text = ("[General]\ngamePath=@ByteArray(C:\\\\Game)\ngameName=Skyrim Special Edition\nversion=2.5.2\n"
                "geometry=@ByteArray(\\x1\\xd9\\xd0\\xcb\\0\\x3\\0\\0\\0\\0\\0\\0)\nwindowState=@ByteArray(\\0\\0\\xff\\0\\0\\0\\0\\xfd)\n"
                "window_monitor_screen=0\nfirst_start=false\nselected_profile=@ByteArray(Default)\n"
                "[Settings]\nlanguage=en\nstyle=Paper Dark\ncompact_downloads=true\ncheck_for_updates=true\n"
                "[Widgets]\nfilter_splitter=@Variant(\\0\\0\\0\\x7f\\0\\0\\0\\vQList<int>\\0\\0\\0\\0\\x2\\0\\0\\0\\x1\\0\\0\\x1\\x95)\n"
                "mod_list_header_state=@Variant(\\0\\0\\0\\x7f\\0\\0\\0\\x0QByteArray\\0\\0\\0\\0\\x1\\0)\n"
                "esp_list_header_state=@ByteArray(\\0\\0\\0\\xff\\0\\0\\0\\0\\0\\0\\0\\x1)\nplugin_list_geometry=@ByteArray(\\x1\\xd9)\n"
                "main_window_size=@Size(1920 1080)\nmain_window_pos=@Point(-8 -8)\nmain_window_rect=@Rect(0 0 1920 1080)\n"
                "[Servers]\nNexus=@Variant(\\0\\0\\0\\b\\0\\0\\0\\0)\n"
                "[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=C:/Game/skse64_loader.exe\n1\\arguments=\n1\\workingDirectory=\n1\\steamAppID=\n")
        result = self.p13(text)
        self.assertTrue(result["ok"], result)

    def test_ordinary_qsettings_content_passes(self):
        text = ("[General]\ngamePath=@ByteArray(C:\\\\Game)\ngeometry=@ByteArray(\\x1\\x2\\x3)\n; comment\n\n[%General]\nx=1\n[Settings]\nlanguage=en, de\n"
                "style=\"a;b\"\nname=@@literal\n[Widgets]\nsplit=@Variant(\\0\\0\\0\\x7f)\n[customExecutables]\nsize=1\n1\\title=SKSE\n")
        result = self.p13(text)
        self.assertTrue(result["ok"], result)

    def test_value_and_key_decoding(self):
        rows = modops._dedicated_parse_ini(b"[%53ettings]\nA%5Fb\\c=\"x,y\", z\n[%General]\nk=\\045\n[Other]\nq=@ByteArray(ab)\n")
        self.assertEqual(rows[0], ("Settings", "A_b/c", ["x,y", "z"]))
        self.assertEqual(rows[1], ("General", "k", ["%"]))
        self.assertEqual(rows[2], ("Other", "q", ["ab"]))
        self.assertEqual(modops._qt_value("\\0451"), ["%1"])  # three octal digits at most, as Qt reads them


class ObserveTrialFeedbackGateTests(DedicatedFixture):
    """F-s5a-otf-steam: observe-trial-feedback launches MO2 inside the session's job without the autopilot's gates. The Steam-alive gate and P13's [DialogChoices] rule now stand
    immediately before the producer is started; nothing here starts MO2, the game or Steam (the Steam facts are replaced, the native session is a fake)."""
    ALIVE = {"pid": 4242, "alive": True, "image": "C:\\Steam\\steam.exe", "steam_exe": "C:\\Steam\\steam.exe", "same_session": True}

    def autopilot(self):
        return modops.toolkit_sibling("autopilot")

    def gate(self, facts=None, ini=None):
        if ini is not None:
            (self.target / "ModOrganizer.ini").write_bytes(ini if isinstance(ini, bytes) else ini.encode("utf-8"))
        with mock.patch.object(self.autopilot(), "steam_facts", (lambda: dict(self.ALIVE)) if facts is None else facts):
            return modops.to_launch_gates({"target": self.target})

    def refused_with(self, code, **kw):
        with self.assertRaises(modops.ModopsError) as caught:
            self.gate(**kw)
        self.assertEqual(caught.exception.code, "TRIALFEEDBACK_" + code, caught.exception)
        return str(caught.exception)

    def test_a_running_registered_steam_and_no_stored_answer_pass(self):
        self.assertIsNone(self.gate())
        for text in QSettingsTests.PASSING_CHOICE_TEXTS:
            with self.subTest(text=text):
                self.assertIsNone(self.gate(ini=text))

    def test_steam_that_is_not_the_registered_running_steam_of_this_session_refuses_before_the_ini_is_read(self):
        def raises():
            raise OSError("no registry")
        for name, facts in {"pid 0": lambda: {"pid": 0}, "dead": lambda: dict(self.ALIVE, alive=False), "another session": lambda: dict(self.ALIVE, same_session=False),
                            "another image": lambda: dict(self.ALIVE, image="C:\\Other\\steam.exe"), "not steam.exe": lambda: dict(self.ALIVE, image="C:\\Steam\\x.exe", steam_exe="C:\\Steam\\x.exe"),
                            "no registry": raises}.items():
            with self.subTest(name), mock.patch.object(modops, "_dedicated_ini_text", side_effect=AssertionError("the ini is read after the Steam gate")):
                self.assertIn("Steam is not running", self.refused_with("STEAM_NOT_RUNNING", facts=facts))

    def test_a_stored_steam_answer_or_an_ambiguous_section_name_refuses(self):
        for text in (*QSettingsTests.STEAM_CHOICE_TEXTS, *QSettingsTests.ODD_SECTION_TEXTS):
            with self.subTest(text=text):
                self.assertIn("nothing was started", self.refused_with("STEAM_ANSWER_STORED", ini=text))

    def test_an_ini_that_cannot_be_read_or_parsed_proves_nothing_and_refuses(self):
        for name, ini in {"garbage": b"[General]\nthis line is garbage\n", "nul": b"[General]\nkey=\x00\n", "not utf-8": b"[General]\nkey=\xff\n",
                          "a hex escape above the last code point": b"[General]\nkey=\\x110000\n", "a long run of hex digits": b"[General]\nkey=\\x" + b"F" * 40 + b"\n"}.items():
            with self.subTest(name):
                self.assertIn("nothing was started", self.refused_with("STEAM_ANSWER_UNPROVEN", ini=ini))
        (self.target / "ModOrganizer.ini").unlink()
        with self.subTest("absent"):
            self.refused_with("STEAM_ANSWER_UNPROVEN")

    def test_the_gate_stands_between_the_launch_intent_and_the_producer_and_nowhere_else(self):
        text = (ROOT / "tools" / "modops.py").read_text("utf-8")
        body = text[text.index("def to_execute("):text.index("def to_read_session(")]
        self.assertEqual(text.count("to_launch_gates("), 2, "the definition and the one call")
        self.assertEqual(body.count("to_launch_gates(cap)"), 1)
        order = [body.index(s) for s in ('records["launch_intent"] = to_publish(', "to_launch_gates(cap)", 'to_owner_recheck(cap, "before the producer was started")',
                                         "outcome = session.run_producer(")]
        self.assertEqual(order, sorted(order), "launch intent, the gates, the last freshness check, then the producer")

    def test_a_refusal_ends_the_session_as_refused_and_the_producer_never_starts(self):
        """to_execute itself, with every collaborator but the gate replaced: the REFUSED phase, exit 1, the code of the gate, and run_producer is never called."""
        started, shown, steps = [], [], []

        class Session:
            def __init__(this, session_id):
                this.acquire_record, this.close_record, this.reread_bytes = {"job_name": "j"}, None, 0

            def __enter__(this):
                return this

            def __exit__(this, *exc):
                this.close_record = {"job_acquired": True, "accounting_before": "EMPTY", "forced": None, "cleanup_proven": True, "pins_closed": 1, "close_errors": [], "job_handle_closed": True}
                return False

            def pin_inputs(this, entries, **limits):
                return [dict(e) for e in entries]

            def run_producer(this, *args, **kwargs):
                started.append(1)
                raise AssertionError("the producer must not start")
        native = types.SimpleNamespace(NativeSession=Session, TrialQaNativeError=RuntimeError, progression_blockers=lambda outcome: [])
        real_sibling = modops.toolkit_sibling
        cap = {"target": self.target, "paths": {"intent": "i", "launch_intent": "l", "launch_dir": "d", "terminal": "t"}, "inputs": {"receipt": {"path": "r", "bytes": 1, "sha256": "0" * 64}},
               "session_id": "ab" * 16, "owner": None}
        run = types.SimpleNamespace(protected=[], named=[])
        patches = [mock.patch.object(modops, "toolkit_sibling", lambda name: native if name == "trial_qa_native" else real_sibling(name)),
                   mock.patch.object(modops, "to_initial", lambda *a: {}), mock.patch.object(modops, "to_publish", lambda run, path, doc, what: {"path": str(path), "bytes": 1, "sha256": "0" * 64}),
                   mock.patch.object(modops, "to_charge_pins", lambda *a: None), mock.patch.object(modops, "to_check_pins", lambda *a: None),
                   mock.patch.object(modops, "to_launch_scope", lambda *a: None), mock.patch.object(modops, "to_step", lambda schema, cap, **kw: (steps.append((schema, kw.get("phase"), kw.get("exit_code"))), {})[1]),
                   mock.patch.object(modops, "to_validate_launch", lambda *a: None), mock.patch.object(modops, "to_fresh", lambda previous, *others: previous),
                   mock.patch.object(modops, "to_close_valid", lambda *a: None), mock.patch.object(modops, "to_show", lambda lines: shown.extend(lines)),
                   mock.patch.object(self.autopilot(), "steam_facts", lambda: dict(self.ALIVE, alive=False))]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            code = modops.to_execute(types.SimpleNamespace(), cap, run, {"argv": [], "working_directory": "w", "environment_overrides": {}}, {})
        self.assertEqual(started, [], "run_producer was never called")
        self.assertEqual(code, 1)
        self.assertTrue(shown and shown[0].startswith("observe-trial-feedback: REFUSED; exit 1"), shown[:1])
        self.assertIn(("modops.trial-observation-terminal.v1", "REFUSED", 1), steps)
        self.assertNotIn("modops.trial-observation-feedback-intent.v1", [s[0] for s in steps], "no feedback was consumed")


class BaselineSourceTests(DedicatedFixture):
    def test_checkout_mode_reads_the_checkout_baseline_and_hashes_no_save(self):
        with mock.patch.object(modops, "sha256_file", side_effect=AssertionError("P11 hashes no save")):
            self.assertEqual(self.check(for_mark=True)["rows"][8], {"row": "P11", "result": "PASS"})
        path, configured = modops._dedicated_baseline_source()
        self.assertTrue(configured)
        self.assertEqual(os.path.normcase(str(path)), os.path.normcase(str(self.baseline)))

    def bundle(self):
        """A bundled installation: no private evidence next to the toolkit, the baseline in the fixed known folder."""
        bundled = self.tmp / "bundled-toolkit"
        bundled.mkdir()
        roam = self.tmp / "roam"
        (roam / "SkyrimModOps").mkdir(parents=True)
        path = roam / "SkyrimModOps" / "FORMAL-SAVES.json"
        autonomy = modops.toolkit_sibling("autonomy")
        for patch in (mock.patch.object(modops, "DEDICATED_TOOLKIT_ROOT", bundled),
                      mock.patch.object(modops, "FORMAL_BASELINE", self.tmp / "must-not-be-used.json"),
                      mock.patch.object(autonomy, "_roaming_appdata", return_value=roam),
                      mock.patch.dict(os.environ, {}, clear=False)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("MODOPS_FORMAL_SAVES_BASELINE", None)
        return path

    def test_bundled_mode_uses_the_known_folder_baseline_and_no_other_fallback(self):
        path = self.bundle()
        self.assertEqual(self.failure(self.check(for_mark=True)), ("P11", "RUNTIME_FORMAL_BASELINE_MISSING"))
        path.write_text(json.dumps({"roots": [str(self.saves)]}), encoding="utf-8")
        with mock.patch.object(modops, "sha256_file", side_effect=AssertionError("P11 hashes no save")):
            result = self.check(for_mark=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(os.path.normcase(str(modops._dedicated_baseline_source()[0])), os.path.normcase(str(path)))
        path.write_text(json.dumps({"roots": [str(self.target / "mods")]}), encoding="utf-8")
        self.assertEqual(self.failure(self.check(for_mark=True)), ("P11", "RUNTIME_TARGET_HOLDS_FORMAL_SAVES"))

    def test_bundled_mode_refuses_a_supplied_baseline_that_is_another_file(self):
        path = self.bundle()
        path.write_text(json.dumps({"roots": [str(self.saves)]}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(self.baseline)}):
            self.assertEqual(self.failure(self.check(for_mark=True)), ("P11", "RUNTIME_FORMAL_BASELINE_MISSING"))
        with mock.patch.dict(os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(path)}):
            self.assertTrue(self.check(for_mark=True)["ok"])


class InstallEntryU1Tests(DedicatedFixture):
    """U1 at the common install-command entry, before every return."""

    def setUp(self):
        super().setUp()
        (self.target / "modops").mkdir(exist_ok=True)
        self.pending_path = self.target / "modops" / "launch-restore-pending.json"
        self.complete = types.SimpleNamespace(install_id="0123456789ab", profile="Trial -nm-0123456789ab", plan={"install_order": []},
                                              root=self.target / "modops" / "new-installs" / "0123456789ab", mo2=self.target,
                                              catalogue={"qualification": "owner-reviewed"}, folders={}, state={
                                                  "unknown": [], "abandoned": [], "receipt_present": True, "receipt_sha": "0" * 64})
        self.check_only = types.SimpleNamespace(**dict(vars(self.complete), state=dict(self.complete.state, receipt_present=False)))

    def args(self, **kw):
        return types.SimpleNamespace(**dict(dict(target_mo2=str(self.target), execute=False, plan="plan.json"), **kw))

    def entries(self):
        return {
            "fresh": self.args(),
            "fresh execute": self.args(execute=True),
            "check-only": self.args(automated_install_context=self.check_only),
            "already complete": self.args(automated_install_context=self.complete),
            "already complete with --execute": self.args(automated_install_context=self.complete, execute=True),
            "admitted": self.args(admission="admission.json", execute=True),
            "continuation": self.args(admission="admission.json", automated_install_context=self.complete, execute=True),
        }

    def test_a_pending_marker_refuses_every_entry_before_anything_else_runs(self):
        self.pending_path.write_text("{}", encoding="utf-8")
        for name, args in self.entries().items():
            with self.subTest(name), mock.patch.object(modops, "ni_verify_inputs", side_effect=AssertionError("ran past U1")), \
                    mock.patch.object(modops, "ni_verify_receipt", side_effect=AssertionError("ran past U1")), \
                    mock.patch.object(modops, "ni_execute", side_effect=AssertionError("ran past U1")), \
                    mock.patch.object(modops, "_NiLimits", side_effect=AssertionError("ran past U1")):
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.ni_command(args)
                self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")
        self.assertFalse((self.target / "modops" / "new-installs").exists())
        for kind in ("dir",):
            self.pending_path.unlink()
            self.pending_path.mkdir()
            with self.assertRaises(modops.ModopsError) as caught:
                modops.ni_command(self.args(automated_install_context=self.complete, execute=True))
            self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")

    def test_the_cli_entry_and_its_guard_refuse_before_reading_any_input(self):
        self.pending_path.write_text("{}", encoding="utf-8")
        bare = types.SimpleNamespace(target_mo2=str(self.target))  # any other attribute read first would raise AttributeError
        for fn in (modops.install_destinations, modops.cmd_install_new_modlist):
            with self.subTest(fn=fn.__name__), self.assertRaises(modops.ModopsError) as caught:
                fn(bare)
            self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")

    def test_without_a_marker_the_check_only_and_already_complete_returns_are_unchanged(self):
        report = mock.MagicMock()
        with mock.patch.object(modops, "report", return_value=report), mock.patch.object(modops, "_NiLimits"), \
                mock.patch.object(modops, "ni_verify_receipt", return_value={"mods": []}), \
                mock.patch.object(modops, "ni_recovery_plan", return_value=[]), \
                mock.patch.object(modops, "ni_execute", side_effect=AssertionError("must not install")):
            for name, args in (("already complete", self.args(automated_install_context=self.complete, execute=True)),
                               ("already complete check", self.args(automated_install_context=self.complete)),
                               ("check-only", self.args(automated_install_context=self.check_only))):
                with self.subTest(name), contextlib.redirect_stdout(io.StringIO()):
                    self.assertIsNone(modops.ni_command(args))
        with mock.patch.object(modops, "report", return_value=report), mock.patch.object(modops, "_NiLimits"), \
                mock.patch.object(modops, "ni_recovery_plan", return_value=[]), mock.patch.object(modops, "ni_execute") as execute:
            modops.ni_command(self.args(automated_install_context=self.check_only, execute=True))
            execute.assert_called_once()

    def test_the_lease_still_rechecks(self):
        ctx = types.SimpleNamespace(mo2=self.target, root=self.target / "modops" / "new-installs" / "0123456789ab", install_id="0123456789ab")
        self.pending_path.write_text("{}", encoding="utf-8")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.ni_lock(ctx)
        self.assertEqual(caught.exception.code, "AUTOPILOT_LAUNCH_RESTORE_PENDING")


class SessionLockTests(unittest.TestCase):
    """The WTS answer on the Windows x64 ABI: Level at 0, padding, then SessionId 8, SessionState 12, SessionFlags 16."""

    @staticmethod
    def blob(session=3, state=0, flags=1, level=1, tail=b"\0" * 64):
        import struct
        return struct.pack("<IIIIi", level, 0, session, state, flags) + tail

    def test_abi_layout_reads_session_flags_at_offset_16_not_the_session_state_at_12(self):
        self.assertEqual(ap.wts_info_ex(self.blob(state=0, flags=1), 3), 1)
        self.assertEqual(ap.wts_info_ex(self.blob(state=0, flags=0), 3), 0)
        self.assertEqual(ap.wts_info_ex(self.blob(state=1, flags=0), 3), 0, "WTSConnected in the state field is not an unlocked flag")
        self.assertEqual(ap.wts_info_ex(self.blob(state=0, flags=-1), 3), 0xFFFFFFFF)
        self.assertEqual(ap.wts_info_ex(self.blob(flags=0x7FFFFFFF), 3), 0x7FFFFFFF)
        # the state field (offset 12) is WTSActive (0) in an unlocked AND a locked active session: it carries no lock information
        self.assertEqual(ap.session_locked(lambda: (True, ap.wts_info_ex(self.blob(state=0, flags=0), 3))), True)
        self.assertEqual(ap.session_locked(lambda: (True, ap.wts_info_ex(self.blob(state=0, flags=1), 3))), False)

    def test_short_wrong_level_and_foreign_answers_raise(self):
        for blob in (self.blob()[:19], b"", self.blob(level=0), self.blob(level=2), self.blob(session=4), None, "text"):
            with self.subTest(blob=blob if not isinstance(blob, bytes) else len(blob)), self.assertRaises(OSError):
                ap.wts_info_ex(blob, 3)
        self.assertEqual(ap.wts_info_ex(self.blob()[:20], 3), 1, "exactly 20 bytes carry the flags")

    def test_only_a_reachable_input_desktop_and_the_unlock_flag_mean_unlocked(self):
        self.assertFalse(ap.session_locked(lambda: (True, 1)))
        for state in ((True, 0), (True, 2), (True, 0xFFFFFFFF), (True, -1), (True, None), (True, True), (True, 1.0), (True, "1"),
                      (False, 1), (False, 0), (None, 1), (1, 1), None, (True,), "xx"):
            with self.subTest(state=state):
                self.assertTrue(ap.session_locked(lambda state=state: state))
        self.assertTrue(ap.session_locked(mock.Mock(side_effect=OSError("wts"))))
        with mock.patch.object(ap, "session_state", side_effect=OSError("x")):
            self.assertTrue(ap.session_locked())
        with mock.patch.object(ap, "session_state", return_value=(True, 1)):
            self.assertFalse(ap.session_locked())

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_the_live_query_returns_a_reachable_flag_and_an_integer(self):
        reachable, flags = ap.session_state()  # read-only local query of this session
        self.assertIsInstance(reachable, bool)
        self.assertIs(type(flags), int)


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class LegacyLaunchU1Tests(unittest.TestCase):
    def run_launch(self, marker):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        mo2 = root / "MO2"
        (mo2 / "mods").mkdir(parents=True)
        (mo2 / "profiles" / "Trial").mkdir(parents=True)
        (mo2 / "modops").mkdir()
        if marker:
            (mo2 / "modops" / "launch-restore-pending.json").write_text("{}", encoding="utf-8")
        ps = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        env = dict(os.environ, MODOPS_MO2_ROOT=str(mo2), MODOPS_LOCAL_SETTINGS=str(root / "none.json"), PSModulePath=str(ps.parent / "Modules"))
        env.pop("MODOPS_GAME_DATA", None)
        out = root / "launch"
        quote = lambda p: "'" + str(p).replace("'", "''") + "'"
        command = ("& " + quote(ROOT / "scripts/runtime/Invoke-QaLaunch.ps1") + " -ProfileName Trial -OutDir " + quote(out)
                   + " -FormalSavesBaseline " + quote(root / "baseline.json") + " -TrialReceipt " + quote(mo2 / "modops/new-installs/0123456789ab/receipt.json")
                   + " -KeepLogs -NoVision")
        done = subprocess.run([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], env=env, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=120)
        return done, out

    def test_pending_marker_refuses_a_legacy_trial_bound_launch_before_the_output_folder(self):
        done, out = self.run_launch(True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("AUTOPILOT_LAUNCH_RESTORE_PENDING", done.stdout + done.stderr)
        self.assertFalse(out.exists())
        done, out = self.run_launch(False)  # no marker: refused later, for another reason, as before
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("AUTOPILOT_LAUNCH_RESTORE_PENDING", done.stdout + done.stderr)
        self.assertFalse(out.exists())

    def test_script_keeps_bom_and_lf(self):
        raw = (ROOT / "scripts/runtime/Invoke-QaLaunch.ps1").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertIn(b"launch-restore-pending.json", raw)
        self.assertNotIn(b"Invoke-Expression", raw)


class LimitsTests(unittest.TestCase):
    def test_marker_limit_text_says_only_the_launcher_writes_it(self):
        autonomy = modops.toolkit_sibling("autonomy")
        text = autonomy.LIMITS["marker"]
        self.assertIn("Only the launcher writes it", text)
        self.assertIn("no agent or CLI command writes it", text)
        self.assertIn("procedural record, not authentication", text)


# ---------------------------------------------------------------- S5a-0b: exemption rule v1, coverage mirror, exempt set, Table P, run v3
# Everything here is synthetic: temporary folders, no real MO2 instance, game, save, baseline or known folder, no marker outside a
# throw-away instance (the launcher's role is played by the test), nothing launches and nothing is enabled.
RULE_SHA = "230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6"
RULE_DOC = ROOT / "docs/development/dedicated-instance-exemption.md"
RULE_SOURCE = ROOT / "private-evidence/reviews/autonomy-s5a-20261009/EXEMPTION-RULE-v1.md"


class RuleDocumentTests(unittest.TestCase):
    def test_the_document_bytes_hash_to_the_pinned_rule_sha_and_equal_the_frozen_source(self):
        raw = RULE_DOC.read_bytes()
        self.assertEqual(sha(raw), RULE_SHA)
        self.assertEqual(modops.EXEMPTION_RULE_SHA256, RULE_SHA)
        self.assertEqual(modops.exemption_rule_digest(ROOT), RULE_SHA)
        self.assertNotIn(b"\r", raw)
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        if RULE_SOURCE.is_file():  # local, untracked evidence: the copy is byte for byte the frozen text
            self.assertEqual(raw, RULE_SOURCE.read_bytes())
            self.assertEqual(sha(RULE_SOURCE.read_bytes()), RULE_SHA)

    def test_the_document_states_every_clause_of_rule_v1(self):
        text = RULE_DOC.read_text(encoding="utf-8")
        for phrase in ("rule v1", "autopilot_mo2_root", "modops/dedicated-instance.json", "mo2_root", "-nm-", "receipt.json",
                       "at most 16 MiB", 'catalogue.qualification == "automated-policy"', 'review.kind == "automated-policy"',
                       "review.trial_only == true", "audit_receipt_problem(..., allow_automated=True)", "profile.dir_id",
                       "LocalSaves=true", "no baseline root covers", "at most 256 profiles and 64 MiB of receipts",
                       "never applies to the profile being launched", "__MO_Saves", "owner-reviewed or hand-made profile",
                       "re-hashed before and after every launch", "formal-baseline", "refuses it", "procedural record, not authentication"):
            self.assertIn(phrase, text)

    def test_a_changed_or_missing_document_gives_another_digest_or_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(OSError):
                modops.exemption_rule_digest(root)
            doc = root.joinpath(*modops.EXEMPTION_RULE_RELATIVE)
            doc.parent.mkdir(parents=True)
            doc.write_bytes(RULE_DOC.read_bytes() + b" ")
            self.assertNotEqual(modops.exemption_rule_digest(root), RULE_SHA)
            doc.write_bytes(b"x" * ((1 << 20) + 1))
            with self.assertRaises(ValueError):
                modops.exemption_rule_digest(root)

    def test_the_shipped_policy_binds_rule_v1_and_enables_exactly_the_qs4_paths(self):
        # QS4 (owner delegation 2026-10-18): before it the shipped policy bound nothing (rule key null, every path false)
        autonomy = modops.toolkit_sibling("autonomy")
        _, policy = autonomy.load_policy(ROOT / autonomy.POLICY_PATH)
        self.assertEqual(policy["observed_launch_exemption_rule_sha256"], RULE_SHA)
        self.assertEqual(policy["observed_launch_exemption_rule_sha256"], modops.EXEMPTION_RULE_SHA256)
        self.assertEqual(policy["code_paths"], {"autopilot": True, "automated_review": True, "network_capture": True,
                                                "observed_launch": True, "localization_admission": False})


class PathMirrorTests(unittest.TestCase):
    """The spelling and device rules of Invoke-QaLaunch.ps1 (Get-QaTrialFullPath, Test-QaTrialSafeName, Assert-QaTrialPlainPath)."""

    def test_safe_names(self):
        for name in ("Saves", "__MO_Saves_a", "Trial -nm-0123456789ab", "a b", "x.y"):
            self.assertTrue(modops.qa_safe_name(name), name)
        for name in ("", " a", "a ", "a.", ".", "..", "a/b", "a\\b", "a:b", "a*", "a?", 'a"', "a<", "a>", "a|", "a\x01", "CON", "con.txt",
                     "Nul", "COM1", "lpt9.x", "AUX", "prn", None, 1):
            self.assertFalse(modops.qa_safe_name(name), repr(name))
        self.assertTrue(modops.qa_safe_name("com0"))
        self.assertTrue(modops.qa_safe_name("console"))

    def test_full_path_spelling_corpus(self):
        drive = os.path.splitdrive(tempfile.gettempdir())[0]
        good = [drive + "\\", drive + "\\a", drive + "\\a\\b\\", drive + "/a/./b/../c", drive + "\\a b\\c"]
        for text in good:
            with self.subTest(text=text):
                self.assertRegex(modops.qa_full_path(text), r"^[A-Za-z]:\\")
        self.assertEqual(modops.qa_full_path(drive + "/a/./b/../c/"), drive + "\\a\\c")
        bad = {"": "EMPTY", "  ": "EMPTY", drive + "\\a\0": "NUL", "\\\\server\\share\\x": "NOT_LOCAL_DRIVE", "//server/share": "NOT_LOCAL_DRIVE",
               drive + "\\a\\\\b": "EMPTY_COMPONENT", drive + "\\a:stream": "AMBIGUOUS_COMPONENT", drive + "\\a.": "AMBIGUOUS_COMPONENT",
               drive + "\\a ": "AMBIGUOUS_COMPONENT", drive + "\\PROGRA~1": "AMBIGUOUS_COMPONENT", drive + "\\a\\con": "AMBIGUOUS_COMPONENT",
               drive + "\\a\\b*": "AMBIGUOUS_COMPONENT", "relative\\path": "NOT_ABSOLUTE", "C:relative": "AMBIGUOUS_COMPONENT",
               drive + "\\" + "x" * 250: "TOO_LONG"}
        for text, reason in bad.items():
            with self.subTest(text=text[:40]):
                with self.assertRaises(ValueError) as caught:
                    modops.qa_full_path(text)
                self.assertEqual(str(caught.exception), reason)

    def test_device_keys_follow_the_fixed_volume_mapping(self):
        drive = os.path.splitdrive(tempfile.gettempdir())[0]
        key = modops.qa_device_key(drive + "\\Users\\x")
        self.assertRegex(key, r"^\\Device\\HarddiskVolume[0-9]+\\Users\\x$")
        self.assertTrue(modops.qa_under(key + "\\saves", key))
        self.assertTrue(modops.qa_under(key.upper(), key.lower()))
        self.assertFalse(modops.qa_under(key + "2", key))
        self.assertFalse(modops.qa_under(key, key + "\\saves"))
        for letter in ("", "1", "AB", None):
            with self.assertRaises(ValueError):
                modops.qa_device(letter)
        with mock.patch("ctypes.WinDLL") as kernel:  # a SUBST or network drive: the mapping is not one plain volume
            k = kernel.return_value
            k.QueryDosDeviceW.return_value = 8
            def fill(drive_text, buffer, size):
                buffer.value = "\\??\\C:\\x"
                return 8
            k.QueryDosDeviceW.side_effect = fill
            with self.assertRaises(ValueError) as caught:
                modops.qa_device("Z")
            self.assertEqual(str(caught.exception), "DRIVE_NOT_A_PLAIN_VOLUME")
            with self.assertRaises(ValueError) as caught:  # the spelling check proves the drive too, unless it is asked not to
                modops.qa_full_path("Z:\\a")
            self.assertEqual(str(caught.exception), "DRIVE_NOT_A_PLAIN_VOLUME")
            self.assertEqual(modops.qa_full_path("Z:\\a", device=False), "Z:\\a")
        with mock.patch("ctypes.WinDLL") as kernel:  # a plain volume mapping on a drive that is not FIXED (network, removable)
            k = kernel.return_value
            def fill_volume(drive_text, buffer, size):
                buffer.value = "\\Device\\HarddiskVolume7"
                return len(buffer.value) + 2
            k.QueryDosDeviceW.side_effect = fill_volume
            for drive_type, expected in ((3, "\\Device\\HarddiskVolume7"), (4, None), (2, None), (5, None), (1, None), (0, None)):
                k.GetDriveTypeW.return_value = drive_type
                if expected is None:
                    with self.assertRaises(ValueError) as caught:
                        modops.qa_device("Z")
                    self.assertEqual(str(caught.exception), "DRIVE_NOT_FIXED")
                else:
                    self.assertEqual(modops.qa_device("Z"), expected)

    def test_my_documents_equals_the_windows_known_folder(self):
        ps = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        done = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", "[Environment]::GetFolderPath('MyDocuments')"],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(os.path.normcase(str(modops.qa_documents_dir())), os.path.normcase(done.stdout.strip()))

    def test_an_unresolved_documents_folder_raises(self):
        autonomy = modops.toolkit_sibling("autonomy")
        for folder in (None, Path("relative")):
            with self.subTest(folder=folder), mock.patch.object(autonomy, "_known_folder", return_value=folder):
                with self.assertRaises(ValueError) as caught:
                    modops.qa_documents_dir()
                self.assertEqual(str(caught.exception), "DOCUMENTS_UNRESOLVED")

    def test_plain_path_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "a").mkdir()
            self.assertIsNone(modops.qa_plain_problem(root / "a" / "absent" / "tail"))
            link = root / "link"
            junction(self, link, root / "a")
            self.assertEqual(modops.qa_plain_problem(link), "REPARSE_POINT")
            self.assertEqual(modops.qa_plain_problem(link / "sub"), "REPARSE_POINT")
            with mock.patch.object(modops.os, "lstat", side_effect=PermissionError("denied")):
                self.assertEqual(modops.qa_plain_problem(root / "a"), "METADATA_UNREADABLE")
            real = os.lstat(root / "a")
            cloud = types.SimpleNamespace(st_mode=real.st_mode, st_file_attributes=real.st_file_attributes | 0x400000)
            with mock.patch.object(modops.os, "lstat", return_value=cloud):
                self.assertEqual(modops.qa_plain_problem(root / "a"), "CLOUD_PLACEHOLDER")


class MirrorFixture(unittest.TestCase):
    """A synthetic instance `target` with profiles, a synthetic My Games folder and baseline roots (nothing real)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.target = self.tmp / "ded" / "MO2-Autopilot"
        (self.target / "profiles").mkdir(parents=True)
        self.games = self.tmp / "docs" / "My Games" / "Skyrim Special Edition"
        self.games.mkdir(parents=True)
        self.formal = self.tmp / "formal"
        self.formal.mkdir()

    def profile(self, name, saves=True):
        folder = self.target / "profiles" / name
        (folder / "saves").mkdir(parents=True) if saves else folder.mkdir(parents=True)
        return folder

    def roots(self, *extra):
        return {"roots": [str(self.games / "Saves"), *map(str, extra)]}

    def mirror(self, baseline=None, trial=None, exempt=()):
        return modops.coverage_mirror(self.target, baseline if baseline is not None else self.roots(), trial, list(exempt), my_games=self.games)


class CoverageMirrorTests(MirrorFixture):
    """The PS-shaped corpus of Invoke-QaLaunch.ps1:405-455: Saves (present or not), every __MO_Saves*, every other profile's saves."""

    def test_an_empty_scope_is_covered_by_the_global_saves_root(self):
        result = self.mirror()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["required"], [str(self.games / "Saves")])
        self.assertEqual((result["covered"], result["exempt"], result["uncovered"]), ([str(self.games / "Saves")], [], []))

    def test_the_global_saves_folder_is_required_even_while_absent(self):
        result = self.mirror({"roots": [str(self.formal)]})
        self.assertEqual((result["code"], result["reason"], result["uncovered"]), ("RUNTIME_COVERAGE_UNCOVERED", "UNCOVERED", [str(self.games / "Saves")]))

    def test_mo_saves_folders_and_other_profiles_saves_are_required_and_the_trial_is_left_out(self):
        for name in ("__MO_Saves", "__mo_saves_two", "Other"):
            (self.games / name).mkdir()
        (self.games / "not_a_save_folder").mkdir()
        self.profile("Other")
        self.profile("Trial -nm-0123456789ab")
        self.profile("NoSaves", saves=False)
        folders = [self.games / "__MO_Saves", self.games / "__mo_saves_two", self.target / "profiles" / "Other" / "saves"]
        trial_saves = str(self.target / "profiles" / "Trial -nm-0123456789ab" / "saves")
        full = self.mirror(self.roots(*folders))  # before the trial is known it is just another profile: its saves are uncovered
        self.assertEqual((full["code"], full["uncovered"]), ("RUNTIME_COVERAGE_UNCOVERED", [trial_saves]))
        self.assertEqual(set(full["required"]), {str(self.games / "Saves"), *map(str, folders), trial_saves})
        left_out = self.mirror(self.roots(*folders), trial="Trial -nm-0123456789ab")
        self.assertTrue(left_out["ok"])
        self.assertNotIn(str(self.target / "profiles" / "Trial -nm-0123456789ab" / "saves"), left_out["required"])
        for gap in folders:
            with self.subTest(gap=gap.name):
                rest = [f for f in folders if f != gap]
                result = self.mirror(self.roots(*rest), trial="Trial -nm-0123456789ab")
                self.assertEqual((result["code"], result["uncovered"]), ("RUNTIME_COVERAGE_UNCOVERED", [str(gap)]))

    def test_a_root_may_cover_by_a_parent_but_not_by_a_string_prefix(self):
        self.profile("Other")
        covered = self.mirror({"roots": [str(self.games), str(self.target / "profiles")]})
        self.assertTrue(covered["ok"], covered)
        sibling = self.tmp / "ded" / "MO2-Autopilot2"
        near = self.mirror({"roots": [str(self.games), str(sibling)]})
        self.assertFalse(near["ok"])
        self.assertEqual(near["uncovered"], [str(self.target / "profiles" / "Other" / "saves")])

    def test_the_trials_own_saves_must_not_be_a_protected_scope(self):
        self.profile("Trial -nm-0123456789ab")
        for root in (self.target / "profiles", self.target / "profiles" / "Trial -nm-0123456789ab" / "saves", self.target):
            result = self.mirror(self.roots(root), trial="Trial -nm-0123456789ab")
            self.assertEqual((result["code"], result["reason"]), ("RUNTIME_COVERAGE_UNCOVERED", "TRIAL_SAVES_COVERED"), root)

    def test_exempt_profiles_leave_only_their_own_saves_uncovered(self):
        self.profile("Pipe -nm-0123456789ab")
        self.profile("Other")
        (self.games / "__MO_Saves").mkdir()
        row = {"profile": "Pipe -nm-0123456789ab"}
        result = self.mirror(exempt=[row])
        self.assertEqual(result["exempt"], [str(self.target / "profiles" / "Pipe -nm-0123456789ab" / "saves")])
        self.assertEqual(set(result["uncovered"]), {str(self.target / "profiles" / "Other" / "saves"), str(self.games / "__MO_Saves")})
        self.assertFalse(result["ok"])
        # an exemption never covers My Games, an unlisted profile, or the profile named differently by case
        self.assertFalse(self.mirror(exempt=[{"profile": "other"}, {"profile": "Pipe -nm-0123456789AB"}])["ok"])
        only = self.mirror(self.roots(self.target / "profiles" / "Other" / "saves", self.games / "__MO_Saves"), exempt=[row])
        self.assertTrue(only["ok"], only)

    def test_the_exempt_limit_is_a_coverage_refusal(self):
        self.profile("Pipe -nm-0123456789ab")
        rows = [{"profile": f"P{i}"} for i in range(modops.EXEMPT_MAX + 1)]
        result = self.mirror(exempt=rows)
        self.assertEqual((result["code"], result["reason"]), ("RUNTIME_COVERAGE_UNCOVERED", "EXEMPT_LIMIT"))
        self.assertTrue(self.mirror(exempt=rows[:modops.EXEMPT_MAX])["code"] != "EXEMPT_LIMIT")

    def test_baseline_root_spelling_and_scope_refusals(self):
        drive = os.path.splitdrive(str(self.tmp))[0]
        cases = {
            "no roots": ({"roots": []}, "BASELINE_HAS_NO_ROOTS"),
            "not a list": ({"roots": "x"}, "BASELINE_HAS_NO_ROOTS"),
            "relative": ({"roots": ["saves"]}, "ROOT_NOT_ABSOLUTE"),
            "forward slashes": ({"roots": [str(self.formal).replace("\\", "/")]}, "ROOT_NOT_ABSOLUTE"),
            "not a string": ({"roots": [3]}, "ROOT_NOT_ABSOLUTE"),
            "dot segments": ({"roots": [str(self.formal) + "\\.\\"]}, "ROOT_SPELLING"),
            "short name": ({"roots": [drive + "\\PROGRA~1\\saves"]}, "ROOT_AMBIGUOUS_COMPONENT"),
            "duplicate": ({"roots": [str(self.formal), str(self.formal).upper()]}, "ROOT_DUPLICATE"),
            "duplicate with trailing slash": ({"roots": [str(self.formal), str(self.formal) + "\\"]}, "ROOT_DUPLICATE"),
        }
        for name, (baseline, reason) in cases.items():
            with self.subTest(name):
                result = self.mirror(baseline)
                self.assertEqual((result["code"], result["reason"]), ("RUNTIME_PATH_NOT_PLAIN", reason), result)
        self.assertEqual(modops.coverage_mirror(self.target, None, None, [], my_games=self.games)["reason"], "BASELINE_HAS_NO_ROOTS")

    def test_junctions_and_ambiguous_names_in_the_scope_are_path_refusals_before_coverage(self):
        link = self.tmp / "linked-root"
        junction(self, link, self.formal)
        self.assertEqual(self.mirror({"roots": [str(self.games / "Saves"), str(link)]})["reason"], "ROOT_REPARSE_POINT")
        # a profile whose saves folder is a junction, and a profile with an ambiguous name
        other = self.profile("Other", saves=False)
        junction(self, other / "saves", self.formal)
        result = self.mirror()
        self.assertEqual((result["code"], result["reason"]), ("RUNTIME_PATH_NOT_PLAIN", "PROFILE_SAVES_REPARSE_POINT"))
        os.rmdir(other / "saves")
        (self.target / "profiles" / "AMBIG~1").mkdir()
        self.assertEqual(self.mirror()["reason"], "PROFILE_NAME_AMBIGUOUS")
        (self.target / "profiles" / "AMBIG~1").rmdir()
        (self.games / "__MO_Saves~1").mkdir()
        self.assertEqual(self.mirror()["reason"], "MY_GAMES_NAME_AMBIGUOUS")

    def test_my_games_chain_and_missing_documents(self):
        link = self.tmp / "games-link"
        junction(self, link, self.games)
        result = modops.coverage_mirror(self.target, self.roots(), None, [], my_games=link)
        self.assertEqual((result["code"], result["reason"]), ("RUNTIME_PATH_NOT_PLAIN", "MY_GAMES_REPARSE_POINT"))
        with mock.patch.object(modops, "qa_documents_dir", return_value=self.tmp / "docs"):
            self.assertTrue(modops.coverage_mirror(self.target, self.roots(), None, [])["ok"])
        with mock.patch.object(modops, "qa_documents_dir", side_effect=ValueError("DOCUMENTS_UNRESOLVED")):
            self.assertEqual(modops.coverage_mirror(self.target, self.roots(), None, [])["code"], "RUNTIME_PATH_NOT_PLAIN")

    def test_the_scope_is_read_only(self):
        self.profile("Other")
        before = sorted(str(p) for p in self.tmp.rglob("*"))
        self.mirror()
        self.assertEqual(sorted(str(p) for p in self.tmp.rglob("*")), before)


class ExemptFixture(unittest.TestCase):
    """A genuine pipeline trial profile (a real installer receipt) in a synthetic instance that stands in for the dedicated one."""

    def setUp(self):
        self.inst = pipe.InstallAuditTests("test_pipeline_through_install_and_audit_including_required_only")
        self.inst.setUp()
        self.addCleanup(self.inst.doCleanups)
        with contextlib.redirect_stdout(io.StringIO()):
            self.inst.prepare()
            self.receipt = self.inst.install()
        self.target = self.inst.mo2.resolve()
        self.name, self.iid = self.receipt["profile"]["name"], self.receipt["install_id"]
        self.profile = self.target / "profiles" / self.name
        self.receipt_path = self.inst.receipt_path
        self.original = self.receipt_path.read_bytes()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.games, self.real = self.tmp / "docs" / "My Games" / "Skyrim Special Edition", self.tmp / "real-mo2"
        self.games.mkdir(parents=True)
        self.real.mkdir()
        self.roots = [str(self.games / "Saves")]
        (self.profile / "saves").mkdir(exist_ok=True)
        (self.profile / "settings.ini").write_text("[General]\nLocalSaves=true\n", encoding="utf-8")
        self.marker_ok, self.use_real, real_check = {"ok": True}, False, modops.dedicated_check
        for patch in (mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.target)), mock.patch.object(modops, "DEFAULT_MO2", str(self.real)),
                      mock.patch.object(modops, "dedicated_check", side_effect=lambda *a, **k: real_check(*a, **k) if self.use_real else self.marker_ok)):
            patch.start()
            self.addCleanup(patch.stop)

    def exempt(self, trial=None, roots=None):
        return modops.exempt_set(self.target, self.roots if roots is None else roots, trial)

    def write(self, doc):
        self.receipt_path.write_text(json.dumps(doc) if not isinstance(doc, str) else doc, encoding="utf-8")

    def settings(self, text):
        (self.profile / "settings.ini").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def assertExempt(self, result):
        self.assertEqual([r["profile"] for r in result["exempt"]], [self.name], result)
        self.assertIsNone(result["problem"])

    def assertNotExempt(self, result):
        self.assertEqual(result, {"exempt": [], "problem": None})


def case_variants(name, iid):
    """The case variants of a profile name that must not be exempt: the name with every letter's case swapped, and, when the install id has a letter, its id in upper case.
    Every one differs from the name, whatever the hash-derived id is: an all-digit id (about 0.36 % of the ids) leaves `iid.upper()` a no-op (F-0a-6)."""
    variants = [name.swapcase()]
    if iid.upper() != iid:
        variants.append(name.replace(iid, iid.upper()))
    return variants


class CaseVariantTests(unittest.TestCase):
    def test_the_case_variants_of_a_name_always_differ_from_it(self):
        for iid in ("331101943363", "0123456789ab", "abcdefabcdef", "000000000000"):
            name = f"Automated -nm-{iid}"
            with self.subTest(iid=iid):
                variants = case_variants(name, iid)
                self.assertTrue(variants and all(variant != name for variant in variants), variants)
        self.assertEqual(len(case_variants("Automated -nm-0123456789ab", "0123456789ab")), 2, "an id with a letter keeps its own upper-case variant")


class ExemptSetTests(ExemptFixture):
    def test_a_genuine_trial_profile_is_exempt_with_its_receipt_and_folder_identity(self):
        result = self.exempt()
        self.assertExempt(result)
        identity = os.lstat(self.profile)
        self.assertEqual(result["exempt"], [{"profile": self.name, "receipt": f"modops/new-installs/{self.iid}/receipt.json",
                                             "receipt_sha256": sha(self.original), "dir_id": [str(identity.st_dev), str(identity.st_ino)]}])
        self.assertTrue(all(isinstance(v, str) and v.isdigit() for v in result["exempt"][0]["dir_id"]))
        before = sorted(str(p) for p in self.target.rglob("*"))
        self.exempt()
        self.assertEqual(sorted(str(p) for p in self.target.rglob("*")), before, "the scan is read-only")

    def test_clause_1_the_instance_must_be_separate_and_carry_a_valid_marker(self):
        for name, setting in (("real instance is the target", self.target), ("real instance contains it", self.target.parent),
                              ("real instance lies inside it", self.target / "mods")):
            with self.subTest(name), mock.patch.object(modops, "DEFAULT_MO2", str(setting)):
                self.assertNotExempt(self.exempt())
        for root in (self.target / "mods", self.target.parent, self.target):
            with self.subTest(root=root.name):
                self.assertNotExempt(self.exempt(roots=[*self.roots, str(root)]))
        self.marker_ok = {"ok": False}
        self.assertNotExempt(self.exempt())
        self.marker_ok = {"ok": True}
        self.assertExempt(self.exempt())

    def test_without_a_marker_nothing_is_exempt(self):
        self.use_real = True  # the real P3/P4/P8 rows: the instance is the configured one but carries no launcher-written marker
        self.assertNotExempt(self.exempt())
        self.use_real = False
        self.assertExempt(self.exempt())

    def test_clause_2_name_receipt_location_and_size(self):
        variants = case_variants(self.name, self.iid)
        self.assertTrue(variants)
        for variant in variants:
            self.assertNotEqual(variant, self.name, "a case variant is not the name itself, also when the install id has no letter")
        for name in ("Hand made", *variants, self.name[:-1], "x" + self.name.replace(" -nm-", "-nm-")):
            with self.subTest(name=name):
                moved = self.target / "profiles" / name
                self.profile.rename(moved)
                try:
                    self.assertNotExempt(self.exempt())
                finally:
                    moved.rename(self.profile)
        self.assertExempt(self.exempt())
        self.receipt_path.rename(self.receipt_path.with_name("receipt.json.aside"))
        self.assertNotExempt(self.exempt())
        self.receipt_path.with_name("receipt.json.aside").rename(self.receipt_path)
        self.assertExempt(self.exempt())
        with mock.patch.object(modops, "EXEMPT_RECEIPT_LIMIT", len(self.original) - 1):
            self.assertNotExempt(self.exempt())
        with mock.patch.object(modops, "EXEMPT_RECEIPT_LIMIT", len(self.original)):
            self.assertExempt(self.exempt())
        self.receipt_path.unlink()
        self.receipt_path.mkdir()
        self.assertNotExempt(self.exempt())
        self.receipt_path.rmdir()
        self.receipt_path.write_bytes(self.original)

    def test_clause_3_the_receipt_must_be_an_automated_policy_receipt_of_this_profile(self):
        good = json.loads(self.original)
        other = str(self.tmp / "OtherMO2")
        mutate = {
            "owner-reviewed qualification": dict(good, catalogue=dict(good["catalogue"], qualification="owner-reviewed")),
            "review kind": dict(good, review=dict(good["review"], kind="owner")),
            "review not trial only": dict(good, review=dict(good["review"], trial_only=False)),
            "review trial_only is 1": dict(good, review=dict(good["review"], trial_only=1)),
            "no review": {k: v for k, v in good.items() if k != "review"},
            "extra key": dict(good, extra=1),
            "foreign target": dict(good, target=dict(good["target"], mo2=other)),
            "foreign install id": dict(good, install_id="0123456789ab"),
            "another trial label": dict(good, trial="Other trial"),
            "another profile name": dict(good, profile=dict(good["profile"], name=self.name + "x")),
            "another profile identity": dict(good, profile=dict(good["profile"], dir_id=[1, 2])),
            "not an object": [1],
            "partial": dict(good, status="PARTIAL"),
        }
        for name, doc in mutate.items():
            with self.subTest(name):
                self.write(doc)
                self.assertNotExempt(self.exempt())
        for text in ("{", self.original.decode("utf-8").replace('"status"', '"status": "COMPLETE", "status"', 1),
                     self.original.decode("utf-8").replace('"attempt"', '"x": NaN, "attempt"', 1)):
            with self.subTest(text=text[:20]):
                self.write(text)
                self.assertNotExempt(self.exempt())
        self.receipt_path.write_bytes(self.original)
        self.assertExempt(self.exempt())

    def test_clause_3_explicit_checks_hold_even_when_the_receipt_audit_is_satisfied(self):
        good = json.loads(self.original)
        mutate = {
            "owner-reviewed qualification": dict(good, catalogue=dict(good["catalogue"], qualification="owner-reviewed")),
            "another qualification": dict(good, catalogue=dict(good["catalogue"], qualification="Automated-Policy")),
            "review kind": dict(good, review=dict(good["review"], kind="owner")),
            "review not trial only": dict(good, review=dict(good["review"], trial_only=False)),
            "review trial_only is 1": dict(good, review=dict(good["review"], trial_only=1)),
            "another trial label": dict(good, trial="Other trial"),
            "another profile name": dict(good, profile=dict(good["profile"], name=self.name + "x")),
            "another profile identity": dict(good, profile=dict(good["profile"], dir_id=[1, 2])),
        }
        with mock.patch.object(modops, "audit_receipt_problem", return_value=None):
            self.assertExempt(self.exempt())  # the audit is out of the way: the clauses below are the only detectors
            for name, doc in mutate.items():
                with self.subTest(name):
                    self.write(doc)
                    self.assertNotExempt(self.exempt())
            self.receipt_path.write_bytes(self.original)
            self.assertExempt(self.exempt())

    def test_clause_3_a_replaced_profile_folder_has_another_identity(self):
        aside = self.profile.with_name(self.profile.name + ".aside")
        shutil.copytree(self.profile, aside)
        shutil.rmtree(self.profile)
        aside.rename(self.profile)  # the same files in another folder object
        self.assertNotExempt(self.exempt())

    def test_clause_4_owner_profiles_and_local_saves(self):
        for rules in ({"formal_profile": self.name, "qa_profile": "Q"}, {"formal_profile": "F", "qa_profile": self.name.upper()}):
            with self.subTest(rules=rules), mock.patch.object(modops, "load_rules", return_value=rules):
                self.assertNotExempt(self.exempt())
        with mock.patch.object(modops, "load_rules", return_value={"formal_profile": "F", "qa_profile": "Q"}):
            self.assertExempt(self.exempt())
        for name, text in (("false", "[General]\nLocalSaves=false\n"), ("absent key", "[General]\nOther=1\n"), ("wrong section", "[Other]\nLocalSaves=true\n"),
                           ("true then false", "[General]\nLocalSaves=true\nLocalSaves=false\n"), ("empty", ""),
                           ("yes is not true", "[General]\nLocalSaves=yes\n"), ("invalid utf-8", b"[General]\nLocalSaves=true\n\xff\xfe")):
            with self.subTest(name):
                self.settings(text)
                self.assertNotExempt(self.exempt())
        for name, text in (("false then true", "[General]\nLocalSaves=false\nLocalSaves=true\n"), ("case", "﻿[general]\r\nlocalsaves = TRUE\r\n"),
                           ("comments", "; c\n# d\n[General]\nLocalSaves=true\n[Other]\nLocalSaves=false\n")):
            with self.subTest(name):
                self.settings(text)
                self.assertExempt(self.exempt())
        (self.profile / "settings.ini").unlink()
        self.assertNotExempt(self.exempt())

    def test_clause_5_a_covered_saves_folder_is_not_exempt(self):
        with mock.patch.object(modops, "dedicated_overlap", return_value=False):  # clause 1 would refuse such a root first
            self.assertNotExempt(self.exempt(roots=[*self.roots, str(self.target / "profiles")]))
            self.assertNotExempt(self.exempt(roots=[*self.roots, str(self.profile / "saves")]))
            self.assertExempt(self.exempt(roots=[*self.roots, str(self.target / "profiles" / "Fresh")]))

    def test_the_launching_profile_other_profiles_and_missing_saves_are_never_exempt(self):
        self.assertNotExempt(self.exempt(trial=self.name))
        shutil.rmtree(self.profile / "saves")
        self.assertNotExempt(self.exempt())  # nothing to exempt without a saves folder
        (self.profile / "saves").mkdir()
        hand = self.target / "profiles" / "Hand made"
        (hand / "saves").mkdir(parents=True)
        (hand / "settings.ini").write_text("[General]\nLocalSaves=true\n", encoding="utf-8")
        self.assertExempt(self.exempt())  # the hand-made profile has no receipt: only the pipeline's trial is exempt

    def test_clause_6_limits(self):
        for limit in (0,):
            with self.subTest(limit=limit), mock.patch.object(modops, "EXEMPT_MAX", limit):
                self.assertEqual(self.exempt(), {"exempt": [], "problem": {"reason": "EXEMPT_LIMIT"}})
        with mock.patch.object(modops, "EXEMPT_MAX", 1):
            self.assertExempt(self.exempt())
        with mock.patch.object(modops, "EXEMPT_RECEIPT_TOTAL", len(self.original) - 1):
            self.assertEqual(self.exempt(), {"exempt": [], "problem": {"reason": "EXEMPT_LIMIT"}})
        with mock.patch.object(modops, "EXEMPT_RECEIPT_TOTAL", len(self.original)):
            self.assertExempt(self.exempt())
        self.assertEqual((modops.EXEMPT_MAX, modops.EXEMPT_RECEIPT_TOTAL, modops.EXEMPT_RECEIPT_LIMIT), (256, 64 << 20, 16 << 20))

    def test_a_deadline_stops_the_scan(self):
        def expired():
            raise ap.Stop("CAP_REACHED", "CAP_REACHED", 3)
        with self.assertRaises(ap.Stop):
            modops.exempt_set(self.target, self.roots, None, tick=expired)


class ObservedFixture(apt.ProtectionFixture):
    """A run that asks for an observed launch, against a synthetic dedicated instance `self.ded` (the launcher's marker is written by the
    test) and the fixture's own MO2 standing in for the owner's real instance. No real instance, save, baseline or known folder is read."""
    REQUEST = {"observed_launch": True}

    def setUp(self):
        super().setUp()
        self.honoured = {k: {"honoured": True, "reason": "synthetic"} for k in ("autopilot", "automated_review", "network_capture", "observed_launch")}
        self.steam = True
        self.documents = self.root / "documents"
        self.games = self.documents / "My Games" / "Skyrim Special Edition"
        self.games.mkdir(parents=True)
        (self.games / "SkyrimPrefs.ini").write_bytes(apt.S5A_PREFS)  # S5a-PREFS: the trial seed copies the owner's global prefs
        self.game_root = self.game_data.parent
        (self.game_root / "skse64_loader.exe").write_bytes(b"skse")
        self.rule_doc = self.toolkit / "docs" / "development" / "dedicated-instance-exemption.md"
        self.rule_doc.parent.mkdir(parents=True)
        shutil.copyfile(RULE_DOC, self.rule_doc)
        def snapshot():
            return {"policy_sha256": ap.digest(ap.canonical(self.policy)), "consent_sha256": "c" * 64, "code_paths": copy.deepcopy(self.honoured)}
        for patch in (mock.patch.object(apt.pipeline.autonomy, "status", side_effect=snapshot),
                      mock.patch.object(apt.pipeline.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64}),
                      mock.patch.object(modops, "qa_documents_dir", return_value=self.documents),
                      mock.patch.object(modops, "DEDICATED_TOOLKIT_ROOT", self.toolkit),
                      mock.patch.object(ap, "steam_alive", side_effect=lambda: self.steam)):
            patch.start()
            self.addCleanup(patch.stop)
        self.build()

    def build(self):
        """(Re)create the dedicated instance, the formal baseline, the policy binding and the launcher's marker."""
        self.ded = self.root / "dedicated" / "MO2-Autopilot"
        shutil.rmtree(self.ded.parent, ignore_errors=True)
        for rel, data in {"ModOrganizer.exe": b"mo2", "uibase.dll": b"ui", "usvfs_x64.dll": b"vfs", "plugins/a.py": b"x = 1", "dlls/d.dll": b"d",
                          "platforms/q.dll": b"q", "portable.txt": b""}.items():
            path = self.ded / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for sub in ("mods", "profiles", "modops"):
            (self.ded / sub).mkdir()
        self.write_ini()
        self.baseline_roots = [str(self.games / "Saves")]
        self.write_baseline()
        self.policy["observed_launch_exemption_rule_sha256"] = modops.EXEMPTION_RULE_SHA256
        for patch in (mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.ded)),):
            patch.start()
            self.addCleanup(patch.stop)
        self.mark()

    def write_baseline(self):
        self.configure_baseline({"roots": self.baseline_roots, "count": 0, "files": []})

    def write_ini(self, extra="", skse=True, settings="", general=""):
        game = str(self.game_root).replace("\\", "\\\\")
        exe = ""
        if skse:
            exe = ("\n[customExecutables]\nsize=1\n1\\title=SKSE\n1\\binary=" + str(self.game_root / "skse64_loader.exe").replace("\\", "/")
                   + "\n1\\arguments=\n1\\workingDirectory=\n")
        text = f"[General]\ngamePath=@ByteArray({game}){general}\n" + (f"[Settings]\n{settings}\n" if settings else "") + exe + extra
        (self.ded / "ModOrganizer.ini").write_text(text, encoding="utf-8", newline="\n")

    def mark(self):
        result = modops.dedicated_check(self.ded, for_mark=True)
        self.assertTrue(result["ok"], result["failure"])
        (self.ded / "modops" / "dedicated-instance.json").write_text(json.dumps(result["marker"]), encoding="utf-8")
        return result["marker"]

    def inspect_preflight(self, **kwargs):
        kwargs.setdefault("target", self.ded)
        kwargs.setdefault("runtime_request", dict(self.REQUEST))
        return super().inspect_preflight(**kwargs)

    def refusal(self, **kwargs):
        p = self.inspect_preflight(**kwargs)
        self.assertIsNone(p.runtime_plan, p.runtime_plan)
        self.assertIsNotNone(p.runtime_refusal)
        return p.runtime_refusal

    def sync_policy(self):
        """The policy file a run binds (inspect_preflight writes it too): the fixture's current policy."""
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))

    def run_entry(self, **kwargs):
        kwargs.setdefault("observed_launch", True)
        self.sync_policy()
        return ap.run_downloads(kwargs.pop("run", self.run), self.downloads, kwargs.pop("target", self.ded), "Synthetic", "1.6.1170", **kwargs)

    def journal_doc(self, run=None):
        return json.loads(((run or self.run) / "run.json").read_bytes())

    def make(self, *parts):
        path = self.ded.joinpath(*parts)
        path.mkdir(parents=True)
        if parts[0] in ("overwrite", "webcache", "crashDumps"):
            (path / "f").write_bytes(b"x")

    def junction(self, link, dest):
        """A directory junction (made without a child process, which the fixture mocks); `link` must not exist yet, `dest` may be missing."""
        import _winapi
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "Skyrim Special Edition").mkdir(exist_ok=True)
        if link.exists():
            shutil.rmtree(link)
        _winapi.CreateJunction(str(dest), str(link))
        self.addCleanup(lambda: os.rmdir(link) if os.path.isjunction(link) else None)

    def read_evidence(self, rel, run=None):
        return json.loads(((run or self.run) / rel).read_bytes())


class TableP1Tests(ObservedFixture):
    """P0 and P1: before the run exists, and the observed_launch authority is never inferred from the other three."""

    def test_the_default_policy_state_refuses_with_a_null_key(self):
        self.policy["observed_launch_exemption_rule_sha256"] = None
        exc = self.stopped("AUTONOMY_DISABLED", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code, exc.details), ("AUTONOMY_DISABLED", 3, {"observed_launch": "EXEMPTION_RULE_UNBOUND"}))

    def test_p1_details_name_the_three_paths_or_only_observed_launch(self):
        for name in ("autopilot", "automated_review", "network_capture"):
            self.honoured[name] = {"honoured": False, "reason": "CODE_PATH_DISABLED"}
        exc = self.stopped("AUTONOMY_DISABLED", self.inspect_preflight)  # the existing three-path check runs first and is unchanged
        self.assertEqual(exc.details, dict.fromkeys(("autopilot", "automated_review", "network_capture"), "CODE_PATH_DISABLED"))
        self.honoured["observed_launch"] = {"honoured": False, "reason": "CONSENT_NOT_GRANTED"}
        exc = self.stopped("AUTONOMY_DISABLED", self.inspect_preflight)
        self.assertEqual(set(exc.details), {"autopilot", "automated_review", "network_capture"})
        for name in ("autopilot", "automated_review", "network_capture"):
            self.honoured[name] = {"honoured": True, "reason": "ENABLED"}
        exc = self.stopped("AUTONOMY_DISABLED", self.inspect_preflight)
        self.assertEqual((exc.terminal, exc.exit_code, exc.details), ("AUTONOMY_DISABLED", 3, {"observed_launch": "CONSENT_NOT_GRANTED"}))
        del self.honoured["observed_launch"]
        self.assertEqual(self.stopped("AUTONOMY_DISABLED", self.inspect_preflight).details, {"observed_launch": "MISSING"})
        self.honoured["observed_launch"] = {"honoured": "yes", "reason": "ENABLED"}  # exactly True only
        self.stopped("AUTONOMY_DISABLED", self.inspect_preflight)

    def test_the_rule_key_the_constant_and_the_document_must_name_one_rule(self):
        self.assertIsNotNone(self.inspect_preflight().runtime_plan)
        cases = {"EXEMPTION_RULE_UNBOUND": None, "EXEMPTION_RULE_POLICY_MISMATCH": "a" * 64}
        for reason, key in cases.items():
            with self.subTest(reason):
                self.policy["observed_launch_exemption_rule_sha256"] = key
                self.assertEqual(self.stopped("AUTONOMY_DISABLED", self.inspect_preflight).details, {"observed_launch": reason})
        self.policy["observed_launch_exemption_rule_sha256"] = modops.EXEMPTION_RULE_SHA256
        self.rule_doc.write_bytes(self.rule_doc.read_bytes() + b"\n")
        self.assertEqual(self.stopped("AUTONOMY_DISABLED", self.inspect_preflight).details, {"observed_launch": "EXEMPTION_RULE_DOCUMENT_MISMATCH"})
        self.rule_doc.unlink()
        self.assertEqual(self.stopped("AUTONOMY_DISABLED", self.inspect_preflight).details, {"observed_launch": "EXEMPTION_RULE_DOCUMENT_MISMATCH"})
        shutil.copyfile(RULE_DOC, self.rule_doc)
        with mock.patch.object(modops, "EXEMPTION_RULE_SHA256", "b" * 64):  # a changed constant makes the key stale too
            self.assertEqual(self.stopped("AUTONOMY_DISABLED", self.inspect_preflight).details, {"observed_launch": "EXEMPTION_RULE_POLICY_MISMATCH"})

    def test_an_unflagged_preflight_never_looks_at_the_rule_or_the_dedicated_instance(self):
        self.policy["observed_launch_exemption_rule_sha256"] = None
        self.honoured["observed_launch"] = {"honoured": False, "reason": "CODE_PATH_DISABLED"}
        shutil.rmtree(self.ded)
        with mock.patch.object(ap, "observed_launch_table", side_effect=AssertionError("Table P is for a requested launch only")):
            p = self.inspect_preflight(target=self.mo2, runtime_request=None)
        self.assertIsNone(p.runtime_request)
        self.assertEqual(p.observed["schema"], "modops.autopilot-preflight.v2")
        self.assertNotIn("runtime_plan", p.observed)

    def test_the_request_is_exactly_one_true_flag_and_never_a_series_member(self):
        for bad in ({}, {"observed_launch": False}, {"observed_launch": 1}, {"observed_launch": True, "x": 1}, {"other": True}, [True], "yes"):
            with self.subTest(bad=bad):
                self.stopped("AUTOPILOT_INPUT_INVALID", lambda: self.inspect_preflight(runtime_request=bad))
        spent = dict.fromkeys(("network_requests", "network_bytes", "nexus_requests", "disk_bytes"), 0)
        self.assertEqual(self.stopped("AUTOPILOT_ARGS_CONFLICT", lambda: self.inspect_preflight(series_spent=spent)).exit_code, 1)

    def test_the_entry_point_takes_only_a_real_boolean_flag(self):
        self.sync_policy()
        before = apt.tree(self.root)
        for bad in (1, "yes", None, [True]):
            with self.subTest(bad=bad):
                result = self.run_entry(observed_launch=bad)
                self.assertEqual((result["phase"], result["code"], result["exit"]), ("REFUSED", "AUTOPILOT_INPUT_INVALID", 1))
        self.assertEqual(apt.tree(self.root), before)

    def test_p0_refuses_before_the_run_exists_and_writes_nothing(self):
        spent = dict.fromkeys(("network_requests", "network_bytes", "nexus_requests", "disk_bytes"), 0)
        self.sync_policy()
        before = apt.tree(self.root)
        result = self.run_entry(series_spent=spent, report=self.root / "summary.json")
        self.assertEqual((result["phase"], result["terminal"], result["exit"], result["code"]), ("REFUSED", "HARD_STOP", 1, "AUTOPILOT_ARGS_CONFLICT"))
        self.assertEqual(result["summary"], "NOT_WRITTEN")
        self.assertEqual(apt.tree(self.root), before)
        self.assertIn("AUTOPILOT_ARGS_CONFLICT", ap.SUMMARY_CODES)
        self.stopped("AUTOPILOT_INPUT_INVALID", lambda: ap.RunJournal.create(
            self.run, ap.api.toolkit_sibling("autonomy").status(), self.policy_tuple(), self.inputs, preflight=lambda: None, check=lambda: None,
            runtime_request={"observed_launch": 1}))

    def policy_tuple(self):
        return (ap.canonical(self.policy), self.policy)

    def test_p1_through_the_entry_point_writes_nothing(self):
        self.policy["observed_launch_exemption_rule_sha256"] = None
        self.sync_policy()
        before = apt.tree(self.root)
        result = self.run_entry(report=self.root / "summary.json")
        self.assertEqual((result["phase"], result["terminal"], result["exit"], result["code"]), ("REFUSED", "AUTONOMY_DISABLED", 3, "AUTONOMY_DISABLED"))
        self.assertEqual(result["details"], {"observed_launch": "EXEMPTION_RULE_UNBOUND"})
        self.assertEqual(apt.tree(self.root), before)


class TablePRowTests(ObservedFixture):
    """Table P rows P2 to P24 against a synthetic dedicated instance: one subTest per row, first match wins."""

    def settings_patch(self, stack, name, value):
        stack.enter_context(mock.patch.object(modops, name, value))

    def cases(self):
        missing = modops.MissingSetting("E", "k")
        other_saves = self.ded / "profiles" / "Other" / "saves"
        return [
            ("P2", "RUNTIME_PLATFORM_UNSUPPORTED", lambda s: s.enter_context(mock.patch.object(ap, "RUNTIME_PLATFORM", "linux"))),
            ("P3", "RUNTIME_DEDICATED_NOT_CONFIGURED", lambda s: self.settings_patch(s, "AUTOPILOT_MO2_ROOT", missing)),
            ("P4", "RUNTIME_TARGET_NOT_DEDICATED", lambda s: self.settings_patch(s, "AUTOPILOT_MO2_ROOT", str(self.root / "elsewhere"))),
            ("P5", "RUNTIME_SETTING_MISSING", lambda s: self.settings_patch(s, "DEFAULT_MO2", missing)),
            ("P5", "RUNTIME_SETTING_MISSING", lambda s: self.settings_patch(s, "GAME_DATA", missing)),
            ("P6", "RUNTIME_TARGET_IS_REAL_INSTANCE", lambda s: self.settings_patch(s, "DEFAULT_MO2", str(self.ded.parent))),
            ("P6", "RUNTIME_TARGET_IS_REAL_INSTANCE", lambda s: self.settings_patch(s, "DEFAULT_MO2", str(self.ded / "mods"))),
            ("P8", "RUNTIME_DEDICATED_MARKER_INVALID", lambda s: (self.ded / "modops" / "dedicated-instance.json").unlink()),
            ("P8", "RUNTIME_DEDICATED_MARKER_INVALID", lambda s: (self.ded / "modops" / "dedicated-instance.json").write_text("{}", encoding="utf-8")),
            ("P9", "RUNTIME_PORTABLE_UNPROVEN", lambda s: (self.ded / "portable.txt").write_bytes(b"changed")),
            ("P10", "RUNTIME_PROGRAM_CHANGED", lambda s: (self.ded / "ModOrganizer.exe").write_bytes(b"patched")),
            ("P11", "RUNTIME_TARGET_HOLDS_FORMAL_SAVES", lambda s: (other_saves.mkdir(parents=True), self.formal_root(other_saves))),
            ("P12", "RUNTIME_TARGET_HAS_OWNER_PROFILE", lambda s: self.make("profiles", modops.load_rules()["qa_profile"].upper())),
            ("P13", "RUNTIME_MO2_PATHS_CUSTOM", lambda s: self.write_ini(settings="download_directory=D:/x")),
            ("P13", "RUNTIME_MO2_PATHS_CUSTOM", lambda s: self.write_ini(settings="use_steam_to_start=true")),
            ("P14", "RUNTIME_GAME_DATA_MISMATCH", lambda s: self.settings_patch(s, "GAME_DATA", str(self.root / "Other" / "Data"))),
            ("P15", "RUNTIME_SKSE_EXECUTABLE_INVALID", lambda s: self.write_ini(skse=False)),
            ("P16", "RUNTIME_DEDICATED_INSTANCE_IMPURE", lambda s: self.make("mods", "Stray Mod")),
            ("P16", "RUNTIME_DEDICATED_INSTANCE_IMPURE", lambda s: self.make("profiles", "Mine", "saves")),
            ("P17", "RUNTIME_INSTANCE_NOT_CLEAN", lambda s: self.make("overwrite", "x")),
            ("P17", "RUNTIME_INSTANCE_NOT_CLEAN", lambda s: self.make("crashDumps", "x")),
            ("P18", "RUNTIME_FORMAL_BASELINE_MISSING", lambda s: shutil.rmtree(self.toolkit / "private-evidence")),  # a bundle with no baseline
            ("P19", "RUNTIME_PATH_NOT_PLAIN", lambda s: setattr(self, "run", self.root / ("r" * 190))),
            ("P19", "RUNTIME_PATH_NOT_PLAIN", lambda s: s.enter_context(mock.patch.object(modops, "qa_documents_dir", side_effect=ValueError("DOCUMENTS_UNRESOLVED")))),
            ("P20", "RUNTIME_COVERAGE_UNCOVERED", lambda s: self.replace_roots([self.root / "other-saves"])),
            ("P21", "CAP_REACHED", lambda s: self.policy["caps"].update(stage_wall_seconds=ap.RUNTIME_STAGE_MIN - 1)),
            ("P22", "RUNTIME_ENVIRONMENT_TOO_LARGE", lambda s: s.enter_context(mock.patch.dict(os.environ, {f"BIG{i}": "x" * 12000 for i in range(3)}))),
            ("P23", "STEAM_NOT_RUNNING", lambda s: setattr(self, "steam", False)),
        ]

    def formal_root(self, path):
        self.baseline_roots.append(str(path))
        self.write_baseline()

    def replace_roots(self, roots):
        self.baseline_roots = [str(r) for r in roots]
        self.write_baseline()

    def test_a_passing_table_freezes_one_plan_in_preflight_evidence_v3(self):
        p = self.inspect_preflight()
        self.assertIsNone(p.runtime_refusal)
        plan = p.runtime_plan
        marker = json.loads((self.ded / "modops" / "dedicated-instance.json").read_bytes())
        self.assertEqual(plan, {
            "requested": True, "launch_follows": True,
            "dedicated": {"root": str(p.target), "root_id": marker["root_id"], "marker_sha256": sha((self.ded / "modops" / "dedicated-instance.json").read_bytes()),
                          "portable_sha256": marker["portable_sha256"], "program_sha256": marker["program"]["sha256"], "real_instance": str(self.mo2)},
            "exempt": [], "coverage": "OK", "rule_sha256": modops.EXEMPTION_RULE_SHA256,
            "mo2_ini": {"sha256": sha((self.ded / "ModOrganizer.ini").read_bytes()), "bytes": len((self.ded / "ModOrganizer.ini").read_bytes())}})
        self.assertEqual(p.observed["schema"], "modops.autopilot-preflight.v3")
        self.assertEqual(p.observed["runtime_plan"], plan)
        with mock.patch.object(ap, "observed_launch_table", side_effect=AssertionError("the plan is frozen once and never recomputed")):
            self.assertEqual(ap.PreflightEvidence.observation(p), p.observed)
        ap.runtime_plan_check(plan, p.inputs)
        self.assertEqual(set(p.observed) - {"runtime_plan"}, set(self.inspect_preflight(runtime_request=None).observed))

    def test_each_row_refuses_with_its_own_fixed_code(self):
        for row, code, change in self.cases():
            with self.subTest(row=row, code=code, line=change.__code__.co_firstlineno):
                self.build()
                self.steam, self.run = True, self.root / "run"
                self.policy["caps"]["stage_wall_seconds"] = 7200
                with contextlib.ExitStack() as stack:
                    change(stack)
                    refusal = self.refusal()
                self.assertEqual((refusal["row"], refusal["code"]), (row, code), refusal)
                self.assertEqual(refusal["code"], ap.TABLE_P[row])
                expected = ("CAP_REACHED", 3) if row == "P21" else ("DEFER", 4) if row == "P23" else ("HARD_STOP", 1)
                self.assertEqual((refusal["terminal"], refusal["exit"]), expected)
                self.assertEqual(refusal["details"], {"bound": "stage_wall_seconds", "limit": ap.RUNTIME_STAGE_MIN} if row == "P21" else None)
                self.assertRegex(refusal["code"], r"^[A-Z][A-Z0-9_]{0,63}$")
                self.assertLessEqual(len(refusal["paths"]), 256)
                self.assertLessEqual(len(refusal["codes"]), 64)
        self.build()
        self.steam, self.run = True, self.root / "run"
        self.assertIsNotNone(self.inspect_preflight().runtime_plan)

    def test_the_first_matching_row_wins(self):
        self.make("overwrite", "x")                          # P17
        (self.ded / "portable.txt").write_bytes(b"changed")  # P9
        self.assertEqual(self.refusal()["row"], "P9")
        (self.ded / "portable.txt").write_bytes(b"")
        self.steam = False                                   # P23
        self.assertEqual(self.refusal()["row"], "P17")
        shutil.rmtree(self.ded / "overwrite")
        self.replace_roots([self.root / "other-saves"])      # P20 before P23
        self.assertEqual(self.refusal()["row"], "P20")
        self.replace_roots([self.games / "Saves"])
        self.assertEqual(self.refusal()["row"], "P23")

    def test_p19_path_mirrors(self):
        # the predicted OutDir is limited to 200 characters
        probe = ap.predicted_launch_paths(types.SimpleNamespace(run=self.root / "q", target=self.ded))
        self.assertEqual([label for label, _, _ in probe], ["OUT_DIR", "RECEIPT", "LAUNCH_INPUTS"])
        base = len(str(probe[0][1])) - 1
        for width, ok in ((200 - base, True), (201 - base, False)):
            with self.subTest(width=width):
                run = self.root / ("r" * width)
                if ok:
                    self.assertIsNotNone(self.inspect_preflight(run=run).runtime_plan)
                else:
                    refusal = self.refusal(run=run)
                    self.assertEqual((refusal["row"], refusal["code"], refusal["codes"]), ("P19", "RUNTIME_PATH_NOT_PLAIN", ["TOO_LONG"]))
        # a junction in the My Games chain is refused earlier still, by the preflight's own formal-save path guard (the mirror itself is
        # covered by CoverageMirrorTests)
        self.junction(self.documents / "My Games", self.root / "real-games")
        self.stopped("FORMAL_SAVE_PROTECTION_FAILED", self.inspect_preflight)
        os.rmdir(self.documents / "My Games")
        self.games.mkdir(parents=True)
        # Documents that cannot be resolved
        with mock.patch.object(modops, "qa_documents_dir", side_effect=ValueError("DOCUMENTS_UNRESOLVED")):
            refusal = self.refusal()
            self.assertEqual((refusal["row"], refusal["codes"], refusal["reason"]), ("P19", ["DOCUMENTS_UNRESOLVED"], "MY_GAMES_DOCUMENTS_UNRESOLVED"))

    def test_p20_exempts_only_proven_pipeline_trial_profiles_and_records_them(self):
        name = "Pipe -nm-0123456789ab"
        folder = self.ded / "profiles" / name
        (folder / "saves").mkdir(parents=True)
        (folder / "settings.ini").write_text("[General]\nLocalSaves=true\n", encoding="utf-8")
        refusal = self.refusal()
        self.assertEqual((refusal["row"], refusal["paths"]), ("P16", []))  # purity (P16) comes first: no receipt proves this profile
        identity = os.lstat(folder)
        receipt = {"catalogue": {"qualification": "automated-policy"}, "review": {"kind": "automated-policy", "trial_only": True}, "trial": "Pipe",
                   "profile": {"name": name, "dir_id": [identity.st_dev, identity.st_ino]}, "mods": []}
        raw = json.dumps(receipt).encode("utf-8")
        folder_receipt = self.ded / "modops" / "new-installs" / "0123456789ab" / "receipt.json"
        folder_receipt.parent.mkdir(parents=True)
        folder_receipt.write_bytes(raw)
        genuine = lambda doc, mo2, iid, allow_automated=False: None
        with mock.patch.object(modops, "audit_receipt_problem", side_effect=genuine):
            p = self.inspect_preflight()
            self.assertIsNone(p.runtime_refusal, p.runtime_refusal)
            self.assertEqual(p.runtime_plan["exempt"], [{"profile": name, "receipt": "modops/new-installs/0123456789ab/receipt.json",
                                                         "receipt_sha256": sha(raw), "dir_id": [str(identity.st_dev), str(identity.st_ino)]}])
            ap.runtime_plan_check(p.runtime_plan, p.inputs)
            # the exempt limits are a coverage refusal with their own reason in the refusal document
            for limit in ("EXEMPT_MAX", "EXEMPT_RECEIPT_TOTAL"):
                with self.subTest(limit=limit), mock.patch.object(modops, limit, 0):
                    refusal = self.refusal()
                    self.assertEqual((refusal["row"], refusal["code"], refusal["reason"], refusal["codes"]),
                                     ("P20", "RUNTIME_COVERAGE_UNCOVERED", "EXEMPT_LIMIT", ["EXEMPT_LIMIT"]))
            # the same profile without LocalSaves is not exempt: its saves stay uncovered
            (folder / "settings.ini").write_text("[General]\nLocalSaves=false\n", encoding="utf-8")
            self.assertEqual(self.refusal()["row"], "P20")

    def test_p21_to_p23_boundaries(self):
        self.policy["caps"]["stage_wall_seconds"] = ap.RUNTIME_STAGE_MIN
        self.assertIsNotNone(self.inspect_preflight().runtime_plan)
        self.policy["caps"]["stage_wall_seconds"] = ap.RUNTIME_STAGE_MIN - 1
        self.assertEqual(self.refusal()["row"], "P21")
        self.policy["caps"]["stage_wall_seconds"] = 7200
        big = lambda n: mock.patch.dict(os.environ, {"MODOPS_TEST_BIG": "x" * n})
        used = ap.environment_estimate(os.environ, ap.launch_environment_overrides(self.inspect_preflight()))
        exact = ap.ENVIRONMENT_LIMIT - used - len("MODOPS_TEST_BIG") - 2  # the estimate is then exactly the limit
        with big(exact + 1):
            self.assertEqual(self.refusal()["row"], "P22")
        with big(exact):
            self.assertIsNotNone(self.inspect_preflight().runtime_plan)
        self.assertEqual(ap.environment_estimate({"A": "1", "PSModulePath": "x" * 100}, {"B": "22"}), len("A=1") + 1 + len("B=22") + 1 + 1)
        self.assertEqual(ap.environment_estimate({"a": "1"}, {"a": "22"}), len("a=22") + 1 + 1)
        self.steam = False
        refusal = self.refusal()
        self.assertEqual((refusal["row"], refusal["terminal"], refusal["exit"], refusal["code"]), ("P23", "DEFER", 4, "STEAM_NOT_RUNNING"))

    def test_an_unexpected_exception_in_a_row_refuses_instead_of_passing(self):
        real = modops.dedicated_check
        def second_call_fails(target, **kwargs):
            if "P12" in (kwargs.get("only") or ()):
                raise RuntimeError("boom")
            return real(target, **kwargs)
        with mock.patch.object(modops, "dedicated_check", side_effect=second_call_fails):
            refusal = self.refusal()
        self.assertEqual((refusal["row"], refusal["code"]), ("P17", "RUNTIME_INSTANCE_NOT_CLEAN"))
        self.assertIn("RuntimeError", refusal["reason"])
        with mock.patch.object(modops, "coverage_mirror", side_effect=RuntimeError("boom")):
            self.assertEqual(self.refusal()["row"], "P20")
        with mock.patch.object(modops, "dedicated_marker_read", side_effect=RuntimeError("boom")):
            # P8 inside dedicated_check maps the failure to its own row before the freeze is reached
            self.assertEqual(self.refusal()["row"], "P8")
        stopped = mock.Mock(side_effect=ap.Stop("STOPPED", "STOPPED", 3))
        with mock.patch.object(modops, "dedicated_check", stopped):
            self.stopped("STOPPED", self.inspect_preflight)  # a cooperative Stop is never swallowed by a row


V3_BASE_KEYS = ("schema", "policy_sha256", "consent_sha256", "inputs", "started", "captured_on", "stage", "attempt", "counters", "ledger", "files",
                "active", "outcomes", "terminal", "self_sha256", "run_owner", "protections", "finalization")


class RunV3JournalTests(ObservedFixture):
    """Run schema v3 = the v1 keys plus the closed runtime_request; v1 and v2 stay exactly as they were."""

    def create(self, **kwargs):
        autonomy = ap.api.toolkit_sibling("autonomy")
        return ap.RunJournal.create(self.run, autonomy.status(), (ap.canonical(self.policy), self.policy), self.inputs, preflight=lambda: None,
                                    check=lambda: None, **kwargs)

    def rehash(self, doc):
        body = {k: v for k, v in doc.items() if k != "self_sha256"}
        return dict(body, self_sha256=ap.digest(ap.canonical(body)))

    def test_v3_is_v1_plus_a_closed_runtime_request_and_round_trips(self):
        v1 = self.create()
        self.assertEqual(v1.state["schema"], "modops.autopilot-run.v1")
        self.assertEqual(set(v1.state), set(V3_BASE_KEYS))
        v1_bytes = (self.run / "run.json").read_bytes()
        shutil.rmtree(self.run)
        j = self.create(runtime_request=dict(self.REQUEST))
        self.assertEqual(j.state["schema"], ap.RUN_SCHEMA_V3)
        self.assertEqual(set(j.state), set(V3_BASE_KEYS) | {"runtime_request"})
        self.assertEqual(j.state["runtime_request"], {"observed_launch": True})
        self.assertNotIn("series_spent", j.state)
        self.assertEqual((self.run / "run.json").read_bytes(), ap.canonical(j.state))
        self.assertNotEqual(v1_bytes[:60], (self.run / "run.json").read_bytes()[:60] + b"x")
        autonomy = ap.api.toolkit_sibling("autonomy")
        self.assertEqual(ap.RunJournal.inspect(self.run, autonomy.status(), (ap.canonical(self.policy), self.policy), self.inputs), j.state)
        self.assertEqual(ap.document_caps((ap.canonical(self.policy), self.policy), j.state), ap.policy_caps((ap.canonical(self.policy), self.policy)))

    def test_v3_validation_is_closed_and_exact(self):
        j = self.create(runtime_request=dict(self.REQUEST))
        good = copy.deepcopy(j.state)
        caps = j.caps
        ap.RunJournal._validate(good, caps)
        bad = {
            "missing request": {k: v for k, v in good.items() if k != "runtime_request"},
            "series spent": dict(good, series_spent=dict.fromkeys(ap.SUMMARY_COUNTERS, 0)),
            "request false": dict(good, runtime_request={"observed_launch": False}),
            "request 1": dict(good, runtime_request={"observed_launch": 1}),
            "request empty": dict(good, runtime_request={}),
            "request extra": dict(good, runtime_request={"observed_launch": True, "x": 1}),
            "request other key": dict(good, runtime_request={"launch": True}),
            "request not an object": dict(good, runtime_request=True),
            "v1 carrying the request": dict(good, schema="modops.autopilot-run.v1"),
            "v2 carrying the request": dict(good, schema="modops.autopilot-run.v2"),
            "unknown schema": dict(good, schema="modops.autopilot-run.v4"),
        }
        for name, doc in bad.items():
            with self.subTest(name):
                self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal._validate(self.rehash(doc), caps))
        j.state["runtime_request"]["observed_launch"] = False
        self.stopped("AUTOPILOT_RUN_INVALID", j.checkpoint)
        self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.document_caps((ap.canonical(self.policy), self.policy), dict(good, series_spent=dict.fromkeys(ap.SUMMARY_COUNTERS, 0))))

    def test_v3_run_state_cannot_change_its_request_after_creation(self):
        j = self.create(runtime_request=dict(self.REQUEST))
        j.state["runtime_request"] = {"observed_launch": True, "x": 1}
        self.stopped("AUTOPILOT_RUN_INVALID", j.checkpoint)

    def test_creation_needs_the_honoured_path_and_never_combines_with_a_series(self):
        self.honoured["observed_launch"] = {"honoured": False, "reason": "CONSENT_NOT_GRANTED"}
        exc = self.stopped("AUTONOMY_DISABLED", lambda: self.create(runtime_request=dict(self.REQUEST)))
        self.assertEqual(exc.details, {"observed_launch": "CONSENT_NOT_GRANTED"})
        self.assertEqual(apt.tree(self.run), [])
        del self.honoured["observed_launch"]
        self.assertEqual(self.stopped("AUTONOMY_DISABLED", lambda: self.create(runtime_request=dict(self.REQUEST))).details, {"observed_launch": "MISSING"})
        self.honoured["observed_launch"] = {"honoured": True, "reason": "ENABLED"}
        spent = dict.fromkeys(ap.SUMMARY_COUNTERS, 0)
        self.stopped("AUTOPILOT_ARGS_CONFLICT", lambda: self.create(runtime_request=dict(self.REQUEST), series_spent=spent))
        self.assertEqual(apt.tree(self.run), [])
        for bad in ({}, {"observed_launch": 1}, {"observed_launch": False}, None.__class__):
            self.stopped("AUTOPILOT_INPUT_INVALID", lambda: self.create(runtime_request=bad))
        self.assertEqual(apt.tree(self.run), [])
        # an unflagged creation needs no observed_launch authority at all
        del self.honoured["observed_launch"]
        self.assertEqual(self.create().state["schema"], "modops.autopilot-run.v1")

    def test_every_table_p_code_is_a_valid_journal_closure_and_summary_code(self):
        j = self.create(runtime_request=dict(self.REQUEST))
        row = {"sequence": 1, "stage": "preflight", "attempt": 0, "exit": 1, "code": "X", "report_sha256": None, "terminal": "HARD_STOP",
               "classification": {"kind": "HARD_STOP", "reason": "EXIT_OTHER"}, "evidence": None}
        autonomy = ap.api.toolkit_sibling("autonomy")
        for table_row, code in ap.TABLE_P.items():
            terminal, exit_code = (("CAP_REACHED", 3) if table_row == "P21" else ("DEFER", 4) if table_row == "P23" else ("HARD_STOP", 1))
            verdict = autonomy.classify(autonomy.Outcome("preflight", exit_code, code, (), frozenset()))
            outcome = dict(row, code=code, terminal=terminal, exit=exit_code, classification={"kind": verdict.kind, "reason": verdict.reason})
            if table_row == "P21":
                outcome["details"] = {"bound": "stage_wall_seconds", "limit": ap.RUNTIME_STAGE_MIN}
            doc = self.rehash(dict(copy.deepcopy(j.state), outcomes=[outcome], terminal=terminal))
            with self.subTest(table_row, code=code):
                ap.RunJournal._validate(doc, j.caps)
                summary = ap.summary_document({"phase": "REFUSED", "terminal": terminal, "exit": exit_code, "code": code, "runtime": "NOT_RUN",
                                               "finalized": False, "run_reusable": False, "formal_saves": None, "formal_baseline_source": None,
                                               "details": outcome.get("details")})
                self.assertEqual((summary["code"], summary["exit"]), (code, exit_code))
        extra = ("AUTOPILOT_ARGS_CONFLICT", "STEAM_NOT_RUNNING")
        for code in extra:
            self.assertIn(code, ap.SUMMARY_CODES)
        self.assertNotIn("OBSERVED_LAUNCH_NOT_IMPLEMENTED", ap.SUMMARY_CODES)  # S5a-4b deleted the temporary row P24
        self.assertIn("STEAM_NOT_RUNNING", ap.ResumeInspection.DEFER_CODES)
        launcher = (ROOT / "tools/Launcher/AutopilotRun.cs").read_text(encoding="utf-8")
        for code in (*extra, *ap.TABLE_P.values()):
            self.assertIn('"' + code + '"', launcher)
        self.assertEqual(ap.RUNTIME_HARD_STOP_CODES, set(ap.TABLE_P.values()) - {"CAP_REACHED", "STEAM_NOT_RUNNING"})

    def test_a_journal_and_its_ownership_must_name_the_same_request(self):
        self.sync_policy()
        owned = ap.OwnedSession(self.run, self.downloads, self.ded, "Synthetic", "1.6.1170", durable_close=True, reporting=True,
                                runtime_request=dict(self.REQUEST))
        self.assertEqual(ap.declared_request(owned.p), {"observed_launch": True})
        autonomy = ap.api.toolkit_sibling("autonomy")
        owned.run_lease.acquire()
        for request in (None,):  # a v1 journal over a preflight that asked for a launch
            self.stopped("AUTOPILOT_OWNERSHIP_INVALID", lambda: ap.RunJournal.create(
                self.run, autonomy.status(), owned.p.policy, owned.p.inputs, preflight=lambda: None, check=lambda: None, ownership=owned.run_lease,
                runtime_request=request))
        plain = ap.OwnedSession(self.root / "other-run", self.downloads, self.mo2, "Synthetic", "1.6.1170", durable_close=True, reporting=True)
        plain.run_lease.acquire()
        self.assertIsNone(ap.declared_request(plain.p))
        self.stopped("AUTOPILOT_OWNERSHIP_INVALID", lambda: ap.RunJournal.create(
            self.root / "other-run", autonomy.status(), plain.p.policy, plain.p.inputs, preflight=lambda: None, check=lambda: None,
            ownership=plain.run_lease, runtime_request=dict(self.REQUEST)))
        for session in (owned, plain):
            session.run_lease.release()

    def test_the_refusal_document_is_closed_and_bound_to_its_row(self):
        row = ap._refusal("P17", "overwrite is not empty", paths=["a", "b"], codes=["X"])
        doc = ap.runtime_refusal_document(row)
        self.assertEqual(list(doc), ["schema", "row", "code", "reason", "paths", "codes"])
        outcome = {"code": "RUNTIME_INSTANCE_NOT_CLEAN", "stage": "preflight", "terminal": "HARD_STOP"}
        ap.runtime_refusal_check(doc, outcome)
        for name, change in {"schema": dict(doc, schema="x"), "row": dict(doc, row="P99"), "code": dict(doc, code="RUNTIME_PATH_NOT_PLAIN"),
                             "extra": dict(doc, x=1), "reason type": dict(doc, reason=1), "reason long": dict(doc, reason="x" * 301),
                             "paths long": dict(doc, paths=["x"] * 257), "path type": dict(doc, paths=[1]), "path huge": dict(doc, paths=["x" * 1025]),
                             "codes long": dict(doc, codes=["X"] * 65), "code empty": dict(doc, codes=[""]), "missing": {k: v for k, v in doc.items() if k != "codes"}}.items():
            with self.subTest(name), self.assertRaises(ValueError):
                ap.runtime_refusal_check(change, outcome)
        for bad in (dict(outcome, code="RUNTIME_PATH_NOT_PLAIN"), dict(outcome, stage="ownership"), dict(outcome, terminal=None)):
            with self.assertRaises(ValueError):
                ap.runtime_refusal_check(doc, bad)
        self.assertEqual(len(ap._refusal("P20", "x" * 999, paths=["p"] * 999, codes=["c"] * 999)["paths"]), 256)
        self.assertEqual(len(ap._refusal("P20", "x" * 999)["reason"]), 300)


class RunV3EndToEndTests(ObservedFixture):
    """The whole run through run_downloads: refusals bind their document, a passing Table P ends at the temporary P24 stop."""

    def inputs_for_ded(self):
        return {"downloads": str(self.downloads), "target": str(self.ded.resolve()), "trial": "Synthetic", "runtime": "1.6.1170"}

    def inspect_run(self, run=None):
        return ap.ResumeInspection.inspect(run or self.run, ap.api.toolkit_sibling("autonomy").status(), (ap.canonical(self.policy), self.policy),
                                           self.inputs_for_ded())

    def test_a_run_that_passes_table_p_goes_on_into_the_pipeline_after_a_frozen_v3_preflight_and_a_normal_closure(self):
        """S5a-4b replaced the temporary row P24 (HARD_STOP OBSERVED_LAUNCH_NOT_IMPLEMENTED): a run that passes Table P continues with the pipeline. These synthetic
        downloads hold no archive, so it ends at NOTHING_ELIGIBLE, exactly as an unflagged run does."""
        before = apt.tree(self.downloads), apt.tree(self.saves), apt.tree(self.game_data)
        summary = self.root / "summary.json"
        result = self.run_entry(report=summary)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "NOTHING_ELIGIBLE", 3, "NOTHING_ELIGIBLE"),
                         json.dumps([result, self.journal_doc()["outcomes"]], default=str)[:3000])
        self.assertEqual(result["runtime"], "NOT_RUN")
        doc = json.loads(summary.read_bytes())
        self.assertEqual((doc["schema"], doc["phase"], doc["terminal"], doc["exit"], doc["code"], doc["runtime"], doc["runtime_reason"]),
                         ("modops.autopilot-summary.v4", "FINAL", "NOTHING_ELIGIBLE", 3, "NOTHING_ELIGIBLE", "NOT_RUN", "NOT_REACHED"))  # S5a-4c: a run that asked for a launch writes summary v4
        run = self.journal_doc()
        self.assertEqual(run["schema"], "modops.autopilot-run.v3")
        self.assertEqual(run["runtime_request"], {"observed_launch": True})
        self.assertNotIn("series_spent", run)
        self.assertEqual([(r["stage"], r["terminal"], r["code"]) for r in run["outcomes"]],
                         [("preflight", None, "PREFLIGHT_COMPLETE"), ("ownership", None, "OWNERSHIP_COMPLETE"), ("hardware", None, "HARDWARE_COMPLETE"),
                          ("identify", None, "IDENTIFY_COMPLETE"), ("intake", None, "INTAKE_COMPLETE"), ("synthesize", "NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE")])
        evidence = self.read_evidence(run["outcomes"][0]["evidence"])
        self.assertEqual(evidence["schema"], "modops.autopilot-preflight.v3")
        ap.runtime_plan_check(evidence["runtime_plan"], evidence["inputs"])
        self.assertEqual(evidence["runtime_plan"]["dedicated"]["root"], str(self.ded.resolve()))
        self.assertEqual([r["stage"] for r in run["outcomes"] if r["stage"] in ("quarantine", "gate", "plan", "acquire", "install", "audit", "runtime-prepare", "runtime")], [],
                         "no archive was eligible: nothing was acquired, installed, audited or launched")
        self.assertTrue((self.run / ap.RunClosure.RELEASE).exists(), "the closure released the run")
        self.assertEqual((apt.tree(self.downloads), apt.tree(self.saves), apt.tree(self.game_data)), before)
        # status without the flag reads the request from run.json, never from the command line
        for flag in (False, True):
            status = self.root / f"status-{flag}.json"
            again = ap.run_downloads(self.run, self.downloads, self.ded, "Synthetic", "1.6.1170", observed_launch=flag, report=status)
            self.assertEqual((again["phase"], again["code"], again["exit"]), ("EXISTING", "AUTOPILOT_RUN_EXISTS", 3))
            written = json.loads(status.read_bytes())  # summary_guard read the v3 preflight evidence with the run's own schema
            self.assertEqual((written["phase"], written["code"], written["recorded_terminal"]), ("EXISTING", "AUTOPILOT_RUN_EXISTS", "NOTHING_ELIGIBLE"))
        decision = self.inspect_run()
        self.assertEqual((decision["action"], decision["code"], decision["terminal"]), ("FINAL", "AUTOPILOT_FINAL", "HARD_STOP"))
        self.assertEqual(ap.RunJournal.inspect(self.run, ap.api.toolkit_sibling("autonomy").status(), (ap.canonical(self.policy), self.policy),
                                               self.inputs_for_ded()), run)

    def test_a_table_p_refusal_binds_its_document_and_closes_without_touching_the_instance(self):
        self.make("overwrite", "x")
        before = apt.tree(self.ded)
        result = self.run_entry(report=self.root / "summary.json")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "RUNTIME_INSTANCE_NOT_CLEAN"))
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"]) for r in run["outcomes"]], [("preflight", "HARD_STOP", "RUNTIME_INSTANCE_NOT_CLEAN")])
        row = run["outcomes"][0]
        self.assertEqual(row["evidence"], "stages/00001-preflight/runtime-refusal.json")
        self.assertIn(row["evidence"], [f["path"] for f in run["files"]])
        doc = self.read_evidence(row["evidence"])
        ap.runtime_refusal_check(doc, row)
        self.assertEqual((doc["row"], doc["code"]), ("P17", "RUNTIME_INSTANCE_NOT_CLEAN"))
        self.assertIn("overwrite", doc["reason"])
        self.assertNotIn("stages/00001-preflight/preflight.json", [f["path"] for f in run["files"]], "refused evidence is never published as preflight")
        self.assertEqual(apt.tree(self.ded), before, "no ownership was taken and nothing was written into the instance")
        self.assertEqual(result["formal_saves"]["status"], "UNVERIFIED")
        self.assertEqual(self.inspect_run()["code"], "AUTOPILOT_FINAL")
        # a tampered document is refused when the run is inspected
        path = self.run / row["evidence"]
        path.write_bytes(ap.canonical(dict(doc, code="RUNTIME_PATH_NOT_PLAIN")))
        self.stopped("AUTOPILOT_FILE_CHANGED", self.inspect_run)

    def test_the_journal_inspection_checks_that_a_refusal_row_binds_its_document(self):
        self.make("overwrite", "x")
        self.run_entry()
        run = self.journal_doc()
        autonomy = ap.api.toolkit_sibling("autonomy")
        def inspect(doc):
            (self.run / "run.json").write_bytes(ap.canonical(self.rehash(doc)))
            return ap.RunJournal.inspect(self.run, autonomy.status(), (ap.canonical(self.policy), self.policy), self.inputs_for_ded())
        self.assertEqual(inspect(run)["outcomes"][0]["code"], "RUNTIME_INSTANCE_NOT_CLEAN")
        for name, change in {"evidence dropped": {"evidence": None}, "another code": {"code": "RUNTIME_PATH_NOT_PLAIN"},
                             "another document": {"evidence": "stages/00001-preflight/other.json"}}.items():
            with self.subTest(name):
                bad = copy.deepcopy(run)
                bad["outcomes"][0].update(change)
                self.stopped("AUTOPILOT_EVIDENCE_INVALID" if name != "another document" else "AUTOPILOT_RUN_INVALID", lambda: inspect(bad))
        (self.run / "run.json").write_bytes(ap.canonical(run))

    def rehash(self, doc):
        body = {k: v for k, v in doc.items() if k != "self_sha256"}
        return dict(body, self_sha256=ap.digest(ap.canonical(body)))

    def test_a_table_p_refusal_never_hides_a_formal_save_fact_found_at_completion(self):
        self.make("overwrite", "x")
        original = ap.DownloadsPreflight._formal_verify
        def changed_at_completion(preflight, *, final):
            if final:
                raise ap.Stop("FORMAL_SAVE_CHANGED")
            return original(preflight, final=final)
        with mock.patch.object(ap.DownloadsPreflight, "_formal_verify", changed_at_completion):
            result = self.run_entry()
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "AUTOPILOT_SAFETY_FACT"))
        self.assertEqual(result["classification"]["reason"], "FACT:formal_save_changed")
        self.assertIn(result["formal_saves"]["status"], ("CHANGED", "UNVERIFIED"))  # never PASS; no durable preimage exists for a preflight refusal
        row = self.journal_doc()["outcomes"][0]
        self.assertEqual((row["stage"], row["code"]), ("preflight", "AUTOPILOT_SAFETY_FACT"))
        self.assertNotIn(row["code"], ap.RUNTIME_REFUSAL_CODES)
        autonomy = ap.api.toolkit_sibling("autonomy")  # the run stays inspectable: its evidence is still the refusal document
        self.assertEqual(ap.RunJournal.inspect(self.run, autonomy.status(), (ap.canonical(self.policy), self.policy), self.inputs_for_ded())["terminal"], "HARD_STOP")

    def test_a_steam_defer_is_a_clean_boundary_and_a_cap_refusal_is_final(self):
        self.steam = False
        result = self.run_entry(report=self.root / "defer.json")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "DEFER", 4, "STEAM_NOT_RUNNING"))
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["exit"]) for r in run["outcomes"]], [("preflight", "DEFER", 4)])
        self.assertEqual(self.read_evidence(run["outcomes"][0]["evidence"])["row"], "P23")
        decision = self.inspect_run()
        self.assertEqual((decision["action"], decision["eligible"], decision["authorizes_execution"]), ("CLEAN_BOUNDARY", True, False))
        doc = json.loads((self.root / "defer.json").read_bytes())
        self.assertEqual((doc["terminal"], doc["code"], doc["exit"]), ("DEFER", "STEAM_NOT_RUNNING", 4))
        self.steam = True
        self.run = self.root / "cap-run"
        self.policy["caps"]["stage_wall_seconds"] = ap.RUNTIME_STAGE_MIN - 1
        result = self.run_entry(report=self.root / "cap.json")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "CAP_REACHED", 3, "CAP_REACHED"))
        self.assertEqual(result["details"], {"bound": "stage_wall_seconds", "limit": ap.RUNTIME_STAGE_MIN})
        doc = json.loads((self.root / "cap.json").read_bytes())
        self.assertEqual(doc["details"], {"bound": "stage_wall_seconds", "limit": ap.RUNTIME_STAGE_MIN})
        self.assertEqual(self.inspect_run()["code"], "AUTOPILOT_FINAL")

    def test_preflight_evidence_schema_follows_the_run_schema(self):
        self.run_entry()
        run = self.journal_doc()
        rel = run["outcomes"][0]["evidence"]
        store = ap.ResumeInspection.store(self.run, run, (ap.canonical(self.policy), self.policy))
        self.assertEqual(ap.PreflightEvidence.read(store, rel, "modops.autopilot-run.v3")["schema"], "modops.autopilot-preflight.v3")
        for schema in (None, "modops.autopilot-run.v1", "modops.autopilot-run.v2"):
            with self.subTest(run_schema=schema):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.PreflightEvidence.read(store, rel, schema))
        for schema in ("modops.autopilot-run.v4", "x", 3, ""):
            with self.subTest(run_schema=schema):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.PreflightEvidence.read(store, rel, schema))
        # Scratch stores: each gets copies of the parent files that read() binds, so a deviation below is the only reason for a refusal.
        caps = ap.policy_caps((ap.canonical(self.policy), self.policy))
        def scratch_store(name, files):
            (self.root / name).mkdir()
            made = ap.Artifacts(self.root / name, [], {}, caps, checkpoint=lambda: None, check=lambda: None)
            for file_name, data in files.items():
                made.put("pre/" + file_name, data, "preflight")
            return made
        def put(made, name, doc):
            made.json("pre/" + name + ".json", dict(doc, run=str(made.root)), "preflight")
            return "pre/" + name + ".json"
        v2_runs = (None, "modops.autopilot-run.v1", "modops.autopilot-run.v2")
        # genuine v2 evidence (an unflagged preflight) is read for run v1/v2 and never for run v3 or an unknown run schema
        p = self.inspect_preflight(target=self.mo2, runtime_request=None, run=self.root / "unflagged-run")
        v2 = scratch_store("scratch-v2", {"policy.json": p.policy[0], "ModOrganizer.ini": p.ini, "formal-baseline.json": p.formal.raw})
        self.assertEqual(p.observed["schema"], "modops.autopilot-preflight.v2")
        v2_rel = put(v2, "preflight", p.observed)
        for schema in v2_runs:
            self.assertEqual(ap.PreflightEvidence.read(v2, v2_rel, schema)["schema"], "modops.autopilot-preflight.v2")
        for schema in ("modops.autopilot-run.v3", "modops.autopilot-run.v4", "x", 3, ""):
            with self.subTest(v2_evidence_with=schema):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.PreflightEvidence.read(v2, v2_rel, schema))
        # genuine v3 evidence in a scratch store: a positive control, then one deviation at a time
        parent = rel.rsplit("/", 1)[0]
        v3 = scratch_store("scratch-v3", {n: store.read(parent + "/" + n) for n in ("policy.json", "ModOrganizer.ini", "formal-baseline.json")})
        genuine = self.read_evidence(rel)
        control = put(v3, "control", genuine)
        self.assertEqual(ap.PreflightEvidence.read(v3, control, "modops.autopilot-run.v3")["schema"], "modops.autopilot-preflight.v3")
        shaped = {k: v for k, v in genuine.items() if k != "runtime_plan"}  # the v2 key set
        self.assertEqual(ap.PreflightEvidence.read(v3, put(v3, "v2-shaped", dict(shaped, schema="modops.autopilot-preflight.v2")), None)["schema"],
                         "modops.autopilot-preflight.v2")
        deviations = {
            "v2 schema string with the plan": (dict(genuine, schema="modops.autopilot-preflight.v2"), "modops.autopilot-run.v3"),
            "v3 schema string with the v2 key set": (dict(shaped, schema="modops.autopilot-preflight.v3"), None),
            "v3 schema string with the v2 key set (run v2)": (dict(shaped, schema="modops.autopilot-preflight.v3"), "modops.autopilot-run.v2"),
            "plan dropped": (shaped, "modops.autopilot-run.v3"),
            "plan coverage": (dict(genuine, runtime_plan=dict(genuine["runtime_plan"], coverage="PARTIAL")), "modops.autopilot-run.v3"),
            "plan rule": (dict(genuine, runtime_plan=dict(genuine["runtime_plan"], rule_sha256="0" * 64)), "modops.autopilot-run.v3"),
            "plan extra key": (dict(genuine, runtime_plan=dict(genuine["runtime_plan"], x=1)), "modops.autopilot-run.v3"),
            "plan root": (dict(genuine, runtime_plan=dict(genuine["runtime_plan"], dedicated=dict(genuine["runtime_plan"]["dedicated"], root=str(self.root)))),
                          "modops.autopilot-run.v3"),
            "v3 document with the v2 schema string for a v2 run": (genuine, "modops.autopilot-run.v2"),
        }
        for name, (doc, schema) in deviations.items():
            with self.subTest(deviation=name):
                self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: ap.PreflightEvidence.read(v3, put(v3, "bad-" + name.replace(" ", "-"), doc), schema))

    def test_an_unflagged_run_is_still_run_v1_with_preflight_v2(self):
        result = self.run_entry(target=self.mo2, observed_launch=False)
        run = self.journal_doc()
        self.assertEqual(run["schema"], "modops.autopilot-run.v1")
        self.assertNotIn("runtime_request", run)
        evidence = self.read_evidence(run["outcomes"][0]["evidence"])
        self.assertEqual(evidence["schema"], "modops.autopilot-preflight.v2")
        self.assertNotIn("runtime_plan", evidence)
        self.assertFalse((self.run / "stages" / "00001-preflight" / ap.RUNTIME_REFUSAL_NAME).exists())
        self.assertNotEqual(result["code"], "OBSERVED_LAUNCH_NOT_IMPLEMENTED")

    def test_a_run_that_asked_for_a_launch_starts_the_pipeline(self):
        """The temporary stop is gone (S5a-4b): the driver runs for a flagged run exactly as for an unflagged one. A driver that returns without a terminal leaves the
        journal ambiguous, which the closure refuses (so this stub proves the call, not a result)."""
        with mock.patch.object(ap.DownloadsDriver, "run", return_value=None) as driven:
            result = self.run_entry()
        driven.assert_called_once_with()
        self.assertEqual((result["terminal"], result["exit"], result["code"], result["phase"], result["finalized"]), ("HARD_STOP", 1, "AUTOPILOT_INTENT_AMBIGUOUS", "REFUSED", False))
        self.assertEqual(list((self.ded / "mods").iterdir()), [])
        self.assertEqual(list((self.ded / "profiles").iterdir()), [])


class ObservedCliTests(ObservedFixture):
    cli = apt.ProductTests.cli

    def argv(self, *extra, **options):
        self.sync_policy()
        values = dict(run=self.run, downloads=self.downloads, **{"target-mo2": self.ded}, trial="Synthetic", runtime="1.6.1170")
        values.update(options)
        return ["autopilot", *[word for key, value in values.items() for word in ("--" + key, str(value))], *extra]

    def test_the_flag_reaches_run_downloads_only_when_given(self):
        for extra, expected in (((), {}), (("--observed-launch",), {"observed_launch": True})):
            with self.subTest(extra=extra), mock.patch.object(ap, "run_downloads", return_value={"terminal": "DEFER", "code": "X", "exit": 4}) as called:
                code, out, err = self.cli(self.argv(*extra))
                self.assertEqual(code, 4, err)
                self.assertEqual({k: v for k, v in called.call_args.kwargs.items() if k == "observed_launch"}, expected)

    def test_the_flag_never_combines_with_series_spend_not_even_a_partial_one(self):
        self.sync_policy()
        before = apt.tree(self.root)
        spent = ["--series-spent-network-requests", "0", "--series-spent-network-bytes", "0", "--series-spent-nexus-requests", "0",
                 "--series-spent-disk-bytes", "0"]
        for extra in (spent, spent[:2], spent[6:]):
            with self.subTest(extra=extra), mock.patch.object(ap, "run_downloads", side_effect=AssertionError("refused before the run")):
                code, out, err = self.cli(self.argv("--observed-launch", *extra))
                self.assertEqual(code, 1, err)
                self.assertIn("AUTOPILOT_ARGS_CONFLICT", out)
        self.assertEqual(apt.tree(self.root), before)
        code, out, err = self.cli(self.argv(*spent[:2]))  # without the flag a partial series spend is the usual usage error
        self.assertEqual(code, 2)

    def test_disabled_and_enabled_through_the_command_line(self):
        self.policy["observed_launch_exemption_rule_sha256"] = None
        code, out, err = self.cli(self.argv("--observed-launch"))
        self.assertEqual(code, 3, err)
        self.assertIn("AUTONOMY_DISABLED", out)
        self.assertEqual(apt.tree(self.run), [])
        self.policy["observed_launch_exemption_rule_sha256"] = modops.EXEMPTION_RULE_SHA256
        code, out, err = self.cli(self.argv("--observed-launch"))
        self.assertEqual(code, 3, err)  # enabled: the run goes on into the pipeline, which has no download to select
        self.assertIn("NOTHING_ELIGIBLE", out)
        self.assertNotIn("OBSERVED_LAUNCH_NOT_IMPLEMENTED", out)


if __name__ == "__main__":
    unittest.main()
