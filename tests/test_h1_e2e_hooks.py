"""H1: the end-to-end hooks wired into go (E1, E3, E4, E5, E6a, E12), all with fakes."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops  # noqa: E402
import modops_loggates  # noqa: E402
import modops_worldqa  # noqa: E402


def make_ctx(root, mode="VERIFY", catalogue=None):
    root = Path(root)
    profile = root / "profile"
    profile.mkdir(parents=True, exist_ok=True)
    cat = root / "catalogue.json"
    cat.write_text(json.dumps(catalogue or {}), encoding="utf-8")
    return SimpleNamespace(dry=False, catalogue=cat, profile_dir=profile, mo2=root / "mo2",
                           ini=root / "ini", game=root / "game", _go_report={"mode": mode},
                           _go_launch_budget=modops.GameLaunchBudget())


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)


class E1FinalVerify(TempCase):
    def run_tail(self, lod, grass=None, outcome=0, holders=False, gate_error=None, deleted_error=None):
        ctx = make_ctx(self.root)
        calls = []
        budgets = []

        def stage(c, a, e):
            calls.append("verify")
            budgets.append(c._go_launch_budget)
            return 0

        def gates(c, fn):
            calls.append("gates")
            if gate_error:
                raise modops.ModopsError(gate_error)

        def deleted(c):
            calls.append("deleted")
            if deleted_error:
                raise modops.ModopsError(deleted_error)

        with mock.patch.object(modops, "write_profile", lambda *a: calls.append("profile")), \
                mock.patch.object(modops, "_post_lod_gates", gates), \
                mock.patch.object(modops, "run_one_game_stage", stage), \
                mock.patch.object(modops, "lod_holders_need_fill", lambda c: holders), \
                mock.patch.object(modops, "go_conflict_patch", lambda c, e: calls.append("patch")), \
                mock.patch.object(modops, "run_lod_chain", side_effect=AssertionError("no second LOD")), \
                mock.patch.object(modops, "_post_verify_lod", side_effect=AssertionError("no second LOD")), \
                mock.patch.object(modops, "go_cht_fill", lambda c: calls.append("fill")), \
                mock.patch.object(modops, "go_face_forward", lambda c, e: calls.append("face")),                 mock.patch.object(modops, "go_texture_refresh", lambda c, e: None), \
                mock.patch.object(modops, "pagefile_report", lambda: {"status": "REPORTED"}),                 mock.patch.object(modops, "repair_active_masters", lambda c: calls.append("repair")),                 mock.patch.object(modops, "require_generator_ownership", lambda c: calls.append("owner")),                 mock.patch("modops_plugincheck.gate", lambda c, fix=False, **k: calls.append("plugin_gate")), \
                mock.patch("modops_autogen.load_pending_lod", lambda c: [{"mod": "DynDOLOD Output"}]), \
                mock.patch("modops_autogen.clear_pending_lod", lambda c: calls.append("clear")), \
                mock.patch.object(modops, "go_deleted_records_gate", deleted), \
                mock.patch("modops_fastpath.seal", lambda *a, **k: calls.append("seal")):
            result = modops.finish_after_lod(ctx, SimpleNamespace(), [], outcome, lod, grass,
                                             lambda *a, **k: {})
        return result, calls, budgets, ctx

    def test_generated_lod_relaunches_with_a_fresh_budget(self):
        old = make_ctx(self.root)._go_launch_budget
        result, calls, budgets, ctx = self.run_tail({"status": "CURRENT", "pending": ["DynDOLOD Output"]})
        self.assertEqual(0, result)
        self.assertEqual(1, calls.count("verify"))
        keep = ("profile", "plugin_gate", "repair", "owner", "gates", "verify")
        # generator ownership and the refcount run inside _post_lod_gates (mocked here)
        self.assertEqual(["profile", "plugin_gate", "repair", "gates", "gates", "verify"],
                         [c for c in calls if c in keep])
        self.assertEqual(0, budgets[0].launch_attempts)
        self.assertIsNot(old, budgets[0])
        self.assertEqual("REPORTED", ctx._go_report["pagefile"]["status"])
        self.assertIn("clear", calls)

    def test_current_lod_does_not_relaunch(self):
        result, calls, _budgets, _ctx = self.run_tail({"status": "CURRENT"})
        self.assertEqual(0, result)
        self.assertNotIn("verify", calls)

    def test_no_lod_run_does_not_relaunch(self):
        result, calls, _b, _c = self.run_tail(None)
        self.assertEqual((0, []), (result, calls))

    def test_lod_failure_fails_go_without_relaunch(self):
        result, calls, _b, ctx = self.run_tail({"status": "FAILED", "error": "x"})
        self.assertEqual(1, result)
        self.assertNotIn("verify", calls)
        self.assertEqual("LOD_FAILED", ctx._go_report["post_verify_failure"])
        self.assertEqual("POST_VERIFY_FAILED", ctx._go_report["result"])

    def test_skipped_with_error_and_grass_failure_fail_go(self):
        self.assertEqual(1, self.run_tail({"status": "SKIPPED", "error": "boom"})[0])
        result, _calls, _b, ctx = self.run_tail({"status": "CURRENT"}, grass={"status": "FAILED"})
        self.assertEqual(1, result)
        self.assertEqual("GRASS_FAILED", ctx._go_report["post_verify_failure"])

    def test_generated_lod_rebuilds_the_tail_in_order_without_a_second_lod(self):
        _result, calls, _b, _c = self.run_tail({"status": "CURRENT", "pending": ["x"]})
        order = [c for c in calls if c in ("gates", "patch", "fill", "face", "deleted", "verify", "seal")]
        self.assertEqual(["gates", "patch", "fill", "face", "gates", "deleted", "verify"], order)  # F13: sealed later

    def test_deleted_navmesh_in_the_post_lod_set_stops_before_verify_and_seal(self):
        result, calls, _b, ctx = self.run_tail({"status": "CURRENT", "pending": ["x"]},
                                               deleted_error="winning deleted navmesh: A.esp 00000800")
        self.assertEqual(1, result)
        self.assertNotIn("verify", calls)
        self.assertNotIn("seal", calls)
        self.assertEqual("POST_LOD_GATE", ctx._go_report["post_verify_failure"])
        self.assertEqual("POST_VERIFY_FAILED", ctx._go_report["result"])

    def test_gate_failure_stops_before_the_final_verify(self):
        result, calls, _b, ctx = self.run_tail({"status": "CURRENT", "pending": ["x"]},
                                               gate_error="capacity")
        self.assertEqual(1, result)
        self.assertNotIn("verify", calls)
        self.assertEqual("POST_LOD_GATE", ctx._go_report["post_verify_failure"])
        self.assertEqual("POST_VERIFY_FAILED", ctx._go_report["result"])

    def test_first_verify_record_is_kept_and_the_final_launch_replaces_the_live_one(self):
        old = modops.GameLaunchBudget()
        old.launch_attempts = 1
        ctx = make_ctx(self.root)
        ctx._go_launch_budget = old
        ctx._go_report["result"] = "VERIFY_PASS"
        with mock.patch.object(modops, "write_profile", lambda *a: None), \
                mock.patch.object(modops, "_post_lod_gates", lambda *a: None), \
                mock.patch.object(modops, "repair_active_masters", lambda c: None), \
                mock.patch.object(modops, "require_generator_ownership", lambda c: None), \
                mock.patch.object(modops, "go_conflict_patch", lambda c, e: None), \
                mock.patch.object(modops, "go_cht_fill", lambda c: None), \
                mock.patch.object(modops, "go_face_forward", lambda c, e: None),                 mock.patch.object(modops, "go_texture_refresh", lambda c, e: None), \
                mock.patch.object(modops, "run_one_game_stage", lambda c, a, e: 0), \
                mock.patch("modops_plugincheck.gate", lambda *a, **k: None), \
                mock.patch("modops_autogen.load_pending_lod", lambda c: []), \
                mock.patch("modops_autogen.clear_pending_lod", lambda c: None), \
                mock.patch.object(modops, "go_deleted_records_gate", lambda c: None), \
                mock.patch("modops_fastpath.seal", lambda *a, **k: None):
            modops.post_lod_final_verify(ctx, SimpleNamespace(), [], lambda *a, **k: {})
        self.assertEqual(1, ctx._go_report["first_verify_launch"]["launch_attempts"])
        self.assertEqual("VERIFY_PASS", ctx._go_report["first_verify_outcome"])
        self.assertIsNot(old, ctx._go_launch_budget)

    def test_post_lod_final_verify_runs_the_readback_and_fails_on_it(self):
        ctx = make_ctx(self.root)
        ctx._go_report["result"] = "VERIFY_PASS"
        seen = []
        with mock.patch.object(modops, "write_profile", lambda *a: None),                 mock.patch.object(modops, "_post_lod_gates", lambda *a: None),                 mock.patch.object(modops, "repair_active_masters", lambda c: None),                 mock.patch.object(modops, "go_conflict_patch", lambda c, e: None),                 mock.patch.object(modops, "go_cht_fill", lambda c: None),                 mock.patch.object(modops, "go_face_forward", lambda c, e: None),                 mock.patch.object(modops, "go_texture_refresh", lambda c, e: None),                 mock.patch.object(modops, "run_one_game_stage", lambda c, a, e: 0),                 mock.patch.object(modops, "go_readback_failed", lambda c, o: seen.append(o) or True),                 mock.patch.object(modops, "fail_lod_gates", lambda c, m: seen.append(m)),                 mock.patch("modops_plugincheck.gate", lambda *a, **k: None),                 mock.patch("modops_autogen.load_pending_lod", lambda c: []),                 mock.patch("modops_autogen.clear_pending_lod", lambda c: seen.append("cleared")),                 mock.patch.object(modops, "go_deleted_records_gate", lambda c: None):
            self.assertEqual(1, modops.post_lod_final_verify(ctx, SimpleNamespace(), [], lambda *a, **k: {}))
        self.assertEqual(0, seen[0])
        self.assertTrue(seen[1].startswith("FINAL_VERIFY_FAILED"))
        self.assertNotIn("cleared", seen)

    def test_post_lod_gates_report_capacity_and_validator(self):
        ctx = make_ctx(self.root)
        order = []
        verdict = {"status": "PASS", "problems": []}
        with mock.patch.object(modops, "require_valid_load_order", lambda c: order.append("validator")),                 mock.patch.object(modops, "require_generator_ownership", lambda c: order.append("owner")),                 mock.patch.object(modops, "go_refcount_report", lambda c: order.append("refs")),                 mock.patch.object(modops, "require_critical_gates", lambda c: order.append("critical")),                 mock.patch.object(modops, "_lod_order_inputs", lambda c: (lambda n: False, [], lambda n: [])),                 mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})),                 mock.patch("modops_autogen.lod_fingerprint", lambda c: "fp"),                 mock.patch("modops_lod.post_lod_report", lambda *a, **k: dict(verdict)):
            modops._post_lod_gates(ctx, lambda c, fix: order.append(("capacity", fix)) or {"over_capacity": False})
            self.assertEqual([("capacity", False), "validator", "owner", "refs", "critical"], order)
            with self.assertRaises(modops.ModopsError):
                modops._post_lod_gates(ctx, lambda c, fix: {"over_capacity": True})
            verdict.update(status="FAIL", problems=["ORDER_DRIFT: x"])
            with self.assertRaisesRegex(modops.ModopsError, "ORDER_DRIFT"):
                modops._post_lod_gates(ctx, lambda c, fix: {"over_capacity": False})
        self.assertEqual("FAIL", json.loads((ctx.profile_dir / "modops-lod-gates.json").read_text())["status"])

    def test_validator_failure_is_persisted_as_a_gates_fail(self):
        ctx = make_ctx(self.root)
        (ctx.profile_dir / "modops-lod-gates.json").write_text("{}", encoding="utf-8")

        def validator(c):
            raise modops.ModopsError("plugin DynDOLOD.esp loads after ModOps - CHT Fill.esp, which masters it")
        with mock.patch.object(modops, "require_valid_load_order", validator),                 mock.patch.object(modops, "_lod_order_inputs", lambda c: (lambda n: False, [], lambda n: [])),                 mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})),                 mock.patch("modops_autogen.lod_fingerprint", lambda c: "fp"),                 mock.patch("modops_lod.post_lod_report",
                           lambda *a, **k: {"status": "PASS", "problems": [], "fingerprint": "fp"}):
            with self.assertRaisesRegex(modops.ModopsError, "post-LOD gate FAIL.*LOAD_ORDER"):
                modops._post_lod_gates(ctx, lambda c, fix: {"over_capacity": False})
            written = json.loads((ctx.profile_dir / "modops-lod-gates.json").read_text())
            self.assertEqual("FAIL", written["status"])
            self.assertTrue(written["problems"][0].startswith("LOAD_ORDER: "))
            # The capacity flag alone is a gate problem too, and the file is written before the raise.
            with mock.patch.object(modops, "require_valid_load_order", lambda c: None),                     self.assertRaises(modops.ModopsError):
                modops._post_lod_gates(ctx, lambda c, fix: {"over_capacity": True})
            written = json.loads((ctx.profile_dir / "modops-lod-gates.json").read_text())
            self.assertEqual(("FAIL", True), (written["status"], any(
                p.startswith("PLUGIN_CAPACITY") for p in written["problems"])))

    def test_failed_final_verify_leaves_no_pass_gates_receipt(self):
        for outcome in (1, 2):
            ctx = make_ctx(self.root)
            ctx._go_report["result"] = "VERIFY_PASS"
            (ctx.profile_dir / "modops-lod-gates.json").write_text(
                json.dumps({"schema": "modops.lod-gates.v1", "status": "PASS", "problems": [],
                            "fingerprint": "fp"}), encoding="utf-8")
            cleared = []

            def stage(c, a, e):
                c._go_report["result"] = "VERIFY_UNVERIFIED"  # what a rollback leaves
                return outcome
            with mock.patch.object(modops, "write_profile", lambda *a: None),                     mock.patch.object(modops, "_post_lod_gates", lambda *a: None),                     mock.patch.object(modops, "repair_active_masters", lambda c: None),                     mock.patch.object(modops, "require_generator_ownership", lambda c: None),                     mock.patch.object(modops, "go_conflict_patch", lambda c, e: None),                     mock.patch.object(modops, "go_cht_fill", lambda c: None),                     mock.patch.object(modops, "go_face_forward", lambda c, e: None),                     mock.patch.object(modops, "run_one_game_stage", stage),                     mock.patch("modops_plugincheck.gate", lambda *a, **k: None),                     mock.patch("modops_autogen.load_pending_lod", lambda c: []),                     mock.patch("modops_autogen.clear_pending_lod", lambda c: cleared.append(1)),                     mock.patch("modops_fastpath.seal", side_effect=AssertionError("no seal")):
                self.assertEqual(outcome, modops.post_lod_final_verify(
                    ctx, SimpleNamespace(), [], lambda *a, **k: {}))
            written = json.loads((ctx.profile_dir / "modops-lod-gates.json").read_text())
            self.assertEqual("FAIL", written["status"])
            self.assertTrue(any(p.startswith("FINAL_VERIFY_FAILED") for p in written["problems"]))
            self.assertEqual([], cleared)

    def test_pagefile_report_is_read_only_and_never_raises(self):
        self.assertIn(modops.pagefile_report()["status"], ("REPORTED", "UNVERIFIED"))

    def test_holder_detection_needs_an_active_holder_and_an_enabled_fill(self):
        ctx = make_ctx(self.root)
        (ctx.profile_dir / "plugins.txt").write_text("*DynDOLOD.esp\n", encoding="utf-8")
        with mock.patch.object(modops, "cht_fill_enabled", lambda p: True):
            self.assertTrue(modops.lod_holders_need_fill(ctx))
        with mock.patch.object(modops, "cht_fill_enabled", lambda p: False):
            self.assertFalse(modops.lod_holders_need_fill(ctx))
        (ctx.profile_dir / "plugins.txt").write_text("*Other.esp\n", encoding="utf-8")
        with mock.patch.object(modops, "cht_fill_enabled", lambda p: True):
            self.assertFalse(modops.lod_holders_need_fill(ctx))


class E3LastStep(TempCase):
    SPEC = {"new_game": {"enabled": True}}

    def run_step(self, mode="VERIFY", catalogue=None, outcome=0, status="PASS"):
        ctx = make_ctx(self.root, mode, self.SPEC if catalogue is None else catalogue)
        (ctx.profile_dir / "SkyrimPrefs.ini").write_text("[MAIN]\nbSaveOnPause=1\n", encoding="utf-8")
        seen = {}

        def cycle(spec, **kw):
            seen["ini"] = (ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8")
            seen["kw"] = kw
            return {"status": status}

        ap = self.root / "AlternatePerspective.esp"
        ap.write_bytes(b"")
        with mock.patch.object(modops, "_esl_lookup",
                               lambda c: (lambda n: n == "Light.esp", {"alternateperspective.esp": (ap, "AP")})), \
                mock.patch("modops_newgame.resolve_ap_refs",
                           lambda path, order, is_light=False: seen.update(light=is_light(order[-1]) if order else None)
                           or {"menu": ["1"], "trigger": ["2"], "start_cells": []}):
            result = modops.e3_last_step(ctx, outcome, cycle=cycle)
        return result, seen, ctx

    def test_runs_only_in_verify(self):
        result, seen, _c = self.run_step(mode="PLAY")
        self.assertEqual((0, {}), (result, seen))

    def test_needs_the_catalogue_spec_enabled(self):
        for catalogue in ({}, {"new_game": {"enabled": False}}, {"new_game": {"enabled": True, "ap_cycle": False}}):
            result, seen, _c = self.run_step(catalogue=catalogue)
            self.assertEqual((0, {}), (result, seen))

    def test_skipped_after_a_failed_verify(self):
        result, seen, _c = self.run_step(outcome=1)
        self.assertEqual((1, {}), (result, seen))

    def test_pass_writes_evidence_applies_overrides_and_restores_the_ini(self):
        result, seen, ctx = self.run_step()
        self.assertEqual(0, result)
        self.assertIn("bSaveOnPause = 0", seen["ini"])
        self.assertIn("fAutosaveEveryXMins = 9999", seen["ini"])
        self.assertIn("bSaveOnPause=1", (ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"))
        self.assertEqual("PASS", json.loads((ctx.profile_dir / "modops-newgame-e3.json").read_text())["status"])
        self.assertEqual("PASS", ctx._go_report["new_game_e3"])
        self.assertIn("launch", seen["kw"])
        self.assertIn("close", seen["kw"])

    def test_fail_marks_the_persisted_result_and_keeps_the_verify_budget(self):
        result, _seen, ctx = self.run_step(status="FAIL")
        self.assertEqual(1, result)
        self.assertEqual("POST_VERIFY_FAILED", ctx._go_report["result"])
        self.assertEqual("E3_FAIL", ctx._go_report["post_verify_failure"])
        self.assertEqual(0, ctx._go_launch_budget.launch_attempts)
        self.assertIn("new_game_e3_launch", ctx._go_report)

    def test_fail_fails_go_and_unverified_is_only_reported(self):
        self.assertEqual(1, self.run_step(status="FAIL")[0])
        result, _seen, ctx = self.run_step(status="UNVERIFIED")
        self.assertEqual(0, result)
        self.assertEqual("UNVERIFIED", ctx._go_report["new_game_e3"])

    def test_missing_ap_plugin_is_unverified_not_a_launch(self):
        ctx = make_ctx(self.root, "VERIFY", self.SPEC)
        with mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})):
            evidence = modops.go_ap_cycle(ctx, cycle=lambda *a, **k: self.fail("must not launch"))
        self.assertEqual("UNVERIFIED", evidence["status"])

    def test_is_light_comes_from_the_real_esl_flag(self):
        ctx = make_ctx(self.root)
        ctx.game.mkdir(parents=True)
        mod = ctx.mo2 / "mods" / "M"
        mod.mkdir(parents=True)
        (ctx.profile_dir / "modlist.txt").write_text("+M\n", encoding="utf-8")
        for name, flags in (("Flagged.esp", 0x200), ("Plain.esp", 0)):
            (mod / name).write_bytes(b"TES4" + struct.pack("<IIII", 0, flags, 0, 0) + b"\0\0\0\0")
        (mod / "Real.esl").write_bytes(b"TES4" + struct.pack("<IIII", 0, 0, 0, 0) + b"\0\0\0\0")
        is_light, _where = modops._esl_lookup(ctx)
        self.assertTrue(is_light("Flagged.esp"))
        self.assertTrue(is_light("Real.esl"))
        self.assertFalse(is_light("Plain.esp"))
        self.assertFalse(is_light("Missing.esp"))

    def test_launch_keeps_the_ini_override_that_the_cycle_applied(self):
        class Stop(Exception):
            pass

        for keep, expected in ((True, 0), (False, 1)):
            ctx = make_ctx(self.root)
            seen = []
            with mock.patch("modops_worldqa.restore_stale_overrides", lambda p: seen.append(p)), \
                    mock.patch("modops_worldqa.prepare_plain_launch_qa", side_effect=Stop):
                with self.assertRaises(Stop):
                    modops.launch(ctx, keep_open=True, keep_profile_overrides=keep)
            self.assertEqual(expected, len(seen))


class E4Mapping(unittest.TestCase):
    def test_fail_blocks_and_unverified_is_reported(self):
        e4 = {"papyrus": {"status": "FAIL", "reason": "PAPYRUS_STACK_DUMP"},
              "engine_fixes_preload": {"status": "UNVERIFIED", "reason": "D3DX9_42_MISSING", "blocking": True},
              "community_shaders": {"status": "PASS", "reason": "CS_CLEAN_ACTIVE"}}
        gates = modops_loggates.merge_e4({"status": "PASS", "reason": "LOG_GATES_CLEAN", "blockers": []}, e4)
        self.assertEqual("UNVERIFIED", gates["status"])
        self.assertEqual(["PAPYRUS_STACK_DUMP"], gates["blockers"])
        self.assertEqual(["engine_fixes_preload"], gates["e4_unverified"])
        lines = modops_loggates.summary_lines(gates)
        self.assertTrue(any("papyrus" in line and "FAIL" in line for line in lines))
        self.assertTrue(any("engine_fixes_preload" in line for line in lines))

    def test_unverified_alone_does_not_block(self):
        gates = modops_loggates.merge_e4({"status": "PASS", "blockers": []},
                                         {"skse_cosave": {"status": "UNVERIFIED", "reason": "SKSE_X"}})
        self.assertEqual("PASS", gates["status"])
        self.assertEqual([], gates["blockers"])
        self.assertEqual(["skse_cosave"], gates["e4_unverified"])

    def run_apply(self, e4):
        res = {"status": "PASS", "game_closed": True}
        finished = []
        with mock.patch.object(modops_loggates, "evaluate_run",
                               lambda ctx, at: {"status": "PASS", "reason": "LOG_GATES_CLEAN", "blockers": []}), \
                mock.patch.object(modops_loggates, "evaluate_e4", lambda ctx, at: e4) as patched:
            modops_worldqa._apply_log_gates(SimpleNamespace(), res, 123.0,
                                            lambda reason, status=None: finished.append((reason, status)))
        return res, finished, patched

    def test_apply_log_gates_fails_verify_on_an_e4_fail(self):
        res, finished, _p = self.run_apply({"papyrus": {"status": "FAIL", "reason": "PAPYRUS_STACK_DUMP"}})
        self.assertEqual([("PAPYRUS_STACK_DUMP", "UNVERIFIED")], finished)
        self.assertIn("e4", res["log_gates"])

    def test_apply_log_gates_reports_an_e4_unverified_without_failing(self):
        res, finished, _p = self.run_apply({"papyrus": {"status": "UNVERIFIED", "reason": "PAPYRUS_NO_LOG"}})
        self.assertEqual([], finished)
        self.assertEqual(["papyrus"], res["log_gates"]["e4_unverified"])

    def test_an_e4_exception_is_unverified_never_a_silent_pass(self):
        res = {"status": "PASS", "game_closed": True}
        with mock.patch.object(modops_loggates, "evaluate_run",
                               lambda ctx, at: {"status": "PASS", "reason": "LOG_GATES_CLEAN", "blockers": []}), \
                mock.patch.object(modops_loggates, "evaluate_e4", side_effect=RuntimeError("x")):
            modops_worldqa._apply_log_gates(SimpleNamespace(), res, 123.0, lambda *a, **k: None)
        self.assertEqual(["E4_ERROR"], res["log_gates"]["e4_unverified"])
        self.assertIn("RuntimeError", res["log_gates"]["e4_error"])

    def test_launched_at_is_taken_before_the_launch(self):
        source = Path(modops_worldqa.__file__).read_text(encoding="utf-8")
        self.assertLess(source.index('state["launched"] = time.time()'),
                        source.index("mo2 = subprocess.Popen(command, cwd=ctx.mo2"))

    def test_play_mode_never_reaches_the_e4_gates(self):
        ctx = SimpleNamespace(play=True)
        result = modops_worldqa.live_world_probe(ctx)
        self.assertEqual("QA_ONLY_VERIFY", result["reason"])


class E5Hook(TempCase):
    CAT = {"build_pipeline": {"bodyslide": {"enabled": True}, "himbo": {"enabled": True}}}

    def run_report(self, status):
        ctx = make_ctx(self.root, catalogue=self.CAT)
        seen = {}

        def fake(c, body, **kw):
            seen.update(body=body, kw=kw)
            return {"schema": "x", "status": status}

        with mock.patch("modops_build_pipeline.e5_report", fake):
            try:
                result = modops.go_e5_report(ctx)
                error = None
            except modops.ModopsError as exc:
                result, error = None, exc
        return result, error, seen, ctx

    def test_fail_stops_go_and_writes_the_report(self):
        _r, error, seen, ctx = self.run_report("FAIL")
        self.assertIsNotNone(error)
        self.assertEqual("FAIL", json.loads((ctx.profile_dir / "modops-e5.json").read_text())["status"])
        self.assertEqual({"enabled": True}, seen["body"])
        self.assertEqual({"enabled": True}, seen["kw"]["himbo"])

    def test_pass_and_unverified_continue(self):
        for status in ("PASS", "UNVERIFIED"):
            result, error, _s, _c = self.run_report(status)
            self.assertIsNone(error)
            self.assertEqual(status, result["status"])

    def test_no_bodyslide_block_skips_the_check(self):
        ctx = make_ctx(self.root, catalogue={"build_pipeline": {}})
        self.assertIsNone(modops.go_e5_report(ctx))
        self.assertFalse((ctx.profile_dir / "modops-e5.json").exists())

    def test_a_broken_check_is_unverified_not_a_failure(self):
        ctx = make_ctx(self.root, catalogue=self.CAT)
        with mock.patch("modops_build_pipeline.e5_report", side_effect=OSError("x")):
            self.assertEqual("UNVERIFIED", modops.go_e5_report(ctx)["status"])

    def test_the_hook_runs_after_generate(self):
        source = Path(modops.__file__).read_text(encoding="utf-8")
        self.assertLess(source.index("generated_changed=generate(ctx,entries)"),
                        source.index("go_e5_report(ctx)  # E5"))


class E6aHook(TempCase):
    def test_fail_fails_go_and_pass_continues(self):
        ctx = make_ctx(self.root)
        with mock.patch("modops_mcm.verify_applied", lambda c, p: {"status": "PASS", "differences": []}):
            self.assertEqual("PASS", modops.go_mcm_verify(ctx, {})["status"])
        with mock.patch("modops_mcm.verify_applied",
                        lambda c, p: {"status": "FAIL", "differences": [{"key": "a"}]}):
            with self.assertRaises(modops.ModopsError):
                modops.go_mcm_verify(ctx, {})
        self.assertEqual("FAIL", json.loads((ctx.profile_dir / "modops-mcm-verify.json").read_text())["status"])

    VACUOUS = {"status": "FAIL", "differences": ["no applicable preset to verify"], "checked": []}

    def test_vacuous_result_is_unverified_and_recorded(self):
        ctx = make_ctx(self.root)
        with mock.patch("modops_mcm.verify_applied", lambda c, p: dict(self.VACUOUS)):
            report = modops.go_mcm_verify(ctx, {}, {"presets": {"a": {"outcome": "SKIPPED"}}})
        self.assertEqual("UNVERIFIED", report["status"])
        self.assertEqual("UNVERIFIED", ctx._go_report["mcm_verify"])

    def test_vacuous_result_after_an_applied_preset_is_a_reader_mismatch_failure(self):
        ctx = make_ctx(self.root)
        with mock.patch("modops_mcm.verify_applied", lambda c, p: dict(self.VACUOUS)):
            with self.assertRaises(modops.ModopsError):
                modops.go_mcm_verify(ctx, {}, {"presets": {"a": {"outcome": "APPLIED"}}})
        self.assertEqual("FAIL", ctx._go_report["mcm_verify"])

    def test_the_hook_follows_the_apply(self):
        source = Path(modops.__file__).read_text(encoding="utf-8")
        self.assertLess(source.index("require_mcm_presets(mcm_report)\n            go_mcm_verify"),
                        source.index("go_mcm_verify(ctx, mcm_presets, mcm_report)  # E6a"))


class E12Hook(TempCase):
    def test_report_is_written_and_never_a_gate(self):
        ctx = make_ctx(self.root)
        with mock.patch("modops_refcount.count_refs",
                        lambda *a: {"status": "FAIL", "spec_count": 9, "total": 10}):
            self.assertEqual("FAIL", modops.go_refcount_report(ctx)["status"])  # no raise
        self.assertTrue((ctx.profile_dir / "modops-refcount.json").is_file())

    def test_an_error_is_swallowed_and_leaves_a_fail_report_with_the_cause(self):
        ctx = make_ctx(self.root)
        with mock.patch("modops_refcount.count_refs", side_effect=ValueError("x")):
            report = modops.go_refcount_report(ctx)  # no raise
        self.assertEqual(("FAIL", "ValueError: x"), (report["status"], report["error"]))
        self.assertEqual(report, modops.load_json(ctx.profile_dir / "modops-refcount.json"))



class E13PandoraInPlaceHook(unittest.TestCase):
    """generate wires find_leaked/recover_leaked, snapshot, relocate (finally) and orig.close."""

    def setUp(self):
        from fixture import FakeMO2

        class Host(FakeMO2, unittest.TestCase):
            def runTest(self):
                pass
        self.host = Host()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        host = self.host
        host.ctx.profile_dir.mkdir(exist_ok=True)
        (host.ctx.profile_dir / "modlist.txt").write_text("+First\n", encoding="utf-8")
        exe = host.base / "Pandora.exe"
        exe.write_bytes(b"x")
        host.ctx.pandora = exe
        self.entries = [host.entry("Pandora Engine")]
        self.calls = []

    def patches(self, run_error=None, relocate_error=None):
        import modops_pandora
        calls = self.calls

        class Orig:
            def __init__(self, *a):
                calls.append("orig")

            def close(self):
                calls.append("close")

        def run(*a, **k):
            calls.append("run")
            if run_error:
                raise run_error

        def relocate(*a):
            calls.append("relocate")
            if relocate_error:
                raise relocate_error
            return [{"mod": "M", "path": "p"}]

        return [
            mock.patch.object(modops_pandora, "ArchiveOriginals", Orig),
            mock.patch.object(modops_pandora, "find_leaked", lambda *a: calls.append("find") or {"leaked": []}),
            mock.patch.object(modops_pandora, "recover_leaked",
                              lambda *a, **k: calls.append("recover") or [{"mod": "pre", "path": "q"}]),
            mock.patch.object(modops_pandora, "snapshot_meshes", lambda *a: calls.append("snapshot") or {}),
            mock.patch.object(modops_pandora, "relocate_in_place", relocate),
            mock.patch.object(modops, "run_mo2_generator", run),
            mock.patch.object(modops, "write_profile"),
        ]

    def generate(self, **kw):
        with contextlib_stack(self.patches(**kw)):
            return modops.generate(self.host.ctx, self.entries)

    def test_order_and_receipt_then_current_run_still_recovers(self):
        self.assertTrue(self.generate())
        self.assertEqual(["orig", "find", "recover", "snapshot", "run", "relocate", "close"], self.calls)
        receipt = modops.load_json(self.host.mo2 / "mods" / "Pandora Output" / ".modops-generate.json")
        self.assertEqual([{"mod": "pre", "path": "q"}, {"mod": "M", "path": "p"}], receipt["in_place_moved"])
        self.calls.clear()
        self.assertFalse(self.generate())
        self.assertEqual(["orig", "find", "recover", "close"], self.calls)

    def test_relocate_runs_when_the_pandora_run_fails_and_error_stays_visible(self):
        with self.assertRaises(RuntimeError):
            self.generate(run_error=RuntimeError("timeout"))
        self.assertEqual(["orig", "find", "recover", "snapshot", "run", "relocate", "close"], self.calls)

    def test_in_place_failure_is_labelled_and_closes(self):
        import modops_pandora
        with self.assertRaises(modops.ModopsError) as caught:
            self.generate(relocate_error=modops_pandora.PandoraInPlaceError("hash"))
        self.assertIn("PANDORA_IN_PLACE", str(caught.exception))
        self.assertEqual("close", self.calls[-1])


def contextlib_stack(patches):
    import contextlib
    stack = contextlib.ExitStack()
    for patch in patches:
        stack.enter_context(patch)
    return stack


if __name__ == "__main__":
    unittest.main()
