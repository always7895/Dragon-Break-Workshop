"""C1 quality ladder: presets (Community Shaders + INI keys) tried highest first, each on a fresh launch."""
import math
from pathlib import Path
from modops_shared import (
    _unverified, ap_d, g0, g2, geq, glist, gmap, gt, lge, llt, lne, mk, ng, nsw, nv, nx, qa_table, read_json,
    read_json_or, sub2, text_of, upd_k, vapp, veq, vne, vno, vs, write_json,
)
SCHEMA = "modops.c1.v1"
CONFIG = Path(__file__).resolve().parent.parent / 'config/c1-presets.json'
def _vista(key, editor_id, form_id, world_id, world): return mk('key command editor_id form_id kind exact worldspace_form_id worldspace_editor_id', key,
        "coc " + editor_id.lower(), editor_id, form_id, "exterior", True, world_id, world)
VISTAS = {r[0]: _vista(*r) for r in qa_table("c1_vistas")}
COMMANDS = tuple(row["command"] for row in VISTAS.values())
def load_config(path=CONFIG):
    cfg = read_json(Path(path), encoding="utf-8")
    _c0 = cfg["vistas"]
    if lne(_c0, 3) or any(k not in VISTAS for k in _c0) or nv(cfg,
            "presets"): raise ValueError("c1 config needs 3 known exterior vistas and at least one preset")
    cfg["specs"] = [VISTAS[k] for k in _c0]
    return cfg
def run_stage(specs, *, hop, vista, warmup_s, wait, fg):
    rows = []
    for spec in specs:
        record, aborted = hop(spec)
        if aborted: return
        if vne(record, "status", "PASS"):
            ap_d(rows, 'key status reason', spec["key"], "FAIL", "HOP_" + vs(record, "reason"))
            break
        if wait(warmup_s): return
        if (sample := vista()) is None: return
        rows.append(dict(sample, key=spec["key"], frame_generation=fg))
    return rows
def gate(c1, count=3):
    rows = glist(c1 or {}, "vistas")
    bad = nx((r for r in rows if vne(r, "status", "PASS")))
    return (bad["status"], bad["reason"]) if bad else (("PASS", "C1_GATES_MET") if lge(rows, count) else ("UNVERIFIED", "C1_VISTAS_MISSING"))
def _fps(v): return type(v) in (int, float) and math.isfinite(v) and v > 0
def fg_eval(on_fps, off_fps, *, ratio_max=1.25, interop_ms=1.0, fps_ceiling=120.0, refresh_hz=None, min_samples=3):
    caps = [c for c in (fps_ceiling, refresh_hz) if _fps(c)]
    keys = sorted(k for k in on_fps.keys() & off_fps.keys() if _fps(on_fps[k]) and _fps(off_fps[k]))
    out = {"ratio_max": ratio_max, "interop_ms": interop_ms, "ceiling_fps": min(caps) if caps else None}
    if llt(keys, min_samples): return dict(out, status="UNVERIFIED", reason="FG_AB_SAMPLES_MISSING", recommend="fg-off")
    ratios = {k: round(max(1000 / on_fps[k] - interop_ms, 0.0) * off_fps[k] / 1000, 3) for k in keys}
    base = min(off_fps[k] for k in keys)
    worst = max(ratios.values())
    upd_k(out, 'ratios worst base_fps', ratios, worst, base)
    if caps and base >= out["ceiling_fps"]: return dict(out, status="PASS", reason="FG_OFF_HIGH_BASE_FPS", recommend="fg-off")
    ok = worst <= ratio_max
    return dict(out, status="PASS" if ok else "FAIL", recommend="fg-on" if ok else "fg-off", reason="FG_AB_WITHIN_RATIO" if ok else "FG_FRAME_TIME_ABOVE_RATIO")
def fg_ab(on, off, ratio_max, *, interop_ms=0.0, fps_ceiling=None, refresh_hz=None, min_samples=3):
    if on.get("fg") is not True or off.get("fg") is not False: return _unverified("FG_STATE_NOT_PROVEN", ratio_max=ratio_max)
    fps = lambda t: {r["key"]: g0(gmap(r, "frame_time"), "median_fps") for r in t["vistas"]}  # noqa: E731
    return fg_eval(fps(on), fps(off), ratio_max=ratio_max, interop_ms=interop_ms, fps_ceiling=fps_ceiling, refresh_hz=refresh_hz, min_samples=min_samples)
def _with_fg(preset, mode):
    return dict(preset, cs=(lambda cs: dict(cs, Upscaling=dict(gmap(cs, "Upscaling"), frameGenerationMode=mode)))(dict(gmap(preset, "cs"))))
def _trial(name, variant, preset, run, apply, fg_mode, idle=dict):
    world = (idle(), apply(_with_fg(preset, fg_mode)), run())[2]
    c1 = gmap(world := run() if geq(world, "reason", "SKYRIM_ALREADY_RUNNING") and idle() else world, "c1")
    status, reason = (gate(c1) if geq(world, "status", "PASS") and world.get("c1") else (world.get("status") or "UNVERIFIED",
            world.get("reason") or "C1_NOT_RUN"))
    return mk('name variant status reason fg vistas', name, variant, status, reason, c1.get("fg"), glist(c1, "vistas"))
def _gain(on, off, ratio=1.15):  # FG on needs >= ratio x FG off on worst vista
    worst = lambda t, k: min(g0(gmap(r, "frame_time"), k) for r in t["vistas"])  # noqa: E731
    return any(worst(on, k) > ratio * worst(off, k) for k in ("p1_low_fps", "median_fps"))
def run_ladder(cfg, *, run, apply, save, readback, idle=dict, fg_capable=True):
    report, winner = mk('schema status reason presets winner fg_ab readback fg_rollback selected_fg', SCHEMA, "FAIL", "NO_PRESET_PASSED", [], None,
            None, None, False, None), None
    try:
        for preset in cfg["presets"]:  # FG off/on per preset (skip fg-on when PC lacks FG or <200 Hz); first passing variant wins
            off = _trial(preset["name"], "fg-off", preset, run, apply, 0, idle)
            if not fg_capable:
                vapp(report, "presets", off)
                if veq(off, "status", "PASS"):
                    winner, trial, report["fg_rollback"] = _with_fg(preset, 0), off, True
                    break
                continue
            on = _trial(preset["name"], "fg-on", preset, run, apply, 1, idle)
            report["presets"] += [off, on]
            report["fg_ab"] = ab = fg_ab(on, off, cfg["fg_ratio_max"])
            if (use_on := veq(on, "status", "PASS") and veq(ab, "status", "PASS") and (vne(off, "status", "PASS") or _gain(on, off))) or veq(off,
                    "status", "PASS"):
                winner, trial, report["fg_rollback"] = _with_fg(preset, int(use_on)), (on if use_on else off), not use_on
                break
        if winner: report["selected_fg"], report["vistas"] = trial["fg"], {r["key"]: gmap(r, "frame_time") for r in trial["vistas"]}
    finally:
        report["winner"] = {"name": winner["name"], "preset": winner} if winner else None
        save(report)
        apply(None)
    if winner:
        report["readback"] = readback()
        s0 = "PASS" if report["fg_rollback"] or vno(report, "fg_ab") else sub2(report, "fg_ab", "status")
        s1 = sub2(report, "readback", "status")
        report.update(status="PASS" if (s0, s1) == ("PASS", "PASS") else ("FAIL" if "FAIL" in (s0, s1) else "UNVERIFIED"), reason=("C1_PASS_FG_OFF" if report["fg_rollback"] else "C1_PASS") if (s0, s1) == ("PASS", "PASS") else (("FG_AB_" + s0) if s0 != "PASS" else ("READBACK_" + s1)))
    save(report)
    return report
def demote(profile_dir, world, apply, cfg=None):
    ft = gmap(p := gmap(world, "perf"), "frame_time")
    fl = __import__("modops_combat_qa").perf_floors(p.get("frame_generation"))[0]
    a = p.get("avg_fps_gated", ft.get("avg_fps"))
    m = p.get("median_fps_gated", ft.get("median_fps"))
    path = Path(profile_dir, "modops-c1.json")
    reason = text_of(world.get("reason"))
    presets = (cfg or load_config())["presets"]
    names = [q["name"] for q in presets]
    won = g2(rep := read_json_or(path, {}, encoding="utf-8"), "winner", "name")
    if nsw(reason, ("PERF_P1_LOW_FPS_BELOW",
        "PERF_MEDIAN_FPS_BELOW")) or won not in names or _fps(a) and a > fl and (m is None or _fps(m) and m >= fl): return
    fg_on = any((t["name"], t["variant"], t["status"]) == (won, "fg-on", "PASS") for t in gt(rep, "presets")) and g2(rep, "fg_ab", "status") == "PASS"
    if fg_on and ng(rep, "selected_fg"): low = _with_fg(presets[names.index(won)], 1)
    elif won != names[-1]: low = _with_fg(presets[names.index(won) + 1], 0)
    else: return
    _c0 = low["name"]
    upd_k(rep, 'status reason vistas fg_rollback winner selected_fg perf_fallback', "UNVERIFIED", "C1_PERF_DEMOTED", {}, False, {"name": _c0,
        "preset": low}, _c0 == won, mk('from to fg reason frame_time history',
            won, _c0, sub2(low["cs"], "Upscaling", "frameGenerationMode"), reason, ft or None, [*gt(gmap(rep, "perf_fallback"), "history"), won],
        ))
    write_json(path, rep), apply(low)
    return rep["perf_fallback"]
