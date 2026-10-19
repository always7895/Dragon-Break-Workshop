"""The output-folder, protected-root and formal-save-baseline guard of export-trial-localization and build-trial-localization.

The guard used to live in the retired semantic-patch module and moved into tools/trial_localization.py (MIN-2b, 2026-10-19) without
its admission-only parts. Each check below has a test that fails when the check is removed. Everything is synthetic: invented folders in
a temporary directory, protected roots injected in place of the real ones, no MO2 instance, game, profile or save.
"""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mo2fixture import modops

localization = modops.toolkit_sibling("trial_localization")


class GuardFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.mo2, self.game, self.saves, self.formal = (self.tmp / name for name in ("mo2", "game", "saves", "formal"))
        for folder in (self.mo2, self.game, self.saves, self.formal):
            folder.mkdir()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.inputs = self.tmp / "inputs"
        self.inputs.mkdir()
        for name in ("receipt.json", "candidates.json", "plan.json", "translation-rules.json"):
            (self.inputs / name).write_bytes(b"{}\n")
        self.out = self.work / "artifact"
        (self.tmp / "baseline-home").mkdir()
        self.baseline = self.tmp / "baseline-home" / "FORMAL-SAVES.json"
        self.declared = self.tmp / "declared-saves"
        self.write_baseline({"roots": [str(self.declared)]})
        environment = mock.patch.dict(os.environ, {"MODOPS_FORMAL_SAVES_BASELINE": str(self.baseline)})
        environment.start()
        self.addCleanup(environment.stop)
        patched = mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected())
        patched.start()
        self.addCleanup(patched.stop)

    def write_baseline(self, document):
        self.baseline.write_bytes(json.dumps(document).encode("utf-8"))

    def protected(self):
        return [("the target MO2 instance", self.mo2), ("the target's game folder", self.game),
                ("the game's saves and settings folder", self.saves), ("the formal saves baseline folder", self.formal)]

    def args(self, **over):
        values = dict(target_mo2=str(self.mo2), receipt=str(self.inputs / "receipt.json"), candidates=str(self.inputs / "candidates.json"),
                      plan=str(self.inputs / "plan.json"), translation_rules=str(self.inputs / "translation-rules.json"),
                      out_root=str(self.out), report=None, max_files=1000, max_hash_mib=1)
        values.update(over)
        return SimpleNamespace(**values)

    def guard(self, **over):
        args = self.args(**over)
        localization.destinations(modops, args)
        return args

    def refused(self, code, status=None, **over):
        with self.assertRaises(modops.ModopsError) as caught:
            self.guard(**over)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        if status is not None:
            self.assertEqual(caught.exception.status, status)
        return caught.exception


class OutputGuardTests(GuardFixture):
    def test_a_clean_destination_passes_and_leaves_the_guard_state_for_the_publisher(self):
        args = self.guard()
        self.assertTrue(args.audit_guarded)
        self.assertIs(args.record_overrides, False)
        self.assertEqual(len(args.audit_hash_budget), 1)
        self.assertLess(args.audit_hash_budget[0], 1 << 20)  # the one shared budget already paid for reading the baseline
        out, pins, check_output = args.semantic_guard
        self.assertEqual(out, self.out)
        self.assertTrue(pins and callable(check_output))
        self.assertIsNone(getattr(args, "write_report", None))
        self.assertFalse(self.out.exists())

    def test_the_file_and_hash_limits_are_bounded_integers(self):
        for key, bad in (("max_files", 0), ("max_files", 100_000_001), ("max_files", True), ("max_files", "10"),
                         ("max_hash_mib", 0), ("max_hash_mib", modops.NEW_PLAN_MIB + 1), ("max_hash_mib", 1.5)):
            with self.subTest(key=key, bad=bad):
                self.refused("PLAN_INPUT_INVALID", **{key: bad})
        self.guard(max_files=1, max_hash_mib=modops.NEW_PLAN_MIB)

    def test_the_output_parent_must_already_exist(self):
        self.refused("TRIAL_LOCALIZATION_OUTPUT_PARENT", out_root=str(self.work / "absent-parent" / "artifact"))

    def test_the_formal_baseline_must_declare_bounded_absolute_roots(self):
        for label, document in (("not an object", []), ("no roots key", {}), ("not a list", {"roots": "a single root as text"}), ("empty", {"roots": []}),
                                ("relative root", {"roots": ["saves"]}), ("non-string root", {"roots": [1]}),
                                ("too many roots", {"roots": [str(self.tmp / ("r%d" % i)) for i in range(513)]})):
            with self.subTest(label):
                self.write_baseline(document)
                self.refused("TRIAL_LOCALIZATION_PROTECTED_ROOTS")
        self.write_baseline({"roots": [str(self.declared)]})
        self.guard()

    def test_a_missing_baseline_file_is_a_failure_when_the_environment_names_it_and_ignored_otherwise(self):
        self.baseline.unlink()
        with self.assertRaises(FileNotFoundError):
            self.guard()  # MODOPS_FORMAL_SAVES_BASELINE names a file that is gone: never silently unprotected
        with mock.patch.dict(os.environ):
            os.environ.pop("MODOPS_FORMAL_SAVES_BASELINE")
            with mock.patch.object(modops, "FORMAL_BASELINE", self.formal / "absent.json"):
                args = self.guard()
        self.assertTrue(args.audit_guarded)

    def test_every_implicit_protected_root_is_refused_in_both_directions(self):
        for label, folder in self.protected():
            with self.subTest(label):
                self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", out_root=str(folder / "artifact"))
        reverse = self.work / "contains-the-saves"
        absent = reverse / "saves"  # an absent protected root below the new output: the reverse direction
        with mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected() + [("an absent saves root", absent)]):
            self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", out_root=str(reverse))

    def test_the_formal_roots_declared_by_the_baseline_are_protected_in_both_directions(self):
        self.declared.mkdir()
        self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", out_root=str(self.declared / "artifact"))
        below = self.work / "holds-a-declared-root"
        self.write_baseline({"roots": [str(below / "saves")]})  # the declared root does not exist yet
        self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", out_root=str(below))

    def test_an_existing_output_is_refused_without_replay_overwrite_or_cleanup(self):
        self.out.mkdir()
        (self.out / "keep.txt").write_bytes(b"kept")
        self.refused("TRIAL_LOCALIZATION_OUTPUT_EXISTS")
        self.assertEqual((self.out / "keep.txt").read_bytes(), b"kept")

    def test_the_inputs_are_kept_apart_from_the_output_in_both_directions(self):
        for key in ("receipt", "candidates", "plan", "translation_rules"):
            with self.subTest(key):
                self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", **{key: str(self.out / "input.json")})  # an input below the new output
                self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", **{key: str(self.out)})  # the very path of the new output
        self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", out_root=str(self.inputs / "artifact"), candidates=str(self.inputs))  # an input folder above the output

    def test_a_build_protects_its_source_queue_the_translated_rows_and_a_font_selection(self):
        queue = self.tmp / "queue"
        queue.mkdir()
        self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", out_root=str(queue / "artifact"), queue_root=str(queue),
                     translated=str(self.inputs / "translated.jsonl"))
        for key in ("translated", "font_selection"):
            with self.subTest(key):
                over = dict(queue_root=str(queue), translated=str(self.inputs / "translated.jsonl"))
                over[key] = str(self.out / "input.json")
                self.refused("TRIAL_LOCALIZATION_OUTPUT_PROTECTED", **over)
        args = self.guard(queue_root=str(queue), translated=str(self.inputs / "translated.jsonl"), font_selection=str(self.inputs / "font.json"))
        self.assertTrue(args.audit_guarded)

    def test_markers_and_instance_like_folders_never_host_the_output(self):
        for label, marker, code in (("an acquisition cache", modops.ACQ_CACHE_MARKER, "TRIAL_LOCALIZATION_OUTPUT_UNSAFE"),
                                    ("a Pandora tool root", modops.PANDORA_MARKER_NAME, "TRIAL_LOCALIZATION_OUTPUT_UNSAFE"),
                                    ("a generation root", modops.GENERATION_MARKER_NAME, "TRIAL_LOCALIZATION_OUTPUT_UNSAFE"),
                                    ("an MO2 folder", "ModOrganizer.ini", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET"),
                                    ("a game folder", "SkyrimSE.exe", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET")):
            with self.subTest(label):
                host = self.work / label.replace(" ", "-")
                host.mkdir()
                (host / marker).write_bytes(b"x")
                self.refused(code, out_root=str(host / "artifact"))
                self.assertEqual([p.name for p in host.iterdir()], [marker])
        host = self.work / "mo2like"
        (host / "mods").mkdir(parents=True)
        (host / "profiles").mkdir()
        self.refused("TRIAL_LOCALIZATION_OUTPUT_IN_TARGET", out_root=str(host / "artifact"))

    def test_the_resolved_ancestry_of_the_output_is_checked_when_it_differs_from_the_logical_one(self):
        # A SUBST drive (or any other alias that is not a link, which the pin chain would refuse) separates the two spellings:
        # here the logical parents of the output hold no marker and the resolved ones do.
        host = self.work / "marked-host"
        (host / "sub").mkdir(parents=True)
        (host / modops.GENERATION_MARKER_NAME).write_bytes(b"x")
        real_resolve = Path.resolve

        def resolve(path, strict=False):
            return host / "sub" / "artifact" if path == self.out else real_resolve(path, strict)
        with mock.patch.object(Path, "resolve", resolve):
            self.refused("TRIAL_LOCALIZATION_OUTPUT_UNSAFE")
        self.assertTrue(self.guard().audit_guarded)  # the same destination passes when it resolves to itself

    def test_the_logical_ancestry_of_the_output_is_checked_when_it_resolves_elsewhere(self):
        host = self.work / "marked-logical-host"
        host.mkdir()
        (host / modops.GENERATION_MARKER_NAME).write_bytes(b"x")
        clean = self.tmp / "clean-target"
        clean.mkdir()
        real_resolve = Path.resolve
        out = host / "artifact"

        def resolve(path, strict=False):
            return clean / "artifact" if path == out else real_resolve(path, strict)
        with mock.patch.object(Path, "resolve", resolve):
            self.refused("TRIAL_LOCALIZATION_OUTPUT_UNSAFE", out_root=str(out))

    def test_all_named_paths_must_share_one_namespace(self):
        def namespace(path):
            return ("unc", "share-b") if Path(path).is_relative_to(self.work) else ("local", "")
        with mock.patch.object(modops, "_plan_namespace_root", side_effect=namespace):
            self.refused("PLAN_PATH_UNSUPPORTED")

    def test_the_spellings_of_every_named_path_are_ordinary(self):
        for label in ("receipt", "candidates", "plan", "translation_rules", "out_root", "report"):
            with self.subTest(label):
                self.refused("PLAN_PATH_UNSUPPORTED", **{label: str(self.work / "x") + "."})


class ReportGuardTests(GuardFixture):
    def test_a_report_elsewhere_gets_a_writer_and_no_report_gets_none(self):
        self.assertIsNone(getattr(self.guard(), "write_report", None))
        args = self.guard(report=str(self.tmp / "reports" / "r.json"))
        self.assertTrue(callable(args.write_report))

    def test_the_report_may_not_be_the_formal_baseline_file(self):
        args = self.args(report=str(self.baseline))
        with self.assertRaises(modops.ModopsError) as caught:
            localization.destinations(modops, args)
        self.assertEqual(caught.exception.code, "TRIAL_LOCALIZATION_OUTPUT_UNSAFE")
        self.assertIn("formal baseline", str(caught.exception))
        self.assertIsNone(getattr(args, "write_report", None))

    def test_the_writer_guards_the_report_against_protected_roots_computed_afresh(self):
        reports = self.tmp / "reports"
        reports.mkdir()
        args = self.guard(report=str(reports / "r.json"))
        out = args.semantic_guard[0]
        out.mkdir()
        st = os.lstat(out)
        args.semantic_owned = (st.st_dev, st.st_ino)
        with mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected() + [("a root found later", reports)]):
            with self.assertRaises(modops.ModopsError) as caught:
                args.write_report({"status": "PASS"})
        self.assertEqual(caught.exception.code, "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET")
        self.assertFalse((reports / "r.json").exists())

    def test_the_report_may_not_lie_in_the_artifact_the_protected_roots_or_the_queue(self):
        queue = self.tmp / "queue"
        queue.mkdir()
        cases = [("in the artifact", self.out / "r.json", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET"),
                 ("in the target MO2", self.mo2 / "r.json", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET"),
                 ("in the game folder", self.game / "r.json", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET"),
                 ("in the saves folder", self.saves / "r.json", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET"),
                 ("in the source queue", queue / "r.json", "TRIAL_LOCALIZATION_OUTPUT_IN_TARGET"),
                 ("not json", self.tmp / "reports" / "r.txt", "TRIAL_LOCALIZATION_OUTPUT_UNSAFE"),
                 ("the receipt itself", self.inputs / "receipt.json", "TRIAL_LOCALIZATION_OUTPUT_UNSAFE")]
        for label, report, code in cases:
            with self.subTest(label):
                args = self.args(report=str(report), queue_root=str(queue), translated=str(self.inputs / "translated.jsonl"))
                existed = Path(report).exists()
                with self.assertRaises(modops.ModopsError) as caught:
                    localization.destinations(modops, args)
                self.assertEqual(caught.exception.code, code, str(caught.exception))
                self.assertIsNone(getattr(args, "write_report", None))
                self.assertEqual(Path(report).exists(), existed)

    def test_the_writer_checks_the_output_the_baseline_and_the_report_again_when_it_writes(self):
        report = self.tmp / "reports" / "r.json"
        report.parent.mkdir()
        args = self.guard(report=str(report))
        out, pins, check_output = args.semantic_guard
        # the publisher creates the output and records its identity; a second look then sees an owned output
        out.mkdir()
        st = os.lstat(out)
        args.semantic_owned = (st.st_dev, st.st_ino)
        args.write_report({"status": "PASS"})
        self.assertTrue(report.is_file())
        report.unlink()
        # a replaced output identity is no longer owned
        args.semantic_owned = (st.st_dev, st.st_ino + 1)
        with self.assertRaises(modops.ModopsError) as caught:
            args.write_report({"status": "PASS"})
        self.assertEqual((caught.exception.code, caught.exception.status), ("TRIAL_LOCALIZATION_OUTPUT_CHANGED", "ROLLBACK_FAILED"))
        self.assertFalse(report.exists())
        # an output that exists although nothing owns it is refused too
        del args.semantic_owned
        with self.assertRaises(modops.ModopsError) as caught:
            args.write_report({"status": "PASS"})
        self.assertEqual(caught.exception.code, "TRIAL_LOCALIZATION_OUTPUT_EXISTS")
        self.assertFalse(report.exists())

    def test_an_owned_output_that_became_a_link_with_the_same_file_id_is_refused(self):
        # An NTFS junction set in place keeps the directory's file ID, so the identity comparison alone cannot see it.
        args = self.guard()
        out, pins, check_output = args.semantic_guard
        out.mkdir()
        st = os.lstat(out)
        args.semantic_owned = (st.st_dev, st.st_ino)
        check_output()  # the owned output itself is accepted
        real_lstat = os.lstat
        shown = os.path.normcase(str(out))

        def lstat(path, *a, **kw):
            result = real_lstat(path, *a, **kw)
            if os.path.normcase(os.fspath(path).removeprefix("\\\\?\\")) == shown:
                return SimpleNamespace(st_mode=result.st_mode, st_dev=result.st_dev, st_ino=result.st_ino,
                                       st_file_attributes=getattr(result, "st_file_attributes", 0) | stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return result
        with mock.patch.object(os, "lstat", lstat):
            with self.assertRaises(modops.ModopsError) as caught:
                check_output()
        self.assertEqual((caught.exception.code, caught.exception.status), ("TRIAL_LOCALIZATION_OUTPUT_CHANGED", "ROLLBACK_FAILED"))

    def test_changed_baseline_declarations_stop_the_writer_and_the_publisher(self):
        report = self.tmp / "reports" / "r.json"
        report.parent.mkdir()
        args = self.guard(report=str(report))
        out, pins, check_output = args.semantic_guard
        check_output()
        self.write_baseline({"roots": [str(self.declared), str(self.tmp / "another-root")]})
        for call in (check_output, lambda: args.write_report({"status": "PASS"})):
            with self.assertRaises(modops.ModopsError) as caught:
                call()
            self.assertEqual((caught.exception.code, caught.exception.status), ("TRIAL_LOCALIZATION_PROTECTION_CHANGED", "ROLLBACK_FAILED"))
        self.assertFalse(report.exists())

    def test_a_baseline_that_appears_during_the_operation_stops_it(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("MODOPS_FORMAL_SAVES_BASELINE")
            absent = self.formal / "later.json"
            with mock.patch.object(modops, "FORMAL_BASELINE", absent):
                args = self.guard()
                check_output = args.semantic_guard[2]
                check_output()
                absent.write_bytes(b'{"roots": []}')
                with self.assertRaises(modops.ModopsError) as caught:
                    check_output()
        self.assertEqual((caught.exception.code, caught.exception.status), ("TRIAL_LOCALIZATION_PROTECTION_CHANGED", "ROLLBACK_FAILED"))

    def test_a_protected_folder_that_changes_identity_stops_the_publisher(self):
        args = self.guard()
        out, pins, check_output = args.semantic_guard
        check_output()
        moved = self.work.with_name("work-moved")
        self.work.rename(moved)
        self.work.mkdir()
        with self.assertRaises(modops.ModopsError):
            check_output()  # the pinned parent chain of the output is no longer the folder that was pinned


class ContextGateTests(unittest.TestCase):
    def context(self, **over):
        statuses = {"input_integrity": "PASS", "content_integrity": "PASS", "profile": "PASS", "plugin_order": "PASS",
                    "candidate_declarations": "CHECKED"}
        statuses.update(over.pop("statuses", {}))
        return {"doc": {"result": over.pop("result", "PASS"), "statuses": statuses}}

    def test_a_qualified_source_audit_passes(self):
        localization.context_ok(modops, self.context())
        localization.context_ok(modops, self.context(statuses={"content_integrity": "METADATA_REWRITTEN"}))
        localization.context_ok(modops, self.context(result="NEEDS_HUMAN"))

    def test_each_unqualified_state_needs_a_person(self):
        for label, over in (("a failed audit", {"result": "FAIL"}), ("input integrity", {"statuses": {"input_integrity": "FAIL"}}),
                            ("content integrity", {"statuses": {"content_integrity": "DRIFT"}}), ("profile", {"statuses": {"profile": "MISMATCH"}}),
                            ("plugin order", {"statuses": {"plugin_order": "MISMATCH"}}),
                            ("candidate declarations", {"statuses": {"candidate_declarations": "UNCHECKED"}})):
            with self.subTest(label), self.assertRaises(modops.ModopsError) as caught:
                localization.context_ok(modops, self.context(**over))
            self.assertEqual((caught.exception.code, caught.exception.status), ("TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED", "NEEDS_HUMAN"))


class AuditContextTests(unittest.TestCase):
    """`audit_context` runs the receipt-bound source audit and then holds its result to `context_ok` and to the stability of the
    observations; the nested audit is mocked, so each refusal below depends on exactly one line of `audit_context`."""

    def setUp(self):
        self.outer = modops.StageReport("export-trial-localization")
        modops._REPORTS.append(self.outer)
        self.addCleanup(lambda: modops._REPORTS.remove(self.outer))

    def context(self, *, invalidated=False, **statuses):
        values = {"input_integrity": "PASS", "content_integrity": "PASS", "profile": "PASS", "plugin_order": "PASS",
                  "candidate_declarations": "CHECKED"} | statuses
        doc = {"result": "NEEDS_HUMAN", "statuses": values}
        if invalidated:
            doc["invalidated"] = True
        return {"doc": doc}

    def run_audit(self, context, nested_note=None):
        def audit_run(args, capture=False):
            self.assertTrue(capture)
            if nested_note:
                nested_note(modops.report())  # the nested report is the top of the stack while the audit runs
            return context
        with mock.patch.object(modops, "audit_run", audit_run):
            return localization.audit_context(modops, SimpleNamespace())

    def test_a_qualified_audit_returns_its_context_and_records_the_nested_report(self):
        context = self.context()
        returned = self.run_audit(context, lambda nested: nested.human("AUDIT_TEST", "a person looks at the open findings"))
        self.assertIs(returned, context)
        section = self.outer.sections["localization_source_audit"]
        self.assertEqual((section["stage"], section["status"]), ("audit-new-trial", "NEEDS_HUMAN"))
        self.assertEqual(modops._REPORTS, [self.outer])

    def test_an_unqualified_audit_needs_a_person_even_while_the_nested_report_only_asks_for_one(self):
        for label, statuses in (("declarations", {"candidate_declarations": "UNCHECKED"}), ("plugin order", {"plugin_order": "MISMATCH"}),
                                ("profile", {"profile": "MISMATCH"}), ("input integrity", {"input_integrity": "FAIL"})):
            with self.subTest(label), self.assertRaises(modops.ModopsError) as caught:
                self.run_audit(self.context(**statuses), lambda nested: nested.human("AUDIT_TEST", "a person looks"))
            self.assertEqual((caught.exception.code, caught.exception.status), ("TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED", "NEEDS_HUMAN"))
            self.assertEqual(modops._REPORTS, [self.outer])

    def test_unstable_source_observations_stop_the_run(self):
        notes = (("a failed nested audit", lambda nested: nested.add("AUDIT_TEST", "error", "s", "d")),
                 ("a deferred nested audit", lambda nested: nested.add("AUDIT_TEST", "warn", "s", "d", escalate="DEFER")),
                 ("a nested audit that could not roll back", lambda nested: nested.add("AUDIT_TEST", "error", "s", "d", escalate="ROLLBACK_FAILED")))
        for label, note in notes:
            with self.subTest(label), self.assertRaises(modops.ModopsError) as caught:
                self.run_audit(self.context(), note)
            self.assertEqual(caught.exception.code, "TRIAL_LOCALIZATION_SOURCE_UNSTABLE")
        with self.subTest("an invalidated audit document"), self.assertRaises(modops.ModopsError) as caught:
            self.run_audit(self.context(invalidated=True))
        self.assertEqual(caught.exception.code, "TRIAL_LOCALIZATION_SOURCE_UNSTABLE")


if __name__ == "__main__":
    unittest.main()
