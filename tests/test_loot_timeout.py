"""Offline LOOT pinning, timeout safety and catalogue inactive-plugin regression."""
import hashlib
import subprocess
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_stability as stability


class LootTimeoutRegression(FakeMO2, unittest.TestCase):

    def _fake_pins(self):
        master, prelude = b"pinned masterlist\n", b"pinned prelude\n"
        a = dict(stability.LOOT_MASTERLIST_PIN,
                 sha256=hashlib.sha256(master).hexdigest())
        b = dict(stability.LOOT_PRELUDE_PIN,
                 sha256=hashlib.sha256(prelude).hexdigest())
        return (a, b), {a["url"]: master, b["url"]: prelude}

    def test_generation_resource_mod_disabled_and_hidden_from_loot_vfs(self):
        from modops_conflicts import ordered_mods, plugin_paths

        name = "SSE Terrain Tamriel Extend 2.0 - Generation Resource"
        plugin = "SSE-Terrain-Tamriel-Extend.esm"
        entry = self.entry(name, plugins=[plugin], profile_disabled=True)
        self.catalog([entry])
        folder = self.mo2 / "mods" / name
        folder.mkdir()
        resource = folder / plugin
        resource.write_bytes(b"TES4" + bytes(20))
        self.ctx.profile_dir.mkdir(parents=True)
        # Simulate the prior enabled profile; a fresh go must turn it off.
        (self.ctx.profile_dir / "modlist.txt").write_text("+" + name + "\n",
                                                           encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*" + plugin + "\n",
                                                           encoding="utf-8")
        modops.write_profile(self.ctx, [entry])
        text = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8-sig")
        plugin_lines = (self.ctx.profile_dir / "plugins.txt").read_text(
            encoding="utf-8-sig").splitlines()
        self.assertIn("-" + name, text)
        self.assertNotIn("+" + name, text)
        self.assertNotIn(plugin, plugin_lines)
        self.assertNotIn("*" + plugin, plugin_lines)
        visible = plugin_paths(self.mo2, self.game, ordered_mods(self.ctx.profile_dir))
        self.assertNotIn(plugin.casefold(), visible)
        self.assertEqual(b"TES4" + bytes(20), resource.read_bytes())
        # The resource remains installed, and deliberate activation is reversible.
        entry["profile_disabled"] = False
        modops.write_profile(self.ctx, [entry])
        self.assertIn("+" + name, (self.ctx.profile_dir / "modlist.txt").read_text(
            encoding="utf-8-sig"))
        visible = plugin_paths(self.mo2, self.game, ordered_mods(self.ctx.profile_dir))
        self.assertIn(plugin.casefold(), visible)
        self.assertEqual(name, visible[plugin.casefold()]["provider"])

    def test_real_terrain_catalogue_is_profile_disabled(self):
        rows = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")["entries"]
        name = "SSE Terrain Tamriel Extend 2.0 - Generation Resource"
        found = [row for row in rows if row.get("name") == name]
        self.assertEqual(1, len(found))
        self.assertTrue(found[0]["enabled"], "must remain installed")
        self.assertIs(found[0]["profile_disabled"], True)

    def test_isolated_pins_settings_and_sha_reverified(self):
        (master_pin, prelude_pin), payloads = self._fake_pins()

        def download(url, path, _sha):
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_bytes(payloads[url])
            return path

        with mock.patch.object(stability, "LOOT_MASTERLIST_PIN", master_pin), \
             mock.patch.object(stability, "LOOT_PRELUDE_PIN", prelude_pin), \
             mock.patch.object(modops, "download_verified", side_effect=download) as dl, \
             mock.patch.object(stability, "atomic_replace_bytes",
                               wraps=stability.atomic_replace_bytes) as rewrites:
            data = stability.ensure_loot_data(self.ctx)
            self.assertEqual(1, rewrites.call_count)
            first_settings_bytes = (data / "settings.toml").read_bytes()
            settings = tomllib.loads((data / "settings.toml").read_text(encoding="utf-8"))
            self.assertEqual(data, self.ctx.tools / "loot-data")
            self.assertTrue(settings["enableDebugLogging"])
            self.assertFalse(settings["updateMasterlist"])
            self.assertFalse(settings["enableLootUpdateCheck"])
            self.assertFalse(settings["useNoSortingChangesDialog"])
            self.assertEqual(stability.LOOT_PIN["tag"], settings["lastVersion"])
            self.assertEqual(str(self.game), settings["games"][0]["path"])
            self.assertEqual(master_pin["url"], settings["games"][0]["masterlistSource"])
            self.assertEqual(prelude_pin["url"], settings["preludeSource"])
            self.assertEqual(2, dl.call_count)
            self.assertEqual(data, stability.ensure_loot_data(self.ctx))
            self.assertEqual(first_settings_bytes, (data / "settings.toml").read_bytes())
            self.assertEqual(1, rewrites.call_count, "unchanged TOML must not be rewritten")
            tampered = data / "games" / "Skyrim Special Edition" / "masterlist.yaml"
            tampered.write_bytes(b"tampered pin")
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                stability.ensure_loot_data(self.ctx)

    def test_bad_pin_refuses_loot_launch_and_go_falls_back(self):
        (master_pin, prelude_pin), payloads = self._fake_pins()

        def bad_download(url, target, _sha):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"wrong hash" if url == master_pin["url"] else payloads[url])
            return target

        with mock.patch.object(stability, "LOOT_MASTERLIST_PIN", master_pin), \
             mock.patch.object(stability, "LOOT_PRELUDE_PIN", prelude_pin), \
             mock.patch.object(modops, "download_verified", side_effect=bad_download), \
             mock.patch.object(stability.subprocess, "Popen") as spawn:
            outcome = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                ctx, exe=self.base / "LOOT.exe"))
        self.assertEqual("FALLBACK", outcome["status"])
        self.assertIn("SHA256 mismatch", outcome["reason"])
        self.assertEqual(master_pin["commit"], outcome["masterlist"]["commit"])
        spawn.assert_not_called()

    def test_timeout_returns_evidence_and_never_pass(self):
        data = self.base / "tools" / "loot-data"
        data.mkdir(parents=True)
        proc = mock.Mock(pid=4108)
        proc.poll.side_effect = [None, 0]
        def fake_communicate(timeout):
            (data / "LOOTDebugLog.txt").write_text(
                "[info] beginning auto-sort\n[error] fake masterlist problem\n",
                encoding="utf-8")
            raise subprocess.TimeoutExpired("MO2-LOOT", timeout)
        proc.communicate.side_effect = fake_communicate
        proc.wait.return_value = 0
        modal = [{"pid": 4109, "class": "Qt", "title": "LOOT loading",
                  "modal": False, "visible": True}]
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), \
             mock.patch.object(stability, "_loot_windows", return_value=modal), \
             mock.patch.object(stability, "terminate_tree",
                               return_value=SimpleNamespace(returncode=0)) as killed:
            result = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                ctx, exe=self.base / "LOOT.exe", runner=lambda *_a, **_kw: proc,
                clock=iter((0, 0, 1801)).__next__))
        self.assertEqual("FALLBACK", result["status"])
        self.assertIn("TimeoutExpired", result["reason"])
        self.assertEqual(1800, result["timeout_seconds"])
        self.assertEqual(modal, result["windows"])
        self.assertEqual(1, len(result["log_errors"]))
        self.assertIn("[error] fake masterlist", result["log_errors"][0])
        self.assertIn("beginning auto-sort", result["log_tail"][0])
        self.assertEqual(stability.LOOT_MASTERLIST_PIN["sha256"],
                         result["masterlist"]["sha256"])
        killed.assert_called_once()
        self.assertEqual(4108, killed.call_args.args[0])

    def test_exit_zero_without_sort_evidence_is_fallback(self):
        def fake_runner(_argv, **_kwargs):
            return SimpleNamespace(returncode=0, communicate=lambda timeout: ("", ""))
        with mock.patch.object(stability, "ensure_loot_data",
                               return_value=self.base / "loot-data"), \
             mock.patch("builtins.print") as output:
            result = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                ctx, exe=self.base / "LOOT.exe", runner=fake_runner,
                order_digest=lambda _p: "unchanged"))
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("UNCHANGED_UNVERIFIED", result["reason_code"])
        self.assertIn("load order unchanged", result["reason"])
        self.assertIn("LOOT completion unverified", result["reason"])
        self.assertNotIn("not LOOT-sorted", " ".join(str(c) for c in output.call_args_list))
        self.assertNotIn("completion_evidence", result)

    def test_changed_order_sha_with_completed_exit_is_pass(self):
        commands = []

        def fake_runner(command, **_kwargs):
            commands.append(command)
            (self.ctx.tools / "loot-view" / "appdata" / "plugins.txt").write_bytes(b"# sorted")
            return SimpleNamespace(returncode=0, communicate=lambda timeout: ("", ""))
        hashes = iter(("before-order-hash", "after-order-hash"))
        with mock.patch.object(stability, "ensure_loot_data",
                               return_value=self.base / "loot-data"):
            result = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                ctx, exe=self.base / "LOOT.exe", runner=fake_runner,
                order_digest=lambda _p: next(hashes)))
        self.assertEqual("PASS", result["status"])
        self.assertEqual("loadorder_sha256_changed", result["completion_evidence"])
        self.assertEqual(stability.LOOT_MASTERLIST_PIN["commit"],
                         result["masterlist"]["commit"])
        self.assertEqual(stability.LOOT_MASTERLIST_PIN["sha256"],
                         result["masterlist"]["sha256"])
        self.assertEqual(stability.LOOT_PRELUDE_PIN["sha256"],
                         result["prelude"]["sha256"])
        self.assertIn("--loot-data-path=", " ".join(commands[0]))
        self.assertIn("--game-path=", " ".join(commands[0]))
        self.assertIn("--game", " ".join(commands[0]))
        self.assertIn("Skyrim Special Edition", " ".join(commands[0]))
        self.assertIn("--auto-sort", " ".join(commands[0]))

    def test_case_insensitive_cancel_log_stops_before_deadline(self):
        data = self.base / "loot-data"
        data.mkdir()
        proc = mock.Mock(pid=4217)
        proc.poll.side_effect = [None, 0]
        proc.wait.return_value = 0

        def communicate(timeout):
            (data / "LOOTDebugLog.txt").write_text(
                "[info] AuTo-SoRt HaS BeEn CaNcElLeD as there is an error\n",
                encoding="utf-8")
            raise subprocess.TimeoutExpired("MO2", timeout)
        proc.communicate.side_effect = communicate
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), \
             mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree",
                               return_value=SimpleNamespace(returncode=0)) as killed:
            result = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                ctx, exe=self.base / "LOOT.exe", runner=lambda *_a, **_kw: proc,
                clock=iter((0, 0, 1801)).__next__))
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("log", result["stop_signal"]["source"])
        self.assertIn("stopped early", result["reason"])
        self.assertEqual(1, proc.communicate.call_count)
        killed.assert_called_once()
        self.assertIn("CaNcElLeD", result["stop_signal"]["message"])

    def test_owned_modal_stops_early_as_fallback(self):
        data = self.base / "loot-data"
        data.mkdir()
        proc = mock.Mock(pid=4218)
        proc.poll.side_effect = [None, 0]
        proc.wait.return_value = 0
        proc.communicate.side_effect = subprocess.TimeoutExpired("MO2", 2)
        modal = [{"pid": 4219, "title": "LOOT warning", "class": "#32770",
                  "visible": True, "modal": True}]
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), \
             mock.patch.object(stability, "_loot_windows", return_value=modal), \
             mock.patch.object(stability, "terminate_tree",
                               return_value=SimpleNamespace(returncode=0)) as killed:
            result = modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                ctx, exe=self.base / "LOOT.exe", runner=lambda *_a, **_kw: proc,
                clock=iter((0, 0, 1801)).__next__))
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("blocking_modal", result["stop_signal"]["source"])
        self.assertEqual(modal, result["windows"])
        killed.assert_called_once()

    def test_qt_secondary_loot_window_detected_without_win32_modal_flag(self):
        data = self.base / "loot-data"
        data.mkdir()
        main = {"pid": 4300, "exe": "LOOT.exe", "title": "LOOT",
                "class": "Qt6111QWindowIcon", "modal": False, "visible": True}
        tips = {"pid": 4300, "exe": "LOOT.exe", "title": "First-Time Tips",
                "class": "Qt6111QWindowIcon", "modal": False, "visible": True}
        self.assertFalse(stability._loot_qt_dialog(main))
        self.assertIsNone(stability._loot_stop_signal(data, [main]))
        self.assertTrue(stability._loot_qt_dialog(tips))
        signal = stability._loot_stop_signal(data, [main, tips])
        self.assertEqual("blocking_modal", signal["source"])
        self.assertEqual("First-Time Tips", signal["message"])
        self.assertEqual(4300, signal["pid"])
        self.assertIsNone(stability._loot_stop_signal(
            data, [main, dict(tips, visible=False)]))
        self.assertIsNone(stability._loot_stop_signal(
            data, [main, dict(tips, exe="ModOrganizer.exe")]))
        win32 = {"pid": 4300, "exe": "LOOT.exe", "title": "Warning",
                 "class": "#32770", "modal": True, "visible": True}
        self.assertEqual("blocking_modal",
                         stability._loot_stop_signal(data, [win32])["source"])

    def test_qt_first_time_tips_early_fallback_through_stubbed_windows(self):
        data = self.base / "loot-data"
        data.mkdir()
        proc = mock.Mock(pid=4300)
        proc.poll.side_effect = [None, 0]
        proc.wait.return_value = 0
        proc.communicate.side_effect = subprocess.TimeoutExpired("MO2", 2)
        windows = [
            {"pid": 4300, "exe": "LOOT.exe", "title": "LOOT",
             "class": "Qt6111QWindowIcon", "modal": False, "visible": True},
            {"pid": 4300, "exe": "LOOT.exe", "title": "First-Time Tips",
             "class": "Qt6111QWindowIcon", "modal": False, "visible": True},
        ]
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), \
             mock.patch.object(stability, "_loot_windows", return_value=windows), \
             mock.patch.object(stability, "terminate_tree",
                               return_value=SimpleNamespace(returncode=0)) as stop:
            result = stability.loot_sort(
                self.ctx, exe=self.base / "LOOT.exe",
                runner=lambda *_args, **_kw: proc,
                clock=iter((0, 0, 3)).__next__)
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("blocking_modal", result["stop_signal"]["source"])
        self.assertIn("First-Time Tips", result["reason"])
        self.assertIn("stopped early", result["reason"])
        stop.assert_called_once()
        self.assertEqual(4300, stop.call_args.args[0])
        self.assertEqual(1, proc.communicate.call_count)

    def test_duplicate_general_meta_ini_reads_baseline_version(self):
        folder = self.base / "Address Library for SKSE Plugins"
        folder.mkdir()
        (folder / "meta.ini").write_text(
            "[General]\nfileid=795954\n[General]\nversion=13\n",
            encoding="utf-8", newline="\n")
        self.assertEqual("13", stability._installed_version(folder))

    def test_stale_cancel_log_is_cleared_before_launch(self):
        data = self.base / "loot-data"
        data.mkdir()
        log = data / "LOOTDebugLog.txt"
        log.write_text("Auto-sort has been cancelled in an earlier run\n",
                       encoding="utf-8")
        def runner(*_args, **_kwargs):
            return SimpleNamespace(returncode=0, communicate=lambda timeout: ("", ""))
        with mock.patch.object(stability, "ensure_loot_data", return_value=data):
            result = stability.loot_sort(
                self.ctx, exe=self.base / "LOOT.exe", runner=runner,
                order_digest=lambda _p: "unchanged")
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("UNCHANGED_UNVERIFIED", result["reason_code"])
        self.assertNotIn("stop_signal", result)
        self.assertEqual(b"", log.read_bytes())

    def test_cancel_text_after_exit_zero_cannot_pass_on_changed_order(self):
        data = self.base / "loot-data"
        data.mkdir()
        def runner(*_args, **_kwargs):
            def done(timeout):
                (data / "LOOTDebugLog.txt").write_text(
                    "[error] Auto-sort has been cancelled as error displayed.\n",
                    encoding="utf-8")
                return "", ""
            return SimpleNamespace(returncode=0, communicate=done)
        hashes = iter(("before", "after"))
        with mock.patch.object(stability, "ensure_loot_data", return_value=data):
            result = stability.loot_sort(
                self.ctx, exe=self.base / "LOOT.exe", runner=runner,
                order_digest=lambda _p: next(hashes))
        self.assertEqual("FALLBACK", result["status"])
        self.assertEqual("log", result["stop_signal"]["source"])
        self.assertIn("cancelled", result["reason"].casefold())

    def test_cancel_cleanup_failure_still_aborts(self):
        data = self.base / "loot-data"
        data.mkdir()
        proc = mock.Mock(pid=4220)
        proc.poll.return_value = None
        def communicate(timeout):
            (data / "LOOTDebugLog.txt").write_text(
                "Auto-sort has been cancelled\n", encoding="utf-8")
            raise subprocess.TimeoutExpired("MO2", timeout)
        proc.communicate.side_effect = communicate
        with mock.patch.object(stability, "ensure_loot_data", return_value=data), \
             mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree",
                               return_value=SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(stability.LootCleanupError, "tree kill failed"):
                modops.go_loot(self.ctx, lambda ctx: stability.loot_sort(
                    ctx, exe=self.base / "LOOT.exe", runner=lambda *_a, **_kw: proc,
                    clock=iter((0, 0, 1801)).__next__))


if __name__ == "__main__":
    unittest.main()
