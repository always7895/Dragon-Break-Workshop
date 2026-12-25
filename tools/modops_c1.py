"""C1 quality ladder: presets (Community Shaders + INI keys) tried highest first, each on a fresh launch."""
import math
from pathlib import Path
from modops_shared import _unverified, read_json, read_json_or, write_json
SCHEMA = "modops.c1.v1"
CONFIG = Path(__file__).resolve().parent.parent / "config" / "c1-presets.json"
def _vista(key, editor_id, form_id, world_id, world): return {"key": key, "command": "coc " + editor_id.lower(), "editor_id": editor_id, "form_id": form_id, "kind": "exterior", "exact": True, "worldspace_form_id": world_id, "worldspace_editor_id": world}
VISTAS = {row["key"]: row for row in (_vista("whiterun", "WhiterunOrigin", 0x0001A27F, 0x0001A26F, "WhiterunWorld"), _vista("riften", "RiftenOrigin", 0x00042247, 0x00016BB4, "RiftenWorld"),
    _vista("windhelm", "WindhelmOrigin", 0x0003837E, 0x0001691D, "WindhelmWorld"), _vista("markarth", "MarkarthOrigin", 0x00020EE7, 0x00016D71, "MarkarthWorld"))}
COMMANDS = tuple(row["command"] for row in VISTAS.values())
def load_config(path=CONFIG):
    cfg = read_json(Path(path), encoding="utf-8")
    if len(cfg["vistas"]) != 3 or any(k not in VISTAS for k in cfg["vistas"]) or not cfg["presets"]: raise ValueError("c1 config needs 3 known exterior vistas and at least one preset")
    cfg["specs"] = [VISTAS[k] for k in cfg["vistas"]]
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
        if (sample := vista()) is None: return None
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
    """C1 trials {fg, vistas}: fg_eval, no interop credit or ceiling unless asked."""
    if on.get("fg") is not True or off.get("fg") is not False: return _unverified("FG_STATE_NOT_PROVEN", ratio_max=ratio_max)
    fps = lambda t: {r["key"]: (r.get("frame_time") or {}).get("median_fps", 0) for r in t["vistas"]}  # noqa: E731
    return fg_eval(fps(on), fps(off), ratio_max=ratio_max, interop_ms=interop_ms, fps_ceiling=fps_ceiling, refresh_hz=refresh_hz, min_samples=min_samples)
def _with_fg(preset, mode):
    return dict(preset, cs=(lambda cs: dict(cs, Upscaling=dict(cs.get("Upscaling") or {}, frameGenerationMode=mode)))(dict(preset.get("cs") or {})))
def _trial(name, variant, preset, run, apply, fg_mode, idle=dict):
    world = (idle(), apply(_with_fg(preset, fg_mode)), run())[2]
    c1 = (world := run() if world.get("reason") == "SKYRIM_ALREADY_RUNNING" and idle() else world).get("c1") or {}
    status, reason = (gate(c1) if world.get("status") == "PASS" and world.get("c1") else (world.get("status") or "UNVERIFIED", world.get("reason") or "C1_NOT_RUN"))
    return {"name": name, "variant": variant, "status": status, "reason": reason, "fg": c1.get("fg"), "vistas": c1.get("vistas") or []}
def _gain(on, off, ratio=1.15):  # FG on needs >= ratio x FG off on worst vista
    worst = lambda t, k: min((r.get("frame_time") or {}).get(k, 0) for r in t["vistas"])  # noqa: E731
    return any(worst(on, k) > ratio * worst(off, k) for k in ("p1_low_fps", "median_fps"))
def run_ladder(cfg, *, run, apply, save, readback, idle=dict, fg_capable=True):
    report, winner = {"schema": SCHEMA, "status": "FAIL", "reason": "NO_PRESET_PASSED", "presets": [], "winner": None, "fg_ab": None, "readback": None, "fg_rollback": False, "selected_fg": None}, None
    try:
        for preset in cfg["presets"]:  # FG off/on per preset (skip fg-on when PC lacks FG or <200 Hz); first passing variant wins
            off = _trial(preset["name"], "fg-off", preset, run, apply, 0, idle)
            if not fg_capable:
                report["presets"].append(off)
                if off["status"] == "PASS":
                    winner, trial, report["fg_rollback"] = _with_fg(preset, 0), off, True
                    break
                continue
            on = _trial(preset["name"], "fg-on", preset, run, apply, 1, idle)
            report["presets"] += [off, on]
            report["fg_ab"] = ab = fg_ab(on, off, cfg["fg_ratio_max"])
            if (use_on := on["status"] == "PASS" and ab["status"] == "PASS" and (off["status"] != "PASS" or _gain(on, off))) or off["status"] == "PASS":
                winner, trial, report["fg_rollback"] = _with_fg(preset, int(use_on)), (on if use_on else off), not use_on
                break
        if winner: report["selected_fg"], report["vistas"] = trial["fg"], {r["key"]: r.get("frame_time") or {} for r in trial["vistas"]}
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
def demote(profile_dir, world, apply, cfg=None):
    ft, fl = (p := world.get("perf") or {}).get("frame_time") or {}, __import__("modops_combat_qa").perf_floors(p.get("frame_generation"))[0]
    a, m = p.get("avg_fps_gated", ft.get("avg_fps")), p.get("median_fps_gated", ft.get("median_fps"))
    path, reason, presets = Path(profile_dir) / "modops-c1.json", str(world.get("reason") or ""), (cfg or load_config())["presets"]
    names, won = [q["name"] for q in presets], ((rep := read_json_or(path, {}, encoding="utf-8")).get("winner") or {}).get("name")
    if not reason.startswith(("PERF_P1_LOW_FPS_BELOW", "PERF_MEDIAN_FPS_BELOW")) or won not in names or _fps(a) and a > fl and (m is None or _fps(m) and m >= fl): return None
    fg_on = any((t["name"], t["variant"], t["status"]) == (won, "fg-on", "PASS") for t in rep.get("presets", ())) and (rep.get("fg_ab") or {}).get("status") == "PASS"
    if fg_on and not rep.get("selected_fg"): low = _with_fg(presets[names.index(won)], 1)
    elif won != names[-1]: low = _with_fg(presets[names.index(won) + 1], 0)
    else: return None
    rep.update(status="UNVERIFIED", reason="C1_PERF_DEMOTED", vistas={}, fg_rollback=False, winner={"name": low["name"], "preset": low}, selected_fg=low["name"] == won, perf_fallback={"from": won, "to": low["name"], "fg": low["cs"]["Upscaling"]["frameGenerationMode"], "reason": reason, "frame_time": ft or None, "history": [*(rep.get("perf_fallback") or {}).get("history", ()), won]})
    write_json(path, rep), apply(low)
    return rep["perf_fallback"]
