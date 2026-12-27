"""Offline tests for Single-Launch Unified Live QA, in-process Main Menu transitions, and 8-domain Auto-Repair."""
import json, tempfile, types, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, put
import modops_loggates as lg, modops_newgame as ng, modops_tour as tour, modops_worldqa as wq


class FakeClock:
    def __init__(self, step=0.1):
        self.t, self.step, self.slept = 0.0, step, []

    def now(self):
        return self.t

    def sleep(self, sec):
        self.slept.append(sec)
        self.t += sec


class FakeSender:
    def __init__(self, *, pid=4242, on_key=None):
        self.pid, self.keys, self.on_key, self.sent = pid, [], on_key, 0

    def guard(self):
        return None

    def key(self, name, hold_ms=80, **_kw):
        self.keys.append(name)
        self.sent += 1
        if self.on_key:
            self.on_key(name)


class FakeNative:
    COMMANDS = set(wq.NativeQAControl.COMMANDS)
    TOUR = wq.NativeQAControl.TOUR

    def __init__(self, states, *, extra_commands=()):
        self.COMMANDS = set(self.COMMANDS) | set(extra_commands)
        self._states = list(states)
        self.started, self.requests, self.restored_calls = True, [], 0

    def request(self, cmd, **_kw):
        self.requests.append(cmd)
        if cmd == "state":
            return dict(self._states.pop(0) if len(self._states) > 1 else self._states[0])
        return {"ok": True, "command": cmd.split()[0]}

    def restore(self, *, alive):
        self.restored_calls += 1
        return {"status": "VERIFIED" if alive() else "PROCESS_GONE"}


class MainMenuReturnTests(unittest.TestCase):
    def test_already_at_main_menu_fast_path(self):
        clk = FakeClock()
        nat = FakeNative([{"ok": False, "ready": False, "main_menu_open": True, "open_menus": ["Main Menu"]}])
        res = wq.return_to_main_menu(FakeSender(), nat, pid=4242, process_alive=lambda: True,
            health_check=lambda: False, sleep=clk.sleep, clock=clk.now)
        self.assertEqual(("PASS", "ALREADY_AT_MAIN_MENU", "already", 4242, False),
            (res["status"], res["reason"], res["method"], res["pid"], res["relaunched"]))

    def test_journal_quit_to_main_menu_in_process_clamps_to_quit_and_never_downs_after_enter(self):
        clk = FakeClock()
        nat = FakeNative([
            {"ok": True, "ready": True, "restored": False, "open_menus": [], "cell_form_id": 0x1A27F},
            {"ok": True, "ready": True, "journal_menu_open": True, "open_menus": ["Journal Menu"]},
            {"ok": True, "ready": True, "open_menus": ["Journal Menu", "MessageBoxMenu"]},
            {"ok": False, "ready": False, "main_menu_open": True, "open_menus": ["Main Menu"], "cell_form_id": 0},
        ])
        snd = FakeSender()
        res = wq.return_to_main_menu(snd, nat, pid=4242, process_alive=lambda: True,
            health_check=lambda: False, sleep=clk.sleep, clock=clk.now, timeout_s=5.0)
        self.assertEqual(("PASS", "MAIN_MENU_REACHED", "journal_quit_to_main_menu", 4242, False),
            (res["status"], res["reason"], res["method"], res["pid"], res["relaunched"]))
        self.assertEqual(["Escape", *(["Down"] * 10), "Enter", "Down", "Up", "Enter", "Enter"], snd.keys)
        self.assertEqual(1, nat.restored_calls)
        self.assertIn("menus_close", nat.requests)

    def test_native_main_menu_command_path(self):
        clk = FakeClock()
        nat = FakeNative([
            {"ok": True, "ready": True, "restored": True, "cell_form_id": 0x1A27F},
            {"ok": False, "ready": False, "open_menus": ["Main Menu"], "cell_form_id": 0},
        ], extra_commands=("main_menu",))
        snd = FakeSender()
        res = wq.return_to_main_menu(snd, nat, pid=4242, process_alive=lambda: True,
            health_check=lambda: False, sleep=clk.sleep, clock=clk.now)
        self.assertEqual(("PASS", "native_main_menu", [], False), (res["status"], res["method"], snd.keys, res["relaunched"]))
        self.assertIn("main_menu", nat.requests)

    def test_process_exit_health_fail_and_timeout_fail_closed(self):
        clk = FakeClock()
        alive_seq = iter((True, True, False))
        nat = FakeNative([{"ok": True, "ready": True, "restored": True, "journal_menu_open": True}])
        res_exit = wq.return_to_main_menu(FakeSender(), nat, pid=4242, process_alive=lambda: next(alive_seq, False),
            health_check=lambda: False, sleep=clk.sleep, clock=clk.now, timeout_s=2.0)
        self.assertEqual(("FAIL", "PROCESS_EXITED_DURING_MENU_RETURN"), (res_exit["status"], res_exit["reason"]))

        health_seq = iter((False, True))
        res_h = wq.return_to_main_menu(FakeSender(), nat, pid=4242, process_alive=lambda: True,
            health_check=lambda: next(health_seq, True), sleep=clk.sleep, clock=clk.now, timeout_s=2.0)
        self.assertEqual(("FAIL", "HEALTH_FAILED_DURING_MENU_RETURN"), (res_h["status"], res_h["reason"]))

        res_to = wq.return_to_main_menu(FakeSender(), nat, pid=4242, process_alive=lambda: True,
            health_check=lambda: False, sleep=clk.sleep, clock=clk.now, timeout_s=0.6)
        self.assertEqual(("UNVERIFIED", "MAIN_MENU_RETURN_TIMEOUT"), (res_to["status"], res_to["reason"]))

    def test_loading_fader_and_empty_menus_never_falsely_prove_main_menu(self):
        for menus in (["Loading Menu"], ["Fader Menu"], ["RaceSex Menu"], ["Journal Menu"], []):
            rep = {"ok": False, "ready": False, "cell_form_id": 0, "open_menus": menus}
            self.assertFalse(wq._is_main_menu_state(rep, frame=None), menus)
        self.assertTrue(wq._is_main_menu_state({"ok": False, "ready": False, "open_menus": ["Main Menu"]}, frame=None))
        self.assertTrue(wq._is_main_menu_state({"ok": False, "ready": False, "main_menu_open": True}, frame=None))
        # Visual proof still works when ready=False and no transition menu is open
        vis = {"path": "mm.png", "image": {"mean_luma": 60.0, "spread_luma": 20.0, **wq._MENU_STALL_BG}}
        self.assertTrue(wq._is_main_menu_state({"ok": False, "ready": False, "open_menus": []}, frame=vis))
        self.assertFalse(wq._is_main_menu_state({"ok": False, "ready": False, "open_menus": ["Loading Menu"]}, frame=vis))
        self.assertTrue(wq._is_main_menu_state({"ok": True, "ready": False, "cell_form_id": 0, "open_menus": []}, menu_opened=True))
        self.assertFalse(wq._is_main_menu_state({"ok": True, "ready": True, "cell_form_id": 0, "open_menus": []}, menu_opened=True))
        for k in ng.SCANCODES: self.assertIn(wq._NG_KEY_MAP.get(k, k.upper()), wq.SCAN, k)


class NewGameInProcessStageTests(unittest.TestCase):
    def _mk_save(self, saves, stem):
        (saves / f"{stem}.ess").write_bytes(b"TESV_SAVEGAME" + b"\x00" * 64)
        (saves / f"{stem}.skse").write_bytes(b"SKSE" + b"\x00" * 32)

    def test_new_game_stage_runs_ap_and_in_process_reload_with_zero_relaunches(self):
        with tempfile.TemporaryDirectory() as td:
            saves = Path(td)
            owner = saves / "OwnerSave.ess"
            owner.write_bytes(b"OWNER")
            clk = FakeClock()
            nat = FakeNative([
                {"ok": True, "ready": False, "open_menus": ["RaceSex Menu"]},
                {"ok": True, "ready": True, "menu_blocked": False},
                {"ok": True, "ready": True, "menu_blocked": False},
            ])
            menu_calls = []

            def fake_return():
                menu_calls.append("called")
                return {"status": "PASS", "reason": "MAIN_MENU_REACHED", "pid": 4242, "relaunched": False}

            land_n = [0]

            def fake_prove(_s, _pid, *, saves_dir, slot, **_kw):
                land_n[0] += 1
                self._mk_save(Path(saves_dir), slot)
                return {"status": "PASS", "reason": "LANDED", "location": "Riverwood"}

            old_auto = saves / "Autosave2_old.ess"
            old_auto.write_bytes(b"TESV_OLD_AUTO")

            def fake_auto(_s, _pid, saves_dir, **_kw):
                old_auto.unlink(missing_ok=True)
                self._mk_save(Path(saves_dir), "Autosave1_0001")
                return {"status": "PASS", "reason": "COSAVE_OK", "save": "Autosave1_0001"}

            with mock.patch.object(ng, "drive_ap"), mock.patch.object(ng, "console_load"), \
                    mock.patch.object(ng, "prove_landing", side_effect=fake_prove), \
                    mock.patch.object(ng, "prove_autosave", side_effect=fake_auto), \
                    mock.patch.object(ng, "cosave_log_gate", return_value={"status": "PASS", "problems": []}):
                ev = wq.run_new_game_stage(
                    {"ap_start_wait": 30, "load_wait": 45}, pid=4242, saves_dir=saves,
                    active=["Skyrim.esm", ng.AP_PLUGIN], refs={"menu": ["01000800"], "trigger": ["01000801"]},
                    sender=FakeSender(), native=nat, return_to_menu=fake_return, sleep=clk.sleep, now=clk.now)
            self.assertEqual(("PASS", True, 4242, 0, ["called"], True),
                (ev["status"], ev["single_launch"], ev["pid"], ev["relaunches"], menu_calls, ev["owner_saves_untouched"]))
            self.assertEqual(2, land_n[0])
            # Event-driven polling avoided 65s + 30s + 45s = 140s of blind sleeps
            self.assertLess(sum(clk.slept), 25.0)
            self.assertTrue(owner.is_file() and old_auto.is_file() and old_auto.read_bytes() == b"TESV_OLD_AUTO")
            self.assertFalse((saves / (ng.SAVE_SLOT + ".ess")).exists())

    def test_new_game_stage_fails_closed_when_reload_menu_return_fails(self):
        with tempfile.TemporaryDirectory() as td:
            saves = Path(td)
            clk = FakeClock()

            def fake_prove(_s, _pid, *, saves_dir, slot, **_kw):
                self._mk_save(Path(saves_dir), slot)
                return {"status": "PASS", "reason": "LANDED"}

            with mock.patch.object(ng, "drive_ap"), mock.patch.object(ng, "prove_landing", side_effect=fake_prove):
                ev = wq.run_new_game_stage(
                    {"steps": [{"key": "enter"}], "ap_start_wait": 0}, pid=4242, saves_dir=saves,
                    active=["Skyrim.esm", ng.AP_PLUGIN], refs={"menu": ["01"], "trigger": ["02"]},
                    sender=FakeSender(), return_to_menu=lambda: {"status": "FAIL", "reason": "PROCESS_EXITED_DURING_MENU_RETURN"},
                    sleep=clk.sleep, now=clk.now)
            self.assertEqual(("FAIL", "RELOAD_MENU_RETURN_PROCESS_EXITED_DURING_MENU_RETURN"), (ev["status"], ev["reason"]))


class UnifiedSessionStateMachineTests(unittest.TestCase):
    def _ctx(self, td):
        root = Path(td)
        prof = root / "mo2" / "profiles" / "P"
        prof.mkdir(parents=True)
        cat = root / "cat.json"
        cat.write_text(json.dumps({"entries": []}), encoding="utf-8")
        return types.SimpleNamespace(mo2=root / "mo2", profile_dir=prof, catalogue=cat, ini=root / "ini", game=root / "game")

    def test_world_first_and_new_game_first_single_launch_transitions(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = self._ctx(td)
            for order, expected_seq in (
                ("world_first", ["world", "c1", "tour", "menu_return", "new_game", "close"]),
                ("new_game_first", ["new_game", "menu_return", "world", "c1", "tour", "close"]),
            ):
                with self.subTest(order=order):
                    seq, boots = [], []
                    def boot():
                        boots.append(4242)
                        return {"status": "PASS", "pid": 4242}
                    res = wq.run_unified_qa_session(
                        ctx, order=order, boot=boot,
                        world_stage=lambda pid: (seq.append("world"), {"status": "PASS", "pid": pid})[1],
                        c1_stage=lambda pid: (seq.append("c1"), {"status": "PASS", "pid": pid})[1],
                        tour_stage=lambda pid: (seq.append("tour"), {"status": "PASS", "pid": pid, "stops": {}})[1],
                        new_game_stage=lambda pid: (seq.append("new_game"), {"status": "PASS", "pid": pid})[1],
                        return_to_menu=lambda pid: (seq.append("menu_return"), {"status": "PASS", "pid": pid, "relaunched": False})[1],
                        close=lambda pid: (seq.append("close"), {"status": "PASS", "pid": pid})[1],
                    )
                    sl = res["single_launch"]
                    self.assertEqual(("PASS", 1, 0, True, "DONE", expected_seq),
                        (res["status"], sl["launch_count"], sl["relaunches"], sl["single_launch_verified"], sl["state"], seq))
                    self.assertEqual([4242], boots)

    def test_pid_change_without_fallback_is_rejected(self):
        sess = wq.SingleLaunchSession()
        sess.record_launch(4242)
        sess.assert_same_pid(4242)
        with self.assertRaisesRegex(RuntimeError, "PID changed"):
            sess.assert_same_pid(9999)
        with self.assertRaises(ValueError):
            sess.transition("BOGUS")

    def test_crash_no_fallback_vs_bounded_fallback_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = self._ctx(td)
            # 1. Default allow_fallback_relaunch=False: stops after crash with launch_count=1
            res1 = wq.run_unified_qa_session(
                ctx, boot=lambda: {"status": "PASS", "pid": 1001},
                world_stage=lambda pid: {"status": "CRASH", "reason": "NEW_CRASH_LOG", "pid": pid, "probable_mod": "BadMod"},
                new_game_stage=lambda pid: (_ for _ in ()).throw(AssertionError("must not run without fallback")),
                return_to_menu=lambda pid: {"status": "PASS", "pid": pid},
                close=lambda pid: {"status": "PASS"},
                allow_fallback_relaunch=False,
            )
            self.assertEqual(("CRASH", 1, False, "CRASHED"),
                (res1["status"], res1["single_launch"]["launch_count"], res1["single_launch"]["fallback_used"], res1["single_launch"]["state"]))
            self.assertIn("crash_attribution", res1["diagnosis"]["failure_classes"])

            # 2. allow_fallback_relaunch=True on menu_return crash: recovers and runs new_game directly from MAIN_MENU
            pids = iter((2001, 2002))
            ran_ng = []
            res2 = wq.run_unified_qa_session(
                ctx, boot=lambda: {"status": "PASS", "pid": next(pids)},
                world_stage=lambda pid: {"status": "PASS", "pid": pid},
                return_to_menu=lambda pid: {"status": "FAIL", "reason": "PROCESS_EXITED_DURING_MENU_RETURN", "pid": pid},
                new_game_stage=lambda pid: (ran_ng.append(pid), {"status": "PASS", "pid": pid})[1],
                close=lambda pid: {"status": "PASS"},
                allow_fallback_relaunch=True,
            )
            self.assertEqual(([2002], 2, True, False, "UNVERIFIED", "FALLBACK_RECOVERED", "DONE"),
                (ran_ng, res2["single_launch"]["launch_count"], res2["single_launch"]["fallback_used"],
                 res2["single_launch"]["single_launch_verified"], res2["status"], res2["reason"], res2["single_launch"]["state"]))

            # 3. allow_fallback_relaunch=True on non-menu world stage crash MUST NOT return false PASS
            pids3 = iter((3001, 3002))
            ran_ng3 = []
            res3 = wq.run_unified_qa_session(
                ctx, boot=lambda: {"status": "PASS", "pid": next(pids3)},
                world_stage=lambda pid: {"status": "CRASH", "reason": "NEW_CRASH_LOG", "pid": pid, "probable_mod": "BadMod"},
                c1_stage=lambda pid: (_ for _ in ()).throw(AssertionError("c1 skipped after world crash")),
                return_to_menu=lambda pid: {"status": "PASS", "pid": pid},
                new_game_stage=lambda pid: (ran_ng3.append(pid), {"status": "PASS", "pid": pid})[1],
                close=lambda pid: {"status": "PASS"},
                allow_fallback_relaunch=True,
            )
            self.assertEqual(("CRASH", "WORLD_NEW_CRASH_LOG", [3002], 2, True, "CRASHED"),
                (res3["status"], res3["reason"], ran_ng3, res3["single_launch"]["launch_count"],
                 res3["single_launch"]["fallback_used"], res3["single_launch"]["state"]))


class AutoDiagnosisAndRepairTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def test_all_8_failure_classes_diagnosed_and_repaired_with_baseline_protection(self):
        # Set up catalogue with a protected baseline mod + a removable bad mod
        cat = {
            "stability_baseline": [{"name": "Crash Logger 1.27.0"}],
            "entries": [
                {"name": "Crash Logger 1.27.0", "enabled": True},
                {"name": "BadCrashMod", "enabled": True},
                {"name": "PGPatcher Output", "enabled": True},
                {"name": "ModOps - CHT Fill", "enabled": True},
                {"name": "Pandora Output", "enabled": True},
                {"name": "ModOps - Conflict Patch", "enabled": True},
            ],
        }
        put(self.ctx.catalogue, json.dumps(cat))
        put(self.ctx.profile_dir / "modlist.txt",
            "+BadCrashMod\n+Crash Logger 1.27.0\n+PGPatcher Output\n+ModOps - CHT Fill\n+Pandora Output\n+ModOps - Conflict Patch\n")
        put(self.ctx.profile_dir / "plugins.txt", "*Skyrim.esm\n")
        put(self.ctx.mo2 / "mods/BadCrashMod/SKSE/Plugins/BadCrash.dll", b"MZ")
        put(self.ctx.mo2 / "mods/PGPatcher Output/.modops-generate.json", json.dumps({"fingerprint": "fp-pg"}))
        put(self.ctx.mo2 / "mods/ModOps - CHT Fill/.modops-cht-fill.json", json.dumps({"fingerprint": "fp-cht"}))
        put(self.ctx.mo2 / "mods/Pandora Output/.modops-autogen.json", json.dumps({"fingerprint": "fp-pan"}))
        # Intentionally leave modops-tool-marks.json ABSENT to prove C-2 fix!
        e4 = {
            "skse_cosave": {"status": "FAIL", "reason": "SKSE_PLUGIN_REJECTED", "evidence": ["BadCrash.dll incompatible"]},
            "engine_fixes_preload": {"status": "PASS"},
            "community_shaders": {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR", "evidence": ["[E] True PBR parallax shader compile failed"]},
            "cs_cht": {"status": "FAIL", "reason": "CS_CHT_INIT_ERROR", "evidence": ["atlas failed"]},
            "trp": {"status": "UNVERIFIED", "reason": "TRP_INIT_NOT_CONFIRMED", "blocking": True, "evidence": ["loaded=False"]},
            "papyrus": {"status": "FAIL", "reason": "PAPYRUS_STACK_DUMP", "evidence": ["stack dump"], "unbound_scripts": ["orphan_script"]},
            "skse_inactive": {"status": "REPORTED", "inactive": [{"log": "x.log", "line": "remains disabled"}]},
        }
        gates = lg.merge_e4({"status": "PASS", "blockers": [],
            "oar": {"status": "UNVERIFIED", "reason": "OAR_LOG_GATE", "blocking": True, "error_lines": ["[E] OAR bad"]},
            "rule_triage": {"dead_inis": ["dead_DISTR.ini (SomeMod, 2/2)"]}}, e4)
        # C-1 check: blocking TRP UNVERIFIED must enter blockers!
        self.assertIn("TRP_INIT_NOT_CONFIRMED", gates["blockers"])

        res = {
            "status": "CRASH", "reason": "NEW_CRASH_LOG", "dlls": ["BadCrash.dll"], "probable_mod": "BadCrashMod",
            "crash": {"mapping": {"probable_mod": "BadCrashMod", "via": "dll:BadCrash.dll"}},
            "crash_diagnosis": {"status": "DIAGNOSED", "module": "BadCrash.dll", "hints": [{"code": "SPELL_MAGIC_EFFECT", "hint": "spell"}]},
            "log_gates": gates,
            "blocking_defects": [
                {"code": "RENDER_ARTIFACT", "repair": "texture_qa", "captures": ["a.png"]},
                {"code": "ENGLISH_LEAK", "repair": "cht", "captures": ["b.png"]},
                {"code": "HUD_OVERLAP", "repair": "hud_layout", "captures": ["c.png"]},
            ],
            "screenshots": [{"label": "s1", "image": {"purple_share": 0.05, "visual_fidelity": {"warnings": ["SKY_WHITE_CLIPPED"]}}}],
            "ui_qa": {"checks": [{"name": "mcm_open", "status": "FAIL", "reason": "MCM_FAILED"}]},
            "combat_vision": {"tpose-1h": {"status": "FAIL", "reason": "TPOSE"}},
            "perf": {"status": "FAIL", "reason": "PERF_P1_LOW_FPS_BELOW_25"},
            "focus_qa": {"status": "FAIL", "reason": "FOCUS_LOSS_FREEZES_THE_GAME"},
        }
        tour_rec = {
            "settings": [["iMaxDesired:Particles", 14000, 10000]],
            "stops": {"whiterun": {"status": "DEFECT", "defects": ["ground_hole", "black_face"], "mods": {"ground_hole": ["ModX"]}}},
            "endurance": {"status": "FAIL", "bad": ["vram"]},
        }
        rep = wq.dispatch_auto_repairs(self.ctx, res, tour_receipt=tour_rec, apply=True)
        self.assertEqual({
            "skse_dll_failure", "crash_attribution", "texture_pbr_error", "cht_glyph_leak",
            "mcm_ini_drift", "animation_spell_papyrus", "render_display_config", "tour_visual_defect",
        }, set(rep["diagnosis"]["failure_classes"]))
        # C-2 check: conflict_patch & face_forward marks created/staled even when modops-tool-marks.json was absent!
        marks = json.loads((self.ctx.profile_dir / "modops-tool-marks.json").read_text(encoding="utf-8"))
        self.assertIn("conflict_patch", marks)
        self.assertIsNone(marks["conflict_patch"])
        self.assertIsNone(marks["face_forward"])
        # BadCrashMod quarantined while Crash Logger 1.27.0 stays protected
        self.assertTrue(any(a["culprit"] == "BadCrashMod" and a["outcome"] == "QUARANTINED" for a in rep["actions"]))
        res_base = {"status": "CRASH", "reason": "NEW_CRASH_LOG", "probable_mod": "Crash Logger 1.27.0"}
        rep_base = wq.dispatch_auto_repairs(self.ctx, res_base, apply=True)
        self.assertTrue(any(a["culprit"] == "Crash Logger 1.27.0" and a["outcome"] == "REFUSED" for a in rep_base["actions"]))

    def test_tour_judge_en_keeps_broken_glyph_detection_without_flagging_english(self):
        seen_choices = {}
        def fake_look(_p, _q, choices, _exp):
            seen_choices.update(choices)
            return {"status": "PASS", "answer": {"choice": "clean"}}
        row = {"frames": ["a.png"], "facts": {"purple": 0, "floating": 0, "luma": 80, "fps": 60, "flicker": 0}}
        tour.judge(row, {"kind": "menu", "zh": "選單", "en": "Menu"}, fake_look, lang="en")
        self.assertIn("english_text", seen_choices)
        self.assertIn("mojibake", seen_choices["english_text"])
        self.assertNotIn("English words", seen_choices["english_text"])

    def test_c1_stage_uses_fast_native_tour_coc_when_native_provided(self):
        nat = FakeNative([{"ok": True, "ready": True}])
        clk = FakeClock(1.0)
        cfg = {"warmup_s": 0, "specs": [{"key": "whiterun", "command": "coc whiterunorigin", "editor_id": "WhiterunOrigin",
            "form_id": 0x01A27F, "kind": "exterior", "exact": True, "worldspace_form_id": 0x01A26F}]}
        res, ev = {}, {}
        sample_seq = iter([
            {"loaded": True, "cell": {"formId": "000014FF", "isExterior": True, "worldspaceFormId": "0000003C"}},
            {"loaded": True, "cell": {"formId": "0001A27F", "isExterior": True, "worldspaceFormId": "0001A26F"}},
            {"loaded": True, "cell": {"formId": "0001A27F", "isExterior": True, "worldspaceFormId": "0001A26F"}},
        ])
        with mock.patch.object(wq, "_console_visit_hop", side_effect=AssertionError("must use native tour coc")):
            aborted = wq.run_c1_stage(
                res, ev, cfg=cfg, fg=False, sender=FakeSender(), native=nat,
                perf_request=lambda cmd: {"ok": True, "vista_locked": True, "perf_frames": 100, "perf_seconds": 10,
                    "perf_median_fps": 60, "perf_p1_low_fps": 55, "perf_avg_fps": 60, "perf_max_frame_ms": 20},
                capture=lambda _l: {"path": "x.png"}, wait=lambda s: (clk.sleep(s or 0.5), False)[1],
                sample=lambda: next(sample_seq, {"loaded": True, "cell": {"formId": "0001A27F", "isExterior": True, "worldspaceFormId": "0001A26F"}}),
                alive=lambda: True, crash_probe=lambda: None, budget=None,
                finish=lambda *a, **k: True, mark=lambda _e: None, latest_crash=lambda: None,
                clock=clk.now)
        self.assertFalse(aborted)
        self.assertIn("tour coc whiterunorigin", nat.requests)
        self.assertEqual(1, len(res["c1"]["vistas"]))

    def test_mcm_apply_keeps_owner_edits_and_passes_case_insensitive_numeric_readback(self):
        import contextlib, io, modops_mcm as mcm
        put(self.ctx.profile_dir / "modlist.txt", f"+{mcm.MOD_NAME}\n+Synth\n")
        put(self.ctx.mo2 / "mods/Synth/MCM/Config/Synth/settings.ini", "[General]\nbOn=0\nfScale=1.0\nsCap=abc\n")
        with contextlib.redirect_stdout(io.StringIO()):
            mcm.apply(self.ctx.mo2, self.ctx.profile_dir, {"Synth": {"General": {"bOn": 1, "fScale": 1.5, "sCap": "x"}}})
        target = self.ctx.mo2 / "mods" / mcm.MOD_NAME / "MCM/Settings/Synth.ini"
        target.write_text("[general]\nbon=9\nfscale=1.500000\nscap=x\n", encoding="utf-8", newline="\n")
        with contextlib.redirect_stdout(io.StringIO()):
            rep = mcm.apply(self.ctx.mo2, self.ctx.profile_dir, {"Synth": {"General": {"bOn": 2, "fScale": 1.5, "sCap": "y"}}})
        entry = rep["presets"]["Synth"]
        self.assertEqual(("APPLIED", True, [], ["General.bOn"]),
            (entry["outcome"], entry["effective_verified"], rep["blockers"], entry["owner_kept"]))
        self.assertIn("bOn=9", target.read_text(encoding="utf-8"))
        self.assertIn("sCap=y", target.read_text(encoding="utf-8"))

    def test_runtime_tour_dict_with_list_stops_and_local_saves_resolution(self):
        put(self.ctx.profile_dir / "SkyrimPrefs.ini", "[Particles]\niMaxDesired=14000\n")
        put(self.ctx.profile_dir / "settings.ini", "[General]\nlocal_saves=true\n")
        self.assertEqual(self.ctx.profile_dir / "saves", ng.resolve_saves_dir(self.ctx))
        # Runtime tour dict from modops_tour.run() has stops=list, rows=dict, settings=dict
        runtime_tour = {
            "stops": [{"id": "whiterun", "kind": "place"}],
            "rows": {"whiterun": {"status": "DEFECT", "defects": ["ground_hole"], "mods": {"ground_hole": ["TerrainMod"]}}},
            "settings": {"iMaxDesired:Particles": 10000, "fMusicUnDuckingSeconds:Audio": 0, "uLargeRefLODGridSize:General": None},
            "laps": [],
        }
        norm = wq._tour_receipt_for_diag(self.ctx, runtime_tour)
        diag_direct = lg.classify_live_failures({}, tour_receipt=runtime_tour)
        diag_norm = lg.classify_live_failures({}, tour_receipt=norm)
        self.assertIn("tour_visual_defect", diag_direct["failure_classes"])
        self.assertEqual({"mcm_ini_drift", "tour_visual_defect"}, set(diag_norm["failure_classes"]))

    def test_r2_crit01_and_crit02_single_launch_new_game_and_stall_dispatch(self):
        import modops
        # R2-CRIT-01: raw catalogue new_game dict gets resolved active/refs, writes modops-newgame-e3.json from new_game_e3,
        # and subsequent go_ap_cycle returns E3 CURRENT with 0 extra launches.
        ap_mod = self.ctx.mo2 / "mods" / "Alternate Perspective"
        ap_mod.mkdir(parents=True)
        (ap_mod / ng.AP_PLUGIN).write_bytes(b"TES4")
        put(self.ctx.profile_dir / "modlist.txt", "+Alternate Perspective\n")
        put(self.ctx.profile_dir / "plugins.txt", f"*{ng.AP_PLUGIN}\n")
        cat_path = self.base / "catalog.json"
        cat_path.write_text(json.dumps({"schema": "modops.modlist-catalog.v1", "entries": [], "new_game": {"enabled": True, "timeout_seconds": 60}}), encoding="utf-8")
        self.ctx.catalogue = cat_path
        self.ctx._go_report = {"mode": "VERIFY", "startup": {"status": "PASS"}, "ime": {}, "prune": {}}
        self.ctx._go_launch_budget = types.SimpleNamespace(launch_attempts=1, game_pids={4242}, wer_clones=[])
        seen_ng = {}
        def fake_wqa(_ctx, **kw):
            seen_ng["arg"] = kw.get("new_game")
            return {"status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"}, "profile_restored": True,
                    "game_closed": True, "evidence": {}, "attempts": [], "new_game_e3": {"status": "PASS", "reason": "E3_OK"}}
        args = types.SimpleNamespace(save_check=False, _smoke=False, advisor=False, no_advisor=True, launch_timeout=60)
        with mock.patch.object(ng, "resolve_ap_refs", return_value={"menu": ["01000800"], "trigger": ["01000801"]}), \
             mock.patch.object(modops.modops_worldqa, "world_qa", side_effect=fake_wqa), \
             mock.patch.object(modops, "prune"):
            rc = modops.run_one_game_stage(self.ctx, args, [])
        self.assertEqual(0, rc)
        self.assertEqual({"menu": ["01000800"], "trigger": ["01000801"]}, seen_ng["arg"]["refs"])
        self.assertIn(ng.AP_PLUGIN, seen_ng["arg"]["active"])
        rec = json.loads((self.ctx.profile_dir / "modops-newgame-e3.json").read_text(encoding="utf-8"))
        self.assertEqual("PASS", rec["status"])
        self.assertTrue(rec.get("input_fingerprint"))
        # Subsequent go_ap_cycle hits E3 CURRENT without calling run_ap_cycle.
        with mock.patch.object(ng, "run_ap_cycle", side_effect=AssertionError("must be cached E3 CURRENT")):
            ev2 = modops.go_ap_cycle(self.ctx)
        rec2 = json.loads((self.ctx.profile_dir / "modops-newgame-e3.json").read_text(encoding="utf-8"))
        self.assertEqual((True, "PASS"), (rec2.get("cached"), ev2.get("status")))
        # R2-CRIT-02: deterministic pre-menu stalls excluded from relaunch_reason; KDATALOADED_STALL triggers name_crash in run_one_game_stage.
        self.assertIsNone(wq.relaunch_reason({"status": "UNVERIFIED", "reason": "KDATALOADED_STALL", "keys_sent": 0, "game_closed": True,
                                              "stall": {"plugin": "Hang.dll", "message_type": 0}}))
        self.assertIsNone(wq.relaunch_reason({"status": "UNVERIFIED", "reason": "KDATALOADED_STALL", "keys_sent": 0, "game_closed": True,
                                              "stall": {"plugin": "Hang.dll", "source": "SkyLine.log"}}))
        named = []
        with mock.patch.object(modops.modops_worldqa, "world_qa", return_value={"status": "UNVERIFIED", "reason": "KDATALOADED_STALL",
                                                                                "startup": {"status": "UNVERIFIED"}, "profile_restored": True,
                                                                                "game_closed": True, "evidence": {}, "attempts": []}), \
             mock.patch.object(modops, "name_crash", side_effect=lambda _c, _r, w, _t: named.append((w.get("status"), w.get("reason")))):
            rc2 = modops.run_one_game_stage(self.ctx, args, [])
        self.assertEqual((1, [("CRASH", "KDATALOADED_STALL")]), (rc2, named))
        # #158: 60s early-break only fires on pre-kDataLoaded stalls (types 0..7 / SkyLine) when CommunityShaders.log is idle.
        self.assertFalse(wq._early_menu_stall_actionable(self.ctx, {"plugin": "CommunityShaders.dll", "handle": 51}))
        self.assertFalse(wq._early_menu_stall_actionable(self.ctx, {"plugin": "CommunityShaders.dll", "handle": 51, "message_type": 8}))
        self.assertTrue(wq._early_menu_stall_actionable(self.ctx, {"plugin": "BakedGoods.dll", "handle": 25, "message_type": 0}))
        self.assertTrue(wq._early_menu_stall_actionable(self.ctx, {"plugin": "BakedGoods.dll", "source": "SkyLine.log"}))
        cs_log = put(self.ctx.ini / "SKSE/CommunityShaders.log", "[Unified Water] Building disk cache...\n")
        now_t = cs_log.stat().st_mtime
        self.assertFalse(wq._early_menu_stall_actionable(self.ctx, {"plugin": "BakedGoods.dll", "message_type": 0}, now_wall=now_t + 20.0))
        self.assertTrue(wq._early_menu_stall_actionable(self.ctx, {"plugin": "BakedGoods.dll", "message_type": 0}, now_wall=now_t + 65.0))

