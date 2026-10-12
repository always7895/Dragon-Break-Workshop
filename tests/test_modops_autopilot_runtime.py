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


# ---------------------------------------------------------------------------------------------------------------- S5a-4c: forged runs, the plan's strings, the pinned goldens
PLAN_DISCLOSURE = "Code-signal observation requested; no System-One or pilots; not runtime QA, never PASS, not FINAL_ACCEPT."
PLAN_SIGNALS = ("The game process stayed up for the observation window with no exit, crash log, crash dump or dialog. The main menu is not verified. "
                "No screenshots were taken.")
PLAN_NXM = "MO2's known nxm-registration startup box was closed once."
GOLDENS = ROOT / "tools" / "Launcher" / "tests"
V4_KEYS = {"schema", "honesty", "phase", "terminal", "recorded_terminal", "exit", "code", "runtime", "runtime_reason", "finalized", "run_reusable", "details", "formal_saves",
           "formal_baseline_source"}
EXISTING_GOLDENS = {  # the eight goldens of S5a-3 and earlier: summary v2 and v3 stay what they were (a golden is never regenerated)
    "autopilot-summary-EXISTING.json": "5aefcf1f539eb5734b7199a75a4d7b7e0c9c021d157f7c83df94e6335e09a899",
    "autopilot-summary-FINAL.json": "97be7c6d105d087acd72c13971c78b7b888df3c4dccc7a19ffb28b81e38b5329",
    "autopilot-summary-INTERRUPTED.json": "af9d56cf38b8a5d21f10a083bb2b1a29845fc41fa30f36665f6a31ff92f97f79",
    "autopilot-summary-REFUSED.json": "18e7da89e32449b1b6e4ee8314c7767c245e21e7311b700d03ed55d55f53614f",
    "autopilot-summary-v3-EXHAUSTED.json": "ab6f2916bcb615540fd073aa695c3d1d5097c378e5bed091ae18681d06f74e3d",
    "autopilot-summary-v3-FINAL-AUDITED.json": "12fdb0b43fb229a47dc0b8c1ee4cea9688ab2f896e6c69dcaba37532f279761a",
    "autopilot-summary-v3-FINAL.json": "2750bd659414a4100f7dcefeb69827990c4031fd1da942ae84cd5ad6ac78bc47",
    "autopilot-summary-v3-REFUSED.json": "c236f874fd70578ae75b8b14cb3f546e54074aa1fda9b7e0efddc4623c6cee48",
}


def v4_result(phase, terminal, exit_code, code, runtime, reason, *, recorded=None, reusable=False):
    """The result dict a summary v4 is built from (the closed projection keeps only the keys of V4_KEYS)."""
    return {"phase": phase, "finalized": phase == "FINAL", "terminal": terminal, "recorded_terminal": recorded, "exit": exit_code, "code": code, "runtime": runtime,
            "runtime_reason": reason, "run_reusable": reusable, "details": None, "formal_saves": {"status": "PASS"}, "formal_baseline_source": "checkout"}


V4_GOLDENS = {  # name -> result: the golden is the canonical bytes of ap.summary_document(result, observed=True)
    "FINAL-SIGNALS": v4_result("FINAL", "TRIAL_CODE_SIGNALS_ONLY", 3, "TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"),
    "FINAL-CRASH": v4_result("FINAL", "HARD_STOP", 1, "RUNTIME_CRASH", "RESTORE_PENDING", "MARKER_RETAINED"),
    "REFUSED-DEFER": v4_result("REFUSED", "DEFER", 4, "RUNTIME_OWNER_ACTIVE", "DEFERRED", "OWNER_ACTIVE"),
    "EXISTING": v4_result("EXISTING", None, 3, "AUTOPILOT_RUN_EXISTS", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", recorded="TRIAL_CODE_SIGNALS_ONLY"),
    "INTERRUPTED": v4_result("INTERRUPTED", None, 1, "HARD_STOP_INTERRUPTED", "RESTORE_PENDING", "MARKER_STATE_UNKNOWN", recorded="HARD_STOP"),
}


class Listed:
    """The listed bytes of a forged run: what store.read gives (path -> bytes), and the Stop of an unlisted path."""

    def __init__(self, files=None):
        self.files = dict(files or {})

    def read(self, rel):
        if rel not in self.files:
            raise ap.Stop("AUTOPILOT_UNLISTED_FILE")
        return self.files[rel]


def forged_row(stage, terminal=None, code=None, evidence=None, **more):
    """One outcome row of the journal (only the keys the closure and the projection read are meaningful)."""
    exit_code = ap.TERMINAL_EXITS[terminal] if terminal else 0
    row = {"sequence": 1, "stage": stage, "attempt": 0, "exit": exit_code, "code": code or ap.INTERNAL_CODES.get(stage, "X"), "report_sha256": None, "terminal": terminal,
           "classification": {"kind": {0: "PASS", 3: "FAIL", 4: "DEFER"}.get(exit_code, "HARD_STOP"), "reason": f"EXIT_{exit_code}"}, "evidence": evidence}
    row.update(more)
    return row


def forged_run(*rows, schema=None, active=None):
    return {"schema": schema or ap.RUN_SCHEMA_V3, "outcomes": [dict(row, sequence=n) for n, row in enumerate(rows, 1)], "active": active}


def outcome_doc(disposition, *, row="F2", table="F", code="RUNTIME_CRASH", **more):
    """A runtime outcome document (modops.autopilot-runtime-outcome.v1) with the marker disposition given."""
    doc = {"schema": ap.OUTCOME_SCHEMA, "launch_plan_sha256": "a" * 64, "marker_descriptor": {"run": "r", "snapshot_sha256": "b" * 64, "root_id": ["1", "2"]}, "session": "c" * 32,
           "pre_restore": {"table": table, "row": row, "code": code}, "marker_disposition": disposition,
           "restore_record_sha256": None if disposition == "RETAINED" else "d" * 64, "facts": {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False},
           "reasons": [], "codes": [], "paths": [], "alarm": False, "alarm_codes": []}
    doc.update(more)
    return doc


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
R8B = ("R", "R8b", "HARD_STOP", "FORMAL_SAVE_CHANGED", False)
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
    # F-4b-1: F3 is never held behind another row except F1b here; the alarm of that pair is the code of F3 (RUNTIME_ALARM_CODES), since Table F's own flag of F3 is False
    "R7 startup refusal: unverified postflight beside Steam in the job": (startup(formal_unverified_reason="ERROR", formal_saves_after=DROP, formal_root_new_files=DROP,
                                                                                steam_in_job=["steam.exe"]), F1B),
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
    # F-4b-2: R8b keeps its place as the safety row, and the crash and trial facts of a result that ran no game are merged into its alarm, codes and paths
    "R8b formal precheck failure over files the capture left out": (dict(variant="precheck-failure", omitted=2), R8B),
    "R8b formal precheck failure beside a trial change": (dict(variant="precheck-failure", captured={"trial_changes": ["profile:{name}/Notes.txt"]}), R8B),
    "R8b formal precheck failure beside a crash dump and a trial change": (dict(variant="precheck-failure", captured={"crash_dumps": ["crashDumps/x.dmp"],
                                                                                                                  "trial_changes": ["profile:{name}/Notes.txt"]}), R8B),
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
    "R7 startup refusal: unverified postflight beside Steam in the job": (True, ["RUNTIME_STEAM_IN_JOB"], [], ["F1b", "F3"]),
    "R8b formal precheck failure beside a crash dump": (True, [CRASH], [DUMP], ["F2"]),
    "R8b formal precheck failure over files the capture left out": (True, [CRASH], [], ["F2"]),
    "R8b formal precheck failure beside a trial change": (False, [TRIAL_CODE], [TRIAL_PATH], ["F7b"]),
    "R8b formal precheck failure beside a crash dump and a trial change": (True, [CRASH, TRIAL_CODE], [DUMP, TRIAL_PATH], ["F2", "F7b"]),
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
                                      main=modops.main, report=self.root / "flagless-summary.json")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED"))
        # S5a-4c: a run without the flag keeps report v1 and summary v2, each saying NOT_RUN and nothing about a runtime reason
        self.assertEqual(result["runtime"], "NOT_RUN")
        self.assertNotIn("runtime_reason", result)
        flagless = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((flagless["schema"], flagless["runtime"]), ("modops.autopilot-report.v1", "NOT_RUN"))
        self.assertFalse({"runtime_reason", "runtime_evidence", "runtime_disclosure", "audit_state"} & set(flagless))
        self.assertIn("Runtime: NOT_RUN\n", (self.run / "REPORT.md").read_text(encoding="utf-8"))
        self.assertNotIn("Runtime observation", (self.run / "REPORT.md").read_text(encoding="utf-8"))
        flagless_summary = json.loads((self.root / "flagless-summary.json").read_bytes())
        self.assertEqual((flagless_summary["schema"], flagless_summary["runtime"]), ("modops.autopilot-summary.v2", "NOT_RUN"))
        self.assertNotIn("runtime_reason", flagless_summary)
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
                 "crash dump beside a formal precheck failure": ("R8b formal precheck failure beside a crash dump", {"status": "PASS"}, ok),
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
        restore_problems = self.watch_closure()
        result = self.pipeline(self.native(self.main_behaviour))
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"][-4:]],
                         [("audit", None, "TRIAL_INSTALLED_AUDITED", 0), ("runtime-prepare", None, "RUNTIME_PREPARED", 0), ("runtime", None, "LAUNCH_RECORDED", 0),
                          ("runtime-feedback", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3)])
        self.assertEqual(run["terminal"], "TRIAL_CODE_SIGNALS_ONLY")
        self.assertEqual(run["outcomes"][-1]["classification"]["kind"], "FAIL", "exit 3 is a terminal observation, never a PASS")
        self.assertTrue(result["finalized"], "the closure ran and released the run")
        # S5a-4c (ASTRA-11): the closure is restore-aware. The restore probes of this test re-restore ModOrganizer.ini after the launch's own restore (a new file identity and a new
        # stamp): exactly "a restored file replaced before closure", which the closure's metadata check against the frozen restore record refuses. The journal's last stage still
        # ended TRIAL_CODE_SIGNALS_ONLY (checked above); a clean run that is left alone closes as TRIAL_CODE_SIGNALS_ONLY
        # (test_a_clean_launch_closes_as_code_signals_only_with_report_v2_and_summary_v4).
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_TARGET_CHANGED"))
        self.assertEqual(restore_problems, ["RESTORED_METADATA"], "the restore-aware check ran once, and the restored file's metadata is what differs from the frozen record")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_FAILED", "RESTORE_NOT_VERIFIED"))
        self.assert_guidance(json.loads((self.run / "report.json").read_bytes()), ap.RESTORE_NOT_VERIFIED_GUIDANCE)  # the marker was removed: Restore would refuse, so the owner is told to inspect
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
                           "crash dump beside a formal precheck failure": blocker("R8b", "FORMAL_SAVE_CHANGED", True),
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
            return self.producer(result={"crash_logs": ["crash-1.log"], "nxm_box": NXM_OK})(session)  # the closed box does not make a crash a clean run
        behaviour["producer"] = crashing
        owner = mock.patch.object(ap, "owner_processes", return_value=["ModOrganizer.exe"])  # (b) an owner process appears once the launch's own are gone
        spy = self.watch_writes(behaviour, then=lambda session: owner.start())
        self.addCleanup(owner.stop)  # and stays: the closure meets the owner process too (ASTRA-6)
        marker = self.ded / "modops" / "launch-restore-pending.json"
        marker_at_the_end_of_the_stage = []
        self.on_leave.append(lambda: marker_at_the_end_of_the_stage.append(marker.read_bytes()))
        self.hook("settle", before=lambda rt, *args: setattr(rt.j, "_deadline", time.monotonic() - 1))  # (c) the stage deadline has passed
        restore_problems = self.watch_closure()
        result = self.pipeline(self.native(behaviour))
        owner.stop()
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
        # S5a-4c, rows C-2/C-3/C-3b and ASTRA-6: the closure met the owner process and found nothing to restore-check; the recorded crash, its alarm and the marker stand
        self.assertEqual(restore_problems, [], "a blocker kept its marker: there is no restore to check")
        self.assertIn(("RUNTIME_CRASH", "NO_OBSERVATION_OWNER_ACTIVE", "RUNTIME_CRASH", True), self.closure_errors)
        self.assertTrue(all(recorded == final for recorded, error, final, launched in self.closure_errors), "no closure observation changed the recorded crash")
        self.assertEqual(marker.read_bytes(), marker_at_the_end_of_the_stage[0], "the closure never touches the marker (C-3)")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_RETAINED"))
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["schema"], report["runtime"], report["runtime_reason"], report["result"]["code"]), (ap.REPORT_V2, "RESTORE_PENDING", "MARKER_RETAINED", "RUNTIME_CRASH"))
        document = report["runtime_evidence"]["runtime_outcome"]["document"]
        self.assertEqual((document["alarm"], document["alarm_codes"], document["marker_disposition"]), (True, ["RUNTIME_CRASH"], "RETAINED"), "the alarm survives the closure")
        self.assertEqual(report["runtime_disclosure"], ap.RUNTIME_DISCLOSURE, "a failed run has neither the signals statement nor the nxm sentence ...")
        launch_result = json.loads((self.run / launched.rsplit("/", 1)[0] / "launch" / "result.json").read_bytes())
        self.assertEqual([e["action"] for e in launch_result["nxm_box"]["entries"]], ["WM_CLOSE"], "... although its result.json holds a closed box")
        self.assert_guidance(report, ap.RESTORE_PENDING_GUIDANCE)  # the marker is there: the guidance says it exists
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
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("NOT_RUN", "REFUSED_BEFORE_LAUNCH"), "nothing was launched")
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
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("DEFERRED", "OWNER_ACTIVE"), "a proven non-start: refused before the marker")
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
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("DEFERRED", "OWNER_ACTIVE"), "restored and verified: the closure's restore-aware check held")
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
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_RETAINED"))
        self.assertEqual(spy.writes, [])
        self.assert_marker_kept(result)

    # ------------------------------------------------------------------------------------------------------------ S5a-4c: the closure of a launched run, report v2 and summary v4
    def watch_closure(self):
        """What the closure observed: the returned list holds the result of every restore-aware check (None = it held), and self.closure_errors every (recorded code,
        closure error code, resulting code, launched) of a RunClosure.outcome that was given an error."""
        problems, self.closure_errors, self.launch_checked = [], [], []
        real_problem, real_outcome, real_checks = ap.RunClosure.restore_problem, ap.RunClosure.outcome, ap.RunClosure.launch_checks

        def restore_problem(closure, restore):
            problems.append(real_problem(closure, restore))
            return problems[-1]

        def outcome(previous, error=None, **more):
            result = real_outcome(previous, error, **more)
            if error is not None:
                self.closure_errors.append((previous["code"], getattr(error, "code", type(error).__name__), result["code"], more.get("launched")))
            return result
        def launch_checks(closure, run, result):
            self.launch_checked.append((run["outcomes"][-1]["code"], closure.launched))
            return real_checks(closure, run, result)
        for patch in (mock.patch.object(ap.RunClosure, "restore_problem", restore_problem), mock.patch.object(ap.RunClosure, "outcome", staticmethod(outcome)),
                      mock.patch.object(ap.RunClosure, "launch_checks", launch_checks)):
            patch.start()
            self.addCleanup(patch.stop)
        return problems

    def inputs_of(self):
        return {"downloads": str(self.downloads), "target": str(self.ded.resolve()), "trial": "Synthetic", "runtime": "1.6.1170"}

    def rebind(self, closure, run):
        """The closure document and the run document of a forged run, sealed again so that only the forged fact can be what the validator refuses."""
        run = dict(run)
        run["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in run.items() if k != "self_sha256"}))
        closure = dict(closure, run_sha256=run["self_sha256"])
        closure["self_sha256"] = ap.digest(ap.canonical({k: v for k, v in closure.items() if k != "self_sha256"}))
        return closure, run

    def test_a_clean_launch_closes_as_code_signals_only_with_report_v2_and_summary_v4(self):
        self.guard_watch()
        summary, marker = self.root / "summary.json", self.ded / "modops" / "launch-restore-pending.json"
        restore_problems = self.watch_closure()
        result = self.pipeline(self.native({"producer": self.producer(result={"nxm_box": NXM_OK})}), report=summary)
        run = self.journal_doc()
        # the closure: a restored instance that is left alone passes the restore-aware check (ASTRA-11), and the recorded terminal stands
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "TRIAL_CODE_SIGNALS_ONLY", 3, "TRIAL_CODE_SIGNALS_ONLY"))
        self.assertEqual((restore_problems, self.closure_errors), ([None], []), "the check ran once and held; the closure observed nothing to change")
        self.assertEqual(self.launch_checked, [("TRIAL_CODE_SIGNALS_ONLY", True)], "rows C-1 and C-3 were read once, with the journal context `launched`")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"))
        self.assertFalse(marker.exists())
        self.assertEqual(self.ordinary, [])
        # summary v4: the v2 keys and the reason, nothing else
        doc = json.loads(summary.read_bytes())
        self.assertEqual(set(doc), V4_KEYS)
        self.assertEqual(doc, {"schema": "modops.autopilot-summary.v4", "honesty": ap.TerminalReport.HONESTY, "phase": "FINAL", "terminal": "TRIAL_CODE_SIGNALS_ONLY", "recorded_terminal": None,
                               "exit": 3, "code": "TRIAL_CODE_SIGNALS_ONLY", "runtime": "CODE_SIGNALS_ONLY", "runtime_reason": "CODE_SIGNALS_ONLY", "finalized": True, "run_reusable": False,
                               "details": None, "formal_saves": {"status": result["formal_saves"]["status"]}, "formal_baseline_source": result["formal_baseline_source"]})
        self.assertLessEqual(summary.stat().st_size, 4096)
        # TerminalReport v2: the runtime, its evidence, the audit state and the disclosure, all of them listed bytes
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["schema"], report["runtime"], report["runtime_reason"], report["honesty"]), (ap.REPORT_V2, "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", ap.TerminalReport.HONESTY))
        self.assertEqual(report["runtime_disclosure"], PLAN_DISCLOSURE + " " + PLAN_SIGNALS + " " + PLAN_NXM, "validated TRIAL_CODE_SIGNALS_ONLY with a closed box")
        self.assertEqual(report["audit_state"], {"state": "PASS", "codes": []})
        evidence = report["runtime_evidence"]
        self.assertEqual(set(evidence), {"refusal", "reason", "prepare_reason", "feedback_reason", "manifest", "native_outcome", "native_close", "restore_record", "runtime_outcome", "table_f",
                                         "feedback", "formal_observations"})
        self.assertEqual(sorted(k for k, v in evidence.items() if v in (None, [])), ["feedback_reason", "prepare_reason", "reason", "refusal"],
                         "a launched run has neither a Table P refusal nor a reason document of a refused stage")
        listed = {f["path"]: f for f in run["files"]}
        for key in ("manifest", "native_outcome", "native_close", "restore_record", "runtime_outcome", "table_f", "feedback"):
            ref = evidence[key]
            self.assertEqual((ref["sha256"], ref["bytes"]), (listed[ref["path"]]["sha256"], listed[ref["path"]]["bytes"]), key)
        launched = run["outcomes"][-2]["evidence"].rsplit("/", 1)[0]
        self.assertEqual({k: evidence[k]["path"] for k in ("manifest", "restore_record", "runtime_outcome")},
                         {"manifest": launched + "/launch/evidence-manifest.json", "restore_record": launched + "/restore-record.json", "runtime_outcome": launched + "/runtime-outcome.json"})
        self.assertEqual(evidence["runtime_outcome"]["document"]["marker_disposition"], "REMOVED_AFTER_VERIFIED_RESTORE")
        self.assertEqual([(o["stage"], o["when"], o["status"]) for o in evidence["formal_observations"]], [("runtime", "before_launch", "PASS"), ("runtime", "launch", "PASS")])
        text = (self.run / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("Runtime: CODE_SIGNALS_ONLY (CODE_SIGNALS_ONLY)\n", text)
        self.assertIn("## Runtime observation\n" + report["runtime_disclosure"] + "\n", text)
        # the status of the finished run projects the recorded runtime (EXISTING), through summary v4 as well
        again = self.run_entry(report=self.root / "status.json")
        self.assertEqual((again["phase"], again["code"], again["recorded_terminal"], again["runtime"], again["runtime_reason"]),
                         ("EXISTING", "AUTOPILOT_RUN_EXISTS", "TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"))
        status = json.loads((self.root / "status.json").read_bytes())
        self.assertEqual((status["schema"], status["phase"], status["recorded_terminal"], status["runtime"], status["runtime_reason"], set(status)),
                         ("modops.autopilot-summary.v4", "EXISTING", "TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", V4_KEYS))
        autonomy, policy = ap.api.toolkit_sibling("autonomy"), (ap.canonical(self.policy), self.policy)
        decision = ap.ResumeInspection.inspect(self.run, autonomy.status(), policy, self.inputs_of())
        self.assertEqual((decision["action"], decision["code"], decision["runtime"], decision["runtime_reason"]), ("FINAL", "AUTOPILOT_FINAL", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"))
        self.assertEqual((decision["report"]["runtime"], decision["report"]["runtime_disclosure"]), ("CODE_SIGNALS_ONLY", PLAN_DISCLOSURE),
                         "the status report's own result is not a TRIAL_CODE_SIGNALS_ONLY: no signals statement beside it")
        closure = ap.RunClosure.inspect(self.run, autonomy.status(), policy, self.inputs_of())
        self.assertEqual((closure["finalized"], closure["terminal"], closure["runtime"], closure["runtime_reason"]), (True, "TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"))
        # C-1: a closure document whose TRIAL_CODE_SIGNALS_ONLY its run does not derive is refused
        store = ap.ResumeInspection.store(self.run, run, policy)
        closure_doc = json.loads((self.run / ap.RunClosure.NAME).read_bytes())
        ap.RunClosure.validate(closure_doc, run, store)
        self.stopped("AUTOPILOT_CLOSE_INVALID", lambda: ap.RunClosure.validate(closure_doc, run))  # without the listed bytes nothing derives it
        forged = {"another code on the runtime row": lambda r: r["outcomes"][-2].update(code="LAUNCH_RECORDED_X"),
                  "another digest on the feedback row": lambda r: r["outcomes"][-1].update(report_sha256="0" * 64),
                  "no runtime-prepare row": lambda r: r["outcomes"].pop(-3), "no runtime row": lambda r: r["outcomes"].pop(-2),
                  "a run that never asked for a launch": lambda r: r.update(schema=ap.RUN_SCHEMA)}
        for name, edit in forged.items():
            with self.subTest(name):
                bad_run = copy.deepcopy(run)
                edit(bad_run)
                bad_closure, bad_run = self.rebind(closure_doc, bad_run)
                self.stopped("AUTOPILOT_CLOSE_INVALID", lambda: ap.RunClosure.validate(bad_closure, bad_run, store))
        self.check_the_finished_run_projections(run, policy, closure_doc, launched)
        # NXM-1 2.6: the sentence needs a validated closed box in the listed result.json; the signals statement stands without it
        path = launched + "/launch/result.json"
        result_doc = json.loads((self.run / path).read_bytes())
        for name, edit, want in (("as produced", lambda d: None, True), ("action_count 0", lambda d: d.update(nxm_box={"evaluations": 2, "entries": [], "action_count": 0}), False),
                                 ("a box nothing acted on", lambda d: d["nxm_box"].update(entries=[dict(d["nxm_box"]["entries"][0], action="none", reason="class_not_qt")], action_count=0), False),
                                 ("no box", lambda d: d.pop("nxm_box"), False)):
            with self.subTest(name):
                doc2 = copy.deepcopy(result_doc)
                edit(doc2)
                store2 = ap.ResumeInspection.store(self.run, run, policy)
                real_read = store2.read
                store2.read = lambda rel: ap.canonical(doc2) if rel == path else real_read(rel)
                self.assertIs(ap.runtime_nxm_closed(run, store2), want)
                projected = ap.TerminalReport.project(run, store2, closure_doc["events"][3]["result"], [], final=closure_doc["events"][3]["result"])
                self.assertEqual(projected["runtime_disclosure"], PLAN_DISCLOSURE + " " + PLAN_SIGNALS + (" " + PLAN_NXM if want else ""))

    def edited_store(self, run, policy, edits):
        """The run's store with some listed paths read as other bytes (what a tampered or inconsistent run would give), never written."""
        store = ap.ResumeInspection.store(self.run, run, policy)
        real = store.read
        store.read = lambda rel: edits[rel] if rel in edits else real(rel)
        return store

    def check_the_finished_run_projections(self, run, policy, closure_doc, launched):
        store = ap.ResumeInspection.store(self.run, run, policy)
        # ASTRA-11: the evidence the closure checks the live instance against, from the listed bytes only
        manifest, rows, record = ap.RunClosure.recorded_restore(run, store)
        self.assertEqual((manifest["schema"], record["schema"], rows[0][0]), (ap.SNAPSHOT_SCHEMA, ap.RESTORE_RECORD_SCHEMA, "."))
        outcome_path, record_path = launched + "/runtime-outcome.json", launched + "/restore-record.json"
        outcome = json.loads((self.run / outcome_path).read_bytes())
        kept = dict(outcome, marker_disposition="RETAINED", restore_record_sha256=None)
        self.assertIsNone(ap.RunClosure.recorded_restore(run, self.edited_store(run, policy, {outcome_path: ap.canonical(kept)})), "a retained marker has no restore to check (C-3)")
        for name, edits in {"a restore record that is not the one the outcome binds": {record_path: (self.run / record_path).read_bytes() + b" "},
                            "an outcome document that is malformed": {outcome_path: ap.canonical(dict(outcome, surprise=1))}}.items():
            with self.subTest(name), self.assertRaises((ap.Stop, ValueError)):
                ap.RunClosure.recorded_restore(run, self.edited_store(run, policy, edits))
        self.assertIsNone(ap.RunClosure.recorded_restore(dict(run, outcomes=run["outcomes"][:-3]), store), "no runtime row")
        with self.assertRaises(ValueError):  # the outcome says the marker was removed after a restore, and the row that froze the snapshot is not there
            ap.RunClosure.recorded_restore(dict(run, outcomes=[row for row in run["outcomes"] if row["stage"] != "runtime-prepare"]), store)
        self.assertIsNone(ap.RunClosure.recorded_restore(dict(run, schema=ap.RUN_SCHEMA), store), "a run that never asked for a launch")
        # the report beside a closure that changed the result: the state of the launch stays, the closure is the reason, and there is no signals statement (ASTRA-13)
        events = closure_doc["events"]
        unobserved = ap.RunClosure.outcome(run["outcomes"][-1], ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4), launched=True)
        projected = ap.TerminalReport.project(run, store, unobserved, [], final=unobserved)
        self.assertEqual((projected["runtime"], projected["runtime_reason"], projected["runtime_disclosure"]), ("CODE_SIGNALS_ONLY", "CLOSURE_UNOBSERVED", PLAN_DISCLOSURE))
        # repair 1 (L2F4, D1): each projection has its own guidance and every other has none
        def next_action(changed_run, store_, result, final):
            return ap.TerminalReport.project(changed_run, store_, result, [], final=final)["next_action"]
        texts = (ap.RESTORE_PENDING_GUIDANCE, ap.RESTORE_UNKNOWN_GUIDANCE, ap.RESTORE_NOT_VERIFIED_GUIDANCE)

        def only(action, want):
            for text in texts:
                (self.assertIn if text == want else self.assertNotIn)(text, action)
        pending = ap.RunClosure.outcome(run["outcomes"][-1], ap.Stop("AUTOPILOT_LAUNCH_RESTORE_PENDING"), launched=True)
        only(next_action(run, store, pending, pending), ap.RESTORE_PENDING_GUIDANCE)  # RESTORE_PENDING / MARKER_RETAINED
        changed_target = ap.RunClosure.outcome(run["outcomes"][-1], ap.Stop("AUTOPILOT_TARGET_CHANGED"), launched=True)
        only(next_action(run, store, changed_target, changed_target), ap.RESTORE_NOT_VERIFIED_GUIDANCE)  # RESTORE_FAILED / RESTORE_NOT_VERIFIED
        only(next_action(run, store, unobserved, unobserved), None)  # CODE_SIGNALS_ONLY / CLOSURE_UNOBSERVED
        failed_run = copy.deepcopy(run)
        failed_run["outcomes"] = failed_run["outcomes"][:-1]
        failed_run["outcomes"][-1].update(terminal="ROLLBACK_FAILED", code="RUNTIME_RESTORE_FAILED", exit=5)
        failed_store = self.edited_store(run, policy, {outcome_path: ap.canonical(kept)})
        failed = ap.RunClosure.outcome(failed_run["outcomes"][-1])
        self.assertEqual(ap.runtime_projection(failed_run, failed_store), {"runtime": "RESTORE_FAILED", "runtime_reason": "RESTORE_FAILED"})
        only(next_action(failed_run, failed_store, failed, None), ap.RESTORE_PENDING_GUIDANCE)  # RESTORE_FAILED / RESTORE_FAILED
        unknown_run = copy.deepcopy(run)
        unknown_run["outcomes"] = unknown_run["outcomes"][:-1]
        unknown_run["outcomes"][-1].update(terminal="HARD_STOP", code="AUTOPILOT_SAFETY_FACT", exit=1, evidence=None, classification={"kind": "HARD_STOP", "reason": "FACT:protection_failed"})
        unknown = ap.RunClosure.outcome(unknown_run["outcomes"][-1])
        self.assertEqual(ap.runtime_projection(unknown_run, store), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"})
        only(next_action(unknown_run, store, unknown, None), ap.RESTORE_UNKNOWN_GUIDANCE)  # RESTORE_PENDING / MARKER_STATE_UNKNOWN
        # a report whose result is TRIAL_CODE_SIGNALS_ONLY while its rows do not derive it is refused
        bad = copy.deepcopy(run)
        bad["outcomes"][-1]["report_sha256"] = "0" * 64
        self.stopped("AUTOPILOT_REPORT_INVALID", lambda: ap.TerminalReport.project(bad, store, events[3]["result"], [], final=events[3]["result"]))
        # the audit state of the report: the row of the audit stage and the (e) codes of its report
        audit_row = next(i for i, row in enumerate(run["outcomes"]) if row["stage"] == "audit")
        for code, state in (("TRIAL_INSTALLED_AUDITED", "PASS"), ("TRIAL_INSTALLED_AUDIT_INCOMPLETE", "INCOMPLETE"), ("AUDIT_FINDINGS", "BLOCKED"), ("OTHER", "FAILED")):
            changed = copy.deepcopy(run)
            changed["outcomes"][audit_row]["code"] = code
            self.assertEqual(ap.TerminalReport.project(changed, store, events[3]["result"], [], final=events[3]["result"])["audit_state"], {"state": state, "codes": []}, code)
        audit_path = run["outcomes"][audit_row]["evidence"].rsplit("/", 1)[0] + "/report.json"
        stage_report = json.loads((self.run / audit_path).read_bytes())
        stage_report.update(status="NEEDS_HUMAN", human_actions=[{"code": "AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", "text": "the record semantics were not analysed"}])
        changed = copy.deepcopy(run)
        changed["outcomes"][audit_row]["code"] = "TRIAL_INSTALLED_AUDIT_INCOMPLETE"
        incomplete = ap.TerminalReport.project(changed, self.edited_store(run, policy, {audit_path: ap.canonical(stage_report)}), events[3]["result"], [], final=events[3]["result"])
        self.assertEqual(incomplete["audit_state"], {"state": "INCOMPLETE", "codes": ["AUDIT_RECORD_SEMANTICS_NOT_ANALYSED"]}, "INCOMPLETE plus its (e) codes")

    def test_a_closure_owner_defer_after_a_launch_is_a_hard_stop_that_is_not_retryable(self):
        """C-4 end to end: the clean refusal of an active owner (R7) restored the instance and recorded a DEFER; when the closure looks, the owner is active again."""
        self.guard_watch()
        closing, summary = [], self.root / "summary.json"
        real_boundary = ap.OwnedSession.boundary

        def boundary(owned):
            if closing:
                raise ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)  # what the guards raise when the target looks changed and an owner process is active
            return real_boundary(owned)
        patch = mock.patch.object(ap.OwnedSession, "boundary", boundary)
        patch.start()
        self.addCleanup(patch.stop)
        self.on_leave.append(lambda: closing.append(1))
        restore_problems = self.watch_closure()
        result = self.pipeline(self.native({"producer": self.producer(touch=False, variant="early-owner")}), report=summary)
        run = self.journal_doc()
        self.assertEqual((run["outcomes"][-1]["stage"], run["outcomes"][-1]["terminal"], run["outcomes"][-1]["code"]), ("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE"), "the journal still says DEFER")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "RUNTIME_CLOSURE_UNOBSERVED"))
        self.assertEqual(result["classification"]["kind"], "HARD_STOP")
        self.assertIn(("RUNTIME_OWNER_ACTIVE", "NO_OBSERVATION_OWNER_ACTIVE", "RUNTIME_CLOSURE_UNOBSERVED", True), self.closure_errors)
        self.assertEqual(restore_problems, [None], "the restore-aware check ran after it and held: the instance was as the snapshot")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("DEFERRED", "CLOSURE_UNOBSERVED"))
        doc = json.loads(summary.read_bytes())
        self.assertEqual((doc["schema"], doc["terminal"], doc["code"], doc["runtime"], doc["runtime_reason"], doc["exit"]),
                         ("modops.autopilot-summary.v4", "HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", "DEFERRED", "CLOSURE_UNOBSERVED", 1))
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["runtime"], report["runtime_disclosure"]), ("DEFERRED", PLAN_DISCLOSURE), "an unstarted run has no signals statement")
        autonomy, policy = ap.api.toolkit_sibling("autonomy"), (ap.canonical(self.policy), self.policy)
        decision = ap.ResumeInspection.inspect(self.run, autonomy.status(), policy, self.inputs_of())
        self.assertEqual((decision["action"], decision["eligible"], decision["code"]), ("FINAL", False, "AUTOPILOT_FINAL"), "not a clean boundary: nothing may continue from it")

    def test_the_refusal_result_of_a_failed_closure_carries_the_runtime_of_its_journal(self):
        """run_downloads: when the closure itself fails, the REFUSED result of a launch run says what the journal recorded, and its summary is v4 with that reason."""
        self.make("overwrite", "x")
        summary = self.root / "summary.json"
        with mock.patch.object(ap.TerminalReport, "publish", side_effect=ap.Stop("AUTOPILOT_REPORT_WRITE_FAILED")):
            result = self.run_entry(report=summary)
        self.assertEqual((result["phase"], result["finalized"], result["code"]), ("REFUSED", False, "RUNTIME_INSTANCE_NOT_CLEAN"))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("NOT_RUN", "TABLE_P_REFUSED"))
        doc = json.loads(summary.read_bytes())
        self.assertEqual((doc["schema"], doc["phase"], doc["runtime"], doc["runtime_reason"]), ("modops.autopilot-summary.v4", "REFUSED", "NOT_RUN", "TABLE_P_REFUSED"))

    def test_a_table_p_refusal_is_projected_into_the_report_and_the_summary(self):
        """F-0b-2: TerminalReport v2 names runtime-refusal.json, strictly validated; a run refused by Table P says NOT_RUN with that reason."""
        self.make("overwrite", "x")
        summary = self.root / "summary.json"
        result = self.run_entry(report=summary)
        self.assertEqual((result["terminal"], result["code"], result["runtime"], result["runtime_reason"]), ("HARD_STOP", "RUNTIME_INSTANCE_NOT_CLEAN", "NOT_RUN", "TABLE_P_REFUSED"))
        run = self.journal_doc()
        rel = run["outcomes"][0]["evidence"]
        self.assertEqual(rel, "stages/00001-preflight/runtime-refusal.json")
        refusal = json.loads((self.run / rel).read_bytes())
        report = json.loads((self.run / "report.json").read_bytes())
        self.assertEqual((report["schema"], report["runtime"], report["runtime_reason"], report["audit_state"]), (ap.REPORT_V2, "NOT_RUN", "TABLE_P_REFUSED", {"state": "NOT_AUDITED", "codes": []}))
        listed = {f["path"]: f for f in run["files"]}[rel]
        self.assertEqual(report["runtime_evidence"]["refusal"], {"path": rel, "sha256": listed["sha256"], "bytes": listed["bytes"], "document": refusal})
        self.assertEqual((refusal["row"], refusal["code"]), ("P17", "RUNTIME_INSTANCE_NOT_CLEAN"))
        self.assertEqual([k for k, v in report["runtime_evidence"].items() if v], ["refusal"])
        self.assertEqual(report["runtime_disclosure"], PLAN_DISCLOSURE)
        self.assertIn("refusal: ", (self.run / "REPORT.md").read_text(encoding="utf-8"))
        doc = json.loads(summary.read_bytes())
        self.assertEqual((doc["schema"], doc["phase"], doc["runtime"], doc["runtime_reason"], doc["code"]), ("modops.autopilot-summary.v4", "FINAL", "NOT_RUN", "TABLE_P_REFUSED", "RUNTIME_INSTANCE_NOT_CLEAN"))

    # ------------------------------------------------------------------------------------------------------------ S5a-4c repair 1: the closure and the projection through finish()
    def report_of(self):
        return json.loads((self.run / "report.json").read_bytes())

    def assert_summary(self, path, terminal, code, runtime, reason, phase="FINAL"):
        doc = json.loads(Path(path).read_bytes())
        self.assertEqual((doc["schema"], doc["phase"], doc["terminal"], doc["code"], doc["runtime"], doc["runtime_reason"]),
                         ("modops.autopilot-summary.v4", phase, terminal, code, runtime, reason))

    def assert_guidance(self, report, want):
        """The next action of a report carries the guidance of its projection (want) and none of the others."""
        for text in (ap.RESTORE_PENDING_GUIDANCE, ap.RESTORE_UNKNOWN_GUIDANCE, ap.RESTORE_NOT_VERIFIED_GUIDANCE):
            (self.assertIn if text == want else self.assertNotIn)(text, report["next_action"])

    def astra_11_with_the_owner_active(self, behaviour, recorded, problem, owner_from_the_start=False):
        """ASTRA-11 through finish(): the restored ModOrganizer.ini is replaced after the launch's own restore (a new file identity and stamp, as the probes of the clean
        launch do) and an owner process is active when the closure makes its restore-aware observation: only then (earlier observations of the closure meet no owner), or, with
        owner_from_the_start, from before finish() through every observation of the closure (its first one is then C-4's unobserved boundary, which the failed restore-aware
        check replaces). The failed restore-aware check is HARD_STOP AUTOPILOT_TARGET_CHANGED, never a DEFER and never hidden behind the unobserved boundary."""
        self.guard_watch()
        owner, real_observe = mock.patch.object(ap, "owner_processes", return_value=["ModOrganizer.exe"]), ap.RunClosure.observe_target

        def replace_the_restored_ini():
            ini, new = self.ded / "ModOrganizer.ini", self.ded / "ModOrganizer.ini.replaced"
            new.write_bytes(ini.read_bytes())
            os.replace(new, ini)
            if owner_from_the_start:
                owner.start()  # before finish(), and it stays through every observation of the closure

        def observe_target(closure):
            owner.start()
            return real_observe(closure)
        self.on_leave.append(replace_the_restored_ini)
        if not owner_from_the_start:
            patch = mock.patch.object(ap.RunClosure, "observe_target", observe_target)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(owner.stop)
        restore_problems, summary = self.watch_closure(), self.root / "summary.json"
        result = self.pipeline(self.native(behaviour), report=summary)
        owner.stop()
        run = self.journal_doc()
        self.assertEqual((run["outcomes"][-1]["terminal"], run["outcomes"][-1]["code"]), recorded, "the journal's last row")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "AUTOPILOT_TARGET_CHANGED"))
        self.assertEqual(restore_problems, [problem], "the restore-aware check ran once and refused")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_FAILED", "RESTORE_NOT_VERIFIED"))
        self.assert_summary(summary, "HARD_STOP", "AUTOPILOT_TARGET_CHANGED", "RESTORE_FAILED", "RESTORE_NOT_VERIFIED")
        self.assert_guidance(self.report_of(), ap.RESTORE_NOT_VERIFIED_GUIDANCE)
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists())
        return result, summary

    def test_a_restore_that_does_not_hold_is_hard_stop_when_the_owner_is_active_from_the_first_closure_observation(self):
        """Repair 2 (L0F0): the owner is active before finish() and through every observation of the closure. The first observation is C-4's unobserved boundary (HARD_STOP
        RUNTIME_CLOSURE_UNOBSERVED, persisted as the first three closure events); the restore-aware check then fails, and not observed is weaker than observed broken: the last
        event is HARD_STOP AUTOPILOT_TARGET_CHANGED, and RunClosure.validate accepts exactly that step."""
        result, summary = self.astra_11_with_the_owner_active({}, ("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"), "RESTORED_METADATA", owner_from_the_start=True)
        self.assertIn(("TRIAL_CODE_SIGNALS_ONLY", "NO_OBSERVATION_OWNER_ACTIVE", "RUNTIME_CLOSURE_UNOBSERVED", True), self.closure_errors, "the first observation met the owner (C-4)")
        self.assertIn(("RUNTIME_CLOSURE_UNOBSERVED", "AUTOPILOT_TARGET_CHANGED", "AUTOPILOT_TARGET_CHANGED", True), self.closure_errors, "and the failed restore-aware check replaced it")
        run, autonomy, policy = self.journal_doc(), ap.api.toolkit_sibling("autonomy"), None
        policy = (ap.canonical(self.policy), self.policy)
        store, closure_doc = ap.ResumeInspection.store(self.run, run, policy), json.loads((self.run / ap.RunClosure.NAME).read_bytes())
        events = closure_doc["events"]
        self.assertEqual([(e["phase"], e["result"]["code"]) for e in events], [("PREPARED", "RUNTIME_CLOSURE_UNOBSERVED"), ("TARGET_RELEASE_INTENT", "RUNTIME_CLOSURE_UNOBSERVED"),
                                                                                ("TARGET_RELEASED", "RUNTIME_CLOSURE_UNOBSERVED"), ("RUN_RELEASE_INTENT", "AUTOPILOT_TARGET_CHANGED")])
        ap.RunClosure.validate(closure_doc, run, store)  # the persisted document is valid

        def result_of(terminal, code):
            verdict = autonomy.classify(autonomy.Outcome("closure", ap.TERMINAL_EXITS[terminal], code, (), frozenset()))
            return {"terminal": terminal, "exit": ap.TERMINAL_EXITS[terminal], "code": code, "classification": {"kind": verdict.kind, "reason": verdict.reason}}

        def rebound(first_three, last):
            changed = copy.deepcopy(closure_doc)
            for i, event in enumerate(changed["events"]):
                event["result"] = copy.deepcopy(first_three if i < 3 else last)
            forged, forged_run_ = self.rebind(changed, run)
            return lambda: ap.RunClosure.validate(forged, forged_run_, store)
        target = events[3]["result"]
        # the step is the one outcome() makes and no other: only the prior code and terminal of the exemption can be what accepts or refuses each rebound document
        for name, early in {"a crash": result_of("HARD_STOP", "RUNTIME_CRASH"), "a failed rollback that carries the code of the unobserved boundary": result_of("ROLLBACK_FAILED", "RUNTIME_CLOSURE_UNOBSERVED"),
                            "the unobserved boundary": events[0]["result"]}.items():
            with self.subTest(name):
                rebound(early, early)()  # the control: the same document without the step is valid, so a refusal below is the step's
                if early == events[0]["result"]:
                    rebound(early, target)()
                else:
                    self.stopped("AUTOPILOT_CLOSE_INVALID", rebound(early, target))
        self.stopped("AUTOPILOT_CLOSE_INVALID", rebound(events[0]["result"], result_of("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED")))  # no other step over the unobserved boundary

    def test_a_restore_that_does_not_hold_is_hard_stop_whatever_the_owner_does_over_a_recorded_clean_launch(self):
        self.astra_11_with_the_owner_active({}, ("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"), "RESTORED_METADATA")

    def test_a_restore_that_does_not_hold_is_hard_stop_whatever_the_owner_does_over_a_recorded_restored_deferral(self):
        self.astra_11_with_the_owner_active({"producer": self.producer(touch=False, variant="early-owner")}, ("DEFER", "RUNTIME_OWNER_ACTIVE"), "OBSERVATION")

    def test_a_restore_that_does_not_hold_is_hard_stop_whatever_the_owner_does_over_a_recorded_stop(self):
        def stopping(session):
            (self.run / "STOP").write_bytes(b"")  # the STOP appears during the launch; the clean not-started refusal is restored and STOPPED is merged over it (4.6)
            return self.producer(touch=False, variant="early-owner")(session)
        self.astra_11_with_the_owner_active({"producer": stopping}, ("STOPPED", "STOPPED"), "OBSERVATION")

    def owner_defer_at_the_start_of_the_runtime_stage(self, closing):
        """The owner becomes active between runtime-prepare and the runtime stage: the stage's own guard records DEFER NO_OBSERVATION_OWNER_ACTIVE before any marker. `closing`
        says whether the owner is still active when the closure observes."""
        self.guard_watch()
        state = {"armed": False}
        real_stage, real_boundary = ap.DownloadsDriver.stage, ap.OwnedSession.boundary

        def stage(d, name, *args, **kwargs):
            if name != "runtime":
                return real_stage(d, name, *args, **kwargs)
            state["armed"] = True
            try:
                return real_stage(d, name, *args, **kwargs)
            finally:
                state["armed"] = closing
        def boundary(owned):
            if state["armed"]:
                raise ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
            return real_boundary(owned)
        for patch in (mock.patch.object(ap.DownloadsDriver, "stage", stage), mock.patch.object(ap.OwnedSession, "boundary", boundary)):
            patch.start()
            self.addCleanup(patch.stop)
        self.watch_closure()
        summary = self.root / "summary.json"
        result = self.pipeline(report=summary)
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-1:], [("runtime", "DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4)], "recorded by the stage's own guard")
        self.assertIsNone(run["outcomes"][-1]["evidence"])
        self.assertEqual(self.events, [], "no job: the stage ended at its first guard")
        return result, run, summary

    def test_a_stop_and_an_owner_at_closure_over_a_recorded_dg2_leave_stopped_because_nothing_was_launched(self):
        """Repair 1 (C-4 on the recorded row, through finish): DG2 (consent changed after runtime-prepare) launched nothing. A STOP request that appears after the stage is merged
        by the closure's first observation; an owner active at its target observation is then not the unobserved boundary of a launch, so the result stays STOPPED."""
        self.guard_watch()
        real_stage, patches = ap.DownloadsDriver.stage, []

        def stage(d, name, *args, **kwargs):
            if name != "runtime":
                return real_stage(d, name, *args, **kwargs)
            before = pipe.autonomy.status.side_effect
            patches.extend([mock.patch.object(pipe.autonomy, "status", side_effect=lambda: dict(before(), consent_sha256="d" * 64)),
                            mock.patch.object(pipe.autonomy, "load_consent", return_value={"consent_sha256": "d" * 64})])
            for patch in patches:
                patch.start()
                self.addCleanup(patch.stop)
            try:
                return real_stage(d, name, *args, **kwargs)
            finally:
                for patch in patches:
                    patch.stop()
                (self.run / "STOP").write_bytes(b"")  # after the stage: the closure meets it
        def observe_target(closure):
            raise ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        for patch in (mock.patch.object(ap.DownloadsDriver, "stage", stage), mock.patch.object(ap.RunClosure, "observe_target", observe_target)):
            patch.start()
            self.addCleanup(patch.stop)
        self.watch_closure()
        summary = self.root / "summary.json"
        result = self.pipeline(report=summary)
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"]) for r in run["outcomes"]][-1:], [("runtime", "AUTONOMY_DISABLED", "AUTONOMY_DISABLED")])
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "STOPPED", 3, "STOPPED"))
        self.assertIn(("STOPPED", "NO_OBSERVATION_OWNER_ACTIVE", "STOPPED", True), self.closure_errors, "the owner DEFER met the merged STOPPED of a launch-less row")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("NOT_RUN", "REFUSED_BEFORE_LAUNCH"), "and the projection still says nothing was launched")
        self.assert_summary(summary, "STOPPED", "STOPPED", "NOT_RUN", "REFUSED_BEFORE_LAUNCH")

    def test_the_owner_active_before_the_runtime_stage_is_a_retryable_defer_when_the_closure_finds_it_gone(self):
        result, run, summary = self.owner_defer_at_the_start_of_the_runtime_stage(closing=False)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "DEFER", 4, "NO_OBSERVATION_OWNER_ACTIVE"),
                         "the driver's own refusal is not the closure's unobserved boundary")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("NOT_RUN", "REFUSED_BEFORE_LAUNCH"))
        self.assert_summary(summary, "DEFER", "NO_OBSERVATION_OWNER_ACTIVE", "NOT_RUN", "REFUSED_BEFORE_LAUNCH")
        autonomy, policy = ap.api.toolkit_sibling("autonomy"), (ap.canonical(self.policy), self.policy)
        decision = ap.ResumeInspection.inspect(self.run, autonomy.status(), policy, self.inputs_of())
        self.assertEqual((decision["action"], decision["eligible"]), ("CLEAN_BOUNDARY", True), "retryable: a clean boundary")

    def test_the_owner_active_before_the_runtime_stage_and_again_at_closure_is_the_unobserved_boundary(self):
        result, run, summary = self.owner_defer_at_the_start_of_the_runtime_stage(closing=True)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "RUNTIME_CLOSURE_UNOBSERVED"),
                         "the closure itself found the owner active: its own observation was not made")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("NOT_RUN", "REFUSED_BEFORE_LAUNCH"))
        self.assert_summary(summary, "HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", "NOT_RUN", "REFUSED_BEFORE_LAUNCH")
        autonomy, policy = ap.api.toolkit_sibling("autonomy"), (ap.canonical(self.policy), self.policy)
        decision = ap.ResumeInspection.inspect(self.run, autonomy.status(), policy, self.inputs_of())
        self.assertEqual((decision["action"], decision["eligible"]), ("FINAL", False))

    def stop_at_the_start_of_the_runtime_stage(self, closing):
        """A STOP request appears after runtime-prepare, before the runtime stage's first guard (D1: STOPPED without a proof says STOPPED, nothing about a launch)."""
        self.guard_watch()
        state = {"armed": False}
        real_stage, real_boundary = ap.DownloadsDriver.stage, ap.OwnedSession.boundary

        def stage(d, name, *args, **kwargs):
            if name != "runtime":
                return real_stage(d, name, *args, **kwargs)
            state["armed"] = True
            try:
                return real_stage(d, name, *args, **kwargs)
            finally:
                state["armed"] = False
                state["closing"] = closing
        def boundary(owned):
            if state.get("closing"):
                raise ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)  # the owner is active when the closure looks
            if state["armed"]:
                (self.run / "STOP").write_bytes(b"")
            return real_boundary(owned)
        for patch in (mock.patch.object(ap.DownloadsDriver, "stage", stage), mock.patch.object(ap.OwnedSession, "boundary", boundary)):
            patch.start()
            self.addCleanup(patch.stop)
        self.watch_closure()
        summary = self.root / "summary.json"
        result = self.pipeline(report=summary)
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-1:], [("runtime", "STOPPED", "STOPPED", 3)])
        self.assertIsNone(run["outcomes"][-1]["evidence"])
        self.assertEqual(self.events, [])
        return result, summary

    def test_a_stop_at_the_start_of_the_runtime_stage_projects_stopped_and_nothing_about_a_launch(self):
        result, summary = self.stop_at_the_start_of_the_runtime_stage(closing=False)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "STOPPED", 3, "STOPPED"))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("STOPPED", "STOPPED"))
        self.assert_summary(summary, "STOPPED", "STOPPED", "STOPPED", "STOPPED")
        self.assert_guidance(self.report_of(), None)

    def test_a_stop_at_the_start_of_the_runtime_stage_and_an_owner_at_closure_is_hard_stop_beside_stopped(self):
        result, summary = self.stop_at_the_start_of_the_runtime_stage(closing=True)
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "RUNTIME_CLOSURE_UNOBSERVED"),
                         "OQ7: the closure could not observe the boundary of a recorded STOPPED either")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("STOPPED", "STOPPED"))
        self.assert_summary(summary, "HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", "STOPPED", "STOPPED")
        self.assert_guidance(self.report_of(), None)

    def post_marker_failure(self, patch, row, want_code):
        """A failure after the marker that leaves no runtime outcome document: the projection says the marker's state is unknown (fail closed), with its own guidance."""
        self.guard_watch()
        patch.start()
        self.addCleanup(patch.stop)
        summary = self.root / "summary.json"
        result = self.pipeline(report=summary)
        run = self.journal_doc()
        self.assertEqual([(r["stage"], r["terminal"], r["code"], r["exit"]) for r in run["outcomes"]][-1:], [row])
        self.assertIsNone(run["outcomes"][-1]["evidence"], "no outcome document is bound to the row")
        self.assertEqual((result["finalized"], result["terminal"], result["code"]), (True, "HARD_STOP", want_code))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_STATE_UNKNOWN"))
        self.assert_summary(summary, "HARD_STOP", want_code, "RESTORE_PENDING", "MARKER_STATE_UNKNOWN")
        self.assert_guidance(self.report_of(), ap.RESTORE_UNKNOWN_GUIDANCE)
        return run

    def test_a_fatal_stop_after_the_marker_recorded_as_a_safety_fact_is_a_marker_in_an_unknown_state(self):
        def capture(lr, publish):
            raise ap.Stop("AUTOPILOT_FILE_CHANGED")  # a fatal code of the post-launch mode: _failure rewrites it to AUTOPILOT_SAFETY_FACT
        run = self.post_marker_failure(mock.patch.object(ap.LaunchRestore, "capture_evidence", capture), ("runtime", "HARD_STOP", "AUTOPILOT_SAFETY_FACT", 1), "AUTOPILOT_SAFETY_FACT")
        self.assertEqual(run["outcomes"][-1]["classification"]["reason"], "FACT:protection_failed")
        self.assertTrue((self.ded / "modops" / "launch-restore-pending.json").exists(), "and the marker really is there")

    def test_an_evidence_invalid_from_the_outcome_writer_is_a_marker_in_an_unknown_state(self):
        real = ap.runtime_outcome_problem

        def problem(doc):
            return "FORCED_OUTCOME_SHAPE" if self.in_guard and isinstance(doc, dict) and "marker_disposition" in doc else real(doc)  # the call of finish() writes the document
        self.post_marker_failure(mock.patch.object(ap, "runtime_outcome_problem", problem), ("runtime", "HARD_STOP", "AUTOPILOT_EVIDENCE_INVALID", 1), "AUTOPILOT_EVIDENCE_INVALID")

    def test_a_stage_exception_after_the_marker_is_a_marker_in_an_unknown_state(self):
        real = ap.PostLaunchGuard.observe

        def observe(guard, *, owners=False):
            if not owners:
                raise RuntimeError("a bug after the marker")  # the call of finish() before it writes the outcome document
            return real(guard, owners=owners)
        self.post_marker_failure(mock.patch.object(ap.PostLaunchGuard, "observe", observe), ("runtime", "HARD_STOP", "AUTOPILOT_STAGE_EXCEPTION", 1), "AUTOPILOT_STAGE_EXCEPTION")

    def test_a_refusal_before_the_marker_with_its_reason_document_is_not_run_whatever_the_failure(self):
        """Proof kind 1: the stage's own runtime-reason.json (written before the marker only) turns a failure into 'refused before the launch'."""
        self.guard_watch()
        summary = self.root / "summary.json"
        result = self.pipeline(self.native({"acquire_error": "JOB_NAMESPACE"}), report=summary)
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"]), ("runtime", "HARD_STOP", "RUNTIME_NATIVE_REFUSED"))
        self.assertEqual(row["evidence"], f"stages/{row['sequence']:05d}-runtime/runtime-reason.json")
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("NOT_RUN", "REFUSED_BEFORE_LAUNCH"))
        self.assert_summary(summary, "HARD_STOP", "RUNTIME_NATIVE_REFUSED", "NOT_RUN", "REFUSED_BEFORE_LAUNCH")
        self.assertEqual(self.report_of()["runtime_evidence"]["reason"]["document"]["row"], "N3")
        self.assert_guidance(self.report_of(), None)
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists())

    def failing_reason_writes(self):
        real = ap.Artifacts.json

        def json_(artifacts, rel, value, stage):
            if rel.endswith("/runtime-reason.json"):
                raise OSError("the disk is full")  # reason() then returns its Stop without evidence
            return real(artifacts, rel, value, stage)
        patch = mock.patch.object(ap.Artifacts, "json", json_)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_job_busy_defer_whose_reason_document_could_not_be_written_is_still_deferred(self):
        """Proof kind 3: a defer code of the runtime stage is raised before the marker only, with its reason document or without it."""
        self.guard_watch()
        self.failing_reason_writes()
        summary = self.root / "summary.json"
        result = self.pipeline(self.native({"job_exists": True}), report=summary)
        row = self.journal_doc()["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"], row["evidence"]), ("runtime", "DEFER", "RUNTIME_JOB_BUSY", None))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("DEFERRED", "JOB_BUSY"))
        self.assert_summary(summary, "DEFER", "RUNTIME_JOB_BUSY", "DEFERRED", "JOB_BUSY")

    def test_a_failure_before_the_marker_without_a_proof_is_a_false_alarm_in_the_fail_closed_direction(self):
        """No reason document, no defer code: nothing in the row says the marker was not written, so the state is unknown and the guidance says 'may exist'."""
        self.guard_watch()
        self.failing_reason_writes()
        summary = self.root / "summary.json"
        result = self.pipeline(self.native({"acquire_error": "JOB_NAMESPACE"}), report=summary)
        row = self.journal_doc()["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"], row["evidence"]), ("runtime", "HARD_STOP", "RUNTIME_NATIVE_REFUSED", None))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_STATE_UNKNOWN"))
        self.assert_summary(summary, "HARD_STOP", "RUNTIME_NATIVE_REFUSED", "RESTORE_PENDING", "MARKER_STATE_UNKNOWN")
        self.assert_guidance(self.report_of(), ap.RESTORE_UNKNOWN_GUIDANCE)
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists(), "and indeed no marker exists: the guidance says 'may'")

    def test_a_listed_result_json_that_changed_before_the_closure_fails_the_closure_and_claims_no_sentence(self):
        """Repair 1 (L0F1, D4): runtime_nxm_closed no longer swallows the Stop of the store; the report build stops, as it does for every other listed document. Only that read
        touches the listed launch/result.json (the derivation of C-1 and the restore-aware check never read it)."""
        self.guard_watch()
        changed = []

        def tamper():
            rows = self.journal_doc()["outcomes"]
            path = self.run / (rows[-2]["evidence"].rsplit("/", 1)[0] + "/launch/result.json")
            path.write_bytes(path.read_bytes() + b" ")
            changed.append(path)
        self.on_leave.append(tamper)
        summary = self.root / "summary.json"
        result = self.pipeline(self.native({"producer": self.producer(result={"nxm_box": NXM_OK})}), report=summary)
        self.assertEqual(len(changed), 1)
        self.assertEqual(result["finalized"], False, "the closure did not complete")
        self.assertEqual((result["phase"], result["terminal"], result["exit"], result["code"]), ("REFUSED", "HARD_STOP", 1, "AUTOPILOT_SAFETY_FACT"),
                         "AUTOPILOT_FILE_CHANGED is a safety fact (protection_failed)")
        self.assertFalse((self.run / "report.json").exists(), "no report: the build stopped before the first file")
        self.assertNotIn(ap.RUNTIME_DISCLOSURE_NXM, json.dumps(result))
        doc = json.loads(summary.read_bytes())  # the refusal result still has a valid summary v4, with the runtime of its journal
        self.assertEqual((doc["schema"], doc["phase"], doc["terminal"], doc["runtime"], doc["runtime_reason"]),
                         ("modops.autopilot-summary.v4", "REFUSED", "HARD_STOP", result["runtime"], result["runtime_reason"]))

    def test_a_pending_marker_beside_a_recorded_clean_launch_is_hard_stop_and_a_retained_marker(self):
        """C-3 (L2F1): the closure never removes the marker; its code is projected as RESTORE_PENDING with the guidance."""
        self.guard_watch()
        marker, summary = self.ded / "modops" / "launch-restore-pending.json", self.root / "summary.json"
        self.on_leave.append(lambda: marker.write_bytes(b"{}"))
        result = self.pipeline(report=summary)
        run = self.journal_doc()
        self.assertEqual((run["outcomes"][-1]["terminal"], run["outcomes"][-1]["code"]), ("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"), "the journal still says clean")
        self.assertEqual((result["finalized"], result["terminal"], result["exit"], result["code"]), (True, "HARD_STOP", 1, "AUTOPILOT_LAUNCH_RESTORE_PENDING"))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("RESTORE_PENDING", "MARKER_RETAINED"))
        self.assert_summary(summary, "HARD_STOP", "AUTOPILOT_LAUNCH_RESTORE_PENDING", "RESTORE_PENDING", "MARKER_RETAINED")
        report = self.report_of()
        self.assert_guidance(report, ap.RESTORE_PENDING_GUIDANCE)
        self.assertEqual(report["runtime_disclosure"], ap.RUNTIME_DISCLOSURE, "no signals statement beside a failed closure")
        self.assertEqual(marker.read_bytes(), b"{}", "the closure never touches the marker")

    def test_the_reason_document_of_a_refused_prepare_stage_is_listed_in_the_report(self):
        """Repair 1 (L2F3): a DG refusal's runtime-reason.json is runtime_evidence.prepare_reason, validated. (DG4: with an owner process active the journal's own guard refuses the
        write of the document, and the row is the DEFER without evidence of proof kind 3.)"""
        self.guard_watch()
        real_stage = ap.DownloadsDriver.stage

        def stage(d, name, *args, **kwargs):
            try:
                return real_stage(d, name, *args, **kwargs)
            finally:
                if name == "runtime-prepare":
                    self.steam = True  # Steam is down only for DG4 of the prepare stage
        patch = mock.patch.object(ap.DownloadsDriver, "stage", stage)
        patch.start()
        self.addCleanup(patch.stop)
        self.hook("prepare", before=lambda rt, prefix: setattr(self, "steam", False))
        result = self.pipeline()
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"]), ("runtime-prepare", "DEFER", "STEAM_NOT_RUNNING"))
        rel = f"stages/{row['sequence']:05d}-runtime-prepare/runtime-reason.json"
        self.assertEqual(row["evidence"], rel)
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("DEFERRED", "STEAM_NOT_RUNNING"))
        evidence = self.report_of()["runtime_evidence"]
        listed = {f["path"]: f for f in run["files"]}[rel]
        self.assertEqual(evidence["prepare_reason"], {"path": rel, "sha256": listed["sha256"], "bytes": listed["bytes"], "document": self.artifact(rel)})
        self.assertEqual(self.artifact(rel)["row"], "DG4")
        self.assertEqual([k for k in ("reason", "feedback_reason") if evidence[k]], [], "and no other stage's reason is named")

    def test_the_reason_document_of_a_refused_feedback_stage_is_listed_in_the_report(self):
        """Repair 1 (L2F3): an R5b refusal's runtime-reason.json is runtime_evidence.feedback_reason, validated."""
        self.guard_watch()
        real, calls = ap.api.tf_assess_automated, []

        def assess(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:  # the second assessment, the one of runtime-feedback
                raise ap.api.ModopsError("TRIALFEEDBACK_TEST", "the second assessment cannot be made")
            return real(*args, **kwargs)
        patch = mock.patch.object(ap.api, "tf_assess_automated", assess)
        patch.start()
        self.addCleanup(patch.stop)
        result = self.pipeline()
        run = self.journal_doc()
        row = run["outcomes"][-1]
        self.assertEqual((row["stage"], row["terminal"], row["code"]), ("runtime-feedback", "HARD_STOP", "RUNTIME_EVIDENCE_INVALID"))
        rel = f"stages/{row['sequence']:05d}-runtime-feedback/runtime-reason.json"
        self.assertEqual(row["evidence"], rel)
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("STOPPED", "OBSERVATION_REFUSED"))
        evidence = self.report_of()["runtime_evidence"]
        listed = {f["path"]: f for f in run["files"]}[rel]
        self.assertEqual(evidence["feedback_reason"], {"path": rel, "sha256": listed["sha256"], "bytes": listed["bytes"], "document": self.artifact(rel)})
        self.assertEqual(self.artifact(rel)["row"], "R5b")
        self.assertEqual([k for k in ("reason", "prepare_reason") if evidence[k]], [])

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


# ---------------------------------------------------------------------------------------------------------------- S5a-4c: Table C, the runtime projection, summary v4 and the disclosure (pure)
class ClosureTableTests(unittest.TestCase):
    """Table C over RunClosure.outcome: the recorded result, one closure observation and the journal context `launched` (a runtime row exists). Each row of the plan has its own
    cases; the same observation over a run that launched nothing is what it was before S5a-4c (C-6)."""
    OWNER = ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
    STOP = ap.Stop("STOPPED", "STOPPED", 3)
    LIMIT = {"bound": "stage_wall_seconds", "limit": 7200}
    DEADLINE = ap.Stop("CAP_REACHED", "CAP_REACHED", 3, details=LIMIT)
    TRIAL = forged_row("runtime-feedback", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")
    STOPPED_ROW = forged_row("runtime-feedback", "STOPPED", "STOPPED")
    CAP_ROW = forged_row("runtime-feedback", "CAP_REACHED", "CAP_REACHED", details=LIMIT)
    SAFETY_ROW = dict(forged_row("runtime", "HARD_STOP", "AUTOPILOT_SAFETY_FACT"), classification={"kind": "HARD_STOP", "reason": "FACT:formal_save_changed"})

    @staticmethod
    def shape(result):
        return result["terminal"], result["code"], result["exit"]

    def test_c2_c3_c3b_a_recorded_failure_is_preserved_whatever_the_closure_observes(self):
        for name, previous in {"a crash": forged_row("runtime", "HARD_STOP", "RUNTIME_CRASH"), "a blocked restore": forged_row("runtime", "HARD_STOP", "RUNTIME_RESTORE_BLOCKED"),
                               "a deferred restore": forged_row("runtime", "HARD_STOP", "RUNTIME_RESTORE_DEFERRED"),
                               "unproven cleanup": forged_row("runtime", "ROLLBACK_FAILED", "RUNTIME_CLEANUP_UNPROVEN"),
                               "a failed restore": forged_row("runtime", "ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED"), "a formal-save fact": self.SAFETY_ROW}.items():
            for launched in (True, False):
                for error in (self.OWNER, self.STOP, self.DEADLINE):
                    with self.subTest(name, launched=launched, error=error.code):
                        kept = ap.RunClosure.outcome(previous, error, launched=launched)
                        self.assertEqual(kept, ap.RunClosure.outcome(previous), "nothing the closure observes about the owner, a STOP or the deadline changes it")
                        self.assertEqual(self.shape(kept)[0], previous["terminal"])
        crash = forged_row("runtime", "HARD_STOP", "RUNTIME_CRASH")
        fact = ap.RunClosure.outcome(crash, ap.Stop("FORMAL_SAVE_CHANGED"), launched=True)
        self.assertEqual(self.shape(fact), ("HARD_STOP", "AUTOPILOT_SAFETY_FACT", 1), "a formal-save fact of the closure still outranks a crash (the precedence is unchanged)")
        rollback = ap.RunClosure.outcome(crash, ap.Stop("ROLLBACK_FAILED", "ROLLBACK_FAILED", 5), launched=True)
        self.assertEqual(rollback["terminal"], "ROLLBACK_FAILED")

    def test_c4_a_closure_owner_defer_over_a_launched_trial_or_defer_is_a_hard_stop_that_is_not_retryable(self):
        recorded = {"TRIAL_CODE_SIGNALS_ONLY": self.TRIAL, "NO_OBSERVATION_OWNER_ACTIVE": forged_row("runtime", "DEFER", "NO_OBSERVATION_OWNER_ACTIVE"),
                    **{code: forged_row("runtime", "DEFER", code) for code in sorted(ap.RUNTIME_DEFER_CODES)}}
        autonomy = ap.api.toolkit_sibling("autonomy")
        for name, previous in recorded.items():
            with self.subTest(name):
                got = ap.RunClosure.outcome(previous, self.OWNER, launched=True)
                self.assertEqual(self.shape(got), ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1))
                verdict = autonomy.classify(autonomy.Outcome("closure", 1, "RUNTIME_CLOSURE_UNOBSERVED", (), frozenset()))
                self.assertEqual(got["classification"], {"kind": verdict.kind, "reason": verdict.reason}, "the very classification the closure validator derives")
                self.assertEqual(ap.RunClosure.outcome(got, self.OWNER, launched=True), got, "and a second observation does not change it")
                # the same observation over a run that launched nothing is what it always was: a DEFER
                self.assertEqual(self.shape(ap.RunClosure.outcome(previous, self.OWNER)), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4))
        self.assertIn("RUNTIME_CLOSURE_UNOBSERVED", ap.SUMMARY_CODES)
        self.assertNotIn("RUNTIME_CLOSURE_UNOBSERVED", ap.ResumeInspection.DEFER_CODES, "not a clean boundary, so never a retry")
        self.assertNotIn("RUNTIME_CLOSURE_UNOBSERVED", ap.RUNTIME_DEFER_CODES)
        launcher = (ROOT / "tools/Launcher/AutopilotRun.cs").read_text(encoding="utf-8")
        self.assertNotIn("RUNTIME_CLOSURE_UNOBSERVED", re.search(r"SERIES_RETRYABLE = \{(.*?)\};", launcher, re.S)[1])

    def test_c4_only_the_closure_owner_defer_is_turned_and_a_runtime_defer_stays_a_defer(self):
        got = ap.RunClosure.outcome(self.TRIAL, ap.Stop("RUNTIME_OWNER_ACTIVE", "DEFER", 4), launched=True)
        self.assertEqual(self.shape(got), ("DEFER", "RUNTIME_OWNER_ACTIVE", 4), "a DEFER of the runtime stages is not the closure's own observation")
        for row in (self.STOPPED_ROW, self.CAP_ROW):  # nor does it lose to the merge order of 4.6: CAP_REACHED over STOPPED over DEFER (C-5)
            self.assertEqual(ap.RunClosure.outcome(row, ap.Stop("RUNTIME_OWNER_ACTIVE", "DEFER", 4), launched=True), ap.RunClosure.outcome(row), row["terminal"])

    def test_c4_is_judged_on_the_recorded_row_and_not_on_what_an_earlier_observation_merged(self):
        """Repair 1 (L2F2, OQ7): the closure merges a STOP or the deadline first and meets an owner process afterwards; the journal's last row decides."""
        unobserved = ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1)
        recorded_rows = {"a clean launch": self.TRIAL, "a restored deferral": forged_row("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE"), "a recorded STOP": self.STOPPED_ROW,
                         "a recorded deadline": self.CAP_ROW}
        for name, recorded in recorded_rows.items():
            for merge in (self.STOP, self.DEADLINE):
                with self.subTest(name, merge=merge.code):
                    merged = ap.RunClosure.outcome(recorded, merge, launched=True)
                    self.assertIn(merged["terminal"], ("STOPPED", "CAP_REACHED"))
                    self.assertEqual(self.shape(ap.RunClosure.outcome(merged, self.OWNER, launched=True, recorded=recorded)), unobserved,
                                     "HARD_STOP outranks STOPPED and CAP_REACHED (4.6): the merged result does not absorb the boundary the closure could not observe")
                    first = ap.RunClosure.outcome(recorded, self.OWNER, launched=True, recorded=recorded)  # the other order
                    self.assertEqual(self.shape(first), unobserved)
                    self.assertEqual(ap.RunClosure.outcome(first, merge, launched=True, recorded=recorded), first, "and a STOP or the deadline afterwards leaves it")
        # a recorded row that launched nothing (DG2, a missing tool): the merged STOPPED is the result and a later owner DEFER does not rewrite it; the row decides, not the merge
        for terminal in ("AUTONOMY_DISABLED", "TOOL_MISSING"):
            with self.subTest(terminal):
                row = forged_row("runtime", terminal, terminal)
                merged = ap.RunClosure.outcome(row, self.STOP, launched=True)
                self.assertEqual(self.shape(merged), ("STOPPED", "STOPPED", 3))
                self.assertEqual(self.shape(ap.RunClosure.outcome(merged, self.OWNER, launched=True, recorded=row)), ("STOPPED", "STOPPED", 3))
                self.assertEqual(self.shape(ap.RunClosure.outcome(row, self.OWNER, launched=True, recorded=row)), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4))

    def test_boundary_result_gives_both_closure_observations_the_recorded_row_of_the_journal(self):
        """Repair 1: at both observations of boundary_result (the boundary and the target) C-4 is judged on the journal's last row, kept in self.recorded, and not on the result
        an earlier observation merged: after a STOP merged over a row that launched nothing, an owner DEFER leaves STOPPED; over a recorded clean launch it is the unobserved
        boundary."""
        owner = self.OWNER

        def refuse():
            raise owner

        def closure_for(recorded, site):
            nothing = lambda: None
            return types.SimpleNamespace(o=types.SimpleNamespace(boundary=refuse if site == "boundary" else nothing), observe_target=refuse if site == "target" else nothing,
                                         outcome=ap.RunClosure.outcome, launched=True, recorded=recorded)
        dg2 = forged_row("runtime", "AUTONOMY_DISABLED", "AUTONOMY_DISABLED")
        for site in ("boundary", "target"):
            for name, recorded, want in (("a row that launched nothing", dg2, ("STOPPED", "STOPPED", 3)), ("a recorded clean launch", self.TRIAL, ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1))):
                with self.subTest(f"{site}: {name}"):
                    merged = ap.RunClosure.outcome(recorded, self.STOP, launched=True)
                    got = ap.RunClosure.boundary_result(closure_for(recorded, site), merged, observe=site == "target")
                    self.assertEqual(self.shape(got), want)

    def test_a_failed_restore_check_replaces_the_unobserved_boundary_and_nothing_else(self):
        """Repair 2 (L0F0): not observed is weaker than observed broken. AUTOPILOT_TARGET_CHANGED replaces a HARD_STOP RUNTIME_CLOSURE_UNOBSERVED (the closure's own result:
        only C-4 raises that code) over every row of C4_RECORDED, and nothing else; in the reverse order TARGET_CHANGED stays."""
        autonomy, target = ap.api.toolkit_sibling("autonomy"), ap.Stop("AUTOPILOT_TARGET_CHANGED")
        verdict = autonomy.classify(autonomy.Outcome("closure", 1, "AUTOPILOT_TARGET_CHANGED", (), frozenset()))
        changed = ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1)
        recorded_rows = {"a clean launch": self.TRIAL, "a restored deferral": forged_row("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE"), "a recorded STOP": self.STOPPED_ROW,
                         "a recorded deadline": self.CAP_ROW}
        self.assertEqual(len(ap.RunClosure.C4_RECORDED), len(recorded_rows), "one case per recorded terminal that C-4 covers")
        for name, recorded in recorded_rows.items():
            with self.subTest(name):
                unobserved = ap.RunClosure.outcome(recorded, self.OWNER, launched=True, recorded=recorded)
                self.assertEqual(self.shape(unobserved), ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1))
                got = ap.RunClosure.outcome(unobserved, target, launched=True, recorded=recorded)
                self.assertEqual(self.shape(got), changed)
                self.assertEqual(got["classification"], {"kind": verdict.kind, "reason": verdict.reason}, "the classification the closure validator derives")
                self.assertEqual(ap.RunClosure.outcome(got, target, launched=True, recorded=recorded), got, "stable")
                first = ap.RunClosure.outcome(recorded, target, launched=True, recorded=recorded)  # the reverse order
                self.assertEqual(self.shape(first), changed)
                self.assertEqual(ap.RunClosure.outcome(first, self.OWNER, launched=True, recorded=recorded), first, "an owner DEFER afterwards leaves it")
        rollback_row = forged_row("runtime", "ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED")
        for name, previous in {"a recorded crash": forged_row("runtime", "HARD_STOP", "RUNTIME_CRASH"), "a HARD_STOP of another code": forged_row("runtime", "HARD_STOP", "AUTOPILOT_INPUTS_CHANGED"),
                               "a safety fact": self.SAFETY_ROW, "a failed rollback": rollback_row,
                               "a failed rollback that carries the code of the unobserved boundary": dict(ap.RunClosure.outcome(rollback_row), code="RUNTIME_CLOSURE_UNOBSERVED")}.items():
            with self.subTest("not replaced: " + name):
                kept = ap.RunClosure.outcome(previous, target, launched=True)
                self.assertEqual(kept, ap.RunClosure.outcome(previous), "what it was")
                self.assertEqual(kept["terminal"], previous["terminal"])
                if previous["terminal"] == "ROLLBACK_FAILED":
                    self.assertEqual((kept["terminal"], kept["exit"]), ("ROLLBACK_FAILED", 5), "terminal 5 is kept")
        self.assertEqual(self.shape(ap.RunClosure.outcome(forged_row("runtime", "HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED"), ap.Stop("AUTOPILOT_INPUTS_CHANGED"), launched=True)),
                         ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1), "and only that one code is replaced, and only by that one failure")

    def test_c4_never_converts_the_error_of_the_driver_itself(self):
        """Repair 1 (L1F1): the owner became active before the marker and the stage recorded its own DEFER NO_OBSERVATION_OWNER_ACTIVE; finish passes that same Stop in as the
        driver's error. It is the already-classified refusal, a retryable DEFER; only what the closure observes afterwards can be the unobserved boundary."""
        row = forged_row("runtime", "DEFER", "NO_OBSERVATION_OWNER_ACTIVE")
        kept = ap.RunClosure.outcome(row, self.OWNER, launched=True, driver=True)
        self.assertEqual(self.shape(kept), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4))
        self.assertEqual(kept, ap.RunClosure.outcome(row), "not a new closure outcome")
        self.assertEqual(self.shape(ap.RunClosure.outcome(kept, self.OWNER, launched=True, recorded=row)), ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1),
                         "the closure's own observation then finds the owner active")
        self.assertEqual(self.shape(ap.RunClosure.outcome(self.TRIAL, self.OWNER, launched=True, driver=True)), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4))

    def test_the_closure_observation_is_restore_aware_only_for_a_launch_whose_marker_was_removed(self):
        """ASTRA-11: observe_target compares a restored launch with the restore evidence, every other run (a blocker that kept its marker included) with the raw preimage, and a
        run that says it was restored and cannot show it is not restored: HARD_STOP AUTOPILOT_TARGET_CHANGED, whatever the owner is doing (repair 1: it never goes through
        p.target_changed, which DEFERs when an owner process is active)."""
        refused = ("stop", "HARD_STOP", "AUTOPILOT_TARGET_CHANGED")

        def observe(restore, problem=None):
            calls = []
            p = types.SimpleNamespace(target_activity=lambda lease, final: calls.append(("raw", final)), target_changed=lambda final: calls.append(("changed", final)))
            if isinstance(restore, Exception):
                def recorded(run, store):
                    raise restore
            else:
                recorded = lambda run, store: restore
            closure = types.SimpleNamespace(o=types.SimpleNamespace(p=p, lease="lease"), j=types.SimpleNamespace(state={}, artifacts=None), recorded_restore=recorded,
                                            restore_problem=lambda evidence: calls.append(("check", evidence)) or problem)
            try:
                ap.RunClosure.observe_target(closure)
            except ap.Stop as stop:
                calls.append(("stop", stop.terminal, stop.code))
            return calls
        self.assertEqual(observe(None), [("raw", True)], "a blocker, a run that launched nothing, a run that never asked for a launch: the raw comparison")
        self.assertEqual(observe(("manifest", "rows", "record")), [("check", ("manifest", "rows", "record"))], "restored and verified: the restore-aware check, and nothing else")
        self.assertEqual(observe(("manifest", "rows", "record"), problem="RESTORED_BYTES"), [("check", ("manifest", "rows", "record")), refused],
                         "the refusal itself, and no call of p.target_changed (it would DEFER for an active owner)")
        for exc in (ap.Stop("AUTOPILOT_FILE_CHANGED"), ValueError("restore evidence"), KeyError("manifest"), OSError("gone")):
            self.assertEqual(observe(exc), [refused], "evidence that does not read back is not a restore: " + type(exc).__name__)

    def test_c1_and_c3_launch_checks_over_the_recorded_result(self):
        rows = [forged_row("runtime-prepare", None, "RUNTIME_PREPARED", "p"), forged_row("runtime", None, "LAUNCH_RECORDED", "l"),
                forged_row("runtime-feedback", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", "f")]
        trial, deferred = ap.RunClosure.outcome(rows[-1]), ap.RunClosure.outcome(forged_row("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE"))
        crash = ap.RunClosure.outcome(forged_row("runtime", "HARD_STOP", "RUNTIME_CRASH"))

        def checks(result, *, run=None, problem=None, pending=False, launched=True):
            owner = types.SimpleNamespace(p=types.SimpleNamespace(target=Path("target")))
            closure = types.SimpleNamespace(j=types.SimpleNamespace(artifacts=Listed()), o=owner, launched=launched, outcome=ap.RunClosure.outcome)
            with mock.patch.object(ap, "runtime_signals_problem", return_value=problem), mock.patch.object(ap.api, "launch_restore_pending", return_value=pending):
                return ap.RunClosure.launch_checks(closure, run or forged_run(*rows), result)
        self.assertEqual(checks(trial), trial, "a derived trial terminal with no marker is what it was")
        self.assertEqual(self.shape(checks(trial, problem="EVIDENCE")), ("HARD_STOP", "AUTOPILOT_CLOSE_INVALID", 1), "C-1: the rows do not derive the terminal")
        # C-3: the marker is removed only after a verified restore, so a recorded non-failure beside a pending marker is inconsistent; a recorded blocker keeps its marker
        for name, result in {"a trial terminal": trial, "a deferral": deferred}.items():
            with self.subTest(name):
                self.assertEqual(self.shape(checks(result, pending=True)), ("HARD_STOP", "AUTOPILOT_LAUNCH_RESTORE_PENDING", 1))
                self.assertEqual(checks(result, pending=True, launched=False), result, "a run that launched nothing has nothing to restore")
                self.assertEqual(checks(result, pending=False), result)
        self.assertEqual(checks(crash, pending=True), crash, "the recorded terminal stays beside the marker it kept (C-3)")
        for run in (forged_run(*rows, schema=ap.RUN_SCHEMA), forged_run(*rows, schema="modops.autopilot-run.v2")):
            self.assertEqual(checks(trial, run=run, problem="EVIDENCE", pending=True), trial, "a run that never asked for a launch is not read by these rows")

    def test_c5_stop_and_the_deadline_merge_over_a_clean_launch_in_the_order_of_section_4_6(self):
        stopped, capped, unobserved = ("STOPPED", "STOPPED", 3), ("CAP_REACHED", "CAP_REACHED", 3), ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", 1)
        defer_row = forged_row("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE")
        cases = [("a clean launch and a STOP", self.TRIAL, self.STOP, stopped), ("a clean launch and the deadline", self.TRIAL, self.DEADLINE, capped),
                 ("a deferred launch and a STOP", defer_row, self.STOP, stopped), ("a deferred launch and the deadline", defer_row, self.DEADLINE, capped),
                 ("a recorded STOP and the deadline", self.STOPPED_ROW, self.DEADLINE, capped),
                 ("a recorded deadline and a STOP", self.CAP_ROW, self.STOP, capped),
                 # repair 1 (OQ7, disposition 2): a closure owner DEFER over a recorded STOPPED or CAP_REACHED of a launched run is the closure's unmade final observation too
                 ("a recorded deadline and an owner DEFER", self.CAP_ROW, self.OWNER, unobserved), ("a recorded STOP and an owner DEFER", self.STOPPED_ROW, self.OWNER, unobserved),
                 ("a recorded STOP and a STOP", self.STOPPED_ROW, self.STOP, stopped)]
        for name, previous, error, want in cases:
            with self.subTest(name):
                got = ap.RunClosure.outcome(previous, error, launched=True)
                self.assertEqual(self.shape(got), want)
                if want[0] == "CAP_REACHED":
                    self.assertEqual(got["details"], self.LIMIT)
        # a recorded failure keeps its row over STOP and the deadline (C-3b); a run that launched nothing is exactly what it was
        for previous in (forged_row("runtime", "HARD_STOP", "RUNTIME_CRASH"), forged_row("runtime", "ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED")):
            for error in (self.STOP, self.DEADLINE):
                self.assertEqual(ap.RunClosure.outcome(previous, error, launched=True), ap.RunClosure.outcome(previous))
        self.assertEqual(self.shape(ap.RunClosure.outcome(self.CAP_ROW, self.STOP)), stopped, "without a launch the last observation wins, as before")
        self.assertEqual(self.shape(ap.RunClosure.outcome(self.STOPPED_ROW, self.OWNER)), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4))

    def test_c6_every_other_row_is_as_before(self):
        for previous in (forged_row("runtime", "AUTONOMY_DISABLED", "AUTONOMY_DISABLED"), forged_row("audit", "TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDITED")):
            for launched in (True, False):
                with self.subTest(previous["terminal"], launched=launched):
                    self.assertEqual(self.shape(ap.RunClosure.outcome(previous, self.OWNER, launched=launched)), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE", 4))
                    self.assertEqual(self.shape(ap.RunClosure.outcome(previous, self.STOP, launched=launched)), ("STOPPED", "STOPPED", 3))
        self.assertEqual(self.shape(ap.RunClosure.outcome(self.TRIAL, None, launched=True)), ("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", 3), "no observation, no change")

    def test_c1_a_trial_terminal_that_its_rows_do_not_derive_is_refused(self):
        rows = [forged_row("runtime-prepare", None, "RUNTIME_PREPARED", "p"), forged_row("runtime", None, "LAUNCH_RECORDED", "l"),
                forged_row("runtime-feedback", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", "f")]

        def derived(store, stage, rel, schema=None):
            row = next(r for r in rows if r["stage"] == stage)
            return {key: row[key] for key in ("exit", "code", "terminal", "report_sha256", "classification")}
        with mock.patch.object(ap, "internal_outcome", derived):
            self.assertIsNone(ap.runtime_signals_problem(forged_run(*rows), Listed()), "three rows that re-derive themselves")
            self.assertEqual(ap.runtime_signals_problem(forged_run(*rows[1:]), Listed()), "ROWS", "no runtime-prepare row")
            self.assertEqual(ap.runtime_signals_problem(forged_run(rows[0], rows[2]), Listed()), "ROWS", "no runtime row")
            self.assertEqual(ap.runtime_signals_problem(forged_run(rows[0], rows[2], rows[1]), Listed()), "ROWS", "the wrong order")
            self.assertEqual(ap.runtime_signals_problem(forged_run(*rows, schema="modops.autopilot-run.v1"), Listed()), "ROWS", "a run that never asked for a launch")
            self.assertEqual(ap.runtime_signals_problem(forged_run(*rows[:2], forged_row("runtime-feedback", "STOPPED", "STOPPED", "f")), Listed()), "ROWS", "another terminal")
            self.assertEqual(ap.runtime_signals_problem(forged_run(rows[0], dict(rows[1], terminal="DEFER", exit=4), rows[2]), Listed()), "ROWS", "a runtime row that is terminal")
        for stage, key, value, want in (("runtime-prepare", "code", "OTHER", "EVIDENCE"), ("runtime", "exit", 3, "EVIDENCE"), ("runtime-feedback", "report_sha256", "e" * 64, "EVIDENCE"),
                                        ("runtime-feedback", "classification", {"kind": "PASS", "reason": "EXIT_0"}, "EVIDENCE"), ("runtime", "terminal", "STOPPED", "ROWS")):
            with self.subTest(stage=stage, key=key), mock.patch.object(ap, "internal_outcome", derived):  # the evidence derives the original rows: a row that says otherwise is invented
                changed = [dict(row, **{key: value}) if row["stage"] == stage else row for row in rows]
                self.assertEqual(ap.runtime_signals_problem(forged_run(*changed), Listed()), want)
        with mock.patch.object(ap, "internal_outcome", side_effect=ap.Stop("AUTOPILOT_EVIDENCE_INVALID")):
            self.assertEqual(ap.runtime_signals_problem(forged_run(*rows), Listed()), "EVIDENCE", "evidence that does not read back")


class RuntimeProjectionTests(unittest.TestCase):
    """runtime_projection: the runtime a run v3 records, row by row of the journal; a run v1 or v2 says NOT_RUN and nothing else (F-0b-2 included: a Table P refusal)."""
    PRE = forged_row("preflight", None, "PREFLIGHT_COMPLETE", "stages/00001-preflight/preflight.json")
    PREPARED = forged_row("runtime-prepare", None, "RUNTIME_PREPARED", "stages/00003-runtime-prepare/runtime-prepared.json")
    REASON, OUTCOME = "stages/00004-runtime/runtime-reason.json", "stages/00004-runtime/runtime-outcome.json"
    LAUNCHED = forged_row("runtime", None, "LAUNCH_RECORDED", OUTCOME)
    DOCS = {OUTCOME + "#RETAINED": outcome_doc("RETAINED"), OUTCOME + "#REMOVED": outcome_doc("REMOVED_AFTER_VERIFIED_RESTORE", row="F9", code="TRIAL_CODE_SIGNALS_ONLY")}

    def project(self, *rows, doc=None, final=None, active=None, schema=None, derived=True):
        files = {self.OUTCOME: ap.canonical(self.DOCS[self.OUTCOME + "#" + doc])} if doc else {}
        run = forged_run(*rows, schema=schema, active=active)
        for row in run["outcomes"]:
            if row["stage"] == "runtime":
                row["sequence"] = 4  # the runtime row of a real run is the fourth (the constants REASON and OUTCOME say stages/00004-runtime); its own reason document is the proof
        with mock.patch.object(ap, "runtime_signals_problem", return_value=None if derived else "EVIDENCE"):
            got = ap.runtime_projection(run, Listed(files), final)
        if "runtime_reason" in got:
            self.assertIn(got["runtime"], ap.RUNTIME_REASONS[got["runtime_reason"]], got)
        return got

    def launch(self, terminal, code, evidence=None):
        return forged_row("runtime", terminal, code, evidence)

    def feedback(self, terminal, code):
        return forged_row("runtime-feedback", terminal, code, "stages/00005-runtime-feedback/feedback.json")

    def test_the_closed_enumerations(self):
        self.assertEqual(ap.RUNTIME_STATES, ("NOT_RUN", "DEFERRED", "CODE_SIGNALS_ONLY", "STOPPED", "RESTORE_PENDING", "RESTORE_FAILED"))
        self.assertTrue(all(re.fullmatch(r"[A-Z][A-Z_]{0,63}", reason) and set(states) <= set(ap.RUNTIME_STATES) for reason, states in ap.RUNTIME_REASONS.items()))
        self.assertEqual({state for states in ap.RUNTIME_REASONS.values() for state in states}, set(ap.RUNTIME_STATES), "every state has a reason")
        self.assertEqual(set(ap.RUNTIME_DEFER_REASONS), set(ap.RUNTIME_DEFER_CODES), "one reason per DEFER code of the runtime stages")
        self.assertEqual(set(ap.RUNTIME_DEFER_REASONS.values()), {"OWNER_ACTIVE", "STEAM_NOT_RUNNING", "SESSION_LOCKED", "JOB_BUSY", "OWNER_INTERFERED"})

    def test_a_run_that_never_asked_for_a_launch_says_not_run_and_nothing_more(self):
        for schema in (ap.RUN_SCHEMA, "modops.autopilot-run.v2"):
            self.assertEqual(self.project(self.PRE, schema=schema), {"runtime": "NOT_RUN"})

    def test_before_the_runtime_stages(self):
        refusal = forged_row("preflight", "HARD_STOP", "RUNTIME_INSTANCE_NOT_CLEAN", "stages/00001-preflight/runtime-refusal.json")
        self.assertEqual(self.project(self.PRE), {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"})
        self.assertEqual(self.project(refusal), {"runtime": "NOT_RUN", "runtime_reason": "TABLE_P_REFUSED"}, "F-0b-2: the refusal document is the preflight row's evidence")
        self.assertEqual(self.project(dict(refusal, evidence="stages/00001-preflight/other.json")), {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"})
        for code, reason in ap.RUNTIME_DEFER_REASONS.items():
            self.assertEqual(self.project(self.PRE, forged_row("runtime-prepare", "DEFER", code)), {"runtime": "DEFERRED", "runtime_reason": reason}, code)
        self.assertEqual(self.project(self.PRE, forged_row("runtime-prepare", "HARD_STOP", "AUTOPILOT_TARGET_CHANGED")), {"runtime": "NOT_RUN", "runtime_reason": "PREPARE_REFUSED"})
        self.assertEqual(self.project(self.PRE, forged_row("runtime-prepare", "STOPPED", "STOPPED")), {"runtime": "NOT_RUN", "runtime_reason": "PREPARE_REFUSED"})
        self.assertEqual(self.project(self.PRE, self.PREPARED), {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"}, "prepared, never dispatched")

    def test_a_refusal_before_the_marker_launched_nothing(self):
        refused, unknown = {"runtime": "NOT_RUN", "runtime_reason": "REFUSED_BEFORE_LAUNCH"}, {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"}
        for code, reason in ap.RUNTIME_DEFER_REASONS.items():  # proof 1: a defer code of the runtime stage is raised before the marker only, with its reason document or without it
            for evidence in (self.REASON, None):
                self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch("DEFER", code, evidence)), {"runtime": "DEFERRED", "runtime_reason": reason}, code)
        # proof 2: the row's own reason document (reason() writes it before the marker only), whatever the failure code, a rewrite to a safety fact included
        for code in ("RUNTIME_NATIVE_REFUSED", "AUTOPILOT_TARGET_CHANGED", "AUTOPILOT_SAFETY_FACT"):
            self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch("HARD_STOP", code, self.REASON)), refused, code)
        # proof 3: a terminal that is not a failure and that guard mode never raises (DG2, a missing tool, a guard's owner DEFER)
        for terminal, code in (("AUTONOMY_DISABLED", "AUTONOMY_DISABLED"), ("TOOL_MISSING", "TOOL_MISSING"), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE")):
            self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch(terminal, code)), refused, code)
        # STOPPED and CAP_REACHED are true whether or not the marker was written (the reserved writer's budget can end a finished launch): they say so and nothing about a launch
        for terminal in ("STOPPED", "CAP_REACHED"):
            self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch(terminal, terminal)), {"runtime": "STOPPED", "runtime_reason": terminal}, terminal)
        # a failure without a proof: it may have left the marker without its outcome document, so the state is unknown (fail closed), whatever the code
        other = "stages/00004-runtime-prepare/runtime-reason.json"  # a reason document, but not the runtime row's own
        for terminal, code, evidence in (("HARD_STOP", "AUTOPILOT_RUN_CHANGED", None), ("HARD_STOP", "RUNTIME_MARKER_INVALID", None), ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", None),
                                         ("HARD_STOP", "AUTOPILOT_SAFETY_FACT", None), ("HARD_STOP", "AUTOPILOT_EVIDENCE_INVALID", None), ("HARD_STOP", "AUTOPILOT_STAGE_EXCEPTION", None),
                                         ("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED", None), ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", None), ("HARD_STOP", "FORMAL_SAVE_CHANGED", None),
                                         ("FAIL", "SOMETHING_UNLISTED", None), ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", other),
                                         ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", "stages/00005-runtime/runtime-reason.json"), ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", "stages/00004-runtime/other.json")):
            self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch(terminal, code, evidence)), unknown,
                             f"{terminal} {code} {evidence}: an integrity failure or a failure without a proof may have left the marker: unknown, never 'not run'")

    def test_a_blocker_keeps_the_marker_and_a_failed_restore_says_so(self):
        crash = self.launch("HARD_STOP", "RUNTIME_CRASH", self.OUTCOME)
        self.assertEqual(self.project(self.PRE, self.PREPARED, crash, doc="RETAINED"), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_RETAINED"}, "ASTRA-5")
        failed = self.launch("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", self.OUTCOME)
        self.assertEqual(self.project(self.PRE, self.PREPARED, failed, doc="RETAINED"), {"runtime": "RESTORE_FAILED", "runtime_reason": "RESTORE_FAILED"})
        r6 = self.launch("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", self.OUTCOME)
        self.assertEqual(self.project(self.PRE, self.PREPARED, r6, doc="REMOVED"), {"runtime": "RESTORE_FAILED", "runtime_reason": "RESTORE_NOT_VERIFIED"}, "R6: the marker is gone but the restore does not hold")
        for terminal, code in (("DEFER", "RUNTIME_OWNER_ACTIVE"), ("DEFER", "STEAM_NOT_RUNNING"), ("DEFER", "RUNTIME_SESSION_LOCKED")):
            self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch(terminal, code, self.OUTCOME), doc="REMOVED"),
                             {"runtime": "DEFERRED", "runtime_reason": ap.RUNTIME_DEFER_REASONS[code]}, "a clean not-started refusal, restored")
        self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch("STOPPED", "STOPPED", self.OUTCOME), doc="REMOVED"), {"runtime": "STOPPED", "runtime_reason": "STOPPED"})
        self.assertEqual(self.project(self.PRE, self.PREPARED, self.launch("CAP_REACHED", "CAP_REACHED", self.OUTCOME), doc="REMOVED"), {"runtime": "STOPPED", "runtime_reason": "CAP_REACHED"})
        # an outcome document that is missing, listed otherwise or malformed leaves the marker unknown
        self.assertEqual(self.project(self.PRE, self.PREPARED, crash), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"})
        with mock.patch.object(ap, "runtime_outcome_problem", return_value="OUTCOME_SHAPE"):
            self.assertEqual(self.project(self.PRE, self.PREPARED, crash, doc="RETAINED"), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"})

    def test_a_clean_launch_and_what_the_feedback_row_made_of_it(self):
        rows = (self.PRE, self.PREPARED, self.LAUNCHED)
        self.assertEqual(self.project(*rows, self.feedback("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")), {"runtime": "CODE_SIGNALS_ONLY", "runtime_reason": "CODE_SIGNALS_ONLY"})
        self.assertEqual(self.project(*rows, self.feedback("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"), derived=False), {"runtime": "STOPPED", "runtime_reason": "OBSERVATION_REFUSED"},
                         "C-1: a trial terminal its rows do not derive is never reported as a clean launch")
        self.assertEqual(self.project(*rows, self.feedback("DEFER", "RUNTIME_OWNER_INTERFERED")), {"runtime": "DEFERRED", "runtime_reason": "OWNER_INTERFERED"})
        self.assertEqual(self.project(*rows, self.feedback("STOPPED", "STOPPED")), {"runtime": "STOPPED", "runtime_reason": "STOPPED_AFTER_LAUNCH"})
        self.assertEqual(self.project(*rows, self.feedback("CAP_REACHED", "CAP_REACHED")), {"runtime": "STOPPED", "runtime_reason": "CAP_REACHED_AFTER_LAUNCH"})
        self.assertEqual(self.project(*rows, self.feedback("HARD_STOP", "RUNTIME_EVIDENCE_INVALID")), {"runtime": "STOPPED", "runtime_reason": "OBSERVATION_REFUSED"})
        self.assertEqual(self.project(*rows), {"runtime": "STOPPED", "runtime_reason": "OBSERVATION_REFUSED"}, "a launch with no feedback row")

    def test_an_active_runtime_intent_is_a_launch_in_progress(self):
        self.assertEqual(self.project(self.PRE, self.PREPARED, active={"stage": "runtime"}), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"})
        self.assertEqual(self.project(self.PRE, self.PREPARED, self.LAUNCHED, active={"stage": "runtime-feedback"}), {"runtime": "STOPPED", "runtime_reason": "OBSERVATION_REFUSED"})
        self.assertEqual(self.project(self.PRE, active={"stage": "runtime-prepare"}), {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"})

    def test_the_refusal_result_of_a_launch_run_carries_the_runtime_of_its_journal(self):
        """refused_runtime: the runtime fields of the REFUSED result (a closure that failed, a refusal before any journal)."""
        stop = ap.Stop("AUTOPILOT_RELEASE_FAILED")
        self.assertEqual(ap.refused_runtime(types.SimpleNamespace(j=None), stop), {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"})
        launched = forged_run(self.PRE, self.PREPARED, self.LAUNCHED, self.feedback("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"))
        with mock.patch.object(ap, "runtime_signals_problem", return_value=None):
            self.assertEqual(ap.refused_runtime(types.SimpleNamespace(j=types.SimpleNamespace(state=launched, artifacts=Listed())), stop),
                             {"runtime": "CODE_SIGNALS_ONLY", "runtime_reason": "CLOSURE_FAILED"}, "the recorded launch, beside the refusal")
        # a journal that cannot be read says what is certain: nothing was reached, or the marker's state is unknown
        with mock.patch.object(ap, "runtime_projection", side_effect=ap.Stop("AUTOPILOT_FILE_CHANGED")):
            self.assertEqual(ap.refused_runtime(types.SimpleNamespace(j=types.SimpleNamespace(state=launched, artifacts=Listed())), stop),
                             {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"})
            self.assertEqual(ap.refused_runtime(types.SimpleNamespace(j=types.SimpleNamespace(state=forged_run(self.PRE), artifacts=Listed())), stop),
                             {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"})
            interrupted = forged_run(self.PRE, self.PREPARED, active={"stage": "runtime"})
            self.assertEqual(ap.refused_runtime(types.SimpleNamespace(j=types.SimpleNamespace(state=interrupted, artifacts=Listed())), stop),
                             {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"})

    def test_a_result_the_closure_made_is_beside_the_recorded_state(self):
        clean = (self.PRE, self.PREPARED, self.LAUNCHED, self.feedback("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"))
        def final(terminal, code):
            return {"terminal": terminal, "code": code}
        self.assertEqual(self.project(*clean, final=final("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")), {"runtime": "CODE_SIGNALS_ONLY", "runtime_reason": "CODE_SIGNALS_ONLY"})
        for terminal, want in (("STOPPED", "STOPPED_AFTER_LAUNCH"), ("CAP_REACHED", "CAP_REACHED_AFTER_LAUNCH")):
            self.assertEqual(self.project(*clean, final=final(terminal, terminal)), {"runtime": "STOPPED", "runtime_reason": want}, "C-5")
        self.assertEqual(self.project(*clean, final=final("HARD_STOP", "AUTOPILOT_TARGET_CHANGED")), {"runtime": "RESTORE_FAILED", "runtime_reason": "RESTORE_NOT_VERIFIED"}, "ASTRA-11")
        self.assertEqual(self.project(*clean, final=final("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED")), {"runtime": "CODE_SIGNALS_ONLY", "runtime_reason": "CLOSURE_UNOBSERVED"}, "C-4")
        self.assertEqual(self.project(*clean, final=final("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED")), {"runtime": "CODE_SIGNALS_ONLY", "runtime_reason": "CLOSURE_FAILED"})
        # a clean deferral that was restored is a launch the closure could not look at
        restored = (self.PRE, self.PREPARED, self.launch("DEFER", "RUNTIME_OWNER_ACTIVE", self.OUTCOME))
        self.assertEqual(self.project(*restored, doc="REMOVED", final=final("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED")), {"runtime": "DEFERRED", "runtime_reason": "CLOSURE_UNOBSERVED"})
        self.assertEqual(self.project(*restored, doc="REMOVED", final=final("STOPPED", "STOPPED")), {"runtime": "STOPPED", "runtime_reason": "STOPPED"}, "nothing was launched there")
        # a refusal before the marker restored nothing: a closure failure does not say it did
        before = (self.PRE, self.PREPARED, self.launch("DEFER", "RUNTIME_OWNER_ACTIVE", self.REASON))
        self.assertEqual(self.project(*before, final=final("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED")), {"runtime": "DEFERRED", "runtime_reason": "OWNER_ACTIVE"})
        # a recorded blocker stays what it is
        crash = (self.PRE, self.PREPARED, self.launch("HARD_STOP", "RUNTIME_CRASH", self.OUTCOME))
        self.assertEqual(self.project(*crash, doc="RETAINED", final=final("HARD_STOP", "RUNTIME_CRASH")), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_RETAINED"})
        self.assertEqual(self.project(*crash, doc="RETAINED", final=final("HARD_STOP", "AUTOPILOT_SAFETY_FACT")), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_RETAINED"})

    def test_the_reason_documents_of_the_three_stages_are_three_keys_and_each_is_validated(self):
        """Repair 1 (L2F3): the runtime-reason.json of runtime-prepare (DG3 to DG9), runtime and runtime-feedback (R5b) are listed under their own keys of runtime_evidence."""
        keys = {"stages/00003-runtime-prepare/runtime-reason.json": "prepare_reason", "stages/00004-runtime/runtime-reason.json": "reason",
                "stages/00005-runtime-feedback/runtime-reason.json": "feedback_reason"}
        good = ap.canonical({"schema": ap.REASON_SCHEMA, "row": "DG3", "code": "RUNTIME_OWNER_ACTIVE", "reasons": ["OWNER_ACTIVE"], "codes": [], "paths": []})
        bad = ap.canonical({"schema": ap.REASON_SCHEMA, "row": "DG3"})
        for rel, key in keys.items():
            with self.subTest(key):
                self.assertEqual(ap.RUNTIME_EVIDENCE_NAMES[ap.RUNTIME_EVIDENCE_RE.fullmatch(rel)[1]], key)
                reference = ap.TerminalReport.runtime_reference(Listed({rel: good}), rel, {"sha256": ap.digest(good), "bytes": len(good)})
                self.assertEqual((reference["path"], reference["sha256"], reference["bytes"], reference["document"]["row"]), (rel, ap.digest(good), len(good), "DG3"))
                with self.assertRaises(ap.Stop) as caught:  # a document that fails its validator refuses the report
                    ap.TerminalReport.runtime_reference(Listed({rel: bad}), rel, {"sha256": ap.digest(bad), "bytes": len(bad)})
                self.assertEqual(caught.exception.code, "AUTOPILOT_EVIDENCE_INVALID")
        self.assertEqual(sorted(ap.RUNTIME_EVIDENCE_NAMES.values()), sorted(["refusal", "reason", "prepare_reason", "feedback_reason", "manifest", "native_outcome", "native_close", "restore_record",
                                                                              "runtime_outcome", "table_f", "feedback"]))
        for rel in ("stages/00003-runtime-prepare/runtime-outcome.json", "stages/00004-runtime-feedback/other.json", "stages/00004-runtime/runtime-prepare/runtime-reason.json",
                    "stages/00004-runtime-other/runtime-reason.json", "stages/4-runtime/runtime-reason.json"):
            self.assertIsNone(ap.RUNTIME_EVIDENCE_RE.fullmatch(rel), rel)

    def test_what_the_closure_makes_of_a_recorded_stop_and_of_a_pending_marker(self):
        """Repair 1: a restored STOPPED or CAP_REACHED launch keeps its state beside a closure failure (OQ7: the unobserved boundary), and C-3's code is a retained marker."""
        def final(terminal, code):
            return {"terminal": terminal, "code": code}
        for terminal, reason in (("STOPPED", "STOPPED"), ("CAP_REACHED", "CAP_REACHED")):
            restored = (self.PRE, self.PREPARED, self.launch(terminal, terminal, self.OUTCOME))
            self.assertEqual(self.project(*restored, doc="REMOVED"), {"runtime": "STOPPED", "runtime_reason": reason})
            self.assertEqual(self.project(*restored, doc="REMOVED", final=final("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED")), {"runtime": "STOPPED", "runtime_reason": "CLOSURE_UNOBSERVED"})
            self.assertEqual(self.project(*restored, doc="REMOVED", final=final("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED")), {"runtime": "STOPPED", "runtime_reason": "CLOSURE_FAILED"})
            self.assertEqual(self.project(*restored, doc="REMOVED", final=final("HARD_STOP", "AUTOPILOT_TARGET_CHANGED")), {"runtime": "RESTORE_FAILED", "runtime_reason": "RESTORE_NOT_VERIFIED"})
        clean = (self.PRE, self.PREPARED, self.LAUNCHED)
        for terminal in ("STOPPED", "CAP_REACHED"):
            self.assertEqual(self.project(*clean, self.feedback(terminal, terminal), final=final("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED")),
                             {"runtime": "STOPPED", "runtime_reason": "CLOSURE_UNOBSERVED"}, "a stopped observation of a launch that was restored")
        self.assertEqual(self.project(*clean, self.feedback("HARD_STOP", "RUNTIME_EVIDENCE_INVALID"), final=final("HARD_STOP", "AUTOPILOT_SAFETY_FACT")),
                         {"runtime": "STOPPED", "runtime_reason": "OBSERVATION_REFUSED"}, "a refused observation keeps its own reason")
        self.assertEqual(self.project(*clean, self.feedback("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"), final=final("HARD_STOP", "AUTOPILOT_LAUNCH_RESTORE_PENDING")),
                         {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_RETAINED"}, "C-3: the marker exists beside a recorded clean launch")
        before = (self.PRE, self.PREPARED, self.launch("DEFER", "RUNTIME_OWNER_ACTIVE", self.REASON))
        self.assertEqual(self.project(*before, final=final("HARD_STOP", "AUTOPILOT_LAUNCH_RESTORE_PENDING")), {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_RETAINED"})

    def test_every_result_the_closure_can_make_over_every_recorded_row_is_a_summary_the_writer_accepts(self):
        """Repair 1 (D1): a triple of terminal, runtime and runtime_reason that the projection can produce and summary_document refuses would lose the summary of a finished run.
        Every recorded last row of the runtime stages x every sequence of up to two things the closure can observe (as the closure's own observations, and with the first one as
        the driver's error where that is the Stop of the recorded row itself) is projected and written as the FINAL and the REFUSED summary of a run that asked for a launch."""
        limit = {"bound": "stage_wall_seconds", "limit": 7200}
        observations = {"a STOP": ap.Stop("STOPPED", "STOPPED", 3), "the deadline": ap.Stop("CAP_REACHED", "CAP_REACHED", 3, details=limit),
                        "an owner DEFER": ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4), "a changed target": ap.Stop("AUTOPILOT_TARGET_CHANGED"),
                        "a formal-save fact": ap.Stop("FORMAL_SAVE_CHANGED"), "a pending marker": ap.Stop("AUTOPILOT_LAUNCH_RESTORE_PENDING"),
                        "an invalid closure": ap.Stop("AUTOPILOT_CLOSE_INVALID"), "an exception": RuntimeError("closure"), "a refusal of the bindings": ap.Stop("AUTOPILOT_INPUTS_CHANGED")}
        head, row = (self.PRE, self.PREPARED), self.launch
        safety = forged_row("runtime", "HARD_STOP", "AUTOPILOT_SAFETY_FACT", classification={"kind": "HARD_STOP", "reason": "FACT:protection_failed"})
        scenarios = {  # name -> (rows, the outcome document of the runtime row, if it has one)
            "a Table P refusal": ((forged_row("preflight", "HARD_STOP", "RUNTIME_INSTANCE_NOT_CLEAN", "stages/00001-preflight/runtime-refusal.json"),), None),
            "a prepare refusal": ((self.PRE, forged_row("runtime-prepare", "DEFER", "RUNTIME_OWNER_ACTIVE")), None),
            "a prepare failure": ((self.PRE, forged_row("runtime-prepare", "HARD_STOP", "AUTOPILOT_TARGET_CHANGED")), None),
            "a clean launch": ((*head, self.LAUNCHED, self.feedback("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")), "REMOVED"),
            "a deferred observation": ((*head, self.LAUNCHED, self.feedback("DEFER", "RUNTIME_OWNER_INTERFERED")), "REMOVED"),
            "a stopped observation": ((*head, self.LAUNCHED, self.feedback("STOPPED", "STOPPED")), "REMOVED"),
            "a capped observation": ((*head, self.LAUNCHED, forged_row("runtime-feedback", "CAP_REACHED", "CAP_REACHED", details=limit)), "REMOVED"),
            "a refused observation": ((*head, self.LAUNCHED, self.feedback("HARD_STOP", "RUNTIME_EVIDENCE_INVALID")), "REMOVED"),
            "a restored deferral": ((*head, row("DEFER", "RUNTIME_OWNER_ACTIVE", self.OUTCOME)), "REMOVED"),
            "a restored STOP": ((*head, row("STOPPED", "STOPPED", self.OUTCOME)), "REMOVED"),
            "a restored deadline": ((*head, forged_row("runtime", "CAP_REACHED", "CAP_REACHED", self.OUTCOME, details=limit)), "REMOVED"),
            "a restore that does not hold": ((*head, row("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", self.OUTCOME)), "REMOVED"),
            "a crash": ((*head, row("HARD_STOP", "RUNTIME_CRASH", self.OUTCOME)), "RETAINED"),
            "a failed rollback": ((*head, row("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", self.OUTCOME)), "RETAINED"),
            "a refusal with its reason document": ((*head, row("DEFER", "RUNTIME_JOB_BUSY", self.REASON)), None),
            "a failure with its reason document": ((*head, row("HARD_STOP", "RUNTIME_NATIVE_REFUSED", self.REASON)), None),
            "a deferral without a document": ((*head, row("DEFER", "RUNTIME_OWNER_ACTIVE")), None), "a guard deferral": ((*head, row("DEFER", "NO_OBSERVATION_OWNER_ACTIVE")), None),
            "a STOP without a document": ((*head, row("STOPPED", "STOPPED")), None),
            "a deadline without a document": ((*head, forged_row("runtime", "CAP_REACHED", "CAP_REACHED", details=limit)), None),
            "DG2": ((*head, row("AUTONOMY_DISABLED", "AUTONOMY_DISABLED")), None), "a missing tool": ((*head, row("TOOL_MISSING", "TOOL_MISSING")), None),
            "a safety fact without a document": ((*head, safety), None), "an invalid outcome without a document": ((*head, row("HARD_STOP", "AUTOPILOT_EVIDENCE_INVALID")), None),
            "a stage exception without a document": ((*head, row("HARD_STOP", "AUTOPILOT_STAGE_EXCEPTION")), None)}
        sequences = [()] + [(a,) for a in observations] + [(a, b) for a in observations for b in observations]
        refused, checked, seen, reached = [], 0, set(), {}
        for name, (rows, doc) in scenarios.items():
            run = forged_run(*rows)
            for stage_row in run["outcomes"]:
                if stage_row["stage"] == "runtime":
                    stage_row["sequence"] = 4
            store = Listed({self.OUTCOME: ap.canonical(self.DOCS[self.OUTCOME + "#" + doc])} if doc else {})
            recorded, launched = run["outcomes"][-1], ap.runtime_launched(run)
            for sequence in sequences:
                for driver_first in (False, True):
                    if driver_first and not (sequence and getattr(observations[sequence[0]], "code", None) == recorded["code"]):
                        continue  # the driver's error is the Stop its own last row records: any other pair is not a state a finished run can be in
                    result = ap.RunClosure.outcome(recorded, None, launched=launched)
                    for position, key in enumerate(sequence):
                        result = ap.RunClosure.outcome(result, observations[key], launched=launched, recorded=recorded, driver=driver_first and position == 0)
                    with mock.patch.object(ap, "runtime_signals_problem", return_value=None):
                        projected = ap.runtime_projection(run, store, result)
                    seen.add((result["terminal"], projected["runtime"], projected["runtime_reason"]))
                    reached[(name, sequence, driver_first)] = (result["terminal"], result["code"], projected["runtime"], projected["runtime_reason"])
                    for phase in ("FINAL", "REFUSED"):
                        built = {"phase": phase, "finalized": phase == "FINAL", "terminal": result["terminal"], "exit": result["exit"], "code": result["code"], "run_reusable": False,
                                 "details": result.get("details"), "formal_saves": {"status": "PASS"}, "formal_baseline_source": "checkout", **projected}
                        checked += 1
                        try:
                            ap.summary_document(built, observed=True)
                        except ap.Stop as stop:
                            refused.append((name, sequence, driver_first, phase, result["terminal"], result["code"], projected, stop.code))
        self.assertGreater(checked, 4000)
        for sequence in (("an owner DEFER", "a changed target"), ("a changed target", "an owner DEFER")):  # repair 2: a failed restore-aware check after (or before) an owner DEFER
            self.assertEqual(reached[("a clean launch", sequence, False)], ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", "RESTORE_FAILED", "RESTORE_NOT_VERIFIED"), sequence)
        self.assertEqual(refused[:5], [], f"{len(refused)} of {checked} summaries refused")
        for triple in (("STOPPED", "STOPPED", "STOPPED"), ("CAP_REACHED", "STOPPED", "CAP_REACHED"), ("HARD_STOP", "STOPPED", "CLOSURE_UNOBSERVED"), ("HARD_STOP", "STOPPED", "STOPPED"),
                       ("HARD_STOP", "RESTORE_PENDING", "MARKER_STATE_UNKNOWN"), ("HARD_STOP", "RESTORE_PENDING", "MARKER_RETAINED"), ("HARD_STOP", "RESTORE_FAILED", "RESTORE_NOT_VERIFIED"),
                       ("DEFER", "NOT_RUN", "REFUSED_BEFORE_LAUNCH"), ("TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY")):
            self.assertIn(triple, seen, "the enumeration reaches " + str(triple))

    def test_each_projection_has_its_own_guidance_and_every_other_has_none(self):
        """Repair 1 (L2F4, D1): the guidance of a projection that needs the owner's attention is fixed text, and says only what that projection knows."""
        self.assertEqual(ap.RESTORE_PENDING_GUIDANCE, "launch-restore-pending.json exists: do not clear the lock; run Restore the dedicated MO2 instance first.")
        self.assertEqual(ap.RESTORE_UNKNOWN_GUIDANCE, "launch-restore-pending.json may exist: if it does, do not clear the lock; run Restore the dedicated MO2 instance first.")
        self.assertEqual(ap.RESTORE_NOT_VERIFIED_GUIDANCE, "The pending-launch marker was removed but the restored instance did not verify: inspect the dedicated MO2 instance before another run.")
        self.assertEqual(ap.RESTORE_GUIDANCE, {("RESTORE_PENDING", "MARKER_RETAINED"): ap.RESTORE_PENDING_GUIDANCE, ("RESTORE_FAILED", "RESTORE_FAILED"): ap.RESTORE_PENDING_GUIDANCE,
                                               ("RESTORE_PENDING", "MARKER_STATE_UNKNOWN"): ap.RESTORE_UNKNOWN_GUIDANCE,
                                               ("RESTORE_FAILED", "RESTORE_NOT_VERIFIED"): ap.RESTORE_NOT_VERIFIED_GUIDANCE})
        pairs = {(state, reason) for reason, states in ap.RUNTIME_REASONS.items() for state in states}
        self.assertLessEqual(set(ap.RESTORE_GUIDANCE), pairs, "every guided pair is a pair of the closed tables")
        self.assertEqual({pair for pair in pairs if pair[0].startswith("RESTORE_")}, set(ap.RESTORE_GUIDANCE), "and the closed tables hold no other pair that keeps or loses a marker")
        self.assertEqual(len({ap.RESTORE_PENDING_GUIDANCE, ap.RESTORE_UNKNOWN_GUIDANCE, ap.RESTORE_NOT_VERIFIED_GUIDANCE}), 3)


class SummaryV4Tests(unittest.TestCase):
    """Summary v4 (single observed runs): the exact key set, the closed runtime enumerations and their invariants, goldens, and v2 and v3 that can only say NOT_RUN."""

    def test_the_exact_key_set_and_the_cross_checks(self):
        for name, result in V4_GOLDENS.items():
            with self.subTest(name):
                doc = ap.summary_document(result, observed=True)
                self.assertEqual(set(doc), V4_KEYS)
                self.assertEqual((doc["schema"], doc["honesty"]), ("modops.autopilot-summary.v4", ap.TerminalReport.HONESTY))
                self.assertEqual((doc["runtime"], doc["runtime_reason"]), (result["runtime"], result["runtime_reason"]))
        base = V4_GOLDENS["FINAL-SIGNALS"]
        bad = {"no reason": {k: v for k, v in base.items() if k != "runtime_reason"}, "an unknown reason": dict(base, runtime_reason="FINE"), "a reason of another state": dict(base, runtime="NOT_RUN"),
               "an unknown state": dict(base, runtime="PASS", runtime_reason="CODE_SIGNALS_ONLY"), "a reason that is not text": dict(base, runtime_reason=["CODE_SIGNALS_ONLY"]),
               "a trial terminal that is not code signals": dict(base, runtime="NOT_RUN", runtime_reason="NOT_REACHED"),
               "code signals beside another terminal": dict(V4_GOLDENS["FINAL-CRASH"], runtime="CODE_SIGNALS_ONLY", runtime_reason="CODE_SIGNALS_ONLY"),
               "a pending restore beside a clean terminal": dict(base, runtime="RESTORE_PENDING", runtime_reason="MARKER_RETAINED"),
               "a failed restore beside a deferral": dict(V4_GOLDENS["REFUSED-DEFER"], runtime="RESTORE_FAILED", runtime_reason="RESTORE_FAILED"),
               "a reason of another state beside a failure": dict(V4_GOLDENS["FINAL-CRASH"], runtime="RESTORE_PENDING", runtime_reason="CAP_REACHED"),
               "a code the summary does not list": dict(base, code="UNLISTED_CODE")}
        for name, result in bad.items():
            with self.subTest(name):
                with self.assertRaises(ap.Stop) as caught:
                    ap.summary_document(result, observed=True)
                self.assertEqual(caught.exception.code, "AUTOPILOT_SUMMARY_INVALID")
        for result in (base, V4_GOLDENS["REFUSED-DEFER"]):  # a launch run is never a series member, in a phase with counters or without
            with self.assertRaises(ap.Stop):
                ap.summary_document(result, observed=True, series=True)

    def test_v2_and_v3_can_only_say_not_run(self):
        plain = dict(V4_GOLDENS["REFUSED-DEFER"], runtime="NOT_RUN", runtime_reason=None, code="STAGE_DEFER")
        plain.pop("runtime_reason")
        self.assertEqual(ap.summary_document(plain)["schema"], "modops.autopilot-summary.v2")
        self.assertNotIn("runtime_reason", ap.summary_document(plain))
        for name, result in {"a runtime other than NOT_RUN": dict(plain, runtime="CODE_SIGNALS_ONLY"), "a runtime reason": dict(plain, runtime_reason="NOT_REACHED")}.items():
            for series in (False, True):
                with self.subTest(name, series=series), self.assertRaises(ap.Stop) as caught:
                    ap.summary_document(result, series=series)
                self.assertEqual(caught.exception.code, "AUTOPILOT_SUMMARY_INVALID")

    def test_the_existing_goldens_are_unchanged_and_the_v4_goldens_are_the_canonical_bytes(self):
        for name, digest in EXISTING_GOLDENS.items():
            self.assertEqual(hashlib.sha256((GOLDENS / name).read_bytes()).hexdigest(), digest, name + ": a golden is never regenerated")
        for name, result in V4_GOLDENS.items():
            with self.subTest(name):
                expected = ap.canonical(ap.summary_document(result, observed=True))
                self.assertEqual((GOLDENS / f"autopilot-summary-v4-{name}.json").read_bytes(), expected)
                self.assertLess(len(expected), 4096)

    def test_the_golden_at_the_limit_is_exactly_4096_bytes_and_the_writer_refuses_one_more(self):
        limit = (GOLDENS / "autopilot-summary-v4-LIMIT.json").read_bytes()
        canonical = ap.canonical(ap.summary_document(V4_GOLDENS["FINAL-SIGNALS"], observed=True))
        self.assertEqual(len(limit), 4096)
        self.assertEqual(limit, canonical.replace(b'"details":null', b'"details":' + b" " * (4096 - len(canonical)) + b"null"),
                         "the canonical document of FINAL-SIGNALS with its padding inside (spaces after one colon are insignificant JSON whitespace): one line, no trailing whitespace")
        self.assertEqual(json.loads(limit), json.loads(canonical))
        self.assertNotIn(b"\r", limit)
        self.assertNotIn(b"\n", limit)


class SummaryV4FileTests(ded.ObservedFixture):
    """The writer of the optional summary: v4 for a launch run, exactly 4096 bytes pass and one more is refused (AUTOPILOT_REPORT_LIMIT)."""

    def padded(self, size):
        base = ap.summary_document(V4_GOLDENS["FINAL-SIGNALS"], observed=True)
        pad = size - len(ap.canonical(dict(base, pad="")))
        return dict(base, pad="x" * pad)

    def test_the_bound_is_4096_bytes(self):
        p = self.inspect_preflight()
        for size, ok in ((4096, True), (4097, False)):
            with self.subTest(size=size):
                path = self.root / f"summary-{size}.json"
                publish = ap.summary_destination(p, path)
                self.assertEqual(len(ap.canonical(self.padded(size))), size)
                with mock.patch.object(ap, "summary_document", return_value=self.padded(size)):
                    if ok:
                        publish(V4_GOLDENS["FINAL-SIGNALS"])
                        self.assertEqual(path.stat().st_size, 4096)
                    else:
                        with self.assertRaises(ap.Stop) as caught:
                            publish(V4_GOLDENS["FINAL-SIGNALS"])
                        self.assertEqual(caught.exception.code, "AUTOPILOT_REPORT_LIMIT")
                        self.assertFalse(path.exists())
        # the writer of a launch run asks for v4, the writer of every other run does not
        path = self.root / "summary-v4.json"
        ap.summary_destination(p, path)(V4_GOLDENS["FINAL-SIGNALS"])
        self.assertEqual(json.loads(path.read_bytes())["schema"], "modops.autopilot-summary.v4")


class DisclosureTests(unittest.TestCase):
    """The strings of ASTRA-13 (second part) byte for byte, the sentence of NXM-1 2.6, and the wording census over them (LAUNCH-10)."""

    def test_the_strings_are_the_plans(self):
        self.assertEqual((ap.RUNTIME_DISCLOSURE, ap.RUNTIME_DISCLOSURE_SIGNALS, ap.RUNTIME_DISCLOSURE_NXM), (PLAN_DISCLOSURE, PLAN_SIGNALS, PLAN_NXM))
        self.assertEqual(ap.TerminalReport.HONESTY, "automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed", "HONESTY stays byte-identical")

    def test_the_signals_statement_and_the_nxm_sentence_are_appended_only_where_the_plan_says(self):
        self.assertEqual(ap.runtime_disclosure(False, False), PLAN_DISCLOSURE)
        self.assertEqual(ap.runtime_disclosure(False, True), PLAN_DISCLOSURE, "the nxm sentence rides on the signals statement alone")
        self.assertEqual(ap.runtime_disclosure(True, False), PLAN_DISCLOSURE + " " + PLAN_SIGNALS)
        self.assertEqual(ap.runtime_disclosure(True, True), PLAN_DISCLOSURE + " " + PLAN_SIGNALS + " " + PLAN_NXM)

    def test_the_wording_census(self):
        """The forbidden-term census of the launcher texts extends to the disclosure: no claim of success, currency or a pass; `verified` and `PASS` occur only as denials."""
        forbidden = ("up to date", "success", "已是最新", "passed", "succeeded", "healthy", "stable", "all clear", "works")
        for text in (ap.RUNTIME_DISCLOSURE, ap.RUNTIME_DISCLOSURE_SIGNALS, ap.RUNTIME_DISCLOSURE_NXM, ap.runtime_disclosure(True, True)):
            lowered = text.lower()
            for term in forbidden:
                self.assertNotIn(term, lowered, text)
        full = ap.runtime_disclosure(True, True)
        self.assertEqual(re.findall(r"\w+ \w+ verified", full), ["is not verified"])
        self.assertEqual(re.findall(r"\w+ PASS", full), ["never PASS"])
        self.assertIn("not FINAL_ACCEPT", full)

    def test_the_nxm_sentence_needs_a_validated_closed_box(self):
        from test_modops_nxm_box import good_box, good_entry, started_result  # the closed record of the S5a-2b/2c reader and its fixtures
        row = forged_row("runtime", None, "LAUNCH_RECORDED", "stages/00004-runtime/runtime-outcome.json")
        path = "stages/00004-runtime/launch/result.json"
        run = forged_run(forged_row("runtime-prepare", None, "RUNTIME_PREPARED", "p"), row)
        result = started_result(nxm_box=good_box())

        def closed(doc, run_=run, store=None):
            return ap.runtime_nxm_closed(run_, store if store is not None else Listed({path: ap.canonical(doc)}))
        none_entry = good_entry(action="none", reason="class_not_qt")
        self.assertTrue(closed(result))
        self.assertFalse(closed(started_result(nxm_box={"evaluations": 2, "entries": [], "action_count": 0})), "action_count 0")
        self.assertFalse(closed(started_result(nxm_box=good_box(none_entry))), "an entry nothing acted on")
        self.assertFalse(closed(started_result()), "no nxm_box at all")
        self.assertFalse(closed(dict(result, surprise=1)), "a result the automated reader refuses claims nothing")
        self.assertFalse(closed(started_result(nxm_box=good_box(good_entry(**{"class": "#32770"})))), "an acted entry the reader refuses")
        with self.assertRaises(ap.Stop) as unlisted:  # repair 1 (D4): an unlisted file is an integrity failure of the report build, not the reader's refusal
            closed(result, store=Listed())
        self.assertEqual(unlisted.exception.code, "AUTOPILOT_UNLISTED_FILE", "no listed result.json: the Stop of the store propagates, as everywhere else in the build")
        with self.assertRaises(ap.Stop) as broken:
            closed(result, store=Listed({path: b"{"}))
        self.assertEqual(broken.exception.code, "AUTOPILOT_EVIDENCE_INVALID", "an unparsable listed document is the Stop runtime_reference raises too")
        self.assertFalse(closed(result, store=Listed({path: b"[1]"})), "a document the reader refuses claims nothing")
        self.assertFalse(closed(result, run_=forged_run(forged_row("runtime-prepare", None, "RUNTIME_PREPARED", "p"))), "no runtime row")
        self.assertFalse(closed(result, run_=forged_run(dict(row, evidence=None))), "a runtime row without evidence")
        # repair 1 (L0F0): only an acted entry that ENDED `matched` is "closed once"; past its grace or still pending at cleanup is an unresolved box (NXM-1 2.3, modops.qa_nxm_unresolved)
        for reason in ("grace_expired", "cleanup_pending"):
            self.assertFalse(closed(started_result(nxm_box=good_box(good_entry(reason=reason)))), "an acted entry that ended " + reason)
        self.assertTrue(closed(started_result(nxm_box=good_box(good_entry(reason="matched")))), "an acted entry that ended matched")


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
