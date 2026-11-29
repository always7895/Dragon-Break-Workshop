"""In-world visits for the done report: Whiterun (exterior) and Bleak Falls Barrow (dungeon interior).

After the Riverwood world check passed, the VERIFY world stage types two console commands through the
guarded sender (`coc whiterunorigin`, `coc bleakfallsbarrow01`). Arrival evidence is read-only SkyLink
samples (modops_skylink.world_state): the loaded cell, its form id, exterior/interior flag, worldspace and
position. A visit passes only when the expected cell was reached after loading finished, the game process
stayed alive, no new crash log appeared and every sample in the stability window stayed loaded in that cell.

Expected form ids were read from Skyrim.esm (runtime 1.6/1.5 masters are identical for these records):
CELL WhiterunOrigin 0x0001A27F (exterior, worldspace WhiterunWorld 0x0001A26F), CELL BleakFallsBarrow01
0x000371DE (interior, flags 0x83).

The drivers take injected callables so the evaluator and the writer run offline; nothing here launches a game.
"""
import datetime as _dt
import json as _json
import os as _os

SCHEMA = "modops.visits.v1"
ARRIVAL_TIMEOUT_S = 90.0   # per visit: console submit to expected cell loaded
STABLE_S = 8.0             # the game must stay loaded and responsive this long after arrival
POLL_S = 1.0
MAX_BAD_SAMPLES = 2        # tolerated not-loaded samples inside the stability window

WHITERUN_WORLDSPACE_ID = 0x0001A26F
VISITS = (
    {"key": "whiterun", "command": "coc whiterunorigin", "editor_id": "WhiterunOrigin",
     "form_id": 0x0001A27F, "kind": "exterior", "worldspace_form_id": WHITERUN_WORLDSPACE_ID,
     "worldspace_editor_id": "WhiterunWorld"},
    {"key": "dungeon", "command": "coc bleakfallsbarrow01", "editor_id": "BleakFallsBarrow01",
     "form_id": 0x000371DE, "kind": "interior"},
)
VISIT_COMMANDS = tuple(spec["command"] for spec in VISITS)


def _hex_id(value):
    """int from an 8-digit hex form id string; None when absent or malformed."""
    if isinstance(value, bool) or not isinstance(value, str):
        return None
    try:
        return int(value, 16) if len(value) == 8 else None
    except ValueError:
        return None


def observe(sample):
    """Normalise one modops_skylink.world_state reply into a flat observation (never raises)."""
    if not isinstance(sample, dict) or sample.get("loaded") is not True or not isinstance(sample.get("cell"), dict):
        reason = sample.get("reason") if isinstance(sample, dict) else None
        return {"loaded": False, "reason": str(reason or "SKYLINK_UNAVAILABLE")[:200]}
    cell = sample["cell"]
    return {"loaded": True, "cell_form_id": _hex_id(cell.get("formId")), "cell_name": cell.get("name"),
            "exterior": cell.get("isExterior") is True,
            "worldspace": cell.get("worldspace"), "worldspace_form_id": _hex_id(cell.get("worldspaceFormId")),
            "position": sample.get("position") if isinstance(sample.get("position"), dict) else None}


def cell_matches(spec, obs):
    """Whether a loaded observation is the expected place for this visit."""
    if not isinstance(obs, dict) or obs.get("loaded") is not True or obs.get("cell_form_id") is None:
        return False
    if spec["kind"] == "interior":
        return obs["exterior"] is False and obs["cell_form_id"] == spec["form_id"]
    return (obs["exterior"] is True and obs.get("worldspace_form_id") == spec["worldspace_form_id"]
            and (not spec.get("exact") or obs["cell_form_id"] == spec["form_id"]))


def _cell_view(obs):
    if not isinstance(obs, dict) or obs.get("loaded") is not True:
        return {"loaded": False, "reason": (obs or {}).get("reason")}
    fid = obs.get("cell_form_id")
    wid = obs.get("worldspace_form_id")
    return {"loaded": True, "cell_form_id": None if fid is None else f"{fid:08X}", "cell_name": obs.get("cell_name"),
            "exterior": obs.get("exterior"), "worldspace": obs.get("worldspace"),
            "worldspace_form_id": None if wid is None else f"{wid:08X}", "position": obs.get("position")}


def build_record(spec, status, reason, *, before=None, arrived=None, observations=(), arrival_s=None,
                 stable_s=None, console=None, crash_log=None, when=None):
    """The one visit block written under visits.<key> of modops-world.json."""
    when = when or _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()
    if crash_log is not None and not isinstance(crash_log, str):
        crash_log = str(crash_log)
    record = {"status": status, "reason": reason, "command": spec["command"], "editor_id": spec["editor_id"],
              "expected_form_id": f"{spec['form_id']:08X}", "kind": spec["kind"],
              "cell": _cell_view(arrived), "before": _cell_view(before), "time": when,
              "arrival_s": arrival_s, "stable_s": stable_s, "samples": len(observations),
              "crash_log": crash_log or None}
    if console is not None:
        record["console"] = {k: console.get(k) for k in ("status", "reason", "keys", "command_at")
                             if isinstance(console, dict) and k in console}
    return record


def evaluate_visit(spec, before, observations, *, alive, crash=None, console=None, stable_s=STABLE_S,
                   when=None):
    """Pure verdict from the evidence. `observations` is a list of {"t": seconds since submit, **observe()}."""
    obs_list = [o for o in observations if isinstance(o, dict)]

    def fail(reason, arrived=None, **extra):
        return build_record(spec, "FAIL", reason, before=before, arrived=arrived, observations=obs_list,
                            console=console, crash_log=crash, when=when, **extra)

    if crash:
        return fail("NEW_CRASH_LOG", obs_list[-1] if obs_list else None)
    if not alive:
        return fail("PROCESS_EXIT", obs_list[-1] if obs_list else None)
    if cell_matches(spec, before):
        return fail("ALREADY_AT_TARGET", before)
    first = next((i for i, o in enumerate(obs_list) if cell_matches(spec, o)), None)
    if first is None:
        loaded = [o for o in obs_list if o.get("loaded") is True]
        if not obs_list:
            return fail("NO_SAMPLES")
        return fail("WRONG_CELL" if loaded else "LOADING_NOT_FINISHED", loaded[-1] if loaded else obs_list[-1])
    arrived = obs_list[first]
    start = float(arrived.get("t") or 0.0)
    window = obs_list[first:]
    span = float(window[-1].get("t") or 0.0) - start
    if span + 1e-9 < stable_s:
        return fail("WINDOW_TOO_SHORT", arrived, arrival_s=round(start, 1), stable_s=round(span, 1))
    bad = [o for o in window if not cell_matches(spec, o)]
    if not cell_matches(spec, window[-1]) or len(bad) > MAX_BAD_SAMPLES:
        left_cell = any(o.get("loaded") is True for o in bad)
        return fail("LEFT_CELL" if left_cell else "UNRESPONSIVE", window[-1],
                    arrival_s=round(start, 1), stable_s=round(span, 1))
    return build_record(spec, "PASS", "ARRIVED_STABLE", before=before, arrived=arrived, observations=obs_list,
                        arrival_s=round(start, 1), stable_s=round(span, 1), console=console, when=when)


def run_visit(spec, *, send, sample, tick, alive, crash_probe, clock, sleep_s=POLL_S,
              arrival_timeout=ARRIVAL_TIMEOUT_S, stable_s=STABLE_S, when=None):
    """Drive one visit. send(before) types the command and returns the console outcome dict; sample() returns a
    world_state reply; tick(seconds) waits with health checks and returns True when the run was aborted;
    alive() and crash_probe() read the owned process and new crash logs. Returns (record, aborted)."""
    before = observe(sample())
    if before.get("loaded") is not True:
        return build_record(spec, "FAIL", "PRE_STATE_UNVERIFIED", before=before, crash_log=crash_probe(),
                            when=when), False
    console = send(before)
    submitted = clock()
    if not isinstance(console, dict) or console.get("status") != "SENT":
        reason = (console or {}).get("reason") if isinstance(console, dict) else None
        return build_record(spec, "FAIL", "CONSOLE_" + str(reason or "NOT_SENT"), before=before,
                            console=console, crash_log=crash_probe(), when=when), False
    observations = []
    arrived_at = None
    aborted = False
    while True:
        if tick(sleep_s):
            aborted = True
            break
        obs = observe(sample())
        obs["t"] = round(clock() - submitted, 3)
        observations.append(obs)
        if crash_probe() or not alive():
            break
        if arrived_at is None and cell_matches(spec, obs):
            arrived_at = obs["t"]
        if arrived_at is not None and obs["t"] - arrived_at >= stable_s:
            break
        if arrived_at is None and obs["t"] >= arrival_timeout:
            break
    crash = crash_probe()
    record = evaluate_visit(spec, before, observations, alive=alive(), crash=crash, console=console,
                            stable_s=stable_s, when=when)
    if aborted and record["status"] == "PASS":
        record = dict(record, status="FAIL", reason="HEALTH_CHECK_ABORTED")
    return record, aborted


BUDGET_REASON = "NATIVE_SESSION_BUDGET"


def run_visits(*, send_for, sample, tick, alive, crash_probe, clock, fits=None, **options):
    """Whiterun then the dungeon. The dungeon is not attempted after a Whiterun failure.
    send_for(command, before) returns the console outcome. fits(spec) is asked before every visit:
    False means the native session cannot hold this visit plus the restore, so the visit is NOT_RUN
    with reason NATIVE_SESSION_BUDGET (never a PASS) and the later visits follow it.
    Returns (visits dict, failure or None, aborted)."""
    visits, failure, aborted = {}, None, False
    for spec in VISITS:
        if failure:
            # a budget skip is the reason of every later visit too: the earlier visit never failed
            visits[spec["key"]] = build_record(spec, "NOT_RUN", BUDGET_REASON if failure[1] == BUDGET_REASON
                                               else "AFTER_" + failure[0].upper() + "_FAILED")
            continue
        if fits is not None and not fits(spec):
            visits[spec["key"]] = build_record(spec, "NOT_RUN", BUDGET_REASON)
            failure = (spec["key"], BUDGET_REASON)
            continue
        record, aborted = run_visit(spec, send=lambda before, spec=spec: send_for(spec["command"], before), sample=sample,
                                    tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, **options)
        if record["reason"] == "CONSOLE_" + BUDGET_REASON:   # the focus resend did not fit the session
            record = dict(record, status="NOT_RUN", reason=BUDGET_REASON)
        visits[spec["key"]] = record
        if record["status"] != "PASS":
            failure = (spec["key"], record["reason"])
    return visits, failure, aborted


def unavailable_blocks(reason):
    """Both visit blocks for a stage that could not start: whiterun FAIL, dungeon NOT_RUN."""
    return {"whiterun": build_record(VISITS[0], "FAIL", reason),
            "dungeon": build_record(VISITS[1], "NOT_RUN", "AFTER_WHITERUN_FAILED")}


def failure_reason(failure):
    """The VERIFY failure reason for the first failed visit: VISIT_<KEY>_<REASON>."""
    return "VISIT_" + failure[0].upper() + "_" + str(failure[1]).upper()


def write_visits(world_path, visits):
    """Merge `visits` into an existing modops-world.json atomically (offline helper and tests)."""
    with open(world_path, "r", encoding="utf-8-sig") as handle:
        world = _json.load(handle)
    world["visits"] = visits
    tmp = str(world_path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        _json.dump(world, handle, indent=1, ensure_ascii=False, default=str)
        handle.write("\n")
    _os.replace(tmp, world_path)
    return world
