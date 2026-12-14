"""E9: the done report. Reads the reports that go already writes and decides DONE or NOT_DONE."""
from __future__ import annotations
from modops_stability import _try
import json, math, os
from datetime import datetime, timezone
from pathlib import Path
from modops_shared import active_plugins_list, write_json
SCHEMA, DONE, NOT_DONE, MISSING = "modops.done.v1", "DONE", "NOT_DONE", "MISSING"
OUT_NAME, SECOND_GO_MARKER = "modops-done.json", "modops-second-go.json"
FINALSCAN, FINALSCAN_SCHEMA = "modops-finalscan.json", "modops.finalscan.v1"
CONFLICT_PATCH_DIR, CONFLICT_RECEIPT = "ModOps - Conflict Patch", ".modops-generate.json"
PGPATCHER_RECEIPT = Path("PGPatcher Output") / ".modops-generate.json"
REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST_FILES = ("config/log-gate-allowlists.json", "config/texture-qa-allowlist.json")
OPTIONAL_ALLOWLIST_FILES = ("config/final-english-allowlist.json", "config/quick-auto-clean.json")
BODY_STATUSES, OWNERSHIP_REPORT, AUTOGEN_REPORT = ("CURRENT", "GENERATED"), "modops-generator-ownership.json", "modops-autogen.json"
EASYNPC_OK, SKSE_OK = ("CURRENT", "DISABLED"), ("LOADED", "HEADER_OK", "NON_PLUGIN")
EASYNPC_WARN = {"REJECTED": "the same plugin set failed before and is not retried; change the plugin set (add, remove or update a mod) to allow a new EasyNPC run, or fix the cause named above", "TOOL_MISSING": "EasyNPC is not installed, so its output stays disabled; install EasyNPC to generate it",}
CRITICAL_ROWS, STALE, SLACK = ("generators", "loot", "skse_dlls", "refcount", "masters", "purple"), "STALE", 2.0
class _Unreadable:
    def __init__(self, error): self.error = error
def _read(path: Path):
    if not path.is_file(): return None
    try: return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc: return _Unreadable(f"{type(exc).__name__}: {exc}")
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
    if data is None: return None, _row(rid, criterion, MISSING, ev, f"{name} missing")
    if isinstance(data, _Unreadable): return None, _row(rid, criterion, NOT_DONE, ev, f"{name} unreadable: {data.error}")
    if run.stale(path, anchor): return None, _row(rid, criterion, NOT_DONE, ev, f"{STALE}: {name} is older than this go")
    return (None, _row(rid, criterion, NOT_DONE, ev, f'{name} is not an object')) if not isinstance(data, dict) else (data, None)
def _try_call(fn, default=None):
    return _try(lambda: fn(), default, Exception)
def _current_lod_fingerprint(ctx): return _try_call(lambda: __import__("modops_autogen").lod_fingerprint(ctx))
def _current_body_fingerprints(ctx): return _try_call(lambda: (m := __import__("modops")).body_receipt_fingerprints(ctx, m.load_json(ctx.catalogue)))
def _current_grass_fingerprint(ctx): return _try_call(lambda: __import__("modops_ngio").fingerprint(ctx))
def _grass_cache_status(ctx): return _try_call(lambda: __import__("modops_stability").grass_precache(ctx, execute=False).get("status"))
def _cs_dry_run(ctx):
    try: return __import__("modops_stability").tune(ctx, dry_run=True)
    except Exception as exc: return f"{type(exc).__name__}: {exc}"
def _catalogue(ctx): return d if isinstance(d := _try_call(lambda: (m := __import__("modops")).load_json(ctx.catalogue)), dict) else {}
VERIFY_CRIT = "verify PASS from the launch after LOD"
def _check_verify(run: _Run):
    ctx, ev = run.ctx, "go report (in memory) or modops-verify.json"
    data, source = run.go_report if run.go_report is not None else getattr(ctx, "_go_report", None), "in-memory go report"
    if not isinstance(data, dict):
        data, bad = _fresh_read(run, "verify", VERIFY_CRIT, "modops-verify.json", ev)
        if bad: return _row("verify", VERIFY_CRIT, MISSING, ev, "no go report and modops-verify.json missing") if bad["status"] == MISSING else bad
        source = "modops-verify.json"
    if (res := _gate("verify", VERIFY_CRIT, ev, (
        (data.get("mode") != "VERIFY", NOT_DONE, f"mode {data.get('mode')} (VERIFY required)"),
        (data.get("result") != "VERIFY_PASS", NOT_DONE, f"result {data.get('result')}"),
        (bool(data.get("post_verify_failure")), NOT_DONE, f"post_verify_failure {data.get('post_verify_failure')}"),
        (str(data.get("new_game_e3") or "") == "FAIL", NOT_DONE, "new_game_e3 FAIL"),
    ), ""))["status"] != DONE: return res
    lod_path = _profile(ctx) / "modops-lod-run.json"
    lod_run, first = _read(lod_path), data.get("first_verify_launch")
    if (isinstance(lod_run, dict) and bool(lod_run.get("pending")) and not run.stale(lod_path)) or first is not None:
        if not isinstance(first, dict) or data.get("first_verify_outcome") is None: return _row("verify", VERIFY_CRIT, NOT_DONE, ev, "LOD rebuilt this go but no post-LOD verify launch evidence (first_verify_launch, first_verify_outcome)")
        before, after = set(first.get("game_pids") or []), set(data.get("game_pids") or [])
        return _row('verify', VERIFY_CRIT, NOT_DONE, ev, 'final verify game_pids are empty or equal to the pre-LOD launch') if not after or after & before else _row('verify', VERIFY_CRIT, DONE, ev, f'VERIFY_PASS from a separate post-LOD launch ({source})')
    return _row("verify", VERIFY_CRIT, DONE, ev, f"VERIFY_PASS, no LOD rebuilt this go ({source})")
def _check_lod(run: _Run):
    ctx, ev, crit = run.ctx, "modops-lod-run.json", "LOD CURRENT with the current fingerprint and the post-LOD gates PASS"
    if (data := _read(_profile(ctx) / ev)) is None or isinstance(data, _Unreadable): return _row("lod", crit, MISSING if data is None else NOT_DONE, ev, "modops-lod-run.json missing" if data is None else data.error)
    if not isinstance(data, dict) or data.get("status") != "CURRENT": return _row("lod", crit, NOT_DONE, ev, f"status {data.get('status') if isinstance(data, dict) else data}")
    if (now := _current_lod_fingerprint(ctx)) is None: return _row("lod", crit, MISSING, ev, "current LOD fingerprint unavailable")
    if data.get("fingerprint") != now: return _row("lod", crit, NOT_DONE, ev, "LOD fingerprint differs from the current one")
    auto, ev = _read(_profile(ctx) / "modops-lod-auto.json"), ev + "; modops-lod-auto.json"
    if not isinstance(auto, dict): return _row("lod", crit, MISSING if auto is None else NOT_DONE, ev, "modops-lod-auto.json (chain state) missing or unreadable")
    if auto.get("status") != "CURRENT" or auto.get("input_fingerprint") != now: return _row("lod", crit, NOT_DONE, ev, f"LOD chain state {auto.get('status')} (rolled back, rejected or for another fingerprint)")
    if _try(lambda: (_profile(ctx) / __import__("modops_autogen").PENDING_LOD_FILE).exists(), False, Exception): return _row("lod", crit, NOT_DONE, ev, "a generated LOD chain is still pending (not verified)")
    gates, ev = _read(_profile(ctx) / "modops-lod-gates.json"), ev + "; modops-lod-gates.json"
    if not isinstance(gates, dict): return _row("lod", crit, MISSING if gates is None else NOT_DONE, ev, "post-LOD gates (order, placement, budgets) not recorded")
    return _row('lod', crit, NOT_DONE, ev, f"post-LOD gates {gates.get('status')} for this fingerprint: {'; '.join((str(p) for p in (gates.get('problems') or [])[:3]))}".rstrip(': ')) if gates.get('fingerprint') != now or gates.get('status') != 'PASS' else _row('lod', crit, DONE, ev, 'CURRENT, fingerprint equal, post-LOD gates PASS')
def _check_grass(run: _Run):
    ctx, crit = run.ctx, "grass cache ready and loaded now (live status; receipt fingerprint bound)"
    ev = "modops-grass-auto.json fingerprint; grass_precache(execute=False) status"
    state, receipt = _read(_profile(ctx) / "modops-grass-auto.json"), ""
    if isinstance(state, dict) and state.get("status") == "DONE":
        now = _current_grass_fingerprint(ctx)
        receipt = "DONE receipt with the current fingerprint" if now is not None and state.get("fingerprint") == now else "DONE receipt for another fingerprint"
    if (status := _grass_cache_status(ctx)) is None: return _row("grass", crit, MISSING, ev, "grass status unavailable" + (f" ({receipt})" if receipt else ""))
    ready = _try(lambda: __import__('modops_autogen').GRASS_READY, ('PASS', 'ALREADY_DONE', 'PREGENERATED', 'CACHE_CLAIMED', 'VERIFIED'), Exception)
    return _row("grass", crit, DONE if status in ready else NOT_DONE, ev, f"cache {status}" + (f"; {receipt}" if receipt else ""))
def _check_status_field(run: _Run, rid, crit, filename, field="status", anchor="pipeline", key=None):
    data, bad = _fresh_read(run, rid, crit, filename, anchor=anchor)
    if bad: return bad
    src = data if key is None else data.get(key)
    val = src.get(field) if isinstance(src, dict) else None
    return _row(rid, crit, MISSING, filename, f"{key or field} missing" + (f" in {filename}" if key else "")) if val is None else _row(rid, crit, DONE if val == "PASS" else NOT_DONE, filename, str(val))
def _check_world_block(run: _Run, rid, criterion, key): return _check_status_field(run, rid, criterion, "modops-world.json", anchor="go", key=key)
def _check_log_gate(run: _Run, rid, criterion, gate_name, extra=None):
    ev = "modops-world.json log_gates.e4"
    world, bad = _fresh_read(run, rid, criterion, "modops-world.json", ev)
    if bad: return bad
    e4 = (world.get("log_gates") or {}).get("e4") if isinstance(world.get("log_gates"), dict) else None
    if not isinstance(e4, dict): return _row(rid, criterion, MISSING, ev, "log_gates.e4 missing in modops-world.json")
    row = e4.get(gate_name)
    if not isinstance(row, dict) or row.get("status") is None: return _row(rid, criterion, MISSING, ev, f"{gate_name} missing")
    if row["status"] != "PASS": return _row(rid, criterion, NOT_DONE, ev, f"{row['status']} {row.get('reason') or ''}".strip())
    if extra is not None and not (res := extra(row))[0]: return _row(rid, criterion, NOT_DONE, ev, res[1])
    return _row(rid, criterion, DONE, ev, "PASS")
def _papyrus_extra(row):
    b = row.get("blocking_stack_blocks")
    return (False, "blocking_stack_blocks missing") if b is None else ((False, f"{b} blocking Papyrus stack dumps") if b != 0 else (True, ""))
def _check_subblocks(run: _Run, rid, crit, filename, ev, keys, ok_msg, *, parent=None, require_top_pass=False, crash_check=False):
    data, bad = _fresh_read(run, rid, crit, filename, ev)
    if bad: return bad
    if require_top_pass and data.get("status") != "PASS": return _row(rid, crit, NOT_DONE, ev, f"status {data.get('status')}")
    src = data if parent is None else data.get(parent)
    if not isinstance(src, dict): return _row(rid, crit, MISSING, ev, f"{parent} not written: world QA writes it only after an in-world COC session")
    for k in keys:
        blk = src.get(k)
        if not isinstance(blk, dict) or blk.get("status") is None: return _row(rid, crit, MISSING, ev, f"{(parent + '.') if parent else ''}{k} missing")
        if blk.get("status") != "PASS" or (crash_check and blk.get("crash_log")): return _row(rid, crit, NOT_DONE, ev, f"{(parent + '.') if parent else ''}{k} {blk.get('status')}")
    return _row(rid, crit, DONE, ev, ok_msg)
def _check_visits(run: _Run): return _check_subblocks(run, "visits", "Whiterun and dungeon visits with no crash log", "modops-world.json", "modops-world.json visits", ("whiterun", "dungeon"), "Whiterun and dungeon PASS, no crash log", parent="visits", crash_check=True)
def _check_generators(run: _Run):
    crit = "EasyNPC not FAILED and every generator output won by its own generator"
    own, bad = _fresh_read(run, "generators", crit, OWNERSHIP_REPORT, anchor="pipeline")
    if bad: return bad
    if not isinstance(problems := own.get("problems"), list): return _row("generators", crit, MISSING, OWNERSHIP_REPORT, "problems missing")
    if problems: return _row("generators", crit, NOT_DONE, OWNERSHIP_REPORT, "generator output ownership violated: " + "; ".join(map(str, problems[:3])))
    auto, bad = _fresh_read(run, "generators", crit, AUTOGEN_REPORT, anchor="pipeline")
    if bad: return bad
    if auto.get("error"): return _row("generators", crit, NOT_DONE, AUTOGEN_REPORT, "EasyNPC FAILED: " + str(auto["error"]))
    if (easynpc := auto.get("easynpc")) is None:
        return _row('generators', crit, MISSING, AUTOGEN_REPORT, 'easynpc missing although enabled') if (_catalogue(run.ctx).get('easynpc_generation') or {}).get('enabled') else _row('generators', crit, DONE, OWNERSHIP_REPORT, 'ownership PASS; EasyNPC not enabled')
    status = easynpc.get("status") if isinstance(easynpc, dict) else easynpc
    why = (easynpc.get("error") or easynpc.get("reason") or easynpc.get("note")) if isinstance(easynpc, dict) else None
    if status in EASYNPC_WARN:
        row = _row("generators", crit, DONE, AUTOGEN_REPORT, f"ownership PASS; EasyNPC {status} (output disabled, not blocking)")
        row["warning"] = f"EasyNPC {status}" + (f": {why}" if why else "") + "; " + EASYNPC_WARN[status]
        return row
    return _row('generators', crit, NOT_DONE, AUTOGEN_REPORT, f'EasyNPC {status}' + (f': {why}' if why else '')) if status not in EASYNPC_OK else _row('generators', crit, DONE, AUTOGEN_REPORT, f'ownership PASS; EasyNPC {status}')
def _check_skse_dlls(run: _Run):
    crit, ev = "every enabled SKSE DLL loaded or its header declares the installed runtime", "modops-skse-scan.json"
    data, bad = _fresh_read(run, "skse_dlls", crit, ev, anchor="pipeline")
    if bad: return bad
    if not isinstance(dlls := data.get("dlls"), list): return _row("skse_dlls", crit, MISSING, ev, "dlls missing")
    if data.get("unreadable_mods"): return _row("skse_dlls", crit, NOT_DONE, ev, "UNVERIFIED_UNREADABLE: " + ", ".join(str(m.get("name") if isinstance(m, dict) else m) for m in data["unreadable_mods"][:5]))
    open_rows = ["malformed row" if not isinstance(r, dict) else f"{r.get('mod')}: {r.get('dll')} {r.get('status')}" for r in dlls if not isinstance(r, dict) or ((r.get("effective") or r.get("winner") is None) and (st := r.get("status")) not in SKSE_OK and not (st == "UNKNOWN" and (r.get("header") or {}).get("skse_exports_absent")))]
    return _row("skse_dlls", crit, NOT_DONE, ev, "; ".join(open_rows[:5]) + (f" (+{len(open_rows) - 5} more)" if len(open_rows) > 5 else "")) if open_rows else _row("skse_dlls", crit, DONE, ev, f"{len(dlls)} DLL rows, every enabled one verified")
def _check_refcount(run: _Run):
    from modops_refcount import FAIL_THRESHOLD
    crit, ev = f"placed references (spec_count) below {FAIL_THRESHOLD}, every active plugin counted", "modops-refcount.json"
    data, bad = _fresh_read(run, "refcount", crit, ev, anchor="pipeline")
    if bad: return bad
    spec, uncounted = data.get("spec_count"), len(data.get("missing") or []) + len(data.get("unreadable") or [])
    return _gate("refcount", crit, ev, ((bool(data.get("error")), NOT_DONE, str(data.get("error"))), (not isinstance(spec, int) or isinstance(spec, bool), MISSING, "spec_count missing"), (bool(uncounted), NOT_DONE, f"{uncounted} active plugin(s) not counted"), ((isinstance(spec, int) and not isinstance(spec, bool) and spec >= FAIL_THRESHOLD) or data.get("status") == "FAIL", NOT_DONE, f"spec_count {spec} >= {FAIL_THRESHOLD}")), f"spec_count {spec} < {FAIL_THRESHOLD}")
def _check_masters(run: _Run):
    crit, ev = "no plugin of the load order lost to a missing master", "modops-masters.json"
    data, bad = _fresh_read(run, "masters", crit, ev, anchor="pipeline")
    if bad: return bad
    if not isinstance(lost := data.get("missing_masters"), list): return _row("masters", crit, MISSING, ev, "missing_masters missing")
    return _row("masters", crit, NOT_DONE, ev, f"{len(lost)} plugin(s) inactive: " + "; ".join(f"{x.get('plugin')} needs {', '.join(x.get('missing') or [])}" if isinstance(x, dict) else str(x) for x in lost[:5])) if lost else _row("masters", crit, DONE, ev, "every listed plugin has its masters")
_CRITICAL_CHECKS = (_check_generators, lambda r: _check_status_field(r, "loot", "LOOT PASS (FALLBACK is NOT_DONE)", "modops-loot.json"), _check_skse_dlls, _check_refcount, _check_masters, lambda r: _check_status_field(r, "purple", "purple gate PASS", "modops-textures.json", field="purple_gate"),)
def critical_rows(ctx, *, go_started=None, pipeline_started=None):
    run = _Run(ctx, None, go_started, pipeline_started, True)
    return [check(run) for check in _CRITICAL_CHECKS]
def critical_open(report): return [r for r in (report.get("rows") if isinstance(report, dict) else None) or () if r.get("id") in CRITICAL_ROWS and r.get("status") != DONE]
def _check_english(run: _Run):
    crit = "English and Japanese final-winner scan 0, raw $ keys 0, translation files clean"
    data, bad = _fresh_read(run, "english_scan", crit, FINALSCAN)
    if bad: return bad
    if data.get("ok") is False and data.get("error"): return _row("english_scan", crit, NOT_DONE, FINALSCAN, "final scan failed: " + str(data.get("error")))
    if data.get("schema") != FINALSCAN_SCHEMA or not isinstance(counts := data.get("counts"), dict): return _row("english_scan", crit, MISSING, FINALSCAN, "schema or counts missing")
    needed = ("raw_keys", "translation_file_problems") if data.get("lang") == "en" else ("english_left", "japanese_left", "raw_keys", "translation_file_problems")
    absent = [k for k in needed if counts.get(k) is None]
    if absent or data.get("ok") is None: return _row("english_scan", crit, MISSING, FINALSCAN, "missing field " + ", ".join(absent or ["ok"]))
    shown = ", ".join(f"{k} {counts.get(k)}" for k in needed)
    if data.get("ok") is not True or any(counts.get(k) != 0 for k in needed): return _row("english_scan", crit, NOT_DONE, FINALSCAN, f"ok {data.get('ok')}, {shown}")
    return _row('english_scan', crit, NOT_DONE, FINALSCAN, f"allowlist_problems {counts.get('allowlist_problems')}") if (counts.get('allowlist_problems') or 0) != 0 else _row('english_scan', crit, DONE, FINALSCAN, shown)
def _active_plugins(ctx):
    return None if not (_profile(ctx) / 'plugins.txt').is_file() else _try(lambda: {p.casefold() for p in active_plugins_list(_profile(ctx))}, None, OSError)
def _conflict_binding(run: _Run, receipt):
    if (plugins := [p for p in (receipt.get("plugins") or []) if isinstance(p, str)] if isinstance(receipt, dict) else []):
        if (active := _active_plugins(run.ctx)) is None: return "plugins.txt unreadable: conflict patch activation unknown"
        if (off := [p for p in plugins if p.casefold() not in active]): return "conflict patch plugin(s) not active: " + ", ".join(off[:3])
    if isinstance(info := run.go_report.get("conflict_patch") if run.go_report else None, dict):
        if info.get("status") not in ("CURRENT", "GENERATED", "EMPTY", "DISABLED"): return f"this go's conflict patch step {info.get('status')}"
        if info.get("fingerprint") != receipt.get("fingerprint"): return "receipt fingerprint differs from the one this go recorded"
    return ""
def _check_conflict(run: _Run):
    ctx, crit = run.ctx, "conflict-patch classification invariant (VMAD_FIX included)"
    ev = f"{CONFLICT_PATCH_DIR}/{CONFLICT_RECEIPT} summary; modops-conflict-report.json"
    receipt = _read(receipt_path := Path(ctx.mo2) / "mods" / CONFLICT_PATCH_DIR / CONFLICT_RECEIPT)
    if receipt is None or isinstance(receipt, _Unreadable): return _row("conflict_patch", crit, MISSING if receipt is None else NOT_DONE, ev, "conflict patch receipt missing" if receipt is None else receipt.error)
    summary = receipt.get("summary") if isinstance(receipt, dict) else None
    if not isinstance(summary, dict) or "invariant_ok" not in summary: return _row("conflict_patch", crit, MISSING, ev, "receipt summary has no invariant_ok")
    errors = summary.get("errors")
    if summary.get("invariant_ok") is not True or errors or summary.get("classes_sum") != summary.get("conflict_records"): return _row("conflict_patch", crit, NOT_DONE, ev, f"invariant_ok {summary.get('invariant_ok')}, errors {len(errors or [])}, classes_sum {summary.get('classes_sum')} vs records {summary.get('conflict_records')}")
    if (bound := _conflict_binding(run, receipt)): return _row("conflict_patch", crit, NOT_DONE, ev, bound)
    if isinstance(vmad_fix := summary.get("vmad_fix"), dict) and vmad_fix.get("invariant") is not True: return _row("conflict_patch", crit, NOT_DONE, ev, f"VMAD_FIX invariant {vmad_fix.get('invariant')}, skipped {vmad_fix.get('skipped')}")
    report = _read(report_path := _profile(ctx) / "modops-conflict-report.json")
    if isinstance(report, _Unreadable): return _row("conflict_patch", crit, NOT_DONE, ev, report.error)
    if isinstance(report, dict) and (_mtime(report_path) or 0) >= (_mtime(receipt_path) or 0):
        totals, cls_ = report.get("totals") or {}, report.get("classification") or {}
        vmad = totals.get("VMAD_FIX") or {}
        if not (totals.get("invariant") is True and cls_.get("ok") is True and vmad.get("invariant") is True): return _row("conflict_patch", crit, NOT_DONE, ev, f"report totals.invariant {totals.get('invariant')}, classification.ok {cls_.get('ok')}, VMAD_FIX {vmad.get('invariant')}")
    return _row('conflict_patch', crit, MISSING, ev, 'VMAD_FIX invariant not recorded (receipt summary predates it; regenerate the patch)') if not isinstance(vmad_fix, dict) and (not isinstance(report, dict)) else _row('conflict_patch', crit, DONE, ev, 'invariant holds')
def _check_bodyslide(run: _Run):
    ctx, crit = run.ctx, "BodySlide CURRENT or GENERATED, and PGPatcher body_inputs equal the BodySlide fingerprints"
    ev = "modops-e5.json merge_status; PGPatcher Output/.modops-generate.json body_inputs"
    e5, bad = _fresh_read(run, "bodyslide", crit, "modops-e5.json", ev, anchor="pipeline")
    if bad: return bad
    receipt, merge = _read(Path(ctx.mo2) / "mods" / PGPATCHER_RECEIPT), e5.get("merge_status")
    now = _current_body_fingerprints(ctx) if isinstance(receipt, dict) and merge in BODY_STATUSES else None
    have = receipt.get("body_inputs") if isinstance(receipt, dict) else None
    return _gate("bodyslide", crit, ev, ((receipt is None, MISSING, "PGPatcher receipt missing"), (isinstance(receipt, _Unreadable) or not isinstance(receipt, dict), NOT_DONE, "unreadable PGPatcher receipt"), (merge not in BODY_STATUSES, NOT_DONE, f"BodySlide {merge}"), (now is None, MISSING, "current BodySlide fingerprints unavailable"), (have is None, MISSING, "PGPatcher receipt has no body_inputs"), (not have and not now, NOT_DONE, "body_inputs empty on both sides (nothing compared)"), (have != now, NOT_DONE, "PGPatcher body_inputs differ from BodySlide fingerprints"),), f"BodySlide {merge}, body_inputs equal")
def _check_xpmsse(run: _Run):
    crit, ev = "XPMSSE skeleton wins (E5)", "modops-e5.json winners"
    e5, bad = _fresh_read(run, "xpmsse", crit, "modops-e5.json", ev, anchor="pipeline")
    if bad: return bad
    winners = e5.get("winners") or {}
    skeleton = winners.get("skeleton")
    return _gate("xpmsse", crit, ev, ((winners.get("status") is None or skeleton is None, MISSING, "winners missing"), (winners.get("status") != "PASS" or not skeleton, NOT_DONE, f"winners {winners.get('status')}, skeleton rows {len(skeleton or ())}"),), "every skeleton winner is allowed")
def _check_deleted_records(run: _Run):
    crit, ev = "no winning deleted navmesh outside the official game plugins (F11)", "modops-deleted-records.json"
    data, bad = _fresh_read(run, "deleted_records", crit, ev, anchor="pipeline")
    if bad: return bad
    if (status := data.get("status")) is None: return _row("deleted_records", crit, MISSING, ev, "no status field")
    nav = data.get("navmesh") if isinstance(data.get("navmesh"), dict) else {}
    shown = f"{status}: winning deleted navmeshes {len(nav.get('winning_deleted') or [])}, official {len(nav.get('official_winning_deleted') or [])}, winning deleted references {(data.get('udr') or {}).get('winning')} (report only)"
    return _row("deleted_records", crit, DONE if status in ("PASS", "WARN") else NOT_DONE, ev, shown)
def _check_cs(run: _Run):
    crit, ev, result = "Community Shaders comparison equal (E6b, tune dry run)", "modops_stability.tune(dry_run=True)", _cs_dry_run(run.ctx)
    if isinstance(result, str): return _row("cs", crit, NOT_DONE, ev, result)
    if not isinstance(result, dict) or not isinstance(result.get("changes"), list): return _row("cs", crit, MISSING, ev, "tune dry run returned no changes list")
    absent = [str(n) for n in (result.get("notes") or []) if any(s in str(n) for s in ("SettingsUser.json not found", "Upscaling settings missing", "display refresh unknown"))]
    cs_changes = [c for c in result["changes"] if isinstance(c, dict) and str(c.get("file", "")).replace("\\", "/").endswith("SettingsUser.json")]
    return _gate("cs", crit, ev, ((bool(absent), NOT_DONE, absent[0] if absent else ""), (bool(cs_changes), NOT_DONE, f"{len(cs_changes)} Community Shaders setting(s) differ")), "SettingsUser.json equals the tuned values")
def _check_newgame(run: _Run): return _check_subblocks(run, "newgame_e3", "new game through Alternate Perspective, save, reload, co-save gates (E3)", "modops-newgame-e3.json", "modops-newgame-e3.json", ("cosave", "reload_cosave", "cosave_log"), "PASS, co-save gates PASS", require_top_pass=True)
def _check_second_go(run: _Run):
    crit, ev = "an immediate second go rebuilds nothing (controller marker)", SECOND_GO_MARKER
    data = _read(_profile(run.ctx) / SECOND_GO_MARKER)
    if data is None or isinstance(data, _Unreadable): return _row("second_go", crit, MISSING if data is None else NOT_DONE, ev, "controller marker not written" if data is None else data.error)
    if not isinstance(data, dict): return _row("second_go", crit, NOT_DONE, ev, "marker is not an object")
    stamp, rebuilt = _epoch(data.get("generated_at")), data.get("rebuilt")
    return _gate("second_go", crit, ev, ((stamp is None, MISSING, "generated_at missing"), (run.started is not None and stamp < run.started - SLACK, NOT_DONE, f"{STALE}: marker predates this go"), (not str(data.get("compared") or "").strip(), MISSING, "compared (fastpath receipt hash) missing"), (not (data.get("status") == "PASS" and rebuilt == []), NOT_DONE, f"status {data.get('status')}, rebuilt {rebuilt}")), "no rebuild")
def _check_allowlists(run: _Run):
    crit = "every exception is in an allowlist file with a reason"
    files = list(ALLOWLIST_FILES) + [r for r in OPTIONAL_ALLOWLIST_FILES if (REPO_ROOT / r).is_file()]
    ev, bad, seen = ", ".join(files), [], 0
    for rel in files:
        data = _read(REPO_ROOT / rel)
        if data is None or isinstance(data, _Unreadable): return _row("allowlists", crit, MISSING if data is None else NOT_DONE, ev, f"{rel} missing" if data is None else f"{rel}: {data.error}")
        for entries in (v for v in (data.values() if isinstance(data, dict) else []) if isinstance(v, list)):
            for entry in entries:
                seen += 1
                if not isinstance(entry, dict): bad.append(f"{rel}: non-object entry (no reason)")
                elif not str(entry.get("reason") or "").strip(): bad.append(f"{rel}: {entry.get('mod') or entry.get('script') or entry.get('plugin') or '?'}")
    return _row("allowlists", crit, NOT_DONE, ev, "entries without reason: " + "; ".join(bad[:5])) if bad else _row("allowlists", crit, DONE, ev, f"{seen} entries, all with a reason")
def _shown(ctx, go_report):
    pf = go_report.get("pagefile") if isinstance(go_report, dict) else None
    if pf is None and isinstance(v := _read(_profile(ctx) / "modops-verify.json"), dict): pf = v.get("pagefile")
    if pf is None:
        try: pf = __import__("modops").pagefile_report()
        except Exception as exc: pf = {"status": "UNVERIFIED", "reason": type(exc).__name__}
    tiers = (_catalogue(ctx).get("scale") or {}).get("tier_status")
    return {"pagefile": pf, "tier_status": {"1500": "VERIFIED" if isinstance(tiers, dict) and tiers.get("1500") == "VERIFIED" else "UNVERIFIED", "gate": "REPORT_ONLY"}, "tool_decisions": (go_report.get("tools") if isinstance(go_report, dict) else None) or {}}
LABEL_ZH = {"verify": "LOD 後的驗證啟動通過", "lod": "LOD 為最新、指紋相符且 LOD 後檢查通過", "grass": "草地快取為最新", "loot": "LOOT 排序通過", "world": "世界檢查通過", "combat": "戰鬥檢查通過", "performance": "效能檢查通過", "visits": "白漫城與地城造訪無當機紀錄", "log_papyrus": "Papyrus 日誌閘門通過", "log_d3dx9_preload": "d3dx9_42 預載閘門通過", "log_community_shaders": "Community Shaders 日誌閘門通過", "log_skse_cosave": "SKSE 存檔附屬檔日誌閘門通過", "purple": "紫色貼圖閘門通過", "english_scan": "最終贏家英文掃描為零、原始 $ 鍵為零", "conflict_patch": "衝突補丁分類不變式成立", "bodyslide": "BodySlide 最新且 PGPatcher 輸入相符", "xpmsse": "XPMSSE 骨架勝出", "mcm": "MCM 比對相符", "cs": "Community Shaders 設定比對相符", "newgame_e3": "新遊戲、存檔、讀檔與附屬檔閘門通過", "second_go": "立即第二次 go 不重建任何項目", "freshness": "已知本次 go 的開始時間", "allowlists": "所有例外都在附理由的白名單中", "deleted_records": "非官方外掛沒有勝出的已刪除導航網格", "generators": "EasyNPC 未失敗且生成器輸出由其生成器勝出", "skse_dlls": "啟用的 SKSE DLL 皆符合 1.7.104", "refcount": "放置參照數低於 800000", "masters": "沒有外掛因缺少主檔而停用",}
STATE_ZH = {DONE: "完成", NOT_DONE: "未完成", MISSING: "缺報告"}
def _summary_zh(rows, overall, shown):
    pf, done = shown["pagefile"] or {}, sum(1 for r in rows if r["status"] == DONE)
    lines = [f"Dragon Break 完成報告：{'全部完成' if overall == DONE else '尚未完成'}（{done}/{len(rows)} 項完成）"]
    for r in rows:
        lines.append(f"[{STATE_ZH[r['status']]}] {LABEL_ZH.get(r['id'], r['id'])}：{('此次 go 之前的舊報告（' + r['reason'] + '）') if r['reason'].startswith(STALE) else (r['reason'] or '無')}")
        if r.get("warning"): lines.append("  警告（不阻擋）：" + str(r["warning"]))
    lines.extend(["關鍵項目（未完成時 go 在啟動遊戲前停止並以非零結束）：" + "、".join(LABEL_ZH[rid] for rid in CRITICAL_ROWS), "分頁檔（僅顯示，不修改）：" + str(pf.get("status")) + (f"，提交上限 {pf.get('commit_limit_gb')} GB" if pf.get("commit_limit_gb") is not None else ""), "1500 規模狀態（僅顯示）：" + ("已驗證" if shown["tier_status"]["1500"] == "VERIFIED" else "未驗證")])
    if shown.get("tool_decisions"): lines.append("工具決策（僅顯示，CURRENT 為略過、RAN 為執行）：" + "、".join(f"{t} {rs[-1]['decision']}（{rs[-1]['reason']}）" if rs[-1]["reason"] else f"{t} {rs[-1]['decision']}" for t, rs in shown["tool_decisions"].items() if rs))
    return "\n".join(lines) + "\n"
def done_report(ctx, go_report=None, *, go_started=None, pipeline_started=None, from_go=False, write=True) -> dict:
    """Build the done report for ctx.profile_dir. Writes modops-done.json unless write=False."""
    run = _Run(ctx, go_report if go_report is not None else getattr(ctx, "_go_report", None), go_started, pipeline_started, from_go)
    rows = [_check_verify(run), _check_lod(run), _check_grass(run), _check_status_field(run, "loot", "LOOT PASS (FALLBACK is NOT_DONE)", "modops-loot.json"), _check_generators(run), _check_skse_dlls(run), _check_refcount(run), _check_masters(run), *(_check_world_block(run, rid, crit, key) for rid, crit, key in (("world", "world PASS", None), ("combat", "combat PASS", "combat_qa"), ("performance", "performance PASS", "perf"))), _check_visits(run), *(_check_log_gate(run, rid, crit, gate, extra) for rid, crit, gate, extra in (("log_papyrus", "Papyrus: PASS, unlisted stack dumps 0", "papyrus", _papyrus_extra), ("log_d3dx9_preload", "d3dx9_42 preload PASS (UNVERIFIED is NOT_DONE)", "engine_fixes_preload", None), ("log_community_shaders", "CommunityShaders.log gate PASS (UNVERIFIED is NOT_DONE)", "community_shaders", None), ("log_skse_cosave", "SKSE co-save log gate PASS", "skse_cosave", None))), _check_status_field(run, "purple", "purple gate PASS", "modops-textures.json", field="purple_gate"), _check_english(run), _check_conflict(run), _check_bodyslide(run), _check_xpmsse(run), _check_status_field(run, "mcm", "MCM comparison equal (E6a)", "modops-mcm-verify.json"), _check_deleted_records(run), _check_cs(run), _check_newgame(run), _check_second_go(run), _check_allowlists(run),]
    if run.from_go: rows.append(_row("freshness", "go start time known (freshness of per-run reports)", NOT_DONE if run.started is None else DONE, "ctx._go_started", "go start time unknown" if run.started is None else "go start time known"))
    overall, shown = DONE if all(r["status"] == DONE for r in rows) else NOT_DONE, _shown(ctx, run.go_report)
    report = {"schema": SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": overall, "rows": rows, "shown": shown, "summary_zh": _summary_zh(rows, overall, shown)}
    if write: write_json(_profile(ctx) / OUT_NAME, report, indent=2, sort_keys=False)
    return report
