"""S5a-3b: the owner-started recovery of a dead observed launch (`modops.py autopilot --recover-launch <dead run dir> --out <new folder>`). Synthetic folders only.

Nothing here starts MO2, the game or Steam, enables a code path, writes consent or reads a real instance, formal save, baseline, registry key or %APPDATA%/%LOCALAPPDATA%
toolkit folder. A dead run is made by the real runtime pipeline of test_modops_autopilot_runtime with its fake native session (the only way to get the real shapes of the
preflight, ownership, install, prepare and runtime evidence); one real pipeline costs about nine seconds, so two of them (an interrupted run and a finalized one) carry many probes,
as PipelineTests does. A refusing probe asserts that the instance, the dead run and the absence of --out are unchanged (design rule W).
"""
import builtins
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot_restore as rst
import test_modops_autopilot_runtime as rtm
import test_modops_autonomy_pipeline as pipe

ROOT = Path(__file__).resolve().parents[1]
ap = rtm.ap
LAUNCHER = ROOT / "tools" / "Launcher"
DRIVE = "C" + ":"  # no drive-path literal in the source (the public-export privacy gate)
REAL_ACQUIRE = ap.RecoveryGuard.__dict__["acquire"]  # the real classmethod, captured before any fixture replaces it with FakeGuard's


def sha(data):
    return hashlib.sha256(data).hexdigest()


def content(root):
    """{relative path: sha256 of a file, None for a folder}: what a probe may not change (folder stamps excluded)."""
    root = Path(root)
    return {p.relative_to(root).as_posix(): (sha(p.read_bytes()) if p.is_file() else None) for p in sorted(root.rglob("*"))}


def stamps(root):
    """{relative path: (is a folder, size, mtime_ns)}: the cheap form of "nothing was written" (a write moves the mtime), for the many refusing probes."""
    root = Path(root)
    return {p.relative_to(root).as_posix(): (stat.S_ISDIR(st.st_mode), st.st_size, st.st_mtime_ns) for p in sorted(root.rglob("*")) for st in [p.lstat()]}


def global_mutex_ok():
    """True when this account can create a Global mutex (GuardTests skips, and so do the real-mutex probes here, when it cannot)."""
    try:
        probe = REAL_ACQUIRE.__get__(None, ap.RecoveryGuard)(["0", str(time.time_ns())])
    except ap.Stop:
        return False
    if probe:
        probe.release()
    return True


class OpenLog(contextlib.AbstractContextManager):
    """Every path under `root` that is opened (builtins.open and io.open, therefore Path.open and Path.read_bytes), relative to it."""

    def __init__(self, root):
        self.root, self.paths, self.stack = os.path.normcase(os.path.abspath(str(root))), set(), contextlib.ExitStack()

    def __enter__(self):
        real, log = builtins.open, self

        def wrapped(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)):
                text = os.fsdecode(file)
                text = os.path.abspath(text[4:] if text.startswith("\\\\?\\") else text)
                if os.path.normcase(text).startswith(log.root + os.sep):
                    log.paths.add(text[len(log.root) + 1:].replace(os.sep, "/"))  # normcase keeps the length: the case of the name is the file's
            return real(file, *args, **kwargs)
        self.stack.enter_context(mock.patch.object(builtins, "open", wrapped))
        self.stack.enter_context(mock.patch.object(io, "open", wrapped))
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)


class RecoveryFixture(rtm.RuntimeFixture):
    """The runtime fixture plus the helpers of a recovery: a fresh --out per call, the run's sealed edits, the snapshot of what a refusal may not change."""

    def setUp(self):
        super().setUp()
        self.n = 0

    def out_dir(self):
        self.n += 1
        return self.root / "recovery" / f"r{self.n}"

    def recover(self, out=None, run=None):
        self.last_out = out or self.out_dir()
        return ap.recover_launch(run or self.run, str(self.last_out), root=self.ded)

    def record(self, out=None):
        return json.loads(((out or self.last_out) / ap.RECOVERY_RECORD_NAME).read_bytes())

    def snap(self):
        return rst.fingerprint(self.ded), stamps(self.run), set(rtm.FakeGuard.held)

    def refused(self, code, *, result=None, **kwargs):
        """One recovery that must refuse and write nothing: the instance, the dead run and the guard registry are as they were, `--out` was not created, and no write call
        reached either folder."""
        before = self.snap()
        out = self.out_dir()
        with rst.Spy(self.ded) as instance, rst.Spy(self.run) as run:
            got = self.recover(out, **kwargs)
        self.assertEqual(got["code"], code, got)
        if result:
            self.assertEqual(got["result"], result, got)
        self.assertEqual((instance.writes, run.writes), ([], []), got)
        self.assertFalse(out.exists(), "a refusal that did not enter the engine writes no record")
        self.assertEqual(self.snap(), before, got)
        self.assertEqual(rtm.FakeGuard.held, set(), "the guard is released on every exit")
        return got

    # ------------------------------------------------------------------------------------------------------------ forging the dead run (run.json sealed again)
    @contextlib.contextmanager
    def forged(self, edits=None, mutate=None):
        """Replace listed files (bytes), list new ones, edit the run document, seal run.json again; every touched file is put back on exit."""
        run_json = self.run / "run.json"
        originals = {"run.json": run_json.read_bytes()}
        doc = json.loads(originals["run.json"])
        made = []
        for rel, data in (edits or {}).items():
            path = self.run.joinpath(*rel.split("/"))
            originals[rel] = path.read_bytes() if path.exists() else None
            if not path.parent.exists():
                made.append(path.parent)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            record = next((r for r in doc["files"] if r["path"] == rel), None)
            if record is None:
                doc["files"].append({"path": rel, "sha256": sha(data), "bytes": len(data), "stage": rel.split("/")[1].split("-", 1)[1]})
                doc["counters"]["disk_bytes"] += len(data)
                continue
            old = record["sha256"]
            record.update(sha256=sha(data), bytes=len(data))
            for row in (doc["active"] or {}).get("inputs", []):
                if row["path"] == rel:
                    row.update(sha256=sha(data), bytes=len(data))
            for row in doc["outcomes"]:
                if row["evidence"] == rel and row["report_sha256"] == old:
                    row["report_sha256"] = sha(data)
        if mutate is not None:
            mutate(doc)
        doc["self_sha256"] = sha(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
        run_json.write_bytes(ap.canonical(doc))
        try:
            yield doc
        finally:
            for rel, data in originals.items():
                path = self.run.joinpath(*rel.split("/"))
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(data)
            for folder in reversed(made):
                with contextlib.suppress(OSError):
                    folder.rmdir()

    def listed(self, suffix):
        return next(r["path"] for r in self.journal_doc()["files"] if r["path"].endswith(suffix))

    def read_listed(self, rel):
        return self.run.joinpath(*rel.split("/")).read_bytes()

    def flipped(self, rel):
        data = bytearray(self.read_listed(rel))
        data[len(data) // 2] ^= 1
        return bytes(data)

    @contextlib.contextmanager
    def marker_as(self, marker):
        """The pending marker rewritten (a marker document, or raw bytes), put back on exit."""
        path = self.ded / "modops" / "launch-restore-pending.json"
        original = path.read_bytes()
        path.write_bytes(marker if isinstance(marker, bytes) else ap.canonical(marker))
        try:
            yield
        finally:
            path.write_bytes(original)

    def capture_scope(self):
        """The scope of the engine the live runtime stage builds, kept as sets in self.live_scope."""
        self.live_scope = {}
        real = ap.ObservedRuntime.engine

        def engine(rt, c):
            lr = real(rt, c)
            self.live_scope.update({k: set(v) for k, v in lr.scope.items()})
            return lr
        patch = mock.patch.object(ap.ObservedRuntime, "engine", engine)
        patch.start()
        self.addCleanup(patch.stop)

    def dirty(self):
        """What a launch does to the dedicated instance (and a crash adds): the ini rewritten by rename, logs, overwrite, a crash dump and the installer's lock file."""
        self.touch_instance()
        (self.ded / "logs" / "extra.log").write_bytes(b"x")
        (self.ded / "crashDumps").mkdir(exist_ok=True)
        (self.ded / "crashDumps" / "x.dmp").write_bytes(b"dump")
        (self.ded / "ModOrganizer.ini.lock").write_bytes(b"1")


class InterruptedRunTests(RecoveryFixture):
    """A run whose Python process died inside the producer: marker, active runtime intent, installer lock and the changes of the launch are all there."""

    def die(self, session):
        self.preimage = content(self.ded)  # the instance as the snapshot saw it, plus the marker and the run's own lock
        self.dirty()
        raise KeyboardInterrupt()

    def test_an_interrupted_run_is_refused_in_every_unsafe_state_and_then_recovered(self):
        self.capture_scope()
        with self.assertRaises(KeyboardInterrupt):
            self.pipeline(self.native({"producer": self.die}))
        rtm.FakeGuard.held.clear()  # the OS released the dead holder's guard when the process ended
        run_json = self.journal_doc()
        self.assertEqual((run_json["terminal"], run_json["active"]["stage"]), (None, "runtime"))
        marker = ap.LaunchRestore.read_marker(self.ded)
        marker_path = self.ded / "modops" / "launch-restore-pending.json"
        lock = self.ded / "modops" / "new-installs" / modops.NI_LOCK
        self.assertTrue(lock.exists(), "the dead run's installer lock is still there")
        journal = content(self.run)
        prepared_rel, plan_rel = self.listed("/runtime-prepared.json"), self.listed("/launch-plan.json")
        prefix = prepared_rel.rsplit("/", 1)[0] + "/"
        bundle_rel, manifest_rel, rows_rel, inputs_rel = (prefix + n for n in ("snapshot-bundle.bin", "snapshot-manifest.json", "rows.json", "launch-inputs.json"))
        pre_dir = self.listed("/preflight.json").rsplit("/", 1)[0]

        with self.subTest("an existing or unsafe --out is refused before anything else is read"):
            out = self.out_dir()
            out.mkdir(parents=True)
            with mock.patch.object(ap.LaunchRestore, "read_marker", side_effect=AssertionError("read first")), mock.patch.object(ap, "recovery_run", side_effect=AssertionError("read first")):
                with self.assertRaises(modops.ModopsError) as caught:
                    self.recover(out)
            self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
            self.assertEqual(list(out.iterdir()), [])
            for unsafe in (self.ded / "inside", self.games / "Saves" / "inside"):
                with self.assertRaises(modops.ModopsError):
                    self.recover(unsafe)
                self.assertFalse(unsafe.exists())

        with self.subTest("rule W: an --out inside the dead run's folder is refused before anything of the run or the marker is read"):
            for unsafe in (self.run / "recovery", self.run / prefix / "x", self.run / "work" / "r"):
                before = (self.snap(), content(self.run))
                with mock.patch.object(ap.LaunchRestore, "read_marker", side_effect=AssertionError("read first")), mock.patch.object(ap, "recovery_run", side_effect=AssertionError("read first")), \
                        rst.Spy(self.run) as run_spy, rst.Spy(self.ded) as instance_spy:
                    with self.assertRaises(modops.ModopsError) as caught:
                        self.recover(unsafe)
                self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
                self.assertTrue(str(caught.exception).endswith("; nothing was written"), str(caught.exception))
                self.assertEqual((run_spy.writes, instance_spy.writes, unsafe.exists(), (self.snap(), content(self.run))), ([], [], False, before), unsafe)
            self.assertFalse(modops.dedicated_overlap(self.root / "recovery-sibling", self.run), "a folder beside the run is not inside it")

        with self.subTest("the pending marker: malformed is HARD_STOP, and each wrong binding names its problem"):
            for raw in (b"", b"{", b"[]", ap.canonical(dict(marker, extra=1))):
                with self.marker_as(raw):
                    self.refused("RUNTIME_MARKER_INVALID")
            for name, change, problem in (("another run", {"run": str(self.root / "other-run")}, "RUN_FOREIGN"), ("another root", {"root_id": ["1", "2"]}, "ROOT_FOREIGN"),
                                          ("another snapshot", {"snapshot_sha256": "f" * 64}, "DESCRIPTOR_MISMATCH"), ("another plan", {"launch_plan_sha256": "f" * 64}, "PLAN_STALE")):
                with self.marker_as(dict(marker, **change)):
                    self.assertEqual(self.refused("RECOVERY_BINDING_FAILED")["reasons"], [problem], name)

        with self.subTest("a run directory that is not the marker's run, and one that is no run"):
            elsewhere = self.root / "copy-of-run"
            shutil.copytree(self.run, elsewhere)
            self.assertEqual(self.refused("RECOVERY_BINDING_FAILED", run=elsewhere)["reasons"], ["RUN_FOREIGN"])
            shutil.rmtree(elsewhere)
            self.assertEqual(self.refused("RECOVERY_BINDING_FAILED", run=self.root / "no-such-run")["reasons"], ["RUN_INVALID"])

        with self.subTest("the run document and the plan bytes changed in place"):
            path = self.run / "run.json"
            original = path.read_bytes()
            self.assertIn(b'"terminal":null', original)
            path.write_bytes(original.replace(b'"terminal":null', b'"terminal":"X"', 1))
            try:
                self.assertEqual(self.refused("RECOVERY_BINDING_FAILED")["reasons"], ["RUN_INVALID"])
            finally:
                path.write_bytes(original)
            plan_path = self.run / plan_rel
            plan_original = plan_path.read_bytes()
            plan_path.write_bytes(self.flipped(plan_rel))
            try:
                self.assertEqual(self.refused("RECOVERY_BINDING_FAILED")["reasons"], ["PLAN_CHANGED"])
            finally:
                plan_path.write_bytes(plan_original)

        with self.subTest("a forged plan path: listed where the run never keeps one, listed twice, or a second plan the marker binds while the prepared document names another"):
            stray = prefix + "sub/launch-plan.json"
            plan_bytes = self.read_listed(plan_rel)

            def move_plan(doc):
                doc["files"] = [r for r in doc["files"] if r["path"] != plan_rel]
                doc["active"]["inputs"] = [r for r in doc["active"]["inputs"] if r["path"] != plan_rel] + [next(r for r in doc["files"] if r["path"] == stray)]
            with self.forged({stray: plan_bytes}, move_plan):
                self.assertEqual(self.refused("RECOVERY_BINDING_FAILED")["reasons"], ["PLAN_STALE"])
            twin = "stages/00099-runtime-prepare/launch-plan.json"
            with self.forged({twin: plan_bytes}):
                self.assertEqual(self.refused("RECOVERY_BINDING_FAILED")["reasons"], ["PLAN_STALE"])
            other = json.loads(plan_bytes)
            other["session"] = "cd" * 16  # the same descriptor and another digest: the marker can bind this plan while the prepared document names the first
            other_raw = ap.canonical(other)

            def bind_other(doc):
                doc["active"]["inputs"].append(next(r for r in doc["files"] if r["path"] == twin))
            with self.forged({twin: other_raw}, bind_other), self.marker_as(ap.marker_from_plan(other_raw)):
                self.assertIsNone(ap.LaunchRestore.binding_problem(self.run, ap.marker_from_plan(other_raw), mode="interrupted", root=self.ded), "the binding validator is satisfied")
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:PLAN_PATH"])

        with self.subTest("G1: each prepared file altered (listing untouched), and altered and listed again (the plan's recorded digests refuse it)"):
            for rel in (bundle_rel, manifest_rel, rows_rel, inputs_rel):
                path, original = self.run / rel, (self.run / rel).read_bytes()
                path.write_bytes(self.flipped(rel))
                try:
                    self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:AUTOPILOT_FILE_CHANGED"], rel)
                finally:
                    path.write_bytes(original)
            manifest, rows, inputs = (json.loads(self.read_listed(rel)) for rel in (manifest_rel, rows_rel, inputs_rel))
            rows[0][-1] += 1
            manifest["observation"]["entries"] += 1
            for rel, data in ((bundle_rel, self.flipped(bundle_rel)), (manifest_rel, ap.canonical(manifest)), (rows_rel, ap.canonical(rows)),
                              (inputs_rel, ap.canonical(dict(inputs, rule_sha256="0" * 64)))):
                with self.forged({rel: data}):
                    self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:ValueError"], rel)

            def without_prepared(doc):
                doc["active"]["inputs"] = [r for r in doc["active"]["inputs"] if r["path"] != prepared_rel]
            with self.forged(None, without_prepared):
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:ACTIVE_INPUTS"], "the active intent must list the prepared document as well as the plan")
            doc = self.journal_doc()
            for name, edit in (("no install row", lambda d: d.update(outcomes=[r for r in d["outcomes"] if r["stage"] != "install"])),
                               ("two prepare rows", lambda d: d["outcomes"].append(dict(d["outcomes"][-1]))),
                               ("a prepare row that failed", lambda d: d["outcomes"][-1].update(terminal="HARD_STOP"))):
                changed = json.loads(json.dumps(doc))
                edit(changed)
                with self.assertRaises(ap.RecoveryRefusal) as caught:
                    ap.recovery_evidence(self.run, changed, marker, "interrupted")
                self.assertEqual((caught.exception.code, caught.exception.reasons[0][:5]), ("RECOVERY_EVIDENCE_INVALID", "ROWS:"), name)
            # the manifest against the marker is implied by binding_problem and runtime_prepared_check, and stays explicit: called without the validator in front, it refuses
            for name, edit, reason in (("another snapshot digest", dict(snapshot_sha256="f" * 64), "PREPARED:MANIFEST_SNAPSHOT"), ("another root identity", dict(root_id=["1", "2"]), "PREPARED:MANIFEST_ROOT")):
                with self.assertRaises(ap.RecoveryRefusal) as caught:
                    ap.recovery_evidence(self.run, self.journal_doc(), dict(marker, **edit), "interrupted")
                self.assertEqual((caught.exception.code, caught.exception.reasons), ("RECOVERY_EVIDENCE_INVALID", [reason]), name)

        with self.subTest("rows that agree with the manifest and the plan, and with the marker, but are not the preimage observation"):
            rows = json.loads(self.read_listed(rows_rel))
            rows[0][-1] += 1
            rows_raw = ap.canonical(rows)
            manifest = json.loads(self.read_listed(manifest_rel))
            manifest["rows_sha256"] = sha(rows_raw)
            plan = json.loads(self.read_listed(plan_rel))
            plan["rows_sha256"], plan["snapshot"]["manifest_sha256"] = sha(rows_raw), sha(ap.canonical(manifest))
            plan["marker_descriptor"]["snapshot_sha256"] = plan["snapshot"]["manifest_sha256"]
            plan_raw = ap.canonical(plan)
            with self.forged({rows_rel: rows_raw, manifest_rel: ap.canonical(manifest), plan_rel: plan_raw}), self.marker_as(ap.marker_from_plan(plan_raw)):
                self.assertIsNone(ap.LaunchRestore.binding_problem(self.run, ap.marker_from_plan(plan_raw), mode="interrupted", root=self.ded), "the binding validator is satisfied")
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:ROWS_OBSERVATION"])

        with self.subTest("the preimage the preflight froze, and the ini the snapshot holds, are bound too"):
            preflight_rel = pre_dir + "/preflight.json"
            preflight = json.loads(self.read_listed(preflight_rel))
            changed = dict(preflight, target_observation=dict(preflight["target_observation"], entries=preflight["target_observation"]["entries"] + 1))
            with self.forged({preflight_rel: ap.canonical(changed)}):
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:PREIMAGE"])
            ini = self.read_listed(pre_dir + "/ModOrganizer.ini") + b"; drift\n"
            with self.forged({pre_dir + "/ModOrganizer.ini": ini, preflight_rel: ap.canonical(dict(preflight, ini_sha256=sha(ini)))}):
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREPARED:INI"])
            inputs = dict(preflight["inputs"], trial="Other")  # a preflight of another run: the inputs of the run document are the run's
            with self.forged({preflight_rel: ap.canonical(dict(preflight, inputs=inputs))}):
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["PREFLIGHT:INPUTS"])
            own_rel = self.listed("/ownership.json")  # an ownership document that names another (valid) preflight than the run's first row
            copies = {"stages/00077-preflight/" + n: self.read_listed(pre_dir + "/" + n) for n in ("preflight.json", "policy.json", "ModOrganizer.ini", "formal-baseline.json")}
            ownership = json.loads(self.read_listed(own_rel))
            with self.forged({**copies, own_rel: ap.canonical(dict(ownership, preflight="stages/00077-preflight/preflight.json"))}):
                self.assertEqual(self.refused("RECOVERY_EVIDENCE_INVALID")["reasons"], ["OWNERSHIP:PREFLIGHT_REL"])

        with self.subTest("the install target scope: malformed, another profile, another install id, a mod of another install"):
            scope_rel = self.listed("/target-scope.json")
            scope_doc = json.loads(self.read_listed(scope_rel))
            for name, edit, reason in (("extra key", lambda d: d.update(extra=1), "SCOPE:AUTOMATED_INPUT_INVALID"),
                                       ("profile", lambda d: d["trial"].update(profile="Other"), "SCOPE:TARGET_SCOPE_IDENTITY"),
                                       ("install id", lambda d: d["trial"].update(install_id="0" * 12), "SCOPE:TARGET_SCOPE_IDENTITY"),
                                       ("schema", lambda d: d.update(schema="x"), "SCOPE:TARGET_SCOPE_IDENTITY"),
                                       ("another ownership document", lambda d: d.update(ownership="stages/00002-ownership/other.json"), "SCOPE:BINDINGS"),
                                       ("another preflight document", lambda d: d.update(preflight="stages/00001-preflight/other.json"), "SCOPE:BINDINGS"),
                                       ("a mod outside its install", lambda d: d["trial"]["allowed"]["mods"].append("Mod 2 -nm-" + "0" * 12), "SCOPE:TARGET_SCOPE_MOD")):
                changed = json.loads(json.dumps(scope_doc))
                edit(changed)
                with self.forged({scope_rel: ap.canonical(changed)}):
                    self.assertEqual(self.refused("RECOVERY_SCOPE_INVALID")["reasons"], [reason], name)

        with self.subTest("ASTRA-4: a live holder of the recovery guard (the runtime's own pre-audit) is refused; census, owner and formal are never asked"):
            ap.guarded_census.reset_mock()
            self.job_held = True
            try:
                with mock.patch.object(ap, "FormalSaves", wraps=ap.FormalSaves) as formal, mock.patch.object(ap, "owner_processes", side_effect=AssertionError("asked")):
                    got = self.refused("RECOVERY_GUARD_HELD", result="DEFER")
                self.assertEqual((ap.guarded_census.call_count, formal.call_count, got["exit"]), (0, 0, 4))
            finally:
                self.job_held = False

        with self.subTest("the marker is gone, or is another one, once the guard is held"):
            real_acquire = self.acquire_guard
            aside = marker_path.with_name("aside")
            before = content(self.ded)
            out = self.out_dir()
            with mock.patch.object(ap.RecoveryGuard, "acquire", staticmethod(lambda root_id: (os.rename(marker_path, aside), real_acquire(root_id))[1])):
                got = self.recover(out)
            os.rename(aside, marker_path)
            self.assertEqual((got["code"], got["result"], got["exit"]), ("RECOVERY_NOT_PENDING", "HARD_STOP", 1))
            self.assertEqual(sorted(p.name for p in out.iterdir()), [ap.RECOVERY_RECORD_NAME], "the record is the only thing written")
            self.assertEqual(content(self.ded), before)
            self.assertEqual(self.record(out)["marker_after"], "ABSENT")
            original = marker_path.read_bytes()
            other = ap.canonical(dict(marker, run=str(self.root / "someone-else")))
            out = self.out_dir()
            try:
                with mock.patch.object(ap.RecoveryGuard, "acquire", staticmethod(lambda root_id: (marker_path.write_bytes(other), real_acquire(root_id))[1])):
                    got = self.recover(out)
            finally:
                marker_path.write_bytes(original)
            self.assertEqual((got["code"], got["reasons"]), ("RECOVERY_BINDING_FAILED", ["MARKER_CHANGED"]))
            self.assertFalse(out.exists())
            self.assertEqual(rtm.FakeGuard.held, set())
            plan_path, plan_original, out = self.run / plan_rel, (self.run / plan_rel).read_bytes(), self.out_dir()  # the run changes once the guard is held
            try:
                with mock.patch.object(ap.RecoveryGuard, "acquire", staticmethod(lambda root_id: (plan_path.write_bytes(self.flipped(plan_rel)), real_acquire(root_id))[1])):
                    got = self.recover(out)
            finally:
                plan_path.write_bytes(plan_original)
            self.assertEqual((got["code"], got["reasons"]), ("RECOVERY_BINDING_FAILED", ["PLAN_CHANGED"]))
            self.assertFalse(out.exists())
            self.assertEqual(rtm.FakeGuard.held, set())

        with self.subTest("owner and census: an incomplete census, a guarded process, an owner tool, a failed tasklist"):
            self.census_complete = False
            try:
                self.refused("RECOVERY_CENSUS_INCOMPLETE", result="DEFER")
            finally:
                self.census_complete = True
            self.matches.append({"name": "SkyrimSE.exe", "pid": 9})
            try:
                self.assertEqual(self.refused("RECOVERY_OWNER_ACTIVE", result="DEFER")["reasons"], ["SkyrimSE.exe:9"])
            finally:
                self.matches.clear()
            with mock.patch.object(ap, "owner_processes", return_value=["ModOrganizer.exe"]):
                self.assertEqual(self.refused("RECOVERY_OWNER_ACTIVE", result="DEFER")["reasons"], ["ModOrganizer.exe"])
            with mock.patch.object(ap, "owner_processes", side_effect=ap.Stop("AUTOPILOT_PROCESS_CHECK_FAILED")):
                self.refused("RECOVERY_CENSUS_INCOMPLETE", result="DEFER")

        with self.subTest("formal saves: changed, unreadable, not configured, and a baseline that is not the dead run's"):
            saves = self.games / "Saves"
            saves.mkdir(exist_ok=True)
            (saves / "new.ess").write_bytes(b"x")
            try:
                self.assertEqual(self.refused("FORMAL_SAVE_CHANGED")["exit"], 1)
            finally:
                (saves / "new.ess").unlink()
                saves.rmdir()
            original = self.baseline.read_bytes()
            try:
                self.baseline.write_bytes(b"{")  # the shared output check refuses first: its protected folders cannot be determined
                before = self.snap()
                with self.assertRaises(modops.ModopsError) as caught:
                    self.recover()
                self.assertEqual((caught.exception.code, self.snap()), ("DEDICATED_OUTPUT_UNSAFE", before))
                self.baseline.write_bytes(original)
                real_source, asked = ap.FormalSaves.baseline_source, []

                def source(toolkit, baseline):  # the shared output check asks first and gets the real answer; the recovery's own formal check cannot resolve it
                    asked.append(1)
                    if len(asked) == 1:
                        return real_source(toolkit, baseline)
                    raise ap.Stop("FORMAL_BASELINE_INVALID")
                with mock.patch.object(ap.FormalSaves, "baseline_source", staticmethod(source)):
                    self.assertEqual(self.refused("FORMAL_SAVE_PROTECTION_FAILED")["reasons"], ["FORMAL_BASELINE_INVALID"])
                self.baseline.write_bytes(b"\xef\xbb\xbf" + original)  # a valid baseline, byte-different from the one the run bound
                self.assertEqual(self.refused("FORMAL_SAVE_PROTECTION_FAILED")["reasons"], ["BASELINE_NOT_THE_RUNS"])
            finally:
                self.baseline.write_bytes(original)
            nowhere = self.root / "no-baseline"
            with mock.patch.object(ap.FormalSaves, "baseline_source", staticmethod(lambda toolkit, baseline: (nowhere / "private", nowhere / "FORMAL-SAVES.json", False, "none"))):
                self.assertEqual(self.refused("FORMAL_SAVE_PROTECTION_FAILED")["reasons"], ["NOT_CONFIGURED"])

        with self.subTest("the baseline the dead run bound: none then, other bytes, or the right ones"):
            others = (types.SimpleNamespace(stage_seconds=60, preflight={"formal": {"configured": False}}, formal_raw=None),
                      types.SimpleNamespace(stage_seconds=60, preflight={"formal": {"configured": True}}, formal_raw=b"other"),
                      types.SimpleNamespace(stage_seconds=60, preflight={"formal": {"configured": True}}, formal_raw=None))
            for ev in others:
                with self.assertRaises(ap.RecoveryRefusal) as caught:
                    ap.recovery_formal(ev)
                self.assertEqual((caught.exception.code, caught.exception.reasons), ("FORMAL_SAVE_PROTECTION_FAILED", ["BASELINE_NOT_THE_RUNS"]))
            formal, status = ap.recovery_formal(types.SimpleNamespace(stage_seconds=60, preflight={"formal": {"configured": True}}, formal_raw=self.baseline.read_bytes()))
            self.assertEqual((status["status"], formal.configured), ("PASS", True))

        with self.subTest("--out turns out to lie in the dead run's folder after the checks and before the first write to the instance"):
            real_apart, calls = ap._recovery_out_apart, []

            def second(out_arg, run_arg):
                calls.append(1)
                if len(calls) == 2:
                    raise modops.ModopsError("DEDICATED_OUTPUT_UNSAFE", "inside the run; nothing was written")
                return real_apart(out_arg, run_arg)
            before = self.snap()
            with mock.patch.object(ap, "_recovery_out_apart", second), rst.Spy(self.ded) as spy, rst.Spy(self.run) as run_spy:
                with self.assertRaises(modops.ModopsError):
                    self.recover()
            self.assertEqual((len(calls), spy.writes, run_spy.writes, self.snap(), self.last_out.exists()), (2, [], [], before, False))

        with self.subTest("--out becomes unusable after the checks and before the first write to the instance"):
            real_check, calls = modops.dedicated_output_check, []

            def late(out_arg, target):
                calls.append(1)
                if len(calls) == 2:
                    raise modops.ModopsError("DEDICATED_OUTPUT_UNSAFE", "became unsafe")
                return real_check(out_arg, target)
            before = self.snap()
            with mock.patch.object(modops, "dedicated_output_check", late), rst.Spy(self.ded) as spy:
                with self.assertRaises(modops.ModopsError):
                    self.recover()
            self.assertEqual((spy.writes, self.snap()), ([], before))

        with self.subTest("a guarded process that appears after the census and before the engine defers, and the instance is untouched"):
            real, out, before = ap.recovery_census, self.out_dir(), rst.fingerprint(self.ded)
            with mock.patch.object(ap, "recovery_census", lambda: (self.matches.append({"name": "SkyrimSE.exe", "pid": 7}), real())[1]):
                got = self.recover(out)
            self.matches.clear()
            self.assertEqual((got["code"], got["result"], got["exit"]), ("RECOVERY_OWNER_ACTIVE", "DEFER", 4))
            self.assertEqual(rst.fingerprint(self.ded), before)
            self.assertEqual(self.record(out)["engine"]["row"], "S3")
            self.assertEqual(rtm.FakeGuard.held, set())

        with self.subTest("two concurrent recoveries: one refuses"):
            parked, release, first = threading.Event(), threading.Event(), {}

            def parking():
                parked.set()
                release.wait(30)
                raise ap.Stop("RECOVERY_CENSUS_BUSY")
            out_a, out_b = self.out_dir(), self.out_dir()
            with mock.patch.object(ap, "recovery_census", parking):
                worker = threading.Thread(target=lambda: first.update(self.recover(out_a)))
                worker.start()
                self.assertTrue(parked.wait(30))
                second = self.recover(out_b)
                release.set()
                worker.join(30)
            self.assertEqual((second["code"], second["result"], second["exit"]), ("RECOVERY_GUARD_HELD", "DEFER", 4))
            self.assertFalse(out_b.exists())
            self.assertEqual(first["code"], "RECOVERY_OWNER_ACTIVE")
            self.assertEqual(rtm.FakeGuard.held, set())

        with self.subTest("ASTRA-13: a live orphan runtime (the real guard, held by another process) is refused until it ends"):
            if not global_mutex_ok():
                self.skipTest("this account cannot create a Global mutex (recorded: the real-mutex probes are skipped)")
            proc, state = rst.GuardTests.child(self, marker["root_id"])
            self.assertEqual(state, "HELD")
            before = rst.fingerprint(self.ded)
            with mock.patch.object(ap.RecoveryGuard, "acquire", REAL_ACQUIRE):
                got = self.recover()
            self.assertEqual((got["code"], got["result"]), ("RECOVERY_GUARD_HELD", "DEFER"))
            self.assertEqual(rst.fingerprint(self.ded), before)
            self.assertFalse(self.last_out.exists())
            proc.kill()
            proc.wait()

        with self.subTest("the instance folder is swapped under the engine: its check stops the restore before any write"):
            real_id, entered, real_settle = modops.dedicated_root_id, [], ap.LaunchRestore.settle

            def settle(lr, **kw):
                entered.append(1)
                return real_settle(lr, **kw)
            before, out = rst.fingerprint(self.ded), self.out_dir()
            with mock.patch.object(ap.LaunchRestore, "settle", settle), mock.patch.object(modops, "dedicated_root_id", lambda target: ["1", "2"] if entered else real_id(target)), \
                    rst.Spy(self.ded) as spy:
                got = self.recover(out)
            self.assertEqual((got["code"], got["result"], got["exit"]), ("RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5), got)
            self.assertIn("RECOVERY_ROOT_CHANGED", self.record(out)["engine"]["reasons"])
            self.assertEqual((spy.writes, rst.fingerprint(self.ded)), ([], before))

        with self.subTest("interrupted recoveries leave the marker, release the guard and write no record; each re-run restores again from the live state"):
            real_remove, calls = ap.LaunchRestore._remove, []

            def remove_twice(lr, path, rel, out, budget):
                calls.append(rel)
                if len(calls) == 2:
                    raise KeyboardInterrupt()
                return real_remove(lr, path, rel, out, budget)

            def interrupted(*args, **kwargs):
                raise KeyboardInterrupt()
            for name, attr, wrapper in (("the second deletion", "_remove", remove_twice), ("the verification", "verify_restored", interrupted),
                                        ("the marker removal", "remove_marker", classmethod(lambda cls, root, m: interrupted()))):
                out = self.out_dir()
                with mock.patch.object(ap.LaunchRestore, attr, wrapper):
                    with self.assertRaises(KeyboardInterrupt):
                        ap.recover_launch(self.run, str(out), root=self.ded)
                self.assertEqual(ap.LaunchRestore.read_marker(self.ded), marker, name)
                self.assertEqual(rtm.FakeGuard.held, set(), "the guard is released: " + name)
                self.assertFalse(out.exists(), "an interrupted recovery writes no record: " + name)
                self.assertEqual(content(self.run), journal)
                self.assertNotIn(b"[Launched]", (self.ded / "ModOrganizer.ini").read_bytes(), "the restore had begun: " + name)
            self.assertFalse((self.ded / "logs" / "extra.log").exists())
            self.dirty()  # the instance is dirty again before the next probes

        with self.subTest("one IMMUTABLE byte changed: S6, nothing is written to the instance, the marker stays"):
            exe = self.ded / "ModOrganizer.exe"
            stamp, original = exe.stat(), exe.read_bytes()
            exe.write_bytes(original + b"x")
            out = self.out_dir()
            try:
                with rst.Spy(self.ded) as spy:
                    got = self.recover(out)
                self.assertEqual((got["code"], got["result"], got["exit"]), ("RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5), got)
                self.assertEqual(spy.writes, [])
                self.assertTrue(marker_path.exists())
                self.assertEqual(self.record(out)["engine"]["row"], "S6")
            finally:
                exe.write_bytes(original)
                os.utime(exe, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

        with self.subTest("a restored file tampered with after the restore and before the verification: ROLLBACK_FAILED, the marker stays, the formal saves are checked again"):
            real_verify, real_formal, verifies = ap.LaunchRestore.verify_restored, ap.FormalSaves.verify, []

            def tamper(lr, record):
                (lr.root / "ModOrganizer.ini").write_bytes(b"tampered")
                return real_verify(lr, record)

            def formal_changes(formal):
                verifies.append(1)
                if len(verifies) >= 3:  # the constructor and the PASS check came first
                    raise ap.Stop("FORMAL_SAVE_CHANGED")
                return real_formal(formal)
            out = self.out_dir()
            with mock.patch.object(ap.LaunchRestore, "verify_restored", tamper), mock.patch.object(ap.FormalSaves, "verify", formal_changes):
                got = self.recover(out)
            self.assertEqual((got["code"], got["result"], got["exit"]), ("RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5), got)
            self.assertIn("FORMAL_AFTER:FORMAL_SAVE_CHANGED", got["reasons"])
            self.assertEqual(ap.LaunchRestore.read_marker(self.ded), marker)
            record = self.record(out)
            self.assertEqual((record["engine"]["row"], record["marker_after"], record["formal"]["after"]["status"], record["result"]), ("S5", "RETAINED", "CHANGED", "ROLLBACK_FAILED"))
            self.assertIsNotNone(record["restore_record"])
            self.assertIsNone(record["next_action"], "only a restored instance gets the restored sentence")
            self.assertEqual(content(self.run), journal)
            self.dirty()
            real_check, calls = modops.dedicated_output_check, []

            def late(out_arg, target):  # the record's destination becomes unusable at the moment of the write: the result stands and nothing is claimed written
                calls.append(1)
                if len(calls) == 3:
                    raise modops.ModopsError("DEDICATED_OUTPUT_UNSAFE", "became unsafe")
                return real_check(out_arg, target)
            out = self.out_dir()
            with mock.patch.object(ap.LaunchRestore, "verify_restored", tamper), mock.patch.object(modops, "dedicated_output_check", late):
                got = self.recover(out)
            self.assertEqual((got["code"], got["record"], got["record_error"]), ("RUNTIME_RESTORE_FAILED", None, "DEDICATED_OUTPUT_UNSAFE"))
            self.assertFalse(out.exists())
            self.dirty()
            real_apart, calls = ap._recovery_out_apart, []

            def third(out_arg, run_arg):  # the same defence at the moment of the write: the S0 and S2e checks passed, the record's folder now lies in the run
                calls.append(1)
                if len(calls) == 3:
                    raise modops.ModopsError("DEDICATED_OUTPUT_UNSAFE", "inside the run; nothing was written")
                return real_apart(out_arg, run_arg)
            out = self.out_dir()
            with mock.patch.object(ap.LaunchRestore, "verify_restored", tamper), mock.patch.object(ap, "_recovery_out_apart", third), rst.Spy(self.run) as run_spy:
                got = self.recover(out)
            self.assertEqual((got["code"], got["record"], got["record_error"], len(calls)), ("RUNTIME_RESTORE_FAILED", None, "DEDICATED_OUTPUT_UNSAFE", 3))
            self.assertEqual((out.exists(), run_spy.writes, content(self.run)), (False, [], journal))
            self.dirty()

        with self.subTest("the engine may hand over only its two documents, and a bounded amount of them"):
            for name, data in (("evil.json", b"x"), ("restore-record.json", b"x" * ((8 << 20) + 1)), ("restore-record.json", "text")):
                before = rst.fingerprint(self.ded)
                out = self.out_dir()
                with mock.patch.object(ap.LaunchRestore, "settle", lambda lr, name=name, data=data, **kw: kw["publish"](name, data)):
                    got = self.recover(out)
                self.assertEqual((got["code"], got["reasons"]), ("RECOVERY_EVIDENCE_INVALID", ["UNEXPECTED:RECOVERY_PUBLISH_REFUSED"]))
                self.assertEqual((rst.fingerprint(self.ded), rtm.FakeGuard.held), (before, set()))
                self.assertIsNone(self.record(out)["engine"])

        with self.subTest("a restored instance whose formal saves changed or cannot be verified afterwards: the formal sentence, in the result, the record and the printed text"):
            s7 = {"row": "S7", "code": None, "terminal": None, "exit": 0, "marker": "REMOVED", "alarm": False, "restore_record_sha256": None, "reasons": [], "published": True}
            real_formal = ap.FormalSaves.verify
            for fact, stop in (("FORMAL_SAVE_CHANGED", "FORMAL_SAVE_CHANGED"), ("FORMAL_SAVE_PROTECTION_FAILED", "FORMAL_SAVE_PROTECTION_FAILED")):
                verifies = []

                def formal_after(formal, stop=stop, verifies=verifies):
                    verifies.append(1)
                    if len(verifies) >= 3:  # the constructor and the PASS check came first
                        raise ap.Stop(stop)
                    return real_formal(formal)
                before, out = rst.fingerprint(self.ded), self.out_dir()
                with mock.patch.object(ap.LaunchRestore, "settle", lambda lr, **kw: dict(s7)), mock.patch.object(ap.FormalSaves, "verify", formal_after):
                    got = self.recover(out)
                self.assertEqual((got["code"], got["result"], got["exit"], got["next_action"]), (fact, "HARD_STOP", 1, ap.RECOVERY_FORMAL_ACTION), got)
                record = self.record(out)
                self.assertEqual((record["code"], record["engine"]["row"], record["next_action"], record["formal"]["after"]["status"]),
                                 (fact, "S7", ap.RECOVERY_FORMAL_ACTION, "CHANGED" if fact == "FORMAL_SAVE_CHANGED" else "UNVERIFIED"))
                self.assertIn("FORMAL_AFTER:" + fact, got["reasons"])
                self.assertNotIn(ap.RECOVERY_NEXT_ACTION, json.dumps(record))
                self.assertEqual(rst.fingerprint(self.ded), before, "the faked engine wrote nothing; the marker stays for the next probes")
                verifies.clear()
                with mock.patch.object(ap.LaunchRestore, "settle", lambda lr, **kw: dict(s7)), mock.patch.object(ap.FormalSaves, "verify", formal_after), \
                        mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(self.ded)), contextlib.redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(ap.recover_launch_command(str(self.run), str(self.out_dir())), 1)
                self.assertIn(ap.RECOVERY_FORMAL_ACTION, stdout.getvalue())
                self.assertNotIn(ap.RECOVERY_NEXT_ACTION, stdout.getvalue())
                self.assertEqual(rtm.FakeGuard.held, set())

        with self.subTest("consent withdrawn: recovery still runs, in the order apply, verify, marker last, under the real guard, through the CLI; the dead run is untouched"):
            for key in self.honoured:
                self.honoured[key] = {"honoured": False, "reason": "CONSENT_NOT_GRANTED"}
            order = []
            real_apply, real_verify, real_remove = ap.LaunchRestore.apply, ap.LaunchRestore.verify_restored, ap.LaunchRestore.remove_marker.__func__
            patches = [mock.patch.object(ap.LaunchRestore, "apply", lambda lr, plan: (order.append("apply"), real_apply(lr, plan))[1]),
                       mock.patch.object(ap.LaunchRestore, "verify_restored", lambda lr, record: (order.append("verify"), real_verify(lr, record))[1]),
                       mock.patch.object(ap.LaunchRestore, "remove_marker", classmethod(lambda cls, root, m: (order.append("marker"), real_remove(cls, root, m))[1])),
                       mock.patch.object(pipe.autonomy, "status", side_effect=AssertionError("recovery reads no authorization status")),
                       mock.patch.object(pipe.autonomy, "load_consent", side_effect=AssertionError("recovery reads no consent")),
                       mock.patch.object(pipe.autonomy, "load_policy", side_effect=AssertionError("recovery reads no policy file"))]
            if global_mutex_ok():
                patches.append(mock.patch.object(ap.RecoveryGuard, "acquire", REAL_ACQUIRE))
            out = self.out_dir()
            with contextlib.ExitStack() as stack, OpenLog(self.run) as opened:
                for patch in patches:
                    stack.enter_context(patch)
                with contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exit:
                    modops.main(["autopilot", "--recover-launch", str(self.run), "--out", str(out)])
            self.assertEqual(exit.exception.code, 0, stdout.getvalue())
            self.assertTrue(stdout.getvalue().startswith("RECOVERED: RECOVERED; record: " + str(out / ap.RECOVERY_RECORD_NAME)), stdout.getvalue())
            self.assertIn(ap.RECOVERY_NEXT_ACTION, stdout.getvalue())
            self.assertEqual(order, ["apply", "verify", "marker"])
            self.assertFalse(marker_path.exists())
            self.assertFalse(modops.launch_restore_pending(self.ded))
            self.assertEqual((rtm.FakeGuard.held, ap.RecoveryGuard.held), (set(), {}), "the guard (the real one, when used) is released")
            self.assertEqual(content(self.run), journal, "the old journal is unchanged")
            record = self.record(out)
            self.assertEqual((record["result"], record["code"], record["mode"], record["engine"]["row"], record["marker_after"], record["next_action"]),
                             ("RECOVERED", "RECOVERED", "interrupted", "S7", "REMOVED", ap.RECOVERY_NEXT_ACTION))
            self.assertEqual((record["formal"]["before"]["status"], record["formal"]["after"]["status"]), ("PASS", "PASS"))
            self.assertEqual(record["census"], {"complete": True, "matches": [], "owner_processes": []})
            self.assertEqual(record["locks"]["installer_lock"], "present", "recovery never clears the dead run's lock")
            self.assertTrue(lock.exists())
            self.assertTrue((self.run / ap.RunOwnership.NAME).exists())
            self.assertEqual(sha(ap.canonical(record["restore_record"])), record["engine"]["restore_record_sha256"])
            self.assertEqual(sorted(p.name for p in out.iterdir()), [ap.RECOVERY_RECORD_NAME])
            # the bytes recovery read are exactly its recorded inputs plus the run document and its marker: nothing of the producer's evidence
            read = {r["path"] for r in record["inputs"]}
            self.assertEqual(opened.paths - {"run.json", ap.RUN_MARKER}, read)
            self.assertFalse([p for p in opened.paths if "/launch/" in p or p.startswith(".modops-autopilot") and p != ap.RUN_MARKER], opened.paths)
            self.assertLessEqual({prepared_rel, plan_rel, bundle_rel, manifest_rel, rows_rel, inputs_rel, pre_dir + "/preflight.json", pre_dir + "/ModOrganizer.ini",
                                  pre_dir + "/formal-baseline.json", pre_dir + "/policy.json", self.listed("/ownership.json"), self.listed("/target-scope.json")}, read)
            # the instance is what the snapshot was: only the pending marker is gone from what it was when the launch began
            self.assertEqual(content(self.ded), {k: v for k, v in self.preimage.items() if k != "modops/launch-restore-pending.json"})
            self.assertEqual({k: set(v) for k, v in record["scope"].items()}, self.live_scope, "the scope the record names is the scope the live engine had")

        with self.subTest("a re-run after the recovery: HARD_STOP RECOVERY_NOT_PENDING, the record is the only thing written"):
            before, out = (content(self.ded), content(self.run)), self.out_dir()
            with rst.Spy(self.ded) as instance, rst.Spy(self.run) as run:
                got = self.recover(out)
            self.assertEqual((got["code"], got["result"], got["exit"]), ("RECOVERY_NOT_PENDING", "HARD_STOP", 1))
            self.assertEqual((instance.writes, run.writes, (content(self.ded), content(self.run))), ([], [], before))
            self.assertEqual(sorted(p.name for p in out.iterdir()), [ap.RECOVERY_RECORD_NAME])
            record = self.record(out)
            self.assertEqual((record["code"], record["marker_after"], record["engine"], record["inputs"]), ("RECOVERY_NOT_PENDING", "ABSENT", None, []))
            before = (self.snap(), content(self.run))  # the same refusals on the marker-absent path: at S0, and at the moment the record would be published
            for unsafe in (self.run / "recovery", self.run / prefix / "x"):
                with rst.Spy(self.run) as run_spy, self.assertRaises(modops.ModopsError):
                    self.recover(unsafe)
                self.assertEqual((run_spy.writes, unsafe.exists(), (self.snap(), content(self.run))), ([], False, before))
            real_apart, calls = ap._recovery_out_apart, []

            def second(out_arg, run_arg):
                calls.append(1)
                if len(calls) == 2:
                    raise modops.ModopsError("DEDICATED_OUTPUT_UNSAFE", "inside the run; nothing was written")
                return real_apart(out_arg, run_arg)
            out = self.out_dir()
            with mock.patch.object(ap, "_recovery_out_apart", second), rst.Spy(self.run) as run_spy:
                got = self.recover(out)
            self.assertEqual((got["code"], got["record"], got["record_error"]), ("RECOVERY_NOT_PENDING", None, "DEDICATED_OUTPUT_UNSAFE"))
            self.assertEqual((run_spy.writes, out.exists(), (self.snap(), content(self.run))), ([], False, before))


class FinalizedRunTests(RecoveryFixture):
    """A run that ended with its marker retained: the clean launch restored, but the verification did not hold (Table S row S5), so the outcome document says RETAINED and the
    journal is final and closed. The producer's result.json carries a closed nxm_box (S5a-2c): recovery reads it only as bound evidence, and never opens it at all."""

    def test_a_finalized_restore_failure_is_recovered_and_the_old_journal_and_its_nxm_evidence_stay_untouched(self):
        real_verify, failed = ap.LaunchRestore.verify_restored, []

        def failing_once(lr, record):
            if not failed:
                failed.append(1)
                return "RESTORED_BYTES"
            return real_verify(lr, record)
        with mock.patch.object(ap.LaunchRestore, "verify_restored", failing_once):
            result = self.pipeline(self.native({"producer": self.producer(result={"nxm_box": rtm.NXM_OK})}))
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("ROLLBACK_FAILED", 5, "RUNTIME_RESTORE_FAILED"), result)
        run_json = self.journal_doc()
        self.assertEqual((run_json["terminal"], run_json["active"], run_json["outcomes"][-1]["stage"]), ("ROLLBACK_FAILED", None, "runtime"))
        marker_path = self.ded / "modops" / "launch-restore-pending.json"
        marker = ap.LaunchRestore.read_marker(self.ded)
        outcome_rel = run_json["outcomes"][-1]["evidence"]
        outcome = json.loads(self.read_listed(outcome_rel))
        self.assertEqual((outcome["marker_disposition"], outcome["pre_restore"]["row"], outcome["restore_record_sha256"]), ("RETAINED", "F9", None))
        self.assertIn(b"nxm_box", self.read_listed(self.listed("/launch/result.json")))
        self.assertEqual(rtm.FakeGuard.held, set())
        self.assertFalse((self.ded / "modops" / "new-installs" / modops.NI_LOCK).exists(), "the closure released the dead run's lock")
        self.dirty()  # the owner's instance after the failed verification: more launch debris

        with self.subTest("the outcome document is bound: another session, another plan, an open document"):
            for name, edit, problem in (("session", lambda d: d.update(session="cd" * 16), "OUTCOME_FOREIGN"), ("plan", lambda d: d.update(launch_plan_sha256="f" * 64), "OUTCOME_FOREIGN"),
                                        ("removed", lambda d: d.update(marker_disposition="REMOVED_AFTER_VERIFIED_RESTORE", restore_record_sha256="a" * 64), "OUTCOME_FOREIGN"),
                                        ("extra key", lambda d: d.update(extra=1), "OUTCOME_INVALID")):
                changed = json.loads(self.read_listed(outcome_rel))
                edit(changed)
                with self.forged({outcome_rel: ap.canonical(changed)}):
                    self.assertEqual(self.refused("RECOVERY_BINDING_FAILED")["reasons"], [problem], name)

        with self.subTest("the outcome checks of the evidence reader, called without the binding validator in front: one runtime row, and a valid outcome document"):
            doc = self.journal_doc()
            runtime = [r for r in doc["outcomes"] if r["stage"] == "runtime"]
            self.assertEqual(len(runtime), 1)
            for name, edit in (("a second runtime row", lambda d: d["outcomes"].append(dict(runtime[0]))), ("no runtime row", lambda d: d.update(outcomes=[r for r in d["outcomes"] if r["stage"] != "runtime"]))):
                changed = json.loads(json.dumps(doc))
                edit(changed)
                with self.assertRaises(ap.RecoveryRefusal) as caught:
                    ap.recovery_evidence(self.run, changed, marker, "finalized")
                self.assertEqual((caught.exception.code, caught.exception.reasons), ("RECOVERY_EVIDENCE_INVALID", ["OUTCOME:LAUNCH_ROWS"]), name)
            bad = dict(json.loads(self.read_listed(outcome_rel)), extra=1)  # fails runtime_outcome_problem, listed again so that the store reads it
            with self.forged({outcome_rel: ap.canonical(bad)}):
                with self.assertRaises(ap.RecoveryRefusal) as caught:
                    ap.recovery_evidence(self.run, self.journal_doc(), marker, "finalized")
                self.assertEqual((caught.exception.code, caught.exception.reasons), ("RECOVERY_EVIDENCE_INVALID", ["OUTCOME:OUTCOME"]))
            ev = ap.recovery_evidence(self.run, self.journal_doc(), marker, "finalized")  # and the real run passes both checks
            self.assertEqual(ev.outcome["marker_disposition"], "RETAINED")

        with self.subTest("a finalized run is recovered: mode, the outcome's facts in the record, the NXM evidence never opened, the old journal and its closure unchanged"):
            journal, full, out = content(self.run), rst.fingerprint(self.run), self.out_dir()
            self.assertEqual(ap.LaunchRestore.read_marker(self.ded), marker)
            with mock.patch.object(ap.RecoveryGuard, "acquire", REAL_ACQUIRE) if global_mutex_ok() else contextlib.nullcontext(), OpenLog(self.run) as opened, rst.Spy(self.run) as run_spy:
                got = self.recover(out)
            self.assertEqual((got["code"], got["result"], got["exit"], got["mode"]), ("RECOVERED", "RECOVERED", 0, "finalized"), got)
            self.assertEqual(run_spy.writes, [])
            record = self.record(out)
            self.assertEqual(record["run"]["runtime_outcome"], {k: outcome[k] for k in ("pre_restore", "codes", "facts", "marker_disposition", "restore_record_sha256")})
            self.assertEqual((record["run"]["terminal"], record["engine"]["row"], record["marker_after"], record["locks"]["installer_lock"]), ("ROLLBACK_FAILED", "S7", "REMOVED", "absent"))
            self.assertFalse(marker_path.exists())
            self.assertFalse([p for p in opened.paths if "/launch/" in p or p.startswith(".modops-autopilot") and p != ap.RUN_MARKER], "the producer's evidence (nxm_box included) is never opened")
            self.assertEqual(content(self.run), journal)
            self.assertEqual(rst.fingerprint(self.run), full, "not even a timestamp of the old journal moved")
            self.assertTrue((self.run / ap.RunClosure.NAME).exists(), "the closure's files are still there")
            self.assertEqual(rtm.FakeGuard.held, set())
            self.assertFalse(list(self.ded.rglob("crashDumps*")))
            self.assertFalse((self.ded / "logs").exists())


class PostMarkerFailureTests(RecoveryFixture):
    """F-xr-1: a failure that leaves the runtime stage after the pending marker was written and before runtime-outcome.json was bound must leave a run the owner's Restore accepts. A
    RUNTIME_FATAL_CODES Stop of the post-launch guard, or an exception of enter_guard or attach, used to end the stage in a terminal HARD_STOP row with no outcome document: a run that is
    neither interrupted (no active intent) nor finalized (no outcome), refused by `--recover-launch` on every attempt (OUTCOME_MISSING). Each case is one real pipeline through
    DownloadsDriver.stage and ObservedRuntime.under_job, with the fault injected at the seam named; the fatal Stop and the HARD_STOP stay, the stage binds a RETAINED outcome document
    with the launch-plan binding first, and the real `recover_launch` on that run directory reaches the engine and restores the instance."""

    MARKER = "modops/launch-restore-pending.json"

    def producer_that_notes_the_preimage(self, session):
        self.preimage = content(self.ded)  # the instance as the launch begins (the marker is already there)
        return self.clean_producer(session)

    def guard_that_raises(self, code):
        """The post-launch guard raises `code` at every check from the moment it is on: a guard that is the very thing that failed (it would fail every cooperative write too)."""
        state = {"on": False}
        real_enter = ap.OwnedSession.enter_guard

        def enter(owned, *args):
            guard = real_enter(owned, *args)
            state["on"] = True
            return guard

        def verify(guard):
            if state["on"]:
                raise ap.Stop(code)
        for patch in (mock.patch.object(ap.OwnedSession, "enter_guard", enter), mock.patch.object(ap.PostLaunchGuard, "verify", verify)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_fault(self, note=True):
        """The pipeline up to the fault (the pipeline returns its HARD_STOP result), then the journal and the bound outcome document."""
        result = self.pipeline(self.native({"producer": self.producer_that_notes_the_preimage})) if note else self.pipeline()
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], run["terminal"], run["active"]), ("runtime", "HARD_STOP", "HARD_STOP", None), "the HARD_STOP is kept")
        self.assertEqual(rtm.FakeGuard.held, set(), "the run released the recovery guard")
        self.assertTrue((self.ded / "modops" / "launch-restore-pending.json").exists(), "and the marker really is there")
        self.assertEqual(row["evidence"], f"stages/{row['sequence']:05d}-runtime/runtime-outcome.json", "the row binds the outcome document")
        return result, run, row, json.loads(self.read_listed(row["evidence"]))

    def assert_bound_outcome(self, outcome, code, unobserved=False):
        plan_raw, plan = self.prepared_plan()
        self.assertEqual("FACTS_UNOBSERVED" in outcome["reasons"], unobserved, "facts that could not be observed say so")
        if unobserved:
            self.assertEqual(outcome["facts"], dict.fromkeys(("stop_seen", "owner_seen", "deadline_exceeded"), True), "with the conservative value of an uninspectable fact")
        self.assertEqual((outcome["launch_plan_sha256"], outcome["session"], outcome["marker_disposition"], outcome["restore_record_sha256"]),
                         (sha(plan_raw), plan["session"], "RETAINED", None), "the same launch-plan binding finish() writes, and the marker is retained")
        self.assertEqual(outcome["marker_descriptor"], plan["marker_descriptor"])
        self.assertEqual((outcome["pre_restore"]["table"], outcome["pre_restore"]["row"]), ("N", "N4"))
        self.assertEqual(outcome["codes"][0], code, "the fatal code is the first code of the document")
        self.assertIsNone(ap.runtime_outcome_problem(outcome))

    def assert_recovered(self, mode="finalized"):
        """The owner's Restore on this very run directory: through the real binding validator and the real engine to RECOVERED."""
        self.assertEqual(ap.LaunchRestore.binding_problem(self.run, ap.LaunchRestore.read_marker(self.ded), mode=mode, root=self.ded), None)
        before = rst.fingerprint(self.run)
        got = self.recover()
        self.assertEqual((got["code"], got["result"], got["exit"], got["mode"]), ("RECOVERED", "RECOVERED", 0, mode), got)
        record = self.record()
        self.assertEqual((record["engine"]["row"], record["marker_after"], record["locks"]["run_lock"] in ("absent", "present")), ("S7", "REMOVED", True))
        self.assertEqual((record["run"]["runtime_outcome"] or {}).get("marker_disposition"), "RETAINED" if mode == "finalized" else None)
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists())
        lock = "modops/new-installs/" + modops.NI_LOCK  # the instance held the run's installer lock while the launch began; a closure released it, a run whose claim is gone could not
        gone = (self.MARKER, lock) if mode == "finalized" else (self.MARKER,)
        self.assertEqual(content(self.ded), {k: v for k, v in self.preimage.items() if k not in gone},
                         "the instance is what the launch began with, but for the removed marker" + (" and the installer lock the closure released" if mode == "finalized" else ""))
        self.assertEqual(rst.fingerprint(self.run), before, "recovery wrote nothing into the dead run")
        self.assertEqual(rtm.FakeGuard.held, set())

    def test_a_guard_that_raises_marker_invalid_after_the_marker_leaves_a_run_restore_accepts(self):
        self.guard_that_raises("RUNTIME_MARKER_INVALID")
        calls, real = [], ap.Artifacts.failure_writer

        def failure_writer(artifacts, **kwargs):
            calls.append(kwargs)
            return real(artifacts, **kwargs)
        with mock.patch.object(ap.Artifacts, "failure_writer", failure_writer):  # the cooperative writer asks the guard, which is what raised: only the failure writer binds the document
            result, run, row, outcome = self.run_fault()
        self.assertEqual(len(calls), 1, "one failure writer, for the one document")
        self.assertIsNotNone(calls[0].get("reservation"), "and its bytes debit the allowance charged before the launch")
        self.assertEqual(row["code"], "RUNTIME_MARKER_INVALID", "the fatal code is kept")
        self.assertEqual((result["terminal"], result["code"]), ("HARD_STOP", "RUNTIME_MARKER_INVALID"))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_RETAINED"), "and the report says the marker is retained, not unknown")
        self.assert_bound_outcome(outcome, "RUNTIME_MARKER_INVALID")
        self.assert_recovered()

    def test_a_guard_that_raises_ownership_lost_after_the_marker_leaves_a_run_restore_accepts(self):
        self.guard_that_raises("AUTOPILOT_OWNERSHIP_LOST")
        result, run, row, outcome = self.run_fault()
        self.assertEqual(row["code"], "AUTOPILOT_OWNERSHIP_LOST", "the fatal code is kept")
        self.assertEqual((result["terminal"], result["code"]), ("HARD_STOP", "AUTOPILOT_OWNERSHIP_LOST"))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_RETAINED"))
        self.assert_bound_outcome(outcome, "AUTOPILOT_OWNERSHIP_LOST")
        self.assert_recovered()

    def test_an_exception_of_enter_guard_after_the_marker_leaves_a_run_restore_accepts(self):
        def enter(owned, root, marker):
            self.preimage = content(self.ded)  # the marker is written, nothing else of the launch happened
            raise ap.Stop("AUTOPILOT_INTENT_AMBIGUOUS")
        patch = mock.patch.object(ap.OwnedSession, "enter_guard", enter)
        patch.start()
        self.addCleanup(patch.stop)
        result, run, row, outcome = self.run_fault(note=False)
        self.assertEqual(row["code"], "AUTOPILOT_SAFETY_FACT", "the journal's own rule turns AUTOPILOT_INTENT_AMBIGUOUS into a safety fact, as it did before")
        self.assertEqual(len([e for e in self.events if e == "run"]), 0, "the producer never ran")
        self.assert_bound_outcome(outcome, "AUTOPILOT_INTENT_AMBIGUOUS", unobserved=True)  # enter_guard failed, so there is no post-launch guard to ask
        self.assert_recovered()

    def test_an_exception_of_attach_after_the_marker_leaves_a_run_restore_accepts(self):
        def attach(rt, c, writer):
            self.preimage = content(self.ded)
            raise OSError("a bug after the marker")
        patch = mock.patch.object(ap.ObservedRuntime, "attach", attach)
        patch.start()
        self.addCleanup(patch.stop)
        result, run, row, outcome = self.run_fault(note=False)
        self.assertEqual(row["code"], "AUTOPILOT_STAGE_EXCEPTION", "a non-Stop becomes the stage exception perform records, bound to the document")
        self.assertEqual(len([e for e in self.events if e == "run"]), 0, "the producer never ran")
        self.assert_bound_outcome(outcome, "AUTOPILOT_STAGE_EXCEPTION")
        self.assert_recovered()

    def test_a_marker_that_is_still_there_after_the_engine_reported_it_removed_is_recorded_as_retained(self):
        """The disposition is the marker's actual state, never an assumption: with the removal made a no-op the engine reports S7 and the stage knows the restore record, but the
        file is still there, so the guard raises RUNTIME_MARKER_INVALID and the document says RETAINED with no restore digest."""
        patch = mock.patch.object(ap.LaunchRestore, "remove_marker", classmethod(lambda cls, root, marker: None))
        patch.start()
        self.addCleanup(patch.stop)
        result, run, row, outcome = self.run_fault()
        self.assertEqual(row["code"], "RUNTIME_MARKER_INVALID")
        self.assertEqual((outcome["marker_disposition"], outcome["restore_record_sha256"]), ("RETAINED", None))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_RETAINED"))

    def test_a_stage_that_bound_its_own_document_binds_no_second_one(self):
        """An ordinary blocker (here an unknown native outcome, N4) ends in finish(), which binds the document before it raises its Stop: the failure writer is never asked and the
        document is finish()'s own."""
        calls, real = [], ap.Artifacts.failure_writer

        def failure_writer(artifacts, **kwargs):
            calls.append(kwargs)
            return real(artifacts, **kwargs)
        with mock.patch.object(ap.Artifacts, "failure_writer", failure_writer):
            self.pipeline(self.native({"run_raises": True}))
        row = self.journal_doc()["outcomes"][-1]
        outcome = json.loads(self.read_listed(row["evidence"]))
        self.assertEqual((row["stage"], row["code"], row["evidence"].endswith("/runtime-outcome.json")), ("runtime", "RUNTIME_NATIVE_INCOMPLETE", True))
        self.assertEqual(calls, [], "no second document")
        self.assertIn("RUN_PRODUCER:RuntimeError", outcome["reasons"])
        self.assertFalse([r for r in outcome["reasons"] if r.startswith("POST_MARKER")], "and it is not the document of a failure that left the stage")

    def classified_then_finish_fails(self):
        """A pipeline whose runtime stage classifies a final row, and whose finish() then fails before it binds its document (the facts of the post-launch mode cannot be read)."""
        real = ap.PostLaunchGuard.observe

        def observe(guard, *, owners=False):
            if not owners:
                raise RuntimeError("a bug after the classification")
            return real(guard, owners=owners)
        patch = mock.patch.object(ap.PostLaunchGuard, "observe", observe)
        patch.start()
        self.addCleanup(patch.stop)
        return self.run_fault(note=False)

    def test_a_formal_change_classified_before_finish_failed_stays_in_the_document(self):
        """Repair 1 (finding 3): retain() builds the document from the row drive() classified, so a formal fact is never hidden behind a generic N4."""
        patch = mock.patch.object(ap.ObservedRuntime, "formal_after", return_value={"status": "CHANGED"})
        patch.start()
        self.addCleanup(patch.stop)
        result, run, row, outcome = self.classified_then_finish_fails()
        self.assertEqual((outcome["pre_restore"]["table"], outcome["pre_restore"]["row"], outcome["pre_restore"]["code"]), ("R", "R1", "FORMAL_SAVE_CHANGED"), "not N4")
        self.assertEqual(outcome["codes"][0], "FORMAL_SAVE_CHANGED", "the classified code leads")
        self.assertIn("AUTOPILOT_STAGE_EXCEPTION", outcome["codes"], "and the exception that left the stage is named too")
        self.assertIn("POST_MARKER:AUTOPILOT_STAGE_EXCEPTION", outcome["reasons"])
        self.assertTrue(outcome["alarm"], "the safety row's alarm is kept")
        self.assertEqual(outcome["marker_disposition"], "RETAINED")
        self.assertIsNone(ap.runtime_outcome_problem(outcome))
        self.assertEqual(outcome["facts"], dict.fromkeys(("stop_seen", "owner_seen", "deadline_exceeded"), True))
        self.assertIn("FACTS_UNOBSERVED", outcome["reasons"])

    def test_a_crash_row_classified_before_finish_failed_keeps_its_code_paths_and_alarm(self):
        real = ap.PostLaunchGuard.observe

        def observe(guard, *, owners=False):
            if not owners:
                raise RuntimeError("a bug after the classification")
            return real(guard, owners=owners)
        patch = mock.patch.object(ap.PostLaunchGuard, "observe", observe)
        patch.start()
        self.addCleanup(patch.stop)
        self.pipeline(self.native({"producer": self.producer(result={"crash_logs": ["crash-1.log"]})}))
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"]), ("runtime", "HARD_STOP"))
        outcome = json.loads(self.read_listed(row["evidence"]))
        self.assertEqual((outcome["pre_restore"]["table"], outcome["pre_restore"]["row"]), ("F", "F2"), "not N4")
        self.assertEqual((outcome["codes"][0], outcome["alarm"], outcome["alarm_codes"]), ("RUNTIME_CRASH", True, ["RUNTIME_CRASH"]))
        self.assertIn("POST_MARKER:AUTOPILOT_STAGE_EXCEPTION", outcome["reasons"])
        self.assertEqual(outcome["marker_disposition"], "RETAINED")

    def test_a_marker_deleted_during_the_launch_binds_no_document_and_the_state_stays_unknown(self):
        """Repair 1 (finding 2): the marker is gone and no restore is known, so a RETAINED document would send the owner to a Restore that refuses (MARKER_ABSENT). Nothing is bound."""
        marker = self.ded / "modops" / "launch-restore-pending.json"

        def producer(session):
            self.check_binding(session)
            marker.unlink()  # something removes the marker while the launch runs: the guard raises RUNTIME_MARKER_INVALID
            self.touch_instance()
            return self.evidence(session)
        result = self.pipeline(self.native({"producer": producer}))
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"], row["evidence"]), ("runtime", "HARD_STOP", "RUNTIME_MARKER_INVALID", None), "the fatal code, and no document")
        self.assertEqual([f["path"] for f in run["files"] if f["path"].endswith("/runtime-outcome.json")], [])
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_STATE_UNKNOWN"))
        self.assertFalse(marker.exists())

    def test_the_marker_state_retain_acts_on_is_absent_mine_or_nothing(self):
        marker_path = self.ded / "modops" / "launch-restore-pending.json"
        mine = {"run": str(self.run), "snapshot_sha256": "a" * 64, "root_id": ["1", "2"], "launch_plan_sha256": "b" * 64}
        stage = types.SimpleNamespace(p=types.SimpleNamespace(target=self.ded))
        state = lambda: ap.ObservedRuntime.marker_state(stage, types.SimpleNamespace(marker=mine))
        self.assertFalse(marker_path.exists())
        self.assertEqual(state(), "ABSENT")
        ap.LaunchRestore.write_marker(self.ded, mine)
        self.assertEqual(state(), "MINE")
        for name, raw in (("another launch's marker", ap.canonical(dict(mine, launch_plan_sha256="c" * 64))), ("a malformed marker", b"{"), ("an empty file", b""),
                          ("an extra key", ap.canonical(dict(mine, extra=1)))):
            with self.subTest(name):
                marker_path.write_bytes(raw)
                self.assertIsNone(state())
        marker_path.unlink()
        marker_path.mkdir()  # a folder where the file belongs
        self.assertIsNone(state())

    def test_a_failure_writer_that_fails_returns_the_original_exception_and_binds_nothing(self):
        """The fallback of retain(): whatever the failure writer raises, the exception that left the stage is the one that propagates (it is not replaced by the writer's)."""
        self.guard_that_raises("RUNTIME_MARKER_INVALID")

        def failure_writer(artifacts, **kwargs):
            raise OSError("the disk is full")
        with mock.patch.object(ap.Artifacts, "failure_writer", failure_writer):
            self.pipeline(self.native({"producer": self.producer_that_notes_the_preimage}))
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"], row["evidence"]), ("runtime", "HARD_STOP", "RUNTIME_MARKER_INVALID", None), "the original fatal code, no document")

    def test_a_run_claim_that_is_really_gone_keeps_the_active_intent_and_is_recovered_as_an_interrupted_run(self):
        """Nothing is invented when the document cannot be bound: with the run's claim gone the failure writer and the checkpoint refuse alike, so the original Stop propagates and the
        durable journal still holds its active runtime intent, which `--recover-launch` accepts as an interrupted run."""
        state = {"on": False}
        real_enter, real_verify = ap.OwnedSession.enter_guard, ap.RunOwnership.verify

        def enter(owned, *args):
            guard = real_enter(owned, *args)
            state["on"] = True
            return guard

        def verify(lease, *args, **kwargs):
            if state["on"]:
                raise ap.Stop("AUTOPILOT_OWNERSHIP_LOST")
            return real_verify(lease, *args, **kwargs)
        for patch in (mock.patch.object(ap.OwnedSession, "enter_guard", enter), mock.patch.object(ap.RunOwnership, "verify", verify)):
            patch.start()
            self.addCleanup(patch.stop)
        result = self.pipeline(self.native({"producer": self.producer_that_notes_the_preimage}))
        state["on"] = False
        rtm.FakeGuard.held.clear()  # the OS released the holder's guard when its process ended (here: the session closed it, or the test does)
        run = self.journal_doc()
        self.assertEqual((run["terminal"], run["active"]["stage"]), (None, "runtime"), "the durable run is interrupted: its runtime intent is still active")
        self.assertEqual([f["path"] for f in run["files"] if f["path"].endswith("/runtime-outcome.json")], [], "and no outcome document was invented")
        self.assertEqual((result["finalized"], result["terminal"], result["runtime"], result["runtime_reason"]), (False, "HARD_STOP", "RESTORE_PENDING", "MARKER_STATE_UNKNOWN"),
                         "the caller sees a refused run whose marker state is honestly unknown")
        self.assert_recovered("interrupted")


class CliTests(unittest.TestCase):
    """`modops.py autopilot --recover-launch RUN --out DIR`: the options, the dispatch, the exit codes."""

    def cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exit:
            modops.main(["autopilot", *argv])
        return exit.exception.code, out.getvalue(), err.getvalue()

    def test_it_takes_only_out_and_needs_it(self):
        with mock.patch.object(ap, "recover_launch_command", return_value=0) as command:
            self.assertEqual(self.cli("--recover-launch", "RUN", "--out", "OUT")[0], 0)
            command.assert_called_once_with("RUN", "OUT")
            command.reset_mock()
            for extra in (("--run", "r"), ("--downloads", "d"), ("--target-mo2", "t"), ("--trial", "T"), ("--report", "x.json"), ("--session", "s"), ("--json", "j"),
                          ("--observed-launch",), ("--series-spent-network-requests", "1"), ("--series-spent-disk-bytes", "1"), ("--verify-launch-marker", "RUN")):
                code, _, err = self.cli("--recover-launch", "RUN", "--out", "OUT", *extra)
                self.assertEqual(code, 2, extra)
                self.assertIn("--recover-launch takes only --out", err)
            code, _, err = self.cli("--recover-launch", "RUN")
            self.assertEqual(code, 2)
            self.assertIn("--recover-launch requires --out", err)
            command.assert_not_called()

    def test_out_is_valid_only_with_the_recovery_and_the_other_commands_keep_their_messages(self):
        with mock.patch.object(ap, "recover_launch_command", side_effect=AssertionError("not a recovery")), mock.patch.object(ap, "verify_launch_marker_command", side_effect=AssertionError("no")):
            code, _, err = self.cli("--run", "r", "--downloads", "d", "--target-mo2", "t", "--trial", "T", "--out", "o")
            self.assertEqual(code, 2)
            self.assertIn("--out is only valid with --recover-launch", err)
            code, _, err = self.cli("--verify-launch-marker", "RUN", "--session", "s", "--json", "j", "--out", "o")
            self.assertEqual(code, 2)
            self.assertIn("--verify-launch-marker takes only --session and --json", err)
            code, _, err = self.cli("--run", "r", "--downloads", "d", "--target-mo2", "t", "--trial", "T", "--session", "s")
            self.assertEqual(code, 2)
            self.assertIn("only valid with --verify-launch-marker", err)
            code, _, err = self.cli("--run", "r")
            self.assertIn("the following arguments are required: --downloads, --target-mo2, --trial", err)

    def test_the_command_prints_its_result_and_returns_the_exit_of_the_result(self):
        for code, (result, exit_code) in {"RECOVERED": ("RECOVERED", 0), "RECOVERY_GUARD_HELD": ("DEFER", 4), "RUNTIME_RESTORE_UNSCOPED": ("ROLLBACK_FAILED", 5),
                                          "FORMAL_SAVE_CHANGED": ("HARD_STOP", 1)}.items():
            got = dict(ap.recovery_result(code, ["why"]), record=None, next_action=None)
            with self.subTest(code), mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", "X"), mock.patch.object(ap, "recover_launch", return_value=got), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ap.recover_launch_command("RUN", "OUT"), exit_code)
            self.assertEqual(out.getvalue().splitlines(), [f"{result}: {code}; record: not written", "reasons: why"])
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", None), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ap.recover_launch_command("RUN", "OUT"), 2)
        self.assertIn("configured autopilot_mo2_root", err.getvalue())
        with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", "X"), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ap.recover_launch_command("RUN", " "), 2)

    def test_a_formal_fact_is_printed_first_whatever_the_number_of_reasons(self):
        """F-5-1: the line shows at most eight reasons and _recovery_verdict appends FORMAL_AFTER last, so eight engine reasons used to hide the formal fact from stdout. It is printed
        first; the other reasons keep their order; the result and the record keep every reason as before."""
        engine = [f"ENGINE_REASON_{n}" for n in range(9)]
        code, reasons = ap._recovery_verdict({"row": "S5", "code": "RUNTIME_RESTORE_FAILED", "reasons": list(engine)}, {"status": "CHANGED"})
        self.assertEqual((code, reasons), ("RUNTIME_RESTORE_FAILED", engine + ["FORMAL_AFTER:FORMAL_SAVE_CHANGED"]), "the result and the record keep it last, as before")
        for name, given, want in (("nine engine reasons and a formal fact", reasons, ["FORMAL_AFTER:FORMAL_SAVE_CHANGED", *engine[:7]]),
                                  ("the unverified fact", engine + ["FORMAL_AFTER:FORMAL_SAVE_PROTECTION_FAILED"], ["FORMAL_AFTER:FORMAL_SAVE_PROTECTION_FAILED", *engine[:7]]),
                                  ("a formal fact in the middle", engine[:3] + ["FORMAL_AFTER:FORMAL_SAVE_CHANGED"] + engine[3:], ["FORMAL_AFTER:FORMAL_SAVE_CHANGED", *engine[:3], *engine[3:7]]),
                                  ("no formal fact: the first eight, in order", engine, engine[:8]),
                                  ("few reasons: all of them, the fact first", ["A", "B", "FORMAL_AFTER:FORMAL_SAVE_CHANGED"], ["FORMAL_AFTER:FORMAL_SAVE_CHANGED", "A", "B"])):
            got = dict(ap.recovery_result("RUNTIME_RESTORE_FAILED", given), record=None, next_action=None)
            with self.subTest(name):
                with mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", "X"), mock.patch.object(ap, "recover_launch", return_value=got), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(ap.recover_launch_command("RUN", "OUT"), 5)
                self.assertEqual(out.getvalue().splitlines(), ["ROLLBACK_FAILED: RUNTIME_RESTORE_FAILED; record: not written", "reasons: " + "; ".join(want)])
                self.assertEqual(got["reasons"], given, "the result itself is not reordered")

    def test_only_the_owner_started_command_reaches_the_recovery(self):
        import ast
        calls = lambda tree, names: [n for n in ast.walk(tree) if isinstance(n, ast.Call) and (isinstance(n.func, ast.Name) and n.func.id in names or isinstance(n.func, ast.Attribute) and n.func.attr in names)]
        tools = ROOT / "tools"
        tree = ast.parse((tools / "autopilot.py").read_text("utf-8"))
        self.assertEqual(len(calls(tree, {"recover_launch"})), 1, "recover_launch is called by recover_launch_command alone")
        self.assertEqual(calls(tree, {"recover_launch_command"}), [])
        modops_text = (tools / "modops.py").read_text("utf-8")
        self.assertEqual((modops_text.count(".recover_launch_command("), modops_text.count("recover_launch("), modops_text.count("recovery_evidence(")), (1, 0, 0),
                         "and that by the one dispatch branch of cmd_autopilot")
        names = ("recover_launch", "recovery_evidence")
        for path in tools.glob("*.py"):
            if path.name not in ("autopilot.py", "modops.py"):
                self.assertFalse([name for name in names if name in path.read_text("utf-8")], path.name)
        # S5a-5 amends the S5a-3b placeholder (no launcher source named the command): exactly one launcher source names it, the Restore button's argv builder
        named = [p.name for p in LAUNCHER.glob("*") if p.suffix in (".cs", ".ps1") and "recover-launch" in p.read_text("utf-8-sig")]
        self.assertEqual(named, ["ObservedLaunch.cs"], "S5a-5: only the launcher's Restore button source (ObservedLaunch.cs) names recover-launch")
        button = (LAUNCHER / "ObservedLaunch.cs").read_text("utf-8-sig")
        literal = '"autopilot --recover-launch "'
        self.assertEqual(button.count(literal), 1, "S5a-5: the C# literal of the recovery command occurs exactly once (doc comments do not count)")
        self.assertIn('" --out "', [line for line in button.splitlines() if literal in line][0], "S5a-5: and the same line holds the --out argument")


class CodeTableTests(unittest.TestCase):
    def test_the_recovery_codes_are_their_own_closed_table(self):
        self.assertEqual(ap.RECOVERY_CODES, {"RECOVERY_NOT_PENDING": ("HARD_STOP", 1), "RECOVERY_RUN_SHAPE": ("HARD_STOP", 1), "RECOVERY_BINDING_FAILED": ("HARD_STOP", 1),
                                             "RECOVERY_EVIDENCE_INVALID": ("HARD_STOP", 1), "RECOVERY_SCOPE_INVALID": ("HARD_STOP", 1), "RECOVERY_GUARD_HELD": ("DEFER", 4),
                                             "RECOVERY_OWNER_ACTIVE": ("DEFER", 4), "RECOVERY_CENSUS_INCOMPLETE": ("DEFER", 4)})
        self.assertEqual(ap.RECOVERY_REUSED, {"RUNTIME_MARKER_INVALID": ("HARD_STOP", 1), "RUNTIME_RECOVERY_GUARD_UNAVAILABLE": ("HARD_STOP", 1),
                                              "RUNTIME_RESTORE_BLOCKED": ("HARD_STOP", 1), "RUNTIME_RESTORE_DEFERRED": ("DEFER", 4), "RUNTIME_RESTORE_FAILED": ("ROLLBACK_FAILED", 5),
                                              "RUNTIME_RESTORE_UNSCOPED": ("ROLLBACK_FAILED", 5), "FORMAL_SAVE_CHANGED": ("HARD_STOP", 1), "FORMAL_SAVE_PROTECTION_FAILED": ("HARD_STOP", 1)})
        joined = set(ap.SUMMARY_CODES) | set(ap.RUNTIME_CODES) | set(ap.INTERNAL_CODES.values())
        self.assertFalse(set(ap.RECOVERY_CODES) & joined, "a recovery writes no run summary: its codes join no summary table (and not the launcher's mirror)")
        self.assertTrue(all(c.startswith("RECOVERY_") for c in ap.RECOVERY_CODES))
        self.assertLessEqual(set(ap.RECOVERY_REUSED), set(ap.RUNTIME_CODES) | set(ap.SAFETY_FACTS))
        launcher = (LAUNCHER / "AutopilotRun.cs").read_text("utf-8-sig")
        self.assertFalse([c for c in ap.RECOVERY_CODES if '"' + c + '"' in launcher])
        for code, (result, exit_code) in {**ap.RECOVERY_CODES, **ap.RECOVERY_REUSED}.items():
            got = ap.recovery_result(code, [])
            self.assertEqual((got["result"], got["exit"], got["code"]), (result, exit_code, code))
            self.assertEqual(ap.TERMINAL_EXITS[result], exit_code, "the exit of a result is the pipeline's exit of the same terminal")
        self.assertEqual(ap.recovery_result("RECOVERED", [])["exit"], 0)
        with self.assertRaises(ap.Stop):
            ap.recovery_result("RUNTIME_CRASH", [])
        self.assertEqual(ap.recovery_result("RECOVERED", ["x" * 5000] * 100)["reasons"], ["x" * 1024] * 64)

    def test_the_fixed_texts_and_names(self):
        self.assertEqual(ap.RECOVERY_RECORD_NAME, "recovery-record.json")
        self.assertEqual(ap.RECOVERY_PUBLISH_NAMES, {"restore-record.json", "launch-restore-result.json"})
        self.assertEqual(ap.RECOVERY_SCHEMA, "modops.autopilot-launch-recovery.v1")
        self.assertEqual(ap.RECOVERY_NEXT_ACTION, "The dedicated MO2 instance is restored and its pending marker is removed. The interrupted run stays final. Recovery never clears a lock: "
                         "if modops/new-installs/.install-new-modlist.lock still exists, clear it yourself only after confirming that no autopilot or installer is running. "
                         "A new run needs a new run directory and a new trial label.")
        self.assertEqual(ap.RECOVERY_FORMAL_ACTION, "The dedicated MO2 instance is restored and its pending marker is removed, but the formal saves changed or could not be verified afterwards. "
                         "Start no new run and change nothing in MO2 or the game until the owner has checked the formal saves.")

    def test_the_sentence_after_a_recovery_follows_the_final_code_not_the_engine_row(self):
        action = ap._recovery_next_action
        s7, s5, s3 = {"row": "S7"}, {"row": "S5"}, {"row": "S3"}
        self.assertEqual(action("RECOVERED", s7), ap.RECOVERY_NEXT_ACTION)
        for fact in ("FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED"):
            self.assertEqual(action(fact, s7), ap.RECOVERY_FORMAL_ACTION, "restored, then a formal fact: no new run, nothing changed until the owner has checked")
            self.assertIsNone(action(fact, None), "a formal fact before the engine: nothing was restored")
            self.assertIsNone(action(fact, {"row": "S2"}), "a formal fact the engine itself found: nothing was restored")
            self.assertIsNone(action(fact, s5), "a failed restore is not a restored instance")
        for code, engine in (("RUNTIME_RESTORE_FAILED", s5), ("RUNTIME_RESTORE_UNSCOPED", {"row": "S6"}), ("RECOVERY_OWNER_ACTIVE", s3), ("RUNTIME_RESTORE_BLOCKED", s3),
                             ("RECOVERY_NOT_PENDING", None), ("RECOVERY_BINDING_FAILED", None), ("RECOVERY_GUARD_HELD", None), ("RECOVERY_EVIDENCE_INVALID", s7)):
            self.assertIsNone(action(code, engine), (code, engine))
        self.assertNotEqual(ap.RECOVERY_NEXT_ACTION, ap.RECOVERY_FORMAL_ACTION)

    def test_the_verdict_of_the_engine_row_and_of_the_formal_saves_after_it(self):
        verdict = ap._recovery_verdict
        done = lambda row, code=None, reasons=(): {"row": row, "code": code, "reasons": list(reasons)}
        passed = {"status": "PASS"}
        self.assertEqual(verdict(done("S7"), passed), ("RECOVERED", []))
        self.assertEqual(verdict(done("S7"), {"status": "CHANGED"}), ("FORMAL_SAVE_CHANGED", ["FORMAL_AFTER:FORMAL_SAVE_CHANGED"]))
        self.assertEqual(verdict(done("S7"), {"status": "UNVERIFIED"}), ("FORMAL_SAVE_PROTECTION_FAILED", ["FORMAL_AFTER:FORMAL_SAVE_PROTECTION_FAILED"]))
        self.assertEqual(verdict(done("S7"), {"status": "NOT_CONFIGURED"})[0], "FORMAL_SAVE_PROTECTION_FAILED")
        self.assertEqual(verdict(done("S5", "RUNTIME_RESTORE_FAILED", ["x"]), {"status": "CHANGED"}), ("RUNTIME_RESTORE_FAILED", ["x", "FORMAL_AFTER:FORMAL_SAVE_CHANGED"]),
                         "a failed restore stays ROLLBACK_FAILED; the formal change is added")
        self.assertEqual(verdict(done("S6", "RUNTIME_RESTORE_UNSCOPED"), passed)[0], "RUNTIME_RESTORE_UNSCOPED")
        self.assertEqual(verdict(done("S3", "RUNTIME_RESTORE_BLOCKED", ["RECOVERY_CENSUS_BUSY"]), passed)[0], "RECOVERY_OWNER_ACTIVE")
        self.assertEqual(verdict(done("S3", "RUNTIME_RESTORE_BLOCKED", ["RECOVERY_CENSUS_INCOMPLETE"]), passed)[0], "RECOVERY_CENSUS_INCOMPLETE")
        self.assertEqual(verdict(done("S3", "RUNTIME_RESTORE_BLOCKED", ["MARKER"]), passed)[0], "RUNTIME_RESTORE_BLOCKED")
        self.assertEqual(verdict(done("S3", "RUNTIME_RESTORE_BLOCKED", ["CENSUS_INCOMPLETE"]), passed)[0], "RUNTIME_RESTORE_BLOCKED")
        self.assertEqual(verdict(done("S4", "RUNTIME_RESTORE_DEFERRED"), passed)[0], "RUNTIME_RESTORE_DEFERRED")
        deferred = ap.recovery_result("RUNTIME_RESTORE_DEFERRED", [])   # review S0-3 H1: activity at the rollback entry is a DEFER with exit 4 for the owner-started recovery as well
        self.assertEqual((deferred["result"], deferred["exit"], deferred["code"]), ("DEFER", 4, "RUNTIME_RESTORE_DEFERRED"))
        self.assertEqual(verdict(done("S2", "FORMAL_SAVE_CHANGED"), passed)[0], "FORMAL_SAVE_CHANGED")
        self.assertEqual(verdict(done("S2", "SURPRISE"), passed)[0], "RUNTIME_RESTORE_BLOCKED", "an unlisted code is never passed on")
        # a formal change (or an unverifiable formal state) after the engine outranks every result but a failed restore: never DEFER, never RECOVERED
        for status, fact in (("CHANGED", "FORMAL_SAVE_CHANGED"), ("UNVERIFIED", "FORMAL_SAVE_PROTECTION_FAILED")):
            after = {"status": status}
            for row, code, reasons in (("S3", "RUNTIME_RESTORE_BLOCKED", ["RECOVERY_CENSUS_BUSY"]), ("S3", "RUNTIME_RESTORE_BLOCKED", ["RECOVERY_CENSUS_INCOMPLETE"]),
                                       ("S3", "RUNTIME_RESTORE_BLOCKED", ["MARKER"]), ("S4", "RUNTIME_RESTORE_DEFERRED", []), ("S2", "FORMAL_SAVE_CHANGED", []), ("S7", None, [])):
                got = verdict(done(row, code, reasons), after)
                self.assertEqual(got, (fact, [*reasons, "FORMAL_AFTER:" + fact]), (status, row, reasons))
                self.assertEqual((ap.recovery_result(*got)["result"], ap.recovery_result(*got)["exit"]), ("HARD_STOP", 1))
            for row, code in (("S5", "RUNTIME_RESTORE_FAILED"), ("S6", "RUNTIME_RESTORE_UNSCOPED")):
                got = verdict(done(row, code, ["x"]), after)
                self.assertEqual(got, (code, ["x", "FORMAL_AFTER:" + fact]), (status, row))
                self.assertEqual(ap.recovery_result(*got)["exit"], 5)


class PureTests(unittest.TestCase):
    """recovery_mode, recovery_rows_problem and recovery_scope on synthetic documents."""

    def test_the_mode_of_a_run_document(self):
        run = lambda **kw: dict({"schema": ap.RUN_SCHEMA_V3, "active": {"stage": "runtime"}, "terminal": None}, **kw)
        self.assertEqual(ap.recovery_mode(run()), "interrupted")
        self.assertEqual(ap.recovery_mode(run(active=None, terminal="HARD_STOP")), "finalized")
        for bad in (run(active=None), run(terminal="HARD_STOP"), run(schema=ap.RUN_SCHEMA), run(schema="modops.autopilot-run.v2")):
            with self.assertRaises(ap.RecoveryRefusal) as caught:
                ap.recovery_mode(bad)
            self.assertEqual(caught.exception.code, "RECOVERY_RUN_SHAPE")

    def test_the_rows_artifact_must_be_the_preimage_observation(self):
        rows = [[".", "dir", 1, 2, 3, 4, 5], ["a.ini", "file", 1, 3, 10, 7, 1], ["mods", "dir", 1, 4]]
        obs = {"sha256": ap._rows_digest(rows), "entries": 3, "bytes": 10}
        manifest = {"observation": obs}
        self.assertIsNone(ap.recovery_rows_problem(rows, manifest))
        for name, bad, want in (("empty", [], "ROWS_SHAPE"), ("not a list", {}, "ROWS_SHAPE"), ("row not a list", rows + [("x", "file")], "ROWS_SHAPE"),
                                ("kind", rows + [["b", "link", 1, 2]], "ROWS_SHAPE"), ("file length", rows + [["b", "file", 1, 2]], "ROWS_SHAPE"),
                                ("bool", rows + [["b", "dir", 1, True]], "ROWS_SHAPE"), ("text int", rows + [["b", "dir", 1, "2"]], "ROWS_SHAPE"),
                                ("empty name", rows + [["", "dir", 1, 2]], "ROWS_SHAPE"), ("duplicate", rows + [["A.INI", "dir", 1, 2]], "ROWS_DUPLICATE"),
                                ("digest", rows + [["c", "dir", 1, 2]], "ROWS_OBSERVATION")):
            self.assertEqual(ap.recovery_rows_problem(bad, manifest), want, name)
        for key, value in (("sha256", "0" * 64), ("entries", 4), ("bytes", 11)):
            self.assertEqual(ap.recovery_rows_problem(rows, {"observation": dict(obs, **{key: value})}), "ROWS_OBSERVATION", key)

    def test_the_checks_the_engine_runs_under_and_the_census_it_asks(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw).resolve()
            ap.recovery_check(tmp, modops.dedicated_root_id(tmp))()
            with self.assertRaises(ap.Stop) as caught:
                ap.recovery_check(tmp, ["1", "2"])()
            self.assertEqual(caught.exception.code, "RECOVERY_ROOT_CHANGED")
        ap.recovery_deadline(60)()
        with self.assertRaises(ap.Stop) as caught:
            ap.recovery_deadline(-1)()
        self.assertEqual(caught.exception.code, "FORMAL_SAVE_PROTECTION_FAILED")
        for census, code in (({"complete": False, "matches": []}, "RECOVERY_CENSUS_INCOMPLETE"), ({"matches": []}, "RECOVERY_CENSUS_INCOMPLETE"), (None, "RECOVERY_CENSUS_INCOMPLETE"),
                             ({"complete": True, "matches": [{"name": "x.exe", "pid": 1}]}, "RECOVERY_CENSUS_BUSY")):
            with mock.patch.object(ap, "guarded_census", return_value=census), self.assertRaises(ap.Stop) as caught:
                ap.recovery_census()
            self.assertEqual(caught.exception.code, code, census)
        empty = {"complete": True, "matches": [], "paths": {}}
        with mock.patch.object(ap, "guarded_census", return_value=empty):
            self.assertEqual(ap.recovery_census(), empty)

    @staticmethod
    def inputs(tmp, *, downloads=None, mo2=(), mods=("Mod 1 -nm-0123456789ab",), containers=("modops/new-installs",)):
        target = tmp / "MO2-Autopilot"
        iid, profile = "0123456789ab", "Trial -nm-0123456789ab"
        preflight = {"inputs": {"target": str(target), "downloads": str(downloads or tmp / "downloads")},
                     "protected": [["the target MO2 instance", str(target)], *[["MO2 downloads", str(p)] for p in mo2]]}
        scope_doc = {"schema": ap.RECOVERY_TARGET_SCOPE_SCHEMA, "ownership": "o", "preflight": "p",
                     "trial": {"install_id": iid, "root": str(target / "modops" / "new-installs" / iid), "plan_sha256": "a" * 64, "folders": {"nexus.1.1": mods[0]},
                               "profile": profile, "allowed": {"mods": list(mods), "profiles": [profile]}}}
        manifest = {"trial": {"profile": [], "trees": {f"modops/new-installs/{iid}": {}, f"mods/{mods[0]}": {}}}}
        return preflight, {"target_containers": {c: [1, 2] for c in containers}}, scope_doc, {"iid": iid, "profile": profile}, manifest, target

    def test_the_scope_is_the_scope_of_the_live_lease(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw).resolve()
            *args, target = self.inputs(tmp)
            self.assertEqual(ap.recovery_scope(*args), {"trees": ["modops/new-installs/0123456789ab", "mods/Mod 1 -nm-0123456789ab", "profiles/Trial -nm-0123456789ab"],
                                                        "containers": ["modops/new-installs"], "files": ["modops/new-installs/" + modops.NI_LOCK],
                                                        "mutable": [".", "modops", "modops/new-installs", "mods", "profiles"]})
            scope = ap.recovery_scope(*self.inputs(tmp, downloads=target / "dl" / "sub", mo2=[target / "mo2dl"])[:5])
            self.assertIn("dl/sub", scope["trees"])
            self.assertIn("mo2dl", scope["trees"])
            self.assertIn("dl", scope["mutable"], "the folder above a downloads tree may change its stamps")
            outside = tmp / "elsewhere"
            scope = ap.recovery_scope(*self.inputs(tmp, downloads=outside, mo2=[outside / "x"])[:5])
            self.assertNotIn("elsewhere", " ".join(scope["trees"] + scope["mutable"]))
            both = ap.recovery_scope(*self.inputs(tmp, containers=("modops", "modops/new-installs"))[:5])
            self.assertEqual(both["containers"], ["modops", "modops/new-installs"])

    def test_a_scope_that_contradicts_its_evidence_is_refused(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw).resolve()

            def refused(name, code, **edits):
                preflight, ownership, scope_doc, prepared, manifest, _ = self.inputs(tmp)
                parts = dict(preflight=preflight, ownership=ownership, scope=scope_doc, prepared=prepared, manifest=manifest)
                for key, edit in edits.items():
                    edit(parts[key])
                with self.assertRaises(ValueError, msg=name) as caught:
                    ap.recovery_scope(preflight, ownership, scope_doc, prepared, manifest)
                self.assertEqual(caught.exception.code, code, name)  # a fixed reason of the check, never exception text
            refused("extra key", "AUTOMATED_INPUT_INVALID", scope=lambda d: d.update(extra=1))
            refused("schema", "TARGET_SCOPE_IDENTITY", scope=lambda d: d.update(schema="x"))
            refused("profile", "TARGET_SCOPE_IDENTITY", scope=lambda d: d["trial"].update(profile="Other"))
            refused("profiles list", "TARGET_SCOPE_IDENTITY", scope=lambda d: d["trial"]["allowed"].update(profiles=["Trial -nm-0123456789ab", "Other"]))
            refused("install id", "TARGET_SCOPE_IDENTITY", prepared=lambda d: d.update(iid="f" * 12))
            refused("root", "TARGET_SCOPE_IDENTITY", scope=lambda d: d["trial"].update(root=DRIVE + "/elsewhere"))
            refused("mod outside its install", "TARGET_SCOPE_MOD", scope=lambda d: d["trial"]["allowed"]["mods"].append("Mod 2 -nm-fffffffffff0"))
            refused("mod with a separator", "TARGET_SCOPE_NAME", scope=lambda d: d["trial"]["allowed"]["mods"].append("a/b -nm-0123456789ab"))
            refused("too many mods", "TARGET_SCOPE_IDENTITY", scope=lambda d: d["trial"]["allowed"].update(mods=["m%d -nm-0123456789ab" % i for i in range(4097)]))
            refused("a manifest tree the scope does not name", "MANIFEST_TRIAL_TREES", manifest=lambda d: d["trial"]["trees"].update({"mods/Stranger": {}}))
            refused("a manifest without trial trees", "MANIFEST_TRIAL_TREES", manifest=lambda d: d.update(trial=None))
            refused("a foreign container", "CONTAINERS", ownership=lambda d: d["target_containers"].update({"mods": [1, 2]}))
            refused("two MO2 downloads rows", "MO2_DOWNLOADS", preflight=lambda d: d["protected"].extend([["MO2 downloads", DRIVE + "/a"], ["MO2 downloads", DRIVE + "/b"]]))


if __name__ == "__main__":
    unittest.main()
