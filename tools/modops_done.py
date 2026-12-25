"""E9: the done report. Reads the reports that go already writes and decides DONE or NOT_DONE."""
from __future__ import annotations
from modops_stability import _try
import math, os, re
from datetime import datetime, timezone
from pathlib import Path
from modops_shared import _err, _unverified, active_plugins_list, enabled_mods, read_json, write_json
SCHEMA, DONE, NOT_DONE, MISSING = "modops.done.v1", "DONE", "NOT_DONE", "MISSING"
OUT_NAME, PAPYRUS_ACCEPTED = "modops-done.json", "modops-papyrus-accepted.json"
PAPYRUS_LOOP, PAPYRUS_NEW = 300, 10  # four live runs: 20 kinds each, none of them new, the loudest 73 times in 10 minutes
FINALSCAN, FINALSCAN_SCHEMA = "modops-finalscan.json", "modops.finalscan.v1"
CONFLICT_PATCH_DIR, CONFLICT_RECEIPT = "ModOps - Conflict Patch", ".modops-generate.json"
PGPATCHER_RECEIPT = Path("PGPatcher Output") / ".modops-generate.json"
REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST_FILES = ("config/log-gate-allowlists.json", "config/texture-qa-allowlist.json")
OPTIONAL_ALLOWLIST_FILES = ("config/final-english-allowlist.json", "config/quick-auto-clean.json")
BODY_STATUSES, OWNERSHIP_REPORT, AUTOGEN_REPORT = ("CURRENT", "GENERATED"), "modops-generator-ownership.json", "modops-autogen.json"
EASYNPC_OK, SKSE_OK = ("CURRENT", "DISABLED"), ("LOADED", "HEADER_OK")
EASYNPC_WARN = {"REJECTED": "這組外掛之前產生失敗；外掛組合改變或上述原因排除後會自動重試", "TOOL_MISSING": "輸出維持停用；安裝 EasyNPC 後會自動產生"}
CRITICAL_ROWS, STALE, SLACK = ("generators", "loot", "skse_dlls", "refcount", "masters", "purple"), "舊報告", 2.0
WORDS_ZH, LOG_ZH, SCAN_ZH = (read_json(REPO_ROOT / "config" / "ready-messages.json")[k] for k in ("words", "logs", "scan"))
def _zh(status, why=""):
    """A status or reason id in Chinese; the id stays in brackets."""
    text = "".join("：" + zh for end, zh in LOG_ZH.items() if str(why).endswith(end))
    return WORDS_ZH.get(str(status), "狀態") + text + f"（{why or status}）" * (status != "PASS")
class _Unreadable:
    def __init__(self, error): self.error = "無法讀取：" + error
def _read(path: Path):
    if not path.is_file(): return None
    try: return read_json(path)
    except (OSError, ValueError) as exc: return _Unreadable(_err(exc))
def _object(path): return d if isinstance(d := _read(path), dict) else {}
def _row(rid, criterion, status, evidence, reason=""): return {"id": rid, "criterion": criterion, "status": status, "evidence": evidence, "reason": reason}
def _gate(rid, crit, ev, checks, ok_reason):
    for cond, st, msg in checks:
        if cond: return _row(rid, crit, st, ev, msg)
    return _row(rid, crit, DONE, ev, ok_reason)
def _profile(ctx) -> Path: return Path(ctx.profile_dir)
def _mtime(path: Path):
    return _try(lambda: os.path.getmtime(path), None, OSError)
def _epoch(value):
    if value is None or isinstance(value, bool): return None
    if isinstance(value, (int, float)): return float(value) if math.isfinite(value) else None
    if not isinstance(value, datetime):
        try: value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError: return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp()
class _Run:
    def __init__(self, ctx, go_report, go_started, pipeline_started=None, from_go=False):
        self.ctx = ctx
        self.go_report = go_report if isinstance(go_report, dict) else None
        self.started = _epoch(go_started if go_started is not None else getattr(ctx, "_go_started", None))
        p = _epoch(pipeline_started)
        self.pipeline_started, self.from_go = self.started if p is None else p, from_go
    def stale(self, path: Path, anchor="go"):
        start = self.pipeline_started if anchor == "pipeline" else self.started
        return False if start is None else ((stamp := _mtime(path)) is None or stamp < start - SLACK)
def _fresh_read(run: _Run, rid, criterion, name, evidence=None, anchor="go"):
    path, ev = _profile(run.ctx) / name, evidence or name
    data = _read(path)
    if data is None: return None, _row(rid, criterion, MISSING, ev, f"缺少 {name}")
    if isinstance(data, _Unreadable): return None, _row(rid, criterion, NOT_DONE, ev, f"{name} {data.error}")
    if run.stale(path, anchor): return None, _row(rid, criterion, NOT_DONE, ev, f"{STALE}：{name} 比這次執行更早")
    return (None, _row(rid, criterion, NOT_DONE, ev, f'{name} 格式錯誤')) if not isinstance(data, dict) else (data, None)
def _try_call(fn, default=None):
    return _try(lambda: fn(), default, Exception)
def _current_lod_fingerprint(ctx): return _try_call(lambda: __import__("modops_autogen").lod_fingerprint(ctx))
def _current_body_fingerprints(ctx): return _try_call(lambda: (m := __import__("modops")).body_receipt_fingerprints(ctx, m.load_json(ctx.catalogue)))
def _current_grass_fingerprint(ctx): return _try_call(lambda: __import__("modops_ngio").fingerprint(ctx))
def _grass_cache_status(ctx): return _try_call(lambda: __import__("modops_stability").grass_precache(ctx, execute=False).get("status"))
def _cs_dry_run(ctx):
    try: return __import__("modops_stability").tune(ctx, dry_run=True)
    except Exception as exc: return _err(exc)
def _catalogue(ctx): return d if isinstance(d := _try_call(lambda: (m := __import__("modops")).load_json(ctx.catalogue)), dict) else {}
VERIFY_CRIT = "verify PASS on the finished install"
def _check_verify(run: _Run):
    ctx, ev = run.ctx, "go report (in memory) or modops-verify.json"
    data = run.go_report if run.go_report is not None else getattr(ctx, "_go_report", None)
    if not isinstance(data, dict):
        data, bad = _fresh_read(run, "verify", VERIFY_CRIT, "modops-verify.json", ev)
        if bad: return _row("verify", VERIFY_CRIT, MISSING, ev, "沒有這次執行的報告，也缺少 modops-verify.json") if bad["status"] == MISSING else bad
    if (res := _gate("verify", VERIFY_CRIT, ev, (
        (data.get("mode") != "VERIFY", NOT_DONE, f"執行模式是 {data.get('mode')}，需要 VERIFY"),
        (data.get("result") != "VERIFY_PASS", NOT_DONE, _zh(data.get("result"))),
        (bool(data.get("post_verify_failure")), NOT_DONE, f"驗證後的檢查失敗：{data.get('post_verify_failure')}"),
        (str(data.get("new_game_e3") or "") == "FAIL", NOT_DONE, "新遊戲測試失敗（new_game_e3 FAIL）"),
    ), ""))["status"] != DONE: return res
    return _row("verify", VERIFY_CRIT, DONE, ev, "驗證通過" + (f"（沿用 {str(data['reused_from'])[:10]} 的測試，內容沒有變動）" if data.get("reused_from") else ""))
def _check_lod(run: _Run):
    ctx, ev, crit = run.ctx, "modops-lod-run.json", "LOD CURRENT with the current fingerprint and the post-LOD gates PASS"
    if (data := _read(_profile(ctx) / ev)) is None or isinstance(data, _Unreadable): return _row("lod", crit, MISSING if data is None else NOT_DONE, ev, "缺少 modops-lod-run.json" if data is None else data.error)
    if not isinstance(data, dict) or data.get("status") != "CURRENT": return _row("lod", crit, NOT_DONE, ev, _zh(data.get("status") if isinstance(data, dict) else data))
    if (now := _current_lod_fingerprint(ctx)) is None: return _row("lod", crit, MISSING, ev, "無法計算目前的 LOD 輸入")
    if data.get("fingerprint") != now: return _row("lod", crit, NOT_DONE, ev, "遠景用到的世界資料改過，LOD 需要重建")
    auto, ev = _read(_profile(ctx) / "modops-lod-auto.json"), ev + "; modops-lod-auto.json"
    if not isinstance(auto, dict): return _row("lod", crit, MISSING if auto is None else NOT_DONE, ev, "modops-lod-auto.json 缺少或無法讀取")
    if auto.get("status") != "CURRENT" or auto.get("input_fingerprint") != now: return _row("lod", crit, NOT_DONE, ev, f"LOD 產生流程沒有完成，或屬於另一組輸入（{auto.get('status')}）")
    if _try(lambda: (_profile(ctx) / __import__("modops_autogen").PENDING_LOD_FILE).exists(), False, Exception): return _row("lod", crit, NOT_DONE, ev, "新產生的 LOD 還沒通過遊戲驗證（pending）")
    gates, ev = _read(_profile(ctx) / "modops-lod-gates.json"), ev + "; modops-lod-gates.json"
    if not isinstance(gates, dict): return _row("lod", crit, MISSING if gates is None else NOT_DONE, ev, "沒有 LOD 重建後的檢查紀錄")
    return _row('lod', crit, NOT_DONE, ev, f"LOD 重建後的檢查：{_zh(gates.get('status'))}{'、'.join(str(p) for p in (gates.get('problems') or [])[:3])}") if gates.get('fingerprint') != now or gates.get('status') != 'PASS' else _row('lod', crit, DONE, ev, 'LOD 是最新的，重建後的檢查通過')
def grass_off(ctx):
    """This list has no grass cache by design: the switch is off, or no mod reads one (the small base list)."""
    return not (_catalogue(ctx).get("scale") or {}).get("grass_precache", True) or not __import__("modops_stability")._find_config(ctx, "SKSE/Plugins/NGIO-NG.dll")
def _check_grass(run: _Run):
    ctx, crit = run.ctx, "grass cache ready and loaded now (live status; receipt fingerprint bound)"
    ev = "modops-grass-auto.json fingerprint; grass_precache(execute=False) status"
    state, receipt = _read(_profile(ctx) / "modops-grass-auto.json"), ""
    if isinstance(state, dict) and state.get("status") == "DONE":
        now = _current_grass_fingerprint(ctx)
        receipt = "產生紀錄與目前的輸入相符" if now is not None and state.get("fingerprint") == now else "產生紀錄屬於另一組輸入"
    if (status := _grass_cache_status(ctx)) is None: return _row("grass", crit, MISSING, ev, "無法讀取草地快取狀態" + (f"；{receipt}" if receipt else ""))
    if status == "NEEDS_PRECACHE" and _try(lambda: grass_off(ctx), False, Exception): return _row("grass", crit, DONE, ev, "這份清單不用草地快取")
    ready = _try(lambda: __import__('modops_autogen').GRASS_READY, ('PASS', 'ALREADY_DONE', 'PREGENERATED', 'CACHE_CLAIMED', 'VERIFIED'), Exception)
    return _row("grass", crit, DONE if status in ready else NOT_DONE, ev, ("可以使用" if status in ready else _zh(status)) + (f"；{receipt}" if receipt else ""))
def _check_status_field(run: _Run, rid, crit, filename, field="status", anchor="pipeline", key=None):
    data, bad = _fresh_read(run, rid, crit, filename, anchor=anchor)
    if bad: return bad
    src = data if key is None else data.get(key)
    val = src.get(field) if isinstance(src, dict) else None
    return _row(rid, crit, MISSING, filename, f"{filename} 沒有 {key or field}：這次沒有做到這一項") if val is None else _row(rid, crit, DONE if val == "PASS" else NOT_DONE, filename, _zh(val))
def _check_world_block(run: _Run, rid, criterion, key):
    row = _check_status_field(run, rid, criterion, "modops-world.json", anchor="go", key=key)
    return {**row, "warning": "畫面沒有經過判讀"} if key is None and _object(_profile(run.ctx) / "modops-world.json").get("vision_mode") else row
def _check_log_gate(run: _Run, rid, criterion, gate_name, extra=None):
    ev = "modops-world.json log_gates.e4"
    world, bad = _fresh_read(run, rid, criterion, "modops-world.json", ev)
    if bad: return bad
    e4 = (world.get("log_gates") or {}).get("e4") if isinstance(world.get("log_gates"), dict) else None
    if not isinstance(e4, dict): return _row(rid, criterion, MISSING, ev, "這次沒有檢查遊戲日誌（log_gates.e4）")
    row = e4.get(gate_name)
    if not isinstance(row, dict) or row.get("status") is None: return _row(rid, criterion, MISSING, ev, f"沒有 {gate_name} 的檢查結果")
    if row["status"] != "PASS": return _row(rid, criterion, NOT_DONE, ev, _zh(row["status"], row.get("reason") or ""))
    bad, warning = extra(run, row) if extra is not None else ("", "")
    return {**_row(rid, criterion, NOT_DONE if bad else DONE, ev, bad or "通過"), **({"warning": warning} if warning else {})}
def _check_trp_gate(run: _Run):
    rid, crit, ev = "log_trp", "TheosRenderPipeline.log gate PASS (or N/A when disabled)", "modops-world.json log_gates.e4"
    world, bad = _fresh_read(run, rid, crit, "modops-world.json", ev)
    if bad: return bad
    e4 = (world.get("log_gates") or {}).get("e4") if isinstance(world.get("log_gates"), dict) else None
    if not isinstance(e4, dict): return _row(rid, crit, MISSING, ev, "這次沒有檢查遊戲日誌（log_gates.e4）")
    if (row := e4.get("trp")) is None:
        on = _try_call(lambda: "theosrenderpipeline.dll" in __import__("modops_loggates").enabled_plugin_dlls(run.ctx), False)
        return _row(rid, crit, MISSING, ev, "沒有 trp 的檢查結果") if on else _row(rid, crit, DONE, ev, "未啟用")
    if not isinstance(row, dict) or (st := row.get("status")) is None: return _row(rid, crit, MISSING, ev, "沒有 trp 的檢查結果")
    return _row(rid, crit, DONE if st in ("PASS", "N/A") else NOT_DONE, ev, ("通過" if st == "PASS" else "未啟用") if st in ("PASS", "N/A") else _zh(st, row.get("reason") or ""))
def _papyrus_seen(row): return {*row.get("signatures", ()), *(f"missing script {n}" for n in row.get("unbound_scripts") or ())}
def _papyrus_extra(run, row):
    if row.get("blocking_stack_blocks") is None or "signatures" not in row: return "日誌檢查結果不完整", ""
    if row["blocking_stack_blocks"]: return f"{row['blocking_stack_blocks']} 個指令碼卡住或 QA 指令碼出錯", ""
    seen, known = _papyrus_seen(row), _object(_profile(run.ctx) / PAPYRUS_ACCEPTED)
    new = sorted(seen - set(known["signatures"])) if "signatures" in known else []  # no accepted run yet: this one becomes the baseline
    count, loudest = row.get("loudest") or (0, "")
    if count > PAPYRUS_LOOP: return f"同一種指令碼錯誤重複了 {count} 次：{loudest}", ""
    text = f"{len(row.get('unbound_scripts') or ())} 個指令碼檔不存在，另有 {len(row['signatures'])} 種模組指令碼錯誤，例如：" + "；".join(sorted(seen)[:2]) if seen else ""
    fresh = f"比上次通過的執行多了 {len(new)} 種指令碼錯誤：" + "；".join(new[:3]) if new else ""
    return (fresh, text) if len(new) > PAPYRUS_NEW else ("", "；".join(filter(None, (fresh, text))))  # single errors are normal with many mods: shown, then known
def _check_subblocks(run: _Run, rid, crit, filename, ev, keys, ok_msg, *, parent=None, require_top_pass=False, crash_check=False):
    data, bad = _fresh_read(run, rid, crit, filename, ev)
    if bad: return bad
    if require_top_pass and data.get("status") != "PASS": return _row(rid, crit, NOT_DONE, ev, _zh(data.get("status")))
    src = data if parent is None else data.get(parent)
    if not isinstance(src, dict): return _row(rid, crit, MISSING, ev, f"這次沒有進到遊戲世界，沒有做這一項（{parent}）")
    for k in keys:
        blk = src.get(k)
        if not isinstance(blk, dict) or blk.get("status") is None: return _row(rid, crit, MISSING, ev, f"沒有 {k} 的結果")
        if blk.get("status") != "PASS" or (crash_check and blk.get("crash_log")): return _row(rid, crit, NOT_DONE, ev, f"{k}：{_zh(blk.get('status'))}")
    return _row(rid, crit, DONE, ev, ok_msg)
def _check_visits(run: _Run): return _check_subblocks(run, "visits", "Whiterun and dungeon visits with no crash log", "modops-world.json", "modops-world.json visits", ("whiterun", "dungeon"), "白漫城與地城都通過，沒有當機紀錄", parent="visits", crash_check=True)
def _check_generators(run: _Run):
    crit = "EasyNPC not FAILED and every generator output won by its own generator"
    own, bad = _fresh_read(run, "generators", crit, OWNERSHIP_REPORT, anchor="pipeline")
    if bad: return bad
    if not isinstance(problems := own.get("problems"), list): return _row("generators", crit, MISSING, OWNERSHIP_REPORT, "沒有輸出歸屬的檢查結果")
    if problems: return _row("generators", crit, NOT_DONE, OWNERSHIP_REPORT, "產生器的輸出被其他檔案改動：" + "；".join(map(str, problems[:3])))
    auto, bad = _fresh_read(run, "generators", crit, AUTOGEN_REPORT, anchor="pipeline")
    if bad: return bad
    if auto.get("error"): return _row("generators", crit, NOT_DONE, AUTOGEN_REPORT, "EasyNPC 執行失敗：" + str(auto["error"]))
    enabled = (_catalogue(run.ctx).get("easynpc_generation") or {}).get("enabled")
    if (easynpc := auto.get("easynpc")) is None:
        return _row("generators", crit, MISSING, AUTOGEN_REPORT, "EasyNPC 已啟用但沒有執行紀錄") if enabled else _row("generators", crit, DONE, OWNERSHIP_REPORT, "輸出歸屬正確；EasyNPC 未啟用")
    status = easynpc.get("status") if isinstance(easynpc, dict) else easynpc
    why = (easynpc.get("error") or easynpc.get("reason") or easynpc.get("note")) if isinstance(easynpc, dict) else None
    detail, warn = f"EasyNPC {status}" + (f": {why}" if why else ""), EASYNPC_WARN.get(status)
    if status not in EASYNPC_OK and (not warn or (status == "TOOL_MISSING" and enabled)): return _row("generators", crit, NOT_DONE, AUTOGEN_REPORT, detail)
    row = _row("generators", crit, DONE, AUTOGEN_REPORT, f"輸出歸屬正確；EasyNPC {_zh(status)}" + ("，輸出停用中，不影響遊玩" if warn else ""))
    return {**row, "warning": f"{detail}; {warn}"} if warn else row
def _check_skse_dlls(run: _Run):
    crit, ev = "every enabled SKSE DLL loaded or its header declares the installed runtime", "modops-skse-scan.json"
    data, bad = _fresh_read(run, "skse_dlls", crit, ev, anchor="pipeline")
    if bad: return bad
    if not isinstance(dlls := data.get("dlls"), list): return _row("skse_dlls", crit, MISSING, ev, "沒有 DLL 清單")
    if data.get("unreadable_mods"): return _row("skse_dlls", crit, NOT_DONE, ev, "有模組無法讀取（UNVERIFIED_UNREADABLE）：" + ", ".join(str(m.get("name") if isinstance(m, dict) else m) for m in data["unreadable_mods"][:5]))
    open_rows = ["格式錯誤的資料列" if not isinstance(r, dict) else f"{r.get('mod')}: {r.get('dll')} {r.get('status')}" for r in dlls if not isinstance(r, dict) or ((r.get("effective") or r.get("winner") is None) and r.get("status") not in SKSE_OK and not _no_plugin(r))]
    return _row("skse_dlls", crit, NOT_DONE, ev, "不相容或無法證明相容：" + "；".join(open_rows[:5]) + (f"（另有 {len(open_rows) - 5} 個）" if len(open_rows) > 5 else "")) if open_rows else _row("skse_dlls", crit, DONE, ev, f"{sum(r.get('status') in SKSE_OK for r in dlls)} 個 SKSE 外掛都相容" + (f"；{idle} 個 DLL 不是 SKSE 外掛，不算在內" if (idle := sum(map(_no_plugin, dlls))) else ""))
def _no_plugin(r): return r.get("status") == "NON_PLUGIN" or r.get("status") == "UNKNOWN" and bool((r.get("header") or {}).get("skse_exports_absent"))
def _check_skse_inactive(run: _Run):  # never stops the launch: such a DLL is harmless, its mod just does nothing
    crit, rid = "every enabled SKSE mod really runs: no DLL without version data on its own, no plugin that says it stays disabled", "skse_inactive"
    row, scan = _check_log_gate(run, rid, crit, "skse_inactive"), _object(_profile(run.ctx) / "modops-skse-scan.json").get("dlls")
    world = _object(_profile(run.ctx) / "modops-world.json").get("log_gates") or {}
    if row["status"] == MISSING or STALE in row["reason"] or not world.get("e4"): return row
    if not isinstance(scan, list): return _row(rid, crit, MISSING, "modops-skse-scan.json", "沒有 DLL 清單")
    dlls = [r for r in scan if isinstance(r, dict) and r.get("effective")]
    works = {r.get("mod") for r in dlls if r.get("status") in SKSE_OK}
    idle = [f"{r.get('mod')} 的 {r.get('dll')} 不是 SKSE 外掛" for r in dlls if _no_plugin(r) and r.get("mod") not in works] + [f"{Path(x['log']).stem} 自己停用：{x['line']}" for x in world["e4"]["skse_inactive"].get("inactive") or ()]
    dead = (world.get("rule_triage") or {}).get("dead_inis")
    return {**_row(rid, crit, NOT_DONE if idle else row["status"], row["evidence"], "；".join(idle[:5]) or row["reason"]), **({"warning": "規則檔的每一條規則都失效：" + "；".join(dead)} if dead else {})}
def _check_refcount(run: _Run):
    from modops_refcount import FAIL_THRESHOLD
    crit, ev = f"placed references (spec_count) below {FAIL_THRESHOLD}, every active plugin counted", "modops-refcount.json"
    data, bad = _fresh_read(run, "refcount", crit, ev, anchor="pipeline")
    if bad: return bad
    spec, uncounted = data.get("spec_count"), len(data.get("missing") or []) + len(data.get("unreadable") or [])
    return _gate("refcount", crit, ev, ((bool(data.get("error")), NOT_DONE, f"計算失敗：{data.get('error')}"), (not isinstance(spec, int) or isinstance(spec, bool), MISSING, "沒有 spec_count"), (bool(uncounted), NOT_DONE, f"{uncounted} 個啟用的外掛沒有算到"), ((isinstance(spec, int) and not isinstance(spec, bool) and spec >= FAIL_THRESHOLD) or data.get("status") == "FAIL", NOT_DONE, f"放置參照 {spec}，超過上限 {FAIL_THRESHOLD}")), f"放置參照 {spec}，上限 {FAIL_THRESHOLD}")
def _check_masters(run: _Run):
    crit, ev = "no plugin of the load order lost to a missing master", "modops-masters.json"
    data, bad = _fresh_read(run, "masters", crit, ev, anchor="pipeline")
    if bad: return bad
    if not isinstance(lost := data.get("missing_masters"), list): return _row("masters", crit, MISSING, ev, "沒有主檔檢查結果")
    return _row("masters", crit, NOT_DONE, ev, f"{len(lost)} 個外掛因此停用：" + "；".join(f"{x.get('plugin')} 需要 {', '.join(x.get('missing') or [])}" if isinstance(x, dict) else str(x) for x in lost[:5])) if lost else _row("masters", crit, DONE, ev, "每個外掛的主檔都在")
_CRITICAL_CHECKS = (_check_generators, lambda r: _check_status_field(r, "loot", "LOOT PASS (FALLBACK is NOT_DONE)", "modops-loot.json"), _check_skse_dlls, _check_refcount, _check_masters, lambda r: _check_status_field(r, "purple", "purple gate PASS", "modops-textures.json", field="purple_gate"),)
def critical_rows(ctx, *, go_started=None, pipeline_started=None):
    run = _Run(ctx, None, go_started, pipeline_started, True)
    return [check(run) for check in _CRITICAL_CHECKS]
def critical_open(report): return [r for r in (report.get("rows") if isinstance(report, dict) else None) or () if r.get("id") in CRITICAL_ROWS and r.get("status") != DONE]
def _check_english(run: _Run):
    crit = "English and Japanese final-winner scan 0, raw $ keys 0, translation files clean"
    data, bad = _fresh_read(run, "english_scan", crit, FINALSCAN)
    if bad: return bad
    if data.get("ok") is False and data.get("error"): return _row("english_scan", crit, NOT_DONE, FINALSCAN, "最終掃描失敗：" + str(data.get("error")))
    if data.get("schema") != FINALSCAN_SCHEMA or not isinstance(counts := data.get("counts"), dict): return _row("english_scan", crit, MISSING, FINALSCAN, "掃描結果不完整")
    needed = ("raw_keys", "translation_file_problems") if data.get("lang") == "en" else ("english_left", "japanese_left", "raw_keys", "translation_file_problems")
    absent = [k for k in needed if counts.get(k) is None]
    if absent or data.get("ok") is None: return _row("english_scan", crit, MISSING, FINALSCAN, "掃描結果缺少 " + "、".join(absent or ["ok"]))
    shown = "、".join(f"{SCAN_ZH[k]} {counts.get(k)}" for k in needed)
    if data.get("ok") is not True or any(counts.get(k) != 0 for k in needed): return _row("english_scan", crit, NOT_DONE, FINALSCAN, shown)
    return _row('english_scan', crit, NOT_DONE, FINALSCAN, f"例外清單有 {counts.get('allowlist_problems')} 個問題") if (counts.get('allowlist_problems') or 0) != 0 else _row('english_scan', crit, DONE, FINALSCAN, shown)
def _active_plugins(ctx):
    return None if not (_profile(ctx) / 'plugins.txt').is_file() else _try(lambda: {p.casefold() for p in active_plugins_list(_profile(ctx))}, None, OSError)
def _conflict_binding(run: _Run, receipt):
    if (plugins := [p for p in (receipt.get("plugins") or []) if isinstance(p, str)] if isinstance(receipt, dict) else []):
        if (active := _active_plugins(run.ctx)) is None: return "plugins.txt 無法讀取，不知道衝突補丁有沒有啟用"
        if (off := [p for p in plugins if p.casefold() not in active]): return "衝突補丁沒有啟用：" + ", ".join(off[:3])
    if isinstance(info := run.go_report.get("conflict_patch") if run.go_report else None, dict):
        if info.get("status") not in ("CURRENT", "GENERATED", "EMPTY", "DISABLED"): return f"這次產生衝突補丁：{_zh(info.get('status'))}"
        if info.get("fingerprint") != receipt.get("fingerprint"): return "衝突補丁不是這次執行確認過的那一份"
    return ""
def _check_conflict(run: _Run):
    ctx, crit = run.ctx, "conflict-patch classification invariant (VMAD_FIX included)"
    ev = f"{CONFLICT_PATCH_DIR}/{CONFLICT_RECEIPT} summary; modops-conflict-report.json"
    receipt = _read(receipt_path := Path(ctx.mo2) / "mods" / CONFLICT_PATCH_DIR / CONFLICT_RECEIPT)
    if receipt is None or isinstance(receipt, _Unreadable): return _row("conflict_patch", crit, MISSING if receipt is None else NOT_DONE, ev, "沒有衝突補丁的紀錄" if receipt is None else receipt.error)
    summary = receipt.get("summary") if isinstance(receipt, dict) else None
    if not isinstance(summary, dict) or "invariant_ok" not in summary: return _row("conflict_patch", crit, MISSING, ev, "衝突補丁的紀錄不完整（invariant_ok）")
    errors = summary.get("errors")
    if summary.get("invariant_ok") is not True or errors or summary.get("classes_sum") != summary.get("conflict_records"): return _row("conflict_patch", crit, NOT_DONE, ev, f"分類數量對不上：錯誤 {len(errors or [])}，已分類 {summary.get('classes_sum')}，衝突 {summary.get('conflict_records')}")
    if (bound := _conflict_binding(run, receipt)): return _row("conflict_patch", crit, NOT_DONE, ev, bound)
    if isinstance(vmad_fix := summary.get("vmad_fix"), dict) and vmad_fix.get("invariant") is not True: return _row("conflict_patch", crit, NOT_DONE, ev, f"指令碼屬性修正（VMAD_FIX）沒有全部套用，略過 {vmad_fix.get('skipped')}")
    report = _read(report_path := _profile(ctx) / "modops-conflict-report.json")
    if isinstance(report, _Unreadable): return _row("conflict_patch", crit, NOT_DONE, ev, report.error)
    if isinstance(report, dict) and (_mtime(report_path) or 0) >= (_mtime(receipt_path) or 0):
        totals, cls_ = report.get("totals") or {}, report.get("classification") or {}
        vmad = totals.get("VMAD_FIX") or {}
        if not (totals.get("invariant") is True and cls_.get("ok") is True and vmad.get("invariant") is True): return _row("conflict_patch", crit, NOT_DONE, ev, "衝突報告的數量對不上（modops-conflict-report.json）")
    if not isinstance(vmad_fix, dict) and not isinstance(report, dict): return _row("conflict_patch", crit, MISSING, ev, "沒有指令碼屬性修正（VMAD_FIX）的紀錄")
    left = sum(u.values()) if isinstance(u := summary.get("unpatched"), dict) else (summary.get("classes") or {}).get("NEEDS_PATCH")
    return {**_row("conflict_patch", crit, DONE, ev, "所有衝突都已分類"), **({"warning": f"還有 {left} 筆衝突沒有補丁，後載入的模組會蓋掉前面的修改"} if left else {})}
def _check_bodyslide(run: _Run):
    ctx, crit = run.ctx, "BodySlide CURRENT or GENERATED, and PGPatcher body_inputs equal the BodySlide fingerprints"
    ev = "modops-e5.json merge_status; PGPatcher Output/.modops-generate.json body_inputs"
    e5, bad = _fresh_read(run, "bodyslide", crit, "modops-e5.json", ev, anchor="pipeline")
    if bad: return bad
    receipt, merge = _read(Path(ctx.mo2) / "mods" / PGPATCHER_RECEIPT), e5.get("merge_status")
    now = _current_body_fingerprints(ctx) if isinstance(receipt, dict) and merge in BODY_STATUSES else None
    have = receipt.get("body_inputs") if isinstance(receipt, dict) else None
    return _gate("bodyslide", crit, ev, ((receipt is None, MISSING, "沒有 PGPatcher 的紀錄"), (isinstance(receipt, _Unreadable) or not isinstance(receipt, dict), NOT_DONE, "PGPatcher 的紀錄無法讀取"), (merge not in BODY_STATUSES, NOT_DONE, f"BodySlide：{_zh(merge)}"), (now is None, MISSING, "無法計算目前的 BodySlide 輸入"), (have is None, MISSING, "PGPatcher 的紀錄沒有 body_inputs"), (not have and not now, NOT_DONE, "兩邊的 body_inputs 都是空的，沒有比對到東西"), (have != now, NOT_DONE, "PGPatcher 用的不是目前的 BodySlide 輸出"),), f"BodySlide {_zh(merge)}，PGPatcher 用的是同一份")
def _check_xpmsse(run: _Run):
    crit, ev = "XPMSSE skeleton wins (E5)", "modops-e5.json winners"
    e5, bad = _fresh_read(run, "xpmsse", crit, "modops-e5.json", ev, anchor="pipeline")
    if bad: return bad
    winners = e5.get("winners") or {}
    skeleton = winners.get("skeleton")
    return _gate("xpmsse", crit, ev, ((winners.get("status") is None or skeleton is None, MISSING, "沒有骨架的檢查結果"), (winners.get("status") != "PASS" or not skeleton, NOT_DONE, f"骨架被其他模組蓋掉（{winners.get('status')}，{len(skeleton or ())} 個檔案）"),), "使用的骨架都正確")
def _check_deleted_records(run: _Run):
    crit, ev = "no winning deleted navmesh outside the official game plugins (F11)", "modops-deleted-records.json"
    data, bad = _fresh_read(run, "deleted_records", crit, ev, anchor="pipeline")
    if bad: return bad
    if (status := data.get("status")) is None: return _row("deleted_records", crit, MISSING, ev, "沒有檢查結果")
    nav = data.get("navmesh") if isinstance(data.get("navmesh"), dict) else {}
    shown = f"被刪除的導航網格 {len(nav.get('winning_deleted') or [])}（官方檔案 {len(nav.get('official_winning_deleted') or [])}），被刪除的物件 {(data.get('udr') or {}).get('winning')}"
    return _row("deleted_records", crit, DONE if status in ("PASS", "WARN") else NOT_DONE, ev, shown)
def _check_cs(run: _Run):
    crit, ev, result = "Community Shaders comparison equal (E6b, tune dry run)", "modops_stability.tune(dry_run=True)", _cs_dry_run(run.ctx)
    if isinstance(result, str): return _row("cs", crit, NOT_DONE, ev, f"無法比對設定：{result}")
    if not isinstance(result, dict) or not isinstance(result.get("changes"), list): return _row("cs", crit, MISSING, ev, "無法比對設定")
    absent = [str(n) for n in (result.get("notes") or []) if any(s in str(n) for s in ("SettingsUser.json not found", "Upscaling settings missing", "display refresh unknown"))]
    cs_changes = [c for c in result["changes"] if isinstance(c, dict) and str(c.get("file", "")).replace("\\", "/").endswith("SettingsUser.json")]
    return _gate("cs", crit, ev, ((bool(absent), NOT_DONE, f"缺少 Community Shaders 設定：{absent[0]}" if absent else ""), (bool(cs_changes), NOT_DONE, f"{len(cs_changes)} 個 Community Shaders 設定不同")), "設定與調校值相同")
def _check_newgame(run: _Run): return _check_subblocks(run, "newgame_e3", "new game through Alternate Perspective, save, reload, co-save gates (E3)", "modops-newgame-e3.json", "modops-newgame-e3.json", ("cosave", "reload_cosave", "cosave_log"), "新遊戲、存檔與讀檔都通過", require_top_pass=True)
def _rules(name, ctx): return fn(ctx) if (fn := getattr(__import__("modops_rules"), name, None)) else None
def _check_second_go(run: _Run):
    crit, ev = "a second go would start no tool: every decision of the rule table is CURRENT for the inputs of now", "modops_rules.pending(ctx)"
    try: due = _rules("pending", run.ctx)
    except Exception as exc: return _row("second_go", crit, NOT_DONE, ev, f"無法檢查工具的輸入：{_err(exc)}")
    if due is None: return _row("second_go", crit, MISSING, ev, "規則表沒有提供判斷，無法證明")
    return _row("second_go", crit, NOT_DONE if due else DONE, "; ".join([ev, *(f"{tool}: {why}" for tool, why in due.items())]), "再執行一次還會重做：" + "、".join(due) if due else "再執行一次不會重做任何工具")
def _check_allowlists(run: _Run):
    crit = "every exception is in an allowlist file with a reason"
    files = list(ALLOWLIST_FILES) + [r for r in OPTIONAL_ALLOWLIST_FILES if (REPO_ROOT / r).is_file()]
    ev, bad, seen = ", ".join(files), [], 0
    for rel in files:
        data = _read(REPO_ROOT / rel)
        if data is None or isinstance(data, _Unreadable): return _row("allowlists", crit, MISSING if data is None else NOT_DONE, ev, f"缺少 {rel}" if data is None else f"{rel}：{data.error}")
        for entries in (v for v in (data.values() if isinstance(data, dict) else []) if isinstance(v, list)):
            for entry in entries:
                seen += 1
                if not isinstance(entry, dict): bad.append(f"{rel}：格式錯誤的例外")
                elif not str(entry.get("reason") or "").strip(): bad.append(f"{rel}: {entry.get('mod') or entry.get('script') or entry.get('plugin') or '?'}")
    return _row("allowlists", crit, NOT_DONE, ev, "沒有寫理由的例外：" + "；".join(bad[:5])) if bad else _row("allowlists", crit, DONE, ev, f"{seen} 個例外都有理由")
def _world_conflicts(ctx):
    world = (_object(Path(ctx.mo2) / "mods" / CONFLICT_PATCH_DIR / CONFLICT_RECEIPT).get("summary") or {}).get("world") or {}
    places, ground, borders = [r for r in world.get("furniture") or () if r["left"]], world.get("landscape") or (), world.get("navmesh") or ()
    names = list(dict.fromkeys(" + ".join(r.get("mods") or [r["ground_of"], *r["objects_of"][:1]]) for r in (*places, *ground, *borders)))
    return __import__("modops_ready")._say(ctx, "world_conflicts", len(places), len(ground), len(borders), ", ".join(names[:3]) + "…" * (len(names) > 3)) if names else ""
def _shown(ctx, go_report):
    pf = go_report.get("pagefile") if isinstance(go_report, dict) else None
    if pf is None and isinstance(v := _read(_profile(ctx) / "modops-verify.json"), dict): pf = v.get("pagefile")
    if pf is None:
        try: pf = __import__("modops").pagefile_report()
        except Exception as exc: pf = _unverified(type(exc).__name__)
    tiers = (_catalogue(ctx).get("scale") or {}).get("tier_status")
    menus = _object(_profile(ctx) / "modops-settings-audit.json").get("undecided_menus") or ()
    counts = _try_call(lambda: (sum(not n.casefold().endswith("_separator") for n in enabled_mods(_profile(ctx))), len(active_plugins_list(_profile(ctx)))), (None, None))
    return {"mods_enabled": counts[0], "plugins_enabled": counts[1], "undecided_menus": list(menus), "world_conflicts": _try_call(lambda: _world_conflicts(ctx), ""), "size": _object(_profile(ctx) / "modops-size.json").get("size"), "terrain_lod": _try_call(lambda: _rules("terrain_lod_stale", ctx)), "pagefile": pf, "tier_status": {"1500": "VERIFIED" if isinstance(tiers, dict) and tiers.get("1500") == "VERIFIED" else "UNVERIFIED", "gate": "REPORT_ONLY"}, "stopped_at": (go_report or {}).get("stopped_at"), "crash_relaunches": (go_report or {}).get("crash_relaunches"), "static_checks": (go_report or {}).get("static_checks"), "owner_off": [e["name"] for e in _catalogue(ctx).get("entries", ()) if e.get("owner_off")], "tool_decisions": (go_report.get("tools") if isinstance(go_report, dict) else None) or {}}
LABEL_ZH = {"verify": "遊戲測試通過", "lod": "遠景 LOD 是最新的，重建後的檢查通過", "grass": "草地快取為最新", "loot": "LOOT 排序通過", "world": "世界檢查通過", "combat": "戰鬥檢查通過", "performance": "效能檢查通過", "visits": "白漫城與地城造訪無當機紀錄", "log_papyrus": "Papyrus 日誌閘門通過", "log_d3dx9_preload": "d3dx9_42 預載閘門通過", "log_community_shaders": "Community Shaders 日誌閘門通過", "log_skse_cosave": "SKSE 存檔附屬檔日誌閘門通過", "log_trp": "Theo's Render Pipeline 日誌閘門通過", "purple": "紫色貼圖閘門通過", "english_scan": "遊戲內文字沒有殘留英文或 $ 鍵", "conflict_patch": "模組之間的衝突都已分析", "bodyslide": "BodySlide 最新且 PGPatcher 輸入相符", "xpmsse": "XPMSSE 骨架勝出", "mcm": "MCM 比對相符", "cs": "Community Shaders 設定比對相符", "newgame_e3": "新遊戲、存檔、讀檔與附屬檔閘門通過", "second_go": "再執行一次不會重做任何工具", "skse_inactive": "每個 SKSE 模組都真的在運作", "freshness": "已知本次 go 的開始時間", "allowlists": "所有例外都在附理由的白名單中", "deleted_records": "沒有模組刪掉導航網格", "generators": "工具產生的檔案都在生效，EasyNPC 沒有失敗", "skse_dlls": "啟用的 SKSE 外掛都相容 1.7.104", "refcount": "放置參照數低於 800000", "masters": "沒有外掛因缺少主檔而停用",}
STATE_ZH = {DONE: "完成", NOT_DONE: "未完成", MISSING: "缺報告"}
def _summary_zh(rows, overall, shown):
    pf, done = shown["pagefile"] or {}, sum(1 for r in rows if r["status"] == DONE)
    lines = [f"Dragon Break 完成報告：{'全部完成' if overall == DONE else '尚未完成'}（{done}/{len(rows)} 項完成）"]
    if shown.get("stopped_at"): lines.append(f"這次停在「{shown['stopped_at']}」；已完成的部分都保留，下次會接著做。")
    if mine := shown.get("owner_off"): lines.append(f"你在 MO2 關閉的 {len(mine)} 個模組維持關閉：{'、'.join(mine[:5])}" + "…" * (len(mine) > 5) + "（在 MO2 重新勾選就會恢復）")
    if odd := shown.get("static_checks"): lines.append(f"警告（不阻擋）：靜態檢查有 {len(odd)} 項要看：" + "；".join(odd[:4]) + "…" * (len(odd) > 4))
    if off := [m for x in shown.get("crash_relaunches") or () for m in x["switched_off"]]: lines.append(f"警告（不阻擋）：測試時遊戲當機，已自動關閉「{'、'.join(off)}」後重測")
    elif shown.get("crash_relaunches"): lines.append("警告（不阻擋）：測試時遊戲當機一次，看不出原因；沒有關閉任何模組，已重測")
    for r in rows:
        lines.append(f"[{STATE_ZH[r['status']]}] {LABEL_ZH.get(r['id'], r['id'])}：{r['reason'] or '無'}")
        if r.get("warning"): lines.append("  警告（不阻擋）：" + str(r["warning"]))
    lines.extend(["關鍵項目（未完成時 go 在啟動遊戲前停止並以非零結束）：" + "、".join(LABEL_ZH[rid] for rid in CRITICAL_ROWS), "記憶體提交上限（僅顯示）：" + (f"{pf['commit_limit_gb']} GB" if pf.get("commit_limit_gb") is not None else "無法讀取"),
        f"實際啟用：{shown.get('mods_enabled')} 個模組、{shown.get('plugins_enabled')} 個外掛（清單規模 {shown.get('size')}）"])
    if menus := shown.get("undecided_menus"): lines.append(f"警告（不阻擋）：{len(menus)} 個模組的設定選單還沒決定要用預設值或調整：" + "、".join(map(str, menus[:3])) + "…" * (len(menus) > 3))
    if shown.get("world_conflicts"): lines.append(shown["world_conflicts"])
    if shown.get("terrain_lod"): lines.append("警告（不阻擋）：遠景地面的 LOD 比地面貼圖舊，遠近交界處的顏色可能不同" + (f"（LOD 建於 {m[1]}，{m[3]} 張地面貼圖中有 {m[2]} 張更新）" if (m := re.search(r"(\d{4}-\d\d-\d\d)\D+(\d+) of (\d+)", shown["terrain_lod"])) else ""))
    if shown.get("tool_decisions"): lines.append("這次的工具（僅顯示）：" + "、".join(f"{t} {'略過' if rs[-1]['decision'] == 'CURRENT' else '已執行' if rs[-1]['decision'] == 'RAN' else _zh(rs[-1]['decision'])}" for t, rs in shown["tool_decisions"].items() if rs))
    return "\n".join(lines) + "\n"
def _summary_en(rows, overall, shown):  # shortcut: an open row names its receipt, not the reason; write reasons in both languages when an English owner needs them
    head = f"Dragon Break report: {'complete' if overall == DONE else 'not complete'} ({sum(r['status'] == DONE for r in rows)} of {len(rows)} done)"
    return "\n".join([head, *(f"[{r['status']}] {r['criterion']}" + f" (see {r['evidence']})" * (r["status"] != DONE) for r in rows), f"Active: {shown.get('mods_enabled')} mods, {shown.get('plugins_enabled')} plugins", *filter(None, [shown.get("world_conflicts")])]) + "\n"
def done_report(ctx, go_report=None, *, go_started=None, pipeline_started=None, from_go=False, write=True) -> dict:
    """Build the done report for ctx.profile_dir. Writes modops-done.json unless write=False."""
    run = _Run(ctx, go_report if go_report is not None else getattr(ctx, "_go_report", None), go_started, pipeline_started, from_go)
    import contextlib, modops_rules
    with getattr(modops_rules, "shared_scan", contextlib.nullcontext)(ctx):
        rows = [_check_verify(run), _check_lod(run), _check_grass(run), _check_status_field(run, "loot", "LOOT PASS (FALLBACK is NOT_DONE)", "modops-loot.json"), _check_generators(run), _check_skse_dlls(run), _check_refcount(run), _check_masters(run), *(_check_world_block(run, rid, crit, key) for rid, crit, key in (("world", "world PASS", None), ("combat", "combat PASS", "combat_qa"), ("performance", "performance PASS", "perf"))), _check_visits(run), _check_skse_inactive(run), *(_check_log_gate(run, rid, crit, gate, extra) for rid, crit, gate, extra in (("log_papyrus", "Papyrus: PASS, no script error the last accepted run did not have", "papyrus", _papyrus_extra), ("log_d3dx9_preload", "d3dx9_42 preload PASS (UNVERIFIED is NOT_DONE)", "engine_fixes_preload", None), ("log_community_shaders", "CommunityShaders.log gate PASS (UNVERIFIED is NOT_DONE)", "community_shaders", None), ("log_skse_cosave", "SKSE co-save log gate PASS", "skse_cosave", None))), _check_trp_gate(run), _check_status_field(run, "purple", "purple gate PASS", "modops-textures.json", field="purple_gate"), _check_english(run), _check_conflict(run), _check_bodyslide(run), _check_xpmsse(run), _check_status_field(run, "mcm", "MCM comparison equal (E6a)", "modops-mcm-verify.json"), _check_deleted_records(run), _check_cs(run), _check_newgame(run), _check_second_go(run), _check_allowlists(run),]
        if run.from_go: rows.append(_row("freshness", "go start time known (freshness of per-run reports)", NOT_DONE if run.started is None else DONE, "ctx._go_started", "不知道這次執行的開始時間" if run.started is None else "已知這次執行的開始時間"))
        overall, shown = DONE if all(r["status"] == DONE for r in rows) else NOT_DONE, _shown(ctx, run.go_report)
    report = {"schema": SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": overall, "rows": rows, "shown": shown, "summary_zh": (_summary_en if getattr(ctx, "lang", "zh") == "en" else _summary_zh)(rows, overall, shown)}
    import modops_ready
    known, world = (_object(_profile(ctx) / name) for name in (PAPYRUS_ACCEPTED, "modops-world.json"))
    if (go := run.go_report or {}).get("result") == "VERIFY_PASS": go["state_hash"] = world.get("state_hash") or ""  # the set the game was launched with; go writes this report to modops-verify.json next
    report.update(go_started=run.started, inputs=_try_call(lambda: modops_ready.inputs(ctx), {}), ready=modops_ready.gate(ctx, done=report, verify=go))
    report["summary_zh"] += "\n".join(modops_ready.gate_lines(report["ready"])) + "\n"
    if write:
        write_json(_profile(ctx) / OUT_NAME, report, indent=2, sort_keys=False)
        tour_doc = _object(_profile(ctx) / "modops-tour.json")
        tour_lines = __import__("modops_tour").report(tour_doc, "en" if getattr(ctx, "lang", "zh") == "en" else "zh") if isinstance(tour_doc.get("stops"), list) else (tour_doc.get("report") or ())
        (_profile(ctx) / "modops-report.txt").write_text("\n".join([report["summary_zh"], *tour_lines]), encoding="utf-8-sig")
        if overall == DONE: write_json(_profile(ctx) / PAPYRUS_ACCEPTED, {"signatures": sorted({*(known.get("signatures") or ()), *_papyrus_seen(world["log_gates"]["e4"]["papyrus"])})})
    return report
