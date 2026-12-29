import concurrent.futures
import modops_vision
from modops_shared import use_shared, as_dict as _dict
use_shared(globals())
from struct import unpack as _upk
from modops_worldqa import _must, _try_or
_CFG = REPO_ROOT / "config"
_PROMPTS = read_json(_CFG / "uiqa-prompts.json")
_QT = load_consts(globals(), "uiqa")
globals().update({"_" + k.upper(): v for k, v in vit(_QT, "prompts")})
globals().update({k: _PROMPTS[k] for k in _PROMPT_KEYS})
CAMERA_PARTS, CAMERA_PRESENCE_PARTS = (m_tup(tuple, _PROMPTS[k]) for k in _QT12)
def _get(d, *ks):
    for k in ks: d = d.get(k) if is_dict(d) else None
    return d
def _is_num(v): return type(v) in (int, float)
def _pick(row, *keys): return {k: row.get(k) for k in keys}
def _fpath(f): return f.get("path") if is_dict(f) else (str(f) if isinstance(f, (str, Path)) else None)
def _grid(frame): return g if is_list(g := _get(frame, "image", "grid")) and leq(g, 144) else None
def _required(phase, mcm_gating):
    return (MENU_PHASE_REQUIRED if phase in _QT2 else set()) | (MCM_PHASE_REQUIRED if mcm_gating and phase != "menus" else set())
def question_parts(kind):
    if kind == "mcm_page": screen, ok, other = _MCM_PAGE_SCREEN + MCM_PAGE_SHAPE, _MCM_PAGE_OK, MCM_NOT_A_PAGE
    else: screen, ok, other = ('Which menu is open? Is it: %s?' % DESCRIPTION[kind]), "Yes: " + DESCRIPTION[kind], OTHER_CHOICES["other"]
    return (('screen', f"{screen} {_PROMPTS['OVERLAP_NOTE']}",
            {'screen_ok': ok, 'other': other, 'loading': OTHER_CHOICES['loading'], 'error': OTHER_CHOICES['error'],
            'text_overlap': _PROMPTS['OVERLAP_CHOICE'], 'faded_text': _PROMPTS['FADED_CHOICE'],
            **({'no_options': _PROMPTS['NO_OPTIONS_CHOICE']} if kind == 'mcm_page' else {})}, 'screen_ok'),
            ('language',
            _LANGUAGE_TEMPLATE.format(line=LANGUAGE_EXCEPTION_LINE, dyndolod=LANGUAGE_EXCEPTION_DYNDOLOD, mcm=LANGUAGE_EXCEPTION_MCM,
            max_en=modops_vision.MAX_ENGLISH_TEXT, note=gs(LANGUAGE_KIND_NOTE, kind)), {**_LANGUAGE_CHOICES, 'missing': OTHER_CHOICES['missing']},
            'all_zh'))
def english_strings(verdict):
    return [] if gnin((ans := _dict(_get(verdict, "answer"))), "choice", _QT11) else [t for t in (gseq(ans, "english_text")) if is_text(t) and t.strip()]
def log_english_text(name, verdict):
    if strings := _dict(verdict).get("english_text"):
        print('[ui] English text on screen {}{}: '.format(name, ' (report-only)' if geq(verdict, 'status', 'PASS') else '') + " | ".join(strings))
    return strings or []
def two_part_verdict(path, parts, *, judge, profile_dir=None, report_only=()):
    started = time.monotonic()
    report_only = tuple(report_only or ())
    def ask(part):
        key, prompt, choices, expected = part
        t0 = time.monotonic()
        v = judge(path, prompt, choices, expected, profile_dir=profile_dir)
        v = dict(v) if is_dict(v) else _unverified("VISION_BAD_VERDICT")
        v.setdefault('elapsed_s', r3(time.monotonic() - t0))
        if geq(v, "status", "FAIL") and (note := NOT_A_DEFECT.get(_get(v, "answer", "choice"))):
            pfm('[ui] {}: {}', note, pstem(path))
            upd_k(v, 'status reason', 'PASS', note)
        return key, v
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(parts), thread_name_prefix="judge-part") as pool:
        done = list(pool.map(ask, parts))
    verdicts = [v for k, v in done if k not in report_only]
    fails = by_geq(verdicts, "status", "FAIL")
    bad = [v for v in verdicts if gne(v, "status", "PASS")]
    status, reason = (_QT100 if not verdicts else _QT101 if not bad else ('FAIL', vget(fails, 0, 'reason', 'VISION_WRONG_CHOICE'))
                      if fails else ('UNVERIFIED', next((v['reason'] for v in bad if gin(v, 'reason', UNSURE)), vget(bad, 0, 'reason', 'VISION_NOT_VERIFIED'))))
    results = dict(done)
    out = dict((fails or bad or verdicts or [sub2(done, 0, 1)])[0])
    if english := english_strings(results.get("language")): out["english_text"] = english
    upd_k(out, 'status reason parts elapsed_s backends screenshot', status, reason, results, r3(time.monotonic() - started),
            [{'part': k, **_pick(v, 'backend', 'elapsed_s')} for k, v in done], str(path))
    if report_only: out["report_only"] = [{"part": k, **_pick(v, "status", "reason")} for k, v in done if k in report_only]
    return out
def _map_viewport_blank(frame):
    return False if (grid := _grid(frame)) is None or nall(map(_is_num, grid)) else sum((adj_h := [abs(grid[r * 16 + c] - grid[r * 16 + c + 1]) for r
            in range(1, 7) for c in range(1, 14)])) / len(adj_h) < 4.5 and max(adj_h) < 15.0
def _decode_png_rgb(path, *, min_w=320, min_h=200):
    if not (raw := try_or(lambda: rbytes(path), b"", OSError)).startswith(b"\x89PNG\r\n\x1a\n"): return 0, 0, 0, []
    pos = 8
    w = h = 0
    bit = 8
    ct = 2
    idat = bytearray()
    while lge(raw, pos + 12):
        ln, tp = _upk(">I4s", raw[pos:pos + 8])
        dt = raw[pos + 8:(pos := pos + 12 + ln) - 4]
        if tp == b"IHDR" and lge(dt, 10): w, h, bit, ct = _upk(">IIBB", dt[:10])
        elif tp == b"IDAT": idat.extend(dt)
    if (bit != 8 or ct not in _QT102 or w < min_w or h < min_h
            or llt(dec := try_or(lambda: zlib.decompress(idat), b"", zlib.error), h * (stride := 1 + w * (bpp := 3 + (ct == 6))))):
        return 0, 0, 0, []
    rows = []
    prev = bytearray(w * bpp)
    for y in range(h):
        ft = dec[y * stride]
        cur = bytearray(dec[y * stride + 1:(y + 1) * stride])
        if ft:
            for i in range(len(cur)):
                a = cur[p] if (p := i - bpp) >= 0 else 0
                b_ = prev[i]
                c = prev[p] if p >= 0 else 0
                cur[i] = (cur[i] + (a if ft == 1 else b_ if ft == 2 else (a + b_) >> 1 if ft == 3
                          else min((a, b_, c), key=lambda x: abs(a + b_ - c - x)))) & 0xFF
        rows.append(prev := cur)
    return w, h, bpp, rows
def _decode_png_luma(path):
    w, h, bpp, rows = _decode_png_rgb(path)
    return w, h, [[(r[i] * 77 + r[i + 1] * 150 + r[i + 2] * 29) >> 8 for i in range(0, len(r), bpp)] for r in rows]
def _bar_bands(rows, w, h):
    lim = h // 4
    return (next((y for y in range(lim) if sum(rows[y]) >= 2 * w), lim),
            next((h - 1 - y for y in range(h - 1, h - lim - 1, -1) if sum(rows[y]) >= 2 * w), lim))
def _letterbox_widget_clip(frame):
    if not (path := _fpath(frame)) or not (dec := _decode_png_luma(path))[2]: return False
    w, h, rows = dec
    top, bot = _bar_bands(rows, w, h)
    if top < (mb := max(16, h // 30)) or bot < mb or abs(top - bot) > max(6, h // 90) or (span := min(45, h - top - bot - 1)) < 30: return False
    need = int(span * 0.85)
    for y0 in (top + 1, h - bot - span):
        edges = []
        for x in range(4, w - 4):
            pos_n = neg_n = 0
            for y in range(y0, y0 + span):
                if (d := sub2(rows, y, x) - sub2(rows, y, x - 1)) >= 18: pos_n += 1
                elif d <= -18: neg_n += 1
            if max(pos_n, neg_n) >= need and (not edges or x - edges[-1] > 4): edges.append(x)
        if lge(edges, 3): return True
    return False
def tonemap_pq_luma(r, g, b, *, max_val=65535.0):
    def n(v):
        return 10000.0 * (max(0.0, (x := (min(1.0, max(0.0, v / max_val)) ** 0.0126833135)) - 0.8359375) / max(1e-09,
                18.8515625 - 18.6875 * x)) ** 6.277394636
    return round(255.0 * (y := 0.2627 * n(r) + 0.678 * n(g) + 0.0593 * n(b)) / (y + 203.0))
def tm_diff_widget_clip(hud_on, hud_off):
    w, h, on = _decode_png_luma(p) if (p := _fpath(hud_on)) else _QT103
    w2, h2, off = _decode_png_luma(p2) if (p2 := _fpath(hud_off)) else _QT103
    top = bot = tot = 0
    rsn = None
    if on and (w, h) == (w2, h2):
        top, bot = _bar_bands(on, w, h)
        if (mh := h - bot - top) >= 24:
            mask = [[abs(a - b) >= 12 for a, b in zip(on[y], off[y])] for y in range(top, h - bot)]
            tot = sum(map(sum, mask))
            def _hit(g, idx, st):
                run = 0
                for j in range(vl(g, 0)):
                    if (run := run + 1 if sub2(g, idx, j) and sum(sub2(g, idx + d * st, j) for d in range(min(8, len(g)))) >= 6 else 0) >= 8: return True
                return False
            mb = max(16, h // 30)
            if (top >= mb and _hit(mask, 0, 1)) or (bot >= mb and _hit(mask, mh - 1, -1)): rsn = "WIDGET_CLIPPED_BY_LETTERBOX"
            elif ((not top and _hit(mask, 0, 1)) or (not bot and _hit(mask, mh - 1, -1))
                  or _hit(tm := list(zip(*mask)), 0, 1) or _hit(tm, w - 1, -1)):
                rsn = "WIDGET_CLIPPED_AT_EDGE"
    return mk("clipped reason bar_top bar_bot hud_pixels", bool(rsn), rsn, top, bot, tot)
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
    rsn = ("MAP_VIEWPORT_BLANK_OR_HAZE" if kind == "map" and _map_viewport_blank(frame)
           else "WIDGET_CLIPPED_BY_LETTERBOX" if kind == "dialogue" and _letterbox_widget_clip(frame)
           else "WIDGET_CLIPPED_AT_EDGE" if kind in _QT105 and _corner_edge_widget_clip(frame) else None)
    return (mk('status reason backend model screenshot', "FAIL", rsn, "pixel-grid", None, str(path))
            if rsn else two_part_verdict(path, question_parts(kind), judge=judge, profile_dir=profile_dir, report_only=report_only))
def interior_shadow_crush(frame):
    if not (path := _fpath(frame)): return
    w, h, rows = _decode_png_luma(path)
    if not rows: return
    if not (flat := sorted(sub2(rows, y, x) for y in range(h // 10, h - h // 10, 2) for x in range(0, w, 2))): return
    n = len(flat)
    p50 = flat[n // 2]
    p75 = flat[(n * 3) // 4]
    crushed = r1(sum((v < 16 for v in flat)) * 100.0 / n)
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
    if any_in(_QT10, str(context).lower()) and (crush := interior_shadow_crush(frame)):
        return mku(crush, 'context choice', context, "interior_too_dark")
    ask = (question_parts("play")[1][1:] if context == "play_text"
           else (_MOD_HEALTH_PROMPT.format(ctx=context.replace("_", " "), notice=_PROMPTS["NOTICE_NOTE"]), MOD_HEALTH_CHOICES, "mod_healthy"))
    if ndict(v := judge(path, *ask, profile_dir=profile_dir)): return _unverified("VISION_INVALID_RESULT", context=context)
    choice = PLAY_TEXT_CODES.get(c := _get(v, "answer", "choice"), c)
    out = dict(v, context=context, choice=choice, **({"english_text": text} if (text := english_strings(v)) else {}))
    if geq(v, "status", "FAIL") and choice in MOD_HEALTH_DIAGNOSIS: out["diagnosis"] = MOD_HEALTH_DIAGNOSIS[choice]
    return out
def camera_verdict(frame, *, judge=modops_vision.judge, profile_dir=None, gating=False):
    return (_unverified("CAMERA_SCREENSHOT_MISSING")) if (not (path := _fpath(frame))) else (two_part_verdict(path, CAMERA_PRESENCE_PARTS if gating else CAMERA_PARTS, judge=judge, profile_dir=profile_dir))
def min_confidence(verdict):
    def collect(item):
        if _is_num(conf := _get(item, "answer", "confidence")): yield conf
        for part in _dict(_get(item, "parts")).values(): yield from collect(part)
    return min(collect(verdict), default=None)
def is_marginal(verdict):
    return (low := min_confidence(verdict) if geq(_dict(verdict), "status", "PASS") else None) is not None and low < MARGINAL_CONFIDENCE
def prefer_stronger(first, second, first_shot, second_shot):
    low1 = min_confidence(first)
    low2 = min_confidence(second)
    return {
        **(first if (keep1 := geq(second, "status", "PASS") and low1 is not None and (low2 is None or low2 <= low1)) else second),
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
    return (((gin(screen, "reason", UNSURE) and choice != "error") or choice == "no_options") or (geq(screen, "status", "FAIL") and choice
            in _QT9)) and ((geq(language, "status", "PASS") or (gin(language, "reason", UNSURE) and spoken == "all_zh")) or "language" in report_only)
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
    if (not ((low := (_get(first, 'parts', 'screen', 'answer', 'choice') == 'text_overlap'
            or (geq(first, 'status', 'UNVERIFIED') and gin(first, 'reason', UNSURE)) or gin(first, 'reason', _QT8))) or is_marginal(first))):
        return first
    if expired(): return {**first, 'recheck_skipped': deadline_reason}
    second = evaluate(extra)
    return prefer_stronger(first, second, first_shot, extra_path) if not low else {**second, 'recheck': {first_key: first, "first_screenshot": first_shot,
        "second_screenshot": extra_path, "threshold": modops_vision.THRESHOLD}}
def camera_group_verdict(group, *, judge=modops_vision.judge, profile_dir=None, gating=False, time_left=None):
    return _recheck_verdict(
        (grp := group or {}).get("screenshot"), grp.get("camera_extra_screenshot"),
        lambda f: camera_verdict(f, judge=judge, profile_dir=profile_dir, gating=gating),
        time_left=time_left, deadline_reason="JUDGE_NATIVE_SESSION_DEADLINE",
    )
def camera_gate(camera_qa):
    rows = {k: v or {} for k, v in _dict(camera_qa).items()}
    return ([CAMERA_GATING_GROUP] if gne(gd(rows, CAMERA_GATING_GROUP), "status", "PASS") else []), [{"group": k, **_pick(v, "status", "reason")} for k,
            v in rows.items() if k != CAMERA_GATING_GROUP and gne(v, "status", "PASS")]
def _native_state(sender, native, *, blocked=None, timeout=None):
    sender.guard()
    val = native.request("state", guard=sender.guard, **({} if timeout is None else {"timeout": timeout}))
    _must(is_dict(val) and gis(val, "ok") and gis(val, "ready"), "NATIVE_MENU_STATE_UNVERIFIED", RuntimeError)
    _must(blocked is None or val.get("menu_blocked") is blocked, "NATIVE_MENU_BLOCKING_UNEXPECTED", RuntimeError)
    return val
def steering(verdict):
    return (mku(verdict, 'raw_status raw_reason status reason', verdict["status"], verdict["reason"], "STEER", "NAVIGATION_STEP_NOT_FINAL")) if (is_dict(verdict) and geq(verdict, "status", "FAIL") and geq(verdict, "reason", "VISION_WRONG_CHOICE")) else (verdict)
def model_navigation_choice(verdict, choices):
    choice, conf = gg(_dict(_get(verdict, "answer")), 'choice confidence')
    return choice if choice in choices and _is_num(conf) and conf >= modops_vision.THRESHOLD else None
def merge_ui_results(first, second):
    def joined(key): return list(gseq(first, key)) + list(gseq(second, key))
    retried = smap(gnm, gseq(second, "checks"))
    merged = dict(first, checks=[r for r in gseq(first, 'checks') if gnin(r, 'name', retried)] + list(gseq(second, 'checks')),
            navigation=joined('navigation'), phase='all', elapsed_s=r3(g0(first, 'elapsed_s') + g0(second, 'elapsed_s')),
            phases=[first.get('phase'), second.get('phase')])
    s1 = first.get("status")
    s2 = second.get("status")
    if s1 in (ok := ("PASS", (native_only := "PASS_WITH_NATIVE_EXCEPTIONS"))) and s2 in ok:
        merged.update(st_r(native_only, first.get("reason")) if native_only in (s1, s2)
                      else st_r("PASS", "ALL_UI_AND_CLOSURES_JUDGED"))
    elif {s1, s2} <= {"DEFERRED", *ok}: upd_k(merged, 'status reason', 'DEFERRED', 'UI_VISION_DEFERRED')
    else:
        upd_k(merged, 'status reason', 'UNVERIFIED', (second if s1 in ('DEFERRED', *ok) else first).get('reason', 'UI_SCREEN_OR_NATIVE_UNVERIFIED'))
    if ro := joined("report_only"): merged["report_only"] = ro
    return merged
def wait_hud_quiet(capture, guard, *, clock=time.monotonic, sleep=time.sleep, max_s=None, poll_s=None):
    max_s = nn(max_s, HUD_QUIET_MAX_S)
    poll_s = nn(poll_s, HUD_QUIET_POLL_S)
    begin = clock()
    quiet = 0
    polls = 0
    def rep(status, **kw): return {"status": status, "polls": polls, "waited_s": round(clock() - begin, 2), **kw}
    while True:
        try:
            guard()
            frame = capture("hud-wait")
        except Exception as exc: return rep("UNVERIFIED", reason="HUD_WAIT_" + ename(exc))
        polls += 1
        cells = _get(frame, "image", "qa_menu_regions", "notification")
        if nlist(cells) or not cells: return rep("UNVERIFIED", reason="HUD_REGION_UNAVAILABLE")
        last = sum(1 for v in cells if _is_num(v) and v >= HUD_TEXT_CELL_LUMA)
        quiet = quiet + 1 if last <= HUD_TEXT_MAX_CELLS else 0
        if quiet >= 2 or clock() - begin >= max_s: return rep("QUIET" if quiet >= 2 else "TIMEOUT", text_cells=last)
        sleep(poll_s)
def _mcm_right_panel_blank(frame):
    return (grid := _grid(frame)) is not None and all(_is_num(v) and v < 3.0 for r in range(2, 7) for v in grid[r * 16 + 5:r * 16 + 13])
def apply_ui_verdict(row, verdict):
    upd_k(row, 'verdict status', verdict, verdict["status"])
    if english := log_english_text(gnm(row), verdict): row["english_text"] = english
    if (recheck := gmap(verdict, "recheck")).get("second_screenshot") and recheck.get("kept",
            "second") == "second": row["screenshot"] = recheck["second_screenshot"]
def finalize_ui_result(result, *, mcm_gating=True):
    checks = gl(result, "checks")
    required = _required(result.get("phase", "all"), mcm_gating)
    required |= {r["name"] for r in checks if vin(r, "name", MENU_OPTIONAL) and geq(r, "status", "FAIL")}
    checked = {r["name"] for r in checks if geq(r, "status", "PASS") and vin(r, "name", required)}
    if ((exceptions := [r['name'] for r in checks if veq(r, 'name', 'book') and geq(r, 'status', 'UNVERIFIED')
            and gin(r, 'reason', BOOK_NATIVE_EXCEPTIONS)]) and 'book' in required):
        checked.add("book")
        for r in checks:
            if veq(r, "name", "book"): upd_k(r, 'status native_reason', 'NATIVE_UNAVAILABLE', r['reason'])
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
        else: upd_k(result, 'status reason', 'PASS', 'ALL_UI_AND_CLOSURES_JUDGED')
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
    def timeout_v(rem, **kw):
        return _unverified('JUDGE_UI_BUDGET_EXCEEDED' if rem <= JUDGE_RESULT_TIMEOUT_S else 'JUDGE_TimeoutError', backend=None, model=None, **kw)
    def settle_all():
        for row, fut in pending:
            rem = budget_left()
            try: v = fut.result(timeout=max(0.0, min(JUDGE_RESULT_TIMEOUT_S, rem)))
            except concurrent.futures.TimeoutError:
                fut.cancel()
                v = timeout_v(rem, screenshot=row.get("screenshot"))
            except Exception as exc: v = _unverified("JUDGE_" + ename(exc), backend=None, model=None, screenshot=row.get("screenshot"))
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
        ap(pending, row, pool.submit(_recheck_verdict, frame, extra, lambda f: ui_verdict(f, name, judge=judge, profile_dir=profile_dir,
            report_only=row_ro), time_left=budget_left, deadline_reason="JUDGE_UI_BUDGET_EXCEEDED", first_key="first_verdict",
            distinct_extra=True, null_model=True, next_page=row.get("next_page_screenshot"), report_only=row_ro))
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
    def open_tween(): return any(is_open() or (tap("Tab"), poll_flag("menu_blocked", 22))[1] for _ in range(2))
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
    def settled_mcm_page(step, label="mcm_page", **extra):
        previous = frame = None
        settled = False
        if (signal := poll_flag("journal_menu_open", 18)): sleep(MCM_PAGE_FIRST_SETTLE_S)
        for _ in range(4 if signal else 0):
            sleep(0.12)
            frame = shot(label)
            path = _fpath(frame)
            digest = _try_or(lambda: sha256_bytes(rbytes(path)) if path else None)
            if (settled := digest is not None and digest == previous) or digest is None: break
            previous = digest
        _b1({"step": step, "native_signal": signal, "settled": settled, **extra})
        return frame
    def next_mcm_page(frame):
        if not is_open("journal_menu_open"): return
        blank = _mcm_right_panel_blank(frame)
        tap("Down", wait_s=0.2)
        if not blank and not (bool((a := _grid(frame)) and (b := _grid(shot("mcm-page-probe"))))
                              and any(abs(a[r * 16 + c] - b[r * 16 + c]) > 1.0 for r in range(1, 7) for c in _QT106)):
            return
        tap("Enter", wait_s=0.35)
        return settled_mcm_page("mcm-page-retry", "mcm_page_retry", blank=blank)
    try:
        if phase in _QT2:
            for m in _MENU_SEQ:
                if m == "skills":
                    state(blocked=False)
                    if not open_tween():
                        missing("tween", "TWEEN_MENU_NOT_OPEN_NATIVE")
                        missing("skills", "SKILLS_NAVIGATION_UNVERIFIED")
                        if is_open(): must_close("skills-nav")
                        continue
                    for attempt in range(SKILLS_ENTER_ATTEMPTS):
                        if attempt:
                            if gis(st := state(), "stats_menu_open"): break
                            if any(gis(st, f) for f in close_flags[1:]): must_close("skills-nav")
                            if not open_tween():
                                missing("skills", "NATIVE_SKILLS_MENU_NOT_OPEN")
                                must_close("skills-nav")
                                break
                        tap("Up", wait_s=0.18)
                        if not attempt: check_menu("tween", frame=shot("skills-nav"))
                        if poll_flag("stats_menu_open", 6 if attempt else 1, sleep_first=False): break
                        _b1({"step": "skills", "attempt": attempt, "enter_sent": True})
                        tap("Enter", wait_s=0.25)
                        if poll_flag("stats_menu_open", SKILLS_OPEN_POLLS, sleep_first=False): break
                    else:
                        missing("skills", "NATIVE_SKILLS_MENU_NOT_OPEN")
                        must_close("skills-nav")
                        continue
                    if is_open("stats_menu_open"):
                        sleep(0.85)
                        check_close("skills")
                elif m == "favorites":
                    state(blocked=False)
                    tap("Q")
                    if not poll_flag("menu_blocked", 14):
                        tap("I")
                        if poll_flag("inventory_menu_open", 16): fav_tap(0.12)
                        if is_open(): must_close("favorites-prep")
                        tap("Q")
                        poll_flag("menu_blocked", 16)
                    if not is_open(): missing("favorites", "FAVORITES_MENU_NOT_OPEN")
                    else:
                        tap("1", wait_s=0.15)
                        if not is_open():
                            tap("Q")
                            if not poll_flag("menu_blocked", 12):
                                missing("favorites", "FAVORITES_MENU_NOT_OPEN")
                                continue
                        check_close("favorites")
                elif m == "book":
                    state(blocked=False)
                    if (prep := nreq("book")).get("ok") is not True or prep.get("book_available") is not True:
                        missing("book", "NATIVE_BOOK_PREPARATION_UNVERIFIED")
                        continue
                    ok_bk = False
                    for polls in _QT5:
                        if nreq("open_book").get("ok") is not True:
                            if is_open("book_menu_open"):
                                ok_bk = True
                                break
                            missing("book", "NATIVE_BOOK_OPEN_REFUSED")
                            break
                        if poll_flag("book_menu_open", polls):
                            ok_bk = True
                            break
                    else: missing("book", "NATIVE_BOOK_MENU_NOT_OPEN")
                    if ok_bk:
                        sleep(0.45)
                        check_close("book")
                elif m == "crafting": open_crafting()
                elif m == "wait": open_optional("wait", lambda: (tap("T"), True)[1])
                elif m == "dialogue": open_optional("dialogue", lambda: gis(nreq("talk"), "ok"), "Tab")
                else: direct(m)
        for name in again: (open_crafting if name == "crafting" else direct)(name)
        if phase in _QT1:
            state(blocked=False)
            tap("Escape", wait_s=0.20)
            tap("Down", wait_s=0.06, n=5)
            sleep(0.12)
            saw_below = False
            found_list, failure = _QT109
            def bounded_judge(path, *args):
                if (rem := budget_left()) <= 0: return timeout_v(0)
                fut = nav_pool.submit(judge, path, *args, profile_dir=profile_dir)
                concurrent.futures.wait([fut], timeout=min(JUDGE_RESULT_TIMEOUT_S, rem))
                return fut.result() if fut.done() else (fut.cancel(), timeout_v(rem))[1]
            for index in range(8):
                path = _fpath(frame := shot(f"mcm-nav-{index}"))
                verdict = steering(bounded_judge(path, _NAV_PROMPT, NAV_CHOICES, "mcm_selected")) if path else _unverified("SCREENSHOT_MISSING")
                selected = model_navigation_choice(verdict, NAV_CHOICES)
                _b1(mk('step choice verdict screenshot', index, selected, verdict, path))
                if selected is None or selected in _NAV_STOP:
                    found_list, failure = _QT108
                    break
                if selected == "mcm_open":
                    found_list = frame
                    failure = None
                    break
                if selected == "mcm_selected":
                    _must(is_open("journal_menu_open"), "NATIVE_MCM_CONTEXT_UNVERIFIED", RuntimeError)
                    tap("Enter", wait_s=0.35)
                    found_list = shot('mcm_list')
                    failure = None
                    break
                if selected == "need_system": tap("Right", wait_s=0.08, n=1 if index else 2)
                elif selected == "mcm_below" and not saw_below:
                    saw_below = True
                    tap("Down", wait_s=0.08, n=5)
                else: tap("Up" if selected == "mcm_above" else "Down")
                sleep(0.14)
            if found_list is None:
                for name in _QT3: missing(name, failure or "MCM_LIST_NOT_REACHED")
                must_close("mcm-navigation")
            else:
                check_menu("mcm_list", frame=found_list)
                last = _dict(_get(read_json_or(Path(profile_dir, "modops-world.json"), {}, encoding="utf-8") if profile_dir else None, "ui_qa"))
                row = row0 if (row0 := next((n["row"] for n in gseq(last, "navigation") if geq(n, "step", "mcm-row") and gt_i(n, "row")), 0)) and any(
                    geq(c, "name", "mcm_page") and c.get("english_text") for c in gseq(last, "checks")) else row0 % MCM_ROW_LIMIT + 1
                _b1({"step": "mcm-row", "row": row})
                tap("Down", wait_s=0.10, n=row)
                tap("Enter")
                if (opened_page := settled_mcm_page("mcm-page-settle")) is None: missing("mcm_page", "MCM_PAGE_NOT_REACHED")
                else: check_menu("mcm_page", frame=opened_page, next_page=next_mcm_page)
                must_close("mcm")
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
            upd_k(result, 'status reason', 'DEFERRED', 'UI_VISION_DEFERRED')
        else: finalize_ui_result(result, mcm_gating=mcm_gating)
    except Exception as exc:
        upd_k(result, 'status reason', 'UNVERIFIED', f'{ename(exc)}:{str(exc)[:100]}')
        if "CLOSE_UNVERIFIED" not in result["reason"] and "GAME_HEALTH_FAILED" not in result["reason"]:
            if not _try_or(lambda: closed(state(timeout=CLOSE_READ_TIMEOUT_S)) or close_menu("cleanup"), nis(exc, TimeoutError),
                    Exception): result["reason"] += "|UI_CLOSE_UNVERIFIED"
    finally:
        _try_or(settle_all, None, Exception)
        for ex in (pool, nav_pool): ex.shutdown(wait=False, cancel_futures=True)
        result['elapsed_s'] = r3(clock() - start)
    return result
