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
        sentinel = q.VFS_SENTINEL_BYTES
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
        game_before_doc = {
            "target_root": str(self.game),
            "target_identity": "game",
            "entries": 5,
            "hashed_bytes": 100,
            "inventory_sha256": "a" * 64,
            "complete": True,
            "elapsed_ms": 12,
        }
        game_after_doc = dict(game_before_doc, elapsed_ms=15)
        real_mo2_before_doc = {
            "target_root": str(self.target),
            "target_identity": "real_mo2",
            "entries": 10,
            "hashed_bytes": 500,
            "inventory_sha256": "b" * 64,
            "complete": True,
            "elapsed_ms": 20,
        }
        real_mo2_after_doc = dict(real_mo2_before_doc, elapsed_ms=25)
        protection = {
            "formal_before": protection_sha,
            "formal_after": protection_sha,
            "nxm_ini_before": protection_sha,
            "nxm_ini_after": protection_sha,
            "nxm_registry_before": protection_sha,
            "nxm_registry_after": protection_sha,
            "game_before": payload(game_before_doc, document=True),
            "game_after": payload(game_after_doc, document=True),
            "real_mo2_before": payload(real_mo2_before_doc, document=True),
            "real_mo2_after": payload(real_mo2_after_doc, document=True),
        }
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
        try:
            q._vfs(q.validate_document(vfs, "vfs"), self.doc, current, q.Evidence(index))
        except q.Mo2QualificationError as exc:
            self.fail("VFS_PROTECTION: stable VFS evidence rejected with actual code " + exc.code)
        for status in ("UNKNOWN", "DEFER", "STOPPED", "AUTONOMY_DISABLED"):
            with self.subTest(status=status):
                code, label = q.TERMINALS[status]
                receipt = q.seal(dict(observations["receipt"], status=status, code=label, exit_code=code,
                                      vfs_status="QUALIFIED", vfs_receipt_sha256=vfs_sha))
                changed = dict(observations, receipt=receipt)
                self.refused("VFS_DISPATCH_TERMINAL", lambda: q.qualify_instance(self.doc, self.doc["bindings"], changed))


    def test_vfs_output_collisions_refuse_before_native_start(self):
        # Each of three on-disk VFS output names plus the producer record is
        # separately a pre-dispatch refusal; not a hint to overwrite or retry.
        names = ("vfs-producer.json", "vfs.json", "vfs.json.started", "vfs.json.error")
        for name in names:
            with self.subTest(name=name):
                path = self.evidence / name
                path.write_bytes(b"foreign-owned-evidence")
                before = self.tree_snapshot()
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q._vfs_outputs_absent(self.doc)
                self.assertEqual((caught.exception.code, caught.exception.status),
                                 ("VFS_OUTPUT_COLLISION", "NOT_QUALIFIED"))
                self.assertEqual(self.tree_snapshot(), before)
                self.assertEqual(path.read_bytes(), b"foreign-owned-evidence")
                path.unlink()

    def test_owner_activity_defers_vfs_launch_with_zero_writes_and_children(self):
        # Genuine AUTO-S0 guard and preflight under isolated fixtures. Nothing
        # imports a live registry root, starts MO2 or creates a named job here.
        shell = self.tmp / "System32/WindowsPowerShell/v1.0/powershell.exe"
        shell.parent.mkdir(parents=True, exist_ok=True)
        shell.write_bytes(b"synthetic-only-powershell")
        self.doc["bindings"]["powershell_executable_sha256"] = hashlib.sha256(shell.read_bytes()).hexdigest()
        doc_path = self.evidence / "vfs-input.json"
        doc_path.write_bytes(q.canonical(self.doc))
        observations = self.qualification()
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "local"
        local.mkdir(exist_ok=True)
        snap = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}
        pins = [{"label": k, "path": str(doc_path), "size": len(doc_path.read_bytes()),
                 "sha256": hashlib.sha256(doc_path.read_bytes()).hexdigest()}
                for k in ("wrapper", "skyrim_qa", "probe", "instance_doc")]
        with mock.patch.object(q, "inspect_first_run", return_value={"profile_lists_sha256": "1" * 64}), \
             mock.patch.object(q, "_complete_bindings", return_value=None), \
             mock.patch.object(q, "_vfs_outputs_absent", return_value=None), \
             mock.patch.object(q, "_vfs_expected_fixture", return_value="0" * 64), \
             mock.patch.object(q, "_vfs_pin_plan", return_value=pins), \
             mock.patch.object(q, "_vfs_protected_state",
                               side_effect=AssertionError("DEFER must precede protected dispatch")) as protected, \
             mock.patch.object(modops, "ni_lookup", return_value="absent"), \
             mock.patch.object(modops, "WINDOWS_DIR", self.tmp), \
             mock.patch.object(au, "status", return_value=snap), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=["owner"]) as processes:
            before = self.tree_snapshot()
            with mock.patch("time.sleep") as mock_sleep:
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.run_owned_vfs_probe(doc_path, observations)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("DEFER", "OWNER_ACTIVE"),
                                 "OWNER_ACTIVE: protected dispatch must be deferred before any native work")
                self.assertEqual(self.tree_snapshot(), before)
                protected.assert_not_called()
                self.assertEqual(processes.call_count, 1)
                mock_sleep.assert_not_called()
            processes.side_effect = RuntimeError("synthetic activity observer failed")
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.run_owned_vfs_probe(doc_path, observations)
            self.assertEqual(caught.exception.status, "DEFER")
            self.assertIn("ACTIVITY", caught.exception.code)
            self.assertEqual(self.tree_snapshot(), before)
            protected.assert_not_called()

    def test_qualified_publication_cannot_adopt_external_vfs_receipt(self):
        # A syntactically QUALIFIED, caller-supplied receipt is not proof of
        # this invocation's NXM-1 run. Without the exact bound instance path,
        # publication must refuse before any native job or output is created.
        observations = self.qualification("QUALIFIED")
        au, ap = modops.toolkit_sibling("autonomy"), modops.toolkit_sibling("autopilot")
        snapshot = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}
        local = self.tmp / "local"
        local.mkdir(exist_ok=True)
        before = self.tree_snapshot()
        with mock.patch.object(au, "status", return_value=snapshot), \
             mock.patch.object(au, "_local_appdata", return_value=local), \
             mock.patch.object(ap, "owner_processes", return_value=[]), \
             mock.patch.object(q, "run_owned_vfs_probe",
                               side_effect=AssertionError("must refuse before a child")) as producer:
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.create_qualification_receipt(self.evidence / "qualification.json",
                                               self.doc, self.doc["bindings"], observations)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_FRESH_INSTANCE_DOC"))
        self.assertEqual(self.tree_snapshot(), before)
        producer.assert_not_called()



    def test_vfs_nxm_preflight_refuses_present_unknown_and_exceptions_before_job(self):
        """NXM handler 2 is the ONLY admission for an owned S5a producer."""
        instance = self.evidence / "vfs-nxm-input.json"
        instance.write_bytes(q.canonical(self.doc))
        observations = self.qualification()
        with mock.patch.object(q, "inspect_first_run",
                               return_value={"profile_lists_sha256": "1" * 64}), \
             mock.patch.object(q, "_complete_bindings", return_value=None), \
             mock.patch.object(q, "_vfs_outputs_absent", return_value=None), \
             mock.patch.object(modops, "ni_lookup", return_value="absent"), \
             mock.patch.object(q, "_vfs_expected_fixture",
                               side_effect=AssertionError("VFS_NXM_PREFLIGHT: fixture reached despite handler rejection")) as fixture, \
             mock.patch.object(q, "_vfs_pin_plan",
                               side_effect=AssertionError("VFS_NXM_PREFLIGHT: native pin reached despite handler rejection")) as pins:
            before = self.tree_snapshot()
            for state in (None, -1, 3, 5):
                with self.subTest(handler_error=state), mock.patch.object(
                        modops, "nxmhandler_error", return_value=state):
                    with self.assertRaises(q.Mo2QualificationError) as caught:
                        q.run_owned_vfs_probe(instance, observations)
                    self.assertEqual((caught.exception.status, caught.exception.code),
                                     ("NOT_QUALIFIED", "VFS_NXM_PREFLIGHT"))
            with mock.patch.object(modops, "nxmhandler_error",
                                   side_effect=RuntimeError("unreadable synthetic handler")):
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q.run_owned_vfs_probe(instance, observations)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("NOT_QUALIFIED", "VFS_NXM_HANDLER_UNKNOWN"))
            self.assertEqual(self.tree_snapshot(), before)
            fixture.assert_not_called()
            pins.assert_not_called()

    def _vfs_valid_fixture(self):
        from subprocess import list2cmdline
        shell = self.tmp / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        shell.parent.mkdir(parents=True, exist_ok=True)
        if not shell.exists():
            shell.write_bytes(b"synthetic powershell")
        self.doc["bindings"]["powershell_executable_sha256"] = hashlib.sha256(shell.read_bytes()).hexdigest()
        observations = self.qualification()
        index = observations["evidence"]
        current = q.decode(Path(next(iter(index.values()))).read_bytes())
        def payload(data, *, document=False):
            raw = q.canonical(data) if document else data
            key = data["sha256"] if document and isinstance(data, dict) and "schema" in data and "sha256" in data else hashlib.sha256(raw).hexdigest()
            path = self.evidence / (key + ".json")
            if not path.exists():
                path.write_bytes(raw)
            index[key] = str(path)
            return key
        au = modops.toolkit_sibling("autonomy")
        entry = au.entry_receipt("launch", "observed_launch", self.doc["run_id"], payload({"evidence": "synthetic"}, document=True))
        entry_sha = payload(entry, document=True)
        program = modops.dedicated_program_manifest(self.target)
        image = next(r["sha256"] for r in program["files"] if r["path"].casefold() == "modorganizer.exe")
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
        sentinel = q.VFS_SENTINEL_BYTES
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
        game_before_doc = {
            "target_root": str(self.game),
            "target_identity": "game",
            "entries": 5,
            "hashed_bytes": 100,
            "inventory_sha256": "a" * 64,
            "complete": True,
            "elapsed_ms": 12,
        }
        game_after_doc = dict(game_before_doc, elapsed_ms=15)
        real_mo2_before_doc = {
            "target_root": str(self.target),
            "target_identity": "real_mo2",
            "entries": 10,
            "hashed_bytes": 500,
            "inventory_sha256": "b" * 64,
            "complete": True,
            "elapsed_ms": 20,
        }
        real_mo2_after_doc = dict(real_mo2_before_doc, elapsed_ms=25)
        protection = {
            "formal_before": protection_sha,
            "formal_after": protection_sha,
            "nxm_ini_before": protection_sha,
            "nxm_ini_after": protection_sha,
            "nxm_registry_before": protection_sha,
            "nxm_registry_after": protection_sha,
            "game_before": payload(game_before_doc, document=True),
            "game_after": payload(game_after_doc, document=True),
            "real_mo2_before": payload(real_mo2_before_doc, document=True),
            "real_mo2_after": payload(real_mo2_after_doc, document=True),
        }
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
        return {
            "vfs": vfs, "vfs_sha": vfs_sha, "doc": self.doc, "current": current, "observations": observations,
            "index": index, "payload": payload, "sentinel_sha": sentinel_sha,
            "mo2": mo2, "probe_process": probe_process, "argv": argv, "outputs": outputs,
            "protection": protection, "shell": shell, "result": result, "entry_sha": entry_sha,
            "lists_sha": lists_sha, "nxm": nxm
        }

    def test_vfs_fixture_matches_actual_mo2_view(self):
        """Test 13: fixture only in trial mods, absent physical Data; correct USVFS read/hash required,
        wrong result Data root refuses even with right sentinel."""
        env = self._vfs_valid_fixture()
        evidence = q.Evidence(env["index"])
        q._vfs(q.validate_document(env["vfs"], "vfs"), env["doc"], env["current"], evidence)

        # 0. Receipt root identity and GameData cannot drift from the owned instance.
        for bad_fields in (
            {"root_id": [self.doc["instance"]["root_id"][0],
                         str(int(self.doc["instance"]["root_id"][1]) + 1)]},
            {"game_data": str(self.tmp / "foreign-game-data")},
        ):
            with self.subTest(root_binding=bad_fields):
                changed_vfs = q.seal(dict(env["vfs"], **bad_fields))
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q._vfs(q.validate_document(changed_vfs, "vfs"),
                           env["doc"], env["current"], evidence)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("HARD_STOP", "VFS_ROOT"))

        # 1. Present physical Data sentinel refuses HARD_STOP
        physical_sentinel = Path(self.doc["game_root"]) / "Data/S5aProbe/sentinel.txt"
        physical_sentinel.parent.mkdir(parents=True, exist_ok=True)
        physical_sentinel.write_bytes(q.VFS_SENTINEL_BYTES)
        try:
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q._vfs(q.validate_document(env["vfs"], "vfs"), env["doc"], env["current"], evidence)
            self.assertEqual((caught.exception.status, caught.exception.code),
                             ("HARD_STOP", "VFS_PHYSICAL_SENTINEL"))
        finally:
            physical_sentinel.unlink()

        # 2. Probe result wrong game_data root refuses HARD_STOP
        bad_result = dict(env["result"], data=str(self.tmp / "OtherData"))
        bad_result_raw = q.canonical(bad_result)
        bad_out_sha = env["payload"](bad_result_raw)
        bad_outputs = [{"path": "vfs.json", "bytes": len(bad_result_raw), "sha256": bad_out_sha},
                       env["outputs"][1]]
        bad_vfs = q.seal(dict(env["vfs"], outputs_manifest_sha256=env["payload"](bad_outputs, document=True)))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_RAW_RESULT"))

        # 3. Wrong sentinel bytes in USVFS probe refuses HARD_STOP
        bad_sentinel = b"wrong-sentinel-bytes\n"
        bad_sentinel_result = dict(env["result"], files={"S5aProbe/sentinel.txt": {
            "bytes": len(bad_sentinel), "sha256": hashlib.sha256(bad_sentinel).hexdigest(),
            "text": bad_sentinel.decode("latin1")
        }})
        bs_raw = q.canonical(bad_sentinel_result)
        bs_out_sha = env["payload"](bs_raw)
        bs_outputs = [{"path": "vfs.json", "bytes": len(bs_raw), "sha256": bs_out_sha},
                      env["outputs"][1]]
        bs_vfs = q.seal(dict(env["vfs"], outputs_manifest_sha256=env["payload"](bs_outputs, document=True)))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bs_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_RAW_SENTINEL"))

        # 4. Trial mod fixture inspection
        fixture_mod = Path(self.doc["roots"]["mods"]) / q.VFS_FIXTURE_MOD
        fixture_target = fixture_mod / "S5aProbe/sentinel.txt"
        fixture_target.parent.mkdir(parents=True, exist_ok=True)
        fixture_target.write_bytes(q.VFS_SENTINEL_BYTES)
        modlist_path = Path(self.doc["profile"]["root"]) / "modlist.txt"
        orig_modlist = modlist_path.read_bytes() if modlist_path.exists() else b""
        try:
            modlist_path.write_bytes(f"+{q.VFS_FIXTURE_MOD}\n".encode("utf-8"))
            sha = q._vfs_expected_fixture(self.doc)
            self.assertEqual(sha, hashlib.sha256(q.VFS_SENTINEL_BYTES).hexdigest())

            # Disabled fixture mod refuses
            modlist_path.write_bytes(f"-{q.VFS_FIXTURE_MOD}\n".encode("utf-8"))
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q._vfs_expected_fixture(self.doc)
            self.assertEqual((caught.exception.status, caught.exception.code),
                             ("NOT_QUALIFIED", "VFS_FIXTURE_NOT_ENABLED"))
            modlist_path.write_bytes(f"+{q.VFS_FIXTURE_MOD}\n".encode("utf-8"))

            # Overwrite sentinel refuses
            ow_file = Path(self.doc["roots"]["overwrite"]) / "S5aProbe/sentinel.txt"
            ow_file.parent.mkdir(parents=True, exist_ok=True)
            ow_file.write_bytes(q.VFS_SENTINEL_BYTES)
            try:
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q._vfs_expected_fixture(self.doc)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("NOT_QUALIFIED", "VFS_FIXTURE_MULTIPLE"))
            finally:
                ow_file.unlink()
                ow_file.parent.rmdir()

            # Second mod holding sentinel refuses
            second_mod = Path(self.doc["roots"]["mods"]) / "SecondMod"
            second_file = second_mod / "S5aProbe/sentinel.txt"
            second_file.parent.mkdir(parents=True, exist_ok=True)
            second_file.write_bytes(q.VFS_SENTINEL_BYTES)
            try:
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q._vfs_expected_fixture(self.doc)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("NOT_QUALIFIED", "VFS_FIXTURE_MULTIPLE"))
            finally:
                second_file.unlink()
                second_file.parent.rmdir()
                second_mod.rmdir()
        finally:
            fixture_target.unlink()
            fixture_target.parent.rmdir()
            fixture_mod.rmdir()
            modlist_path.write_bytes(orig_modlist)

    def test_vfs_launch_and_plugin_list_are_receipt_bound(self):
        """Test 14: wrong PID/time/image/plugin lists/script/output/argv binding refuses;
        NXM exact2 gate blocks present/-1/3/5/error before any child; NXM/registry/INI delta HARD_STOP."""
        env = self._vfs_valid_fixture()
        evidence = q.Evidence(env["index"])

        bad_mo2 = dict(env["mo2"], pid=env["probe_process"]["pid"])
        bad_vfs = q.seal(dict(env["vfs"], mo2_process=bad_mo2))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_IMAGE_BINDING"))

        bad_image_mo2 = dict(env["mo2"], image_sha256="0" * 64)
        bad_vfs = q.seal(dict(env["vfs"], mo2_process=bad_image_mo2))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_IMAGE_BINDING"))

        # Drift points at a present, valid evidence list. A mutant bypassing the
        # digest gate must reach VFS_PROFILE_LISTS, never EVIDENCE_MISSING.
        other_list_sha = env["payload"]([{"path": "modlist.txt", "bytes": 0,
                                           "sha256": env["payload"](b"")}], document=True)
        bad_vfs = q.seal(dict(env["vfs"], profile_lists_sha256=other_list_sha))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROFILE_DRIFT"))

        bad_argv = dict(env["argv"], probe=[str(env["shell"]), "-WrongArg"])
        bad_vfs = q.seal(dict(env["vfs"], argv_sha256=env["payload"](bad_argv, document=True)))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_FIXED_ARGV"))

        extra_lineage = [env["mo2"], env["probe_process"], {"pid": 999, "image_sha256": "1" * 64}]
        bad_vfs = q.seal(dict(env["vfs"], lineage_sha256=env["payload"](extra_lineage, document=True)))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_LINEAGE"))

        bad_vfs = q.seal(dict(env["vfs"], nxm_handler_error=-1))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "NXM_HANDLER"))

        bad_prot = dict(env["protection"], nxm_ini_before="0" * 64, nxm_ini_after="1" * 64)
        bad_vfs = q.seal(dict(env["vfs"], protection=bad_prot))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROTECTION"))

        bad_mo2_time = dict(env["mo2"], creation_filetime="9999999999")
        bad_vfs = q.seal(dict(env["vfs"], mo2_process=bad_mo2_time))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_LINEAGE"))

        bad_probe_doc = dict(env["doc"], bindings=dict(env["doc"]["bindings"], probe_script_sha256="0" * 64))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._complete_bindings(bad_probe_doc, evidence, env["observations"]["observers"])
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "IMPLEMENTATION_DRIFT"))

        bad_prot = dict(env["protection"], nxm_registry_before="0" * 64, nxm_registry_after="1" * 64)
        bad_vfs = q.seal(dict(env["vfs"], protection=bad_prot))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROTECTION"))

    def test_vfs_never_writes_real_game_or_real_mo2(self):
        """Test 15: pre/post full inventories equal; only dedicated/evidence receipt-listed deltas.
        Existing Out/.started/.error separately refuse, exclusive-create race cannot clobber;
        no real Data fixture write."""
        env = self._vfs_valid_fixture()
        evidence = q.Evidence(env["index"])

        # Stable field delta in game gives VFS_PROTECTION_DELTA
        bad_game_doc = dict(evidence.document(env["protection"]["game_after"]), inventory_sha256="1" * 64)
        bad_game_after = env["payload"](bad_game_doc, document=True)
        bad_prot = dict(env["protection"], game_after=bad_game_after)
        bad_vfs = q.seal(dict(env["vfs"], protection=bad_prot))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROTECTION_DELTA"))

        # Stable field delta in real_mo2 gives VFS_PROTECTION_DELTA
        bad_mo2_doc = dict(evidence.document(env["protection"]["real_mo2_after"]), inventory_sha256="1" * 64)
        bad_mo2_after = env["payload"](bad_mo2_doc, document=True)
        bad_prot = dict(env["protection"], real_mo2_after=bad_mo2_after)
        bad_vfs = q.seal(dict(env["vfs"], protection=bad_prot))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROTECTION_DELTA"))

        # Verify receipt with differing elapsed_ms is accepted
        verified = q.verify_vfs_receipt(env["doc"], env["current"], env["vfs"], env["index"])
        self.assertEqual(verified["code"], "S5A_QUALIFIED")

        formal_before = env["payload"]({"synthetic": "formal-before"}, document=True)
        formal_after = env["payload"]({"synthetic": "formal-after"}, document=True)
        bad_prot = dict(env["protection"], formal_before=formal_before, formal_after=formal_after)
        bad_vfs = q.seal(dict(env["vfs"], protection=bad_prot))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROTECTION"))

        for name in ("vfs-producer.json", "vfs.json", "vfs.json.started", "vfs.json.error"):
            target = self.evidence / name
            target.write_bytes(b"prior-output-blocker")
            try:
                with self.assertRaises(q.Mo2QualificationError) as caught:
                    q._vfs_outputs_absent(self.doc)
                self.assertEqual((caught.exception.status, caught.exception.code),
                                 ("NOT_QUALIFIED", "VFS_OUTPUT_COLLISION"))
            finally:
                target.unlink()

    def test_usvfs_hash_or_antivirus_drift_invalidates_qualification(self):
        """Test 16: USVFS/plugin/Defender unknown/failure invalidates with no exception,
        exclusion or Defender-policy edit."""
        env = self._vfs_valid_fixture()
        evidence = q.Evidence(env["index"])

        bad_doc = dict(self.doc, bindings=dict(self.doc["bindings"], usvfs_inventory_sha256="0" * 64))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._bound(env["vfs"], bad_doc)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "RECEIPT_BINDING"))

        bad_doc = dict(self.doc, bindings=dict(self.doc["bindings"], defender_evidence_sha256="0" * 64))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._bound(env["vfs"], bad_doc)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "RECEIPT_BINDING"))

        bad_doc = dict(self.doc, bindings=dict(self.doc["bindings"], mo2_extension_inventory_sha256="0" * 64))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._bound(env["vfs"], bad_doc)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "RECEIPT_BINDING"))

        bad_doc = dict(self.doc, bindings=dict(self.doc["bindings"], mo2_program_manifest_sha256="0" * 64))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._bound(env["vfs"], bad_doc)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "RECEIPT_BINDING"))

        scans_bad = {"schema": "modops.s5a-defender-scans.v1", "files": {}}
        scans_sha = env["payload"](scans_bad, document=True)
        env["payload"](env["shell"].read_bytes())
        bad_doc = dict(self.doc, bindings=dict(self.doc["bindings"], defender_evidence_sha256=scans_sha))
        b_test = b"test"
        sha = hashlib.sha256(b_test).hexdigest()
        req = ["tools/mo2_instance_qualification.py", "config/mo2-instance.schema.json", "tools/modops.py",
               "tools/autopilot.py", "tools/toolchain.py", "tools/autonomy.py", "tools/trial_qa_native.py",
               "tools/skse_root_staging.py", "scripts/runtime/invoke-mo2tool.ps1",
               "scripts/runtime/skyrimqa.ps1", "scripts/runtime/probe-mo2vfs.ps1"]
        tree_payload = {"implementation_commit": self.doc["bindings"]["implementation_commit"],
                        "files": [{"path": f, "bytes": len(b_test), "sha256": sha} for f in req]}
        tree_sha = env["payload"](tree_payload, document=True)
        bad_doc["bindings"].update({
            "schema_sha256": sha, "mo2_tool_script_sha256": sha, "skyrim_qa_script_sha256": sha,
            "probe_script_sha256": sha, "implementation_tree_sha256": tree_sha,
        })
        orig_read = q.plain_read
        def fake_read(p, *a, **k):
            if str(p).startswith(str(self.evidence)):
                return orig_read(p, *a, **k)
            return b_test
        with mock.patch.object(q, "plain_read", side_effect=fake_read):
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q._complete_bindings(bad_doc, evidence, env["observations"]["observers"])
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "DEFENDER_EVIDENCE"))

        bad_vfs = q.seal(dict(env["vfs"], profile_lists_sha256="0" * 64))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROFILE_DRIFT"))

    def test_unknown_mo2_path_or_vfs_result_blocks_acquisition(self):
        """Test 17 (VFS half): missing/extra/unknown path, output, plugin or NXM state never qualifies."""
        env = self._vfs_valid_fixture()
        evidence = q.Evidence(env["index"])

        # Retain vfs.json: a removed set guard may not die in StopIteration.
        bad_outputs = [env["outputs"][0],
                       {"path": "unauthorized.dll", "bytes": 2,
                        "sha256": env["payload"](b"xx")}]
        bad_vfs = q.seal(dict(env["vfs"], outputs_manifest_sha256=env["payload"](bad_outputs, document=True)))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_OUTPUT_SET"))

        extra_out = [{"path": "vfs.json", "bytes": env["outputs"][0]["bytes"], "sha256": env["outputs"][0]["sha256"]},
                     {"path": "vfs.json.started", "bytes": env["outputs"][1]["bytes"], "sha256": env["outputs"][1]["sha256"]},
                     {"path": "unauthorized.dll", "bytes": 10, "sha256": env["payload"](b"0123456789")}]
        bad_vfs = q.seal(dict(env["vfs"], outputs_manifest_sha256=env["payload"](extra_out, document=True)))
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_OUTPUT_SET"))

        bad_lists = [{"path": "modlist.txt", "bytes": 10, "sha256": env["payload"](b"0123456789")}]
        bad_lists_sha = env["payload"](bad_lists, document=True)
        bad_vfs = q.seal(dict(env["vfs"], profile_lists_sha256=bad_lists_sha))
        bad_current = dict(env["current"], profile_lists_sha256=bad_lists_sha)
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], bad_current, evidence)
        self.assertEqual((caught.exception.status, caught.exception.code),
                         ("HARD_STOP", "VFS_PROFILE_LISTS"))

        for non_qual, expected_code in (("NOT_RUN", "VFS_NOT_RUN"), ("HARD_STOP", "VFS_STATUS_DRIFT")):
            receipt = q.seal(dict(env["observations"]["receipt"], vfs_status=non_qual,
                                  vfs_receipt_sha256=env["vfs"]["sha256"]))
            changed = dict(env["observations"], receipt=receipt)
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.qualify_instance(self.doc, self.doc["bindings"], changed)
            self.assertEqual((caught.exception.status, caught.exception.code),
                             ("HARD_STOP", expected_code))

        for bad_key, bad_val in (("matches", False), ("close_count", 2), ("resolved", False)):
            bad_nxm = dict(env["nxm"], **{bad_key: bad_val})
            bad_vfs = q.seal(dict(env["vfs"], nxm_record_sha256=env["payload"](bad_nxm, document=True)))
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q._vfs(q.validate_document(bad_vfs, "vfs"), env["doc"], env["current"], evidence)
            self.assertEqual((caught.exception.status, caught.exception.code),
                             ("HARD_STOP", "NXM_FIRST_EXERCISE"))

    def test_qualified_receipt_accepts_distinct_stable_snapshots(self):
        """X-2: QUALIFIED receipt accepts separate game/MO2 before/after documents
        with differing elapsed_ms; the unrelated synthetic journal/CI proof is faked."""
        env = self._vfs_valid_fixture()
        protection = env["protection"]
        self.assertNotEqual(protection["game_before"], protection["game_after"])
        self.assertNotEqual(protection["real_mo2_before"], protection["real_mo2_after"])

        # Construct a valid qualification receipt around the actual VFS and
        # protected snapshots. Unrelated full-CI and synthetic-journal proofs
        # are provided by an explicit in-memory evidence seam.
        h0, h1, h2 = ("1" * 64, "2" * 64, "3" * 64)
        test_run_sha, snapshot_sha = "4" * 64, "5" * 64
        output_sha = env["payload"](b"synthetic unit-suite output")
        mutants_sha = env["payload"]({"mutants": []}, document=True)
        required = (
            "python -B -m unittest discover -s tests -p test_modops*.py",
            "python -B scripts/test_check_public_privacy.py",
            "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/development/Test-Bounded-Native.ps1",
            "python -B -m unittest discover -s tests -p test_modops_mo2_instance.py",
            "python -B -m unittest discover -s tests -p test_modops_skse_root_staging.py",
            "powershell -NoProfile -ExecutionPolicy Bypass -File tools/Launcher/Test-Launcher.ps1",
        )
        common = {
            "run_id": self.doc["run_id"],
            "trial_id": self.doc["trial_id"],
            "operation_id": "SyntheticR4",
            "target_kind": "SYNTHETIC",
            "target_root": str(self.target),
            "target_identity": "synthetic-trial",
            "bindings": self.doc["bindings"],
            "intent_sha256": "6" * 64,
            "entry_receipt_sha256": "7" * 64,
            "pre_snapshot_sha256": "8" * 64,
            "file_plan": [],
        }
        base = dict(common, sha256=h0, sequence=0, phase="PREPARED",
                    previous_sha256=None, inventory_sha256="a" * 64, owned_nodes=[])
        rolling = dict(common, sha256=h1, sequence=1, phase="ROLLBACK_STARTED",
                       previous_sha256=h0, inventory_sha256="a" * 64, owned_nodes=[])
        restored = dict(common, sha256=h2, sequence=2, phase="RESTORED",
                        previous_sha256=h1, inventory_sha256="a" * 64, owned_nodes=[])
        documents = {
            h0: base,
            h1: rolling,
            h2: restored,
            test_run_sha: {
                "implementation_commit": self.doc["bindings"]["implementation_commit"],
                "implementation_tree_sha256": self.doc["bindings"]["implementation_tree_sha256"],
                "synthetic_journal_sha256": h2,
                "suite_runs": [{"command": item, "output_sha256": output_sha} for item in required],
                "mutants_manifest_sha256": mutants_sha,
            },
            snapshot_sha: {"target_root": str(self.game)},
        }
        qual = q.seal(dict(env["observations"]["receipt"],
            status="QUALIFIED", code="S5A_QUALIFIED", exit_code=0, reason="VFS_COMPLETE",
            vfs_status="QUALIFIED", vfs_receipt_sha256=env["vfs_sha"],
            stage_status="SYNTHETIC_ONLY",
            synthetic_commit=self.doc["bindings"]["implementation_commit"],
            protection=protection, test_run_sha256=test_run_sha,
            synthetic_journal_sha256=h2, real_snapshot_receipt_sha256=snapshot_sha))
        observations = dict(env["observations"], receipt=qual, evidence=env["index"])
        real_document = q.Evidence.document

        def synthetic_document(evidence, sha, definition=None):
            if sha in documents:
                return documents[sha]
            return real_document(evidence, sha, definition)

        with (mock.patch.object(q.Evidence, "document", synthetic_document),
              mock.patch.object(q, "_complete_bindings", return_value=None),
              mock.patch.object(q, "_journal_proof", return_value=None)):
            try:
                approved = q.qualify_instance(self.doc, self.doc["bindings"], observations)
            except q.Mo2QualificationError as exc:
                self.fail("PROTECTION_DELTA: distinct stable snapshots rejected; actual code " + exc.code)
        self.assertTrue(q.protection_ok(protection, q.Evidence(env["index"])))
        self.assertEqual(approved["status"], "QUALIFIED")
        self.assertEqual(approved["code"], "S5A_QUALIFIED")
        self.assertEqual(approved["sha256"], qual["sha256"])

    def test_dispatched_receipt_with_missing_evidence_promoted_to_hard_stop(self):
        """U-2: Missing evidence on a dispatched VFS receipt is promoted to HARD_STOP."""
        env = self._vfs_valid_fixture()
        empty_evidence = q.Evidence({})
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q._checked_vfs(env["vfs"], env["doc"], env["current"], empty_evidence)
        self.assertEqual(caught.exception.status, "HARD_STOP")
        self.assertEqual(caught.exception.code, "EVIDENCE_MISSING")

        with self.assertRaises(q.Mo2QualificationError) as caught:
            q.verify_vfs_receipt(env["doc"], env["current"], env["vfs"], {})
        self.assertEqual(caught.exception.status, "HARD_STOP")
        self.assertEqual(caught.exception.code, "EVIDENCE_MISSING")

        qual_receipt = q.seal(dict(env["observations"]["receipt"],
                                   status="QUALIFIED", code="S5A_QUALIFIED", exit_code=0,
                                   vfs_status="QUALIFIED",
                                   vfs_receipt_sha256=env["vfs_sha"]))
        minimal_index = {
            env["vfs_sha"]: env["index"][env["vfs_sha"]],
            env["current"]["sha256"]: env["index"][env["current"]["sha256"]],
        }
        qual_obs = dict(env["observations"], receipt=qual_receipt, evidence=minimal_index)
        with self.assertRaises(q.Mo2QualificationError) as caught:
            q.qualify_instance(env["doc"], env["doc"]["bindings"], qual_obs)
        self.assertEqual(caught.exception.status, "HARD_STOP")
        self.assertEqual(caught.exception.code, "EVIDENCE_MISSING")

        # The public entry wrapper also escalates dispatched failures. Exercise
        # the inner validator separately so a regression from _checked_vfs to
        # _vfs is not silently masked by that outer fail-closed boundary.
        with self.assertRaises(q.Mo2QualificationError) as inner:
            q.qualify_instance.__wrapped__(env["doc"], env["doc"]["bindings"], qual_obs)
        self.assertEqual((inner.exception.status, inner.exception.code),
                         ("HARD_STOP", "EVIDENCE_MISSING"))

    def test_vfs_dispatch_refusal_families_and_limits(self):
        """U-1: dispatch() refusal families and limits under fake NativeSession."""
        env = self._vfs_valid_fixture()
        shell = Path(self.tmp) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        shell.parent.mkdir(parents=True, exist_ok=True)
        shell.write_bytes(b"synthetic-only-powershell")
        self.doc["bindings"]["powershell_executable_sha256"] = hashlib.sha256(shell.read_bytes()).hexdigest()
        doc_path = self.evidence / "vfs-input.json"
        doc_path.write_bytes(q.canonical(self.doc))
        observations = self.qualification()
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        snap = {"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}
        pins = [{"label": k, "path": str(doc_path), "size": len(doc_path.read_bytes()),
                 "sha256": hashlib.sha256(doc_path.read_bytes()).hexdigest()}
                for k in ("wrapper", "skyrim_qa", "probe", "instance_doc")]

        cases = [
            ("positive_control", None, None),
            ("extra_child", lambda rep: rep["lineage"]["members"].append({"pid": 999, "image": str(shell), "creation_filetime": "3000", "parent_pid": 100, "in_job": 1}), "VFS_UNEXPECTED_CHILD"),
            ("wrong_image", lambda rep: rep["lineage"]["members"][0].__setitem__("image", "wrong_mo2.exe"), "VFS_CHILD_IDENTITY"),
            ("wrong_time", lambda rep: rep["lineage"]["members"][0].__setitem__("creation_filetime", "99999"), "VFS_CHILD_IDENTITY"),
            ("wrong_parent", lambda rep: rep["lineage"]["members"][0].__setitem__("parent_pid", 99999), "VFS_CHILD_IDENTITY"),
            ("action_count_0", lambda rep: rep["nxm_box"].__setitem__("action_count", 0), "VFS_NXM_FIRST_EXERCISE_UNPROVEN"),
            ("action_count_2", lambda rep: rep["nxm_box"].__setitem__("action_count", 2), "VFS_NXM_FIRST_EXERCISE_UNPROVEN"),
            ("wrong_argv", lambda rep: rep.__setitem__("probe_argv", [str(shell), "-WrongArg"]), "VFS_FIXED_ARGV"),
            ("error_sidecar", "sidecar", "VFS_PROBE_ERROR_SIDECAR"),
            ("unproven_close", "close", "VFS_OWNED_OUTCOME_UNPROVEN"),
            ("protection_delta", "protection", "VFS_PROTECTION_DELTA"),
            ("wrong_mo2_image_sha", lambda rep: rep.__setitem__("mo2_image_sha256", "0" * 64), "VFS_IMAGE_BINDING"),
            ("wrong_probe_image_sha", lambda rep: rep.__setitem__("probe_image_sha256", "0" * 64), "VFS_IMAGE_BINDING"),
            ("wrong_nxm_detail", lambda rep: rep["nxm_box"]["entries"][0].__setitem__("title", "OtherTitle"), "VFS_NXM_DETAIL_UNPROVEN"),
        ]

        game_doc_before = {"target_root": str(self.game), "target_identity": "game", "entries": 5, "hashed_bytes": 100, "inventory_sha256": "a" * 64, "complete": True, "elapsed_ms": 12}
        game_doc_after = dict(game_doc_before, elapsed_ms=15)
        real_mo2_doc_before = {"target_root": str(self.target), "target_identity": "real_mo2", "entries": 10, "hashed_bytes": 500, "inventory_sha256": "b" * 64, "complete": True, "elapsed_ms": 20}
        real_mo2_doc_after = dict(real_mo2_doc_before, elapsed_ms=25)
        common_prot = {"synthetic": "unchanged"}

        for case_name, mutator, expected_code in cases:
            with self.subTest(case_name):
                for fname in ("vfs.json", "vfs.json.started", "vfs.json.error", "vfs-producer.json", "vfs-native-outcome.json"):
                    f = self.evidence / fname
                    if f.exists():
                        f.unlink()
                # A prior positive control publishes content-addressed receipts.
                # Remove only synthetic fixture evidence between U-1 subtests.
                for f in self.evidence.glob("s5a-vfs-*.json"):
                    f.unlink()

                limits_seen = {}
                self_inst = self

                class FakeNativeSession:
                    def __init__(self, session_id):
                        self.session_id = session_id
                        self.reread_bytes = 100

                    def acquire(self):
                        pass

                    def pin_inputs(self, pins, per_file_limit, total_limit, deadline_seconds):
                        pass

                    def run_producer(self, argv, cwd, environment_overrides, timeout_seconds,
                                     settle_seconds, stdout_limit, stderr_limit):
                        limits_seen["timeout_seconds"] = timeout_seconds
                        limits_seen["settle_seconds"] = settle_seconds
                        limits_seen["stdout_limit"] = stdout_limit
                        limits_seen["stderr_limit"] = stderr_limit

                        program = modops.dedicated_program_manifest(self_inst.target)
                        image = next(r["sha256"] for r in program["files"] if r["path"].casefold() == "modorganizer.exe")
                        root_id = modops.dedicated_root_id(self_inst.target)
                        sentinel = q.VFS_SENTINEL_BYTES
                        sentinel_sha = hashlib.sha256(sentinel).hexdigest()

                        probe_out = {
                            "schema": "skyrim.vfs-probe.v2",
                            "utc": "2026-01-01T00:00:00Z",
                            "pid": 200,
                            "data": str(self_inst.game / "Data"),
                            "files": {
                                "S5aProbe/sentinel.txt": {
                                    "bytes": len(sentinel),
                                    "sha256": sentinel_sha,
                                    "text": sentinel.decode("utf-8")
                                }
                            }
                        }
                        (self_inst.evidence / "vfs.json").write_bytes(q.canonical(probe_out))
                        (self_inst.evidence / "vfs.json.started").write_bytes(b"started")

                        if mutator == "sidecar":
                            (self_inst.evidence / "vfs.json.error").write_bytes(b"sidecar-error")

                        expected = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                    "-File", str(Path(q.__file__).resolve().parents[1] / "scripts/runtime/Probe-Mo2Vfs.ps1"),
                                    "-Out", str(self_inst.evidence / "vfs.json"), "-Paths", "S5aProbe/sentinel.txt",
                                    "-GameData", str(self_inst.game / "Data")]
                        import subprocess
                        expected_mo2 = [str(self_inst.target / "ModOrganizer.exe"), "-p", self_inst.profile.name,
                                        "run", str(shell), "-a", subprocess.list2cmdline(expected[1:])]

                        members = [
                            {"pid": 100, "image": str(self_inst.target / "ModOrganizer.exe"),
                             "creation_filetime": "1000", "parent_pid": 10, "in_job": 1},
                            {"pid": 200, "image": str(shell),
                             "creation_filetime": "2000", "parent_pid": 100, "in_job": 1}
                        ]
                        lineage = {
                            "members": members,
                            "events": {"settled": True, "overflow": False}
                        }
                        box = {
                            "action_count": 1,
                            "entries": [{
                                "pid": 100,
                                "title": "Failed",
                                "class": "Qt662QWindowIcon",
                                "owner_hwnd": 0,
                                "action": "WM_CLOSE",
                                "reason": "matched",
                                "applicability": {"root_kind": "dedicated", "nxmhandler_error": 2},
                                "log": {"line_sha256": "0" * 64}
                            }]
                        }
                        report = {
                            "schema": "modops.s5a-vfs-producer.v1",
                            "status": "OBSERVED_UNVERIFIED",
                            "instance_doc_sha256": pins[3]["sha256"],
                            "root_id": root_id,
                            "game_data": str(self_inst.game / "Data"),
                            "probe_argv": expected,
                            "mo2_argv": expected_mo2,
                            "mo2_pid": 100,
                            "mo2_creation_filetime": "1000",
                            "mo2_image_sha256": image,
                            "mo2_exit_code": 0,
                            "probe_pid": 200,
                            "probe_creation_filetime": "2000",
                            "probe_image_sha256": hashlib.sha256(shell.read_bytes()).hexdigest(),
                            "probe_exit_code": 0,
                            "nxm_handler_error": 2,
                            "nxm_box": box,
                            "lineage": lineage
                        }
                        if callable(mutator):
                            mutator(report)
                        (self_inst.evidence / "vfs-producer.json").write_bytes(json.dumps(report).encode("utf-8"))
                        (self_inst.target / "logs").mkdir(exist_ok=True)
                        (self_inst.target / "logs" / "mo_interface.log").write_bytes(b"[log]")
                        return {"root_exit_code": 0, "root_pid": 10}

                    def recheck_pins(self, reread, deadline_seconds):
                        return {"checked": 4, "mismatches": []}

                    def close(self):
                        closed = {"cleanup_proven": True, "job_handle_closed": True, "pins_closed": 4,
                                  "close_errors": [], "forced": False}
                        if mutator == "close":
                            closed["cleanup_proven"] = False
                        return closed

                lists = q.file_manifest(self.profile, q.LIST_NAMES)
                current = {"profile_lists_sha256": q.digest(lists)}
                orig_lookup = modops.ni_lookup

                prot_calls = [0]
                def fake_prot(d, obs):
                    prot_calls[0] += 1
                    is_after = (prot_calls[0] % 2 == 0)
                    if mutator == "protection" and is_after:
                        return {
                            "formal": dict(common_prot, inventory_sha256="1" * 64),
                            "nxm_ini": common_prot, "nxm_registry": common_prot,
                            "game": game_doc_after, "real_mo2": real_mo2_doc_after,
                        }
                    return {
                        "formal": common_prot, "nxm_ini": common_prot, "nxm_registry": common_prot,
                        "game": game_doc_after if is_after else game_doc_before,
                        "real_mo2": real_mo2_doc_after if is_after else real_mo2_doc_before,
                    }

                with mock.patch.object(q, "inspect_first_run", return_value=current), \
                     mock.patch.object(q, "_complete_bindings", return_value=None), \
                     mock.patch.object(q, "_vfs_expected_fixture", return_value=hashlib.sha256(q.VFS_SENTINEL_BYTES).hexdigest()), \
                     mock.patch.object(q, "_vfs_pin_plan", return_value=pins), \
                     mock.patch.object(q, "_vfs_protected_state", side_effect=fake_prot), \
                     mock.patch.object(modops, "ni_lookup", side_effect=lambda p: "absent" if "autopilot.stop" in str(p) else orig_lookup(p)), \
                     mock.patch.object(q.api, "ni_lookup", side_effect=lambda p: "absent" if "autopilot.stop" in str(p) else orig_lookup(p)), \
                     mock.patch.object(modops, "WINDOWS_DIR", self.tmp), \
                     mock.patch.object(q.api, "WINDOWS_DIR", self.tmp), \
                     mock.patch.object(au, "status", return_value=snap), \
                     mock.patch.object(au, "_local_appdata", return_value=self.tmp), \
                     mock.patch.object(ap, "owner_processes", return_value=[]), \
                     mock.patch("importlib.util.spec_from_file_location", return_value=mock.Mock(loader=mock.Mock(exec_module=lambda m: None))), \
                     mock.patch("importlib.util.module_from_spec", return_value=mock.Mock(NativeSession=FakeNativeSession, progression_blockers=lambda o: [])):
                    if expected_code is None:
                        res = q.run_owned_vfs_probe(doc_path, observations)
                        self.assertEqual(res["receipt"]["status"], "QUALIFIED")
                        self.assertEqual(res["receipt"]["code"], "S5A_QUALIFIED")
                    else:
                        with self.assertRaises(q.Mo2QualificationError) as caught:
                            q.run_owned_vfs_probe(doc_path, observations)
                        self.assertEqual(caught.exception.status, "HARD_STOP")
                        self.assertEqual(caught.exception.code, expected_code)
                    self.assertEqual(limits_seen["timeout_seconds"], 150)
                    self.assertEqual(limits_seen["settle_seconds"], 60)
                    self.assertEqual(limits_seen["stdout_limit"], 1 << 20)
                    self.assertEqual(limits_seen["stderr_limit"], 1 << 20)





    def test_owner_activity_guard_callback_isolation(self):
        """D-2(a): the actual passed guarded-entry activity callback must report
        the busy owner. Mutating it to false is detected at this seam, before
        any protected inventory, native child, evidence output or later failure."""
        shell = self.tmp / "System32/WindowsPowerShell/v1.0/powershell.exe"
        shell.parent.mkdir(parents=True, exist_ok=True)
        shell.write_bytes(b"synthetic-only-powershell")
        self.doc["bindings"]["powershell_executable_sha256"] = hashlib.sha256(shell.read_bytes()).hexdigest()
        doc_path = self.evidence / "r5-owner-activity.json"
        doc_path.write_bytes(q.canonical(self.doc))
        observations = self.qualification()
        au = modops.toolkit_sibling("autonomy")
        ap = modops.toolkit_sibling("autopilot")
        local = self.tmp / "r5-owner-local"
        local.mkdir(exist_ok=True)
        pins = [{"label": k, "path": str(doc_path), "size": len(doc_path.read_bytes()),
                 "sha256": hashlib.sha256(doc_path.read_bytes()).hexdigest()}
                for k in ("wrapper", "skyrim_qa", "probe", "instance_doc")]
        calls = []

        def probe_guard(*args, **kwargs):
            calls.append(1)
            self.assertTrue(kwargs["activity"](),
                            "OWNER_ACTIVE: busy observation returned false before the guarded launch")
            # The seam is contractually blocked: do not invoke the dispatch
            # callback at all, and return the recorded guarded refusal.
            return SimpleNamespace(kind="DEFER", reason="OWNER_ACTIVE"), None

        with (mock.patch.object(q, "inspect_first_run",
                                return_value={"profile_lists_sha256": "1" * 64}),
              mock.patch.object(q, "_complete_bindings", return_value=None),
              mock.patch.object(q, "_vfs_outputs_absent", return_value=None),
              mock.patch.object(q, "_vfs_expected_fixture", return_value="0" * 64),
              mock.patch.object(q, "_vfs_pin_plan", return_value=pins),
              mock.patch.object(q, "_vfs_protected_state",
                                side_effect=AssertionError("OWNER_ACTIVE: protected dispatch unexpectedly reached")) as protected,
              mock.patch.object(modops, "ni_lookup", return_value="absent"),
              mock.patch.object(modops, "WINDOWS_DIR", self.tmp),
              mock.patch.object(au, "status", return_value={"code_paths": {"observed_launch": {"honoured": True, "reason": "CLEAR"}}}),
              mock.patch.object(au, "_local_appdata", return_value=local),
              mock.patch.object(ap, "owner_processes", return_value=["owner"]) as processes,
              mock.patch.object(au, "guarded_entry", side_effect=probe_guard)):
            with self.assertRaises(q.Mo2QualificationError) as caught:
                q.run_owned_vfs_probe(doc_path, observations)
            self.assertEqual((caught.exception.status, caught.exception.code),
                             ("DEFER", "OWNER_ACTIVE"))
            self.assertEqual(calls, [1])
            protected.assert_not_called()
            processes.assert_called_once()




original_overlap = modops.dedicated_overlap

if __name__ == "__main__":
    unittest.main()
