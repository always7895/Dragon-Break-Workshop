"""Grass controller integration tests using only synthetic TEMP installations."""
import contextlib, io, subprocess, unittest
from unittest import mock
from fixture import FakeMO2, modops
from modops_conflicts import scan_files
import modops_mcm, modops_stability as stability

class GrassWiringSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir()
        for n, t in (("modlist.txt", "# synthetic\n"), ("plugins.txt", "*Skyrim.esm\n"), ("loadorder.txt", "Skyrim.esm\n")):
            modops.write_text(self.profile / n, t)
        self.args.soak_minutes, self.args.qa_save, self.output = 1, None, self.mo2 / "mods/Grass Cache"

    def configure(self, *, enabled=True, timeout=None, output="Grass Cache"):
        modops.write_json(self.ctx.catalogue, {"entries": [], "scale": {"grass_precache": enabled, **({"grass_timeout_seconds": timeout} if timeout is not None else {})},
                                               "grass_generator": {"output_mod": output}})

    def run_go_mocked(self, grass, *, cht=None, repair=None):
        with contextlib.ExitStack() as s:
            for p in (
                mock.patch.object(modops.Context, "validate_live"), mock.patch.object(modops, "require_owned_profile"),
                mock.patch.object(modops, "require_job_breakaway"), mock.patch.object(modops, "repair_mod_acls"),
                mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"), mock.patch.object(modops, "ensure_skse"),
                mock.patch.object(modops, "ensure_engine_part2"), mock.patch.object(modops, "check_skse_sources", return_value=[]),
                mock.patch.object(modops, "acquire", return_value={}), mock.patch.object(modops, "go_loot", return_value={"status": "SKIPPED"}),
                mock.patch.object(modops, "generate", return_value=False), mock.patch.object(modops, "localize"),
                mock.patch.object(modops, "go_cht_fill", side_effect=cht and (lambda c, **_: cht(c))), mock.patch.object(modops, "repair_active_masters", side_effect=repair),
                mock.patch.object(modops, "run_one_game_stage", return_value=0), mock.patch.object(modops, "prune", side_effect=AssertionError("no prune")),
                mock.patch.object(modops_mcm, "apply", return_value={"blockers": []}), mock.patch.object(stability, "capacity", return_value={"over_capacity": False}),
                mock.patch.object(stability, "tune", return_value={}), mock.patch.object(stability, "skse_scan", return_value={}),
                mock.patch.object(stability, "hardware_report", return_value={"free_ram_gb": 32.0}), mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
                mock.patch("modops_models.detect", return_value={"schema": "modops.models.v1", "backends": [], "jobs": {"translate": [], "vision": []}, "billing_guard": "FREE_SUBSCRIPTION_OR_CPU_ONLY", "model_count": 0}),
                mock.patch.object(stability, "grass_precache", side_effect=grass),
                mock.patch.object(stability, "baseline_status", return_value={"ready": True, "blockers": [], "unverified": []}),
                mock.patch.object(stability, "soak", side_effect=AssertionError("default go must not soak")),
            ):
                s.enter_context(p)
            return modops.run_go(self.args)

    def test_profile_retention_prune_priority_and_cli_timeouts(self):
        self.configure()
        self.output.mkdir()
        (self.output / "owner.dat").write_bytes(b"keep")
        unrel = self.mo2 / "mods/Other Cache"
        unrel.mkdir()
        modops.write_text(self.profile / "modlist.txt", "-Grass Cache\n+Other Cache\n")
        modops.write_profile(self.ctx, [])
        rows = (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue("-Grass Cache" in rows and "+Grass Cache" not in rows and "+Other Cache" not in rows and any(r.startswith("-ModOps ") and r.endswith("_separator") for r in rows))
        modops.prune(self.ctx, [], archives=False)
        self.assertEqual((b"keep", False, "NEEDS_PRECACHE"), ((self.output / "owner.dat").read_bytes(), unrel.exists(), stability.grass_precache(self.ctx)["status"]))
        modops.write_text(self.profile / "modlist.txt", "+Grass Cache\n")
        modops.write_profile(self.ctx, [])
        self.assertIn("+Grass Cache", (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines())
        modops.prune(self.ctx, [], archives=False)
        self.assertTrue(self.output.is_dir())
        self.catalog([])
        modops.write_profile(self.ctx, [])
        self.assertNotIn("+Grass Cache", (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines())
        modops.prune(self.ctx, [], archives=False)
        self.assertFalse(self.output.exists())
        self.configure()
        for folder, raw in ((self.output, b"cache"), (self.mo2 / "mods/Other", b"other")):
            (folder / "Grass").mkdir(parents=True)
            (folder / "Grass/tamrielx0y0.cgid").write_bytes(raw)
        modops.write_text(self.profile / "modlist.txt", "+Grass Cache\n+Other\n")
        modops.write_profile(self.ctx, [self.entry("Other")])
        en = [l[1:] for l in (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines() if l.startswith("+")]
        self.assertEqual("Grass Cache", next(r for r in scan_files(self.mo2 / "mods", list(reversed(en))) if r["file"].casefold() == "grass/tamrielx0y0.cgid")["winner"])
        argv = ["grass", "--profile", "Smoke", "--mo2", str(self.mo2), "--game-root", str(self.game), "--ini-dir", str(self.ini), "--catalog", str(self.ctx.catalogue), "--execute"]
        for cfg_t, exp_t in ((None, 10800), (237, 237)):
            self.configure(timeout=cfg_t)
            with mock.patch.object(stability, "grass_precache", return_value={"status": "PASS", "runtime_evidence": "UNVERIFIED"}) as g:
                self.assertEqual(0, modops.main(argv))
            self.assertEqual((True, exp_t), (g.call_args.kwargs["execute"], g.call_args.kwargs["timeout_seconds"]))

    def test_run1c_one_grass_check_per_profile_state(self):  # Run 1c printed [grass] NEEDS_PRECACHE 12 times in one go
        self.configure(enabled=False)
        plugins, calls = self.profile / "plugins.txt", []
        grass = lambda ctx, *, execute=False, timeout_seconds=3600: (calls.append((plugins.read_text(encoding="utf-8"), execute)), {"status": "NEEDS_PRECACHE"})[1]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, self.run_go_mocked(grass))
        # first check, the rechecks after the grass policy's and the MCM runtime settings' own Skyrim.ini writes, then the generate pass
        self.assertEqual((4, 4, 0), (len(calls), out.getvalue().count("[grass] NEEDS_PRECACHE: offline cache evidence only"), sum(ex for _, ex in calls)))
        calls.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.run_go_mocked(grass))
        steady = len(calls)
        edits = (lambda _: plugins.write_text(plugins.read_text(encoding="utf-8") + "*CHT.esp\n", encoding="utf-8"),  # load order
                 lambda _: (self.ini / "SkyrimCustom.ini").write_text("[Grass]\niMinGrassSize=60\n", encoding="utf-8"),  # an INI the grass inputs hash
                 lambda _: (self.mo2 / "overwrite" / "Patch.esp").write_bytes(b"TES4"))  # a plugin rewritten in place
        for n, edit in enumerate(edits):
            calls.clear()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, self.run_go_mocked(grass, cht=edit))
            self.assertEqual(steady + 1, len(calls))
            if n == 0: self.assertEqual([False, True], ["CHT.esp" in c for c, _ in calls][:2])
        def flaky(ctx, **kw):  # a check that errored is never memoised
            if not calls:
                calls.append(("", False))
                raise OSError("grass inputs locked")
            return grass(ctx, **kw)
        calls.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, self.run_go_mocked(flaky))
        self.assertEqual(steady + 1, len(calls))
        self.args.no_world_qa, counts = False, {}  # VERIFY runs the post-verify grass step
        for status in ("SKIPPED", "SKIPPED", "DONE", "FAILED"):  # a post-verify grass run that generated or failed is checked again (the generate pass cleared the memo)
            calls.clear()
            with mock.patch.object(modops, "_post_verify_grass", lambda *a, s=status: {"status": s}), mock.patch.object(modops, "_lod_decision", lambda c, o: (False, "off")), mock.patch.object(modops, "go_readback_failed", lambda c, o: False), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(int(status == "FAILED"), self.run_go_mocked(grass))  # GRASS_FAILED fails go
            counts[status] = len(calls)
        self.assertEqual((counts["SKIPPED"] + 1, counts["SKIPPED"] + 1), (counts["DONE"], counts["FAILED"]))

    def test_generated_lod_defers_post_verify_grass_until_after_lod(self):  # a pre-LOD grass build would bind the pre-LOD conflict patch and Seasons INI
        import modops_autogen
        self.configure(enabled=False)
        self.args.no_world_qa, real_failed = False, modops.post_verify_failed
        for status, pending in (("DONE", ["DynDOLOD Output"]), ("FAILED", ["DynDOLOD Output"]), ("DONE", [])):
            seen, reports, fails = [], [], []
            with contextlib.ExitStack() as s:
                for p in (mock.patch.object(modops, "_post_verify_grass", lambda *a, s=status: (seen.append(s), {"status": s})[1]), mock.patch.object(modops, "_lod_decision", lambda c, o: (True, "VERIFY passed")),
                          mock.patch.object(modops_autogen, "autogen_lod", lambda *a, execute=True, **k: {"status": "NEEDS_GENERATION" if execute is False else "RAN"}),
                          mock.patch.object(modops, "_post_verify_lod", lambda c, e, pend=pending: (seen.append("lod"), {"status": "CURRENT", **({"pending": pend} if pend else {})})[1]),
                          mock.patch.object(modops, "finish_after_lod", lambda *a: 0), mock.patch.object(modops, "go_readback_failed", lambda c, o: False),
                          mock.patch.object(modops, "final_english_report", lambda c: reports.append(c)), mock.patch.object(modops, "post_verify_failed", lambda c, w: (fails.append(w), real_failed(c, w))),
                          contextlib.redirect_stdout(io.StringIO())):
                    s.enter_context(p)
                self.assertEqual(int(status == "FAILED"), self.run_go_mocked(lambda ctx, **kw: {"status": "NEEDS_PRECACHE"}))
            self.assertEqual((["lod", status], 1, ["GRASS_FAILED"] if status == "FAILED" else []), (seen, len(reports), fails))
            if fails: self.assertEqual("GRASS_FAILED", reports[-1]._go_report["post_verify_failure"])

    def test_go_rechecks_consumer_config_advisory_and_safety_errors(self):
        self.configure(timeout=251)
        plugins = self.profile / "plugins.txt"
        cached, calls, repairs = {"value": plugins.read_text(encoding="utf-8")}, [], iter(["Sort", "MasterBefore"])
        def grass(ctx, *, execute=False, timeout_seconds=3600):
            cur = plugins.read_text(encoding="utf-8")
            calls.append((cur, execute, timeout_seconds))
            if cur == cached["value"]:
                return {"status": "ALREADY_DONE", "runtime_evidence": "UNVERIFIED"}
            if not execute:
                return {"status": "NEEDS_PRECACHE"}
            cached["value"] = cur
            return {"status": "PASS", "runtime_evidence": "UNVERIFIED"}
        append = lambda n: plugins.write_text(plugins.read_text(encoding="utf-8") + f"*{n}.esp\n", encoding="utf-8")
        self.assertEqual(0, self.run_go_mocked(grass, cht=lambda _: append("CHT"), repair=lambda _: append(next(repairs))))
        st = modops.load_json(self.profile / "modops-grass-status.json")
        self.assertTrue(any("CHT.esp" in c and ex for c, ex, _ in calls) and any("MasterBefore.esp" in c and ex for c, ex, _ in calls)
                        and not any("Isolated.esp" in c for c, _, _ in calls) and all(t == 251 for _, ex, t in calls if ex)
                        and st["status"] in ("PASS", "ALREADY_DONE") and st["runtime_evidence"] == "UNVERIFIED" and plugins.read_text(encoding="utf-8") == cached["value"])
        enabled, c2 = [False], []
        g_cons = lambda ctx, *, execute=False, timeout_seconds=3600: (c2.append((execute, timeout_seconds)), enabled.__setitem__(0, True) if execute else None,
                                                                      {"status": "ALREADY_DONE" if enabled[0] else "NEEDS_CONSUMER_CONFIG"})[2]
        self.assertEqual(0, self.run_go_mocked(g_cons))
        st2 = modops.load_json(self.profile / "modops-grass-status.json")
        self.assertEqual(([(True, 251)], "ALREADY_DONE", "UNVERIFIED"), ([c for c in c2 if c[0]], st2["status"], st2["runtime_evidence"]))
        self.configure()
        att, out = [], io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, self.run_go_mocked(lambda ctx, *, execute=False, **kw: (att.append(1), (_ for _ in ()).throw(ValueError("game Data config requires manual change")))[1] if execute else {"status": "NEEDS_CONSUMER_CONFIG"}))
        st3 = modops.load_json(self.profile / "modops-grass-status.json")
        self.assertTrue(len(att) == 1 and "[grass] WARNING:" in out.getvalue() and st3["status"] == "SKIPPED" and "manual change" in st3["reason"])
        for err in (ValueError("bad input"), OSError("disk error"), subprocess.TimeoutExpired("fake generator", 3)):
            self.configure()
            modops.write_json(self.profile / "modops-grass-status.json", {"status": "ALREADY_DONE", "runtime_evidence": "UNVERIFIED"})
            a_err = []
            self.assertEqual(0, self.run_go_mocked(lambda ctx, *, execute=False, err=err, a_err=a_err, **kw: (a_err.append(1), (_ for _ in ()).throw(err))[1] if execute else {"status": "NEEDS_PRECACHE"}))
            s_err = modops.load_json(self.profile / "modops-grass-status.json")
            self.assertTrue(s_err["status"] == "SKIPPED" and len(a_err) == 1 and str(err) in s_err["reason"])
        for msg in ("snapshot failed", "rollback failed"):
            self.configure()
            with self.assertRaisesRegex(stability.GrassSafetyError, msg):
                self.run_go_mocked(lambda ctx, *, execute=False, msg=msg, **kw: (_ for _ in ()).throw(stability.GrassSafetyError(msg)) if execute else {"status": "NEEDS_PRECACHE"})
        self.configure()
        def g_ctx(ctx, *, execute=False, **kw):
            if execute:
                try:
                    raise stability.GrassSafetyError("snapshot failed")
                except stability.GrassSafetyError:
                    raise OSError("cleanup failed")
            return {"status": "NEEDS_PRECACHE"}
        with self.assertRaisesRegex(OSError, "cleanup failed") as caught:
            self.run_go_mocked(g_ctx)
        self.assertIsInstance(caught.exception.__context__, stability.GrassSafetyError)
