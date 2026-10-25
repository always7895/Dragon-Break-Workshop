"""S5a-3: launch snapshot, restore engine (Table S), recovery guard, outside census and the launch binding validator. Synthetic folders only.

Nothing here launches MO2 or the game, or touches a real instance, formal save, baseline, registry key or %APPDATA%/%LOCALAPPDATA% toolkit
folder. The tests that write a pending marker stand in for S5a-4b, in a throw-away folder.
"""
import builtins
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops

ROOT = Path(__file__).resolve().parents[1]
ap = modops.toolkit_sibling("autopilot")
IID, SESSION = "0123456789ab", "ab" * 16
CLEAN = {"table": "F", "row": "F9", "terminal": "TRIAL_CODE_SIGNALS_ONLY", "code": "TRIAL_CODE_SIGNALS_ONLY"}
CRASH = {"table": "F", "row": "F2", "terminal": "HARD_STOP", "code": "RUNTIME_CRASH"}
CLOSED = {"job_acquired": True, "cleanup_proven": True, "close_errors": [], "forced": None}
NO_PROCESS = lambda: {"complete": True, "matches": []}
LONG_PREFIX = "\\\\?\\"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(root):
    out = {}
    for path in sorted(Path(root).rglob("*")):
        st = path.lstat()
        out[path.relative_to(root).as_posix()] = (stat.S_ISDIR(st.st_mode), st.st_size, st.st_mtime_ns, st.st_ino,
                                                   sha(path.read_bytes()) if path.is_file() else None)
    return out


def junction(case, link, dest):
    if os.name != "nt":
        case.skipTest("junctions are a Windows reparse point")
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(dest)], capture_output=True, text=True)
    if done.returncode != 0:
        case.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
    case.addCleanup(lambda: os.rmdir(link) if os.path.lexists(link) else None)


class Spy(contextlib.AbstractContextManager):
    """Records every write-type os call and every open that touches `root` (a blocked instance gets no write; webcache is never opened)."""
    def __init__(self, root):
        self.root, self.writes, self.opens, self.stack = os.path.normcase(os.path.abspath(str(root))), [], [], contextlib.ExitStack()

    def under(self, path):
        if not isinstance(path, (str, bytes, os.PathLike)):
            return False
        text = os.fspath(path)
        text = text.decode() if isinstance(text, bytes) else text
        text = os.path.normcase(os.path.abspath(text[len(LONG_PREFIX):] if text.startswith(LONG_PREFIX) else text))
        return text == self.root or text.startswith(self.root + os.sep)

    def __enter__(self):
        spy = self
        for name in ("replace", "rename", "unlink", "remove", "rmdir", "mkdir", "utime", "chmod"):
            real = getattr(os, name)
            def wrap(*args, _real=real, _name=name, **kw):
                if any(spy.under(a) for a in args[:2]):
                    spy.writes.append((_name, str(args[0])))
                return _real(*args, **kw)
            self.stack.enter_context(mock.patch.object(os, name, wrap))
        real_open = builtins.open
        def fake_open(file, mode="r", *args, **kw):
            if spy.under(file):
                spy.opens.append((os.fspath(file), mode))
                if any(c in mode for c in "wax+"):
                    spy.writes.append(("open", os.fspath(file)))
            return real_open(file, mode, *args, **kw)
        self.stack.enter_context(mock.patch.object(builtins, "open", fake_open))
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)


class Instance(unittest.TestCase):
    """tmp/MO2-Autopilot: COPY, DELETE-NEW, IMMUTABLE and TRIAL-OWNED members, a snapshot, a pending marker and a bound engine."""
    INI = (b"[General]\r\ngamePath=@ByteArray(C:\\\\Games\\\\Skyrim)\r\nselected_profile=@ByteArray(Old)\r\n\r\n[Settings]\r\n"
           b"geometry=@ByteArray(\\x1\\xd9\\xd0)\r\nsize=@Size(1280 720)\r\nwindowState=@Variant(\\0\\0\\0\\x7f\\0\\0)\r\n")
    FILES = {"ModOrganizer.ini": INI, "other.ini": b"o", "empty.ini": b"", "ModOrganizer.exe": b"exe", "portable.txt": b"",
             "plugins/a.py": b"print(1)", "plugins/__pycache__/a.pyc": b"pyc", "logs/mo_interface.log": b"old\n",
             "mods/Old -nm-aaaaaaaaaaaa/meta.ini": b"m", "profiles/Trial/settings.ini": b"[General]\n", "profiles/Trial/saves/.keep": b"",
             f"mods/Mod -nm-{IID}/a.esp": b"esp", "modops/dedicated-instance.json": b"{}", f"modops/new-installs/{IID}/receipt.json": b"{}"}

    RUN_REL = "run"  # the run folder, relative to tmp (LauncherLayoutCliTests puts it where the launcher does)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root, self.run_dir, self.published = self.tmp / "MO2-Autopilot", self.tmp / self.RUN_REL, {}
        for rel, data in self.FILES.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.root / "overwrite").mkdir()
        self.scope = {"trees": ["profiles/Trial", f"mods/Mod -nm-{IID}", f"modops/new-installs/{IID}"],
                      "mutable": {".", "mods", "profiles", "modops", "modops/new-installs"}}
        self.ini = (self.root / "ModOrganizer.ini").read_bytes()
        self.preimage = self.scan()
        self.bundle, self.manifest = ap.LaunchRestore.snapshot(self.root, self.preimage["rows"], self.preimage, lambda: None)
        self.marker = {"run": str(self.run_dir), "snapshot_sha256": sha(ap.canonical(self.manifest)), "root_id": self.manifest["root_id"],
                       "launch_plan_sha256": "c" * 64}
        ap.LaunchRestore.write_marker(self.root, self.marker)
        self.before = fingerprint(self.root)

    def scan(self):
        return ap.TargetObservation.scan(self.root, lambda: None, rows=True, **self.scope)

    def receipt(self):
        """AUTO-S0 repair (D2): the hash-bound receipt of the owned launch that this restore undoes, as the production launch step makes it."""
        return ap.api.toolkit_sibling("autonomy").entry_receipt("launch", "observed_launch", self.run_dir.name, sha(ap.canonical(self.marker)))

    def engine(self, **kw):
        args = dict(check=lambda: None, bundle=self.bundle, ini=self.ini, read_ini=lambda: (self.root / "ModOrganizer.ini").read_bytes(),
                    marker=self.marker, census=NO_PROCESS, sleep=lambda s: None, rollback_receipt=self.receipt(), run_id=self.run_dir.name)
        args.update(kw)
        return ap.LaunchRestore(self.root, self.manifest, self.preimage["rows"], self.scope, **args)

    def settle(self, engine=None, **kw):
        args = dict(close=CLOSED, formal={"status": "PASS"}, pre_restore=CLEAN, publish=lambda name, raw: self.published.__setitem__(name, raw))
        args.update(kw)
        return (engine or self.engine()).settle(**args)

    def launch(self, crash=False):
        r = self.root
        (r / "ModOrganizer.ini.new").write_bytes(self.INI.replace(b"selected_profile=@ByteArray(Old)", b"selected_profile=@ByteArray(Trial)"))
        os.replace(r / "ModOrganizer.ini.new", r / "ModOrganizer.ini")  # rename-based update: a new inode
        with (r / "logs" / "mo_interface.log").open("ab") as stream:
            stream.write(b"launched\n")
        (r / "logs" / "new.log").write_bytes(b"new")
        (r / "overwrite" / ".lock").write_bytes(b"")
        (r / "ModOrganizer.ini.lock").write_bytes(b"1")
        (r / "plugins" / "__pycache__" / "extra.pyc").write_bytes(b"x")
        (r / "plugins" / "__pycache__" / "a.pyc").write_bytes(b"changed")
        (r / "webcache").mkdir()
        (r / "webcache" / "c.bin").write_bytes(b"cache")
        (r / "profiles/Trial/settings.ini").write_bytes(b"[General]\nchanged\n")  # TRIAL-OWNED: never restored
        (r / "profiles/Trial/saves/new.ess").write_bytes(b"save")
        if crash:
            (r / "crashDumps").mkdir()
            (r / "crashDumps" / "x.dmp").write_bytes(b"dump")

    def trial_files(self):
        return {rel: (self.root / rel).read_bytes() for rel in ("profiles/Trial/settings.ini", "profiles/Trial/saves/new.ess")}

    def pending(self):
        return ap.LaunchRestore.read_marker(self.root) == self.marker


class RowsTests(Instance):
    def test_the_rows_flag_is_additive_and_has_the_same_digest(self):
        plain = ap.TargetObservation.scan(self.root, lambda: None, **dict(self.scope, files={ap.MARKER_REL}))
        self.assertEqual(set(plain), {"schema", "sha256", "entries", "bytes"})
        self.assertEqual({k: v for k, v in self.preimage.items() if k != "rows"}, plain)
        self.assertEqual(len(self.preimage["rows"]), plain["entries"])
        self.assertEqual(ap._rows_digest(self.preimage["rows"]), plain["sha256"])
        self.assertFalse(any(r[0].startswith(("profiles/Trial", f"mods/Mod -nm-{IID}")) for r in self.preimage["rows"]), "trial trees are outside the rows")
        self.assertNotIn(ap.MARKER_REL, [r[0] for r in self.preimage["rows"]], "the pending marker is exempt")


class ClassTests(unittest.TestCase):
    def test_copy_and_delete_new_classes(self):
        L = ap.LaunchRestore
        for rel in ("ModOrganizer.ini", "other.INI", "logs/a.log", "logs/sub/b", "plugins/x/__pycache__/m.pyc", "plugins/__pycache__/m.pyc"):
            self.assertTrue(L.is_copy(rel), rel)
        for rel in ("ModOrganizer.exe", "plugins/a.py", "mods/x.ini", "profiles/p/settings.ini", "logs", "modops/x.ini", "downloads/a"):
            self.assertFalse(L.is_copy(rel), rel)
        for rel in ("overwrite", "overwrite/a/b", "logs/x", "CrashDumps/d.dmp", "webcache/c", "plugins/x/__pycache__", "plugins/x/__pycache__/n.pyc",
                    "ModOrganizer.ini.lock", "x.tmp", "ModOrganizer.ini.modops-tmp", "other.ini.modops-restore-tmp", ap.MARKER_REL + ".modops-tmp"):
            self.assertTrue(L.is_new(rel), rel)
        for rel in ("ModOrganizer.exe.modops-tmp", "plugins/a.py", "mods/x", "foo.ini", "modops/other", "profiles/Trial", "crashDumps.txt"):
            self.assertFalse(L.is_new(rel), rel)

    def test_the_clean_outcomes_are_a_closed_list_and_unknown_or_malformed_rows_are_blockers(self):
        self.assertEqual(ap.CLEAN_OUTCOMES, {("R7", "DEFER", "RUNTIME_OWNER_ACTIVE"), ("R8", "DEFER", "STEAM_NOT_RUNNING"),
                                             ("R8", "DEFER", "RUNTIME_SESSION_LOCKED"), ("F6", "DEFER", "RUNTIME_OWNER_INTERFERED"),
                                             ("F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")})
        row = ap.LaunchRestore.pre_restore_row
        self.assertTrue(row(CLEAN)[3])
        self.assertTrue(row({"table": "R", "row": "R7", "terminal": "DEFER", "code": "RUNTIME_OWNER_ACTIVE"})[3])
        for bad in (CRASH, {**CLEAN, "code": "RUNTIME_CRASH"}, {**CLEAN, "row": "F10"}, {**CLEAN, "terminal": "DEFER"}, {"table": "F", "row": "F6", "terminal": "DEFER", "code": "X"},
                    {**CLEAN, "extra": "x"}, {"row": "F9"}, None, "F9", [], {**CLEAN, "row": 9}, {"table": "F", "row": "R99", "terminal": "SURPRISE", "code": "Y"}):
            self.assertFalse(row(bad)[3], bad)
        self.assertEqual(row(None)[:3], ("MALFORMED", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED"))
        self.assertIn("run Restore the dedicated MO2 instance first", ap.RESTORE_PENDING_GUIDANCE)
        self.assertEqual(ap.RESTORE_PENDING_GUIDANCE, "launch-restore-pending.json exists: do not clear the lock; run Restore the dedicated MO2 instance first.")


class SnapshotTests(Instance):
    def test_the_bundle_holds_exactly_the_copy_files_in_row_order(self):
        paths = [f["path"] for f in self.manifest["files"]]
        self.assertEqual(paths, ["ModOrganizer.ini", "empty.ini", "logs/mo_interface.log", "other.ini", "plugins/__pycache__/a.pyc"])
        self.assertEqual(self.bundle, self.INI + self.FILES["logs/mo_interface.log"] + b"o" + b"pyc")
        self.assertIsNone(ap.LaunchRestore.manifest_problem(self.manifest, self.bundle))
        self.assertEqual(self.manifest["observation"], {k: self.preimage[k] for k in ("schema", "sha256", "entries", "bytes")})
        self.assertEqual(self.manifest["rows_sha256"], sha(ap.canonical(self.preimage["rows"])))
        self.assertEqual(self.manifest["root_id"], modops.dedicated_root_id(self.root))

    def test_limits_checkpoints_and_a_file_that_changed_since_the_scan(self):
        calls = [0]
        def check():
            calls[0] += 1
        rows = self.preimage["rows"]
        ap.LaunchRestore.snapshot(self.root, rows, self.preimage, check)
        copies = [f for f in self.manifest["files"]]
        self.assertEqual(calls[0], len(rows) + sum(3 if f["bytes"] else 2 for f in copies), "a check per row, before each open, per chunk and at EOF (empty files too)")
        for name, value in (("SNAPSHOT_MAX_FILES", 4), ("SNAPSHOT_MAX_BYTES", 10)):
            with self.subTest(name), mock.patch.object(ap, name, value), self.assertRaises(ap.Stop) as caught:
                ap.LaunchRestore.snapshot(self.root, rows, self.preimage, lambda: None)
            self.assertEqual(caught.exception.code, "RUNTIME_SNAPSHOT_LIMIT")
        (self.root / "other.ini").write_bytes(b"changed after the scan")
        with self.assertRaises(ap.Stop) as caught:
            ap.LaunchRestore.snapshot(self.root, rows, self.preimage, lambda: None)
        self.assertEqual(caught.exception.code, "RUNTIME_SNAPSHOT_CHANGED")
        for forged in (dict(self.preimage, sha256="0" * 64), dict(self.preimage, entries=1)):
            with self.assertRaises(ap.Stop) as caught:
                ap.LaunchRestore.snapshot(self.root, rows, forged, lambda: None)
            self.assertEqual(caught.exception.code, "RUNTIME_SNAPSHOT_INVALID", "the rows must be the preimage observation")

    def test_a_forged_manifest_is_refused(self):
        def forged(**change):
            m = json.loads(json.dumps(self.manifest))
            for key, value in change.items():
                if key == "path":
                    m["files"][0]["path"] = value
                elif key == "file":
                    m["files"][1].update(value)
                else:
                    m[key] = value
            return m
        for case in (forged(path="../outside.ini"), forged(path="C:\\outside.ini"), forged(path="/outside.ini"), forged(path="ModOrganizer.exe"),
                     forged(path="logs/../x.ini"), forged(path="OTHER.ini"), forged(file={"offset": 99}), forged(file={"sha256": "zz"}),
                     forged(file={"bytes": -1}), forged(bundle_bytes=1), forged(schema="x"), forged(extra=1), forged(trial=[]), forged(root_id=[1, 2])):
            self.assertIsNotNone(ap.LaunchRestore.manifest_problem(case, self.bundle), case["files"][0])
        self.assertEqual(ap.LaunchRestore.manifest_problem(self.manifest, self.bundle[:-1] + b"X"), "BUNDLE_MISMATCH")
        self.assertEqual(ap.LaunchRestore.manifest_problem(self.manifest, self.bundle + b"X"), "BUNDLE_MISMATCH")


class CleanRestoreTests(Instance):
    def test_a_clean_launch_is_restored_verified_and_the_marker_goes_last(self):
        self.launch()
        trial = self.trial_files()
        order = []
        real_remove = ap.LaunchRestore.remove_marker.__func__
        with mock.patch.object(ap.LaunchRestore, "remove_marker", classmethod(lambda cls, root, marker: (order.append(("marker", set(self.published))), real_remove(cls, root, marker)))):
            result = self.settle()
        self.assertEqual((result["row"], result["marker"], result["exit"], result["terminal"]), ("S7", "REMOVED", 0, None), result)
        self.assertEqual(order, [("marker", {"restore-record.json"})], "the record is published and verified before the marker is removed")
        self.assertFalse(modops.launch_restore_pending(self.root))
        self.assertNotEqual(self.scan()["sha256"], self.preimage["sha256"], "rename-based restores change inodes: only the normalized observation equals the preimage")
        self.assertEqual((self.root / "ModOrganizer.ini").read_bytes(), self.ini)
        self.assertEqual((self.root / "logs/mo_interface.log").read_bytes(), b"old\n")
        self.assertEqual((self.root / "plugins/__pycache__/a.pyc").read_bytes(), b"pyc")
        for gone in ("logs/new.log", "overwrite/.lock", "ModOrganizer.ini.lock", "plugins/__pycache__/extra.pyc", "webcache"):
            self.assertFalse((self.root / gone).exists(), gone)
        self.assertTrue((self.root / "overwrite").is_dir())
        self.assertEqual(self.trial_files(), trial, "TRIAL-OWNED changes are never restored")
        record = json.loads(self.published["restore-record.json"])
        self.assertEqual(sha(self.published["restore-record.json"]), result["restore_record_sha256"])
        ini = next(r for r in record["restored"] if r["path"] == "ModOrganizer.ini")
        self.assertNotEqual(ini["stamp"][1], next(r for r in self.preimage["rows"] if r[0] == "ModOrganizer.ini")[3], "rename-based: a new inode")
        self.assertEqual(record["parents"][0]["path"], ".")
        # closure (no bundle needed): the same checks pass again
        self.assertIsNone(self.engine(bundle=None, marker=None).verify_restored(record))

    def test_the_restore_runs_no_stop_deadline_or_owner_guard(self):
        """DELIV-2 / ASTRA-7: a STOP file, a passed stage deadline and an owner process during the restore and its verification change nothing."""
        self.launch()
        (self.run_dir).mkdir(parents=True)
        (self.run_dir / "STOP").write_bytes(b"")
        def forbidden(*a, **k):
            raise AssertionError("a cooperative guard ran during the restore")
        with mock.patch.object(ap, "check_stops", forbidden), mock.patch.object(ap, "owner_processes", forbidden), \
                mock.patch.object(modops, "running_tools", forbidden), mock.patch.object(ap.RunJournal, "check", forbidden):
            result = self.settle(self.engine(check=lambda: None))
        self.assertEqual(result["row"], "S7", result)

    def test_the_webcache_is_never_opened_and_deleted_files_are_hashed_only_within_bounds(self):
        self.launch()
        with Spy(self.root) as spy:
            self.assertEqual(self.settle()["row"], "S7")
        self.assertEqual([o for o in spy.opens if "webcache" in o[0].casefold()], [], "webcache content is never read")
        removed = {r["path"]: r for r in json.loads(self.published["restore-record.json"])["removed"]}
        self.assertIsNone(removed["webcache/c.bin"]["sha256"])
        self.assertEqual(removed["webcache/c.bin"]["bytes"], 5)
        self.assertEqual(removed["logs/new.log"]["sha256"], sha(b"new"))
        self.assertEqual(removed["webcache"]["kind"], "dir")

    def test_restored_files_that_are_tampered_with_afterwards_fail_the_verification(self):
        self.launch()
        self.assertEqual(self.settle()["row"], "S7")
        record = json.loads(self.published["restore-record.json"])
        engine = lambda: self.engine(bundle=None, marker=None)
        self.assertIsNone(engine().verify_restored(record))
        ini = self.root / "ModOrganizer.ini"
        stamp = ini.stat().st_mtime_ns
        ini.write_bytes(self.ini.replace(b"Old", b"Odd"))  # same length, bytes differ ...
        os.utime(ini, ns=(stamp, stamp))  # ... and the same mtime: only the byte check can see it
        self.assertEqual(engine().verify_restored(record), "RESTORED_BYTES")
        ini.write_bytes(self.ini)
        os.utime(ini, ns=(stamp + 1_000_000_000, stamp + 1_000_000_000))
        self.assertEqual(engine().verify_restored(record), "RESTORED_METADATA")
        os.utime(ini, ns=(stamp, stamp))
        self.assertIsNone(engine().verify_restored(record))
        logs = self.root / "logs"
        mtime = logs.stat().st_mtime_ns
        (logs / "late.log").write_bytes(b"late")
        os.utime(logs, ns=(mtime, mtime))
        self.assertEqual(engine().verify_restored(record), "NAME_SET")
        (logs / "late.log").unlink()
        os.utime(logs, ns=(mtime, mtime))
        self.assertIsNone(engine().verify_restored(record))

    def test_only_the_rows_the_record_lists_are_normalized(self):
        self.launch()
        self.assertEqual(self.settle()["row"], "S7")
        record = json.loads(self.published["restore-record.json"])
        for rel in ("other.ini", "plugins/a.py", "empty.ini"):  # unlisted: COPY untouched by the launch, IMMUTABLE, COPY empty
            path = self.root / rel
            before, stamp = path.read_bytes(), path.stat().st_mtime_ns
            path.write_bytes(before + b"!")
            self.assertEqual(self.engine(bundle=None, marker=None).verify_restored(record), "OBSERVATION", rel)
            path.write_bytes(before)
            os.utime(path, ns=(stamp, stamp))
        self.assertIsNone(self.engine(bundle=None, marker=None).verify_restored(record), "putting the bytes and mtime back passes again")
        extra = json.loads(json.dumps(record))
        extra["restored"].append({"path": "other.ini", "bytes": 1, "sha256": sha(b"o"), "stamp": [0, 0, 0, 0, 1]})
        self.assertEqual(self.engine(bundle=None, marker=None).verify_restored(extra), "RESTORED_METADATA", "a record cannot widen what is normalized")
        for forged in ({"restored": [{"path": "plugins/a.py", "bytes": 8, "sha256": sha(b"print(1)"), "stamp": [0, 0, 0, 0, 1]}]},
                       {"parents": [{"path": "plugins/a.py", "stamp": [0, 0, 0, 0, 1]}]}, {"snapshot_sha256": "0" * 64}, {"root_id": ["1", "2"]}):
            self.assertIn(self.engine(bundle=None, marker=None).verify_restored({**record, **forged}), ("RECORD_FOREIGN", "RECORD_INVALID"), forged)


class MarkerUnlinkRetryTests(Instance):
    """D5: the launcher's timer reads the marker every second, so the restore's final unlink can meet a sharing violation. That one error is retried a few times, bounded;
    nothing else is retried, and the last failure still fails the restore (a locked file is never forced)."""
    MARKER = "launch-restore-pending.json"

    def sharing(self):
        exc = OSError(13, "The process cannot access the file because it is being used by another process", None, 32)
        self.assertEqual(getattr(exc, "winerror", None), 32, "this error is the sharing violation on Windows")
        return exc

    def failing(self, errors):
        """os.unlink that raises the next of `errors` for the marker (None = delete it), then deletes it; any other path is unlinked as usual."""
        real, calls, queue = os.unlink, [], list(errors)

        def unlink(path, *args, **kwargs):
            if str(path).endswith(self.MARKER):
                calls.append(1)
                if queue:
                    error = queue.pop(0)
                    if error is not None:
                        raise error
            return real(path, *args, **kwargs)
        return unlink, calls

    def remove(self, errors):
        unlink, calls = self.failing(errors)
        pauses = []
        with mock.patch.object(ap.os, "unlink", unlink), mock.patch.object(ap, "marker_unlink_sleep", pauses.append):
            try:
                ap.LaunchRestore.remove_marker(self.root, self.marker)
                outcome = None
            except OSError as exc:
                outcome = exc
        return outcome, len(calls), pauses

    def test_a_sharing_violation_is_retried_and_the_marker_goes(self):
        outcome, calls, pauses = self.remove([self.sharing(), self.sharing(), self.sharing()])
        self.assertEqual((outcome, calls, pauses), (None, 4, [0.2, 0.2, 0.2]))
        self.assertFalse(modops.launch_restore_pending(self.root))

    def test_the_retry_is_bounded_five_tries_four_pauses_and_the_last_failure_surfaces(self):
        self.assertEqual((ap.MARKER_UNLINK_TRIES, ap.MARKER_UNLINK_PAUSE, ap.MARKER_SHARING_VIOLATION), (5, 0.2, 32))
        outcome, calls, pauses = self.remove([self.sharing() for _ in range(9)])
        self.assertIsInstance(outcome, OSError)
        self.assertEqual((outcome.winerror, calls, pauses), (32, 5, [0.2] * 4))
        self.assertTrue(modops.launch_restore_pending(self.root), "the marker stays when the unlink never worked")

    def test_the_fifth_try_can_still_succeed(self):
        outcome, calls, pauses = self.remove([self.sharing() for _ in range(4)])
        self.assertEqual((outcome, calls, len(pauses)), (None, 5, 4))
        self.assertFalse(modops.launch_restore_pending(self.root))

    def test_any_other_error_is_not_retried(self):
        for error in (OSError(13, "Access is denied", None, 5), PermissionError(13, "denied"), FileNotFoundError(2, "gone"), OSError(5, "io")):
            with self.subTest(repr(error)):
                outcome, calls, pauses = self.remove([error])
                self.assertIs(outcome, error)
                self.assertEqual((calls, pauses), (1, []))
                self.assertTrue(modops.launch_restore_pending(self.root))

    def test_a_marker_that_changed_is_refused_before_any_unlink(self):
        unlink, calls = self.failing([])
        with mock.patch.object(ap.os, "unlink", unlink), self.assertRaises(ap.Stop) as caught:
            ap.LaunchRestore.remove_marker(self.root, dict(self.marker, run="x"))
        self.assertEqual((caught.exception.code, len(calls)), ("RUNTIME_MARKER_INVALID", 0))

    def test_a_restore_whose_final_unlink_meets_a_reader_still_ends_s7_removed(self):
        self.launch()
        unlink, calls = self.failing([self.sharing(), self.sharing()])
        with mock.patch.object(ap.os, "unlink", unlink), mock.patch.object(ap, "marker_unlink_sleep", lambda s: None):
            result = self.settle()
        self.assertEqual((result["row"], result["marker"], result["exit"], result["terminal"]), ("S7", "REMOVED", 0, None), result)
        self.assertEqual(len(calls), 3)
        self.assertFalse(modops.launch_restore_pending(self.root))

    def test_a_restore_whose_final_unlink_never_works_is_s5_with_the_marker_kept(self):
        self.launch()
        unlink, calls = self.failing([self.sharing() for _ in range(20)])
        with mock.patch.object(ap.os, "unlink", unlink), mock.patch.object(ap, "marker_unlink_sleep", lambda s: None):
            result = self.settle()
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"]), ("S5", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5), result)
        self.assertEqual(len(calls), 5)
        self.assertTrue(modops.launch_restore_pending(self.root), "a failed final unlink keeps the marker")

    @unittest.skipUnless(os.name == "nt", "the sharing violation of an open handle is the Windows behaviour")
    def test_a_real_reader_that_lets_go_within_the_bound_does_not_fail_the_restore(self):
        import threading
        path = self.root / "modops" / self.MARKER
        reader = open(path, "rb")  # CPython opens with read and write sharing but not delete: the unlink meets ERROR_SHARING_VIOLATION
        self.addCleanup(reader.close)
        with self.assertRaises(PermissionError) as direct:
            os.unlink(path)
        self.assertEqual(direct.exception.winerror, 32, "the control: an open reader does block a plain unlink")
        timer = threading.Timer(0.3, reader.close)
        timer.start()
        self.addCleanup(timer.join)
        ap.LaunchRestore.remove_marker(self.root, self.marker)
        self.assertFalse(modops.launch_restore_pending(self.root))

    @unittest.skipUnless(os.name == "nt", "the sharing violation of an open handle is the Windows behaviour")
    def test_a_real_reader_that_never_lets_go_still_fails_after_the_bounded_retries(self):
        path = self.root / "modops" / self.MARKER
        reader = open(path, "rb")
        self.addCleanup(reader.close)
        started = time.monotonic()
        with self.assertRaises(PermissionError) as caught:
            ap.LaunchRestore.remove_marker(self.root, self.marker)
        self.assertEqual(caught.exception.winerror, 32)
        self.assertGreaterEqual(time.monotonic() - started, 0.8 - 0.05)
        self.assertTrue(path.exists())


class BlockerTests(Instance):
    """ASTRA-5 and R3 finding 14: after a crash, a regression, malformed evidence or a formal-protection failure the instance is not touched."""
    def blocked(self, expected_row, expected_code, expected_terminal, *, launched=False, **kw):
        if not launched:
            self.launch()
        before = fingerprint(self.root)
        with Spy(self.root) as spy:
            result = self.settle(**kw)
        self.assertEqual((result["row"], result["code"], result["terminal"]), (expected_row, expected_code, expected_terminal), result)
        self.assertEqual(spy.writes, [], "no instance write or deletion")
        self.assertEqual(fingerprint(self.root), before)
        self.assertTrue(self.pending(), "the pending marker is retained")
        self.assertEqual(json.loads(self.published["launch-restore-result.json"])["row"], expected_row, "diagnostic evidence is published")
        return result

    def test_a_crash_with_a_crash_dump_keeps_everything_and_preserves_the_evidence(self):
        self.launch(crash=True)
        imported = {}
        with Spy(self.root) as spy:
            found = self.engine().capture_evidence(lambda name, raw: imported.__setitem__(name, raw))
        self.assertEqual(spy.writes, [])
        self.assertEqual(found["crash_dumps"], ["crashDumps", "crashDumps/x.dmp"])
        self.assertEqual(imported, {"evidence/crashDumps/x.dmp": b"dump", "evidence/logs/mo_interface.log": b"old\nlaunched\n", "evidence/logs/new.log": b"new"})
        self.assertNotIn("evidence/webcache/c.bin", imported)
        self.published.clear()
        result = self.blocked("S2b", "RUNTIME_CRASH", "HARD_STOP", launched=True, pre_restore=CRASH)
        self.assertEqual((result["exit"], result["marker"], result["alarm"]), (1, "RETAINED", False))
        self.assertTrue((self.root / "crashDumps" / "x.dmp").exists())

    def test_a_regression_keeps_the_instance_exactly_as_it_was(self):
        facts = {"crash_logs": [], "exited_after_s": 3}
        result = self.blocked("S2b", "RUNTIME_REGRESSION", "HARD_STOP", facts=facts,
                              pre_restore={"table": "F", "row": "F10", "terminal": "HARD_STOP", "code": "RUNTIME_REGRESSION"})
        self.assertEqual(result["facts"], facts, "the read-only result.json facts travel with the row")
        self.assertEqual(json.loads(self.published["launch-restore-result.json"])["facts"], facts)

    def test_malformed_or_unknown_pre_restore_evidence_is_a_blocker(self):
        for bad in (None, {"row": "F9"}, {**CLEAN, "extra": 1}, {**CLEAN, "code": "RUNTIME_CRASH"}, "F9", {**CLEAN, "row": "F10"}):
            with self.subTest(bad=bad):
                self.setUp()
                result = self.blocked("S2b", "RUNTIME_OUTCOME_UNLISTED", "HARD_STOP", pre_restore=bad)
                self.assertEqual(result["pre_restore"], "MALFORMED")

    def test_a_formal_protection_failure_or_change_is_a_safety_fact_with_no_restore(self):
        for status, code in (("UNVERIFIED", "FORMAL_SAVE_PROTECTION_FAILED"), ("CHANGED", "FORMAL_SAVE_CHANGED"), (None, "FORMAL_SAVE_PROTECTION_FAILED")):
            with self.subTest(status=status):
                self.setUp()
                result = self.blocked("S2", code, "HARD_STOP", formal={"status": status} if status else "garbage")
                self.assertEqual((result["exit"], result["alarm"], result["safety"]), (1, True, True))

    def test_retained_crash_dump_entries_are_removed_only_by_the_owner_started_recovery(self):
        self.launch(crash=True)
        self.assertEqual(self.settle(pre_restore=CRASH)["row"], "S2b")
        self.assertTrue((self.root / "crashDumps" / "x.dmp").exists())
        census = iter([{"complete": True, "matches": [{"name": "SkyrimSE.exe", "pid": 7}]}, {"complete": True, "matches": []}])
        deferred = self.settle(self.engine(census=lambda: {"complete": False, "matches": []}), recovery=True, close=None, pre_restore=None)
        self.assertEqual(deferred["row"], "S3")
        self.assertTrue((self.root / "crashDumps" / "x.dmp").exists())
        busy = self.settle(self.engine(census=lambda: next(census)), recovery=True, close=None, pre_restore=None)
        self.assertEqual((busy["row"], busy["marker"]), ("S4", "RETAINED"), "review S0-2 E3: owner activity defers the recovery at its entry; it does not wait for the program to close")
        self.assertTrue((self.root / "crashDumps" / "x.dmp").exists())
        result = self.settle(self.engine(census=lambda: next(census)), recovery=True, close=None, pre_restore=None)
        self.assertEqual((result["row"], result["recovery"], result["marker"]), ("S7", True, "REMOVED"), result)
        self.assertFalse((self.root / "crashDumps").exists())
        self.assertEqual((self.root / "ModOrganizer.ini").read_bytes(), self.ini)
        self.published.clear()
        self.setUp()
        self.launch()
        refused = self.settle(recovery=True, close=None, pre_restore=None, formal={"status": "UNVERIFIED"})
        self.assertEqual(refused["row"], "S2", "recovery still needs a proven formal state")


class TableSTests(Instance):
    def refused(self, row, code, terminal, exit_code, **kw):
        self.launch()
        before = fingerprint(self.root)
        with Spy(self.root) as spy:
            result = self.settle(**kw)
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"]), (row, code, terminal, exit_code), result)
        self.assertEqual((spy.writes, fingerprint(self.root)), ([], before), "nothing was written")
        self.assertTrue(self.pending())
        return result

    def test_s1_an_unproven_teardown_stops_before_any_restore(self):
        for close in (None, {**CLOSED, "job_acquired": False}, {**CLOSED, "cleanup_proven": None}, {**CLOSED, "close_errors": ["x"]},
                      {**CLOSED, "forced": {"accounting_after": "NOT_EMPTY"}}, {**CLOSED, "forced": "yes"}, "closed"):
            with self.subTest(close=close):
                self.setUp()
                self.refused("S1", "RUNTIME_CLEANUP_UNPROVEN", "ROLLBACK_FAILED", 5, close=close)
        self.setUp()
        self.launch()
        self.assertEqual(self.settle(close={**CLOSED, "forced": {"accounting_after": "EMPTY"}})["row"], "S7", "a proven forced cleanup is not S1")

    def test_s3_an_incomplete_census_a_missing_marker_or_an_exception(self):
        self.refused("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, engine=self.engine(census=lambda: {"complete": False, "matches": []}))
        self.setUp()
        self.refused("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, engine=self.engine(census=lambda: (_ for _ in ()).throw(OSError("census"))))
        self.setUp()
        self.refused("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, engine=self.engine(marker=dict(self.marker, run="elsewhere")))
        self.setUp()
        self.launch()
        os.unlink(self.root / "modops/launch-restore-pending.json")
        self.assertEqual(self.settle()["reasons"], ["RUNTIME_MARKER_INVALID"])

    def test_the_rollback_entry_needs_the_receipt_of_the_launch_it_undoes_and_writes_nothing_without_it(self):
        """AUTO-S0 repair D2 and D6 (review S0-1): the restore asks the rollback entry of tools/autonomy.py immediately before its first write. The entry keeps its exemption from
        the Stop and consent checks (a restore must still run), but it needs the hash-bound receipt of the owned launch of this run; without it the decision is a HARD_STOP and
        the restore writes nothing and keeps the marker (a row of Table S, never a quiet pass)."""
        autonomy = ap.api.toolkit_sibling("autonomy")
        good = self.receipt()
        run = self.run_dir.name
        for label, receipt, run_id in (("no receipt", None, run), ("another run", good, "elsewhere"), ("no run", good, None), ("tampered digest", dict(good, sha256="0" * 64), run),
                                       ("tampered evidence", dict(good, evidence_sha256="1" * 64), run),
                                       ("a promotion receipt", autonomy.entry_receipt("promotion", "local_promotion", run, "a" * 64), run),
                                       ("a receipt of an unrelated entry", autonomy.entry_receipt("install_publish", "autopilot", run, "a" * 64), run)):
            with self.subTest(label):
                self.setUp()
                result = self.refused("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, engine=self.engine(rollback_receipt=receipt, run_id=run_id))
                self.assertTrue(result["reasons"][0].startswith("ROLLBACK_"), result["reasons"])
        self.setUp()
        self.launch()
        self.assertEqual(self.settle()["row"], "S7", "control: the receipt of this launch releases the restore")

    def test_s4_owner_activity_defers_at_the_rollback_entry_without_waiting_or_writing(self):
        """Review S0-2 E3 and S0-3 H1: the activity is evaluated once, at the rollback entry. There is no sleep until idle and no restore in the same call: S4 is a non-mutating
        DEFER (terminal DEFER, exit 4, no alarm) with the marker retained and nothing written; a later, separately started Restore revalidates and restores."""
        now, sleeps, checks, calls = [0.0], [], [0], [0]
        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds
        def active():
            calls[0] += 1
            return {"complete": True, "matches": [{"name": "ModOrganizer.exe", "pid": 3}]}
        self.launch()
        before = fingerprint(self.root)
        engine = self.engine(census=active, sleep=sleep, clock=lambda: now[0], check=lambda: checks.__setitem__(0, checks[0] + 1))
        result = self.settle(engine)
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"], result["alarm"], result["marker"]),
                         ("S4", "RUNTIME_RESTORE_DEFERRED", "DEFER", 4, False, "RETAINED"), "activity is a DEFER with exit 4 and no alarm, never a HARD_STOP")
        published_result = json.loads(self.published["launch-restore-result.json"])
        self.assertEqual((published_result["row"], published_result["terminal"], published_result["exit"], published_result["alarm"], published_result["marker"]),
                         ("S4", "DEFER", 4, False, "RETAINED"), "the published restore result says the same")
        self.assertNotIn("RUNTIME_RESTORE_DEFERRED", ap.RUNTIME_ALARM_CODES, "ordinary activity is not an alarm code")
        self.assertEqual(ap.RUNTIME_ROWS["S4"], ("DEFER", "RUNTIME_RESTORE_DEFERRED", 4))
        self.assertEqual(ap.RECOVERY_REUSED["RUNTIME_RESTORE_DEFERRED"], ("DEFER", 4), "the owner-started recovery reports the same deferral")
        self.assertEqual((sleeps, now[0], checks[0], calls[0]), ([], 0.0, 0, 1), "no sleep, no clock advance, no post-launch check, one census")
        self.assertFalse(hasattr(ap, "RESTORE_WAIT") or hasattr(ap, "RESTORE_POLL"), "the wait and its poll interval are gone")
        self.assertEqual(fingerprint(self.root), before)
        self.assertTrue(self.pending(), "the marker is kept")
        self.assertEqual(self.published["launch-restore-result.json"] and json.loads(self.published["launch-restore-result.json"])["row"], "S4", "the deferral is published")
        # the owner closing the program a moment later does not make the same call restore: the second answer of the census is never asked for
        answers = iter([{"complete": True, "matches": [{"name": "x", "pid": 1}]}, {"complete": True, "matches": []}])
        deferred = self.settle(self.engine(census=lambda: next(answers)))
        self.assertEqual(deferred["row"], "S4")
        self.assertEqual(fingerprint(self.root), before)
        # a later Restore, started separately, asks again and restores
        self.assertEqual(self.settle(self.engine(census=lambda: next(answers)))["row"], "S7", "a separately started Restore revalidates and restores once the census is empty")
        # the owner-started recovery path defers the same way
        self.setUp()
        self.launch()
        again = self.settle(self.engine(census=active), recovery=True)
        self.assertEqual((again["row"], again["code"], again["terminal"], again["exit"], again["alarm"], again["marker"], again["recovery"]),
                         ("S4", "RUNTIME_RESTORE_DEFERRED", "DEFER", 4, False, "RETAINED", True))
        # every genuine protection refusal is unchanged: it is still a HARD_STOP with its alarm (only the activity refusal became a deferral)
        self.setUp()
        self.launch()
        changed = self.settle(formal={"status": "CHANGED"})
        self.assertEqual((changed["row"], changed["terminal"], changed["exit"], changed["alarm"], changed["marker"]), ("S2", "HARD_STOP", 1, True, "RETAINED"))
        self.setUp()
        self.launch()
        incomplete = self.settle(self.engine(census=lambda: {"complete": False, "matches": []}))
        self.assertEqual((incomplete["row"], incomplete["terminal"], incomplete["exit"], incomplete["alarm"], incomplete["marker"]), ("S3", "HARD_STOP", 1, True, "RETAINED"))
        self.assertEqual(sleeps, [], "still no sleep")

    def test_s5_a_bad_bundle_a_failed_write_a_failed_verification_a_budget_overrun_and_an_unpublishable_record(self):
        self.launch()
        before = fingerprint(self.root)
        bad = self.settle(self.engine(bundle=self.bundle[:-1] + b"X"))
        self.assertEqual((bad["row"], bad["code"], bad["terminal"], bad["exit"]), ("S5", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5))
        self.assertEqual(self.settle(self.engine(bundle=None))["row"], "S5")
        self.assertEqual(fingerprint(self.root), before, "a bundle that does not verify writes nothing")
        with mock.patch.object(os, "replace", side_effect=OSError("disk")):
            failed = self.settle()
        self.assertEqual((failed["row"], failed["reasons"]), ("S5", ["OSError"]))
        self.assertTrue(self.pending(), "marker kept")
        self.assertFalse(list(self.root.glob("*.modops-restore-tmp")), "no temp file is left behind")
        with mock.patch.object(ap.LaunchRestore, "verify_restored", return_value="OBSERVATION"):
            mismatch = self.settle()
        self.assertEqual((mismatch["row"], mismatch["reasons"]), ("S5", ["OBSERVATION"]))
        self.assertTrue(self.pending(), "a restore that does not verify keeps the marker")
        self.setUp()
        self.launch()
        ticks = iter(range(0, 10_000, 400))
        late = self.settle(self.engine(clock=lambda: next(ticks)))
        self.assertEqual((late["row"], late["reasons"]), ("S5", ["RUNTIME_RESTORE_BUDGET"]))
        self.setUp()
        self.launch()
        def refuse(name, raw):
            if name == "restore-record.json":
                raise OSError("full")
            self.published[name] = raw
        self.assertEqual(self.settle(publish=refuse)["row"], "S5")
        self.assertTrue(self.pending())
        self.assertEqual(self.settle()["row"], "S7", "a failed attempt is repeatable: the restore is idempotent")

    def test_s6_an_immutable_change_an_unknown_new_entry_or_too_many_deletions_write_nothing(self):
        for name, mutate in (("immutable byte", lambda: (self.root / "plugins/a.py").write_bytes(b"print(2)")),
                             ("unknown new entry", lambda: (self.root / "surprise.dll").write_bytes(b"x")),
                             ("new folder", lambda: (self.root / "cache").mkdir()),
                             ("vanished immutable", lambda: (self.root / "portable.txt").unlink()),
                             ("unexplained folder stamp", lambda: os.utime(self.root / "mods" / "Old -nm-aaaaaaaaaaaa", ns=(1, 1))),
                             ("new file in a protected area", lambda: (self.root / "plugins" / "new.py").write_bytes(b"x")),
                             ("new root ini", lambda: (self.root / "new.ini").write_bytes(b"x"))):
            with self.subTest(name):
                self.setUp()
                mutate()
                self.refused_after_mutation("S6", "RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5)
        self.setUp()
        for i in range(5):
            (self.root / "logs" / f"n{i}.log").write_bytes(b"x")
        with mock.patch.object(ap, "REMOVE_MAX_ENTRIES", 3):
            self.refused_after_mutation("S6", "RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5)

    def refused_after_mutation(self, row, code, terminal, exit_code):
        before = fingerprint(self.root)
        with Spy(self.root) as spy:
            result = self.settle()
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"]), (row, code, terminal, exit_code), result)
        self.assertEqual((spy.writes, fingerprint(self.root)), ([], before))
        self.assertTrue(self.pending())

    def test_a_read_only_new_file_is_never_forced_and_surfaces_as_s5_with_the_marker_kept(self):
        self.launch()
        locked = self.root / "overwrite" / ".lock"
        os.chmod(locked, stat.S_IREAD)
        self.addCleanup(os.chmod, locked, stat.S_IWRITE)
        result = self.settle()
        self.assertEqual((result["row"], result["terminal"], result["exit"]), ("S5", "ROLLBACK_FAILED", 5), result)
        self.assertTrue(locked.exists())
        self.assertTrue(self.pending())

    def test_s6_a_junction_under_overwrite_is_not_followed_or_removed(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "precious.txt").write_bytes(b"keep")
        junction(self, self.root / "overwrite" / "link", outside)
        self.launch()
        result = self.settle()
        self.assertEqual((result["row"], result["terminal"]), ("S6", "ROLLBACK_FAILED"))
        self.assertEqual((outside / "precious.txt").read_bytes(), b"keep")
        self.assertTrue(self.pending())


class RemoveSwapTests(Instance):
    """F-xr-2: LaunchRestore._remove lstats a new folder and then scans it. A same-user process that swaps the folder in that window (for a junction, another folder or a file) must not
    make the scan, the hashing and the unlinks leave the instance: the folder is checked again, immediately before the scan, to be the same plain folder, and any change is S5 with
    the marker kept. The seam is the re-check itself: the swap happens just before it, which is after the first lstat and before the scan."""

    def swapped(self, swap):
        """settle() with `swap(path)` run once, for the first DELETE-NEW folder the removal re-checks (webcache), between the first lstat and the re-check."""
        self.launch()
        real, hits = ap.LaunchRestore._same_plain_dir, []

        def seam(path, long, before):
            if path.name == "webcache" and not hits:
                hits.append(path)
                swap(path)
            return real(path, long, before)
        with mock.patch.object(ap.LaunchRestore, "_same_plain_dir", staticmethod(seam)):
            return self.settle(), hits

    def assert_refused(self, result, hits):
        self.assertEqual(len(hits), 1, "the re-check ran for the folder that was swapped")
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"]), ("S5", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5), result)
        self.assertEqual(result["reasons"], ["RUNTIME_RESTORE_PATH"])
        self.assertTrue(self.pending(), "the marker is kept")

    def test_a_folder_swapped_for_a_junction_before_the_scan_is_refused_and_nothing_outside_is_touched(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "precious.txt").write_bytes(b"keep")
        link_made = []

        def swap(path):
            os.rename(path, path.with_name("webcache.moved"))
            junction(self, path, outside)
            link_made.append(path)
        with Spy(outside) as spy:
            result, hits = self.swapped(swap)
        self.assert_refused(result, hits)
        self.assertEqual((outside / "precious.txt").read_bytes(), b"keep")
        self.assertEqual((spy.writes, spy.opens), ([], []), "nothing outside the instance was written, hashed or opened")
        self.assertEqual(os.listdir(outside), ["precious.txt"])

    def test_a_folder_swapped_for_another_plain_folder_before_the_scan_is_refused(self):
        def swap(path):
            os.rename(path, path.with_name("webcache.moved"))
            path.mkdir()
            (path / "other.bin").write_bytes(b"not what was there")
        result, hits = self.swapped(swap)
        self.assert_refused(result, hits)
        self.assertEqual((self.root / "webcache" / "other.bin").read_bytes(), b"not what was there", "the swapped-in folder was not scanned or emptied")

    def test_a_folder_swapped_for_a_file_before_the_scan_is_refused(self):
        def swap(path):
            os.rename(path, path.with_name("webcache.moved"))
            path.write_bytes(b"a file now")
        result, hits = self.swapped(swap)
        self.assert_refused(result, hits)
        self.assertEqual((self.root / "webcache").read_bytes(), b"a file now")

    def test_the_parent_check_of_a_top_level_entry_is_a_plain_chain(self):
        """Repair 1: a top-level entry has no scanned parent; the folder it is in is only checked to be a plain chain, before the entry is looked at and before it is deleted."""
        outside = self.tmp / "outside-top"
        (outside / "inner").mkdir(parents=True)
        junction(self, self.tmp / "link-top", outside)
        self.assertIsNone(ap.LaunchRestore._parent_unchanged(self.root / "overwrite" / "x", None))
        with self.assertRaises(ap.Stop) as caught:
            ap.LaunchRestore._parent_unchanged(self.tmp / "link-top" / "inner" / "x", None)
        self.assertEqual(caught.exception.code, "RUNTIME_RESTORE_PATH")

    # ---- repair 1: the swap AFTER the scan. Every child is lstat'd, hashed and unlinked through the folder's path again, so the folder is re-checked before each of those, and the
    # folder itself again before it goes. The swaps below happen exactly there (a seam each); the file of the same name outside the instance is a canary.
    def sub_and_outside(self):
        """logs/sub/x.log (a new folder the removal scans and whose files it hashes) and an outside folder holding a file of the same name."""
        sub, outside = self.root / "logs" / "sub", self.tmp / "outside-sub"
        sub.mkdir()
        (sub / "x.log").write_bytes(b"inside")
        outside.mkdir()
        (outside / "x.log").write_bytes(b"precious")
        return sub, outside

    def to_junction(self, sub, outside):
        os.rename(sub, sub.with_name("sub.moved"))
        junction(self, sub, outside)

    def armed_swap(self, seams, sub, outside):
        """settle() with the seams of `seams` (a dict: "scan", "read" or "unlink" -> True) swapping logs/sub for a junction to `outside` at that moment, once, while the removal
        works on logs/sub."""
        self.launch()
        done, armed, hashed_after = [], [], []
        real_check, real_scandir, real_read, real_unlink = ap.LaunchRestore._same_plain_dir, os.scandir, ap.LaunchRestore._read.__func__, os.unlink

        def swap():
            if armed and not done:
                done.append(1)
                self.to_junction(sub, outside)

        def check(path, long, before):
            if path.name == "sub":
                armed.append(1)
            return real_check(path, long, before)

        class Scan:
            def __init__(this, inner):
                this.inner = inner

            def __enter__(this):
                return this.inner.__enter__()

            def __exit__(this, *exc):
                result = this.inner.__exit__(*exc)
                swap()  # the listing is done and the first child is not touched yet
                return result

        def scandir(path, *args, **kwargs):
            inner = real_scandir(path, *args, **kwargs)
            return Scan(inner) if seams.get("scan") and armed and not done and os.path.basename(os.fspath(path)) == "sub" else inner

        def read(cls, path, row, check_):
            if done and os.path.normcase(str(path)).startswith(os.path.normcase(str(sub)) + os.sep):
                hashed_after.append(str(path))  # a file read through the swapped folder (Spy cannot see it: its path is still inside the instance); a read elsewhere is not that
            data = real_read(cls, path, row, check_)
            if seams.get("read") and path.name == "x.log":
                swap()  # the bytes of the file were hashed through the real folder; the unlink has not run
            return data

        def unlink(path, *args, **kwargs):
            real_unlink(path, *args, **kwargs)
            if seams.get("unlink") and os.path.basename(os.fspath(path)) == "x.log":
                swap()  # the last child is gone; the folder itself has not been removed
        with mock.patch.object(ap.LaunchRestore, "_same_plain_dir", staticmethod(check)), mock.patch.object(os, "scandir", scandir), \
                mock.patch.object(ap.LaunchRestore, "_read", classmethod(read)), mock.patch.object(os, "unlink", unlink):
            result = self.settle()
        self.hashed_after_the_swap = hashed_after
        return result, done

    def assert_swap_refused(self, result, done, outside, spy):
        self.assertEqual(len(done), 1, "the swap seam was reached")
        self.assertEqual(self.hashed_after_the_swap, [], "nothing was hashed through the swapped folder")
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"]), ("S5", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5), result)
        self.assertEqual(result["reasons"], ["RUNTIME_RESTORE_PATH"])
        self.assertTrue(self.pending(), "the marker is kept")
        self.assertEqual((outside / "x.log").read_bytes(), b"precious", "the file outside the instance was not deleted")
        self.assertEqual(os.listdir(outside), ["x.log"])
        self.assertEqual((spy.writes, spy.opens), ([], []), "nothing outside the instance was written, hashed or opened")

    def test_a_folder_swapped_for_a_junction_after_the_scan_is_not_hashed_or_emptied(self):
        sub, outside = self.sub_and_outside()
        with Spy(outside) as spy:
            result, done = self.armed_swap({"scan": True}, sub, outside)
        self.assert_swap_refused(result, done, outside, spy)

    def test_a_folder_swapped_for_a_junction_between_the_hash_and_the_unlink_is_not_emptied(self):
        sub, outside = self.sub_and_outside()
        with Spy(outside) as spy:
            result, done = self.armed_swap({"read": True}, sub, outside)
        self.assert_swap_refused(result, done, outside, spy)

    def test_a_folder_swapped_for_a_junction_before_its_own_removal_is_kept(self):
        sub, outside = self.sub_and_outside()
        with Spy(outside) as spy:
            result, done = self.armed_swap({"unlink": True}, sub, outside)
        self.assert_swap_refused(result, done, outside, spy)
        self.assertTrue(os.path.lexists(sub), "the swapped-in link was not removed as if it were the folder")

    def test_a_folder_swapped_before_a_link_entry_is_removed_keeps_what_is_outside(self):
        """The link branch of _remove (reachable by a forged manifest only: the plan refuses a link in the observed rows): between the lstat that found the link and the removal the
        folder it is in is swapped for a junction to a folder that holds an entry of the same name. The parent is checked again immediately before the link is removed."""
        sub, outside, elsewhere = self.root / "logs" / "sub", self.tmp / "outside-link", self.tmp / "elsewhere"
        for folder in (sub, outside, elsewhere, outside / "lnk"):
            folder.mkdir(parents=True, exist_ok=True)
        junction(self, sub / "lnk", elsewhere)  # the link entry itself
        link_ino, swapped, real = os.lstat(sub / "lnk").st_ino, [], modops._acq_is_link

        def is_link(st):
            answer = real(st)
            if answer and st.st_ino == link_ino and not swapped:
                swapped.append(1)  # the lstat of the link entry has just been judged a link; nothing has been removed yet
                self.to_junction(sub, outside)
            return answer
        engine, out = self.engine(), []
        parent = (sub, modops.win_long(sub), os.lstat(sub))
        with Spy(outside) as spy, mock.patch.object(modops, "_acq_is_link", is_link):
            with self.assertRaises(ap.Stop) as caught:
                engine._remove(sub / "lnk", "logs/sub/lnk", out, [ap.REMOVE_HASH_BUDGET], parent)
        self.assertEqual(swapped, [1])
        self.assertEqual(caught.exception.code, "RUNTIME_RESTORE_PATH")
        self.assertTrue((outside / "lnk").is_dir(), "the entry outside the instance was not removed through the swapped folder")
        self.assertEqual(spy.writes, [])

    def test_a_folder_that_is_still_the_same_plain_folder_is_removed_as_before(self):
        result, hits = self.swapped(lambda path: None)
        self.assertEqual(len(hits), 1)
        self.assertEqual((result["row"], result["marker"]), ("S7", "REMOVED"), result)
        self.assertFalse((self.root / "webcache").exists())

    def test_the_recheck_is_a_plain_chain_a_folder_and_an_identity_comparison(self):
        """The helper alone, one clause at a time. Each refusing case describes itself with its own lstat (the same identity) wherever the identity is not the clause under test,
        so that clause alone can refuse: a changed identity, a link, a file, a link in the chain and a vanished folder are RUNTIME_RESTORE_PATH; the same folder passes."""
        folder = self.root / "overwrite"
        before = os.lstat(folder)
        self.assertIsNone(ap.LaunchRestore._same_plain_dir(folder, modops.win_long(folder), before))
        other = types.SimpleNamespace(st_dev=before.st_dev, st_ino=before.st_ino + 1)  # another file id on the same volume
        outside = self.tmp / "outside"
        (outside / "inner").mkdir(parents=True)
        junction(self, self.tmp / "link", outside)
        (self.root / "plain.bin").write_bytes(b"a file")
        link, chain = self.tmp / "link", self.tmp / "link" / "inner"  # `chain` is a plain folder under a link
        # plain_chain looks at the same entries as the final lstat, only earlier: it alone would refuse a link or a file, so these two cases run with it replaced by a no-op, which is
        # what a swap between the chain check and the final lstat looks like; the clauses on the final lstat are then the only ones that can refuse
        swapped_after_the_chain = mock.patch.object(ap, "plain_chain", lambda path: None)
        cases = (("another identity", folder, other, contextlib.nullcontext()), ("a link", link, os.lstat(link), swapped_after_the_chain),
                 ("a file", self.root / "plain.bin", os.lstat(self.root / "plain.bin"), swapped_after_the_chain),
                 ("a link in the chain", chain, os.lstat(chain), contextlib.nullcontext()), ("a vanished folder", self.root / "no-such-folder", before, contextlib.nullcontext()))
        for name, path, seen, context in cases:
            with self.subTest(name), context:
                with self.assertRaises(ap.Stop) as caught:
                    ap.LaunchRestore._same_plain_dir(path, modops.win_long(path), seen)
                self.assertEqual(caught.exception.code, "RUNTIME_RESTORE_PATH")


class ContainmentTests(Instance):
    def test_a_forged_manifest_naming_an_outside_path_writes_nothing_outside(self):
        outside = self.tmp / "outside.ini"
        outside.write_bytes(b"keep")
        for path in ("../outside.ini", str(outside), "..\\outside.ini"):
            with self.subTest(path):
                self.setUp()
                outside.write_bytes(b"keep")
                forged = json.loads(json.dumps(self.manifest))
                forged["files"][0]["path"] = path
                self.launch()
                engine = ap.LaunchRestore(self.root, forged, self.preimage["rows"], self.scope, check=lambda: None, bundle=self.bundle, ini=self.ini,
                                          read_ini=lambda: b"", marker=self.marker, census=NO_PROCESS, rollback_receipt=self.receipt(), run_id=self.run_dir.name)
                result = self.settle(engine)
                self.assertEqual((result["row"], result["code"]), ("S5", "RUNTIME_RESTORE_FAILED"))
                self.assertEqual(outside.read_bytes(), b"keep")
                self.assertTrue(self.pending())

    def test_formal_roots_the_real_instance_and_the_game_are_refused_and_prefix_siblings_are_not(self):
        for name, protected in (("a formal root equal", self.root), ("a formal root inside", self.root / "profiles"), ("the real instance containing", self.tmp),
                                ("the game containing", self.tmp)):
            with self.subTest(name), self.assertRaises(ap.Stop) as caught:
                self.engine(protected=[protected])
            self.assertEqual(caught.exception.code, "RUNTIME_RESTORE_PROTECTED")
        for sibling in ("MO2", "MO2-Autopilot2", "MO2-Autopilot-saves"):
            self.engine(protected=[self.tmp / sibling])

    def test_paths_must_be_plain_and_a_link_is_removed_as_the_link_itself(self):
        engine = self.engine()
        for rel in ("../x", "a//b", "C:/x", "logs/..", ""):
            with self.subTest(rel), self.assertRaises((ap.Stop, modops.ModopsError)):
                engine._path(rel)
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "precious.txt").write_bytes(b"keep")
        junction(self, self.root / "overwrite" / "j", outside)
        with self.assertRaises((ap.Stop, modops.ModopsError)):
            engine._path("overwrite/j/precious.txt")  # the ancestry is not plain
        out = []
        engine._remove(self.root / "overwrite" / "j", "overwrite/j", out, [ap.REMOVE_HASH_BUDGET])
        self.assertEqual(out, [{"path": "overwrite/j", "kind": "link", "bytes": 0, "sha256": None}])
        self.assertEqual((outside / "precious.txt").read_bytes(), b"keep")
        self.assertFalse((self.root / "overwrite" / "j").exists())

    def test_a_kill_between_write_and_replace_leaves_a_stale_temp_that_recovery_replaces(self):
        self.launch()
        with mock.patch.object(os, "replace", side_effect=OSError("killed")):
            self.assertEqual(self.settle()["row"], "S5")
        (self.root / "ModOrganizer.ini.modops-restore-tmp").write_bytes(b"half written")  # what a real kill leaves behind
        self.assertTrue(self.pending())
        result = self.settle(recovery=True, close=None, pre_restore=None)
        self.assertEqual((result["row"], result["marker"]), ("S7", "REMOVED"), result)
        self.assertEqual((self.root / "ModOrganizer.ini").read_bytes(), self.ini)
        self.assertFalse((self.root / "ModOrganizer.ini.modops-restore-tmp").exists())


PYCACHES_OF_RUN5 = ("plugins/__pycache__", "plugins/basic_games/__pycache__", "plugins/basic_games/basic_features/__pycache__", "plugins/basic_games/games/__pycache__",
                    "plugins/basic_games/games/stalkeranomaly/__pycache__", "plugins/basic_games/lib/lzokay/__pycache__", "plugins/basic_games/lib/psutil/__pycache__",
                    "plugins/basic_games/lib/vdf/__pycache__", "plugins/data/DDS/__pycache__", "plugins/installer_wizard/__pycache__", "plugins/installer_wizard/lib/antlr4/__pycache__",
                    "plugins/installer_wizard/lib/antlr4/atn/__pycache__", "plugins/installer_wizard/lib/antlr4/dfa/__pycache__", "plugins/installer_wizard/lib/antlr4/error/__pycache__",
                    "plugins/installer_wizard/lib/antlr4/tree/__pycache__", "plugins/installer_wizard/lib/chardet/__pycache__", "plugins/installer_wizard/lib/wizard/__pycache__",
                    "plugins/installer_wizard/lib/wizard/antlr4/__pycache__", "plugins/installer_wizard/lib/wizard/contexts/__pycache__", "plugins/installer_wizard/lib/wizard/utils/__pycache__",
                    "plugins/installer_wizard/ui/__pycache__", "plugins/plugin_python/libs/PyQt6/__pycache__")
PYCACHE_CHILD = "m.cpython-312.opt-2.pyc"


class ImmutableParentTests(Instance):
    """PLAN-S5a-3m section 5 (L3F2): QS2 run-5 changed only the metadata of 24 folders that existed before the launch (overwrite, webcache and 22 plugins/**/__pycache__ folders), each the
    parent of a COPY or DELETE-NEW entry. The restore-aware comparison must explain exactly these rows, or every real launch would end in S6."""
    PYCACHES = PYCACHES_OF_RUN5
    PARENTS = ("overwrite", "webcache", *PYCACHES)
    CHILD = PYCACHE_CHILD
    FILES = {**Instance.FILES, "webcache/.keep": b"", **{f"{folder}/{PYCACHE_CHILD}": b"pyc" for folder in PYCACHES_OF_RUN5 if folder != "plugins/__pycache__"}}

    def launch24(self):
        """What the launch does to the 24 folders: it replaces the COPY entry of each __pycache__ (a new inode, so the folder's own stamp changes), adds a DELETE-NEW entry to overwrite
        and webcache, and every one of the 24 folders ends with a modification time after the snapshot's."""
        r, later = self.root, 3_000_000_000_000_000_000
        for folder in self.PYCACHES:
            child = r / folder / ("a.pyc" if folder == "plugins/__pycache__" else self.CHILD)
            child.with_name(child.name + ".new").write_bytes(b"changed pyc")
            os.replace(child.with_name(child.name + ".new"), child)
        (r / "overwrite" / ".lock").write_bytes(b"")
        (r / "webcache" / "nexus_cookies.dat").write_bytes(b"cookie")
        for folder in self.PARENTS:
            os.utime(r / folder, ns=(later, later))

    def test_the_24_folders_whose_metadata_changed_are_explained_and_the_restore_ends_at_s7(self):
        self.assertEqual((len(self.PARENTS), len(set(self.PARENTS))), (24, 24))
        self.launch24()
        engine = self.engine()
        engine._bind()
        live = engine._observe()["rows"]
        pre, now = {r[0]: r for r in self.preimage["rows"]}, {r[0]: r for r in live}
        for folder in self.PARENTS:
            self.assertEqual((pre[folder][1], now[folder][1]), ("dir", "dir"), folder)
            self.assertNotEqual(pre[folder], now[folder], folder + ": its stamp changed after the snapshot")
        plan = engine.plan(live)
        self.assertEqual(plan["bad"], [], "no folder stamp is unexplained")
        self.assertEqual(sorted(set(self.PARENTS) - set(plan["parents"])), [], "all 24 are parents of a COPY or a DELETE-NEW entry")
        result = self.settle()
        self.assertEqual((result["row"], result["terminal"], result["marker"]), ("S7", None, "REMOVED"), result)
        record = json.loads(self.published["restore-record.json"])
        self.assertLessEqual(set(self.PARENTS), {r["path"] for r in record["parents"]})
        self.assertIsNone(self.engine().verify_restored(record), "the restore-aware comparison (ASTRA-11) normalizes exactly these rows")

    def test_an_unexplained_folder_stamp_beside_them_still_ends_at_s6(self):
        self.launch24()
        os.utime(self.root / "mods" / "Old -nm-aaaaaaaaaaaa", ns=(1, 1))
        before = fingerprint(self.root)
        with Spy(self.root) as spy:
            result = self.settle()
        self.assertEqual((result["row"], result["code"], result["terminal"], result["exit"]), ("S6", "RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5), result)
        self.assertEqual((spy.writes, fingerprint(self.root)), ([], before))
        self.assertTrue(self.pending())


class TrialAndCensusTests(Instance):
    def test_the_trial_owned_observation_sees_profile_and_tree_changes(self):
        take = lambda: ap.LaunchRestore.trial_observation(self.root, "Trial", IID, lambda: None)
        before = take()
        self.assertEqual(sorted(before["trees"]), [f"modops/new-installs/{IID}", f"mods/Mod -nm-{IID}"])
        self.assertEqual({r[0]: r[4] for r in before["profile"] if r[1] == "file"}["Trial/settings.ini"], sha(b"[General]\n"))
        self.assertEqual(ap.LaunchRestore.trial_changes(before, take())["trial_changes"], [])
        self.launch()
        got = ap.LaunchRestore.trial_changes(before, take())
        self.assertEqual((got["trial_changes"], got["trial_rewrite"]), (["profile:Trial/saves/new.ess", "profile:Trial/settings.ini"], []), "a changed settings.ini meets no rule")
        (self.root / f"mods/Mod -nm-{IID}/b.esp").write_bytes(b"b")
        self.assertIn(f"tree:mods/Mod -nm-{IID}", ap.LaunchRestore.trial_changes(before, take())["trial_changes"])
        with mock.patch.object(ap, "TRIAL_MAX_ENTRIES", 3), self.assertRaises(ap.Stop):
            take()

    def test_the_outside_census_reports_any_difference(self):
        def world(tag):
            games, local = self.tmp / tag / "My Games", self.tmp / tag / "Local"
            (games / "SKSE").mkdir(parents=True)
            (games / "Saves").mkdir()
            (games / "Skyrim.ini").write_bytes(b"a")
            (local / "ModOrganizer").mkdir(parents=True)
            (local / "ModOrganizer" / "cache.bin").write_bytes(b"c")
            registry = {NXM: {}, "HKCU\\Software\\Mod Organizer": {"v": "1"}}
            return games, local, registry, lambda: ap.outside_census(games, local, registry=lambda check: dict(registry))
        NXM = "HKCU\\Software\\Classes\\nxm"
        games, local, registry, take = world("w0")
        before = take()
        self.assertEqual(before["inis"], {"Skyrim.ini": sha(b"a"), "SkyrimPrefs.ini": None, "SkyrimCustom.ini": None})
        self.assertEqual((before["names"], ap.outside_changes(before, take())), (["Skyrim.ini"], []))
        (games / "SKSE" / "log.txt").write_bytes(b"x")
        (games / "Saves" / "s.ess").write_bytes(b"x")
        self.assertEqual(ap.outside_changes(before, take()), [], "SKSE and Saves are covered elsewhere")
        for tag, change, expected in (("w1", lambda g, l, r: (g / "SkyrimPrefs.ini").write_bytes(b"p"), ["inis:SkyrimPrefs.ini", "names"]),
                                      ("w2", lambda g, l, r: (l / "ModOrganizer" / "n.bin").write_bytes(b"n"), ["modorganizer"]),
                                      ("w3", lambda g, l, r: r.update({NXM: {"": "x"}}), ["registry:" + NXM])):
            with self.subTest(tag):
                g, l, r, again = world(tag)
                first = again()
                change(g, l, r)
                self.assertEqual(ap.outside_changes(first, again()), expected)
        self.assertEqual(ap.outside_changes(before, None), ["MALFORMED"])
        self.assertEqual(ap.outside_changes({}, {}), ["MALFORMED"])


class FakeKey(str):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    """A tiny HKCU: {key path: ({value: data}, [subkeys])}; only the calls outside_registry makes."""
    HKEY_CURRENT_USER = "HKCU"

    def __init__(self, tree):
        self.tree, self.opened = tree, []

    def OpenKey(self, base, path):
        if path not in self.tree:
            raise FileNotFoundError(path)
        self.opened.append(path)
        return FakeKey(path)

    def EnumKey(self, key, index):
        subs = self.tree[key][1]
        if index >= len(subs):
            raise OSError("no more")
        return subs[index]

    def EnumValue(self, key, index):
        values = list(self.tree[key][0].items())
        if index >= len(values):
            raise OSError("no more")
        return values[index][0], values[index][1], 1


class RegistryTests(unittest.TestCase):
    def test_only_mod_organizer_and_the_nxm_keys_are_read(self):
        tree = {"Software": ({}, ["Mod Organizer", "mod organizer 2", "Valve", "Classes", "Microsoft"]),
                "Software\\Mod Organizer": ({"Version": "1"}, ["Settings"]), "Software\\Mod Organizer\\Settings": ({"x": b"\x01"}, []),
                "Software\\mod organizer 2": ({"a": 2}, []), "Software\\Valve": ({"secret": "no"}, []),
                "Software\\Classes\\nxm": ({"": "URL:nxm"}, ["shell"]), "Software\\Classes\\nxm\\shell": ({}, []),
                "Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations\\nxm": ({"UserChoice": "x"}, [])}
        fake = FakeWinreg(tree)
        with mock.patch.dict(sys.modules, {"winreg": fake}):
            found = ap.outside_registry()
        self.assertEqual(sorted(found), sorted(k for k in tree if k not in ("Software", "Software\\Valve")))
        self.assertEqual(found["Software\\Mod Organizer"], {"Version": "'1'"})
        self.assertNotIn("Software\\Valve", fake.opened)
        with mock.patch.dict(sys.modules, {"winreg": FakeWinreg(dict(tree, **{"Software\\Mod Organizer": ({}, ["Settings"] * 6000)}))}), \
                self.assertRaises(ap.Stop):
            ap.outside_registry()


class BindingCase(Instance):
    """A synthetic run directory with a launch plan, and the validator over it."""
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(ap, "RUN_STAGES", ap.RUN_STAGES | {"runtime", "runtime-prepare"})  # S5a-4b adds the stage names
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(modops, "dedicated_marker_read", lambda target: {"root_id": modops.dedicated_root_id(target), "root": str(target)})
        patch.start()
        self.addCleanup(patch.stop)
        self.manifest_sha = sha(ap.canonical(self.manifest))
        self.plan_rel = "stages/00001-runtime-prepare/launch-plan.json"
        self.plan_raw = ap.build_launch_plan(
            run=self.run_dir, root_id=self.manifest["root_id"], session=SESSION, argv=["powershell.exe", "-File", "Invoke-QaLaunch.ps1"],
            env={"MODOPS_MO2_ROOT": str(self.root), "PSModulePath": None}, out_dir=str(self.run_dir / "work/stages/00002-runtime" / ("t" * 40)),
            bundle_sha256=self.manifest["bundle_sha256"], manifest_sha256=self.manifest_sha, rows_sha256=self.manifest["rows_sha256"],
            launch_inputs_sha256="d" * 64, pins=[{"path": "x", "sha256": "e" * 64, "bytes": 1}])
        self.marker = ap.marker_from_plan(self.plan_raw)
        os.unlink(self.root / "modops/launch-restore-pending.json")
        ap.LaunchRestore.write_marker(self.root, self.marker)
        self.make_run()

    def put(self, rel, raw):
        path = self.run_dir.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return {"path": rel, "sha256": sha(raw), "bytes": len(raw), "stage": rel.split("/")[1].split("-", 1)[1]}

    def make_run(self, *, final=None, plan_raw=None, active_inputs=True):
        """final=None: an active runtime intent listing the plan; final=<outcome doc or True>: a finished run whose runtime outcome is that document."""
        (self.run_dir / ap.RUN_MARKER).parent.mkdir(parents=True, exist_ok=True)
        (self.run_dir / ap.RUN_MARKER).write_bytes(ap.RUN_MARKER_BYTES)
        plan = self.put(self.plan_rel, plan_raw or self.plan_raw)
        files, outcomes, active, terminal = [plan], [], None, None
        if final is None:
            active = {"sequence": 1, "stage": "runtime", "attempt": 0, "prefix": "stages/00001-runtime", "inputs": [plan] if active_inputs else []}
        else:
            if final is True:
                final = {"schema": ap.OUTCOME_SCHEMA, "launch_plan_sha256": sha(self.plan_raw), "marker_descriptor": json.loads(self.plan_raw)["marker_descriptor"],
                         "session": SESSION, "pre_restore": {"table": "F", "row": "F2", "code": "RUNTIME_CRASH"}, "marker_disposition": "RETAINED",
                         "restore_record_sha256": None, "facts": {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False},
                         "reasons": [], "codes": ["RUNTIME_CRASH"], "paths": []}
            evidence = self.put("stages/00001-runtime/runtime-outcome.json", ap.canonical(final))
            files.append(evidence)
            outcomes = [{"sequence": 1, "stage": "runtime", "attempt": 0, "exit": 1, "code": "RUNTIME_CRASH", "report_sha256": None, "terminal": "HARD_STOP",
                         "classification": {"kind": "HARD_STOP", "reason": "crash"}, "evidence": evidence["path"]}]
            terminal = "HARD_STOP"
        state = {"schema": ap.RUN_SCHEMA, "policy_sha256": "1" * 64, "consent_sha256": "2" * 64,
                 "inputs": {"downloads": str(self.tmp / "dl"), "target": str(self.root), "trial": "Trial", "runtime": "1.6.1170"},
                 "started": "2026-10-09T00:00:00+00:00", "captured_on": "2026-10-09", "stage": "runtime", "attempt": 0,
                 "counters": {**dict.fromkeys(ap.COUNTERS, 0), "disk_bytes": 2 * ap.RUN_LIMIT + len(ap.RUN_MARKER_BYTES) + sum(f["bytes"] for f in files)},
                 "ledger": None, "files": files, "active": active, "outcomes": outcomes, "terminal": terminal, "run_owner": None, "protections": [],
                 "finalization": None}
        (self.run_dir / "run.json").write_bytes(ap.canonical(dict(state, self_sha256=sha(ap.canonical(state)))))

    def problem(self, mode="live", marker=None, session=SESSION, **kw):
        return ap.LaunchRestore.binding_problem(self.run_dir, marker or self.marker, session=session, mode=mode, **kw)


class BindingTests(BindingCase):
    def test_the_acyclic_construction_and_every_mode(self):
        plan = json.loads(self.plan_raw)
        self.assertEqual(set(plan["marker_descriptor"]), {"run", "snapshot_sha256", "root_id"})
        self.assertNotIn(self.marker["launch_plan_sha256"], self.plan_raw.decode(), "the plan never contains its own digest or the marker body")
        self.assertEqual(self.marker, {**plan["marker_descriptor"], "launch_plan_sha256": sha(self.plan_raw)})
        self.assertEqual(self.problem("live"), None)
        self.assertEqual(self.problem("interrupted", session=None), None)
        self.assertEqual(self.problem("live", root=self.root), None)
        self.make_run(final=True)
        self.assertEqual(self.problem("finalized", session=None), None)
        self.assertEqual(self.problem("finalized"), None)

    def test_the_launch_plan_is_strict(self):
        good = dict(run=self.run_dir, root_id=self.manifest["root_id"], session=SESSION, argv=["a"], env={"A": "b", "P": None}, out_dir="o",
                    bundle_sha256="a" * 64, manifest_sha256="b" * 64, rows_sha256="c" * 64, launch_inputs_sha256="d" * 64, pins=[])
        ap.build_launch_plan(**good)
        for change in ({"session": "short"}, {"argv": []}, {"argv": [1]}, {"env": {"A": 1}}, {"env": {"": "x"}}, {"out_dir": ""}, {"out_dir": "x" * 261},
                       {"bundle_sha256": "zz"}, {"pins": [{"path": "p", "sha256": "e" * 64}]}, {"pins": [{"path": "p", "sha256": "e" * 64, "bytes": True}]},
                       {"root_id": ["1"]}, {"root_id": [1, 2]}):
            with self.subTest(change), self.assertRaises(ap.Stop):
                ap.build_launch_plan(**dict(good, **change))
        plan = json.loads(ap.build_launch_plan(**good))
        for mutate in (lambda d: d.update(extra=1), lambda d: d.pop("pins"), lambda d: d["snapshot"].update(x=1),
                       lambda d: d["marker_descriptor"].update(snapshot_sha256="f" * 64), lambda d: d["marker_descriptor"].update(launch_plan_sha256="f" * 64)):
            broken = json.loads(json.dumps(plan))
            mutate(broken)
            self.assertIsNotNone(ap.launch_plan_problem(broken))
        with self.assertRaises(ap.Stop):
            ap.marker_from_plan(ap.canonical(dict(plan, session="x")))

    def test_a_plan_rewritten_after_freezing_is_refused(self):
        rewritten = json.loads(self.plan_raw)
        rewritten["session"] = "cd" * 16
        raw = ap.canonical(rewritten)
        (self.run_dir / self.plan_rel).write_bytes(raw)
        self.assertEqual(self.problem(), "PLAN_CHANGED", "the listed bytes no longer match the intent's record")
        self.make_run(plan_raw=raw)
        self.assertEqual(self.problem(), "PLAN_STALE", "the marker binds the frozen digest, not the rewritten plan")
        self.assertEqual(self.problem(marker=ap.marker_from_plan(raw), session="cd" * 16), None, "a new freeze needs its own marker and intent")

    def test_foreign_and_stale_bindings_are_refused(self):
        other = dict(self.marker)
        cases = {"SESSION_FOREIGN": self.problem(session="cd" * 16), "SESSION_REQUIRED": self.problem(session=None), "SESSION_INVALID": self.problem(session="nope"),
                 "RUN_FOREIGN": self.problem(marker=dict(other, run=str(self.tmp / "other-run"))),
                 "ROOT_FOREIGN": self.problem(marker=dict(other, root_id=["1", "2"])),
                 "PLAN_STALE": self.problem(marker=dict(other, launch_plan_sha256="f" * 64)),
                 "MARKER_MALFORMED": self.problem(marker=dict(other, extra=1)), "MODE_INVALID": self.problem(mode="dead")}
        for expected, got in cases.items():
            self.assertEqual(got, expected)
        self.assertEqual(self.problem(marker=dict(other, snapshot_sha256="f" * 64)), "DESCRIPTOR_MISMATCH")
        self.assertEqual(self.problem(marker=None, root=self.tmp / "elsewhere"), "BINDING_UNVERIFIABLE")
        with mock.patch.object(modops, "dedicated_marker_read", lambda target: {"root_id": ["9", "9"], "root": str(target)}):
            self.assertEqual(self.problem(), "ROOT_FOREIGN")
        with mock.patch.object(modops, "dedicated_marker_read", side_effect=modops.ModopsError("RUNTIME_DEDICATED_MARKER_INVALID", "x")):
            self.assertEqual(self.problem(), "DEDICATED_MARKER_INVALID")

    def test_the_run_must_hold_the_matching_active_intent_or_the_matching_outcome(self):
        self.make_run(active_inputs=False)
        self.assertEqual(self.problem(), "INTENT_FOREIGN")
        self.make_run(final=True)
        self.assertEqual(self.problem(), "INTENT_MISSING", "a finished run has no active intent")
        self.assertEqual(self.problem("interrupted", session=None), "INTENT_MISSING")
        self.make_run()
        self.assertEqual(self.problem("finalized"), "OUTCOME_MISSING")
        outcome = json.loads(ap.canonical({"schema": ap.OUTCOME_SCHEMA, "launch_plan_sha256": sha(self.plan_raw), "marker_descriptor": json.loads(self.plan_raw)["marker_descriptor"],
                                           "session": SESSION, "pre_restore": {"table": "F", "row": "F2", "code": "RUNTIME_CRASH"}, "marker_disposition": "RETAINED",
                                           "restore_record_sha256": None, "facts": {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False},
                                           "reasons": [], "codes": [], "paths": []}))
        for name, change in (("other plan", {"launch_plan_sha256": "f" * 64}), ("other session", {"session": "cd" * 16}),
                             ("other descriptor", {"marker_descriptor": dict(outcome["marker_descriptor"], run="x")}),
                             ("removed", {"marker_disposition": "REMOVED_AFTER_VERIFIED_RESTORE", "restore_record_sha256": "a" * 64})):
            with self.subTest(name):
                self.make_run(final=dict(outcome, **change))
                self.assertEqual(self.problem("finalized", session=None), "OUTCOME_FOREIGN")
        for name, bad in (("extra key", dict(outcome, extra=1)), ("bad fact", dict(outcome, facts={"stop_seen": 1, "owner_seen": False, "deadline_exceeded": False})),
                          ("long list", dict(outcome, paths=["x"] * 257))):
            with self.subTest(name):
                self.make_run(final=bad)
                self.assertEqual(self.problem("finalized", session=None), "OUTCOME_INVALID")

    def test_a_tampered_or_missing_run_is_refused(self):
        run_json = self.run_dir / "run.json"
        raw = run_json.read_bytes()
        run_json.write_bytes(raw.replace(b'"attempt":0', b'"attempt":1', 1))
        self.assertEqual(self.problem(), "RUN_INVALID")
        run_json.write_bytes(raw)
        (self.run_dir / ap.RUN_MARKER).write_bytes(b"other\n")
        self.assertEqual(self.problem(), "RUN_INVALID")
        shutil.rmtree(self.run_dir)
        self.assertEqual(self.problem(), "BINDING_UNVERIFIABLE")

    def test_read_marker_is_strict_and_the_marker_is_create_only_and_removed_only_when_exact(self):
        L = ap.LaunchRestore
        self.assertEqual(L.read_marker(self.root), self.marker)
        with self.assertRaises(FileExistsError):
            L.write_marker(self.root, self.marker)
        with self.assertRaises(ap.Stop):
            L.remove_marker(self.root, dict(self.marker, run="x"))
        path = self.root / "modops/launch-restore-pending.json"
        for raw in (b"", b"{", b"[]", json.dumps(dict(self.marker, extra=1)).encode(), b'{"run":"a","run":"b"}', json.dumps(dict(self.marker, root_id=[1, 2])).encode()):
            path.write_bytes(raw)
            with self.subTest(raw=raw[:20]), self.assertRaises(ap.Stop):
                L.read_marker(self.root)
        path.write_bytes(ap.canonical(self.marker))
        L.remove_marker(self.root, self.marker)
        self.assertFalse(path.exists())
        self.assertFalse((self.root / "modops/launch-restore-pending.json.modops-tmp").exists())


class CliTests(BindingCase):
    """modops.py autopilot --verify-launch-marker <run dir> --session <id> --json <file>."""
    def setUp(self):
        super().setUp()
        self.real, self.game, self.saves = self.tmp / "MO2", self.tmp / "Game", self.tmp / "saves"
        for folder in (self.real, self.game / "Data", self.saves, self.tmp / "toolkit" / "private-evidence", self.tmp / "baseline"):
            folder.mkdir(parents=True)
        baseline = self.tmp / "baseline" / "FORMAL-SAVES.json"
        baseline.write_text(json.dumps({"roots": [str(self.saves)], "count": 0, "files": []}), encoding="utf-8")
        for patch in (mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.root)), mock.patch.object(modops, "DEDICATED_TOOLKIT_ROOT", self.tmp / "toolkit"),
                      mock.patch.object(modops, "DEFAULT_MO2", str(self.real)), mock.patch.object(modops, "GAME_DATA", str(self.game / "Data")),
                      mock.patch.object(modops, "FORMAL_BASELINE", baseline)):
            patch.start()
            self.addCleanup(patch.stop)
        self.out = self.tmp / "verdict" / "marker.json"

    def cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exit:
            modops.main(["autopilot", *argv])
        return exit.exception.code, out.getvalue(), err.getvalue()

    def test_a_bound_marker_exits_zero_and_an_unbound_one_exits_one_with_its_problem(self):
        code, out, _ = self.cli("--verify-launch-marker", str(self.run_dir), "--session", SESSION, "--json", str(self.out))
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(self.out.read_text("utf-8")), {"schema": ap.MARKER_CHECK_SCHEMA, "ok": True, "mode": "live", "problem": None,
                                                                   "session": SESSION, "run": str(self.run_dir)})
        self.out.unlink()
        code, out, _ = self.cli("--verify-launch-marker", str(self.run_dir), "--session", "cd" * 16, "--json", str(self.out))
        self.assertEqual((code, json.loads(self.out.read_text("utf-8"))["problem"]), (1, "SESSION_FOREIGN"))
        self.out.unlink()
        os.unlink(self.root / "modops/launch-restore-pending.json")
        code, out, _ = self.cli("--verify-launch-marker", str(self.run_dir), "--session", SESSION, "--json", str(self.out))
        self.assertEqual((code, json.loads(self.out.read_text("utf-8"))["problem"]), (1, "RUNTIME_MARKER_INVALID"))

    def test_the_verdict_is_a_guarded_create_only_output_and_the_mode_takes_no_other_option(self):
        instance_out = self.root / "verdict.json"
        for out in (instance_out, self.saves / "v.json", self.real / "v.json"):
            before = fingerprint(self.root)
            code, _, err = self.cli("--verify-launch-marker", str(self.run_dir), "--session", SESSION, "--json", str(out))
            self.assertNotEqual(code, 0, out)
            self.assertFalse(out.exists(), out)
            self.assertEqual(fingerprint(self.root), before)
        self.out.parent.mkdir()
        self.out.write_text("old", encoding="utf-8")
        self.assertNotEqual(self.cli("--verify-launch-marker", str(self.run_dir), "--session", SESSION, "--json", str(self.out))[0], 0)
        self.assertEqual(self.out.read_text("utf-8"), "old", "an existing file is never replaced")
        self.out.unlink()
        for extra in (("--run", "x"), ("--trial", "T"), ("--downloads", "d"), ("--target-mo2", str(self.root)), ("--report", str(self.tmp / "report.json"))):
            self.assertEqual(self.cli("--verify-launch-marker", str(self.run_dir), "--session", SESSION, "--json", str(self.out), *extra)[0], 2, extra)
        self.assertEqual(self.cli("--verify-launch-marker", str(self.run_dir), "--json", str(self.out))[0], 2)
        self.assertFalse(self.out.exists())

    def test_a_hand_built_namespace_without_the_new_options_still_runs_the_ordinary_command(self):
        """Existing tests call cmd_autopilot with a Mock/Namespace that sets only the old options: it must reach run_downloads, never the verify branch."""
        for args in (mock.Mock(run="r", downloads="d", target_mo2="t", trial="T", runtime="1.6.1170", report=None),
                     types.SimpleNamespace(run="r", downloads="d", target_mo2="t", trial="T", runtime="1.6.1170", report=None)):
            ran = []
            with mock.patch.object(ap, "run_downloads", lambda *a, **k: ran.append((a, k)) or {"terminal": "DEFER", "code": "X", "exit": 4}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(modops.cmd_autopilot(args), 4)
            self.assertEqual(ran[0][0][:4], ("r", "d", "t", "T"))

    def test_the_ordinary_autopilot_command_still_requires_its_four_options_with_the_same_message(self):
        code, _, err = self.cli("--run", "r")
        self.assertEqual(code, 2)
        self.assertIn("the following arguments are required: --downloads, --target-mo2, --trial", err)
        code, _, err = self.cli("--run", "r", "--downloads", "d", "--target-mo2", "t", "--trial", "T", "--session", SESSION)
        self.assertEqual(code, 2)
        self.assertIn("only valid with --verify-launch-marker", err)


class LauncherLayoutCliTests(BindingCase):
    r"""MARKER-FIX-1: the launcher keeps every run in %LOCALAPPDATA%\SkyrimModOps\autopilot\run-<id>, and tools/modops.py refuses a dedicated-instance output anywhere in that folder (QS5
    attempt 3: the producer's marker check ended MARKER_BINDING after 1.6 s). The real `autopilot --verify-launch-marker` over a bound run in exactly that layout (a fake LOCALAPPDATA):
    the verdict path the producer used to build, inside the run's work folder, is refused and nothing is written; the verdict as a new file of the temp folder, where the producer
    now writes it, is accepted, and the marker verifies as bound; a temp folder inside the data root is refused before anything is created."""
    RUN_REL = "Local/SkyrimModOps/autopilot/run-20261024T080000000Z-0123abcd"

    def setUp(self):
        super().setUp()
        self.real, self.game, self.saves, self.temp = self.tmp / "MO2", self.tmp / "Game", self.tmp / "saves", self.tmp / "Temp"
        for folder in (self.real, self.game / "Data", self.saves, self.temp, self.tmp / "toolkit" / "private-evidence", self.tmp / "baseline", self.tmp / "Roaming", self.tmp / "Documents"):
            folder.mkdir(parents=True)
        baseline = self.tmp / "baseline" / "FORMAL-SAVES.json"
        baseline.write_text(json.dumps({"roots": [str(self.saves)], "count": 0, "files": []}), encoding="utf-8")
        autonomy = modops.toolkit_sibling("autonomy")
        for patch in (mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.root)), mock.patch.object(modops, "DEDICATED_TOOLKIT_ROOT", self.tmp / "toolkit"),
                      mock.patch.object(modops, "DEFAULT_MO2", str(self.real)), mock.patch.object(modops, "GAME_DATA", str(self.game / "Data")),
                      mock.patch.object(modops, "FORMAL_BASELINE", baseline), mock.patch.object(modops, "LOCAL_SETTINGS", self.tmp / "no-settings.json"),
                      mock.patch.object(modops, "documents_dir", return_value=self.tmp / "Documents"),
                      mock.patch.object(autonomy, "_local_appdata", return_value=self.tmp / "Local"), mock.patch.object(autonomy, "_roaming_appdata", return_value=self.tmp / "Roaming")):
            patch.start()
            self.addCleanup(patch.stop)
        self.local_data = self.tmp / "Local" / "SkyrimModOps"

    def cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exit:
            modops.main(["autopilot", *argv])
        return exit.exception.code, out.getvalue(), err.getvalue()

    def verify(self, target, session=SESSION):
        return self.cli("--verify-launch-marker", str(self.run_dir), "--session", session, "--json", str(target))

    def test_the_premise_is_the_launcher_layout(self):
        self.assertEqual(self.run_dir.parent.parent, self.local_data)
        self.assertTrue(self.run_dir.name.startswith("run-"))
        self.assertEqual(ap.LaunchRestore.binding_problem(self.run_dir, self.marker, session=SESSION, mode="live", root=self.root), None)

    def test_the_old_verdict_path_inside_the_run_is_refused_and_nothing_is_written(self):
        old = self.run_dir / "work" / ("qa-marker-" + os.urandom(16).hex() + ".json")
        before = fingerprint(self.run_dir)
        code, out, err = self.verify(old)
        self.assertNotEqual(code, 0, out)
        self.assertIn("the local settings folder", err)
        self.assertIn("nothing was written", err)
        self.assertFalse(old.exists())
        self.assertEqual(fingerprint(self.run_dir), before)

    def test_the_verdict_in_a_new_file_of_the_temp_folder_is_accepted_and_a_bound_marker_exits_zero(self):
        target = self.temp / ("modops-qa-" + SESSION + "-" + os.urandom(16).hex() + ".json")  # the shape of Get-QaAutoVerdictPath (pinned against the script in test_modops_qa_trial)
        code, out, err = self.verify(target)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(target.read_text("utf-8")), {"schema": ap.MARKER_CHECK_SCHEMA, "ok": True, "mode": "live", "problem": None, "session": SESSION, "run": str(self.run_dir)})
        self.assertNotEqual(self.verify(target)[0], 0, "create-only: the verdict is never replaced")

    def test_an_unbound_marker_still_writes_its_verdict_there_and_exits_one(self):
        target = self.temp / ("modops-qa-" + "cd" * 16 + "-" + os.urandom(16).hex() + ".json")
        code, out, err = self.verify(target, session="cd" * 16)
        self.assertEqual((code, json.loads(target.read_text("utf-8"))["problem"]), (1, "SESSION_FOREIGN"), out + err)

    def test_a_temp_folder_inside_the_data_root_is_refused_before_anything_is_created(self):
        """MARKER-FIX-1 (Astra A1): the CLI checks the destination before it creates the folders of the path, so the producer, which makes no folder itself, leaves a protected tree untouched."""
        inside = self.local_data / "Temp"  # a user TEMP in the launcher's data root, not even created yet
        target = inside / ("modops-qa-" + SESSION + "-" + os.urandom(16).hex() + ".json")
        before = fingerprint(self.tmp / "Local")
        code, out, err = self.verify(target)
        self.assertNotEqual(code, 0, out)
        self.assertIn("the local settings folder", err)
        self.assertFalse(inside.exists())
        self.assertEqual(fingerprint(self.tmp / "Local"), before)

    def test_the_launchers_other_dedicated_outputs_are_outside_the_data_root(self):
        """The recovery folder (Places.RecoveryRoot) is a sibling of the data root and the status files of the launcher are in the temp folder; anything inside the data root is refused."""
        for accepted in (self.tmp / "Local" / "SkyrimModOps-LaunchRecovery" / "run-1-20261024T080000Z-0123abcd" / "recovery-record.json",
                         self.temp / ("modops-dedicated-" + os.urandom(16).hex() + ".json")):
            self.assertEqual(modops.dedicated_output_check(accepted, self.root), Path(os.path.abspath(accepted)))
        for refused in (self.local_data / "x.json", self.local_data / "autopilot" / "x.json", self.local_data / "delegation" / "state" / "x.json"):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_output_check(refused, self.root)
            self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.root_id = [str(time.time_ns()), str(os.getpid())]
        try:
            probe = ap.RecoveryGuard.acquire(["0", str(time.time_ns())])
        except ap.Stop:
            self.skipTest("this account cannot create a Global mutex")
        if probe:
            probe.release()

    def child(self, root_id, threaded=False):
        real = [str(p) for p in (Path(os.environ.get("APPDATA", "-")) / "SkyrimModOps", Path(os.environ.get("LOCALAPPDATA", "-")) / "SkyrimModOps",
                                 ROOT / "private-evidence" / "project-final")]
        code = ("import os, sys\nREAL = [os.path.normcase(p) for p in %r]\n"
                "def hook(event, args):\n    if event == 'open' and isinstance(args[0], str) and any(os.path.normcase(os.path.abspath(args[0])).startswith(r) for r in REAL):\n"
                "        os._exit(97)\nsys.addaudithook(hook)\nsys.path.insert(0, %r)\nimport modops\nap = modops.toolkit_sibling('autopilot')\n"
                "import threading\nbox = []\nrun = lambda: box.append(ap.RecoveryGuard.acquire(%r))\nfailure = None\n"
                # The holder's thread ends without releasing. Python's join() returns before the OS has finished the thread, and the kernel marks the mutex abandoned only
                # then, so the zero-timeout acquire of the test could see a live holder (WAIT_TIMEOUT). The thread takes the mutex itself (as before: the first use of ctypes
                # happens in it) and parks on an event; the main thread then opens a SYNCHRONIZE handle to it while it cannot exit, releases it, and after join() waits for
                # the thread object itself to be signalled before it reports ABANDONED. No sleep and no retry: if the handle or the wait fails it prints THREAD_WAIT_FAILED.
                "if %r:\n    acquired, opened = threading.Event(), threading.Event()\n"
                "    def hold():\n        try:\n            run()\n        finally:\n            acquired.set()\n        opened.wait(30)\n"
                "    th = threading.Thread(target=hold)\n    th.start()\n    acquired.wait(30)\n"
                "    import ctypes\n    from ctypes import wintypes\n    k32 = ctypes.WinDLL('kernel32', use_last_error=True)\n"
                "    k32.OpenThread.argtypes, k32.OpenThread.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE\n"
                "    k32.WaitForSingleObject.argtypes, k32.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD\n"
                "    k32.CloseHandle.argtypes = [wintypes.HANDLE]\n"
                "    handle = None\n"
                "    try:\n        handle = k32.OpenThread(0x00100000, False, th.native_id)  # SYNCHRONIZE\n    except Exception:\n        handle = None\n"
                "    if not handle:\n        failure = 'THREAD_WAIT_FAILED'\n"
                "    opened.set()\n    th.join()\n"
                "    if handle:\n        if k32.WaitForSingleObject(handle, 10000) != 0:  # WAIT_OBJECT_0: the thread object is signalled, its mutexes are abandoned\n            failure = 'THREAD_WAIT_FAILED'\n"
                "        k32.CloseHandle(handle)\n"
                "else:\n    run()\n"
                "print(failure or (('ABANDONED' if %r else 'HELD') if box[0] else 'BUSY'), flush=True)\nsys.stdin.readline()\n") % (real, str(ROOT / "tools"), root_id, threaded, threaded)
        sandbox = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, sandbox, ignore_errors=True)
        env = dict(os.environ, MODOPS_LOCAL_SETTINGS=str(sandbox / "no-such-settings.json"), MODOPS_NO_MODEL_CONFIG="1", MODOPS_NO_NEXUS_KEY="1",
                   MODOPS_NEXUS_OFFLINE="1", MODOPS_MO2_ROOT=str(sandbox / "MO2"), MODOPS_AUTOPILOT_MO2_ROOT=str(sandbox / "MO2-Autopilot"))
        proc = subprocess.Popen([sys.executable, "-B", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(lambda: (proc.kill(), proc.wait(), proc.stdin.close(), proc.stdout.close()))
        return proc, proc.stdout.readline().strip()

    def test_a_second_holder_is_refused_in_process_and_after_release_it_is_free(self):
        first = ap.RecoveryGuard.acquire(self.root_id)
        self.assertIsNotNone(first)
        self.assertIsNone(ap.RecoveryGuard.acquire(self.root_id))
        other = ap.RecoveryGuard.acquire(["0", str(time.time_ns())])
        self.assertIsNotNone(other, "another root is another guard")
        other.release()
        first.release()
        with ap.RecoveryGuard.acquire(self.root_id) as again:
            self.assertIsNotNone(again)
        for bad in (None, ["1"], [1, 2], ["a", "b"]):
            with self.assertRaises(ap.Stop):
                ap.RecoveryGuard.acquire(bad)

    def test_a_live_holder_in_another_process_blocks_and_a_dead_holder_is_reacquired(self):
        proc, state = self.child(self.root_id)
        self.assertEqual(state, "HELD")
        self.assertEqual(self.child(self.root_id)[1], "BUSY", "two concurrent recoveries: one refuses")
        self.assertIsNone(ap.RecoveryGuard.acquire(self.root_id), "a live holder: recovery refuses")
        proc.kill()
        proc.wait()
        again = ap.RecoveryGuard.acquire(self.root_id)
        self.assertIsNotNone(again, "the OS released the dead holder's guard")
        again.release()

    def test_a_guard_whose_holding_thread_died_is_abandoned_and_reacquired(self):
        proc, state = self.child(self.root_id, threaded=True)  # the holder's thread ends without releasing; its process lives on
        self.assertEqual(state, "ABANDONED", "THREAD_WAIT_FAILED: the child could not wait for its holder thread to end, so nothing was proved")
        again = ap.RecoveryGuard.acquire(self.root_id)
        self.assertIsNotNone(again, "an abandoned mutex (WAIT_ABANDONED) is a dead holder")
        again.release()


if __name__ == "__main__":
    unittest.main()
