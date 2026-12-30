from modops_stability import _try
from datetime import datetime, timezone
from modops_shared import use_shared, file_mtime as _mtime
use_shared(globals(), 'done_c')
PGPATCHER_RECEIPT = Path('PGPatcher Output', '.modops-generate.json')
REPO_ROOT = pres(__file__).parent.parent
_MSG = read_json(REPO_ROOT / 'config/ready-messages.json')
WORDS_ZH, LOG_ZH, SCAN_ZH, _DONE_CFG = (_MSG[k] for k in _QT5)
ALLOWLIST_FILES, OPTIONAL_ALLOWLIST_FILES, BODY_STATUSES, EASYNPC_OK, SKSE_OK, CRITICAL_ROWS = map(tuple, gv(_DONE_CFG,
    'allowlists optional_allowlists body_statuses easynpc_ok skse_ok critical_rows'))
EASYNPC_WARN = _DONE_CFG['easynpc_warn']
LABEL_ZH, STATE_ZH = gv(_DONE_CFG, 'label_zh state_zh')

def _zh(status, why=''):
    return WORDS_ZH.get(str(status), '狀態') + j0(('：' + zh for end, zh in LOG_ZH.items() if str(why).endswith(end))) + '（%s）' % (why
        or status) * (status != 'PASS')

_ST = (DONE, NOT_DONE, MISSING)
_R = _jl(
    '{"verify":["verify PASS on the finished install","go report (in memory) or modops-verify.json"],'
    '"lod":["LOD CURRENT with the current fingerprint and the post-LOD gates PASS","modops-lod-run.json"],'
    '"grass":["grass cache ready and loaded now (live status; receipt fingerprint bound)",'
    '"modops-grass-auto.json fingerprint; grass_precache(execute=False) status"],'
    '"loot":["LOOT PASS (FALLBACK is NOT_DONE)","modops-loot.json","status"],'
    '"purple":["purple gate PASS","modops-textures.json","purple_gate"],'
    '"mcm":["MCM comparison equal (E6a)","modops-mcm-verify.json","status"],'
    '"skse_dlls":["every enabled SKSE DLL loaded or its header declares the installed runtime","modops-skse-scan.json",null,"pipeline"],'
    '"masters":["no plugin of the load order lost to a missing master","modops-masters.json",null,"pipeline"],'
    '"english_scan":["English and Japanese final-winner scan 0, raw $ keys 0, translation files clean","modops-finalscan.json"],'
    '"visits":["Whiterun and dungeon visits with no crash log","modops-world.json","modops-world.json visits"],'
    '"skse_inactive":["every enabled SKSE mod really runs: no DLL without version data on its own, no plugin that says it stays disabled",'
    '"modops-skse-scan.json"],'
    '"log_trp":["TheosRenderPipeline.log gate PASS (or N/A when disabled)","modops-world.json log_gates.e4"],'
    '"conflict_patch":["conflict-patch classification invariant (VMAD_FIX included)",""],'
    '"bodyslide":["BodySlide CURRENT or GENERATED, and PGPatcher body_inputs equal the BodySlide fingerprints","modops-e5.json",'
    '"modops-e5.json merge_status; PGPatcher Output/.modops-generate.json body_inputs","pipeline"],'
    '"xpmsse":["XPMSSE skeleton wins (E5)","modops-e5.json","modops-e5.json winners","pipeline"],'
    '"deleted_records":["no winning deleted navmesh outside the official game plugins (F11)","modops-deleted-records.json",null,"pipeline"],'
    '"cs":["Community Shaders comparison equal (E6b, tune dry run)","modops_stability.tune(dry_run=True)"],'
    '"newgame_e3":["new game through Alternate Perspective, save, reload, co-save gates (E3)","modops-newgame-e3.json","modops-newgame-e3.json"],'
    '"second_go":["a second go would start no tool: every decision of the rule table is CURRENT for the inputs of now","modops_rules.pending(ctx)"],'
    '"allowlists":["every exception is in an allowlist file with a reason",""],'
    '"freshness":["go start time known (freshness of per-run reports)","ctx._go_started"]}'
)

def _j(xs, sep='、'):
    return sep.join(xs)

def _mn(d):
    return 2 if d is None else 1

def _unr_row(r, d, miss, pfx=''):
    return r(2, miss) if d is None else r(1, pfx + d[0]) if is_tup(d) else None

def _read(path):
    if nisf(path):
        return
    try:
        return read_json(path)
    except _E_OV as exc:
        return ('無法讀取：' + _err(exc),)

def _object(path):
    return as_dict(_read(path))

def _row(rid, criterion, status, evidence, reason='', warn=''):
    return {**mk('id criterion status evidence reason', rid, criterion, _ST[status] if is_int(status) else status, evidence, reason),
        **({'warning': warn} if warn else {})}

def _r(rid, crit=None, ev=None):
    sp = _R.get(rid) or (crit, ev)
    return lambda st, msg='', w='': _row(rid, nn(crit, sp[0]), st, nn(ev, sp[1]), msg, w)

def _gate(r, checks, ok_reason):
    for cond, st, msg in checks:
        if cond:
            return r(st, msg)
    return r(0, ok_reason)

_profile = pf

def _epoch(value):
    if value is None or is_bool(value):
        return
    if is_num(value):
        return float(value) if math.isfinite(value) else None
    if nis(value, datetime):
        try:
            value = datetime.fromisoformat(str(value))
        except ValueError:
            return
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp()

class _Run:

    def __init__(self, ctx, go_report, go_started, pipeline_started=None, from_go=False):
        upd_k(self.__dict__, 'ctx go_report started pipeline_started from_go', ctx, go_report if is_dict(go_report) else None, (s := _epoch(nn(go_started,
            ga(ctx, '_go_started')))), s if (p := _epoch(pipeline_started)) is None else p, from_go)

def _fresh_read(run, rid, criterion, name, evidence=None, anchor='go'):
    r = _r(rid, criterion, evidence or name)
    return (None, bad) if (bad := _unr_row(r, (d := _read((path := _profile(run.ctx) / name))), f'缺少 {name}', f'{name} ')) else (None, r(1,
        '{}：{} 比這次執行更早'.format(STALE, name))) if (start := (run.pipeline_started if anchor == 'pipeline' else run.started)) is not None and (
        (stamp := _mtime(path)) is None or stamp < start - SLACK) else (None, r(1, f'{name} 格式錯誤')) if ndict(d) else (d, None)

def _fr(run, rid, crit=None, name=None, ev=None, anchor='go'):
    if crit is None:
        crit, name, *r = _R[rid]
        ev, anchor = (*r, None, 'go')[:2]
    return (*_fresh_read(run, rid, crit, name, *((ev,) if ev is not None else ()), anchor=anchor or 'go'), _r(rid, crit, ev or name))

def _try_call(fn, default=None):
    return _try(fn, default, Exception)

def _current_lod_fingerprint(ctx):
    return _try_call(lambda: __import__('modops_autogen').lod_fingerprint(ctx))

def _current_body_fingerprints(ctx):
    return _try_call(lambda: (m := __import__('modops')).body_receipt_fingerprints(ctx, m.load_json(ctx.catalogue)))

def _current_grass_fingerprint(ctx):
    return _try_call(lambda: __import__('modops_ngio').fingerprint(ctx))

def _grass_cache_status(ctx):
    return _try_call(lambda: __import__('modops_stability').grass_precache(ctx, execute=False).get('status'))

def _cs_dry_run(ctx):
    try:
        return __import__('modops_stability').tune(ctx, dry_run=True)
    except Exception as exc:
        return _err(exc)

def _catalogue(ctx):
    return as_dict(_try_call(lambda: (m := __import__('modops')).load_json(ctx.catalogue)))
VERIFY_CRIT = sub2(_R, 'verify', 0)

def _check_verify(run):
    r = _r('verify')
    if ndict((data := nn(run.go_report, ga(run.ctx, '_go_report')))):
        data, bad = _fresh_read(run, 'verify', VERIFY_CRIT, 'modops-verify.json', sub2(_R, 'verify', 1))
        if bad:
            return r(2, '沒有這次執行的報告，也缺少 modops-verify.json') if veq(bad, 'status', MISSING) else bad
    return _gate(r, ((gne(data, 'mode', 'VERIFY'), 1, '執行模式是 %s，需要 VERIFY' % (dg := data.get)('mode')),
        (gne(data, 'result', 'VERIFY_PASS'), 1, _zh(dg('result'))),
        (gb(data, 'post_verify_failure'), 1, f"驗證後的檢查失敗：{dg('post_verify_failure')}"),
        (gs_o(data, 'new_game_e3') == 'FAIL', 1, '新遊戲測試失敗（new_game_e3 FAIL）')),
        '驗證通過' + ('（沿用 %s 的測試，內容沒有變動）' % str(rf)[:10] if (rf := dg('reused_from')) else ''))

def grass_off(ctx):
    return not (gt1(gmap(_catalogue(ctx), 'scale'), 'grass_precache') and __import__('modops_stability')._find_config(ctx, 'SKSE/Plugins/NGIO-NG.dll'))

def _check_status_field(run, rid, crit, filename, field='status', anchor='pipeline', key=None):
    data, bad, r = _fr(run, rid, crit, filename, None, anchor)
    return bad or (r(2, '{} 沒有 {}：這次沒有做到這一項'.format(filename, key or field))
        if (val := og(data if key is None else data.get(key), field)) is None else r(0 if val == 'PASS' else 1, _zh(val)))

def _check_world_block(run, rid, criterion, key):
    return {**_check_status_field(run, rid, criterion, 'modops-world.json', 'status', 'go', key),
        **({'warning': '畫面沒有經過判讀'} if key is None and _object(_profile(run.ctx) / 'modops-world.json').get('vision_mode') else {})}

def _e4_read(run, rid, crit=None):
    world, bad, r = _fr(run, rid, crit or sub2(_R, rid, 0), 'modops-world.json', 'modops-world.json log_gates.e4')
    return (None, bad, r) if bad else (None, r(2, '這次沒有檢查遊戲日誌（log_gates.e4）'), r) if ndict((e4 := (g2(world, 'log_gates', 'e4')
        if gt_d(world, 'log_gates') else None))) else (e4, None, r)

def _check_log_gate(run, rid, criterion, gate_name, extra=False):
    e4, bad, r = _e4_read(run, rid, criterion)
    if bad:
        return bad
    if ndict((row := e4.get(gate_name))) or gno(row, 'status'):
        return r(2, '沒有 %s 的檢查結果' % gate_name)
    if vne(row, 'status', 'PASS'):
        return r(1, _zh(row['status'], gstr(row, 'reason')))
    if extra and gok(row, 'blocking_stack_blocks') and 'signatures' in row:
        if row['blocking_stack_blocks']:
            return r(1, f"{row['blocking_stack_blocks']} 個指令碼卡住或 QA 指令碼出錯")
        count, loudest = gor(row, 'loudest', _QT103)
        if count > PAPYRUS_LOOP:
            return r(1, '同一種指令碼錯誤重複了 {} 次：{}'.format(count, loudest))
        seen = _papyrus_seen(row)
        new = sorted(seen - set(known['signatures'])) if 'signatures' in (known := _object(_profile(run.ctx) / PAPYRUS_ACCEPTED)) else []
        text = '{} 個指令碼檔不存在，另有 {} 種模組指令碼錯誤，例如：'.format(lg(row, 'unbound_scripts'), vl(row,
            'signatures')) + _j(sorted(seen)[:2], '；') if seen else ''
        fresh = '比上次通過的執行多了 %s 種指令碼錯誤：' % len(new) + _j(new[:3], '；') if new else ''
        return r(1, fresh, text) if lgt(new, PAPYRUS_NEW) else r(0, '通過', _j(filter(None, (fresh, text)), '；'))
    return r(0, '通過')

def _papyrus_seen(row):
    return {*gt(row, 'signatures'), *(f'missing script {n}' for n in gseq(row, 'unbound_scripts'))}

def _check_subblocks(run, rid, keys, ok_msg, parent=None, require_top_pass=False, crash_check=False):
    data, bad, r = _fr(run, rid)
    if bad:
        return bad
    if require_top_pass and gne(data, 'status', 'PASS'):
        return r(1, _zh(data.get('status')))
    if ndict((src := (data if parent is None else data.get(parent)))):
        return r(2, '這次沒有進到遊戲世界，沒有做這一項（%s）' % parent)
    for k in keys:
        if ndict((blk := src.get(k))) or gno(blk, 'status'):
            return r(2, '沒有 %s 的結果' % k)
        if gne(blk, 'status', 'PASS') or (crash_check and blk.get('crash_log')):
            return r(1, '{}：{}'.format(k, _zh(blk.get('status'))))
    return r(0, ok_msg)

def _check_generators(run):
    crit = 'EasyNPC not FAILED and every generator output won by its own generator'

    def r(st, m, e=AUTOGEN_REPORT, w=''):
        return _row('generators', crit, st, e, m, w)
    own, bad = _fresh_read(run, 'generators', crit, OWNERSHIP_REPORT, anchor='pipeline')
    if bad:
        return bad
    if nlist((problems := own.get('problems'))):
        return r(2, '沒有輸出歸屬的檢查結果', OWNERSHIP_REPORT)
    if problems:
        return r(1, '產生器的輸出被其他檔案改動：' + _j(map(str, problems[:3]), '；'), OWNERSHIP_REPORT)
    auto, bad = _fresh_read(run, 'generators', crit, AUTOGEN_REPORT, anchor='pipeline')
    if bad or auto.get('error'):
        return bad or r(1, 'EasyNPC 執行失敗：' + vs(auto, 'error'))
    enabled = g2(_catalogue(run.ctx), 'easynpc_generation', 'enabled')
    if (easynpc := auto.get('easynpc')) is None:
        return r(2, 'EasyNPC 已啟用但沒有執行紀錄') if enabled else r(0, '輸出歸屬正確；EasyNPC 未啟用', OWNERSHIP_REPORT)
    detail = f"EasyNPC {(status := easynpc.get('status') if is_dict(easynpc) else easynpc)}" + (f': {why}' if (why := nx(filter(None, gg(easynpc,
        'error reason note'))) if is_dict(easynpc) else None) else '')
    warn = EASYNPC_WARN.get(status)
    return r(1, detail) if status not in EASYNPC_OK and (not warn or (status == 'TOOL_MISSING' and enabled)) else r(0,
        f'輸出歸屬正確；EasyNPC {_zh(status)}' + ('，輸出停用中，不影響遊玩' if warn else ''), AUTOGEN_REPORT, '{}; {}'.format(detail, warn) if warn else '')

def _check_skse_dlls(run):
    data, bad, r = _fr(run, 'skse_dlls')
    return bad or (r(2, '沒有 DLL 清單') if nlist((dlls := data.get('dlls'))) else r(1, '有模組無法讀取（UNVERIFIED_UNREADABLE）：' + jc(
        str(m.get('name') if is_dict(m) else m) for m in data['unreadable_mods'][:5])) if data.get('unreadable_mods') else r(1,
        '不相容或無法證明相容：' + _j(open_rows[:5], '；') + ('（另有 %s 個）' % (len(open_rows) - 5) if lgt(open_rows, 5) else '')) if (open_rows := [
        '格式錯誤的資料列' if ndict(x) else '{}: {} {}'.format(*gg(x, 'mod dll status')) for x in dlls if ndict(x) or ((x.get('effective')
        or gno(x, 'winner')) and gnin(x, 'status', SKSE_OK) and not _no_plugin(x))]) else r(0,
        f"{sum(gin(x, 'status', SKSE_OK) for x in dlls)} 個 SKSE 外掛都相容" + ('；%s 個 DLL 不是 SKSE 外掛，不算在內' % idle if (idle := sum(map(_no_plugin,
        dlls))) else '')))

def _no_plugin(r):
    return geq(r, 'status', 'NON_PLUGIN') or (geq(r, 'status', 'UNKNOWN') and bool(g2(r, 'header', 'skse_exports_absent')))

def _check_refcount(run):
    from modops_vfs_engine import FAIL_THRESHOLD
    data, bad, r = _fr(run, 'refcount', 'placed references (spec_count) below %s, every active plugin counted' % FAIL_THRESHOLD,
        'modops-refcount.json', None, 'pipeline')
    return bad or _gate(r, ((gb(data, 'error'), 1, f"計算失敗：{data.get('error')}"),
        (nint((spec := data.get('spec_count'))), 2, '沒有 spec_count'),
        ((uncounted := lg(data, 'missing') + lg(data, 'unreadable')), 1, f'{uncounted} 個啟用的外掛沒有算到'),
        ((is_int(spec) and spec >= FAIL_THRESHOLD) or geq(data, 'status', 'FAIL'), 1, '放置參照 {}，超過上限 {}'.format(spec, FAIL_THRESHOLD))),
        '放置參照 {}，上限 {}'.format(spec, FAIL_THRESHOLD))

def _check_masters(run):
    data, bad, r = _fr(run, 'masters')
    return bad or (r(2, '沒有主檔檢查結果') if nlist((lost := data.get('missing_masters'))) else r(1,
        f'{len(lost)} 個外掛因此停用：' + _j(('{} 需要 {}'.format(x.get('plugin'), jc(glist(x, 'missing'))) if is_dict(x) else str(x) for x in lost[:5]), '；'))
        if lost else r(0, '每個外掛的主檔都在'))

def _sf(r, rid):
    return _check_status_field(r, rid, *_R[rid])

def critical_rows(ctx, *, go_started=None, pipeline_started=None):
    run = _Run(ctx, None, go_started, pipeline_started, True)
    return [c(run) if callable(c) else _sf(run, c) for c in (_check_generators, 'loot', _check_skse_dlls, _check_refcount, _check_masters, 'purple')]

def critical_open(report):
    return [r for r in og(report, 'rows') or () if gin(r, 'id', CRITICAL_ROWS) and gne(r, 'status', DONE)]

def _check_english(run):
    data, bad, r = _fr(run, 'english_scan')
    if bad:
        return bad
    needed = _QT967 if geq(data, 'lang', 'en') else ("english_left", "japanese_left", "raw_keys", "translation_file_problems")
    return (r(1, '最終掃描失敗：' + gs_s(data, 'error')) if gfl(data, 'ok') and data.get('error') else r(2, '掃描結果不完整')
        if gne(data, 'schema', FINALSCAN_SCHEMA) or ndict((counts := data.get('counts'))) else r(2, '掃描結果缺少 ' + _j(absent or ['ok']))
        if (absent := [k for k in needed if gno(counts, k)]) or gno(data, 'ok') else r(1, shown)
        if (shown := _j('{} {}'.format(SCAN_ZH[k], counts.get(k)) for k in needed)) and (gnis(data, 'ok') or any(gne(counts, k, 0) for k in needed))
        else r(1, f'例外清單有 {ap_} 個問題') if (ap_ := gnum(counts, 'allowlist_problems')) else r(0, shown))

def _rules(name, ctx):
    return fn(ctx) if (fn := ga(__import__('modops_rules'), name)) else None

def _world_conflicts(ctx):
    world = gmap(gmap(_object(mp(ctx, CONFLICT_PATCH_DIR, CONFLICT_RECEIPT)), 'summary'), 'world')
    places = [r for r in gseq(world, 'furniture') if r['left']]
    ground = gseq(world, 'landscape')
    borders = gseq(world, 'navmesh')
    return __import__('modops_ready')._say(ctx, 'world_conflicts', len(places), len(ground), len(borders), jc(names[:3]) + '…' * lgt(names,
        3)) if (names := uniq((' + '.join(r.get('mods') or [r['ground_of'], *r['objects_of'][:1]]) for r in (*places, *ground, *borders)))) else ''

def _shown(ctx, go_report):
    p = _profile(ctx)
    gr = as_dict(go_report)
    if (pg := nn(gr.get('pagefile'), og(_read(p / 'modops-verify.json'), 'pagefile'))) is None:
        try:
            pg = __import__('modops').pagefile_report()
        except Exception as exc:
            pg = _unverified(ename(exc))
    return mk('mods_enabled plugins_enabled undecided_menus world_conflicts size terrain_lod pagefile tier_status '
        'stopped_at crash_relaunches static_checks owner_off tool_decisions',
        *_try_call(lambda: (sum(not cf_end(n, '_separator') for n in enabled_mods(p)), len(active_plugins_list(p))), _QT970),
        list(gseq(_object(p / 'modops-settings-audit.json'), 'undecided_menus')), _try_call(lambda: _world_conflicts(ctx), ''),
        _object(p / 'modops-size.json').get('size'), _try_call(lambda: _rules('terrain_lod_stale', ctx)), pg,
        {'1500': 'VERIFIED' if og(g2((cat := _catalogue(ctx)), 'scale', 'tier_status'), '1500') == 'VERIFIED' else 'UNVERIFIED', 'gate': 'REPORT_ONLY'},
        *gg(gr, 'stopped_at crash_relaunches static_checks'),
        plk(has_g(gt(cat, 'entries'), 'owner_off'), 'name'), gmap(gr, 'tools'))

def _ndone(rows):
    return cnt_veq(rows, 'status', DONE)

def _summary_zh(rows, overall, shown):
    _k0 = shown.get

    def cut(xs, n, sep='、'):
        return _j(map(str, xs[:n]), sep) + '…' * lgt(xs, n)
    return jn(['Dragon Break 完成報告：{}（{}/{} 項完成）'.format('全部完成' if overall == DONE else '尚未完成', _ndone(rows), len(rows)),
        *filter(None, (
            '這次停在「%s」；已完成的部分都保留，下次會接著做。' % v if (v := _k0('stopped_at')) else '',
            '你在 MO2 關閉的 {} 個模組維持關閉：{}（在 MO2 重新勾選就會恢復）'.format(len(mine), cut(mine, 5)) if (mine := _k0('owner_off')) else '',
            '警告（不阻擋）：靜態檢查有 {} 項要看：{}'.format(len(odd), cut(odd, 4, '；')) if (odd := _k0('static_checks')) else '',
            '警告（不阻擋）：測試時遊戲當機，已自動關閉「%s」後重測' % _j(off) if (off := [m for x in gseq(shown, 'crash_relaunches')
                for m in x['switched_off']]) else ('警告（不阻擋）：測試時遊戲當機一次，看不出原因；沒有關閉任何模組，已重測'
                if _k0('crash_relaunches') else ''),
        )),
        *('[{}] {}：{}'.format(STATE_ZH[r['status']], LABEL_ZH.get(r['id'], r['id']), r['reason'] or '無')
            + ('\n  警告（不阻擋）：' + vs(r, 'warning') if r.get('warning') else '') for r in rows),
        '關鍵項目（未完成時 go 在啟動遊戲前停止並以非零結束）：' + _j(LABEL_ZH[rid] for rid in CRITICAL_ROWS),
        '記憶體提交上限（僅顯示）：' + (f'{cg} GB' if (cg := g2(shown, 'pagefile', 'commit_limit_gb')) is not None else '無法讀取'),
        '實際啟用：{} 個模組、{} 個外掛（清單規模 {}）'.format(*gg(shown, 'mods_enabled plugins_enabled size')),
        *filter(None, (
            '警告（不阻擋）：{} 個模組的設定選單還沒決定要用預設值或調整：{}'.format(len(menus), cut(menus, 3)) if (menus := _k0('undecided_menus')) else '',
            _k0('world_conflicts'),
            '警告（不阻擋）：遠景地面的 LOD 比地面貼圖舊，遠近交界處的顏色可能不同' + ('（LOD 建於 {}，{} 張地面貼圖中有 {} 張更新）'.format(m[1], m[3], m[2])
                if (m := _QR9024.search(tl)) else '') if (tl := _k0('terrain_lod')) else '',
            '這次的工具（僅顯示）：' + _j('{} {}'.format(t, ({'CURRENT': '略過', 'RAN': '已執行'}.get((d := sub2(rs, -1, 'decision'))) or _zh(d)))
                for t, rs in vit(shown, 'tool_decisions') if rs) if _k0('tool_decisions') else '',
        ))]) + '\n'

def _summary_en(rows, overall, shown):
    return jn(['Dragon Break report: {} ({} of {} done)'.format('complete' if overall == DONE else 'not complete', _ndone(rows), len(rows)),
        *('[{}] {}'.format(r['status'], r['criterion']) + ' (see %s)' % r['evidence'] * vne(r, 'status',
        DONE) for r in rows), 'Active: {} mods, {} plugins'.format(shown.get('mods_enabled'), shown.get('plugins_enabled')), *filter(None,
        [shown.get('world_conflicts')])]) + '\n'

def done_report(ctx, go_report=None, *, go_started=None, pipeline_started=None, from_go=False, write=True):
    run = _Run(ctx, nn(go_report, ga(ctx, '_go_report')), go_started, pipeline_started, from_go)
    p = _profile(ctx)
    en = ga(ctx, 'lang') == 'en'
    import modops_rules

    def rp(n):
        return _read(p / n)
    with getattr(modops_rules, 'shared_scan', contextlib.nullcontext)(ctx):
        ar = (rows := [_check_verify(run)]).append
        ev = 'modops-lod-run.json'

        def al(st, r):
            return ar(_row('lod', sub2(_R, 'lod', 0), st, ev, r)) or 1
        if _unr_row(al, (d := rp(ev)), '缺少 modops-lod-run.json'):
            pass
        elif ndict(d) or gne(d, 'status', 'CURRENT'):
            al(1, _zh(d.get('status') if is_dict(d) else d))
        elif (now := _current_lod_fingerprint(ctx)) is None:
            al(2, '無法計算目前的 LOD 輸入')
        elif gne(d, 'fingerprint', now):
            al(1, '遠景用到的世界資料改過，LOD 需要重建')
        else:
            ev += '; modops-lod-auto.json'
            if ndict((auto := rp('modops-lod-auto.json'))):
                al(_mn(auto), 'modops-lod-auto.json 缺少或無法讀取')
            elif gne(auto, 'status', 'CURRENT') or gne(auto, 'input_fingerprint', now):
                al(1, 'LOD 產生流程沒有完成，或屬於另一組輸入（%s）' % auto.get('status'))
            elif _try(lambda: exi(p / __import__('modops_autogen').PENDING_LOD_FILE), False, Exception):
                al(1, '新產生的 LOD 還沒通過遊戲驗證（pending）')
            else:
                ev += '; modops-lod-gates.json'
                al(*((_mn(gates), '沒有 LOD 重建後的檢查紀錄') if ndict((gates := rp('modops-lod-gates.json'))) else (1,
                    'LOD 重建後的檢查：{}{}'.format(_zh(gates.get('status')), _j(map(str, glist(gates, 'problems')[:3])))) if gne(gates, 'fingerprint',
                    now) or gne(gates, 'status', 'PASS') else (0, 'LOD 是最新的，重建後的檢查通過')))
        gr = _r('grass')
        gn = _current_grass_fingerprint(ctx)
        fp_ok = (done_g := is_dict((gs_d := rp('modops-grass-auto.json'))) and geq(gs_d, 'status', 'DONE')) and gn is not None and geq(gs_d, 'fingerprint', gn)
        sfx = ('；' + ('產生紀錄與目前的輸入相符' if fp_ok else '產生紀錄屬於另一組輸入')) if done_g else '；產生紀錄未完成或格式錯誤' if gs_d is not None else ''
        rows += [gr(2, '無法讀取草地快取狀態' + sfx) if (gst := _grass_cache_status(ctx)) is None else gr(0,
            '這份清單不用草地快取') if gst == 'NEEDS_PRECACHE' and _try(lambda: grass_off(ctx), False, Exception) else gr(0 if (ok_g := (
            gst in (rdy := _try(lambda: __import__('modops_autogen').GRASS_READY, _QT4, Exception)) and (fp_ok or (gst == 'PREGENERATED'
            and gs_d is None)))) else 1, ('可以使用' if ok_g else _zh(gst) if gst not in rdy else '缺少或過期的草地產生紀錄') + sfx),
            _sf(run, 'loot'), _check_generators(run), _check_skse_dlls(run), _check_refcount(run), _check_masters(run),
            *(_check_world_block(run, *wb) for wb in _DONE_CFG['world_blocks']), _check_subblocks(run, 'visits', _QT966,
            '白漫城與地城都通過，沒有當機紀錄', 'visits', False, True)]
        irow = _check_log_gate(run, 'skse_inactive', sub2(_R, 'skse_inactive', 0), 'skse_inactive')
        wlg = gmap(_object(p / 'modops-world.json'), 'log_gates')
        if veq(irow, 'status', MISSING) or STALE in irow['reason'] or ng(wlg, 'e4'):
            ar(irow)
        elif nlist((scan := _object(p / 'modops-skse-scan.json').get('dlls'))):
            ar(_r('skse_inactive')(2, '沒有 DLL 清單'))
        else:
            dlls = [x for x in scan if og(x, 'effective')]
            works = {x.get('mod') for x in dlls if gin(x, 'status', SKSE_OK)}
            ar(_r('skse_inactive', ev=irow['evidence'])(1 if (idle := (['{} 的 {} 不是 SKSE 外掛'.format(*gg(x, 'mod dll')) for x in dlls if _no_plugin(x)
                and gnin(x, 'mod', works)] + ['{} 自己停用：{}'.format(vp(x, 'log').stem, x['line']) for x in gseq(sub2(wlg, 'e4', 'skse_inactive'),
                'inactive')])) else irow['status'], _j(idle[:5], '；') or irow['reason'],
                '規則檔的每一條規則都失效：' + _j(dead, '；') if (dead := g2(wlg, 'rule_triage', 'dead_inis')) else ''))
        e4, bad, tr_r = _e4_read(run, 'log_trp')
        rows += [*(_check_log_gate(run, rid, c, g, bool(ex)) for rid, c, g, ex in _DONE_CFG['log_gates']),
            bad or (tr_r(0, '未啟用') if (trow := e4.get('trp')) is None and not _try_call(lambda: 'theosrenderpipeline.dll'
            in __import__('modops_loggates').enabled_plugin_dlls(ctx), False) else tr_r(2,
            '沒有 trp 的檢查結果') if ndict(trow) or (tst := trow.get('status')) is None else tr_r(0 if tst in _QT101 else 1,
            ('通過' if tst == 'PASS' else '未啟用') if tst in _QT101 else _zh(tst, gstr(trow, 'reason')))),
            _sf(run, 'purple'), _check_english(run)]
        cr = _r('conflict_patch', ev='{}/{} summary; modops-conflict-report.json'.format(CONFLICT_PATCH_DIR, CONFLICT_RECEIPT))
        if (bad := _unr_row(cr, (rcp := _read((rcp_p := mp(ctx, CONFLICT_PATCH_DIR, CONFLICT_RECEIPT)))), '沒有衝突補丁的紀錄')):
            ar(bad)
        elif ndict((sm := og(rcp, 'summary'))) or 'invariant_ok' not in sm:
            ar(cr(2, '衝突補丁的紀錄不完整（invariant_ok）'))
        elif gnis(sm, 'invariant_ok') or (sg := sm.get)('errors') or gne(sm, 'classes_sum', sg('conflict_records')):
            ar(cr(1, '分類數量對不上：錯誤 {}，已分類 {}，衝突 {}'.format(lg(sm, 'errors'), *gg(sm, 'classes_sum conflict_records'))))
        else:
            ar(cr(1, err) if (err := ((('plugins.txt 無法讀取，不知道衝突補丁有沒有啟用'
                if (act := (None if nisf(p / 'plugins.txt') else _try(lambda: cfs(active_plugins_list(p)), None, OSError))) is None
                else '衝突補丁沒有啟用：' + jc(off[:3]) if (off := cf_excl(plgs, act)) else '')
                if (plgs := lflt(is_text, glist(rcp, 'plugins'))) else '')
                or ((f"這次產生衝突補丁：{_zh(ci.get('status'))}" if gnin(ci, 'status', _QT2)
                else '衝突補丁不是這次執行確認過的那一份' if gne(ci, 'fingerprint', rcp.get('fingerprint')) else '')
                if is_dict((ci := og(run.go_report, 'conflict_patch'))) else '')
                or (f"指令碼屬性修正（VMAD_FIX）沒有全部套用，略過 {vf.get('skipped')}" if is_dict((vf := sg('vmad_fix')))
                and gnis(vf, 'invariant') else crep[0] if is_tup((crep := _read((cr_p := p / 'modops-conflict-report.json'))))
                else '衝突報告的數量對不上（modops-conflict-report.json）' if is_dict(crep) and (_mtime(cr_p) or 0) >= (_mtime(rcp_p) or 0)
                and not (gis((tots := gmap(crep, 'totals')), 'invariant') and gis(gmap(crep, 'classification'), 'ok') and gis(gmap(tots, 'VMAD_FIX'),
                'invariant')) else ''))) else cr(2, '沒有指令碼屬性修正（VMAD_FIX）的紀錄') if ndict(vf) and ndict(crep) else cr(0, '所有衝突都已分類',
                '還有 %s 筆衝突沒有補丁，後載入的模組會蓋掉前面的修改' % left if (left := (sum(u.values()) if is_dict((u := sg('unpatched'))) else g2(sm,
                'classes', 'NEEDS_PATCH'))) else ''))
        e5, bad_b, br = _fr(run, 'bodyslide')
        e5x, bad_x, xr = _fr(run, 'xpmsse')
        dd, bad, dr_ = _fr(run, 'deleted_records')
        csr = _r('cs')
        ws = gmap(e5x or {}, 'winners')
        sk_ = ws.get('skeleton')
        rows += [bad_b or _gate(br, (((prcp := _read(mp(ctx, PGPATCHER_RECEIPT))) is None, 2, '沒有 PGPatcher 的紀錄'),
            (is_tup(prcp) or ndict(prcp), 1, 'PGPatcher 的紀錄無法讀取'), ((mrg := e5.get('merge_status')) not in BODY_STATUSES, 1,
            f'BodySlide：{_zh(mrg)}'), ((bnow := _current_body_fingerprints(ctx) if is_dict(prcp) and mrg in BODY_STATUSES else None) is None, 2,
            '無法計算目前的 BodySlide 輸入'), ((bhave := og(prcp, 'body_inputs')) is None, 2, 'PGPatcher 的紀錄沒有 body_inputs'),
            (not (bhave or bnow), 1, '兩邊的 body_inputs 都是空的，沒有比對到東西'), (bhave != bnow, 1,
            'PGPatcher 用的不是目前的 BodySlide 輸出')), 'BodySlide %s，PGPatcher 用的是同一份' % _zh(mrg)),
            bad_x or _gate(xr, ((gno(ws, 'status') or sk_ is None, 2, '沒有骨架的檢查結果'),
            (gne(ws, 'status', 'PASS') or not sk_, 1, '骨架被其他模組蓋掉（{}，{} 個檔案）'.format(ws.get('status'), len(sk_ or ())))),
            '使用的骨架都正確'), _sf(run, 'mcm'), bad or dr_(2 if (dst := dd.get('status')) is None else 0 if dst in _QT1 else 1,
            '沒有檢查結果' if dst is None else '被刪除的導航網格 {}（官方檔案 {}），被刪除的物件 {}'.format(lg((nav := gad(dd,
            'navmesh')), 'winning_deleted'), lg(nav, 'official_winning_deleted'), g2(dd, 'udr', 'winning'))),
            csr(1, f'無法比對設定：{cs_r}') if is_text((cs_r := _cs_dry_run(ctx))) else csr(2, '無法比對設定') if ndict(cs_r)
            or nlist(cs_r.get('changes')) else _gate(csr, (((ab := [str(n) for n in glist(cs_r, 'notes') if any_in(_QT0, str(n))]), 1,
            f'缺少 Community Shaders 設定：{ab[0]}' if ab else ''), ((csc := [c for c in cs_r['changes'] if is_dict(c)
            and sl(gs_o(c, 'file')).endswith('SettingsUser.json')]), 1, f'{len(csc)} 個 Community Shaders 設定不同')), '設定與調校值相同'),
            _check_subblocks(run, 'newgame_e3', _QT969, '新遊戲、存檔與讀檔都通過', None, True)]
        try:
            due = _rules('pending', ctx)
            ar(_r('second_go', ev='; '.join([sub2(_R, 'second_go', 1),
                *('{}: {}'.format(t, w) for t, w in (due or {}).items())]))(2 if due is None else 1 if due else 0,
                '規則表沒有提供判斷，無法證明' if due is None else '再執行一次還會重做：' + _j(due) if due else '再執行一次不會重做任何工具'))
        except Exception as exc:
            ar(_r('second_go')(1, f'無法檢查工具的輸入：{_err(exc)}'))
        ar_r = _r('allowlists', ev=jc((af := [*ALLOWLIST_FILES, *(r for r in OPTIONAL_ALLOWLIST_FILES if isf(REPO_ROOT / r))])))
        abad = []
        aseen = 0
        for rel in af:
            if (bad := _unr_row(ar_r, (ad := _read(REPO_ROOT / rel)), f'缺少 {rel}', f'{rel}：')):
                ar(bad)
                break
            for ents in filter(is_list, as_dict(ad).values()):
                for ent in ents:
                    aseen += 1
                    if ndict(ent) or not gs_o(ent, 'reason').strip():
                        abad.append(f'{rel}：格式錯誤的例外' if ndict(ent) else '{}: {}'.format(rel, nx(filter(None, gg(ent, 'mod script plugin')), '?')))
        else:
            ar(ar_r(1, '沒有寫理由的例外：' + _j(abad[:5], '；')) if abad else ar_r(0, f'{aseen} 個例外都有理由'))
        if run.from_go:
            ar(_r('freshness')(1 if (ns := run.started is None) else 0, '不知道這次執行的開始時間' if ns else '已知這次執行的開始時間'))
        overall = DONE if _ndone(rows) == len(rows) else NOT_DONE
        shown = _shown(ctx, run.go_report)
    report = mk('schema generated_at status rows shown summary_zh', SCHEMA, datetime.now(timezone.utc).isoformat(timespec='seconds'), overall, rows, shown,
        (_summary_en if en else _summary_zh)(rows, overall, shown))
    import modops_ready
    world = _object(p / 'modops-world.json')
    if geq((go := (run.go_report or {})), 'result', 'VERIFY_PASS'):
        go['state_hash'] = gstr(world, 'state_hash')
    upd_k(report, 'go_started inputs ready', run.started, _try_call(lambda: modops_ready.inputs(ctx), {}),
        (rdy_d := modops_ready.gate(ctx, done=report, verify=go)))
    if gfl(rdy_d, 'ready') and gseq(rdy_d, 'blockers') and veq(report, 'status', DONE):
        report['status'] = 'BLOCKED'
    report['summary_zh'] += jn(modops_ready.gate_lines(rdy_d)) + '\n'
    if write:
        write_json(p / OUT_NAME, report, indent=2, sort_keys=False)
        (p / 'modops-report.txt').write_text(jn([report['summary_zh'], *(__import__('modops_tour').report(tour_doc, 'en' if en else 'zh')
            if gt_l((tour_doc := _object(p / 'modops-tour.json')), 'stops') else gseq(tour_doc, 'report'))]), encoding='utf-8-sig')
        if overall == DONE:
            write_json(p / PAPYRUS_ACCEPTED, {'signatures': sorted({*gseq(_object(p / PAPYRUS_ACCEPTED), 'signatures'),
                *_papyrus_seen(sub2(world['log_gates'], 'e4', 'papyrus'))})})
    return report
