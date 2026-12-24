"""W21-FLOW: the mistakes of the pipeline as pairs (the right case passes, the wrong one is caught) and what must hold whatever the hidden variables are:
clock and file times, letter case, order of mods and plugins, a cut at any step, free memory, a held lock, a late archive, a second run."""
import contextlib, errno, io, json, os, random, re, shutil, unittest
from pathlib import Path
from unittest import mock
from _helpers import group, plugin_bytes, record, sub, z
from fixture import FakeMO2, modops, put
import modops_autodebug as autodebug, modops_fastpath as fastpath, modops_hostlock as hostlock, modops_newgame, modops_ready, modops_rules as rules, modops_stability as stability
import test_smoke_tune as smoke, test_w20_go as w20
FOREIGN = ("Größe".encode("cp1252") + b" ", "設定".encode("cp950"), b"\x81\xff")
mixed = lambda rng, s: "".join(rng.choice((c.upper(), c.lower())) for c in s)
harness = lambda cls: type(cls.__name__ + "Harness", (cls,), {n: None for n in dir(cls) if n.startswith("test_")})  # its tools without its tests
def spelled(rng, path):
    """The same file with other capitals in its name."""
    path.rename(tmp := path.with_name("tmp.x")), tmp.rename(new := path.with_name(mixed(rng, path.name)))
    return new
class Flow(harness(w20.GoFlow)):
    def fresh(self):
        self.receipts.clear()
        for n in (fastpath.RECEIPT, modops.FIRST_START): (self.ctx.profile_dir / n).unlink(missing_ok=True)
    def test_crashes_in_any_order_end_and_no_tool_runs_twice(self):
        limit = modops.CRASH_RELAUNCHES + 1
        for seed in (1, 2):
            with self.subTest(seed=seed):
                rng, ran = random.Random(seed), []
                self.fresh()
                self.start_crash, self.crash = [rng.choice(([], ["Armour"])) for _ in range(rng.randint(0, 3))], [rng.choice((["World"], ["Armour"], "unknown")) for _ in range(rng.randint(0, 3))]
                for _ in range(9):
                    code, events, out = self.go()
                    ran += [e for e in events if e in w20.TOOLS]
                    self.assertLessEqual(max(events.count(e) for e in ("PROFILE", "GAME", "FIRST")), limit, out[-1500:])
                    if code == 0: break
                self.assertEqual((0, sorted(w20.TOOLS)), (code, sorted(ran)), out[-1500:])
                self.assertEqual((0, []), self.go()[:2])
    def test_a_list_that_never_starts_is_given_up_before_the_long_steps(self):
        self.start_crash = [["Armour"]] * 99
        self.assertLessEqual(modops.CRASH_RELAUNCHES, 5)
        code, events, _ = self.go(mock.patch.object(modops, "CRASH_RELAUNCHES", 2))
        self.assertIsInstance(code, modops.ModopsError)
        self.assertEqual((3, set()), (events.count("FIRST"), {"grass", "dyndolod", "GAME"} & set(events)))
        self.assertFalse((self.ctx.profile_dir / modops.FIRST_START).exists())  # the list has not met the game: the next go looks again
    def test_only_what_a_tool_reads_starts_it(self):
        self.go()
        dds, esp, rng = self.mo2 / "mods/Textures/textures/armor/steel.dds", self.mo2 / "mods/World/World.esp", random.Random(1)
        older = lambda p: os.utime(p, ns=(1, p.stat().st_mtime_ns - 7_200_000_000_000))
        for change in (lambda: older(esp), lambda: spelled(rng, dds), lambda: put(esp.with_name("meta.ini"), b"[General]"), lambda: put(self.mo2 / "mods/World/skse/plugins/x.log", b"line")): change()
        code, events, out = self.go()
        self.assertEqual((0, []), (code, events), out[-1500:])
        older(dds := next(dds.parent.iterdir()))  # a texture is known by size and time (nobody reads 300 GB each time): the game looks once more, no tool starts
        self.assertEqual((0, set(), 1), (lambda c, e, _: (c, self.ran(e), e.count("GAME")))(*self.go()))
        old = dds.stat()
        put(dds, bytes(old.st_size)), os.utime(dds, ns=(1, old.st_mtime_ns + 100))  # other bytes of the same size in the same second
        self.assertEqual({"pgpatcher"}, self.ran(self.go()[1]))
    def test_an_archive_that_arrives_in_the_middle_starts_nothing_again(self):
        def generate(ctx, entries): return put(self.mo2 / "downloads/Middle-98-1-0.7z", b"7z") or self.generate(ctx, entries)
        self.assertEqual(0, self.go(mock.patch.object(modops, "generate", generate))[0])
        self.assertEqual((0, []), self.go()[:2])
        self.assertTrue((self.mo2 / "downloads/Middle-98-1-0.7z").is_file())
    def test_an_extra_start_leaves_evidence_and_budget_of_the_test_alone(self):
        world = self.ctx.profile_dir / "modops-world.json"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        for seed in range(24):
            rng, budget = random.Random(seed), object()
            proof, self.ctx._go_launch_budget = rng.choice((None, b"", rng.randbytes(40))), budget
            world.unlink(missing_ok=True) if proof is None else put(world, proof)
            stop = rng.choice((None, modops.ModopsError, KeyboardInterrupt, OSError))
            with contextlib.suppress(modops.ModopsError, KeyboardInterrupt, OSError), modops.beside_the_test(self.ctx):
                self.assertIsNone(self.ctx._go_launch_budget)  # the extra start must not count
                rng.choice((lambda: put(world, b"menu"), lambda: world.unlink(missing_ok=True), lambda: None))()
                if stop: raise stop("cut")
            self.assertEqual((proof, budget), (world.read_bytes() if world.is_file() else None, self.ctx._go_launch_budget), seed)
    def test_a_go_killed_during_an_extra_start_finds_the_evidence_of_the_test_again(self):
        world, seen = self.ctx.profile_dir / "modops-world.json", lambda: world.read_bytes() if world.is_file() else None
        self.go()
        for proof in (None, b"", b"the last test"):
            world.unlink(missing_ok=True) if proof is None else put(world, proof)
            self.ctx._go_launch_budget = None
            with mock.patch.object(modops, "evidence_back"), modops.beside_the_test(self.ctx): put(world, b"menu")  # gone in the middle: nothing puts it back
            self.assertEqual((b"menu", 0, proof), (seen(), self.go()[0], seen()))
            modops.evidence_back(self.ctx)
            self.assertEqual(proof, seen())
    def test_a_freeze_switches_off_the_mod_it_names_for_good_and_without_a_name_nobody(self):
        self.go()
        enabled = lambda: {l[1:] for l in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines() if l[:1] == "+"}
        for world, off in (({"status": "UNVERIFIED", "reason": "GAME_FROZEN"}, None), ({"status": "CRASH", "reason": "GAME_FROZEN", "probable_mod": "Armour"}, ["Armour"])):
            self.assertIn("Armour", enabled())
            with mock.patch.multiple(modops, verify_crash_diagnosis=mock.DEFAULT, first_unnamed_crash=lambda *a: False, rollback_fresh_autogen=lambda *a: []), contextlib.redirect_stdout(io.StringIO()): modops.name_crash(self.ctx, report := {}, world, 0)
            self.assertEqual((off, off is None), (report.get("switched_off"), "Armour" in enabled()))
        self.assertEqual((0, False, True), (self.go()[0], "Armour" in enabled(), "World" in enabled()))  # the next go leaves it off
    def test_a_disk_that_fills_up_on_the_way_stops_there_and_costs_no_tool_twice(self):
        ran, names = [], modops_ready.TEXT["go"]
        for part in ("GO_INSTALL", "GO_BUILD", "GO_GAME"):
            for stop, _ in getattr(modops, part)[1::3]:
                with self.subTest(stop=stop):
                    full = mock.Mock(side_effect=OSError(errno.ENOSPC, "No space left on device"))
                    code, events, out = self.go(mock.patch.object(modops, part, tuple((n, full if n == stop else fn) for n, fn in getattr(modops, part))))
                    self.assertTrue(code != 0 and f"停在「{names[stop]}」" in out, (code, out[-900:]))
                    ran += [e for e in events if e in w20.TOOLS]
        code, events, out = self.go()
        self.assertEqual((0, sorted(w20.TOOLS)), (code, sorted(ran + [e for e in events if e in w20.TOOLS])), out[-900:])
class Inputs(FakeMO2, unittest.TestCase):
    def test_the_plugin_order_counts_exactly_where_two_plugins_change_one_record(self):
        kind, mods, seen = "NPC_", self.mo2 / "mods", set()
        self.assertIn(kind, rules._TYPES)
        for seed in range(24):
            rng, names = random.Random(seed), [f"P{seed}{c}.esp" for c in "abcd"]
            touch = {n: rng.sample(range(0x800, 0x806), rng.randint(0, 2)) for n in names}
            for n in names: put(mods / "All" / mixed(rng, n), plugin_bytes([group(kind, b"".join(record(kind, f, [sub("EDID", z(n))]) for f in [*touch[n], 0x01000900]))], masters=[mixed(rng, "Base.esm")]))  # 0x01000900 is its own: no conflict
            def look(order):
                self.profile_files(modlist="+All\n", plugins="".join(f"*{mixed(rng, n)}\n" for n in order))
                return rules.digest(rules.inputs(self.ctx, {"types": [kind]})), {f: [n for n in order if f in touch[n]] for f in range(0x800, 0x806) if sum(f in touch[n] for n in names) > 1}
            (one, fight), (two, fight2) = look(names), look(rng.sample(names, 4))
            self.assertEqual(fight == fight2, one == two, (seed, touch))
            seen.add(fight == fight2)
        self.assertEqual({True, False}, seen)  # both halves were met
    def test_a_tool_sees_the_winning_bytes_and_nothing_else(self):
        seen = set()
        for seed in range(24):
            rng, names = random.Random(seed), ["A", "B", "C"]
            files = {n: {r: rng.choice((b"one", b"two")) for r in rng.sample(("skse/a.ini", "skse/b/c.json", "skse/d.txt"), rng.randint(0, 3))} for n in names}
            def look(order):
                shutil.rmtree(self.mo2 / "mods")
                for n in names:
                    for rel, data in {**files[n], "meta.ini": rng.randbytes(3), "readme.txt": rng.randbytes(3)}.items():
                        put(p := self.mo2 / "mods" / n / mixed(rng, rel), data)
                        os.utime(p, ns=(1, rng.randrange(10**18, 2 * 10**18)))  # an archive keeps any time, the future included
                self.profile_files(modlist="".join(f"+{n}\n" for n in order), plugins="")
                return rules.digest(rules.inputs(self.ctx, {"files": "skse/"})), {r: d for n in reversed(order) for r, d in files[n].items()}
            (one, wins), (two, wins2) = look(names), look(rng.sample(names, rng.randint(2, 3)))
            self.assertEqual(wins == wins2, one == two, (seed, files))
            seen.add(wins == wins2)
        self.assertEqual({True, False}, seen)
    def test_a_young_file_is_read_again_even_when_size_and_time_are_the_same(self):
        self.profile_files(modlist="+A\n", plugins="")
        path, seen, now = self.mo2 / "mods/A/skse/a.ini", [], __import__("time").time_ns()
        for data in (b"one", b"two", b"one"):
            put(path, data), os.utime(path, ns=(now, now))
            seen.append(rules.digest(rules.inputs(self.ctx, {"files": "skse/"})))
        self.assertTrue(seen[0] == seen[2] != seen[1])
    def test_the_error_rule_of_each_tool_knows_a_note_from_a_failure(self):
        def rule(tool, node=None):
            node = json.loads((modops.ROOT / "config/tools" / f"{tool}.json").read_text(encoding="utf-8")) if node is None else node
            return next(filter(None, [node.get("failure_regex"), *(rule(tool, v) for v in node.values() if isinstance(v, dict))]), None)
        pairs = {"xlodgen": ("[00:10] Background Loader: [REFR:1] \\ NAME - Name -> [1] <Error: Could not be resolved>", ("[00:10] <Error: Could not be resolved>", "LODGen process error, exit code 2", "Error creating textures for Tamriel")),
                 "texgen": ("[00:01] Error: File not found textures\\x.dds", ("[00:01] Error: Access violation", "Fatal: x")), "dyndolod": ("Error: File not found meshes\\x.nif", ("Error: Unresolved Form ID", "A fatal error")),
                 "easynpc": ("2026 [ERR] Analysis failed for x.esp", ("2026 [ERR] Build stopped", "2026 [FTL] x"))}
        for (tool, (note, faults)), end in ((p, e) for p in pairs.items() for e in ("\n", "\r\n")):
            log = lambda line: end.join(("Started", line, "Done", ""))  # noqa: B023
            self.assertIsNone(re.search(rule(tool), log(note), re.M), tool)
            for fault in faults: self.assertRegex(log(fault), re.compile(rule(tool), re.M), tool)
class Settings(harness(smoke.TuneSmoke)):
    TRP, NET = ("framegeneration", "vsync"), ("bethesda.net", "benableplatform")
    def values(self, path): return stability._tune_values(stability._tune_text(path)[0])
    def tune(self, hardware, **kw): return stability.tune(self.ctx, hardware=hardware, snapshot_fn=lambda changed: self.base / "snap", **kw)
    def test_a_second_tune_changes_nothing_and_foreign_keys_stay(self):
        plugins, p = self.add_mod("TRP", {"TheosRenderPipeline.dll": b"x"}), self.ctx.profile_dir
        inis = [plugins / "TheosRenderPipeline.ini", plugins / "TheosRenderPipeline.User.ini"]
        files = {inis[0]: ("FrameGeneration", "VSync"), inis[1]: ("FrameGeneration", "VSync"), p / "Skyrim.ini": ("Bethesda.net", "bEnablePlatform"), p / "SkyrimCustom.ini": ("Bethesda.net", "bEnablePlatform"), p / "SkyrimPrefs.ini": ("Display", "iVSyncPresentInterval"), self.base_display: ("Render", "FramerateLimit")}
        for seed in range(8):
            rng, foreign = random.Random(seed), {}
            for path, (section, key) in files.items():
                end, blocks = rng.choice(("\r\n", "\n")), []
                foreign[path] = {(rng.choice((section, "Zebra")).casefold(), f"foreign{i}"): str(rng.random()) for i in range(rng.randint(0, 4))}
                for (sec, k), v in foreign[path].items(): blocks.append(f"[{mixed(rng, sec)}]{end}{mixed(rng, k)}={v}{rng.choice(('', ' ; mine'))}{end}")
                blocks += [f"[{mixed(rng, section)}]{end}; note{end}{mixed(rng, key)} = {rng.randint(0, 9)}{end}" for _ in range(rng.randint(0, 2))]  # missing, once, or twice
                put(path, rng.choice((b"", b"\xef\xbb\xbf")) + "".join(rng.sample(blocks, len(blocks))).encode())
            hw = dict(self.hardware, refresh_hz=rng.choice((60, 144, 240)), vrr=rng.choice((True, False, None)), gpu=(gpu := rng.choice((self.hardware["gpu"], "AMD Radeon RX 7900 XTX"))), **rng.choice(({}, {"width": None, "height": None})))
            self.tune(hw)
            tree = lambda: {f: f.read_bytes() for f in [*files, self.cs, self.engine, self.custom]}
            after = tree()
            self.assertEqual(([], after), (self.tune(hw)["changes"], tree()), seed)
            for path, rows in foreign.items():
                now = self.values(path)
                self.assertEqual({k: [v] for k, v in rows.items()}, {k: now.get(k) for k in rows}, (seed, path.name))
            net = [v for f in ("Skyrim.ini", "SkyrimCustom.ini") for v in self.values(p / f).get(self.NET, ())]
            self.assertEqual("0", net[-1], seed)  # the last file wins in the game
            if "NVIDIA" in gpu: self.assertEqual([["1"], ["1"]], [self.values(i).get(self.TRP) for i in inis], seed)
        self.tune(self.hardware)
        for path, (section, key), bad in ((inis[0], ("FrameGeneration", "VSync"), 2), (inis[1], ("FrameGeneration", "VSync"), 0)):  # the wrong half: a value put back by hand is seen and named
            stability.write_ini_values(path, section, {key: bad})
            self.assertEqual([(str(path), key, [str(bad)], "1")], [(c["file"], c["key"], c["old"], c["new"]) for c in self.tune(self.hardware, dry_run=True)["changes"]])
            self.tune(self.hardware)
    def test_an_ini_in_the_letters_of_another_country_does_not_stop_tune(self):
        for word in FOREIGN:
            put(self.base_display, b"; " + word + b"\r\n[Render]\r\nFramerateLimit=60\r\n")
            self.tune(self.hardware)
            self.assertTrue(self.base_display.read_bytes().startswith(b"; " + word + b"\r\n[Render]"), word)
    def test_xedit_is_answered_once_and_keeps_its_other_settings(self):
        import datetime as dt
        for seed in range(12):
            rng, day = random.Random(seed), dt.date(2026, 1, 1) + dt.timedelta(seed * 40)
            put(path := self.base / f"x{seed}/Plugins.sseviewsettings", rng.choice((b"", b"[Init]\r\nFirst64Start=1\r\nTheme=Dark\r\n", b"\xef\xbb\xbf[options]\nshowtip=1\nFont=Arial\n[Init]\nFirstStart=0\n")))
            kept = {k: v for k, v in self.values(path).items() if k[1] in ("theme", "font")}
            once, twice = (stability.prepare_xedit(path, day).read_bytes() for _ in range(2))
            now = self.values(path)
            self.assertEqual((once, kept), (twice, {k: now[k] for k in kept}))
            self.assertEqual([["1"], ["0"], ["0"], [str((day - dt.date(1899, 12, 30)).days)]], [now[k] for k in (("init", "firststart"), ("init", "first64start"), ("options", "showtip"), ("developermessage", "lastshownon"))])
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": ""}), mock.patch.object(stability, "write_ini_values") as write: stability.prepare_xedit()
        write.assert_not_called()  # an account without the folder: nothing lands in the working directory
class Keeps(FakeMO2, unittest.TestCase):
    OURS = ("ModOps - CHT Sources", "ModOps - CHT Fill", "ModOps - CHT Fonts", "ModOps - Face Forward", "ModOps - Conflict Patch", "ModOps - Classic MCM Globals", "ModOps - CHT Lstring Repair", "ModOps - Cleaned Vanilla Masters", "ModOps - First Run")
    def test_prune_takes_only_our_own_folders_that_no_list_names(self):
        for seed in range(12):
            rng = random.Random(seed)
            shutil.rmtree(self.mo2 / "mods")
            rows = [self.entry(n) for n in ("Alpha", "Beta", "Gamma")]
            self.catalog(rows)
            keep, gone, foreign = [mixed(rng, n) for n in ("Alpha", "Beta", "Gamma", *self.OURS)], [f"Old {seed}", "ModOps - Gone"], ["Made by hand"]
            for n in (*keep, *gone, *foreign): put(self.mo2 / "mods" / n / ("a.txt" if n in foreign else ".modops-install.json"), b"{}")
            self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
            victims = modops._owned_prune_plan(self.ctx, rng.sample(rows, 3), False)[1]["mods"]
            self.assertEqual(sorted(gone), sorted(v.name for v in victims), seed)
    def test_prune_keeps_the_new_game_defaults_in_use(self):
        put(self.mo2 / "mods" / modops_newgame.DEFAULTS_MOD / modops_newgame.RECEIPT, b"{}")
        self.catalog(rows := [self.entry("Alpha")])
        self.profile_files(modlist=f"+{modops_newgame.DEFAULTS_MOD}\n+Alpha\n", plugins="")
        self.assertEqual([], modops._owned_prune_plan(self.ctx, rows, False)[1]["mods"])
    def test_what_goes_with_a_crashing_mod_is_all_that_needs_it(self):
        for seed in range(60):
            rng, names = random.Random(seed), [f"M{i}" for i in range(9)]
            needs = {n: {b for b in names[:i] if rng.random() < .15} for i, n in enumerate(names)}
            rows = [{"name": n, "enabled": rng.random() < .9, rng.choice(("requires", "patch_for")): [mixed(rng, b) for b in needs[n]]} for n in names]
            on, with_it = {r["name"] for r in rows if r["enabled"]}, {"M0"}
            for n in names[1:]: with_it |= {n} if n in on and needs[n] & with_it else set()
            got = autodebug.add_ons("m0", rng.sample(rows, 9))
            self.assertEqual(None if len(with_it) > 6 else with_it - {"M0"}, None if got is None else {e["name"] for e in got}, seed)
        self.assertIsNone(autodebug.add_ons("M0", [{"name": "F", "requires": ["M0"], "framework": True}]))
    def test_a_note_is_said_once_for_each_mod_and_run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for name in ("Mod", "MOD", "Other", "mod"): modops._notify_once(self.ctx, "_flow_note", name, f"note {name}")
        self.assertEqual(["note Mod", "note Other"], out.getvalue().split("\n")[:-1])
class Machine(FakeMO2, unittest.TestCase):
    def test_a_live_lock_is_never_taken_whatever_the_clock_says_and_a_dead_one_is(self):
        path = self.base / "lock/host.lock"
        with mock.patch.dict(os.environ, {hostlock.LOCK_ENV: str(path)}), contextlib.redirect_stderr(io.StringIO()):
            os.environ.pop(hostlock.TOKEN_ENV, None)
            for shift in (-10**9, -4000, 0, 4000, 10**7):
                live = {**hostlock.owner_record(), "purpose": "other", "token": "t"}
                for record_, taken in ((live, False), ({**live, "start": live["start"] - 1}, True)):
                    put(path, json.dumps(record_).encode()), os.utime(path, (1, max(1, path.stat().st_mtime + shift)))
                    with self.subTest(shift=shift, taken=taken), contextlib.nullcontext() if taken else self.assertRaises(hostlock.HostLockBusy):
                        with hostlock.held("go", timeout=0, poll=0): self.assertTrue(taken)
                    self.assertEqual(not taken, path.is_file())
                    path.unlink(missing_ok=True)
    def test_ci_runs_beside_a_go_but_never_beside_the_game_and_never_unasked(self):
        busy, broken = hostlock.HostLockBusy("x"), hostlock.HostLockError("x")
        for error, words, game, code, waits in ((busy, ["--beside"], [True, True, False], 0, 2), (busy, [], [False], 3, 0), (broken, ["--beside"], [False], 3, 0)):
            p = mock.patch.object
            with self.subTest(words=words, error=type(error).__name__), p(hostlock, "held", side_effect=error), p(hostlock, "skyrim_live", side_effect=game), p(hostlock.time, "sleep") as sleep, p(hostlock.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual((code, waits, code == 0), (hostlock._main(["run", "--timeout", "0", *words, "suite", "--", "python"]), sleep.call_count, run.called))
    def test_no_pc_is_asked_for_more_memory_than_it_has(self):
        for seed in range(200):
            rng = random.Random(seed)
            ram, vram = sorted(rng.randrange(1 << 32, 1 << 38) for _ in range(2)), sorted(rng.randrange(1024, 100_000) for _ in range(2))
            low, high = (hostlock.launch_floor(r, v) for r, v in zip(ram, vram))
            self.assertTrue(low[0] < ram[0] and low[1] < vram[0] and low[0] <= high[0] <= hostlock.RAM_MIN_BYTES and low[1] <= high[1] <= hostlock.VRAM_MIN_MIB, seed)
if __name__ == "__main__": unittest.main()
