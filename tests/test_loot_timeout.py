"""Offline LOOT pinning, timeout safety and catalogue inactive-plugin regression."""
import hashlib, subprocess, tomllib, unittest
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
from modops_conflicts import ordered_mods, plugin_paths
import modops_stability as stability

class LootTimeoutRegression(FakeMO2, unittest.TestCase):
    def _fake_pins(self):
        master = b"pinned masterlist\n"
        prelude = b"pinned prelude\n"
        a = dict(stability.LOOT_MASTERLIST_PIN, sha256=hashlib.sha256(master).hexdigest())
        b = dict(stability.LOOT_PRELUDE_PIN, sha256=hashlib.sha256(prelude).hexdigest())
        return (a, b), {a["url"]: master, b["url"]: prelude}

    def test_generation_resource_mod_and_real_catalogue_profile_disabled(self):
        name = "SSE Terrain Tamriel Extend 2.0 - Generation Resource"
        plug = "SSE-Terrain-Tamriel-Extend.esm"
        entry = self.entry(name, plugins=[plug], profile_disabled=True)
        self.catalog([entry])
        folder = self.mo2 / "mods" / name
        folder.mkdir()
        (folder / plug).write_bytes(b"TES4" + bytes(20))
        self.ctx.profile_dir.mkdir(parents=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(f"+{name}\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(f"*{plug}\n", encoding="utf-8")
        modops.write_profile(self.ctx, [entry])
        txt = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8-sig")
        plines = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
        self.assertTrue(f"-{name}" in txt and f"+{name}" not in txt and plug not in plines and f"*{plug}" not in plines
                        and plug.casefold() not in plugin_paths(self.mo2, self.game, ordered_mods(self.ctx.profile_dir))
                        and (folder / plug).read_bytes() == b"TES4" + bytes(20))
        entry["profile_disabled"] = False
        modops.write_profile(self.ctx, [entry])
        self.assertEqual(name, plugin_paths(self.mo2, self.game, ordered_mods(self.ctx.profile_dir))[plug.casefold()]["provider"])
        found = [r for r in modops.load_json(modops.ROOT / "config/modlist-catalog.json")["entries"] if r.get("name") == name]
        self.assertTrue(len(found) == 1 and found[0]["enabled"] and found[0]["profile_disabled"] is True)
        meta_dir = self.base / "Address Library for SKSE Plugins"
        meta_dir.mkdir()
        (meta_dir / "meta.ini").write_text("[General]\nfileid=795954\n[General]\nversion=13\n", encoding="utf-8", newline="\n")
        self.assertEqual("13", stability._installed_version(meta_dir))

    def test_isolated_pins_settings_and_sha_reverified(self):
        (master_pin, prelude_pin), payloads = self._fake_pins()
        dl_fn = lambda url, path, _sha: (path.parent.mkdir(parents=True, exist_ok=True), path.write_bytes(payloads[url]) if not path.exists() else None, path)[2]
        with mock.patch.object(stability, "LOOT_MASTERLIST_PIN", master_pin), mock.patch.object(stability, "LOOT_PRELUDE_PIN", prelude_pin), \
             mock.patch.object(modops, "download_verified", side_effect=dl_fn) as dl, \
             mock.patch.object(stability, "atomic_replace_bytes", wraps=stability.atomic_replace_bytes) as rewrites:
            data = stability.ensure_loot_data(self.ctx)
            first_bytes = (data / "settings.toml").read_bytes()
            s = tomllib.loads(first_bytes.decode("utf-8"))
            self.assertEqual((2, self.ctx.tools / "loot-data", True, False, False, False, stability.LOOT_PIN["tag"], str(self.game), master_pin["url"], prelude_pin["url"], 2,
                              (data, first_bytes, 2)),
                             (rewrites.call_count, data, s["enableDebugLogging"], s["updateMasterlist"], s["enableLootUpdateCheck"], s["useNoSortingChangesDialog"],
                              s["lastVersion"], s["games"][0]["path"], s["games"][0]["masterlistSource"], s["preludeSource"], dl.call_count,
                              (stability.ensure_loot_data(self.ctx), (data / "settings.toml").read_bytes(), rewrites.call_count)))
            self.assertEqual(stability.LOOT_USERLIST, (data / "games/Skyrim Special Edition/userlist.yaml").read_text(encoding="utf-8"))
            (data / "games/Skyrim Special Edition/masterlist.yaml").write_bytes(b"tampered pin")
            stability.ensure_loot_data(self.ctx)  # a list of an earlier pin, or a damaged one, is fetched again
            self.assertEqual(payloads[master_pin["url"]], (data / master_pin["path"]).read_bytes())
        with mock.patch.object(stability, "LOOT_MASTERLIST_PIN", master_pin), mock.patch.object(stability, "LOOT_PRELUDE_PIN", prelude_pin), \
             mock.patch.object(modops, "download_verified", side_effect=lambda u, t, _: (t.parent.mkdir(parents=True, exist_ok=True), t.write_bytes(b"wrong" if u == master_pin["url"] else payloads[u]), t)[2]), \
             mock.patch.object(stability.subprocess, "Popen") as spawn:
            out = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(ctx, exe=self.base / "LOOT.exe"))
        spawn.assert_not_called()
        self.assertTrue((out["status"], out["masterlist"]["commit"]) == ("FALLBACK", master_pin["commit"]) and "SHA256 mismatch" in out["reason"])

    def test_timeout_sort_evidence_modals_and_cleanup_errors(self):
        data = self.base / "tools/loot-data"
        data.mkdir(parents=True)
        proc = mock.Mock(pid=4108, wait=mock.Mock(return_value=0))
        proc.poll.side_effect = [None, 0]
        proc.communicate.side_effect = lambda timeout=None: (data / "LOOTDebugLog.txt").write_text("[info] beginning auto-sort\n[error] fake masterlist problem\n", encoding="utf-8") and (_ for _ in ()).throw(subprocess.TimeoutExpired("MO2-LOOT", timeout))
        modal = [{"pid": 4109, "class": "Qt", "title": "LOOT loading", "modal": False, "visible": True}]
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), mock.patch.object(stability, "_loot_windows", return_value=modal), \
             mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=0)) as killed:
            res = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc, clock=iter((0, 0, 1801)).__next__))
        self.assertEqual(("FALLBACK", 1800, modal, 1, stability.LOOT_MASTERLIST_PIN["sha256"], 4108),
                         (res["status"], res["timeout_seconds"], res["windows"], len(res["log_errors"]), res["masterlist"]["sha256"], killed.call_args.args[0]))
        self.assertTrue("TimeoutExpired" in res["reason"] and "[error] fake masterlist" in res["log_errors"][0] and "beginning auto-sort" in res["log_tail"][0])
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.base / "ld2"), mock.patch("builtins.print") as pr:
            unch = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(ctx, exe=self.base / "LOOT.exe",
                runner=lambda *a, **k: SimpleNamespace(returncode=0, communicate=lambda timeout=None: ("", "")), order_digest=lambda _: "unchanged"))
        self.assertTrue((unch["status"], unch["reason_code"]) == ("FALLBACK", "UNCHANGED_UNVERIFIED") and "load order unchanged" in unch["reason"]
                        and "LOOT completion unverified" in unch["reason"] and "completion_evidence" not in unch
                        and "not LOOT-sorted" not in " ".join(str(c) for c in pr.call_args_list))
        cmds, hashes = [], iter(("before", "after"))
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.base / "ld3"):
            ok = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(ctx, exe=self.base / "LOOT.exe",
                runner=lambda cmd, **k: cmds.append(cmd) or SimpleNamespace(returncode=0, communicate=lambda timeout=None: ((self.ctx.tools / "loot-view/appdata/plugins.txt").write_bytes(b"# sorted"), ("", ""))[1]),
                order_digest=lambda _: next(hashes)))
        self.assertEqual(("PASS", "loadorder_sha256_changed", stability.LOOT_MASTERLIST_PIN["commit"], stability.LOOT_PRELUDE_PIN["sha256"]),
                         (ok["status"], ok["completion_evidence"], ok["masterlist"]["commit"], ok["prelude"]["sha256"]))
        self.assertTrue(all(x in " ".join(cmds[0]) for x in ("--loot-data-path=", "--game-path=", "--game", "Skyrim Special Edition", "--auto-sort")))

    def test_sort_marker_verifies_only_a_clean_exit_with_view_output(self):
        data = self.base / "ld-marker"
        out_file = self.ctx.tools / "loot-view/appdata/plugins.txt"
        def run(code, marker=True, drop=False):
            def communicate(timeout=None):
                (data / "LOOTDebugLog.txt").write_text("[info] Checking that the current install is valid\n" + ("[info] Sorting operation complete.\n" if marker else ""), encoding="utf-8")
                if drop: out_file.unlink()
                return "", ""
            with mock.patch.object(stability, "ensure_loot_data", return_value=data):
                return stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: SimpleNamespace(returncode=code, communicate=communicate), order_digest=lambda _: "unchanged")
        data.mkdir()
        ok, bare, gone, bad = run(0), run(0, marker=False), run(0, drop=True), run(1)
        self.assertEqual(("PASS", "verified_loot_debug_marker"), (ok["status"], ok["completion_evidence"]))
        for res in (bare, gone): self.assertEqual(("FALLBACK", "UNCHANGED_UNVERIFIED"), (res["status"], res["reason_code"]))
        self.assertTrue(bad["status"] == "FALLBACK" and "exited 1" in bad["reason"] and "completion_evidence" not in bad)

    def test_ambiguous_load_order_dialog_does_not_kill_a_finishing_sort(self):
        data = self.base / "ld-ambig"
        out_file = self.ctx.tools / "loot-view/appdata/plugins.txt"
        amb = {"pid": 4300, "exe": "LOOT.exe", "title": "Ambiguous load order detected", "class": "Qt6111QWindowIcon", "modal": False, "visible": True}
        log = data / "LOOTDebugLog.txt"
        polls = []
        def communicate(timeout=None):
            polls.append(timeout)
            if len(polls) == 1:
                log.write_text("[info] Checking that the current install is valid\n[info]: Beginning sorting operation.\n", encoding="utf-8")
                raise subprocess.TimeoutExpired("LOOT", timeout)
            with log.open("a", encoding="utf-8") as h: h.write("[info] Sorting operation complete.\n")
            out_file.write_bytes(out_file.read_bytes())  # LOOT applies the sorted order and quits
            return "", ""
        data.mkdir()
        proc = mock.Mock(pid=4300, returncode=0, communicate=mock.Mock(side_effect=communicate))
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), mock.patch.object(stability, "_loot_windows", return_value=[amb]), \
             mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=0)) as killed:
            res = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc, order_digest=lambda _: "unchanged", clock=iter(range(0, 100, 2)).__next__)
        self.assertEqual(("PASS", "verified_loot_debug_marker", 2, False, False), (res["status"], res["completion_evidence"], len(polls), killed.called, "stop_signal" in res))
        self.assertIsNone(stability._loot_stop_signal(data, [amb]))

    def test_early_stop_signals_modals_stale_logs_and_cleanup_errors(self):
        d2 = self.base / "loot-data"
        d2.mkdir()
        p_can = mock.Mock(pid=4217, wait=mock.Mock(return_value=0))
        p_can.poll.side_effect = [None, 0]
        p_can.communicate.side_effect = lambda timeout=None: (d2 / "LOOTDebugLog.txt").write_text("[info] AuTo-SoRt HaS BeEn CaNcElLeD as there is an error\n", encoding="utf-8") and (_ for _ in ()).throw(subprocess.TimeoutExpired("MO2", timeout))
        with mock.patch.object(stability, "ensure_loot_data", return_value=d2), mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=0)) as k1:
            r1 = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: p_can, clock=iter((0, 0, 1801)).__next__))
        self.assertTrue((r1["status"], r1["stop_signal"]["source"], p_can.communicate.call_count, k1.call_count) == ("FALLBACK", "log", 1, 1)
                        and "stopped early" in r1["reason"] and "CaNcElLeD" in r1["stop_signal"]["message"])
        (d2 / "LOOTDebugLog.txt").unlink()
        main = {"pid": 4300, "exe": "LOOT.exe", "title": "LOOT", "class": "Qt6111QWindowIcon", "modal": False, "visible": True}
        tips = {"pid": 4300, "exe": "LOOT.exe", "title": "First-Time Tips", "class": "Qt6111QWindowIcon", "modal": False, "visible": True}
        for pid, wins, msg in ((4218, [{"pid": 4219, "title": "LOOT warning", "class": "#32770", "visible": True, "modal": True}], "LOOT warning"),
                               (4300, [main, tips], "First-Time Tips")):
            pm = mock.Mock(pid=pid, wait=mock.Mock(return_value=0))
            pm.poll.side_effect, pm.communicate.side_effect = [None, 0], subprocess.TimeoutExpired("MO2", 2)
            with mock.patch.object(stability, "ensure_loot_data", return_value=d2), mock.patch.object(stability, "_loot_windows", return_value=wins), \
                 mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=0)) as km:
                rm = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: pm, clock=iter((0, 0, 3)).__next__)
            self.assertTrue((rm["status"], rm["stop_signal"]["source"], km.call_args.args[0]) == ("FALLBACK", "blocking_modal", pid) and msg in rm["reason"] and "stopped early" in rm["reason"])
        self.assertEqual((False, None, True, ("blocking_modal", "First-Time Tips", 4300), None, None, "blocking_modal"),
                         (stability._loot_qt_dialog(main), stability._loot_stop_signal(d2, [main]), stability._loot_qt_dialog(tips),
                          tuple(stability._loot_stop_signal(d2, [main, tips])[k] for k in ("source", "message", "pid")),
                          stability._loot_stop_signal(d2, [main, dict(tips, visible=False)]), stability._loot_stop_signal(d2, [main, dict(tips, exe="ModOrganizer.exe")]),
                          stability._loot_stop_signal(d2, [{"pid": 4300, "exe": "LOOT.exe", "title": "Warning", "class": "#32770", "modal": True, "visible": True}])["source"]))
        log = d2 / "LOOTDebugLog.txt"
        log.write_text("Auto-sort has been cancelled in an earlier run\n", encoding="utf-8")
        with mock.patch.object(stability, "ensure_loot_data", return_value=d2):
            rs = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: SimpleNamespace(returncode=0, communicate=lambda timeout=None: ("", "")), order_digest=lambda _: "unchanged")
        self.assertTrue(rs["status"] == "FALLBACK" and rs["reason_code"] == "UNCHANGED_UNVERIFIED" and "stop_signal" not in rs and log.read_bytes() == b"")
        h2 = iter(("before", "after"))
        with mock.patch.object(stability, "ensure_loot_data", return_value=d2):
            rc = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe",
                runner=lambda *a, **k: SimpleNamespace(returncode=0, communicate=lambda timeout=None: log.write_text("[error] Auto-sort has been cancelled as error displayed.\n", encoding="utf-8") and ("", "")),
                order_digest=lambda _: next(h2))
        self.assertTrue((rc["status"], rc["stop_signal"]["source"]) == ("FALLBACK", "log") and "cancelled" in rc["reason"].casefold())
        pk = mock.Mock(pid=4220, poll=mock.Mock(return_value=None))
        pk.communicate.side_effect = lambda timeout=None: log.write_text("Auto-sort has been cancelled\n", encoding="utf-8") and (_ for _ in ()).throw(subprocess.TimeoutExpired("MO2", timeout))
        with mock.patch.object(stability, "ensure_loot_data", return_value=d2), mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=1)), self.assertRaisesRegex(stability.LootCleanupError, "tree kill failed"):
            modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: pk, clock=iter((0, 0, 1801)).__next__))
