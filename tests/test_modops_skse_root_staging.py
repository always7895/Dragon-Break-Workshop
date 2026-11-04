"""AUTO-S5a B1: synthetic-only staging, recovery and global pending interlocks.

Only TEMP fixture roots are mutated; no real MO2, game root, save or registry.
"""
import copy
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import test_modops_cycle as cycle_fixtures
import test_modops_mo2_instance as instance_fixtures
q = instance_fixtures.q
from mo2fixture import modops
import skse_root_staging as s


class SkseRootStagingTests(unittest.TestCase):
    def setUp(self):
        self.fx = instance_fixtures.InstanceContracts("test_instance_is_new_and_toolkit_owned")
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        # The fixture lives under TEST_TMP/RUNNER_TEMP, which on the CI service account is not the process TEMP
        # (another drive); the synthetic-only rule is about TEMP, so the fixture's parent is this test's TEMP.
        temp = mock.patch.dict(os.environ, {"TEMP": str(self.fx.tmp.parent), "TMP": str(self.fx.tmp.parent)})
        temp.start()
        self.addCleanup(temp.stop)
        self.doc = self.fx.doc
        self.root = self.fx.tmp / "SyntheticStage"
        self.root.mkdir()
        (self.root / s.SYNTHETIC_MARKER).write_bytes(s.SYNTHETIC_MARKER_BYTES)
        self.ledger = self.fx.tmp / "GlobalPendingLedger"
        self.ledger.mkdir()
        (self.ledger / ".modops-s5a-ledger").write_bytes(b"modops.s5a.pending-ledger.v1\n")
        self.use_ledger(self.ledger)
        self.journal = self.fx.tmp / "StageJournal"
        self.journal.mkdir()
        self.guard = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}
        self.quiet = lambda: False
        self.formal = lambda: "UNCHANGED"
        self.clear_stop = lambda: False
        self.before_mutation = lambda kind, path: None
        self.selected_tool_id = "s5a-synthetic"
        self.source_root = self.fx.evidence / "toolchain" / self.selected_tool_id
        self.source_root.mkdir(parents=True)
        self.index = {}
        self.items = []
        self.add_skse_file("loader.dat", "SKSE/loader.dll", b"s5a-owned-one\n")
        self.fx.observers.selected = lambda: (self.fx.sealed, [])
        self.check_initial = self.tree()

    def use_ledger(self, path):
        """The only way to redirect the one fixed ledger: the staging module's test hook, on both loaded copies."""
        for module in (s, modops.skse_stage_module()):
            self.addCleanup(setattr, module, "_TEST_LEDGER_ROOT", module._TEST_LEDGER_ROOT)
            module._TEST_LEDGER_ROOT = path

    def payload(self, name, content):
        entry = self.fx.reference(name, content, raw=content if isinstance(content, bytes) else None)
        key = content["sha256"] if type(content) is dict and "schema" in content and "sha256" in content else entry["sha256"]
        self.index[key] = entry["path"]
        return key

    def add_skse_file(self, source, destination, data):
        source_path = self.source_root.joinpath(*source.split("/"))
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_bytes(data)
        release = "s5a-disposable"
        h = hashlib.sha256(data).hexdigest()
        runtime = self.doc["bindings"]["runtime_row_sha256"]
        evidence_sha = self.payload("proof-" + str(len(self.items)) + ".txt",
                                    b"synthetic S5 proof " + str(len(self.items)).encode())
        common = {"release": release, "source": source, "bytes": len(data),
                  "file_sha256": h, "runtime_row_sha256": runtime}
        receipts = {}
        for key, schema, result in (
            ("install_rights_receipt_sha256", "modops.s5a-install-rights.v1", "ALLOW_INSTALL_PERSONAL"),
            ("defender_scan_receipt_sha256", "modops.s5a-defender-scan.v1", "CLEAN"),
            ("native_allowlist_entry_sha256", "modops.s5a-native-admission.v1", "ADMITTED"),
        ):
            proof = q.seal({"schema": schema, **common, "result": result,
                            "evidence_sha256": evidence_sha})
            receipts[key] = self.payload("receipt-" + key + "-" + str(len(self.items)) + ".json", proof)
        admission = q.seal({"schema": "modops.s5a-file-admission.v1",
                            "source_root": str(self.source_root), "source": source,
                            "release": release, "bytes": len(data),
                            "file_sha256": h, "runtime_row_sha256": runtime, **receipts})
        admission_sha = self.payload("admission-" + str(len(self.items)) + ".json", admission)
        plan = {"source": source, "destination": destination, "bytes": len(data),
                "sha256": h, "runtime_row_sha256": runtime,
                "admission_receipt_sha256": admission_sha, **receipts}
        self.items.append(plan)
        self.doc["skse_files"] = list(self.items)
        self.fx.sealed["graph"]["tools"] = [
            {"tool_id": self.selected_tool_id,
             "supported_runtime": {"runtime_rows": [runtime]},
             "outputs": [{"file": r["source"], "bytes": r["bytes"], "sha256": r["sha256"]}
                         for r in self.items]}]
        return plan

    def tree(self):
        def snapshot(root):
            result = {}
            for directory, dirs, files in os.walk(root):
                for d in dirs:
                    result[str((Path(directory) / d).relative_to(root))] = "<dir>"
                for f in files:
                    file = Path(directory) / f
                    result[str(file.relative_to(root))] = hashlib.sha256(file.read_bytes()).hexdigest()
            return result
        return snapshot(self.root), snapshot(self.journal), snapshot(self.ledger)

    def stage(self, *, activity=None, mutation=None):
        return s.stage_exact_files(
            self.root, self.doc, self.fx.observers, self.index,
            journal_dir=self.journal, state_root=self.ledger, operation_id="OperationB1",
            guard_snapshot=self.guard, activity=activity or self.quiet,
            formal_save=self.formal, stop=self.clear_stop,
            before_mutation=mutation or self.before_mutation)

    def rollback(self, outcome, *, activity=None, recovery=False, receipt=None):
        callback = s.recover_interrupted_stage if recovery else s.rollback_exact_files
        args = dict(instance_doc=self.doc, state_root=self.ledger,
                    guard_snapshot=self.guard, activity=activity or self.quiet,
                    formal_save=self.formal, stop=self.clear_stop,
                    before_mutation=self.before_mutation,
                    formal_roots=lambda: s.formal_protected_roots(self.fx.observers))
        return callback(self.journal,
                        receipt if receipt is not None else outcome["entry_receipt"], **args)

    def assert_pending(self):
        self.assertNotEqual(s.pending_rollback_state(self.doc["game_root"],
                            self.ledger)["state"], "CLEAR")

    def test_skse_stage_requires_exact_runtime_hash_and_install_rights(self):
        for key, value in (
            ("runtime_row_sha256", "a" * 64),
            ("install_rights_receipt_sha256", "b" * 64),
            ("defender_scan_receipt_sha256", "c" * 64),
            ("native_allowlist_entry_sha256", "d" * 64),
            ("admission_receipt_sha256", "e" * 64),
            ("sha256", "f" * 64),
        ):
            with self.subTest(key=key):
                prior = self.doc["skse_files"][0][key]
                self.doc["skse_files"][0][key] = value
                try:
                    with self.assertRaises((s.SkseStageError, q.Mo2QualificationError)):
                        self.stage()
                    self.assertEqual(self.tree(), self.check_initial)
                finally:
                    self.doc["skse_files"][0][key] = prior

    def test_b1_failed_defender_and_native_admission_receipts_refuse(self):
        for proof_field in ("defender_scan_receipt_sha256",
                            "native_allowlist_entry_sha256",
                            "install_rights_receipt_sha256"):
            with self.subTest(proof_field=proof_field):
                plan = self.doc["skse_files"][0]
                prior = dict(plan)
                admission = q.load_json(self.index[plan["admission_receipt_sha256"]])
                old_proof = q.load_json(self.index[plan[proof_field]])
                bad = q.seal(dict(old_proof, result="UNKNOWN"))
                new_sha = self.payload("bad-proof-" + proof_field + ".json", bad)
                revised_admission = q.seal(dict(admission, **{proof_field: new_sha}))
                admission_sha = self.payload("bad-admission-" + proof_field + ".json",
                                             revised_admission)
                plan[proof_field] = new_sha
                plan["admission_receipt_sha256"] = admission_sha
                try:
                    before = self.tree()
                    with self.assertRaises(s.SkseStageError) as caught:
                        self.stage()
                    self.assertEqual(caught.exception.code, "STAGE_PROOF_REFUSED")
                    self.assertEqual(self.tree(), before)
                finally:
                    plan.clear()
                    plan.update(prior)

    def test_skse_stage_owns_only_allowlisted_receipt_files(self):
        self.add_skse_file("more.dat", "Another/other.dll", b"more bytes\n")
        for bad in ("", ".", "..", "NUL.dll", "CON.txt", "COM¹.exe",
                    "a/../b", "a/./b", "a//b", "a.", "a ", "a. ", "a.\t", "SHORT~1/x",
                    "x:stream", "../foreign"):
            with self.subTest(destination=repr(bad)):
                with self.assertRaises(q.Mo2QualificationError):
                    q.member(bad)
                prior = self.doc["skse_files"][0]["destination"]
                self.doc["skse_files"][0]["destination"] = bad
                try:
                    with self.assertRaises((s.SkseStageError, q.Mo2QualificationError)):
                        self.stage()
                    self.assertEqual(self.tree(), self.check_initial)
                finally:
                    self.doc["skse_files"][0]["destination"] = prior
        other = self.doc["skse_files"][1]
        old = other["destination"]
        other["destination"] = self.doc["skse_files"][0]["destination"].upper()
        with self.assertRaises((s.SkseStageError, q.Mo2QualificationError)):
            self.stage()
        other["destination"] = old
        self.assertEqual(self.tree(), self.check_initial)

    def test_skse_stage_snapshots_before_write_and_rolls_back_exactly(self):
        self.add_skse_file("more.dat", "Other/inner/other.dll", b"more bytes\n")
        initial_root = self.tree()[0]
        result = self.stage()
        self.assertEqual(result["journal"]["phase"], "STAGED")
        self.assertTrue((self.root / "SKSE/loader.dll").exists())
        self.assertTrue((self.root / "Other/inner/other.dll").exists())
        self.assert_pending()
        completed = self.rollback(result)
        self.assertEqual((completed["exit_code"], completed["status"]),
                         (0, "RECOVERED"))
        self.assertEqual(self.tree()[0], initial_root)
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"],
                                                  self.ledger)["state"], "CLEAR")

    def test_b1_foreign_child_blocks_rollback_without_deletion(self):
        result = self.stage()
        foreign = self.root / "SKSE" / "foreign.bin"
        foreign.write_bytes(b"unowned sidecar")
        before = self.tree()
        with self.assertRaises(s.SkseStageError) as caught:
            self.rollback(result)
        self.assertEqual(caught.exception.code, "STAGE_ROOT_DELTA")
        self.assertEqual(self.tree(), before)
        with self.assertRaises(s.SkseStageError) as pending:
            s.pending_rollback_state(self.doc["game_root"], self.ledger)
        self.assertEqual((pending.exception.code, pending.exception.detail),
                         ("S5A_PENDING_ROLLBACK", "STAGE_ROOT_DELTA"))
        foreign.unlink()  # test fixture cleanup only, never a rollback fallback
        restored = self.rollback(result, recovery=True)
        self.assertEqual(restored["status"], "RECOVERED")
        self.assertEqual(self.tree()[0], self.check_initial[0])

    def test_skse_stage_refuses_unknown_existing_game_root_bytes(self):
        occupied = self.root / "SKSE/loader.dll"
        occupied.parent.mkdir()
        occupied.write_bytes(b"s5a-owned-one\n")  # identical bytes are still occupied
        snapshot = self.tree()
        # The pre-dispatch occupied-destination guard must fire before the
        # exclusive file opener is reached, not depend on O_EXCL as a fallback.
        with mock.patch.object(s, "_open_plain_file_new",
                               side_effect=AssertionError("occupied preflight bypassed")) as opener:
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
            opener.assert_not_called()
        self.assertEqual(caught.exception.code, "STAGE_DESTINATION_OCCUPIED")
        self.assertEqual(self.tree(), snapshot)
        occupied.unlink()
        occupied.parent.rmdir()
        # Even a fully snapshotted fixture is invalid if bytes change inside PROCEED.
        def moved_activity():
            (self.root / "stranger.bin").write_bytes(b"foreign")
            return False
        before = self.tree()
        with self.assertRaises(s.SkseStageError) as changed:
            self.stage(activity=moved_activity)
        self.assertEqual(changed.exception.code, "STAGE_ROOT_DELTA")
        self.assertFalse((self.root / "SKSE/loader.dll").exists())
        self.assertNotEqual(self.tree(), before)
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")

    def test_skse_stage_drift_invalidates_qualification(self):
        result = self.stage()
        fake = copy.deepcopy(result["entry_receipt"])
        fake["evidence_sha256"] = "a" * 64
        fake = q.seal(fake)
        before = self.tree()
        with self.assertRaises(s.SkseStageError) as caught:
            self.rollback(result, receipt=fake)
        self.assertEqual(caught.exception.code, "STAGE_WRONG_RECEIPT")
        self.assertEqual(self.tree(), before)
        # A changed staged file is not owned under its recorded digest.
        (self.root / "SKSE/loader.dll").write_bytes(b"foreign replacement")
        changed = self.tree()
        with self.assertRaises(s.SkseStageError) as caught:
            self.rollback(result)
        self.assertEqual(caught.exception.code, "STAGE_ROOT_DELTA")
        self.assertEqual(self.tree(), changed)

    def test_interrupted_skse_stage_recovers_only_from_snapshot(self):
        result = self.stage()
        last = result["journal"]
        staged = self.journal / f"{last['sequence']:06d}.json"
        staged.unlink()  # a valid interrupted FILE_CREATED prefix; file fully written
        observed = s._journal_latest(self.journal)
        self.assertEqual(observed["phase"], "FILE_CREATED")
        before = self.tree()
        with self.assertRaises(s.SkseStageError) as caught:
            self.rollback(result)
        self.assertEqual(caught.exception.code, "STAGE_RECOVERY_REQUIRES_EXPLICIT")
        self.assertEqual(self.tree(), before)
        recovered = self.rollback(result, recovery=True)
        self.assertEqual(recovered["status"], "RECOVERED")
        self.assertEqual(self.tree()[0], self.check_initial[0])
        # A missing intermediate event is not a proved prefix; retain bytes.
        other = self.stage_new_operation_after_restore()
        last = other["journal"]
        middle = self.journal / "000001.json"
        middle.unlink()
        blocked = self.tree()
        with self.assertRaises(s.SkseStageError):
            self.rollback(other, recovery=True)
        self.assertEqual(self.tree(), blocked)

    def stage_new_operation_after_restore(self):
        # The create-only journal is never reused; give this operation new
        # instance-owned evidence and a unique identity.
        self.journal = self.fx.tmp / "StageJournalNext"
        self.journal.mkdir()
        prior = self.stage
        def call():
            return s.stage_exact_files(
                self.root, self.doc, self.fx.observers, self.index,
                journal_dir=self.journal, state_root=self.ledger,
                operation_id="OperationB2", guard_snapshot=self.guard,
                activity=self.quiet, formal_save=self.formal,
                stop=self.clear_stop, before_mutation=self.before_mutation)
        return call()

    def test_b1_checked_game_runtime_mo2_and_usvfs_drift_refuse_before_write(self):
        original_root = self.tree()
        exe = self.fx.game / "SkyrimSE.exe"
        original_exe = exe.read_bytes()
        try:
            exe.write_bytes(b"changed game executable")
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
            self.assertEqual(caught.exception.code, "STAGE_GAME_EXECUTABLE_DRIFT")
        finally:
            exe.write_bytes(original_exe)
        self.assertEqual(self.tree(), original_root)

        usvfs = self.fx.target / "usvfs_x64.dll"
        original_usvfs = usvfs.read_bytes()
        pinned_program = self.doc["bindings"]["mo2_program_manifest_sha256"]
        try:
            usvfs.write_bytes(b"replaced USVFS image")
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
            self.assertEqual(caught.exception.code, "STAGE_MO2_PROGRAM_DRIFT")
            self.doc["bindings"]["mo2_program_manifest_sha256"] = (
                modops.dedicated_program_manifest(self.fx.target)["sha256"])
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
            self.assertEqual(caught.exception.code, "STAGE_USVFS_DRIFT")
        finally:
            usvfs.write_bytes(original_usvfs)
            self.doc["bindings"]["mo2_program_manifest_sha256"] = pinned_program
        self.assertEqual(self.tree(), original_root)
        original = self.fx.sealed["run_id"]
        try:
            self.fx.sealed["run_id"] = "OtherRun"
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
            self.assertEqual(caught.exception.code, "STAGE_S5_PLAN_DRIFT")
        finally:
            self.fx.sealed["run_id"] = original
        self.assertEqual(self.tree(), original_root)

    def test_root_builder_is_not_used_without_resolved_license(self):
        original = self.selected_tool_id
        self.selected_tool_id = "RootBuilder"
        self.fx.sealed["graph"]["tools"][0]["tool_id"] = "RootBuilder"
        # Changing the tool name alone must not authorize its use.
        before = self.tree()
        with self.assertRaises(s.SkseStageError) as caught:
            self.stage()
        self.assertEqual(caught.exception.code, "STAGE_S5_ADMISSION")
        self.assertEqual(self.tree(), before)
        self.selected_tool_id = original

    def test_owner_activity_defers_skse_staging_with_zero_writes_and_children(self):
        before = self.tree()
        for activity, reason in ((lambda: True, "OWNER_ACTIVE"),
                                 (lambda: 1 / 0, "ACTIVITY_UNKNOWN")):
            with self.subTest(reason=reason):
                with self.assertRaises(s.SkseStageError) as caught:
                    self.stage(activity=activity)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("DEFER", reason))
                self.assertEqual(self.tree(), before)

    def test_owner_activity_defers_skse_rollback_with_zero_writes_and_children(self):
        result = self.stage()
        before = self.tree()
        for activity, reason in ((lambda: True, "OWNER_ACTIVE"),
                                 (lambda: 1 / 0, "ACTIVITY_UNKNOWN")):
            with self.subTest(reason=reason):
                deferred = self.rollback(result, activity=activity)
                self.assertEqual((deferred["exit_code"], deferred["status"], deferred["reason"]),
                                 (4, "DEFER", reason))
                self.assertEqual(self.tree(), before)
                for action in ("startup", "staging", "acquisition", "launch"):
                    with self.assertRaises(s.SkseStageError) as caught:
                        s.require_no_pending_rollback(self.doc["game_root"],
                                                      self.ledger, action=action,
                                                      run_id=self.doc["run_id"],
                                                      trial_id=self.doc["trial_id"],
                                                      operation_id=result["intent"]["operation_id"],
                                                      entry_receipt_sha256=result["entry_receipt"]["sha256"])
                    self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(self.rollback(result, recovery=True)["status"], "RECOVERED")

    def test_unknown_mo2_path_or_vfs_result_blocks_acquisition(self):
        result = self.stage()
        pending = result["pending"]
        for action in ("startup", "staging", "acquisition", "launch"):
            with self.subTest(action=action), self.assertRaises(s.SkseStageError) as caught:
                s.require_no_pending_rollback(self.doc["game_root"],
                                              self.ledger, action=action)
            self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        state = s.pending_rollback_state(self.doc["game_root"], self.ledger,
                                         run_id=self.doc["run_id"],
                                         trial_id=self.doc["trial_id"],
                                         operation_id=result["intent"]["operation_id"],
                                         entry_receipt_sha256=result["entry_receipt"]["sha256"])
        self.assertEqual(state["state"], "STAGED_AWAITING_ROLLBACK")
        # A read-only check must not authorize an unclaimed launch.
        with self.assertRaises(s.SkseStageError):
            s.require_no_pending_rollback(
                self.doc["game_root"], self.ledger, action="launch",
                run_id=self.doc["run_id"], trial_id=self.doc["trial_id"],
                operation_id=result["intent"]["operation_id"],
                entry_receipt_sha256=result["entry_receipt"]["sha256"])
        # Exactly one original in-session trial launch is possible; the
        # durable claim pre-arms before any child, so repeat cannot pass.
        permitted = s.require_no_pending_rollback(self.doc["game_root"], self.ledger,
                                                   action="launch", run_id=self.doc["run_id"],
                                                   trial_id=self.doc["trial_id"],
                                                   operation_id=result["intent"]["operation_id"],
                                                   entry_receipt_sha256=result["entry_receipt"]["sha256"],
                                                   consume_launch=True)
        self.assertEqual(permitted["state"], "STAGED_AWAITING_ROLLBACK")
        with self.assertRaises(s.SkseStageError):
            s.require_no_pending_rollback(self.doc["game_root"], self.ledger,
                                          action="launch", run_id=self.doc["run_id"],
                                          trial_id=self.doc["trial_id"],
                                          operation_id=result["intent"]["operation_id"],
                                          entry_receipt_sha256=result["entry_receipt"]["sha256"])
        deferred = self.rollback(result, activity=lambda: True)
        self.assertEqual(deferred["status"], "DEFER")
        before = self.tree()
        for action in ("acquisition", "staging", "launch"):
            with self.subTest(action=action), self.assertRaises(s.SkseStageError):
                s.require_no_pending_rollback(self.doc["game_root"],
                                              self.ledger, action=action,
                                              run_id="NewRun", trial_id="NewTrial")
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.rollback(result, recovery=True)["status"], "RECOVERED")
        # A forged resolved companion cannot erase the global obligation.
        ledger_folder = self.ledger / s._game_key(self.doc["game_root"]) / pending["operation_id"]
        resolved = ledger_folder / "resolved.json"
        original = resolved.read_bytes()
        tampered = q.decode(original)
        tampered["pending_sha256"] = "f" * 64
        resolved.write_bytes(q.canonical(q.seal(tampered)))
        with self.assertRaises(s.SkseStageError):
            s.pending_rollback_state(self.doc["game_root"], self.ledger)
        resolved.write_bytes(original)
        companion = q.decode(original)
        companion["recovery_receipt_sha256"] = "e" * 64
        resolved.write_bytes(q.canonical(q.seal(companion)))
        with self.assertRaises(s.SkseStageError):
            s.pending_rollback_state(self.doc["game_root"], self.ledger)
        resolved.write_bytes(original)

    def test_b1_unbound_offline_acquisition_requires_empty_global_ledger(self):
        # An unqualified legacy startup or cache acquisition has no MO2
        # gamePath yet. It never gets a stage/launch exemption or bypasses any
        # historical ledger group, including a resolved operation.
        self.use_ledger(self.fx.tmp / "uninitialized-ledger")
        for action in ("startup", "acquisition"):
            clear = modops.skse_require_no_pending(None, action=action)
            self.assertEqual(clear["state"], "CLEAR")
        self.use_ledger(self.ledger)
        if True:
            for action in ("startup", "acquisition"):
                clear = modops.skse_require_no_pending(None, action=action)
                self.assertEqual(clear["state"], "CLEAR")
            result = self.stage()
            before = self.tree()
            for action in ("startup", "acquisition"):
                with self.subTest(action=action), self.assertRaises(modops.ModopsError) as caught:
                    modops.skse_require_no_pending(None, action=action)
                self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
            self.assertEqual(self.tree(), before)
            self.assertEqual(self.rollback(result)["status"], "RECOVERED")
            for action in ("startup", "acquisition"):
                with self.subTest(action=action), self.assertRaises(modops.ModopsError):
                    modops.skse_require_no_pending(None, action=action)
            with self.assertRaises(modops.ModopsError) as denied:
                modops.skse_require_no_pending(None, action="launch")
            self.assertEqual(denied.exception.code, "S5A_INTERLOCK_UNKNOWN")

    def test_game_wide_consumer_interlock_uses_original_ledger(self):
        # The modops/autopilot adapter reads the SAME toolkit-private ledger
        # after a new run or instance has been selected, not a trial-local path.
        if True:
            clean = modops.skse_require_no_pending(self.doc["game_root"], action="startup")
            self.assertEqual(clean["state"], "CLEAR")
            result = self.stage()
            before = self.tree()
            for action in ("startup", "acquisition", "staging", "launch"):
                with self.subTest(action=action):
                    with self.assertRaises(modops.ModopsError) as caught:
                        modops.skse_require_no_pending(
                            self.doc["game_root"], action=action,
                            run_id=self.doc["run_id"], trial_id=self.doc["trial_id"],
                            operation_id=result["intent"]["operation_id"],
                            entry_receipt_sha256=result["entry_receipt"]["sha256"])
                    self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
            self.assertEqual(self.tree(), before)
            self.assertEqual(self.rollback(result)["status"], "RECOVERED")
            self.assertEqual(modops.skse_require_no_pending(
                self.doc["game_root"], action="acquisition")["state"], "CLEAR")
            marker = self.ledger / ".modops-s5a-ledger"
            raw = marker.read_bytes()
            marker.write_bytes(b"corrupt")
            with self.assertRaises(modops.ModopsError) as caught:
                modops.skse_require_no_pending(self.doc["game_root"], action="launch")
            self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
            marker.write_bytes(raw)

    def test_receipt_bound_recover_cli_only_restores_synthetic_root(self):
        import contextlib
        import io
        import json

        result = self.stage()
        instance = self.fx.evidence / "cli-instance.json"
        context = self.fx.evidence / "cli-context.json"
        instance.write_bytes(q.canonical(self.doc))
        context.write_bytes(q.canonical(self.fx.context))
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.fx.tmp / "local"
        local.mkdir()
        args = ["recover", "--instance", str(instance), "--context", str(context),
                "--receipt", str(self.journal / "entry.json"),
                "--journal", str(self.journal), "--state-root", str(self.ledger)]
        with mock.patch.object(q, "Observers", return_value=self.fx.observers), \
                mock.patch.object(au, "status", return_value=self.guard), \
                mock.patch.object(au, "_local_appdata", return_value=local), \
                mock.patch.object(ap, "owner_processes", return_value=[]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = q.main(args)
            receipt = json.loads(output.getvalue())
            self.assertEqual((exit_code, receipt["status"], receipt["entry"]),
                             (0, "RECOVERED", "rollback"))
            self.assertEqual(receipt["entry_receipt_sha256"],
                             result["entry_receipt"]["sha256"])
            self.assertEqual(s.pending_rollback_state(self.doc["game_root"],
                                                      self.ledger)["state"], "CLEAR")
            self.assertEqual(self.tree()[0], self.check_initial[0])
            before = self.tree()
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = q.main(args)
            refused = json.loads(output.getvalue())
            self.assertEqual((exit_code, refused["status"]), (1, "HARD_STOP"))
            self.assertEqual(self.tree(), before)

    def test_snapshot_refuses_unbounded_or_linked_roots(self):
        with self.assertRaises(s.SkseStageError) as caught:
            s.snapshot_game_root(self.root, {"bytes": 1})
        self.assertEqual(caught.exception.code, "STAGE_WALKER_CAP")

    def test_snapshot_refuses_symlinks(self):
        try:
            os.symlink(self.root / s.SYNTHETIC_MARKER, self.root / "foreign-link")
        except OSError:
            self.skipTest("symlink creation is not permitted in this environment")
        try:
            with self.assertRaises(s.SkseStageError):
                s.snapshot_game_root(self.root)
        finally:
            (self.root / "foreign-link").unlink()

    def test_t4_snapshot_refuses_junctions(self):
        import _winapi
        aim = self.fx.tmp / "JunctionAim"
        aim.mkdir()
        link = self.root / "foreign-junction"
        _winapi.CreateJunction(str(aim), str(link))
        try:
            with self.assertRaises(s.SkseStageError) as caught:
                s.snapshot_game_root(self.root)
            self.assertEqual(caught.exception.code, "STAGE_PATH_UNSAFE")
        finally:
            os.rmdir(link)

    # ------------------------------------------------------------------ R2 repairs

    def stage_at(self, **over):
        args = dict(journal_dir=self.journal, state_root=self.ledger, operation_id="OperationB1",
                    guard_snapshot=self.guard, activity=self.quiet, formal_save=self.formal,
                    stop=self.clear_stop, before_mutation=self.before_mutation)
        root = over.pop("root", self.root)
        args.update(over)
        return s.stage_exact_files(root, self.doc, self.fx.observers, self.index, **args)

    def refuses_without_writes(self, code, *, watch=(), **over):
        before = self.tree()
        listing = [sorted(p.name for p in Path(w).iterdir()) for w in watch]
        with self.assertRaises(s.SkseStageError) as caught:
            self.stage_at(**over)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.tree(), before)
        self.assertEqual([sorted(p.name for p in Path(w).iterdir()) for w in watch], listing)

    def marked(self, folder):
        folder.mkdir()
        (folder / s.SYNTHETIC_MARKER).write_bytes(s.SYNTHETIC_MARKER_BYTES)
        return folder

    def test_t1_same_trial_launch_after_rollback_defer_is_refused(self):
        result = self.stage()
        ids = dict(run_id=self.doc["run_id"], trial_id=self.doc["trial_id"],
                   operation_id=result["intent"]["operation_id"],
                   entry_receipt_sha256=result["entry_receipt"]["sha256"])
        deferred = self.rollback(result, activity=lambda: True)
        self.assertEqual(deferred["status"], "DEFER")
        with self.assertRaises(s.SkseStageError) as caught:
            s.require_no_pending_rollback(self.doc["game_root"], self.ledger, action="launch",
                                          consume_launch=True, **ids)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger, **ids)["state"],
                         "ROLLBACK_DEFERRED")
        folder = self.ledger / s._game_key(self.doc["game_root"]) / ids["operation_id"]
        self.assertFalse((folder / "launch-claim.json").exists())

    def test_t2_stage_roots_outside_temp_or_temp_itself_or_unmarked_refuse_with_zero_writes(self):
        other = self.fx.tmp / "OtherTemp"
        other.mkdir()
        with mock.patch.dict(os.environ, {"TEMP": str(other)}):
            self.refuses_without_writes("STAGE_SYNTHETIC_ONLY")
        # TEMP itself is never a synthetic root, even with a journal that lies inside TEMP
        nested = self.root / "NestedJournal"
        nested.mkdir()
        try:
            with mock.patch.dict(os.environ, {"TEMP": str(self.root)}):
                self.refuses_without_writes("STAGE_SYNTHETIC_ONLY", journal_dir=nested)
        finally:
            nested.rmdir()
        marker = self.root / s.SYNTHETIC_MARKER
        raw = marker.read_bytes()
        try:
            marker.write_bytes(b"altered marker\n")
            self.refuses_without_writes("STAGE_SYNTHETIC_OWNERSHIP")
            marker.unlink()
            self.refuses_without_writes("FILE_UNREADABLE")
        finally:
            marker.write_bytes(raw)

    def test_t2_stage_root_overlapping_game_real_mo2_instance_or_saves_refuses(self):
        for name, parent in (("game", self.fx.game), ("real", self.fx.real),
                             ("instance", self.fx.target), ("saves", Path(self.doc["roots"]["saves"]))):
            with self.subTest(name=name):
                inside = self.marked(parent / ("SyntheticInside" + name))
                try:
                    self.refuses_without_writes("STAGE_PROTECTED_ROOT", root=inside, watch=(inside,))
                finally:
                    (inside / s.SYNTHETIC_MARKER).unlink()
                    inside.rmdir()

    def test_t2_journal_and_ledger_overlapping_protected_roots_or_outside_temp_refuse(self):
        for name, parent in (("game", self.fx.game), ("real", self.fx.real),
                             ("saves", Path(self.doc["roots"]["saves"]))):
            with self.subTest(journal=name):
                journal = parent / ("InsideJournal" + name)
                journal.mkdir()
                try:
                    self.refuses_without_writes("STAGE_EVIDENCE_PROTECTED", journal_dir=journal,
                                                watch=(journal,))
                finally:
                    journal.rmdir()
        for name, parent in (("game", self.fx.game), ("saves", Path(self.doc["roots"]["saves"]))):
            with self.subTest(ledger=name):
                home = parent / ("InsideLedger" + name)
                home.mkdir()
                (home / ".modops-s5a-ledger").write_bytes(b"modops.s5a.pending-ledger.v1\n")
                self.use_ledger(home)
                try:
                    self.refuses_without_writes("STAGE_EVIDENCE_PROTECTED", state_root=home,
                                                watch=(home,))
                finally:
                    self.use_ledger(self.ledger)
                    (home / ".modops-s5a-ledger").unlink()
                    home.rmdir()
        # the journal must lie strictly inside TEMP, as the target does
        inner = self.fx.tmp / "InnerTemp"
        inner.mkdir()
        root = self.marked(inner / "Root")
        with mock.patch.dict(os.environ, {"TEMP": str(inner)}):
            self.refuses_without_writes("STAGE_SYNTHETIC_ONLY", root=root, watch=(root,))
        (root / s.SYNTHETIC_MARKER).unlink()
        root.rmdir()

    def recover_cli(self, receipt, journal, state_root, doc=None):
        import contextlib
        import io
        import json

        instance = self.fx.evidence / ("cli-instance.json" if doc is None else "cli-instance-variant.json")
        context = self.fx.evidence / "cli-context.json"
        if doc is not None:
            instance.write_bytes(q.canonical(doc))
        if not (self.fx.evidence / "cli-instance.json").exists():
            (self.fx.evidence / "cli-instance.json").write_bytes(q.canonical(self.doc))
            context.write_bytes(q.canonical(self.fx.context))
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.fx.tmp / "local"
        local.mkdir(exist_ok=True)
        args = ["recover", "--instance", str(instance), "--context", str(context),
                "--receipt", str(receipt), "--journal", str(journal),
                "--state-root", str(state_root)]
        with mock.patch.object(q, "Observers", return_value=self.fx.observers), \
                mock.patch.object(au, "status", return_value=self.guard), \
                mock.patch.object(au, "_local_appdata", return_value=local), \
                mock.patch.object(ap, "owner_processes", return_value=[]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = q.main(args)
        return code, json.loads(output.getvalue())

    def test_t2_cli_recover_refuses_wrong_state_root_and_wrong_receipt_with_zero_writes(self):
        result = self.stage()
        before = self.tree()
        elsewhere = self.fx.tmp / "ElsewhereLedger"
        elsewhere.mkdir()
        (elsewhere / ".modops-s5a-ledger").write_bytes(b"modops.s5a.pending-ledger.v1\n")
        code, refused = self.recover_cli(self.journal / "entry.json", self.journal, elsewhere)
        self.assertEqual((code, refused["status"], refused["reason"]),
                         (1, "HARD_STOP", "RECOVERY_LEDGER_ROOT"))
        self.assertEqual(self.tree(), before)
        forged = copy.deepcopy(result["entry_receipt"])
        forged["evidence_sha256"] = "a" * 64
        forged_path = self.fx.evidence / "forged-entry.json"
        forged_path.write_bytes(q.canonical(q.seal(forged)))
        code, refused = self.recover_cli(forged_path, self.journal, self.ledger)
        self.assertEqual((code, refused["status"], refused["reason"]),
                         (1, "HARD_STOP", "STAGE_WRONG_RECEIPT"))
        self.assertEqual(self.tree(), before)
        code, done = self.recover_cli(self.journal / "entry.json", self.journal, self.ledger)
        self.assertEqual((code, done["status"]), (0, "RECOVERED"))

    def test_kk1_resolved_history_is_settled_from_ledger_evidence_alone(self):
        result = self.stage()
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")
        folder = self.ledger / s._game_key(self.doc["game_root"]) / result["intent"]["operation_id"]
        self.assertTrue({"snapshot.json", "restored-journal.json", "recovery.json",
                         "post-snapshot.json", "resolved.json"} <= {f.name for f in folder.iterdir()})
        # neither the TEMP journal nor the current target is read again
        shutil.rmtree(self.journal)
        (self.root / "later-owner-file.bin").write_bytes(b"changed after the restore")
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")
        for action in ("startup", "staging", "acquisition", "launch"):
            self.assertEqual(s.require_no_pending_rollback(
                self.doc["game_root"], self.ledger, action=action)["state"], "CLEAR")
        # a resolved row whose companion is missing or altered is never trusted
        post = folder / "post-snapshot.json"
        original = post.read_bytes()
        post.unlink()
        with self.assertRaises(s.SkseStageError) as caught:
            s.pending_rollback_state(self.doc["game_root"], self.ledger)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        post.write_bytes(original)
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")

    def test_kk2_one_fixed_ledger_location(self):
        other = self.fx.tmp / "OtherLedger"
        other.mkdir()
        (other / ".modops-s5a-ledger").write_bytes(b"modops.s5a.pending-ledger.v1\n")
        self.refuses_without_writes("STAGE_LEDGER_ROOT", state_root=other, watch=(other,))
        with self.assertRaises(s.SkseStageError) as caught:
            s.pending_rollback_state(self.doc["game_root"], other)
        self.assertEqual((caught.exception.code, caught.exception.detail),
                         ("S5A_PENDING_ROLLBACK", "STAGE_LEDGER_ROOT"))
        # production location: one fixed per-user path from the known-folder API, independent of __file__
        for module in (s, modops.skse_stage_module()):
            self.addCleanup(setattr, module, "_TEST_LEDGER_ROOT", module._TEST_LEDGER_ROOT)
            module._TEST_LEDGER_ROOT = None
        au = modops.toolkit_sibling("autonomy")
        synthetic_local = self.fx.tmp / "SyntheticLocalAppData"
        expected = synthetic_local / "Skyrim-ModOps" / "state" / "skse-stage-ledger"
        with mock.patch.object(au, "_local_appdata", return_value=synthetic_local):
            self.assertEqual(s.ledger_root(), expected)
            self.assertEqual(modops.skse_stage_ledger_root(), expected)
        for bad in (None, Path("relative") / "appdata"):
            with self.subTest(known_folder=bad), mock.patch.object(au, "_local_appdata", return_value=bad):
                with self.assertRaises(s.SkseStageError) as caught:
                    s.ledger_root()
                self.assertEqual(caught.exception.code, "S5A_INTERLOCK_UNKNOWN")
                with self.assertRaises(modops.ModopsError) as caught:
                    modops.skse_stage_ledger_root()
                self.assertEqual(caught.exception.code, "S5A_INTERLOCK_UNKNOWN")

    def test_ll1_the_environment_never_moves_or_supplies_the_ledger(self):
        for module in (s, modops.skse_stage_module()):
            self.addCleanup(setattr, module, "_TEST_LEDGER_ROOT", module._TEST_LEDGER_ROOT)
            module._TEST_LEDGER_ROOT = None
        au = modops.toolkit_sibling("autonomy")
        known = self.fx.tmp / "KnownFolderLocalAppData"
        planted = self.fx.tmp / "PlantedEnvironmentLocalAppData"
        expected = known / "Skyrim-ModOps" / "state" / "skse-stage-ledger"
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(planted)}), \
                mock.patch.object(au, "_local_appdata", return_value=known):
            self.assertEqual(s.ledger_root(), expected)
            self.assertEqual(modops.skse_stage_ledger_root(), expected)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(planted)}), \
                mock.patch.object(au, "_local_appdata", return_value=None):
            with self.assertRaises(s.SkseStageError) as caught:
                s.ledger_root()
            self.assertEqual(caught.exception.code, "S5A_INTERLOCK_UNKNOWN")

    def test_kk3_ledger_group_is_keyed_by_game_root_identity_and_recorded(self):
        result = self.stage()
        game = self.doc["game_root"]
        spelled = game.swapcase()
        self.assertTrue(Path(spelled).samefile(game))
        self.assertEqual(s._game_key(game), s._game_key(spelled))
        self.assertEqual(s.pending_rollback_state(spelled, self.ledger)["state"] != "CLEAR", True)
        other = self.fx.tmp / "OtherGameRoot"
        other.mkdir()
        self.assertNotEqual(s._game_key(game), s._game_key(str(other)))
        self.assertEqual(s.pending_rollback_state(str(other), self.ledger)["state"], "CLEAR")
        folder = self.ledger / s._game_key(game) / result["intent"]["operation_id"]
        record = q.decode((folder / "game.json").read_bytes(), canonical_only=True)
        self.assertEqual(record["game_identity"], s._game_identity(game))
        self.assertEqual(record["operation_id"], result["intent"]["operation_id"])
        # a tampered identity record blocks the whole obligation lookup
        raw = (folder / "game.json").read_bytes()
        record["game_identity"] = ["1", "2"]
        (folder / "game.json").write_bytes(q.canonical(q.seal(record)))
        with self.assertRaises(s.SkseStageError) as caught:
            s.pending_rollback_state(game, self.ledger)
        self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        (folder / "game.json").write_bytes(raw)

    def test_kk8_relative_game_root_is_refused_before_abspath(self):
        with self.assertRaises(s.SkseStageError) as caught:
            s.pending_rollback_state("relative/game", self.ledger)
        self.assertEqual((caught.exception.code, caught.exception.detail),
                         ("S5A_PENDING_ROLLBACK", "STAGE_GAME_ROOT"))
        with self.assertRaises(modops.ModopsError) as caught:
            modops.skse_require_no_pending("relative" + os.sep + "game", action="startup")
        self.assertEqual(caught.exception.code, "S5A_INTERLOCK_UNKNOWN")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.skse_require_no_pending(Path("relative") / "game", action="launch")
        self.assertEqual(caught.exception.code, "S5A_INTERLOCK_UNKNOWN")

    def test_kk7_explicit_recover_finishes_a_restored_journal_without_companions(self):
        result = self.stage()
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")
        folder = self.ledger / s._game_key(self.doc["game_root"]) / result["intent"]["operation_id"]
        for variant in ("ledger-companions-only", "journal-companions-too"):
            with self.subTest(variant=variant):
                resolved = (folder / "resolved.json").read_bytes()
                kept = {f.name: f.read_bytes() for f in folder.iterdir()}
                journal_kept = {f.name for f in self.journal.iterdir()}
                for name in ("resolved.json", *s.COMPANIONS):
                    (folder / name).unlink()
                if variant == "journal-companions-too":
                    (self.journal / "post-snapshot.json").unlink()
                    (self.journal / "recovery.json").unlink()
                before = self.tree()
                with self.assertRaises(s.SkseStageError) as caught:
                    s.pending_rollback_state(self.doc["game_root"], self.ledger)
                self.assertEqual((caught.exception.code, caught.exception.detail),
                                 ("S5A_PENDING_ROLLBACK", "STAGE_UNRESOLVED_RESTORED"))
                with self.assertRaises(s.SkseStageError) as caught:
                    self.rollback(result)
                self.assertEqual(caught.exception.code, "STAGE_RECOVERY_REQUIRES_EXPLICIT")
                self.assertEqual(self.tree(), before)
                finished = self.rollback(result, recovery=True)
                self.assertEqual(finished["status"], "RECOVERED")
                self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")
                self.assertEqual(self.tree()[0], self.check_initial[0])
                self.assertEqual({f.name for f in self.journal.iterdir()}, journal_kept)
                self.assertEqual((folder / "snapshot.json").read_bytes(), kept["snapshot.json"])

    def test_kk9_partial_payload_after_file_created_is_a_hard_stop_that_keeps_every_byte(self):
        def truncating(source, fd, expected):
            os.write(fd, b"s5a")  # a truncated payload, then the write fails
            os.close(fd)
            raise s.SkseStageError("STAGE_TARGET_WRITE_UNKNOWN")
        with mock.patch.object(s, "_stream_source", truncating):
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "STAGE_TARGET_WRITE_UNKNOWN"))
        self.assertEqual((self.root / "SKSE/loader.dll").read_bytes(), b"s5a")
        after = self.tree()
        with self.assertRaises(s.SkseStageError) as pending:
            s.pending_rollback_state(self.doc["game_root"], self.ledger)
        self.assertEqual((pending.exception.code, pending.exception.detail),
                         ("S5A_PENDING_ROLLBACK", "STAGE_ROOT_DELTA"))
        for action in ("startup", "staging", "acquisition", "launch"):
            with self.subTest(action=action), self.assertRaises(s.SkseStageError) as blocked:
                s.require_no_pending_rollback(self.doc["game_root"], self.ledger, action=action)
            self.assertEqual(blocked.exception.code, "S5A_PENDING_ROLLBACK")
        with self.assertRaises(s.SkseStageError) as recovery:
            self.rollback(None, recovery=True,
                          receipt=q.load_json(self.journal / "entry.json", canonical_only=True))
        self.assertEqual(recovery.exception.code, "STAGE_ROOT_DELTA")
        self.assertEqual(self.tree(), after)

    def test_t5_mo2_plugin_inventory_drift_refuses_before_any_write(self):
        original = self.tree()
        plugins = self.fx.target / "plugins"
        plugins.mkdir(exist_ok=True)
        extra = plugins / "synthetic_extension.dll"
        extra.write_bytes(b"added MO2 extension")
        pinned = self.doc["bindings"]["mo2_program_manifest_sha256"]
        try:
            self.doc["bindings"]["mo2_program_manifest_sha256"] = (
                modops.dedicated_program_manifest(self.fx.target)["sha256"])
            with self.assertRaises(s.SkseStageError) as caught:
                self.stage()
            self.assertEqual(caught.exception.code, "STAGE_MO2_PLUGIN_DRIFT")
        finally:
            self.doc["bindings"]["mo2_program_manifest_sha256"] = pinned
            extra.unlink()
        self.assertEqual(self.tree(), original)


    # ------------------------------------------------------------------ R3 repairs

    def formal_stub(self, roots=None, path=None, configured=True):
        import types
        return types.SimpleNamespace(
            path=path or (self.fx.tmp / "formal-baseline.json"),
            roots=[Path(r) for r in (roots if roots is not None else [self.fx.tmp / "formal-saves"])],
            configured=configured)

    def test_ll2_formal_save_roots_are_prohibited_for_target_journal_and_ledger(self):
        for name, roots, code in (
                ("target", [self.root], "STAGE_PROTECTED_ROOT"),
                ("journal", [self.journal], "STAGE_EVIDENCE_PROTECTED"),
                ("ledger", [self.ledger], "STAGE_EVIDENCE_PROTECTED")):
            with self.subTest(overlap=name), mock.patch.object(
                    self.fx.observers, "formal", return_value=self.formal_stub(roots)):
                self.refuses_without_writes(code)
        for name, stub in (("unconfigured", self.formal_stub(configured=False)),
                           ("no roots", self.formal_stub(roots=[]))):
            with self.subTest(unresolved=name), mock.patch.object(
                    self.fx.observers, "formal", return_value=stub):
                self.refuses_without_writes("STAGE_FORMAL_UNRESOLVED")
        with mock.patch.object(self.fx.observers, "formal", side_effect=RuntimeError("unreadable")):
            self.refuses_without_writes("STAGE_FORMAL_UNRESOLVED")

    def test_ll3_a_resolved_row_stays_settled_when_its_old_temp_paths_vanish_or_become_a_junction(self):
        import _winapi
        result = self.stage()
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")
        shutil.rmtree(self.journal)
        shutil.rmtree(self.root)
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")
        aim = self.fx.tmp / "JunctionAim"
        aim.mkdir()
        _winapi.CreateJunction(str(aim), str(self.root))
        try:
            self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")
        finally:
            os.rmdir(self.root)
            self.root.mkdir()
            (self.root / s.SYNTHETIC_MARKER).write_bytes(s.SYNTHETIC_MARKER_BYTES)

    def test_ll4_unreadable_ledger_files_and_malformed_rows_map_to_pending_rollback(self):
        result = self.stage()
        folder = self.ledger / s._game_key(self.doc["game_root"]) / result["intent"]["operation_id"]
        real_stat = os.stat
        def failing(path, *args, **kwargs):
            if str(path).endswith("pending.json"):
                raise OSError("unreadable ledger file")
            return real_stat(path, *args, **kwargs)
        with mock.patch.object(os, "stat", failing):
            with self.assertRaises(s.SkseStageError) as caught:
                s.pending_rollback_state(self.doc["game_root"], self.ledger)
        self.assertEqual((caught.exception.code, caught.exception.detail),
                         ("S5A_PENDING_ROLLBACK", "STAGE_LEDGER_UNREADABLE"))
        for error in (KeyError("missing key"), TypeError("wrong type"), OSError("io")):
            with self.subTest(error=type(error).__name__), mock.patch.object(s, "_load_json", side_effect=error):
                with self.assertRaises(s.SkseStageError) as caught:
                    s.pending_rollback_state(self.doc["game_root"], self.ledger)
                self.assertEqual((caught.exception.code, caught.exception.detail),
                                 ("S5A_PENDING_ROLLBACK", type(error).__name__))
        self.assertTrue((folder / "pending.json").is_file())

    def test_ll5_a_replaced_game_root_cannot_hide_an_unresolved_operation(self):
        result = self.stage()
        game = Path(self.doc["game_root"])
        old = game.with_name(game.name + "-reinstalled-away")
        game.rename(old)
        game.mkdir()  # same path, new inode
        try:
            self.assertNotEqual(s._game_key(str(game)), s._game_key(str(old)))
            before = self.tree()
            for action in ("startup", "staging", "acquisition", "launch"):
                with self.subTest(action=action), self.assertRaises(s.SkseStageError) as caught:
                    s.require_no_pending_rollback(str(game), self.ledger, action=action)
                self.assertEqual((caught.exception.code, caught.exception.detail),
                                 ("S5A_PENDING_ROLLBACK", "STAGE_GAME_ROOT_REPLACED"))
            self.assertEqual(self.tree(), before)
            with self.assertRaises(modops.ModopsError) as caught:
                modops.skse_require_no_pending(str(game), action="acquisition")
            self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        finally:
            game.rmdir()
            old.rename(game)
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")

    def test_ll5_a_resolved_operation_of_another_identity_does_not_block(self):
        result = self.stage()
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")
        game = Path(self.doc["game_root"])
        old = game.with_name(game.name + "-reinstalled-away")
        game.rename(old)
        game.mkdir()
        try:
            self.assertEqual(s.pending_rollback_state(str(game), self.ledger)["state"], "CLEAR")
        finally:
            game.rmdir()
            old.rename(game)

    def rerooted(self, base):
        doc = copy.deepcopy(self.doc)
        name = doc["profile"]["name"]
        doc["instance"]["root"] = doc["roots"]["base"] = str(base)
        for child in q.ROOT_CHILDREN:
            doc["roots"][child] = str(base / child)
        profile = base / "profiles" / name
        doc["profile"]["root"] = doc["roots"]["profile_ini"] = str(profile)
        doc["roots"]["saves"] = str(profile / "saves")
        q.validate_instance_doc(doc)
        return doc

    def recover_both(self, code, *, journal=None, doc=None, env=None, watch=()):
        """The explicit recovery refuses, with this exact code and an unchanged tree, through the direct API and the CLI."""
        import contextlib
        entry = q.load_json(self.journal / "entry.json", canonical_only=True)
        before = self.tree()
        listing = [sorted(p.name for p in Path(w).iterdir()) for w in watch]
        with contextlib.ExitStack() as stack:
            if env is not None:
                stack.enter_context(mock.patch.dict(os.environ, env))
            with self.assertRaises(s.SkseStageError) as caught:
                s.rollback_exact_files(
                    journal or self.journal, entry, instance_doc=doc or self.doc, state_root=self.ledger,
                    guard_snapshot=self.guard, activity=self.quiet, formal_save=self.formal,
                    stop=self.clear_stop, before_mutation=self.before_mutation, recovery=True,
                    formal_roots=lambda: s.formal_protected_roots(self.fx.observers))
            self.assertEqual(caught.exception.code, code)
            status, refused = self.recover_cli(self.journal / "entry.json", journal or self.journal,
                                               self.ledger, doc=doc)
            self.assertEqual((status, refused["status"], refused["reason"]), (1, "HARD_STOP", code))
        self.assertEqual(self.tree(), before)
        self.assertEqual([sorted(p.name for p in Path(w).iterdir()) for w in watch], listing)

    def test_mm1_recover_refuses_unsafe_targets_journals_and_formal_roots_with_zero_writes(self):
        self.stage()
        other = self.fx.tmp / "OtherTemp"
        other.mkdir()
        self.recover_both("STAGE_SYNTHETIC_ONLY", env={"TEMP": str(other)})
        self.recover_both("STAGE_SYNTHETIC_ONLY", env={"TEMP": str(self.root)})
        marker = self.root / s.SYNTHETIC_MARKER
        raw = marker.read_bytes()
        try:
            marker.write_bytes(b"altered marker\n")
            self.recover_both("STAGE_SYNTHETIC_OWNERSHIP")
        finally:
            marker.write_bytes(raw)
        aside = self.root.with_name("marker-aside")
        marker.rename(aside)  # same inode afterwards: the unchanged stage must stay recoverable
        try:
            self.recover_both("FILE_UNREADABLE")
        finally:
            aside.rename(marker)
        for key in ("game_root", "real_mo2_root"):
            with self.subTest(target_overlaps=key):
                doc = copy.deepcopy(self.doc)
                doc[key] = str(self.root)
                self.recover_both("STAGE_PROTECTED_ROOT", doc=doc)
        # instance root and saves: a variant document re-rooted consistently, because
        # validate_instance_doc binds every root and the saves folder to the instance layout
        # (tools/mo2_instance_qualification.py:245-251); the saves folder cannot overlap the
        # target without the instance root doing so, so both cases carry the same code.
        for name, base in (("instance root is the target", self.root),
                           ("saves inside the target", self.root / "inner-instance")):
            with self.subTest(target_overlaps=name):
                self.recover_both("STAGE_PROTECTED_ROOT", doc=self.rerooted(base))
        for name, parent in (("game", self.fx.game), ("real", self.fx.real), ("instance", self.fx.target),
                             ("saves", Path(self.doc["roots"]["saves"]))):
            with self.subTest(journal_inside=name):
                copy_dir = parent / ("RecoverJournalCopy" + name)
                shutil.copytree(self.journal, copy_dir)
                try:
                    self.recover_both("STAGE_EVIDENCE_PROTECTED", journal=copy_dir, watch=(copy_dir,))
                finally:
                    shutil.rmtree(copy_dir)
        outside = self.fx.tmp.parent / ("R3JournalOutside" + self.fx.tmp.name)
        shutil.copytree(self.journal, outside)
        try:
            self.recover_both("STAGE_SYNTHETIC_ONLY", journal=outside, env={"TEMP": str(self.fx.tmp)},
                              watch=(outside,))
        finally:
            shutil.rmtree(outside)
        with mock.patch.object(self.fx.observers, "formal", return_value=self.formal_stub([self.root])):
            self.recover_both("STAGE_PROTECTED_ROOT")
        with mock.patch.object(self.fx.observers, "formal", return_value=self.formal_stub([self.journal])):
            self.recover_both("STAGE_EVIDENCE_PROTECTED")
        with mock.patch.object(self.fx.observers, "formal", return_value=self.formal_stub(configured=False)):
            self.recover_both("STAGE_FORMAL_UNRESOLVED")
        # none of the refusals above removed anything: the unchanged stage still recovers
        self.assertEqual(self.rollback(None, recovery=True,
                                       receipt=q.load_json(self.journal / "entry.json", canonical_only=True))["status"],
                         "RECOVERED")

    def test_mm2_half_resolved_row_is_never_settled_and_recovery_keeps_companions_byte_identical(self):
        result = self.stage()
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")
        folder = self.ledger / s._game_key(self.doc["game_root"]) / result["intent"]["operation_id"]
        (folder / "resolved.json").unlink()
        kept = {name: (folder / name).read_bytes() for name in s.COMPANIONS}
        for action in ("startup", "staging", "acquisition", "launch"):
            with self.subTest(action=action), self.assertRaises(s.SkseStageError) as caught:
                s.require_no_pending_rollback(self.doc["game_root"], self.ledger, action=action)
            self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
        # a tampered pre-existing companion refuses the explicit recovery without writing anything
        original = (folder / "snapshot.json").read_bytes()
        (folder / "snapshot.json").write_bytes(q.canonical({"tampered": True}))
        before = self.tree()
        with self.assertRaises(s.SkseStageError) as caught:
            self.rollback(result, recovery=True)
        self.assertEqual(caught.exception.code, "STAGE_LEDGER_COMPANION")
        self.assertFalse((folder / "resolved.json").exists())
        self.assertEqual(self.tree(), before)
        (folder / "snapshot.json").write_bytes(original)
        self.assertEqual(self.rollback(result, recovery=True)["status"], "RECOVERED")
        self.assertEqual({name: (folder / name).read_bytes() for name in s.COMPANIONS}, kept)
        self.assertEqual(s.pending_rollback_state(self.doc["game_root"], self.ledger)["state"], "CLEAR")


    def test_nn1_a_torn_resolved_in_another_group_blocks_a_reinstalled_game_root(self):
        result = self.stage()
        self.assertEqual(self.rollback(result)["status"], "RECOVERED")
        folder = self.ledger / s._game_key(self.doc["game_root"]) / result["intent"]["operation_id"]
        original = (folder / "resolved.json").read_bytes()
        game = Path(self.doc["game_root"])
        old = game.with_name(game.name + "-reinstalled-away")
        game.rename(old)
        game.mkdir()
        try:
            self.assertEqual(s.pending_rollback_state(str(game), self.ledger)["state"], "CLEAR")
            for torn in (b"", original[:20]):
                with self.subTest(torn=len(torn)):
                    (folder / "resolved.json").write_bytes(torn)
                    before = self.tree()
                    with self.assertRaises(s.SkseStageError) as caught:
                        s.pending_rollback_state(str(game), self.ledger)
                    self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
                    self.assertEqual(self.tree(), before)
            (folder / "resolved.json").write_bytes(original)
            snapshot = (folder / "snapshot.json").read_bytes()
            (folder / "snapshot.json").write_bytes(q.canonical({"tampered": True}))
            with self.assertRaises(s.SkseStageError) as caught:
                s.pending_rollback_state(str(game), self.ledger)
            self.assertEqual(caught.exception.code, "S5A_PENDING_ROLLBACK")
            (folder / "snapshot.json").write_bytes(snapshot)
            self.assertEqual(s.pending_rollback_state(str(game), self.ledger)["state"], "CLEAR")
        finally:
            (folder / "resolved.json").write_bytes(original)
            game.rmdir()
            old.rename(game)

    def test_nn2_recover_validates_what_the_formal_roots_callable_returns(self):
        self.stage()
        entry = q.load_json(self.journal / "entry.json", canonical_only=True)
        before = self.tree()
        for name, roots in (("empty", []), ("one entry", [str(self.fx.tmp / "formal.json")]),
                            ("relative", ["formal.json", "saves"]), ("not strings", [1, 2])):
            for call in (s.rollback_exact_files, s.recover_interrupted_stage):
                with self.subTest(roots=name, call=call.__name__):
                    kwargs = dict(instance_doc=self.doc, state_root=self.ledger,
                                  guard_snapshot=self.guard, activity=self.quiet, formal_save=self.formal,
                                  stop=self.clear_stop, before_mutation=self.before_mutation,
                                  formal_roots=lambda roots=roots: roots)
                    if call is s.rollback_exact_files:
                        kwargs["recovery"] = True
                    with self.assertRaises(s.SkseStageError) as caught:
                        call(self.journal, entry, **kwargs)
                    self.assertEqual(caught.exception.code, "STAGE_FORMAL_UNRESOLVED")
                    self.assertEqual(self.tree(), before)


class UpdateCycleInterlockTests(unittest.TestCase):
    """KK-5: the legacy update-cycle route cannot start or launch while a staged rollback is pending."""

    def setUp(self):
        self.cycles = cycle_fixtures.CycleTests("test_happy_path")
        self.cycles.setUp()
        self.addCleanup(self.cycles.doCleanups)
        self.actions = []

    def gate(self, *, refuse):
        def check(game, *, action, **kwargs):
            self.actions.append(action)
            if refuse(action):
                raise modops.ModopsError("S5A_PENDING_ROLLBACK", "synthetic staged rollback")
            return {"state": "CLEAR"}
        return mock.patch.object(modops, "skse_require_no_pending", side_effect=check)

    def test_kk5_pending_blocks_update_cycle_startup_before_any_stage_or_child(self):
        runner = cycle_fixtures.FakeRunner()
        with self.gate(refuse=lambda action: True),                 mock.patch.object(modops, "cycle_runner", runner), cycle_fixtures.fake_tasklist():
            code = cycle_fixtures.run(self.cycles.cycle_argv())
        self.assertNotEqual(code, 0)
        self.assertEqual(self.actions, ["startup"])
        self.assertEqual(runner.calls, [])
        self.assertFalse(self.cycles.cycle.exists())

    def test_kk5_pending_blocks_the_runtime_stage_immediately_before_invoke_qalaunch(self):
        import contextlib
        for bound in (False, True):
            with self.subTest(bound=bound), contextlib.ExitStack() as stack:
                self.actions.clear()
                runner = cycle_fixtures.FakeRunner()
                if bound:
                    stack.enter_context(mock.patch.object(
                        modops, "skse_cli_game_root", return_value=Path(self.cycles.tmp.name) / "Game"))
                stack.enter_context(self.gate(refuse=lambda action: action != "startup"))
                code, report = self.cycles.go(runner, self.cycles.cycle_argv())
                self.assertNotEqual(code, 0)
                self.assertNotIn("runtime", runner.names())
                self.assertTrue(all("-File" not in argv for argv in runner.calls))
                runtime = next(row for row in report["stages"] if row["stage"] == "runtime")
                self.assertEqual(runtime["status"], "FAIL")
                self.assertEqual([p["code"] for p in runtime["problems"]], ["S5A_PENDING_ROLLBACK"])
                self.assertEqual(self.actions, ["startup", "launch" if bound else "acquisition"])
                shutil.rmtree(self.cycles.evidence, ignore_errors=True)


class LauncherPayloadTests(unittest.TestCase):
    def test_kk6_launcher_payload_and_required_lists_carry_the_staging_modules(self):
        root = Path(__file__).resolve().parents[1]
        raw = (root / "tools/Launcher/Build-Launcher.ps1").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8-sig")
        for name in ("tools/mo2_instance_qualification.py", "tools/skse_root_staging.py",
                     "config/mo2-instance.schema.json"):
            with self.subTest(name=name):
                self.assertEqual(text.count("'" + name + "'"), 2, "the payload list and the required-module list")
                self.assertTrue((root / name).is_file())
