"""S2b: immutable inventory, refusal-before-write and scan-before-execute."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from test_modops_toolchain import ROOT, RUN, SYN, StandIn, synthetic_manifest, tree, tc, modops


def clean_scan():
    return {"exit_code": 0, "reason": "PASS", "root_exited": True, "tree_clean": True,
            "post_exit": "POST_EXIT_EMPTY", "signature_before": "1.2.3.4", "signature_after": "1.2.3.4",
            "threats": [], "stdout_sha256": hashlib.sha256(b"clean").hexdigest(), "stdout_utf8_valid": True}


def scan_receipt(entry, root):
    source = Path(root).parent / (".7zip-stage-" + "0" * 32)
    shell, _ = tc._defender_environment(root)
    evidence = {"sidecar_sha256": tc.SUPPLY_CHAIN_SHA256}
    for key, scanned in (("sources", source), ("outputs", source / "work")):
        evidence[key] = {
            "files": [{k: r[k] for k in ("file", "bytes", "sha256")} for r in sorted(entry[key], key=lambda r: r["file"])],
            "result": clean_scan(),
            "wrapper": {"path": "scripts/development/Defender-Scan.ps1",
                        "sha256": hashlib.sha256((ROOT / "scripts/development/Defender-Scan.ps1").read_bytes()).hexdigest()},
            "argv": [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                     str(ROOT / "scripts/development/Defender-Scan.ps1"), "-Path", str(scanned)],
            "environment_keys": sorted(("SystemRoot", "windir", "SystemDrive", "ProgramFiles", "ProgramData",
                                        "ALLUSERSPROFILE", "TEMP", "TMP", "USERPROFILE"))}
    return {"supply_chain": evidence}


class SupplyTests(unittest.TestCase):
    def setUp(self):
        self.base = tc.load_baseline()
        self.doc = json.loads((ROOT / tc.SUPPLY_CHAIN_PATH).read_bytes())

    def refuse(self, code, doc):
        with self.assertRaises(tc.ToolchainError) as caught:
            tc.validate_supply_chain(doc, self.base)
        self.assertEqual(caught.exception.code, code)

    def test_baseline_sidecar_binds_immutable_baseline_digest(self):
        self.assertEqual(tc.supply_chain_gate(self.base), self.doc)
        self.assertEqual(self.doc["baseline_sha256"], hashlib.sha256((ROOT / tc.BASELINE_PATH).read_bytes()).hexdigest())
        self.doc["baseline_sha256"] = "0" * 64
        self.refuse("TOOLCHAIN_SUPPLY_BASELINE_MISMATCH", self.doc)
        with mock.patch.object(tc, "_read_plain", return_value=b"{}"), self.assertRaises(tc.ToolchainError) as caught:
            tc.supply_chain_gate(self.base)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SUPPLY_NOT_FIXED")

    def test_transitive_tool_dependencies_are_in_bill_of_materials(self):
        graph = {r["id"]: r["dependencies"] for r in self.doc["components"]}
        self.assertEqual(graph["7z.exe"], ["7z.dll"])
        self.assertEqual(set(graph["7z.dll"]), {"rar", "lzfse", "zstd", "xxh64"})
        for ident in graph:
            changed = copy.deepcopy(self.doc)
            changed["components"] = [r for r in changed["components"] if r["id"] != ident]
            with self.subTest(missing=ident):
                self.refuse("TOOLCHAIN_SUPPLY_DEPENDENCY", changed)
        for dep in ("missing", "7z.exe"):
            changed = copy.deepcopy(self.doc)
            changed["components"][-1]["dependencies"] = [dep]
            self.refuse("TOOLCHAIN_SUPPLY_DEPENDENCY", changed)

    def test_license_and_binary_redistribution_are_separate_fields(self):
        tc.validate_supply_chain(self.doc, self.base)
        self.doc["components"][0]["binary_redistribution"] = "ALLOW"
        self.refuse("TOOLCHAIN_SUPPLY_REDISTRIBUTION", self.doc)

    def test_hash_does_not_imply_signature_or_permission(self):
        for field, value, code in (("provenance", "UNKNOWN", "TOOLCHAIN_SUPPLY_PROVENANCE"),
                                    ("signing", "HASH_VERIFIED", "TOOLCHAIN_SUPPLY_PROVENANCE")):
            changed = copy.deepcopy(self.doc)
            changed["components"][0][field] = value
            self.refuse(code, changed)
        self.doc["assurance"]["authenticity"] = "SHA256_AUTHENTICATED"
        self.refuse("TOOLCHAIN_SUPPLY_INVALID", self.doc)

    def test_unresolved_dependency_license_blocks_tool(self):
        for field in ("local_use", "applicability", "id"):
            changed = copy.deepcopy(self.doc)
            changed["components"][-1]["license"][field] = "UNKNOWN"
            self.refuse("TOOLCHAIN_SUPPLY_LICENSE", changed)

    def test_closed_schema_identity_runtime_and_adapter_refusals(self):
        for mutate, code in ((lambda d: d.update(extra=True), "TOOLCHAIN_SUPPLY_INVALID"),
                             (lambda d: d["components"][0].update(sha256="0" * 64), "TOOLCHAIN_SUPPLY_IDENTITY"),
                             (lambda d: d["supported_runtime"].update(os="Linux"), "TOOLCHAIN_SUPPLY_RUNTIME"),
                             (lambda d: d["tools"][0].update(adapter="shell"), "TOOLCHAIN_SUPPLY_ADAPTER")):
            changed = copy.deepcopy(self.doc)
            mutate(changed)
            self.refuse(code, changed)

    def test_unknown_sibling_cannot_be_loaded(self):
        with self.assertRaises(tc.ToolchainError) as caught:
            tc._local_module("outside")
        self.assertEqual(caught.exception.code, "TOOLCHAIN_MODULE_INVALID")

    def test_license_refusal_precedes_parent_creation_or_child(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP")) as folder:
            target = Path(folder) / "tools" / "7zip"
            self.doc["components"][-1]["license"]["local_use"] = "UNKNOWN"
            with mock.patch.object(tc, "supply_chain_gate", side_effect=lambda m: tc.validate_supply_chain(self.doc, m)):
                with mock.patch.object(modops, "run_cli") as child, self.assertRaises(tc.ToolchainError) as caught:
                    tc.provision_baseline(modops, self.base, target, before_mutation=lambda: None, run_id=RUN)
            self.assertEqual(caught.exception.code, "TOOLCHAIN_SUPPLY_LICENSE")
            child.assert_not_called()
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_capacity_refusal_precedes_parent_creation_or_child(self):
        pp = tc._local_module("path_preflight")
        from test_modops_path_preflight import facts
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP")) as folder:
            target = Path(folder) / "tools" / "7zip"
            with mock.patch.object(pp, "inspect_path", return_value=facts(free=1)), mock.patch.object(modops, "run_cli") as child:
                with self.assertRaises(tc.ToolchainError) as caught:
                    tc.provision_baseline(modops, self.base, target, before_mutation=lambda: None, run_id=RUN)
            self.assertEqual(caught.exception.code, "TOOLCHAIN_PATH_CAPACITY_INSUFFICIENT")
            child.assert_not_called()
            self.assertEqual(list(Path(folder).iterdir()), [])


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="s2b-scan-", dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP"))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.manifest = synthetic_manifest()
        self.entry = self.manifest["tools"][0]
        self.api = StandIn(self.manifest)
        self.stage = self.tmp / "source"
        self.stage.mkdir()
        for row in self.entry["sources"]:
            (self.stage / row["file"]).write_bytes(SYN[row["file"]])

    def scan(self, record=None, code=0, raw=None):
        self.api.run_result = (code, raw if raw is not None else json.dumps(record if record is not None else clean_scan()).encode())
        return tc.scan_tool_files(self.api, self.stage, self.entry["sources"])

    def test_scratch_setup_failure_retains_exact_handoff_without_starting_scan(self):
        before = tree(self.stage)
        with mock.patch.object(tc.os, "mkdir", side_effect=PermissionError("scratch setup")):
            with self.assertRaises(tc.ToolchainError) as caught:
                self.scan()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        handoff = caught.exception.record
        self.assertEqual(handoff["scan_error_code"], "SCRATCH_SETUP_FAILED")
        self.assertEqual(handoff["scan_result"], {"reason": "SCRATCH_SETUP_FAILED"})
        self.assertEqual(handoff["scan_error_details"], {"original_code": "TOOLCHAIN_WORKDIR_INVALID"})
        self.assertEqual(handoff["files"], [{k: r[k] for k in ("file", "bytes", "sha256")}
                                            for r in sorted(self.entry["sources"], key=lambda r: r["file"])])
        self.assertIsNone(handoff["wrapper_exit_code"])
        self.assertIsNone(handoff["argv"])
        self.assertEqual(handoff["environment_keys"], [])
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.stage), before)

    def test_partial_scratch_mkdir_failure_is_normalized_and_retained(self):
        before = tree(self.stage)
        original = os.mkdir
        def fail_profile(path, *args, **kwargs):
            if Path(path).name == "AppData":
                raise PermissionError("profile setup")
            return original(path, *args, **kwargs)
        with mock.patch.object(tc.os, "mkdir", side_effect=fail_profile):
            with self.assertRaises(tc.ToolchainError) as caught:
                self.scan()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        self.assertEqual(caught.exception.record["scan_error_code"], "SCRATCH_SETUP_FAILED")
        self.assertEqual(caught.exception.record["scan_error_details"], {"original_code": "PermissionError"})
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.stage), before)
        retained = [p for p in self.tmp.iterdir() if p.name.startswith("work-defender-scan-")]
        self.assertEqual(len(retained), 1)
        self.assertEqual({p.name for p in retained[0].iterdir()}, {tc.WORK_MARKER})

    def test_receipt_survives_toolkit_relocation_but_refuses_changed_wrapper_bytes(self):
        relative = Path("scripts/development/Defender-Scan.ps1")
        original_bytes = (ROOT / relative).read_bytes()
        old, new = self.tmp / "app-old", self.tmp / "app-new"
        for toolkit in (old, new):
            (toolkit / "tools").mkdir(parents=True)
            (toolkit / relative).parent.mkdir(parents=True)
            (toolkit / relative).write_bytes(original_bytes)
        source = self.tmp / (".7zip-stage-" + "0" * 32)
        source.mkdir()
        for row in self.entry["sources"]:
            (source / row["file"]).write_bytes(SYN[row["file"]])
        self.api.run_result = (0, json.dumps(clean_scan()).encode())
        evidence = {"sidecar_sha256": tc.SUPPLY_CHAIN_SHA256}
        with mock.patch.object(tc, "__file__", str(old / "tools/toolchain.py")):
            evidence["sources"] = tc.scan_tool_files(self.api, source, self.entry["sources"])
            work = source / "work"
            work.mkdir()
            for row in self.entry["outputs"]:
                (work / row["file"]).write_bytes(SYN[row["file"]])
            evidence["outputs"] = tc.scan_tool_files(self.api, work, self.entry["outputs"])
        (self.stage / "receipt.json").write_text(json.dumps({"supply_chain": evidence}), encoding="utf-8")
        shutil.rmtree(old)
        with mock.patch.object(tc, "__file__", str(new / "tools/toolchain.py")):
            self.assertEqual(tc.scan_evidence_gate(self.entry, self.stage), evidence)
            self.assertEqual(evidence["sources"]["argv"][6], str(old / relative))
            (new / relative).write_bytes(original_bytes + b"\n# different wrapper bytes\n")
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.scan_evidence_gate(self.entry, self.stage)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")

    def test_scan_evidence_records_the_actual_dispatch_and_closed_environment(self):
        evidence = self.scan()
        call = self.api.run_calls[-1]
        self.assertEqual(evidence["argv"], call["argv"])
        self.assertEqual(evidence["environment_keys"], sorted(call["env"]))
        self.assertEqual(evidence["wrapper"], {"path": "scripts/development/Defender-Scan.ps1",
            "sha256": hashlib.sha256((ROOT / "scripts/development/Defender-Scan.ps1").read_bytes()).hexdigest()})
        self.assertEqual(evidence["environment_keys"], scan_receipt(self.entry, self.stage)["supply_chain"]["sources"]["environment_keys"])

    def test_receipt_refuses_missing_or_changed_scan_dispatch_metadata(self):
        valid = scan_receipt(self.entry, self.stage)
        mutations = (
            lambda r: r.pop("argv"),
            lambda r: r.pop("environment_keys"),
            lambda r: r.pop("wrapper"),
            lambda r: r["wrapper"].__setitem__("path", "scripts/development/Other.ps1"),
            lambda r: r["wrapper"].__setitem__("sha256", "0" * 64),
            lambda r: r["argv"].__setitem__(0, str(self.tmp / "other.exe")),
            lambda r: r["argv"].__setitem__(4, "Unrestricted"),
            lambda r: r["argv"].__setitem__(6, str(self.tmp / "other.ps1")),
            lambda r: r["argv"].__setitem__(-1, str(self.tmp / "unrelated")),
            lambda r: r["argv"].append("-Extra"),
            lambda r: r["environment_keys"].append("PATH"),
            lambda r: r["environment_keys"].remove("ALLUSERSPROFILE"))
        for key in ("sources", "outputs"):
            for mutate in mutations:
                changed = copy.deepcopy(valid)
                mutate(changed["supply_chain"][key])
                (self.stage / "receipt.json").write_text(json.dumps(changed), encoding="utf-8")
                with self.subTest(key=key, mutation=mutations.index(mutate)), self.assertRaises(tc.ToolchainError) as caught:
                    tc.scan_evidence_gate(self.entry, self.stage)
                self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")

    def test_inherited_system_paths_cannot_redirect_scanner_or_its_environment(self):
        trusted_shell, trusted = tc._defender_environment(self.tmp)
        poisoned = {key: str(self.tmp / "untrusted") for key in (
            "SystemRoot", "windir", "SystemDrive", "ProgramFiles", "ProgramData", "ALLUSERSPROFILE",
            "TEMP", "TMP", "USERPROFILE", "PATH", "PSModulePath")}
        with mock.patch.dict(os.environ, poisoned, clear=True):
            self.scan()
            self.assertEqual(dict(os.environ), {key.upper(): value for key, value in poisoned.items()})
        call = self.api.run_calls[-1]
        scratch = Path(call["cwd"])
        expected = dict(trusted, TEMP=str(scratch), TMP=str(scratch), USERPROFILE=str(scratch))
        self.assertEqual(call["argv"][0], str(trusted_shell))
        self.assertEqual(call["env"], expected)
        self.assertEqual(expected["ALLUSERSPROFILE"], expected["ProgramData"])
        self.assertEqual(expected["windir"], expected["SystemRoot"])
        self.assertEqual(expected["SystemDrive"], Path(expected["SystemRoot"]).drive)
        self.assertFalse(scratch.exists())
        self.assertEqual({p.name for p in self.tmp.iterdir()}, {"source"})

    def test_unavailable_system_locations_refuse_before_process_start(self):
        with mock.patch.object(tc, "_defender_environment", side_effect=OSError("unavailable")):
            with self.assertRaises(tc.ToolchainError) as caught:
                self.scan()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        self.assertEqual(caught.exception.record["scan_error_code"], "SYSTEM_ENVIRONMENT_UNAVAILABLE")
        self.assertEqual(caught.exception.record["scan_result"], {"reason": "SYSTEM_ENVIRONMENT_UNAVAILABLE"})
        self.assertEqual(self.api.run_calls, [])

    def test_machine_directory_values_never_expand_or_accept_relative_paths(self):
        import winreg
        for value, kind in (("%SystemDrive%/ProgramData", winreg.REG_EXPAND_SZ),
                            ("%SystemDrive%/ProgramData", winreg.REG_SZ),
                            ("relative", winreg.REG_SZ), (123, winreg.REG_DWORD)):
            with self.subTest(value=value), mock.patch.object(winreg, "QueryValueEx", return_value=(value, kind)):
                with self.assertRaises(tc.ToolchainError) as caught:
                    self.scan()
            self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
            self.assertEqual(caught.exception.record["scan_error_code"], "SYSTEM_ENVIRONMENT_UNAVAILABLE")
        self.assertEqual(self.api.run_calls, [])

    def test_bounded_start_failure_retains_exact_error_and_never_retries(self):
        with mock.patch.object(self.api, "run_cli", side_effect=modops.ModopsError("TOOLCHAIN_START_FAILED", "start")) as child:
            with self.assertRaises(tc.ToolchainError) as caught:
                self.scan()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        self.assertEqual(caught.exception.record["scan_error_code"], "TOOLCHAIN_START_FAILED")
        self.assertIsNone(caught.exception.record["wrapper_exit_code"])
        self.assertIsNone(caught.exception.record["scan_result"])
        self.assertEqual(child.call_count, 1)

    def test_scanner_logs_cleanup_only_precreated_file_identities(self):
        before = tree(self.stage)
        def scan(tag, argv, stdin, cwd, env, timeout, **kwargs):
            scratch = Path(cwd)
            (scratch / "MpCmdRun.log").write_bytes(b"scan log")
            (scratch / "AppData/Local/Microsoft/Windows/PowerShell/StartupProfileData-NonInteractive").write_bytes(b"profile")
            return 0, json.dumps(clean_scan()).encode()
        with mock.patch.object(self.api, "run_cli", side_effect=scan):
            self.scan()
        self.assertEqual(tree(self.stage), before)
        self.assertEqual({p.name for p in self.tmp.iterdir()}, {"source"})

    def test_unknown_or_replaced_scanner_output_is_preserved(self):
        for mode in ("foreign", "replacement", "oversize"):
            scratch = tc._DefenderScratch(self.tmp)
            log = scratch.path / "MpCmdRun.log"
            if mode == "foreign":
                (scratch.path / "foreign").write_bytes(b"do not delete")
            elif mode == "replacement":
                log.rename(scratch.path / "original")
                log.write_bytes(b"foreign replacement")
            else:
                log.write_bytes(b"x" * ((1 << 20) + 1))
            before = tree(scratch.path)
            with self.subTest(mode=mode), self.assertRaises(tc.ToolchainError) as caught:
                scratch.discard()
            self.assertEqual(caught.exception.code, "TOOLCHAIN_ROLLBACK_RETAINED")
            self.assertEqual(tree(scratch.path), before)

    def test_defender_scan_unknown_or_failure_blocks(self):
        for patch in ({"exit_code": -1}, {"reason": "START_FAILED"}, {"tree_clean": False}, {"root_exited": False},
                      {"signature_before": None}, {"signature_after": "2.0"}, {"post_exit": "UNKNOWN"},
                      {"stdout_utf8_valid": False}, {"exit_code": False}, {"threats": ["unexpected"]}):
            record = clean_scan()
            record.update(patch)
            with self.subTest(patch=patch), self.assertRaises(tc.ToolchainError) as caught:
                self.scan(record)
            self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
            self.assertEqual(caught.exception.record["files"], [{k: r[k] for k in ("file", "bytes", "sha256")} for r in sorted(self.entry["sources"], key=lambda r: r["file"])])
        for raw in (b"{}", b"not json", b'{"exit_code":0,"exit_code":0}', b"\xff"):
            with self.subTest(raw=raw), self.assertRaises(tc.ToolchainError) as caught:
                self.scan(raw=raw)
            self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        with self.assertRaises(tc.ToolchainError) as caught:
            self.scan(code=1)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        self.assertEqual(self.scan()["result"], clean_scan())

    def test_defender_false_positive_never_disables_or_excludes_defender(self):
        before = tree(self.stage)
        record = clean_scan()
        record.update(exit_code=2, reason="NONZERO_EXIT", threats=["Example:Detection"])
        with self.assertRaises(tc.ToolchainError) as caught:
            self.scan(record)
        self.assertIn("owner/vendor", caught.exception.record["action"])
        self.assertEqual(caught.exception.record["scan_exit_code"], 2)
        self.assertEqual(caught.exception.record["scan_result"], record)
        self.assertEqual(tree(self.stage), before)
        self.assertEqual(len(self.api.run_calls), 1, "no retry or remediation process")
        argv = self.api.run_calls[0]["argv"]
        self.assertEqual(argv[1:], ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                                    str(ROOT / "scripts/development/Defender-Scan.ps1"), "-Path", str(self.stage)])

    def test_changed_scanned_byte_and_unlisted_member_refuse(self):
        def change(*args, **kw):
            (self.stage / "7zr.exe").write_bytes(b"changed")
            return 0, json.dumps(clean_scan()).encode()
        with mock.patch.object(self.api, "run_cli", side_effect=change), self.assertRaises(tc.ToolchainError) as caught:
            tc.scan_tool_files(self.api, self.stage, self.entry["sources"])
        self.assertEqual(caught.exception.code, "TOOLCHAIN_TOOL_HASH_MISMATCH")
        (self.stage / "extra").write_bytes(b"foreign")
        with self.assertRaises(tc.ToolchainError) as caught:
            self.scan()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_CONTENT")

    def test_offline_use_requires_both_scans_bound_to_current_files(self):
        receipt = scan_receipt(self.entry, self.stage)
        (self.stage / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        self.assertEqual(tc.scan_evidence_gate(self.entry, self.stage), receipt["supply_chain"])
        for key in ("sources", "outputs"):
            changed = copy.deepcopy(receipt)
            changed["supply_chain"][key]["files"][0]["sha256"] = "0" * 64
            (self.stage / "receipt.json").write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.scan_evidence_gate(self.entry, self.stage)
            self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")


class ChildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="s2b-child-", dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP"))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.manifest = synthetic_manifest()
        self.api = StandIn(self.manifest)
        self.target = self.tmp / "7zip"
        tc._take_lock(self.tmp, RUN)
        self.workspace = tc.Workspace(self.tmp, RUN)
        self.events, self.scan_results = [], [clean_scan(), clean_scan()]
        def download(url, path, size, digest):
            self.events.append("download:" + path.name)
            path.write_bytes(SYN[path.name])
        def scan(*args, **kw):
            self.events.append("scan")
            return 0, json.dumps(self.scan_results.pop(0)).encode()
        def native(argv, seconds, stage):
            self.events.append("execute")
            for name in ("7z.exe", "7z.dll", "License.txt"):
                (stage / "work" / name).write_bytes(SYN[name])
            return 0, b"synthetic extraction"
        self.api._seven_zip_download = download
        self.api.run_cli = scan
        self.api.newinstall_native = native

    def run_child(self):
        # Only identity/OS preflight are synthetic here; actual scan validation,
        # scan ordering, publication, receipt and failure preservation run intact.
        with mock.patch.object(tc, "load_baseline", return_value=self.manifest), mock.patch.object(tc, "supply_chain_gate"), \
                mock.patch.object(tc, "bootstrap_preflight"), mock.patch.object(tc.Path, "cwd", return_value=self.workspace.path):
            return tc.bootstrap_scan_first(self.api, self.target)

    def test_downloaded_bytes_scan_before_execute_and_outputs_before_publish(self):
        result = self.run_child()
        self.assertEqual(self.events, ["download:7zr.exe", "download:7z2603-x64.exe", "scan", "execute", "scan"])
        self.assertEqual(result["status"], "PROVISIONED")
        receipt = tc.scan_evidence_gate(self.manifest["tools"][0], self.target)
        self.assertEqual({r["file"] for r in receipt["sources"]["files"]}, {"7zr.exe", "7z2603-x64.exe"})
        self.assertEqual({r["file"] for r in receipt["outputs"]["files"]}, {"7z.exe", "7z.dll", "License.txt"})
        self.assertEqual(tc.verify_tool(self.manifest["tools"][0], self.target)["path"], self.target / "7z.exe")

    def test_stage_receipt_gate_refuses_before_publication(self):
        original = tc.verify_tool
        def corrupt(entry, root):
            handle = original(entry, root)
            path = Path(root) / "receipt.json"
            receipt = json.loads(path.read_bytes())
            receipt.pop("supply_chain", None)
            path.write_text(json.dumps(receipt), encoding="utf-8")
            return handle
        with mock.patch.object(tc, "verify_tool", side_effect=corrupt):
            with self.assertRaises(tc.ToolchainError) as caught:
                self.run_child()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")
        self.assertFalse(self.target.exists())

    def test_published_receipt_gate_refuses_post_rename_change(self):
        original = os.rename
        def corrupt(source, destination):
            original(source, destination)
            if Path(destination) == self.target:
                path = self.target / "receipt.json"
                receipt = json.loads(path.read_bytes())
                receipt.pop("supply_chain")
                path.write_text(json.dumps(receipt), encoding="utf-8")
        with mock.patch.object(tc.os, "rename", side_effect=corrupt):
            with self.assertRaises(tc.ToolchainError) as caught:
                self.run_child()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")
        self.assertTrue(self.target.exists(), "post-publication refusal must retain the payload")

    def test_source_scan_refuses_before_any_downloaded_native_executes(self):
        self.scan_results[0]["reason"] = "UNKNOWN"
        with self.assertRaises(tc.ToolchainError) as caught:
            self.run_child()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        self.assertNotIn("execute", self.events)
        self.assertFalse(self.target.exists())

    def test_output_scan_refuses_before_publication(self):
        self.scan_results[1]["exit_code"] = 2
        with self.assertRaises(tc.ToolchainError) as caught:
            self.run_child()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_DEFENDER_REFUSED")
        self.assertEqual(self.events.count("execute"), 1)
        self.assertFalse(self.target.exists())
        stages = list(self.tmp.glob(".7zip-stage-*"))
        self.assertEqual(len(stages), 1)
        self.assertEqual((stages[0] / "work" / "7z.exe").read_bytes(), SYN["7z.exe"])

    def test_partial_bootstrap_failure_rolls_back_only_owned_bytes(self):
        foreign = self.tmp / "unrelated"
        foreign.write_bytes(b"do not delete")
        before = tc._snapshot(self.tmp)
        self.scan_results[0]["reason"] = "UNKNOWN"
        with self.assertRaises(tc.ToolchainError):
            self.run_child()
        with self.assertRaises(tc.ToolchainError) as caught:
            tc._rollback(self.tmp, before, [], tc._identity(os.lstat(self.tmp / tc.LOCK_NAME)), self.workspace)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_ROLLBACK_RETAINED")
        self.assertEqual(foreign.read_bytes(), b"do not delete")
        self.assertTrue((self.tmp / tc.LOCK_NAME).exists())
        self.assertTrue(any(name.startswith(".7zip-stage-") for name in caught.exception.record["retained"]))

    def test_direct_child_without_owned_context_refuses_before_download(self):
        (self.tmp / tc.LOCK_NAME).unlink()
        with self.assertRaises(tc.ToolchainError) as caught:
            self.run_child()
        self.assertEqual(caught.exception.code, "TOOLCHAIN_CHILD_CONTEXT")
        self.assertEqual(self.events, [])


class AdmissionBoundaryTests(unittest.TestCase):
    """Real admission gates; only already-verified native byte identity is synthetic."""
    def setUp(self):
        # Short owned roots let these tests exercise real legacy-length admission.
        self.tmp = Path(tempfile.mkdtemp(prefix="s2b-r2-", dir=os.environ.get("TEST_TMP") or os.environ.get("RUNNER_TEMP"))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tools = self.tmp / "tools"
        self.tools.mkdir()
        self.target = self.tools / "7zip"
        self.manifest = tc.load_baseline()
        self.entry = tc.baseline_entry(self.manifest)
        self.api = StandIn(self.manifest)
        self.handle = {"path": self.target / "7z.exe", "files": []}

    def test_require_baseline_refuses_unscanned_receipt_without_mutation(self):
        self.api.publish(self.target)
        before = tree(self.tmp)
        with mock.patch.object(tc, "verify_tool", return_value=self.handle):
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.require_baseline(self.api, self.target)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.tmp), before)

    def test_run_tool_refuses_unscanned_receipt_before_run_cli(self):
        self.api.publish(self.target)
        workspace = tc.Workspace(self.tools, RUN)
        before = tree(self.tmp)
        with mock.patch.object(tc, "verify_tool", return_value=self.handle):
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.run_tool(self.api, self.entry, self.target,
                            ["l", "-slt", "-sccUTF-8", "--", str(self.target / "7z2603-x64.exe")],
                            workspace, seconds=10)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.tmp), before)

    def test_present_refuses_unscanned_receipt_without_dispatch(self):
        self.api.publish(self.target)
        before = tree(self.tmp)
        with mock.patch.object(tc, "verify_tool", return_value=self.handle):
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.provision_baseline(self.api, self.manifest, self.target, before_mutation=lambda: None, run_id=RUN)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_SCAN_EVIDENCE_INVALID")
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.tmp), before)

    def test_postprovision_unscanned_receipt_is_retained_not_accepted(self):
        with mock.patch.object(tc, "verify_tool", return_value=self.handle):
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.provision_baseline(self.api, self.manifest, self.target, before_mutation=lambda: None, run_id=RUN)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_ROLLBACK_RETAINED")
        self.assertEqual(self.api.child_calls, 1)
        self.assertTrue((self.tools / tc.LOCK_NAME).is_file())
        self.assertEqual(json.loads((self.target / "receipt.json").read_bytes()), {})

    def test_child_capacity_gate_refuses_before_stage_or_download(self):
        from test_modops_path_preflight import facts
        pp = tc._local_module("path_preflight")
        tc._take_lock(self.tools, RUN)
        workspace = tc.Workspace(self.tools, RUN)
        self.api._seven_zip_download = mock.Mock()
        self.api.newinstall_native = mock.Mock()
        before = tree(self.tmp)
        with mock.patch.object(tc.Path, "cwd", return_value=workspace.path), \
                mock.patch.object(pp, "_windows_facts", return_value=facts(free=1)):
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.bootstrap_scan_first(self.api, self.target)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_PATH_CAPACITY_INSUFFICIENT")
        self.api._seven_zip_download.assert_not_called()
        self.api.newinstall_native.assert_not_called()
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.tmp), before)

    def test_deepest_real_scanner_path_fits_admitted_utf16_boundary(self):
        from test_modops_path_preflight import facts
        pp = tc._local_module("path_preflight")
        stage = self.tools / (".7zip-stage-" + "0" * 32)
        stage.mkdir()
        scratch = tc._DefenderScratch(stage)
        units = lambda p: len(str(p).encode("utf-16-le")) // 2
        actual_suffix = max(units(p) for p in scratch.path.rglob("*")) - units(self.tools)
        parent_budget = 259 - actual_suffix
        padding = parent_budget - units(self.tmp) - 1
        self.assertGreater(padding, 0)
        parent = self.tmp / ("p" * padding)
        target = parent / "7zip"
        self.assertEqual(units(target) + tc._bootstrap_suffix_units(self.entry, target), 259)
        before = tree(self.tmp)
        with mock.patch.object(pp, "_windows_facts", return_value=facts(free=1 << 30)):
            self.assertEqual(tc.bootstrap_preflight(self.entry, target)["status"], "PASS")
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.bootstrap_preflight(self.entry, parent.with_name(parent.name + "x") / "7zip")
        self.assertEqual(caught.exception.code, "TOOLCHAIN_PATH_TOO_LONG")
        with mock.patch.object(pp, "_windows_facts", return_value=facts(free=1 << 30)):
            with self.assertRaises(tc.ToolchainError) as caught:
                tc.provision_baseline(self.api, self.manifest, parent.with_name(parent.name + "x") / "7zip",
                                      before_mutation=lambda: None, run_id=RUN)
        self.assertEqual(caught.exception.code, "TOOLCHAIN_PATH_TOO_LONG")
        self.assertEqual(self.api.run_calls, [])
        self.assertEqual(tree(self.tmp), before)
        scratch.discard()


class SelectedSupplyTests(unittest.TestCase):
    def test_selected_binary_rights_and_component_provenance_are_independent(self):
        from test_modops_plan_seal import fixture_tool, H
        original = {"schema": "modops.selected-tools.v1", "revision": 1, "baseline_sha256": tc.BASELINE_MANIFEST_SHA256,
                    "tools": [fixture_tool(H)], "platform": []}
        cases = (("license", "binary_redistribution", "UNKNOWN", "SELECTED_REDISTRIBUTION"),
                 ("license", "applicability", "SOURCE_ONLY", "SELECTED_LICENSE"),
                 (None, "provenance", "UNKNOWN", "SELECTED_PROVENANCE"),
                 (None, "signing", "HASH_AUTHENTICATED", "SELECTED_PROVENANCE"),
                 (None, "supported_runtime", {}, "SELECTED_RUNTIME"))
        for group, key, value, code in cases:
            doc = copy.deepcopy(original)
            component = doc["tools"][0]["components"][1]
            (component[group] if group else component)[key] = value
            with self.subTest(key=key), self.assertRaises(tc.ToolchainError) as caught:
                tc.validate_selected_manifest(doc)
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
