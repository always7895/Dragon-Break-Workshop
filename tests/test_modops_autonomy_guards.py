"""S31B-CODE-REVIEW regressions: ordinary-path preflight, v1 budgets and closed consumers.
All files and MO2 instances are synthetic; no network or live installation is used.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mo2fixture import make_mo2, modops, run
import test_modops_newaudit as audit_fixture
from test_modops_newplan import tree


class ExportGuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.mo2 = make_mo2(self.root, profiles={"Fresh": {"modlist": "# empty\n"}})
        self.report = self.root / "report.json"
        self.out = self.root / "catalog.json"

    def args(self, report=None):
        return SimpleNamespace(mo2=str(self.mo2), profile="Fresh", rules=None,
                               report=str(report or self.report), out=str(self.out))

    def argv(self, report=None, profile="Fresh"):
        return ["--mo2", str(self.mo2), "--report", str(report or self.report), "catalog-export",
                "--profile", profile, "--out", str(self.out)]

    @unittest.skipUnless(os.name == "nt", "Windows path spellings")
    def test_trailing_dot_report_in_either_marked_root_never_installs_writer(self):
        for marker in (modops.PANDORA_MARKER_NAME, modops.GENERATION_MARKER_NAME):
            with self.subTest(marker=marker):
                root = self.root / ("root-" + marker)
                root.mkdir()
                (root / marker).write_bytes(b"synthetic marker\n")
                report = root / "out.json."
                args = self.args(report)
                before = tree(self.root)
                with self.assertRaises(modops.ModopsError) as raised:
                    modops.catalog_export_destinations(args)
                self.assertEqual(raised.exception.code, "PLAN_PATH_UNSUPPORTED")
                self.assertIsNone(args.write_report)
                errors = []
                original = modops.StageReport.record_error
                def record(stage, exc):
                    errors.append(exc.code)
                    return original(stage, exc)
                with mock.patch.object(modops.StageReport, "record_error", record), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(run(self.argv(report)), 1)
                self.assertEqual(errors, ["PLAN_PATH_UNSUPPORTED"])
                self.assertEqual(tree(self.root), before)
                self.assertFalse((root / "out.json").exists())

    def test_marker_guards_run_at_authorization_and_again_at_write(self):
        for marker, code in ((modops.PANDORA_MARKER_NAME, "PANDORA_REPORT_IN_TOOL_ROOT"),
                             (modops.GENERATION_MARKER_NAME, "GENERATION_REPORT_IN_ROOT")):
            with self.subTest(marker=marker):
                root = self.root / ("root-" + marker)
                root.mkdir()
                args = self.args(root / "out.json")
                modops.catalog_export_destinations(args)
                (root / marker).write_bytes(b"synthetic marker\n")
                before = tree(self.root)
                with self.assertRaises(modops.ModopsError) as raised:
                    args.write_report({"status": "PASS"})
                self.assertEqual(raised.exception.code, code)
                with self.assertRaises(modops.ModopsError) as raised:
                    modops.catalog_export_destinations(args)
                self.assertEqual(raised.exception.code, code)
                self.assertIsNone(args.write_report)
                self.assertEqual(tree(self.root), before)

    def test_missing_profile_uses_legacy_fail_report_path(self):
        # The legacy command rethrows an I/O exception, but main still writes its FAIL report.
        with self.assertRaises(FileNotFoundError):
            run(self.argv(profile="Missing"))
        rep = json.loads(self.report.read_bytes())
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual([f["code"] for f in rep["findings"]], ["UNHANDLED"])
        self.assertFalse(self.out.exists())

    def test_malformed_modlist_uses_legacy_fail_report_path(self):
        (self.mo2 / "profiles/Fresh/modlist.txt").write_bytes(b"\xff")
        with self.assertRaises(UnicodeDecodeError):
            run(self.argv())
        rep = json.loads(self.report.read_bytes())
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual([f["code"] for f in rep["findings"]], ["UNHANDLED"])
        self.assertFalse(self.out.exists())

    def test_missing_rules_uses_normal_reported_failure(self):
        argv = self.argv()
        argv[:0] = ["--rules", str(self.root / "missing-rules.json")]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run(argv), 1)
        rep = json.loads(self.report.read_bytes())
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual([f["code"] for f in rep["findings"]], ["RULES_MISSING"])

    def test_v1_nm_folder_without_receipt_can_be_exported(self):
        name = "Ordinary v1 mod -nm-0123456789ab"
        (self.mo2 / "mods" / name).mkdir()
        (self.mo2 / "profiles/Fresh/modlist.txt").write_text("+" + name + "\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.argv()), 0)
        self.assertEqual(json.loads(self.report.read_bytes())["status"], "PASS")
        self.assertEqual(json.loads(self.out.read_bytes())["entries"][0]["name"], name)
        receipt = self.mo2 / "modops/new-installs/0123456789ab/receipt.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_bytes(b"not a receipt")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.argv()), 0)
        self.assertEqual(json.loads(self.report.read_bytes())["status"], "PASS")


@unittest.skipUnless(os.name == "nt", "Windows path spellings/namespaces")
class InputPathTests(unittest.TestCase):
    def test_all_schema_dispatch_inputs_are_checked_before_any_open_or_read(self):
        local = Path.cwd() / "synthetic-autonomy-path-check"
        args = SimpleNamespace(**{label: str(local / (label + ".json")) for label in
                               ("report", "out", "target_mo2", "candidates", "request", "hardware", "facts", "sources",
                                "plan", "manifest", "cache", "receipt")},
                               admission=None, local=[], ini_file=[], max_files=1000, max_hash_mib=1,
                               max_container_compare_mib=256)
        guards = (modops.new_plan_destinations, modops.acquire_destinations,
                  modops.install_destinations, modops.audit_destinations)
        # Do not let namespace resolution itself contact a real share. Spelling checks are real.
        def namespace(path):
            return ("unc", r"\\otherhost\share") if str(path).startswith(r"\\otherhost\share") else ("local", "")
        for guard in guards:
            for label in ("candidates", "request", "facts", "sources"):
                for path in (r"\\otherhost\share\c.json", r"\\.\pipe\modops-test"):
                    with self.subTest(guard=guard.__name__, label=label, path=path), \
                            mock.patch.object(modops, "_plan_namespace_root", side_effect=namespace), \
                            mock.patch.object(modops, "open", create=True, side_effect=AssertionError("input opened")) as opened, \
                            mock.patch.object(Path, "read_bytes", side_effect=AssertionError("input read")) as read_bytes, \
                            mock.patch.object(modops, "audit_read", side_effect=AssertionError("audit read")) as audit_read, \
                            mock.patch.object(modops, "automated_input_bytes", side_effect=AssertionError("schema read")) as schema_read:
                        changed = SimpleNamespace(**(vars(args) | {label: path}))
                        with self.assertRaises(modops.ModopsError) as raised:
                            guard(changed)
                        self.assertEqual(raised.exception.code, "PLAN_PATH_UNSUPPORTED")
                        for operation in (opened, read_bytes, audit_read, schema_read):
                            operation.assert_not_called()
                        self.assertFalse(getattr(changed, "write_report", None))

    def test_all_consumer_paths_are_checked_before_automated_refusal_reads(self):
        local = Path.cwd() / "synthetic-autonomy-consumer-path-check"
        review = ("report", "out", "target_mo2", "candidates", "review", "evidence_root")
        prepare = ("report", "out", "target_mo2", "candidates", "provenance_index", "evidence_out", "research")
        audit = ("report", "target_mo2", "receipt", "plan", "candidates", "admission", "request", "facts", "sources")
        artifact = ("report", "target_mo2", "receipt", "plan", "candidates", "admission", "out_root")
        cases = (
            (modops.candidate_review_destinations, review, {"prepare": False}, {}),
            (modops.candidate_review_destinations, prepare, {"prepare": True}, {}),
            (modops.cmd_prepare_candidate_review, prepare, {"prepare": True}, {}),
            (modops.composition_destinations, ("report", "out", "target_mo2", "base", "addon", "request"), {}, {}),
            (modops.lifecycle_destinations, ("report", "out", "target_mo2", "before", "after", "request"), {}, {}),
            (modops.lifecycle_trial_destinations,
             ("report", "out", "target_mo2", "before", "after", "lifecycle_request", "request", "catalogue_out"),
             {"namespace": "trial"}, {}),
            (modops.semantic_patch_destinations, artifact + ("patch_rules",), {}, {}),
            (modops.trial_localization_destinations, artifact + ("translation_rules", "font_selection"), {}, {}),
            (modops.trial_localization_destinations,
             artifact + ("translation_rules", "font_selection", "queue_root", "translated"), {}, {}),
            (modops.artifact_admission_destinations, artifact + ("artifact_root", "review", "request"),
             {"namespace": "trial"}, {}),
            (modops.audit_run_mapped, audit, {"audit_guarded": False}, {"capture": True}),
            (modops.audit_run_mapped, audit, {"audit_guarded": True}, {"capture": True}),
        )
        # Namespace classification is synthetic so the test cannot contact a share; spelling checks stay real.
        def namespace(path):
            return ("unc", r"\\otherhost\share") if str(path).startswith(r"\\otherhost\share") else ("local", "")
        for guard, labels, options, kwargs in cases:
            args = {label: str(local / (label + ".json")) for label in labels}
            args.update(max_files=1000, max_hash_mib=1, max_container_compare_mib=256, **options)
            for label in labels:
                for path in (r"\\otherhost\share\c.json", r"\\.\pipe\modops-test"):
                    with self.subTest(guard=guard.__name__, options=options, labels=labels, label=label, path=path), \
                            mock.patch.object(modops, "_plan_namespace_root", side_effect=namespace), \
                            mock.patch.object(modops, "open", create=True, side_effect=AssertionError("input opened")) as opened, \
                            mock.patch.object(Path, "read_bytes", side_effect=AssertionError("input read")) as read_bytes, \
                            mock.patch.object(modops, "plan_input", side_effect=AssertionError("input parsed")) as plan_input:
                        changed = SimpleNamespace(**(args | {label: path}))
                        with self.assertRaises(modops.ModopsError) as raised:
                            guard(changed, **kwargs)
                        self.assertEqual(raised.exception.code, "PLAN_PATH_UNSUPPORTED")
                        for operation in (opened, read_bytes, plan_input):
                            operation.assert_not_called()
                        for writer in ("write_report", "write_out", "write_catalogue"):
                            self.assertFalse(getattr(changed, writer, None))


class ConsumerRefusalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_receipts_above_planner_limit_still_refuse_as_automated(self):
        path = self.root / "receipt.json"
        data = b'{"review":{"kind":"automated-policy","trial_only":true}}'
        path.write_bytes(data + b" " * (modops.NEW_PLAN_INPUT_LIMIT + 1 - len(data)))
        self.assertGreater(path.stat().st_size, modops.NEW_PLAN_INPUT_LIMIT)
        self.assertLess(path.stat().st_size, modops.NI_JOURNAL_LIMIT)
        args = SimpleNamespace(receipt=str(path))
        with mock.patch.object(modops, "plan_input", wraps=modops.plan_input) as reader, \
                self.assertRaises(modops.ModopsError) as raised:
            modops.audit_run_mapped(args, capture=True)
        self.assertEqual(raised.exception.code, "AUTOMATED_CATALOGUE_NOT_ADMISSIBLE")
        self.assertEqual(reader.call_args.kwargs["limit"], modops.NI_JOURNAL_LIMIT)

    def test_unreadable_or_malformed_inputs_fail_closed_before_continuation(self):
        for label in ("candidates", "receipt"):
            for content in (None, b"not JSON"):
                with self.subTest(label=label, content=content):
                    path = self.root / (label + ".json")
                    if content is not None:
                        path.write_bytes(content)
                    args = SimpleNamespace(**{label: str(path)})
                    with mock.patch.object(modops, "audit_destinations", side_effect=AssertionError("continued")) as downstream, \
                            self.assertRaises(modops.ModopsError) as raised:
                        modops.audit_run_mapped(args, capture=True)
                    self.assertEqual(raised.exception.code, "PLAN_INPUT_INVALID")
                    downstream.assert_not_called()


class AuditBudgetTests(audit_fixture.AuditFixture):
    def test_v1_schema_and_receipt_probes_do_not_spend_shared_budget(self):
        self.installed()
        path = self.dir / "c.json"
        raw = path.read_bytes()
        path.write_bytes(raw + b" " * ((600 << 10) - len(raw)))
        args = SimpleNamespace(candidates=str(path), target_mo2=str(self.mo2), receipt=str(self.receipt),
                               admission=None, request=None, facts=None, sources=None)
        hashes = [1 << 20]
        with mock.patch.object(modops, "report", return_value=modops.StageReport("probe")):
            inputs, _ = modops.automated_audit_context(args, hashes)
        self.assertEqual(inputs, [])
        self.assertEqual(hashes, [(1 << 20) - (self.mo2 / "ModOrganizer.ini").stat().st_size])
        # The review's 600 KiB catalogue + ~350 KiB remaining reads still fit after dispatch.
        self.assertGreater(hashes[0], (600 + 350) << 10)

    def test_v1_full_audit_near_one_mib_retains_its_original_budget(self):
        archives = dict(self.archives)
        name, files = archives["ex.lib"]
        archives["ex.lib"] = (name, dict(files, **{"Lib 1.0/textures/lib/stone.dds": b"DDS " + b"fixture" * 45000}))
        self.build(archives=archives, acquire=False)
        candidates = self.dir / "c.json"
        raw = candidates.read_bytes()
        # audit_run intentionally reads each original twice: 300 KiB yields 600 KiB charged.
        candidates.write_bytes(raw + b" " * ((300 << 10) - len(raw)))
        inputs = ["--candidates", str(candidates), "--request", str(self.dir / "r.json"),
                  "--hardware", str(self.dir / "h.json"), "--target-mo2", str(self.mo2)]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run(["plan-new-modlist", *inputs, "--out", str(self.dir / "plan.json")]), 0)
            self.assertEqual(run(["acquire-new-modlist", *inputs, "--plan", str(self.dir / "plan.json"),
                                  "--cache", str(self.dir / "cache"), "--manifest", str(self.dir / "acq.json"),
                                  "--local", str(self.dir / "downloads"), "--execute"]), 0)
        code, _, text = self.install()
        self.assertEqual(code, 0, text)
        self.receipt = self.mo2 / "modops/new-installs" / self.install_id() / "receipt.json"
        real_charge, charges = modops.audit_charge, []
        def charge(budget, count, what):
            real_charge(budget, count, what)
            charges.append((budget, count, what))
        with mock.patch.object(modops, "audit_charge", side_effect=charge):
            code, rep, text = self.audit("--max-hash-mib", "1", candidates=True)
        self.assertEqual(code, 3, text)  # existing multi-plugin semantic gap, not a hash-limit failure
        self.assertNotIn("AUDIT_LIMIT", self.codes(rep))
        self.assertEqual(rep["audit"]["statuses"]["input_integrity"], "PASS")
        self.assertEqual(rep["audit"]["statuses"]["content_integrity"], "PASS")
        shared = next(b for b, _, what in charges if what == "target ModOrganizer.ini")
        spent = sum(n for b, n, _ in charges if b is shared)
        self.assertGreater(spent, 900 << 10)
        self.assertLess(spent, 1 << 20)
        self.assertGreater(spent + candidates.stat().st_size + self.receipt.stat().st_size, 1 << 20)
        self.assertEqual(shared[0], (1 << 20) - spent)
