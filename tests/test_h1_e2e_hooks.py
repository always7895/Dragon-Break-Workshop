"""H1: the end-to-end hooks wired into go (E1, E3, E4, E5, E6a, E12), all with fakes."""
import contextlib, json, struct, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC, before the program copies names of the real one
import modops, modops_loggates, modops_worldqa  # noqa: E402
def make_ctx(root, mode="VERIFY", catalogue=None):
    root = Path(root)
    profile = root / "profile"
    profile.mkdir(parents=True, exist_ok=True)
    cat = root / "catalogue.json"
    cat.write_text(json.dumps(catalogue or {}), encoding="utf-8")
    return SimpleNamespace(dry=False, catalogue=cat, profile_dir=profile, mo2=root / "mo2", ini=root / "ini", game=root / "game", _go_report={"mode": mode}, _go_launch_budget=modops.GameLaunchBudget())
class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
def _stack(patches):
    s = contextlib.ExitStack()
    for p in patches: s.enter_context(p)
    return s
class E1FinalVerify(TempCase):
    def test_run1c_post_lod_enables_outputs_in_place(self):  # Run 1c: a full re-sort after [lod] CURRENT gave ORDER_DRIFT and english_left=761
        import modops_autogen as autogen
        entries = [{"name": n} for n in ("SomeMod", "DynDOLOD Output", "Later")]
        for name, rows, plugins in (("A: first build, output row missing", "+ModOps - Conflict Patch\n+SomeMod\n+Later\n", "*A.esp\nB.esp\n*ModOps - Conflict Patch.esp\n"),
                                    ("B: output row disabled", "+ModOps - Conflict Patch\n+SomeMod\n-DynDOLOD Output\n+Later\n", "*A.esp\nB.esp\n*ModOps - Conflict Patch.esp\n"),
                                    ("C: row enabled, plugins missing or off", "+ModOps - Conflict Patch\n+SomeMod\n+DynDOLOD Output\n+Later\n", "*A.esp\nDynDOLOD.esp\nB.esp\n*ModOps - Conflict Patch.esp\n")):
            with self.subTest(name):
                ctx = make_ctx(self.root / name[0])
                for mod, files in (("SomeMod", ("A.esp", "B.esp")), ("Later", ()), ("ModOps - Conflict Patch", ("ModOps - Conflict Patch.esp",)), ("DynDOLOD Output", ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"))):
                    (ctx.mo2 / "mods" / mod).mkdir(parents=True)
                    for f in files: (ctx.mo2 / "mods" / mod / f).write_bytes(b"TES4" + mod.encode())
                (ctx.profile_dir / "modlist.txt").write_text("# header\n" + rows, encoding="utf-8")
                (ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
                (ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")
                before = autogen.lod_fingerprint(ctx, {})
                self.assertTrue(modops.enable_lod_outputs(ctx, ["DynDOLOD Output"], entries))
                modops.lock_lod_order(ctx)
                mods, active = (ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines(), modops.active_plugins_list(ctx.profile_dir)
                order = (ctx.profile_dir / "loadorder.txt").read_text(encoding="utf-8").splitlines()
                self.assertEqual((["# header", "+ModOps - Conflict Patch", "+SomeMod", "+DynDOLOD Output", "+Later"], before), (mods, autogen.lod_fingerprint(ctx, {})))
                self.assertTrue({"DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"} <= set(active) & set(order) and "B.esp" not in active and "B.esp" in order)
                self.assertEqual((["A.esp", "B.esp"], "ModOps - Conflict Patch.esp"), ([p for p in order if p in ("A.esp", "B.esp")], active[-1]))
        self.assertFalse(modops.enable_lod_outputs(ctx, ["DynDOLOD Output"], entries))  # every row and plugin already on: nothing written, no re-lock
    def test_lod_outputs_rank_by_real_catalogue_below_pinned_layers(self):  # Neon R2 P1-2: suffix-less first builds ranked -1 and went above the Conflict Patch
        import modops_autogen as autogen
        entries = json.loads((Path(__file__).resolve().parents[1] / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))["entries"]
        order = modops.sort_mods(entries)
        dyn, tex, xlod = (order.index(n) for n in ("DynDOLOD Output - E115", "TexGen Output - E114", "xLODGen Terrain Output - E113"))
        self.assertTrue(dyn < tex < xlod < order.index("ModOps - CHT Fill") < order.index("ModOps - Conflict Patch"))  # the pinned layers rank last, so a plain rank scan stops on them
        low, high = order[dyn - 1], order[xlod + 1]
        for name, pend, rows in (("first build, suffix-less", ["TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output"], ""),
                                 ("catalogue names, xLODGen row disabled", ["TexGen Output", "xLODGen Terrain Output - E113", "DynDOLOD Output - E115"], "-xLODGen Terrain Output - E113\n")):
            with self.subTest(name):
                ctx = make_ctx(self.root / name[:5])
                for mod, files in ((low, ("A.esp", "B.esp")), (high, ()), ("ModOps - CHT Fill", ("ModOps - CHT Fill.esp",)), ("ModOps - Conflict Patch", ("ModOps - Conflict Patch.esp",)), (pend[2], ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp")), (pend[0], ()), (pend[1], ())):
                    (ctx.mo2 / "mods" / mod).mkdir(parents=True)
                    for f in files: (ctx.mo2 / "mods" / mod / f).write_bytes(b"TES4" + mod.encode())
                (ctx.profile_dir / "modlist.txt").write_text(f"# header\n+ModOps - Conflict Patch\n+ModOps - CHT Fill\n+{low}\n{rows}+{high}\n", encoding="utf-8")
                plugins = "*A.esp\nB.esp\n*ModOps - CHT Fill.esp\n*ModOps - Conflict Patch.esp\n"
                (ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
                (ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")
                before = autogen.lod_fingerprint(ctx, {})
                self.assertTrue(modops.enable_lod_outputs(ctx, pend, entries))
                modops.lock_lod_order(ctx)
                mods, active = (ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines(), modops.active_plugins_list(ctx.profile_dir)
                self.assertEqual((["# header", "+ModOps - Conflict Patch", "+ModOps - CHT Fill", "+" + low, "+" + pend[2], "+" + pend[0], "+" + pend[1], "+" + high], before), (mods, autogen.lod_fingerprint(ctx, {})))
                self.assertTrue({"DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"} <= set(active) and "B.esp" not in active and "B.esp" in (ctx.profile_dir / "loadorder.txt").read_text(encoding="utf-8").splitlines())
    def test_lod_gate_writes_its_verdict_and_stops_a_drifted_order(self):
        ctx, verdict = make_ctx(self.root), {"status": "PASS", "problems": []}
        with _stack([mock.patch.object(modops, "_lod_order_inputs", lambda c: (lambda n: False, [], lambda n: [])), mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})), mock.patch.object(modops, "implicit_game_plugins", lambda c: []),
                     mock.patch("modops_autogen.lod_fingerprint", lambda c: "fp"), mock.patch("modops_lod.post_lod_report", lambda *a, **k: dict(verdict))]):
            modops.go_lod_gate(ctx, {"over_capacity": False})
            verdict.update(status="FAIL", problems=["ORDER_DRIFT: x"])
            self.assertRaisesRegex(modops.ModopsError, "ORDER_DRIFT", lambda: modops.go_lod_gate(ctx, {"over_capacity": False}))
        self.assertEqual("FAIL", json.loads((ctx.profile_dir / "modops-lod-gates.json").read_text())["status"])
        self.assertIn(modops.pagefile_report()["status"], ("REPORTED", "UNVERIFIED"))
class E3LastStep(TempCase):
    SPEC = {"new_game": {"enabled": True}}
    def run_step(self, mode="VERIFY", catalogue=None, outcome=0, status="PASS"):
        ctx = make_ctx(self.root, mode, self.SPEC if catalogue is None else catalogue)
        (ctx.profile_dir / "SkyrimPrefs.ini").write_text("[MAIN]\nbSaveOnPause=1\n", encoding="utf-8")
        (ctx.profile_dir / "modops-newgame-e3.json").unlink(missing_ok=True)  # an earlier PASS on the same inputs would be reused
        seen, ap = {}, self.root / "AlternatePerspective.esp"
        ap.write_bytes(b"")
        def cycle(spec, **kw):
            seen.update(ini=(ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8"), kw=kw)
            return {"status": status}
        with mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: n == "Light.esp", {"alternateperspective.esp": (ap, "AP")})),  mock.patch("modops_newgame.resolve_ap_refs", lambda p, order, is_light=False: seen.update(light=is_light(order[-1]) if order else None) or {"menu": ["1"], "trigger": ["2"], "start_cells": []}):
            return modops.e3_last_step(ctx, outcome, cycle=cycle), seen, ctx
    def test_e3_gating_outcomes_is_light_and_override(self):
        self.assertEqual((0, {}), self.run_step(mode="BOOT_ONLY")[:2])
        for cat in ({}, {"new_game": {"enabled": False}}, {"new_game": {"enabled": True, "ap_cycle": False}}):
            self.assertEqual((0, {}), self.run_step(catalogue=cat)[:2])
        self.assertEqual((1, {}), self.run_step(outcome=1)[:2])
        res, seen, ctx = self.run_step()
        self.assertTrue(((0, "PASS", "PASS")) == ((res, json.loads((ctx.profile_dir / "modops-newgame-e3.json").read_text())["status"], ctx._go_report["new_game_e3"])) and ("bSaveOnPause = 0" in seen["ini"] and "fAutosaveEveryXMins = 9999" in seen["ini"] and "bSaveOnPause=1" in (ctx.profile_dir / "SkyrimPrefs.ini").read_text(encoding="utf-8") and "launch" in seen["kw"] and "close" in seen["kw"] and seen["kw"]["saves_dir"] == ctx.ini / "Saves"))
        (ctx.profile_dir / "settings.ini").write_text("[General]\nLocalSaves=true\n", encoding="utf-8")
        seen_local = {}
        with mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {"alternateperspective.esp": (self.root / "AlternatePerspective.esp", "AP")})), mock.patch("modops_newgame.resolve_ap_refs", lambda p, order, is_light=False: {"menu": ["1"], "trigger": ["2"], "start_cells": []}):
            modops.go_ap_cycle(ctx, cycle=lambda spec, **kw: seen_local.update(kw) or {"status": "PASS"})
        self.assertEqual(ctx.profile_dir / "saves", seen_local["saves_dir"])
        r_fail, _, ctx_f = self.run_step(status="FAIL")
        self.assertTrue((r_fail, ctx_f._go_report["result"], ctx_f._go_report["post_verify_failure"], ctx_f._go_launch_budget.launch_attempts) == (1, "POST_VERIFY_FAILED", "E3_FAIL", 0) and "new_game_e3_launch" in ctx_f._go_report)
        r_unv, _, ctx_u = self.run_step(status="UNVERIFIED")
        self.assertEqual((0, "UNVERIFIED"), (r_unv, ctx_u._go_report["new_game_e3"]))
        with mock.patch.object(modops, "_esl_lookup", lambda c: (lambda n: False, {})):
            self.assertEqual("UNVERIFIED", modops.go_ap_cycle(make_ctx(self.root, "VERIFY", self.SPEC), cycle=lambda *a, **k: self.fail("must not launch"))["status"])
        ctx2 = make_ctx(self.root)
        ctx2.game.mkdir(parents=True)
        mod = ctx2.mo2 / "mods" / "M"
        mod.mkdir(parents=True)
        (ctx2.profile_dir / "modlist.txt").write_text("+M\n", encoding="utf-8")
        for name, flags in (("Flagged.esp", 0x200), ("Plain.esp", 0), ("Real.esl", 0)):
            (mod / name).write_bytes(b"TES4" + struct.pack("<IIII", 0, flags, 0, 0) + b"\0\0\0\0")
        is_light, _ = modops._esl_lookup(ctx2)
        self.assertTrue(is_light("Flagged.esp") and is_light("Real.esl") and not is_light("Plain.esp") and not is_light("Missing.esp"))
        class Stop(Exception):
            pass
        for keep, expected in ((True, 0), (False, 1)):
            seen = []
            with mock.patch("modops_worldqa.restore_stale_overrides", lambda p: seen.append(p)),  mock.patch("modops_worldqa.prepare_plain_launch_qa", side_effect=Stop), self.assertRaises(Stop):
                modops.launch(make_ctx(self.root), keep_open=True, keep_profile_overrides=keep)
            self.assertEqual(expected, len(seen))
class E4Mapping(unittest.TestCase):
    def test_merge_apply_and_play_skip(self):
        e4 = {"papyrus": {"status": "FAIL", "reason": "PAPYRUS_STACK_DUMP"}, "engine_fixes_preload": {"status": "UNVERIFIED", "reason": "D3DX9_42_MISSING", "blocking": True}, "community_shaders": {"status": "PASS", "reason": "CS_CLEAN_ACTIVE"}}
        gates = modops_loggates.merge_e4({"status": "PASS", "reason": "LOG_GATES_CLEAN", "blockers": []}, e4)
        self.assertEqual(("UNVERIFIED", ["PAPYRUS_STACK_DUMP"], ["engine_fixes_preload"]), (gates["status"], gates["blockers"], gates["e4_unverified"]))
        lines = modops_loggates.summary_lines(gates)
        self.assertTrue(any("papyrus" in l and "FAIL" in l for l in lines) and any("engine_fixes_preload" in l for l in lines))
        g2 = modops_loggates.merge_e4({"status": "PASS", "blockers": []}, {"skse_cosave": {"status": "UNVERIFIED", "reason": "SKSE_X"}})
        self.assertEqual(("PASS", [], ["skse_cosave"]), (g2["status"], g2["blockers"], g2["e4_unverified"]))
        for payload, exp_fin, exp_unv in (({"papyrus": {"status": "FAIL", "reason": "PAPYRUS_STACK_DUMP"}}, [("PAPYRUS_STACK_DUMP", "UNVERIFIED")], None), ({"papyrus": {"status": "UNVERIFIED", "reason": "PAPYRUS_NO_LOG"}}, [], ["papyrus"])):
            res, fin = {"status": "PASS", "game_closed": True}, []
            with mock.patch.object(modops_loggates, "evaluate_run", lambda c, a: {"status": "PASS", "reason": "LOG_GATES_CLEAN", "blockers": []}),  mock.patch.object(modops_loggates, "evaluate_e4", lambda c, a: payload):
                modops_worldqa._apply_log_gates(SimpleNamespace(), res, 123.0, lambda r, status=None: fin.append((r, status)))
            self.assertTrue(fin == exp_fin and "e4" in res["log_gates"] and (not exp_unv or res["log_gates"]["e4_unverified"] == exp_unv))
        res_err = {"status": "PASS", "game_closed": True}
        with mock.patch.object(modops_loggates, "evaluate_run", lambda c, a: {"status": "PASS", "reason": "LOG_GATES_CLEAN", "blockers": []}),  mock.patch.object(modops_loggates, "evaluate_e4", side_effect=RuntimeError("x")):
            modops_worldqa._apply_log_gates(SimpleNamespace(), res_err, 123.0, lambda *a, **k: None)
        self.assertTrue(res_err["log_gates"]["e4_unverified"] == ["E4_ERROR"] and "RuntimeError" in res_err["log_gates"]["e4_error"])
        src = Path(modops_worldqa.__file__).read_text(encoding="utf-8")
        self.assertLess(src.index('state["launched"] = time.time()'), src.index("mo2 = subprocess.Popen(command, cwd=ctx.mo2"))
class E5E6aE12Hooks(TempCase):
    CAT = {"build_pipeline": {"bodyslide": {"enabled": True}, "himbo": {"enabled": True}}}
    VACUOUS = {"status": "FAIL", "differences": ["no applicable preset to verify"], "checked": []}
    def test_e5_e6a_and_e12_hooks(self):
        ctx, seen = make_ctx(self.root, catalogue=self.CAT), {}
        with mock.patch("modops_build_pipeline.e5_report", lambda c, b, **k: (seen.update(body=b, kw=k), {"schema": "x", "status": "FAIL"})[1]),  self.assertRaises(modops.ModopsError):
            modops.go_e5_report(ctx)
        self.assertEqual(("FAIL", {"enabled": True}, {"enabled": True}), (json.loads((ctx.profile_dir / "modops-e5.json").read_text())["status"], seen["body"], seen["kw"]["himbo"]))
        for st in ("PASS", "UNVERIFIED"):
            with mock.patch("modops_build_pipeline.e5_report", lambda c, b, **k: {"schema": "x", "status": st}):
                self.assertEqual(st, modops.go_e5_report(ctx)["status"])
        c_no = make_ctx(self.root / "no", catalogue={"build_pipeline": {}})
        self.assertTrue(modops.go_e5_report(c_no) is None and not (c_no.profile_dir / "modops-e5.json").exists())
        c_smoke = make_ctx(self.root / "smoke", catalogue=self.CAT)
        c_smoke.size = 0
        self.assertTrue(modops.go_e5_report(c_smoke) is None and not (c_smoke.profile_dir / "modops-e5.json").exists())
        with mock.patch("modops_build_pipeline.e5_report", side_effect=OSError("x")):
            self.assertEqual("UNVERIFIED", modops.go_e5_report(ctx)["status"])
        src = Path(modops.__file__).read_text(encoding="utf-8")
        self.assertLess(src.index("generate(ctx, go.entries)"), src.index("go_e5_report(ctx)  # E5"))
        self.assertLess(src.index("require_mcm_presets(report)"), src.index("go_mcm_verify(ctx, presets, report)  # E6a"))
        c6 = make_ctx(self.root)
        with mock.patch("modops_mcm.verify_applied", lambda c, p: {"status": "PASS", "differences": []}):
            self.assertEqual("PASS", modops.go_mcm_verify(c6, {})["status"])
        with mock.patch("modops_mcm.verify_applied", lambda c, p: {"status": "FAIL", "differences": [{"key": "a"}]}),  self.assertRaises(modops.ModopsError):
            modops.go_mcm_verify(c6, {})
        self.assertEqual("FAIL", json.loads((c6.profile_dir / "modops-mcm-verify.json").read_text())["status"])
        with mock.patch("modops_mcm.verify_applied", lambda c, p: dict(self.VACUOUS)):
            self.assertTrue(("UNVERIFIED") == (modops.go_mcm_verify(c6, {}, {"presets": {"a": {"outcome": "SKIPPED"}}})["status"]) and ("UNVERIFIED") == (c6._go_report["mcm_verify"]))
            self.assertRaises(modops.ModopsError, lambda: modops.go_mcm_verify(c6, {}, {"presets": {"a": {"outcome": "APPLIED"}}}))
            self.assertEqual("FAIL", c6._go_report["mcm_verify"])
        c12 = make_ctx(self.root)
        with mock.patch("modops_refcount.count_refs", lambda *a: {"status": "FAIL", "spec_count": 9, "total": 10}):
            self.assertEqual("FAIL", modops.go_refcount_report(c12)["status"])
        self.assertTrue((c12.profile_dir / "modops-refcount.json").is_file())
        with mock.patch("modops_refcount.count_refs", side_effect=ValueError("x")): r12 = modops.go_refcount_report(c12)
        self.assertEqual(("FAIL", "ValueError: x", r12), (r12["status"], r12["error"], modops.load_json(c12.profile_dir / "modops-refcount.json")))
class E13PandoraInPlaceHook(unittest.TestCase):
    def setUp(self):
        from fixture import FakeMO2
        class Host(FakeMO2, unittest.TestCase):
            def runTest(self): pass
        self.host = Host()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.host.ctx.profile_dir.mkdir(exist_ok=True)
        (self.host.ctx.profile_dir / "modlist.txt").write_text("+First\n", encoding="utf-8")
        exe = self.host.base / "Pandora.exe"
        exe.write_bytes(b"x")
        self.host.ctx.pandora, self.entries, self.calls = exe, [self.host.entry("Pandora Engine")], []
    def generate(self, run_error=None, relocate_error=None):
        import modops_pandora
        calls = self.calls
        def run(*a, **k):
            calls.append("run")
            if run_error: raise run_error
        def back(*a):
            calls.append("back")
            if relocate_error and "run" in calls: raise relocate_error
            return [{"mod": "M", "path": "p"} if "run" in calls else {"mod": "pre", "path": "q"}]
        with _stack([mock.patch.object(modops_pandora, "put_originals_back", back), mock.patch.object(modops_pandora, "keep_originals", lambda *a: calls.append("keep")), mock.patch.object(modops, "run_mo2_generator", run), mock.patch.object(modops, "write_profile")]):
            return modops.generate(self.host.ctx, self.entries)
    def test_order_recovery_and_failure_cleanup(self):
        import modops_pandora
        self.assertTrue((self.generate()) and (["back", "keep", "run", "back"]) == (self.calls))
        receipt = modops.load_json(self.host.mo2 / "mods" / "Pandora Output" / ".modops-generate.json")
        self.assertEqual([{"mod": "pre", "path": "q"}, {"mod": "M", "path": "p"}], receipt["in_place_moved"])
        self.calls.clear()
        self.assertTrue(not (self.generate()) and (["back"]) == (self.calls))
        self.setUp()
        self.assertRaises(RuntimeError, lambda: self.generate(run_error=RuntimeError("timeout")))
        self.assertEqual(["back", "keep", "run", "back"], self.calls)
        self.setUp()
        with self.assertRaises(modops.ModopsError) as caught: self.generate(relocate_error=modops_pandora.PandoraInPlaceError("hash"))
        self.assertTrue("PANDORA_IN_PLACE" in str(caught.exception) and self.calls[-1] == "back")
