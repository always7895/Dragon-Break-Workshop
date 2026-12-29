import contextlib, io, subprocess, unittest
from unittest import mock
from fixture import FakeClock, FakeMO2, go_stubs, make_hooks, modops, put, pm, po, rbytes, rtxt, md, ae, at
from modops_conflicts import scan_files
import modops_stability as stability

class GrassWiringSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir()
        for n, t in (("modlist.txt", "# synthetic\n"), ("plugins.txt", "*Skyrim.esm\n"), ("loadorder.txt", "Skyrim.esm\n")):
            modops.write_text(self.profile / n, t)
        self.output = self.mp('Grass Cache')

    def configure(self, *, enabled=True, timeout=None, output="Grass Cache"):
        modops.write_json(self.ctx.catalogue, {"entries": [], "scale": {"grass_precache": enabled, **({"grass_timeout_seconds": timeout} if timeout is not None else {})},
                                               "grass_generator": {"output_mod": output}})

    def run_go_mocked(self, grass, *, generate=None):
        with contextlib.ExitStack() as s:
            for p in (
                *go_stubs(self.base), po(modops, "require_owned_profile"), po(modops, "require_job_breakaway"), po(modops, "localize"),
                po(modops, "go_cht_fill"), po(modops, "repair_active_masters"), po(modops, "generate", False, se=generate),
                po(modops, "run_one_game_stage", 0), pm("modops_autogen.default_hooks", make_hooks(FakeClock())), pm("modops_done.grass_off",
                    False), po(modops, "prune", se=AssertionError("no prune")),
                po(stability, "grass_precache", se=grass),
            ):
                s.enter_context(p)
            return modops.run_go(self.args)

    def test_profile_retention_prune_priority_and_cli_timeouts(self):
        self.configure()
        put(self.output / "owner.dat", b"keep"), put(self.output / ".modops-grass.json", b"{}")
        unrel = self.mp('Other Cache')
        put(unrel / ".modops-install.json", "{}")
        modops.write_text(self.profile / "modlist.txt", "-Grass Cache\n+Other Cache\n")
        modops.write_profile(self.ctx, [])
        rows = rtxt(self.profile / "modlist.txt").splitlines()
        at("-Grass Cache" in rows and "+Grass Cache" not in rows and "+Other Cache" not in rows and "-自動產生（請勿刪除）_separator" in rows)
        modops.prune(self.ctx, [], archives=False)
        ae((b"keep", False, "NEEDS_PRECACHE"), (rbytes(self.output / "owner.dat"), unrel.exists(), stability.grass_precache(self.ctx)["status"]))
        modops.write_text(self.profile / "modlist.txt", "+Grass Cache\n")
        modops.write_profile(self.ctx, [])
        self.assertIn("+Grass Cache", rtxt(self.profile / "modlist.txt").splitlines())
        modops.prune(self.ctx, [], archives=False)
        at(self.output.is_dir())
        self.catalog([])
        modops.write_profile(self.ctx, [])
        self.assertNotIn("+Grass Cache", rtxt(self.profile / "modlist.txt").splitlines())
        modops.prune(self.ctx, [], archives=False)
        self.assertFalse(self.output.exists())
        self.configure()
        for folder, raw in ((self.output, b"cache"), (self.mp('Other'), b"other")):
            md(folder / "Grass")
            put(folder / "Grass/tamrielx0y0.cgid", raw)
        modops.write_text(self.profile / "modlist.txt", "+Grass Cache\n+Other\n")
        modops.write_profile(self.ctx, [self.entry("Other")])
        en = [l[1:] for l in rtxt(self.profile / "modlist.txt").splitlines() if l.startswith("+")]
        ae("Grass Cache", next(r for r in scan_files(self.mo2 / "mods", list(reversed(en))) if r["file"].casefold() == "grass/tamrielx0y0.cgid")["winner"])
        argv = ["grass", *self.cli_args(), "--execute"]
        for cfg_t, exp_t in ((None, 10800), (237, 237)):
            self.configure(timeout=cfg_t)
            with po(stability, "grass_precache", {"status": "PASS", "runtime_evidence": "UNVERIFIED"}) as g:
                ae(0, modops.main(argv))
            ae((True, exp_t), (g.call_args.kwargs["execute"], g.call_args.kwargs["timeout_seconds"]))

    def status(self): return modops.load_json(self.profile / "modops-grass-status.json")

    def test_go_builds_grass_once_after_the_last_plugin_change(self):
        self.configure(timeout=251)
        plugins = self.profile / "plugins.txt"
        calls = []
        built = lambda: any(ex for _, ex, _ in calls)
        def grass(ctx, *, execute=False, timeout_seconds=None):
            calls.append((rtxt(plugins), execute, timeout_seconds))
            return {"status": "PASS" if execute else "ALREADY_DONE" if built() else "NEEDS_PRECACHE"}
        ae(0, self.run_go_mocked(grass, generate=lambda *_: plugins.write_text(rtxt(plugins) + "*PG_1.esp\n", "utf-8")))
        ae(
            ([(True, 251)], ("ALREADY_DONE", "UNVERIFIED", "DONE"),),
            ([("PG_1.esp" in text, t) for text, ex, t in calls if ex],
             (self.status()["status"], self.status()["runtime_evidence"], self.status()["build"]["status"]),),
        )
        enabled = []
        ae(0, self.run_go_mocked(lambda ctx, *, execute=False, **kw: (enabled.append(1) if execute else None,
            {"status": "ALREADY_DONE" if enabled else "NEEDS_CONSUMER_CONFIG"})[1]))
        ae((1, "ALREADY_DONE"), (len(enabled), self.status()["status"]))

    def test_a_failed_build_is_reported_and_a_safety_error_stops_the_go(self):
        self.configure()
        def failing(exc, tries):
            def grass(ctx, *, execute=False, **kw):
                if not execute: return {"status": "NEEDS_PRECACHE"}
                tries.append(1)
                raise exc
            return grass
        for err in (ValueError("bad input"), OSError("disk error"), subprocess.TimeoutExpired("fake generator", 3)):
            tries, out = [], io.StringIO()
            with contextlib.redirect_stdout(out): ae(0, self.run_go_mocked(failing(err, tries)))
            (self.profile / "modops-grass-auto.json").unlink(missing_ok=True)
            at(len(tries) == 1 and self.status()["status"] == "NEEDS_PRECACHE" and str(err) in self.status()["build"]["error"] and "草地快取沒有建好" in out.getvalue())
        wrapped = OSError("cleanup failed")
        wrapped.__context__ = stability.GrassSafetyError("snapshot failed")
        for err in (stability.GrassSafetyError("rollback failed"), wrapped):
            with self.assertRaises(type(err)): self.run_go_mocked(failing(err, []))
