import contextlib, io, json, os, sys, time, unittest, urllib.error
from unittest import mock
from fixture import FakeMO2, modops, put, pn, po, wjson, ae, at
import modops_hostlock as hl, modops_models as models, modops_nexus_api as nx, modops_stability as st, modops_translate as tr
import test_t32_pex_notifications as _pex
GH_URL, jl = "https://api.github.com/repos/a/b/releases/latest", json.loads

def http_error(code): return urllib.error.HTTPError(GH_URL, code, "", {}, None)
def quiet(): return contextlib.redirect_stdout(io.StringIO())
def upload(i, version, ts=None): return {"fileId": i, "name": "Mod", "version": version, "category": "MAIN", **({"uploaded_timestamp": ts} if ts else {})}
def newer(*files): return [f["fileId"] for f in nx.newer_files({"file_name": "Mod", "fileid": 1}, files, "1.2L", 1)]
class DownloadResilience(FakeMO2, unittest.TestCase):
    def test_active_aria2_and_fresh_archives_are_never_quarantined(self):
        row, ar = self.entry("Wanted", kind="nexus", modid=7, fileid=8, archive="wanted.zip"), self.assertRaisesRegex
        arc, side = put(self.ctx.downloads / "wanted.zip", b"half"), put(self.ctx.downloads / "wanted.zip.aria2", b"x")
        for sidecar, age, kept in jl('[[true,120,true],[false,0,true],[false,120,false]]'):
            if not sidecar: side.unlink(missing_ok=True)
            os.utime(arc, (time.time() - age,) * 2)
            with self.subTest(sidecar=sidecar, age=age):
                ae(not sidecar, arc in list(modops._nexus_watch_files(self.ctx, include_browser=False)))
                with po(modops, "nexus_hash_batch", se=lambda ds: {d: [] for d in ds}), quiet(), ar(modops.ModopsError, "waiting for 1"):
                    modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
                ae((kept, not kept), (arc.is_file(), (self.ctx.downloads / modops.QUARANTINE_DIR / arc.name).is_file()))
    def test_dates_never_compare_with_versions_and_older_uploads_are_ignored(self):
        for new, old, want in jl('[["2022-10-20","4.1.1",false],["4.1.1","2022-10-20",false],["2026-12-22","2026-12-01",true],["2026-12-01","2026-12-22",false],["4.1.2","4.1.1",true]]'):
            with self.subTest(new=new, old=old): self.assertIs(want, modops.version_newer(new, old))
        at(modops.version_newer("1.2S", "1.2L"))  # the letters alone look newer; only the upload date tells
        for uploaded, want in ((100, []), (300, [2])):
            files = [upload(i, v, ts) for i, v, ts in ((1, "1.2L", 200), (2, "1.2S", uploaded))]
            with self.subTest(uploaded=uploaded): ae(want, newer(*files))
    def test_rate_limit_cooldown_stops_the_next_run_before_any_call(self):
        uc, E, M, ar = lambda: nx.update_cache(self.ctx), modops.ModopsError, mock.Mock, self.assertRaisesRegex
        look = lambda fn, m=(1,): nx.update_lookups(self.ctx, m, [], files=fn, latest=M(), query=fn)[0]
        with ar(E, "rate limited"): look(M(side_effect=E("Nexus API rate limited; Retry-After 120s")))(1)
        self.assertAlmostEqual(time.time() + 120, uc().get("cooldown_until"), delta=30)
        with ar(E, "rate limited until"): look(idle := M())(1)
        idle.assert_not_called()
        b25 = {f"m{i}": [{"fileId": 1}] for i in range(25)}
        uc().put("cooldown_until", 0, 0)
        look(M(return_value=b25), range(1, 26))
        look(M(side_effect=[b25, E("unavailable")]), range(101, 130))
        at(uc().get("update:25") and uc().get("update:125") and not uc().get("update:126"))
        for err, sec in (("rate limited", 180), ("quota exhausted", 3600)):
            uc().put("cooldown_until", 0, 0)
            look(M(side_effect=E(err)), (200,))
            self.assertAlmostEqual(time.time() + sec, uc().get("cooldown_until"), delta=30)
    def test_only_partial_download_sidecars_hide_an_archive(self):
        arc = put(self.ctx.downloads / "w.zip", b"x")
        for suffix, listed in jl('[[".aria2",false],[".ARIA2",false],[".part",false],[".crdownload",false],[".tmp",false],[".txt",true],[".meta",true]]'):
            side = put(self.ctx.downloads / f"w.zip{suffix}", b"x")
            with self.subTest(suffix=suffix): self.assertIs(listed, arc in list(modops._nexus_watch_files(self.ctx, include_browser=False)))
            side.unlink()
    def test_undated_letter_variants_are_editions_but_a_higher_number_is_an_update(self):
        for new, ts, want in jl('[["1.2S",null,[]],["1.3",null,[2]],["1.3",300,[2]],["1.3",100,[]],["1.1",300,[]]]'):
            with self.subTest(new=new, ts=ts): ae(want, newer(upload(1, "1.2L", ts and 200), upload(2, new, ts)))
    def test_unknown_archives_are_quarantined_after_sixty_seconds(self):
        row, ar = self.entry("W", kind="nexus", modid=7, fileid=8, archive="w.zip"), self.assertRaisesRegex
        for age, matches, kept in jl('[[-3600,[],true],[0,[],true],[50,[],true],[9999,[{"modId":7,"fileId":8}],true],[70,[],false]]'):
            arc = put(self.ctx.downloads / "w.zip", b"half%d" % age)
            os.utime(arc, (time.time() - age,) * 2)
            with self.subTest(age=age, matches=matches), quiet(), po(modops, "nexus_hash_batch", se=lambda ds: {d: matches for d in ds}):
                with contextlib.nullcontext() if matches else ar(modops.ModopsError, "waiting for 1"): modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
                ae((kept, not kept), (arc.exists(), any((self.ctx.downloads / modops.QUARANTINE_DIR).glob("w*.zip"))))
    def test_empty_md5_answers_are_asked_again_after_an_hour(self):
        arc, ar = put(self.ctx.downloads / "other.zip", b"zz"), self.assertRaisesRegex
        key = f"{arc}|{(info := arc.stat()).st_size}|{info.st_mtime_ns}"
        for age, queries in ((60, 0), (3700, 1)):
            modops.write_json(self.ctx.downloads / ".modops-nexus-cache.json", {key: {"md5": modops.md5(arc), "matches": [], "checked": time.time() - age}})
            with self.subTest(age=age), quiet(), po(modops, "nexus_hash_batch", se=lambda ds: {d: [] for d in ds}) as net:
                with ar(modops.ModopsError, "waiting for 1"): modops.resolve_nexus(self.ctx, [self.entry("W", kind="nexus", modid=7, fileid=8, archive="w.zip")], wait_seconds=0)
                ae(queries, net.call_count)
    def test_verified_local_archives_install_while_nexus_is_down(self):
        good, unknown, ar = put(self.ctx.downloads / "g.zip", b"good"), put(self.ctx.downloads / "u.zip", b"unknown"), self.assertRaisesRegex
        rows = [{**self.entry("G", kind="nexus", modid=1, fileid=2, archive="g.zip"), "md5": modops.md5(good)}, self.entry("U", kind="nexus", modid=3, fileid=4, archive="u.zip")]
        for wait, message in ((0, "waiting for 1"), (5, "Nexus down")):
            ready = []
            with self.subTest(wait=wait), quiet(), po(modops, "nexus_hash_batch", se=modops.ModopsError("Nexus down")):
                with ar(modops.ModopsError, message): modops.resolve_nexus(self.ctx, rows, wait_seconds=wait, on_ready=lambda e, p: ready.append((e["name"], p.name)))
                ae(([("G", "g.zip")], True), (ready, unknown.exists()))
    def test_rate_limit_cooldown_ends(self):
        for left, calls in ((60, 0), (-60, 1)):
            cache = nx.update_cache(self.ctx)
            cache.rows = {"cooldown_until": [time.time() - 100, 100 + left, time.time() + left]}
            cache.save()
            files, query = mock.Mock(return_value=[]), mock.Mock(side_effect=modops.ModopsError("batch down"))
            with self.subTest(left=left), contextlib.nullcontext() if calls else self.assertRaisesRegex(modops.ModopsError, "rate limited until"): nx.update_lookups(self.ctx, [1], [], files=files, latest=mock.Mock(), query=query)[0](1)
            ae(calls, files.call_count)
    def test_every_calendar_form_is_kept_apart_from_versions(self):
        for date in "2022-10-20 2022.10.20 2022_10_20 20221020 v2022.1.5 r2022-10-20".split():
            for version in "4.1.1 1.0 v9".split():
                with self.subTest(date=date, version=version): ae((False, False), (modops.version_newer(date, version), modops.version_newer(version, date)))
        for new, old in jl('[["2022.10.20b","2022.10.19"],["2023.1","4.1.1"],["2022-10-20","20221019"]]'):
            with self.subTest(new=new, old=old): ae((True, False), (modops.version_newer(new, old), modops.version_newer(old, new)))
    def test_github_token_falls_back_only_on_401_and_never_leaves_github(self):
        def outcome(url, fetch):
            try: return nx.github_fetch(url, {"A": "1"}, fetch)
            except urllib.error.HTTPError as exc: return exc.code
        cached = nx.MetaCache(None)
        cached.rows[f"etag:{GH_URL}"] = [time.time(), 99, ['"e"', {"tag_name": "v1"}]]
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "tok", "GH_TOKEN": ""}), po(nx, "_gh_cli_token", ""):
            for script, want, auth in (([5], 5, [True]), ([http_error(401), 6], 6, [True, False]), ([http_error(403), 6], 403, [True])):
                fetch = mock.Mock(side_effect=script)
                with self.subTest(want=want): ae((want, auth), (outcome(GH_URL, fetch), ["Authorization" in c.args[0] for c in fetch.call_args_list]))
            for etags, want in ((cached, {"tag_name": "v1"}), (nx.MetaCache(None), 304), (None, 304)):
                with self.subTest(etags=etags), pn(nx, "GITHUB_ETAGS", etags): ae(want, outcome(GH_URL, mock.Mock(side_effect=http_error(304))))
            for url in "https://evil.example/x https://api.github.com.evil.example/x http://api.github.com/x".split():
                with self.subTest(url=url):
                    ae(1, outcome(url, fetch := mock.Mock(return_value=1)))
                    fetch.assert_called_once_with({"A": "1"})

class CliAndHostGaps(FakeMO2, unittest.TestCase):
    def test_tune_c1_dry_run_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as caught: modops.main(["tune", "--profile", "P", "--c1", "--dry-run"])
        ae((2, True), (caught.exception.code, "exclusive" in err.getvalue()))
    def test_only_read_only_commands_skip_the_host_lock(self):
        for line, want in jl('[["go --help",true],["plan --sizes-json",true],["models --json",true],["models --test",true],["go",false],["plan",false]]'):
            with self.subTest(line=line): self.assertIs(want, modops._skip_hostlock(["modops.py", *line.split()]))
    def test_go_resumes_basalt_only_once_skyrim_is_gone(self):
        env = {k: v for k, v in os.environ.items() if k not in ("MODOPS_NO_MODEL_CONFIG", "MODOPS_AUTO_RESUME_BASALT", hl.TOKEN_ENV)}
        with mock.patch.dict(os.environ, {**env, hl.LOCK_ENV: str(self.base / "host.lock")}, clear=True), mock.patch.dict(sys.modules), po(hl,
            "_tasklist_csv", ""), po(models, "ensure_executor_server") as start:
            marker = wjson(hl.basalt_resume_path(), {"stopped_at": time.time()})
            sys.modules.pop("unittest", None)  # the hook is off under unittest
            for pids, calls in (({7}, 0), (set(), 1)):
                with po(st, "skyrim_pids", pids), hl.held("modops go"): pass
                ae((calls, not calls), (start.call_count, marker.exists()))
        start.assert_called_once_with("basalt", timeout=45)
    def test_a_running_basalt_is_waited_for_and_never_started_twice(self):
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.base / "host.lock")}), po(hl, "skyrim_live", False), po(models, "_launch_argv", ["x"]), \
                po(models, "probe_local_models", ["m"]):
            for exe, healthy, spawns in jl('[["basalt.exe",true,0],["Basalt.EXE",false,0],["basalt-tray.exe",true,1],["llama-server.exe",false,1]]'):
                marker = wjson(hl.basalt_resume_path(), {"stopped_at": time.time()})
                with self.subTest(exe=exe), po(hl, "_tasklist_csv", f'"{exe}","42"\n'), po(models, "_port_open", se=[False, healthy]), po(models.subprocess,
                    "Popen") as popen:
                    result = hl.resume_llm_servers(env={}, timeout=0)
                    ae((healthy, not healthy, spawns), (result["ok"], marker.exists(), popen.call_count))  # an unhealthy one keeps the marker
    def test_basalt_marker_resumes_once_and_bad_stamps_never(self):
        now = time.time()
        with mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.base / "host.lock")}), po(hl, "skyrim_live", False):
            for stamp, calls in ((now, 1), (now - 7 * 3600, 0), (None, 0), ("abc", 0), ([1], 0), (now + 9e9, 0)):
                marker = wjson(hl.basalt_resume_path(), {"stopped_at": stamp})
                start = mock.Mock(return_value={"ok": True})
                with self.subTest(stamp=stamp):
                    for _ in range(2): hl.resume_llm_servers(env={}, starter=start)
                    ae((calls, False), (start.call_count, marker.exists()))
    def pex_literals(self, *texts, script="W16Unlisted"):
        names = [b"Debug", b"Notification", b"::nonevar", b"fn", *(t.encode() for t in texts)]
        return set(tr.pex_literals(script, _pex.make_pex(names, functions=[(3, [(25, [(1, 0), (1, 1), (1, 2), (3, 1), (2, i)]) for i in range(4, len(names))])])))
    def test_pex_font_fragment_is_filtered_and_real_text_kept(self):
        real = "<Font color='#cccc00'>Your item is ready</Font>"
        ae({real}, self.pex_literals("<Font color='#cccc00' size='", real))
        for text, kept in jl('[["\' size=\'20\'>",false],["ERROR:Failed to start zzzQuest01",false],["<Font size=\'20\'>Hi there",true],["You have < 5 gold left",true],["Speech check failed",true]]'):
            with self.subTest(text=text): ae({text} if kept else set(), self.pex_literals(text))
        for silent in jl('["$Bards College","<font color=\'#FFCC66\'>$ATLAS_Towns&Settlements</font>","Meshes\\\\Terrain\\\\","\\\\Trees","&lt;&lt;&lt;"]'):  # 2026-12-24: 101 of 104 texts "left in English" were keys and paths
            with self.subTest(text=silent): ae(set(), self.pex_literals(silent))
        ae((('塔裡爾理克製造', '他很克制'), set()),
            (tuple(map(tr.taiwan_unify, ('塔裡爾理克製造', '他很克製'))), self.pex_literals('Speech check failed', script='DbBigStringArrayExample')))
