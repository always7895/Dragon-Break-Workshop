"""F2: a critical gate that is open stops go before the game stage (ModopsError, exit 1)."""
import contextlib, inspect, io, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops, modops_done, modops_fastpath, modops_lod, test_e9_done_report as e9, test_s1h_idempotence as s1h  # noqa: E402

REAL_GATE_FAILURES, REAL_OUTCOME = modops.critical_gate_failures, modops.critical_outcome
OPEN_GATES = {
    "easynpc_failed": ("generators", {"modops-autogen.json": {"easynpc": {"status": "FAILED", "error": "FACE_COVERAGE_REGRESSION"}}}),
    "generator_ownership": ("generators", {"modops-generator-ownership.json": {"problems": ["NPC.esp differs from its receipt hash"]}}),
    "loot_fallback": ("loot", {"modops-loot.json": {"status": "FALLBACK"}}),
    "skse_dll_header": ("skse_dlls", {"modops-skse-scan.json": {"dlls": [{"mod": "M", "dll": "m.dll", "status": "HEADER_BAD", "effective": True, "winner": "M"}]}}),
    "reference_count": ("refcount", {"modops-refcount.json": {"status": "FAIL", "total": 800000, "spec_count": 800000, "missing": [], "unreadable": []}}),
    "missing_masters": ("masters", {"modops-masters.json": {"deactivated": [], "missing_masters": [{"plugin": "Fill.esp", "missing": ["Gone.esp"]}]}}),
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
        self.h.write_profile(overrides)
        with mock.patch.object(modops_done, "_cs_dry_run", return_value=e9.CS_OK), mock.patch.object(modops_done, "REPO_ROOT", self.h.allow_root):
            modops.require_critical_gates(self.ctx)

    def easynpc(self, status, **extra):
        return {"modops-autogen.json": {"easynpc": {"status": status, **extra}}}

    def test_clean_open_missing_and_easynpc_gates(self):
        self.prelaunch()
        rep0 = self.h.run_report()
        self.assertEqual(([], 0), (modops_done.critical_open(rep0), modops.critical_outcome(rep0, 0)))

        for name, (rid, overrides) in OPEN_GATES.items():
            with self.subTest(gate=name):
                with self.assertRaises(modops.ModopsError) as caught:
                    self.prelaunch(overrides)
                self.assertTrue("game not launched" in str(caught.exception) and rid in str(caught.exception))
                report = self.h.run_report(overrides)
                self.h.assert_row(report, rid, "NOT_DONE")
                self.assertEqual(([rid], 1, 1), ([r["id"] for r in modops_done.critical_open(report)], modops.critical_outcome(report, 0), modops.critical_outcome(report, 1)))

        for name in ("modops-generator-ownership.json", "modops-skse-scan.json", "modops-refcount.json", "modops-masters.json"):
            with self.subTest(report=name):
                with self.assertRaises(modops.ModopsError):
                    self.prelaunch({name: None})
                self.assertEqual(1, modops.critical_outcome(self.h.run_report({name: None}), 0))

        for status, extra in (("REJECTED", {"reason": "OUTPUT_INCOMPLETE: easynpc: 3 plugins", "disabled": ["EasyNPC Output"]}),
                              ("TOOL_MISSING", {"note": "EasyNPC executable not found"})):
            with self.subTest(status=status):
                self.prelaunch(self.easynpc(status, **extra))
                report = self.h.run_report(self.easynpc(status, **extra))
                row = next(r for r in report["rows"] if r["id"] == "generators")
                self.assertEqual(("DONE", [], 0, True), (row["status"], modops_done.critical_open(report), modops.critical_outcome(report, 0), "警告" in report["summary_zh"]))
                self.assertTrue(status in row["warning"] and ("change the plugin set" if status == "REJECTED" else "install EasyNPC") in row["warning"])
        for status, extra in (("FAILED", {"error": "OUTPUT_INCOMPLETE: easynpc"}), ("RUNNING", {}), ("NEEDS_GENERATION", {}), ("SURPRISE", {})):
            with self.subTest(status=status), self.assertRaises(modops.ModopsError):
                self.prelaunch(self.easynpc(status, **extra))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.prelaunch(self.easynpc("REJECTED", reason="ROLLED_BACK: crash"))
        self.assertTrue("[critical] WARN generators: EasyNPC REJECTED: ROLLED_BACK: crash;" in out.getvalue() and "change the plugin set" in out.getvalue())

    def test_purple_refresh_post_lod_refcount_dry_and_ordering(self):
        for after, blocked in (("PASS", False), ("FAIL", True)):
            with self.subTest(after=after):
                self.h.write_profile({"modops-textures.json": {"purple_gate": "FAIL"}})
                with mock.patch.object(modops, "run_texture_qa", lambda c, e, *, changed_mods=(): (self.h.write_profile({"modops-textures.json": {"purple_gate": after}}), {"purple_gate": after})[-1]), \
                     mock.patch.object(modops_done, "_cs_dry_run", return_value=e9.CS_OK), mock.patch.object(modops_done, "REPO_ROOT", self.h.allow_root):
                    modops.go_texture_refresh(self.ctx, [{"name": "PGPatcher Output", "kind": "generated"}])
                    if blocked:
                        with self.assertRaises(modops.ModopsError):
                            modops.require_critical_gates(self.ctx)
                    else:
                        modops.require_critical_gates(self.ctx)

        seen = []
        with mock.patch.object(modops, "run_texture_qa", lambda c, e, *, changed_mods=(): seen.append(list(changed_mods))):
            modops.go_texture_refresh(self.ctx, [{"name": "PGPatcher Output", "kind": "generated"}, {"name": "Plain", "kind": "nexus"}])
            self.ctx.dry = True
            modops.go_texture_refresh(self.ctx, [])
        self.assertEqual(([["PGPatcher Output", "ModOps - Conflict Patch", "ModOps - CHT Fill"]], []), (seen, modops.critical_gate_failures(self.ctx)))
        self.ctx.dry = False

        calls = []
        lod_patches = lambda: [mock.patch.object(modops, "_lod_order_inputs", lambda c: (lambda n: False, [], lambda n: [])),
                               mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})),
                               mock.patch("modops_autogen.lod_fingerprint", lambda c: "fp"),
                               mock.patch("modops_lod.post_lod_report", lambda *a, **k: {"status": "PASS", "problems": [], "fingerprint": "fp"})]
        with contextlib.ExitStack() as st:
            for p in lod_patches() + [mock.patch.object(modops, "require_valid_load_order", lambda c: calls.append("order")),
                                      mock.patch.object(modops, "require_generator_ownership", lambda c: calls.append("owner")),
                                      mock.patch.object(modops, "go_refcount_report", lambda c: calls.append("refs")),
                                      mock.patch.object(modops, "require_critical_gates", lambda c: calls.append("gates"))]:
                st.enter_context(p)
            modops._post_lod_gates(self.ctx, lambda c, fix: {"over_capacity": False})
        self.assertEqual(["order", "owner", "refs", "gates"], calls)

        with contextlib.ExitStack() as st:
            for p in lod_patches() + [mock.patch.object(modops, "require_valid_load_order", lambda c: None),
                                      mock.patch.object(modops, "require_generator_ownership", side_effect=modops.ModopsError("generator ownership: stray output"))]:
                st.enter_context(p)
            with self.assertRaises(modops.ModopsError):
                modops._post_lod_gates(self.ctx, lambda c, fix: {"over_capacity": False})
        gates = modops.load_json(self.ctx.profile_dir / modops_lod.GATES_FILE)
        self.assertEqual(("FAIL", True), (gates["status"], any("stray output" in p for p in gates["problems"])))

        self.h.write_profile()
        with mock.patch("modops_refcount.count_refs", side_effect=ValueError("bad plugin header")):
            rep = modops.go_refcount_report(self.ctx)
        self.assertEqual(("FAIL", "ValueError: bad plugin header", rep), (rep["status"], rep["error"], modops.load_json(self.ctx.profile_dir / "modops-refcount.json")))
        with mock.patch.object(modops_done, "_cs_dry_run", return_value=e9.CS_OK), mock.patch.object(modops_done, "REPO_ROOT", self.h.allow_root):
            row = next(r for r in modops_done.critical_rows(self.ctx, go_started=None) if r["id"] == "refcount")
        self.assertEqual(("NOT_DONE", True), (row["status"], "bad plugin header" in row["reason"]))

        src, post, post_fv = inspect.getsource(modops.run_go), inspect.getsource(modops._post_lod_gates), inspect.getsource(modops.post_lod_final_verify)
        gate, refresh = src.index("    require_critical_gates(ctx)\n    refresh_grass"), src.index("    go_texture_refresh(ctx, entries, unchanged=_go_unchanged(ctx, entries, tex_mark))")
        self.assertTrue("run_one_game_stage(ctx, args, entries)" in src[gate:] and "not open_gates" in src)
        self.assertTrue(post.index("require_valid_load_order") < post.index("require_generator_ownership") < post.index("go_refcount_report") < post.index("require_critical_gates"))
        self.assertTrue(max(src.index("generated_changed=generate(ctx,entries)"), src.index("entries, synthesis_result = apply_synthesis")) < refresh < gate)
        self.assertTrue(post_fv.index("go_face_forward(ctx, entries)") < post_fv.rindex("go_texture_refresh(ctx, entries)") < post_fv.rindex("_post_lod_gates(ctx, capacity_fn)"))

class GoPathWithGatesEnabled(s1h.GoIdempotenceTests):
    test_second_go_on_current_install_changes_nothing = None
    OPEN = [{"id": "purple", "criterion": "purple gate PASS", "status": "NOT_DONE", "evidence": "modops-textures.json", "reason": "FAIL"}]

    def setUp(self):
        super().setUp()
        self.args.no_world_qa = False

    def real_gates(self, rows):
        return [mock.patch.object(modops, "critical_gate_failures", REAL_GATE_FAILURES),
                mock.patch.object(modops, "critical_outcome", REAL_OUTCOME),
                mock.patch.object(modops_done, "critical_rows", lambda *a, **k: list(rows))]

    def go_with(self, extra):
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

    def test_normal_and_fast_path_gates_and_readback(self):
        stage = mock.Mock(return_value=0)
        code, _ = self.go_with(self.real_gates(self.OPEN) + [mock.patch.object(modops, "run_one_game_stage", stage)])
        self.assertTrue(isinstance(code, modops.ModopsError) and "critical gate FAIL, game not launched" in str(code) and "purple NOT_DONE" in str(code))
        stage.assert_not_called()

        self.assertEqual(0, self.go_with([mock.patch("modops_fastpath.final_blockers", lambda *a: [])])[0])
        code2, out2 = self.go_with(self.real_gates(self.OPEN) + [mock.patch.object(modops, "run_one_game_stage", stage)])
        self.assertTrue("[fastpath] critical gate open (purple): full prelaunch pipeline required" in out2 and "SHA-256 receipt current" not in out2 and isinstance(code2, modops.ModopsError))
        stage.assert_not_called()
        code3, out3 = self.go_with(self.real_gates([]) + [mock.patch.object(modops, "go_done_report", lambda *a, **k: {"rows": list(self.OPEN)})])
        self.assertEqual((True, 1, False), ("SHA-256 receipt current" in out3, code3, (self.ctx.profile_dir / modops_fastpath.RECEIPT).exists()))

        self.assertEqual(0, self.go_with([mock.patch("modops_fastpath.final_blockers", lambda *a: [])])[0])
        readback, failed = mock.Mock(return_value={"status": "FAIL", "differences": ["x"]}), mock.Mock()
        code4, out4 = self.go_with(self.real_gates([]) + [mock.patch.object(modops, "run_one_game_stage", mock.Mock(return_value=0)),
                                                          mock.patch.object(modops, "go_readback", readback), mock.patch.object(modops, "post_verify_failed", failed)])
        self.assertEqual((True, 1, 1, 1), ("SHA-256 receipt current" in out4, code4, readback.call_count, failed.call_count))

if __name__ == "__main__":
    unittest.main()
