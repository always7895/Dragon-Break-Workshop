"""F2: a critical gate that is open stops go before the game stage (ModopsError, exit 1), is
NOT_DONE in the done report, and makes go exit != 0 even when everything else passed."""
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import modops  # noqa: E402
import modops_done  # noqa: E402
import modops_fastpath  # noqa: E402
import test_e9_done_report as e9  # noqa: E402
import test_s1h_idempotence as s1h  # noqa: E402

# The real gate functions, taken before FakeMO2.setUp patches them neutral.
REAL_GATE_FAILURES = modops.critical_gate_failures
REAL_OUTCOME = modops.critical_outcome

# One bad report per critical gate: the six gates of the F2 task.
OPEN_GATES = {
    "easynpc_failed": ("generators", {
        "modops-autogen.json": {"easynpc": {"status": "FAILED", "error": "FACE_COVERAGE_REGRESSION"}}}),
    "generator_ownership": ("generators", {
        "modops-generator-ownership.json": {"problems": ["NPC.esp differs from its receipt hash"]}}),
    "loot_fallback": ("loot", {"modops-loot.json": {"status": "FALLBACK"}}),
    "skse_dll_header": ("skse_dlls", {
        "modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "HEADER_BAD",
                                            "effective": True, "winner": "M"}]}}),
    "reference_count": ("refcount", {
        "modops-refcount.json": {"status": "FAIL", "total": 800000, "spec_count": 800000,
                                 "missing": [], "unreadable": []}}),
    "missing_masters": ("masters", {
        "modops-masters.json": {"deactivated": [], "missing_masters": [
            {"plugin": "Fill.esp", "missing": ["Gone.esp"]}]}}),
    "purple_textures": ("purple", {"modops-textures.json": {"purple_gate": "FAIL"}}),
}


class CriticalGateExit(unittest.TestCase):
    def setUp(self):
        self.h = e9.DoneReportTests("run_report")
        self.h.setUp()
        self.addCleanup(self.h.tearDown)
        self.ctx = self.h.ctx
        self.ctx.dry = False

    def prelaunch(self, overrides=None):
        """The gate go runs before the game stage, over the report files on disk."""
        self.h.write_profile(overrides)
        with mock.patch.object(modops_done, "_cs_dry_run", return_value=e9.CS_OK), \
                mock.patch.object(modops_done, "REPO_ROOT", self.h.allow_root):
            modops.require_critical_gates(self.ctx)

    def test_clean_reports_pass_every_gate_and_keep_exit_zero(self):
        self.prelaunch()
        report = self.h.run_report()
        self.assertEqual([], modops_done.critical_open(report))
        self.assertEqual(0, modops.critical_outcome(report, 0))

    def test_every_open_gate_stops_before_launch_marks_not_done_and_exits_nonzero(self):
        for name, (rid, overrides) in OPEN_GATES.items():
            with self.subTest(gate=name):
                with self.assertRaises(modops.ModopsError) as caught:
                    self.prelaunch(overrides)
                self.assertIn("game not launched", str(caught.exception))
                self.assertIn(rid, str(caught.exception))
                report = self.h.run_report(overrides)
                self.h.assert_row(report, rid, "NOT_DONE")
                self.assertEqual([rid], [r["id"] for r in modops_done.critical_open(report)])
                self.assertEqual(1, modops.critical_outcome(report, 0))
                self.assertEqual(1, modops.critical_outcome(report, 1))

    def test_a_missing_critical_report_is_open_not_passed(self):
        for name in ("modops-generator-ownership.json", "modops-skse-scan.json",
                     "modops-refcount.json", "modops-masters.json"):
            with self.subTest(report=name):
                with self.assertRaises(modops.ModopsError):
                    self.prelaunch({name: None})
                self.assertEqual(1, modops.critical_outcome(self.h.run_report({name: None}), 0))

    def easynpc(self, status, **extra):
        return {"modops-autogen.json": {"easynpc": dict({"status": status}, **extra)}}

    def test_easynpc_rejected_is_a_warning_not_a_blocker_and_failed_still_blocks(self):
        cases = (("REJECTED", {"reason": "OUTPUT_INCOMPLETE: easynpc: 3 plugins",
                               "disabled": ["EasyNPC Output"]}),
                 ("TOOL_MISSING", {"note": "EasyNPC executable not found"}))
        for status, extra in cases:
            with self.subTest(status=status):
                self.prelaunch(self.easynpc(status, **extra))  # no raise
                report = self.h.run_report(self.easynpc(status, **extra))
                row = next(r for r in report["rows"] if r["id"] == "generators")
                self.assertEqual("DONE", row["status"])
                self.assertIn(status, row["warning"])
                self.assertIn("change the plugin set" if status == "REJECTED" else "install EasyNPC",
                              row["warning"])
                self.assertEqual([], modops_done.critical_open(report))
                self.assertEqual(0, modops.critical_outcome(report, 0))
                self.assertIn("警告", report["summary_zh"])
        with self.assertRaises(modops.ModopsError):
            self.prelaunch(self.easynpc("FAILED", error="OUTPUT_INCOMPLETE: easynpc"))
        for status in ("RUNNING", "NEEDS_GENERATION", "SURPRISE"):
            with self.subTest(status=status), self.assertRaises(modops.ModopsError):
                self.prelaunch(self.easynpc(status))

    def test_the_gate_prints_the_warning_with_the_reason_and_the_owner_step(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.prelaunch(self.easynpc("REJECTED", reason="ROLLED_BACK: crash"))
        self.assertIn("[critical] WARN generators: EasyNPC REJECTED: ROLLED_BACK: crash;", out.getvalue())
        self.assertIn("change the plugin set", out.getvalue())

    def test_purple_gate_judges_the_report_taken_after_the_generators(self):
        """A purple row the generator rerun removed no longer blocks; one it left or added does."""
        for after, blocked in (("PASS", False), ("FAIL", True)):
            with self.subTest(after=after):
                self.h.write_profile({"modops-textures.json": {"purple_gate": "FAIL"}})  # before generate()

                def refreshed(ctx, entries, *, changed_mods=()):
                    self.h.write_profile({"modops-textures.json": {"purple_gate": after}})
                    return {"purple_gate": after}
                with mock.patch.object(modops, "run_texture_qa", refreshed), \
                        mock.patch.object(modops_done, "_cs_dry_run", return_value=e9.CS_OK), \
                        mock.patch.object(modops_done, "REPO_ROOT", self.h.allow_root):
                    modops.go_texture_refresh(self.ctx, [{"name": "PGPatcher Output", "kind": "generated"}])
                    if blocked:
                        with self.assertRaises(modops.ModopsError):
                            modops.require_critical_gates(self.ctx)
                    else:
                        modops.require_critical_gates(self.ctx)

    def test_texture_refresh_names_the_generated_outputs_and_skips_dry_runs(self):
        seen = []
        with mock.patch.object(modops, "run_texture_qa",
                               lambda ctx, entries, *, changed_mods=(): seen.append(list(changed_mods))):
            modops.go_texture_refresh(self.ctx, [{"name": "PGPatcher Output", "kind": "generated"},
                                                 {"name": "Plain", "kind": "nexus"}])
            self.ctx.dry = True
            modops.go_texture_refresh(self.ctx, [])
        self.assertEqual([["PGPatcher Output", "ModOps - Conflict Patch", "ModOps - CHT Fill"]], seen)

    def test_the_post_lod_gate_recounts_with_the_lod_holders_active(self):
        calls = []
        with mock.patch.object(modops, "require_valid_load_order", lambda c: calls.append("order")), \
                mock.patch.object(modops, "require_generator_ownership", lambda c: calls.append("owner")), \
                mock.patch.object(modops, "go_refcount_report", lambda c: calls.append("refs")), \
                mock.patch.object(modops, "require_critical_gates", lambda c: calls.append("gates")), \
                mock.patch.object(modops, "_lod_order_inputs", lambda c: (lambda n: False, [], lambda n: [])), \
                mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})), \
                mock.patch("modops_autogen.lod_fingerprint", lambda c: "fp"), \
                mock.patch("modops_lod.post_lod_report",
                           lambda *a, **k: {"status": "PASS", "problems": [], "fingerprint": "fp"}):
            modops._post_lod_gates(self.ctx, lambda c, fix: {"over_capacity": False})
        self.assertEqual(["order", "owner", "refs", "gates"], calls)

    def test_a_post_lod_ownership_failure_rewrites_the_gates_file_as_fail(self):
        import modops_lod

        def owner_fails(c):
            raise modops.ModopsError("generator ownership: stray output")
        with mock.patch.object(modops, "require_valid_load_order", lambda c: None),                 mock.patch.object(modops, "require_generator_ownership", owner_fails),                 mock.patch.object(modops, "_lod_order_inputs", lambda c: (lambda n: False, [], lambda n: [])),                 mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})),                 mock.patch("modops_autogen.lod_fingerprint", lambda c: "fp"),                 mock.patch("modops_lod.post_lod_report",
                           lambda *a, **k: {"status": "PASS", "problems": [], "fingerprint": "fp"}):
            with self.assertRaises(modops.ModopsError):
                modops._post_lod_gates(self.ctx, lambda c, fix: {"over_capacity": False})
        gates = modops.load_json(self.ctx.profile_dir / modops_lod.GATES_FILE)
        self.assertEqual("FAIL", gates["status"])
        self.assertTrue(any("stray output" in p for p in gates["problems"]), gates)

    def test_a_refcount_exception_leaves_a_fail_report_with_the_cause(self):
        self.h.write_profile()
        with mock.patch("modops_refcount.count_refs", side_effect=ValueError("bad plugin header")):
            report = modops.go_refcount_report(self.ctx)
        self.assertEqual("FAIL", report["status"])
        self.assertEqual("ValueError: bad plugin header", report["error"])
        self.assertEqual(report, modops.load_json(self.ctx.profile_dir / "modops-refcount.json"))
        with mock.patch.object(modops_done, "_cs_dry_run", return_value=e9.CS_OK), \
                mock.patch.object(modops_done, "REPO_ROOT", self.h.allow_root):
            rows = modops_done.critical_rows(self.ctx, go_started=None)
        row = next(r for r in rows if r["id"] == "refcount")
        self.assertEqual("NOT_DONE", row["status"])
        self.assertIn("bad plugin header", row["reason"])

    def test_dry_run_never_gates(self):
        self.ctx.dry = True
        self.assertEqual([], modops.critical_gate_failures(self.ctx))

    def test_the_gate_runs_before_the_game_stage_and_gates_the_fast_path(self):
        source = inspect.getsource(modops.run_go)
        gate = source.index("    require_critical_gates(ctx)\n    refresh_grass")
        self.assertIn("run_one_game_stage(ctx, args, entries)", source[gate:])
        self.assertIn("not open_gates", source)  # an open gate never takes the sealed fast path
        post = inspect.getsource(modops._post_lod_gates)
        self.assertLess(post.index("require_valid_load_order"), post.index("require_generator_ownership"))
        self.assertLess(post.index("require_generator_ownership"), post.index("go_refcount_report"))
        self.assertLess(post.index("go_refcount_report"), post.index("require_critical_gates"))

    def test_material_qa_is_rerun_after_the_generators_and_before_the_gates(self):
        source = inspect.getsource(modops.run_go)
        refresh = source.index("    go_texture_refresh(ctx, entries)")
        self.assertGreater(refresh, source.index("generated_changed=generate(ctx,entries)"))
        self.assertGreater(refresh, source.index("entries, synthesis_result = apply_synthesis"))
        self.assertLess(refresh, source.index("    require_critical_gates(ctx)\n    refresh_grass"))
        post = inspect.getsource(modops.post_lod_final_verify)
        refresh = post.rindex("go_texture_refresh(ctx, entries)")
        self.assertGreater(refresh, post.index("go_face_forward(ctx, entries)"))
        self.assertLess(refresh, post.rindex("_post_lod_gates(ctx, capacity_fn)"))


class GoPathWithGatesEnabled(s1h.GoIdempotenceTests):
    """run_go over the fake MO2 tree with the real gate functions (FakeMO2 patches them neutral)."""
    test_second_go_on_current_install_changes_nothing = None  # the parent's test is not repeated here

    def setUp(self):
        super().setUp()
        self.args.no_world_qa = False  # VERIFY mode: it seals the fast path receipt

    OPEN = [{"id": "purple", "criterion": "purple gate PASS", "status": "NOT_DONE",
             "evidence": "modops-textures.json", "reason": "FAIL"}]

    def real_gates(self, rows):
        return [mock.patch.object(modops, "critical_gate_failures", REAL_GATE_FAILURES),
                mock.patch.object(modops, "critical_outcome", REAL_OUTCOME),
                mock.patch.object(modops_done, "critical_rows", lambda *a, **k: list(rows))]

    def go_with(self, extra):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for patch in self.patches() + extra:
                stack.enter_context(patch)
            stack.enter_context(contextlib.redirect_stdout(out))
            try:
                code = modops.run_go(self.args)
            except modops.ModopsError as exc:
                code = exc
        return code, out.getvalue()

    def test_open_gate_stops_the_normal_path_before_the_game_stage(self):
        stage = mock.Mock(return_value=0)
        code, output = self.go_with(self.real_gates(self.OPEN) + [
            mock.patch.object(modops, "run_one_game_stage", stage)])
        self.assertIsInstance(code, modops.ModopsError)
        self.assertIn("critical gate FAIL, game not launched", str(code))
        self.assertIn("purple NOT_DONE", str(code))
        stage.assert_not_called()

    def test_open_gate_blocks_the_fast_path_and_the_fast_path_exit_follows_the_done_report(self):
        # gates neutral: the first go completes and seals the receipt (F13 blockers: test_f13_*)
        first, _ = self.go_with([mock.patch("modops_fastpath.final_blockers", lambda *a: [])])
        self.assertEqual(0, first)
        stage = mock.Mock(return_value=0)
        code, output = self.go_with(self.real_gates(self.OPEN) + [
            mock.patch.object(modops, "run_one_game_stage", stage)])
        self.assertIn("[fastpath] critical gate open (purple): full prelaunch pipeline required", output)
        self.assertNotIn("SHA-256 receipt current", output)
        self.assertIsInstance(code, modops.ModopsError)  # the full pipeline reached the same gate
        stage.assert_not_called()
        # No open gate before launch, but an open critical row in the final done report: exit 1.
        open_report = {"rows": list(self.OPEN)}
        code, output = self.go_with(self.real_gates([]) + [
            mock.patch.object(modops, "go_done_report", lambda *a, **k: open_report)])
        self.assertIn("SHA-256 receipt current", output)  # the shortcut was taken
        self.assertEqual(1, code)
        self.assertFalse((self.ctx.profile_dir / modops_fastpath.RECEIPT).exists())  # the old seal is removed


    def test_fast_path_runs_readback_and_a_fail_returns_1(self):
        first, _ = self.go_with([mock.patch("modops_fastpath.final_blockers", lambda *a: [])])
        self.assertEqual(0, first)
        readback = mock.Mock(return_value={"status": "FAIL", "differences": ["x"]})
        failed = mock.Mock()
        code, output = self.go_with(self.real_gates([]) + [
            mock.patch.object(modops, "run_one_game_stage", mock.Mock(return_value=0)),
            mock.patch.object(modops, "go_readback", readback),
            mock.patch.object(modops, "post_verify_failed", failed)])
        self.assertIn("SHA-256 receipt current", output)
        self.assertEqual(1, code)
        readback.assert_called_once()
        failed.assert_called_once()


if __name__ == "__main__":
    unittest.main()
