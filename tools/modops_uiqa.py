import concurrent.futures, struct, time, zlib
from pathlib import Path
import modops_vision
from modops_shared import (
    REPO_ROOT, _unverified, ap, ap_d, as_dict as _dict, g0, gd, geq, gfl, gg, gin, gis, gl, gmap, gne, gnin, gs,
    gseq, is_dict, is_int, is_list, is_text, leq, lge, llt, load_consts, mk, mku, nall, nany, ndict, nis, nlist,
    rbytes, read_json, read_json_or, sha256_bytes, sub2, upd_k, veq, vget, vin, vit, vl, vne, vnin,
)
from struct import unpack as _upk
from modops_worldqa import _must, _try_or
_CFG = REPO_ROOT / "config"
_PROMPTS = read_json(_CFG / "uiqa-prompts.json")
_QT = load_consts(globals(), "uiqa")
globals().update({"_" + k.upper(): v for k, v in vit(_QT, "prompts")})
globals().update({k: _PROMPTS[k] for k in _PROMPT_KEYS})
CAMERA_PARTS, CAMERA_PRESENCE_PARTS = (tuple(map(tuple, _PROMPTS[k])) for k in _QT12)
def _get(d, *ks):
    for k in ks: d = d.get(k) if is_dict(d) else None
    return d
def _is_num(v): return type(v) in (int, float)
def _pick(row, *keys): return {k: row.get(k) for k in keys}
def _fpath(f): return f.get("path") if is_dict(f) else None
def _grid(frame): return g if is_list(g := _get(frame, "image", "grid")) and leq(g, 144) else None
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
        max_en=modops_vision.MAX_ENGLISH_TEXT, note=gs(LANGUAGE_KIND_NOTE, kind),
    )
    return (
        ("screen", f"{screen} {_PROMPTS['OVERLAP_NOTE']}", screen_choices, "screen_ok"),
        ("language", language, {**_LANGUAGE_CHOICES, "missing": OTHER_CHOICES["missing"]}, "all_zh"),
    )
def english_strings(verdict):
    ans = _dict(_get(verdict, "answer"))
    return [] if gnin(ans, "choice", _QT11) else [t for t in (gseq(ans, "english_text")) if is_text(t) and t.strip()]
def log_english_text(name, verdict):
    if strings := _dict(verdict).get("english_text"):
        print('[ui] English text on screen {}{}: '.format(name, ' (report-only)' if geq(verdict, 'status', 'PASS') else '') + " | ".join(strings))
    return strings or []
def two_part_verdict(path, parts, *, judge, profile_dir=None, report_only=()):
    started, report_only = time.monotonic(), tuple(report_only or ())
    def ask(part):
        key, prompt, choices, expected = part
        t0 = time.monotonic()
        v = judge(path, prompt, choices, expected, profile_dir=profile_dir)
        v = dict(v) if is_dict(v) else _unverified("VISION_BAD_VERDICT")
        v.setdefault("elapsed_s", round(time.monotonic() - t0, 3))
        if geq(v, "status", "FAIL") and (note := NOT_A_DEFECT.get(_get(v, "answer", "choice"))):
            print('[ui] {}: {}'.format(note, Path(path).stem))
            v.update(status="PASS", reason=note)
        return key, v
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(parts), thread_name_prefix="judge-part") as pool:
        done = list(pool.map(ask, parts))
    verdicts = [v for k, v in done if k not in report_only]
    fails = [v for v in verdicts if geq(v, "status", "FAIL")]
    bad = [v for v in verdicts if gne(v, "status", "PASS")]
    if not verdicts: status, reason = _QT100
    elif not bad: status, reason = _QT101
    elif fails: status, reason = "FAIL", vget(fails, 0, "reason", "VISION_WRONG_CHOICE")
    else: status, reason = "UNVERIFIED", next((v["reason"] for v in bad if gin(v, "reason", UNSURE)), vget(bad, 0, "reason", "VISION_NOT_VERIFIED"))
    results = dict(done)
    out = dict((fails or bad or verdicts or [sub2(done, 0, 1)])[0])
    if english := english_strings(results.get("language")): out["english_text"] = english
    upd_k(out, 'status reason parts elapsed_s backends screenshot', status, reason, results, round(time.monotonic() - started, 3),
            [{"part": k, **_pick(v, "backend", "elapsed_s")} for k, v in done], str(path))
    if report_only: out["report_only"] = [{"part": k, **_pick(v, "status", "reason")} for k, v in done if k in report_only]
    return out
def _map_viewport_blank(frame):
    if (grid := _grid(frame)) is None or nall(map(_is_num, grid)): return False
    adj_h = [abs(grid[r * 16 + c] - grid[r * 16 + c + 1]) for r in range(1, 7) for c in range(1, 14)]
    return sum(adj_h) / len(adj_h) < 4.5 and max(adj_h) < 15.0
def _decode_png_luma(path):
    try: raw = rbytes(path)
    except OSError: return 0, 0, []
    if raw[:8] != b"\x89PNG\r\n\x1a\n": return 0, 0, []
    pos, w, h, bit, ctype, idat = 8, 0, 0, 8, 2, bytearray()
    while pos + 12 <= len(raw):
        ln = _upk(">I", raw[pos:pos + 4])[0]
        _c0 = pos + 8
        tp = raw[pos + 4:_c0]
        dt = raw[_c0:_c0 + ln]
        pos += 12 + ln
        if tp == b"IHDR" and lge(dt, 10): w, h, bit, ctype = _upk(">IIBB", dt[:10])
        elif tp == b"IDAT": idat.extend(dt)
    if bit != 8 or ctype not in _QT102 or w < 320 or h < 200: return 0, 0, []
    bpp = 3 if ctype == 2 else 4
    try: dec = zlib.decompress(bytes(idat))
    except zlib.error: return 0, 0, []
    stride = 1 + w * bpp
    if llt(dec, h * stride): return 0, 0, []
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
                d = sub2(rows, y, x) - sub2(rows, y, x - 1)
                if d >= 18: pos_n += 1
                elif d <= -18: neg_n += 1
            if max(pos_n, neg_n) >= need and (not edges or x - edges[-1] > 4): edges.append(x)
        if lge(edges, 3): return True
    return False
def _corner_edge_widget_clip(frame):
    w, h, rows = _decode_png_luma(path) if (path := _fpath(frame)) else _QT103
    if not rows or min(w, h) < 64 or (span := min(40, h // 4, w // 4)) < 28: return False
    need = int(span * 0.9)
    for grid, n_edges in ((rows, 3), (list(zip(*rows)), 2)):
        gh = len(grid)
        gw = vl(grid, 0)
        for y0, ey in (_QT104, (gh - span, gh - 1)):
            if sum(er := grid[ey]) / gw < 10.0 or max(er) - min(er) < 35: continue
            edges = []
            for x in range(4, gw - 4):
                ds = [sub2(grid, y, x) - sub2(grid, y, x - 1) for y in range(y0, y0 + span)]
                if max(sum(d >= 24 for d in ds), sum(d <= -24 for d in ds)) >= need and (not edges or x - edges[-1] > 4): edges.append(x)
            if lge(edges, n_edges): return True
    return False
def ui_verdict(frame, kind, *, judge=modops_vision.judge, profile_dir=None, report_only=()):
    if not (path := _fpath(frame)): return _unverified("UI_SCREENSHOT_MISSING", backend=None, model=None, screenshot=None)
    if kind == "map" and _map_viewport_blank(frame):
        return mk('status reason backend model screenshot', "FAIL", "MAP_VIEWPORT_BLANK_OR_HAZE", "pixel-grid", None, str(path))
    if kind == "dialogue" and _letterbox_widget_clip(frame):
        return mk('status reason backend model screenshot', "FAIL", "WIDGET_CLIPPED_BY_LETTERBOX", "pixel-grid", None, str(path))
    if kind in _QT105 and _corner_edge_widget_clip(frame):
        return mk('status reason backend model screenshot', "FAIL", "WIDGET_CLIPPED_AT_EDGE", "pixel-grid", None, str(path))
    return two_part_verdict(path, question_parts(kind), judge=judge, profile_dir=profile_dir, report_only=report_only)
def interior_shadow_crush(frame):
    if not (path := _fpath(frame)): return
    w, h, rows = _decode_png_luma(path)
    if not rows: return
    if not (flat := sorted(sub2(rows, y, x) for y in range(h // 10, h - h // 10, 2) for x in range(0, w, 2))): return
    n = len(flat)
    p50 = flat[n // 2]
    p75 = flat[(n * 3) // 4]
    crushed = round(sum(1 for v in flat if v < 16) * 100.0 / n, 1)
    if p50 < 20 and p75 < 42 and crushed >= 45.0:
        return mk('status reason backend model p50 p75 crushed_pct screenshot diagnosis',
            "FAIL", "INTERIOR_TOO_DARK", "pixel-grid", None, p50, p75, crushed, str(path),
            {
                "culprits": ["Lux / Community Shaders interior ambient"],
                "fix": "Enable IBL in interiors and lift SSGI GIStrength / Linear Lighting ambientMult",
            },
        )
    return
def mod_health_verdict(frame, *, context="world_hud", judge=modops_vision.judge, profile_dir=None):
    if not (path := _fpath(frame)): return _unverified("MOD_HEALTH_SCREENSHOT_MISSING", context=context)
    if any(t in str(context).lower() for t in _QT10) and (crush := interior_shadow_crush(frame)):
        return {**crush, 'context': context, 'choice': "interior_too_dark"}
    ask = (question_parts("play")[1][1:] if context == "play_text"
           else (_MOD_HEALTH_PROMPT.format(ctx=context.replace("_", " "), notice=_PROMPTS["NOTICE_NOTE"]), MOD_HEALTH_CHOICES, "mod_healthy"))
    if ndict(v := judge(path, *ask, profile_dir=profile_dir)): return _unverified("VISION_INVALID_RESULT", context=context)
    choice = PLAY_TEXT_CODES.get(c := _get(v, "answer", "choice"), c)
    out = dict(v, context=context, choice=choice, **({"english_text": text} if (text := english_strings(v)) else {}))
    if geq(v, "status", "FAIL") and choice in MOD_HEALTH_DIAGNOSIS: out["diagnosis"] = MOD_HEALTH_DIAGNOSIS[choice]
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
    low = min_confidence(verdict) if geq(_dict(verdict), "status", "PASS") else None
    return low is not None and low < MARGINAL_CONFIDENCE
def prefer_stronger(first, second, first_shot, second_shot):
    low1 = min_confidence(first)
    low2 = min_confidence(second)
    keep1 = geq(second, "status", "PASS") and low1 is not None and (low2 is None or low2 <= low1)
    return {
        **(first if keep1 else second),
        "recheck": mk('first_verdict second_verdict first_screenshot second_screenshot reason marginal_below threshold kept',
            None if keep1 else first, second if keep1 else None, first_shot, second_shot, "MARGINAL_CONFIDENCE", MARGINAL_CONFIDENCE,
            modops_vision.THRESHOLD, "first" if keep1 else "second",
        ),
    }
def _may_use_next_page(first, report_only=()):
    screen = _dict(_get(first, "parts", "screen"))
    language = _dict(_get(first, "parts", "language"))
    choice = _get(screen, "answer", "choice")
    spoken = _get(language, "answer", "choice")
    unsure = (gin(screen, "reason", UNSURE) and choice != "error") or choice == "no_options"
    clean = geq(language, "status", "PASS") or (gin(language, "reason", UNSURE) and spoken == "all_zh")
    return (unsure or (geq(screen, "status", "FAIL") and choice in _QT9)) and (clean or "language" in report_only)
def _recheck_verdict(frame, extra, evaluate, *, time_left=None, deadline_reason="", first_key="first",
                     distinct_extra=False, null_model=False, next_page=None, report_only=()):
    first_shot = _fpath(frame)
    extra_path = _fpath(extra)
    def expired(): return time_left is not None and time_left() <= 0
    if expired():
        return _unverified(deadline_reason, screenshot=first_shot, **({"backend": None, "model": None} if null_model else {}))
    if next_page:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(evaluate, (frame, {"path": next_page}))
        if _may_use_next_page(first, report_only):
            return {**second, 'recheck': {first_key: first, "first_screenshot": first_shot, "second_screenshot": next_page, "reason": "MCM_NEXT_PAGE"}}
    else: first = evaluate(frame)
    if not extra_path or (distinct_extra and extra_path == first_shot): return first
    low = ((_get(first, "parts", "screen", "answer", "choice") == "text_overlap") or (geq(first, "status", "UNVERIFIED") and gin(first, "reason", UNSURE))
           or gin(first, "reason", _QT8))
    if not (low or is_marginal(first)): return first
    if expired(): return {**first, 'recheck_skipped': deadline_reason}
    second = evaluate(extra)
    return prefer_stronger(first, second, first_shot, extra_path) if not low else {**second, 'recheck': {first_key: first, "first_screenshot": first_shot,
        "second_screenshot": extra_path, "threshold": modops_vision.THRESHOLD}}
def camera_group_verdict(group, *, judge=modops_vision.judge, profile_dir=None, gating=False, time_left=None):
    grp = group or {}
    return _recheck_verdict(
        grp.get("screenshot"), grp.get("camera_extra_screenshot"),
        lambda f: camera_verdict(f, judge=judge, profile_dir=profile_dir, gating=gating),
        time_left=time_left, deadline_reason="JUDGE_NATIVE_SESSION_DEADLINE",
    )
def camera_gate(camera_qa):
    rows = {k: v or {} for k, v in _dict(camera_qa).items()}
    blockers = [CAMERA_GATING_GROUP] if gne(gd(rows, CAMERA_GATING_GROUP), "status", "PASS") else []
    return blockers, [{"group": k, **_pick(v, "status", "reason")} for k, v in rows.items() if k != CAMERA_GATING_GROUP and gne(v, "status", "PASS")]
def _native_state(sender, native, *, blocked=None, timeout=None):
    sender.guard()
    val = native.request("state", guard=sender.guard, **({} if timeout is None else {"timeout": timeout}))
    _must(is_dict(val) and gis(val, "ok") and gis(val, "ready"), "NATIVE_MENU_STATE_UNVERIFIED", RuntimeError)
    _must(blocked is None or val.get("menu_blocked") is blocked, "NATIVE_MENU_BLOCKING_UNEXPECTED", RuntimeError)
    return val
def steering(verdict):
    if is_dict(verdict) and geq(verdict, "status", "FAIL") and geq(verdict, "reason", "VISION_WRONG_CHOICE"):
        return mku(verdict, 'raw_status raw_reason status reason', verdict["status"], verdict["reason"], "STEER", "NAVIGATION_STEP_NOT_FINAL")
    return verdict
def model_navigation_choice(verdict, choices):
    choice, conf = gg(_dict(_get(verdict, "answer")), 'choice confidence')
    return choice if choice in choices and _is_num(conf) and conf >= modops_vision.THRESHOLD else None
def merge_ui_results(first, second):
    def joined(key): return list(gseq(first, key)) + list(gseq(second, key))
    retried = {r.get("name") for r in gseq(second, "checks")}
    checks = [r for r in gseq(first, "checks") if gnin(r, "name", retried)] + list(gseq(second, "checks"))
    merged = dict(
        first, checks=checks, navigation=joined("navigation"), phase="all",
        elapsed_s=round(g0(first, "elapsed_s") + g0(second, "elapsed_s"), 3), phases=[first.get("phase"), second.get("phase")],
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
        merged.update(status="UNVERIFIED", reason=(second if s1 in ("DEFERRED", *ok) else first).get("reason", "UI_SCREEN_OR_NATIVE_UNVERIFIED"))
    if ro := joined("report_only"): merged["report_only"] = ro
    return merged
def wait_hud_quiet(capture, guard, *, clock=time.monotonic, sleep=time.sleep, max_s=None, poll_s=None):
    max_s = HUD_QUIET_MAX_S if max_s is None else max_s
    poll_s = HUD_QUIET_POLL_S if poll_s is None else poll_s
    begin = clock()
    quiet = 0
    polls = 0
    def rep(status, **kw): return {"status": status, "polls": polls, "waited_s": round(clock() - begin, 2), **kw}
    while True:
        try:
            guard()
            frame = capture("hud-wait")
        except Exception as exc: return rep("UNVERIFIED", reason="HUD_WAIT_" + type(exc).__name__)
        polls += 1
        cells = _get(frame, "image", "qa_menu_regions", "notification")
        if nlist(cells) or not cells: return rep("UNVERIFIED", reason="HUD_REGION_UNAVAILABLE")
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
    recheck = gmap(verdict, "recheck")
    if recheck.get("second_screenshot") and recheck.get("kept", "second") == "second": row["screenshot"] = recheck["second_screenshot"]
def finalize_ui_result(result, *, mcm_gating=True):
    checks = gl(result, "checks")
    required = _required(result.get("phase", "all"), mcm_gating)
    required |= {r["name"] for r in checks if vin(r, "name", MENU_OPTIONAL) and geq(r, "status", "FAIL")}
    checked = {r["name"] for r in checks if geq(r, "status", "PASS") and vin(r, "name", required)}
    exceptions = [r["name"] for r in checks if veq(r, "name", "book") and geq(r, "status", "UNVERIFIED") and gin(r, "reason", BOOK_NATIVE_EXCEPTIONS)]
    if exceptions and "book" in required:
        checked.add("book")
        for r in checks:
            if veq(r, "name", "book"): r.update(status="NATIVE_UNAVAILABLE", native_reason=r["reason"])
    close_checks = [r for r in checks if r["name"].endswith("_closed")]
    report_only = []
    for r in checks:
        v = gmap(r, "verdict")
        if (not mcm_gating and vin(r, "name", MCM_PHASE_REQUIRED)) or (vin(r, "name", MENU_OPTIONAL) and geq(r, "status", "UNVERIFIED")):
            ap_d(report_only, 'name status reason', r["name"], r.get("status"), r.get("reason") or v.get("reason"))
        report_only += [{"name": f"{r['name']}.{x.get('part')}", **_pick(x, "status", "reason")} for x in gseq(v, "report_only")]
    if report_only: result["report_only"] = report_only
    if required.issubset(checked) and (close_checks or not required) and all(veq(r, "status", "PASS") for r in close_checks):
        result.pop("missing", None)
        if exceptions: upd_k(result, 'status reason exceptions', "PASS_WITH_NATIVE_EXCEPTIONS", "DOCUMENTED_NATIVE_LIMITATIONS", exceptions)
        else: result.update(status="PASS", reason="ALL_UI_AND_CLOSURES_JUDGED")
    else: upd_k(result, 'status reason missing', "UNVERIFIED", "UI_SCREEN_OR_NATIVE_UNVERIFIED", sorted(required - checked))
    return result
def run_ui_checks(sender, native, capture, *, judge=modops_vision.judge, profile_dir=None, health_check=None,
                  phase="all", clock=time.monotonic, sleep=time.sleep, language_gating=True, mcm_gating=True,
                  deadline_s=None, deferred_checks=None, again=()):
    _must(phase in _QT7, "phase must be all, menus or mcm", ValueError)
    call_start = clock()
    hud_wait = wait_hud_quiet(capture, sender.guard, clock=clock, sleep=sleep) if phase in _QT2 else None
    start = clock()
    budget = UI_BUDGET_S if deadline_s is None else max(0.0, min(UI_BUDGET_S, deadline_s - (start - call_start)))
    row_ro = () if language_gating else ("language",)
    checks = []
    _b0 = checks.append
    navigation = []
    _b1 = navigation.append
    pending = []
    result = _unverified("NOT_STARTED", checks=checks, navigation=navigation, budget_s=budget, elapsed_s=0.0, phase=phase)
    if hud_wait is not None: result["hud_wait"] = hud_wait
    def budget_left(): return budget - (clock() - start)
    def state(**kw): return _native_state(sender, native, **kw)
    def is_open(flag='menu_blocked'): return gis(state(), flag)
    def nreq(cmd): return native.request(cmd, guard=sender.guard)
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
        row = mk('name status verdict screenshot', name, "UNVERIFIED", None, _fpath(frame))
        if _fpath(extra): row["extra_screenshot"] = extra["path"]
        _b0(row)
        if next_page and (path := _fpath(next_page(frame))): row["next_page_screenshot"] = path
        if deferred_checks is not None: return ap(deferred_checks, row, frame, extra, name, row_ro)
        def eval_fn(f): return ui_verdict(f, name, judge=judge, profile_dir=profile_dir, report_only=row_ro)
        fut = pool.submit(
            _recheck_verdict, frame, extra, eval_fn, time_left=budget_left, deadline_reason="JUDGE_UI_BUDGET_EXCEEDED",
            first_key="first_verdict", distinct_extra=True, null_model=True, next_page=row.get("next_page_screenshot"), report_only=row_ro,
        )
        ap(pending, row, fut)
    def missing(name, reason): return _b0(_unverified(reason, name=name, screenshot=None))
    def closed(cur): return gfl(cur, "menu_blocked") and nany((gis(cur, f) for f in close_flags))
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
                    _b0(mk('name status proof attempt native_flags',
                        name + "_closed", "PASS", "NATIVE_MENU_CLOSED", attempt, _pick(cur, *close_flags),
                    ))
                return True
        _b0(_unverified("NATIVE_MENU_CLOSE_NOT_CONFIRMED", name=name + "_closed"))
        return False
    def must_close(name, key='Escape', record=True): return _must(close_menu(name, key, record=record), "UI_CLOSE_UNVERIFIED:" + name, RuntimeError)
    def check_close(name, key='Escape'): return (check_menu(name), must_close(name, key))
    def fav_tap(w): return (tap("Down", wait_s=w), tap("F", wait_s=w))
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
            check_menu(name, frame=frame, extra=_try_or(lambda: shot(name + "-recheck"), None, Exception))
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
    def open_tween(): return any(is_open() or (tap("Tab"), poll_flag("menu_blocked", 22))[1] for _ in range(2))
    def enter_skills():
        for attempt in range(SKILLS_ENTER_ATTEMPTS):
            if attempt:
                if gis(st := state(), "stats_menu_open"): return True
                if any(gis(st, f) for f in close_flags[1:]): must_close("skills-nav")
                if not open_tween(): return False
            tap("Up", wait_s=0.18)
            if not attempt: check_menu("tween", frame=shot("skills-nav"))
            if poll_flag("stats_menu_open", 6 if attempt else 1, sleep_first=False): return True
            _b1({"step": "skills", "attempt": attempt, "enter_sent": True})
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
            if nany((veq(c, "name", name) for c in checks)): missing(name, str(exc)[:90])
            poll_flag(MENU_FLAG[name], 14)
            _must(closed(state()) or any(close_menu(name, key) for key in _QT4), "UI_CLOSE_UNVERIFIED:" + name, RuntimeError)
            checks[:] = [c for c in checks if vne(c, "name", name + "_closed") or veq(c, "status", "PASS")]
    def open_crafting():
        if phase == "mcm": nreq("spot")
        open_optional("crafting", lambda: gis(nreq("craft"), "ok"), settle=5.5)
        for _ in range(20):
            if state().get("sitting") is not True: break
            sleep(0.3)
        nreq("spot")
    def next_mcm_row():
        last = _dict(_get(read_json_or(Path(profile_dir, "modops-world.json"), {}, encoding="utf-8") if profile_dir else None, "ui_qa"))
        row = next((n["row"] for n in gseq(last, "navigation") if geq(n, "step", "mcm-row") and is_int(n.get("row"))), 0)
        return row if row and any(geq(c, "name", "mcm_page") and c.get("english_text") for c in gseq(last, "checks")) else row % MCM_ROW_LIMIT + 1
    def settled_mcm_page(step, label="mcm_page", **extra):
        previous = frame = None
        settled = False
        if (signal := poll_flag("journal_menu_open", 18)): sleep(MCM_PAGE_FIRST_SETTLE_S)
        for _ in range(4 if signal else 0):
            sleep(0.12)
            frame = shot(label)
            path = _fpath(frame)
            digest = _try_or(lambda: sha256_bytes(rbytes(path)) if path else None)
            settled = digest is not None and digest == previous
            if settled or digest is None: break
            previous = digest
        _b1({"step": step, "native_signal": signal, "settled": settled, **extra})
        return frame
    def next_mcm_page(frame):
        if not is_open("journal_menu_open"): return
        blank = _mcm_right_panel_blank(frame)
        tap("Down", wait_s=0.2)
        if not blank and not _mcm_page_list_moved(frame, shot("mcm-page-probe")): return
        tap("Enter", wait_s=0.35)
        return settled_mcm_page("mcm-page-retry", "mcm_page_retry", blank=blank)
    def find_mcm_list():
        saw_below = False
        for index in range(8):
            path = _fpath(frame := shot(f"mcm-nav-{index}"))
            verdict = steering(bounded_judge(path, _NAV_PROMPT, NAV_CHOICES, "mcm_selected")) if path else _unverified("SCREENSHOT_MISSING")
            selected = model_navigation_choice(verdict, NAV_CHOICES)
            _b1(mk('step choice verdict screenshot', index, selected, verdict, path))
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
        _b1({"step": "mcm-row", "row": (row := next_mcm_row())})
        tap("Down", wait_s=0.10, n=row)
        tap("Enter")
        if (opened_page := settled_mcm_page("mcm-page-settle")) is None: missing("mcm_page", "MCM_PAGE_NOT_REACHED")
        else: check_menu("mcm_page", frame=opened_page, next_page=next_mcm_page)
        must_close("mcm")
    handlers = mk('skills favorites book crafting wait dialogue',
        open_skills, open_favorites, open_book, open_crafting, lambda: open_optional("wait", lambda: (tap("T"), True)[1]),
        lambda: open_optional("dialogue", lambda: gis(nreq("talk"), "ok"), "Tab"),
    )
    try:
        if phase in _QT2:
            for m in _MENU_SEQ: handlers.get(m, lambda n=m: direct(n))()
        for name in again: (open_crafting if name == "crafting" else direct)(name)
        if phase in _QT1: route_mcm()
        settle_all()
        if deferred_checks is None and any(
            veq(r, "name", "inventory") and _get(r, "verdict", "parts", "screen", "answer", "choice") == "text_overlap"
            for r in checks
        ):
            sleep(6.0)
            checks[:] = [r for r in checks if vnin(r, "name", _QT0)]
            direct("inventory")
            settle_all()
        if deferred_checks and all(veq(r, "status", "PASS") for r in checks if r["name"].endswith("_closed")):
            result.update(status="DEFERRED", reason="UI_VISION_DEFERRED")
        else: finalize_ui_result(result, mcm_gating=mcm_gating)
    except Exception as exc:
        result.update(status="UNVERIFIED", reason=f"{type(exc).__name__}:{str(exc)[:100]}")
        if "CLOSE_UNVERIFIED" not in result["reason"] and "GAME_HEALTH_FAILED" not in result["reason"]:
            cleaned = _try_or(lambda: closed(state(timeout=CLOSE_READ_TIMEOUT_S)) or close_menu("cleanup"), nis(exc, TimeoutError), Exception)
            if not cleaned: result["reason"] += "|UI_CLOSE_UNVERIFIED"
    finally:
        _try_or(settle_all, None, Exception)
        for ex in (pool, nav_pool): ex.shutdown(wait=False, cancel_futures=True)
        result["elapsed_s"] = round(clock() - start, 3)
    return result
