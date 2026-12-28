"""A4: LOOT stops fast when its log stalls after install checks; capacity never edits receipt-bound outputs."""
import hashlib, os, stat, struct, subprocess, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_conflicts as conflicts
import modops_stability as stability

LOG_OK = "[22:48:12.1] [error]: Failed to find the style sheet for the theme\n[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n[22:48:13.0] [trace]: Checking that the current install is valid\n"
RUN21_TAIL = "[22:48:13.1] [error]: Failed to read metadata for: A.esp\n[22:48:13.2] [error]: Failed to read metadata for: B.esp\n"
plugin = lambda: struct.pack("<4sIIIII", b"TES4", 0, 0, 0, 0, 0) + struct.pack("<4sIIIII", b"NPC_", 0, 0, 0x800, 0, 0)

class LootErrorStopTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.data = self.base / "loot-data"
        self.data.mkdir()
        self.log = self.data / "LOOTDebugLog.txt"

    def _polls(self, n, grow=""):
        st = {}
        out = []
        for _ in range(n):
            out.append(stability._loot_stop_signal(self.data, [], st))
            if grow:
                with self.log.open("a", encoding="utf-8") as h: h.write(grow)
        return out

    def test_stalled_install_check_log_stops_on_twelfth_unchanged_poll(self):
        n = stability.LOOT_STALL_POLLS
        self.log.write_text(LOG_OK, encoding="utf-8")
        *early, last = self._polls(n)
        self.assertEqual(([None] * (n - 1), "log_no_sort", 12), (early, last["source"], n))
        self.assertIn("without sorting", last["message"])
        self.assertIsNone(stability._loot_stop_signal(self.data, []))
        self.log.write_text(LOG_OK.replace("[trace]: Checking", "[trace]: cHeCkInG") + RUN21_TAIL, encoding="utf-8")
        self.assertEqual("log_no_sort", self._polls(n)[-1]["source"])

    def test_install_check_stays_latched_after_the_tail_rolls_past_it(self):
        self.log.write_text(LOG_OK, encoding="utf-8")
        st = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        self.log.write_text("[22:48:14.0] [trace]: metadata\n" * 20000, encoding="utf-8")  # > 512 KB: the check line leaves the tail
        out = [stability._loot_stop_signal(self.data, [], st) for _ in range(stability.LOOT_STALL_POLLS)]
        self.assertTrue(st["checked"] and not st["sorted"])
        self.assertEqual("log_no_sort", out[-1]["source"])

    def test_sorted_growing_or_pre_check_logs_never_stall(self):
        n = stability.LOOT_STALL_POLLS + 2
        self.log.write_text(LOG_OK + "[22:48:20.0] [info]: Sorting operation complete.\n", encoding="utf-8")
        self.assertEqual([None] * n, self._polls(n))
        st = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        self.log.write_text("[22:48:21.0] [trace]: metadata\n" * 20000, encoding="utf-8")  # > 512 KB: the sort line leaves the tail
        self.assertEqual([None] * n, [stability._loot_stop_signal(self.data, [], st) for _ in range(n)])
        self.assertTrue(st["checked"] and st["sorted"])
        self.log.write_text(LOG_OK, encoding="utf-8")
        self.assertEqual([None] * n, self._polls(n, grow="[22:48:14.0] [trace]: sorting more\n"))
        self.log.write_text("[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n", encoding="utf-8")
        self.assertEqual([None] * n, self._polls(n))
        self.log.unlink()
        self.assertEqual([None] * n, self._polls(n))

    def test_ambiguous_load_order_dialog_waits_for_sort_and_fails_only_on_stall(self):
        n = stability.LOOT_STALL_POLLS
        amb = {"pid": 4300, "exe": "LOOT.exe", "title": "Ambiguous load order detected", "class": "Qt6111QWindowIcon", "modal": False, "visible": True}
        def polls(k, wins, st=None, grow=""):
            st, out = {} if st is None else st, []
            for _ in range(k):
                out.append(stability._loot_stop_signal(self.data, wins, st))
                if grow:
                    with self.log.open("a", encoding="utf-8") as h: h.write(grow)
            return out
        self.log.write_text(LOG_OK + "[22:48:14.0] [info]: Beginning sorting operation.\n", encoding="utf-8")  # (a) LOOT keeps sorting behind the dialog
        self.assertEqual([None] * (n + 2), polls(n + 2, [amb], grow="[22:48:15.0] [trace]: sorting\n"))
        self.assertIsNone(stability._loot_stop_signal(self.data, [amb]))
        pre = "[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n"
        mid = LOG_OK
        post = LOG_OK + "[22:48:20.0] [info]: Sorting operation complete.\n"
        for text in (None, pre, mid, post):  # (b) missing log, pre-check, mid-sort, post-sort error dialog keeping LOOT open
            self.log.unlink(missing_ok=True)
            if text: self.log.write_text(text, encoding="utf-8")
            *early, last = polls(n, [amb])
            self.assertEqual(([None] * (n - 1), "blocking_modal", "Ambiguous load order detected", 4300), (early, last["source"], last["message"], last["pid"]))
            self.assertEqual("log_no_sort" if text == mid else None, (polls(n, [])[-1] or {}).get("source"))  # counterexample: without the dialog only mid-sort stalls
        self.log.write_text(pre, encoding="utf-8")  # (c) dialog closes before the stall limit: idle resets
        st = {}
        self.assertEqual(([None] * (n - 1), ([None] * (n + 2), 0)), (polls(n - 1, [amb], st), (polls(n + 2, [], st), st['idle'])))
        line = "[22:48:13.0] [trace]: Checking that the current install is valid\n"
        self.log.write_text(line.replace("Checking", "Xhecking"), encoding="utf-8")  # (d) same-size in-place overwrite flips checked
        st = {}
        self.assertEqual([None] * (n - 1), polls(n - 1, [amb], st))
        size = self.log.stat().st_size
        self.log.write_text(line, encoding="utf-8")
        self.assertEqual((size, None, 1, True), (self.log.stat().st_size, stability._loot_stop_signal(self.data, [], st), st["idle"], st["checked"]))
        *early, last = polls(n - 1, [], st)
        self.assertEqual(([None] * (n - 2), "log_no_sort"), (early, last["source"]))
        tips = dict(amb, title="First-Time Tips")
        err = {"pid": 4301, "exe": "LOOT.exe", "title": "Error", "class": "#32770", "modal": True, "visible": True}
        for wins, want in (([amb, tips], "First-Time Tips"), ([tips, amb], "First-Time Tips"), ([amb, err], "Error"), ([err, amb], "Error")):  # (e) any other modal fails on poll 1
            self.assertEqual((('blocking_modal', want), want),
                (tuple((stability._loot_stop_signal(self.data, wins, {})[k] for k in ('source', 'message'))),
                stability._loot_stop_signal(self.data, wins)['message']))

    def test_sort_fails_fast_on_a_stalled_log_not_after_1800s(self):
        proc, calls = mock.Mock(pid=5, wait=mock.Mock(return_value=0)), []
        proc.poll.side_effect = [None, 0]
        def communicate(timeout):
            calls.append(timeout)
            self.log.write_text(LOG_OK + RUN21_TAIL, encoding="utf-8")
            raise subprocess.TimeoutExpired("LOOT", timeout)
        proc.communicate.side_effect = communicate
        prof = self.ctx.profile_dir
        prof.mkdir(parents=True)
        (self.game / "Data" / "Skyrim.esm").write_bytes(b"TES4")
        (prof / "modlist.txt").write_text("", encoding="utf-8")
        (prof / "plugins.txt").write_text("*Skyrim.esm\n", encoding="utf-8")
        ticks = iter(range(0, 100, 2))
        with mock.patch.object(stability, "ensure_loot_data", return_value=self.data), mock.patch.object(stability, "_loot_windows", return_value=[]), \
             mock.patch.object(stability, "terminate_tree", return_value=SimpleNamespace(returncode=0)) as killed:
            out = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc, clock=lambda: next(ticks))
        self.assertEqual(("FALLBACK", stability.LOOT_STALL_POLLS, "log_no_sort", 5), (out["status"], len(calls), out["stop_signal"]["source"], killed.call_args.args[0]))
        self.assertTrue("log_no_sort" in out["reason"] and "TimeoutExpired" not in out["reason"])

class ScrambledBugsJsoncTests(FakeMO2, unittest.TestCase):
    def test_comments_stripped_strings_kept_and_broken_json_invalid(self):
        sb = self.base / "ScrambledBugs.json"
        with mock.patch.object(stability, "tune", return_value={"changes": [], "notes": []}), mock.patch.object(stability, "_find_config", return_value=sb):
            sb.write_text('/* header */\n{\n  // patches\n  "url": "https://example.com", /* x */ "a": "q\\"//", "n": 1 // tail\n}\n\n', encoding="utf-8")
            self.assertTrue(stability.optimize_game_audit(self.ctx)["scrambled_bugs"]["valid_json"])
            sb.write_text('{"a": }', encoding="utf-8")
            self.assertFalse(stability.optimize_game_audit(self.ctx)["scrambled_bugs"]["valid_json"])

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
        low = self.mo2 / "mods" / "Low" / "SKSE" / "Plugins"
        high = self.mo2 / "mods" / "High" / "SKSE" / "Plugins"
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
        mod = self.mo2 / "mods" / "Mod" / "SKSE" / "Plugins"
        over = self.mo2 / "overwrite" / "SKSE" / "Plugins"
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
        ro = self.base / "ro.bin"
        rw = self.base / "rw.bin"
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
