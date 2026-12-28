import concurrent.futures, struct, time, zlib
from pathlib import Path
import modops_vision
from modops_shared import _unverified, as_dict as _dict, is_dict, is_text, load_consts, read_json, read_json_or, sha256_bytes
from modops_worldqa import _must, _try_or
_CFG = Path(__file__).resolve().parents[1] / "config"
_PROMPTS, _QT = read_json(_CFG / "uiqa-prompts.json"), load_consts(globals(), "uiqa")
globals().update({"_" + k.upper(): v for k, v in _QT["prompts"].items()})
globals().update({k: _PROMPTS[k] for k in _PROMPT_KEYS})
CAMERA_PARTS, CAMERA_PRESENCE_PARTS = (tuple(map(tuple, _PROMPTS[k])) for k in _QT12)
def _get(d, *ks):
    for k in ks: d = d.get(k) if is_dict(d) else None
    return d
def _is_num(v): return type(v) in (int, float)
def _pick(row, *keys): return {k: row.get(k) for k in keys}
def _fpath(f): return f.get("path") if is_dict(f) else None
def _grid(frame): return g if isinstance(g := _get(frame, "image", "grid"), list) and len(g) == 144 else None
def _required(phase, mcm_gating):
    return (MENU_PHASE_REQUIRED if phase in _QT2 else set()) | (MCM_PHASE_REQUIRED if mcm_gating and phase != "menus" else set())
def question_parts(kind):
    if kind == "mcm_page": screen, ok, other = _MCM_PAGE_SCREEN + MCM_PAGE_SHAPE, _MCM_PAGE_OK, MCM_NOT_A_PAGE
    else: screen, ok, other = f"Which menu is open? Is it: {DESCRIPTION[kind]}?", "Yes: " + DESCRIPTION[kind], OTHER_CHOICES["other"]
    screen_choices = {
        "screen_ok": ok, "other": other, "loading": OTHER_CHOICES["loading"], "error": OTHER_CHOICES["error"],
        "text_overlap": _PROMPTS["OVERLAP_CHOICE"], "faded_text": _PROMPTS["FADED_CHOICE"],
        **({"no_options": _PROMPTS["NO_OPTIONS_CHOICE"]} if kind == "mcm_page" else {}),
    }
    language = _LANGUAGE_TEMPLATE.format(
        line=LANGUAGE_EXCEPTION_LINE, dyndolod=LANGUAGE_EXCEPTION_DYNDOLOD, mcm=LANGUAGE_EXCEPTION_MCM,
        max_en=modops_vision.MAX_ENGLISH_TEXT, note=LANGUAGE_KIND_NOTE.get(kind, ""),
    )
    return (
        ("screen", f"{screen} {_PROMPTS['OVERLAP_NOTE']}", screen_choices, "screen_ok"),
        ("language", language, {**_LANGUAGE_CHOICES, "missing": OTHER_CHOICES["missing"]}, "all_zh"),
    )
def english_strings(verdict):
    ans = _dict(_get(verdict, "answer"))
    if ans.get("choice") not in _QT11: return []
    return [t for t in (ans.get("english_text") or ()) if is_text(t) and t.strip()]
def log_english_text(name, verdict):
    if strings := _dict(verdict).get("english_text"):
        print(f"[ui] English text on screen {name}{' (report-only)' if verdict.get('status') == 'PASS' else ''}: " + " | ".join(strings))
    return strings or []
def two_part_verdict(path, parts, *, judge, profile_dir=None, report_only=()):
    started, report_only = time.monotonic(), tuple(report_only or ())
    def ask(part):
        key, prompt, choices, expected = part
        t0 = time.monotonic()
        v = judge(path, prompt, choices, expected, profile_dir=profile_dir)
        v = dict(v) if is_dict(v) else _unverified("VISION_BAD_VERDICT")
        v.setdefault("elapsed_s", round(time.monotonic() - t0, 3))
        if v.get("status") == "FAIL" and (note := NOT_A_DEFECT.get(_get(v, "answer", "choice"))):
            print(f"[ui] {note}: {Path(path).stem}")
            v.update(status="PASS", reason=note)
        return key, v
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(parts), thread_name_prefix="judge-part") as pool:
        done = list(pool.map(ask, parts))
    verdicts = [v for k, v in done if k not in report_only]
    fails = [v for v in verdicts if v.get("status") == "FAIL"]
    bad = [v for v in verdicts if v.get("status") != "PASS"]
    if not verdicts: status, reason = _QT100
    elif not bad: status, reason = _QT101
    elif fails: status, reason = "FAIL", fails[0].get("reason", "VISION_WRONG_CHOICE")
    else: status, reason = "UNVERIFIED", next((v["reason"] for v in bad if v.get("reason") in UNSURE), bad[0].get("reason", "VISION_NOT_VERIFIED"))
    results = dict(done)
    out = dict((fails or bad or verdicts or [done[0][1]])[0])
    if english := english_strings(results.get("language")): out["english_text"] = english
    out.update(
        status=status, reason=reason, parts=results, elapsed_s=round(time.monotonic() - started, 3),
        backends=[{"part": k, **_pick(v, "backend", "elapsed_s")} for k, v in done], screenshot=str(path),
    )
    if report_only: out["report_only"] = [{"part": k, **_pick(v, "status", "reason")} for k, v in done if k in report_only]
    return out
def _map_viewport_blank(frame):
    if (grid := _grid(frame)) is None or not all(map(_is_num, grid)): return False
    adj_h = [abs(grid[r * 16 + c] - grid[r * 16 + c + 1]) for r in range(1, 7) for c in range(1, 14)]
    return sum(adj_h) / len(adj_h) < 4.5 and max(adj_h) < 15.0
def _decode_png_luma(path):
    try: raw = Path(path).read_bytes()
    except OSError: return 0, 0, []
    if raw[:8] != b"\x89PNG\r\n\x1a\n": return 0, 0, []
    pos, w, h, bit, ctype, idat = 8, 0, 0, 8, 2, bytearray()
    while pos + 12 <= len(raw):
        ln = struct.unpack(">I", raw[pos:pos + 4])[0]
        tp = raw[pos + 4:pos + 8]
        dt = raw[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tp == b"IHDR" and len(dt) >= 10: w, h, bit, ctype = struct.unpack(">IIBB", dt[:10])
        elif tp == b"IDAT": idat.extend(dt)
    if bit != 8 or ctype not in _QT102 or w < 320 or h < 200: return 0, 0, []
    bpp = 3 if ctype == 2 else 4
    try: dec = zlib.decompress(bytes(idat))
    except zlib.error: return 0, 0, []
    stride = 1 + w * bpp
    if len(dec) < h * stride: return 0, 0, []
    rows = []
    prev = bytearray(w * bpp)
    for y in range(h):
        ft = dec[y * stride]
        cur = bytearray(dec[y * stride + 1:(y + 1) * stride])
        if ft == 1:
            for i in range(bpp, len(cur)): cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
        elif ft == 2:
            for i in range(len(cur)): cur[i] = (cur[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(len(cur)): cur[i] = (cur[i] + (((cur[i - bpp] if i >= bpp else 0) + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(len(cur)):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p0 = a + b - c
                pa = abs(p0 - a)
                pb = abs(p0 - b)
                pc = abs(p0 - c)
                cur[i] = (cur[i] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 0xFF
        prev = cur
        rows.append([(cur[i] * 77 + cur[i + 1] * 150 + cur[i + 2] * 29) >> 8 for i in range(0, len(cur), bpp)])
    return w, h, rows
def _letterbox_widget_clip(frame):
    if not (path := _fpath(frame)): return False
    w, h, rows = _decode_png_luma(path)
    if not rows: return False
    top = 0
    for y in range(h // 4):
        if sum(rows[y]) / w < 2.0: top = y + 1
        else: break
    bot = 0
    for y in range(h - 1, h - h // 4 - 1, -1):
        if sum(rows[y]) / w < 2.0: bot = h - y
        else: break
    if top < max(16, h // 30) or bot < max(16, h // 30) or abs(top - bot) > max(6, h // 90): return False
    span = min(45, h - top - bot - 1)
    if span < 30: return False
    need = int(span * 0.85)
    for y0 in (top + 1, h - bot - span):
        edges = []
        for x in range(4, w - 4):
            pos_n = neg_n = 0
            for y in range(y0, y0 + span):
                d = rows[y][x] - rows[y][x - 1]
                if d >= 18: pos_n += 1
                elif d <= -18: neg_n += 1
            if max(pos_n, neg_n) >= need and (not edges or x - edges[-1] > 4): edges.append(x)
        if len(edges) >= 3: return True
    return False
def _corner_edge_widget_clip(frame):
    w, h, rows = _decode_png_luma(path) if (path := _fpath(frame)) else _QT103
    if not rows or min(w, h) < 64 or (span := min(40, h // 4, w // 4)) < 28: return False
    need = int(span * 0.9)
    for grid, n_edges in ((rows, 3), (list(zip(*rows)), 2)):
        gh, gw = len(grid), len(grid[0])
        for y0, ey in (_QT104, (gh - span, gh - 1)):
            if sum(er := grid[ey]) / gw < 10.0 or max(er) - min(er) < 35: continue
            edges = []
            for x in range(4, gw - 4):
                ds = [grid[y][x] - grid[y][x - 1] for y in range(y0, y0 + span)]
                if max(sum(d >= 24 for d in ds), sum(d <= -24 for d in ds)) >= need and (not edges or x - edges[-1] > 4): edges.append(x)
            if len(edges) >= n_edges: return True
    return False
def ui_verdict(frame, kind, *, judge=modops_vision.judge, profile_dir=None, report_only=()):
    if not (path := _fpath(frame)): return _unverified("UI_SCREENSHOT_MISSING", backend=None, model=None, screenshot=None)
    if kind == "map" and _map_viewport_blank(frame):
        return {"status": "FAIL", "reason": "MAP_VIEWPORT_BLANK_OR_HAZE", "backend": "pixel-grid", "model": None, "screenshot": str(path)}
    if kind == "dialogue" and _letterbox_widget_clip(frame):
        return {"status": "FAIL", "reason": "WIDGET_CLIPPED_BY_LETTERBOX", "backend": "pixel-grid", "model": None, "screenshot": str(path)}
    if kind in _QT105 and _corner_edge_widget_clip(frame):
        return {"status": "FAIL", "reason": "WIDGET_CLIPPED_AT_EDGE", "backend": "pixel-grid", "model": None, "screenshot": str(path)}
    return two_part_verdict(path, question_parts(kind), judge=judge, profile_dir=profile_dir, report_only=report_only)
def interior_shadow_crush(frame):
    if not (path := _fpath(frame)): return None
    w, h, rows = _decode_png_luma(path)
    if not rows: return None
    flat = sorted(rows[y][x] for y in range(h // 10, h - h // 10, 2) for x in range(0, w, 2))
    if not flat: return None
    n = len(flat)
    p50 = flat[n // 2]
    p75 = flat[(n * 3) // 4]
    crushed = round(sum(1 for v in flat if v < 16) * 100.0 / n, 1)
    if p50 < 20 and p75 < 42 and crushed >= 45.0:
        return {
            "status": "FAIL", "reason": "INTERIOR_TOO_DARK", "backend": "pixel-grid", "model": None,
            "p50": p50, "p75": p75, "crushed_pct": crushed, "screenshot": str(path),
            "diagnosis": {
                "culprits": ["Lux / Community Shaders interior ambient"],
                "fix": "Enable IBL in interiors and lift SSGI GIStrength / Linear Lighting ambientMult",
            },
        }
    return None
def mod_health_verdict(frame, *, context="world_hud", judge=modops_vision.judge, profile_dir=None):
    if not (path := _fpath(frame)): return _unverified("MOD_HEALTH_SCREENSHOT_MISSING", context=context)
    if any(t in str(context).lower() for t in _QT10) and (crush := interior_shadow_crush(frame)):
        return dict(crush, context=context, choice="interior_too_dark")
    ask = (question_parts("play")[1][1:] if context == "play_text"
           else (_MOD_HEALTH_PROMPT.format(ctx=context.replace("_", " "), notice=_PROMPTS["NOTICE_NOTE"]), MOD_HEALTH_CHOICES, "mod_healthy"))
    if not is_dict(v := judge(path, *ask, profile_dir=profile_dir)): return _unverified("VISION_INVALID_RESULT", context=context)
    choice = PLAY_TEXT_CODES.get(c := _get(v, "answer", "choice"), c)
    out = dict(v, context=context, choice=choice, **({"english_text": text} if (text := english_strings(v)) else {}))
    if v.get("status") == "FAIL" and choice in MOD_HEALTH_DIAGNOSIS: out["diagnosis"] = MOD_HEALTH_DIAGNOSIS[choice]
    return out
def camera_verdict(frame, *, judge=modops_vision.judge, profile_dir=None, gating=False):
    if not (path := _fpath(frame)): return _unverified("CAMERA_SCREENSHOT_MISSING")
    return two_part_verdict(path, CAMERA_PRESENCE_PARTS if gating else CAMERA_PARTS, judge=judge, profile_dir=profile_dir)
def min_confidence(verdict):
    def collect(item):
        if _is_num(conf := _get(item, "answer", "confidence")): yield conf
        for part in _dict(_get(item, "parts")).values(): yield from collect(part)
    return min(collect(verdict), default=None)
def is_marginal(verdict):
    low = min_confidence(verdict) if _dict(verdict).get("status") == "PASS" else None
    return low is not None and low < MARGINAL_CONFIDENCE
def prefer_stronger(first, second, first_shot, second_shot):
    low1 = min_confidence(first)
    low2 = min_confidence(second)
    keep1 = second.get("status") == "PASS" and low1 is not None and (low2 is None or low2 <= low1)
    return {
        **(first if keep1 else second),
        "recheck": {
            "first_verdict": None if keep1 else first, "second_verdict": second if keep1 else None,
            "first_screenshot": first_shot, "second_screenshot": second_shot, "reason": "MARGINAL_CONFIDENCE",
            "marginal_below": MARGINAL_CONFIDENCE, "threshold": modops_vision.THRESHOLD, "kept": "first" if keep1 else "second",
        },
    }
def _may_use_next_page(first, report_only=()):
    screen = _dict(_get(first, "parts", "screen"))
    language = _dict(_get(first, "parts", "language"))
    choice = _get(screen, "answer", "choice")
    spoken = _get(language, "answer", "choice")
    unsure = (screen.get("reason") in UNSURE and choice != "error") or choice == "no_options"
    clean = language.get("status") == "PASS" or (language.get("reason") in UNSURE and spoken == "all_zh")
    return (unsure or (screen.get("status") == "FAIL" and choice in _QT9)) and (clean or "language" in report_only)
def _recheck_verdict(frame, extra, evaluate, *, time_left=None, deadline_reason="", first_key="first",
                     distinct_extra=False, null_model=False, next_page=None, report_only=()):
    first_shot = _fpath(frame)
    extra_path = _fpath(extra)
    expired = lambda: time_left is not None and time_left() <= 0
    if expired():
        return _unverified(deadline_reason, screenshot=first_shot, **({"backend": None, "model": None} if null_model else {}))
    if next_page:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(evaluate, (frame, {"path": next_page}))
        if _may_use_next_page(first, report_only):
            return dict(second, recheck={first_key: first, "first_screenshot": first_shot, "second_screenshot": next_page, "reason": "MCM_NEXT_PAGE"})
    else: first = evaluate(frame)
    if not extra_path or (distinct_extra and extra_path == first_shot): return first
    fading = _get(first, "parts", "screen", "answer", "choice") == "text_overlap"
    low = (fading or (first.get("status") == "UNVERIFIED" and first.get("reason") in UNSURE)
           or first.get("reason") in _QT8)
    if not (low or is_marginal(first)): return first
    if expired(): return dict(first, recheck_skipped=deadline_reason)
    second = evaluate(extra)
    if not low: return prefer_stronger(first, second, first_shot, extra_path)
    return dict(second, recheck={first_key: first, "first_screenshot": first_shot, "second_screenshot": extra_path, "threshold": modops_vision.THRESHOLD})
def camera_group_verdict(group, *, judge=modops_vision.judge, profile_dir=None, gating=False, time_left=None):
    grp = group or {}
    return _recheck_verdict(
        grp.get("screenshot"), grp.get("camera_extra_screenshot"),
        lambda f: camera_verdict(f, judge=judge, profile_dir=profile_dir, gating=gating),
        time_left=time_left, deadline_reason="JUDGE_NATIVE_SESSION_DEADLINE",
    )
def camera_gate(camera_qa):
    rows = {k: v or {} for k, v in _dict(camera_qa).items()}
    blockers = [CAMERA_GATING_GROUP] if rows.get(CAMERA_GATING_GROUP, {}).get("status") != "PASS" else []
    return blockers, [{"group": k, **_pick(v, "status", "reason")} for k, v in rows.items() if k != CAMERA_GATING_GROUP and v.get("status") != "PASS"]
def _native_state(sender, native, *, blocked=None, timeout=None):
    sender.guard()
    val = native.request("state", guard=sender.guard, **({} if timeout is None else {"timeout": timeout}))
    _must(is_dict(val) and val.get("ok") is True and val.get("ready") is True, "NATIVE_MENU_STATE_UNVERIFIED", RuntimeError)
    _must(blocked is None or val.get("menu_blocked") is blocked, "NATIVE_MENU_BLOCKING_UNEXPECTED", RuntimeError)
    return val
def steering(verdict):
    if is_dict(verdict) and verdict.get("status") == "FAIL" and verdict.get("reason") == "VISION_WRONG_CHOICE":
        return dict(verdict, raw_status=verdict["status"], raw_reason=verdict["reason"], status="STEER", reason="NAVIGATION_STEP_NOT_FINAL")
    return verdict
def model_navigation_choice(verdict, choices):
    ans = _dict(_get(verdict, "answer"))
    choice = ans.get("choice")
    conf = ans.get("confidence")
    return choice if choice in choices and _is_num(conf) and conf >= modops_vision.THRESHOLD else None
def merge_ui_results(first, second):
    joined = lambda key: list(first.get(key) or ()) + list(second.get(key) or ())
    retried = {r.get("name") for r in second.get("checks") or ()}
    checks = [r for r in first.get("checks") or () if r.get("name") not in retried] + list(second.get("checks") or ())
    merged = dict(
        first, checks=checks, navigation=joined("navigation"), phase="all",
        elapsed_s=round(first.get("elapsed_s", 0) + second.get("elapsed_s", 0), 3), phases=[first.get("phase"), second.get("phase")],
    )
    s1 = first.get("status")
    s2 = second.get("status")
    native_only = "PASS_WITH_NATIVE_EXCEPTIONS"
    ok = ("PASS", native_only)
    if s1 in ok and s2 in ok:
        merged.update({"status": native_only, "reason": first.get("reason")} if native_only in (s1, s2)
                      else {"status": "PASS", "reason": "ALL_UI_AND_CLOSURES_JUDGED"})
    elif {s1, s2} <= {"DEFERRED", *ok}: merged.update(status="DEFERRED", reason="UI_VISION_DEFERRED")
    else:
        src = second if s1 in ("DEFERRED", *ok) else first
        merged.update(status="UNVERIFIED", reason=src.get("reason", "UI_SCREEN_OR_NATIVE_UNVERIFIED"))
    if ro := joined("report_only"): merged["report_only"] = ro
    return merged
def wait_hud_quiet(capture, guard, *, clock=time.monotonic, sleep=time.sleep, max_s=None, poll_s=None):
    max_s = HUD_QUIET_MAX_S if max_s is None else max_s
    poll_s = HUD_QUIET_POLL_S if poll_s is None else poll_s
    begin, quiet, polls = clock(), 0, 0
    rep = lambda status, **kw: {"status": status, "polls": polls, "waited_s": round(clock() - begin, 2), **kw}
    while True:
        try:
            guard()
            frame = capture("hud-wait")
        except Exception as exc: return rep("UNVERIFIED", reason="HUD_WAIT_" + type(exc).__name__)
        polls += 1
        cells = _get(frame, "image", "qa_menu_regions", "notification")
        if not isinstance(cells, list) or not cells: return rep("UNVERIFIED", reason="HUD_REGION_UNAVAILABLE")
        last = sum(1 for v in cells if _is_num(v) and v >= HUD_TEXT_CELL_LUMA)
        quiet = quiet + 1 if last <= HUD_TEXT_MAX_CELLS else 0
        if quiet >= 2 or clock() - begin >= max_s: return rep("QUIET" if quiet >= 2 else "TIMEOUT", text_cells=last)
        sleep(poll_s)
def _mcm_right_panel_blank(frame):
    grid = _grid(frame)
    return grid is not None and all(_is_num(v) and v < 3.0 for r in range(2, 7) for v in grid[r * 16 + 5:r * 16 + 13])
def _mcm_page_list_moved(before, after):
    a = _grid(before)
    b = _grid(after)
    return bool(a and b) and any(abs(a[r * 16 + c] - b[r * 16 + c]) > 1.0 for r in range(1, 7) for c in _QT106)
def apply_ui_verdict(row, verdict):
    row["verdict"], row["status"] = verdict, verdict["status"]
    if english := log_english_text(row.get("name"), verdict): row["english_text"] = english
    recheck = verdict.get("recheck") or {}
    if recheck.get("second_screenshot") and recheck.get("kept", "second") == "second": row["screenshot"] = recheck["second_screenshot"]
def finalize_ui_result(result, *, mcm_gating=True):
    checks = result.get("checks", [])
    required = _required(result.get("phase", "all"), mcm_gating)
    required |= {r["name"] for r in checks if r["name"] in MENU_OPTIONAL and r.get("status") == "FAIL"}
    checked = {r["name"] for r in checks if r.get("status") == "PASS" and r["name"] in required}
    exceptions = [r["name"] for r in checks if r["name"] == "book" and r.get("status") == "UNVERIFIED" and r.get("reason") in BOOK_NATIVE_EXCEPTIONS]
    if exceptions and "book" in required:
        checked.add("book")
        for r in checks:
            if r["name"] == "book": r.update(status="NATIVE_UNAVAILABLE", native_reason=r["reason"])
    close_checks = [r for r in checks if r["name"].endswith("_closed")]
    report_only = []
    for r in checks:
        v = r.get("verdict") or {}
        if (not mcm_gating and r["name"] in MCM_PHASE_REQUIRED) or (r["name"] in MENU_OPTIONAL and r.get("status") == "UNVERIFIED"):
            report_only.append({"name": r["name"], "status": r.get("status"), "reason": r.get("reason") or v.get("reason")})
        report_only += [{"name": f"{r['name']}.{x.get('part')}", **_pick(x, "status", "reason")} for x in v.get("report_only") or ()]
    if report_only: result["report_only"] = report_only
    if required.issubset(checked) and (close_checks or not required) and all(r["status"] == "PASS" for r in close_checks):
        result.pop("missing", None)
        if exceptions: result.update(status="PASS_WITH_NATIVE_EXCEPTIONS", reason="DOCUMENTED_NATIVE_LIMITATIONS", exceptions=exceptions)
        else: result.update(status="PASS", reason="ALL_UI_AND_CLOSURES_JUDGED")
    else: result.update(status="UNVERIFIED", reason="UI_SCREEN_OR_NATIVE_UNVERIFIED", missing=sorted(required - checked))
    return result
def run_ui_checks(sender, native, capture, *, judge=modops_vision.judge, profile_dir=None, health_check=None,
                  phase="all", clock=time.monotonic, sleep=time.sleep, language_gating=True, mcm_gating=True,
                  deadline_s=None, deferred_checks=None, again=()):
    _must(phase in _QT7, "phase must be all, menus or mcm", ValueError)
    call_start = clock()
    hud_wait = wait_hud_quiet(capture, sender.guard, clock=clock, sleep=sleep) if phase in _QT2 else None
    start = clock()
    budget = UI_BUDGET_S if deadline_s is None else max(0.0, min(UI_BUDGET_S, deadline_s - (start - call_start)))
    row_ro, checks, navigation, pending = () if language_gating else ("language",), [], [], []
    result = _unverified("NOT_STARTED", checks=checks, navigation=navigation, budget_s=budget, elapsed_s=0.0, phase=phase)
    if hud_wait is not None: result["hud_wait"] = hud_wait
    budget_left = lambda: budget - (clock() - start)
    state = lambda **kw: _native_state(sender, native, **kw)
    is_open = lambda flag="menu_blocked": state().get(flag) is True
    nreq = lambda cmd: native.request(cmd, guard=sender.guard)
    def guard(enforce_budget=True):
        _must(not enforce_budget or budget_left() > 0, "UI_TIME_BUDGET", TimeoutError)
        sender.guard()
        _must(health_check is None or not health_check(), "GAME_HEALTH_FAILED", RuntimeError)
    def tap(key, enforce_budget=True, wait_s=0.0, n=1):
        for _ in range(n):
            guard(enforce_budget)
            sender.key(key, 80)
            if wait_s: sleep(wait_s)
    def shot(label):
        guard()
        return capture("ui-" + label)
    def poll_flag(flag, polls, delay=0.15, sleep_first=True):
        for _ in range(polls):
            if sleep_first: sleep(delay)
            if is_open(flag): return True
            if not sleep_first: sleep(delay)
        return not sleep_first and is_open(flag)
    pool, nav_pool = (concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix=n) for n in _QT6)
    close_flags = ("menu_blocked", "book_menu_open", *MENU_FLAG.values())
    timeout_v = lambda rem, **kw: _unverified(
        "JUDGE_UI_BUDGET_EXCEEDED" if rem <= JUDGE_RESULT_TIMEOUT_S else "JUDGE_TimeoutError", backend=None, model=None, **kw
    )
    def bounded_judge(*args):
        if (rem := budget_left()) <= 0: return timeout_v(0)
        fut = nav_pool.submit(judge, *args, profile_dir=profile_dir)
        concurrent.futures.wait([fut], timeout=min(JUDGE_RESULT_TIMEOUT_S, rem))
        if fut.done(): return fut.result()
        fut.cancel()
        return timeout_v(rem)
    def settle_all():
        for row, fut in pending:
            rem = budget_left()
            try: v = fut.result(timeout=max(0.0, min(JUDGE_RESULT_TIMEOUT_S, rem)))
            except concurrent.futures.TimeoutError:
                fut.cancel()
                v = timeout_v(rem, screenshot=row.get("screenshot"))
            except Exception as exc: v = _unverified("JUDGE_" + type(exc).__name__, backend=None, model=None, screenshot=row.get("screenshot"))
            apply_ui_verdict(row, v)
        pending.clear()
    def check_menu(name, frame=None, next_page=None, extra=None):
        frame = shot(name) if frame is None else frame
        if extra is None: extra = _try_or(lambda: shot(name + "-recheck"), None, Exception)
        row = {"name": name, "status": "UNVERIFIED", "verdict": None, "screenshot": _fpath(frame)}
        if _fpath(extra): row["extra_screenshot"] = extra["path"]
        checks.append(row)
        if next_page and (path := _fpath(next_page(frame))): row["next_page_screenshot"] = path
        if deferred_checks is not None: return deferred_checks.append((row, frame, extra, name, row_ro))
        eval_fn = lambda f: ui_verdict(f, name, judge=judge, profile_dir=profile_dir, report_only=row_ro)
        fut = pool.submit(
            _recheck_verdict, frame, extra, eval_fn, time_left=budget_left, deadline_reason="JUDGE_UI_BUDGET_EXCEEDED",
            first_key="first_verdict", distinct_extra=True, null_model=True, next_page=row.get("next_page_screenshot"), report_only=row_ro,
        )
        pending.append((row, fut))
    missing = lambda name, reason: checks.append(_unverified(reason, name=name, screenshot=None))
    closed = lambda cur: cur.get("menu_blocked") is False and not any(cur.get(f) is True for f in close_flags)
    def close_menu(name, key="Escape", record=True):
        for attempt in range(1, 5):
            tap(key, enforce_budget=False, wait_s=0.12)
            cur = state(timeout=CLOSE_READ_TIMEOUT_S)
            for _ in range(CLOSE_POLLS):
                if closed(cur): break
                sleep(0.15)
                cur = state(timeout=CLOSE_READ_TIMEOUT_S)
            if closed(cur):
                if record:
                    checks.append({
                        "name": name + "_closed", "status": "PASS", "proof": "NATIVE_MENU_CLOSED",
                        "attempt": attempt, "native_flags": _pick(cur, *close_flags),
                    })
                return True
        checks.append(_unverified("NATIVE_MENU_CLOSE_NOT_CONFIRMED", name=name + "_closed"))
        return False
    must_close = lambda name, key="Escape", record=True: _must(close_menu(name, key, record=record), "UI_CLOSE_UNVERIFIED:" + name, RuntimeError)
    check_close = lambda name, key="Escape": (check_menu(name), must_close(name, key))
    fav_tap = lambda w: (tap("Down", wait_s=w), tap("F", wait_s=w))
    def open_direct(name):
        state(blocked=False)
        for polls in _QT107:
            tap(DIRECT[name])
            if poll_flag(MENU_FLAG[name], polls) or is_open(): break
        sleep(0.45 if name == "map" else 0.15)
        if name == "map": state(timeout=MAP_SHADER_TIMEOUT_S)
    def direct(name):
        open_direct(name)
        if name == "inventory":
            frame = shot(name)
            must_close(name, record=False)
            sleep(6.0)
            open_direct(name)
            extra = _try_or(lambda: shot(name + "-recheck"), None, Exception)
            check_menu(name, frame=frame, extra=extra)
        else: check_menu(name)
        if name == "magic" and is_open("magic_menu_open"): fav_tap(0.10)
        must_close(name)
        if name == "map": sleep(0.4)
    def open_favorites():
        state(blocked=False)
        tap("Q")
        if not poll_flag("menu_blocked", 14):
            tap("I")
            if poll_flag("inventory_menu_open", 16): fav_tap(0.12)
            if is_open(): must_close("favorites-prep")
            tap("Q")
            poll_flag("menu_blocked", 16)
        if not is_open(): return missing("favorites", "FAVORITES_MENU_NOT_OPEN")
        tap("1", wait_s=0.15)
        if not is_open():
            tap("Q")
            if not poll_flag("menu_blocked", 12): return missing("favorites", "FAVORITES_MENU_NOT_OPEN")
        check_close("favorites")
    open_tween = lambda: any(is_open() or (tap("Tab"), poll_flag("menu_blocked", 22))[1] for _ in range(2))
    def enter_skills():
        for attempt in range(SKILLS_ENTER_ATTEMPTS):
            if attempt:
                if (st := state()).get("stats_menu_open") is True: return True
                if any(st.get(f) is True for f in close_flags[1:]): must_close("skills-nav")
                if not open_tween(): return False
            tap("Up", wait_s=0.18)
            if not attempt: check_menu("tween", frame=shot("skills-nav"))
            if poll_flag("stats_menu_open", 6 if attempt else 1, sleep_first=False): return True
            navigation.append({"step": "skills", "attempt": attempt, "enter_sent": True})
            tap("Enter", wait_s=0.25)
            if poll_flag("stats_menu_open", SKILLS_OPEN_POLLS, sleep_first=False): return True
        return False
    def open_skills():
        state(blocked=False)
        if not open_tween():
            missing("tween", "TWEEN_MENU_NOT_OPEN_NATIVE")
            missing("skills", "SKILLS_NAVIGATION_UNVERIFIED")
            if is_open(): must_close("skills-nav")
            return
        if not enter_skills():
            missing("skills", "NATIVE_SKILLS_MENU_NOT_OPEN")
            return must_close("skills-nav")
        sleep(0.85)
        check_close("skills")
    def open_book():
        state(blocked=False)
        prep = nreq("book")
        if prep.get("ok") is not True or prep.get("book_available") is not True:
            return missing("book", "NATIVE_BOOK_PREPARATION_UNVERIFIED")
        for polls in _QT5:
            if nreq("open_book").get("ok") is not True:
                if is_open("book_menu_open"): break
                return missing("book", "NATIVE_BOOK_OPEN_REFUSED")
            if poll_flag("book_menu_open", polls): break
        else: return missing("book", "NATIVE_BOOK_MENU_NOT_OPEN")
        sleep(0.45)
        check_close("book")
    def open_optional(name, start, close_key="Escape", settle=0.8):
        try:
            state(blocked=False)
            _must(any((start(), sleep(0.3))[0] for _ in range(16)) and poll_flag(MENU_FLAG[name], 26), "NATIVE_MENU_NOT_OPEN", RuntimeError)
            sleep(settle)
            check_close(name, close_key)
        except (RuntimeError, TimeoutError) as exc:
            if "GAME_HEALTH_FAILED" in str(exc): raise
            if not any(c["name"] == name for c in checks): missing(name, str(exc)[:90])
            poll_flag(MENU_FLAG[name], 14)
            _must(closed(state()) or any(close_menu(name, key) for key in _QT4), "UI_CLOSE_UNVERIFIED:" + name, RuntimeError)
            checks[:] = [c for c in checks if c["name"] != name + "_closed" or c["status"] == "PASS"]
    def open_crafting():
        if phase == "mcm": nreq("spot")
        open_optional("crafting", lambda: nreq("craft").get("ok") is True, settle=5.5)
        for _ in range(20):
            if state().get("sitting") is not True: break
            sleep(0.3)
        nreq("spot")
    def next_mcm_row():
        last = _dict(_get(read_json_or(Path(profile_dir) / "modops-world.json", {}, encoding="utf-8") if profile_dir else None, "ui_qa"))
        row = next((n["row"] for n in last.get("navigation") or () if n.get("step") == "mcm-row" and type(n.get("row")) is int), 0)
        return row if row and any(c.get("name") == "mcm_page" and c.get("english_text") for c in last.get("checks") or ()) else row % MCM_ROW_LIMIT + 1
    def settled_mcm_page(step, label="mcm_page", **extra):
        previous = frame = None
        settled = False
        signal = poll_flag("journal_menu_open", 18)
        if signal: sleep(MCM_PAGE_FIRST_SETTLE_S)
        for _ in range(4 if signal else 0):
            sleep(0.12)
            frame = shot(label)
            path = _fpath(frame)
            digest = _try_or(lambda: sha256_bytes(Path(path).read_bytes()) if path else None)
            settled = digest is not None and digest == previous
            if settled or digest is None: break
            previous = digest
        navigation.append({"step": step, "native_signal": signal, "settled": settled, **extra})
        return frame
    def next_mcm_page(frame):
        if not is_open("journal_menu_open"): return None
        blank = _mcm_right_panel_blank(frame)
        tap("Down", wait_s=0.2)
        if not blank and not _mcm_page_list_moved(frame, shot("mcm-page-probe")): return None
        tap("Enter", wait_s=0.35)
        return settled_mcm_page("mcm-page-retry", "mcm_page_retry", blank=blank)
    def find_mcm_list():
        saw_below = False
        for index in range(8):
            path = _fpath(frame := shot(f"mcm-nav-{index}"))
            verdict = steering(bounded_judge(path, _NAV_PROMPT, NAV_CHOICES, "mcm_selected")) if path else _unverified("SCREENSHOT_MISSING")
            selected = model_navigation_choice(verdict, NAV_CHOICES)
            navigation.append({"step": index, "choice": selected, "verdict": verdict, "screenshot": path})
            if selected is None or selected in _NAV_STOP: return _QT108
            if selected == "mcm_open": return frame, None
            if selected == "mcm_selected":
                _must(is_open("journal_menu_open"), "NATIVE_MCM_CONTEXT_UNVERIFIED", RuntimeError)
                tap("Enter", wait_s=0.35)
                return shot("mcm_list"), None
            if selected == "need_system": tap("Right", wait_s=0.08, n=1 if index else 2)
            elif selected == "mcm_below" and not saw_below:
                saw_below = True
                tap("Down", wait_s=0.08, n=5)
            else: tap("Up" if selected == "mcm_above" else "Down")
            sleep(0.14)
        return _QT109
    def route_mcm():
        state(blocked=False)
        tap("Escape", wait_s=0.20)
        tap("Down", wait_s=0.06, n=5)
        sleep(0.12)
        found_list, failure = find_mcm_list()
        if found_list is None:
            for name in _QT3: missing(name, failure or "MCM_LIST_NOT_REACHED")
            return must_close("mcm-navigation")
        check_menu("mcm_list", frame=found_list)
        navigation.append({"step": "mcm-row", "row": (row := next_mcm_row())})
        tap("Down", wait_s=0.10, n=row)
        tap("Enter")
        if (opened_page := settled_mcm_page("mcm-page-settle")) is None: missing("mcm_page", "MCM_PAGE_NOT_REACHED")
        else: check_menu("mcm_page", frame=opened_page, next_page=next_mcm_page)
        must_close("mcm")
    handlers = {
        "skills": open_skills, "favorites": open_favorites, "book": open_book, "crafting": open_crafting,
        "wait": lambda: open_optional("wait", lambda: (tap("T"), True)[1]),
        "dialogue": lambda: open_optional("dialogue", lambda: nreq("talk").get("ok") is True, "Tab"),
    }
    try:
        if phase in _QT2:
            for m in _MENU_SEQ: handlers.get(m, lambda n=m: direct(n))()
        for name in again: (open_crafting if name == "crafting" else direct)(name)
        if phase in _QT1: route_mcm()
        settle_all()
        if deferred_checks is None and any(
            r["name"] == "inventory" and _get(r, "verdict", "parts", "screen", "answer", "choice") == "text_overlap"
            for r in checks
        ):
            sleep(6.0)
            checks[:] = [r for r in checks if r["name"] not in _QT0]
            direct("inventory")
            settle_all()
        if deferred_checks and all(r["status"] == "PASS" for r in checks if r["name"].endswith("_closed")):
            result.update(status="DEFERRED", reason="UI_VISION_DEFERRED")
        else: finalize_ui_result(result, mcm_gating=mcm_gating)
    except Exception as exc:
        result.update(status="UNVERIFIED", reason=f"{type(exc).__name__}:{str(exc)[:100]}")
        if "CLOSE_UNVERIFIED" not in result["reason"] and "GAME_HEALTH_FAILED" not in result["reason"]:
            cleaned = _try_or(lambda: closed(state(timeout=CLOSE_READ_TIMEOUT_S)) or close_menu("cleanup"), not isinstance(exc, TimeoutError), Exception)
            if not cleaned: result["reason"] += "|UI_CLOSE_UNVERIFIED"
    finally:
        _try_or(settle_all, None, Exception)
        for ex in (pool, nav_pool): ex.shutdown(wait=False, cancel_futures=True)
        result["elapsed_s"] = round(clock() - start, 3)
    return result
