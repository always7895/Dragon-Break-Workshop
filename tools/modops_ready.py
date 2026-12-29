"""The last gate, "playable from MO2", and `due`: may the service start a go now? Starts nothing."""
import contextlib, ctypes, json, os, re, shutil, time
from pathlib import Path
import modops_hostlock as lock
from modops_hostlock import MIN_FREE
from modops_shared import (
    enabled_mods, file_mtime, ga, hash_file, is_dict, is_text, process_start, profile_text, read_json,
    read_json_dict as _dict, sha256_json, write_json,
)
ROOT = Path(__file__).resolve().parents[1]
TEXT, MAX_TRIES, WEEK_S, FILES = read_json(ROOT / "config" / "ready-messages.json"), 2, 604800, ("toolkit", "catalogue")
DAY_S, DAY_RUNS, TRY_FOR_S, PAUSE_S = 86400, 8, 12 * 3600, 3600
PASSING = re.compile(r"(?i)URLError|HTTPError|Connection\w*Error|RemoteDisconnected|getaddrinfo|timed out|host lock|launch refused|free VRAM|AI 額度用完|AI quota")
def words(ctx): return TEXT["en"] if getattr(ctx, "lang", "zh") == "en" else TEXT
def _sep(ctx, semi=False): return ("; " if semi else ", ") if words(ctx) is not TEXT else ("；" if semi else "、")
def _say(ctx, key, *args): return words(ctx)["details"][key].format(*args)
def _at(ctx, name): return Path(ctx.profile_dir) / name
def _receipt(ctx, name): return _dict(_at(ctx, name))
def _mtime(path): return file_mtime(path) or 0.0
def state_hash(ctx): return __import__("modops_audit").receipt_state_hash(Path(ctx.profile_dir).parents[1], Path(ctx.profile_dir).name)
def inputs(ctx):
    files = [*(ROOT / "tools").glob("*.py"), *(p for p in (ROOT / "config").rglob("*.json") if not p.name.startswith("local-settings") and p != Path(ctx.catalogue))]
    return {"catalogue": hash_file(ctx.catalogue), "toolkit": sha256_json({p.relative_to(ROOT).as_posix(): hash_file(p) for p in sorted(files)}), **__import__("modops_audit").choices(ctx)}
def changed(ctx, now=None):
    was, now = _receipt(ctx, "modops-done.json").get("inputs") or {}, now or inputs(ctx)
    new = {k.split()[0] for k in now if was.get(k) != now[k] and (k in FILES or None not in (was.get(k), now[k]))}
    return [f"{k.upper()}_CHANGED" for k in ("language", "size", "hardware", *FILES) if k in new]
def ai_note(ctx):  # the same words until it is solved, so the tray tells it once
    import modops_models as models
    said = [words(ctx)["ai"][why].format(name) for name, why in models.lacking()]
    return "".join(said + [words(ctx)["ai"]["PAID"].format(models.PAID_CALLS[0])] * bool(models.PAID_CALLS[0]))
def dry_judges(ctx):
    import modops_models as models
    models.detect(profile_dir=ctx.profile_dir)
    return [name for name, why in models.lacking() if why == "QUOTA_EXHAUSTED"]
def gpu_note(ctx):  # guard_play leaves other people's AI servers alone and names them
    kept = _dict(lock.lock_path().with_name("gpu-kept.json"))
    return _say(ctx, "gpu_kept", _sep(ctx).join(kept["names"])) if kept.get("names") and time.time() - kept["at"] < DAY_S else ""
def low_disk(ctx):
    drives = {Path(p).drive: p for p in (ctx.mo2, ctx.ini) if Path(p).is_dir()}
    return "".join(_say(ctx, "low_disk", d) for d in sorted(drives) if shutil.disk_usage(drives[d]).free < MIN_FREE)
def _game_version(ctx, s):
    import modops
    now = modops.file_version(Path(ctx.game) / "SkyrimSE.exe")
    skse = [p.stem[7:].replace("_", ".") for p in Path(ctx.game).glob("skse64_*.dll")]
    return "" if modops.RUNTIME in skse and f"{now}.".startswith(modops.RUNTIME + ".") else _say(ctx, "game_version", now, modops.RUNTIME, _sep(ctx).join(skse) or "-")
def _done_rows(ctx, s):
    if not (rows := s["done"].get("rows")): return _say(ctx, "no_report")
    names = [r["criterion"] if words(ctx) is not TEXT else __import__("modops_done").LABEL_ZH.get(r["id"], r["id"]) for r in rows if r["status"] != "DONE"]
    return _sep(ctx).join(names[:4]) + (" " + _say(ctx, "count", len(names)) if len(names) > 4 else "")
def _tested_set(ctx, s):
    if _receipt(ctx, "modops-world.json").get("vision_mode"): s["advice"]["tested_set"] = _say(ctx, "not_viewed")
    if not (tested := s["verify"].get("state_hash")): return _say(ctx, "not_tested")
    return _say(ctx, "set_differs") if tested != state_hash(ctx) else _say(ctx, "files_differ", why) if s["live"] and (why := __import__("modops_audit").files_changed(ctx)) else ""
def _qa_leftovers(ctx, s):
    import modops_worldqa as wq
    roots = [Path(ctx.mo2) / "overwrite", Path(ctx.game) / "Data"]
    found = [n for n in enabled_mods(ctx.profile_dir) if n.startswith(wq.QA_MOD_PREFIX)] + [p.name for p in Path(ctx.profile_dir).iterdir() if wq.BACKUP_SUFFIX in p.name and p.is_file()]
    return _sep(ctx).join((found + [str(p) for r in roots for d in (wq.COC_DLL, wq.LEGACY_COC_DLL) if (p := r / d).is_file()])[:4])
def _play_settings(ctx, s):
    fade, text = read_json(ROOT / "config/settings-surface/skyrim_ini.json")["grass_fade"], "\n".join(profile_text(_at(ctx, n)) for n in ("Skyrim.ini", "SkyrimPrefs.ini"))
    have = lambda key: re.findall(rf"(?mi)^{key}[ \t]*=[ \t]*([\d.]+)", text)
    off = any(float(v) >= 9999 for v in have("fAutosaveEveryXMins"))  # the QA override
    near = [v for v in have("fGrassMaxStartFadeDistance") if float(v) < float(fade) and not __import__("modops_done").grass_off(ctx)]
    return _sep(ctx).join([_say(ctx, "autosave_off")] * off + [_say(ctx, "grass_near", near[:1] and near[0], fade)] * bool(near))
def _mo2_entry(ctx, s):
    text = (Path(ctx.mo2) / "ModOrganizer.ini").read_text(encoding="utf-8-sig")
    if not re.search(rf"(?m)^selected_profile=(?:@ByteArray\()?{re.escape(Path(ctx.profile_dir).name)}\)?\s*$", text): return _say(ctx, "mo2_profile")
    number = re.findall(r"(?m)^(\d+)\\title=SKSE\s*$", text)
    binary, arguments = ("".join(re.findall(rf"(?m)^{n}\\{key}=(.*)$", text)).strip() for n in number[:1] or ["0"] for key in ("binary", "arguments"))
    return "" if binary.casefold().endswith("skse64_loader.exe") and Path(binary).is_file() and not arguments else _say(ctx, "mo2_bad_skse")
def _base(ctx): return {n.casefold() for n in __import__("modops").implicit_game_plugins(ctx)}
def _load_order(ctx, s):
    order, plugins = ([line.strip().lstrip("*").casefold() for line in profile_text(_at(ctx, n)).splitlines() if line.strip()[:1] not in ("", "#")] for n in ("loadorder.txt", "plugins.txt"))
    base = _base(ctx)  # MO2 may list the game's own plugins in only one file
    return "" if [n for n in order if n not in base] == [n for n in plugins if n not in base] else _say(ctx, "order_differs")
def _in_job(pid):
    k32 = ctypes.WinDLL("kernel32")
    inside = ctypes.c_int(0)
    k32.OpenProcess.restype = ctypes.c_void_p
    if not (handle := k32.OpenProcess(0x1000, False, pid)): return False
    k32.IsProcessInJob(ctypes.c_void_p(handle), None, ctypes.byref(inside))
    k32.CloseHandle(ctypes.c_void_p(handle))
    return bool(inside.value)
def _pids(s, exe): return [pid for pid, (_, name) in s["processes"].items() if name.casefold() == exe]
def _mo2_process(ctx, s):
    for pid in _pids(s, "modorganizer.exe"):
        parent = s["processes"].get(at := s["processes"][pid][0], (0, ""))[1].casefold()
        born = process_start(pid)
        before = process_start(at) if parent else None
        if parent != "explorer.exe" and isinstance(before, int) and isinstance(born, int) and before <= born and _in_job(pid): return _say(ctx, "mo2_in_job")
        if not isinstance(born, int) or born / 1e7 - 11644473600 < s["ended"]: return _say(ctx, "mo2_old")
    return ""
def _newest_save(ctx, s):
    from modops_loggates import _ess_header
    import modops_saves
    if text := modops_saves.notice(ctx): s["advice"]["newest_save"] = text
    if not (new := max((_at(ctx, "saves")).glob("*.ess"), key=_mtime, default=None)): return ""
    if new.name.casefold().startswith("modops"): return _say(ctx, "test_save", new.name)
    bad = ""
    try: _ess_header(new)
    except (OSError, ValueError): bad = new.name
    if not bad and (sk := new.with_suffix(".skse")).is_file():
        with contextlib.suppress(OSError):
            if not sk.stat().st_size: bad = sk.name
    if bad:
        played = Path(bk) / "played" if (bk := ga(ctx, "backup")) else None
        idx = _dict(played / "index.json") if played else {}
        def _ok(p):
            try: return p.is_file() and bool(_ess_header(p) or 1) and not ((cs := p.with_suffix(".skse")).is_file() and not cs.stat().st_size)
            except (OSError, ValueError): return False
        cands = sorted(
            ((k == new.name or k.endswith("-" + new.stem), _mtime(p), i, p)
             for i, (k, v) in enumerate(idx.items()) if is_dict(v)
             and (p := Path(vp) if is_text(vp := v.get("path")) and vp else (played / f"{k}.ess" if played and ".ess" in v else None))),
            reverse=True,
        )
        bp = next((str(p) for _, _, _, p in cands if _ok(p)), "")
        s["advice"]["newest_save"] = _say(ctx, "bad_save", bad) + (f" ({bp})" if bp else "")
    return ""
def _install_health(ctx, s):
    s["advice"]["install_health"] = low_disk(ctx) + ai_note(ctx)
    crash = __import__("modops_audit")._latest_crash(ctx)
    return _sep(ctx).join([_say(ctx, "over_capacity")] * (_receipt(ctx, "modops-capacity.json").get("over_capacity") is True) + [_say(ctx, "crash", crash.get("module") or crash.get("log"))] * (crash.get("status") == "DIAGNOSED" and not crash.get("stale")))
def _world_tour(ctx, s):
    s["advice"]["world_tour"] = _say(ctx, *(tour := __import__("modops_tour")).state(ctx))
    return _sep(ctx, True).join(tour.blockers(ctx)[:3]) if s["live"] else ""  # a go ends before the next look
CHECKS = {name: globals()["_" + name] for name in TEXT["checks"]}
def gate(ctx, *, done=None, verify=None, deep=True, processes=None):
    from modops_stability import _toolhelp_processes
    folder = Path(ctx.profile_dir)
    rows = []
    end = words(ctx)["gate"][-1]
    s = {"done": done or _receipt(ctx, "modops-done.json"), "verify": verify or _receipt(ctx, "modops-verify.json"), "deep": deep, "live": not done, "advice": {},
        "ended": time.time() if done else max(_mtime(folder / "modops-verify.json"), _mtime(folder / "modops-done.json")), "processes": _toolhelp_processes() if processes is None else processes}
    for cid, check in CHECKS.items():
        label, wrong, repair = words(ctx)["checks"][cid]
        try: detail = check(ctx, s)
        except Exception as exc: detail = _say(ctx, "unreadable", type(exc).__name__)
        rows.append({"id": cid, "ok": not detail, "label": label, "zh": "".join(part + end for part in (wrong.format(detail), repair)).strip() if detail else s["advice"].get(cid, "")})
    return {"ready": all(r["ok"] for r in rows), "blockers": [r["id"].upper() for r in rows if not r["ok"]], "checks": rows, "words": words(ctx)["gate"]}
def reconfirm(ctx):
    done = _receipt(ctx, "modops-done.json")
    kept = {k: v for k, v in (done.get("inputs") or {}).items() if k not in FILES and v is not None}
    write_json(_at(ctx, "modops-done.json"), {**done, "inputs": {**inputs(ctx), **kept}, "go_started": time.time()})
    return gate(ctx)
def gate_lines(result):
    ask, yes, no, good, bad, colon, _ = result.get("words") or TEXT["gate"]
    return [ask + (yes if result["ready"] else no)] + [good + r["label"] + (colon + r["zh"].lstrip()) * bool(r["zh"].strip()) if r["ok"] else bad + r["zh"] for r in result["checks"]]
def due(ctx, *, count=True):
    import modops_saves as saves
    from modops_stability import _toolhelp_processes
    say = lambda action, reason, *details: {"action": action, "reason": reason, "zh": (ended + " " * bool(ended and not ended.endswith(" ") and words(ctx) is not TEXT)) + words(ctx)["due"][reason].format(*details) + low_disk(ctx) * (reason != "DISK_SHORT")}
    ended = ""
    if not Path(ctx.profile_dir, "plugins.txt").is_file(): return say("WAIT", "NOT_INSTALLED")
    s = {"processes": _toolhelp_processes(strict=True)}
    if count and not _pids(s, "skyrimse.exe") and not (lock.lock_path().is_file() and lock._dead_record(lock.lock_path()) is False): ended = saves.catch_up(ctx)
    done, now, memo, result = _receipt(ctx, "modops-done.json"), inputs(ctx), _receipt(ctx, "modops-due.json"), gate(ctx, deep=False, processes=s["processes"])
    store = lambda **new: count and write_json(_at(ctx, "modops-due.json"), {**memo, **new})
    new, missing, growing = __import__("modops_audit").arrived(ctx, done.get("go_started") or _mtime(_at(ctx, "modops-done.json")))
    import modops_tour as tour
    red = [b for b in result["blockers"] if b not in ("MO2_PROCESS", "WORLD_TOUR")] + ["TOUR_REPAIR"] * bool(tour.repairs_pending(ctx))
    why = (["GAME_UPDATED"] * ("GAME_VERSION" in red) + ["NEW_ARCHIVE"] * bool(new) + changed(ctx, now) + red + [""])[0]
    if not why and "MO2_PROCESS" in result["blockers"]: return say("WAIT", "MO2_OLD")
    runs = [r for r in memo.get("runs") or () if time.time() - r[0] < DAY_S]
    if not why:  # a hold or a failed weekly look never hides READY
        checked = memo.get("checked") or time.time()
        weekly = time.time() - checked > WEEK_S and not lock.hold(s["processes"], ctx.mo2, growing)[0]
        if weekly or not memo.get("checked"): store(checked=time.time() if weekly else checked, run="WEEKLY_CHECK" if weekly else "")
        if weekly: return say("RUN", "WEEKLY_CHECK")
        if sum(r[1] == "TOUR" and time.time() - r[0] < TRY_FOR_S for r in runs) < MAX_TRIES and not lock.hold(s["processes"], ctx.mo2, growing)[0] and tour.wanted(ctx):
            store(checked=checked, runs=[*runs, [time.time(), "TOUR"]], run="TOUR")
            return say("TOUR", "TOUR")
        if not result["ready"]: return say("WAIT", "WORLD_TOUR", _sep(ctx, True).join(tour.blockers(ctx)[:3]))
        return {**(answer := say("READY", "READY")), "zh": answer["zh"] + ai_note(ctx) + gpu_note(ctx) + saves.notice(ctx)}
    key = sha256_json([why, now, state_hash(ctx), new])
    verify = _receipt(ctx, "modops-verify.json")
    last = next((r for r in reversed(runs) if r[1] != "TOUR"), None)
    if passing := last and bool(last[0] > _mtime(_at(ctx, "modops-verify.json")) or PASSING.search(str(verify.get("error")))): last[1] = ""  # that was no try
    back = (used := sum(r[1] == key and time.time() - r[0] < TRY_FOR_S for r in runs) >= MAX_TRIES) and not result["ready"] and saves.can_fall_back(ctx)
    if used and not back:
        error = str(verify.get("error") or "")
        if missing and re.search(r"(?i)nexus|下載", error):
            with contextlib.suppress(Exception):
                if (pg := Path(ctx.downloads) / "modops-nexus-click.html").is_file() and f'lang="{words(ctx)["page"]["html"]}"' not in pg.read_text(encoding="utf-8", errors="ignore")[:256]:
                    import modops_add as ma, modops_owner_click as oc
                    oc.write_page_with_state(ctx, ma.pending_nexus_click_entries(pg))
            return say("WAIT", "NEXUS_DOWNLOADS", len(missing))
        has_zh = bool(re.search("[一-鿿]", error))
        cause = error if (has_zh if words(ctx) is TEXT else bool(error and not has_zh and "\n" not in error)) else next((r["zh"] for r in result["checks"] if not r["ok"]), why)
        return say("WAIT", "TRIES_USED", cause)
    if sum(r[1] != "TOUR" for r in runs) >= DAY_RUNS: return say("WAIT", "DAY_LIMIT", DAY_RUNS)
    if passing and time.time() - last[0] < PAUSE_S: return say("WAIT", "RETRY_LATER")
    held, detail = lock.hold(s["processes"], ctx.mo2, growing)
    if held: return say("WAIT", held, detail)
    if back: why, key = "FALL_BACK", saves.plan_fall_back(ctx) or ""
    store(runs=[*runs, [time.time(), key]], run=why)
    return say("RUN", why)
def run_due(make_context):
    try: answer = due(make_context())
    except Exception as exc: answer = {"action": "WAIT", "reason": "CHECK_ERROR", "zh": __import__("modops_shared").say("due", "CHECK_ERROR", type(exc).__name__)}
    print(json.dumps(answer, ensure_ascii=False))
    return 0
