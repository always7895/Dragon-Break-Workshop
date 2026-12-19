"""C1 quality ladder: presets (Community Shaders + INI keys) tried highest first, each on a fresh launch."""
import math
from pathlib import Path
import modops_l3
from modops_shared import read_json
SCHEMA = "modops.c1.v1"
CONFIG = Path(__file__).resolve().parent.parent / "config" / "c1-presets.json"
def load_config(path=CONFIG):
    cfg = read_json(Path(path), encoding="utf-8")
    keys = {spec["key"]: spec for spec in modops_l3.CHAIN if spec["kind"] == "exterior"}
    if len(cfg["vistas"]) != 3 or any(k not in keys for k in cfg["vistas"]) or not cfg["presets"]: raise ValueError("c1 config needs 3 exterior vistas from modops_l3.CHAIN and at least one preset")
    cfg["specs"] = [keys[k] for k in cfg["vistas"]]
    return cfg
def run_stage(specs, *, hop, vista, warmup_s, wait, fg):
    rows = []
    for spec in specs:
        record, aborted = hop(spec)
        if aborted: return None
        if record["status"] != "PASS":
            rows.append({"key": spec["key"], "status": "FAIL", "reason": "HOP_" + str(record["reason"])})
            break
        if wait(warmup_s): return None
        sample = vista()
        if sample is None: return None
        rows.append(dict(sample, key=spec["key"], frame_generation=fg))
    return rows
def gate(c1, count=3):
    rows = (c1 or {}).get("vistas") or []
    bad = next((r for r in rows if r["status"] != "PASS"), None)
    return (bad["status"], bad["reason"]) if bad else (("PASS", "C1_GATES_MET") if len(rows) >= count else ("UNVERIFIED", "C1_VISTAS_MISSING"))
def _fps(v): return type(v) in (int, float) and math.isfinite(v) and v > 0
def fg_eval(on_fps, off_fps, *, ratio_max=1.25, interop_ms=1.0, fps_ceiling=120.0, refresh_hz=None, min_samples=3):
    """{vista: median fps} FG on/off. Ratio = off/on FPS after crediting a fixed D3D11->DX12 interop cost; FG is off when native FPS already reaches min(fps_ceiling, refresh_hz)."""
    caps = [c for c in (fps_ceiling, refresh_hz) if _fps(c)]
    keys = sorted(k for k in on_fps.keys() & off_fps.keys() if _fps(on_fps[k]) and _fps(off_fps[k]))
    out = {"ratio_max": ratio_max, "interop_ms": interop_ms, "ceiling_fps": min(caps) if caps else None}
    if len(keys) < min_samples: return dict(out, status="UNVERIFIED", reason="FG_AB_SAMPLES_MISSING", recommend="fg-off")
    ratios = {k: round(max(1000 / on_fps[k] - interop_ms, 0.0) * off_fps[k] / 1000, 3) for k in keys}
    base, worst = min(off_fps[k] for k in keys), max(ratios.values())
    out.update(ratios=ratios, worst=worst, base_fps=base)
    if caps and base >= out["ceiling_fps"]: return dict(out, status="PASS", reason="FG_OFF_HIGH_BASE_FPS", recommend="fg-off")
    ok = worst <= ratio_max
    return dict(out, status="PASS" if ok else "FAIL", recommend="fg-on" if ok else "fg-off", reason="FG_AB_WITHIN_RATIO" if ok else "FG_FRAME_TIME_ABOVE_RATIO")
def fg_ab(on, off, ratio_max, *, interop_ms=0.0, fps_ceiling=None, refresh_hz=None, min_samples=3):
    """C1 trials {fg, vistas}: fg_eval with no interop credit or ceiling unless asked."""
    if on.get("fg") is not True or off.get("fg") is not False: return {"status": "UNVERIFIED", "reason": "FG_STATE_NOT_PROVEN", "ratio_max": ratio_max}
    fps = lambda t: {r["key"]: (r.get("frame_time") or {}).get("median_fps", 0) for r in t["vistas"]}  # noqa: E731
    return fg_eval(fps(on), fps(off), ratio_max=ratio_max, interop_ms=interop_ms, fps_ceiling=fps_ceiling, refresh_hz=refresh_hz, min_samples=min_samples)
def _with_fg(preset, mode):
    cs = dict(preset.get("cs") or {})
    return dict(preset, cs=dict(cs, Upscaling=dict(cs.get("Upscaling") or {}, frameGenerationMode=mode)))
def _trial(name, variant, preset, run, apply, fg_mode=None):
    apply(preset if fg_mode is None else _with_fg(preset, fg_mode))
    world = run()
    c1 = world.get("c1") or {}
    status, reason = (gate(c1) if world.get("status") == "PASS" and world.get("c1") else (world.get("status") or "UNVERIFIED", world.get("reason") or "C1_NOT_RUN"))
    return {"name": name, "variant": variant, "status": status, "reason": reason, "fg": c1.get("fg"), "vistas": c1.get("vistas") or []}
def run_ladder(cfg, *, run, apply, save, readback):
    report, winner = {"schema": SCHEMA, "status": "FAIL", "reason": "NO_PRESET_PASSED", "presets": [], "winner": None, "fg_ab": None, "readback": None, "fg_rollback": False, "selected_fg": None}, None
    try:
        for preset in cfg["presets"]:
            report["presets"].append(trial := _trial(preset["name"], "as-is", preset, run, apply))
            if trial["status"] == "PASS":
                winner = preset
                break
        if winner and ((winner.get("cs") or {}).get("Upscaling") or {}).get("frameGenerationMode") == 0:  # FG-off policy: no FG A/B trials
            report["selected_fg"], report["vistas"] = trial["fg"], {r["key"]: r.get("frame_time") or {} for r in trial["vistas"]}
        elif winner:
            on, off = (trial if trial["fg"] is True else _trial(winner["name"], "fg-on", winner, run, apply, 1)), _trial(winner["name"], "fg-off", winner, run, apply, 0)
            report["presets"] += [t for t in (on, off) if t is not trial]
            report["fg_ab"] = fg_ab(on, off, cfg["fg_ratio_max"])
            if report["fg_ab"]["status"] == "FAIL" and off["status"] == "PASS":  # FG frame time above the ratio: keep the verified FG-off trial
                winner, trial, report["fg_rollback"] = _with_fg(winner, 0), off, True
            report["selected_fg"], report["vistas"] = trial["fg"], {r["key"]: r.get("frame_time") or {} for r in trial["vistas"]}
    finally:
        report["winner"] = {"name": winner["name"], "preset": winner} if winner else None
        save(report)
        apply(None)
    if winner:
        report["readback"] = readback()
        s0, s1 = "PASS" if report["fg_rollback"] or report["fg_ab"] is None else report["fg_ab"]["status"], report["readback"]["status"]
        report.update(status="PASS" if (s0, s1) == ("PASS", "PASS") else ("FAIL" if "FAIL" in (s0, s1) else "UNVERIFIED"), reason=("C1_PASS_FG_OFF" if report["fg_rollback"] else "C1_PASS") if (s0, s1) == ("PASS", "PASS") else (("FG_AB_" + s0) if s0 != "PASS" else ("READBACK_" + s1)))
    save(report)
    return report
