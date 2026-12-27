"""W2-GO: the whole go with fake tools and the real rule table: what runs, in which order, how often, and what is skipped."""
import contextlib, functools, io, json, time, unittest
from pathlib import Path
from unittest import mock
from _helpers import group, plugin_bytes, record, sub, z
from fixture import FakeMO2, go_stubs, modops, put
import modops_autogen as autogen, modops_compat, modops_fastpath as fastpath, modops_ready, modops_rules as rules, modops_stability as stability, modops_worldqa as worldqa
TOOLS = ("loot", "pandora", "easynpc", "pgpatcher", "dyndolod", "conflict_patch", "cht_fill", "face_forward", "grass", "new_game")
ORDER = ("SNAPSHOT", "PROFILE", "loot", "pandora", "easynpc", "pgpatcher", "conflict_patch", "FIRST", "grass", "dyndolod", "cht_fill", "face_forward", "GAME", "new_game")
WIRED = ("require_job_breakaway", "go_bsod_preflight", "initialize_go_profile_marker", "require_owned_profile", "recover_interrupted_go", "modops_saves.fall_back", "modops_saves.repair", "modops_autogen.recover_killed_lod", "modops_autogen.load_pending_lod",
    "modops_lean.run", "enforce_install_budget", "file_version", "go_compat_patches", "go_renewal", "adjust_installed", "snapshot", "retire_stale_owned_mods", "ensure_skse", "ensure_engine_part2", "modops_first_run.install", "acquire", "repair_mod_acls",
    "hide_stale_generator_copies", "hide_excluded_local_files", "modops_sort.write_purposes", "write_profile", "repair_active_masters", "modops_stability.tune", "modops_mcm.apply", "require_mcm_presets", "modops_mcm.apply_runtime_settings", "modops_oar.apply",
    "go_clean_plugins", "plugin_gate", "go_loot", "lock_lod_order", "go_deleted_records_gate", "run_texture_qa", "go_lstring_repair", "generate", "go_e5_report", "go_classic_mcm", "go_conflict_patch", "modops_autogen.grass_after_verify",
    "run_lod_chain", "enable_lod_outputs", "localize", "go_cht_fill", "modops_model_translate.go_model_translation", "go_face_forward", "modops_saves.lost", "require_generator_ownership", "require_valid_load_order", "go_refcount_report", "post_cht_capacity_gate",
    "require_compatible_plugins", "go_lod_gate", "modops_audit.static_findings", "final_english_report", "require_critical_gates", "check_cht_fill_receipt", "game_launch_claim", "run_one_game_stage", "go_readback_failed", "modops_autogen.clear_pending_lod", "e3_last_step", "go_done_report",
    "modops_fastpath.final_seal", "modops_add.settle")
@functools.cache
def _repo_digest(path): return modops.sha256(path)
def repo_digest(path): return (_repo_digest if modops.ROOT in Path(path).parents else modops.sha256)(Path(path))  # the toolkit does not change while a test runs
_code_files = functools.cache(rules.code_files)
def plugin(kind, text, masters=()): return plugin_bytes([group(kind, record(kind, 0x800, [sub("EDID", z(text))]))], masters=list(masters))
class _GoFlowMix(FakeMO2):
    def setUp(self):
        super().setUp()
        self.args.no_world_qa = False
        self.rows = [self.entry("Armour", plugins=["Armour.esp"]), self.entry("World", plugins=["World.esp"]), self.entry("Textures")]
        self.catalog(self.rows)
        mods = self.mo2 / "mods"
        put(mods / "Armour/Armour.esp", plugin("ARMO", "Cuirass"))
        put(mods / "World/World.esp", plugin("STAT", "Rock"))
        put(mods / "World/meshes/actors/character/behaviors/walk.hkx")
        put(mods / "Textures/textures/armor/steel.dds", b"DDS one")
        self.receipts, self.events, self.crash, self.start_crash, self.gate_ready = {}, [], [], [], True
    def tool(self, name, value=None):
        """A fake tool that starts exactly when the real rule table says so; its receipt survives like a file in its output mod."""
        def run(ctx, *a, **k):
            if name in ("easynpc", "dyndolod", "grass", "new_game"): self.forced(name)
            fp, why = rules.decide(ctx, name, self.receipts.get(name))
            if why:
                self.events.append(name)
                self.receipts[name] = fp
            return value(bool(why)) if value else None
        return run
    def forced(self, name): pass
    def generate(self, ctx, entries): return bool([self.tool(n)(ctx) for n in ("pandora", "easynpc", "pgpatcher")] and False)
    def qa(self, ctx, args, entries):
        self.events.append("GAME")
        report = ctx._go_report
        if self.crash and (off := self.crash.pop(0)):
            report.update(world_status="CRASH", result="VERIFY_UNVERIFIED", **({"switched_off": off} if off != "unknown" else {}))
            raise modops.ModopsError("in-world QA crashed")
        report.update(result="VERIFY_PASS", game_closed=True)
        return 0
    def first_start(self, ctx, *, menu_only):
        self.events.append("FIRST")
        modops.write_json(ctx.profile_dir / "modops-world.json", {"status": "UNVERIFIED"})
        return {"status": "CRASH", "reason": "NEW_CRASH_LOG", "off": self.start_crash.pop(0)} if self.start_crash else {"status": "UNVERIFIED", "reason": "MENU_REACHED", "evidence": {"data_loaded": True}}
    def due(self, ctx): return {n: "x" for n in ("grass", "dyndolod") if self.receipts.get(n) != rules.digest(rules.inputs(ctx, n))}
    def done(self, ctx, *, pipeline_started=None):
        ctx._done_written, ok, left = True, ctx._go_report.get("result") == "VERIFY_PASS", " ".join(ctx._go_report.get("open_steps") or ()).casefold()
        modops.write_json(ctx.profile_dir / "modops-deleted-records.json", {"status": "PASS"})
        return {"status": "DONE" if ok else "NOT_DONE", "rows": [{"id": i, "status": "NOT_DONE" if i in left else "DONE"} for i in ("lod", "grass", "second_go")], "ready": self.gate(ctx)}
    def gate(self, ctx, **k): return {"ready": self.gate_ready, "blockers": [] if self.gate_ready else ["NEWEST_SAVE"], "checks": []}
    def go(self, *extra, **args):
        """(exit code or exception, events, output) of one go."""
        self.events, out = [], io.StringIO()
        real_write, real_snap = modops.write_profile, modops.snapshot
        note = lambda name, fn: lambda *a, **k: (self.events.append(name), fn(*a, **k))[1]
        p = mock.patch.object
        with contextlib.ExitStack() as s:
            for patch in (*go_stubs(self.base, ("generate", "go_loot")), p(modops, "require_job_breakaway"), p(modops, "go_bsod_preflight"), p(modops.modops_lean, "run"), p(fastpath, "digest", repo_digest), p(rules, "hash_file", repo_digest), p(rules, "code_files", lambda names: _code_files(tuple(names))), p(modops, "go_compat_patches"), p(modops, "localize"),
                          p(modops, "snapshot", lambda *a, **k: (k.get("game_files") is not None and self.events.append("SNAPSHOT"), real_snap(*a, **k))[1]), p(modops, "write_profile", note("PROFILE", real_write)), p(modops, "go_loot", self.tool("loot", lambda ran: {"status": "PASS"})),
                          p(rules, "pending", self.due), p(worldqa, "world_qa", self.first_start), p(modops, "name_crash", lambda ctx, report, world, since: report.update(switched_off=world["off"])),
                          p(modops, "generate", self.generate), p(modops, "run_lod_chain", self.tool("dyndolod", lambda ran: {"status": "CURRENT"})), p(modops, "go_lod_gate"),
                          p(modops, "go_conflict_patch", self.tool("conflict_patch")), p(modops, "go_cht_fill", self.tool("cht_fill")), p(modops, "go_face_forward", self.tool("face_forward", lambda ran: {"changed": ran})),
                          p(autogen, "grass_after_verify", self.tool("grass", lambda ran: {"status": "DONE" if ran else "CURRENT"})), p(modops, "go_ap_cycle", self.tool("new_game", lambda ran: {"status": "PASS"})),
                          p(modops, "grass_apply_policy", return_value={}), p(modops.modops_done, "grass_off", return_value=False), p(modops, "run_one_game_stage", self.qa), p(modops, "go_readback_failed", return_value=False), p(modops, "go_done_report", self.done), p(modops, "final_english_report", rules.mark),
                          p(modops_compat, "compat", return_value={}), p(modops_compat, "summary", return_value="compat"), p(modops_ready, "gate", self.gate), p(modops_ready, "reconfirm", self.gate),
                          mock.patch.dict(vars(self.args), args), contextlib.redirect_stdout(out), *extra): s.enter_context(patch)
            try: code = modops.run_go(self.args)
            except (Exception, KeyboardInterrupt) as exc: code = exc
        return code, self.events, out.getvalue()
    ran = lambda self, events: {e for e in events if e in TOOLS}
    def seal(self): return json.loads((self.ctx.profile_dir / fastpath.RECEIPT).read_text(encoding="utf-8"))
    @contextlib.contextmanager
    def spied(self, calls):
        """Notes the first call of every step in WIRED; enters after the stubs of go(), so it wraps those too."""
        with contextlib.ExitStack() as s:
            for name in WIRED:
                owner, _, attr = name.rpartition(".")
                fn = getattr(owner := __import__(owner) if owner else modops, attr)
                s.enter_context(mock.patch.object(owner, attr, lambda *a, _fn=fn, _name=name, **k: (_name in calls or calls.append(_name), _fn(*a, **k))[1]))
            yield
class GoFlow(_GoFlowMix, unittest.TestCase):
    def test_first_install_runs_every_step_once_in_order_then_an_unchanged_one_starts_nothing(self):
        code, events, out = self.go()
        self.assertEqual((0, list(ORDER)), (code, [e for e in events if e in ORDER]), out[-3000:])
        self.assertTrue(self.seal()["tested"])
        proof = (self.ctx.profile_dir / "modops-verify.json").read_bytes()
        code, events, out = self.go()
        self.assertEqual((0, []), (code, events), out[-3000:])
        self.assertEqual(proof, (self.ctx.profile_dir / "modops-verify.json").read_bytes())  # what proves nothing new must not erase the last proof
        self.assertIn("不必再啟動遊戲", out)
        self.assertEqual((0, ["GAME"]), self.go(retest=True)[:2])  # the owner asks: only the game stage
        put(self.ctx.profile_dir / "modops-report.txt", "a report of ours is no input")
        for name in ("modlist.txt", "plugins.txt"):  # MO2 rewrites its lists with its own header
            path = self.ctx.profile_dir / name
            path.write_text("# rewritten by Mod Organizer\n" + "\n".join(l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith("#")) + "\n", encoding="utf-8")
        self.assertEqual((0, []), self.go()[:2])
        self.gate_ready = False  # say a test save is left: the go repairs it with a run
        self.assertIn("GAME", self.go()[1])
    def test_no_step_of_a_first_go_can_be_switched_off(self):
        calls, lod = [], self.tool("dyndolod", lambda ran: {"status": "CURRENT"})
        def fresh(ctx, *a, **k):  # new LOD: the patch follows it once more
            ctx._autogen_fresh = [{"mod": "DynDOLOD Output", "kind": "lod", "fingerprint": "1"}]
            return lod(ctx)
        code, _, out = self.go(mock.patch.object(modops, "run_lod_chain", fresh), mock.patch("modops_audit.static_findings", return_value=["two mods want key K"]), mock.patch("modops_oar.apply", side_effect=ValueError("bad json")), self.spied(calls))
        self.assertEqual((0, list(WIRED)), (code, calls), out[-3000:])
        self.assertIn("[static] two mods want key K", out)
        self.assertIn("[oar] the animation order stays as it is", out)
    def test_what_failed_offline_keeps_exit_one_and_never_becomes_the_last_good_state(self):
        good, p = self.mo2 / "modops" / modops.modops_lean.LAST_GOOD, mock.patch.object
        broken = {"status": "FAILED", "error": "no space"}
        for step in (p(modops, "run_lod_chain", return_value=broken), p(autogen, "grass_after_verify", return_value=broken), p(modops, "run_one_game_stage", lambda ctx, *a: ctx._go_report.update(result="VERIFY_UNVERIFIED") or 1)):
            self.assertEqual((1, False), (self.go(step, retest=True)[0], good.is_file()))
        once, lod = [broken], self.tool("dyndolod", lambda ran: {"status": "CURRENT"})
        (self.ctx.profile_dir / fastpath.RECEIPT).unlink()
        self.crash = [["Armour"]]  # the second build repairs what the first one left open
        code, _, out = self.go(p(modops, "run_lod_chain", lambda ctx, *a: once.pop() if once else lod(ctx)))
        self.assertEqual((0, True), (code, good.is_file()), out[-2000:])
    def test_a_change_starts_only_the_tools_that_read_it_and_the_game_once(self):
        self.go()
        put(self.mo2 / "mods/Textures/textures/armor/steel.dds", b"DDS two!")
        code, events, out = self.go()
        self.assertEqual((0, {"pgpatcher"}, 1), (code, self.ran(events), events.count("GAME")), out[-3000:])
        put(self.mo2 / "mods/World/World.esp", plugin("STAT", "Boulder"))
        code, events, _ = self.go()
        self.assertEqual((0, 1, 1), (code, events.count("GAME"), events.count("dyndolod")))
        self.assertTrue({"loot", "dyndolod", "conflict_patch", "cht_fill", "grass", "new_game"} <= self.ran(events) and "pandora" not in events and "easynpc" not in events)
        self.assertEqual([e for e in ORDER if e in events], [e for e in events if e in ORDER])
        self.assertEqual((0, []), self.go()[:2])
    def test_new_code_repeats_the_offline_part_and_new_qa_code_only_the_game(self):
        self.go()
        receipt = self.ctx.profile_dir / fastpath.RECEIPT
        def forget(part, name):
            data = self.seal()
            self.assertIn(name, data["manifest"][part])
            data["manifest"][part][name] = "0" * 64
            receipt.write_text(json.dumps(data), encoding="utf-8")
        forget("qa", "tools/modops_worldqa.py")
        self.assertEqual((0, ["GAME"]), self.go()[:2])
        forget("files", "tools/modops_mcm.py")
        code, events, out = self.go()
        self.assertEqual((0, set(), 0), (code, self.ran(events), events.count("GAME")), out[-3000:])
        self.assertTrue("PROFILE" in events and "沿用" in out and self.seal()["tested"])
        self.assertEqual((0, []), self.go()[:2])
    def test_a_failed_qa_keeps_the_offline_result(self):
        fail = mock.patch.object(modops, "run_one_game_stage", lambda ctx, *a: self.events.append("GAME") or ctx._go_report.update(result="VERIFY_UNVERIFIED") or 1)
        self.assertEqual((1, 1), (lambda r: (r[0], r[1].count("GAME")))(self.go(fail)))
        self.assertFalse(self.seal()["tested"])
        self.assertEqual((0, ["GAME", "new_game"]), self.go()[:2])
    def test_a_mod_that_crashes_the_first_start_goes_off_before_grass_and_lod_are_made(self):
        self.start_crash, world = [["Armour"]], self.ctx.profile_dir / "modops-world.json"
        code, events, out = self.go()
        self.assertEqual((0, ["FIRST", "FIRST", "grass", "dyndolod", "GAME"]), (code, [e for e in events if e in ("FIRST", "grass", "dyndolod", "GAME")]), out[-2000:])
        self.assertFalse(world.exists())  # not the evidence of a test
        self.assertEqual((0, []), self.go()[:2])
        put(world, b"the last test")
        self.receipts.pop("grass"), (self.ctx.profile_dir / fastpath.RECEIPT).unlink()
        self.assertNotIn("FIRST", self.go()[1])  # the same list has met the game
        (self.ctx.profile_dir / modops.FIRST_START).unlink()
        self.receipts.pop("grass"), (self.ctx.profile_dir / fastpath.RECEIPT).unlink()
        self.start_crash = [[]]  # nobody is named: the game test decides
        code, events, out = self.go()
        self.assertEqual((0, ["FIRST", "grass", "GAME"], b"the last test"), (code, [e for e in events if e in ("FIRST", "grass", "dyndolod", "GAME")], world.read_bytes()), out[-2000:])
    def test_a_named_crash_culprit_goes_off_and_the_go_tries_again_a_few_times(self):
        for crashes, code_ok, games in (([["Armour"]], True, 2), ([["Armour"], ["World"]], True, 3), ([[x] for x in "ABCDEF"], False, 6), (["unknown"], False, 1)):
            with self.subTest(crashes=crashes):
                self.crash = list(crashes)
                (self.ctx.profile_dir / fastpath.RECEIPT).unlink(missing_ok=True)
                code, events, out = self.go()
                self.assertEqual((code_ok, games, games), (code == 0, events.count("GAME"), events.count("PROFILE")), out[-2000:])
                self.assertEqual(games - 1, out.count("重新整理後再測一次"))
    def test_a_crash_that_names_nobody_blames_new_lod_only_when_it_comes_twice(self):
        fresh = lambda fp: [{"mod": "DynDOLOD Output", "kind": "lod", "fingerprint": fp}]
        diagnosed = lambda **k: {"crash_diagnosis": {"status": "DIAGNOSED", **k}}
        for rows, report, world, first in ((fresh("1"), {}, {}, True), (fresh("1"), {}, {}, False), (fresh("2"), diagnosed(module="SkyrimSE.exe", plugins=["Skyrim.esm"], assets=["meshes/armor/x.nif"]), {}, True), (fresh("3"), diagnosed(plugins=["Armour.esp"]), {}, False),
                                           (fresh("3"), diagnosed(assets=["meshes/terrain/tamriel/x.btr"]), {}, False), (fresh("3"), {}, {"dlls": ["A.dll"]}, False), ([], {}, {}, False)):
            self.ctx._autogen_fresh = rows
            self.assertIs(first, modops.first_unnamed_crash(self.ctx, report, world), (rows, report, world))
    def test_a_ready_successor_is_swapped_in_unless_it_waits_for_a_new_game(self):
        import modops_saves, modops_sources
        self.ctx._go_started = 0
        modops.write_json(self.ctx.profile_dir / "modops-plan-review.json", {"ready": ["a", "b"]})
        slot = lambda n: {"candidates": [{"id": n, "name": n}]}
        spec = {"slots": {s: slot(s) for s in "ab"}, "plan": {s: {"id": s, "decision": "UPGRADE_REPLACE"} for s in "ab"}}
        for playing, swapped in ((None, "a"), ({"plugins": set()}, "b")):
            with mock.patch.object(modops_saves, "playthrough", return_value=playing), mock.patch.object(modops_saves, "load", return_value={"waiting": {"a": {}}}), mock.patch.object(modops_sources, "discover_renewal_spec", return_value=spec), mock.patch.object(modops, "_promote_renewals", return_value="") as swap, contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(modops.go_renewal(self.ctx))
            self.assertEqual([swapped], list(swap.call_args.args[1]["slots"]))
    def test_the_weekly_look_renews_the_tools_too(self):
        self.go()
        modops.write_json(self.ctx.profile_dir / "modops-due.json", {"run": "WEEKLY_CHECK", "checked": time.time() + 9})
        self.go(mock.patch.object(modops, "run_update", update := mock.Mock()))
        self.assertTrue(update.call_args.args[0].weekly and update.call_args.args[0].apply)
    def test_killed_or_failed_at_every_step_in_turn_no_tool_ever_runs_twice(self):
        names = {name: modops_ready.TEXT["go"][name] for name, _ in (*modops.GO_INSTALL, *modops.GO_BUILD, *modops.GO_GAME)}
        for killed, stops in ((True, names), (False, ("install", "sort", "lod", "gates"))):
            self.receipts.clear()
            (self.ctx.profile_dir / fastpath.RECEIPT).unlink(missing_ok=True)
            started = []
            for stop in stops:
                with self.subTest(stop=stop, killed=killed):
                    cut = mock.Mock(side_effect=KeyboardInterrupt if killed else modops.ModopsError("x"))
                    patches = [mock.patch.object(modops, k, tuple((n, cut if n == stop else fn) for n, fn in getattr(modops, k))) for k in ("GO_INSTALL", "GO_BUILD", "GO_GAME")]
                    code, events, out = self.go(*patches, *[mock.patch.object(modops, "restore_go_failure")] * killed)  # a killed go restores nothing
                    self.assertTrue(isinstance(code, KeyboardInterrupt if killed else modops.ModopsError) and f"停在「{names[stop]}」" in out, out[-1500:])
                    started += [e for e in events if e in TOOLS]
            code, events, out = self.go()
            self.assertEqual((0, sorted(TOOLS)), (code, sorted(started + [e for e in events if e in TOOLS])), out[-1500:])
            self.assertEqual((0, []), self.go()[:2])
    def test_an_open_mo2_or_game_or_a_full_disk_stops_before_anything_is_written(self):
        tree = lambda: {str(p): p.stat().st_mtime_ns for p in self.base.rglob("*") if p.is_file() and "locks" not in p.parts}
        for patch, words in ((mock.patch.object(worldqa, "mo2_running", lambda: True), "請關閉 MO2"), (mock.patch.object(modops, "skyrim_running", lambda: True), "遊戲執行中"), (mock.patch("modops_ready.MIN_FREE", 1 << 60), "磁碟空間不足")):
            before = tree()
            code, events, out = self.go(patch)
            self.assertEqual((modops.GO_WAIT, [], before), (code, events, tree()))
            self.assertIn(words, out)
class RestoreAndHardware(FakeMO2, unittest.TestCase):
    def test_a_restore_takes_the_mod_list_back_and_holds_what_it_undid_and_the_last_good_state_survives_two_tries(self):
        import modops_lean as lean
        row = lambda fileid: self.entry("Weapons", kind="nexus", modid=5, fileid=fileid, version=f"{fileid}.0")
        plug = self.mo2 / "mods/Weapons/W.esp"
        self.profile_files(modlist="+Weapons\n", plugins="*W.esp\n")
        put(plug, b"good"), self.catalog([row(1)])
        first = modops.snapshot(self.ctx, mods=["Weapons"])  # before the DONE run: not the good state
        put(self.mo2 / "modops" / lean.LAST_GOOD, json.dumps({"at": (first / "manifest.json").stat().st_mtime + 0.001}))
        self.assertEqual([], lean.snapshots_since_good(self.ctx))
        for fileid in (2, 3):
            last = modops.snapshot(self.ctx, mods=["Weapons"])
            put(plug, b"broken"), self.catalog([row(fileid)]), put(self.ctx.profile_dir / "saves/New.ess", b"save")
            for victim in lean.backup_victims(self.ctx)[0]: self.assertNotIn(victim, (last, lean.snapshots_since_good(self.ctx)[0]))
        modops.restore(last, keep=lambda rec, *_: rec["root"] == "mods")  # a failed go goes forward: the list stays
        self.assertEqual(3, modops.load_json(self.ctx.catalogue)["entries"][0]["fileid"])
        self.assertEqual(2, len(modops.restore_last_good(self.ctx)))
        now = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertEqual((1, b"good", b"save"), (now["fileid"], plug.read_bytes(), (self.ctx.profile_dir / "saves/New.ess").read_bytes()))
        self.assertEqual([False, True, False], [modops.is_held(self.ctx, row(n)) for n in (1, 3, 4)])
    def test_a_changed_row_reaches_an_installed_mod_without_its_archive_also_when_cut_at_any_rename(self):
        files, tree = ("Actors/character/a.hkx", "Actors/character/b.hkx", "meshes/actors/character/b.hkx", "textures/skin.dds", "textures/old.dds.mohidden", "M.esp"), lambda: {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        row, folder, real, results = self.entry("M", kind="nexus", modid=1, fileid=2, exclude_files=["textures/skin.dds"], plugins=["M.esp"]), self.mo2 / "mods/M", modops.os.replace, []
        for stop in range(8):
            modops.shutil.rmtree(folder, ignore_errors=True)
            for rel in files: put(folder / rel, rel.encode())
            put(folder / ".modops-install.json", json.dumps({"name": "M", "excluded": ["textures/old.dds"]}))
            left = [stop or 99]
            def cut(a, b):
                left[0] -= 1
                if not left[0]: raise KeyboardInterrupt
                return real(a, b)
            with mock.patch.object(modops.os, "replace", cut), contextlib.suppress(KeyboardInterrupt): modops.adjust_installed(self.ctx, [row])
            modops.adjust_installed(self.ctx, [row])
            results.append(tree())
        self.assertEqual({"meshes/actors/character/a.hkx", "meshes/actors/character/b.hkx", "meshes/actors/character/b.hkx.mohidden", "textures/skin.dds.mohidden", "textures/old.dds", "M.esp", ".modops-install.json"}, set(results[0]))
        self.assertTrue(all(r == results[0] for r in results) and results[0]["meshes/actors/character/b.hkx"] == b"meshes/actors/character/b.hkx")
        self.assertEqual(["textures/skin.dds"], modops.installed_meta(self.ctx, row)["excluded"])
    def test_another_graphics_card_makes_the_measured_quality_stale(self):
        report, c1 = self.ctx.profile_dir / "modops-hardware-report.json", self.ctx.profile_dir / "modops-c1.json"
        preset = modops.load_json(modops.ROOT / "config/c1-presets.json")["presets"][0]
        put(report, json.dumps({"gpu": {"vendor_id": 1, "device_id": 2, "vram_bytes": 8}}))
        for card, stale in ((None, ""), ([1, 2, 8], ""), ([1, 2, 16], "another graphics card")):
            put(c1, json.dumps({"winner": {"name": preset["name"], "preset": preset}, "card": card}))
            self.assertTrue(stability.c1_stale(self.ctx).startswith(stale) and bool(stability.c1_stale(self.ctx)) == bool(stale))
if __name__ == "__main__": unittest.main()
