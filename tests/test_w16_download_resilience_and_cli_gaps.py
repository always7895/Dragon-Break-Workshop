"""W16: active downloads, update version/date guards, Nexus cooldown, CLI refusals, Basalt resume and PEX font markup."""
import argparse, contextlib, io, json, os, sys, time, unittest, urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops, put
import modops_hostlock as hl, modops_models as models, modops_nexus_api as nx, modops_stability as st, modops_translate as tr
import test_t32_pex_notifications as _pex
GH_URL = "https://api.github.com/repos/a/b/releases/latest"

def http_error(code): return urllib.error.HTTPError(GH_URL, code, "", {}, None)
def quiet(): return contextlib.redirect_stdout(io.StringIO())
def upload(i, version, ts=None): return {"fileId": i, "name": "Mod", "version": version, "category": "MAIN", **({"uploaded_timestamp": ts} if ts else {})}
def newer(*files): return [f["fileId"] for f in nx.newer_files({"file_name": "Mod", "fileid": 1}, files, "1.2L", 1)]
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
    def test_only_partial_download_sidecars_hide_an_archive(self):
        arc = put(self.ctx.downloads / "w.zip", b"x")
        for suffix, listed in ((".aria2", False), (".ARIA2", False), (".part", False), (".crdownload", False), (".tmp", False), (".txt", True), (".meta", True)):
            side = put(self.ctx.downloads / f"w.zip{suffix}", b"x")
            with self.subTest(suffix=suffix): self.assertIs(listed, arc in list(modops._nexus_watch_files(self.ctx, include_browser=False)))
            side.unlink()
    def test_undated_letter_variants_are_editions_but_a_higher_number_is_an_update(self):
        for new, ts, want in (("1.2S", None, []), ("1.3", None, [2]), ("1.3", 300, [2]), ("1.3", 100, []), ("1.1", 300, [])):
            with self.subTest(new=new, ts=ts): self.assertEqual(want, newer(upload(1, "1.2L", ts and 200), upload(2, new, ts)))
    def test_unknown_archives_are_quarantined_after_sixty_seconds(self):
        row, match = self.entry("W", kind="nexus", modid=7, fileid=8, archive="w.zip"), {"modId": 7, "fileId": 8}
        for age, matches, kept in ((-3600, [], True), (0, [], True), (50, [], True), (9999, [match], True), (70, [], False)):
            arc = put(self.ctx.downloads / "w.zip", b"half%d" % age)
            os.utime(arc, (time.time() - age,) * 2)
            with self.subTest(age=age, matches=matches), quiet(), mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: matches for d in ds}):
                with contextlib.nullcontext() if matches else self.assertRaisesRegex(modops.ModopsError, "waiting for 1"): modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
                self.assertEqual((kept, not kept), (arc.exists(), any((self.ctx.downloads / modops.QUARANTINE_DIR).glob("w*.zip"))))
    def test_empty_md5_answers_are_asked_again_after_an_hour(self):
        arc = put(self.ctx.downloads / "other.zip", b"zz")
        key = f"{arc}|{(info := arc.stat()).st_size}|{info.st_mtime_ns}"
        for age, queries in ((60, 0), (3700, 1)):
            modops.write_json(self.ctx.downloads / ".modops-nexus-cache.json", {key: {"md5": modops.md5(arc), "matches": [], "checked": time.time() - age}})
            with self.subTest(age=age), quiet(), mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [] for d in ds}) as net:
                with self.assertRaisesRegex(modops.ModopsError, "waiting for 1"): modops.resolve_nexus(self.ctx, [self.entry("W", kind="nexus", modid=7, fileid=8, archive="w.zip")], wait_seconds=0)
                self.assertEqual(queries, net.call_count)
    def test_verified_local_archives_install_while_nexus_is_down(self):
        good, unknown = put(self.ctx.downloads / "g.zip", b"good"), put(self.ctx.downloads / "u.zip", b"unknown")
        rows = [{**self.entry("G", kind="nexus", modid=1, fileid=2, archive="g.zip"), "md5": modops.md5(good)}, self.entry("U", kind="nexus", modid=3, fileid=4, archive="u.zip")]
        for wait, message in ((0, "waiting for 1"), (5, "Nexus down")):
            ready = []
            with self.subTest(wait=wait), quiet(), mock.patch.object(modops, "nexus_hash_batch", side_effect=modops.ModopsError("Nexus down")):
                with self.assertRaisesRegex(modops.ModopsError, message): modops.resolve_nexus(self.ctx, rows, wait_seconds=wait, on_ready=lambda e, p: ready.append((e["name"], p.name)))
                self.assertEqual(([("G", "g.zip")], True), (ready, unknown.exists()))
    def test_rate_limit_cooldown_ends(self):
        for left, calls in ((60, 0), (-60, 1)):
            cache = nx.update_cache(self.ctx)
            cache.rows = {"cooldown_until": [time.time() - 100, 100 + left, time.time() + left]}
            cache.save()
            files, query = mock.Mock(return_value=[]), mock.Mock(side_effect=modops.ModopsError("batch down"))
            with self.subTest(left=left), contextlib.nullcontext() if calls else self.assertRaisesRegex(modops.ModopsError, "rate limited until"): nx.update_lookups(self.ctx, [1], [], files=files, latest=mock.Mock(), query=query)[0](1)
            self.assertEqual(calls, files.call_count)
    def test_every_calendar_form_is_kept_apart_from_versions(self):
        for date in ("2022-10-20", "2022.10.20", "2022_10_20", "20221020", "v2022.1.5", "r2022-10-20"):
            for version in ("4.1.1", "1.0", "v9"):
                with self.subTest(date=date, version=version): self.assertEqual((False, False), (modops.version_newer(date, version), modops.version_newer(version, date)))
        for new, old in (("2022.10.20b", "2022.10.19"), ("2023.1", "4.1.1"), ("2022-10-20", "20221019")):
            with self.subTest(new=new, old=old): self.assertEqual((True, False), (modops.version_newer(new, old), modops.version_newer(old, new)))
    def test_github_token_falls_back_only_on_401_and_never_leaves_github(self):
        def outcome(url, fetch):
            try: return nx.github_fetch(url, {"A": "1"}, fetch)
            except urllib.error.HTTPError as exc: return exc.code
        cached = nx.MetaCache(None)
        cached.rows[f"etag:{GH_URL}"] = [time.time(), 99, ['"e"', {"tag_name": "v1"}]]
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "tok", "GH_TOKEN": ""}), mock.patch.object(nx, "_gh_cli_token", return_value=""):
            for script, want, auth in (([5], 5, [True]), ([http_error(401), 6], 6, [True, False]), ([http_error(403), 6], 403, [True])):
                fetch = mock.Mock(side_effect=script)
                with self.subTest(want=want): self.assertEqual((want, auth), (outcome(GH_URL, fetch), ["Authorization" in c.args[0] for c in fetch.call_args_list]))
            for etags, want in ((cached, {"tag_name": "v1"}), (nx.MetaCache(None), 304), (None, 304)):
                with self.subTest(etags=etags), mock.patch.object(nx, "GITHUB_ETAGS", etags): self.assertEqual(want, outcome(GH_URL, mock.Mock(side_effect=http_error(304))))
            for url in ("https://evil.example/x", "https://api.github.com.evil.example/x", "http://api.github.com/x"):
                with self.subTest(url=url):
                    self.assertEqual(1, outcome(url, fetch := mock.Mock(return_value=1)))
                    fetch.assert_called_once_with({"A": "1"})

class CliAndHostGaps(FakeMO2, unittest.TestCase):
    def test_tune_c1_dry_run_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as caught: modops.main(["tune", "--profile", "P", "--c1", "--dry-run"])
        self.assertEqual((2, True), (caught.exception.code, "exclusive" in err.getvalue()))
    def test_only_read_only_commands_skip_the_host_lock(self):
        for line, want in (("go --help", True), ("plan --sizes-json", True), ("models --list", True), ("go", False), ("plan", False), ("models --test", False), ("models --list --test", False)):
            with self.subTest(line=line): self.assertIs(want, modops._skip_hostlock(["modops.py", *line.split()]))
    def test_go_resumes_basalt_only_once_skyrim_is_gone(self):
        env = {k: v for k, v in os.environ.items() if k not in ("MODOPS_NO_MODEL_CONFIG", "MODOPS_AUTO_RESUME_BASALT", hl.TOKEN_ENV)}
        with mock.patch.dict(os.environ, {**env, hl.LOCK_ENV: str(self.base / "host.lock")}, clear=True), mock.patch.dict(sys.modules), mock.patch.object(hl, "_tasklist_csv", return_value=""), mock.patch.object(models, "ensure_executor_server") as start:
            marker = put(hl.basalt_resume_path(), json.dumps({"stopped_at": time.time()}))
            sys.modules.pop("unittest", None)  # the hook is off under unittest
            for pids, calls in (({7}, 0), (set(), 1)):
                with mock.patch.object(st, "skyrim_pids", return_value=pids), hl.held("modops go"): pass
                self.assertEqual((calls, not calls), (start.call_count, marker.exists()))
        start.assert_called_once_with("basalt", timeout=45)
    def test_a_running_basalt_is_waited_for_and_never_started_twice(self):
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.base / "host.lock")}), mock.patch.object(hl, "skyrim_live", return_value=False), mock.patch.object(models, "_launch_argv", return_value=["x"]), \
                mock.patch.object(models, "probe_local_models", return_value=["m"]):
            for exe, healthy, spawns in (("basalt.exe", True, 0), ("Basalt.EXE", False, 0), ("basalt-tray.exe", True, 1), ("llama-server.exe", False, 1)):
                marker = put(hl.basalt_resume_path(), json.dumps({"stopped_at": time.time()}))
                with self.subTest(exe=exe), mock.patch.object(hl, "_tasklist_csv", return_value=f'"{exe}","42"\n'), mock.patch.object(models, "_port_open", side_effect=[False, healthy]), mock.patch.object(models.subprocess, "Popen") as popen:
                    result = hl.resume_llm_servers(env={}, timeout=0)
                    self.assertEqual((healthy, not healthy, spawns), (result["ok"], marker.exists(), popen.call_count))  # an unhealthy one keeps the marker
    def test_basalt_marker_resumes_once_and_bad_stamps_never(self):
        now = time.time()
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.base / "host.lock")}), mock.patch.object(hl, "skyrim_live", return_value=False):
            for stamp, calls in ((now, 1), (now - 7 * 3600, 0), (None, 0), ("abc", 0), ([1], 0), (now + 9e9, 0)):
                marker, start = put(hl.basalt_resume_path(), json.dumps({"stopped_at": stamp})), mock.Mock(return_value={"ok": True})
                with self.subTest(stamp=stamp):
                    for _ in range(2): hl.resume_llm_servers(env={}, starter=start)
                    self.assertEqual((calls, False), (start.call_count, marker.exists()))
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
    def pex_literals(self, *texts, script="W16Unlisted"):
        names = [b"Debug", b"Notification", b"::nonevar", b"fn", *(t.encode() for t in texts)]
        return set(tr.pex_literals(script, _pex.make_pex(names, functions=[(3, [(25, [(1, 0), (1, 1), (1, 2), (3, 1), (2, i)]) for i in range(4, len(names))])])))
    def test_pex_font_fragment_is_filtered_and_real_text_kept(self):
        real = "<Font color='#cccc00'>Your item is ready</Font>"
        self.assertEqual({real}, self.pex_literals("<Font color='#cccc00' size='", real))
        for text, kept in (("' size='20'>", False), ("ERROR:Failed to start zzzQuest01", False), ("<Font size='20'>Hi there", True), ("You have < 5 gold left", True), ("Speech check failed", True)):
            with self.subTest(text=text): self.assertEqual({text} if kept else set(), self.pex_literals(text))
        self.assertEqual(set(), self.pex_literals("Speech check failed", script="DbBigStringArrayExample"))
