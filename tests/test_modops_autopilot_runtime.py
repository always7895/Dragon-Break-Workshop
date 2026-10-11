"""S5a-4b: the runtime stages of an observed launch (Tables DG, N, R, S and F wired, post-launch guard mode, runtime-outcome.json). Synthetic folders only.

Nothing here starts MO2, the game or Steam, enables a code path, writes consent or a real marker, or reads a real instance, formal save, baseline, registry key or
%APPDATA%/%LOCALAPPDATA% toolkit folder. The launch is a fake native session (the seam of DownloadsDriver) that writes the evidence an automated producer would leave;
the real native session is trapped in every fixture. A full pipeline costs several seconds, so a few runs carry many probes: a probe calls one method of the runtime stage
(prepare, launch, classify, drive, settle, finish) from inside the real stage wrapper, with the unmarked instance untouched, and records the row it raises or returns.
"""
import ast
import base64
import contextlib
import copy
import hashlib
import inspect
import itertools
import json
import os
import re
import shutil
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot as apt
import test_modops_dedicated as ded
import test_modops_autonomy_pipeline as pipe
from test_modops_autopilot_restore import Spy

ROOT = Path(__file__).resolve().parents[1]
ap = apt.ap
DRIVE = "C" + ":"
LISTS = ("modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt")
SKSE_OK = "SKSE64 runtime: initialize (version = 2.3.1 01070680)\nplugin A.dll (00000001 A 00000001) loaded correctly (handle 1)\n"
PARENT = {"pid": 100, "image": DRIVE + "\\Tools\\Skyrim\\skse64_loader.exe"}
PATTERN = re.compile(r"^using instance (?P<root>.+)$")
DROP = object()
NOT_STARTED = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "keep_running": False, "dialogs": [],
               "screenshots": [], "auto_frames_requested": False, "formal_saves_before": {"pass": True, "count": 0}, "owner_idle_s": 3.5, "finished": "2026-10-10T00:00:01Z"}
TIMED_OUT = {"reason": "DEADLINE_EXCEEDED", "timed_out": True, "root_exited": False, "root_exited_naturally": False, "root_exit_code": None, "root_exit_code_signed": None,
             "natural": {"observed": False, "state": "NOT_OBSERVED", "active_processes": None, "total_processes": None, "job_empty": False},
             "forced_termination": {"called": True, "reason": "DEADLINE_EXCEEDED", "method": "TerminateJobObject", "api_ok": True, "win32_error": None,
                                    "accounting_after": "EMPTY", "job_empty_after": True, "waited_ms": 3}}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compact(value) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


class Trap:
    """The real NativeSession is never used by a fixture: constructing it fails the test."""
    def __init__(self, *args, **kwargs):
        raise AssertionError("the real NativeSession must not be constructed by this test")


class FakeGuard:
    held, log = set(), []

    def __init__(self, name):
        self.name = name

    def release(self):
        FakeGuard.held.discard(self.name)
        FakeGuard.log.append(("release", self.name))


class FakeSession:
    """The native session seam: acquire, pin_inputs, run_producer, recheck_pins and close, with the record shapes of the real one."""

    def __init__(self, fixture, behaviour, session_id):
        self.f, self.b, self.session_id = fixture, behaviour, session_id
        self.acquire_record, self.close_record, self.reread_bytes = None, None, 0

    def acquire(self):
        self.f.events.append("acquire")
        if self.b.get("job_exists"):
            raise self.f.real.TrialQaNativeError("JOB_EXISTS", "the orchestration job already exists; refused, not adopted")
        if self.b.get("acquire_error"):
            raise self.f.real.TrialQaNativeError(self.b["acquire_error"], "the named job could not be created")
        self.acquire_record = {"job_name": self.f.real.JOB_NAME, "created_new": True, "kill_on_close": True, "breakaway": False}

    def pin_inputs(self, entries, **limits):
        self.f.events.append("pin")
        self.f.pins, self.f.pin_limits = [dict(e) for e in entries], dict(limits)
        if self.b.get("pin_error"):
            raise self.f.real.TrialQaNativeError(self.b["pin_error"], "a pinned file differs from its captured bytes")
        return [dict(e, reread_bytes=e["size"]) for e in entries]

    def run_producer(self, argv, cwd, *, environment_overrides=None, timeout_seconds, stdout_limit, stderr_limit, settle_seconds):
        self.f.events.append("run")
        self.f.argv, self.f.cwd, self.f.env = list(argv), cwd, dict(environment_overrides or {})
        self.f.run_limits = dict(timeout_seconds=timeout_seconds, stdout_limit=stdout_limit, stderr_limit=stderr_limit, settle_seconds=settle_seconds)
        if self.b.get("run_error"):
            raise self.f.real.TrialQaNativeError(self.b["run_error"], "the producer could not be started")
        if self.b.get("run_raises"):
            raise RuntimeError("a bug in the native layer")
        stdout, edits = self.b["producer"](self)
        return self.f.native_outcome(self, argv, cwd, environment_overrides, stdout, **{**edits, **self.b.get("outcome", {})})

    def recheck_pins(self, *, reread=False, deadline_seconds=60):
        self.f.events.append("recheck")
        if self.b.get("recheck_raises"):
            raise RuntimeError("pin recheck failed")
        return {"checked": len(self.f.pins), "mismatches": ["formal_baseline: file identity changed"] if self.b.get("pins_changed") else [], "reread_bytes_added": 0}

    def close(self):
        if self.close_record is None:
            self.f.events.append("close")
            if self.b.get("close_raises"):
                self.close_record = {"job_acquired": True}
                raise RuntimeError("the close failed")
            self.close_record = {"job_acquired": True, "accounting_before": "EMPTY", "forced": None, "cleanup_proven": True, "pins_closed": 3, "close_errors": [],
                                 "job_handle_closed": True, **self.b.get("close", {})}
            if self.b.get("after_close"):
                self.b["after_close"](self)
        return self.close_record


class RuntimeFixture(ded.ObservedFixture):
    """The dedicated instance of ObservedFixture with the pipeline around it (one mod in the downloads, the seeded INI of the game) and every outside seam of the
    runtime stages replaced: the native session, the recovery guard, the process census, the session lock, the registry and the instance-log pattern."""

    def setUp(self):
        super().setUp()
        (self.game_root / "Skyrim_Default.ini").write_bytes(apt.S34N_INI)
        self.real = modops.toolkit_sibling("trial_qa_native")
        self.real_session_class = self.real.NativeSession  # kept for tests/test_modops_native_session.py; it is trapped below
        self.events, self.pins, self.matches, self.locked, self.registry, self.job_held, self.census_complete = [], [], [], False, {}, False, True
        self.behaviour, self.binding_checks = {}, []
        FakeGuard.held, FakeGuard.log = set(), []
        for patch in (mock.patch.object(pipe.autonomy, "load_consent", return_value={"consent_sha256": "c" * 64}),
                      mock.patch.object(self.real, "NativeSession", Trap),
                      mock.patch.object(ap, "guarded_census", side_effect=lambda **kw: {"complete": self.census_complete, "matches": list(self.matches), "paths": {}}),
                      mock.patch.object(ap, "owner_processes", return_value=[]),  # the host's tasklist is never read; a test that needs an owner patches it itself
                      mock.patch.object(ap, "session_locked", side_effect=lambda *a, **k: self.locked),
                      mock.patch.object(ap, "outside_registry", side_effect=lambda check=None: copy.deepcopy(self.registry)),
                      mock.patch.object(ap, "INSTANCE_LOG_PATTERN", PATTERN),
                      mock.patch.object(ap.RecoveryGuard, "acquire", staticmethod(self.acquire_guard))):
            patch.start()
            self.addCleanup(patch.stop)

    def acquire_guard(self, root_id):
        name = "guard-" + "-".join(root_id)
        if name in FakeGuard.held or self.job_held:
            return None
        FakeGuard.held.add(name)
        FakeGuard.log.append(("acquire", name))
        return FakeGuard(name)

    # ------------------------------------------------------------------------------------------------------------ the fake native module
    def native(self, behaviour=None, **more):
        """A module-like object whose NativeSession is the fake. The `behaviour` dict (kept by reference, so a test can change it) has the keys: producer (default: a
        clean launch), job_exists, acquire_error, pin_error, run_error, run_raises, recheck_raises, pins_changed, close, close_raises, after_close and outcome (edits
        of the native outcome)."""
        behaviour = {} if behaviour is None else behaviour
        behaviour.update(more)
        behaviour.setdefault("producer", self.clean_producer)
        real = self.real
        return types.SimpleNamespace(NativeSession=lambda session_id: FakeSession(self, behaviour, session_id), TrialQaNativeError=real.TrialQaNativeError,
                                     contract_environment=real.contract_environment, decode_text=real.decode_text, progression_blockers=real.progression_blockers,
                                     HARD_PIN_FILE_LIMIT=real.HARD_PIN_FILE_LIMIT, HARD_PIN_TOTAL_LIMIT=real.HARD_PIN_TOTAL_LIMIT, JOB_NAME=real.JOB_NAME)

    def native_outcome(self, session, argv, cwd, env, stdout, *, exit_code=1, **edits):
        real = self.real
        data = stdout.encode("utf-8")
        out = {"schema": real.SCHEMA, "contract": {"job_name": real.JOB_NAME, "version": "1", "session_id": session.session_id,
                                                   "environment": real.contract_environment(session.session_id)},
               "argv": list(argv), "working_directory": cwd, "environment_overrides": dict(env or {}), "limits": dict(ap.RUNTIME_LIMITS), "reason": "COMPLETED",
               "started": True, "assigned": True, "resumed": True, "interrupted": False, "timed_out": False, "root_pid": 4241, "root_creation_filetime": 9,
               "root_exited": True, "root_exited_naturally": True, "root_exit_code": exit_code, "root_exit_code_signed": exit_code, "read_errors": [],
               "natural": {"observed": True, "state": "EMPTY", "active_processes": 0, "total_processes": 3, "job_empty": True},
               "forced_termination": {"called": False, "reason": None, "method": None, "api_ok": None, "win32_error": None, "accounting_after": "NOT_OBSERVED",
                                      "job_empty_after": False, "waited_ms": 0},
               "cleanup_unproven": False, "errors": [], "elapsed_ms": 5, "accepted": False, "runtime_ready": False, "qualified": False, "authorizes_cleanup": False,
               "stdout_b64": base64.b64encode(data).decode("ascii"), "stdout_bytes": len(data), "stdout_sha256": sha(data), "stdout_complete": True,
               "stdout_truncated": False, "stderr_b64": "", "stderr_bytes": 0, "stderr_sha256": sha(b""), "stderr_complete": True, "stderr_truncated": False}
        out.update(edits)
        blockers = real.progression_blockers(out)
        out["progression"] = {"allowed": not blockers, "blockers": blockers}
        return out

    # ------------------------------------------------------------------------------------------------------------ what the fake producer leaves
    @staticmethod
    def parse_argv(argv):
        return {a[1:]: argv[i + 1] for i, a in enumerate(argv[:-1]) if a.startswith("-") and not argv[i + 1].startswith("-")}

    def touch_instance(self, log=True):
        """What a launch does to the dedicated instance: MO2 rewrites its ini by rename, writes logs and the overwrite folder."""
        ini, new = self.ded / "ModOrganizer.ini", self.ded / "ModOrganizer.ini.new"
        new.write_bytes(ini.read_bytes() + b"\n[Launched]\nvalue=1\n")
        os.replace(new, ini)
        (self.ded / "logs").mkdir(exist_ok=True)
        if log:
            (self.ded / "logs" / "mo_interface.log").write_bytes(f"using instance {self.ded}\n".encode("utf-8"))
        (self.ded / "overwrite").mkdir(exist_ok=True)
        (self.ded / "overwrite" / ".lock").write_bytes(b"")

    def audit_report(self):
        return json.loads(sorted(self.run.glob("stages/*-audit/report.json"))[0].read_bytes())

    def evidence(self, session, **opts):
        """The output folder of an automated launch and the digest line (with the exit code): everything tf_assess_automated reads, for a clean launch unless edited.
        opts: variant ('started', 'early-owner', 'precheck-failure', 'prestart'), reason and binding_reason (prestart), result (edits of result.json; DROP deletes a key),
        orig_extra, verdict ('real', 'absent', 'pending'), log, files, omit, manifest_edit, exit_code."""
        flags = self.parse_argv(session.f.argv)
        out, written, sid = Path(flags["OutDir"]), {}, session.session_id
        out.mkdir(parents=True)
        edits = opts.get("result") or {}

        def put(name, data):
            written[name] = data if isinstance(data, bytes) else compact(data)
            (out / name).write_bytes(written[name])

        def edit(doc):
            for key, value in edits.items():
                doc.pop(key, None) if value is DROP else doc.__setitem__(key, value)
            return doc
        name, variant = flags["ProfileName"], opts.get("variant", "started")
        owner = dict(NOT_STARTED, profile=name, started="2026-10-10T00:00:00Z", not_started="OWNER_ACTIVE")
        if variant == "early-owner":
            put("result.json", edit(owner))
            return self.finish_evidence(out, written, sid, opts.get("exit_code", 4), opts.get("manifest_edit"))
        if variant == "precheck-failure":
            put("result.json", edit(dict(owner, not_started="FORMAL_PRECHECK_FAILED", formal_saves_before={"pass": False, "count": 0})))
            return self.finish_evidence(out, written, sid, opts.get("exit_code", 1), opts.get("manifest_edit"))
        inputs_path, receipt_path, baseline = Path(flags["TrialAutomatedInputs"]), Path(flags["TrialReceipt"]), Path(flags["FormalSavesBaseline"])
        inputs_raw, receipt_raw = inputs_path.read_bytes(), receipt_path.read_bytes()
        inputs, receipt = json.loads(inputs_raw), json.loads(receipt_raw)
        report = self.audit_report()
        put("trial-preaudit.json", report)
        modops_py = str(ROOT / "tools" / "modops.py")
        argv = ["-B", modops_py, "--mo2", str(self.ded), "--report", str(out / "trial-preaudit.json"), "audit-new-trial"]
        for flag, value in (("--plan", inputs["plan"]["path"]), ("--candidates", inputs["candidates"]["path"]), ("--request", inputs["request"]["path"]),
                            ("--facts", inputs["facts"]["path"]), ("--sources", inputs["sources"]["dir"]), ("--target-mo2", str(self.ded)), ("--receipt", str(receipt_path))):
            argv += [flag, value]
        argv += ["--record-overrides", "--container-layer"]
        native = lambda argv, timeout, code: {"executable": "python", "argv": argv, "timeout_seconds": timeout, "native_result": {
            "Reason": "NONZERO_EXIT" if code else "PASS", "ExitCode": code, "RootProcessExited": True, "ProcessTreeClean": True}}
        put("trial-preaudit.native.json", native(argv, 600, 3 if inputs["audit"]["verdict"] == "LAUNCHABLE_INCOMPLETE" else 0))
        toolkit = {rel: {"path": str(ROOT / rel), "bytes": (ROOT / rel).stat().st_size, "sha256": sha((ROOT / rel).read_bytes())}
                   for rel in ("tools/modops.py", "scripts/runtime/qa_pilot.py")}
        binding = {"schema": modops.QA_BINDING_V2_SCHEMA, "mo2_root": str(self.ded),
                   "receipt": {"path": str(receipt_path), "bytes": len(receipt_raw), "sha256": sha(receipt_raw), "install_id": receipt["install_id"]},
                   "profile": {"name": name, "dir_id": receipt["profile"]["dir_id"]}, "admission": None,
                   "audit_report": {"path": str(out / "trial-preaudit.json"), "bytes": len(written["trial-preaudit.json"]), "sha256": sha(written["trial-preaudit.json"])},
                   "native_record": {"path": str(out / "trial-preaudit.native.json"), "sha256": sha(written["trial-preaudit.native.json"])},
                   "formal_baseline": {"path": str(baseline), "bytes": baseline.stat().st_size, "sha256": sha(baseline.read_bytes())}, "scenarios": [],
                   "toolkit": toolkit, "profile_lists_match_audit": True, "runtime_ready": False, "accepted": False, "authorizes_write": False,
                   "note": "unsigned local evidence", "automated_inputs": {"path": str(inputs_path), "sha256": sha(inputs_raw)},
                   "preaudit": {"verdict": inputs["audit"]["verdict"], "blocking_codes": []}, "exempt": inputs["exempt"], "rule_sha256": inputs["rule_sha256"],
                   "dedicated": {**inputs["dedicated"], "portable_sha256": inputs["portable_sha256"], "mo2_ini": inputs["mo2_ini"], "mo2_exe_sha256": inputs["mo2_exe_sha256"]}}
        lists = {k: v for k, v in report["audit"]["profile"]["sha256"].items() if k in LISTS}
        if variant == "prestart":
            reason = opts.get("reason", "STEAM_NOT_RUNNING")
            result = dict(owner, not_started=reason)
            if reason == "TRIAL_BINDING_FAILED":
                result.update(trial_binding_failure="the pre-audit is not launchable", trial_binding_reason=opts.get("binding_reason", "PREAUDIT_BLOCKED"))
            else:
                result.update(profile_lists_sha256=lists, trial_binding=binding)
            put("result.json", edit(result))
            return self.finish_evidence(out, written, sid, opts.get("exit_code", 1 if reason == "TRIAL_BINDING_FAILED" else 4), opts.get("manifest_edit"))
        base = dict(owner, profile_lists_sha256=lists, trial_binding=binding, lifecycle_errors=[], launch_record=str(out / "launch-identity.json"),
                    screenshots_skipped="NO_VISION_AUTOMATED", stray_save_move="SKIPPED_AUTOMATED", pid=4242, creation_filetime=123, remaining=[], game_stop="closed",
                    game_exit_code=0, stray_save_files_moved=[], formal_root_new_files=[], formal_saves_after={"pass": True, "count": 0, "added": [], "removed": [], "changed": []},
                    crash_logs=[], remaining_owned=[], remaining_foreign=[], remaining_unknown=[], steam_in_job=[], game_parent=dict(PARENT))
        base.pop("not_started"), base.pop("owner_idle_s")
        edit(base)
        log = opts.get("log", SKSE_OK)
        if log is not None:
            put("skse64.log", log.encode("utf-8"))
        for crash in base.get("crash_logs") or []:
            put(crash, b"Unhandled exception\n")
        identity = opts.get("identity")  # a startup refusal threw before Start-QaGame wrote either record: True adds both, "mo2" / "game" one
        if "startup_refusal" not in edits or identity is True or identity == "mo2":
            put("launch-identity.json", {"pid": 4241, "creation_filetime": "9", "executable": str(self.ded / "ModOrganizer.exe"), "profile": name,
                                         "argv": ["-p", f'"{name}"', "run", "-e", '"SKSE"']})
        if "startup_refusal" not in edits or identity is True or identity == "game":
            put("launch-identity.json.game.json", {"pid": 4242, "creation_filetime": "123", "executable": PARENT["image"], "profile": name, "mo2_pid": 4241,
                                                   "mo2_creation_filetime": "9"})
        for fname, data in (opts.get("files") or {}).items():
            put(fname, data)
        status = None
        if opts.get("verdict", "real") != "absent":
            rep = modops.StageReport("qa-verdict")
            modops.judge_launch(rep, {k: base[k] for k in modops.TF_JUDGED if k in base}, log, [], None, {}, dict(modops.RULES_DEFAULTS, known_rejected=[]), None)
            for code_, severity in opts.get("orig_extra", ()):
                rep.human(code_, "added by the test") if severity == "human" else rep.add(code_, severity, "launch", "added by the test")
            status = rep.status
            put("verdict.pending.json" if opts.get("verdict") == "pending" else "verdict.json",
                {"schema": "modops.qa-verdict.v1", "status": status, "profile": name, "created": "2026-10-10T00:01:00Z", "lists_sha256": lists,
                 "launch": str(out / "result.json"), "pilots": [], "frames": None, "findings": rep.findings, "human_actions": rep.human_actions})
            put("verdict.native.json", native(["-B", modops_py, "--mo2", str(self.ded), "qa-verdict", "--launch", str(out / "result.json"), "--profile", name,
                                               "--out", str(out / "verdict.pending.json")], 120, modops.EXIT_CODES[status]))
        if "verdict" not in edits:
            base["verdict"] = status or "INVALID"
        if "vision" not in edits:
            errors = base["lifecycle_errors"]
            at = [i for i, e in enumerate(errors) if e.startswith(("verdict: ", "verdict publication: "))]
            early = errors[:-1] if at == [len(errors) - 1] and base.get("verdict") == "INVALID" else errors
            base["vision"] = "LIFECYCLE_INCOMPLETE" if early or base.get("remaining") else "UNAVAILABLE"
        put("result.json", base)
        for omit in opts.get("omit", ()):
            written.pop(omit)
            (out / omit).unlink()
        return self.finish_evidence(out, written, sid, opts.get("exit_code", modops.EXIT_CODES[status] if status else 1), opts.get("manifest_edit"))

    @staticmethod
    def finish_evidence(out, written, sid, code, manifest_edit=None):
        manifest = {"schema": modops.QA_EVIDENCE_SCHEMA, "session": sid, "exit": code,
                    "files": [{"name": n, "bytes": len(written[n]), "sha256": sha(written[n])} for n in sorted(written)], "dirs": [], "unreadable": []}
        if manifest_edit:
            manifest_edit(manifest)
        raw = compact(manifest)
        (out / "evidence-manifest.json").write_bytes(raw)
        return f"modops-trial-evidence-v1 session={sid} manifest_sha256={sha(raw)} manifest_bytes={len(raw)} exit={code}\r\n", {"exit_code": code}

    def clean_producer(self, session):
        self.check_binding(session)
        self.touch_instance()
        return self.evidence(session)

    def producer(self, **opts):
        """A producer that leaves the evidence `opts` describe (see evidence); unless touch is false it touches the instance, and unless bind is false it asks the
        marker binding the way the real producer does (the probes of drive() have no marker)."""
        def run(session):
            if opts.get("bind", True):
                self.check_binding(session)
            if opts.get("touch", True):
                self.touch_instance()
            stdout, edits = self.evidence(session, **{k: v for k, v in opts.items() if k not in ("touch", "stdout", "bind")})
            return opts.get("stdout", stdout), edits
        return run

    def check_binding(self, session):
        """ASTRA-1 as the producer asks it: the shared validator, in live mode, for the producer's own session; another session is refused."""
        run_dir, marker = self.run, ap.LaunchRestore.read_marker(self.ded)
        self.binding_checks.append([ap.LaunchRestore.binding_problem(run_dir, marker, session=s, mode=m, root=self.ded)
                                    for s, m in ((session.session_id, "live"), ("f" * 32, "live"), (session.session_id, "finalized"))])

    # ------------------------------------------------------------------------------------------------------------ driving a pipeline
    def pipeline(self, native=None, *, mods=1, report=None, **seams):
        from test_modops_autonomy_supply import runner
        for n in range(1, mods + 1):
            self.add(n)
        self.sync_policy()
        return ap.run_downloads(self.run, self.downloads, self.ded, "Synthetic", "1.6.1170", observed_launch=True, report=report, query_once=self.durable_wire,
                                wait=self.wait, runner=runner(), main=modops.main, native=native if native is not None else self.native(), **seams)

    def prepared_plan(self):
        """(plan bytes, plan) of the run's prepared runtime stage."""
        rows = {r["stage"]: r for r in self.journal_doc()["outcomes"]}
        raw = (self.run / self.artifact(rows["runtime-prepare"]["evidence"])["files"]["plan"]).read_bytes()
        return raw, json.loads(raw)

    def instance_tree(self):
        """Every path of the dedicated instance with the bytes of its files, but for the run's own lock file."""
        return {path: data for path, data in apt.tree(self.ded) if not path.endswith(".lock")}

    def rows(self, run=None):
        return [(r["stage"], r["terminal"], r["code"]) for r in self.journal_doc(run)["outcomes"]]

    def artifact(self, rel):
        return json.loads((self.run / rel).read_bytes())


def frozen_plan(rt):
    return ap.PreflightEvidence.read(rt.a, rt.o.preflight_rel, ap.RUN_SCHEMA_V3)["runtime_plan"]


def stop_of(fn):
    """(terminal, code, exit, details) of the Stop fn raises; None when it raises nothing."""
    try:
        fn()
    except ap.Stop as exc:
        return exc.terminal, exc.code, exc.exit_code, exc.details
    return None


def fake_reason(this, prefix, row, *, reasons=(), codes=(), paths=(), details=None, code=None):
    return ap.runtime_stop(row, details=details, code=code)


class Sink:
    """What a probe publishes into: puts are recorded and never reach the run; reads fall through to the run's own store."""

    def __init__(self, store):
        self.store, self.puts = store, {}

    def put(self, rel, raw, stage):
        self.puts[rel] = raw
        return Path(rel)

    def json(self, rel, value, stage):
        return self.put(rel, ap.canonical(value), stage)

    def read(self, rel):
        return self.puts[rel] if rel in self.puts else self.store.read(rel)

    def record(self, rel):
        return self.store.record(rel)

    def json_of(self, rel):
        return json.loads(self.puts[rel])


class CloneStore:
    """The files of a finished run, read from its folder with edits laid over them: what the read-back of a stage (internal_outcome) reads, without a second pipeline."""

    def __init__(self, run_dir, files, caps, edits):
        self.dir, self.edits, self.caps = Path(run_dir), dict(edits), caps
        self.files = [dict(row, sha256=sha(self.edits[row["path"]]), bytes=len(self.edits[row["path"]])) if row["path"] in self.edits else dict(row) for row in files]

    def read(self, rel):
        return self.edits[rel] if rel in self.edits else (self.dir / rel).read_bytes()


def final_of(row, *, table=None, terminal=None, code=None, exit_code=None, clean=False, disposition="RETAINED", restore_sha=None):
    """A final row as ObservedRuntime.settle returns it (the input of finish)."""
    t, c, e = ap.RUNTIME_ROWS.get(row, (terminal, code, exit_code))
    pre = {"table": table or row[0], "row": row, "terminal": t, "code": c}
    return {"table": pre["table"], "row": row, "terminal": t, "code": c, "exit": e, "clean": clean, "alarm": False, "reasons": [], "codes": [], "paths": [], "pre": pre,
            "disposition": disposition, "restore_sha": restore_sha}


# ---------------------------------------------------------------------------------------------------------------- the closed tables, the merge, the allow-lists
# The plan's tables written out independently of ap.RUNTIME_ROWS: row -> (terminal, code, exit).
ORACLE = {
    "DG1": ("STOPPED", "STOPPED", 3), "DG2": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3), "DG3": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4),
    "DG4": ("DEFER", "STEAM_NOT_RUNNING", 4), "DG4b": ("DEFER", "RUNTIME_SESSION_LOCKED", 4), "DG5": ("HARD_STOP", "RUNTIME_PREAUDIT_TIMING_MISSING", 1),
    "DG6": ("CAP_REACHED", "CAP_REACHED", 3), "DG7": ("HARD_STOP", "RUNTIME_ENVIRONMENT_TOO_LARGE", 1), "DG8": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1),
    "DG8b": ("HARD_STOP", "RUNTIME_SEED_INI_CHANGED", 1), "DG9": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1), "DG10": ("HARD_STOP", "FORMAL_SAVE_PROTECTION_FAILED", 1),
    "N1": ("DEFER", "RUNTIME_JOB_BUSY", 4), "N2": ("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED", 1), "N2b": ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", 5),
    "N3": ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", 1), "N4": ("HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", 1),
    "R1": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1), "R1b": ("HARD_STOP", "RUNTIME_OUTSIDE_WRITE", 1), "R2": ("HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", 1),
    "R3": ("HARD_STOP", "RUNTIME_PRODUCER_REFUSED", 1), "R3b": ("HARD_STOP", "RUNTIME_EVIDENCE_UNPINNED", 1), "R4": ("HARD_STOP", "RUNTIME_EVIDENCE_CHANGED", 1),
    "R5": ("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED", 1), "R5b": ("HARD_STOP", "RUNTIME_EVIDENCE_INVALID", 1), "RNX": ("HARD_STOP", "RUNTIME_MO2_STARTUP_DIALOG", 1),
    "R6": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1),
    "R7": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4), "R8": ("DEFER", "STEAM_NOT_RUNNING", 4),
    "R8b": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1), "R9": ("HARD_STOP", "RUNTIME_BINDING_FAILED", 1), "R11": ("HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", 1),
    "S1": ("ROLLBACK_FAILED", "RUNTIME_CLEANUP_UNPROVEN", 5), "S2": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1), "S3": ("HARD_STOP", "RUNTIME_RESTORE_BLOCKED", 1),
    "S4": ("HARD_STOP", "RUNTIME_RESTORE_DEFERRED", 1), "S5": ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", 5), "S6": ("ROLLBACK_FAILED", "RUNTIME_RESTORE_UNSCOPED", 5),
}
NEW_DEFER = {"STEAM_NOT_RUNNING", "RUNTIME_OWNER_ACTIVE", "RUNTIME_SESSION_LOCKED", "RUNTIME_JOB_BUSY", "RUNTIME_OWNER_INTERFERED"}


class TableTests(ded.ObservedFixture):
    """Tables DG, N, R and S as data, through the real journal; the section 4.6 merge; the closed allow-list edits (INTEG-3); the retired P24 row."""

    def journal(self):
        shutil.rmtree(self.run, ignore_errors=True)
        self.run.mkdir()
        autonomy = ap.api.toolkit_sibling("autonomy")
        j = ap.RunJournal.create(self.run, autonomy.status(), (ap.canonical(self.policy), self.policy), self.inputs, preflight=lambda: None, check=lambda: None,
                                 runtime_request=dict(self.REQUEST))
        j.begin("runtime")
        return j

    def test_the_tables_are_the_plan(self):
        self.assertEqual(ap.RUNTIME_ROWS, ORACLE)
        self.assertEqual(ap.RUNTIME_ALARM_CODES, {"RUNTIME_CRASH", "RUNTIME_RESTORE_DEFERRED", "RUNTIME_RESTORE_BLOCKED", "RUNTIME_CLEANUP_UNPROVEN", "RUNTIME_OUTSIDE_WRITE",
                                                  "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_STEAM_IN_JOB"})
        self.assertEqual(ap.RUNTIME_DEFER_CODES, NEW_DEFER)
        self.assertEqual(ap.CLEAN_OUTCOMES, {("R7", "DEFER", "RUNTIME_OWNER_ACTIVE"), ("R8", "DEFER", "STEAM_NOT_RUNNING"), ("R8", "DEFER", "RUNTIME_SESSION_LOCKED"),
                                             ("F6", "DEFER", "RUNTIME_OWNER_INTERFERED"), ("F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")})
        self.assertEqual({row for row in ap.RUNTIME_ROWS if ap.runtime_row(row)["clean"]}, {"R7", "R8"})  # F6 and F9 are rows of Table F
        self.assertNotIn("R8c", ap.RUNTIME_ROWS, "the session-locked refusal is row R8 with its own code")
        self.assertTrue(ap.runtime_row("R8", code="RUNTIME_SESSION_LOCKED")["clean"])
        self.assertFalse(ap.runtime_row("R8", code="RUNTIME_OWNER_ACTIVE")["clean"], "a clean row is a (row, terminal, code) of CLEAN_OUTCOMES, never a row alone")
        self.assertEqual((ap.TERMINAL_EXITS["TRIAL_CODE_SIGNALS_ONLY"], ap.RUNTIME_STAGE_MIN), (3, 2800))
        self.assertEqual({k: ap.INTERNAL_CODES[k] for k in ("runtime-prepare", "runtime", "runtime-feedback")},
                         {"runtime-prepare": "RUNTIME_PREPARED", "runtime": "LAUNCH_RECORDED", "runtime-feedback": "FEEDBACK_ASSESSED"})
        self.assertIn("preaudit_seconds", ap.CAP_BOUNDS)
        self.assertEqual(ap.RUNTIME_LIMITS, {"timeout_seconds": 1800, "stdout_bytes": 65536, "stderr_bytes": 65536, "settle_seconds": 15})
        for code in (c for _, c, _ in ORACLE.values()):
            self.assertRegex(code, r"^[A-Z][A-Z0-9_]{0,63}$")

    def test_a_row_is_clean_for_the_stage_exactly_when_it_is_clean_for_the_restore_engine(self):
        """One key for both: runtime_row (the stage) and LaunchRestore.pre_restore_row (the engine) must give the same answer for every row the stage can classify."""
        rows = [(row, None) for row in ap.RUNTIME_ROWS] + [("R8", "RUNTIME_SESSION_LOCKED"), ("R8", "STEAM_NOT_RUNNING"), ("R7", "RUNTIME_OWNER_ACTIVE")]
        for row, code in rows:
            with self.subTest(row=row, code=code):
                made = ap.runtime_row(row, code=code)
                engine = ap.LaunchRestore.pre_restore_row({k: made[k] for k in ("table", "row", "terminal", "code")})
                self.assertEqual(made["clean"], engine[3])
                if made["clean"] or made["terminal"] in ("HARD_STOP", "ROLLBACK_FAILED"):  # the rows that can reach the engine are read as they were written
                    self.assertEqual((made["row"], made["terminal"], made["code"]), engine[:3])
        for key in ap.CLEAN_OUTCOMES:
            row, terminal, code = key
            if row.startswith("R"):
                self.assertTrue(ap.runtime_row(row, code=code)["clean"], key)

    def test_every_row_goes_through_the_real_failure_journal_summary_and_closure(self):
        for row, (terminal, code, exit_code) in ORACLE.items():
            with self.subTest(row=row):
                j = self.journal()
                stop = ap.runtime_stop(row, details={"bound": "preaudit_seconds", "limit": 600} if row == "DG6" else None)
                self.assertEqual((stop.terminal, stop.code, stop.exit_code), (terminal, code, exit_code))
                j._failure(stop, None, None)
                recorded = j.state["outcomes"][-1]
                want = "AUTOPILOT_SAFETY_FACT" if code in ap.SAFETY_FACTS else code  # a formal-save fact is recorded as the safety fact
                self.assertEqual((recorded["stage"], recorded["terminal"], recorded["code"], recorded["exit"]), ("runtime", terminal, want, exit_code))
                self.assertEqual(recorded["classification"]["kind"], {3: "FAIL", 4: "DEFER"}.get(exit_code, "HARD_STOP"))
                ap.RunJournal._validate(j.state, j.caps)
                closed = ap.RunClosure.outcome(recorded)
                self.assertEqual((closed["terminal"], closed["code"], closed["exit"]), (terminal, want, exit_code))
                summary = ap.summary_document({"phase": "REFUSED", "terminal": terminal, "exit": exit_code, "code": want, "runtime": "NOT_RUN", "finalized": False,
                                               "run_reusable": False, "formal_saves": None, "formal_baseline_source": None, "details": recorded.get("details")})
                self.assertEqual((summary["terminal"], summary["code"], summary["exit"]), (terminal, want, exit_code))

    def test_a_row_cannot_name_another_code(self):
        self.assertEqual(ap.runtime_stop("R1", code="FORMAL_SAVE_PROTECTION_FAILED").code, "FORMAL_SAVE_PROTECTION_FAILED")
        for row, code in (("R1", "RUNTIME_CRASH"), ("R7", "FORMAL_SAVE_CHANGED"), ("DG6", "RUNTIME_OWNER_ACTIVE"), ("R3", "FORMAL_SAVE_CHANGED")):
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: ap.runtime_stop(row, code=code))

    def test_the_merge_changes_only_the_clean_rows_in_the_order_of_section_4_6(self):
        for terminal, code in (("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"), ("DEFER", "RUNTIME_OWNER_ACTIVE"), ("DEFER", "RUNTIME_OWNER_INTERFERED"),
                               ("HARD_STOP", "RUNTIME_CRASH"), ("HARD_STOP", "FORMAL_SAVE_CHANGED"), ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED")):
            for stop, owner, deadline in itertools.product((False, True), repeat=3):
                facts = {"stop_seen": stop, "owner_seen": owner, "deadline_exceeded": deadline}
                with self.subTest(terminal=terminal, code=code, **facts):
                    got = ap.runtime_merge(terminal, code, facts, 7200)
                    if terminal in ("HARD_STOP", "ROLLBACK_FAILED"):
                        want = (terminal, code, ap.TERMINAL_EXITS[terminal], None)  # never a HARD_STOP, a safety fact or ROLLBACK_FAILED
                    elif deadline:
                        want = ("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": 7200})
                    elif stop:
                        want = ("STOPPED", "STOPPED", 3, None)
                    elif owner and terminal == "TRIAL_CODE_SIGNALS_ONLY":
                        want = ("DEFER", "RUNTIME_OWNER_INTERFERED", 4, None)
                    else:
                        want = (terminal, code, ap.TERMINAL_EXITS[terminal], None)
                    self.assertEqual(got, want)
        for bad in ({}, {"stop_seen": True}, {"stop_seen": 1, "owner_seen": False, "deadline_exceeded": False},
                    {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False, "x": 1}):
            with self.assertRaises(ValueError):
                ap.runtime_facts(bad)

    def test_the_closed_allow_lists_take_the_five_defer_codes_and_no_series_retry(self):
        launcher = (ROOT / "tools/Launcher/AutopilotRun.cs").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r'"([A-Z_]+)"', re.search(r"SERIES_RETRYABLE = \{(.*?)\};", launcher, re.S)[1])), {"NO_OBSERVATION_OWNER_ACTIVE", "TOOLS_RUNNING"})
        for code in NEW_DEFER:
            with self.subTest(code=code):
                self.assertIn(code, ap.ResumeInspection.DEFER_CODES)
                self.assertIn(code, ap.SUMMARY_CODES)
                self.assertIn(f'"{code}"', launcher)
                closed = ap.RunClosure.outcome({"terminal": "DEFER", "exit": 4, "code": code, "classification": {"kind": "DEFER", "reason": "EXIT_4"}}, ap.Stop(code, "DEFER", 4))
                self.assertEqual((closed["terminal"], closed["code"]), ("DEFER", code), "a DEFER of the runtime stages is a closure outcome as well")
                j = self.journal()
                j._failure(ap.Stop(code, "DEFER", 4), None, None)
                self.assertEqual(j.state["outcomes"][-1]["code"], code)
        j = self.journal()  # an unknown DEFER code is still unlisted
        j._failure(ap.Stop("RUNTIME_NOT_A_CODE", "DEFER", 4), None, None)
        self.assertEqual(j.state["outcomes"][-1]["code"], "AUTOPILOT_OUTCOME_UNLISTED")
        self.assertLessEqual({c for _, c, _ in ORACLE.values()} | set(ap.RUNTIME_CODES), ap.SUMMARY_CODES)
        self.assertEqual(set(re.findall(r'"([A-Za-z_]+)"', re.search(r"\bCAP_BOUNDS\s*=\s*\{(.*?)\};", launcher, re.S)[1])), set(ap.CAP_BOUNDS))

    def test_every_runtime_code_the_module_can_raise_is_a_summary_code(self):
        tree = ast.parse(Path(ap.__file__).read_text(encoding="utf-8"))
        strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"RUNTIME_[A-Z0-9_]+", n.value)}
        self.assertEqual(sorted(strings - ap.SUMMARY_CODES - set(ap.INTERNAL_CODES.values())), [], "a stage's non-terminal code (INTERNAL_CODES) is not a summary code")

    def test_the_temporary_p24_row_is_gone_from_every_live_path(self):
        source = Path(ap.__file__).read_text(encoding="utf-8")
        self.assertNotIn("OBSERVED_LAUNCH_NOT_IMPLEMENTED", source)
        self.assertNotIn("Temporary row P24", source)
        self.assertNotIn("OBSERVED_LAUNCH_NOT_IMPLEMENTED", ap.SUMMARY_CODES)
        self.assertNotIn("OBSERVED_LAUNCH_NOT_IMPLEMENTED", (ROOT / "tools/Launcher/AutopilotRun.cs").read_text(encoding="utf-8"))
        self.assertIn("owned.driver(**test_seams).run()", inspect.getsource(ap.run_downloads))

    def test_the_outcome_document_takes_the_alarm_fields_as_an_optional_pair_and_closes_them(self):
        """runtime-outcome.json carries `alarm` and `alarm_codes` (S5a-4b writes both). The validator that recovery shares still takes the older document without them, so
        a pair is optional there, but never half of it, and never an inconsistent or open one."""
        doc = {"schema": ap.OUTCOME_SCHEMA, "launch_plan_sha256": "a" * 64, "marker_descriptor": {"run": "r", "snapshot_sha256": "b" * 64, "root_id": ["1", "2"]}, "session": "c" * 32,
               "pre_restore": {"table": "F", "row": "F2", "code": "RUNTIME_CRASH"}, "marker_disposition": "RETAINED", "restore_record_sha256": None,
               "facts": {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False}, "reasons": [], "codes": ["RUNTIME_CRASH"], "paths": []}
        self.assertIsNone(ap.runtime_outcome_problem(doc), "the document of S5a-3 (no alarm fields) is still valid")
        self.assertIsNone(ap.runtime_outcome_problem(dict(doc, alarm=True, alarm_codes=["RUNTIME_CRASH"])))
        self.assertIsNone(ap.runtime_outcome_problem(dict(doc, alarm=True, alarm_codes=[])), "an alarm of a row without an alarm code (a formal-save fact)")
        self.assertIsNone(ap.runtime_outcome_problem(dict(doc, alarm=False, alarm_codes=[])))
        for name, bad, want in (("one key without the other", dict(doc, alarm=True), "OUTCOME_SHAPE"), ("the other one only", dict(doc, alarm_codes=[]), "OUTCOME_SHAPE"),
                                ("a text alarm", dict(doc, alarm="yes", alarm_codes=[]), "OUTCOME_FIELDS"), ("an integer alarm", dict(doc, alarm=1, alarm_codes=["RUNTIME_CRASH"]), "OUTCOME_FIELDS"),
                                ("codes with no alarm", dict(doc, alarm=False, alarm_codes=["RUNTIME_CRASH"]), "OUTCOME_FIELDS"),
                                ("a code that is no alarm code", dict(doc, alarm=True, alarm_codes=["RUNTIME_REGRESSION"]), "OUTCOME_FIELDS"),
                                ("codes that are not a list", dict(doc, alarm=True, alarm_codes="RUNTIME_CRASH"), "OUTCOME_LISTS"),
                                ("codes that are not texts", dict(doc, alarm=True, alarm_codes=[1]), "OUTCOME_LISTS"),
                                ("too many codes", dict(doc, alarm=True, alarm_codes=["RUNTIME_CRASH"] * 65), "OUTCOME_LISTS"),
                                ("a third key", dict(doc, alarm=True, alarm_codes=[], extra=1), "OUTCOME_SHAPE")):
            with self.subTest(name):
                self.assertEqual(ap.runtime_outcome_problem(bad), want)

    def test_the_startup_refusal_fixture_is_the_shape_the_producer_writes(self):
        """The fixture and the closed shape of not_started_blocker follow the producer's source (Invoke-QaLaunch.ps1 with SkyrimQa.ps1), read here and not remembered: the
        owner's own MO2 makes Start-QaGame throw before a game object exists, Stop-QaGame $null reports every ModOrganizer / SkyrimSE / skse64_loader process by name, and
        the observation keys exist only inside the observation loop of a game that ran."""
        qa = (ROOT / "scripts/runtime/SkyrimQa.ps1").read_text(encoding="utf-8-sig")
        launch = (ROOT / "scripts/runtime/Invoke-QaLaunch.ps1").read_text(encoding="utf-8-sig")
        start = launch.index("  $phase = 'startup'")
        auto = launch[start:launch.index("Complete-QaAuto 4", start)]  # the automated mode from its startup to the exit 4 of a startup refusal
        loop = auto[auto.index("$phase = 'observation'"):auto.index("  } catch {")]
        begin = qa[qa.index("function Start-QaGame("):qa.index("function Stop-QaGame(")]
        self.assertLess(begin.index("$script:QaMo2Process = $null"), begin.index("throw 'MO2 or the game is already running'"))
        self.assertLess(begin.index("$script:QaTargetProcess = $null"), begin.index("throw 'MO2 or the game is already running'"), "no game object exists when it throws")
        self.assertIn("if ($phase -ceq 'startup' -and $_.Exception.Message -ceq 'MO2 or the game is already running') { $result.startup_refusal = 'OWNER_PROCESS_RUNNING' }", auto)
        self.assertIn("if (-not $game) { $game = $script:QaTargetProcess }", auto)
        self.assertIn("$result.remaining = @(Stop-QaGame $game)", auto)
        self.assertIn("$result.game_stop = $script:QaGameStop; $result.game_exit_code = $script:QaGameExitCode", auto)
        self.assertIn("$result.remaining_owned = @($guarded.owned); $result.remaining_foreign = @($guarded.foreign); $result.remaining_unknown = @($guarded.unknown)", auto)
        stop = qa[qa.index("function Stop-QaGame("):qa.index("# Re-hashes every file under the formal save roots")]
        self.assertIn("$script:QaGameStop = 'exited'\n  $script:QaGameExitCode = $null", stop)
        last = '@(Get-Process -Name SkyrimSE, ModOrganizer, skse64_loader -ErrorAction SilentlyContinue | ForEach-Object { "$($_.ProcessName):$($_.Id)" })'
        self.assertTrue(stop.rstrip().rstrip("}").rstrip().endswith(last), "the last statement of Stop-QaGame reports every guarded process by name, the owner's too")
        self.assertIn('$label = "$($process.ProcessName):$id"', qa)  # the partition uses the very same labels
        for key in ap.STARTUP_OBSERVATION_KEYS:  # written only by the observation loop of a game that ran (or, target_capture_error, not at all on the automated path)
            written = [i for i in range(len(auto)) if auto.startswith(f"$result.{key} = ", i)]
            if key == "target_capture_error":
                self.assertEqual(written, [], "the automated mode never writes it; the validator accepts it, so a result that has it is a shape no row describes")
            else:
                self.assertTrue(written and all(auto.index(loop) <= i < auto.index(loop) + len(loop) for i in written), key)
        self.assertEqual(ap.STARTUP_OBSERVATION_KEYS, ("exited_after_s", "exit_code", "dialog_blocked_s", "target_capture_error", "owner_input_at_s"))
        # the keys the finally block ALWAYS writes (its statements, after `} finally {` and before the exit 4 of a refusal): required of a refusal, or the shape is not the producer's
        tail = auto[auto.index("  } finally {"):]
        self.assertEqual(ap.STARTUP_PARTITION_KEYS, ("remaining", "remaining_owned", "remaining_foreign", "remaining_unknown"))
        self.assertEqual(ap.STARTUP_REQUIRED_KEYS, ("game_stop", "game_exit_code", "steam_in_job", "crash_logs", "vision", "stray_save_files_moved"))
        for key in (*ap.STARTUP_PARTITION_KEYS, *ap.STARTUP_REQUIRED_KEYS, "formal_saves_after", "formal_root_new_files"):
            self.assertIn(f"$result.{key} = ", tail, key)
        self.assertIn("$result.formal_unverified_reason = ", tail)  # the other branch of the postflight: the record and the new-file list are then absent
        self.assertIn("$result.formal_saves_after = [ordered]@{ pass = [bool]$post.Pass;", tail)
        self.assertIn("$result.formal_root_new_files = @($post.Added)", tail)
        self.assertIn("$result.vision = if ($result.lifecycle_errors.Count -or ($result.Contains('remaining') -and $result.remaining.Count)) { 'LIFECYCLE_INCOMPLETE' } else { 'UNAVAILABLE' }", launch)
        # the launch identity records are written by Start-QaGame only after the point where it throws on a running owner process
        gone = begin.index("throw 'MO2 or the game is already running'")
        for record in ('[IO.File]::WriteAllText($LaunchRecord,', '[IO.File]::WriteAllText("$LaunchRecord.game.json",'):
            self.assertGreater(begin.index(record), gone, record)
        self.assertEqual(ap.STARTUP_IDENTITY_FILES, ("launch-identity.json", "launch-identity.json.game.json"))
        self.assertIn("$launchRecord = Join-Path $script:OutDir 'launch-identity.json'", launch)
        # the fixture is that shape
        self.assertEqual((STARTUP_REFUSAL["game_stop"], STARTUP_REFUSAL["game_exit_code"], STARTUP_REFUSAL["startup_refusal"]), ("exited", None, "OWNER_PROCESS_RUNNING"))
        self.assertEqual(STARTUP_REFUSAL["remaining"], STARTUP_REFUSAL["remaining_foreign"])
        self.assertTrue(all(re.fullmatch(r"[A-Za-z]+:[0-9]+", label) for label in STARTUP_REFUSAL["remaining"]))
        self.assertFalse({"pid", "creation_filetime", "verdict", "game_parent", *ap.STARTUP_OBSERVATION_KEYS} & {k for k, v in STARTUP_REFUSAL.items() if v is not DROP})

    def test_a_partition_that_is_not_a_list_is_unproven_and_a_complete_one_is_not(self):
        """not_started_blocker is also correct for a document the validator never refused: an absent key and a non-list value are the same incomplete partition (F4)."""
        captured = {"crash_dumps": [], "trial_changes": [], "instance_line": None}
        base = {k: v for k, v in STARTUP_REFUSAL.items() if v is not DROP}
        base.update(lifecycle_errors=[], steam_in_job=[], crash_logs=[], stray_save_files_moved=[], vision="LIFECYCLE_INCOMPLETE", formal_saves_after={"pass": True}, formal_root_new_files=[])
        self.assertIsNone(ap.not_started_blocker(base, captured, 0, True, set()))
        for key in ap.STARTUP_PARTITION_KEYS:
            for bad in ("ModOrganizer:4321", None, {"a": 1}, ("ModOrganizer:4321",)):
                with self.subTest(key=key, bad=bad):
                    row = ap.not_started_blocker(dict(base, **{key: bad}), captured, 0, True, set())
                    self.assertEqual((row["row"], row["code"]), ("F4", "RUNTIME_MEMBERSHIP_UNKNOWN"))
                    self.assertIn("F4: THE_PARTITION_IS_INCOMPLETE", row["reasons"])
            gone = dict(base)
            del gone[key]
            row = ap.not_started_blocker(gone, captured, 0, True, set())
            self.assertEqual((row["row"], row["code"]), ("F4", "RUNTIME_MEMBERSHIP_UNKNOWN"))
            self.assertIn("F4: THE_PARTITION_IS_INCOMPLETE", row["reasons"])

    def test_the_launcher_says_code_signals_only_for_the_new_terminal(self):
        """The planned LAUNCH-10 wording pin: the Traditional Chinese text contains 「只看程式訊號」, the English text says code signals only, and neither claims a PASS."""
        core = (ROOT / "tools/Launcher/Core.cs").read_text(encoding="utf-8")
        line = next(l for l in core.splitlines() if '"ap.result.TRIAL_CODE_SIGNALS_ONLY"' in l)
        self.assertIn("只看程式訊號", line)
        self.assertIn("code signals only", line)
        self.assertIn("not PASS", line)
        self.assertIn("不是 PASS", line)

    def test_the_protection_log_takes_the_launch_moments_and_refuses_the_rest(self):
        j = self.journal()
        self.assertEqual(ap.PROTECT_WHEN, ("before_mutation", "completion", "before_launch", "launch"))
        for when, final in (("bogus", True), ("", True), ("before_launch", False), ("launch", False)):
            with self.subTest(when=when, final=final):
                self.stopped("AUTOPILOT_GUARD_MISSING", lambda: j.protect(None, "stages/00001-preflight/preflight.json", final=final, when=when))
        row = {"sequence": 1, "intent": 1, "stage": "runtime", "when": "launch", "preflight": "x", "status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 0}
        doc = copy.deepcopy(j.state)
        doc["files"] = [{"path": "x", "sha256": "a" * 64, "bytes": 1, "stage": "preflight"}]
        doc["counters"]["disk_bytes"] += 1
        for when, ok in (("before_launch", True), ("launch", True), ("before_mutation", True), ("completion", True), ("bogus", False), ("", False)):
            with self.subTest(recorded=when):
                doc["protections"] = [dict(row, when=when)]
                doc["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
                if ok:
                    ap.RunJournal._validate(doc, j.caps)
                else:
                    self.stopped("AUTOPILOT_RUN_INVALID", lambda: ap.RunJournal._validate(doc, j.caps))


# ---------------------------------------------------------------------------------------------------------------- Table A, the audit row of a run that asked for a launch
class TableATests(apt.SourceFixture):
    evidence = apt.OutcomeTableTests.evidence
    outcome = apt.OutcomeTableTests.outcome
    audit_doc = staticmethod(apt.OutcomeTableTests.audit_doc)

    @staticmethod
    def finding(code, severity="warn"):
        return {"code": code, "severity": severity, "subject": "", "detail": "", "rule": None}

    def launch(self, status="PASS", exit_code=0, codes=(), findings=(), **kw):
        return self.outcome("audit", status, exit_code, codes, doc=self.audit_doc(status), mutate=lambda r: r["findings"].extend(self.finding(c, s) for c, s in findings),
                            launch_follows=True, **kw)

    def test_a3_a_launchable_pass_is_not_terminal_and_names_the_audit(self):
        out = self.launch()
        self.assertEqual((out["terminal"], out["code"], out["launch_gate"]), (None, "TRIAL_INSTALLED_AUDITED", {"verdict": "LAUNCHABLE_PASS", "blocking_codes": []}))
        self.assertEqual((out["exit"], out["classification"]["kind"]), (0, "PASS"))

    def test_a4_every_one_of_the_seven_classes_is_launchable_incomplete_and_not_terminal(self):
        for code in sorted(ap.AUDIT_INCOMPLETE_CODES):
            with self.subTest(code=code):
                out = self.launch("NEEDS_HUMAN", 3, [code], findings=[(code, "warn")])
                self.assertEqual((out["terminal"], out["code"], out["launch_gate"]["verdict"]), (None, "TRIAL_INSTALLED_AUDIT_INCOMPLETE", "LAUNCHABLE_INCOMPLETE"))
                self.assertEqual((out["exit"], out["classification"]["kind"]), (3, "FAIL"))

    def test_a2_a_blocked_gate_is_audit_findings_with_the_terminal_exit(self):
        cases = {"an info finding beside a PASS": dict(findings=[("AUDIT_COMMIT_UNRECORDED", "info")]),
                 "a warn finding that is not one of the seven": dict(findings=[("AUDIT_FOREIGN_SUFFIX", "warn")]),
                 "a passable warn finding beside a PASS (no human action)": dict(findings=[("AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", "warn")]),
                 "a human code that is not passable": dict(status="NEEDS_HUMAN", exit_code=3, codes=["AUDIT_LOOSE_CONFLICT"], findings=[("AUDIT_LOOSE_CONFLICT", "warn")]),
                 "passable human codes without their findings": dict(status="NEEDS_HUMAN", exit_code=3, codes=["AUDIT_RECORD_SEMANTICS_NOT_ANALYSED"])}
        for name, kw in cases.items():
            with self.subTest(name):
                out = self.launch(**kw)
                self.assertEqual((out["terminal"], out["code"]), ("AUDIT_FINDINGS", "AUDIT_FINDINGS"))
                self.assertEqual((out["exit"], out["classification"]["kind"]), (3, "FAIL"), "the row exit is the terminal's exit even where the command exited 0")
                self.assertEqual(out["launch_gate"]["verdict"], "BLOCKED")
                self.assertTrue(out["launch_gate"]["blocking_codes"] == sorted(out["launch_gate"]["blocking_codes"]) != [])

    def test_a1_the_structural_refusals_are_unchanged_and_the_default_is_the_legacy_row(self):
        for status, code in (("FAIL", 1), ("DEFER", 4)):
            self.stopped("AUTOPILOT_OUTCOME_UNLISTED", lambda: self.launch(status, code, ["X"]))
        self.stopped("AUTOPILOT_EVIDENCE_INVALID", lambda: self.outcome("audit", doc=self.audit_doc(), mutate=lambda r: r["audit"].update(accepted=True), launch_follows=True))
        legacy = self.outcome("audit", doc=self.audit_doc(), mutate=lambda r: r["findings"].append(self.finding("AUDIT_FOREIGN_SUFFIX")))
        self.assertEqual(legacy["terminal"], "TRIAL_INSTALLED_AUDITED", "without launch_follows the row is the legacy one: byte for byte what it was")
        self.assertNotIn("launch_gate", legacy)
        self.assertEqual(self.outcome("audit", doc=self.audit_doc())["code"], "TRIAL_INSTALLED_AUDITED")


# ---------------------------------------------------------------------------------------------------------------- the stages through the real driver
START = ("F", "F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", True)
F2C = ("F", "F2", "HARD_STOP", "RUNTIME_CRASH", False)
R1B = ("R", "R1b", "HARD_STOP", "RUNTIME_OUTSIDE_WRITE", False)
F1 = ("F", "F1", "HARD_STOP", "FORMAL_SAVE_CHANGED", False)
F1B = ("F", "F1b", "HARD_STOP", "FORMAL_SAVE_PROTECTION_FAILED", False)
F3 = ("F", "F3", "HARD_STOP", "RUNTIME_STEAM_IN_JOB", False)
F4 = ("F", "F4", "HARD_STOP", "RUNTIME_MEMBERSHIP_UNKNOWN", False)
F5 = ("F", "F5", "HARD_STOP", "RUNTIME_PROCESSES_REMAINING", False)
F7B = ("F", "F7b", "HARD_STOP", "RUNTIME_TRIAL_PROFILE_CHANGED", False)
R11U = ("R", "R11", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", False)
# What the producer writes on the startup-refusal path (Invoke-QaLaunch.ps1 Invoke-QaAutomatedLaunch: Start-QaGame throws before a game object exists, the catch sets
# startup_refusal, the finally block runs Stop-QaGame $null which closes nothing and reports every running ModOrganizer / SkyrimSE / skse64_loader process by name; the guarded
# census partitions them with the same labels): no pid, no verdict, no observation key; game_stop 'exited', game_exit_code null; the OWNER's own MO2 is in `remaining`
# and in `remaining_foreign`.
OWNER_MO2 = "ModOrganizer:4321"
STARTUP_REFUSAL = {"pid": DROP, "creation_filetime": DROP, "verdict": DROP, "game_parent": DROP, "game_stop": "exited", "game_exit_code": None, "startup_refusal": "OWNER_PROCESS_RUNNING",
                   "remaining": [OWNER_MO2], "remaining_owned": [], "remaining_foreign": [OWNER_MO2], "remaining_unknown": []}


def startup(identity=False, **edits):
    """The options of a startup refusal (a started-form result without a game process, the owner's process appearing after the census) with some fact edited; identity=True
    adds the two launch identity files ("mo2" or "game": only that one), which the producer never writes on that path."""
    return dict(result={**STARTUP_REFUSAL, **edits}, verdict="absent", exit_code=4, identity=identity)
R5B = ("R", "R5b", "HARD_STOP", "RUNTIME_EVIDENCE_INVALID", False)
R3B = ("R", "R3b", "HARD_STOP", "RUNTIME_EVIDENCE_UNPINNED", False)
R4 = ("R", "R4", "HARD_STOP", "RUNTIME_EVIDENCE_CHANGED", False)
R7 = ("R", "R7", "DEFER", "RUNTIME_OWNER_ACTIVE", True)
R11 = ("R", "R11", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", False)
R2 = ("R", "R2", "HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", False)
# Rule NXM-1 (S5a-2c): the closed nxm_box record of the automated producer; RNX is the row that reads it
RNX = ("R", "RNX", "HARD_STOP", "RUNTIME_MO2_STARTUP_DIALOG", False)
NXM_ENTRY = {"seen_at_s": 3.0, "hwnd": 100, "pid": 4241, "title": "Failed", "class": "Qt671QWindowIcon", "owner_hwnd": 0, "applicability": {"root_kind": "dedicated", "nxmhandler_error": 2},
             "log": {"root_string": "C:/ded", "line_sha256": "a" * 64, "line_utc": "2026-10-11T05:17:05.944Z", "creation_utc": "2026-10-11T05:17:03.256Z"}, "action": "WM_CLOSE", "reason": "matched"}
NXM_OK = {"evaluations": 1, "entries": [NXM_ENTRY], "action_count": 1}
NXM_NONE = {"evaluations": 2, "entries": [dict(NXM_ENTRY, action="none", reason="class_not_qt")], "action_count": 0}
NXM_GRACE = {"evaluations": 1, "entries": [dict(NXM_ENTRY, reason="grace_expired")], "action_count": 1}
NXM_ERRORS = ["startup : NXM_BOX_UNRESOLVED: the deadline passed; a Failed window (hwnd 100) was never resolved (class_not_qt)"]
NXM_CODE_TAGS = ("RNX beside a crash dump", "RNX beside a new file in a formal root", "RNX beside an unverified formal postflight", "RNX beside an owned remaining process",
                 "RNX on a launch that ran beside a crash log")
NXM_STARTUP = dict(startup_refusal=DROP, remaining=[], remaining_foreign=[], lifecycle_errors=NXM_ERRORS)  # Start-QaGame threw NXM_BOX_UNRESOLVED: no game, MO2 cleaned up


def tamper(append=None, add=None, remove=None):
    def apply(out):
        if append:
            (out / append).write_bytes((out / append).read_bytes() + b" ")
        if add:
            (out / add).write_bytes(b"not listed by the manifest")
        if remove:
            (out / remove).unlink()
    return apply


# tag -> (probe options, the row the complete runtime adapter classifies it as: table, row, terminal, code, clean). Options: the evidence options of
# RuntimeFixture.evidence, captured (edits of the facts the engine captured; None = the capture failed), outside, outcome (edits of the native outcome), plan_edit,
# stdout (a function of the producer's own digest line) and tamper (a function of the output folder).
CLASSIFY = {
    "F9 clean": ({}, START),
    "F6 owner input": (dict(result={"owner_input_at_s": 7}), ("F", "F6", "DEFER", "RUNTIME_OWNER_INTERFERED", True)),
    "F2 crash": (dict(result={"crash_logs": ["crash-1.log"]}), ("F", "F2", "HARD_STOP", "RUNTIME_CRASH", False)),
    "F2 crash dump": (dict(captured={"crash_dumps": ["crashDumps/x.dmp"]}), ("F", "F2", "HARD_STOP", "RUNTIME_CRASH", False)),
    "F3 steam in the job": (dict(result={"steam_in_job": ["steam.exe"]}), ("F", "F3", "HARD_STOP", "RUNTIME_STEAM_IN_JOB", False)),
    "F10 regression": (dict(result={"dialogs": [{"at_s": 3, "text": "Skyrim|a dialog"}]}), ("F", "F10", "HARD_STOP", "RUNTIME_REGRESSION", False)),
    "F11 unlisted": (dict(orig_extra=[("FRAME_STATS", "info")]), ("F", "F11", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", False)),
    "F0 instance unproven": (dict(captured={"instance_line": None}), ("F", "F0", "HARD_STOP", "RUNTIME_INSTANCE_UNPROVEN", False)),
    "F1 formal new file": (dict(result={"formal_root_new_files": [DRIVE + "\\formal\\new.ess"]}), ("F", "F1", "HARD_STOP", "FORMAL_SAVE_CHANGED", False)),
    "F7b trial change": (dict(captured={"trial_changes": ["profile:{name}/Notes.txt"]}), ("F", "F7b", "HARD_STOP", "RUNTIME_TRIAL_PROFILE_CHANGED", False)),
    "R7 early owner refusal": (dict(variant="early-owner"), R7),
    "R7 startup refusal": (startup(), R7),  # the real shape: the owner's own MO2 is the remainder, and foreign
    "R7 startup refusal with nothing left running": (startup(remaining=[], remaining_foreign=[]), R7),
    "R7 startup refusal beside several foreign processes": (startup(remaining=[OWNER_MO2, "SkyrimSE:9"], remaining_foreign=["SkyrimSE:9", OWNER_MO2]), R7),
    # the R7 startup-refusal branch is a clean DEFER only when everything else the result carries is clean (PLAN ASTRA-5: a blocker restores nothing)
    "R7 startup refusal beside a lifecycle error": (startup(lifecycle_errors=["startup : an error"]), R11U),
    "R7 startup refusal beside an owned remaining process": (startup(remaining_owned=[OWNER_MO2], remaining_foreign=[]), F5),
    "R7 startup refusal beside an owned process that the remainder does not list": (startup(remaining=[], remaining_foreign=[], remaining_owned=["x:1"]), F5),
    "R7 startup refusal beside a process of unknown membership": (startup(remaining_unknown=[OWNER_MO2], remaining_foreign=[]), F4),
    "R7 startup refusal beside owned and unknown processes": (startup(remaining=[OWNER_MO2, "SkyrimSE:9"], remaining_foreign=[], remaining_owned=["SkyrimSE:9"], remaining_unknown=[OWNER_MO2]), F4),
    "R7 startup refusal beside an entry the partition does not explain": (startup(remaining=[OWNER_MO2, "SkyrimSE:9"]), F4),
    "R7 startup refusal beside an owned process and an entry the partition does not explain": (startup(remaining=["ModOrganizer:1", "SkyrimSE:9"], remaining_owned=["ModOrganizer:1"], remaining_foreign=[]), F4),
    "R7 startup refusal beside an unknown process the remainder does not list": (startup(remaining_unknown=["Pandora Behaviour Engine+:7"]), F4),
    "R7 startup refusal beside an unknown process and nothing remaining": (startup(remaining=[], remaining_foreign=[], remaining_unknown=["census:failed"]), F4),
    # L0F0: the producer writes the four keys of the partition on every refusal, so a partition that is incomplete proves nothing, whatever the remainder is
    "R7 startup refusal without remaining": (startup(remaining=DROP), F4),
    "R7 startup refusal without remaining_owned": (startup(remaining_owned=DROP), F4),
    "R7 startup refusal without remaining_foreign": (startup(remaining_foreign=DROP), F4),
    "R7 startup refusal without remaining_unknown": (startup(remaining_unknown=DROP), F4),
    "R7 startup refusal with nothing remaining and no remaining_unknown": (startup(remaining=[], remaining_foreign=[], remaining_unknown=DROP), F4),
    "R7 startup refusal whose partition is not a list": (startup(remaining_foreign="ModOrganizer:4321"), R5B),  # the committed validator refuses it first
    # L1F1: a foreign set that is not the remainder is F4 also when the remainder is empty (the owner's MO2 gone, another guarded tool still running)
    "R7 startup refusal beside a foreign process and an empty remainder": (startup(remaining=[], remaining_foreign=["Pandora Behaviour Engine+:7"]), F4),
    # L1F2: closed in both directions: the keys the producer always writes, vision as it computes it, and no launch identity record
    "R7 startup refusal without game_stop": (startup(game_stop=DROP), R11U),
    "R7 startup refusal without game_exit_code": (startup(game_exit_code=DROP), R11U),
    "R7 startup refusal without steam_in_job": (startup(steam_in_job=DROP), R11U),
    "R7 startup refusal without crash_logs": (startup(crash_logs=DROP), R11U),
    "R7 startup refusal without vision": (startup(vision=DROP), R11U),
    "R7 startup refusal without stray_save_files_moved": (startup(stray_save_files_moved=DROP), R11U),
    "R7 startup refusal with a postflight record and no formal_root_new_files": (startup(formal_root_new_files=DROP), R11U),
    "R7 startup refusal whose vision ignores the remainder": (startup(vision="UNAVAILABLE"), R11U),
    "R7 startup refusal whose vision claims a lifecycle gap that is none": (startup(remaining=[], remaining_foreign=[], vision="LIFECYCLE_INCOMPLETE"), R11U),
    "R7 startup refusal with a launch identity record": (startup(identity=True), R11U),
    "R7 startup refusal with launch-identity.json only": (startup(identity="mo2"), R11U),
    "R7 startup refusal with launch-identity.json.game.json only": (startup(identity="game"), R11U),
    # L1F0: F1 / F1b win the row but never hide a crash fact: the alarm is the OR over every held row, its code and its paths are kept
    "R7 startup refusal: unverified postflight beside a crash dump": (dict(startup(formal_unverified_reason="ERROR", formal_saves_after=DROP, formal_root_new_files=DROP),
                                                                          captured={"crash_dumps": ["crashDumps/x.dmp"]}), F1B),
    "R7 startup refusal: new formal file beside a crash dump": (dict(startup(formal_root_new_files=[DRIVE + "\\formal\\new.ess"]), captured={"crash_dumps": ["crashDumps/x.dmp"]}), F1),
    "R7 startup refusal: unverified postflight over files the capture left out": (dict(startup(formal_unverified_reason="ERROR", formal_saves_after=DROP, formal_root_new_files=DROP),
                                                                                     omitted=2), F1B),
    "R7 startup refusal: unverified postflight beside a crash log": (startup(formal_unverified_reason="ERROR", formal_saves_after=DROP, formal_root_new_files=DROP,
                                                                            crash_logs=["crash-1.log"]), F1B),
    "R7 startup refusal: owned remainder beside a trial change": (dict(startup(remaining_owned=[OWNER_MO2], remaining_foreign=[]), captured={"trial_changes": ["profile:{name}/Notes.txt"]}), F5),
    "R7 startup refusal: owned remainder beside an observation key": (startup(remaining_owned=[OWNER_MO2], remaining_foreign=[], exited_after_s=5), F5),
    # the validator (committed S5a-2b, not changed) refuses a postflight record beside its reason, which is why F1b needs no separate test of the reason
    "R5b startup refusal with both a postflight record and the reason it could not be made": (startup(formal_unverified_reason="ERROR"), R5B),
    "R7 startup refusal beside a remainder without any partition": (startup(remaining_owned=DROP, remaining_foreign=DROP, remaining_unknown=DROP), F4),
    "R7 startup refusal beside a foreign set that is not the remainder": (startup(remaining_foreign=[OWNER_MO2, "Pandora Behaviour Engine+:7"]), F4),
    "R7 startup refusal beside Steam in the job": (startup(steam_in_job=["steam.exe"]), F3),
    "R7 startup refusal beside a crash log": (startup(crash_logs=["crash-1.log"]), F2C),
    "R7 startup refusal beside a crash dump": (dict(startup(), captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "R7 startup refusal beside an unverified formal postflight": (startup(formal_unverified_reason="ERROR", formal_saves_after=DROP, formal_root_new_files=DROP), F1B),
    "R7 startup refusal without any formal postflight": (startup(formal_saves_after=DROP, formal_root_new_files=DROP), F1B),
    "R7 startup refusal beside changed formal saves": (startup(formal_saves_after={"pass": False, "count": 0, "added": [], "removed": [], "changed": []}), F1),
    "R7 startup refusal beside a new file in a formal root": (startup(formal_root_new_files=[DRIVE + "\\formal\\new.ess"]), F1),
    # Table F's order: a proven change (F1, with the alarm) comes before an unverifiable state (F1b)
    "R7 startup refusal beside a new formal file and an unverified postflight": (startup(formal_root_new_files=[DRIVE + "\\formal\\new.ess"], formal_unverified_reason="ERROR", formal_saves_after=DROP), F1),
    "R7 startup refusal beside a new formal file and no postflight record": (startup(formal_root_new_files=[DRIVE + "\\formal\\new.ess"], formal_saves_after=DROP), F1),
    "R7 startup refusal beside a trial change": (dict(startup(), captured={"trial_changes": ["profile:{name}/Notes.txt"]}), F7B),
    # a startup refusal is closed: a key that only the observation loop of a game that ran writes is a shape no row of Table R describes (R11)
    "R7 startup refusal beside exited_after_s": (startup(exited_after_s=5), R11U),
    "R7 startup refusal beside exit_code": (startup(exit_code=0), R11U),
    "R7 startup refusal beside dialog_blocked_s": (startup(dialog_blocked_s=3), R11U),
    "R7 startup refusal beside target_capture_error": (startup(target_capture_error="TARGET_CAPTURE_NOT_READY"), R11U),
    "R7 startup refusal beside owner_input_at_s": (startup(owner_input_at_s=2), R11U),
    "R7 startup refusal beside a dialog": (startup(dialogs=[{"at_s": 1, "text": "Skyrim|a dialog"}]), R11U),
    "R7 startup refusal whose game stopped": (startup(game_stop="closed"), R11U),
    "R7 startup refusal with a game exit code": (startup(game_exit_code=0), R11U),
    "R7 pre-start owner process": (dict(variant="prestart", reason="OWNER_PROCESS_RUNNING"), R7),
    "R8 steam": (dict(variant="prestart", reason="STEAM_NOT_RUNNING"), ("R", "R8", "DEFER", "STEAM_NOT_RUNNING", True)),
    "R8 session locked": (dict(variant="prestart", reason="SESSION_LOCKED"), ("R", "R8", "DEFER", "RUNTIME_SESSION_LOCKED", True)),
    # ASTRA-5: crash dumps (or files the capture left out) outrank every not-started row; the formal precheck failure is a safety row and keeps its place
    "R7 early owner refusal beside a crash dump": (dict(variant="early-owner", captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "R7 pre-start owner process beside a crash dump": (dict(variant="prestart", reason="OWNER_PROCESS_RUNNING", captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "R8 steam beside a crash dump": (dict(variant="prestart", reason="STEAM_NOT_RUNNING", captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "R8 session locked beside a crash dump": (dict(variant="prestart", reason="SESSION_LOCKED", captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "R9 binding failed beside a crash dump": (dict(variant="prestart", reason="TRIAL_BINDING_FAILED", captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "R8b formal precheck failure beside a crash dump": (dict(variant="precheck-failure", captured={"crash_dumps": ["crashDumps/x.dmp"]}),
                                                         ("R", "R8b", "HARD_STOP", "FORMAL_SAVE_CHANGED", False)),
    "R7 early owner refusal over files the capture left out": (dict(variant="early-owner", omitted=2), F2C),
    # a trial profile that changed while nothing was started is F7b, after the crash facts and before R7 / R8 / R9
    "R7 early owner refusal beside a trial change": (dict(variant="early-owner", captured={"trial_changes": ["profile:{name}/Notes.txt"]}), F7B),
    "R8 steam beside a trial change": (dict(variant="prestart", reason="STEAM_NOT_RUNNING", captured={"trial_changes": ["profile:{name}/Notes.txt"]}), F7B),
    "R8 session locked beside a trial change": (dict(variant="prestart", reason="SESSION_LOCKED", captured={"trial_changes": ["profile:{name}/Notes.txt"]}), F7B),
    "R7 early owner refusal beside a crash dump and a trial change": (dict(variant="early-owner", captured={"crash_dumps": ["crashDumps/x.dmp"], "trial_changes": ["profile:{name}/Notes.txt"]}), F2C),
    "F9 over files the capture left out": (dict(omitted=2), F2C),
    "R8b formal precheck failure": (dict(variant="precheck-failure"), ("R", "R8b", "HARD_STOP", "FORMAL_SAVE_CHANGED", False)),
    "R9 binding failed": (dict(variant="prestart", reason="TRIAL_BINDING_FAILED"), ("R", "R9", "HARD_STOP", "RUNTIME_BINDING_FAILED", False)),
    "R5b unknown key": (dict(result={"surprise": 1}), R5B),
    "R5b wrong type": (dict(result={"pid": "x"}), R5B),
    "R5b pass=false outside its variant": (dict(result={"formal_saves_before": {"pass": False, "count": 0}}), R5B),
    "R5b pass=false in a pre-start variant": (dict(variant="prestart", result={"formal_saves_before": {"pass": False, "count": 0}}), R5B),
    "R5b early variant with a started key": (dict(variant="early-owner", result={"pid": 5}), R5B),
    "R5b unknown reason": (dict(variant="prestart", reason="NOT_A_REASON"), R5B),
    "R5b assessor refuses": (dict(result={"creation_filetime": DROP}), R5B),
    "R5b no capture": (dict(captured=None), R5B),
    "R11 no verdict": (dict(verdict="absent"), R11),
    "R11 no result.json": (dict(omit=("result.json",)), R11),
    "R3 producer refused": (dict(stdout=lambda line: "modops-trial-refused-v1 reason=MARKER_BINDING\r\n"), ("R", "R3", "HARD_STOP", "RUNTIME_PRODUCER_REFUSED", False)),
    "R3b garbage": (dict(stdout=lambda line: "garbage\r\n"), R3B),
    "R3b two digest lines": (dict(stdout=lambda line: line + line), R3B),
    "R3b another session": (dict(stdout=lambda line: re.sub(r"session=[0-9a-f]{32}", "session=" + "f" * 32, line)), R3B),
    "R3b another exit": (dict(stdout=lambda line: line.replace(" exit=1", " exit=0")), R3B),
    "R3b refusal and digest": (dict(stdout=lambda line: "modops-trial-refused-v1 reason=DEDICATED\r\n" + line), R3B),
    "R3b not text": (dict(stdout=lambda line: None), R3B),
    "R4 manifest bytes": (dict(stdout=lambda line: re.sub(r"manifest_bytes=\d+", "manifest_bytes=1", line)), R4),
    "R4 manifest exit differs": (dict(manifest_edit=lambda manifest: manifest.update(exit=3)), R4),
    "R4 changed file": (dict(tamper=tamper(append="trial-preaudit.json")), R4),
    "R4 unlisted file": (dict(tamper=tamper(add="extra.txt")), R4),
    "R4 missing file": (dict(tamper=tamper(remove="skse64.log")), R4),
    "R5 pinned input changed": (dict(plan_edit=lambda plan: plan["pins"][0].update(sha256="0" * 64)), ("R", "R5", "HARD_STOP", "AUTOPILOT_INPUTS_CHANGED", False)),
    "R2 timed out with forced cleanup": (dict(outcome=TIMED_OUT), R2),
    # PLAN Table R: R1b is evaluated after R1 and before R2 (first match wins), so an outside write is never lost behind another row
    "R2 timed out beside an outside write": (dict(outcome=TIMED_OUT, outside=["registry:Software\\Mod Organizer"]), R1B),
    "R5b unknown key beside an outside write": (dict(result={"surprise": 1}, outside=["registry:Software\\Mod Organizer"]), R1B),
    "R5b no capture beside an outside write": (dict(captured=None, outside=["registry:Software\\Mod Organizer"]), R1B),
    "R7 early owner refusal beside an outside write": (dict(variant="early-owner", outside=["registry:Software\\Mod Organizer"]), R1B),
    "R2 output limit": (dict(outcome={"reason": "OUTPUT_LIMIT", "stdout_truncated": True, "stdout_complete": False}), R2),
    "R2 outcome shape": (dict(outcome={"surprise": 1}), R2),
    "R1b outside write": (dict(outside=["registry:Software\\Mod Organizer"]), ("R", "R1b", "HARD_STOP", "RUNTIME_OUTSIDE_WRITE", False)),
    # rule NXM-1 (S5a-2c): the record never raises a verdict, row RNX does. It is after R5b and before R7, so it is never a DEFER, and every row of safety outranks it
    "F9 beside a resolved nxm_box": (dict(result={"nxm_box": NXM_OK}), START),
    "RNX an unresolved entry on a launch that ran": (dict(result={"nxm_box": NXM_NONE}), RNX),
    "RNX a box found at cleanup": (dict(result={"nxm_box": NXM_NONE, "lifecycle_errors": ["MO2 killed (window: Failed)"]}), RNX),
    "RNX an acted box past its grace": (dict(result={"nxm_box": NXM_GRACE}), RNX),
    "RNX a startup that NXM-1 ended": (startup(**NXM_STARTUP, nxm_box=NXM_NONE), RNX),
    "RNX a startup that NXM-1 ended, named by the error alone": (startup(**NXM_STARTUP), RNX),
    # an nxm_box beside an owner-process refusal is a record MO2 cannot have written there (it was started and armed): the reader refuses it, resolved or not (R5b, never an R7 DEFER)
    "R5b an unresolved nxm_box beside the owner's refusal": (startup(nxm_box=NXM_NONE), R5B),
    "R5b a resolved nxm_box beside the owner's refusal": (startup(nxm_box=NXM_OK), R5B),
    "RNX beside an outside write": (dict(startup(**NXM_STARTUP, nxm_box=NXM_NONE), outside=["registry:Software\\Mod Organizer"]), R1B),
    "RNX beside a crash dump": (dict(startup(**NXM_STARTUP, nxm_box=NXM_NONE), captured={"crash_dumps": ["crashDumps/x.dmp"]}), F2C),
    "RNX beside a new file in a formal root": (startup(**NXM_STARTUP, nxm_box=NXM_NONE, formal_root_new_files=[DRIVE + "\\formal\\new.ess"]), F1),
    "RNX beside an unverified formal postflight": (startup(**NXM_STARTUP, nxm_box=NXM_NONE, formal_unverified_reason="ERROR", formal_saves_after=DROP, formal_root_new_files=DROP), F1B),
    "RNX beside an owned remaining process": (startup(startup_refusal=DROP, lifecycle_errors=NXM_ERRORS, nxm_box=NXM_NONE, remaining=[OWNER_MO2], remaining_owned=[OWNER_MO2],
                                                      remaining_foreign=[]), F5),
    "RNX on a launch that ran beside a crash log": (dict(result={"nxm_box": NXM_NONE, "crash_logs": ["crash-1.log"]}), F2C),
    "R5b nxm_box in a not-started form": (dict(variant="prestart", reason="STEAM_NOT_RUNNING", result={"nxm_box": NXM_OK}), R5B),
    "R5b an nxm_box whose action_count lies": (dict(result={"nxm_box": dict(NXM_OK, action_count=0)}), R5B),
    "R5b an nxm_box with a free-text reason": (dict(result={"nxm_box": {"evaluations": 1, "entries": [dict(NXM_ENTRY, action="none", reason="because")], "action_count": 0}}), R5B),
}
PRE_OWNER = {"R7 early owner refusal", "R7 startup refusal", "R7 pre-start owner process"}
CRASH, TRIAL_CODE, DUMP, TRIAL_PATH = "RUNTIME_CRASH", "RUNTIME_TRIAL_PROFILE_CHANGED", "crashDumps/x.dmp", "profile:{name}/Notes.txt"
# tag -> (alarm, codes of the other held rows, paths, the held rows whose reason must be listed): what a blocker row carries beyond its own table / row / terminal / code
DETAIL = {
    "R7 startup refusal: unverified postflight beside a crash dump": (True, [CRASH], [DUMP], ["F1b", "F2"]),
    "R7 startup refusal: new formal file beside a crash dump": (True, [CRASH], [DUMP], ["F1", "F2"]),
    "R7 startup refusal: unverified postflight over files the capture left out": (True, [CRASH], [], ["F1b", "F2"]),
    "R7 startup refusal: unverified postflight beside a crash log": (True, [CRASH], [], ["F1b", "F2"]),
    "R7 startup refusal: owned remainder beside a trial change": (False, [TRIAL_CODE], [TRIAL_PATH], ["F5", "F7b"]),
    "R7 startup refusal: owned remainder beside an observation key": (False, ["RUNTIME_OUTCOME_UNLISTED"], [], ["F5", "R11"]),
    "R7 early owner refusal beside a crash dump and a trial change": (True, [TRIAL_CODE], [DUMP, TRIAL_PATH], ["F2", "F7b"]),
    "R7 startup refusal beside an unverified formal postflight": (False, [], [], ["F1b"]),
    "R7 startup refusal beside a new file in a formal root": (True, [], [], ["F1"]),
    "R7 startup refusal beside a new formal file and an unverified postflight": (True, ["FORMAL_SAVE_PROTECTION_FAILED"], [], ["F1", "F1b"]),
}


class PipelineTests(RuntimeFixture):
    def hook(self, name, before=None, after=None):
        """Run `before(rt, *args)` ahead of (and `after(rt, *args, result)` behind) every stage-level call of the runtime method `name`; a probe that calls the method
        from inside `before` gets the real method."""
        original, busy = getattr(ap.ObservedRuntime, name), []

        def wrapper(rt, *args):
            if busy:
                return original(rt, *args)
            busy.append(1)
            try:
                if before is not None:
                    before(rt, *args)
            finally:
                busy.clear()
            result = original(rt, *args)
            if after is not None:
                after(rt, *args, result)
            return result
        patch = mock.patch.object(ap.ObservedRuntime, name, wrapper)
        patch.start()
        self.addCleanup(patch.stop)

    def guard_watch(self):
        """Record every ordinary cooperative guard that runs while post-launch guard mode is on, and every call of the guard that replaces them."""
        self.in_guard, self.ordinary, self.guarded, self.on_leave = False, [], [], []
        enter, leave, verify = ap.OwnedSession.enter_guard, ap.OwnedSession.leave_guard, ap.PostLaunchGuard.verify

        def entering(owned, *args):
            self.in_guard = True
            return enter(owned, *args)

        def leaving(owned):
            if self.in_guard:
                for callback in self.on_leave:
                    callback()
            self.in_guard = False
            return leave(owned)

        def verifying(guard):
            self.guarded.append((guard.restore is not None, guard.root.joinpath(*modops.LAUNCH_RESTORE_PENDING).exists()))
            return verify(guard)
        patches = [mock.patch.object(ap.OwnedSession, "enter_guard", entering), mock.patch.object(ap.OwnedSession, "leave_guard", leaving),
                   mock.patch.object(ap.PostLaunchGuard, "verify", verifying)]
        for cls, name in ((ap.DownloadsPreflight, "check"), (ap.DownloadsPreflight, "tick"), (ap.DownloadsPreflight, "read_ini"), (ap.DownloadsPreflight, "target_changed"),
                          (ap.TargetOwnership, "check"), (ap, "default_plugin_slots")):
            def watched(*args, _real=getattr(cls, name), _name=name, **kwargs):
                if self.in_guard:
                    self.ordinary.append(_name)
                return _real(*args, **kwargs)
            patches.append(mock.patch.object(cls, name, watched))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # ------------------------------------------------------------------------------------------------------------ the flag absent
    def test_a_run_without_the_flag_is_unchanged_and_never_touches_the_runtime(self):
        from test_modops_autonomy_supply import runner
        self.add(1)
        self.sync_policy()
        self.watch_audit_rows()
        with mock.patch.object(ap, "ObservedRuntime", side_effect=AssertionError("no runtime stage without the flag")):
            result = ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", query_once=self.durable_wire, wait=self.wait, runner=runner(),
                                      main=modops.main)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED"))
        run = self.journal_doc()
        self.assertEqual(run["schema"], "modops.autopilot-run.v1")
        self.assertEqual(self.audit_rows, [False, False], "the legacy audit row")
        self.assertNotIn("runtime_request", run)
        golden = [(1, 0, "PREFLIGHT_COMPLETE", "stages/00001-preflight/preflight.json", "preflight", None), (2, 0, "OWNERSHIP_COMPLETE", "stages/00002-ownership/ownership.json", "ownership", None),
                  (3, 0, "HARDWARE_COMPLETE", "stages/00003-hardware/command.json", "hardware", None), (4, 0, "IDENTIFY_COMPLETE", "stages/00004-identify/identify.json", "identify", None),
                  (5, 0, "CAPTURE_COMPLETE", "stages/00005-capture/captures/1.json", "capture", None), (6, 0, "INTAKE_COMPLETE", "stages/00006-intake/intake.json", "intake", None),
                  (7, 0, "QUARANTINE_COMPLETE", "stages/00007-quarantine/quarantine.json", "quarantine", None),
                  (8, 0, "GATE_COMPLETE", "stages/00008-gate/gates/nexus.1.10.1.json", "gate", None), (9, 0, "GATE_COMPLETE", "stages/00009-gate/gates/nexus.1.10.2.json", "gate", None),
                  (10, 0, "FACTS_COMPLETE", "stages/00010-facts/archive-facts/nexus.1.10.json", "facts", None),
                  (11, 1, "SYNTHESIS_COMPLETE", "stages/00011-synthesize/a1/catalogue.json", "synthesize", None), (12, 1, "RESOLUTION_COMPLETE", "stages/00012-resolve/resolution.json", "resolve", None),
                  (13, 2, "SYNTHESIS_COMPLETE", "stages/00013-synthesize/a2/catalogue.json", "synthesize", None), (14, 2, "PLAN_SELECTED", "stages/00014-plan/command.json", "plan", None),
                  (15, 2, "ACQUIRED", "stages/00015-acquire/command.json", "acquire", None), (16, 2, "INSTALL_COMPLETE", "stages/00016-install/command.json", "install", None),
                  (17, 2, "TRIAL_INSTALLED_AUDITED", "stages/00017-audit/command.json", "audit", "TRIAL_INSTALLED_AUDITED")]
        want = [{"attempt": attempt, "classification": {"kind": "PASS", "reason": "EXIT_0"}, "code": code, "evidence": evidence, "exit": 0, "sequence": sequence, "stage": stage, "terminal": terminal}
                for sequence, attempt, code, evidence, stage, terminal in golden]
        got = [{k: v for k, v in r.items() if k != "report_sha256"} for r in run["outcomes"]]
        self.assertEqual(got, want, "the unflagged run's outcomes, exactly (the report digests, which follow the temp folders, are checked for their shape only)")
        self.assertTrue(all(re.fullmatch("[0-9a-f]{64}", r["report_sha256"]) for r in run["outcomes"]))
        self.assertEqual(got[-1], {"attempt": 2, "classification": {"kind": "PASS", "reason": "EXIT_0"}, "code": "TRIAL_INSTALLED_AUDITED", "evidence": "stages/00017-audit/command.json",
                                   "exit": 0, "sequence": 17, "stage": "audit", "terminal": "TRIAL_INSTALLED_AUDITED"}, "the exact audit row: Table A's legacy row, no launch_gate")
        self.assertEqual(sorted(run), ["active", "attempt", "captured_on", "consent_sha256", "counters", "files", "finalization", "inputs", "ledger", "outcomes", "policy_sha256",
                                       "protections", "run_owner", "schema", "self_sha256", "stage", "started", "terminal"], "no runtime_request and no series_spent in a v1 run")
        self.assertEqual((run["outcomes"][-1]["terminal"], run["outcomes"][-1]["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        self.assertFalse([f["path"] for f in run["files"] if "runtime" in f["path"] or f["path"].endswith(ap.AUDIT_TIMING_NAME)])
        self.assertLessEqual({p["when"] for p in run["protections"]}, {"before_mutation", "completion"})
        self.assertEqual(self.events, [])
        self.assertFalse((self.mo2 / "modops" / "launch-restore-pending.json").exists())

    # ------------------------------------------------------------------------------------------------------------ probes of runtime-prepare (Table DG)
    def prepare_probes(self, rt, prefix):
        found, p, o = {}, rt.p, rt.o
        timing = rt.audited_rel.rsplit("/", 1)[0] + "/" + ap.AUDIT_TIMING_NAME
        real_read, real_record = rt.a.read, rt.a.record
        stop = self.run / "STOP"
        profile_ini = self.ded / "profiles" / rt.profile / "Skyrim.ini"
        stamp = profile_ini.stat()

        def read_as(value):
            return lambda rel: ap.canonical(value) if rel == timing else real_read(rel)

        class Sentinel(Exception):
            pass
        with mock.patch.object(ap.ObservedRuntime, "reason", fake_reason):
            stop.write_bytes(b"")
            try:
                with mock.patch.object(rt, "fresh_status", side_effect=AssertionError("DG1: a STOP request is noticed before anything else is read")):
                    found["DG1"] = stop_of(lambda: rt.prepare(prefix))
            finally:
                stop.unlink()
            self.honoured["observed_launch"] = {"honoured": False, "reason": "CONSENT_NOT_GRANTED"}
            try:
                found["DG2"] = stop_of(lambda: rt.prepare(prefix))
            finally:
                self.honoured["observed_launch"] = {"honoured": True, "reason": "synthetic"}
            for key, field in (("DG2 policy", "policy_sha256"), ("DG2 consent", "consent_sha256")):
                current = pipe.autonomy.status
                with mock.patch.object(pipe.autonomy, "status", side_effect=lambda: dict(current(), **{field: "0" * 64})):
                    found[key] = stop_of(lambda: rt.prepare(prefix))
            policy_raw, policy_doc = p.policy
            with mock.patch.object(p, "policy", (policy_raw, dict(policy_doc, observed_launch_exemption_rule_sha256="0" * 64))):
                found["DG2 rule bound to another document"] = stop_of(lambda: rt.prepare(prefix))
            with mock.patch.object(ap.api, "exemption_rule_digest", return_value="0" * 64):
                found["DG2 rule document changed"] = stop_of(lambda: rt.prepare(prefix))
            with mock.patch.object(p, "owner_active", return_value=True):
                found["DG3"] = stop_of(lambda: rt.prepare(prefix))
            self.steam = False
            try:
                found["DG4"] = stop_of(lambda: rt.prepare(prefix))
            finally:
                self.steam = True
            self.locked = True
            try:
                found["DG4b"] = stop_of(lambda: rt.prepare(prefix))
            finally:
                self.locked = False
            with mock.patch.object(rt.a, "record", lambda rel: None if rel == timing else real_record(rel)):
                found["DG5 missing"] = stop_of(lambda: rt.prepare(prefix))
            for name, value in (("zero", {"elapsed_ms": 0}), ("negative", {"elapsed_ms": -5}), ("text", {"elapsed_ms": "9"}), ("bool", {"elapsed_ms": True}),
                                ("extra", {"elapsed_ms": 5, "x": 1}), ("a day and a millisecond", {"elapsed_ms": 86400001})):
                with mock.patch.object(rt.a, "read", read_as(value)):
                    found["DG5 " + name] = stop_of(lambda: rt.prepare(prefix))
            with mock.patch.object(rt.a, "read", read_as({"elapsed_ms": 360001})):
                found["DG6"] = stop_of(lambda: rt.prepare(prefix))
            with mock.patch.object(rt.a, "read", read_as({"elapsed_ms": 360000})), mock.patch.object(rt, "command", side_effect=Sentinel):
                try:
                    rt.prepare(prefix)
                except Sentinel:
                    found["DG6 limit"] = "passed"  # 360 s x 1.5 + 60 s = 600 s is within the budget
            with mock.patch.dict(os.environ, {"MODOPS_TEST_BLOCK_1": "x" * 20000, "MODOPS_TEST_BLOCK_2": "x" * 20000}):
                found["DG7"] = stop_of(lambda: rt.prepare(prefix))
            frozen = frozen_plan(rt)
            with mock.patch.object(ap, "observed_launch_table", return_value=(None, {"row": "P17", "reason": "overwrite is not empty", "codes": ["X"], "paths": []})):
                found["DG8 refusal"] = stop_of(lambda: rt.prepare(prefix))
            moved = copy.deepcopy(frozen)
            moved["dedicated"]["portable_sha256"] = "0" * 64
            with mock.patch.object(ap, "observed_launch_table", return_value=(moved, None)):
                found["DG8 differs"] = stop_of(lambda: rt.prepare(prefix))
            try:
                profile_ini.write_bytes(profile_ini.read_bytes() + b"; drift\n")
                found["DG8b"] = stop_of(lambda: rt.prepare(prefix))
            finally:
                profile_ini.write_bytes(apt.S34N_INI)
                os.utime(profile_ini, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            with mock.patch.object(p, "target_activity", side_effect=ap.Stop("AUTOPILOT_TARGET_CHANGED")):
                found["DG9"] = stop_of(lambda: rt.prepare(prefix))
            scan = ap.LaunchRestore.observe(p.target, p.tick, p.activity_scope(o.lease))
            with mock.patch.object(ap.LaunchRestore, "observe", return_value=dict(scan, sha256="0" * 64)):
                found["DG9 rows"] = stop_of(lambda: rt.prepare(prefix))
            with mock.patch.object(o, "before_mutation", side_effect=ap.Stop("FORMAL_SAVE_CHANGED")):
                found["DG10"] = stop_of(lambda: rt.prepare(prefix))
        self.found.update(found)
        self.found["prepare | events"] = list(self.events)
        self.counters_before = dict(rt.a.counters)

    # ------------------------------------------------------------------------------------------------------------ probes of runtime (before the marker, the classification, the engine, the stage result)
    def launch_probes(self, rt, prefix):
        found, marker = {}, self.ded / "modops" / "launch-restore-pending.json"
        profile_ini = self.ded / "profiles" / rt.profile / "Skyrim.ini"
        stamp = profile_ini.stat()
        behaviour = self.main_behaviour

        def probe(name, setup=None, undo=None):
            before = len(self.events)
            if setup:
                setup()
            try:
                with mock.patch.object(ap.ObservedRuntime, "reason", fake_reason):
                    found[name] = stop_of(lambda: rt.launch(prefix))
            finally:
                if undo:
                    undo()
            found[name + " | events"], found[name + " | marker"], found[name + " | held"] = self.events[before:], marker.exists(), sorted(FakeGuard.held)

        def flag(key, value):
            behaviour[key] = value
            return lambda: behaviour.pop(key, None)
        undo = {}
        probe("step 1 consent withdrawn", setup=lambda: self.honoured.__setitem__("observed_launch", {"honoured": False, "reason": "CONSENT_NOT_GRANTED"}),
              undo=lambda: self.honoured.__setitem__("observed_launch", {"honoured": True, "reason": "synthetic"}))
        probe("N1 job exists", setup=lambda: undo.update(a=flag("job_exists", True)), undo=lambda: undo["a"]())
        probe("N3 job namespace", setup=lambda: undo.update(a=flag("acquire_error", "JOB_NAMESPACE")), undo=lambda: undo["a"]())
        probe("DG3 guarded process", setup=lambda: self.matches.append({"name": "SkyrimSE.exe", "pid": 9}), undo=lambda: self.matches.clear())
        probe("DG3 census incomplete", setup=lambda: setattr(self, "census_complete", False), undo=lambda: setattr(self, "census_complete", True))
        with mock.patch.object(rt.p, "owner_active", return_value=True):
            probe("DG3 owner activity")
        probe("DG4 steam", setup=lambda: setattr(self, "steam", False), undo=lambda: setattr(self, "steam", True))
        probe("DG4b locked", setup=lambda: setattr(self, "locked", True), undo=lambda: setattr(self, "locked", False))
        with mock.patch.object(rt.p, "target_activity", side_effect=ap.Stop("AUTOPILOT_TARGET_CHANGED")):
            probe("DG9 target changed")
        probe("N1 recovery guard held", setup=lambda: setattr(self, "job_held", True), undo=lambda: setattr(self, "job_held", False))

        def restore():
            profile_ini.write_bytes(apt.S34N_INI)
            os.utime(profile_ini, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        probe("DG9 trial changed since the snapshot", setup=lambda: profile_ini.write_bytes(profile_ini.read_bytes() + b"; drift\n"), undo=restore)
        self.found.update(found)
        self.classification_probes(rt, prefix)
        self.engine_probes(rt, prefix)
        self.drive_failure_probes(rt, prefix)
        self.finish_probes(rt, prefix)
        self.events.clear()
        self.binding_checks.clear()
        FakeGuard.log.clear()
        self.names_before = sorted(str(p.relative_to(self.ded)) for p in self.ded.rglob("*"))

    def probe_context(self, rt, prefix, tag, behaviour=None):
        """A context like launch() builds, aimed at its own output folder, with a sink instead of the run's store and a post-launch stub instead of the guard."""
        c = rt.context(prefix)
        c.lr = rt.engine(c)
        rt.observe_outside(c, lambda: None)
        c.sink = Sink(rt.a)
        rt.attach(c, c.sink)
        sid = os.urandom(16).hex()
        out = rt.a.path(f"work/probes/{re.sub(r'[^A-Za-z0-9]+', '-', tag)}/out", mkdir=True)
        argv = list(c.plan["argv"])
        argv[argv.index("-OutDir") + 1] = str(out)
        c.plan = dict(c.plan, argv=argv, out_dir=str(out), session=sid)
        c.session = self.native(dict(behaviour or {})).NativeSession(sid)
        c.stub = types.SimpleNamespace(session_id=sid, f=types.SimpleNamespace(argv=argv))
        c.post = types.SimpleNamespace(restore=None, observe=lambda owners=False: {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False})
        return c

    def classification_probes(self, rt, prefix):
        rows, alarms, pres, base = {}, {}, {}, {"instance_line": str(self.ded), "crash_dumps": [], "trial_changes": []}
        for tag, (options, want) in CLASSIFY.items():
            opts = dict(options)
            edit, outside, outcome_edits = opts.pop("captured", {}), opts.pop("outside", []), opts.pop("outcome", {})
            plan_edit, stdout, tampering = opts.pop("plan_edit", None), opts.pop("stdout", None), opts.pop("tamper", None)
            omitted = opts.pop("omitted", 0)
            c = self.probe_context(rt, prefix, tag)
            c.omitted = omitted
            line, edits = self.evidence(c.stub, **opts)
            if tampering:
                tampering(Path(c.plan["out_dir"]))
            if plan_edit:
                plan_edit(c.plan)
            captured = None if edit is None else {**base, **edit}
            if captured is not None:
                captured["trial_changes"] = [t.replace("{name}", rt.profile) for t in captured["trial_changes"]]
            text = line if stdout is None else stdout(line)
            c.outcome = self.native_outcome(c.stub, c.plan["argv"], str(rt.p.toolkit), c.plan["env"], "x" if text is None else text, **{**edits, **outcome_edits})
            if text is None:  # a producer output that is not text: the stream cannot be decoded
                c.outcome.update(stdout_b64=base64.b64encode(b"\xff\xfe").decode("ascii"), stdout_bytes=2, stdout_sha256=sha(b"\xff\xfe"))
            pre = rt.classify(c, captured, list(outside))
            rows[tag] = (pre["table"], pre["row"], pre["terminal"], pre["code"], pre["clean"])
            alarms[tag] = pre["alarm"]
            pres[tag] = (pre, c)
        self.found["classification"], self.found["alarms"], self.pres, self.found_prefix, self.found["profile"] = rows, alarms, pres, prefix, rt.profile

    def engine_probes(self, rt, prefix):
        """The write spies of ASTRA-5 for a regression, malformed evidence and a formal-protection failure; the engine's rows; drive() with each native failure."""
        found, engine = {}, ap.LaunchRestore
        ok = {"job_acquired": True, "cleanup_proven": True, "close_errors": [], "forced": None}
        blockers = lambda: [mock.patch.object(engine, name, side_effect=AssertionError(f"{name} must not run for a blocker")) for name in ("apply", "_write_copy", "_remove", "remove_marker")]
        cases = {"regression": ("F10 regression", {"status": "PASS"}, ok), "malformed evidence": ("R5b unknown key", {"status": "PASS"}, ok),
                 "crash": ("F2 crash", {"status": "PASS"}, ok), "native incomplete": ("R2 timed out with forced cleanup", {"status": "PASS"}, ok),
                 "formal protection failure": ("F9 clean", {"status": "UNVERIFIED"}, ok), "formal change": ("F9 clean", {"status": "CHANGED"}, ok),
                 "teardown unproven": ("F9 clean", {"status": "PASS"}, dict(ok, cleanup_proven=False)),
                 "crash dump beside R7": ("R7 early owner refusal beside a crash dump", {"status": "PASS"}, ok),
                 "crash dump beside R8 session locked": ("R8 session locked beside a crash dump", {"status": "PASS"}, ok),
                 "crash dump beside a startup refusal": ("R7 startup refusal beside a crash dump", {"status": "PASS"}, ok),
                 "startup refusal beside an owned remaining process": ("R7 startup refusal beside an owned remaining process", {"status": "PASS"}, ok),
                 "startup refusal beside an entry the partition does not explain": ("R7 startup refusal beside an entry the partition does not explain", {"status": "PASS"}, ok),
                 "trial change beside R7": ("R7 early owner refusal beside a trial change", {"status": "PASS"}, ok),
                 "outside write": ("R1b outside write", {"status": "PASS"}, ok)}
        for case, (tag, formal, close) in cases.items():
            pre, c = self.pres[tag]
            with contextlib.ExitStack() as stack, Spy(self.ded) as spy:
                for patch in blockers():
                    stack.enter_context(patch)
                final = rt.settle(c, close, formal, pre)
            found["settle " + case] = (final["row"], final["code"], final["terminal"], final["exit"], final["disposition"], final["alarm"], spy.writes, final["pre"]["row"])
        pre, c = self.pres["F9 clean"]  # the control: a clean row does go on to the engine's marker check (this unmarked probe has none), so the gates above were the pre-restore ones
        final = rt.settle(c, ok, {"status": "PASS"}, pre)
        found["settle control"] = (final["row"], final["code"], final["disposition"])
        pre, c = self.pres["F9 clean"]  # S7 then R6: the verified restore published its record; the independent verification of that record may still disagree
        s7 = {"row": "S7", "restore_record_sha256": "a" * 64, "reasons": [], "alarm": False, "paths": [], "code": None, "terminal": None, "exit": 0, "marker": "REMOVED"}
        c.sink.puts[c.prefix + "/restore-record.json"] = b"{}"
        for problem in (None, "RESTORED_STATE_DIFFERS"):
            c.post.restore = None
            real, rt.a = rt.a, c.sink
            try:
                with mock.patch.object(c.lr, "settle", return_value=s7), mock.patch.object(c.lr, "verify_restored", return_value=problem):
                    final = rt.settle(c, ok, {"status": "PASS"}, pre)
            finally:
                rt.a = real
            found[f"settle S7 problem={problem}"] = (final["row"], final["code"], final["disposition"], final["restore_sha"], final["pre"]["row"], c.post.restore,
                                                       final["reasons"][-1:] if problem else None)
        quiet = self.producer(touch=False, bind=False)
        drives = {"pin drift": dict(pin_error="PIN_DRIFT"), "pin refused": dict(pin_error="PIN_OPEN"), "run refused": dict(run_error="ARGV"), "run raises": dict(run_raises=True),
                  "recheck raises": dict(recheck_raises=True), "pins changed": dict(pins_changed=True), "close raises": dict(close_raises=True),
                  "timed out": dict(outcome=TIMED_OUT), "teardown unproven": dict(close={"cleanup_proven": False}), "clean": {},
                  "regression": dict(producer=self.producer(touch=False, bind=False, result={"dialogs": [{"at_s": 3, "text": "Skyrim|a dialog"}]})),
                  "malformed": dict(producer=self.producer(touch=False, bind=False, result={"surprise": 1})), "early owner refusal": dict(producer=self.producer(touch=False, bind=False, variant="early-owner"))}
        for name, behaviour in drives.items():
            c = self.probe_context(rt, prefix, "drive " + name, {"producer": quiet, **behaviour})
            with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)),                     contextlib.ExitStack() as stack, Spy(self.ded) as spy:  # the unmarked instance is not touched, so its MO2 log does not exist: the line is supplied
                for patch in blockers():
                    stack.enter_context(patch)
                final = rt.drive(c)
            found["drive " + name] = (final["row"], final["code"], final["terminal"], final["disposition"], spy.writes)
        mismatch = self.probe_context(rt, prefix, "drive mismatch", {"producer": quiet, "pin_error": "PIN_DRIFT"})
        with mock.patch.object(mismatch.lr, "_observe", return_value={"schema": "x", "sha256": "0" * 64, "entries": 1, "bytes": 1}):
            final = rt.drive(mismatch)
        found["drive pin drift, instance differs"] = (final["row"], final["code"], final["terminal"], final["exit"])
        self.found.update(found)

    def finish_probes(self, rt, prefix):
        found, hexa = {}, "a" * 64

        def finish(final, **fact):
            c = rt.context(prefix)
            c.sink = Sink(rt.a)
            rt.attach(c, c.sink)
            c.post = types.SimpleNamespace(observe=lambda owners=False: {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False, **fact})
            returned, stop = None, None
            try:
                returned = rt.finish(c, final)
            except ap.Stop as exc:
                stop = (exc.terminal, exc.code, exc.exit_code, exc.details, exc.evidence)
            return returned, stop, c.sink.puts.get(prefix + "/runtime-outcome.json") and c.sink.json_of(prefix + "/runtime-outcome.json")
        crash = final_of("F2", table="F", terminal="HARD_STOP", code="RUNTIME_CRASH", exit_code=1)
        for fact in ("stop_seen", "owner_seen", "deadline_exceeded"):
            returned, stop, doc = finish(crash, **{fact: True})
            found["finish crash + " + fact] = (returned, stop, doc["marker_disposition"], doc["facts"][fact], doc["codes"][0], doc["pre_restore"]["row"], doc["alarm"], doc["alarm_codes"])
        found["finish crash + all three"] = finish(crash, stop_seen=True, owner_seen=True, deadline_exceeded=True)[1][:4]
        r7 = final_of("R7", clean=True, disposition="REMOVED", restore_sha=hexa)
        for name, fact in (("nothing", {}), ("stop", {"stop_seen": True}), ("deadline", {"deadline_exceeded": True}), ("owner", {"owner_seen": True}),
                           ("stop and deadline", {"stop_seen": True, "deadline_exceeded": True})):
            found["finish R7 + " + name] = finish(r7, **fact)[1][:4]
        f9 = final_of("F9", table="F", terminal="TRIAL_CODE_SIGNALS_ONLY", code="TRIAL_CODE_SIGNALS_ONLY", exit_code=3, clean=True, disposition="REMOVED", restore_sha=hexa)
        f6 = final_of("F6", table="F", terminal="DEFER", code="RUNTIME_OWNER_INTERFERED", exit_code=4, clean=True, disposition="REMOVED", restore_sha=hexa)
        for name, final, fact in (("F9", f9, {}), ("F9 + stop", f9, {"stop_seen": True}), ("F6", f6, {})):
            returned, stop, doc = finish(final, **fact)
            found["finish " + name] = (returned, stop, doc["marker_disposition"], doc["restore_record_sha256"])
        r2 = final_of("R2")
        for name, fact in (("stop", {"stop_seen": True}), ("deadline", {"deadline_exceeded": True}), ("owner", {"owner_seen": True})):
            found["finish R2 + " + name] = finish(r2, **fact)[1][:4]
        for name, final in (("that kept its marker", dict(f9, disposition="RETAINED", restore_sha=None)), ("that is another row", dict(f9, row="F6"))):
            returned, stop, doc = finish(final)  # the outcome document is written BEFORE the stage raises, so a retained marker is always bindable (finalized mode)
            found["finish F9 " + name] = (stop[:4], stop[4].endswith("/runtime-outcome.json"), doc["marker_disposition"], doc["pre_restore"], doc["alarm"], doc["codes"][0],
                                          ap.runtime_outcome_problem(doc))
        returned, stop, doc = finish(final_of("R1b"))
        found["finish R1b"] = (stop[:4], doc["alarm"], doc["alarm_codes"], doc["marker_disposition"], doc["restore_record_sha256"])
        returned, stop, doc = finish(final_of("R9"))
        found["finish R9"] = (stop[:4], doc["alarm"], doc["alarm_codes"])
        found["finish F9 whose restore failed"] = finish(dict(final_of("S5"), pre=f9["pre"]))[1][:4]
        found["finish R6 after a verified restore"] = finish(final_of("R6", disposition="REMOVED", restore_sha=hexa))[1][:4]
        self.found.update(found)

    def restore_probes(self, rt, prefix):
        """The clean not-started rows against a REAL marker: the classified pre-restore row goes through settle (the engine's restore of the instance, which the launch has
        just been restored to) and finish. R7 (three producers) and R8 (Steam, a locked session) must each end DEFER with a verified restore and the marker removed."""
        found, marker, real = {}, self.ded / "modops" / "launch-restore-pending.json", rt.a
        ok = {"job_acquired": True, "cleanup_proven": True, "close_errors": [], "forced": None}
        tree = self.instance_tree()
        for tag in ("R7 early owner refusal", "R7 startup refusal", "R7 pre-start owner process", "R8 steam", "R8 session locked"):
            pre, c = self.pres[tag]
            ap.LaunchRestore.write_marker(self.ded, c.marker)
            c.post = types.SimpleNamespace(restore=None, observe=lambda owners=False: {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False})
            existed = marker.exists()
            rt.a = c.sink
            try:
                final = rt.settle(c, ok, {"status": "PASS"}, pre)
                try:
                    returned, stop = rt.finish(c, final), None
                except ap.Stop as exc:
                    returned, stop = None, (exc.terminal, exc.code, exc.exit_code, exc.details, exc.evidence)
                removed = not marker.exists()  # what the engine did, read before any cleanup of this probe
            finally:
                rt.a = real
                if marker.exists():
                    marker.unlink()  # a failed probe must not leave a marker for the launch that follows
            doc = c.sink.json_of(c.prefix + "/runtime-outcome.json")
            found[tag] = (existed, final["row"], final["code"], final["disposition"], len(final["restore_sha"] or ""), removed, returned, stop[:4], stop[4].endswith("/runtime-outcome.json"),
                          doc["marker_disposition"], doc["pre_restore"], doc["alarm"], doc["alarm_codes"], self.instance_tree() == tree)
        # what a REAL startup refusal gets: the owner's MO2 that caused it is still running, so the classification is the clean R7 but the engine waits for the census to be
        # empty and ends S4 (HARD_STOP RUNTIME_RESTORE_DEFERRED, alarm, marker kept, nothing written) unless the owner has closed it
        pre, c = self.pres["R7 startup refusal"]
        ap.LaunchRestore.write_marker(self.ded, c.marker)
        self.matches.append({"name": "ModOrganizer.exe", "pid": 4321})
        rt.a = c.sink
        try:
            with mock.patch.object(ap, "RESTORE_WAIT", 0.3), mock.patch.object(ap, "RESTORE_POLL", 0.05), Spy(self.ded) as spy:
                final = rt.settle(c, ok, {"status": "PASS"}, pre)
            kept = marker.exists()
        finally:
            rt.a = real
            self.matches.clear()
            if marker.exists():
                marker.unlink()
        found["owner MO2 still running"] = (final["row"], final["code"], final["terminal"], final["alarm"], final["disposition"], kept, spy.writes)
        self.found["restore"] = found

    def assert_restore_probes(self):
        self.assertEqual(self.found["restore"]["owner MO2 still running"], ("S4", "RUNTIME_RESTORE_DEFERRED", "HARD_STOP", True, "RETAINED", True, []),
                         "a real startup refusal is the clean R7, and the restore defers while the owner's MO2 runs: alarm, marker kept, nothing written")
        for tag, code in (("R7 early owner refusal", "RUNTIME_OWNER_ACTIVE"), ("R7 startup refusal", "RUNTIME_OWNER_ACTIVE"), ("R7 pre-start owner process", "RUNTIME_OWNER_ACTIVE"),
                          ("R8 steam", "STEAM_NOT_RUNNING"), ("R8 session locked", "RUNTIME_SESSION_LOCKED")):
            row = tag.split()[0]
            with self.subTest(restore=tag):
                self.assertEqual(self.found["restore"][tag], (True, row, code, "REMOVED", 64, True, None, ("DEFER", code, 4, None), True, "REMOVED_AFTER_VERIFIED_RESTORE",
                                                              {"table": "R", "row": row, "code": code}, False, [], True),
                                 "a clean not-started refusal is restored, verified and its marker removed: DEFER")

    def feedback_probes(self, rt, prefix):
        """runtime-feedback (4.5): Table F evaluated again, the facts that only grow, and the merge; the probe's documents go to a sink and the run's own stage follows."""
        self.restore_probes(rt, prefix)
        found, real, guard, o = {}, rt.a, rt.o.guard, rt.o
        stop, saved, deadline, sink = self.run / "STOP", dict(rt.o.guard.facts), rt.j._deadline, Sink(rt.a)
        tf = ap.api.tf_assess_automated

        def altered(*args, **kwargs):
            doc = tf(*args, **kwargs)
            doc["reasons"] = [*doc["reasons"], "a reason the first evaluation did not give"]
            return doc

        def probe(name, *patches, setup=None, undo=None, outcome=None, missing_guard=False):
            sink.puts.clear()
            if outcome:
                doc = json.loads(real.read(rt.launched_rel))
                doc["facts"].update(outcome)
                sink.puts[rt.launched_rel] = ap.canonical(doc)
            guard.facts, rt.a = dict(saved), sink
            if missing_guard:
                o.guard = None
            try:
                with contextlib.ExitStack() as stack:
                    for patch in patches:
                        stack.enter_context(patch)
                    if setup:
                        setup()
                    try:
                        doc = sink.json_of(rt.feedback(prefix))
                        found[name] = ("done", doc["merged"], doc["facts"], sorted(sink.puts))
                    except ap.Stop as exc:
                        found[name] = ("stop", exc.terminal, exc.code, exc.exit_code, exc.details)
            finally:
                if undo:
                    undo()
                o.guard, guard.facts, rt.a, rt.j._deadline = guard, dict(saved), real, deadline
        probe("clean")
        probe("STOP", setup=lambda: stop.write_bytes(b""), undo=stop.unlink)
        probe("owner", mock.patch.object(ap, "owner_processes", return_value=["ModOrganizer.exe"]))
        probe("deadline", setup=lambda: setattr(rt.j, "_deadline", time.monotonic() - 1))
        probe("facts that only grow", outcome={"stop_seen": True})
        probe("assessor refuses", mock.patch.object(ap.api, "tf_assess_automated", side_effect=modops.ModopsError("TRIALFEEDBACK_RESULT_INVALID", "a key is missing")))
        probe("assessor fails", mock.patch.object(ap.api, "tf_assess_automated", side_effect=RuntimeError("a bug")))
        probe("assessor differs", mock.patch.object(ap.api, "tf_assess_automated", altered))
        probe("assessor sees a journal failure", mock.patch.object(ap.api, "tf_assess_automated", side_effect=ap.Stop("AUTOPILOT_RUN_CHANGED")))
        probe("guard gone", missing_guard=True)
        self.found["feedback"] = found

    def assert_feedback_probes(self):
        f, limit = self.found["feedback"], self.policy["caps"]["stage_wall_seconds"]
        none = {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False}
        merged = lambda t, c, e, d=None: {"terminal": t, "code": c, "exit": e, "details": d}
        for name, want in {"clean": (merged("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3), none),
                           "STOP": (merged("STOPPED", "STOPPED", 3), dict(none, stop_seen=True)),
                           "owner": (merged("DEFER", "RUNTIME_OWNER_INTERFERED", 4), dict(none, owner_seen=True)),
                           "deadline": (merged("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": limit}), dict(none, deadline_exceeded=True)),
                           "facts that only grow": (merged("STOPPED", "STOPPED", 3), dict(none, stop_seen=True))}.items():
            with self.subTest(feedback=name):
                kind, got_merged, got_facts, puts = f[name]
                self.assertEqual((kind, got_merged, got_facts), ("done", *want))
                self.assertEqual(len(puts), 3 if name == "facts that only grow" else 2, "table-f-again.json and feedback.json (and the outcome the probe overlaid) are the only documents")
        invalid = ("stop", "HARD_STOP", "RUNTIME_EVIDENCE_INVALID", 1, None)
        for name, want in {"assessor refuses": invalid, "assessor fails": invalid, "assessor differs": invalid,
                           "assessor sees a journal failure": ("stop", "HARD_STOP", "AUTOPILOT_RUN_CHANGED", 1, None),
                           "guard gone": ("stop", "HARD_STOP", "AUTOPILOT_INTENT_AMBIGUOUS", 1, None)}.items():
            with self.subTest(feedback=name):
                self.assertEqual(f[name], want)

    def drive_failure_probes(self, rt, prefix):
        """drive(): a journal-integrity failure while the evidence is captured is never turned into a row (it propagates, the run keeps its active intent); a budget refusal
        is a failed capture (R5b); a formal verify that is not PASS is Table R's R1 and a blocker."""
        found, quiet = {}, self.producer(touch=False, bind=False)

        class Flaky(Sink):
            def __init__(this, store, fail):
                super().__init__(store)
                this.fail = fail

            def put(this, rel, raw, stage):
                if rel.endswith("/captured.json"):
                    raise this.fail
                return super().put(rel, raw, stage)
        for name, fail in (("run changed", ap.Stop("AUTOPILOT_RUN_CHANGED")), ("journal unusable", ap.Stop("AUTOPILOT_JOURNAL_UNUSABLE")),
                           ("marker invalid", ap.Stop("RUNTIME_MARKER_INVALID")), ("budget", ap.Stop("CAP_REACHED", "CAP_REACHED", 3))):
            c = self.probe_context(rt, prefix, "capture " + name, {"producer": quiet})
            c.writer = Flaky(rt.a, fail)
            with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)):
                try:
                    final = rt.drive(c)
                    found["capture " + name] = ("row", final["row"], final["code"], [r for r in final["reasons"] if r.startswith("CAPTURE")])
                except ap.Stop as exc:
                    found["capture " + name] = ("stop", exc.terminal, exc.code, exc.exit_code)
        census_failures = (("outside census fails", dict(side_effect=ap.Stop("CAP_REACHED", "CAP_REACHED", 3))), ("outside census unreadable", dict(side_effect=OSError("denied"))))
        for name, failure in census_failures:  # what cannot be compared is not clean: R1b with the alarm, nothing restored
            c = self.probe_context(rt, prefix, name, {"producer": quiet})
            with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)), \
                    mock.patch.object(ap, "outside_census", **failure), contextlib.ExitStack() as stack, Spy(self.ded) as spy:
                for patch in (mock.patch.object(ap.LaunchRestore, n, side_effect=AssertionError(n)) for n in ("apply", "_write_copy", "_remove", "remove_marker")):
                    stack.enter_context(patch)
                final = rt.drive(c)
            found[name] = (final["row"], final["code"], final["alarm"], final["disposition"], final["paths"], spy.writes)
        c = self.probe_context(rt, prefix, "capture fails beside an outside write", {"producer": quiet})
        c.writer = Flaky(rt.a, ap.Stop("CAP_REACHED", "CAP_REACHED", 3))
        with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)), \
                mock.patch.object(ap, "outside_changes", return_value=["registry:Software\\Mod Organizer"]):
            final = rt.drive(c)
        found["capture fails beside an outside write"] = (final["row"], final["code"], final["alarm"], final["paths"], [r for r in final["reasons"] if r.startswith("CAPTURE")])
        c = self.probe_context(rt, prefix, "teardown unproven beside an outside write", {"producer": quiet, "close": {"cleanup_proven": False}})
        with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)), \
                mock.patch.object(ap, "outside_changes", return_value=["registry:Software\\Mod Organizer"]):
            final = rt.drive(c)
        found["teardown unproven beside an outside write"] = (final["row"], final["code"], final["alarm"], final["paths"], final["codes"])
        c = self.probe_context(rt, prefix, "native failure beside an outside write", {"producer": quiet, "run_raises": True})
        with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)),                 mock.patch.object(ap, "outside_changes", return_value=["registry:Software\\Mod Organizer"]):
            final = rt.drive(c)
        found["native failure beside an outside write"] = (final["row"], final["code"], final["alarm"], final["paths"], final["codes"])
        c = self.probe_context(rt, prefix, "outside census journal failure", {"producer": quiet})
        with mock.patch.object(rt, "formal_after", return_value={"status": "PASS"}), mock.patch.object(ap, "outside_census", side_effect=ap.Stop("AUTOPILOT_RUN_CHANGED")):
            try:
                rt.drive(c)
                found["outside census journal failure"] = "swallowed"
            except ap.Stop as exc:
                found["outside census journal failure"] = (exc.terminal, exc.code, exc.exit_code)
        for status in ("CHANGED", "UNVERIFIED"):
            c = self.probe_context(rt, prefix, "formal " + status, {"producer": quiet})
            with mock.patch.object(rt, "formal_after", return_value={"status": status}), mock.patch.object(ap, "instance_line", lambda root: str(self.ded)), \
                    contextlib.ExitStack() as stack, Spy(self.ded) as spy:
                for patch in (mock.patch.object(ap.LaunchRestore, name, side_effect=AssertionError(name)) for name in ("apply", "_write_copy", "_remove", "remove_marker")):
                    stack.enter_context(patch)
                final = rt.drive(c)
            found["formal " + status] = (final["row"], final["code"], final["terminal"], final["pre"]["row"], final["alarm"], final["disposition"], spy.writes)
        self.found.update(found)

    def assert_drive_failure_probes(self):
        f = self.found
        for name in ("run changed", "journal unusable", "marker invalid"):
            code = {"run changed": "AUTOPILOT_RUN_CHANGED", "journal unusable": "AUTOPILOT_JOURNAL_UNUSABLE", "marker invalid": "RUNTIME_MARKER_INVALID"}[name]
            self.assertEqual(f["capture " + name], ("stop", "HARD_STOP", code, 1), "ownership and journal integrity are never swallowed")
        for name, code in (("outside census fails", "CAP_REACHED"), ("outside census unreadable", "OSError")):
            self.assertEqual(f[name], ("R1b", "RUNTIME_OUTSIDE_WRITE", True, "RETAINED", ["UNKNOWN_OUTSIDE_STATE:" + code], []), name)
        self.assertEqual(f["capture fails beside an outside write"], ("R1b", "RUNTIME_OUTSIDE_WRITE", True, ["registry:Software\\Mod Organizer"], ["CAPTURE:CAP_REACHED"]),
                         "a capture that failed does not hide an outside write")
        self.assertEqual(f["native failure beside an outside write"], ("N4", "RUNTIME_NATIVE_INCOMPLETE", True, ["registry:Software\\Mod Organizer"], ["RUNTIME_OUTSIDE_WRITE"]),
                         "an unknown native outcome keeps the outside write and its alarm")
        self.assertEqual(f["outside census journal failure"], ("HARD_STOP", "AUTOPILOT_RUN_CHANGED", 1), "ownership and journal integrity are never swallowed by the outside census")
        self.assertEqual(f["teardown unproven beside an outside write"], ("S1", "RUNTIME_CLEANUP_UNPROVEN", True, ["registry:Software\\Mod Organizer"], ["RUNTIME_OUTSIDE_WRITE"]),
                         "a row decided before the classification keeps the outside write")
        self.assertEqual(f["capture budget"], ("row", "R5b", "RUNTIME_EVIDENCE_INVALID", ["CAPTURE:CAP_REACHED", "CAPTURE_FAILED"]),
                         "the facts that could not be listed are not the facts the classification uses")
        self.assertEqual(f["formal CHANGED"], ("S2", "FORMAL_SAVE_CHANGED", "HARD_STOP", "R1", True, "RETAINED", []))
        self.assertEqual(f["formal UNVERIFIED"], ("S2", "FORMAL_SAVE_PROTECTION_FAILED", "HARD_STOP", "R1", True, "RETAINED", []))

    # ------------------------------------------------------------------------------------------------------------ the one clean launch
    def test_a_clean_launch_end_to_end_with_every_probe(self):
        self.found, self.main_behaviour = {}, {}
        self.guard_watch()
        self.watch_audit_rows()
        self.original_ini = (self.ded / "ModOrganizer.ini").read_bytes()
        self.hook("prepare", before=self.prepare_probes, after=lambda rt, prefix, rel: setattr(self, "counters_after", dict(rt.a.counters)))
        self.hook("launch", before=self.launch_probes)
        self.hook("feedback", before=self.feedback_probes)
        result = self.pipeline(self.native(self.main_behaviour))
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"][-4:]],
                         [("audit", None, "TRIAL_INSTALLED_AUDITED", 0), ("runtime-prepare", None, "RUNTIME_PREPARED", 0), ("runtime", None, "LAUNCH_RECORDED", 0),
                          ("runtime-feedback", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3)])
        self.assertEqual(run["terminal"], "TRIAL_CODE_SIGNALS_ONLY")
        self.assertEqual(run["outcomes"][-1]["classification"]["kind"], "FAIL", "exit 3 is a terminal observation, never a PASS")
        self.assertTrue(result["finalized"], "the closure ran and released the run")
        # S5a-4c HAND-OFF: the closure is not restore-aware yet (PLAN section 4c). Its raw target observation compares the restored instance with the preimage by metadata and
        # finds it changed, so the RESULT of this run is the closure's HARD_STOP although the journal's last stage ended TRIAL_CODE_SIGNALS_ONLY (checked above). S5a-4c turns
        # this into (TRIAL_CODE_SIGNALS_ONLY, 3); the assertion is pinned here so that it cannot change unnoticed.
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_TARGET_CHANGED"))
        self.assertEqual(self.audit_rows and set(self.audit_rows), {True}, "a run that asked for a launch reads its audit row as Table A, in the stage and in the journal")
        self.assertEqual(len(self.audit_rows), 2)
        self.assert_prepare_probes()
        self.assert_clean_flow(run)
        self.assert_guard_mode()
        self.assert_probe_results()
        self.assert_feedback_probes()
        self.assert_restore_probes()
        self.assert_drive_failure_probes()
        self.assert_stage_checks(run)

    def assert_prepare_probes(self):
        f = self.found
        expect = {"DG1": ("STOPPED", "STOPPED", 3, None), "DG2": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, {"observed_launch": "CONSENT_NOT_GRANTED"}),
                  "DG2 policy": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, {"observed_launch": "synthetic"}),
                  "DG2 consent": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, {"observed_launch": "synthetic"}),
                  "DG2 rule bound to another document": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, {"observed_launch": "synthetic"}),
                  "DG2 rule document changed": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, {"observed_launch": "synthetic"}),
                  "DG3": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4, None), "DG4": ("DEFER", "STEAM_NOT_RUNNING", 4, None), "DG4b": ("DEFER", "RUNTIME_SESSION_LOCKED", 4, None),
                  "DG5 missing": ("HARD_STOP", "RUNTIME_PREAUDIT_TIMING_MISSING", 1, None), "DG6": ("CAP_REACHED", "CAP_REACHED", 3, {"bound": "preaudit_seconds", "limit": 600}),
                  "DG6 limit": "passed", "DG7": ("HARD_STOP", "RUNTIME_ENVIRONMENT_TOO_LARGE", 1, None), "DG8 refusal": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1, None),
                  "DG8 differs": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1, None), "DG8b": ("HARD_STOP", "RUNTIME_SEED_INI_CHANGED", 1, None),
                  "DG9": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1, None), "DG9 rows": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1, None),
                  "DG10": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1, None)}
        for name in ("zero", "negative", "text", "bool", "extra", "a day and a millisecond"):
            expect["DG5 " + name] = ("HARD_STOP", "RUNTIME_PREAUDIT_TIMING_MISSING", 1, None)
        for name, want in expect.items():
            with self.subTest(probe=name):
                self.assertEqual(f.get(name), want)
        self.assertEqual(f["prepare | events"], [], "no probe of runtime-prepare reached a native session")

    def assert_clean_flow(self, run):
        rows = {r["stage"]: r for r in run["outcomes"]}
        prepared_rel, launched_rel, feedback_rel = rows["runtime-prepare"]["evidence"], rows["runtime"]["evidence"], rows["runtime-feedback"]["evidence"]
        prepared, outcome, feedback = self.artifact(prepared_rel), self.artifact(launched_rel), self.artifact(feedback_rel)
        plan_raw = (self.run / prepared["files"]["plan"]).read_bytes()
        plan, launched = json.loads(plan_raw), launched_rel.rsplit("/", 1)[0]
        self.assertEqual(self.events, ["acquire", "pin", "run", "recheck", "close"])
        # the command: exactly the frozen plan, with the F-2b-1 environment and the budget of the plan
        self.assertEqual((self.argv, self.env), (plan["argv"], plan["env"]))
        self.assertEqual(self.argv[-8:], ["-TrialAutomatedInputs", plan["pins"][2]["path"], "-PreauditTimeoutSec", "600", "-ObserveSec", "120", "-NoVision", "-KeepLogs"])
        self.assertEqual(self.argv[self.argv.index("-ProfileName") + 1], prepared["profile"])
        self.assertEqual(self.env["MODOPS_AUTOPILOT_MO2_ROOT"], str(self.ded), "the producer's children find the dedicated root (hand-off F-2b-1), not by inheritance")
        self.assertEqual((self.env["MODOPS_MO2_ROOT"], self.env["MODOPS_QA_IDLE_S"], self.env["PSModulePath"]), (str(self.ded), "600", None))
        self.assertEqual(self.env["MODOPS_FORMAL_SAVES_BASELINE"], self.argv[self.argv.index("-FormalSavesBaseline") + 1])
        self.assertEqual(self.run_limits, {"timeout_seconds": 1800, "stdout_limit": 65536, "stderr_limit": 65536, "settle_seconds": 15})
        self.assertEqual((self.pin_limits["deadline_seconds"], self.pin_limits["per_file_limit"], self.pin_limits["total_limit"]),
                         (60, self.real.HARD_PIN_FILE_LIMIT, self.real.HARD_PIN_TOTAL_LIMIT))
        self.assertEqual([e["label"] for e in self.pins], ["formal_baseline", "receipt", "launch_inputs"])
        for entry, pin in zip(self.pins, plan["pins"]):
            raw = Path(entry["path"]).read_bytes()
            self.assertEqual((entry["path"], entry["size"], entry["sha256"], (pin["bytes"], pin["sha256"])), (pin["path"], len(raw), sha(raw), (len(raw), sha(raw))))
        self.assertEqual(self.binding_checks, [[None, "SESSION_FOREIGN", "OUTCOME_MISSING"]], "the producer's own session is bound; another session and a finished run are not")
        # the launch inputs and where the run marker lies (the producer finds the run folder from them)
        inputs = self.artifact(prepared["files"]["launch_inputs"])
        self.assertIsNone(modops.qa_automated_inputs_problem(inputs))
        self.assertEqual(inputs["autonomy"], {"policy_sha256": sha(ap.canonical(self.policy)), "consent_sha256": "c" * 64, "rule_sha256": modops.EXEMPTION_RULE_SHA256})
        self.assertEqual(inputs["dedicated"]["root"], str(self.ded))
        inputs_path, out_dir = Path(plan["pins"][2]["path"]), Path(plan["out_dir"])
        ancestors = [d for d in itertools.islice(inputs_path.parents, 8) if (d / ap.RUN_MARKER).is_file() and (d / ap.RUN_MARKER).read_bytes() == ap.RUN_MARKER_BYTES]
        self.assertEqual([os.path.normcase(str(d)) for d in ancestors], [os.path.normcase(str(self.run.resolve()))])
        self.assertTrue(os.path.normcase(str(out_dir)).startswith(os.path.normcase(str(self.run.resolve())) + os.sep))
        self.assertLessEqual(len(str(out_dir)), ap.OUT_DIR_LIMIT)
        # the acyclic construction (ASTRA-2): the plan is the bytes the intent bound, the marker is its descriptor plus its digest
        self.assertEqual(ap.marker_from_plan(plan_raw), dict(plan["marker_descriptor"], launch_plan_sha256=sha(plan_raw)))
        self.assertEqual((outcome["launch_plan_sha256"], outcome["marker_descriptor"], outcome["session"]), (sha(plan_raw), plan["marker_descriptor"], plan["session"]))
        self.assertEqual((self.ded / "modops" / "launch-restore-pending.json").exists(), False)
        # the restore: back to the snapshot, the marker removed last, the record bound
        self.assertEqual((self.ded / "ModOrganizer.ini").read_bytes(), self.original_ini)
        self.assertFalse((self.ded / "logs").exists() or (self.ded / "overwrite").exists())
        after = sorted(str(p.relative_to(self.ded)) for p in self.ded.rglob("*"))
        self.assertEqual(after, [n for n in self.names_before if not n.endswith(".install-new-modlist.lock")])
        record_raw = (self.run / launched / "restore-record.json").read_bytes()
        record = json.loads(record_raw)
        self.assertIsNone(ap.LaunchRestore.record_problem(record))
        self.assertEqual(outcome["restore_record_sha256"], sha(record_raw))
        self.assertIn("ModOrganizer.ini", [r["path"] for r in record["restored"]])
        self.assertLessEqual({"logs", "overwrite"}, {r["path"] for r in record["removed"]})
        self.assertIsNone(ap.runtime_outcome_problem(outcome))
        self.assertEqual((outcome["marker_disposition"], outcome["pre_restore"], outcome["facts"]),
                         ("REMOVED_AFTER_VERIFIED_RESTORE", {"table": "F", "row": "F9", "code": "TRIAL_CODE_SIGNALS_ONLY"},
                          {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False}))
        self.assertTrue((self.run / launched / "evidence" / "logs" / "mo_interface.log").is_file(), "the new log was imported as evidence before it was deleted")
        # Table F twice, the merge and the protection log
        self.assertEqual((self.run / launched / "table-f.json").read_bytes(), (self.run / feedback_rel).parent.joinpath("table-f-again.json").read_bytes())
        self.assertEqual(feedback["merged"], {"terminal": "TRIAL_CODE_SIGNALS_ONLY", "code": "TRIAL_CODE_SIGNALS_ONLY", "exit": 3, "details": None})
        seen = [(p["stage"], p["when"], p["status"]) for p in run["protections"]]
        for want in (("runtime", "before_launch", "PASS"), ("runtime", "launch", "PASS"), ("runtime-feedback", "completion", "PASS")):
            self.assertIn(want, seen)
        timing = self.artifact(next(f["path"] for f in run["files"] if f["path"].endswith(ap.AUDIT_TIMING_NAME)))
        self.assertEqual(list(timing), ["elapsed_ms"])
        self.assertTrue(0 < timing["elapsed_ms"] <= 86400000)
        spent = self.counters_after["disk_bytes"] - self.counters_before["disk_bytes"]
        self.assertTrue(prepared["reserve"] <= spent < prepared["reserve"] + (1 << 20), "runtime-prepare charges the allowance of the post-launch documents once, before any marker")
        self.assertEqual([e[0] for e in FakeGuard.log], ["acquire", "release"], "the recovery guard is held from before the marker until the closure")
        self.assertEqual(FakeGuard.held, set())

    def assert_guard_mode(self):
        self.assertEqual(self.ordinary, [], "no ordinary cooperative guard ran between the marker and the end of the outcome assessment")
        self.assertIn((False, True), self.guarded, "post_launch_check verified the marker while it existed")
        self.assertIn((True, False), self.guarded, "after the verified removal it validated the restore record and the marker's absence")
        self.assertFalse({(False, False), (True, True)} & set(self.guarded))

    def assert_probe_results(self):
        f = self.found
        pre = {"DG2": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, {"observed_launch": "CONSENT_NOT_GRANTED"}, []), "N1": ("DEFER", "RUNTIME_JOB_BUSY", 4, None, ["acquire"]),
               "N3": ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", 1, None, ["acquire"]), "DG3": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4, None, ["acquire", "close"]),
               "DG4": ("DEFER", "STEAM_NOT_RUNNING", 4, None, ["acquire", "close"]), "DG4b": ("DEFER", "RUNTIME_SESSION_LOCKED", 4, None, ["acquire", "close"]),
               "DG9": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1, None, ["acquire", "close"])}
        for name, row in (("step 1 consent withdrawn", "DG2"), ("N1 job exists", "N1"), ("N3 job namespace", "N3"), ("DG3 guarded process", "DG3"),
                          ("DG3 census incomplete", "DG3"), ("DG3 owner activity", "DG3"), ("DG4 steam", "DG4"), ("DG4b locked", "DG4b"), ("DG9 target changed", "DG9"),
                          ("N1 recovery guard held", "N1"), ("DG9 trial changed since the snapshot", "DG9")):
            with self.subTest(probe=name):
                *want, events = pre[row]
                self.assertEqual(f[name], tuple(want))
                self.assertEqual((f[name + " | events"], f[name + " | marker"], f[name + " | held"]),
                                 (["acquire", "close"] if name == "N1 recovery guard held" else events, False, []), "no marker, no process and no guard is left behind")
        for tag, (options, want) in CLASSIFY.items():
            with self.subTest(classify=tag):
                self.assertEqual(f["classification"][tag], want)
        for tag, (alarm, codes, paths, held) in DETAIL.items():
            with self.subTest(detail=tag):
                pre = self.pres[tag][0]
                fill = lambda text: text.replace("{name}", f["profile"])
                self.assertEqual((pre["alarm"], pre["codes"], pre["paths"]), (alarm, codes, [fill(p) for p in paths]))
                self.assertEqual([r.split(":", 1)[0] for r in pre["reasons"][1:]], held, "one reason per held row, in Table F's order (after the table's own)")
        for tag in NXM_CODE_TAGS:  # a row of safety that outranks an unresolved box still names the box in its codes
            with self.subTest(nxm_code=tag):
                self.assertIn("RUNTIME_MO2_STARTUP_DIALOG", self.pres[tag][0]["codes"], tag)
        alarmed = {tag for tag, (options, want) in CLASSIFY.items() if want[1] in ("F0", "F1", "F2", "F3", "R1b") or DETAIL.get(tag, (False,))[0]}
        self.assertGreaterEqual(len(alarmed), 20)
        self.assertEqual({tag for tag, alarm in f["alarms"].items() if alarm}, alarmed, "the alarm: a crash, an unproven instance, Steam in the job, a formal save or an outside write")
        blocker = lambda row, code, alarm=False, pre_row=None: (row, code, "HARD_STOP", 1, "RETAINED", alarm, [], pre_row or row)
        for case, want in {"regression": blocker("F10", "RUNTIME_REGRESSION"), "malformed evidence": blocker("R5b", "RUNTIME_EVIDENCE_INVALID"),
                           "crash": blocker("F2", "RUNTIME_CRASH", True), "native incomplete": blocker("R2", "RUNTIME_NATIVE_INCOMPLETE"),
                           "formal protection failure": blocker("S2", "FORMAL_SAVE_PROTECTION_FAILED", True, "F9"), "formal change": blocker("S2", "FORMAL_SAVE_CHANGED", True, "F9"),
                           "teardown unproven": ("S1", "RUNTIME_CLEANUP_UNPROVEN", "ROLLBACK_FAILED", 5, "RETAINED", True, [], "F9"),
                           "crash dump beside R7": blocker("F2", "RUNTIME_CRASH", True), "crash dump beside R8 session locked": blocker("F2", "RUNTIME_CRASH", True),
                           "crash dump beside a startup refusal": blocker("F2", "RUNTIME_CRASH", True),
                           "startup refusal beside an owned remaining process": blocker("F5", "RUNTIME_PROCESSES_REMAINING"),
                           "startup refusal beside an entry the partition does not explain": blocker("F4", "RUNTIME_MEMBERSHIP_UNKNOWN"),
                           "trial change beside R7": blocker("F7b", "RUNTIME_TRIAL_PROFILE_CHANGED"),
                           "outside write": blocker("R1b", "RUNTIME_OUTSIDE_WRITE", True)}.items():
            with self.subTest(settle=case):
                self.assertEqual(f["settle " + case], want, "a blocker publishes its evidence, restores nothing and writes nothing to the instance")
        self.assertEqual(f["settle control"], ("S3", "RUNTIME_RESTORE_BLOCKED", "RETAINED"), "a clean row does reach the engine's marker check")
        record = {"rel": self.found_prefix + "/restore-record.json", "sha256": "a" * 64}
        self.assertEqual(f["settle S7 problem=None"], ("F9", "TRIAL_CODE_SIGNALS_ONLY", "REMOVED", "a" * 64, "F9", record, None), "restored and verified: the launch row stands")
        self.assertEqual(f["settle S7 problem=RESTORED_STATE_DIFFERS"], ("R6", "AUTOPILOT_TARGET_CHANGED", "REMOVED", "a" * 64, "F9", record, ["RESTORED_STATE_DIFFERS"]),
                         "R6: the verification of the published record disagrees; the marker is already gone, and the problem code is kept as a reason")
        drives = {"pin drift": ("N2", "AUTOPILOT_INPUTS_CHANGED", "HARD_STOP"), "pin refused": ("N3", "RUNTIME_NATIVE_REFUSED", "HARD_STOP"),
                  "run refused": ("N3", "RUNTIME_NATIVE_REFUSED", "HARD_STOP"), "run raises": ("N4", "RUNTIME_NATIVE_INCOMPLETE", "HARD_STOP"),
                  "recheck raises": ("N4", "RUNTIME_NATIVE_INCOMPLETE", "HARD_STOP"), "pins changed": ("N4", "RUNTIME_NATIVE_INCOMPLETE", "HARD_STOP"),
                  "close raises": ("S1", "RUNTIME_CLEANUP_UNPROVEN", "ROLLBACK_FAILED"), "timed out": ("R2", "RUNTIME_NATIVE_INCOMPLETE", "HARD_STOP"),
                  "teardown unproven": ("S1", "RUNTIME_CLEANUP_UNPROVEN", "ROLLBACK_FAILED"), "clean": ("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP"),
                  "regression": ("F10", "RUNTIME_REGRESSION", "HARD_STOP"), "malformed": ("R5b", "RUNTIME_EVIDENCE_INVALID", "HARD_STOP"),
                  "early owner refusal": ("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP")}
        for name, (row, code, terminal) in drives.items():
            with self.subTest(drive=name):
                self.assertEqual(f["drive " + name], (row, code, terminal, "RETAINED", []))
        self.assertEqual(f["drive pin drift, instance differs"], ("N2b", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5))
        for fact in ("stop_seen", "owner_seen", "deadline_exceeded"):
            with self.subTest(crash_and=fact):
                returned, stop, disposition, seen, first, row, alarm, alarm_codes = f["finish crash + " + fact]
                self.assertEqual((returned, stop[:4], disposition, seen, first, row, alarm, alarm_codes),
                                 (None, ("HARD_STOP", "RUNTIME_CRASH", 1, None), "RETAINED", True, "RUNTIME_CRASH", "F2", True, ["RUNTIME_CRASH"]), "the alarm is a field of the document")
                self.assertTrue(stop[4].endswith("/runtime-outcome.json"))
        self.assertEqual(f["finish crash + all three"], ("HARD_STOP", "RUNTIME_CRASH", 1, None), "a crash is never yielded to STOPPED, a DEFER or CAP_REACHED")
        limit = self.policy["caps"]["stage_wall_seconds"]
        for name, want in {"nothing": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4, None), "stop": ("STOPPED", "STOPPED", 3, None),
                           "deadline": ("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": limit}), "owner": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4, None),
                           "stop and deadline": ("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": limit})}.items():
            self.assertEqual(f["finish R7 + " + name], want)
        for name in ("F9", "F9 + stop", "F6"):  # a clean launch row ends the stage non-terminal; the facts are merged at the feedback row
            returned, stop, disposition, restore = f["finish " + name]
            self.assertTrue(returned.endswith("/runtime-outcome.json") and stop is None, name)
            self.assertEqual((disposition, restore), ("REMOVED_AFTER_VERIFIED_RESTORE", "a" * 64))
        for name in ("stop", "deadline", "owner"):
            self.assertEqual(f["finish R2 + " + name], ("HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", 1, None), "a native failure is never yielded to a fact")
        for name, disposition in (("that kept its marker", "RETAINED"), ("that is another row", "REMOVED_AFTER_VERIFIED_RESTORE")):
            self.assertEqual(f["finish F9 " + name], (("HARD_STOP", "AUTOPILOT_EVIDENCE_INVALID", 1, None), True, disposition, {"table": "F", "row": "F9", "code": "TRIAL_CODE_SIGNALS_ONLY"},
                                                      False, "TRIAL_CODE_SIGNALS_ONLY", None), "a row cannot call itself clean without the restored launch row, and its document is written first")
        self.assertEqual(f["finish R1b"], (("HARD_STOP", "RUNTIME_OUTSIDE_WRITE", 1, None), True, ["RUNTIME_OUTSIDE_WRITE"], "RETAINED", None))
        self.assertEqual(f["finish R9"], (("HARD_STOP", "RUNTIME_BINDING_FAILED", 1, None), False, []))
        self.assertEqual(f["finish F9 whose restore failed"], ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", 5, None))
        self.assertEqual(f["finish R6 after a verified restore"], ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1, None))

    # ------------------------------------------------------------------------------------------------------------ the runs that end before or after the launch in another way
    def watch_audit_rows(self):
        """The launch_follows each evaluation of the audit row was given (the stage's own read-back and the journal's)."""
        real, self.audit_rows = ap.autopilot_outcome, []

        def spy(artifacts, result_rel, **kwargs):
            out = real(artifacts, result_rel, **kwargs)
            if out["stage"] == "audit":
                self.audit_rows.append(kwargs.get("launch_follows"))
            return out
        patch = mock.patch.object(ap, "autopilot_outcome", spy)
        patch.start()
        self.addCleanup(patch.stop)

    def watch_writes(self, behaviour, then=None):
        """A write spy on the instance from the producer's teardown (the native close) until post-launch guard mode ends: the restore engine's window."""
        spy = Spy(self.ded)
        self.addCleanup(spy.stack.close)

        def after_close(session):
            if then is not None:
                then(session)
            spy.__enter__()
        behaviour["after_close"] = after_close
        self.on_leave.append(lambda: spy.__exit__(None, None, None))
        return spy

    def assert_marker_kept(self, result):
        """ASTRA-5 end to end: the marker is the plan's own, finalized-bound to the run's own session, and the next run is refused by U1."""
        raw, plan = self.prepared_plan()
        marker = ap.LaunchRestore.read_marker(self.ded)
        self.assertEqual(marker, ap.marker_from_plan(raw))
        self.assertIsNone(ap.LaunchRestore.binding_problem(self.run, marker, session=plan["session"], mode="finalized", root=self.ded))
        self.assertEqual(FakeGuard.held, set(), "the recovery guard is released with the session and the run")
        second = self.run_entry(run=self.root / "second-run")
        self.assertEqual((second["terminal"], second["code"]), ("HARD_STOP", "AUTOPILOT_LAUNCH_RESTORE_PENDING"), "U1: a pending marker refuses every new run")

    def test_a_crash_with_a_stop_a_guarded_process_and_the_deadline_is_a_hard_stop_that_keeps_the_marker(self):
        self.guard_watch()
        stop, behaviour = self.run / "STOP", {}

        def crashing(session):
            stop.write_bytes(b"")  # (a) the STOP file appears during the launch
            return self.producer(result={"crash_logs": ["crash-1.log"]})(session)
        behaviour["producer"] = crashing
        owner = mock.patch.object(ap, "owner_processes", return_value=["ModOrganizer.exe"])  # (b) an owner process appears once the launch's own are gone
        spy = self.watch_writes(behaviour, then=lambda session: owner.start())
        self.on_leave.append(owner.stop)
        self.addCleanup(owner.stop)
        self.hook("settle", before=lambda rt, *args: setattr(rt.j, "_deadline", time.monotonic() - 1))  # (c) the stage deadline has passed
        result = self.pipeline(self.native(behaviour))
        run = self.journal_doc()
        rows = [(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]]
        self.assertEqual(rows[-2:], [("runtime-prepare", None, "RUNTIME_PREPARED", 0), ("runtime", "HARD_STOP", "RUNTIME_CRASH", 1)],
                         "a crash is never yielded to STOPPED, a DEFER or CAP_REACHED, and runtime-feedback never runs")
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "RUNTIME_CRASH"))
        self.assertEqual(run["terminal"], "HARD_STOP")
        launched = run["outcomes"][-1]["evidence"]
        outcome = self.artifact(launched)
        self.assertEqual((outcome["marker_disposition"], outcome["restore_record_sha256"], outcome["facts"], outcome["codes"][0], outcome["pre_restore"]["row"]),
                         ("RETAINED", None, {"stop_seen": True, "owner_seen": True, "deadline_exceeded": True}, "RUNTIME_CRASH", "F2"))
        table_f = self.artifact(launched.rsplit("/", 1)[0] + "/table-f.json")
        self.assertEqual((table_f["row"], table_f["code"], table_f["alarm"]), ("F2", "RUNTIME_CRASH", True), "a crash raises the alarm")
        self.assertFalse((self.run / launched.rsplit("/", 1)[0] / "restore-record.json").exists())
        self.assertEqual(spy.writes, [], "a blocker writes nothing to the instance: no restore, no marker removal")
        self.assertEqual(self.events, ["acquire", "pin", "run", "recheck", "close"])
        self.assertEqual(self.ordinary, [], "no ordinary cooperative guard raised or ran meanwhile: STOP, owner activity and the deadline are facts")
        self.assertTrue((self.ded / "ModOrganizer.ini").read_bytes().endswith(b"[Launched]\nvalue=1\n"), "the launch's own changes stay for the owner to see")
        self.assert_marker_kept(result)

    def test_a_consent_changed_between_prepare_and_runtime_is_autonomy_disabled_before_any_job_or_marker(self):
        """The wrapper of a runtime stage reads the authorization before its bindings: a changed consent is DG2 (AUTONOMY_DISABLED), not the generic bindings mismatch."""
        self.guard_watch()
        real_stage, patches = ap.DownloadsDriver.stage, []

        def stage(d, name, *args, **kwargs):
            if name != "runtime":
                return real_stage(d, name, *args, **kwargs)
            before = pipe.autonomy.status.side_effect  # runtime-prepare has completed: the owner rewrites the consent now
            patches.extend([mock.patch.object(pipe.autonomy, "status", side_effect=lambda: dict(before(), consent_sha256="d" * 64)),
                            mock.patch.object(pipe.autonomy, "load_consent", return_value={"consent_sha256": "d" * 64})])
            for patch in patches:
                patch.start()
                self.addCleanup(patch.stop)
            try:
                return real_stage(d, name, *args, **kwargs)
            finally:  # the stage has decided; the closure then sees the consent the run was created with (a consent that stays changed is the closure's own INPUTS_CHANGED)
                for patch in patches:
                    patch.stop()
        with mock.patch.object(ap.DownloadsDriver, "stage", stage):
            result = self.pipeline()
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-2:],
                         [("runtime-prepare", None, "RUNTIME_PREPARED", 0), ("runtime", "AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3)])
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("AUTONOMY_DISABLED", 3, "AUTONOMY_DISABLED"))
        self.assertEqual(self.events, [], "no job was acquired")
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists())
        self.assertEqual(FakeGuard.log, [])

    def test_a_guarded_process_before_the_marker_defers_and_leaves_no_marker_and_no_job(self):
        self.guard_watch()
        before = {}
        self.hook("launch", before=lambda rt, prefix: (before.update(self.instance_tree()), self.matches.append({"name": "SkyrimSE.exe", "pid": 9})))
        result = self.pipeline()
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-2:],
                         [("runtime-prepare", None, "RUNTIME_PREPARED", 0), ("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE", 4)])
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("DEFER", 4, "RUNTIME_OWNER_ACTIVE"))
        self.assertEqual(self.events, ["acquire", "close"], "the job was acquired and closed again; no pin and no producer")
        reason = self.artifact(run["outcomes"][-1]["evidence"])
        self.assertTrue(run["outcomes"][-1]["evidence"].endswith("/runtime-reason.json"))
        self.assertEqual((reason["schema"], reason["row"], reason["code"], reason["reasons"], reason["codes"], reason["paths"]),
                         (ap.REASON_SCHEMA, "DG3", "RUNTIME_OWNER_ACTIVE", ["OWNER_PROCESS_BEFORE_MARKER"], [], []), "the variable reasons are a listed document")
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists())
        self.assertEqual(FakeGuard.log, [], "the recovery guard is taken only after the pre-marker checks")
        self.assertEqual(self.instance_tree(), before, "the instance is untouched")
        self.assertEqual(self.ordinary, [])

    def test_the_producer_refusing_for_an_active_owner_is_a_clean_defer_with_the_instance_restored(self):
        self.guard_watch()
        before = {}
        self.hook("launch", before=lambda rt, prefix: before.update(self.instance_tree()))
        behaviour = {"producer": self.producer(touch=False, variant="early-owner")}
        self.watch_writes(behaviour)
        result = self.pipeline(self.native(behaviour))
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-2:],
                         [("runtime-prepare", None, "RUNTIME_PREPARED", 0), ("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE", 4)])
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("DEFER", 4, "RUNTIME_OWNER_ACTIVE"))
        outcome = self.artifact(run["outcomes"][-1]["evidence"])
        self.assertEqual((outcome["marker_disposition"], outcome["pre_restore"]["row"]), ("REMOVED_AFTER_VERIFIED_RESTORE", "R7"))
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists(), "the marker was removed after the verified restore")
        self.assertEqual(self.instance_tree(), before, "restored: the instance is what the snapshot was")
        self.assertEqual(self.ordinary, [])
        self.assertEqual(FakeGuard.held, set())

    def test_a_producer_that_timed_out_with_a_proven_forced_cleanup_is_native_incomplete_and_nothing_is_restored(self):
        self.guard_watch()
        behaviour = {"outcome": TIMED_OUT}
        spy = self.watch_writes(behaviour)
        result = self.pipeline(self.native(behaviour))
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-1:], [("runtime", "HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", 1)])
        self.assertEqual((result["terminal"], result["code"]), ("HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE"))
        outcome = self.artifact(run["outcomes"][-1]["evidence"])
        self.assertEqual((outcome["marker_disposition"], outcome["pre_restore"]["row"], outcome["restore_record_sha256"]), ("RETAINED", "R2", None))
        self.assertEqual(spy.writes, [])
        self.assert_marker_kept(result)

    # ------------------------------------------------------------------------------------------------------------ the read-back of the three stages (internal_outcome)
    def assert_stage_checks(self, run):
        """The closed read-back of the three stages' evidence (runtime_prepared_check, runtime_outcome_check, runtime_feedback_check) over a clone of the finished run's
        files with one edit at a time: the derived row is the one section 4.6 gives, and every deviation is AUTOPILOT_EVIDENCE_INVALID."""
        rows = {r["stage"]: r for r in run["outcomes"]}
        prepared_rel, launched_rel, feedback_rel = (rows[s]["evidence"] for s in ("runtime-prepare", "runtime", "runtime-feedback"))
        caps, invalid = ap.effective_caps(self.policy["caps"], None), ("HARD_STOP", "AUTOPILOT_EVIDENCE_INVALID", 1, None)
        launched_dir = launched_rel.rsplit("/", 1)[0]

        def check(stage, rel, edit=None, files=None):
            edits = {}
            if edit is not None:
                doc = copy.deepcopy(self.artifact(rel))
                edit(doc)
                edits[rel] = ap.canonical(doc)
            for path, change in (files or {}).items():
                edits[path] = change((self.run / path).read_bytes())
            store = CloneStore(self.run, run["files"], caps, edits)
            try:
                out = ap.internal_outcome(store, stage, rel)
            except ap.Stop as exc:
                return exc.terminal, exc.code, exc.exit_code, exc.details
            return out["terminal"], out["code"], out["exit"]

        def edited(raw, edit):
            doc = json.loads(raw)
            edit(doc)
            return ap.canonical(doc)
        feedback = self.artifact(feedback_rel)
        limit = caps["stage_wall_seconds"]
        merged = lambda t, c, e, d=None: (lambda doc: doc.update(merged={"terminal": t, "code": c, "exit": e, "details": d}))

        def facts(stop=False, owner=False, deadline=False):
            return lambda doc: doc.update(facts={"stop_seen": stop, "owner_seen": owner, "deadline_exceeded": deadline})

        def both(*edits):
            return lambda doc: [edit(doc) for edit in edits]
        outcome_sha = lambda change: sha(edited((self.run / launched_rel).read_bytes(), change))
        cases = {  # runtime-feedback: STOP, the deadline and owner activity are merged over the clean row by section 4.6, and nothing else may differ
            "feedback as written": (feedback_rel, "runtime-feedback", None, None, ("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3)),
            "STOP over F9": (feedback_rel, "runtime-feedback", both(facts(stop=True), merged("STOPPED", "STOPPED", 3)), None, ("STOPPED", "STOPPED", 3, None)),
            "owner over F9": (feedback_rel, "runtime-feedback", both(facts(owner=True), merged("DEFER", "RUNTIME_OWNER_INTERFERED", 4)), None,
                              ("DEFER", "RUNTIME_OWNER_INTERFERED", 4, None)),
            "deadline over F9": (feedback_rel, "runtime-feedback", both(facts(deadline=True), merged("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": limit})),
                                 None, ("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": limit})),
            "STOP and deadline": (feedback_rel, "runtime-feedback", both(facts(stop=True, deadline=True), merged("CAP_REACHED", "CAP_REACHED", 3,
                                                                                                                {"bound": "stage_wall_seconds", "limit": limit})),
                                  None, ("CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": limit})),
            "STOP not merged": (feedback_rel, "runtime-feedback", facts(stop=True), None, invalid),
            "merged without the fact": (feedback_rel, "runtime-feedback", merged("STOPPED", "STOPPED", 3), None, invalid),
            "merged exit": (feedback_rel, "runtime-feedback", merged("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 4), None, invalid),
            "merged details": (feedback_rel, "runtime-feedback", merged("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3, {"x": 1}), None, invalid),
            "facts that shrink": (feedback_rel, "runtime-feedback", lambda doc: doc["runtime_outcome"].update(sha256=outcome_sha(lambda o: o["facts"].update(stop_seen=True))),
                                  {launched_rel: lambda raw: edited(raw, lambda o: o["facts"].update(stop_seen=True))}, invalid),
            "facts not a bool": (feedback_rel, "runtime-feedback", lambda doc: doc["facts"].update(stop_seen=1), None, invalid),
            "an extra key": (feedback_rel, "runtime-feedback", lambda doc: doc.update(extra=1), None, invalid),
            "another schema": (feedback_rel, "runtime-feedback", lambda doc: doc.update(schema="modops.autopilot-runtime-feedback.v0"), None, invalid),
            "table F again differs": (feedback_rel, "runtime-feedback", None, {feedback["table_f_again"]["path"]: lambda raw: raw + b" "}, invalid),
            "table F again differs, with its binding updated": (feedback_rel, "runtime-feedback",
                                                                lambda doc: doc["table_f_again"].update(sha256=sha((self.run / feedback["table_f_again"]["path"]).read_bytes() + b" ")),
                                                                {feedback["table_f_again"]["path"]: lambda raw: raw + b" "}, invalid),
            "table F differs from the outcome's row": (feedback_rel, "runtime-feedback", None,
                                                       {launched_dir + "/table-f.json": lambda raw: edited(raw, lambda t: t.update(row="F6"))}, invalid),
            # runtime: LAUNCH_RECORDED needs a clean launch row, the removed marker after a verified restore, the restore record and the plan it names
            "outcome as written": (launched_rel, "runtime", None, None, (None, "LAUNCH_RECORDED", 0)),
            "marker retained": (launched_rel, "runtime", lambda doc: doc.update(marker_disposition="RETAINED"), None, invalid),
            "a crash row": (launched_rel, "runtime", lambda doc: doc["pre_restore"].update(row="F2", code="RUNTIME_CRASH"), None, invalid),
            "a not-started row": (launched_rel, "runtime", lambda doc: doc["pre_restore"].update(table="R", row="R7", code="RUNTIME_OWNER_ACTIVE"), None, invalid),
            "a forged crash that calls itself clean": (launched_rel, "runtime", lambda doc: doc["pre_restore"].update(row="F2", code="RUNTIME_CRASH"),
                                                       {launched_dir + "/table-f.json": lambda raw: edited(raw, lambda t: t.update(row="F2", code="RUNTIME_CRASH"))}, invalid),
            "another restore record": (launched_rel, "runtime", lambda doc: doc.update(restore_record_sha256="0" * 64), None, invalid),
            "no restore record": (launched_rel, "runtime", lambda doc: doc.update(restore_record_sha256=None), None, invalid),
            "another plan": (launched_rel, "runtime", lambda doc: doc.update(launch_plan_sha256="0" * 64), None, invalid),
            "another descriptor": (launched_rel, "runtime", lambda doc: doc["marker_descriptor"].update(root_id=["1", "2"]), None, invalid),
            "another session": (launched_rel, "runtime", lambda doc: doc.update(session="f" * 32), None, invalid),
            "facts not a bool outcome": (launched_rel, "runtime", lambda doc: doc["facts"].update(owner_seen="no"), None, invalid),
            "table F not clean": (launched_rel, "runtime", None, {launched_dir + "/table-f.json": lambda raw: edited(raw, lambda t: t.update(clean=False))}, invalid),
            "table F another code": (launched_rel, "runtime", None, {launched_dir + "/table-f.json": lambda raw: edited(raw, lambda t: t.update(code="RUNTIME_CRASH"))}, invalid),
            "an extra key outcome": (launched_rel, "runtime", lambda doc: doc.update(extra=1), None, invalid),
            "an outcome without the alarm fields": (launched_rel, "runtime", lambda doc: (doc.pop("alarm"), doc.pop("alarm_codes")), None, invalid),
            "an alarm on a clean launch row": (launched_rel, "runtime", lambda doc: doc.update(alarm=True), None, invalid),
            "an alarm code on a clean launch row": (launched_rel, "runtime", lambda doc: doc.update(alarm=True, alarm_codes=["RUNTIME_CRASH"]), None, invalid),
            "an alarm code that is none": (launched_rel, "runtime", lambda doc: doc.update(alarm=True, alarm_codes=["X"]), None, invalid),
            # runtime-prepare: the plan, the snapshot, the rows and the launch inputs agree
            "prepared as written": (prepared_rel, "runtime-prepare", None, None, (None, "RUNTIME_PREPARED", 0)),
            "another prepared schema": (prepared_rel, "runtime-prepare", lambda doc: doc.update(schema="x"), None, invalid),
            "no profile": (prepared_rel, "runtime-prepare", lambda doc: doc.update(profile=""), None, invalid),
            "malformed iid": (prepared_rel, "runtime-prepare", lambda doc: doc.update(iid="xyz"), None, invalid),
            "another prepared session": (prepared_rel, "runtime-prepare", lambda doc: doc.update(session="e" * 32), None, invalid),
            "no reserve": (prepared_rel, "runtime-prepare", lambda doc: doc.update(reserve=0), None, invalid),
            "an unbounded reserve": (prepared_rel, "runtime-prepare", lambda doc: doc.update(reserve=(1 << 34) + 1), None, invalid),
            "a file elsewhere": (prepared_rel, "runtime-prepare", lambda doc: doc["files"].update(plan="stages/00001-preflight/launch-plan.json"), None, invalid),
            "an extra prepared key": (prepared_rel, "runtime-prepare", lambda doc: doc.update(extra=1), None, invalid),
        }
        prepared = self.artifact(prepared_rel)
        for name, key in (("plan", "plan"), ("rows", "rows"), ("manifest", "manifest"), ("launch inputs", "launch_inputs"), ("snapshot bundle", "bundle")):
            change = (lambda raw: raw + b" ") if key == "bundle" else (lambda raw: edited(raw, lambda d: d.append("x") if isinstance(d, list) else d.update(x=1)))
            cases[f"a changed {name}"] = (prepared_rel, "runtime-prepare", None, {prepared["files"][key]: change}, invalid)
        for name, (rel, stage, edit, files, want) in cases.items():
            with self.subTest(check=name):
                self.assertEqual(check(stage, rel, edit, files), want)


# ---------------------------------------------------------------------------------------------------------------- post-launch guard mode (ASTRA-7) on its own
class PostLaunchGuardTests(unittest.TestCase):
    """verify() is the only guard that may raise between the marker's write and the end of the assessment, and only for ownership and journal integrity; observe() records
    STOP, owner activity and the deadline as facts and never raises."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.inst, self.run = self.root / "inst", self.root / "run"
        (self.inst / "modops").mkdir(parents=True)
        self.run.mkdir()
        (self.run / "run.json").write_bytes(b'{"head":1}')
        self.marker = {"run": str(self.run), "snapshot_sha256": "a" * 64, "launch_plan_sha256": "b" * 64, "root_id": ["1", "2"]}
        ap.LaunchRestore.write_marker(self.inst, self.marker)
        self.calls, self.owner = [], False
        self.record = b'{"record":1}'
        self.j = types.SimpleNamespace(root=self.run, _head=b'{"head":1}', _deadline=None, artifacts=types.SimpleNamespace(read=lambda rel: self.record))
        self.lease = types.SimpleNamespace(verify_lock=lambda: self.calls.append("lock"))
        self.o = types.SimpleNamespace(run_lease=types.SimpleNamespace(verify=lambda: self.calls.append("lease")), lease=self.lease, j=self.j,
                                       p=types.SimpleNamespace(run=self.run, launcher_stop=self.root / "launcher-stop", owner_active=self.owner_active))
        self.guard = ap.PostLaunchGuard(self.o, self.inst, self.marker)

    def owner_active(self, final=False):
        self.calls.append(("owner", final))
        if isinstance(self.owner, Exception):
            raise self.owner
        return self.owner

    def marker_path(self):
        return self.inst / "modops" / "launch-restore-pending.json"

    def test_verify_takes_the_claim_the_lock_the_head_and_the_marker_while_it_exists(self):
        self.assertIsNone(self.guard.verify())
        self.assertEqual(self.calls, ["lease", "lock"])
        self.assertEqual(self.guard.facts, {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False})

    def test_every_integrity_failure_raises_its_own_code(self):
        def run_changed():
            (self.run / "run.json").write_bytes(b'{"head":2}')

        def run_gone():
            (self.run / "run.json").unlink()

        def head_unknown():
            self.j._head = None

        def marker_other():
            self.marker_path().unlink()
            ap.LaunchRestore.write_marker(self.inst, dict(self.marker, launch_plan_sha256="c" * 64))

        def marker_gone():
            self.marker_path().unlink()

        def marker_garbage():
            self.marker_path().write_bytes(b"{}")

        def lease_lost():
            self.o.run_lease.verify = lambda: (_ for _ in ()).throw(ap.Stop("AUTOPILOT_OWNERSHIP_LOST"))

        def lock_lost():
            self.lease.verify_lock = lambda: (_ for _ in ()).throw(ap.Stop("AUTOPILOT_OWNERSHIP_LOST"))
        for name, change, code in (("run.json changed", run_changed, "AUTOPILOT_RUN_CHANGED"), ("run.json gone", run_gone, "AUTOPILOT_RUN_CHANGED"),
                                   ("head unknown", head_unknown, "AUTOPILOT_RUN_CHANGED"), ("another marker", marker_other, "RUNTIME_MARKER_INVALID"),
                                   ("marker gone", marker_gone, "RUNTIME_MARKER_INVALID"), ("marker malformed", marker_garbage, "RUNTIME_MARKER_INVALID"),
                                   ("run claim lost", lease_lost, "AUTOPILOT_OWNERSHIP_LOST"), ("target lock lost", lock_lost, "AUTOPILOT_OWNERSHIP_LOST")):
            with self.subTest(name):
                self.setUp()
                change()
                with self.assertRaises(ap.Stop) as caught:
                    self.guard.verify()
                self.assertEqual(caught.exception.code, code)
                self.assertIn(code, ap.RUNTIME_FATAL_CODES, "and a stage never turns it into a row")

    def test_after_the_verified_removal_the_record_and_the_absence_of_the_marker_are_checked(self):
        import hashlib
        self.guard.restore = {"rel": "stages/x/restore-record.json", "sha256": hashlib.sha256(self.record).hexdigest()}
        with mock.patch.object(ap.LaunchRestore, "record_problem", return_value=None):
            with self.assertRaises(ap.Stop) as caught:
                self.guard.verify()
            self.assertEqual(caught.exception.code, "RUNTIME_MARKER_INVALID", "a marker that still exists after the removal")
            self.marker_path().unlink()
            self.assertIsNone(self.guard.verify())
            self.record = b'{"record":2}'
            with self.assertRaises(ap.Stop) as caught:
                self.guard.verify()
            self.assertEqual(caught.exception.code, "AUTOPILOT_FILE_CHANGED", "a record that is not the one the engine published")
        self.record = b'{"record":1}'
        with mock.patch.object(ap.LaunchRestore, "record_problem", return_value="RECORD_MALFORMED"):
            with self.assertRaises(ap.Stop) as caught:
                self.guard.verify()
            self.assertEqual(caught.exception.code, "AUTOPILOT_FILE_CHANGED")

    def test_the_deadline_is_a_fact_and_never_an_exception(self):
        self.j._deadline = time.monotonic() + 3600
        self.guard.verify()
        self.assertFalse(self.guard.facts["deadline_exceeded"])
        self.j._deadline = time.monotonic() - 1
        self.assertIsNone(self.guard.verify())
        self.assertTrue(self.guard.facts["deadline_exceeded"])

    def test_observe_records_stop_owner_activity_and_the_deadline_and_never_raises(self):
        self.assertEqual(self.guard.observe(), {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False})
        self.assertEqual(self.calls, [], "the owner is asked only when the caller says that no process of the launch can remain")
        self.owner = True
        self.assertFalse(self.guard.observe(owners=False)["owner_seen"])
        self.assertEqual(self.guard.observe(owners=True), {"stop_seen": False, "owner_seen": True, "deadline_exceeded": False})
        self.assertEqual(self.calls[-1], ("owner", True), "the final, protection-grade owner check")
        self.setUp()
        (self.run / "STOP").write_bytes(b"")
        self.assertEqual(self.guard.observe()["stop_seen"], True)
        (self.run / "STOP").unlink()
        self.assertTrue(self.guard.observe()["stop_seen"], "a fact only grows")
        self.setUp()
        (self.root / "launcher-stop").mkdir()
        self.assertTrue(self.guard.observe()["stop_seen"], "the launcher's STOP, whatever kind of entry it is")
        self.setUp()
        with mock.patch.object(ap, "check_stops", side_effect=RuntimeError("unreadable")):
            self.assertTrue(self.guard.observe()["stop_seen"], "an uninspectable control is a STOP, never 'not requested'")
        self.setUp()
        self.owner = ap.Stop("AUTOPILOT_PROCESS_CHECK_FAILED")
        self.assertTrue(self.guard.observe(owners=True)["owner_seen"], "an owner check that fails is an owner")
        self.setUp()
        self.j._deadline = time.monotonic() - 1
        facts = self.guard.observe()
        self.assertTrue(facts["deadline_exceeded"])
        facts["stop_seen"] = True
        self.assertFalse(self.guard.facts["stop_seen"], "the caller gets a copy")
