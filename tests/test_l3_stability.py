"""Offline tests for the L3 stability pass (modops_l3 driven with a fake game, native plugin and save-check)."""
import math
import unittest
from unittest import mock

import fixture  # noqa: F401 - puts tools/ on sys.path
import modops_l3 as l3
import modops_visits as mv
import modops_worldqa as wq


def sky(spec, x=0.0, y=0.0):
    """A SkyLink world_state reply inside the spec's cell."""
    cell = {"formId": f"{spec['form_id']:08X}", "name": "", "isExterior": spec["kind"] == "exterior",
            "isInterior": spec["kind"] == "interior"}
    if spec["kind"] == "exterior":
        cell.update(worldspaceFormId=f"{spec['worldspace_form_id']:08X}", worldspace="w")
    return {"loaded": True, "cell": cell, "position": {"x": x, "y": y, "z": 0.0}}


class Game:
    """Fake game: coc moves the player, native keeps the fly/speed state, saves reload in place."""

    def __init__(self, crash_at=None, grid_step=5000.0, wrong_cell_at=None):
        self.cell = {"formId": "0000A6C1", "name": "", "isExterior": True, "isInterior": False,
                     "worldspaceFormId": "0000003C", "worldspace": "Tamriel"}
        self.spec = None
        self.fly, self.speed, self.x = False, 100.0, 0.0
        self.crash_at, self.wrong_cell_at, self.grid_step = crash_at, wrong_cell_at, grid_step
        self.dead, self.yaw, self.hops, self.events = False, 0.0, 0, []

    def coc(self, spec):
        self.hops += 1
        self.events.append("coc " + spec["key"])
        target = self.cell if self.wrong_cell_at == spec["key"] else sky(spec)["cell"]
        self.cell, self.spec = dict(target), spec
        self.dead = self.crash_at == spec["key"]

    def sample(self):
        if self.dead:
            return {"loaded": False, "reason": "dead"}
        return {"loaded": True, "cell": self.cell, "position": {"x": self.x, "y": 0.0, "z": 0.0}}

    def request(self, command):
        if command == "yaw_step":
            self.yaw = (self.yaw + math.pi / 6) % math.tau
        if command == "l3_fly_on":
            self.fly, self.speed = True, 250.0
            self.events.append("fly_on")
        if command == "l3_fly_off":
            self.fly, self.speed = False, 100.0
            self.events.append("fly_off")
        return {"ok": True, "yaw": self.yaw, "l3_fly": self.fly, "speed_mult": self.speed}

    def hold_forward(self, seconds, probe):
        for _ in range(int(seconds / l3.PROBE_S)):
            self.x += self.grid_step * l3.PROBE_S
            probe()


def drive(game, *, save_status="PASS", turn=True):
    clock = [0.0]

    def tick(seconds):
        clock[0] += seconds
        return False

    def hop(spec, stable_s=l3.IDLE_S):
        turner = l3.Turner(lambda: game.request("state")["yaw"], lambda: game.request("yaw_step")["yaw"])
        state = {"sent": False, "at": False}

        def send(before):
            game.coc(spec)
            state["sent"] = True
            return {"status": "SENT"}

        def sample():
            raw = game.sample()
            state["at"] = state["sent"] and mv.cell_matches(spec, mv.observe(raw))
            return raw

        def poll(seconds):
            if turn and state["at"]:
                turner()
            return tick(seconds)
        record, aborted = mv.run_visit(spec, send=send, sample=sample, tick=poll, alive=lambda: not game.dead,
                                       crash_probe=lambda: None, clock=lambda: clock[0], stable_s=stable_s)
        record["turn_rad"] = round(turner.total, 2)
        return record, aborted

    def run():
        return l3.straight_run(request=game.request, jump=lambda: None, toggle_run=lambda: None,
                               hold_forward=game.hold_forward,
                               probe=lambda: l3.grid_of(mv.observe(game.sample()).get("position")))

    def cycle(number, spec):
        game.events.append("save")   # a save must never see collision off or the raised speed
        assert not game.fly
        return {"status": save_status, "reason": None if save_status == "PASS" else "SAVE_REFUSED_BY_GAME"}
    return l3.run_l3(hop=hop, run=run, cycle=cycle)


class L3Pass(unittest.TestCase):
    def test_full_pass_counts_cells_grid_and_reloads(self):
        game = Game()
        out = drive(game)
        self.assertEqual(("PASS", "L3_STABLE"), (out["status"], out["reason"]))
        self.assertEqual((8, 8), (out["cell_asserts"], out["reloads"]))
        self.assertGreaterEqual(out["grid_changes"], l3.MIN_GRID_CHANGES)
        self.assertTrue(all(h["turn_rad"] >= l3.MIN_TURN_RAD for h in out["hops"].values()))

    def test_flight_follows_the_first_reload_and_is_restored(self):
        game = Game()
        drive(game)
        e = game.events
        self.assertEqual(["coc whiterun", "save", "fly_on", "fly_off", "coc mare", "save"], e[:6])
        self.assertEqual(8, e.count("save"))
        self.assertEqual((False, 100.0), (game.fly, game.speed))

    def test_chain_commands_are_whitelisted_console_commands(self):
        self.assertEqual(8, len(l3.CHAIN))
        for command in l3.COMMANDS:
            self.assertIn(command, wq._visit_commands())
            self.assertTrue(all(c == " " or "a" <= c <= "z" or "0" <= c <= "9" for c in command), command)
        self.assertTrue({"l3_fly_on", "l3_fly_off"} <= wq.NativeQAControl.COMMANDS)

    def test_unchanged_cell_fails(self):
        out = drive(Game(wrong_cell_at="mare"))
        self.assertEqual("FAIL", out["status"])
        self.assertEqual("WRONG_CELL", out["reason"])
        self.assertEqual(1, out["cell_asserts"])

    def test_exterior_hop_needs_the_exact_cell(self):
        spec = l3.CHAIN[6]   # Falkreath shares Tamriel with Riverwood: the worldspace alone proves nothing
        other = sky(dict(spec, form_id=0x9C81))
        self.assertFalse(mv.cell_matches(spec, mv.observe(other)))
        self.assertTrue(mv.cell_matches(spec, mv.observe(sky(spec))))

    def test_crash_fails_fast_without_later_hops(self):
        game = Game(crash_at="riften")
        out = drive(game)
        self.assertEqual(("CRASH", True), (out["status"], out["crash"]))
        self.assertEqual("PROCESS_EXIT", out["reason"])
        self.assertEqual(4, game.hops)

    def test_too_few_grid_changes_fail(self):
        out = drive(Game(grid_step=100.0))
        self.assertEqual(("FAIL", "GRID_CHANGES_LOW"), (out["status"], out["reason"]))
        self.assertEqual(1, out["reloads"])

    def test_missing_camera_turn_readback_is_unverified(self):
        out = drive(Game(), turn=False)
        self.assertEqual(("UNVERIFIED", "TURN_UNVERIFIED"), (out["status"], out["reason"]))

    def test_failed_reload_stops_the_cycles(self):
        out = drive(Game(), save_status="FAIL")
        self.assertEqual(("FAIL", "SAVE_REFUSED_BY_GAME"), (out["status"], out["reason"]))
        self.assertEqual(0, out["reloads"])

    def test_unrestored_fly_is_unverified_and_never_saves(self):
        game = Game()
        real = game.request

        def stuck(command):
            reply = real(command)
            return dict(reply, l3_fly=True) if command == "l3_fly_off" else reply
        game.request = stuck
        out = drive(game)
        self.assertEqual(("UNVERIFIED", "FLY_RESTORE_UNVERIFIED"), (out["status"], out["reason"]))
        self.assertEqual(["coc whiterun", "save", "fly_on", "fly_off"], game.events)   # nothing saved after fly_on

    def test_fly_off_runs_even_when_the_run_raises(self):
        game = Game()

        def boom(seconds, probe):
            raise RuntimeError("input lost")
        with self.assertRaises(RuntimeError):
            l3.straight_run(request=game.request, jump=lambda: None, toggle_run=lambda: None,
                            hold_forward=boom, probe=lambda: None)
        self.assertEqual((False, 100.0), (game.fly, game.speed))


class L3Stage(unittest.TestCase):
    """run_l3_stage picks the cell readback: SkyLink, else the native sample, else a precise UNVERIFIED."""

    def stage(self, **kwargs):
        self.res, self.evidence, self.done, self.proofs = {}, {}, [], []
        spec = l3.CHAIN[0]

        def fake_run_l3(*, hop, run, cycle):
            record, _ = hop(spec)
            return {"status": "PASS", "reason": "OK", "hop": record}

        def fake_send(sender, command, *, capture, visit_world_closed):
            self.proofs.append(visit_world_closed)
            return {"status": "REFUSED", "reason": "X", "keys": 0}
        self.spec = spec
        with mock.patch.object(l3, "run_l3", fake_run_l3),                 mock.patch.object(wq, "send_guarded_console_command", fake_send):
            return wq.run_l3_stage(
                self.res, self.evidence, sender=object(), native=None, capture=lambda l: None, wait=lambda s: False,
                alive=lambda: True, crash_probe=lambda: None, save_cycle=None, check=lambda: False,
                finish=lambda reason, **kw: self.done.append(reason), mark=lambda e: None,
                latest_crash=lambda: None, **kwargs)

    def test_neither_path_is_unverified_with_a_reason(self):
        self.assertTrue(self.stage(sky_ok=False, sample=lambda: self.fail("sampled")))
        self.assertEqual(["L3_SKYLINK_UNAVAILABLE"], self.done)

    def test_native_sample_replaces_skylink_when_it_is_off(self):
        loaded = sky(l3.CHAIN[0])
        calls = []
        self.assertFalse(self.stage(sky_ok=False, sample=lambda: self.fail("SkyLink sampled"),
                                    native_sample=lambda: calls.append(1) or loaded))
        self.assertTrue(calls)
        self.assertEqual("native_loaded_world", self.evidence["l3_world_source"])
        self.assertEqual("native_loaded_world", self.proofs[0]["source"])

    def test_skylink_stays_the_source_when_it_is_on(self):
        self.assertFalse(self.stage(sky_ok=True, sample=lambda: sky(l3.CHAIN[0]),
                                    native_sample=lambda: self.fail("native sampled")))
        self.assertEqual("skylink_loaded_world", self.evidence["l3_world_source"])


class Helpers(unittest.TestCase):
    def test_grid_changes_ignore_unreadable_samples(self):
        self.assertEqual(2, l3.grid_changes([(0, 0), None, (0, 0), (1, 0), (1, 0), (2, 0)]))
        self.assertEqual((-1, 0), l3.grid_of({"x": -1.0, "y": 4095.0}))
        self.assertIsNone(l3.grid_of({"x": float("nan"), "y": 0}))

    def test_turner_sums_wrapped_yaw_steps(self):
        yaw = [0.0]

        def step():
            yaw[0] = (yaw[0] + math.pi / 6) % math.tau
            return yaw[0]
        turner = l3.Turner(lambda: yaw[0], step)
        for _ in range(12):
            turner()
        self.assertAlmostEqual(math.tau, turner.total, places=6)


if __name__ == "__main__":
    unittest.main()
