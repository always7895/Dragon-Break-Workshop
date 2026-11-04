"""S5a Slice A contracts. All files are disposable TEMP fixtures, never live roots."""
import copy
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from test_modops_dedicated import DedicatedFixture
import test_modops_autonomy_pipeline as pipe
from mo2fixture import modops

_spec = importlib.util.spec_from_file_location("mo2_instance_qualification", Path(__file__).resolve().parents[1] / "tools/mo2_instance_qualification.py")
q = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = q
_spec.loader.exec_module(q)


class InstanceContracts(DedicatedFixture):
    # Real path preflight: the runner service's default temp lies under %SystemRoot% (OS-managed, refused), so prefer the runner's own temp.
    TMP_PARENT = os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP")

    def setUp(self):
        super().setUp()
        owner_patch = mock.patch.object(modops.toolkit_sibling("autopilot"), "owner_processes", return_value=[])
        owner_patch.start()
        self.addCleanup(owner_patch.stop)
        self.marker = self.mark()
        self.inst = pipe.InstallAuditTests("test_pipeline_through_install_and_audit_including_required_only")
        self.inst.setUp()
        self.addCleanup(self.inst.doCleanups)
        self.inst.mo2 = self.target
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(
                modops, "acquire_get", side_effect=AssertionError("network forbidden")):
            self.inst.prepare()
            self.install_receipt = self.inst.install()
        self.install = self.inst.receipt_path.parent
        self.profile = self.target / "profiles" / self.install_receipt["profile"]["name"]
        self.trial = self.install_receipt["trial"]
        self.assertIsNone(modops.audit_receipt_problem(
            self.install_receipt, self.target, self.install_receipt["install_id"], allow_automated=True))
        self.assertEqual(modops._dedicated_receipt_proof(
            self.target, self.install.parent, self.install.name)[0], self.profile.name)
        for name in ("downloads", "overwrite"):
            (self.target / name).mkdir()
        (self.profile / "saves").mkdir(exist_ok=True)
        self.evidence = self.tmp / "evidence"
        self.evidence.mkdir()
        for name in q.LIST_NAMES + q.INI_NAMES:
            (self.profile / name).write_bytes(b"; synthetic\n")
        (self.profile / "settings.ini").write_bytes(b"[General]\nLocalSaves=true\nLocalSettings=true\nAutomaticArchiveInvalidation=false\n")
        (self.game / "SkyrimSE.exe").write_bytes(b"synthetic-game")
        program = modops.dedicated_program_manifest(self.target)
        self.copy_rows = program["files"]
        self.context = {
            "provisioning": self.reference("copy.json", {
                "schema": "modops.qs0a-copy-record.v1", "source": str(self.real), "dest": str(self.target),
                "dest_root_id": self.marker["root_id"], "list_files_sha256": q.digest(self.copy_rows),
                "started_utc": "2026-01-01T00:00:00Z", "finished_utc": "2026-01-01T00:00:01Z",
                "file_count": len(self.copy_rows), "total_bytes": sum(r["bytes"] for r in self.copy_rows),
                "portable_txt_sha256": self.marker["portable_sha256"]}),
            "copy_inventory": self.reference("inventory.json", {"files": self.copy_rows, "files_sha256": q.digest(self.copy_rows)}),
            "original_marker": self.reference("original-marker.json", self.marker, raw=(self.target / "modops/dedicated-instance.json").read_bytes()),
            "selected_run": str(self.evidence), "formal_baseline": str(self.baseline),
        }
        h = hashlib.sha256(b"external-unobserved-binding").hexdigest()
        binding_keys = q.schema_bundle()["$defs"]["bindings"]["required"]
        bindings = {k: h for k in binding_keys}
        bindings.update(implementation_commit="1" * 40, mo2_version="2.5.2", schema_sha256=q.SCHEMA_SHA256,
                        formal_saves_sha256=hashlib.sha256(self.baseline.read_bytes()).hexdigest(),
                        mo2_program_manifest_sha256=program["sha256"],
                        usvfs_inventory_sha256=q.digest([r for r in program["files"] if Path(r["path"]).name.startswith("usvfs")]),
                        mo2_extension_inventory_sha256=q.digest([r for r in program["files"] if r["path"].startswith("plugins/")]),
                        game_executable_sha256=hashlib.sha256((self.game / "SkyrimSE.exe").read_bytes()).hexdigest())
        self.runtime_row = {"id": "synthetic", "status": "QUALIFIED", "executable_sha256": bindings["game_executable_sha256"]}
        bindings["runtime_row_sha256"] = q.digest(self.runtime_row)
        self.sealed = {"run_id": "RunA", "trial_id": self.trial, "bindings": {
            k: bindings[k] for k in ("policy_sha256", "amendment_sha256", "consent_sha256")},
            "graph": {"tools": [{"version": "2.5.2", "outputs": [{"file": r["path"], "bytes": r["bytes"], "sha256": r["sha256"]} for r in program["files"]]}]},
            "provision": {"synthetic": True}, "proposal": {"binding": {"runtime_row_sha256": bindings["runtime_row_sha256"]}}}
        self.sealed["bindings"]["formal_baseline_sha256"] = bindings["formal_saves_sha256"]
        bindings["plan_sha256"] = q.digest(self.sealed)
        bindings["toolchain_receipt_sha256"] = q.digest(self.sealed["provision"])
        self.doc = {"schema": "modops.mo2-instance.v1", "run_id": "RunA", "trial_id": self.trial,
            "instance": {"root": str(self.target), "root_id": self.marker["root_id"], "mode": "portable",
                "marker_sha256": self.context["original_marker"]["sha256"], "portable_sha256": self.marker["portable_sha256"]},
            "game_root": str(self.game), "real_mo2_root": str(self.real),
            "roots": {"base": str(self.target), **{k: str(self.target / k) for k in q.ROOT_CHILDREN},
                "profile_ini": str(self.profile), "saves": str(self.profile / "saves"), "evidence": str(self.evidence)},
            "profile": {"name": self.profile.name, "root": str(self.profile)}, "bindings": bindings,
            "skse_files": [{"source": "skse64_loader.exe", "destination": "skse64_loader.exe", "bytes": 4,
                **{k: h for k in ("sha256", "install_rights_receipt_sha256", "runtime_row_sha256", "admission_receipt_sha256", "defender_scan_receipt_sha256", "native_allowlist_entry_sha256")}}]}
        self.observers = q.Observers(self.context)
        self.observers.path = self.path_observer
        self.observers.selected = lambda: (self.sealed, [{"sha256": "2" * 64}])
        self.observers.runtime = lambda: {"games": [self.runtime_row]}


    def path_observer(self, path):
        # Keep the real path preflight's syntax, ancestry, file type and managed
        # path policy; replace only machine registry/volume/access observations.
        pp = modops.toolkit_sibling("autopilot").toolchain_module()._local_module("path_preflight")
        with mock.patch.object(pp, "_protected_roots", return_value=[]), mock.patch.object(pp, "_windows_facts", return_value={}):
            return pp.inspect_path(path, suffix_units=0)

    def reference(self, name, value, raw=None):
        path = self.evidence / name
        data = q.canonical(value) if raw is None else raw
        path.write_bytes(data)
        return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest()}

    def inspect(self, doc=None):
        return q.inspect_first_run(doc or self.doc, self.observers)

    def qualification(self, status="NOT_QUALIFIED"):
        current = self.inspect()
        path = self.evidence / "observation.json"
        path.write_bytes(q.canonical(current))
        code, label = q.TERMINALS[status]
        receipt = q.seal({
            "schema": "modops.mo2-qualification-receipt.v1", "run_id": self.doc["run_id"],
            "trial_id": self.doc["trial_id"], "predecessor_sha256": current["predecessor_sha256"],
            "instance_doc_sha256": q.digest(self.doc), "bindings": self.doc["bindings"],
            "exit_code": code, "status": status, "code": label, "reason": "INSPECTION_ONLY",
            "instance_observation_sha256": current["sha256"], "vfs_status": "NOT_RUN",
            "vfs_receipt_sha256": None, "stage_status": "NOT_RUN", "synthetic_commit": None,
            "test_run_sha256": None, "synthetic_journal_sha256": None, "real_snapshot_receipt_sha256": None,
            "pending_rollback_state": "CLEAR", "protection": {p + s: None for p in q.PROTECTION_PAIRS for s in ("_before", "_after")},
        })
        return {"observers": self.observers, "receipt": receipt, "evidence": {current["sha256"]: str(path)}}

    def tree_snapshot(self):
        def snapshot(root):
            result = {}
            for current, dirs, files in os.walk(root, followlinks=False):
                for name in dirs:
                    result[str((Path(current) / name).relative_to(root))] = "directory"
                for name in files:
                    path = Path(current) / name
                    result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
            return result
        return snapshot(self.evidence), snapshot(self.target)

    def refused(self, code, fn=None):
        before = self.tree_snapshot()
        with self.assertRaises(q.Mo2QualificationError) as caught:
            (fn or self.inspect)()
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.tree_snapshot(), before)
        self.assertFalse((self.evidence / "qualification.json").exists())

    def test_instance_is_new_and_toolkit_owned(self):
        observed = self.inspect()
        self.assertEqual(observed["profile"]["path"], str(self.profile))
        self.assertEqual(observed["profile"]["identity"], modops.dedicated_root_id(self.profile))
        self.assertTrue(modops.dedicated_check(self.target)["ok"])
        self.assertEqual(observed["original_marker_sha256"], self.doc["instance"]["marker_sha256"])
        self.assertEqual(observed["roots"]["base"]["identity"], self.marker["root_id"])
        provision_path = Path(self.context["provisioning"]["path"])
        original = provision_path.read_bytes()
        value = q.decode(original)
        value["dest_root_id"][1] = str(int(value["dest_root_id"][1]) + 1)
        self.context["provisioning"] = self.reference("copy.json", value)
        self.refused("PROVISIONING_IDENTITY")
        self.context["provisioning"] = self.reference("copy.json", q.decode(original))
        marker = self.target / "modops/dedicated-instance.json"
        raw = marker.read_bytes()
        marker.unlink()
        self.refused("RUNTIME_DEDICATED_MARKER_INVALID")
        marker.write_bytes(raw)
        exe = self.target / "ModOrganizer.exe"
        before = exe.read_bytes()
        exe.write_bytes(b"changed")
        self.refused("RUNTIME_PROGRAM_CHANGED")
        exe.write_bytes(before)
        self.doc["bindings"]["mo2_program_manifest_sha256"] = "3" * 64
        self.refused("PROGRAM_PIN_DRIFT")
        self.doc["bindings"]["mo2_program_manifest_sha256"] = self.marker["program"]["sha256"]
        for field, expected in (("sha256", "S5_PROGRAM_UNPINNED"), ("version", "S5_MO2_UNPINNED")):
            saved = copy.deepcopy(self.sealed)
            if field == "version":
                self.sealed["graph"]["tools"][0]["version"] = "2.5.3"
            else:
                self.sealed["graph"]["tools"][0]["outputs"][0]["sha256"] = "0" * 64
            self.doc["bindings"]["plan_sha256"] = q.digest(self.sealed)
            self.refused(expected)
            self.sealed = saved
            self.doc["bindings"]["plan_sha256"] = q.digest(saved)
        portable = self.target / "portable.txt"
        old_portable = portable.read_bytes()
        portable.write_bytes(b"changed portable marker")
        self.refused("RUNTIME_PORTABLE_UNPROVEN")
        portable.write_bytes(old_portable)

    def test_real_mo2_instance_and_profile_are_refused(self):
        self.inspect()
        original = self.doc["roots"]["evidence"]
        for forbidden in (self.real, self.real / "profiles", self.saves, self.tmp):
            with self.subTest(path=str(forbidden)):
                self.doc["roots"]["evidence"] = str(forbidden)
                self.refused("PROTECTED_ROOT_OVERLAP")
        self.doc["roots"]["evidence"] = original
        with mock.patch.object(modops, "dedicated_overlap", side_effect=lambda a, b: True if Path(a) == self.evidence else real_overlap(a, b)):
            real_overlap = original_overlap
            self.refused("PROTECTED_ROOT_OVERLAP")

    def test_first_run_paths_are_explicit_and_owned(self):
        observed = self.inspect()
        for name in q.ROOT_CHILDREN:
            self.assertEqual(observed["roots"][name]["path"], str(self.target / name))
        ini = self.target / "ModOrganizer.ini"
        original = ini.read_bytes()
        cases = [
            (b"[Settings]\ndownload_directory=" + str(self.tmp / "foreign-downloads").encode() + b"\n", "RUNTIME_MO2_PATHS_CUSTOM"),
            (b"[DialogChoices]\nsteamQuery=1\n", "RUNTIME_MO2_PATHS_CUSTOM"),
            (b"[General]\nnote=%BASE_DIR%\n", "RUNTIME_MO2_PATHS_CUSTOM"),
            (b"[General]\nnote=one\nnote=two\n", "INI_REPEATED_KEY"),
        ]
        for extra, code in cases:
            with self.subTest(extra=extra):
                ini.write_bytes(original + extra)
                self.refused(code)
        ini.write_bytes(b"[General]\ngamePath=relative\n")
        self.refused("RUNTIME_GAME_DATA_MISMATCH")
        ini.write_bytes(b"[General]\n")
        self.refused("RUNTIME_GAME_DATA_MISMATCH")
        ini.write_bytes(b"\xff\xfeinvalid")
        self.refused("RUNTIME_MO2_PATHS_CUSTOM")
        ini.unlink()
        self.refused("RUNTIME_MO2_PATHS_CUSTOM")
        ini.write_bytes(original)
        downloads = self.target / "downloads"
        downloads.rmdir()
        self.refused("PATH_ANCESTRY")
        downloads.write_bytes(b"not a directory")
        self.refused("PATH_UNSAFE")

    def test_downloads_mods_profiles_ini_and_saves_roots_are_separate(self):
        observed = self.inspect()
        self.assertEqual(len({tuple(observed["roots"][n]["identity"]) for n in q.ROOT_CHILDREN}), 4)
        doc = copy.deepcopy(self.doc)
        doc["roots"]["downloads"] = doc["roots"]["mods"]
        self.refused("ROOT_LAYOUT", lambda: self.inspect(doc))
        doc = copy.deepcopy(self.doc)
        doc["roots"]["saves"] = str(self.target / "saves")
        self.refused("PROFILE_LOCAL_ROOTS", lambda: self.inspect(doc))
        real = modops.dedicated_root_id
        with mock.patch.object(modops, "dedicated_root_id", side_effect=lambda p: real(self.target / "mods") if Path(p) == self.target / "downloads" else real(p)):
            self.refused("ROOT_IDENTITY_COLLISION")
        settings = self.profile / "settings.ini"
        settings.write_bytes(b"[General]\nLocalSaves=false\nLocalSettings=true\n")
        self.refused("PROFILE_LOCAL_SETTINGS")

    def test_profiles_do_not_claim_to_isolate_shared_mod_files(self):
        observed = self.inspect()
        self.assertEqual(observed["roots"]["mods"]["path"], str(self.target / "mods"))
        second = self.target / "profiles" / "TrialB"
        second.mkdir()
        self.refused("SHARED_TRIAL_MOD_ROOT")
        second.rmdir()
        self.sealed["trial_id"] = "TrialB"
        self.refused("PLAN_TRIAL_BINDING")
        self.sealed["trial_id"] = self.trial
        self.inst.receipt_path.write_bytes(b"{}")
        self.refused("RUNTIME_DEDICATED_INSTANCE_IMPURE")

    def test_os_managed_cloud_or_existing_path_blocks_instance(self):
        self.inspect()
        pp = modops.toolkit_sibling("autopilot").toolchain_module()._local_module("path_preflight")
        original = self.observers.path
        def managed(path):
            with mock.patch.object(pp, "_protected_roots", return_value=[self.target]), mock.patch.object(pp, "_windows_facts", return_value={}):
                return pp.inspect_path(path, suffix_units=0)
        self.observers.path = managed
        self.refused("PATH_MANAGED_REFUSED")
        self.observers.path = original
        original_chain = modops._dedicated_chain
        with mock.patch.object(modops, "_dedicated_chain", side_effect=lambda p: None if Path(p) == self.target / "downloads" else original_chain(p)):
            before = self.tree_snapshot()
            # The shared overlap guard may refuse before the directory reader.
            # Refusal and no publication matter, not which guard observes it first.
            with self.assertRaises(q.Mo2QualificationError) as caught:
                self.inspect()
            self.assertEqual(caught.exception.status, "NOT_QUALIFIED")
            self.assertIn(caught.exception.code, {"PATH_ANCESTRY", "PROTECTED_ROOT_OVERLAP"})
            self.assertEqual(self.tree_snapshot(), before)
            self.assertFalse((self.evidence / "qualification.json").exists())
        original_lstat = os.lstat
        def denied(path, *a, **k):
            if Path(path) == self.target / "downloads":
                raise PermissionError("synthetic denied ancestry")
            return original_lstat(path, *a, **k)
        with mock.patch.object(os, "lstat", side_effect=denied):
            before = self.tree_snapshot()
            with self.assertRaises(q.Mo2QualificationError) as caught:
                self.inspect()
            self.assertEqual(caught.exception.status, "NOT_QUALIFIED")
            self.assertIn(caught.exception.code, {"PATH_ANCESTRY", "PROTECTED_ROOT_OVERLAP", "PATH_UNSAFE", "PATH_UNREADABLE"})
            self.assertEqual(self.tree_snapshot(), before)
            self.assertFalse((self.evidence / "qualification.json").exists())
        def cloud(path, *a, **k):
            st = original_lstat(path, *a, **k)
            if Path(path) == self.target / "downloads":
                fields = {key: getattr(st, key) for key in dir(st) if key.startswith("st_")}
                fields["st_file_attributes"] = fields.get("st_file_attributes", 0) | 0x400000
                return SimpleNamespace(**fields)
            return st
        with mock.patch.object(os, "lstat", side_effect=cloud):
            before = self.tree_snapshot()
            with self.assertRaises(q.Mo2QualificationError) as caught:
                self.inspect()
            self.assertEqual(caught.exception.status, "NOT_QUALIFIED")
            self.assertIn(caught.exception.code, {"ROOT_CLOUD", "PATH_UNSAFE", "PROTECTED_ROOT_OVERLAP", "PATH_MANAGED_REFUSED"})
            self.assertEqual(self.tree_snapshot(), before)
            self.assertFalse((self.evidence / "qualification.json").exists())
        self.context["provisioning"]["path"] = str(self.evidence / "missing-original.json")
        self.refused("FILE_UNREADABLE")

    def test_downloads_junction_is_refused(self):
        try:
            import _winapi
            create = _winapi.CreateJunction
        except (ImportError, AttributeError):
            self.skipTest("_winapi.CreateJunction is unavailable")
        downloads = self.target / "downloads"
        downloads.rmdir()
        try:
            create(str(self.target / "mods"), str(downloads))
        except OSError as exc:
            self.skipTest("directory junction creation unavailable: " + str(exc))
        self.addCleanup(lambda: os.rmdir(downloads) if os.path.lexists(downloads) else None)
        before = self.tree_snapshot()
        with self.assertRaises(q.Mo2QualificationError) as caught:
            self.inspect()
        self.assertIn(caught.exception.code, {"PROTECTED_ROOT_OVERLAP", "PATH_UNSAFE", "PATH_ANCESTRY", "ROOT_KIND"})
        self.assertEqual(self.tree_snapshot(), before)

    def test_profile_name_requires_exact_trial_and_genuine_receipt(self):
        self.inspect()
        iid = self.install_receipt["install_id"]
        for name in (self.trial, f"{self.trial}-nm-{iid}", f"{self.trial} -nm-{iid[:-1]}",
                     f"{self.trial} -nm-ABCDEF012345", f"Other -nm-{iid}"):
            with self.subTest(name=name):
                doc = copy.deepcopy(self.doc)
                doc["profile"]["name"] = name
                doc["profile"]["root"] = str(self.target / "profiles" / name)
                doc["roots"]["profile_ini"] = doc["profile"]["root"]
                doc["roots"]["saves"] = str(Path(doc["profile"]["root"]) / "saves")
                before = self.tree_snapshot()
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    self.inspect(doc)
                if name.startswith("Other "):
                    self.assertEqual(caught.exception.code, "PROFILE_TRIAL_ID")
                else:
                    self.assertEqual((caught.exception.code, caught.exception.detail), ("SCHEMA_PATTERN", "input.profile.name"))
                self.assertEqual(self.tree_snapshot(), before)
        value = copy.deepcopy(self.install_receipt)
        value["profile"]["name"] = f"{self.trial} -nm-0123456789ab"
        self.inst.receipt_path.write_bytes(q.canonical(value))
        self.refused("RUNTIME_DEDICATED_INSTANCE_IMPURE")

    def test_inspect_cli_never_publishes_or_qualifies(self):
        instance = self.evidence / "instance.json"
        context = self.evidence / "context.json"
        instance.write_bytes(q.canonical(self.doc))
        context.write_bytes(q.canonical(self.context))
        before = set(self.evidence.iterdir())
        tree_before = self.tree_snapshot()
        output = io.StringIO()
        with mock.patch.object(q, "Observers", return_value=self.observers), contextlib.redirect_stdout(output):
            code = q.main(["inspect", "--instance", str(instance), "--context", str(context)])
        result = json.loads(output.getvalue())
        self.assertEqual((code, result["status"], result["reason"]), (2, "NOT_QUALIFIED", "INSPECTION_ONLY"))
        self.assertEqual(set(self.evidence.iterdir()), before)
        self.assertEqual(self.tree_snapshot(), tree_before)
        self.assertIsNone(result["qualification_receipt_sha256"])

    def test_schema_rejects_unknown_keys_booleans_aliases_and_bad_hashes(self):
        q.validate_instance_doc(self.doc)
        for path in ("../escape", "a//b", "NUL.dll", "COM¹.txt", "a. ", "SHORT~1/a", "a:b", "a/./b", "a/../b"):
            with self.subTest(path=path):
                doc = copy.deepcopy(self.doc)
                doc["skse_files"][0]["destination"] = path
                with self.assertRaises(q.Mo2QualificationError):
                    q.validate_instance_doc(doc)
        for key, value in (("bytes", True), ("bytes", 0), ("sha256", "F" * 64), ("unknown", 1)):
            doc = copy.deepcopy(self.doc)
            doc["skse_files"][0][key] = value
            with self.assertRaises(q.Mo2QualificationError):
                q.validate_instance_doc(doc)
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1.0}', b'\xef\xbb\xbf{}'):
            with self.assertRaises(q.Mo2QualificationError):
                q.decode(raw)
        inventory = {"path": "中文/[legal] & #file.txt", "kind": "FILE", "identity": ["1", "2"], "bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()}
        q.validate_document(inventory, "inventory_entry", self_hash=False)
        inventory["kind"] = "DIRECTORY"
        with self.assertRaises(q.Mo2QualificationError):
            q.validate_document(inventory, "inventory_entry", self_hash=False)

    def test_terminal_and_vfs_mapping_is_closed(self):
        for status, (code, label) in q.TERMINALS.items():
            result = q.cli_result(self.doc, status, "TEST_REASON")
            if status in ("QUALIFIED", "NEEDS_OWNER_ACTION"):
                with self.assertRaises(q.Mo2QualificationError):
                    q.validate_document(result, "cli")
            else:
                q.validate_document(result, "cli")
            self.assertEqual((result["exit_code"], result["code"]), (code, label))
            self.assertEqual(q.VFS_TO_QUALIFICATION[status], status)
        result = q.cli_result(None, "NOT_QUALIFIED", "INPUT_INVALID")
        result["exit_code"] = True
        result = q.seal(result)
        with self.assertRaises(q.Mo2QualificationError):
            q.validate_document(result, "cli")
        result["exit_code"] = 0
        result = q.seal(result)
        with self.assertRaises(q.Mo2QualificationError):
            q.validate_document(result, "cli")

    def test_qualification_references_and_pending_state_fail_closed(self):
        observations = self.qualification()
        self.assertEqual(q.qualify_instance(self.doc, self.doc["bindings"], observations)["reason"], "INSPECTION_ONLY")
        for field, value in (("pending_rollback_state", "PENDING"), ("pending_rollback_state", "UNKNOWN"),
                             ("pending_rollback_state", "STAGED_AWAITING_ROLLBACK"),
                             ("pending_rollback_state", "ROLLBACK_DEFERRED"), ("vfs_status", "QUALIFIED"),
                             ("stage_status", "FAILED")):
            with self.subTest(field=field, value=value):
                changed = dict(observations, receipt=q.seal(dict(observations["receipt"], **{field: value})))
                before = self.tree_snapshot()
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.qualify_instance(self.doc, self.doc["bindings"], changed)
                self.assertEqual(caught.exception.status, "HARD_STOP")
                self.assertEqual(self.tree_snapshot(), before)
        Path(next(iter(observations["evidence"].values()))).write_bytes(b"{}")
        before = self.tree_snapshot()
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q.qualify_instance(self.doc, self.doc["bindings"], observations)
        self.assertEqual(caught.exception.code, "REFERENCE_DRIFT")
        self.assertEqual(self.tree_snapshot(), before)

    def test_b1_protection_and_pending_override_nonqualifying_receipts(self):
        # B-req-1: every nonqualifying terminal fails closed on a protection
        # delta or a pending obligation, before publication.
        for status in ("NOT_QUALIFIED", "UNKNOWN", "DEFER"):
            for kind in ("delta", "pending", "unknown"):
                with self.subTest(status=status, kind=kind):
                    observations = self.qualification(status)
                    receipt = copy.deepcopy(observations["receipt"])
                    if kind == "delta":
                        receipt["protection"]["game_before"] = "a" * 64
                        receipt["protection"]["game_after"] = "b" * 64
                        reason = "PROTECTION_DELTA"
                    else:
                        receipt["pending_rollback_state"] = "PENDING" if kind == "pending" else "UNKNOWN"
                        reason = "PENDING_ROLLBACK"
                    observations["receipt"] = q.seal(receipt)
                    before = self.tree_snapshot()
                    with self.assertRaises(q.Mo2QualificationError) as caught:
                        q.qualify_instance(self.doc, self.doc["bindings"], observations)
                    self.assertEqual((caught.exception.status, caught.exception.code),
                                     ("HARD_STOP", reason))
                    self.assertEqual(q.TERMINALS[caught.exception.status][0], 1)
                    self.assertEqual(before, self.tree_snapshot())
                    self.assertFalse((self.evidence / "qualification.json").exists())

    def test_b1_publication_formal_failure_is_hard_stop(self):
        # B-req-2: the fourth formal observation is inside the actual
        # publication guard, after both initial and fresh inspections.
        observations = self.qualification()
        out = self.evidence / "qualification.json"
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}},
                    "policy_sha256": self.doc["bindings"]["policy_sha256"],
                    "amendment_section_sha256": self.doc["bindings"]["amendment_sha256"],
                    "consent_sha256": self.doc["bindings"]["consent_sha256"]}
        actual, calls = self.observers.formal, []
        def formal():
            calls.append(len(calls) + 1)
            if len(calls) == 4:
                raise ap.Stop("FORMAL_SAVE_PROTECTION_FAILED")
            return actual()
        with mock.patch.object(au, "status", return_value=snapshot), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=[]), \
             mock.patch.object(self.observers, "formal", side_effect=formal):
            before = self.tree_snapshot()
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
            self.assertEqual((caught.exception.status, caught.exception.code),
                             ("HARD_STOP", "FORMAL_SAVE_PROTECTION_FAILED"))
            self.assertEqual(calls, [1, 2, 3, 4])
            self.assertFalse(out.exists())
            self.assertEqual(before, self.tree_snapshot())

    def test_b1_qualify_cli_refuses_alternate_data_stream(self):
        # B-req-3: an ADS named on an existing file must never be published.
        observations = self.qualification()
        instance = self.evidence / "instance.json"
        context = self.evidence / "context.json"
        receipt = self.evidence / "input-receipt.json"
        index = self.evidence / "index.json"
        for path, value in ((instance, self.doc), (context, self.context),
                            (receipt, observations["receipt"]), (index, observations["evidence"])):
            path.write_bytes(q.canonical(value))
        victim = self.evidence / "protected.json"
        victim.write_bytes(b"preserve original bytes")
        target_stream = str(victim) + ":r"
        import ctypes
        from ctypes import wintypes

        class StreamInfo(ctypes.Structure):
            _fields_ = [("size", ctypes.c_int64),
                        ("name", ctypes.c_wchar * 296)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        first = kernel.FindFirstStreamW
        first.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                          ctypes.POINTER(StreamInfo), wintypes.DWORD]
        first.restype = wintypes.HANDLE
        next_stream = kernel.FindNextStreamW
        next_stream.argtypes = [wintypes.HANDLE, ctypes.POINTER(StreamInfo)]
        next_stream.restype = wintypes.BOOL
        close = kernel.FindClose
        close.argtypes = [wintypes.HANDLE]

        def stream_names(path):
            item = StreamInfo()
            handle = first(str(path), 0, ctypes.byref(item), 0)
            if handle == ctypes.c_void_p(-1).value:
                raise OSError(ctypes.get_last_error(),
                              "failed to list NTFS streams")
            names = [item.name]
            try:
                while next_stream(handle, ctypes.byref(item)):
                    names.append(item.name)
            finally:
                close(handle)
            return sorted(names)

        before_streams = stream_names(victim)
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}},
                    "policy_sha256": self.doc["bindings"]["policy_sha256"],
                    "amendment_section_sha256": self.doc["bindings"]["amendment_sha256"],
                    "consent_sha256": self.doc["bindings"]["consent_sha256"]}
        before, original = self.tree_snapshot(), victim.read_bytes()
        with mock.patch.object(q, "Observers", return_value=self.observers), \
             mock.patch.object(au, "status", return_value=snapshot), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=[]), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            code = q.main(["qualify", "--instance", str(instance), "--context", str(context),
                           "--receipt", str(receipt), "--evidence", str(index), "--out", target_stream])
        response = json.loads(output.getvalue())
        self.assertNotEqual(code, 0)
        self.assertEqual(response["status"], "NOT_QUALIFIED")
        self.assertEqual(response["reason"], "PATH_MEMBER")
        self.assertEqual(victim.read_bytes(), original)
        self.assertEqual(stream_names(victim), before_streams)
        self.assertFalse(os.path.exists(target_stream))
        self.assertEqual(before, self.tree_snapshot())

    def test_publication_defer_and_create_only(self):
        observations = self.qualification("DEFER")
        out = self.evidence / "receipt.json"
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}},
                    "policy_sha256": self.doc["bindings"]["policy_sha256"],
                    "amendment_section_sha256": self.doc["bindings"]["amendment_sha256"],
                    "consent_sha256": self.doc["bindings"]["consent_sha256"]}
        with mock.patch.object(au, "status", return_value=snapshot), \
                mock.patch.object(au, "_local_appdata", return_value=local), mock.patch.object(ap, "owner_processes", return_value=[]):
            before = set(self.evidence.iterdir())
            tree_before = self.tree_snapshot()
            self.assertEqual(q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)["status"], "DEFER")
            self.assertEqual(set(self.evidence.iterdir()), before)
            self.assertEqual(self.tree_snapshot(), tree_before)
            observations = self.qualification()
            receipt = q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
            self.assertEqual(out.read_bytes(), q.canonical(receipt))
            tree_before = self.tree_snapshot()
            with self.assertRaises(modops.ModopsError) as caught:
                q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
            self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
            self.assertEqual(out.read_bytes(), q.canonical(receipt))
            self.assertEqual(self.tree_snapshot(), tree_before)

    def test_publication_guards_precede_observation_and_recheck_activity(self):
        observations = self.qualification()
        out = self.evidence / "receipt.json"
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}},
                    "policy_sha256": self.doc["bindings"]["policy_sha256"],
                    "amendment_section_sha256": self.doc["bindings"]["amendment_sha256"],
                    "consent_sha256": self.doc["bindings"]["consent_sha256"]}
        with mock.patch.object(au, "status", return_value=snapshot), \
                mock.patch.object(au, "_local_appdata", return_value=local), \
                mock.patch.object(ap, "owner_processes", return_value=[]) as activity:
            tree_before = self.tree_snapshot()
            with mock.patch.object(self.observers, "formal", side_effect=AssertionError("must not inspect saves")):
                snapshot["code_paths"]["observed_launch"] = {"honoured": False, "reason": "CONSENT_MISSING"}
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
                self.assertEqual((caught.exception.status, caught.exception.code), ("AUTONOMY_DISABLED", "CONSENT_MISSING"))
                self.assertEqual(self.tree_snapshot(), tree_before)
                snapshot["code_paths"]["observed_launch"] = {"honoured": True, "reason": "CLEAR"}
                activity.return_value = ["owner"]
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
                self.assertEqual((caught.exception.status, caught.exception.code), ("DEFER", "OWNER_ACTIVE"))
                self.assertEqual(self.tree_snapshot(), tree_before)
                activity.side_effect = RuntimeError("unknown process observer")
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
                self.assertEqual((caught.exception.status, caught.exception.code), ("DEFER", "ACTIVITY_UNKNOWN"))
                self.assertEqual(self.tree_snapshot(), tree_before)
                activity.side_effect = None
                stop = local / "SkyrimModOps" / "autopilot.stop"
                stop.parent.mkdir()
                stop.write_bytes(b"owner stop")
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
                self.assertEqual((caught.exception.status, caught.exception.code), ("STOPPED", "STOP_REQUESTED"))
                self.assertEqual(self.tree_snapshot(), tree_before)
                stop.unlink()
            activity.reset_mock()
            activity.side_effect = [[], [], [], ["owner"]]
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
            self.assertEqual((caught.exception.status, caught.exception.code), ("DEFER", "OWNER_ACTIVE"))
            self.assertEqual(activity.call_count, 4)
            self.assertFalse(out.exists())
            self.assertEqual(self.tree_snapshot(), tree_before)

    def test_durable_document_semantics(self):
        h = hashlib.sha256(b"synthetic evidence").hexdigest()
        identity = modops.dedicated_root_id(self.game)
        entry = {"path": "Data/file.txt", "kind": "FILE", "identity": ["1", "2"], "bytes": 3, "sha256": h}
        inventory = {"target_identity": identity, "entries": [entry]}
        snapshot = q.seal({"schema": "modops.skse-root-snapshot.v1", "target_root": str(self.game),
            **inventory, "hashed_bytes": 3, "elapsed_ms": 1, "complete": True, "inventory_sha256": q.digest(inventory)})
        intent = q.seal({"schema": "modops.skse-staging-intent.v1", "run_id": "RunA", "trial_id": self.trial,
            "operation_id": "OperationA", "target_kind": "SYNTHETIC", "target_root": str(self.game),
            "target_identity": identity, "bindings": self.doc["bindings"], "pre_snapshot_sha256": snapshot["sha256"],
            "file_plan": self.doc["skse_files"]})
        journal = q.seal({k: v for k, v in intent.items() if k not in ("schema", "sha256")} | {
            "schema": "modops.skse-root-journal.v1", "sequence": 0, "phase": "PREPARED",
            "capability": "observed_launch", "entry": "launch", "entry_receipt_sha256": h,
            "intent_sha256": intent["sha256"], "previous_sha256": None,
            "inventory_sha256": snapshot["inventory_sha256"], "owned_nodes": []})
        pending = q.seal({"schema": "modops.skse-pending-rollback.v1", "run_id": "RunA", "trial_id": self.trial,
            "operation_id": "OperationA", "target_root": str(self.game), "target_identity": identity,
            "instance_doc_sha256": q.digest(self.doc), "entry_receipt_sha256": h, "intent_sha256": intent["sha256"],
            "pre_snapshot_sha256": snapshot["sha256"], "journal_root": str(self.evidence)})
        recovery = q.seal({"schema": "modops.skse-recovery-result.v1", "run_id": "RunA", "trial_id": self.trial,
            "exit_code": 0, "status": "RECOVERED", "code": "RECOVERED", "reason": "EXACT_RESTORE",
            "entry": "rollback", "entry_receipt_sha256": h, "pending_sha256": pending["sha256"],
            "restored_journal_sha256": h, "post_snapshot_sha256": snapshot["sha256"]})
        for kind, value in (("snapshot", snapshot), ("intent", intent), ("journal", journal),
                            ("pending", pending), ("recovery", recovery)):
            q.validate_document(value, kind)
        collision = copy.deepcopy(intent)
        collision["file_plan"].append(dict(collision["file_plan"][0], destination=collision["file_plan"][0]["destination"].upper()))
        cases = [
            ("snapshot", q.seal(dict(snapshot, inventory_sha256="0" * 64)), "SNAPSHOT_INVENTORY"),
            ("snapshot", q.seal(dict(snapshot, hashed_bytes=4)), "SNAPSHOT_BYTES"),
            ("intent", q.seal(collision), "DESTINATION_COLLISION"),
            ("journal", q.seal(dict(journal, phase="COMMITTED")), "SCHEMA_ENUM"),
            ("pending", q.seal(dict(pending, extra=True)), "SCHEMA_EXTRA"),
            ("recovery", q.seal(dict(recovery, status="DEFER")), "RECOVERY_TERMINAL"),
            ("recovery", q.seal(dict(recovery, post_snapshot_sha256=None)), "RECOVERY_EVIDENCE"),
        ]
        for kind, value, code in cases:
            with self.subTest(kind=kind, code=code), self.assertRaises(q.Mo2QualificationError) as caught:
                q.validate_document(value, kind)
            self.assertEqual(caught.exception.code, code)

    def test_formal_save_activity_and_delta_terminals(self):
        instance = self.evidence / "instance.json"
        context = self.evidence / "context.json"
        observations = self.qualification()
        receipt = self.evidence / "input-receipt.json"
        index = self.evidence / "index.json"
        for path, value in ((instance, self.doc), (context, self.context), (receipt, observations["receipt"]), (index, observations["evidence"])):
            path.write_bytes(q.canonical(value))
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}
        with mock.patch.object(q, "Observers", return_value=self.observers), \
             mock.patch.object(au, "status", return_value=snapshot), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=[]) as activity:
            before = self.tree_snapshot()
            with mock.patch.object(self.observers, "formal", side_effect=AssertionError("must not read saves")):
                activity.return_value = ["owner"]
                self.refused("OWNER_ACTIVE")
                activity.side_effect = RuntimeError("unknown")
                self.refused("ACTIVITY_UNKNOWN")
                for reason in ("OWNER_ACTIVE", "ACTIVITY_UNKNOWN"):
                    if reason == "OWNER_ACTIVE":
                        activity.side_effect = None
                        activity.return_value = ["owner"]
                    else:
                        activity.side_effect = RuntimeError("unknown")
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        exit_code = q.main(["inspect", "--instance", str(instance), "--context", str(context)])
                    result = json.loads(output.getvalue())
                    self.assertEqual((exit_code, result["status"], result["reason"]), (4, "DEFER", reason))
                activity.side_effect = None
                activity.return_value = []
            with mock.patch.object(self.observers, "formal", side_effect=ap.Stop("FORMAL_SAVE_PROTECTION_FAILED")):
                for command in ("inspect", "qualify"):
                    argv = [command, "--instance", str(instance), "--context", str(context)]
                    if command == "qualify":
                        argv += ["--receipt", str(receipt), "--evidence", str(index), "--out", str(self.evidence / "out.json")]
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        exit_code = q.main(argv)
                    result = json.loads(output.getvalue())
                    self.assertEqual((exit_code, result["status"], result["reason"]),
                                     (1, "HARD_STOP", "FORMAL_SAVE_PROTECTION_FAILED"))
                    self.assertEqual(self.tree_snapshot(), before)
            (self.saves / "synthetic.ess").write_bytes(b"changed")
            for command, expected in (("inspect", "FORMAL_SAVE_CHANGED"), ("qualify", "FORMAL_SAVE_DELTA")):
                argv = [command, "--instance", str(instance), "--context", str(context)]
                if command == "qualify":
                    argv += ["--receipt", str(receipt), "--evidence", str(index), "--out", str(self.evidence / "out.json")]
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    exit_code = q.main(argv)
                result = json.loads(output.getvalue())
                self.assertEqual((exit_code, result["status"], result["reason"]), (1, "HARD_STOP", expected))
            self.assertEqual(self.tree_snapshot(), before)

    def test_pre_dispatch_hard_stop_reason_and_readback_failure(self):
        observations = self.qualification("HARD_STOP")
        observations["receipt"] = q.seal(dict(observations["receipt"], reason="FORMAL_SAVE_DELTA"))
        self.assertEqual(q.qualify_instance(self.doc, self.doc["bindings"], observations)["reason"], "FORMAL_SAVE_DELTA")
        observations = self.qualification()
        au, ap = modops.toolkit_sibling("autonomy"), modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}},
                    "policy_sha256": self.doc["bindings"]["policy_sha256"],
                    "amendment_section_sha256": self.doc["bindings"]["amendment_sha256"],
                    "consent_sha256": self.doc["bindings"]["consent_sha256"]}
        out = self.evidence / "receipt.json"
        real_read = q.plain_read
        def fail_read(path, *args):
            if Path(path) == out:
                raise q.Mo2QualificationError("FILE_UNREADABLE", "synthetic read-back failure")
            return real_read(path, *args)
        with mock.patch.object(au, "status", return_value=snapshot), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=[]), \
             mock.patch.object(q, "plain_read", side_effect=fail_read):
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.create_qualification_receipt(out, self.doc, self.doc["bindings"], observations)
        self.assertEqual((caught.exception.status, caught.exception.code), ("HARD_STOP", "FILE_UNREADABLE"))
        self.assertTrue(out.exists())

    def test_qualify_activity_after_dispatch_and_hard_stop_reasons(self):
        observations = self.qualification("HARD_STOP")
        instance, context = self.evidence / "instance.json", self.evidence / "context.json"
        receipt_path, index_path, out = self.evidence / "input.json", self.evidence / "index.json", self.evidence / "out.json"
        for path, value in ((instance, self.doc), (context, self.context), (index_path, observations["evidence"])):
            path.write_bytes(q.canonical(value))
        argv = ["qualify", "--instance", str(instance), "--context", str(context),
                "--receipt", str(receipt_path), "--evidence", str(index_path), "--out", str(out)]
        au, ap = modops.toolkit_sibling("autonomy"), modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir()
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}
        with mock.patch.object(q, "Observers", return_value=self.observers), \
             mock.patch.object(au, "status", return_value=snapshot), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=[]) as activity:
            staged = q.seal(dict(observations["receipt"], stage_status="SYNTHETIC_ONLY"))
            receipt_path.write_bytes(q.canonical(staged))
            before = self.tree_snapshot()
            activity.side_effect = [[], ["owner"]]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = q.main(argv)
            result = json.loads(output.getvalue())
            self.assertEqual((exit_code, result["status"], result["reason"]), (4, "DEFER", "OWNER_ACTIVE"))
            self.assertEqual(activity.call_count, 2)
            self.assertFalse(out.exists())
            self.assertEqual(self.tree_snapshot(), before)
            activity.reset_mock()
            activity.side_effect = None
            protection = dict(observations["receipt"]["protection"], formal_before="1" * 64, formal_after="2" * 64)
            for changes in ({"reason": "PENDING_INTENT", "pending_rollback_state": "PENDING"},
                            {"reason": "FORMAL_SAVE_DELTA", "protection": protection}):
                with self.subTest(reason=changes["reason"]):
                    receipt_path.write_bytes(q.canonical(q.seal(dict(observations["receipt"], **changes))))
                    before = self.tree_snapshot()
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        exit_code = q.main(argv)
                    result = json.loads(output.getvalue())
                    self.assertEqual((exit_code, result["status"], result["reason"]), (1, "HARD_STOP", changes["reason"]))
                    self.assertFalse(out.exists())
                    self.assertEqual(self.tree_snapshot(), before)

    def test_dispatched_vfs_forbids_pre_dispatch_terminals(self):
        from subprocess import list2cmdline
        shell = self.tmp / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        shell.parent.mkdir(parents=True)
        shell.write_bytes(b"synthetic powershell")
        self.doc["bindings"]["powershell_executable_sha256"] = hashlib.sha256(shell.read_bytes()).hexdigest()
        observations = self.qualification()
        index = observations["evidence"]
        current = q.decode(Path(next(iter(index.values()))).read_bytes())
        def payload(data, *, document=False):
            raw = q.canonical(data) if document else data
            key = data["sha256"] if document and isinstance(data, dict) and "schema" in data and "sha256" in data else hashlib.sha256(raw).hexdigest()
            path = self.evidence / (key + ".json")
            path.write_bytes(raw)
            index[key] = str(path)
            return key
        au = modops.toolkit_sibling("autonomy")
        entry = au.entry_receipt("launch", "observed_launch", self.doc["run_id"], payload({"evidence": "synthetic"}, document=True))
        entry_sha = payload(entry, document=True)
        program = modops.dedicated_program_manifest(self.target)
        image = next(r["sha256"] for r in program["files"] if r["path"] == "ModOrganizer.exe")
        mo2 = {"pid": 101, "creation_filetime": "1", "image_sha256": image, "exit_code": 0}
        probe_process = {"pid": 102, "creation_filetime": "2", "image_sha256": self.doc["bindings"]["powershell_executable_sha256"], "exit_code": 0}
        expected = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                    str(Path(q.__file__).resolve().parents[1] / "scripts/runtime/Probe-Mo2Vfs.ps1"), "-Out",
                    str(self.evidence / "vfs.json"), "-Paths", "S5aProbe/sentinel.txt", "-GameData", str(self.game / "Data")]
        argv = {"probe": expected, "mo2": [str(self.target / "ModOrganizer.exe"), "-p", self.profile.name,
                 "run", str(shell), "-a", list2cmdline(expected[1:])]}
        lists = q.file_manifest(self.profile, q.LIST_NAMES)
        for row in lists:
            payload((self.profile / row["path"]).read_bytes())
        lists_sha = payload(lists, document=True)
        sentinel = b"synthetic sentinel"
        sentinel_sha = payload(sentinel)
        result = {"schema": "skyrim.vfs-probe.v2", "utc": "2026-01-01T00:00:00Z", "pid": 102,
                  "data": str(self.game / "Data"), "files": {"S5aProbe/sentinel.txt":
                  {"bytes": len(sentinel), "sha256": sentinel_sha, "text": sentinel.decode()}}}
        result_raw = q.canonical(result)
        started = b"synthetic started"
        outputs = [{"path": "vfs.json", "bytes": len(result_raw), "sha256": payload(result_raw)},
                   {"path": "vfs.json.started", "bytes": len(started), "sha256": payload(started)}]
        nxm = {"rule": "NXM-1", "process": mo2, "handler_error": 2, "matches": True, "close_count": 1,
               "resolved": True, "log_sha256": payload(b"synthetic log")}
        protection_sha = payload({"synthetic": "unchanged"}, document=True)
        protection = {p + s: protection_sha for p in q.PROTECTION_PAIRS for s in ("_before", "_after")}
        vfs = q.seal({"schema": "modops.mo2-vfs-receipt.v1", "run_id": self.doc["run_id"],
            "trial_id": self.doc["trial_id"], "instance_doc_sha256": q.digest(self.doc), "bindings": self.doc["bindings"],
            "exit_code": 0, "status": "QUALIFIED", "code": "S5A_QUALIFIED", "reason": "VFS_COMPLETE",
            "entry_receipt_sha256": entry_sha, "root_id": self.doc["instance"]["root_id"], "game_data": str(self.game / "Data"),
            "sentinel": {"path": "S5aProbe/sentinel.txt", "expected_sha256": sentinel_sha,
                         "observed_sha256": sentinel_sha, "physical_state": "ABSENT"},
            "mo2_process": mo2, "probe_process": probe_process, "argv_sha256": payload(argv, document=True),
            "profile_lists_sha256": lists_sha, "nxm_handler_error": 2, "nxm_record_sha256": payload(nxm, document=True),
            "lineage_sha256": payload([mo2, probe_process], document=True),
            "outputs_manifest_sha256": payload(outputs, document=True), "process_tree_clean": True, "protection": protection})
        vfs_sha = payload(vfs, document=True)
        q._vfs(q.validate_document(vfs, "vfs"), self.doc, current, q.Evidence(index))
        for status in ("UNKNOWN", "DEFER", "STOPPED", "AUTONOMY_DISABLED"):
            with self.subTest(status=status):
                code, label = q.TERMINALS[status]
                receipt = q.seal(dict(observations["receipt"], status=status, code=label, exit_code=code,
                                      vfs_status="QUALIFIED", vfs_receipt_sha256=vfs_sha))
                changed = dict(observations, receipt=receipt)
                self.refused("VFS_DISPATCH_TERMINAL", lambda: q.qualify_instance(self.doc, self.doc["bindings"], changed))


original_overlap = modops.dedicated_overlap

if __name__ == "__main__":
    unittest.main()
