"""L3 stability pass: 8 cells (hop, 12 s turn idle, save/reload each) and a 60 s fast flight."""
import math
SCHEMA = "modops.l3.v1"
IDLE_S, RUN_S, CYCLES, MIN_GRID_CHANGES, MAX_MISSING_GRID = 12.0, 60.0, 8, 6, 6
MIN_TURN_RAD, GRID_SPAN, SPEED, PROBE_S = 0.9 * math.tau, 4096.0, 250.0, 2.0
CRASH_REASONS = ("NEW_CRASH_LOG", "PROCESS_EXIT")
def _spec(key, command, editor_id, form_id, kind, world_id=None, world=None):
    return dict({"key": key, "command": command, "editor_id": editor_id, "form_id": form_id, "kind": kind, "exact": True}, **({"worldspace_form_id": world_id, "worldspace_editor_id": world} if world_id else {}))
CHAIN = (_spec("whiterun", "coc whiterunorigin", "WhiterunOrigin", 0x0001A27F, "exterior", 0x0001A26F, "WhiterunWorld"), _spec("mare", "coc whiterunbanneredmare", "WhiterunBanneredMare", 0x0001605E, "interior"),
    _spec("dragonsreach", "coc whiterundragonsreach", "WhiterunDragonsreach", 0x000165A3, "interior"), _spec("riften", "coc riftenorigin", "RiftenOrigin", 0x00042247, "exterior", 0x00016BB4, "RiftenWorld"),
    _spec("windhelm", "coc windhelmorigin", "WindhelmOrigin", 0x0003837E, "exterior", 0x0001691D, "WindhelmWorld"), _spec("markarth", "coc markarthorigin", "MarkarthOrigin", 0x00020EE7, "exterior", 0x00016D71, "MarkarthWorld"),
    _spec("falkreath", "coc falkreathexterior01", "FalkreathExterior01", 0x00009C80, "exterior", 0x0000003C, "Tamriel"), _spec("barrow", "coc bleakfallsbarrow01", "BleakFallsBarrow01", 0x000371DE, "interior"),)
COMMANDS = tuple(spec["command"] for spec in CHAIN)
class Turner:
    def __init__(self, read_yaw, step_yaw): self.read, self.step, self.prev, self.total, self.steps = read_yaw, step_yaw, None, 0.0, 0
    def __call__(self):
        if self.prev is None: self.prev = self.read()
        for yaw in ((self.step(), self.step()) if self.steps < 12 else ()):  # 30-degree steps, two per ~1.25 s sample, stop at one full turn so the run faces the arrival heading
            if self.prev is not None and type(yaw) in (int, float) and math.isfinite(yaw):
                self.total += (yaw - self.prev) % math.tau
                self.prev, self.steps = yaw, self.steps + 1
def grid_of(position):
    try:
        x, y = float(position["x"]), float(position["y"])
    except (KeyError, TypeError, ValueError): return None
    return (math.floor(x / GRID_SPAN), math.floor(y / GRID_SPAN)) if math.isfinite(x + y) else None
def grid_changes(grids):
    seen = [g for g in grids if g is not None]
    return sum(1 for a, b in zip(seen, seen[1:]) if a != b)
def straight_run(*, request, jump, toggle_run, hold_forward, probe, seconds=RUN_S):
    ev, before = {"restored": False, "grids": [], "missing": 0, "error": None}, request("state")
    try:
        jump()
        on = request("l3_fly_on")
        ev["on"] = {k: on.get(k) for k in ("ok", "l3_fly", "speed_mult")}
        if on.get("ok") is not True or on.get("l3_fly") is not True or on.get("speed_mult") != SPEED: return dict(ev, error="FLY_ON_UNVERIFIED")
        toggle_run()
        def sample():
            grid = probe()
            ev["grids"].append(grid)
            ev["missing"] += grid is None
        hold_forward(seconds, sample)
    finally:
        try:
            off = request("l3_fly_off")
        except (RuntimeError, OSError, ValueError): off = {}
        ev["off"] = {k: off.get(k) for k in ("ok", "l3_fly", "speed_mult")}
        ev["restored"] = (off.get("ok") is True and off.get("l3_fly") is False and type(off.get("speed_mult")) in (int, float) and off.get("speed_mult") == before.get("speed_mult"))
        ev["grid_changes"] = grid_changes(ev["grids"])
    return ev
def run_l3(*, hop, run, cycle):
    out = {"schema": SCHEMA, "status": "UNVERIFIED", "reason": "NOT_RUN", "hops": {}, "run": None, "cycles": [], "cell_asserts": 0, "grid_changes": 0, "reloads": 0, "crash": False}
    def done(status, reason):
        crash = reason in CRASH_REASONS
        out.update(status="CRASH" if crash else status, reason=reason, crash=crash)
        return out
    for number, spec in enumerate(CHAIN, 1):
        record, aborted = hop(spec)
        out["hops"][spec["key"]] = record
        if aborted or record.get("status") != "PASS": return done("FAIL", "HEALTH_CHECK_ABORTED" if aborted else str(record.get("reason")))
        if type(record.get("turn_rad")) not in (int, float) or record["turn_rad"] < MIN_TURN_RAD: return done("UNVERIFIED", "TURN_UNVERIFIED")
        out["cell_asserts"] += 1
        record = cycle(number, spec)
        out["cycles"].append(record)
        if record.get("status") != "PASS": return done(record.get("status") or "UNVERIFIED", str(record.get("reason")))
        out["reloads"] += 1
        if spec.get("worldspace_editor_id") == "Tamriel":  # city worldspace bounds clamped the Whiterun run after ~7000 units (L3 run 3)
            ev = out["run"] = run()
            out["grid_changes"] = ev.get("grid_changes", 0)
            if ev.get("error") in CRASH_REASONS: return done("FAIL", ev["error"])
            if not ev.get("restored") or ev.get("error"): return done("UNVERIFIED", "FLY_RESTORE_UNVERIFIED" if not ev.get("restored") else ev["error"])
            if ev["missing"] > MAX_MISSING_GRID or len(ev["grids"]) < RUN_S / PROBE_S / 2: return done("UNVERIFIED", "GRID_READBACK_MISSING")
            if ev["grid_changes"] < MIN_GRID_CHANGES: return done("FAIL", "GRID_CHANGES_LOW")
    return done("PASS", "L3_STABLE")
