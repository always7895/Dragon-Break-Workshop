"""A4: LOOT stops fast on logged error messages; capacity never edits receipt-bound outputs."""
import hashlib, os, stat, struct, subprocess, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_conflicts as conflicts
import modops_stability as stability

LOG_OK = "[22:48:12.1] [error]: Failed to find the style sheet for the theme\n[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n[22:48:13.0] [trace]: Checking that the current install is valid\n"
LOG_ERR = LOG_OK + '[22:48:13.1] [error]: "A.esp" requires "SKSE/Plugins/X.dll", but it is missing.\n'
plugin = lambda: struct.pack("<4sIIIII", b"TES4", 0, 0, 0, 0, 0) + struct.pack("<4sIIIII", b"NPC_", 0, 0, 0x800, 0, 0)

class LootErrorStopTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.data = self.base / "loot-data"
        self.data.mkdir()
        self.log = self.data / "LOOTDebugLog.txt"

    def test_log_stop_signal_rules(self):
        self.log.write_text(LOG_OK, encoding="utf-8")
        st = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        self.log.write_text(LOG_ERR, encoding="utf-8")
        self.assertIsNone(stability._loot_stop_signal(self.data, []))
        st2 = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st2))
        sig = stability._loot_stop_signal(self.data, [], st2)
        self.assertEqual(("log_error", 1), (sig["source"], sig["error_count"]))
        self.assertIn("requires", sig["message"])
        st3 = {}
        stability._loot_stop_signal(self.data, [], st3)
        with self.log.open("a", encoding="utf-8") as h: h.write("[22:48:14.0] [trace]: more\n")
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st3))

    def test_huge_logs_preserve_marker_and_ignore_startup_error(self):
        trace = "[22:48:13.5] [trace]: filler line for the sorting stage\n" * 12000
        self.assertGreater(len(trace), 600 * 1024)
        self.log.write_text(LOG_OK + trace + '[22:49:00.0] [error]: "B.esp" requires "../skse64_loader.exe", but it is missing.\n', encoding="utf-8")
        size, errors = stability._loot_log_errors(self.data)
        self.assertTrue(size > 600 * 1024 and len(errors) == 1 and "skse64_loader" in errors[0])
        st = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        self.assertEqual("log_error", stability._loot_stop_signal(self.data, [], st)["source"])
        self.log.write_text(LOG_OK + "[22:48:13.5] [trace]: x\n" * 40000, encoding="utf-8")
        self.assertEqual([], stability._loot_log_errors(self.data)[1])

    def test_sort_fails_fast_with_the_logged_error_not_after_1800s(self):
        proc, calls = mock.Mock(pid=5, wait=mock.Mock(return_value=0)), []
        proc.poll.side_effect = [None, 0]
        def communicate(timeout):
            calls.append(timeout)
            self.log.write_text(LOG_ERR, encoding="utf-8")
            raise subprocess.TimeoutExpired("LOOT", timeout)
        proc.communicate.side_effect = communicate
        prof = self.ctx.profile_dir
        prof.mkdir(parents=True)
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"TES4")
        (prof / "modlist.txt").write_text("", encoding="utf-8")
        (prof / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        ticks = iter(range(0, 100, 2))
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.data), mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=0)):
            out = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc, clock=lambda: next(ticks))
        self.assertEqual(("FALLBACK", 2), (out["status"], len(calls)))
        self.assertTrue("log_error" in out["reason"] and "requires" in out["reason"] and "TimeoutExpired" not in out["reason"])

class LootViewRequirementTests(FakeMO2, unittest.TestCase):
    def _skse_profile(self, modlist=""):
        prof = self.ctx.profile_dir
        prof.mkdir(parents=True)
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"TES4")
        (prof / "modlist.txt").write_text(modlist, encoding="utf-8")
        (prof / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        return prof

    def test_view_links_game_root_files_and_winning_skse_dlls(self):
        prof = self._skse_profile("+High\n+Low\n")
        (self.game / "skse64_loader.exe").write_bytes(b"loader")
        for mod, payload in (("Low", b"low"), ("High", b"high")):
            d = self.mo2 / "mods" / mod / "SKSE" / "Plugins"
            d.mkdir(parents=True)
            (d / "PapyrusUtil.dll").write_bytes(payload)
            (d / "note.txt").write_bytes(b"x")
        (self.mo2 / "mods" / "Low" / "A.esp").write_bytes(b"TES4")
        (prof / "plugins.txt").write_text("*Skyrim.esm\n*A.esp\n", encoding="utf-8")
        root = self.base / "view"
        stability._loot_build_view(self.ctx, root)
        dll = root / "game" / "Data" / "SKSE" / "Plugins"
        self.assertEqual((b"loader", b"high"), ((root / "game" / "skse64_loader.exe").read_bytes(), (dll / "PapyrusUtil.dll").read_bytes()))
        self.assertFalse((dll / "note.txt").exists() or list((root / "game" / "Data").glob("*.bsa")))

    def test_readonly_overridden_dll_and_cleanup_keep_sources_intact(self):
        self._skse_profile("+High\n+Low\n")
        low, high = self.mo2 / "mods" / "Low" / "SKSE" / "Plugins", self.mo2 / "mods" / "High" / "SKSE" / "Plugins"
        for d, payload in ((low, b"low"), (high, b"high")):
            d.mkdir(parents=True)
            (d / "X.dll").write_bytes(payload)
        (self.game / "skse64_loader.exe").write_bytes(b"loader")
        ro_files = (low / "X.dll", self.game / "skse64_loader.exe", self.game / "Data" / "Skyrim.esm")
        for f in ro_files: os.chmod(f, stat.S_IREAD)
        root = self.base / "view"
        try:
            stability._loot_build_view(self.ctx, root)
            self.assertEqual(b"high", (root / "game" / "Data" / "SKSE" / "Plugins" / "X.dll").read_bytes())
            stability._loot_remove_view(root)
            self.assertFalse(root.exists())
            for real in ro_files[:2]: self.assertFalse(os.stat(real).st_mode & stat.S_IWRITE, real)
        finally:
            for real in ro_files: os.chmod(real, stat.S_IREAD | stat.S_IWRITE)

    def test_overwrite_symlinks_and_link_helpers(self):
        self._skse_profile("+Mod\n")
        mod, over = self.mo2 / "mods" / "Mod" / "SKSE" / "Plugins", self.mo2 / "overwrite" / "SKSE" / "Plugins"
        mod.mkdir(parents=True)
        over.mkdir(parents=True)
        (mod / "X.dll").write_bytes(b"mod")
        (over / "X.dll").write_bytes(b"over")
        outside = self.base / "outside.dll"
        outside.write_bytes(b"sym")
        linked = False
        try:
            os.symlink(outside, mod / "Link.dll")
            linked = True
        except (OSError, NotImplementedError): pass
        root = self.base / "view"
        stability._loot_build_view(self.ctx, root)
        plugins = root / "game" / "Data" / "SKSE" / "Plugins"
        self.assertEqual(b"over", (plugins / "X.dll").read_bytes())
        self.assertFalse(linked and (plugins / "Link.dll").exists())
        ro, rw = self.base / "ro.bin", self.base / "rw.bin"
        ro.write_bytes(b"a")
        rw.write_bytes(b"b")
        os.chmod(ro, stat.S_IREAD)
        try:
            self.assertEqual((1, 0), (stability._loot_link(ro, self.base / "ro.copy"), stability._loot_link(rw, self.base / "rw.link")))
            self.assertTrue(os.stat(self.base / "ro.copy").st_mode & stat.S_IWRITE and os.path.samefile(rw, self.base / "rw.link"))
        finally: os.chmod(ro, stat.S_IREAD | stat.S_IWRITE)

class CapacityKeepsReceiptBoundOutputTests(FakeMO2, unittest.TestCase):
    def _output(self):
        root = self.mo2 / "mods" / "EasyNPC Output"
        root.mkdir()
        esp = root / "NPC Appearances Merged.esp"
        esp.write_bytes(plugin())
        digest = hashlib.sha256(esp.read_bytes()).hexdigest()
        modops.write_json(root / ".modops-autogen.json", {"schema": "modops.easynpc-auto.v1", "files": {"NPC Appearances Merged.esp": digest}})
        return esp, digest

    def test_capacity_budget_compact_and_foreign_edit(self):
        import modops_compact as compact
        esp, digest = self._output()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+EasyNPC Output\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*NPC Appearances Merged.esp\n", encoding="utf-8")
        res = stability.capacity(self.ctx, fix=True, snapshot_fn=lambda files: self.base / "snapshot")
        self.assertEqual(([], digest, []), (res["flagged"], hashlib.sha256(esp.read_bytes()).hexdigest(), conflicts.generator_ownership_problems(self.mo2, ["EasyNPC Output"])))
        with mock.patch.object(stability, "eligibility", return_value=(True, [])), mock.patch.object(stability, "scan_formids", return_value={}):
            bud = stability.measure_plugin_budget(self.ctx, [{"name": "EasyNPC Output", "enabled": True, "plugins": []}])
        self.assertEqual((0, [], "GENERATED_OUTPUT"), (bud["safe_esl_candidates"], bud["safe_esl_plugins"], compact.external_blocker(self.ctx, esp, "EasyNPC Output")))
        esp.write_bytes(plugin() + b"x")
        problems = conflicts.generator_ownership_problems(self.mo2, ["EasyNPC Output"])
        self.assertTrue(len(problems) == 1 and "differs from its receipt hash" in problems[0])

if __name__ == "__main__":
    unittest.main()
