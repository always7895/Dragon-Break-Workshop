"""Run-24 screenshot regression and bounded refusal recovery; no game/input/network."""
import copy, hashlib, json, struct, unittest, zlib
from pathlib import Path
from unittest import mock
import test_save_load_check as helpers, modops_worldqa as wq
FIXTURE = Path(__file__).parent / "fixtures/save_refused/run24-after-enter.json"
refused_frame = lambda: json.loads(FIXTURE.read_text(encoding="utf-8"))
def clear_frame(label, **kwargs):
    frame = helpers.sample_frame(label, **kwargs)
    frame["image"]["qa_menu_regions"] = {"modal": [60] * 384, "notification": [60] * 240, "modal_dark_fraction": 0, "modal_light_fraction": 1, "modal_contrast": 0}
    return frame
class SaveRefusedOffline(unittest.TestCase):
    def setUp(self):
        self.case = helpers.SaveLoadOffline()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
    def recovery_capture(self, *, persistent=False, refuse_after_enter=False):
        c, modal = self.case, {"active": not refuse_after_enter, "dismissed": False}
        orig_key = c.sender.key
        def key(name, hold_ms=80):
            if name == "Escape":
                c.sender.guard()
                c.sender.sent += 1
                c.sender.keys.append(name)
                c.sender.in_console = False
            elif name == "Enter" and not c.sender.in_console and modal["active"]:
                c.sender.guard()
                c.sender.sent += 1
                c.sender.keys.append(name)
                modal["dismissed"], modal["active"] = True, persistent
            else:
                orig_key(name, hold_ms)
                if name == "Enter" and refuse_after_enter and not modal["dismissed"]:
                    modal["active"] = True
        c.sender.key = key
        def capture(label):
            if label == "save-check-before-load":
                c.sender.ready_for_load = True
            frame = clear_frame(label.removeprefix("retry-"), console=c.sender.in_console)
            if modal["active"]:
                frame["image"]["qa_menu_regions"] = copy.deepcopy(refused_frame()["image"]["qa_menu_regions"])
            return frame
        return capture
    def test_fixtures_and_pre_save_state_guards(self):
        frame = refused_frame()
        self.assertEqual(frame["preview_sha256"], hashlib.sha256(FIXTURE.with_name("run24-after-enter.png").read_bytes()).hexdigest())
        proof = wq.save_refusal_proof(frame)
        self.assertTrue(proof["known_modal"] and proof["cannot_save_notification"] and proof["blocked"] and not wq.save_refusal_proof(clear_frame("clean"))["blocked"])
        data, pos, comp = FIXTURE.with_name("run24-after-enter.png").read_bytes(), 8, b""
        while pos < len(data):
            size = struct.unpack_from(">I", data, pos)[0]
            tag, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + size]
            if tag == b"IHDR":
                w, h, d, col, *_ = struct.unpack(">IIBBBBB", body)
                self.assertEqual((8, 2), (d, col))
            if tag == b"IDAT":
                comp += body
            pos += size + 12
        raw = zlib.decompress(comp)
        stride = w * 3 + 1
        self.assertTrue(all(raw[y * stride] == 0 for y in range(h)))
        rgb = b"".join(raw[y * stride + 1:(y + 1) * stride] for y in range(h))
        self.assertTrue(wq.save_refusal_proof({"path": str(FIXTURE.with_suffix(".png")), "image": wq.frame_metrics(w, h, rgb)})["modal"])
        tp = wq.save_refusal_proof(json.loads(FIXTURE.with_name("run24-typed.json").read_text()))
        self.assertTrue(tp["known_modal"] and not tp["cannot_save_notification"])
        from test_action_qa import ready
        for key in ("in_combat", "equipment_restored"):
            with self.subTest(key=key):
                st = dict(ready(), equipment_restored=True)
                st[key] = key == "in_combat"
                self.assertEqual(("PRE_SAVE_STATE_UNVERIFIED", [], []), (self.case.run_check(pre_save_state=lambda: st)["reason"], self.case.sender.commands, self.case.sender.keys))
        res_to = self.case.run_check(pre_save_state=lambda: (_ for _ in ()).throw(wq.NativeQAError("NATIVE_REPLY_TIMEOUT")))
        self.assertEqual(("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED", []), (res_to["status"], res_to["reason"], self.case.sender.commands))
        restored = dict(ready(), restored=True, equipment_restored=True, protected=False, original_protected=False, tutorials_disabled=False, original_tutorials=True)
        for field, val in (("restored", False), ("equipment_restored", False), ("protected", True), ("original_protected", None), ("tutorials_disabled", True), ("original_tutorials", None), ("in_combat", True), ("menu_blocked", True), ("bindings_standard", False)):
            with self.subTest(field=field):
                self.assertEqual(("PRE_SAVE_STATE_UNVERIFIED", []), (self.case.run_check(pre_save_state=lambda: dict(restored, **{field: val}), pre_save_restored=True)["reason"], self.case.sender.commands))
        self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED"), (lambda o: (o["status"], o["reason"]))(self.case.run_check(pre_save_state=lambda: restored, pre_save_restored=True)))
        self.setUp()
        self.case.capture, calls = self.recovery_capture(), []
        res_c = self.case.run_check(pre_save_state=lambda: (calls.append(1), dict(ready(), equipment_restored=True, in_combat=len(calls) > 1))[1])
        self.assertEqual(("PRE_SAVE_STATE_UNVERIFIED", 2, 1, []), (res_c["reason"], len(calls), len(res_c["commands"]["save_attempts"]), self.case.sender.commands))
    def test_console_pair_escape_and_dismissal_boundaries(self):
        frames, c = json.loads(FIXTURE.with_name("run24-console.json").read_text()), self.case
        for entered in (False, True):
            with self.subTest(after_enter=entered):
                before, closed = frames["before"], frames["closed"] if entered else frames["before"]
                self.assertFalse(wq._postload_console_panel_proof(closed)["closed"])
                cmd = {"enter_sent": entered, "refusal_frame": before, "save_refusal": wq.save_refusal_proof(before), "after_enter_console_proof": {"open": True}, "console_reference": {"before": before["image"], "open": frames["open"]["image"]}}
                clear = copy.deepcopy(closed)
                clear["image"]["qa_menu_regions"] = clear_frame("clear")["image"]["qa_menu_regions"]
                res = wq.dismiss_save_refusal(c.sender, cmd, lambda l: copy.deepcopy(frames["open"] if l.endswith("before-console-close") else (closed if l.endswith("before-dismiss") else clear)), c.clock.sleep, dict(c.closed_world_reference(), frame=before))
                self.assertEqual((True, ["Escape", "Enter"] if entered else ["Enter"], True), (res["closed"], res["keys"], res["console_closed_before_dismissal"]["closed"]))
        cmd2 = {"enter_sent": True, "refusal_frame": frames["before"], "save_refusal": wq.save_refusal_proof(frames["before"]), "after_enter_console_proof": {"open": True}, "console_reference": {"before": frames["before"]["image"], "open": frames["open"]["image"]}}
        for fkey, exp_keys in (("open", ["Escape"]), ("closed", [])):
            r = wq.dismiss_save_refusal(c.sender, cmd2, lambda _: copy.deepcopy(frames[fkey]), c.clock.sleep)
            self.assertEqual((False, exp_keys), (r["closed"], r["keys"]))
        self.setUp()
        c = self.case
        cmd3 = wq.send_guarded_console_command(c.sender, "save " + wq.QA_SAVE_NAME, capture=lambda _: refused_frame(), closed_world_reference=c.closed_world_reference(), sleep=c.clock.sleep)
        self.assertEqual(("SAVE_REFUSED_BY_GAME", []), (cmd3["reason"], c.sender.keys))
        with mock.patch.object(wq.time, "sleep", c.clock.sleep):
            p = wq.protect_qa_player(c.sender, clear_frame("arrival"), lambda l: clear_frame(l, console=c.sender.in_console))
        self.assertEqual(("REFUSED", [], False, []), (p["status"], c.sender.commands, c.sender.in_console, c.sender.keys))
        self.assertRaises(ValueError, lambda: wq.send_guarded_console_command(c.sender, "tgm", capture=lambda l: clear_frame(l), closed_world_reference=c.closed_world_reference(), sleep=c.clock.sleep))
        self.assertEqual([], c.sender.keys)
        codes, names = [], {v: k for k, v in wq.SCAN.items()}
        sender = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=lambda code, up: (codes.append((code, up)), None if up else c.sender.key(names[code]))[0], sleep=c.clock.sleep)
        with mock.patch.object(wq.time, "sleep", c.clock.sleep):
            out = wq.protect_qa_player(sender, clear_frame("arrival"), lambda l: clear_frame(l, console=c.sender.in_console))
        self.assertEqual(("REFUSED", [], []), (out["status"], c.sender.commands, codes))
        sender.key("Escape")
        self.assertEqual((0x01, True), codes[-1])
        c.ctx.play = True
        with mock.patch.object(wq, "_stability", side_effect=AssertionError("PLAY must not launch QA")):
            self.assertEqual("QA_ONLY_VERIFY", wq.live_world_probe(c.ctx)["reason"])
        for label, setup, check_fn in ( ("empty_ref", lambda: setattr(self.case, "capture", self.recovery_capture()), lambda: self.assertEqual(("SAVE_REFUSED_BY_GAME", []), (lambda r: (r["reason"], self.case.sender.keys))(self.case.run_check(closed_world_reference={})))), ("pass_retry", lambda: setattr(self.case, "capture", self.recovery_capture()), lambda: self.assertEqual(("PASS", True, ["Enter"], 2, ["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME]), (lambda r: (r["status"], r["save_refusal_dismissal"]["closed"], r["save_refusal_dismissal"]["keys"], len(r["commands"]["save_attempts"]), self.case.sender.commands))(self.case.run_check()))), ("budget_ask", lambda: setattr(self.case, "capture", self.recovery_capture()), lambda: self.assertEqual(("UNVERIFIED", wq.NATIVE_SESSION_BUDGET, [1], [], 1), (lambda a: (lambda r: (r["status"], r["reason"], a, self.case.sender.commands, len(r["commands"]["save_attempts"])))(self.case.run_check(second_attempt_fits=lambda: a.append(1) or False)))([]))), ("budget_ok", lambda: setattr(self.case, "capture", self.recovery_capture()), lambda: self.assertEqual(("PASS", 2), (lambda r: (r["status"], len(r["commands"]["save_attempts"])))(self.case.run_check(second_attempt_fits=lambda: True)))), ("persistent", lambda: setattr(self.case, "capture", self.recovery_capture(persistent=True)), lambda: self.assertEqual(("UNVERIFIED", "SAVE_REFUSED_BY_GAME", [], ["Enter"]), (lambda r: (r["status"], r["reason"], self.case.sender.commands, self.case.sender.keys))(self.case.run_check()))), ("no_signal", lambda: setattr(self.case, "capture", self.recovery_capture()), lambda: self.assertTrue((lambda r: r["status"] != "PASS" and len(r["commands"]["save_attempts"]) == 2)(self.case.run_check(signal=False)))), ):
            with self.subTest(case=label):
                self.setUp()
                setup()
                check_fn()
        self.setUp()
        c = self.case
        c.sender.make_save = False
        cap4 = self.recovery_capture(refuse_after_enter=True)
        c.capture = lambda l: (setattr(c.sender, "make_save", True) if l == "save-refusal-closed-confirmed" else None, cap4(l))[1]
        r4 = c.run_check()
        self.assertEqual(("PASS", ["Escape", "Enter"], 2), (r4["status"], r4["save_refusal_dismissal"]["keys"], c.sender.commands.count("save " + wq.QA_SAVE_NAME)))
        self.setUp()
        c = self.case
        cap7 = self.recovery_capture()
        c.capture = lambda l: (setattr(c.sender, "lose_at", "after_open") if l == "save-refusal-closed-confirmed" else None, cap7(l))[1]
        r7 = c.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_REFUSED_BY_GAME", [], 2), (r7["status"], r7["reason"], c.sender.commands, len(r7["commands"]["save_attempts"])))
        self.setUp()
        c = self.case
        nf = clear_frame("notification")
        nf["image"]["qa_menu_regions"]["notification"] = refused_frame()["image"]["qa_menu_regions"]["notification"]
        c.capture = lambda l: nf
        self.assertEqual(("SAVE_REFUSED_BY_GAME", []), (c.run_check()["reason"], c.sender.keys))
        uf = clear_frame("unknown-menu")
        uf["image"]["qa_menu_regions"].update(modal=[1] * 384, modal_dark_fraction=1, modal_light_fraction=0.05, modal_contrast=30)
        c.capture = lambda l: uf
        self.assertEqual(("SAVE_REFUSED_BY_GAME", []), (c.run_check()["reason"], c.sender.keys))
        for bad_mode in ("empty_modal", "rev_grid"):
            self.setUp()
            c = self.case
            cap = self.recovery_capture()
            def wrap(l, _cap=cap, _m=bad_mode):
                f = _cap(l)
                if l.startswith("save-refusal-closed"):
                    if _m == "empty_modal":
                        f["image"]["qa_menu_regions"] = {"modal": []}
                    else:
                        f["image"]["grid"] = list(reversed(f["image"]["grid"]))
                return f
            c.capture = wrap
            r = c.run_check()
            self.assertEqual(("SAVE_REFUSED_BY_GAME", []), (r["reason"], c.sender.commands))
            if bad_mode == "empty_modal":
                self.assertEqual(["Enter"], c.sender.keys)
    def test_c14_pre_save_redraw_restores_equipment_or_fails_closed(self):
        import inspect, textwrap, time as _time
        from test_action_qa import ready
        self.assertEqual(90.0, inspect.signature(wq.await_go_skyrim_close).parameters["timeout_s"].default)
        lines = inspect.getsource(wq).split("\n")
        start = next(i for i, l in enumerate(lines) if l.strip() == "def read_pre_save_state():")
        pad = len(lines[start]) - len(lines[start].lstrip())
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= pad)
        for restorable in (True, False):
            with self.subTest(restorable=restorable):
                self.setUp()
                game, sent, res = dict(ready(), equipment_restored=False, weapon_drawn=True), [], {}
                def await_state(reply, pred, guard=None):
                    if not restorable: raise wq.NativeQAError("NATIVE_STATE_TIMEOUT")
                    game.update(equipment_restored=True, weapon_drawn=False)
                    self.assertTrue(pred(dict(game, ok=True)))
                    return dict(game, ok=True)
                native = type("N", (), {"request": lambda self_, cmd, guard=None: sent.append(cmd) or {"ok": True}, "await_state": lambda self_, *a, **k: await_state(*a, **k)})()
                ns = {"read_save_check_state": lambda: dict(game), "native": native, "res": res, "ui_sender": type("U", (), {"guard": None})(), "_native_poll_guard": lambda g: g, "time": _time, "NativeQAError": wq.NativeQAError}
                exec(textwrap.dedent("\n".join(lines[start:end])), ns)
                out = self.case.run_check(pre_save_state=ns["read_pre_save_state"])
                self.assertEqual("equipment_restore", sent[0])
                self.assertTrue(res["save_check_equipment_restore"]["before_drawn"] is True)
                if restorable: self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED", True), (out["status"], out["reason"], res["save_check_equipment_restore"]["state"]["equipment_restored"]))
                else: self.assertEqual(("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED", "NATIVE_STATE_TIMEOUT", []), (out["status"], out["reason"], res["save_check_equipment_restore"]["error"], self.case.sender.commands))
