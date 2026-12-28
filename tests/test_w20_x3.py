"""W20 track X3: what the live QA can see, prove and survive. Everything runs offline against fakes."""
import contextlib, inspect, json, random, re, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, FakeMO2
import modops, modops_actions_extra as extra, modops_audit, modops_stability as stability, modops_combat_qa as cq, modops_uiqa as ui, modops_worldqa as wq
import test_action_qa as _aq, test_smoke_worldqa as _sw, test_t20_qa as _flow, test_t43_camera_los_texgen_complete as _t43, test_t8a_combat_qa as _t8
CPP = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
said = lambda choice, ok=False, conf=0.9, **kw: {"status": "PASS" if ok else "FAIL", "reason": "VISION_EXPECTED" if ok else "VISION_WRONG_CHOICE", "answer": {"choice": choice, "confidence": conf, "reason": "r", **kw}}
class Frames(unittest.TestCase):
    def test_every_pixel_counts_when_a_frame_shrinks(self):
        rng = random.Random(20)
        for _ in range(15):
            w = rng.randint(1, 23)
            h = rng.randint(1, 17)
            limit = rng.randint(1, 23)
            rgb = rng.randbytes(w * h * 3)
            ow, oh, out = wq._decimate(w, h, rgb, limit)
            step = -(-w // limit)
            self.assertEqual((-(-w // step), -(-h // step), ow * oh * 3), (ow, oh, len(out)))
            for y in range(oh):
                for x in range(ow):
                    for c in range(3):  # an edge block repeats the last row or column
                        block = [rgb[(min(h - 1, y * step + dy) * w + min(w - 1, x * step + dx)) * 3 + c] for dy in range(step) for dx in range(step)]
                        self.assertLess(abs(out[(y * ow + x) * 3 + c] - sum(block) / len(block)), 1.0 + len(block) ** 0.5)
        for v in (0, 77, 255): self.assertEqual(bytes([v]) * (4 * 2 * 3), wq._decimate(12, 6, bytes([v]) * (12 * 6 * 3), 4)[2])
    def test_play_text_is_judged_and_names_the_defect(self):
        for choice, want in (("some_english", "english_or_rawkey"), ("english", "english_or_rawkey"), ("missing", "tofu_glyph"), ("error_notification", "error_notification")):
            seen = []
            v = ui.mod_health_verdict({"path": "f.png"}, context="play_text", judge=lambda p, q, c, e, **kw: (seen.append((q, set(c), e)), said(choice, english_text=["找不到設定檔"]))[1])
            self.assertEqual(((want, ui.MOD_HEALTH_DIAGNOSIS[want], 'all_zh', True),
                ['找不到設定檔'] if want in ('english_or_rawkey', 'error_notification') else None),
                ((v['choice'], v['diagnosis'], seen[0][2], choice in seen[0][1]), v.get('english_text')))
    def test_a_doubted_error_notice_is_looked_at_again_and_two_doubts_count(self):
        doubt = lambda text: {"status": "UNVERIFIED", "choice": "error_notification", "english_text": [text], "screenshot": "a.png"}
        a = "QuickLoot: 找不到設定檔，使用預設設定"
        b = "QuickLoot IE：找不到設定檔，已載入預設值"
        self.assertEqual([([], [a]), ([a, b], []), ([], [a, "鐵製盾牌已裝備"])], [wq.screen_notices(h) for h in ({"x": doubt(a)}, {"x": doubt(a), "y": doubt(b)}, {"x": doubt(a), "y": doubt("鐵製盾牌已裝備")})])
        self.assertEqual(([a], []), wq.screen_notices({"x": dict(doubt(a), status="FAIL")}))
        asked, health = [], {"x": doubt(a), "y": {"status": "PASS", "screenshot": "b.png"}}
        wq.second_look(health, lambda p, *_a, **_k: (asked.append(p), said("error_notification", conf=0.6, english_text=[b]) | {"status": "UNVERIFIED"})[1], None)
        self.assertEqual((["b.png"], [a, b]), (asked, wq.screen_notices(health)[0]))
        v = ui.mod_health_verdict({"path": "f.png"}, context="city_world_hud", judge=lambda p, q, c, e, **kw: said("error_notification" if "error_notification" in c and "english_text" in q else e, english_text=[a]))
        self.assertEqual(("FAIL", [a]), (v["status"], v["english_text"]))
    def test_pictures_nobody_judged_are_named(self):
        import modops_done as done, modops_ready as ready
        ctx = mock.Mock(lang="zh", profile_dir=Path("p"))
        for mode in (None, "DETERMINISTIC_NO_BACKEND"):
            s = {"verify": {"state_hash": "h"}, "advice": {}, "live": False}
            world = {"vision_mode": mode}
            with mock.patch.object(ready, "_receipt", return_value=world), mock.patch.object(ready, "state_hash", return_value="h"), mock.patch.object(done, "_check_status_field", return_value={"status": "DONE"}), mock.patch.object(done, "_object", return_value=world), mock.patch.object(done, "_profile", return_value=Path("p")):
                row = done._check_world_block(mock.Mock(), "world", "c", None)
                blocked = ready._tested_set(ctx, s)
            self.assertEqual((bool(mode),) * 2 + ("", "DONE"), ("畫面沒有經過判讀" in row.get("warning", ""), "畫面沒有經過判讀" in s["advice"].get("tested_set", ""), blocked, row["status"]))
    def test_menu_overlap_needs_both_frames(self):
        kind = "text_overlap"
        def judge_for(bad):
            return lambda path, q, choices, expected, **kw: said(kind) if expected == "screen_ok" and path in bad else said(expected, True)
        run = lambda bad: ui._recheck_verdict({"path": "a"}, {"path": "b"}, lambda f: ui.ui_verdict(f, "inventory", judge=judge_for(bad)))
        self.assertEqual(["PASS", "PASS", "FAIL"], [run(bad)["status"] for bad in ((), ("a",), ("a", "b"))])
        kind = "faded_text"  # an HDR capture cannot prove this one
        self.assertEqual(("PASS", "FADED_TEXT_REPORT_ONLY"), (run(("a", "b"))["status"], run(("a", "b"))["parts"]["screen"]["reason"]))
class Combat(unittest.TestCase):
    def test_a_face_shot_needs_a_visible_face_at_a_sane_distance(self):
        self.assertEqual(("FACE_NOT_FRAMED", None), (lambda r: (r["reason"], r["screenshot"]))(_t8.rows(_t8.run(face_close=True)[0])["face_alvor"]))
        for judge_fn in (cq.judge_face, cq.judge_face_detail):
            self.assertEqual(["UNVERIFIED", "FAIL", "PASS"], [judge_fn("a.png", lambda *a, v=v, **k: v)["status"] for v in (said("unclear"), said("dark"), said("match", True))])
        face = CPP[CPP.index("bool FrameFace("):CPP.index("bool TalkToVillager(")]
        self.assertTrue(face.index("player->DrawWeaponMagicHands(false)") < face.index("subject->EnableAI(false)") < face.index("camera->ForceFirstPerson(); faceCameraActive = true"))
    def test_side_saddle_fails_and_the_question_is_only_for_riders(self):
        asked = []
        judge = lambda p, q, c, e, **kw: (asked.append("side_saddle" in c), said("side_saddle"))[1]
        v = cq.judge_tpose(["m"], judge, None, "mounted")
        cq.judge_tpose(["m"], judge)
        self.assertEqual([True, False], asked)
        base = {k: {"status": "PASS"} for k in ("combat_qa", "perf", "face_discoloration_fix")}
        self.assertEqual("COMBAT_SIDE_SADDLE_DETECTED_MOUNTED", cq.world_gate(base, combat_vision={"tpose-mounted": v}))
    def test_a_rider_is_judged_from_every_side_and_while_getting_on(self):
        ride = lambda *seen, label="mounted": cq.judge_tpose(list("abc")[:len(seen)], lambda p, *a, **k: said(seen["abc".index(p)], seen["abc".index(p)] == "normal"), None, label)
        for seen, want in ((("normal", "side_saddle", "normal"), ("FAIL", "side_saddle")), (("normal", "normal", "unclear"), ("PASS", "normal")), (("unclear",) * 3, ("UNVERIFIED", "unclear"))):
            self.assertEqual(want, (ride(*seen)["status"], ride(*seen)["answer"]["choice"]), seen)
        gate = lambda key, v: cq.world_gate({k: {"status": "PASS"} for k in ("combat_qa", "perf", "face_discoloration_fix")}, combat_vision={key: v})
        self.assertEqual((None, "COMBAT_BROKEN_MOUNT_DETECTED_MOUNTING"), (gate("tpose-mounted", ride(*("unclear",) * 3)), gate("tpose-mounting", ride("broken_mount", label="mounting"))))
        res, world, shots = _t8.run()
        self.assertEqual((1, "combat-mounting.png"), (shots.count("combat-mounting"), cq.tpose_frames(res["frames"])["mounting"]))
        self.assertLess(shots.index("combat-mounting"), shots.index("combat-mounted"))
    def test_a_recovered_draw_is_reported_and_shout_gates(self):
        class Wedged(_t8.World):  # bare fists never draw until a sword was taken in hand
            def request(self, command, **kw):
                if command == "combat_weapon_unarmed" and self.calls.count(command) == 0: self.wedged = True
                if command == "combat_weapon_1h": self.wedged = False
                if getattr(self, "wedged", False): self.s["weapon_drawn"] = False
                return dict(super().request(command, **kw), **({"weapon_drawn": False, "weapon_state": 1} if getattr(self, "wedged", False) else {}))
        clock = _t8.Clock()
        world = Wedged(clock)
        row = _t8.rows(cq.run_combat(world, world, capture=lambda l: {"path": l}, health_check=lambda: None, window_state=lambda: {"hung": False}, clock=clock.monotonic, sleep=clock.sleep))["unarmed"]
        self.assertEqual(("PASS", True, 1), (row["status"], row["draw_recovered"], row["draw_stuck"][0]["weapon_state"]), row)
        self.assertNotIn("draw_recovered", _t8.rows(_t8.run()[0])["unarmed"])
        self.assertEqual("COMBAT_ROW_SHOUT_CAST_SHOUT_NOT_CAST_NO_EVIDENCE", _t8.run(shout_cd=True, shout_stagger=True)[0]["reason"])
        self.assertTrue("GetCurrentShout()" not in CPP and "currentShout =" not in CPP and "SelectedPower(player) == QAShout()" in CPP)
    def test_a_nocked_arrow_is_not_a_shot(self):
        for released, want in ((False, "UNVERIFIED"), (True, "PASS")):
            native = _flow.ActionsExtraFakeNative()
            sender = _flow.ActionsExtraFakeSender(native)
            def button(name, ms=80, during=None, **kw):
                native.state["attack_state"] = 8 if name == "left" else 0
                native.state["casting_healing"] = name == "right"
                if during: during()
                native.state.update(attack_state=12 if released and name == "left" else 0, casting_healing=False)
            sender.button = button
            res = extra.run_extra(sender, native, lambda l: {"path": l}, health_check=lambda: False, window_state=lambda: {"hung": False}, sleep=lambda _s: None)
            self.assertEqual(want, next(g["status"] for g in res["groups"] if g["name"] == "bow_shot"))
    def test_jump_is_proven_and_a_lost_press_is_repeated(self):
        real = _aq.Sender.key
        for lost, want in ((0, ("PASS", 1)), (1, ("PASS", 2)), (9, ("UNVERIFIED", 3))):
            presses = []
            def key(sender, name, ms=80, *, during=None):
                before = sender.bridge.state.get("jump_events", 0)
                real(sender, name, ms, during=during)
                if name == "Space" and len(presses) < lost: sender.bridge.state["jump_events"] = before
                if name == "Space": presses.append(1)
            with mock.patch.object(_aq.Sender, "key", key): res = _aq.ActionQAOffline().run_actions()[0]
            row = next(g for g in res["groups"] if g["name"] == "jump_sprint")
            self.assertEqual(want, (res["status"], row["jump_presses"]), res["reason"])
            if lost == 9: self.assertEqual("JUMP_NOT_OBSERVED", row["reason"])

    def test_no_input_while_the_player_still_falls_onto_the_spot(self):
        pressed = []
        class Falling(_t43.LosBridge):
            await_state = _aq.PollingBridge.await_state
            def request(self, command, **kw):
                z = self.state["pos_z"] = -100.0 if command == "spot" else max(-178.0, self.state.get("pos_z", -178.0) - 25.0)
                return dict(super().request(command, **kw), pos_z=z)
        real = _aq.Sender.key
        run = wq.run_action_qa
        key = lambda sender, name, ms=80, *, during=None: (pressed.append(sender.bridge.state["pos_z"]), real(sender, name, ms, during=during))[1]
        with mock.patch.object(_aq.Sender, "key", key), mock.patch.object(wq, "run_action_qa", lambda *a, **k: run(*a, place_spot=True, pin_camera=True, **k)): res = _aq.ActionQAOffline().run_actions(bridge_factory=Falling)[0]
        self.assertEqual(("PASS", {-178.0}), (res["status"], set(pressed)), res["reason"])
class OptionalMenusNative(_flow.FakeNative):
    open_now = None
    def request(self, command, **kw):
        if command in ("talk", "craft"): self.open_now = {"talk": "dialogue", "craft": "crafting"}[command]
        reply = super().request(command, **kw)
        return {**reply, **{f"{k}_menu_open": self.open_now == k for k in ui.MENU_OPTIONAL}}
class OptionalMenusSender(_flow.FakeSender):
    def key(self, name, hold_ms=80):
        if name == "T": self.native.open_now = "wait"
        elif (name, self.native.open_now) in (("Escape", "wait"), ("Escape", "crafting"), ("Tab", "dialogue")):
            self.native.open_now = None
            self.keys.append(name)
            return
        super().key(name, hold_ms)
class Menus(unittest.TestCase):
    def flow(self, judge=None, native=None, sender=None, **kw):
        native, sender = native or _flow.FakeNative(), sender or _flow.FakeSender()
        sender.native = native
        def ok(path, q, choices, expected, **k):
            if expected == "mcm_selected": native.mcm_mode = True
            return (judge and judge(path, expected)) or said(expected, True)
        return ui.run_ui_checks(sender, native, lambda l: {"path": f"x/{l}.png"}, judge=ok, health_check=lambda: False, sleep=lambda _s: None, **kw)
    def test_dialogue_crafting_and_wait_are_judged_but_only_a_defect_gates(self):
        status = lambda r: {c["name"]: c["status"] for c in r["checks"] if c["name"] in ui.MENU_OPTIONAL}
        away = self.flow()
        self.assertEqual((('PASS', {k: 'UNVERIFIED' for k in ui.MENU_OPTIONAL}), ui.MENU_OPTIONAL),
            ((away['status'], status(away)), {r['name'] for r in away['report_only']}))
        good = self.flow(native=OptionalMenusNative(), sender=OptionalMenusSender())
        self.assertEqual(("PASS", {k: "PASS" for k in ui.MENU_OPTIONAL}), (good["status"], status(good)))
        bad = self.flow(judge=lambda path, exp: said("english") if exp == "all_zh" and "dialogue" in path else None, native=OptionalMenusNative(), sender=OptionalMenusSender())
        self.assertEqual(("UNVERIFIED", ["dialogue"]), (bad["status"], bad["missing"]))
    def test_a_late_or_stuck_optional_menu_costs_only_its_own_row(self):
        class Late(OptionalMenusNative):  # the dialogue opens long after its polls ended
            reads = 0
            def request(self, command, **kw):
                if command == "talk": self.reads = 40
                reply = super().request(command, **kw)
                self.reads -= self.reads > 0
                return {**reply, "dialogue_menu_open": reply["dialogue_menu_open"] and self.reads == 0}
        class DeafTab(OptionalMenusSender):  # only Escape closes the dialogue
            def key(self, name, hold_ms=80):
                if name == "Escape" and self.native.open_now == "dialogue": self.native.open_now = None
                elif (name, self.native.open_now) != ("Tab", "dialogue"): super().key(name, hold_ms)
        for native, sender, dialogue in ((Late(), OptionalMenusSender(), "UNVERIFIED"), (OptionalMenusNative(), DeafTab(), "PASS")):
            res = self.flow(native=native, sender=sender)
            got = {c["name"]: c["status"] for c in res["checks"]}
            self.assertEqual(("PASS", dialogue, "PASS", None), (res["status"], got["dialogue"], got["crafting"], native.open_now), res["reason"])
    def test_two_doubting_models_and_a_page_without_options(self):
        doubt = {"status": "UNVERIFIED", "reason": "VISION_MODELS_DISAGREE", "answer": {"choice": "screen_ok", "confidence": 0.9}}
        run = lambda bad: ui._recheck_verdict({"path": "a"}, {"path": "b"}, lambda f: ui.ui_verdict(f, "journal", judge=lambda p, q, c, e, **kw: doubt if p in bad and e == "screen_ok" else said(e, True)))
        self.assertEqual([("PASS", "VISION_EXPECTED"), ("UNVERIFIED", "VISION_MODELS_DISAGREE")], [(run(b)["status"], run(b)["reason"]) for b in (("a",), ("a", "b"))])
        title = ui.ui_verdict({"path": "a"}, "mcm_page", judge=lambda p, q, c, e, **kw: said("no_options") if "no_options" in c else said(e, True))
        self.assertEqual(("PASS", True, False), (title["status"], ui._may_use_next_page(title), "no_options" in ui.question_parts("journal")[0][2]))  # a next page with options is looked at first
    def test_the_mcm_page_changes_every_run_and_an_english_one_is_checked_again(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ui, "MCM_ROW_LIMIT", 4):
            rows = []
            bad = {2}
            for _ in range(ui.MCM_ROW_LIMIT + 3):
                sender = _flow.FakeSender()
                res = self.flow(judge=lambda path, exp: said("some_english", english_text=["Enable"]) if exp == "all_zh" and "mcm_page" in path and len(rows) + 1 in bad else None, sender=sender, phase="mcm", profile_dir=tmp)
                rows.append(next(n["row"] for n in res["navigation"] if n["step"] == "mcm-row"))
                self.assertEqual(rows[-1] + 6, sender.keys.count("Down"))  # five more reach the MCM entry, one looks for a next page
                (Path(tmp) / "modops-world.json").write_text(json.dumps({"ui_qa": res}), encoding="utf-8")
            self.assertEqual([1, 2, 2, *range(3, ui.MCM_ROW_LIMIT + 1), 1, 2], rows)
class Launch(_sw.ProbeFlowSmoke):
    def test_mo2_opened_at_any_moment_before_the_start_stops_the_launch(self):
        for opened_at, claims, stage in ((1, 0, "setup"), (2, 1, "setup"), (3, 2, "loading")):  # before the GPU wait, during it, while the QA profile is prepared
            looks = []
            later = type("Later", (), {"__bool__": lambda _s: looks.append(1) or len(looks) >= opened_at})()
            with mock.patch.object(modops, "game_launch_claim") as claim: res, _ = self.run_probe(pids=lambda: {4242}, mo2_busy=later)
            self.assertEqual(("UNVERIFIED", "MO2_ALREADY_RUNNING", stage, [], claims), (res["status"], res["reason"], res["stage"], self.launches, claim.call_count))
            self.assert_inis_restored()
    def test_the_qa_plugin_is_armed_by_the_qa_launch_alone(self):
        extra_env = []
        env = type("Env", (dict,), {"__or__": lambda s, o: extra_env.append(o) or dict(s)})
        with mock.patch.object(wq, "game_launch_env", return_value=env()): res, _ = self.run_probe(pids=lambda: {4242}, calibrated=True)
        self.assertEqual([{"DBW_QA": "1"}], extra_env)
        self.assertEqual(modops_audit.receipt_state_hash(self.ctx.profile_dir.parents[1], self.ctx.profile_dir.name), res["state_hash"])  # the owner's set, without the QA mod
        self.assertTrue(res["state_hash"])
        load = CPP[CPP.index("SKSEPluginLoad("):]
        self.assertTrue(load.index('GetEnvironmentVariableA("DBW_QA"') < load.index("return true;") < load.index("RegisterListener(OnMessage)"))
        self.assertFalse([p.name for p in (ROOT / "tools").glob("*.py") if p.name != "modops_worldqa.py" and "DBW_QA" in p.read_text(encoding="utf-8")])
    def test_verdicts_wait_for_the_closed_game_and_keep_their_rank(self):
        bad_view = lambda g, **kw: {"status": "FAIL", "reason": "VISION_WRONG_CHOICE"}
        for visit_reason, status, want, second in ((None, None, ("UNVERIFIED", "VISUAL_OR_ACTION_QA_UNVERIFIED"), None), ("VISIT_DUNGEON_PITCH_BLACK", "UNVERIFIED", ("UNVERIFIED", "VISUAL_OR_ACTION_QA_UNVERIFIED"), ["VISIT_DUNGEON_PITCH_BLACK"]), ("PROCESS_EXIT", None, ("CRASH", "PROCESS_EXIT"), ["VISUAL_OR_ACTION_QA_UNVERIFIED"])):
            seen = []
            def stage(res, evidence, *, finish, **kw):
                seen.append("camera_qa" in res)
                return finish(visit_reason, status=status) if visit_reason else False
            res = self._visual_run(camera_verdict=bad_view, ui_phases=True, extra_patches=[mock.patch.object(wq, "run_visits_stage", side_effect=stage), mock.patch.object(cq, "world_gate", return_value=None), mock.patch("modops_autodebug.collect", return_value={"probable_mod": "unknown"})], run_kwargs={"screenshots_override": True})
            self.assertEqual((want, second, [False]), ((res["status"], res["reason"]), res.get("secondary_reasons"), seen))

    def test_a_session_leaves_the_owners_saves_as_they_were(self):
        import os
        formal, own = Path(self.ctx.ini) / "Saves", {"Save1.ess": b"one", "Autosave1.ess": b"auto"}
        formal.mkdir(parents=True, exist_ok=True)
        for i, (name, data) in enumerate(own.items()): ((formal / name).write_bytes(data), os.utime(formal / name, (1e9 + i, 1e9 + i)))
        backup, running = modops.backup_saves(self.ctx), [False]
        def play(self_note, lose_backup=False):
            with wq.SessionSaves(self.ctx, self_note):  # an autosave mod adds one, overwrites one and pushes one out
                for name in ("Autosave2.ess", "Autosave2.skse", "Autosave1.ess"): (formal / name).write_bytes(b"test character")
                (formal / "Save1.ess").unlink(missing_ok=True)
                if lose_backup: __import__("shutil").rmtree(backup)
        with mock.patch("modops_stability.skyrim_pids", side_effect=lambda: {7} if running[0] else set()):
            for lost in (False, True):
                play(note := {}, lost)
                if not lost: self.assertEqual(own, {p.name: p.read_bytes() for p in formal.iterdir()})
                self.assertEqual({"removed": ["Autosave2.ess", "Autosave2.skse"], "restored": [], "lost": ["Autosave1.ess", "Save1.ess"]} if lost else {"removed": ["Autosave2.ess", "Autosave2.skse"], "restored": ["Autosave1.ess", "Save1.ess"], "lost": []}, note["session_saves"])
            running[0] = True  # never touch saves under a running game
            play(note := {})
            self.assertEqual(({"skipped": "SKYRIM_RUNNING"}, True), (note["session_saves"], (formal / "Autosave2.ess").is_file()))
        made = Path(self.ctx.ini) / "Saves" / "AutosaveX.ess"
        with mock.patch.object(stability, "skyrim_pids", return_value=set()), mock.patch.object(wq, "_run", side_effect=lambda ctx, st, res, *, leave_qa, **k: (made.write_bytes(b"x"), leave_qa(), res.update(status="PASS", game_closed=True))), mock.patch.object(wq, "ensure_qa_mod", return_value={}):
            (self.ctx.profile_dir / "modlist.txt").write_bytes(b"+A\n")
            self.assertEqual((["AutosaveX.ess"], False), (wq.live_world_probe(self.ctx)["evidence"]["session_saves"]["removed"], made.exists()))
            with mock.patch.object(wq, "SessionSaves", side_effect=lambda _c, note: contextlib.nullcontext(note.update(session_saves={"lost": ["Save1.ess"]}))): res = wq.live_world_probe(self.ctx)
            self.assertEqual(("UNVERIFIED", "OWNER_SAVE_NOT_RESTORED", False), (res["status"], res["reason"], res["verified"]))
        self.assertIn("modops_worldqa.SessionSaves(ctx, launch_rec)", inspect.getsource(modops.go_ap_cycle))
    def test_an_error_notice_on_screen_fails_an_otherwise_clean_session(self):
        for notices, want in (([], "PASS"), (["找不到設定檔"], "UNVERIFIED")):
            calm = [mock.patch.object(wq, "screen_notices", return_value=(notices, [])), mock.patch.object(wq, "run_visits_stage", return_value=False), mock.patch.object(cq, "world_gate", return_value=None)]
            res = self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"}, ui_phases=True, extra_patches=calm)
            self.assertEqual((want, notices), (res["status"], res["screen_notices"]), res["reason"])
            if notices: self.assertEqual(("ERROR_NOTICE_ON_SCREEN", "找不到設定檔"), (res["reason"], res["error"]))
    def test_the_profile_is_the_owners_again_before_any_picture_is_judged(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        def judge(*_a, **_k):
            clean = modlist.read_bytes() != self.launch_lists["modlist.txt"]
            if clean: modlist.write_bytes(b"+Owner\n")  # MO2 opened during the judging writes its own list
            return {"status": "PASS", "restored": clean}
        with mock.patch.object(wq, "settle_vision_jobs", side_effect=lambda jobs, deadline: {k: judge() for k in jobs}): res = self._visual_run(camera_verdict=lambda g, **kw: {"status": "PASS"})
        self.assertEqual((True, True, b"+Owner\n"), (res["camera_qa"]["third_person"]["restored"], res["profile_restored"], modlist.read_bytes()))
for _name in [n for n in dir(_sw.ProbeFlowSmoke) if n.startswith("test_")]: setattr(Launch, _name, None)  # they run in their own module
class Relaunch(FakeMO2, unittest.TestCase):
    def play(self, *results):
        runs, budget = [], mock.Mock(allow_retry=mock.Mock())
        self.ctx._go_launch_budget, self.ctx.profile_dir = budget, self.ctx.profile_dir
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(modops, "game_save_backup"), mock.patch.object(wq, "live_world_probe", side_effect=lambda *a, **k: runs.append(1) or {"evidence": {}, "game_closed": True, **results[len(runs) - 1]}): return wq.world_qa(self.ctx), len(runs)
    def test_only_a_qa_tool_failure_gets_one_relaunch(self):
        ok, flaky = {"status": "PASS", "reason": "WORLD_PASS"}, ("ACTION_QA_NATIVE_STATE_UNVERIFIED", "SAVE_CHECK_SAVE_INPUT_CONSOLE_LEFT_OPEN", "SAVE_CHECK_PRE_SAVE_STATE_UNVERIFIED", "QA_PLAYER_RESTORE_UNVERIFIED", "COMBAT_QA_COMBAT_ROW_LIGHT_ATTACK_NativeQAError:NATIVE_REPLY_TIMEOUT")
        for reason in flaky:
            res, n = self.play({"status": "UNVERIFIED", "reason": reason}, ok)
            self.assertEqual((2, "PASS", [reason, "WORLD_PASS"], f"重試後通過（第一次：{reason}）"), (n, res["status"], [a["reason"] for a in res["attempts"]], res["retried"]))
        self.assertEqual((2, None), (self.play(*[{"status": "UNVERIFIED", "reason": flaky[0]}] * 2)[1], self.play(*[{"status": "UNVERIFIED", "reason": flaky[0]}] * 2)[0].get("retried")))
        for bad in ({"reason": "PROCESS_EXIT", "status": "CRASH"}, {"reason": flaky[0], "crash": {"log": "x"}}, {"reason": flaky[0], "game_closed": False}, {"reason": flaky[0], "blocking_defects": [{"code": "RENDER_ARTIFACT"}]}, {"reason": flaky[0], "secondary_reasons": ["VISUAL_DEFECT_CONFIRMED"]},
                    {"reason": "VISUAL_OR_ACTION_QA_UNVERIFIED"}, {"reason": "ERROR_NOTICE_ON_SCREEN"}, {"reason": flaky[4] + ";PERF_MEDIAN_FPS_BELOW_30"}, {"reason": "COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD"}):
            self.assertEqual(1, self.play({"status": "UNVERIFIED", **bad}, ok)[1], bad)
    def test_a_defect_of_the_first_session_forbids_the_relaunch(self):
        flaky = {"status": "UNVERIFIED", "reason": "QA_PLAYER_RESTORE_UNVERIFIED"}
        ok = {"status": "PASS", "reason": "WORLD_PASS"}
        bad = {"status": "FAIL"}
        for seen in ({"camera_qa": {"block": bad}}, {"combat_vision": {"tpose-mounted": bad}}, {"mod_health": {"text-final": dict(bad, choice="error_notification")}}, {"main_menu_qa": bad}, {"perf": bad}, {"ui_qa": {"checks": [dict(bad, name="map")]}},
                     {"combat_qa": {"groups": [dict(bad, name="tk_dodge", reason="X")]}}, {"log_gates": {"blockers": ["PAPYRUS"]}}, {"process_exit": {"classification": "hang"}}):
            self.assertEqual(1, self.play({**flaky, **seen}, ok)[1], seen)
        first = {**flaky, "mod_health": {"final": {"status": "PASS"}, "x": {"status": "TRANSIENT"}}, "combat_qa": {"groups": [dict(bad, name="shout_cast", reason="SHOUT_NOT_CAST_NO_EVIDENCE")]}}
        res, n = self.play(first, ok)
        self.assertEqual((2, first["mod_health"], first["combat_qa"]), (n, res["attempts"][0]["mod_health"], res["attempts"][0]["combat_qa"]))
        self.assertEqual([2, 2], [self.play({"status": "UNVERIFIED", "reason": r}, ok)[1] for r in ("ACTION_QA_JUMP_NOT_OBSERVED", "COMBAT_QA_COMBAT_ROW_SHOUT_CAST_SHOUT_NOT_CAST_NO_EVIDENCE")])
    def test_console_history_keeps_the_newest_lines_without_the_qa_commands(self):
        path = Path(self.ctx.ini) / "SkyrimConsoleHistory.txt"
        for old in (b"tgm\r\nhelp iron\r\n", None):
            path.write_bytes(old) if old else path.unlink(missing_ok=True)
            wq.ConsoleHistory(path).__enter__()  # this run is killed; later the owner types a command in the game
            path.write_bytes((old or b"").removeprefix(b"tgm\r\n") + b"coc riverwood\r\nsave modopsqasavecheck\r\ncoc whiterunorigin\r\nplayer.additem f 5\r\n")
            with wq.ConsoleHistory(path): path.write_bytes(path.read_bytes() + b"load modopsqasavecheck\r\n")
            self.assertEqual(((old or b"") + b"player.additem f 5\r\n", []), (path.read_bytes(), [p.name for p in path.parent.glob("SkyrimConsoleHistory.txt.*")]))
    def test_replies_of_killed_runs_are_removed(self):
        (folder := Path(self.ctx.ini) / "SKSE").mkdir(parents=True, exist_ok=True)
        for name in ("ModOpsQACoc-1.reply." + "a" * 32, "ModOpsQACoc-1.request", "ModOpsQACoc.log", "Other-1.reply"): (folder / name).write_text("{}", encoding="utf-8")
        self.assertEqual(([], ['ModOpsQACoc.log', 'Other-1.reply']),
            (wq.NativeQAControl(self.ctx, 77).cleanup(), sorted((p.name for p in folder.iterdir()))))
    def test_every_native_command_of_the_toolkit_is_known_to_the_plugin(self):
        listed = set(re.findall(r'command != "(\w+)"', CPP[CPP.index("void PostControl()"):]))
        self.assertEqual(wq.NativeQAControl.COMMANDS, listed - {"tour"})  # the tour checks its own line
