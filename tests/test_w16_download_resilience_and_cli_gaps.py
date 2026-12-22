"""W16: active downloads, update version/date guards, Nexus cooldown, CLI refusals, Basalt resume and PEX font markup."""
import argparse, contextlib, io, json, os, sys, time, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put
import modops_hostlock as hl, modops_models as models, modops_nexus_api as nx, modops_stability as st, modops_translate as tr
import test_t32_pex_notifications as _pex

class DownloadResilience(FakeMO2, unittest.TestCase):
    def test_active_aria2_and_fresh_archives_are_never_quarantined(self):
        row = self.entry("Wanted", kind="nexus", modid=7, fileid=8, archive="wanted.zip")
        arc, side = put(self.ctx.downloads / "wanted.zip", b"half"), put(self.ctx.downloads / "wanted.zip.aria2", b"x")
        for sidecar, age, kept in ((True, 120, True), (False, 0, True), (False, 120, False)):
            if not sidecar: side.unlink(missing_ok=True)
            os.utime(arc, (time.time() - age,) * 2)
            with self.subTest(sidecar=sidecar, age=age):
                self.assertEqual(not sidecar, arc in list(modops._nexus_watch_files(self.ctx, include_browser=False)))
                with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [] for d in ds}), contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(modops.ModopsError, "waiting for 1"):
                    modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
                self.assertEqual((kept, not kept), (arc.is_file(), (self.ctx.downloads / modops.QUARANTINE_DIR / arc.name).is_file()))
    def test_dates_never_compare_with_versions_and_older_uploads_are_ignored(self):
        for new, old, want in (("2022-10-20", "4.1.1", False), ("4.1.1", "2022-10-20", False), ("2026-12-22", "2026-12-01", True), ("2026-12-01", "2026-12-22", False), ("4.1.2", "4.1.1", True)):
            with self.subTest(new=new, old=old): self.assertIs(want, modops.version_newer(new, old))
        self.assertTrue(modops.version_newer("1.2S", "1.2L"))  # the letters alone look newer; only the upload date tells
        for uploaded, want in ((100, []), (300, [2])):
            files = [{"fileId": i, "name": "Mod", "version": v, "category": "MAIN", "uploaded_timestamp": ts} for i, v, ts in ((1, "1.2L", 200), (2, "1.2S", uploaded))]
            with self.subTest(uploaded=uploaded): self.assertEqual(want, [f["fileId"] for f in nx.newer_files({"file_name": "Mod", "fileid": 1}, files, "1.2L", 1)])
    def test_rate_limit_cooldown_stops_the_next_run_before_any_call(self):
        limited = modops.ModopsError("Nexus API rate limited; Retry-After 120s")
        look = lambda fn: nx.update_lookups(self.ctx, [1], [], files=fn, latest=mock.Mock(), query=fn)[0]
        with self.assertRaisesRegex(modops.ModopsError, "rate limited"): look(mock.Mock(side_effect=limited))(1)
        self.assertAlmostEqual(time.time() + 120, nx.update_cache(self.ctx).get("cooldown_until"), delta=30)
        with self.assertRaisesRegex(modops.ModopsError, "rate limited until"): look(idle := mock.Mock())(1)
        idle.assert_not_called()

class CliAndHostGaps(FakeMO2, unittest.TestCase):
    def test_tune_c1_dry_run_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as caught: modops.main(["tune", "--profile", "P", "--c1", "--dry-run"])
        self.assertEqual((2, True), (caught.exception.code, "exclusive" in err.getvalue()))
    def test_only_read_only_commands_skip_the_host_lock(self):
        for line, want in (("go --help", True), ("plan --sizes-json", True), ("models --list", True), ("go", False), ("plan", False), ("models --test", False), ("models --list --test", False)):
            with self.subTest(line=line): self.assertIs(want, modops._skip_hostlock(["modops.py", *line.split()]))
    def test_go_resumes_basalt_only_once_skyrim_is_gone(self):
        env = {k: v for k, v in os.environ.items() if k not in ("MODOPS_NO_MODEL_CONFIG", "MODOPS_AUTO_RESUME_BASALT", hl.TOKEN_ENV)}
        with mock.patch.dict(os.environ, {**env, hl.LOCK_ENV: str(self.base / "host.lock")}, clear=True), mock.patch.dict(sys.modules), mock.patch.object(models, "ensure_executor_server") as start:
            marker = put(hl.basalt_resume_path(), json.dumps({"stopped_at": time.time()}))
            sys.modules.pop("unittest", None)  # the hook is off under unittest
            for pids, calls in (({7}, 0), (set(), 1)):
                with mock.patch.object(st, "skyrim_pids", return_value=pids), hl.held("modops go"): pass
                self.assertEqual((calls, not calls), (start.call_count, marker.exists()))
        start.assert_called_once_with("basalt", timeout=0)
    def test_soak_claims_the_game_launch_before_popen(self):
        ctx = SimpleNamespace(mo2=self.base, profile="P", profile_dir=self.base, game=self.base)
        with mock.patch.multiple(st, skyrim_pids=lambda *a, **k: set(), latest_crash=lambda *a, **k: None, require_desktop_lease=lambda *a: None, START_COMMAND="", stop_owned_skyrim=mock.DEFAULT), \
                mock.patch.object(st.subprocess, "Popen") as popen, mock.patch.object(modops, "game_launch_claim", side_effect=modops.ModopsError("need 24")) as claim:
            self.assertRaisesRegex(modops.ModopsError, "need 24", st.live_soak_probe, ctx)
        claim.assert_called_once_with(ctx)
        popen.assert_not_called()
    def test_decision_models_are_tested_with_choice(self):
        for name, job in (("nemotron-decision", "choice"), ("piccolo-vl", "choice"), ("claude-cli", "translate")):
            listing = {"backends": [{"name": name, "status": "AVAILABLE", "models": ["m"]}], "jobs": {}}
            with self.subTest(name=name), mock.patch.object(models, "detect", return_value=listing), mock.patch.object(models, "run", return_value={"status": "OK"}) as run, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, modops.run_models_command(argparse.Namespace(models_argv=["--test"])))
                self.assertEqual(job, run.call_args.args[0])
    def test_unsafe_tools_backends_are_refused_as_primary(self):
        cfg = put(self.base / "settings.json", "{}")
        for bad in ("codex-cli", "dsh"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "UNSAFE_TOOLS"): models.set_primary_backend(cfg, backend=bad)
        self.assertEqual("{}", cfg.read_text(encoding="utf-8"))
    def test_pex_font_fragment_is_filtered_and_real_text_kept(self):
        frag, real = "<Font color='#cccc00' size='", "<Font color='#cccc00'>Your item is ready</Font>"
        names = [b"Debug", b"Notification", b"::nonevar", b"fn", frag.encode(), real.encode()]
        calls = [(25, [(1, 0), (1, 1), (1, 2), (3, 1), (2, i)]) for i in (4, 5)]
        self.assertEqual({real}, set(tr.pex_literals("W16Unlisted", _pex.make_pex(names, functions=[(3, calls)]))))
