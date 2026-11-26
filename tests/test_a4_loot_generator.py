"""A4: LOOT stops fast on logged error messages; capacity never edits receipt-bound outputs."""
import hashlib
import os
import stat
import struct
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_stability as stability
import modops_conflicts as conflicts

LOG_OK = ("[22:48:12.1] [error]: Failed to find the style sheet for the theme\n"
          "[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n"
          "[22:48:13.0] [trace]: Checking that the current install is valid\n")
LOG_ERR = LOG_OK + ('[22:48:13.1] [error]: "A.esp" requires "SKSE/Plugins/X.dll", '
                    "but it is missing.\n")


def plugin():
    return (struct.pack("<4sIIIII", b"TES4", 0, 0, 0, 0, 0)
            + struct.pack("<4sIIIII", b"NPC_", 0, 0, 0x800, 0, 0))


class LootErrorStopTests(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.data = self.base / "loot-data"
        self.data.mkdir()
        self.log = self.data / "LOOTDebugLog.txt"

    def test_startup_theme_error_before_masterlist_is_ignored(self):
        self.log.write_text(LOG_OK, encoding="utf-8")
        state = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], state))
        self.assertIsNone(stability._loot_stop_signal(self.data, [], state))

    def test_error_after_load_stops_once_log_is_idle(self):
        self.log.write_text(LOG_ERR, encoding="utf-8")
        state = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], state))  # may still grow
        signal = stability._loot_stop_signal(self.data, [], state)
        self.assertEqual("log_error", signal["source"])
        self.assertIn("requires", signal["message"])
        self.assertEqual(1, signal["error_count"])

    def test_growing_log_is_not_stopped(self):
        self.log.write_text(LOG_ERR, encoding="utf-8")
        state = {}
        stability._loot_stop_signal(self.data, [], state)
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write("[22:48:14.0] [trace]: more\n")
        self.assertIsNone(stability._loot_stop_signal(self.data, [], state))

    def test_without_state_errors_do_not_stop(self):
        self.log.write_text(LOG_ERR, encoding="utf-8")
        self.assertIsNone(stability._loot_stop_signal(self.data, []))

    def test_marker_survives_a_log_far_larger_than_the_tail_window(self):
        trace = "[22:48:13.5] [trace]: filler line for the sorting stage\n" * 12000
        self.assertGreater(len(trace), 600 * 1024)
        self.log.write_text(LOG_OK + trace + '[22:49:00.0] [error]: "B.esp" requires '
                            '"../skse64_loader.exe", but it is missing.\n', encoding="utf-8")
        size, errors = stability._loot_log_errors(self.data)
        self.assertGreater(size, 600 * 1024)
        self.assertEqual(1, len(errors))
        self.assertIn("skse64_loader", errors[0])
        state = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], state))
        self.assertEqual("log_error",
                         stability._loot_stop_signal(self.data, [], state)["source"])

    def test_startup_error_ignored_even_in_a_huge_log(self):
        self.log.write_text(LOG_OK + "[22:48:13.5] [trace]: x\n" * 40000, encoding="utf-8")
        self.assertEqual([], stability._loot_log_errors(self.data)[1])

    def test_sort_fails_fast_with_the_logged_error_not_after_1800s(self):
        proc = mock.Mock(pid=5)
        proc.poll.side_effect = [None, 0]
        proc.wait.return_value = 0
        calls = []

        def communicate(timeout):
            calls.append(timeout)
            self.log.write_text(LOG_ERR, encoding="utf-8")
            raise subprocess.TimeoutExpired("LOOT", timeout)
        proc.communicate.side_effect = communicate
        profile = self.ctx.profile_dir
        profile.mkdir(parents=True)
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"TES4")
        (profile / "modlist.txt").write_text("", encoding="utf-8")
        (profile / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        ticks = iter(range(0, 100, 2))
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.data), \
             mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree",
                               return_value=SimpleNamespace(returncode=0)):
            outcome = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe",
                                          runner=lambda *a, **k: proc,
                                          clock=lambda: next(ticks))
        self.assertEqual("FALLBACK", outcome["status"])
        self.assertEqual(2, len(calls))
        self.assertIn("log_error", outcome["reason"])
        self.assertIn("requires", outcome["reason"])
        self.assertNotIn("TimeoutExpired", outcome["reason"])


class LootViewRequirementTests(FakeMO2, unittest.TestCase):

    def test_view_links_game_root_files_and_winning_skse_dlls(self):
        profile = self.ctx.profile_dir
        profile.mkdir(parents=True)
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"TES4")
        (self.game / "skse64_loader.exe").write_bytes(b"loader")
        for mod, payload in (("Low", b"low"), ("High", b"high")):
            folder = self.mo2 / "mods" / mod / "SKSE" / "Plugins"
            folder.mkdir(parents=True)
            (folder / "PapyrusUtil.dll").write_bytes(payload)
            (folder / "note.txt").write_bytes(b"x")
        (self.mo2 / "mods" / "Low" / "A.esp").write_bytes(b"TES4")
        (profile / "modlist.txt").write_text("+High\n+Low\n", encoding="utf-8")
        (profile / "plugins.txt").write_text("*Skyrim.esm\n*A.esp\n", encoding="utf-8")
        root = self.base / "view"
        stability._loot_build_view(self.ctx, root)
        self.assertEqual(b"loader", (root / "game" / "skse64_loader.exe").read_bytes())
        dll = root / "game" / "Data" / "SKSE" / "Plugins"
        self.assertEqual(b"high", (dll / "PapyrusUtil.dll").read_bytes())
        self.assertFalse((dll / "note.txt").exists())
        self.assertFalse(list((root / "game" / "Data").glob("*.bsa")))

    def _skse_profile(self):
        profile = self.ctx.profile_dir
        profile.mkdir(parents=True)
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"TES4")
        (profile / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        return profile

    def test_readonly_overridden_dll_and_cleanup_keep_sources_intact(self):
        profile = self._skse_profile()
        low = self.mo2 / "mods" / "Low" / "SKSE" / "Plugins"
        high = self.mo2 / "mods" / "High" / "SKSE" / "Plugins"
        for folder, payload in ((low, b"low"), (high, b"high")):
            folder.mkdir(parents=True)
            (folder / "X.dll").write_bytes(payload)
        os.chmod(low / "X.dll", stat.S_IREAD)
        os.chmod(self.game / "Data" / "Skyrim.esm", stat.S_IREAD)
        (self.game / "skse64_loader.exe").write_bytes(b"loader")
        os.chmod(self.game / "skse64_loader.exe", stat.S_IREAD)
        (profile / "modlist.txt").write_text("+High\n+Low\n", encoding="utf-8")
        root = self.base / "view"
        try:
            stability._loot_build_view(self.ctx, root)  # must not raise PermissionError
            self.assertEqual(b"high", (root / "game" / "Data" / "SKSE" / "Plugins" / "X.dll").read_bytes())
            stability._loot_remove_view(root)
            self.assertFalse(root.exists())
            for real in (low / "X.dll", self.game / "skse64_loader.exe"):
                self.assertFalse(os.stat(real).st_mode & stat.S_IWRITE, real)
        finally:
            for real in (low / "X.dll", self.game / "skse64_loader.exe",
                         self.game / "Data" / "Skyrim.esm"):
                os.chmod(real, stat.S_IREAD | stat.S_IWRITE)

    def test_overwrite_skse_wins_and_symlinks_are_skipped(self):
        profile = self._skse_profile()
        mod = self.mo2 / "mods" / "Mod" / "SKSE" / "Plugins"
        mod.mkdir(parents=True)
        (mod / "X.dll").write_bytes(b"mod")
        over = self.mo2 / "overwrite" / "SKSE" / "Plugins"
        over.mkdir(parents=True)
        (over / "X.dll").write_bytes(b"over")
        outside = self.base / "outside.dll"
        outside.write_bytes(b"sym")
        linked = False
        try:
            os.symlink(outside, mod / "Link.dll")
            linked = True
        except (OSError, NotImplementedError):
            pass  # no symlink privilege: only the overwrite part is checked
        (profile / "modlist.txt").write_text("+Mod\n", encoding="utf-8")
        root = self.base / "view"
        stability._loot_build_view(self.ctx, root)
        plugins = root / "game" / "Data" / "SKSE" / "Plugins"
        self.assertEqual(b"over", (plugins / "X.dll").read_bytes())
        self.assertFalse(linked and (plugins / "Link.dll").exists())

    def test_link_copies_readonly_and_hardlinks_writable(self):
        ro, rw = self.base / "ro.bin", self.base / "rw.bin"
        ro.write_bytes(b"a")
        rw.write_bytes(b"b")
        os.chmod(ro, stat.S_IREAD)
        try:
            self.assertEqual(1, stability._loot_link(ro, self.base / "ro.copy"))
            self.assertTrue(os.stat(self.base / "ro.copy").st_mode & stat.S_IWRITE)
            self.assertEqual(0, stability._loot_link(rw, self.base / "rw.link"))
            self.assertTrue(os.path.samefile(rw, self.base / "rw.link"))
        finally:
            os.chmod(ro, stat.S_IREAD | stat.S_IWRITE)


class CapacityKeepsReceiptBoundOutputTests(FakeMO2, unittest.TestCase):

    def _output(self):
        root = self.mo2 / "mods" / "EasyNPC Output"
        root.mkdir()
        esp = root / "NPC Appearances Merged.esp"
        esp.write_bytes(plugin())
        digest = hashlib.sha256(esp.read_bytes()).hexdigest()
        modops.write_json(root / ".modops-autogen.json", {
            "schema": "modops.easynpc-auto.v1",
            "files": {"NPC Appearances Merged.esp": digest}})
        return esp, digest

    def test_capacity_fix_leaves_easynpc_output_matching_its_receipt(self):
        esp, digest = self._output()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+EasyNPC Output\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*NPC Appearances Merged.esp\n", encoding="utf-8")
        result = stability.capacity(self.ctx, fix=True,
                                    snapshot_fn=lambda files: self.base / "snapshot")
        self.assertEqual([], result["flagged"])
        self.assertEqual(digest, hashlib.sha256(esp.read_bytes()).hexdigest())
        self.assertEqual([], conflicts.generator_ownership_problems(
            self.mo2, ["EasyNPC Output"]))

    def test_budget_does_not_count_autogen_output_as_safe_esl_candidate(self):
        self._output()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*NPC Appearances Merged.esp\n", encoding="utf-8")
        entries = [{"name": "EasyNPC Output", "enabled": True, "plugins": []}]
        with mock.patch.object(stability, "eligibility", return_value=(True, [])),              mock.patch.object(stability, "scan_formids", return_value={}):
            result = stability.measure_plugin_budget(self.ctx, entries)
        self.assertEqual(0, result["safe_esl_candidates"])
        self.assertEqual([], result["safe_esl_plugins"])

    def test_compact_blocks_autogen_marker_as_generated_output(self):
        import modops_compact as compact
        esp, _digest = self._output()
        self.assertEqual("GENERATED_OUTPUT",
                         compact.external_blocker(self.ctx, esp, "EasyNPC Output"))

    def test_real_foreign_edit_is_still_caught(self):
        esp, _digest = self._output()
        esp.write_bytes(plugin() + b"x")
        problems = conflicts.generator_ownership_problems(self.mo2, ["EasyNPC Output"])
        self.assertEqual(1, len(problems))
        self.assertIn("differs from its receipt hash", problems[0])


if __name__ == "__main__":
    unittest.main()
