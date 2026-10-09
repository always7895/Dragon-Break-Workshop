"""S5a-0a: dedicated-instance identity, U1, formal-baseline refusal and shared helpers. Synthetic folders only.

Nothing here launches MO2 or the game, writes the real marker, or touches a real instance, formal save or baseline.
The tests that write a marker stand in for the launcher, in a throw-away folder.
"""
import contextlib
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
        endless = self.Endless()
        with mock.patch.object(modops, "DEDICATED_TREE_ENTRIES", 50), mock.patch.object(modops.os, "scandir", return_value=endless):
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
        # a final webcache-only pass: its files are never hashed, so only the metadata and return checks can notice
        clock = self.Clock()
        with mock.patch.object(modops.time, "monotonic", side_effect=clock), self.expiring(clock, stat_of="z-last.bin"):
            self.expect_limit(tree, "DEDICATED_TREE_LIMIT")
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
                     "[General]\nkey=\\q\n", "[General]\nkey=value\\\n", "[General]\nkey=\"unterminated\n",                     "[General]\nkey=\\x\n", "[General]\nkey=a\rb\n", b"[General]\nkey=\x00\n", b"[General]\nkey=\xff\n"):
            with self.subTest(text=text):
                result = self.p13(text)
                self.assertFalse(result["ok"], text)
                self.assertEqual(result["failure"]["code"], "RUNTIME_MO2_PATHS_CUSTOM")
                self.assertIn("cannot be proven", result["failure"]["detail"])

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


if __name__ == "__main__":
    unittest.main()
