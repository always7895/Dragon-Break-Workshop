"""In-world visits for the done report: Whiterun (exterior) and Bleak Falls Barrow (dungeon interior)."""
import datetime as _dt
SCHEMA = "modops.visits.v1"
ARRIVAL_TIMEOUT_S, STABLE_S, POLL_S, MAX_BAD_SAMPLES = 90.0, 5.0, 1.0, 2
BUDGET_REASON, WHITERUN_WORLDSPACE_ID = "NATIVE_SESSION_BUDGET", 0x0001A26F
VISITS = ({"key": "whiterun", "command": "coc whiterunorigin", "editor_id": "WhiterunOrigin", "form_id": 0x0001A27F, "kind": "exterior", "worldspace_form_id": WHITERUN_WORLDSPACE_ID, "worldspace_editor_id": "WhiterunWorld"},
    {"key": "dungeon", "command": "coc bleakfallsbarrow01", "editor_id": "BleakFallsBarrow01", "form_id": 0x000371DE, "kind": "interior"},)
PITCH_BLACK_LUMA, OVEREXPOSED_LUMA = 3.0, 235.0
VISIT_COMMANDS = tuple(spec["command"] for spec in VISITS)
def _hex_id(value):
    try:
        return int(value, 16) if isinstance(value, str) and len(value) == 8 else None
    except ValueError: return None
def observe(sample):
    if not isinstance(sample, dict) or sample.get("loaded") is not True or not isinstance(sample.get("cell"), dict):
        return {"loaded": False, "reason": str((sample if isinstance(sample, dict) else {}).get("reason") or "SKYLINK_UNAVAILABLE")[:200]}
    cell = sample["cell"]
    return {"loaded": True, "cell_form_id": _hex_id(cell.get("formId")), "cell_name": cell.get("name"), "exterior": cell.get("isExterior") is True, "worldspace": cell.get("worldspace"), "worldspace_form_id": _hex_id(cell.get("worldspaceFormId")),
            "position": sample.get("position") if isinstance(sample.get("position"), dict) else None}
def cell_matches(spec, obs):
    if not isinstance(obs, dict) or obs.get("loaded") is not True or obs.get("cell_form_id") is None: return False
    if spec["kind"] == "interior": return obs["exterior"] is False and obs["cell_form_id"] == spec["form_id"]
    return (obs["exterior"] is True and obs.get("worldspace_form_id") == spec["worldspace_form_id"] and (not spec.get("exact") or obs["cell_form_id"] == spec["form_id"]))
def _cell_view(obs):
    if not isinstance(obs, dict) or obs.get("loaded") is not True: return {"loaded": False, "reason": (obs or {}).get("reason")}
    fid, wid = obs.get("cell_form_id"), obs.get("worldspace_form_id")
    return {"loaded": True, "cell_form_id": None if fid is None else f"{fid:08X}", "cell_name": obs.get("cell_name"), "exterior": obs.get("exterior"), "worldspace": obs.get("worldspace"),
            "worldspace_form_id": None if wid is None else f"{wid:08X}", "position": obs.get("position")}
def build_record(spec, status, reason, *, before=None, arrived=None, observations=(), arrival_s=None, stable_s=None, console=None, crash_log=None, when=None):
    when = when or _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()
    record = {"status": status, "reason": reason, "command": spec["command"], "editor_id": spec["editor_id"], "expected_form_id": f"{spec['form_id']:08X}", "kind": spec["kind"], "cell": _cell_view(arrived),
              "before": _cell_view(before), "time": when, "arrival_s": arrival_s, "stable_s": stable_s, "samples": len(observations), "crash_log": (str(crash_log) if crash_log is not None else "") or None}
    if console is not None: record["console"] = {k: console[k] for k in ("status", "reason", "keys", "command_at") if isinstance(console, dict) and k in console}
    return record
def evaluate_visit(spec, before, observations, *, alive, crash=None, console=None, stable_s=STABLE_S, when=None):
    obs_list = [o for o in observations if isinstance(o, dict)]
    fail = lambda reason, arrived=None, **extra: build_record(
        spec, "FAIL", reason, before=before, arrived=arrived, observations=obs_list, console=console, crash_log=crash, when=when, **extra)
    if crash or not alive: return fail("NEW_CRASH_LOG" if crash else "PROCESS_EXIT", obs_list[-1] if obs_list else None)
    if cell_matches(spec, before): return fail("ALREADY_AT_TARGET", before)
    first = next((i for i, o in enumerate(obs_list) if cell_matches(spec, o)), None)
    if first is None:
        loaded = [o for o in obs_list if o.get("loaded") is True]
        return fail("NO_SAMPLES") if not obs_list else fail("WRONG_CELL" if loaded else "LOADING_NOT_FINISHED", loaded[-1] if loaded else obs_list[-1])
    arrived, window = obs_list[first], obs_list[first:]
    start, span = float(arrived.get("t") or 0.0), float(window[-1].get("t") or 0.0) - float(arrived.get("t") or 0.0)
    if span + 1e-9 < stable_s: return fail("WINDOW_TOO_SHORT", arrived, arrival_s=round(start, 1), stable_s=round(span, 1))
    bad = [o for o in window if not cell_matches(spec, o)]
    if not cell_matches(spec, window[-1]) or len(bad) > MAX_BAD_SAMPLES:
        return fail("LEFT_CELL" if any(o.get("loaded") is True for o in bad) else "UNRESPONSIVE", window[-1], arrival_s=round(start, 1), stable_s=round(span, 1))
    return build_record(spec, "PASS", "ARRIVED_STABLE", before=before, arrived=arrived, observations=obs_list, arrival_s=round(start, 1), stable_s=round(span, 1), console=console, when=when)
def run_visit(spec, *, send, sample, tick, alive, crash_probe, clock, sleep_s=POLL_S, arrival_timeout=ARRIVAL_TIMEOUT_S, stable_s=STABLE_S, when=None):
    before = observe(sample())
    refused = lambda reason, console=None: (build_record(spec, "FAIL", "NEW_CRASH_LOG" if (crash := crash_probe()) else reason if alive() else "PROCESS_EXIT", before=before, console=console, crash_log=crash, when=when), False)  # a dead game outranks the step
    if before.get("loaded") is not True: return refused("PRE_STATE_UNVERIFIED")
    console, submitted = send(before), clock()
    if not isinstance(console, dict) or console.get("status") != "SENT":
        return refused("CONSOLE_" + str((console.get("reason") if isinstance(console, dict) else None) or "NOT_SENT"), console)
    observations, arrived_at, aborted = [], None, False
    while True:
        if tick(sleep_s):
            aborted = True
            break
        obs = dict(observe(sample()), t=round(clock() - submitted, 3))
        observations.append(obs)
        if crash_probe() or not alive(): break
        if arrived_at is None and cell_matches(spec, obs): arrived_at = obs["t"]
        if (arrived_at is not None and obs["t"] - arrived_at >= stable_s) or (arrived_at is None and obs["t"] >= arrival_timeout): break
    record = evaluate_visit(spec, before, observations, alive=alive(), crash=crash_probe(), console=console, stable_s=stable_s, when=when)
    return (dict(record, status="FAIL", reason="HEALTH_CHECK_ABORTED") if aborted and record["status"] == "PASS" else record), aborted
def run_visits(*, send_for, sample, tick, alive, crash_probe, clock, fits=None, **options):
    visits, failure, aborted = {}, None, False
    for spec in VISITS:
        if failure: visits[spec["key"]] = build_record(spec, "NOT_RUN", BUDGET_REASON if failure[1] == BUDGET_REASON else f"AFTER_{failure[0].upper()}_FAILED")
        elif fits is not None and not fits(spec): visits[spec["key"]], failure = build_record(spec, "NOT_RUN", BUDGET_REASON), (spec["key"], BUDGET_REASON)
        else:
            record, aborted = run_visit(spec, send=lambda b, s=spec: send_for(s["command"], b), sample=sample, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, **options)
            if record["reason"] == "CONSOLE_" + BUDGET_REASON: record = dict(record, status="NOT_RUN", reason=BUDGET_REASON)
            visits[spec["key"]] = record
            if record["status"] != "PASS": failure = (spec["key"], record["reason"])
    return visits, failure, aborted
def lighting_report(frames):
    """Only a pitch-black or blank render in every frame fails; overexposure is report-only, because grabbing an HDR swapchain clips highlights."""
    frames = [f for f in frames if isinstance(f, dict)]
    lumas = [0.0 if f.get("error") == "SCREENSHOT_BLANK" else m for f in frames if f.get("error") == "SCREENSHOT_BLANK" or type(m := (f.get("image") or {}).get("mean_luma")) in (int, float)]
    clipped = any("SKY_WHITE_CLIPPED" in (((f.get("image") or {}).get("visual_fidelity") or {}).get("warnings") or ()) for f in frames)
    status, reason = ("UNVERIFIED", "ARRIVAL_LUMA_MISSING") if not lumas else ("FAIL", "PITCH_BLACK") if max(lumas) < PITCH_BLACK_LUMA else ("UNVERIFIED", "HDR_CAPTURE_UNVERIFIED") if clipped or max(lumas) > OVEREXPOSED_LUMA else ("PASS", "LIGHTING_OK")
    return {"status": status, "reason": reason, "mean_luma": lumas, "screenshots": [f["path"] for f in frames if f.get("path")]}
def unavailable_blocks(reason): return {"whiterun": build_record(VISITS[0], "FAIL", reason), "dungeon": build_record(VISITS[1], "NOT_RUN", "AFTER_WHITERUN_FAILED")}
def failure_reason(failure): return f"VISIT_{failure[0].upper()}_{str(failure[1]).upper()}"
