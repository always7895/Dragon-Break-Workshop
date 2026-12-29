import hashlib, os, stat, struct, subprocess, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, po, put, rbytes, md, ae, af, at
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
        put(self.log, LOG_OK)
        *early, last = self._polls(n)
        at(
            (([None] * (n - 1), "log_no_sort", 12)) == ((early, last["source"], n))
            and (("without sorting") in (last["message"]) and (stability._loot_stop_signal(self.data, [])) is None)
        )
        put(self.log, LOG_OK.replace("[trace]: Checking", "[trace]: cHeCkInG") + RUN21_TAIL)
        ae("log_no_sort", self._polls(n)[-1]["source"])

    def test_install_check_stays_latched_after_the_tail_rolls_past_it(self):
        put(self.log, LOG_OK)
        st = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        put(self.log, "[22:48:14.0] [trace]: metadata\n" * 20000)  # > 512 KB: the check line leaves the tail
        out = [stability._loot_stop_signal(self.data, [], st) for _ in range(stability.LOOT_STALL_POLLS)]
        at((st["checked"] and not st["sorted"]) and ("log_no_sort") == (out[-1]["source"]))

    def test_sorted_growing_or_pre_check_logs_never_stall(self):
        n = stability.LOOT_STALL_POLLS + 2
        put(self.log, LOG_OK + "[22:48:20.0] [info]: Sorting operation complete.\n")
        ae([None] * n, self._polls(n))
        st = {}
        self.assertIsNone(stability._loot_stop_signal(self.data, [], st))
        put(self.log, "[22:48:21.0] [trace]: metadata\n" * 20000)  # > 512 KB: the sort line leaves the tail
        at(([None] * n) == ([stability._loot_stop_signal(self.data, [], st) for _ in range(n)]) and (st["checked"] and st["sorted"]))
        put(self.log, LOG_OK)
        ae([None] * n, self._polls(n, grow="[22:48:14.0] [trace]: sorting more\n"))
        put(self.log, "[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n")
        ae([None] * n, self._polls(n))
        self.log.unlink()
        ae([None] * n, self._polls(n))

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
        put(self.log, LOG_OK + "[22:48:14.0] [info]: Beginning sorting operation.\n")  # (a) LOOT keeps sorting behind the dialog
        at(
            ([None] * (n + 2)) == (polls(n + 2, [amb], grow="[22:48:15.0] [trace]: sorting\n"))
            and (stability._loot_stop_signal(self.data, [amb])) is None
        )
        pre = "[22:48:12.2] [debug]: Parsing the prelude and masterlist.\n"
        mid = LOG_OK
        post = LOG_OK + "[22:48:20.0] [info]: Sorting operation complete.\n"
        for text in (None, pre, mid, post):  # (b) missing log, pre-check, mid-sort, post-sort error dialog keeping LOOT open
            self.log.unlink(missing_ok=True)
            if text: put(self.log, text)
            *early, last = polls(n, [amb])
            ae(
                (([None] * (n - 1), "blocking_modal", "Ambiguous load order detected", 4300), "log_no_sort" if text == mid else None,),
                ((early, last["source"], last["message"], last["pid"]), (polls(n, [])[-1] or {}).get("source"),),
            )  # counterexample: without the dialog only mid-sort stalls
        put(self.log, pre)  # (c) dialog closes before the stall limit: idle resets
        st = {}
        ae(([None] * (n - 1), ([None] * (n + 2), 0)), (polls(n - 1, [amb], st), (polls(n + 2, [], st), st['idle'])))
        line = "[22:48:13.0] [trace]: Checking that the current install is valid\n"
        put(self.log, line.replace("Checking", "Xhecking"))  # (d) same-size in-place overwrite flips checked
        st = {}
        ae([None] * (n - 1), polls(n - 1, [amb], st))
        size = self.log.stat().st_size
        put(self.log, line)
        ae((size, None, 1, True), (self.log.stat().st_size, stability._loot_stop_signal(self.data, [], st), st["idle"], st["checked"]))
        *early, last = polls(n - 1, [], st)
        ae(([None] * (n - 2), "log_no_sort"), (early, last["source"]))
        tips = dict(amb, title="First-Time Tips")
        err = {"pid": 4301, "exe": "LOOT.exe", "title": "Error", "class": "#32770", "modal": True, "visible": True}
        for wins, want in (([amb, tips], "First-Time Tips"), ([tips, amb], "First-Time Tips"), ([amb, err], "Error"), ([err, amb], "Error")):  # (e) any other modal fails on poll 1
            ae((('blocking_modal', want), want),
                (tuple((stability._loot_stop_signal(self.data, wins, {})[k] for k in ('source', 'message'))),
                stability._loot_stop_signal(self.data, wins)['message']))

    def test_sort_fails_fast_on_a_stalled_log_not_after_1800s(self):
        proc, calls = mock.Mock(pid=5, wait=mock.Mock(return_value=0)), []
        proc.poll.side_effect = [None, 0]
        def communicate(timeout):
            calls.append(timeout)
            put(self.log, LOG_OK + RUN21_TAIL)
            raise subprocess.TimeoutExpired("LOOT", timeout)
        proc.communicate.side_effect = communicate
        prof = self.ctx.profile_dir
        md(prof)
        put(self.game / 'Data/Skyrim.esm', b"TES4")
        put(prof / "modlist.txt", "")
        put(prof / "plugins.txt", "*Skyrim.esm\n")
        ticks = iter(range(0, 100, 2))
        with po(stability, "ensure_loot_data", self.data), po(stability, "_loot_windows", []), \
             po(stability, "terminate_tree", SimpleNamespace(returncode=0)) as killed:
            out = stability.loot_sort(self.ctx, exe=self.base / "LOOT.exe", runner=lambda *a, **k: proc, clock=lambda: next(ticks))
        ae(("FALLBACK", stability.LOOT_STALL_POLLS, "log_no_sort", 5), (out["status"], len(calls), out["stop_signal"]["source"], killed.call_args.args[0]))
        at("log_no_sort" in out["reason"] and "TimeoutExpired" not in out["reason"])

class ScrambledBugsJsoncTests(FakeMO2, unittest.TestCase):
    def test_comments_stripped_strings_kept_and_broken_json_invalid(self):
        sb = self.base / "ScrambledBugs.json"
        with po(stability, "tune", {"changes": [], "notes": []}), po(stability, "_find_config", sb):
            put(sb, '/* header */\n{\n  // patches\n  "url": "https://example.com", /* x */ "a": "q\\"//", "n": 1 // tail\n}\n\n')
            at(stability.optimize_game_audit(self.ctx)["scrambled_bugs"]["valid_json"])
            put(sb, '{"a": }')
            af(stability.optimize_game_audit(self.ctx)["scrambled_bugs"]["valid_json"])

class LootViewRequirementTests(FakeMO2, unittest.TestCase):
    def _skse_profile(self, modlist=""):
        prof = self.ctx.profile_dir
        md(prof)
        put(self.game / 'Data/Skyrim.esm', b"TES4")
        put(prof / "modlist.txt", modlist)
        put(prof / "plugins.txt", "*Skyrim.esm\n")
        return prof

    def test_view_links_game_root_files_and_winning_skse_dlls(self):
        prof = self._skse_profile("+High\n+Low\n")
        put(self.game / "skse64_loader.exe", b"loader")
        for mod, payload in (("Low", b"low"), ("High", b"high")):
            d = self.mp(mod) / 'SKSE/Plugins'
            md(d)
            put(d / "PapyrusUtil.dll", payload)
            put(d / "note.txt", b"x")
        put(self.mp('Low/A.esp'), b"TES4")
        put(prof / "plugins.txt", "*Skyrim.esm\n*A.esp\n")
        root = self.base / "view"
        stability._loot_build_view(self.ctx, root)
        dll = root / 'game/Data/SKSE/Plugins'
        at(
            ((b"loader", b"high")) == ((rbytes(root / 'game/skse64_loader.exe'), rbytes(dll / "PapyrusUtil.dll")))
            and not ((dll / "note.txt").exists() or list((root / 'game/Data').glob("*.bsa")))
        )

    def test_readonly_overridden_dll_and_cleanup_keep_sources_intact(self):
        self._skse_profile("+High\n+Low\n")
        low = self.mp('Low/SKSE/Plugins')
        high = self.mp('High/SKSE/Plugins')
        for d, payload in ((low, b"low"), (high, b"high")):
            md(d)
            put(d / "X.dll", payload)
        put(self.game / "skse64_loader.exe", b"loader")
        ro_files = (low / "X.dll", self.game / "skse64_loader.exe", self.game / 'Data/Skyrim.esm')
        for f in ro_files: os.chmod(f, stat.S_IREAD)
        root = self.base / "view"
        try:
            stability._loot_build_view(self.ctx, root)
            ae(b"high", (root / 'game/Data/SKSE/Plugins/X.dll').read_bytes())
            stability._loot_remove_view(root)
            af(root.exists())
            for real in ro_files[:2]: af(os.stat(real).st_mode & stat.S_IWRITE, real)
        finally:
            for real in ro_files: os.chmod(real, stat.S_IREAD | stat.S_IWRITE)

    def test_overwrite_symlinks_and_link_helpers(self):
        self._skse_profile("+Mod\n")
        mod = self.mp('Mod/SKSE/Plugins')
        over = self.mo2 / 'overwrite/SKSE/Plugins'
        md(mod)
        md(over)
        put(mod / "X.dll", b"mod")
        put(over / "X.dll", b"over")
        outside = self.base / "outside.dll"
        put(outside, b"sym")
        linked = False
        try:
            os.symlink(outside, mod / "Link.dll")
            linked = True
        except (OSError, NotImplementedError): pass
        root = self.base / "view"
        stability._loot_build_view(self.ctx, root)
        plugins = root / 'game/Data/SKSE/Plugins'
        at((b"over") == (rbytes(plugins / "X.dll")) and not (linked and (plugins / "Link.dll").exists()))
        ro = self.base / "ro.bin"
        rw = self.base / "rw.bin"
        put(ro, b"a")
        put(rw, b"b")
        os.chmod(ro, stat.S_IREAD)
        try:
            at(
                ((1, 0)) == ((stability._loot_link(ro, self.base / "ro.copy"), stability._loot_link(rw, self.base / "rw.link")))
                and (os.stat(self.base / "ro.copy").st_mode & stat.S_IWRITE and os.path.samefile(rw, self.base / "rw.link"))
            )
        finally: os.chmod(ro, stat.S_IREAD | stat.S_IWRITE)

class CapacityKeepsReceiptBoundOutputTests(FakeMO2, unittest.TestCase):
    def _output(self):
        root = self.mp('EasyNPC Output')
        root.mkdir()
        esp = root / "NPC Appearances Merged.esp"
        put(esp, plugin())
        digest = hashlib.sha256(rbytes(esp)).hexdigest()
        modops.write_json(root / ".modops-autogen.json", {"schema": "modops.easynpc-auto.v1", "files": {"NPC Appearances Merged.esp": digest}})
        return esp, digest

    def test_capacity_budget_compact_and_foreign_edit(self):
        import modops_compact as compact
        esp, digest = self._output()
        self.ctx.profile_dir.mkdir()
        put(self.pf("modlist.txt"), "+EasyNPC Output\n")
        put(self.pf("plugins.txt"), "*NPC Appearances Merged.esp\n")
        res = stability.capacity(self.ctx, fix=True, snapshot_fn=lambda files: self.base / "snapshot")
        ae(([], digest, []), (res["flagged"], hashlib.sha256(rbytes(esp)).hexdigest(), conflicts.generator_ownership_problems(self.mo2,
            ["EasyNPC Output"])))
        with po(stability, "eligibility", (True, [])), po(stability, "scan_formids", {}):
            bud = stability.measure_plugin_budget(self.ctx, [{"name": "EasyNPC Output", "enabled": True, "plugins": []}])
        ae((0, [], "GENERATED_OUTPUT"), (bud["safe_esl_candidates"], bud["safe_esl_plugins"], compact.external_blocker(self.ctx, esp, "EasyNPC Output")))
        put(esp, plugin() + b"x")
        problems = conflicts.generator_ownership_problems(self.mo2, ["EasyNPC Output"])
        at(len(problems) == 1 and "differs from its receipt hash" in problems[0])
