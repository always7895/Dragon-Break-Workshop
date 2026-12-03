"""C1 quality ladder: presets (Community Shaders + INI keys) tried highest first, each on a fresh launch."""
from pathlib import Path
import modops_l3
from modops_shared import read_json
SCHEMA = "modops.c1.v1"
CONFIG = Path(__file__).resolve().parent.parent / "config" / "c1-presets.json"
def load_config(path=CONFIG):
    cfg = read_json(Path(path), encoding="utf-8")
    keys = {spec["key"]: spec for spec in modops_l3.CHAIN if spec["kind"] == "exterior"}
    if len(cfg["vistas"]) != 3 or any(k not in keys for k in cfg["vistas"]) or not cfg["presets"]:
        raise ValueError("c1 config needs 3 exterior vistas from modops_l3.CHAIN and at least one preset")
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
def fg_ab(on, off, ratio_max):
    if on.get("fg") is not True or off.get("fg") is not False: return {"status": "UNVERIFIED", "reason": "FG_STATE_NOT_PROVEN", "ratio_max": ratio_max}
    a = {r["key"]: (r.get("frame_time") or {}).get("median_fps", 0) for r in on["vistas"]}
    b = {r["key"]: (r.get("frame_time") or {}).get("median_fps", 0) for r in off["vistas"]}
    rows = {k: round(b[k] / a[k], 3) for k in a.keys() & b.keys() if a[k] > 0 and b[k] > 0}
    if len(rows) < 3: return {"ratios": rows, "ratio_max": ratio_max, "status": "UNVERIFIED", "reason": "FG_AB_SAMPLES_MISSING"}
    worst = max(rows.values())
    ok = worst <= ratio_max
    return {"ratios": rows, "ratio_max": ratio_max, "worst": worst, "status": "PASS" if ok else "FAIL", "reason": "FG_AB_WITHIN_RATIO" if ok else "FG_FRAME_TIME_ABOVE_RATIO"}
def _trial(name, variant, preset, run, apply, fg_mode=None):
    if fg_mode is not None:
        cs = dict(preset.get("cs") or {})
        cs["Upscaling"] = dict(cs.get("Upscaling") or {}, frameGenerationMode=fg_mode)
        preset = dict(preset, cs=cs)
    apply(preset)
    world = run()
    c1 = world.get("c1") or {}
    status, reason = (gate(c1) if world.get("status") == "PASS" and world.get("c1") else (world.get("status") or "UNVERIFIED", world.get("reason") or "C1_NOT_RUN"))
    return {"name": name, "variant": variant, "status": status, "reason": reason, "fg": c1.get("fg"), "vistas": c1.get("vistas") or []}
def run_ladder(cfg, *, run, apply, save, readback):
    report, winner = {"schema": SCHEMA, "status": "FAIL", "reason": "NO_PRESET_PASSED", "presets": [], "winner": None, "fg_ab": None, "readback": None}, None
    try:
        for preset in cfg["presets"]:
            trial = _trial(preset["name"], "as-is", preset, run, apply)
            report["presets"].append(trial)
            if trial["status"] == "PASS":
                winner = preset
                break
        if winner:
            on = trial if trial["fg"] is True else _trial(winner["name"], "fg-on", winner, run, apply, 1)
            off = _trial(winner["name"], "fg-off", winner, run, apply, 0)
            report["presets"] += [t for t in (on, off) if t is not trial]
            report["fg_ab"] = fg_ab(on, off, cfg["fg_ratio_max"])
    finally:
        report["winner"] = {"name": winner["name"], "preset": winner} if winner else None
        save(report)
        apply(None)
    if winner:
        report["readback"] = readback()
        s0, s1 = report["fg_ab"]["status"], report["readback"]["status"]
        report.update(status="PASS" if (s0, s1) == ("PASS", "PASS") else ("FAIL" if "FAIL" in (s0, s1) else "UNVERIFIED"), reason="C1_PASS" if (s0, s1) == ("PASS", "PASS") else (("FG_AB_" + s0) if s0 != "PASS" else ("READBACK_" + s1)))
    save(report)
    return report
