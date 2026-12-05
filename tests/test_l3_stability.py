"""Offline tests for the L3 stability pass (modops_l3 driven with a fake game, native plugin and save-check)."""
import math
import unittest
from unittest import mock

import fixture  # noqa: F401
import modops_l3 as l3
import modops_visits as mv
import modops_worldqa as wq

def sky(spec, x=0.0, y=0.0):
    cell = {"formId": f"{spec['form_id']:08X}", "name": "", "isExterior": spec["kind"] == "exterior", "isInterior": spec["kind"] == "interior"}
    if spec["kind"] == "exterior":
        cell.update(worldspaceFormId=f"{spec['worldspace_form_id']:08X}", worldspace="w")
    return {"loaded": True, "cell": cell, "position": {"x": x, "y": y, "z": 0.0}}

class Game:
    def __init__(self, crash_at=None, grid_step=5000.0, wrong_cell_at=None):
        self.cell = {"formId": "0000A6C1", "name": "", "isExterior": True, "isInterior": False, "worldspaceFormId": "0000003C", "worldspace": "Tamriel"}
        self.spec, self.fly, self.speed, self.x = None, False, 100.0, 0.0
        self.crash_at, self.wrong_cell_at, self.grid_step = crash_at, wrong_cell_at, grid_step
        self.dead, self.yaw, self.hops, self.events = False, 0.0, 0, []
    def coc(self, spec):
        self.hops += 1
        self.events.append("coc " + spec["key"])
        self.cell, self.spec = dict(self.cell if self.wrong_cell_at == spec["key"] else sky(spec)["cell"]), spec
        self.dead = self.crash_at == spec["key"]
    def sample(self):
        return {"loaded": False, "reason": "dead"} if self.dead else {"loaded": True, "cell": self.cell, "position": {"x": self.x, "y": 0.0, "z": 0.0}}
    def request(self, cmd):
        if cmd == "yaw_step":
            self.yaw = (self.yaw + math.pi / 6) % math.tau
        elif cmd == "l3_fly_on":
            self.fly, self.speed = True, 250.0
            self.events.append("fly_on")
        elif cmd == "l3_fly_off":
            self.fly, self.speed = False, 100.0
            self.events.append("fly_off")
        return {"ok": True, "yaw": self.yaw, "l3_fly": self.fly, "speed_mult": self.speed}
    def hold_forward(self, seconds, probe):
        for _ in range(int(seconds / l3.PROBE_S)):
            self.x += self.grid_step * l3.PROBE_S
            probe()

def drive(game, *, save_status="PASS", turn=True):
    clock = [0.0]
    def hop(spec, stable_s=l3.IDLE_S):
        turner = l3.Turner(lambda: game.request("state")["yaw"], lambda: game.request("yaw_step")["yaw"])
        st = {"sent": False, "at": False}
        def poll(s):
            if turn and st["at"]:
                turner()
            clock[0] += s
            return False
        rec, ab = mv.run_visit(
            spec, send=lambda _: game.coc(spec) or st.update(sent=True) or {"status": "SENT"},
            sample=lambda: (raw := game.sample(), st.update(at=st["sent"] and mv.cell_matches(spec, mv.observe(raw))))[0],
            tick=poll, alive=lambda: not game.dead, crash_probe=lambda: None, clock=lambda: clock[0], stable_s=stable_s)
        rec["turn_rad"] = round(turner.total, 2)
        return rec, ab
    def cycle(n, spec):
        game.events.append("save")
        assert not game.fly
        return {"status": save_status, "reason": None if save_status == "PASS" else "SAVE_REFUSED_BY_GAME"}
    return l3.run_l3(hop=hop, run=lambda: l3.straight_run(request=game.request, jump=lambda: None, toggle_run=lambda: None,
                     hold_forward=game.hold_forward, probe=lambda: l3.grid_of(mv.observe(game.sample()).get("position"))), cycle=cycle)

class L3PassAndStageTests(unittest.TestCase):
    def test_l3_pass_flight_commands_and_failures(self):
        game = Game()
        out = drive(game)
        on = game.events.index("fly_on")
        self.assertEqual(("PASS", "L3_STABLE", 8, 8, ["coc whiterun", "save", "coc mare", "save"], ["coc falkreath", "save", "fly_on", "fly_off", "coc barrow"], 8, False, 100.0),
                         (out["status"], out["reason"], out["cell_asserts"], out["reloads"], game.events[:4], game.events[on - 2:on + 3], game.events.count("save"), game.fly, game.speed))
        self.assertTrue(out["grid_changes"] >= l3.MIN_GRID_CHANGES and all(h["turn_rad"] >= l3.MIN_TURN_RAD for h in out["hops"].values()))
        self.assertEqual(8, len(l3.CHAIN))
        self.assertTrue(all(c in wq._visit_commands() and all(ch == " " or ("a" <= ch <= "z" or "0" <= ch <= "9") and ch.upper() in wq.SCAN for ch in c) for c in l3.COMMANDS))
        self.assertTrue({"l3_fly_on", "l3_fly_off"} <= wq.NativeQAControl.COMMANDS)
        spec6 = l3.CHAIN[6]
        self.assertEqual((False, True), (mv.cell_matches(spec6, mv.observe(sky(dict(spec6, form_id=0x9C81)))), mv.cell_matches(spec6, mv.observe(sky(spec6)))))
        wc = drive(Game(wrong_cell_at="mare"))
        self.assertEqual(("FAIL", "WRONG_CELL", 1), (wc["status"], wc["reason"], wc["cell_asserts"]))
        gc = Game(crash_at="riften")
        cr = drive(gc)
        self.assertEqual(("CRASH", True, "PROCESS_EXIT", 4), (cr["status"], cr["crash"], cr["reason"], gc.hops))
        gl = drive(Game(grid_step=100.0))
        self.assertEqual(("FAIL", "GRID_CHANGES_LOW", 7), (gl["status"], gl["reason"], gl["reloads"]))
        self.assertEqual(("UNVERIFIED", "TURN_UNVERIFIED"), (drive(Game(), turn=False)["status"], drive(Game(), turn=False)["reason"]))
        sr = drive(Game(), save_status="FAIL")
        self.assertEqual(("FAIL", "SAVE_REFUSED_BY_GAME", 0), (sr["status"], sr["reason"], sr["reloads"]))
        gf = Game()
        real_req = gf.request
        gf.request = lambda cmd: (dict(real_req(cmd), l3_fly=True) if cmd == "l3_fly_off" else real_req(cmd))
        uf = drive(gf)
        self.assertEqual(("UNVERIFIED", "FLY_RESTORE_UNVERIFIED", ["coc falkreath", "save", "fly_on", "fly_off"], 16), (uf["status"], uf["reason"], gf.events[-4:], len(gf.events)))
        gr = Game()
        with self.assertRaises(RuntimeError):
            l3.straight_run(request=gr.request, jump=lambda: None, toggle_run=lambda: None,
                            hold_forward=lambda s, p: (_ for _ in ()).throw(RuntimeError("input lost")), probe=lambda: None)
        self.assertEqual((False, 100.0), (gr.fly, gr.speed))

    def test_l3_stage_and_helpers(self):
        def run_stage(**kw):
            ev, done, proofs = {}, [], []
            with mock.patch.object(l3, "run_l3", lambda *, hop, run, cycle: {"status": "PASS", "reason": "OK", "hop": hop(l3.CHAIN[0])[0]}), \
                 mock.patch.object(wq, "send_guarded_console_command", lambda s, c, *, capture, visit_world_closed: proofs.append(visit_world_closed) or {"status": "REFUSED", "reason": "X", "keys": 0}):
                ab = wq.run_l3_stage({}, ev, sender=object(), native=None, capture=lambda l: None, wait=lambda s: False,
                                     alive=lambda: True, crash_probe=lambda: None, save_cycle=None, check=lambda: False,
                                     finish=lambda r, **k: done.append(r), mark=lambda e: None, latest_crash=lambda: None, **kw)
            return ab, ev, done, proofs
        ab0, _, done0, _ = run_stage(sky_ok=False, sample=lambda: self.fail("sampled"))
        self.assertEqual((True, ["L3_SKYLINK_UNAVAILABLE"]), (ab0, done0))
        calls = []
        ab1, ev1, _, pf1 = run_stage(sky_ok=False, sample=lambda: self.fail("SkyLink"), native_sample=lambda: calls.append(1) or sky(l3.CHAIN[0]))
        self.assertEqual((False, [1], "native_loaded_world", "native_loaded_world"), (ab1, calls, ev1["l3_world_source"], pf1[0]["source"]))
        ab2, ev2, *_ = run_stage(sky_ok=True, sample=lambda: sky(l3.CHAIN[0]), native_sample=lambda: self.fail("native"))
        self.assertEqual((False, "skylink_loaded_world"), (ab2, ev2["l3_world_source"]))
        self.assertEqual((2, (-1, 0), None), (l3.grid_changes([(0, 0), None, (0, 0), (1, 0), (1, 0), (2, 0)]), l3.grid_of({"x": -1.0, "y": 4095.0}), l3.grid_of({"x": float("nan"), "y": 0})))
        yaw = [0.0]
        turner = l3.Turner(lambda: yaw[0], lambda: (yaw.__setitem__(0, (yaw[0] + math.pi / 6) % math.tau), yaw[0])[1])
        for _ in range(8):
            turner()
        self.assertEqual((round(math.tau, 6), 12), (round(turner.total, 6), turner.steps))
        for first, want_calls, want in (("SAVE_FILE_NOT_CREATED", [2, 10], ("PASS", {"status": "UNVERIFIED", "reason": "SAVE_FILE_NOT_CREATED"})), ("SAVE_REFUSED_BY_GAME", [2], ("UNVERIFIED", None))):
            calls, ev = [], {}
            saves = lambda n, f=first: calls.append(n) or ({"status": "UNVERIFIED", "reason": f} if len(calls) == 1 else {"status": "PASS", "reason": "OK"})
            with mock.patch.object(l3, "run_l3", lambda *, hop, run, cycle: {"status": "PASS", "reason": "OK", "cyc": cycle(1, l3.CHAIN[0])}):
                wq.run_l3_stage(ev, {}, sky_ok=True, sender=object(), native=None, capture=lambda l: None, wait=lambda s: False, sample=lambda: sky(l3.CHAIN[0]),
                                alive=lambda: True, crash_probe=lambda: None, save_cycle=saves, check=lambda: False, finish=lambda r, **k: None, mark=lambda e: None, latest_crash=lambda: None)
            self.assertEqual((want_calls, want), (calls, (ev["l3"]["cyc"]["status"], ev["l3"]["cyc"].get("first_save"))))

    def test_l3_cycle_console_not_open_recovery(self):
        nope, amb = "SAVE_INPUT_CONSOLE_NOT_OPEN", "CONSOLE_STATE_AMBIGUOUS"
        for states, want in (([False, True, False], (["Grave"], 6, [2, 10], "PASS", "OK")), ([False, True, True], (["Grave"], 0, [2], "UNVERIFIED", amb)),
                             ([True, False], ([], 0, [2], "UNVERIFIED", amb)), ([False, False], ([], 0, [2], "UNVERIFIED", nope))):
            keys, steps, calls, ev = [], [], [], {}
            native = mock.Mock(request=lambda cmd, q=list(states): {"ok": True, "menu_blocked": q.pop(0)} if cmd == "state" else steps.append(cmd) or {"ok": True, "yaw": 0.0})
            saves = lambda n: calls.append(n) or ({"status": "UNVERIFIED", "reason": nope, "timings": {"t": 1}} if len(calls) == 1 else {"status": "PASS", "reason": "OK"})
            with mock.patch.object(l3, "run_l3", lambda *, hop, run, cycle: {"status": "PASS", "reason": "OK", "cyc": cycle(1, l3.CHAIN[0])}):
                wq.run_l3_stage(ev, {}, sky_ok=True, sender=mock.Mock(key=keys.append), native=native, capture=lambda l: None, wait=lambda s: False, sample=lambda: sky(l3.CHAIN[0]),
                                alive=lambda: True, crash_probe=lambda: None, save_cycle=saves, check=lambda: False, finish=lambda r, **k: None, mark=lambda e: None, latest_crash=lambda: None)
            cyc = ev["l3"]["cyc"]
            self.assertEqual(want, (keys, len(steps), calls, cyc["status"], cyc["reason"]), states)
            self.assertEqual({"t": 1} if want[4] != "OK" else None, cyc["save"]["timings"], states)

    def test_l3_flight_stall_turns(self):
        def fly(position):
            t, keys, cmds, ev = [0.0], [], [], {}
            def key(name, hold_ms=None, during=None):
                keys.append((name, hold_ms))
                if name == "W":
                    t[0] += l3.PROBE_S
                    during()
            fast = lambda c: c == "l3_fly_on"
            native = mock.Mock(request=lambda c: cmds.append(c) or {"ok": True, "yaw": 0.0, "l3_fly": fast(c), "speed_mult": l3.SPEED if fast(c) else 100.0})
            n_w = lambda: sum(k == "W" for k, _ in keys)
            with mock.patch.object(l3, "run_l3", lambda *, hop, run, cycle: {"status": "PASS", "reason": "OK", "run": run()}):
                wq.run_l3_stage({}, ev, sky_ok=True, sender=mock.Mock(key=key), native=native, capture=lambda l: None, wait=lambda s: False,
                                sample=lambda: dict(sky(l3.CHAIN[0]), position=position(n_w())), alive=lambda: True, crash_probe=lambda: None,
                                save_cycle=None, check=lambda: False, finish=lambda r, **k: None, mark=lambda e: None, latest_crash=lambda: None, clock=lambda: t[0])
            return n_w(), cmds.count("yaw_step"), keys.count(("Space", 250)), ev.get("l3_stall_turns", 0)
        n_probes = int(l3.RUN_S / l3.PROBE_S)
        self.assertEqual((n_probes, 0, 1, 0), fly(lambda n: {"x": 1000.0 * n, "y": 0.0}))
        self.assertEqual((n_probes, 2, 2, 1), fly(lambda n: {"x": 1000.0 * n - (900.0 if n >= 3 else 0.0), "y": 0.0}))
        self.assertEqual((n_probes, 0, 1, 0), fly(lambda n: None))
        self.assertEqual((n_probes, 0, 1, 0), fly(lambda n: {"x": float("nan"), "y": 0.0}))

if __name__ == "__main__":
    unittest.main()
