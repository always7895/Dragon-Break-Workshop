from fixture import pm, pn, po, ae, at
import contextlib, io, unittest
from unittest import mock

import fixture  # noqa: F401  a quiet PC, before the program copies names of the real one
import modops, modops_done, modops_fastpath, modops_lod, test_e9_done_report as e9, test_s1h_idempotence as s1h  # noqa: E402

REAL_GATE_FAILURES = modops.critical_gate_failures
REAL_OUTCOME = modops.critical_outcome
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
        with po(modops_done, "_cs_dry_run", e9.CS_OK), pn(modops_done, "REPO_ROOT", self.h.allow_root):
            modops.require_critical_gates(self.ctx)

    def easynpc(self, status, **extra):
        return {"modops-autogen.json": {"easynpc": {"status": status, **extra}}}

    def test_clean_open_missing_and_easynpc_gates(self):
        self.prelaunch()
        rep0 = self.h.run_report()
        ae(([], 0), (modops_done.critical_open(rep0), modops.critical_outcome(rep0, 0)))
        for name, (rid, overrides) in OPEN_GATES.items():
            with self.subTest(gate=name):
                with self.assertRaises(modops.ModopsError) as caught:
                    self.prelaunch(overrides)
                at("game not launched" in str(caught.exception) and rid in str(caught.exception))
                report = self.h.run_report(overrides)
                self.h.assert_row(report, rid, "NOT_DONE")
                ae(([rid], 1, 1), ([r["id"] for r in modops_done.critical_open(report)], modops.critical_outcome(report, 0), modops.critical_outcome(report,
                    1)))
        for name in ("modops-generator-ownership.json", "modops-skse-scan.json", "modops-refcount.json", "modops-masters.json"):
            with self.subTest(report=name):
                with self.assertRaises(modops.ModopsError):
                    self.prelaunch({name: None})
                ae(1, modops.critical_outcome(self.h.run_report({name: None}), 0))
        for status, extra in (("REJECTED", {"reason": "OUTPUT_INCOMPLETE: easynpc: 3 plugins", "disabled": ["EasyNPC Output"]}),
                              ("TOOL_MISSING", {"note": "EasyNPC executable not found"})):
            with self.subTest(status=status):
                self.prelaunch(self.easynpc(status, **extra))
                report = self.h.run_report(self.easynpc(status, **extra))
                row = next(r for r in report["rows"] if r["id"] == "generators")
                ae(("DONE", [], 0, True), (row["status"], modops_done.critical_open(report), modops.critical_outcome(report, 0), "警告" in report["summary_zh"]))
                at(status in row["warning"] and ("外掛組合改變" if status == "REJECTED" else "安裝 EasyNPC") in row["warning"])
        for status, extra in (("FAILED", {"error": "OUTPUT_INCOMPLETE: easynpc"}), ("RUNNING", {}), ("NEEDS_GENERATION", {}), ("SURPRISE", {})):
            with self.subTest(status=status), self.assertRaises(modops.ModopsError):
                self.prelaunch(self.easynpc(status, **extra))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.prelaunch(self.easynpc("REJECTED", reason="ROLLED_BACK: crash"))
        at("[critical] WARN generators: EasyNPC REJECTED: ROLLED_BACK: crash;" in out.getvalue() and "外掛組合改變" in out.getvalue())

    def test_refcount_error_and_dry_run(self):
        self.h.write_profile()
        with pm("modops_vfs_engine.count_refs", se=ValueError("bad plugin header")):
            rep = modops.go_refcount_report(self.ctx)
        ae(("FAIL", "ValueError: bad plugin header", rep), (rep["status"], rep["error"], modops.load_json(self.ctx.profile_dir / "modops-refcount.json")))
        with po(modops_done, "_cs_dry_run", e9.CS_OK), pn(modops_done, "REPO_ROOT", self.h.allow_root):
            row = next(r for r in modops_done.critical_rows(self.ctx, go_started=None) if r["id"] == "refcount")
        ae(("NOT_DONE", True), (row["status"], "bad plugin header" in row["reason"]))
        self.ctx.dry = True
        ae([], modops.critical_gate_failures(self.ctx))

class GoPathWithGatesEnabled(s1h.GoIdempotenceTests):
    test_second_go_on_current_install_changes_nothing = None
    OPEN = [{"id": "purple", "criterion": "purple gate PASS", "status": "NOT_DONE", "evidence": "modops-textures.json", "reason": "FAIL"}]

    def setUp(self):
        super().setUp()
        self.args.no_world_qa = False

    def real_gates(self, rows):
        return [pn(modops, "critical_gate_failures", REAL_GATE_FAILURES),
                pn(modops, "critical_outcome", REAL_OUTCOME),
                pn(modops_done, "critical_rows", lambda *a, **k: list(rows))]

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
        code, _ = self.go_with(self.real_gates(self.OPEN) + [pn(modops, "run_one_game_stage", stage)])
        at(isinstance(code, modops.ModopsError) and "critical gate FAIL, game not launched" in str(code) and "purple NOT_DONE" in str(code))
        stage.assert_not_called()
        sealed = [mock.patch("modops_fastpath.final_blockers", lambda *a: [])]
        ae(0, self.go_with(sealed)[0])
        code2, out2 = self.go_with(self.real_gates(self.OPEN) + [pn(modops, "run_one_game_stage", stage)])
        at("[fastpath] critical gate open (purple): full prelaunch pipeline required" in out2 and "SHA-256 receipt current" not in out2 and isinstance(code2,
            modops.ModopsError))
        stage.assert_not_called()
        code3, out3 = self.go_with(self.real_gates([]) + [pn(modops, "go_done_report", lambda *a, **k: {"rows": list(self.OPEN)})])
        ae(((True, 1, False), 0),
            (('SHA-256 receipt current' in out3, code3, (self.ctx.profile_dir / modops_fastpath.RECEIPT).exists()), self.go_with(sealed)[0]))
        readback = mock.Mock(return_value={"status": "FAIL", "differences": ["x"]})
        failed = mock.Mock()
        code4, out4 = self.go_with(self.real_gates([]) + [pn(modops, "run_one_game_stage", mock.Mock(return_value=0)),
                                                          pn(modops, "go_readback", readback), pn(modops, "post_verify_failed", failed)])
        ae((True, 1, 1, 1), ("SHA-256 receipt current" in out4, code4, readback.call_count, failed.call_count))
