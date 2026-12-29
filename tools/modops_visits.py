import datetime as _dt
from modops_shared import (
    geq, gg, gis, gmap, gne, gno, gseq, is_dict, is_text, leq, lgt, load_consts, mk, ndict, ng, nx, og, veq, vge,
    vget, vne, vs,
)
load_consts(globals(), "visits_c")
VISITS = (mk('key command editor_id form_id kind worldspace_form_id worldspace_editor_id', "whiterun", "coc whiterunorigin", "WhiterunOrigin",
    0x0001A27F, "exterior", WHITERUN_WORLDSPACE_ID, "WhiterunWorld"),
    mk('key command editor_id form_id kind', "dungeon", "coc bleakfallsbarrow01", "BleakFallsBarrow01", 0x000371DE, "interior"),)
VISIT_COMMANDS = tuple(spec["command"] for spec in VISITS)
def _hex_id(value):
    try:
        return int(value, 16) if is_text(value) and leq(value, 8) else None
    except ValueError: return
def observe(sample):
    if ndict(sample) or sample.get("loaded") is not True or ndict(sample.get("cell")):
        return {"loaded": False, "reason": str((sample if is_dict(sample) else {}).get("reason") or "WORLD_STATE_UNAVAILABLE")[:200]}
    cell = sample["cell"]
    _c0 = cell.get
    return mk('loaded cell_form_id cell_name exterior worldspace worldspace_form_id position',
        True, _hex_id(_c0("formId")), _c0("name"), gis(cell, "isExterior"), _c0("worldspace"),
        _hex_id(_c0("worldspaceFormId")), sample.get("position") if is_dict(sample.get("position")) else None,
    )
def cell_matches(spec, obs):
    if ndict(obs) or obs.get("loaded") is not True or gno(obs, "cell_form_id"): return False
    if veq(spec, "kind", "interior"): return obs["exterior"] is False and veq(obs, "cell_form_id", spec["form_id"])
    return (obs["exterior"] is True and geq(obs, "worldspace_form_id", spec["worldspace_form_id"]) and (ng(spec, "exact") or veq(obs, "cell_form_id",
            spec["form_id"])))
def _cell_view(obs):
    if ndict(obs) or obs.get("loaded") is not True: return {"loaded": False, "reason": og(obs, "reason")}
    fid, wid = gg(obs, 'cell_form_id worldspace_form_id')
    return mk('loaded cell_form_id cell_name exterior worldspace worldspace_form_id position',
        True, None if fid is None else f"{fid:08X}", obs.get("cell_name"), obs.get("exterior"), obs.get("worldspace"),
        None if wid is None else f"{wid:08X}", obs.get("position"),
    )
def build_record(spec, status, reason, *, before=None, arrived=None, observations=(), arrival_s=None, stable_s=None, console=None, crash_log=None, when=None):
    when = when or _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()
    record = mk('status reason command editor_id expected_form_id kind cell before time arrival_s stable_s samples crash_log',
        status, reason, spec["command"], spec["editor_id"], f"{spec['form_id']:08X}", spec["kind"], _cell_view(arrived), _cell_view(before), when,
        arrival_s, stable_s, len(observations), (str(crash_log) if crash_log is not None else "") or None,
    )
    if console is not None: record["console"] = {k: console[k] for k in _QT0 if is_dict(console) and k in console}
    return record
def evaluate_visit(spec, before, observations, *, alive, crash=None, console=None, stable_s=STABLE_S, when=None):
    obs_list = [o for o in observations if is_dict(o)]
    fail = lambda reason, arrived=None, **extra: build_record(
        spec, "FAIL", reason, before=before, arrived=arrived, observations=obs_list, console=console, crash_log=crash, when=when, **extra)
    if crash or not alive: return fail("NEW_CRASH_LOG" if crash else "PROCESS_EXIT", obs_list[-1] if obs_list else None)
    if cell_matches(spec, before): return fail("ALREADY_AT_TARGET", before)
    first = nx((i for i, o in enumerate(obs_list) if cell_matches(spec, o)))
    if first is None:
        loaded = [o for o in obs_list if gis(o, "loaded")]
        return fail("NO_SAMPLES") if not obs_list else fail("WRONG_CELL" if loaded else "LOADING_NOT_FINISHED", loaded[-1] if loaded else obs_list[-1])
    arrived = obs_list[first]
    window = obs_list[first:]
    start = float(arrived.get("t") or 0.0)
    span = float(vget(window, -1, "t") or 0.0) - float(arrived.get("t") or 0.0)
    if span + 1e-9 < stable_s: return fail("WINDOW_TOO_SHORT", arrived, arrival_s=round(start, 1), stable_s=round(span, 1))
    bad = [o for o in window if not cell_matches(spec, o)]
    if not cell_matches(spec, window[-1]) or lgt(bad, MAX_BAD_SAMPLES):
        return fail("LEFT_CELL" if any(gis(o, "loaded") for o in bad) else "UNRESPONSIVE", window[-1], arrival_s=round(start, 1), stable_s=round(span, 1))
    return build_record(spec, "PASS", "ARRIVED_STABLE", before=before, arrived=arrived, observations=obs_list, arrival_s=round(start, 1), stable_s=round(span, 1), console=console, when=when)
def run_visit(spec, *, send, sample, tick, alive, crash_probe, clock, sleep_s=POLL_S, arrival_timeout=ARRIVAL_TIMEOUT_S, stable_s=STABLE_S, when=None):
    before = observe(sample())
    refused = lambda reason, console=None: (build_record(spec, "FAIL", "NEW_CRASH_LOG" if (crash := crash_probe()) else reason if alive() else "PROCESS_EXIT", before=before, console=console, crash_log=crash, when=when), False)  # a dead game outranks the step
    if before.get("loaded") is not True: return refused("PRE_STATE_UNVERIFIED")
    console, submitted = send(before), clock()
    if ndict(console) or gne(console, "status", "SENT"):
        return refused("CONSOLE_" + str((console.get("reason") if is_dict(console) else None) or "NOT_SENT"), console)
    observations = []
    arrived_at = None
    aborted = False
    while True:
        if tick(sleep_s):
            aborted = True
            break
        obs = {**observe(sample()), 't': round(clock() - submitted, 3)}
        observations.append(obs)
        if crash_probe() or not alive(): break
        if arrived_at is None and cell_matches(spec, obs): arrived_at = obs["t"]
        if (arrived_at is not None and obs["t"] - arrived_at >= stable_s) or (arrived_at is None and vge(obs, "t", arrival_timeout)): break
    record = evaluate_visit(spec, before, observations, alive=alive(), crash=crash_probe(), console=console, stable_s=stable_s, when=when)
    return ({**record, 'status': "FAIL", 'reason': "HEALTH_CHECK_ABORTED"} if aborted and veq(record, "status", "PASS") else record), aborted
def run_visits(*, send_for, sample, tick, alive, crash_probe, clock, fits=None, **options):
    visits = {}
    failure = None
    aborted = False
    for spec in VISITS:
        if failure: visits[spec["key"]] = build_record(spec, "NOT_RUN",
                BUDGET_REASON if veq(failure, 1, BUDGET_REASON) else f"AFTER_{failure[0].upper()}_FAILED")
        elif fits is not None and not fits(spec): visits[spec["key"]], failure = build_record(spec, "NOT_RUN", BUDGET_REASON), (spec["key"], BUDGET_REASON)
        else:
            record, aborted = run_visit(spec, send=lambda b, s=spec: send_for(s["command"], b), sample=sample, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock, **options)
            if veq(record, "reason", "CONSOLE_" + BUDGET_REASON): record = {**record, 'status': "NOT_RUN", 'reason': BUDGET_REASON}
            visits[spec["key"]] = record
            if vne(record, "status", "PASS"): failure = (spec["key"], record["reason"])
    return visits, failure, aborted
def lighting_report(frames):
    frames = [f for f in frames if is_dict(f)]
    lumas = [0.0 if geq(f, "error", "SCREENSHOT_BLANK") else m for f in frames if geq(f, "error", "SCREENSHOT_BLANK") or type(m := (gmap(f,
        "image")).get("mean_luma")) in (int, float)]
    clipped = any("SKY_WHITE_CLIPPED" in (gseq(gmap(gmap(f, "image"), "visual_fidelity"), "warnings")) for f in frames)
    status, reason = _QT100 if not lumas else _QT101 if max(lumas) < PITCH_BLACK_LUMA else _QT102 if clipped or max(lumas) > OVEREXPOSED_LUMA else _QT103
    return mk('status reason mean_luma screenshots', status, reason, lumas, [f["path"] for f in frames if f.get("path")])
def failure_reason(failure): return 'VISIT_{}_{}'.format(failure[0].upper(), vs(failure, 1).upper())
