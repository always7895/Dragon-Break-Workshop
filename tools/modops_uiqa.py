from concurrent.futures import ThreadPoolExecutor as _Pool, TimeoutError as _TOut, wait as _cf_wait
import modops_vision
from modops_shared import use_shared, as_dict as _dict
use_shared(globals())
from modops_worldqa import _must, _try_or
_CFG = REPO_ROOT / 'config'
_PROMPTS = read_json(_CFG / 'uiqa-prompts.json')
_QT = _X3227(globals())
globals().update({'_' + k.upper(): v for k, v in _X3228(_QT)})
globals().update(pick_k(_PROMPTS, _PROMPT_KEYS))
CAMERA_PARTS, CAMERA_PRESENCE_PARTS = (m_tup(tuple, _PROMPTS[k]) for k in _QT12)

def _get(d, *ks):
    for k in ks:
        d = d.get(k) if is_dict(d) else None
    return d

def _is_num(v):
    return type(v) in _T_IF

def _pick(row, *keys):
    return pick_g(row, keys)

def _fpath(f):
    return _X66(f) if is_dict(f) else str(f) if isinstance(f, (str, Path)) else None

def _grid(frame):
    return g if is_list((g := _get(frame, 'image', 'grid'))) and _X3229(g) else None

def _required(phase, mcm_gating):
    return (MENU_PHASE_REQUIRED if phase in _QT2 else set()) | (MCM_PHASE_REQUIRED if mcm_gating and phase != 'menus' else set())

def question_parts(kind):
    screen, ok, other = (_MCM_PAGE_SCREEN + MCM_PAGE_SHAPE, _MCM_PAGE_OK, MCM_NOT_A_PAGE) if kind == 'mcm_page' else (
        f'Which menu is open? Is it: {DESCRIPTION[kind]}?', 'Yes: ' + DESCRIPTION[kind], OTHER_CHOICES['other'])
    return (('screen', f"{screen} {_PROMPTS['OVERLAP_NOTE']}", {'screen_ok': ok, 'other': other, 'loading': OTHER_CHOICES['loading'],
        'error': OTHER_CHOICES['error'], 'text_overlap': _PROMPTS['OVERLAP_CHOICE'], 'faded_text': _PROMPTS['FADED_CHOICE'],
        **({'no_options': _PROMPTS['NO_OPTIONS_CHOICE']} if kind == 'mcm_page' else {})}, 'screen_ok'),
        ('language', _LANGUAGE_TEMPLATE.format(line=LANGUAGE_EXCEPTION_LINE, dyndolod=LANGUAGE_EXCEPTION_DYNDOLOD, mcm=LANGUAGE_EXCEPTION_MCM,
            max_en=modops_vision.MAX_ENGLISH_TEXT, note=gs(LANGUAGE_KIND_NOTE, kind)), {**_LANGUAGE_CHOICES, 'missing': OTHER_CHOICES['missing']}, 'all_zh'))

def english_strings(verdict):
    return [] if _X3230((ans := _dict(_get(verdict, 'answer')))) else [t for t in _X3231(ans) if is_text(t) and t.strip()]

def log_english_text(name, verdict):
    if (strings := _X3232(_dict(verdict))):
        print('[ui] English text on screen {}{}: '.format(name, ' (report-only)' if _X1138(verdict) else '') + _X2270(strings))
    return strings or []

def two_part_verdict(path, parts, *, judge, profile_dir=None, report_only=()):
    started = mono()
    report_only = tuple(report_only or ())

    def ask(part):
        key, prompt, choices, expected = part
        t0 = mono()
        v = judge(path, prompt, choices, expected, profile_dir=profile_dir)
        v = dict(v) if is_dict(v) else _X4569()
        v.setdefault('elapsed_s', r3(mono() - t0))
        if _X265(v) and (note := NOT_A_DEFECT.get(_get(v, 'answer', 'choice'))):
            pfm('[ui] {}: {}', note, pstem(path))
            _X2240(v, 'PASS', note)
        return (key, v)
    with _Pool(max_workers=len(parts), thread_name_prefix='judge-part') as pool:
        done = list(pool.map(ask, parts))
    fails = _X3233((verdicts := [v for k, v in done if k not in report_only]))
    bad = lflt(_X1708, verdicts)
    status, reason = _QT100 if not verdicts else _QT101 if not bad else ('FAIL', _X3234(fails)) if fails else ('UNVERIFIED', nx(((v['reason'] for v in bad if _X3251(v))), _X4328(bad)))
    out = _X3235(fails or bad or verdicts or [_X164(done)])
    if (english := english_strings(_X3236((results := dict(done))))):
        out['english_text'] = english
    _X3237(out, status, reason, results, r3(mono() - started), [{'part': k, **_pick(v,
        'backend', 'elapsed_s')} for k, v in done], str(path))
    if report_only:
        out['report_only'] = [{'part': k, **_pick(v, 'status', 'reason')} for k, v in done if k in report_only]
    return out

def _map_viewport_blank(frame):
    return False if (grid := _grid(frame)) is None or nall(map(_is_num,
        grid)) else sum((adj_h := [abs(grid[r * 16 + c] - grid[r * 16 + c + 1]) for r in _X3238() for c in _X3239()])) / len(adj_h) < 4.5 and max(adj_h) < 15.0

def _decode_png_rgb(path, *, min_w=320, min_h=200):
    if nsw((raw := try_or(lambda: rbytes(path), b'', OSError)), b'\x89PNG\r\n\x1a\n'):
        return (0, 0, 0, [])
    pos = 8
    w = h = 0
    bit = 8
    ct = 2
    idat = bytearray()
    while lge(raw, pos + 12):
        ln, tp = _upk('>I4s', raw[pos:pos + 8])
        dt = raw[pos + 8:(pos := (pos + 12 + ln)) - 4]
        if tp == b'IHDR' and _X3240(dt):
            w, h, bit, ct = _upk('>IIBB', dt[:10])
        elif tp == b'IDAT':
            idat += dt
    if bit != 8 or ct not in _QT102 or w < min_w or h < min_h or llt((dec := try_or(lambda: _zdec(idat), b'', _zerr)),
        h * (stride := 1 + w * (bpp := 3 + (ct == 6)))):
        return (0, 0, 0, [])
    rows = []
    prev = bytearray(w * bpp)
    for y in range(h):
        ft = dec[y * stride]
        cur = bytearray(dec[y * stride + 1:(y + 1) * stride])
        if ft:
            for i in _X987(cur):
                a = cur[p] if (p := (i - bpp)) >= 0 else 0
                b_ = prev[i]
                c = prev[p] if p >= 0 else 0
                cur[i] = cur[i] + (a if ft == 1 else b_ if ft == 2 else a + b_ >> 1 if ft == 3 else min((a, b_, c),
                    key=lambda x: abs(a + b_ - c - x))) & 255
        rows.append((prev := cur))
    return (w, h, bpp, rows)

def _decode_png_luma(path):
    w, h, bpp, rows = _decode_png_rgb(path)
    return (w, h, [[r[i] * 77 + r[i + 1] * 150 + r[i + 2] * 29 >> 8 for i in range(0, len(r), bpp)] for r in rows])

def _bar_bands(rows, w, h):
    lim = h // 4
    return (nx(((y for y in range(lim) if sum(rows[y]) >= 2 * w)), lim), nx(((h - 1 - y for y in range(h - 1, h - lim - 1,
            -1) if sum(rows[y]) >= 2 * w)), lim))

def _edge_hits(grid, y0, span, thr, need, n_edges):
    edges = []
    for x in range(4, _X71(grid) - 4):
        ds = [sub2(grid, y, x) - sub2(grid, y, x - 1) for y in range(y0, y0 + span)]
        if max(sum((d >= thr for d in ds)), sum((d <= -thr for d in ds))) >= need and (not edges or x - last(edges) > 4):
            edges.append(x)
    return lge(edges, n_edges)

def _letterbox_widget_clip(frame):
    if not (path := _fpath(frame)) or _X1200((dec := _decode_png_luma(path))):
        return False
    w, h, rows = dec
    top, bot = _bar_bands(rows, w, h)
    return False if top < (mb := _X3241(h // 30)) or bot < mb or abs(top - bot) > _X3242(h // 90) or ((span := _X3243(h - top - bot - 1)) < 30) else any((_edge_hits(rows, y0, span, 18, int(span * 0.85), 3) for y0 in (top + 1, h - bot - span)))

def tonemap_pq_luma(r, g, b, *, max_val=65535.0):

    def n(v):
        return 10000.0 * (_X968((x := (_X4329(_X968(v / max_val)) ** 0.0126833135)) - 0.8359375) / _X3244(18.8515625 - 18.6875 * x)) ** 6.277394636
    return round(255.0 * (y := (0.2627 * n(r) + 0.678 * n(g) + 0.0593 * n(b))) / (y + 203.0))

def tm_diff_widget_clip(hud_on, hud_off):
    w, h, on = _decode_png_luma(p) if (p := _fpath(hud_on)) else _QT103
    w2, h2, off = _decode_png_luma(p2) if (p2 := _fpath(hud_off)) else _QT103
    top = bot = tot = 0
    rsn = None
    if on and (w, h) == (w2, h2):
        top, bot = _bar_bands(on, w, h)
        et, eb = (top if top >= (mb := _X3241(h // 30)) else 0), (bot if bot >= mb else 0)
        if (mh := (h - eb - et)) >= 24:
            tot = sum(map(sum, (mask := [[abs(a - b) >= 12 for a, b in zip(on[y], off[y])] for y in range(et, h - eb)])))

            def _hit(g, idx, st):
                run = 0
                for j in range(_X71(g)):
                    if (run := (run + 1 if sub2(g, idx, j) and sum((sub2(g, idx + d * st, j) for d in range(_X1599(len(g))))) >= 6 else 0)) >= 8:
                        return True
                return False
            tm = list(zip(*mask))
            if any((c and _hit(mask, ix, s) for c, ix, s in ((et > 0, 0, 1), (eb > 0, mh - 1, -1)))):
                rsn = 'WIDGET_CLIPPED_BY_LETTERBOX'
            elif any((c and _hit(g, ix, s) for c, g, ix, s in ((et == 0, mask, 0, 1), (eb == 0, mask, mh - 1, -1), (1, tm, 0, 1), (1, tm, w - 1, -1)))):
                rsn = 'WIDGET_CLIPPED_AT_EDGE'
    return mk('clipped reason bar_top bar_bot hud_pixels', bool(rsn), rsn, top, bot, tot)

def _corner_edge_widget_clip(frame):
    w, h, rows = _decode_png_luma(path) if (path := _fpath(frame)) else _QT103
    if not rows or min(w, h) < 64 or (span := min(40, h // 4, w // 4)) < 28:
        return False
    need = int(span * 0.9)
    return any((sum((er := grid[ey])) / _X71(grid) >= 10.0 and max(er) - min(er) >= 35 and _edge_hits(grid, y0, span, 24, need, n_edges) for grid,
        n_edges in ((rows, 3), (list(zip(*rows)), 2)) for y0, ey in (_QT104, (len(grid) - span, len(grid) - 1))))

def ui_verdict(frame, kind, *, judge=modops_vision.judge, profile_dir=None, report_only=()):
    return _X4570() if not (path := _fpath(frame)) else _X3246('status reason backend model screenshot', rsn, 'pixel-grid', None,
        str(path)) if (rsn := ('MAP_VIEWPORT_BLANK_OR_HAZE' if kind == 'map'
        and _map_viewport_blank(frame) else 'WIDGET_CLIPPED_BY_LETTERBOX' if kind == 'dialogue' and _letterbox_widget_clip(frame) else 'WIDGET_CLIPPED_AT_EDGE' if kind in _QT105 and _corner_edge_widget_clip(frame) else None)) else two_part_verdict(path, question_parts(kind), judge=judge, profile_dir=profile_dir, report_only=report_only)

def interior_shadow_crush(frame):
    if not (path := _fpath(frame)): return
    w, h, rows = _decode_png_luma(path)
    if not (rows and ((flat := sorted((sub2(rows, y, x) for y in _X1416(h // 10, h - h // 10) for x in _X1416(0, w)))))): return
    n = len(flat)
    if (p50 := flat[n // 2]) < 20 and (p75 := flat[n * 3 // 4]) < 42 and (crushed := r1(sum((v < 16 for v in flat)) * 100.0 / n)) >= 45.0:
        return _X3246('status reason backend model p50 p75 crushed_pct screenshot diagnosis', 'INTERIOR_TOO_DARK', 'pixel-grid', None, p50, p75,
            crushed, str(path), _X4330())

def mod_health_verdict(frame, *, context='world_hud', judge=modops_vision.judge, profile_dir=None):
    if not (path := _fpath(frame)):
        return _X4571(context=context)
    if any_in(_QT10, _X3247(context)) and (crush := interior_shadow_crush(frame)):
        return _X4331(crush, context)
    if ndict((v := judge(path, *(question_parts('play')[1][1:] if context == 'play_text' else (_MOD_HEALTH_PROMPT.format(ctx=_X3249(context),
        notice=_PROMPTS['NOTICE_NOTE']), MOD_HEALTH_CHOICES, 'mod_healthy')), profile_dir=profile_dir))):
        return _X4572(context=context)
    choice = PLAY_TEXT_CODES.get((c := _get(v, 'answer', 'choice')), c)
    out = dict(v, context=context, choice=choice, **{'english_text': text} if (text := english_strings(v)) else {})
    if _X265(v) and choice in MOD_HEALTH_DIAGNOSIS:
        out['diagnosis'] = MOD_HEALTH_DIAGNOSIS[choice]
    return out

def camera_verdict(frame, *, judge=modops_vision.judge, profile_dir=None, gating=False):
    return _X4573() if not (path := _fpath(frame)) else two_part_verdict(path,
        CAMERA_PRESENCE_PARTS if gating else CAMERA_PARTS, judge=judge, profile_dir=profile_dir)

def min_confidence(verdict):

    def collect(item):
        if _is_num((conf := _get(item, 'answer', 'confidence'))):
            yield conf
        for part in _dict(_get(item, 'parts')).values():
            yield from collect(part)
    return _X3250(collect(verdict))

def is_marginal(verdict):
    return (low := (min_confidence(verdict) if _X1138(_dict(verdict)) else None)) is not None and low < MARGINAL_CONFIDENCE

def prefer_stronger(first, second, first_shot, second_shot):
    low1 = min_confidence(first)
    low2 = min_confidence(second)
    return {**(first if (keep1 := (_X1138(second) and low1 is not None and (low2 is None or low2 <= low1))) else second),
        'recheck': mk('first_verdict second_verdict first_screenshot second_screenshot reason marginal_below threshold kept', None if keep1 else first,
        second if keep1 else None, first_shot, second_shot, 'MARGINAL_CONFIDENCE', MARGINAL_CONFIDENCE, modops_vision.THRESHOLD, 'first' if keep1 else 'second')}

def _may_use_next_page(first, report_only=()):
    screen = _dict(_get(first, 'parts', 'screen'))
    language = _dict(_get(first, 'parts', 'language'))
    choice = _get(screen, 'answer', 'choice')
    return ((_X3251(screen) and choice != 'error' or choice == 'no_options') or (_X265(screen)
        and choice in _QT9)) and ((_X1138(language) or (_X3251(language) and _get(language, 'answer',
        'choice') == 'all_zh')) or 'language' in report_only)

def _recheck_verdict(frame, extra, evaluate, *, time_left=None, deadline_reason='', first_key='first', distinct_extra=False, null_model=False,
    next_page=None, report_only=()):
    first_shot = _fpath(frame)
    extra_path = _fpath(extra)

    def expired():
        return time_left is not None and time_left() <= 0
    def _rc_d(s2, **kw):
        return {first_key: first, 'first_screenshot': first_shot, 'second_screenshot': s2, **kw}
    if expired():
        return _unverified(deadline_reason, screenshot=first_shot, **_X3252() if null_model else {})
    if next_page:
        with _Pool(max_workers=2) as pool:
            first, second = pool.map(evaluate, (frame, {'path': next_page}))
        if _may_use_next_page(first, report_only):
            return {**second, 'recheck': _rc_d(next_page, reason='MCM_NEXT_PAGE')}
    else:
        first = evaluate(frame)
    if not extra_path or (distinct_extra and extra_path == first_shot):
        return first
    if not ((low := (_get(first, 'parts', 'screen', 'answer', 'choice') == 'text_overlap' or (_X1740(first) and _X3251(first)) or _X3253(first))) or is_marginal(first)):
        return first
    if expired():
        return {**first, 'recheck_skipped': deadline_reason}
    second = evaluate(extra)
    return {**second, 'recheck': _rc_d(extra_path, threshold=modops_vision.THRESHOLD)} if low else prefer_stronger(first, second, first_shot, extra_path)

def camera_group_verdict(group, *, judge=modops_vision.judge, profile_dir=None, gating=False, time_left=None):
    return _recheck_verdict(_X3254((grp := (group or {}))), _X3255(grp), lambda f: camera_verdict(f, judge=judge,
        profile_dir=profile_dir, gating=gating), time_left=time_left, deadline_reason='JUDGE_NATIVE_SESSION_DEADLINE')

def camera_gate(camera_qa):
    return ([CAMERA_GATING_GROUP] if _X1708(gd((rows := {k: v or {} for k, v in _dict(camera_qa).items()}), CAMERA_GATING_GROUP)) else [],
            [{'group': k, **_pick(v, 'status', 'reason')} for k, v in rows.items() if k != CAMERA_GATING_GROUP and _X1708(v)])

def steering(verdict):
    return _X4332(verdict, *_X4884(verdict)) if is_dict(verdict) and _X265(verdict) and _X3256(verdict) else verdict

def model_navigation_choice(verdict, choices):
    choice, conf = _X3258(_dict(_get(verdict, 'answer')))
    return choice if choice in choices and _is_num(conf) and (conf >= modops_vision.THRESHOLD) else None

def merge_ui_results(first, second):

    def joined(key):
        return list(gseq(first, key)) + list(gseq(second, key))
    retried = smap(gnm, _X3259(second))
    merged = dict(first, checks=[r for r in _X3259(first) if _X3261(r, retried)] + list(_X3259(second)),
        navigation=joined('navigation'), phase='all', elapsed_s=r3(_X3262(first) + _X3262(second)), phases=[_X3263(first),
        _X3263(second)])
    s2 = _X17(second)
    if (s1 := _X17(first)) in (ok := ('PASS', (native_only := 'PASS_WITH_NATIVE_EXCEPTIONS'))) and s2 in ok:
        merged.update(st_r(native_only, _X120(first)) if native_only in (s1, s2) else _X4574())
    elif {s1, s2} <= {'DEFERRED', *ok}:
        _X3265(merged)
    else:
        _X2240(merged, 'UNVERIFIED', _X4333(second if s1 in ('DEFERRED', *ok) else first))
    if (ro := joined('report_only')):
        merged['report_only'] = ro
    return merged

def wait_hud_quiet(capture, guard, *, clock=mono, sleep=time.sleep, max_s=None, poll_s=None):
    max_s = nn(max_s, HUD_QUIET_MAX_S)
    poll_s = nn(poll_s, HUD_QUIET_POLL_S)
    begin = clock()
    quiet = polls = 0
    def rep(status, **kw): return {"status": status, "polls": polls, "waited_s": r2(clock() - begin), **kw}
    while True:
        try:
            guard()
            frame = capture("hud-wait")
        except Exception as exc: return rep("UNVERIFIED", reason="HUD_WAIT_" + ename(exc))
        polls += 1
        if nlist((cells := _get(frame, "image", "qa_menu_regions", "notification"))) or not cells: return rep("UNVERIFIED",
                reason="HUD_REGION_UNAVAILABLE")
        quiet = quiet + 1 if (last := sum(_is_num(v) and v >= HUD_TEXT_CELL_LUMA for v in cells)) <= HUD_TEXT_MAX_CELLS else 0
        if quiet >= 2 or clock() - begin >= max_s: return rep("QUIET" if quiet >= 2 else "TIMEOUT", text_cells=last)
        sleep(poll_s)

def _mcm_right_panel_blank(frame):
    return (grid := _grid(frame)) is not None and all((_is_num(v) and v < 3.0 for r in _X3267() for v in grid[r * 16 + 5:r * 16 + 13]))

def apply_ui_verdict(row, verdict):
    _X3268(row, verdict, verdict['status'])
    if (english := log_english_text(gnm(row), verdict)):
        row['english_text'] = english
    if _X3269((recheck := _X4334(verdict))) and _X4336(recheck):
        row['screenshot'] = recheck['second_screenshot']

def finalize_ui_result(result, *, mcm_gating=True):
    checks = _X3271(result)
    required = _required(_X3272(result), mcm_gating)
    required |= {r['name'] for r in checks if _X3273(r) and _X265(r)}
    checked = {r['name'] for r in checks if _X1138(r) and _X119(r, required)}
    if (exceptions := [r['name'] for r in checks if _X3274(r) and _X1740(r) and _X3275(r)]) and 'book' in required:
        checked.add('book')
        for r in checks:
            if _X3274(r):
                _X3276(r, 'NATIVE_UNAVAILABLE', r['reason'])
    close_checks = lflt(_X4338, checks)
    report_only = []
    for r in checks:
        v = _X3278(r)
        if not mcm_gating and _X3279(r) or (_X3273(r) and _X1740(r)):
            _X3280(report_only, r['name'], _X17(r), _X120(r) or _X120(v))
        report_only += [{'name': f"{r['name']}.{_X3281(x)}", **_pick(x, 'status', 'reason')} for x in _X3282(v)]
    if report_only:
        result['report_only'] = report_only
    if required.issubset(checked) and (close_checks or not required) and allm(_X1860, close_checks):
        _X3283(result)
        (_X3284(result, 'PASS_WITH_NATIVE_EXCEPTIONS', 'DOCUMENTED_NATIVE_LIMITATIONS', exceptions) if exceptions else
            _X3285(result))
    else:
        _X3286(result, 'UNVERIFIED', 'UI_SCREEN_OR_NATIVE_UNVERIFIED', sorted(required - checked))
    return result

_VP_RX = m_tup(_rc, _X3287())
_VP_T = m_tup(tuple, _X3288())

def lint_ui_viewport_bounds(mods_dir, ordered_mods=None, width=None, height=None, *, overwrite_dir=None):
    if ordered_mods is None and nis(mods_dir, (str, Path)):
        pd = _X52(mods_dir)
        mo2 = _X134(mods_dir) or (pd and _X936(pd).parent)
        disp = _dict(_get(read_json_or(_X3289(pd), {}) if pd else {}, 'display'))
        return lint_ui_viewport_bounds(mo2 and _X213(mo2),
            _X2139().ordered_mods(pd) if pd and isf(_X326(pd)) else (),
            width or _X3290(disp) or 1920, height or _X3291(disp) or 1080,
            overwrite_dir=overwrite_dir or (mo2 and _X2790(mo2)))
    if ordered_mods is None and mods_dir and isinstance(mods_dir, (str, Path)) and isd(mods_dir):
        ordered_mods = [p.name for p in _X4339(mods_dir) if isd(p)]
    ow = overwrite_dir or (_X936(mods_dir) / 'overwrite' if mods_dir and _X2178(pn_of(mods_dir)) else None)
    w, h, viol = float(width or 1920), float(height or 1080), []
    roots = [*((m, Path(mods_dir, m)) for m in (ordered_mods or ()) if mods_dir), *(('(overwrite)', Path(ow)) for _ in (1,) if ow and isd(ow))]
    wins = {rel: (mod, p) for mod, rt in roots for sub in _VP_T[0] if isd((d := rt / sub))
        for p in _X3097(d) if isf(p) and cf_end(p.name, _VP_T[1])
        and ((rel := slcf(relp(p, rt))).startswith(_VP_T[2]) or 'truehud' in rel or 'wheeler' in rel)}
    for rel, (mod, fp) in sitems(wins):
        txt = _try_or(lambda p=fp: _X3292(p), '', OSError)
        txt = _VP_RX[1].sub(' ', txt) if _X3293(rel) else _VP_RX[2].sub('', txt) if rel.endswith(_VP_T[5]) else txt
        for mt in _VP_RX[0].finditer(txt):
            ax = 'x' if (u := (mt[4] or '').lower()) == 'vw' or _X3294(mt[1] or mt[2] or '') or any_in(_VP_T[4], _X106(mt)) else 'y'
            if not 0.0 <= (val := _X3296(mt)) <= (lim := 100.0 if u in _VP_T[3] else w if ax == 'x' else h):
                _X3297(viol, 'UI_VIEWPORT_OOB', mod, rel, ax, val, lim)
    return mk('ok width height violations', not viol, int(w), int(h), viol)

def run_ui_checks(sender, native, capture, *, judge=modops_vision.judge, profile_dir=None, health_check=None,
                  phase="all", clock=mono, sleep=time.sleep, language_gating=True, mcm_gating=True,
                  deadline_s=None, deferred_checks=None, again=(), hud_toggle_frames=None, ctx=None):
    _must(phase in _QT7, "phase must be all, menus or mcm", ValueError)
    call_start = clock()
    hud_wait = wait_hud_quiet(capture, sender.guard, clock=clock, sleep=sleep) if phase in _QT2 else None
    start = clock()
    row_ro = () if language_gating else ("language",)
    _b0 = (checks := []).append
    _b1 = (navigation := []).append
    pending = []
    result = _unverified("NOT_STARTED", checks=checks, navigation=navigation, budget_s=
            (budget := UI_BUDGET_S if deadline_s is None else _X968(min(UI_BUDGET_S, deadline_s - (start - call_start)))), elapsed_s=0.0, phase=phase)
    if hud_wait is not None: result["hud_wait"] = hud_wait
    def budget_left(): return budget - (clock() - start)
    def state(blocked=None, timeout=None):
        sender.guard()
        _must(is_dict(val := native.request("state", guard=sender.guard, **({} if timeout is None else {"timeout": timeout}))) and _X1895(val) and _X3299(val), "NATIVE_MENU_STATE_UNVERIFIED", RuntimeError)
        _must(blocked is None or _X3300(val) is blocked, "NATIVE_MENU_BLOCKING_UNEXPECTED", RuntimeError)
        return val
    def is_open(flag='menu_blocked'): return gis(state(), flag)
    def nreq(cmd): return native.request(cmd, guard=sender.guard)
    def guard(enforce_budget=True):
        _must(not enforce_budget or budget_left() > 0, "UI_TIME_BUDGET", TimeoutError)
        sender.guard()
        _must(health_check is None or not health_check(), "GAME_HEALTH_FAILED", RuntimeError)
    def tap(key, wait_s=0.0, n=1, enforce_budget=True):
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
            sleep_first or sleep(delay)
        return not sleep_first and is_open(flag)
    pool, nav_pool = (_Pool(max_workers=4, thread_name_prefix=n) for n in _QT6)
    close_flags = ("menu_blocked", "book_menu_open", *MENU_FLAG.values())
    def timeout_v(rem, ss=None):
        return _unverified('JUDGE_UI_BUDGET_EXCEEDED' if rem <= JUDGE_RESULT_TIMEOUT_S else 'JUDGE_TimeoutError', backend=None, model=None,
                **({'screenshot': ss} if ss is not None else {}))
    def settle_all():
        for row, fut in pending:
            rem = budget_left()
            try: v = fut.result(timeout=_X968(min(JUDGE_RESULT_TIMEOUT_S, rem)))
            except _TOut:
                fut.cancel()
                v = timeout_v(rem, _X3254(row))
            except Exception as exc: v = _X3301("JUDGE_" + ename(exc), screenshot=_X3254(row))
            apply_ui_verdict(row, v)
        pending.clear()
    def check_menu(name, frame=None, next_page=None, extra=None):
        frame = shot(name) if frame is None else frame
        if extra is None: extra = _try_or(lambda: shot(name + "-recheck"), None, Exception)
        _b0(row := mk('name status verdict screenshot', name, "UNVERIFIED", None, _fpath(frame)))
        if _fpath(extra): row["extra_screenshot"] = extra["path"]
        if next_page and (path := _fpath(next_page(frame))): row["next_page_screenshot"] = path
        if deferred_checks is not None: return ap(deferred_checks, row, frame, extra, name, row_ro)
        ap(pending, row, pool.submit(_recheck_verdict, frame, extra, lambda f: ui_verdict(f, name, judge=judge, profile_dir=profile_dir,
            report_only=row_ro), time_left=budget_left, deadline_reason="JUDGE_UI_BUDGET_EXCEEDED", first_key="first_verdict",
            distinct_extra=True, null_model=True, next_page=_X3302(row), report_only=row_ro))
    def missing(name, reason): return _b0(_X3303(reason, name=name))
    def closed(cur): return _X3304(cur) and nany((gis(cur, f) for f in close_flags))
    def close_menu(name, key="Escape", record=True):
        for attempt in _X3305():
            tap(key, 0.12, 1, False)
            for i in range(CLOSE_POLLS + 1):
                if i: sleep(0.15)
                if closed(cur := state(None, CLOSE_READ_TIMEOUT_S)):
                    if record:
                        _b0(mk('name status proof attempt native_flags', name + "_closed", "PASS", "NATIVE_MENU_CLOSED",
                               attempt, _pick(cur, *close_flags)))
                    return True
        _b0(_X4576(name=name + "_closed"))
        return False
    def must_close(name, key='Escape', record=True): return _must(close_menu(name, key, record), "UI_CLOSE_UNVERIFIED:" + name, RuntimeError)
    def check_close(name, key='Escape'): return (check_menu(name), must_close(name, key))
    def fav_tap(w): return (tap("Down", w), tap("F", w))
    def open_direct(name):
        state(False)
        for polls in _QT107:
            tap(DIRECT[name])
            if poll_flag(MENU_FLAG[name], polls) or is_open(): break
        sleep(0.45 if name == "map" else 0.15)
        if name == "map": state(None, MAP_SHADER_TIMEOUT_S)
    def settle_wait(max_s, label, flag=None):
        if max_s <= 0.8 or (prev := _grid(_try_or(lambda: shot(label), None, Exception))) is None:
            return sleep(max_s)
        end, stable = clock() + max_s, 0
        for _ in range(_X975(int(max_s / 0.25) + 1)):
            sleep(_X3306(_X968(end - clock())))
            if flag is not None and not is_open(flag):
                stable = 0
            elif (cur := _grid(_try_or(lambda: shot(label), None, Exception))) is None:
                return sleep(_X968(end - clock())) if clock() < end else None
            else:
                stable = stable + 1 if _X3307((abs(a - b) for a, b in zip(prev, cur))) <= 0.5 else 0
                prev = cur
                if stable >= 2: break
            if clock() >= end: break
    def direct(name):
        open_direct(name)
        if name == "inventory":
            frame = shot(name)
            must_close(name, "Escape", False)
            settle_wait(6.0, "inventory-settle")
            open_direct(name)
            check_menu(name, frame, None, _try_or(lambda: shot(name + "-recheck"), None, Exception))
        else: check_menu(name)
        if name == "magic" and is_open("magic_menu_open"): fav_tap(0.10)
        must_close(name)
        if name == "map": sleep(0.4)
    def open_tween(): return any(is_open() or (tap("Tab"), poll_flag("menu_blocked", 22))[1] for _ in _X1416())
    def open_optional(name, start, close_key="Escape", settle=0.8):
        try:
            state(False)
            _must(any((start(), sleep(0.3))[0] for _ in _X2118()) and poll_flag(MENU_FLAG[name], 26), "NATIVE_MENU_NOT_OPEN", RuntimeError)
            settle_wait(settle, name + "-settle", MENU_FLAG[name])
            check_close(name, close_key)
        except (RuntimeError, TimeoutError) as exc:
            if "GAME_HEALTH_FAILED" in str(exc): raise
            if nany((_X3308(c, name) for c in checks)): missing(name, str(exc)[:90])
            poll_flag(MENU_FLAG[name], 14)
            _must(closed(state()) or any(close_menu(name, key) for key in _QT4), "UI_CLOSE_UNVERIFIED:" + name, RuntimeError)
            checks[:] = [c for c in checks if _X3309(c, name + "_closed") or _X1860(c)]
    def open_crafting():
        if phase == "mcm": nreq("spot")
        open_optional("crafting", lambda: _X1895(nreq("craft")), "Escape", 5.5)
        for _ in _X3310():
            if _X3311(state()): break
            sleep(0.3)
        nreq("spot")
    def settled_mcm_page(step, label="mcm_page", blank=None):
        previous = frame = None
        settled = False
        if (signal := poll_flag("journal_menu_open", 18)): sleep(MCM_PAGE_FIRST_SETTLE_S)
        for _ in range(4 if signal else 0):
            sleep(0.12)
            path = _fpath((frame := shot(label)))
            if (settled := (digest := _try_or(lambda: _X2474(path) if path else None)) is not None
                    and digest == previous) or digest is None: break
            previous = digest
        _b1({"step": step, "native_signal": signal, "settled": settled, **({"blank": blank} if blank is not None else {})})
        return frame
    def next_mcm_page(frame):
        if not is_open("journal_menu_open"): return
        blank = _mcm_right_panel_blank(frame)
        tap("Down", 0.2)
        if not blank and not (bool((a := _grid(frame)) and (b := _grid(shot("mcm-page-probe"))))
                              and any(abs(a[r * 16 + c] - b[r * 16 + c]) > 1.0 for r in _X3238() for c in _QT106)):
            return
        tap("Enter", 0.35)
        return settled_mcm_page("mcm-page-retry", "mcm_page_retry", blank)
    try:
        if phase in _QT2:
            for m in _MENU_SEQ:
                if m == "skills":
                    state(False)
                    if not open_tween():
                        missing("tween", "TWEEN_MENU_NOT_OPEN_NATIVE")
                        missing("skills", "SKILLS_NAVIGATION_UNVERIFIED")
                        if is_open(): must_close("skills-nav")
                        continue
                    for attempt in range(SKILLS_ENTER_ATTEMPTS):
                        if attempt:
                            if _X3312((st := state())): break
                            if any(gis(st, f) for f in close_flags[1:]): must_close("skills-nav")
                            if not open_tween():
                                missing("skills", "NATIVE_SKILLS_MENU_NOT_OPEN")
                                must_close("skills-nav")
                                break
                        tap("Up", 0.18)
                        attempt or check_menu("tween", shot("skills-nav"))
                        if poll_flag("stats_menu_open", 6 if attempt else 1, 0.15, False): break
                        _b1({"step": "skills", "attempt": attempt, "enter_sent": True})
                        tap("Enter", 0.25)
                        if poll_flag("stats_menu_open", SKILLS_OPEN_POLLS, 0.15, False): break
                    else:
                        missing("skills", "NATIVE_SKILLS_MENU_NOT_OPEN")
                        must_close("skills-nav")
                        continue
                    if is_open("stats_menu_open"):
                        sleep(0.85)
                        check_close("skills")
                elif m == "favorites":
                    state(False)
                    tap("Q")
                    if not poll_flag("menu_blocked", 14):
                        tap("I")
                        if poll_flag("inventory_menu_open", 16): fav_tap(0.12)
                        if is_open(): must_close("favorites-prep")
                        tap("Q")
                        poll_flag("menu_blocked", 16)
                    if not is_open(): missing("favorites", "FAVORITES_MENU_NOT_OPEN")
                    else:
                        tap("1", 0.15)
                        if not is_open():
                            tap("Q")
                            if not poll_flag("menu_blocked", 12):
                                missing("favorites", "FAVORITES_MENU_NOT_OPEN")
                                continue
                        check_close("favorites")
                elif m == "book":
                    state(False)
                    if not (_X1895((prep := nreq("book"))) and _X3313(prep)):
                        missing("book", "NATIVE_BOOK_PREPARATION_UNVERIFIED")
                        continue
                    ok_bk = False
                    for polls in _QT5:
                        if _X3314(nreq("open_book")):
                            if is_open("book_menu_open"): ok_bk = True
                            else: missing("book", "NATIVE_BOOK_OPEN_REFUSED")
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
                elif m == "dialogue": open_optional("dialogue", lambda: _X1895(nreq("talk")), "Tab")
                else: direct(m)
        for name in again: (open_crafting if name == "crafting" else direct)(name)
        if phase in _QT1:
            state(False)
            tap("Escape", 0.20)
            tap("Down", 0.06, 5)
            sleep(0.12)
            saw_below = False
            found_list, failure = _QT109
            def bounded_judge(path, *args):
                if (rem := budget_left()) <= 0: return timeout_v(0)
                _cf_wait([(fut := nav_pool.submit(judge, path, *args, profile_dir=profile_dir))],
                         timeout=min(JUDGE_RESULT_TIMEOUT_S, rem))
                return fut.result() if fut.done() else (fut.cancel(), timeout_v(rem))[1]
            for index in _X2493():
                path = _fpath(frame := shot(f"mcm-nav-{index}"))
                verdict = steering(bounded_judge(path, _NAV_PROMPT, NAV_CHOICES, "mcm_selected")) if path else _X4577()
                _b1(mk('step choice verdict screenshot', index, (selected := model_navigation_choice(verdict, NAV_CHOICES)), verdict, path))
                if selected is None or selected in _NAV_STOP:
                    found_list, failure = _QT108
                    break
                if selected in _QT5229:
                    if selected == "mcm_selected":
                        _must(is_open("journal_menu_open"), "NATIVE_MCM_CONTEXT_UNVERIFIED", RuntimeError)
                        tap("Enter", 0.35)
                        frame = shot('mcm_list')
                    found_list = frame
                    failure = None
                    break
                if selected == "need_system": tap("Right", 0.08, 1 if index else 2)
                elif selected == "mcm_below" and not saw_below:
                    saw_below = True
                    tap("Down", 0.08, 5)
                else: tap("Up" if selected == "mcm_above" else "Down")
                sleep(0.14)
            if found_list is None:
                for name in _QT3: missing(name, failure or "MCM_LIST_NOT_REACHED")
                must_close("mcm-navigation")
            else:
                check_menu("mcm_list", found_list)
                last = _dict(_get(read_json_or(_X3315(profile_dir), {}, encoding="utf-8") if profile_dir else None, "ui_qa"))
                row = row0 if (row0 := _X4101((n["row"] for n in _X3541(last) if _X4477(n) and _X4478(n)))) and any(
                    _X3316(c) and _X3232(c) for c in _X3259(last)) else row0 % MCM_ROW_LIMIT + 1
                _b1({"step": "mcm-row", "row": row})
                tap("Down", 0.10, row)
                tap("Enter")
                (missing("mcm_page", "MCM_PAGE_NOT_REACHED") if (opened_page := settled_mcm_page("mcm-page-settle")) is None else
                    check_menu("mcm_page", opened_page, next_mcm_page))
                must_close("mcm")
        settle_all()
        if deferred_checks is None and any(
            _X3317(r) and _get(r, "verdict", "parts", "screen", "answer", "choice") == "text_overlap"
            for r in checks
        ):
            settle_wait(6.0, "inventory-retry-settle")
            checks[:] = lflt(_X3318, checks)
            direct("inventory")
            settle_all()
        if is_seq(hud_toggle_frames) and _X99(hud_toggle_frames):
            result['hud_widget_clip'] = (clip := tm_diff_widget_clip(hud_toggle_frames[0], hud_toggle_frames[1]))
            if _X3319(clip):
                _b0(_X3320('name status reason verdict screenshot', 'FAIL', clip['reason'], clip, _fpath(hud_toggle_frames[0])))
        if (vc := ctx or (SimpleNamespace(profile_dir=Path(profile_dir), mo2=_X936(profile_dir).parent)
                if profile_dir and isf(_X326(profile_dir)) and isd(_X936(profile_dir).parent / 'mods') else None)) and (
                vl := _try_or(lambda: lint_ui_viewport_bounds(vc), None, Exception)):
            result['viewport_lint'] = vl
        _X3265(result) if deferred_checks and all(_X1860(r) for r in checks if _X4338(r)) else finalize_ui_result(result, mcm_gating=mcm_gating)
    except Exception as exc:
        _X2240(result, 'UNVERIFIED', f'{ename(exc)}:{str(exc)[:100]}')
        if "CLOSE_UNVERIFIED" not in result["reason"] and "GAME_HEALTH_FAILED" not in result["reason"]:
            if not _try_or(lambda: closed(state(None, CLOSE_READ_TIMEOUT_S)) or close_menu("cleanup"), nis(exc, TimeoutError),
                    Exception): result["reason"] += "|UI_CLOSE_UNVERIFIED"
    finally:
        _try_or(settle_all, None, Exception)
        for ex in (pool, nav_pool): ex.shutdown(wait=False, cancel_futures=True)
        result['elapsed_s'] = r3(clock() - start)
    return result
