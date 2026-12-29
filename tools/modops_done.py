from modops_stability import _try
from datetime import datetime, timezone
from modops_shared import use_shared, file_mtime as _mtime
use_shared(globals(), 'done_c')
PGPATCHER_RECEIPT = Path("PGPatcher Output", ".modops-generate.json")
REPO_ROOT = pres(__file__).parent.parent
_MSG = read_json(REPO_ROOT / 'config/ready-messages.json')
WORDS_ZH, LOG_ZH, SCAN_ZH, _DONE_CFG = (_MSG[k] for k in _QT5)
ALLOWLIST_FILES, OPTIONAL_ALLOWLIST_FILES, BODY_STATUSES, EASYNPC_OK, SKSE_OK, CRITICAL_ROWS = (
    vt(_DONE_CFG, k) for k in ("allowlists", "optional_allowlists", "body_statuses", "easynpc_ok", "skse_ok", "critical_rows"))
EASYNPC_WARN = _DONE_CFG["easynpc_warn"]
LABEL_ZH, STATE_ZH = gv(_DONE_CFG, 'label_zh state_zh')
def _zh(status, why=""):
    return WORDS_ZH.get(str(status), "狀態") + j0(("：" + zh for end, zh in LOG_ZH.items() if str(why).endswith(end))) + ('（%s）' % (why or status)) * (status
            != "PASS")
class _Unreadable:
    def __init__(self, error): self.error = "無法讀取：" + error
def _unr(d): return isinstance(d, _Unreadable)
def _read(path):
    if nisf(path): return
    try: return read_json(path)
    except _E_OV as exc: return _Unreadable(_err(exc))
def _object(path): return as_dict(_read(path))
def _row(rid, criterion, status, evidence, reason="", warn=""):
    d = mk('id criterion status evidence reason', rid, criterion, status, evidence, reason)
    if warn: d["warning"] = warn
    return d
def _r(rid, crit, ev): return lambda st, msg="", w="": _row(rid, crit, st, ev, msg, w)
def _gate(rid, crit, ev, checks, ok_reason):
    for cond, st, msg in checks:
        if cond: return _row(rid, crit, st, ev, msg)
    return _row(rid, crit, DONE, ev, ok_reason)
def _profile(ctx): return pf(ctx)
def _epoch(value):
    if value is None or is_bool(value): return
    if is_num(value): return float(value) if math.isfinite(value) else None
    if nis(value, datetime):
        try: value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError: return
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp()
class _Run:
    def __init__(self, ctx, go_report, go_started, pipeline_started=None, from_go=False):
        upd_k(self.__dict__, 'ctx go_report started pipeline_started from_go', ctx, go_report if is_dict(go_report) else None,
              s := _epoch(nn(go_started, ga(ctx, '_go_started'))),
              s if (p := _epoch(pipeline_started)) is None else p, from_go)
def _fresh_read(run, rid, criterion, name, evidence=None, anchor="go"):
    path = _profile(run.ctx) / name
    r = _r(rid, criterion, evidence or name)
    if (d := _read(path)) is None: return None, r(MISSING, f'缺少 {name}')
    if _unr(d): return None, r(NOT_DONE, f'{name} {d.error}')
    start = run.pipeline_started if anchor == "pipeline" else run.started
    if start is not None and ((stamp := _mtime(path)) is None or stamp < start - SLACK):
        return None, r(NOT_DONE, '{}：{} 比這次執行更早'.format(STALE, name))
    return (None, r(NOT_DONE, f'{name} 格式錯誤')) if ndict(d) else (d, None)
def _try_call(fn, default=None):
    return _try(lambda: fn(), default, Exception)
def _current_lod_fingerprint(ctx): return _try_call(lambda: __import__("modops_autogen").lod_fingerprint(ctx))
def _current_body_fingerprints(ctx): return _try_call(lambda: (m := __import__("modops")).body_receipt_fingerprints(ctx, m.load_json(ctx.catalogue)))
def _current_grass_fingerprint(ctx): return _try_call(lambda: __import__("modops_ngio").fingerprint(ctx))
def _grass_cache_status(ctx): return _try_call(lambda: __import__("modops_stability").grass_precache(ctx, execute=False).get("status"))
def _cs_dry_run(ctx):
    try: return __import__("modops_stability").tune(ctx, dry_run=True)
    except Exception as exc: return _err(exc)
def _catalogue(ctx): return as_dict(_try_call(lambda: (m := __import__("modops")).load_json(ctx.catalogue)))
VERIFY_CRIT = "verify PASS on the finished install"
def _check_verify(run):
    ev = "go report (in memory) or modops-verify.json"
    r = _r("verify", VERIFY_CRIT, ev)
    if ndict((data := nn(run.go_report, ga(run.ctx, "_go_report")))):
        data, bad = _fresh_read(run, "verify", VERIFY_CRIT, "modops-verify.json", ev)
        if bad: return r(MISSING, "沒有這次執行的報告，也缺少 modops-verify.json") if veq(bad, "status", MISSING) else bad
    return res if vne((res := _gate('verify', VERIFY_CRIT, ev,
            ((gne(data, 'mode', 'VERIFY'), NOT_DONE, ('執行模式是 %s，需要 VERIFY' % data.get('mode'))),
            (gne(data, 'result', 'VERIFY_PASS'), NOT_DONE, _zh(data.get('result'))),
            (gb(data, 'post_verify_failure'), NOT_DONE, f"驗證後的檢查失敗：{data.get('post_verify_failure')}"),
            (gs_o(data, 'new_game_e3') == 'FAIL', NOT_DONE, '新遊戲測試失敗（new_game_e3 FAIL）')), '')), 'status', DONE) else r(DONE,
            '驗證通過' + (('（沿用 %s 的測試，內容沒有變動）' % vs(data, 'reused_from')[:10]) if data.get('reused_from') else ''))
def grass_off(ctx):
    return not gt1(gmap(_catalogue(ctx), "scale"), "grass_precache") or not __import__("modops_stability")._find_config(ctx, "SKSE/Plugins/NGIO-NG.dll")
def _check_status_field(run, rid, crit, filename, field="status", anchor="pipeline", key=None):
    data, bad = _fresh_read(run, rid, crit, filename, anchor=anchor)
    if bad: return bad
    r = _r(rid, crit, filename)
    val = src.get(field) if is_dict(src := data if key is None else data.get(key)) else None
    return r(MISSING, '{} 沒有 {}：這次沒有做到這一項'.format(filename, key or field)) if val is None else r(DONE if val == "PASS" else NOT_DONE, _zh(val))
def _check_world_block(run, rid, criterion, key):
    row = _check_status_field(run, rid, criterion, "modops-world.json", anchor="go", key=key)
    if key is None and _object(_profile(run.ctx) / "modops-world.json").get("vision_mode"): row["warning"] = "畫面沒有經過判讀"
    return row
def _e4_read(run, rid, crit):
    ev = "modops-world.json log_gates.e4"
    r = _r(rid, crit, ev)
    world, bad = _fresh_read(run, rid, crit, "modops-world.json", ev)
    if bad: return None, bad, r
    return (None, r(MISSING, '這次沒有檢查遊戲日誌（log_gates.e4）'),
            r) if ndict((e4 := (g2(world, 'log_gates', 'e4') if gt_d(world, 'log_gates') else None))) else (e4, None, r)
def _check_log_gate(run, rid, criterion, gate_name, extra=False):
    e4, bad, r = _e4_read(run, rid, criterion)
    if bad: return bad
    if ndict(row := e4.get(gate_name)) or gno(row, "status"): return r(MISSING, ('沒有 %s 的檢查結果' % gate_name))
    if vne(row, "status", "PASS"): return r(NOT_DONE, _zh(row["status"], gstr(row, "reason")))
    bad_m = warn = ""
    if extra and not (gno(row, "blocking_stack_blocks") or "signatures" not in row):
        if row["blocking_stack_blocks"]: bad_m = f"{row['blocking_stack_blocks']} 個指令碼卡住或 QA 指令碼出錯"
        else:
            seen = _papyrus_seen(row)
            known = _object(_profile(run.ctx) / PAPYRUS_ACCEPTED)
            new = sorted(seen - set(known["signatures"])) if "signatures" in known else []
            count, loudest = gor(row, "loudest", _QT103)
            if count > PAPYRUS_LOOP: bad_m = '同一種指令碼錯誤重複了 {} 次：{}'.format(count, loudest)
            else:
                text = ('{} 個指令碼檔不存在，另有 {} 種模組指令碼錯誤，例如：'.format(lg(row, 'unbound_scripts'), vl(row, 'signatures'))
                        + "；".join(sorted(seen)[:2])) if seen else ""
                fresh = ('比上次通過的執行多了 %s 種指令碼錯誤：' % len(new)) + "；".join(new[:3]) if new else ""
                if lgt(new, PAPYRUS_NEW): bad_m, warn = fresh, text
                else: warn = "；".join(filter(None, (fresh, text)))
    return r(NOT_DONE if bad_m else DONE, bad_m or "通過", warn)
def _papyrus_seen(row): return {*gt(row, "signatures"), *(f"missing script {n}" for n in gseq(row, "unbound_scripts"))}
def _check_subblocks(run, rid, crit, filename, ev, keys, ok_msg, *, parent=None, require_top_pass=False, crash_check=False):
    data, bad = _fresh_read(run, rid, crit, filename, ev)
    if bad: return bad
    r = _r(rid, crit, ev)
    if require_top_pass and gne(data, "status", "PASS"): return r(NOT_DONE, _zh(data.get("status")))
    if ndict(src := data if parent is None else data.get(parent)): return r(MISSING, ('這次沒有進到遊戲世界，沒有做這一項（%s）' % parent))
    for k in keys:
        if ndict(blk := src.get(k)) or gno(blk, "status"): return r(MISSING, ('沒有 %s 的結果' % k))
        if gne(blk, "status", "PASS") or (crash_check and blk.get("crash_log")): return r(NOT_DONE, f"{k}：{_zh(blk.get('status'))}")
    return r(DONE, ok_msg)
def _check_generators(run):
    crit = "EasyNPC not FAILED and every generator output won by its own generator"
    def r(st, m, e=AUTOGEN_REPORT, w=''): return _row('generators', crit, st, e, m, w)
    own, bad = _fresh_read(run, "generators", crit, OWNERSHIP_REPORT, anchor="pipeline")
    if bad: return bad
    if nlist(problems := own.get("problems")): return r(MISSING, "沒有輸出歸屬的檢查結果", OWNERSHIP_REPORT)
    if problems: return r(NOT_DONE, "產生器的輸出被其他檔案改動：" + "；".join(map(str, problems[:3])), OWNERSHIP_REPORT)
    auto, bad = _fresh_read(run, "generators", crit, AUTOGEN_REPORT, anchor="pipeline")
    if bad: return bad
    if auto.get("error"): return r(NOT_DONE, "EasyNPC 執行失敗：" + vs(auto, "error"))
    enabled = g2(_catalogue(run.ctx), "easynpc_generation", "enabled")
    if (easynpc := auto.get("easynpc")) is None:
        return r(MISSING, "EasyNPC 已啟用但沒有執行紀錄") if enabled else r(DONE, "輸出歸屬正確；EasyNPC 未啟用", OWNERSHIP_REPORT)
    status = easynpc.get("status") if is_dict(easynpc) else easynpc
    detail = f"EasyNPC {status}" + (f": {why}" if (why := (easynpc.get("error") or easynpc.get("reason") or easynpc.get("note"))
                                                    if is_dict(easynpc) else None) else "")
    warn = EASYNPC_WARN.get(status)
    return r(NOT_DONE, detail) if status not in EASYNPC_OK and (not warn or (status == 'TOOL_MISSING' and enabled)) else r(DONE,
            f'輸出歸屬正確；EasyNPC {_zh(status)}' + ('，輸出停用中，不影響遊玩' if warn else ''), AUTOGEN_REPORT, f'{detail}; {warn}' if warn else '')
def _check_skse_dlls(run):
    crit = "every enabled SKSE DLL loaded or its header declares the installed runtime"
    ev = "modops-skse-scan.json"
    r = _r("skse_dlls", crit, ev)
    data, bad = _fresh_read(run, "skse_dlls", crit, ev, anchor="pipeline")
    if bad: return bad
    if nlist(dlls := data.get("dlls")): return r(MISSING, "沒有 DLL 清單")
    if data.get("unreadable_mods"):
        return r(NOT_DONE, "有模組無法讀取（UNVERIFIED_UNREADABLE）：" + jc(str(m.get("name") if is_dict(m) else m) for m in data["unreadable_mods"][:5]))
    open_rows = ["格式錯誤的資料列" if ndict(x) else '{}: {} {}'.format(x.get('mod'), x.get('dll'), x.get('status'))
                 for x in dlls if ndict(x) or ((x.get("effective") or gno(x, "winner")) and gnin(x, "status", SKSE_OK) and not _no_plugin(x))]
    return (r(NOT_DONE, "不相容或無法證明相容：" + "；".join(open_rows[:5]) + (('（另有 %s 個）' % (len(open_rows) - 5)) if lgt(open_rows, 5) else ""))
            if open_rows else r(DONE, f"{sum(gin(x, 'status', SKSE_OK) for x in dlls)} 個 SKSE 外掛都相容"
            + (('；%s 個 DLL 不是 SKSE 外掛，不算在內' % idle) if (idle := sum(map(_no_plugin, dlls))) else "")))
def _no_plugin(r): return geq(r, "status", "NON_PLUGIN") or geq(r, "status", "UNKNOWN") and bool(g2(r, "header", "skse_exports_absent"))
def _check_refcount(run):
    from modops_vfs_engine import FAIL_THRESHOLD
    crit = 'placed references (spec_count) below %s, every active plugin counted' % FAIL_THRESHOLD
    ev = "modops-refcount.json"
    data, bad = _fresh_read(run, "refcount", crit, ev, anchor="pipeline")
    if bad: return bad
    spec = data.get("spec_count")
    uncounted = lg(data, "missing") + lg(data, "unreadable")
    return _gate("refcount", crit, ev,
            ((gb(data, "error"), NOT_DONE, f"計算失敗：{data.get('error')}"), (nint(spec) or is_bool(spec), MISSING, "沒有 spec_count"),
                    (bool(uncounted), NOT_DONE, f"{uncounted} 個啟用的外掛沒有算到"),
                    ((is_int(spec) and nis(spec, bool) and spec >= FAIL_THRESHOLD) or geq(data, "status", "FAIL"),
                     NOT_DONE, '放置參照 {}，超過上限 {}'.format(spec, FAIL_THRESHOLD))), '放置參照 {}，上限 {}'.format(spec, FAIL_THRESHOLD))
def _check_masters(run):
    crit = "no plugin of the load order lost to a missing master"
    ev = "modops-masters.json"
    r = _r("masters", crit, ev)
    data, bad = _fresh_read(run, "masters", crit, ev, anchor="pipeline")
    if bad: return bad
    return r(MISSING, '沒有主檔檢查結果') if nlist((lost := data.get('missing_masters'))) else r(NOT_DONE,
            f'{len(lost)} 個外掛因此停用：' + '；'.join((f"{x.get('plugin')} 需要 {jc(glist(x,
            'missing'))}" if is_dict(x) else str(x) for x in lost[:5]))) if lost else r(DONE, '每個外掛的主檔都在')
_SF_LOOT = ("loot", "LOOT PASS (FALLBACK is NOT_DONE)", "modops-loot.json", "status")
_SF_PURPLE = ("purple", "purple gate PASS", "modops-textures.json", "purple_gate")
_SF_MCM = ("mcm", "MCM comparison equal (E6a)", "modops-mcm-verify.json", "status")
def _sf(r, s): return _check_status_field(r, *s)
_CRITICAL_CHECKS = (_check_generators, lambda r: _sf(r, _SF_LOOT), _check_skse_dlls, _check_refcount, _check_masters, lambda r: _sf(r, _SF_PURPLE))
def critical_rows(ctx, *, go_started=None, pipeline_started=None):
    run = _Run(ctx, None, go_started, pipeline_started, True)
    return [check(run) for check in _CRITICAL_CHECKS]
def critical_open(report): return [r for r in (report.get("rows") if is_dict(report) else None) or () if gin(r, "id", CRITICAL_ROWS) and gne(r, "status",
        DONE)]
def _check_english(run):
    crit = "English and Japanese final-winner scan 0, raw $ keys 0, translation files clean"
    r = _r("english_scan", crit, FINALSCAN)
    data, bad = _fresh_read(run, "english_scan", crit, FINALSCAN)
    if bad: return bad
    if gfl(data, "ok") and data.get("error"): return r(NOT_DONE, "最終掃描失敗：" + gs_s(data, "error"))
    if gne(data, "schema", FINALSCAN_SCHEMA) or ndict(counts := data.get("counts")): return r(MISSING, "掃描結果不完整")
    needed = _QT967 if geq(data, "lang", "en") else ("english_left", "japanese_left", "raw_keys", "translation_file_problems")
    if (absent := [k for k in needed if gno(counts, k)]) or gno(data, "ok"): return r(MISSING, "掃描結果缺少 " + "、".join(absent or ["ok"]))
    shown = "、".join(f"{SCAN_ZH[k]} {counts.get(k)}" for k in needed)
    return r(NOT_DONE, shown) if data.get('ok') is not True or any((gne(counts, k, 0) for k in needed)) else r(NOT_DONE,
            ('例外清單有 %s 個問題' % counts.get('allowlist_problems'))) if gnum(counts, 'allowlist_problems') else r(DONE, shown)
def _rules(name, ctx): return fn(ctx) if (fn := ga(__import__("modops_rules"), name)) else None
def _world_conflicts(ctx):
    world = gmap(gmap(_object(mp(ctx, CONFLICT_PATCH_DIR, CONFLICT_RECEIPT)), "summary"), "world")
    places = [r for r in gseq(world, "furniture") if r["left"]]
    ground = gseq(world, "landscape")
    borders = gseq(world, "navmesh")
    return __import__("modops_ready")._say(ctx, "world_conflicts", len(places), len(ground), len(borders),
            jc(names[:3]) + "…" * (lgt(names, 3))) if (names := uniq((" + ".join(r.get("mods") or [r["ground_of"], *r["objects_of"][:1]]) for r in (*places,
                    *ground, *borders)))) else ""
def _shown(ctx, go_report):
    if ((pf := (go_report.get('pagefile') if is_dict(go_report) else None)) is None and is_dict((v := _read(_profile(ctx) / 'modops-verify.json')))):
        pf = v.get("pagefile")
    if pf is None:
        try: pf = __import__("modops").pagefile_report()
        except Exception as exc: pf = _unverified(ename(exc))
    tiers = g2(_catalogue(ctx), "scale", "tier_status")
    menus = gseq(_object(_profile(ctx) / "modops-settings-audit.json"), "undecided_menus")
    return (
        mk('mods_enabled plugins_enabled undecided_menus world_conflicts size terrain_lod pagefile tier_status stopped_at crash_relaunches '
            'static_checks owner_off tool_decisions', (counts := _try_call(lambda: (sum(not cf_end(n, "_separator") for n in enabled_mods(_profile(ctx))),
                    len(active_plugins_list(_profile(ctx)))), _QT970))[0], counts[1], list(menus), _try_call(lambda: _world_conflicts(ctx), ""),
                _object(_profile(ctx) / "modops-size.json").get("size"), _try_call(lambda: _rules("terrain_lod_stale", ctx)), pf,
                    {"1500": "VERIFIED" if is_dict(tiers) and geq(tiers, "1500", "VERIFIED") else "UNVERIFIED", "gate": "REPORT_ONLY"}, og(go_report,
                        "stopped_at"), og(go_report, "crash_relaunches"), og(go_report, "static_checks"), [e["name"] for e in gt(_catalogue(ctx),
                        "entries") if e.get("owner_off")], (go_report.get("tools") if is_dict(go_report) else None) or {})
    )
def _ndone(rows): return sum(veq(r, "status", DONE) for r in rows)
def _summary_zh(rows, overall, shown):
    pf = shown["pagefile"] or {}
    lines = ['Dragon Break 完成報告：{}（{}/{} 項完成）'.format('全部完成' if overall == DONE else '尚未完成', _ndone(rows), len(rows))]
    _b0 = lines.append
    _k0 = shown.get
    def cut(xs, n, sep='、'): return sep.join(map(str, xs[:n])) + '…' * lgt(xs, n)
    if v := _k0("stopped_at"): _b0(('這次停在「%s」；已完成的部分都保留，下次會接著做。' % v))
    if mine := _k0("owner_off"): _b0('你在 MO2 關閉的 {} 個模組維持關閉：{}（在 MO2 重新勾選就會恢復）'.format(len(mine), cut(mine, 5)))
    if odd := _k0("static_checks"): _b0('警告（不阻擋）：靜態檢查有 {} 項要看：{}'.format(len(odd), cut(odd, 4, "；")))
    if off := [m for x in gseq(shown, "crash_relaunches") for m in x["switched_off"]]: _b0('警告（不阻擋）：測試時遊戲當機，已自動關閉「%s」後重測' % '、'.join(off))
    elif _k0("crash_relaunches"): _b0("警告（不阻擋）：測試時遊戲當機一次，看不出原因；沒有關閉任何模組，已重測")
    for r in rows:
        _b0('[{}] {}：{}'.format(STATE_ZH[r['status']], LABEL_ZH.get(r['id'], r['id']), r['reason'] or '無'))
        if r.get("warning"): _b0("  警告（不阻擋）：" + vs(r, "warning"))
    lines.extend(["關鍵項目（未完成時 go 在啟動遊戲前停止並以非零結束）：" + "、".join(LABEL_ZH[rid] for rid in CRITICAL_ROWS),
        "記憶體提交上限（僅顯示）：" + (f"{pf['commit_limit_gb']} GB" if gok(pf, "commit_limit_gb") else "無法讀取"),
        '實際啟用：{} 個模組、{} 個外掛（清單規模 {}）'.format(_k0('mods_enabled'), _k0('plugins_enabled'), _k0('size'))])
    if menus := _k0("undecided_menus"): _b0('警告（不阻擋）：{} 個模組的設定選單還沒決定要用預設值或調整：{}'.format(len(menus), cut(menus, 3)))
    if wc := _k0("world_conflicts"): _b0(wc)
    if tl := _k0("terrain_lod"): _b0("警告（不阻擋）：遠景地面的 LOD 比地面貼圖舊，遠近交界處的顏色可能不同" + (
        '（LOD 建於 {}，{} 張地面貼圖中有 {} 張更新）'.format(m[1], m[3], m[2]) if (m := _QR9024.search(tl)) else ""))
    if _k0("tool_decisions"): _b0("這次的工具（僅顯示）：" + "、".join(f"{t} {'略過' if veq(rs[-1], 'decision', 'CURRENT') else '已執行' if veq(rs[-1], 'decision',
            'RAN') else _zh(sub2(rs, -1, 'decision'))}" for t, rs in vit(shown, "tool_decisions") if rs))
    return jn(lines) + "\n"
def _summary_en(rows, overall, shown):  # shortcut: an open row names its receipt, not the reason; write reasons in both languages when an English owner needs them
    return jn([('Dragon Break report: {} ({} of {} done)'.format('complete' if overall == DONE else 'not complete', _ndone(rows), len(rows))),
               *('[{}] {}'.format(r['status'], r['criterion']) + (' (see %s)' % r['evidence']) * (vne(r, "status", DONE)) for r in rows),
               'Active: {} mods, {} plugins'.format(shown.get('mods_enabled'), shown.get('plugins_enabled')),
               *filter(None, [shown.get("world_conflicts")])]) + "\n"
def done_report(ctx, go_report=None, *, go_started=None, pipeline_started=None, from_go=False, write=True):
    run = _Run(ctx, nn(go_report, ga(ctx, "_go_report")), go_started, pipeline_started, from_go)
    p = _profile(ctx)
    en = ga(ctx, "lang") == "en"
    import contextlib, modops_rules
    with getattr(modops_rules, "shared_scan", contextlib.nullcontext)(ctx):
        rows = [_check_verify(run)]
        ar = rows.append
        ev = "modops-lod-run.json"
        crit = "LOD CURRENT with the current fingerprint and the post-LOD gates PASS"
        if (d := _read(p / ev)) is None or _unr(d):
            ar(_row('lod', crit, MISSING if d is None else NOT_DONE, ev, "缺少 modops-lod-run.json" if d is None else d.error))
        elif ndict(d) or gne(d, "status", "CURRENT"): ar(_row('lod', crit, NOT_DONE, ev, _zh(d.get("status") if is_dict(d) else d)))
        elif (now := _current_lod_fingerprint(ctx)) is None: ar(_row('lod', crit, MISSING, ev, "無法計算目前的 LOD 輸入"))
        elif gne(d, "fingerprint", now): ar(_row('lod', crit, NOT_DONE, ev, "遠景用到的世界資料改過，LOD 需要重建"))
        else:
            auto = _read(p / "modops-lod-auto.json")
            ev += "; modops-lod-auto.json"
            if ndict(auto): ar(_row('lod', crit, MISSING if auto is None else NOT_DONE, ev, "modops-lod-auto.json 缺少或無法讀取"))
            elif gne(auto, "status", "CURRENT") or gne(auto, "input_fingerprint", now):
                ar(_row('lod', crit, NOT_DONE, ev, 'LOD 產生流程沒有完成，或屬於另一組輸入（%s）' % auto.get('status')))
            elif _try(lambda: (p / __import__("modops_autogen").PENDING_LOD_FILE).exists(), False, Exception):
                ar(_row('lod', crit, NOT_DONE, ev, "新產生的 LOD 還沒通過遊戲驗證（pending）"))
            else:
                gates = _read(p / "modops-lod-gates.json")
                ev += "; modops-lod-gates.json"
                ar(_row('lod', crit, MISSING if gates is None else NOT_DONE, ev, "沒有 LOD 重建後的檢查紀錄") if ndict(gates)
                   else _row('lod', crit, NOT_DONE, ev, f"LOD 重建後的檢查：{_zh(gates.get('status'))}{'、'.join(map(str, glist(gates, 'problems')[:3]))}")
                   if gne(gates, 'fingerprint', now) or gne(gates, 'status', 'PASS') else _row('lod', crit, DONE, ev, 'LOD 是最新的，重建後的檢查通過'))
        gr = _r("grass", "grass cache ready and loaded now (live status; receipt fingerprint bound)",
                "modops-grass-auto.json fingerprint; grass_precache(execute=False) status")
        gs_d = _read(p / "modops-grass-auto.json")
        rcpt = ("產生紀錄與目前的輸入相符" if (gn := _current_grass_fingerprint(ctx)) is not None and geq(gs_d, "fingerprint", gn)
                else "產生紀錄屬於另一組輸入") if is_dict(gs_d) and geq(gs_d, "status", "DONE") else ""
        if (gst := _grass_cache_status(ctx)) is None: ar(gr(MISSING, "無法讀取草地快取狀態" + (f"；{rcpt}" if rcpt else "")))
        elif gst == "NEEDS_PRECACHE" and _try(lambda: grass_off(ctx), False, Exception): ar(gr(DONE, "這份清單不用草地快取"))
        else:
            ar(gr(DONE if gst in (rdy := _try(lambda: __import__('modops_autogen').GRASS_READY, _QT4, Exception)) else NOT_DONE,
                  ("可以使用" if gst in rdy else _zh(gst)) + (f"；{rcpt}" if rcpt else "")))
        rows.extend([_sf(run, _SF_LOOT), _check_generators(run), _check_skse_dlls(run), _check_refcount(run), _check_masters(run),
                *(_check_world_block(run, *wb) for wb in _DONE_CFG['world_blocks']),
                _check_subblocks(run, 'visits', 'Whiterun and dungeon visits with no crash log', 'modops-world.json', 'modops-world.json visits', _QT966,
                '白漫城與地城都通過，沒有當機紀錄', parent='visits', crash_check=True)])
        crit = "every enabled SKSE mod really runs: no DLL without version data on its own, no plugin that says it stays disabled"
        irow = _check_log_gate(run, "skse_inactive", crit, "skse_inactive")
        scan = _object(p / "modops-skse-scan.json").get("dlls")
        wlg = gmap(_object(p / "modops-world.json"), "log_gates")
        if veq(irow, "status", MISSING) or STALE in irow["reason"] or ng(wlg, "e4"): ar(irow)
        elif nlist(scan): ar(_row("skse_inactive", crit, MISSING, "modops-skse-scan.json", "沒有 DLL 清單"))
        else:
            dlls = [x for x in scan if is_dict(x) and x.get("effective")]
            works = {x.get("mod") for x in dlls if gin(x, "status", SKSE_OK)}
            idle = ['{} 的 {} 不是 SKSE 外掛'.format(x.get('mod'), x.get('dll')) for x in dlls if _no_plugin(x) and gnin(x, "mod", works)] + [
                f"{vp(x, 'log').stem} 自己停用：{x['line']}" for x in gseq(sub2(wlg, "e4", "skse_inactive"), "inactive")]
            dead = g2(wlg, "rule_triage", "dead_inis")
            ar(_row("skse_inactive", crit, NOT_DONE if idle else irow["status"], irow["evidence"], "；".join(idle[:5]) or irow["reason"],
                    "規則檔的每一條規則都失效：" + "；".join(dead) if dead else ""))
        rows.extend(_check_log_gate(run, rid, c, g, bool(ex)) for rid, c, g, ex in _DONE_CFG['log_gates'])
        e4, bad, tr_r = _e4_read(run, "log_trp", "TheosRenderPipeline.log gate PASS (or N/A when disabled)")
        if bad: ar(bad)
        elif (trow := e4.get("trp")) is None:
            ar(tr_r(MISSING, "沒有 trp 的檢查結果") if _try_call(
                lambda: "theosrenderpipeline.dll" in __import__("modops_loggates").enabled_plugin_dlls(ctx), False) else tr_r(DONE, "未啟用"))
        else:
            ar(tr_r(MISSING, "沒有 trp 的檢查結果") if ndict(trow) or (tst := trow.get("status")) is None
               else tr_r(DONE if tst in _QT101 else NOT_DONE, ("通過" if tst == "PASS" else "未啟用") if tst in _QT101 else _zh(tst, gstr(trow, "reason"))))
        rows.extend([_sf(run, _SF_PURPLE), _check_english(run)])
        cr = _r('conflict_patch', 'conflict-patch classification invariant (VMAD_FIX included)',
                '{}/{} summary; modops-conflict-report.json'.format(CONFLICT_PATCH_DIR, CONFLICT_RECEIPT))
        rcp = _read(rcp_p := mp(ctx, CONFLICT_PATCH_DIR, CONFLICT_RECEIPT))
        if rcp is None or _unr(rcp): ar(cr(MISSING if rcp is None else NOT_DONE, "沒有衝突補丁的紀錄" if rcp is None else rcp.error))
        elif ndict(sm := rcp.get("summary") if is_dict(rcp) else None) or "invariant_ok" not in sm: ar(cr(MISSING, "衝突補丁的紀錄不完整（invariant_ok）"))
        elif gnis(sm, "invariant_ok") or sm.get("errors") or gne(sm, "classes_sum", sm.get("conflict_records")):
            ar(cr(NOT_DONE, '分類數量對不上：錯誤 {}，已分類 {}，衝突 {}'.format(len(sm.get("errors") or []), sm.get('classes_sum'), sm.get('conflict_records'))))
        else:
            c_msg = ""
            if plgs := lflt(is_text, glist(rcp, "plugins")) if is_dict(rcp) else []:
                act = None if nisf(p / 'plugins.txt') else _try(lambda: cfs(active_plugins_list(p)), None, OSError)
                c_msg = "plugins.txt 無法讀取，不知道衝突補丁有沒有啟用" if act is None else ("衝突補丁沒有啟用：" + jc(off[:3]) if (off := cf_excl(plgs, act)) else "")
            if not c_msg and is_dict(ci := run.go_report.get("conflict_patch") if run.go_report else None):
                c_msg = (f"這次產生衝突補丁：{_zh(ci.get('status'))}" if gnin(ci, "status", _QT2)
                         else ("衝突補丁不是這次執行確認過的那一份" if gne(ci, "fingerprint", rcp.get("fingerprint")) else ""))
            if c_msg: ar(cr(NOT_DONE, c_msg))
            elif is_dict(vf := sm.get("vmad_fix")) and gnis(vf, "invariant"):
                ar(cr(NOT_DONE, f"指令碼屬性修正（VMAD_FIX）沒有全部套用，略過 {vf.get('skipped')}"))
            elif _unr(crep := _read(cr_p := p / "modops-conflict-report.json")): ar(cr(NOT_DONE, crep.error))
            elif (is_dict(crep) and (_mtime(cr_p) or 0) >= (_mtime(rcp_p) or 0)
                  and not (gis(tots := gmap(crep, "totals"), "invariant") and gis(gmap(crep, "classification"), "ok")
                           and gis(gmap(tots, "VMAD_FIX"), "invariant"))):
                ar(cr(NOT_DONE, "衝突報告的數量對不上（modops-conflict-report.json）"))
            elif ndict(vf) and ndict(crep): ar(cr(MISSING, "沒有指令碼屬性修正（VMAD_FIX）的紀錄"))
            else:
                left = sum(u.values()) if is_dict(u := sm.get("unpatched")) else g2(sm, "classes", "NEEDS_PATCH")
                ar(cr(DONE, "所有衝突都已分類", ('還有 %s 筆衝突沒有補丁，後載入的模組會蓋掉前面的修改' % left) if left else ""))
        bc = "BodySlide CURRENT or GENERATED, and PGPatcher body_inputs equal the BodySlide fingerprints"
        bev = "modops-e5.json merge_status; PGPatcher Output/.modops-generate.json body_inputs"
        e5, bad = _fresh_read(run, "bodyslide", bc, "modops-e5.json", bev, anchor="pipeline")
        if bad: ar(bad)
        else:
            prcp = _read(mp(ctx, PGPATCHER_RECEIPT))
            mrg = e5.get("merge_status")
            bnow = _current_body_fingerprints(ctx) if is_dict(prcp) and mrg in BODY_STATUSES else None
            bhave = prcp.get("body_inputs") if is_dict(prcp) else None
            ar(_gate('bodyslide', bc, bev,
                ((prcp is None, MISSING, '沒有 PGPatcher 的紀錄'), (_unr(prcp) or ndict(prcp), NOT_DONE, 'PGPatcher 的紀錄無法讀取'),
                (mrg not in BODY_STATUSES, NOT_DONE, f'BodySlide：{_zh(mrg)}'), (bnow is None, MISSING, '無法計算目前的 BodySlide 輸入'),
                (bhave is None, MISSING, 'PGPatcher 的紀錄沒有 body_inputs'), (not bhave and not bnow, NOT_DONE, '兩邊的 body_inputs 都是空的，沒有比對到東西'),
                (bhave != bnow, NOT_DONE, 'PGPatcher 用的不是目前的 BodySlide 輸出')), 'BodySlide %s，PGPatcher 用的是同一份' % _zh(mrg)))
        e5x, bad = _fresh_read(run, "xpmsse", "XPMSSE skeleton wins (E5)", "modops-e5.json", "modops-e5.json winners", anchor="pipeline")
        if bad: ar(bad)
        else:
            ws = gmap(e5x, "winners")
            sk_ = ws.get("skeleton")
            ar(_gate("xpmsse", "XPMSSE skeleton wins (E5)", "modops-e5.json winners",
                ((gno(ws, "status") or sk_ is None, MISSING, "沒有骨架的檢查結果"),
                 (gne(ws, "status", "PASS") or not sk_, NOT_DONE, '骨架被其他模組蓋掉（{}，{} 個檔案）'.format(ws.get('status'), len(sk_ or ())))), "使用的骨架都正確"))
        ar(_sf(run, _SF_MCM))
        dc = "no winning deleted navmesh outside the official game plugins (F11)"
        dd, bad = _fresh_read(run, "deleted_records", dc, "modops-deleted-records.json", anchor="pipeline")
        ar(bad if bad else _row("deleted_records", dc, MISSING, "modops-deleted-records.json", "沒有檢查結果") if (dst := dd.get("status")) is None
           else _row("deleted_records", dc, DONE if dst in _QT1 else NOT_DONE, "modops-deleted-records.json",
                     '被刪除的導航網格 {}（官方檔案 {}），被刪除的物件 {}'.format(
                         lg(nav := gad(dd, "navmesh"), 'winning_deleted'), lg(nav, 'official_winning_deleted'), g2(dd, 'udr', 'winning'))))
        cc = "Community Shaders comparison equal (E6b, tune dry run)"
        cev = "modops_stability.tune(dry_run=True)"
        if is_text(cs_r := _cs_dry_run(ctx)): ar(_row("cs", cc, NOT_DONE, cev, f"無法比對設定：{cs_r}"))
        elif ndict(cs_r) or nlist(cs_r.get("changes")): ar(_row("cs", cc, MISSING, cev, "無法比對設定"))
        else:
            ab = [str(n) for n in glist(cs_r, "notes") if any_in(_QT0, str(n))]
            csc = [c for c in cs_r["changes"] if is_dict(c) and sl(str(gs(c, "file"))).endswith("SettingsUser.json")]
            ar(_gate("cs", cc, cev, ((bool(ab), NOT_DONE, f"缺少 Community Shaders 設定：{ab[0]}" if ab else ""),
                     (bool(csc), NOT_DONE, f"{len(csc)} 個 Community Shaders 設定不同")), "設定與調校值相同"))
        ar(_check_subblocks(run, 'newgame_e3', 'new game through Alternate Perspective, save, reload, co-save gates (E3)', 'modops-newgame-e3.json',
                'modops-newgame-e3.json', _QT969, '新遊戲、存檔與讀檔都通過', require_top_pass=True))
        sc_ = "a second go would start no tool: every decision of the rule table is CURRENT for the inputs of now"
        sev = "modops_rules.pending(ctx)"
        try: due = _rules("pending", ctx)
        except Exception as exc: ar(_row("second_go", sc_, NOT_DONE, sev, f"無法檢查工具的輸入：{_err(exc)}"))
        else:
            ar(_row("second_go", sc_, MISSING, sev, "規則表沒有提供判斷，無法證明") if due is None else _row("second_go", sc_, NOT_DONE if due else DONE,
               "; ".join([sev, *(f"{t}: {w}" for t, w in due.items())]), "再執行一次還會重做：" + "、".join(due) if due else "再執行一次不會重做任何工具"))
        af = list(ALLOWLIST_FILES) + [r for r in OPTIONAL_ALLOWLIST_FILES if isf(REPO_ROOT / r)]
        ar_r = _r('allowlists', 'every exception is in an allowlist file with a reason', jc(af))
        abad = []
        aseen = 0
        for rel in af:
            if (ad := _read(REPO_ROOT / rel)) is None or _unr(ad):
                ar(ar_r(MISSING if ad is None else NOT_DONE, f"缺少 {rel}" if ad is None else f"{rel}：{ad.error}"))
                break
            for ents in filter(is_list, ad.values() if is_dict(ad) else ()):
                for ent in ents:
                    aseen += 1
                    if ndict(ent): abad.append(f"{rel}：格式錯誤的例外")
                    elif not gs_o(ent, "reason").strip(): abad.append(f"{rel}: {ent.get('mod') or ent.get('script') or ent.get('plugin') or '?'}")
        else: ar(ar_r(NOT_DONE, "沒有寫理由的例外：" + "；".join(abad[:5])) if abad else ar_r(DONE, f"{aseen} 個例外都有理由"))
        if run.from_go: ar(_row("freshness", "go start time known (freshness of per-run reports)", NOT_DONE if run.started is None else DONE,
                "ctx._go_started", "不知道這次執行的開始時間" if run.started is None else "已知這次執行的開始時間"))
        overall = DONE if _ndone(rows) == len(rows) else NOT_DONE
        shown = _shown(ctx, run.go_report)
    report = mk('schema generated_at status rows shown summary_zh', SCHEMA, datetime.now(timezone.utc).isoformat(timespec="seconds"), overall, rows,
            shown, (_summary_en if en else _summary_zh)(rows, overall, shown))
    import modops_ready
    known = _object(p / PAPYRUS_ACCEPTED)
    world = _object(p / "modops-world.json")
    if geq(go := run.go_report or {}, "result", "VERIFY_PASS"): go["state_hash"] = gstr(world,
        "state_hash")  # the set the game was launched with; go writes this report to modops-verify.json next
    upd_k(report, 'go_started inputs ready', run.started, _try_call(lambda: modops_ready.inputs(ctx), {}), modops_ready.gate(ctx, done=report, verify=go))
    if gfl(report["ready"], "ready") and gseq(report["ready"], "blockers") and veq(report, "status", DONE): report["status"] = "BLOCKED"
    report["summary_zh"] += jn(modops_ready.gate_lines(report["ready"])) + "\n"
    if write:
        write_json(p / OUT_NAME, report, indent=2, sort_keys=False)
        tour_lines = __import__("modops_tour").report(tour_doc, "en" if en else "zh") if gt_l(
            tour_doc := _object(p / "modops-tour.json"), "stops") else gseq(tour_doc, "report")
        (p / "modops-report.txt").write_text(jn([report["summary_zh"], *tour_lines]), encoding="utf-8-sig")
        if overall == DONE: write_json(p / PAPYRUS_ACCEPTED, {"signatures": sorted({*gseq(known, "signatures"),
            *_papyrus_seen(sub2(world["log_gates"], "e4", "papyrus"))})})
    return report
