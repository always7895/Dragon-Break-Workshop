"""Small gaps of wave 21: each rule with a right and a wrong example. Offline; temp files only."""
import struct, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_loggates as lg, modops_ngio as ngio

WARN = "WARN : FNIS Parser > Scan FNIS Animations > SkyParkour in defaultmale > FAILED"
FIRST = "WARN : FNIS Parser > ProcessFNISAnimationsCreature > _1stperson/SkyParkour in firstperson > FAILED"
def put(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
def plugin(*ids):
    rec = lambda kind, body, fid=0: kind + struct.pack("<IIIII", len(body), 0, fid, 0, 44) + body
    body = b"".join(rec(b"SPEL", b"", i) for i in ids)
    return rec(b"TES4", b"HEDR" + struct.pack("<HfII", 12, 1.7, len(ids), 0x800)) + b"GRUP" + struct.pack("<I4sIII", 24 + len(body), b"SPEL", 0, 0, 0) + body

class Small(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_what_passed_with_this_list_covers_a_later_doubt_but_never_a_failure(self):
        import modops_combat_qa as cq, modops_uiqa as ui, modops_worldqa as wq
        needed = sorted(ui._required("all", True))
        def night(**status):
            rows = [{"name": n, "status": status.get(n, "PASS"), "reason": "today"} for n in needed] + [{"name": "x_closed", "status": "PASS"}]
            attack = {"name": "light_attack", "status": status.get("light_attack", "PASS"), "reason": "NO_HIT"}
            res = {"ui_qa": {"checks": rows, "phase": "all"}, "combat_qa": {"groups": [attack]}, "camera_qa": {"wall": {"status": status.get("wall", "PASS")}}}
            ui.finalize_ui_result(res["ui_qa"]), cq.add_up(res["combat_qa"])
            return res, wq.carry_proofs(self.root, status.get("key", "list"), res)
        menu = needed[0]
        self.assertEqual([], night(**{menu: "UNVERIFIED"})[1])  # never seen good: the doubt stays
        self.assertEqual([], night()[1])
        res, carried = night(**{menu: "UNVERIFIED", "light_attack": "UNVERIFIED", "wall": "UNVERIFIED"})
        self.assertEqual((sorted(["ui_qa." + menu, "combat_qa.light_attack", "camera_qa.wall"]), "PASS", "PASS", "today"), (sorted(carried), res["ui_qa"]["status"], res["combat_qa"]["status"], next(c for c in res["ui_qa"]["checks"] if c["name"] == menu)["doubt"]))
        self.assertEqual([], night(**{menu: "UNVERIFIED", "key": "another list"})[1])
        night()
        res, carried = night(**{menu: "FAIL", "light_attack": "FAIL"})
        self.assertEqual(([], "UNVERIFIED", "UNVERIFIED"), (carried, res["ui_qa"]["status"], res["combat_qa"]["status"]))
        self.assertEqual([], night(**{menu: "UNVERIFIED"})[1])  # a failure takes the proof away
        night()
        res = {"ui_qa": {"checks": [{"name": menu, "status": "UNVERIFIED"}], "phase": "all", "status": "DEFERRED"}, "combat_qa": {"groups": [{"name": "light_attack", "status": "UNVERIFIED", "reason": "DUMMY_HOLD"}]}}
        cq.add_up(res["combat_qa"])
        self.assertIn("LIGHT_ATTACK_DUMMY_HOLD", cq.world_gate(res))
        self.assertEqual((["combat_qa.light_attack"], "PASS", "DEFERRED"), (wq.carry_proofs(self.root, "list", res, "combat_qa."), res["combat_qa"]["status"], res["ui_qa"]["status"]))  # pictures still wait for their judge
        self.assertNotIn("COMBAT_QA", cq.world_gate(res))
        before = (self.root / wq.PROVEN).read_bytes()
        wq.carry_proofs(self.root, "list", {"combat_qa": res["combat_qa"]})
        self.assertEqual(before, (self.root / wq.PROVEN).read_bytes())  # a covered doubt is no new proof
    def test_a_picture_that_waited_in_the_queue_is_asked_for_again_after_the_others(self):
        import concurrent.futures as cf, modops_worldqa as wq
        clock, asked = [0.0], []
        class Job:
            def __init__(self, name, ready): self.name, self.ready, self.cancelled = name, ready, False
            def cancel(self): self.cancelled = True
            def result(self, timeout):
                asked.append(self.name)
                clock[0] += min(timeout, max(0.0, self.ready - clock[0]))
                if clock[0] < self.ready: raise cf.TimeoutError
                return {"status": "PASS"}
        jobs = {"book": Job("book", 70), "map": Job("map", 55), "never": Job("never", 1e9), "done": {"status": "PASS"}}
        out = wq.settle_vision_jobs(jobs, 1000, clock=lambda: clock[0], cap_s=50)
        self.assertEqual((list(jobs), ["PASS", "PASS", "UNVERIFIED", "PASS"]), (list(out), [v["status"] for v in out.values()]))
        self.assertEqual((["book", "map", "never", "book", "never"], "JUDGE_TimeoutError:never", [False, False, True]), (asked, out["never"]["reason"], [j.cancelled for j in list(jobs.values())[:3]]))
        clock[0] = 990.0
        self.assertEqual("JUDGE_NATIVE_SESSION_DEADLINE:x", wq.settle_vision_jobs({"x": Job("x", 2000)}, 1000, clock=lambda: clock[0], cap_s=50)["x"]["reason"])
    def test_the_taskbar_takes_the_focus_and_no_console_is_opened(self):
        from unittest import mock
        import modops_worldqa as wq
        for works in (True, False):
            front = [7]
            user = mock.Mock(SetForegroundWindow=lambda hwnd: front.__setitem__(0, 8) if works else None)
            st = mock.Mock(_window_pid=lambda hwnd: hwnd, _foreground_hwnd=lambda: front[0], _u32=lambda: user)
            with self.subTest(works=works), mock.patch.object(wq.subprocess, "Popen") as console:
                self.assertEqual((works, False), (wq.taskbar_front(st, 7, sleep=lambda s: None), console.called))
    def test_a_launcher_that_leaves_a_server_behind_does_not_hold_the_caller(self):
        import subprocess, time, modops_systemone as s1
        put(self.root / "server.py", "import pathlib, sys, time\nbox, end = pathlib.Path(sys.argv[1]), time.monotonic() + float(sys.argv[2])\nwhile time.monotonic() < end and not (box / 'stop').exists(): time.sleep(.05)\n(box / 'ended').touch()\n")
        put(self.root / "launch.py", "import pathlib, subprocess, sys\nsubprocess.Popen([sys.executable, str(pathlib.Path(__file__).with_name('server.py')), *sys.argv[1:]])\n")
        def ended_first(name, life, run):  # no clock: did the server end before the caller went on?
            (box := self.root / name).mkdir()
            run([sys.executable, str(self.root / "launch.py"), str(box), str(life)])
            first = (box / "ended").exists()
            (box / "stop").touch()
            while not (box / "ended").exists(): time.sleep(.05)
            return first
        self.assertFalse(ended_first("detached", 90, lambda argv: s1._start(argv, 60)))
        self.assertTrue(ended_first("piped", 1, lambda argv: subprocess.run(argv, capture_output=True)))  # the old way waits for the server
    def test_a_line_of_another_sentence_is_refused_and_a_right_one_kept(self):
        import hashlib, json, modops_translate as tr
        self.addCleanup(tr.know_official, {})
        inside, centre, zh = "Come inside. The other masters will meet us there.", "Stand in the center of the room and prepare yourself.", "站在屋子中間，準備好體驗灰鬍子之聲吧。"
        self.assertIsNone(tr.suspect_pair(inside, zh))
        tr.know_official({centre: zh, "Steel Sword": "鋼劍"})
        self.assertEqual("official translation of another sentence", tr.suspect_pair(inside, zh))
        for en in (centre, "Stand in the center, friend.", "Yes."): self.assertNotEqual("official translation of another sentence", tr.suspect_pair(en, zh))  # the same line, a changed one, one word that says nothing
        self.assertIsNone(tr.suspect_pair("Blade of Iron", "鋼劍"))  # short names repeat
        listed = json.loads((Path(tr.ROOT) / "config/cht-wrong-pairs.json").read_text(encoding="utf-8"))["pairs"]
        self.assertTrue(len(listed) > 500 and listed == sorted(set(listed)) and all(len(h) == 16 and int(h, 16) >= 0 for h in listed))
        from unittest import mock
        with mock.patch.object(tr, "_wrong_pairs", lambda: {hashlib.sha256("Good luck.\0是，桂羅。".encode()).hexdigest()[:16]}):
            self.assertEqual("translation belongs to another sentence", tr.suspect_pair("Good luck.", "是，桂羅。"))
            self.assertIsNone(tr.suspect_pair("Yes, Gulum.", "是，桂羅。"))
    def test_only_new_empty_terminal_windows_are_closed_after_a_game(self):
        from unittest import mock
        import modops_stability as st, modops_worldqa as wq
        term, closed = "CASCADIA_HOSTING_WINDOW_CLASS", []
        windows = {1: ("Notepad", "Terminal"), 2: (term, "Terminal"), 3: (term, "PowerShell")}
        text = lambda u, hwnd, api, size: windows[hwnd][api == "GetWindowTextW"]
        with mock.patch.object(st, "_enum_windows", lambda fn: next((None for h in list(windows) if fn(None, h) is False), None)), mock.patch.object(st, "_hwnd_text", text), mock.patch.object(st, "_u32"), mock.patch.object(wq, "wapi", lambda *a: lambda hwnd, *_: closed.append(hwnd)):
            known = wq.empty_terminals()
            windows.update({4: (term, "Terminal"), 5: (term, "ssh")})
            wq.close_empty_terminals(known)
        self.assertEqual(({2}, [4]), (known, closed))  # not the one from before, not one with a program in it
    def test_a_small_model_that_stands_in_only_doubts(self):
        from unittest import mock
        import modops_vision as vision
        def verdict(order, *answers):
            left, listing = dict(zip(order, answers)), {"jobs": {"vision": [{"backend": n, "model": "m"} for n in order]}, "backends": [{"name": n, "status": "AVAILABLE", "models": ["m"]} for n in order]}
            invoke = lambda backend, *_: {"ok": True, "answer": {"choice": left[backend], "confidence": .99, "reason": "x"}} if left[backend] else {"ok": False, "error": "usage limit"}
            vision.reset_tripped_backends()
            with mock.patch.object(vision, "_image", return_value=(Path("s.png"), b"png", "image/png")): out = vision.judge("s.png", "q", {"good": "right", "bad": "wrong"}, "good", listing=listing, invoke=invoke)
            return out["status"], out["reason"]
        self.assertEqual(("UNVERIFIED", "VISION_SMALL_MODEL_ALONE"), verdict(("claude-cli", "piccolo-vl"), None, "bad"))
        self.assertEqual("PASS", verdict(("claude-cli", "piccolo-vl"), None, "good")[0])
        self.assertEqual("FAIL", verdict(("piccolo-vl",), "bad")[0])  # the only judge of this PC
        self.assertEqual("FAIL", verdict(("claude-cli", "piccolo-vl"), "bad", "good")[0])
    def test_no_game_starts_while_the_only_judge_has_no_quota(self):
        from types import SimpleNamespace
        from unittest import mock
        import modops, modops_models as models, modops_ready as ready
        go = SimpleNamespace(ctx=SimpleNamespace(profile_dir=self.root, mo2=self.root))
        for lack, stops in (([("Claude", "QUOTA_EXHAUSTED")], True), ([("Claude", "SIGNED_OUT")], False), ([], False)):
            with mock.patch.object(models, "detect"), mock.patch.object(models, "lacking", return_value=lack), mock.patch.multiple(modops, check_cht_fill_receipt=mock.DEFAULT, cht_fill_enabled=mock.DEFAULT, game_launch_claim=mock.DEFAULT) as m:
                try: modops.go_gpu_wait(go)
                except modops.ModopsError as exc: self.assertTrue(stops and ready.PASSING.search(str(exc)))  # no try is used up: it goes on by itself
                else: self.assertFalse(stops)
                self.assertEqual(not stops, m["game_launch_claim"].called)
    def test_a_lost_byte_beside_an_apostrophe_is_dropped_and_the_repaired_words_are_translated(self):
        import modops_model_translate as mt, modops_translate as tr
        from types import SimpleNamespace
        broken, words, cht = "You\ufffd'd think Whiterun is safe, friend.", "You'd think Whiterun is safe, friend.", "你會以為白漫城很安全，朋友。"
        for text, fixed in ((broken, words), ("a\ufffdb", "a\ufffdb"), ("\ufffd'quoted'", "\ufffd'quoted'"), (words, words)): self.assertEqual(fixed, tr.repair_mojibake_text(text))
        self.assertEqual((cht, None), (tr._translation_for(broken, {words: cht}, "plugin"), tr._translation_for("Lost\ufffdword", {words: cht}, "plugin")))
        gap = lambda text: {"class": "EN", "text": text, "mod": "M", "surface": "mcm_config", "plugin": "a.json", "record": "-", "subrecord": "json", "n": -1, "formid": "x", "corrupted_source": "\ufffd" in text}
        asked = lambda *texts: [r["en"] for r in mt._mod_todo(SimpleNamespace(gaps=[gap(t) for t in texts], parsed=[], winners={}), known={}, index=None)]
        self.assertEqual(([words], [words]), (asked(broken), asked(broken, words)))  # asked once, in words a model can read
    def test_fnis_scan_of_a_patched_folder(self):
        mod, character = self.root / "Parkour", Path("meshes/actors/character")
        for part in ("animations", "_1stperson/animations"): put(mod / character / part / "SkyParkour" / "a.hkx")
        put(mod / "Nemesis_Engine/mod/sppftp/info.ini")
        gate = lambda codes=("sppftp",), roots=(mod,): lg.gate_pandora(f"{WARN}\n{FIRST}\n", {}, codes, None, roots)
        self.assertEqual(("PASS", 0), (gate()["status"], gate()["unlisted_count"]))
        self.assertEqual(2, gate(codes=())["unlisted_count"], "the patch is not active")
        self.assertEqual(2, gate(roots=())["unlisted_count"], "nobody holds the folder")
        put((other := self.root / "Other") / character / "animations/SkyParkour/b.hkx")
        self.assertEqual([WARN], gate(roots=(mod, other))["unlisted"], "a second mod without a patch")
        put(mod / character / "animations/SkyParkour/FNIS_SkyParkour_List.txt")
        self.assertEqual([WARN], gate()["unlisted"], "a list that failed to parse is a real fault")

    def test_cosave_list_exists_only_after_a_load(self):
        start = "SKSE64 runtime: initialize (version = 2.3.1)\n"
        row = lg.gate_skse_cosave(start + "init complete\ncreating co-save\nSaving plugin list:\n")
        self.assertEqual(("N/A", False), (row["status"], row["blocking"]))
        self.assertEqual([], lg.summary_lines({"e4": {"skse_cosave": row}}))
        for text, why in ((start, "SKSE never finished its start"), (start + "init complete\nloading co-save\n", "a load without a readable list")):
            self.assertEqual("UNVERIFIED", lg.gate_skse_cosave(text)["status"], why)
        self.assertEqual("PASS", lg.gate_skse_cosave(start + "loading co-save\nLoading plugin list:\n\t(0 -> 0)\tSkyrim.esm\n")["status"])

    def test_dead_rule_file(self):
        ids = {"magic.esp": {0x801, 0xA19B9}}.get
        dead = "; note\nSpell = 0x901E5~Magic.esp|Key|NONE|12\n\nSpell = 0xC7547~Magic.esp|Key\n"
        self.assertTrue(lg.dead_rule_file(dead, ids))
        for text, why in (("; only a note\n", "no rule"), (dead + "Spell = 0xA19B9~Magic.esp|Key\n", "one live rule"), (dead + "Final Spell = 0x801~Magic.esp\n", "a key of two words"),
                          (dead + "Keyword = SomeEditorID|Key\n", "an editor id"), (dead + "Spell = 0x5~Gone.esp\n", "a plugin that is not active"), (dead + "Spell = 0xFE012801~Magic.esp\n", "a light plugin's id")):
            self.assertFalse(lg.dead_rule_file(text, ids), why)

    def test_dead_rule_files_hide_and_come_back(self):
        profile, mod = self.root / "profile", self.root / "mods" / "Enemies"
        put(profile / "modlist.txt", "+Enemies\n+Magic\n-Off\n"); put(profile / "plugins.txt", "*Magic.esp\n")
        put(self.root / "mods/Magic/Magic.esp", plugin(0x801))
        put(mod / "Dead_DISTR.ini", "Spell = 0x900~Magic.esp|Key\n"); put(mod / "Live_DISTR.ini", "Spell = 0x801~Magic.esp|Key\n")
        put(self.root / "mods/Off/Off_DISTR.ini", "Spell = 0x900~Magic.esp|Key\n")
        ini = mod / "Dead_DISTR.ini"
        self.assertEqual(([ini], []), lg.dead_rule_files(self.root, profile))
        ini.rename(mod / "Dead_DISTR.ini.mohidden")
        self.assertEqual(([], []), lg.dead_rule_files(self.root, profile, [ini]), "still dead")
        put(self.root / "mods/Magic/Magic.esp", plugin(0x801, 0x900))
        self.assertEqual(([], [ini]), lg.dead_rule_files(self.root, profile, [str(ini)]), "the form exists again")

    def test_grass_settings_survive_the_first_start(self):
        policy, height = {("grassconfig", "use-grass-cache")}, ("raycastconfig", "ray-cast-height")
        before = {("debug", "asked-enable-raycast-warning"): "true", ("grassconfig", "use-grass-cache"): "true", height: "150"}
        after = {**ngio.DEFAULTS, ("grassconfig", "use-grass-cache"): "true", ("debug", "debug-log-enable"): "TRUE"}
        self.assertEqual(ngio.settings(before, policy), ngio.settings(after, policy))
        self.assertNotEqual(ngio.settings(before, policy), ngio.settings({**after, height: "200"}, policy))
        self.assertNotEqual(ngio.settings(before, policy), ngio.settings({**after, ("grassconfig", "new-key"): "1"}, policy))

    def test_crafting_failure_passes_after_clean_retry_but_still_fails_alone(self):
        import modops_uiqa as ui
        base = [{"name": n, "status": "PASS"} for n in sorted(ui._required("all", True))] + [{"name": "x_closed", "status": "PASS"}]
        alone = ui.finalize_ui_result({"phase": "all", "checks": [*base, {"name": "crafting", "status": "FAIL"}]})
        retried = ui.finalize_ui_result({"phase": "all", "checks": [*base, {"name": "crafting", "status": "FAIL"}, {"name": "crafting", "status": "PASS"}]})
        self.assertEqual(("UNVERIFIED", ["crafting"], "PASS"), (alone["status"], alone.get("missing"), retried["status"]))

    def test_foreground_skyrim_accepts_late_switch_and_null_transition_but_refuses_foreign(self):
        from unittest import mock
        import modops_stability as st
        def run_case(fg_seq, *, alt_wins=True):
            it, fg = iter(fg_seq), [fg_seq[0]]
            def next_fg():
                fg[0] = next(it, fg[0])
                return fg[0]
            u32 = mock.Mock(SwitchToThisWindow=mock.Mock())
            u32.SetForegroundWindow.side_effect = lambda h: fg.__setitem__(0, h) if alt_wins and u32.keybd_event.called else None
            with (mock.patch.object(st, "_skyrim_hwnd", return_value=100),
                  mock.patch.object(st, "_window_pid", side_effect=lambda h: 42 if h == 100 else 55),
                  mock.patch.object(st, "_foreground_hwnd", side_effect=next_fg),
                  mock.patch.object(st, "_last_input_tick", return_value=10),
                  mock.patch.object(st, "require_desktop_lease", return_value={}),
                  mock.patch.object(st, "wapi")):
                return st._foreground_skyrim(42, user32=u32, allow_alt=True), u32.keybd_event.call_count
        self.assertEqual(((True, None), 0), run_case([200, 200, 200, 200, 100]))
        self.assertEqual(((True, None), 2), run_case([200, 200, 200, None, None, None]))
        self.assertEqual(((False, "foreground/input changed; refusing Alt fallback"), 0), run_case([200, 200, 200, 300, 300, 300]))

    def test_merge_ui_results_replaces_retried_check_row(self):
        import modops_uiqa as uiqa
        a = {"status": "UNVERIFIED", "phase": "menus", "checks": [{"name": "crafting", "status": "FAIL"}, {"name": "inventory", "status": "PASS"}]}
        b = {"status": "PASS", "phase": "mcm", "checks": [{"name": "crafting", "status": "PASS"}, {"name": "mcm_page", "status": "PASS"}]}
        merged = uiqa.merge_ui_results(a, b)
        self.assertEqual([("inventory", "PASS"), ("crafting", "PASS"), ("mcm_page", "PASS")], [(c["name"], c["status"]) for c in merged["checks"]])

    def test_w22_trp_fg_pbr_xpmf_quarantine_and_tour_unwrap(self):
        from types import SimpleNamespace
        import modops_autodebug as ad, modops_autogen as ag, modops_loggates as lg, modops_sort as ms, modops_tour as tour
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ctx = SimpleNamespace(ini=root / "ini", mo2=root / "mo2", profile_dir=root / "mo2/profiles/P", game=root / "game", catalogue=root / "c.json")
            put(ctx.ini / "SKSE/TheosRenderPipeline.log", "TheosRenderPipeline v0-8-1-0\nruntime DLSS-G state status=0 actuallyPresented=1 maxGenerated=5\n")
            self.assertFalse(lg.frame_generation_enabled(ctx, 0))
            put(ctx.ini / "SKSE/TheosRenderPipeline.log", "TheosRenderPipeline v0-8-1-0\nruntime DLSS-G state status=0 actuallyPresented=2 maxGenerated=5\n")
            self.assertTrue(lg.frame_generation_enabled(ctx, 0))
            self.assertEqual(1, ms.quality_vfs_rank("Static Mesh Improvement Mod - SMIM PBR 2.1", {}))
            self.assertLess(ms.quality_vfs_rank("Tomato's Solitude PBR", {}), ms.quality_vfs_rank("Static Mesh Improvement Mod - SMIM PBR 2.1", {}))
            put(ctx.mo2 / "mods/XPMF/SKSE/Plugins/XPMF/snow.json", "{}")
            put(ctx.mo2 / "mods/BDS/SKSE/Plugins/XPMF/snow.json", "{}")
            put(ctx.mo2 / "mods/BDS/BDS.esp", b"TES4" + b"\x00" * 20)
            self.assertEqual(["XPMF"], ms.patch_edges(ctx.mo2, ["XPMF", "BDS"]).get("BDS"))
            put(ctx.mo2 / "mods/NoReceipt/SKSE/Plugins/Foo.dll", b"v1")
            d1 = ag.quarantine_digest(ctx.mo2 / "mods/NoReceipt")
            put(ctx.mo2 / "mods/NoReceipt/SKSE/Plugins/Foo.dll", b"v2")
            self.assertTrue(d1 and d1 != ag.quarantine_digest(ctx.mo2 / "mods/NoReceipt"))
            inst = SimpleNamespace(index={("skyrim.esm", 0x1A27F): [("Skyrim.esm", None, 0, 10), ("Lux.esp", None, 10, 20), ("ModOps - CHT Fill - Lux.esp", None, 20, 30)]},
                owner=lambda p: {"Lux.esp": "Lux", "ModOps - CHT Fill - Lux.esp": "ModOps - CHT Fill"}.get(p), files=lambda *_: [], mods=lambda *_: [])
            self.assertEqual(["Lux"], tour.attribute({"facts": {"cell_winner": "ModOps - CHT Fill - Lux.esp"}, "suspects": []}, "bad_light", inst, {"cell": "Skyrim.esm:0001A27F"}))
            self.assertEqual([], tour.attribute({"facts": {"cell_winner": "ModOps - CHT Fill - Lux.esp"}, "suspects": []}, "bad_light", inst, {"cell": None}))
            empty = put(root / "empty.dmp", b"") or (root / "empty.dmp")
            with self.assertRaises(ad.DumpError): ad.read_minidump(empty)
            hi = ["Tomato's PBR Forts and Dungeons", "Static Mesh Improvement Mod - SMIM PBR 2.1", "Vanilla PBR AIO 1.33.1"]
            for m in hi: (ctx.mo2 / "mods" / m).mkdir(parents=True, exist_ok=True)
            places = {"Tomato's PBR Forts and Dungeons": (9, ""), "Static Mesh Improvement Mod - SMIM PBR 2.1": (3, ""), "Vanilla PBR AIO 1.33.1": (3, "")}
            grouped = [m for _, ms_ in ms.group_mods(ctx.mo2 / "mods", hi, set(), places) for m in ms_]
            self.assertLess(grouped.index("Vanilla PBR AIO 1.33.1"), grouped.index("Tomato's PBR Forts and Dungeons"))

if __name__ == "__main__": unittest.main()
