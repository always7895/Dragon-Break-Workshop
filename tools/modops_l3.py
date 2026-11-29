"""L3 stability pass: 8 cells (hop, 12 s turn idle, save/reload each) and a 60 s fast flight (offline-testable driver).

Everything live is injected (hop, request, sender, sample, save-check), so this module launches nothing.
Cell ids were read from Skyrim.esm; the Dragonsreach dining hall has no cell of its own, so the interior
WhiterunDragonsreach stands in. PASS needs 8/8 cell asserts, >= 6 grid changes, 8/8 reloads and no crash;
a missing readback is UNVERIFIED, never PASS.
"""
import math

import modops_visits as mv

SCHEMA = "modops.l3.v1"
IDLE_S, RUN_S, CYCLES = 12.0, 60.0, 8   # 12 one-second 30 degree yaw steps = 360 degrees; the plugin session is 900 s
MIN_GRID_CHANGES, MAX_MISSING_GRID = 6, 6   # at most 6 unreadable position samples in the run
MIN_TURN_RAD = 0.9 * math.tau               # yaw_step readback must add up to ~360 degrees per idle
GRID_SPAN = 4096.0
SPEED = 250.0
PROBE_S = 2.0
CRASH_REASONS = ("NEW_CRASH_LOG", "PROCESS_EXIT")


def _spec(key, command, editor_id, form_id, kind, world_id=None, world=None):
    spec = {"key": key, "command": command, "editor_id": editor_id, "form_id": form_id, "kind": kind,
            "exact": True}   # exterior hops must also land in this exact cell (mv.cell_matches)
    if world_id:
        spec.update(worldspace_form_id=world_id, worldspace_editor_id=world)
    return spec


CHAIN = (
    _spec("whiterun", "coc whiterunorigin", "WhiterunOrigin", 0x0001A27F, "exterior", 0x0001A26F, "WhiterunWorld"),
    _spec("mare", "coc whiterunbanneredmare", "WhiterunBanneredMare", 0x0001605E, "interior"),
    _spec("dragonsreach", "coc whiterundragonsreach", "WhiterunDragonsreach", 0x000165A3, "interior"),
    _spec("riften", "coc riftenorigin", "RiftenOrigin", 0x00042247, "exterior", 0x00016BB4, "RiftenWorld"),
    _spec("windhelm", "coc windhelmorigin", "WindhelmOrigin", 0x0003837E, "exterior", 0x0001691D, "WindhelmWorld"),
    _spec("markarth", "coc markarthorigin", "MarkarthOrigin", 0x00020EE7, "exterior", 0x00016D71, "MarkarthWorld"),
    _spec("falkreath", "coc falkreathexterior01", "FalkreathExterior01", 0x00009C80, "exterior", 0x0000003C, "Tamriel"),
    _spec("barrow", "coc bleakfallsbarrow01", "BleakFallsBarrow01", 0x000371DE, "interior"),
)
COMMANDS = tuple(spec["command"] for spec in CHAIN)


class Turner:
    """One 30 degree native yaw_step per call; the summed, wrapped yaw readback is the 360 degree proof."""

    def __init__(self, read_yaw, step_yaw):
        self.read, self.step, self.prev, self.total, self.steps = read_yaw, step_yaw, None, 0.0, 0

    def __call__(self):
        if self.prev is None:
            self.prev = self.read()
        yaw = self.step()
        if self.prev is None or not isinstance(yaw, (int, float)) or isinstance(yaw, bool) or not math.isfinite(yaw):
            return
        self.total += (yaw - self.prev) % math.tau
        self.prev, self.steps = yaw, self.steps + 1


def grid_of(position):
    """(gridx, gridy) of a SkyLink position, or None."""
    try:
        x, y = float(position["x"]), float(position["y"])
    except (KeyError, TypeError, ValueError):
        return None
    return (math.floor(x / GRID_SPAN), math.floor(y / GRID_SPAN)) if math.isfinite(x + y) else None


def grid_changes(grids):
    seen = [g for g in grids if g is not None]
    return sum(1 for a, b in zip(seen, seen[1:]) if a != b)


def straight_run(*, request, jump, toggle_run, hold_forward, probe, seconds=RUN_S):
    """Fly 60 s with collision off and speedmult 250. `probe()` returns one grid or None per call.

    The native l3_fly_off runs on every path; restored needs its readback (flag off, speed as before)."""
    ev = {"restored": False, "grids": [], "missing": 0, "error": None}
    before = request("state")
    try:
        jump()   # tcl at the jump apex keeps the run slightly above the terrain
        on = request("l3_fly_on")
        ev["on"] = {k: on.get(k) for k in ("ok", "l3_fly", "speed_mult")}
        if on.get("ok") is not True or on.get("l3_fly") is not True or on.get("speed_mult") != SPEED:
            ev["error"] = "FLY_ON_UNVERIFIED"
            return ev
        toggle_run()   # walk/run toggled twice so the new speed applies and the setting is unchanged

        def sample():
            grid = probe()
            ev["grids"].append(grid)
            ev["missing"] += grid is None
        hold_forward(seconds, sample)
    finally:
        try:
            off = request("l3_fly_off")
        except (RuntimeError, OSError, ValueError):   # NativeQAError is a RuntimeError; restored stays False
            off = {}
        ev["off"] = {k: off.get(k) for k in ("ok", "l3_fly", "speed_mult")}
        ev["restored"] = (off.get("ok") is True and off.get("l3_fly") is False and
                          isinstance(off.get("speed_mult"), (int, float)) and
                          off.get("speed_mult") == before.get("speed_mult"))
        ev["grid_changes"] = grid_changes(ev["grids"])
    return ev


def run_l3(*, hop, run, cycle):
    """hop(spec) -> (record, aborted); run() -> straight_run evidence; cycle(n, spec) -> save/reload record.
    Each cell is hopped to, turned in, then saved and reloaded in place; the flight follows the first reload
    (Whiterun) so one pass fits the 900 s plugin session. Stops at the first failure; a crash is CRASH."""
    out = {"schema": SCHEMA, "status": "UNVERIFIED", "reason": "NOT_RUN", "hops": {}, "run": None,
           "cycles": [], "cell_asserts": 0, "grid_changes": 0, "reloads": 0, "crash": False}

    def done(status, reason):
        out.update(status=status, reason=reason, crash=reason in CRASH_REASONS)
        if out["crash"]:
            out["status"] = "CRASH"
        return out

    def flight():
        ev = out["run"] = run()
        out["grid_changes"] = ev.get("grid_changes", 0)
        if ev.get("error") in CRASH_REASONS:
            return done("FAIL", ev["error"])
        if not ev.get("restored"):
            return done("UNVERIFIED", "FLY_RESTORE_UNVERIFIED")   # nothing may be saved with collision off
        if ev.get("error"):
            return done("UNVERIFIED", ev["error"])
        if ev["missing"] > MAX_MISSING_GRID or len(ev["grids"]) < RUN_S / PROBE_S / 2:
            return done("UNVERIFIED", "GRID_READBACK_MISSING")
        if ev["grid_changes"] < MIN_GRID_CHANGES:
            return done("FAIL", "GRID_CHANGES_LOW")

    for number, spec in enumerate(CHAIN, 1):
        record, aborted = hop(spec)
        out["hops"][spec["key"]] = record
        if aborted or record.get("status") != "PASS":
            return done("FAIL", "HEALTH_CHECK_ABORTED" if aborted else str(record.get("reason")))
        if not isinstance(record.get("turn_rad"), (int, float)) or record["turn_rad"] < MIN_TURN_RAD:
            return done("UNVERIFIED", "TURN_UNVERIFIED")
        out["cell_asserts"] += 1
        record = cycle(number, spec)
        out["cycles"].append(record)
        if record.get("status") != "PASS":
            return done(record.get("status") or "UNVERIFIED", str(record.get("reason")))
        out["reloads"] += 1
        if number == 1 and flight():
            return out
    return done("PASS", "L3_STABLE")
