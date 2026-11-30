"""C1 quality ladder: presets (Community Shaders + INI keys) tried highest first, each on a fresh launch.

Pure logic; everything live is injected (run, apply, save, readback), so this module launches nothing.
A preset passes when all vistas pass the existing perf floors (modops_combat_qa evaluate_vista_perf with
the frame-generation floors 60 / 45). The first passing preset is kept; the same preset then runs with
frame generation off and the rendered frame time on/off must stay within fg_ratio_max.
"""
import json
from pathlib import Path

import modops_l3

SCHEMA = "modops.c1.v1"
CONFIG = Path(__file__).resolve().parent.parent / "config" / "c1-presets.json"


def load_config(path=CONFIG):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    keys = {spec["key"]: spec for spec in modops_l3.CHAIN if spec["kind"] == "exterior"}
    if len(cfg["vistas"]) != 3 or any(k not in keys for k in cfg["vistas"]) or not cfg["presets"]:
        raise ValueError("c1 config needs 3 exterior vistas from modops_l3.CHAIN and at least one preset")
    cfg["specs"] = [keys[k] for k in cfg["vistas"]]
    return cfg


def run_stage(specs, *, hop, vista, warmup_s, wait, fg):
    """Hop to each vista, warm up (shaders compile on arrival), then one locked-weather sample.
    hop(spec) -> (record, aborted); vista() -> evaluated sample dict or None (aborted); wait(s) -> True when
    aborted. Returns the vista rows, or None when the run was aborted. Stops at the first failed hop."""
    rows = []
    for spec in specs:
        record, aborted = hop(spec)
        if aborted:
            return None
        if record["status"] != "PASS":
            rows.append({"key": spec["key"], "status": "FAIL", "reason": "HOP_" + str(record["reason"])})
            break
        if wait(warmup_s):
            return None
        sample = vista()
        if sample is None:
            return None
        rows.append(dict(sample, key=spec["key"], frame_generation=fg))
    return rows


def gate(c1, count=3):
    """(status, reason) of one launch's c1 block: every vista must PASS."""
    rows = (c1 or {}).get("vistas") or []
    bad = next((r for r in rows if r["status"] != "PASS"), None)
    if bad:
        return bad["status"], bad["reason"]
    return ("PASS", "C1_GATES_MET") if len(rows) >= count else ("UNVERIFIED", "C1_VISTAS_MISSING")


def fg_ab(on, off, ratio_max):
    """FG A/B on rendered frame time (1000 / median fps) at the same vistas; FAIL when the worst
    on/off ratio exceeds ratio_max. Wrong or unread FG state is UNVERIFIED, never PASS."""
    if on.get("fg") is not True or off.get("fg") is not False:
        return {"status": "UNVERIFIED", "reason": "FG_STATE_NOT_PROVEN", "ratio_max": ratio_max}
    def medians(run):
        return {r["key"]: (r.get("frame_time") or {}).get("median_fps", 0) for r in run["vistas"]}
    a, b = medians(on), medians(off)
    rows = {key: round(b[key] / a[key], 3)   # (1000 / on fps) / (1000 / off fps)
            for key in a.keys() & b.keys() if a[key] > 0 and b[key] > 0}
    out = {"ratios": rows, "ratio_max": ratio_max}
    if len(rows) < 3:
        return dict(out, status="UNVERIFIED", reason="FG_AB_SAMPLES_MISSING")
    worst = max(rows.values())
    ok = worst <= ratio_max
    return dict(out, worst=worst, status="PASS" if ok else "FAIL",
                reason="FG_AB_WITHIN_RATIO" if ok else "FG_FRAME_TIME_ABOVE_RATIO")


def _with_fg(preset, mode):
    cs = dict(preset.get("cs") or {})
    cs["Upscaling"] = dict(cs.get("Upscaling") or {}, frameGenerationMode=mode)
    return dict(preset, cs=cs)


def _trial(name, variant, preset, run, apply):
    apply(preset)
    world = run()
    c1 = world.get("c1")
    status, reason = (gate(c1) if world.get("status") == "PASS" and c1
                      else (world.get("status") or "UNVERIFIED", world.get("reason") or "C1_NOT_RUN"))
    return {"name": name, "variant": variant, "status": status, "reason": reason,
            "fg": (c1 or {}).get("fg"), "vistas": (c1 or {}).get("vistas") or []}


def run_ladder(cfg, *, run, apply, save, readback):
    """run() -> one world_qa result (fresh launch); apply(preset) writes the settings (None: kept winner or
    baseline); save(report) persists modops-c1.json, which is where tune reads the winner from."""
    report = {"schema": SCHEMA, "status": "FAIL", "reason": "NO_PRESET_PASSED", "presets": [],
              "winner": None, "fg_ab": None, "readback": None}
    winner = None
    try:
        for preset in cfg["presets"]:
            trial = _trial(preset["name"], "as-is", preset, run, apply)
            report["presets"].append(trial)
            if trial["status"] == "PASS":
                winner = preset
                break
        if winner:
            on = trial if trial["fg"] is True else _trial(winner["name"], "fg-on", _with_fg(winner, 1), run, apply)
            off = _trial(winner["name"], "fg-off", _with_fg(winner, 0), run, apply)
            report["presets"] += [t for t in (on, off) if t is not trial]
            report["fg_ab"] = fg_ab(on, off, cfg["fg_ratio_max"])
    finally:
        report["winner"] = {"name": winner["name"], "preset": winner} if winner else None
        save(report)
        apply(None)   # settles on the kept winner, or the baseline when none passed
    if winner:
        report["readback"] = readback()
        states = (report["fg_ab"]["status"], report["readback"]["status"])
        if states == ("PASS", "PASS"):
            report.update(status="PASS", reason="C1_PASS")
        else:
            report.update(status="FAIL" if "FAIL" in states else "UNVERIFIED",
                          reason=("FG_AB_" if states[0] != "PASS" else "READBACK_") + states[0 if states[0] != "PASS" else 1])
    save(report)
    return report
