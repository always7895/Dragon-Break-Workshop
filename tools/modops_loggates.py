from modops_stability import _try
import json, ntpath, re
from collections import Counter
from datetime import datetime
from pathlib import Path
from modops_autodebug import section_header
from types import SimpleNamespace
from modops_shared import (
    _err, active_plugins_list, cf, cfeq, cfnin, dec_r, enabled_mods, exi, extcf, fmtime, geq, gin, glist, gmap, gne,
    gnin, gnum, gseq, gstr, gt, is_dict, is_list, is_seq, isd, isf, j0, j1, jc, jn, lge, llt, lne, load_consts, m2,
    mk, mp, nany, ncf, ndict, nexi, ng, nrm, nsw, nx, push, qa_table, read_json, read_json_or, rtext, sub2, text_of,
    uniq, veq, vget, vin, vit, vne, vnin, vok, vs, vt,
)
from re import I as _RI, escape as _resc, search as _rsearch
from re import compile as _rc
ALLOWLIST_FILE = Path(__file__).resolve().parent.parent / 'config/log-gate-allowlists.json'
MAX_LOG_BYTES = 16_000_000
MAX_LISTED = 40
load_consts(globals(), "loggates_rx")
def load_allowlists(path=None): return data if is_dict(data := read_json(path or ALLOWLIST_FILE)) else {}
def _severity(line): return m[1].lower() if (m := _LEVEL.search(line)) else None
def _is_error(line): return (sev := _severity(line)) in _QT16 or (sev is None and bool(_QR100.search(line)))
def read_run_log(path, launched_at=None):
    path = Path(path)
    try:
        info = path.stat()
        if launched_at is not None and info.st_mtime < launched_at: return _QT101
        if info.st_size > MAX_LOG_BYTES: return _QT102
        text = path.read_bytes().decode("utf-8-sig", "replace")
    except FileNotFoundError: return _QT103
    except OSError as exc: return None, "LOG_UNREADABLE:" + type(exc).__name__
    return (text, None) if text.strip() else _QT104
def _unverified(path, reason, gate_reason): return mk('status reason detail path blocking',
    "UNVERIFIED", gate_reason, reason, str(path), True,
)
def gate_oar(text):
    lines = text.splitlines()
    errors = [l[:300] for l in lines if _is_error(l)]
    blocks = sum(1 for l in lines if _OAR_BLOCK.search(l))
    bad = bool(errors) or blocks < 1
    return {"errors": len(errors), "error_lines": errors[:MAX_LISTED],
        "replacement_blocks": blocks, "status": "UNVERIFIED" if bad else "PASS",
        "reason": "OAR_LOG_GATE" if bad else "OAR_LOG_CLEAN", "blocking": bad,
        **({"detail": "errors" if errors else "no Creating replacement animations block"} if bad else {})}
def bdi_baseline_pairs(allow): return {(cf(p.get("kind", "event")), cf(p["name"] if "name" in p else p["event"]),
    cf(p["graph"])): g.get("reason") for g in glist(allow, "bdi_baseline") for p in glist(g, "pairs")}
def gate_bdi(text, allow):
    baseline = bdi_baseline_pairs(allow)
    seen = set()
    regressions = []
    known = 0
    for line in text.splitlines():
        if (found := _BDI_FAIL.search(line)):
            kind, name, graph = found.groups()
            key = (kind.casefold(), name.casefold(), graph.casefold())
            row = {"kind": kind, "event": name, "graph": graph}
        elif _BDI_OTHER.search(line):
            norm = j1(line.split())[:300]
            key = ("error", norm.casefold(), "")
            row = {"kind": "error", "line": norm}
        else: continue
        if key not in seen:
            seen.add(key)
            if key in baseline: known += 1
            else: regressions.append(row)
    bad = bool(regressions)
    return mk('failures_seen baseline_pairs allowlisted regressions regression_count status reason blocking',
        len(seen), len(baseline), known, regressions[:MAX_LISTED], len(regressions), "UNVERIFIED" if bad else "PASS",
        "BDI_LOG_GATE" if bad else "BDI_BASELINE_ONLY", bad,
    )
_LG = qa_table("loggates")
_JBO_ANIMS = tuple(n.encode() for n in _LG["jbo_anims"])
_JBO_HKX = vt(_LG, "jbo_hkx")
def jbo_verified(output):
    try: blobs = [(Path(output, 'meshes/actors/character', rel)).read_bytes().lower() for rel in _JBO_HKX]
    except OSError: return False
    return all(name in blob for blob in blobs for name in _JBO_ANIMS)
def fnis_folder_patched(line, roots, codes):
    if not (m := _FNIS_SCAN.match(line)): return False
    rel = Path("meshes/actors/character", m[1] or "", "animations", m[2])
    holders = [Path(r) for r in roots if isd(Path(r, rel))]
    if any(_QR105.fullmatch(f.name) for h in holders for f in (h / rel).iterdir()): return False
    return bool(holders) and all(any(isf(h / engine / "mod" / str(c) / "info.ini") for engine in _QT15 for c in codes) for h in holders)
def gate_pandora(text, allow, patch_codes=(), output=None, roots=()):
    rules = [_rc(i["pattern"]) for i in glist(allow, "pandora_warn_allowlist")]
    warns = [l.rstrip() for l in text.splitlines() if l.startswith(_QT14)]
    codes = [_rc(r"\b" + _resc(str(c)) + r"\b", _RI) for c in patch_codes]
    unlisted = []
    blocking = []
    listed = 0
    if output is not None and any(map(_JBO_WARN.match, warns)) and jbo_verified(output): rules.append(_JBO_WARN)
    for line in warns:
        if any(r.search(line) for r in rules) or fnis_folder_patched(line, roots, patch_codes):
            listed += 1
            continue
        unlisted.append(line[:300])
        if line.startswith(_QT106) or _PATCH_FAILURE.search(line) or (_QR107.search(line) and any(c.search(line) for c in codes)): blocking.append(line[:300])
    return mk('warn_lines allowlisted unlisted unlisted_count blocking_lines status reason blocking',
        len(warns), listed, unlisted[:MAX_LISTED], len(unlisted), blocking[:MAX_LISTED],
        "UNVERIFIED" if blocking else ("PASS" if not unlisted else "REPORTED"),
        "PANDORA_LOG_GATE" if blocking else ("PANDORA_WARN_ALLOWLISTED" if not unlisted else "PANDORA_WARN_UNLISTED"), bool(blocking),
    )
def gate_tdm(text, allow, plugins=None):
    ignore = [_rc(_resc(vs(i, "pattern")),
        _RI) for i in glist(allow, "tdm_ignore") if ng(i, "absent_dll") or (plugins is not None and cf(i["absent_dll"]) not in plugins)]
    unique = sorted({re.sub(r"^\[[^\]]*\] \[[^\]]*\] ", "", l)[:300] for l in text.splitlines() if _severity(l) in _QT300 and _rsearch(r"\bAPI\b|Failed to",
        l) and nany((r.search(l) for r in ignore))})
    return mk('status reason api_errors blocking',
        "PASS" if not unique else "REPORTED", "TDM_API_CLEAN" if not unique else "TDM_API_ERRORS", unique[:MAX_LISTED], False,
    )
def evaluate(skse_dir, launched_at, *, pandora_log=None, allow=None, patch_codes=(), oar=True, bdi=True, tdm=True, plugins=None, roots=()):
    allow, skse_dir, out, blockers = (allow if allow is not None else load_allowlists()), Path(skse_dir), {"launched_at": launched_at}, []
    for name, on, fnm, greason, fn in (("oar", oar, "OpenAnimationReplacer.log", "OAR_LOG_GATE", gate_oar),
        ("bdi", bdi, "BehaviorDataInjector.log", "BDI_LOG_GATE", lambda t: gate_bdi(t, allow)),
        ("tdm", tdm, "TrueDirectionalMovement.log", "TDM_LOG_GATE", lambda t: gate_tdm(t, allow, plugins))):
        if not on:
            out[name] = {"status": "N/A", "reason": "not_enabled", "blocking": False}
            continue
        text, prob = read_run_log(p := skse_dir / fnm, launched_at)
        row = {**(fn(text) if text is not None else _unverified(p, prob, greason)), "path": str(p)}
        if name == "tdm": row["blocking"] = False
        elif row.get("blocking"): blockers.append(row["reason"])
        out[name] = row
    if pandora_log is not None:
        text, prob = read_run_log(pandora_log)
        out["pandora"] = mk('status reason blocking path',
            "REPORTED", "PANDORA_LOG_" + prob, False, str(pandora_log),
        ) if text is None else {**gate_pandora(text, allow, patch_codes, Path(pandora_log).parent, roots),
            "path": str(pandora_log)}
        if vget(out, "pandora", "blocking"): blockers.append(sub2(out, "pandora", "reason"))
    else: out["pandora"] = {"status": "N/A", "reason": "no_pandora_output", "blocking": False}
    return {**out, "blockers": blockers, "status": "UNVERIFIED" if blockers else "PASS",
        "reason": blockers[0] if blockers else "LOG_GATES_CLEAN"}
def summary_lines(gates):
    lines = [f"[world] 規則檔的每一條規則都失效：{ini}" for ini in gseq(gmap(gates, "rule_triage"), "dead_inis")]
    lines += [f"[world] log gate {n}: {r.get('status')} {r.get('reason')}" + (f" ({r['detail']})" if r.get("detail") else "") for n in _QT977
            for r in [gmap(gates, n)] if gnin(r, "status", _QT978)]
    return lines + ['[world] log gate {}: {} {}'.format(n, r.get('status'), r.get('reason')) for n, r in sorted((gmap(gates,
        "e4")).items()) if is_dict(r) and gnin(r, "status", _QT979)]
def enabled_plugin_dlls(ctx):
    from modops_conflicts import profile_mods
    roots = [mp(ctx, n) for n, on in profile_mods(ctx.profile_dir) if on] + [m2(ctx, "overwrite"),
        Path(ctx.game, "Data")]
    return {ncf(p) for r in roots for p in (r / 'SKSE/Plugins').glob("*.dll")}
def evaluate_run(ctx, launched_at, *, allow=None):
    try:
        plugins = enabled_plugin_dlls(ctx)
        output = m2(ctx, 'mods/Pandora Output')
        rows = read_json_or(output / 'Pandora_Engine/ActiveMods.json', [])
        codes = [r["code"] for r in rows if is_dict(r) and r.get("active") and r.get("code")] if is_list(rows) else []
        engine = output / "Engine.log"
        return evaluate(Path(ctx.ini, "SKSE"), launched_at,
            pandora_log=engine if isd(engine.parent) else None, allow=allow,
            patch_codes=codes, oar="openanimationreplacer.dll" in plugins,
            bdi="behaviordatainjector.dll" in plugins, tdm="truedirectionalmovement.dll" in plugins, plugins=plugins,
            roots=[*(mp(ctx, n) for n in enabled_mods(ctx.profile_dir)), m2(ctx, "overwrite")])
    except Exception as exc: return mk('status reason error blockers',
        "UNVERIFIED", "LOG_GATES_UNVERIFIED", _err(exc), ["LOG_GATES_UNVERIFIED"],
    )
def _e4_unverified(reason, **extra): return {"status": "UNVERIFIED", "reason": reason, "blocking": True, "evidence": [], **extra}
def _papyrus_entries(text):
    entries = []
    for line in text.splitlines():
        if (found := _PAPYRUS_ENTRY.match(line)): entries.append(mk('stamp message stack frames', found.group(1), found.group(2), False, []))
        elif entries and _PAPYRUS_STACK_MARK.match(line): entries[-1]["stack"] = True
        elif entries and sub2(entries, -1, "stack") and line[:1] in _QT13: sub2(entries, -1, "frames").append(line.strip())
    for e in entries:
        if _PAPYRUS_DUMP_TEXT.search(e["message"]): e["stack"] = True
    return entries
def _papyrus_in_window(stamp, since): return _try(lambda: since is None or datetime.strptime(stamp, PAPYRUS_STAMP) >= since, True, ValueError)
def _papyrus_scripts(frames): return [m[1] for m in map(_PAPYRUS_FRAME.search, frames) if m and vne(m, 2, "<native>")]
def _papyrus_script(frames): return next(iter(_papyrus_scripts(frames)), "")
def _papyrus_qa_or_unattributed(frames): return not (scripts := _papyrus_scripts(frames)) or any(s.lower().startswith("modopsqa") for s in scripts)
def _papyrus_quest(frames):
    for frame in frames:
        if (m := _PAPYRUS_FRAME.search(frame)) and vne(m, 2, "<native>"):
            if not (owner := _PAPYRUS_OWNER.match(frame)): return ""
            if (q := _PAPYRUS_QUEST.search(owner.group(1))): return q.group(1)
            return bare.group(1) if (bare := _QR114.match(owner.group(1))) else ""
    return ""
def _papyrus_listed(entry, rules):
    script = _papyrus_script(entry["frames"])
    quest = _papyrus_quest(entry["frames"])
    return any(msg.search(entry["message"]) and scope.fullmatch(script) and (owner is None or (quest and owner.fullmatch(quest))) for msg, scope, owner in rules)
def _papyrus_signature(entry): return f"{_papyrus_script(entry['frames'])}: " + _QR115.sub("#", entry["message"])[:200]
def gate_papyrus(text, allow=None, since=None):
    rules = [(_rc(i["pattern"]), _rc(i["script"], _RI), _rc(i["quest"], _RI) if i.get("quest") else None) for i in glist(allow or {},
        "papyrus_stack_allowlist") if i.get("script")]
    if not (entries := _papyrus_entries(text)): return _e4_unverified("PAPYRUS_FORMAT_UNKNOWN")
    if not (entries := [e for e in entries if _papyrus_in_window(e["stamp"], since)]): return _e4_unverified("PAPYRUS_NO_ENTRIES_IN_WINDOW")
    blocks = [e for e in entries if e["stack"]]
    unlisted = [e for e in blocks if not _papyrus_listed(e, rules)]
    fatal = [e for e in unlisted if _PAPYRUS_DUMP_TEXT.search(e["message"]) or _papyrus_qa_or_unattributed(e["frames"])]
    errors = sum(1 for e in entries if e["message"].lower().startswith("error:"))
    kinds = Counter(_papyrus_signature(e) for e in unlisted if nsw(e["message"].lower(), "warning:"))  # a warning only follows its error
    evidence = ['errors={} stack_blocks={} unlisted={} blocking={}'.format(errors, len(blocks), len(unlisted), len(fatal))]
    for e in unlisted[:MAX_LISTED]:
        evidence.append('[{}] {}'.format(e['stamp'], e['message'])[:300])
        evidence.extend(f"    {f}"[:300] for f in e["frames"][:2])
    return mk('errors stack_blocks unlisted_stack_blocks signatures loudest unbound_scripts blocking_stack_blocks evidence status reason blocking',
        errors, len(blocks), len(unlisted), sorted(kinds), list(max(((n, s) for s, n in kinds.items()), default=_QT116)),
        sorted({(m[1] or m[2]).casefold() for e in entries if (m := _PAPYRUS_UNBOUND.search(e["message"]))}), len(fatal), evidence,
        "FAIL" if fatal else "PASS", "PAPYRUS_STACK_DUMP" if fatal else ("PAPYRUS_UNLISTED_REPORT_ONLY" if unlisted else "PAPYRUS_NO_UNLISTED_STACK"),
        bool(fatal),
    )
def gate_d3dx9_preload(text):
    lines = [l.strip() for l in text.splitlines()]
    for i, line in enumerate(lines):
        if _D3DX9_HOOK.search(line):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            ev = [line[:300], nxt[:300]]
            if cfeq(nxt, "success"): return mk('status reason blocking evidence', "PASS", "D3DX9_PRELOAD_OK", False, ev)
            return mk('status reason blocking evidence',
                'FAIL', 'D3DX9_PRELOAD_FAILED', True, ev,
            ) if _D3DX9_FAILED.search(nxt) else _e4_unverified('D3DX9_PRELOAD_NOT_CONFIRMED', evidence=ev)
    return _e4_unverified("D3DX9_PRELOAD_LINE_NOT_FOUND")
def _cs_is_error(level, message): return level in _QT12 or (level == "W" and bool(_QR117.search(message) and _QR118.search(message) and _QR119.search(message)))
def _last_session(text, header): return text[text.rfind("\n", 0, i) + 1:] if (i := text.rfind(header)) >= 0 else text
def _cs_expect_fg(ctx):
    try:
        import modops_stability as st
        p = st._find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json") if hasattr(ctx,
            "mo2") and hasattr(ctx, "profile_dir") else None
        return ((gmap(read_json(p), "Upscaling")) if p else {}).get("frameGenerationMode", 1) != 0
    except Exception: return True
def _cs_rows(text): return [m.groups() for m in map(_CS_LINE.match, _last_session(text, "CommunityShaders v").splitlines()) if m]
def gate_community_shaders(text, *, expect_fg=True):
    if not (rows := _cs_rows(text)): return _e4_unverified("CS_FORMAT_UNKNOWN")
    errors = ['[{}] {}'.format(lv, msg)[:300] for lv, msg in rows if _cs_is_error(lv, msg)]
    fg = [msg for _, msg in rows if _CS_FRAMEGEN.search(msg)]
    up = [msg for _, msg in rows if _CS_UPSCALER.search(msg)]
    ev = ['errors={} frame_generation={} upscaler={}'.format(len(errors), len(fg), len(up)), *errors[:MAX_LISTED]]
    if errors: return mk('status reason blocking evidence errors',
        "FAIL", "CS_INIT_OR_COMPILE_ERROR", True, ev, len(errors),
    )
    missing = ",".join(n for n, found in ((("frame_generation", fg), ("upscaler", up)) if expect_fg else (("upscaler", up),)) if not found)
    return _e4_unverified("CS_ACTIVE_NOT_CONFIRMED", detail=missing,
        evidence=ev) if missing else mk('status reason blocking evidence',
            "PASS", "CS_CLEAN_ACTIVE", False, ev,
        )
def gate_cs_cht(text):
    if not (rows := _cs_rows(text)): return _e4_unverified("CS_FORMAT_UNKNOWN")
    bad = ['[{}] {}'.format(lv, msg)[:300] for lv, msg in rows if _cs_is_error(lv, msg) or (lv in _QT120 and "[I18n]" in msg and "zh_TW" in msg)]
    locs = [m[1] for _, msg in rows if (m := _CS_LOCALE.search(msg))]
    atlas = any("Rebuilt font atlas with locale glyph support for 'zh_TW'" in msg for _, msg in rows)
    ev = ['locale={} cjk_atlas={} problems={}'.format(locs[-1] if locs else None, atlas, len(bad)), *bad[:MAX_LISTED]]
    if bad: return mk('status reason blocking evidence errors', "FAIL", "CS_CHT_INIT_ERROR", True, ev, len(bad))
    return mk('status reason blocking evidence',
        "PASS", "CS_CHT_ACTIVE", False, ev,
    ) if locs[-1:] == ["zh_TW"] and atlas else _e4_unverified("CS_CHT_NOT_CONFIRMED", evidence=ev)
def gate_grass_cache(text):
    from modops_ngio import CACHE_ENABLED_LINE, CACHE_INDEX_RE
    text = _last_session(text, "NGIO-NG v")
    errors = [l.strip()[:300] for l in text.splitlines() if _NGIO_ERROR.search(l)]
    idx = re.findall(CACHE_INDEX_RE, text)
    helper = "Grass Cache Helper NG detected" in text
    ev = ['helper={} enabled={} indexed_files={} worldspaces={} errors={}'.format(helper, CACHE_ENABLED_LINE in text, sub2(idx, -1, 0) if idx else 0,
        sub2(idx, -1, 1) if idx else 0, len(errors)),
        *errors[:MAX_LISTED]]
    if errors: return mk('status reason blocking evidence runtime_evidence',
        "FAIL", "GRASS_CACHE_RUNTIME_ERROR", True, ev, "UNVERIFIED",
    )
    return mk('status reason blocking evidence runtime_evidence',
        "PASS", "GRASS_CACHE_LOADED", False, ev, "VERIFIED",
    ) if helper and CACHE_ENABLED_LINE in text and idx and int(sub2(idx, -1, 0)) > 0 else _e4_unverified("GRASS_CACHE_NOT_CONFIRMED",
        evidence=ev, runtime_evidence="UNVERIFIED")
def gate_trp(text):
    if not (rows := [m.groups() for m in map(_CS_LINE.match, _last_session(text, "TheosRenderPipeline v").splitlines()) if m]): return _e4_unverified("TRP_FORMAT_UNKNOWN")
    errors = ['[{}] {}'.format(lv, msg)[:300] for lv, msg in rows if lv in _QT12]
    loaded = any("TheosRenderPipeline loaded" in m for _, m in rows)
    nr = any(_TRP_NR_ACTIVE.search(m) for _, m in rows)
    fg = any(_TRP_FRAMEGEN.search(m) for _, m in rows)
    ev = ['loaded={} nr_active={} dlssg_active={} errors={}'.format(loaded, nr, fg, len(errors)), *errors[:MAX_LISTED]]
    return mk('status reason blocking evidence errors nr_active dlssg_active',
        "FAIL", "TRP_RUNTIME_ERROR", True, ev, len(errors), nr, fg,
    ) if errors else (mk('status reason blocking evidence nr_active dlssg_active',
            "PASS", "TRP_CLEAN_ACTIVE", False, ev, nr, fg,
        ) if loaded else _e4_unverified("TRP_INIT_NOT_CONFIRMED", evidence=ev))
def frame_generation_enabled(ctx, launched_at):
    text, _ = read_run_log(Path(ctx.ini, 'SKSE/CommunityShaders.log'), launched_at)
    if text and _CS_FRAMEGEN.search(_last_session(text, "CommunityShaders v")) is not None: return True
    trp, _ = read_run_log(Path(ctx.ini, 'SKSE/TheosRenderPipeline.log'), launched_at)
    return bool(trp) and _TRP_FRAMEGEN.search(_last_session(trp, "TheosRenderPipeline v")) is not None
def _skse_plugin_map(log_text):
    lines = log_text.splitlines()
    if not (starts := [i for i, l in enumerate(lines) if _SKSE_PLUGIN_LIST.match(l.strip())]): return
    rows = []
    for l in lines[starts[-1] + 1:]:
        if not (m := _SKSE_PLUGIN_MAP.match(l)): break
        rows.append(m.groups())
    return rows or None
def skse_cosave_problems(log_text): return ['({} -> {})\t{}'.format(o, n, name)[:300] for o, n,
        name in (_skse_plugin_map(log_text) or [] if log_text else []) if n in _SKSE_MISSING_SLOTS]
def gate_skse_cosave(text):
    if not text: return _e4_unverified("SKSE_LOG_FORMAT_UNKNOWN")
    text = _last_session(text, "SKSE64 runtime: initialize")
    if rejected := [m.strip()[:300] for m in _SKSE_REJECT.findall(text)]:
        return mk('status reason blocking evidence', "FAIL", "SKSE_PLUGIN_REJECTED", True, rejected[:MAX_LISTED])
    if _skse_plugin_map(text) is None:
        # SKSE writes the list only while it loads a co-save; a new game or `coc` from the main menu loads none
        loaded = _QR121.search(text)
        if not loaded and _QR122.search(text): return mk('status reason blocking evidence', "N/A", "SKSE_NO_COSAVE_LOADED", False, [])
        return _e4_unverified("SKSE_PLUGIN_LIST_NOT_FOUND", detail="a co-save was loaded, but its plugin list cannot be read" if loaded else
            f"no co-save was loaded in this run ({sum(1 for l in text.splitlines() if l.strip() == 'Saving plugin list:')} co-save(s) written)")
    if (problems := skse_cosave_problems(text)): return mk('status reason blocking evidence problems',
        "FAIL", "SKSE_COSAVE_MISSING_PLUGIN", True, problems[:MAX_LISTED], len(problems),
    )
    return mk('status reason blocking evidence',
        "PASS", "SKSE_PLUGIN_LIST_CLEAN", False, ["plugin list block present; no plugin maps to a missing slot (provisional)"],
    )
def gate_skse_inactive(folder, launched_at):
    rows = [{"log": p.name, "line": line.strip()[:300]} for p in sorted(Path(folder).glob("*.log")) for line in (read_run_log(p,
            launched_at)[0] or "").splitlines() if _SKSE_INACTIVE.search(line) and _severity(line) not in _QT980]  # info: a fix that is not needed
    return mk('status reason blocking path inactive', "REPORTED" if rows else "PASS", "SKSE_PLUGIN_INACTIVE" if rows else "SKSE_PLUGINS_ACTIVE", False,
            str(folder), rows[:MAX_LISTED])
def evaluate_e4(ctx, launched_at, *, allow=None):
    names = _QT11
    out = {}
    try:
        allow, since, ini_skse = (allow if allow is not None else load_allowlists()), (datetime.fromtimestamp(launched_at) if launched_at is not None
                else None), Path(ctx.ini, 'SKSE')
        specs = (("papyrus", Path(ctx.ini).joinpath(*PAPYRUS_LOG), "PAPYRUS", lambda t: gate_papyrus(t, allow, since)),
            ("engine_fixes_preload", Path(ctx.game, "d3dx9_42.log"), "D3DX9_42", gate_d3dx9_preload),
            ("community_shaders", ini_skse / "CommunityShaders.log", "CS", lambda t: gate_community_shaders(t, expect_fg=_cs_expect_fg(ctx))),
            ("skse_cosave", ini_skse / "skse64.log", "SKSE", gate_skse_cosave),
            ("cs_cht", ini_skse / "CommunityShaders.log", "CS_CHT",
                    gate_cs_cht if getattr(ctx, "lang", "zh") != "en" else lambda _t: mk('status reason blocking evidence', "PASS", "CS_EN_MODE", False, [])),
            ("grass_cache", ini_skse / "NGIO-NG.log", "GRASS", gate_grass_cache))
    except Exception as exc: return {n: _e4_unverified("E4_GATES_ERROR", error=_err(exc)) for n in names}
    for name, path, prefix, fn in specs:
        try:
            text, prob = read_run_log(path, launched_at)
            row = fn(text) if text is not None else _e4_unverified(f"{prefix}_{prob}")
        except Exception as exc: row = _e4_unverified(f"{prefix}_ERROR", error=_err(exc))
        out[name] = {**({"runtime_evidence": "UNVERIFIED"} if name == "grass_cache" else {}),
            **row, "path": str(path)}
    trp_path = ini_skse / "TheosRenderPipeline.log"
    if _try(lambda: "theosrenderpipeline.dll" in enabled_plugin_dlls(ctx), False, Exception):
        try:
            text, prob = read_run_log(trp_path, launched_at)
            row = gate_trp(text) if text is not None else _e4_unverified(f"TRP_{prob}")
        except Exception as exc: row = _e4_unverified("TRP_ERROR", error=_err(exc))
        out["trp"] = {**row, "path": str(trp_path)}
    else: out["trp"] = mk('status reason blocking path', "N/A", "trp_not_enabled", False, str(trp_path))
    return {**out, "skse_inactive": _try(lambda: gate_skse_inactive(ini_skse, launched_at), _e4_unverified("SKSE_INACTIVE_ERROR"), Exception)}
def merge_e4(gates, e4):
    gates["e4"] = e4
    failed = [n for n, r in sorted(e4.items()) if geq(r, "status", "FAIL") or (n == "trp" and geq(r, "status", "UNVERIFIED") and r.get("blocking"))]
    gates["e4_unverified"] = [n for n, r in sorted(e4.items()) if geq(r, "status", "UNVERIFIED")]
    if failed:
        blockers = gates.setdefault("blockers", [])
        blockers.extend(vget(e4, n, "reason") or n.upper() for n in failed)
        gates["status"], gates["reason"] = "UNVERIFIED", blockers[0]
    return gates
def parse_crashlogger_log(src):
    text = rtext(src) if isinstance(src, Path) else src
    sections = {}
    cur = "HEAD"
    for line in text.splitlines():
        cur = section_header(line) or (m[1] if (m := _STACK_HEAD.match(line)) else cur)
        push(sections, cur, line)
    regs = jn((*gt(sections, "REGISTERS"), *gt(sections, "POSSIBLE RELEVANT OBJECTS")))
    stack = jn((l for name, rows in sections.items() if name.endswith("CALL STACK") and "RECONSTRUCTED" not in name  # that one is all stack scan
                      for l in rows if nrm(_SCAN_FRAME, l)))
    exc = _EXC.search(text)
    return mk('exception module rva frames formids files assets device_removed',
        exc and exc.group(1), exc and exc.group(2), exc and int(exc.group(3), 16), [(m[1], int(m[2], 16)) for m in _FRAME.finditer(stack)],
        _QR124.findall(regs), [j0(q) for q in _QR125.findall(regs)], _QR126.findall(regs), "DXGI_ERROR_DEVICE_REMOVED" in text,
    )
TOP_N_FRAMES = 5
def _base(module): return ntpath.basename(text_of(module)).lower()
def _top_frames(frames): return [(_base(m), r) for m, r in frames if _base(m) not in CORE_HOOK_DLLS][:TOP_N_FRAMES]
CRASH_HINTS = tuple(map(tuple, read_json(ALLOWLIST_FILE.with_name("crash-hints.json"))))
def _uniq(items, limit): return uniq(items)[:limit]
def _mtime(p):
    try: return fmtime(p)
    except OSError: return -1
def _crash_focus(text):
    keep = []
    cur = "HEAD"
    for line in text.splitlines():
        if (cur := section_header(line) or cur).upper() not in _CRASH_SKIP: keep.append(line)
    return jn(keep)
def diagnose_crash_log(path_or_dir, *, since=None):
    src = Path(path_or_dir) if path_or_dir else None
    if src is not None and isd(src): src = max(filter(Path.is_file, src.glob("crash-*.log")), key=_mtime, default=None)
    text, prob = read_run_log(src) if src is not None else _QT103
    if text is None: return mk('schema status reason log',
        "modops.crash-diagnosis.v1", "ABSENT", prob, str(src) if src else None,
    )
    module = _base((parsed := parse_crashlogger_log(text))["module"])
    text = _crash_focus(text)
    plugins = _uniq((m[1] for m in _CRASH_PLUGIN.findall(text)), 20)
    assets = _uniq((m[1] for m in _CRASH_ASSET.findall(text)), 20)
    system = module in CORE_HOOK_DLLS or _QR127.match(module or "")
    where = "none" if not module else "game" if module == "skyrimse.exe" else "system" if system else "skse_plugin"
    hints = [{"code": c, "hint": h} for c, rx, h in CRASH_HINTS if _rsearch(rx, text)]
    if where == "skse_plugin": hints.insert(0, {"code": "SKSE_PLUGIN_DLL", "hint": f"crash inside {module}: run modops.py skse-scan to check it targets 1.7.104, then update or disable its mod"})
    if where == "game" and (mods := [p for p in plugins if cfnin(p, _BASE_ESMS)]): hints.append({"code": "PLUGIN_RECORD",
            "hint": f"records from {jc(mods[:3])} are involved: check their masters, load order and conflict patch"})
    mtime = _mtime(src)
    return mk('schema status log mtime stale exception module rva faulting top_frames plugins assets formids hints',
        "modops.crash-diagnosis.v1", "DIAGNOSED", str(src), mtime, since is not None and mtime < since, parsed["exception"], parsed["module"],
        f"{parsed['rva']:X}" if vok(parsed, "rva") else None, where, ['{}+{:X}'.format(m, r) for m, r in _top_frames(parsed["frames"])], plugins, assets,
        _uniq(((a or b).upper() for a, b in _CRASH_FORMID.findall(text)), 40), hints,
    )
def _rule_bucket(line, active):
    names = {m.strip().lstrip("+-").casefold() for m in _RULE_PLUGIN.findall(line)} - _BASE_ESMS  # a base master beside a failed editor id is not the culprit
    if not names or not active: return "unattributed"
    known = lambda n: n in active or (n.startswith("0x") and n.endswith(tuple(active)))  # typo such as 0X826Book Of Shadows.esp
    return "active_plugin_error" if all(map(known, names)) else "missing_plugin"
def triage_rule_logs(mo2_root, profile_dir, skse_log_dir):
    from modops import implicit_game_plugins
    ini = _try(lambda: rtext(Path(mo2_root, "ModOrganizer.ini"), "utf-8-sig"), "", OSError)
    game = _QR128.search(ini)
    if active := {p.casefold() for p in active_plugins_list(profile_dir)}:  # no plugins.txt: nothing can be attributed
        active |= {p.casefold() for p in implicit_game_plugins(SimpleNamespace(game=Path(game[1]) if game else None))}
    total = dict.fromkeys(_QT10, 0)
    logs = {}
    for name in _QT9:
        text, prob = read_run_log(path := Path(skse_log_dir, E4X_LOGS[name]))
        logs[name] = row = {"status": prob or "READ", "path": str(path), **dict.fromkeys(total, 0), "samples": {}}
        for line in (text or "").splitlines():
            if "MergeMapper" in line or nany((rx.search(line) for rx in (_RULE_FAIL, _E4X_BENIGN, _E4X_ERR, _E4X_WARN))): continue
            bucket = _rule_bucket(_QR129.sub("", line), active)
            row[bucket], total[bucket] = row[bucket] + 1, total[bucket] + 1
            if llt(kept := row["samples"].setdefault(bucket, []), 5): kept.append(line.strip()[:300])
    failed = Counter(_QR130.findall(read_run_log(Path(skse_log_dir, E4X_LOGS["spid"]))[0] or ""))
    dead = []
    for ini, count in sorted(failed.items()):
        if path := nx((p for mod in enabled_mods(profile_dir) if isf(p := Path(mo2_root, "mods", mod, ini)))):
            rules = len(_QR131.findall(path.read_text("utf-8-sig", "replace")))
            if 0 < rules <= count: dead.append('{} ({}, {}/{})'.format(ini, path.parent.name, rules, rules))
    return {**total, "logs": logs, "dead_inis": dead}
def dead_rule_file(text, ids_of):
    rules = _QR132.findall(text)
    for form in rules:
        if not (m := _QR133.fullmatch(form)) or (ids := ids_of(m[2].casefold())) is None: return False
        if {(n := int(m[1], 16)) & 0xFFFFFF, n & 0xFFF} & ids: return False
    return bool(rules)
def dead_rule_files(mo2_root, profile_dir, hidden=()):
    from modops_stability import scan_formids
    mods, active, cache = [Path(mo2_root, "mods", n) for n in enabled_mods(profile_dir)], {p.casefold() for p in active_plugins_list(profile_dir)}, {}
    def ids_of(name):
        if name not in cache:
            copies = [p for m in mods if isf(p := m / name)] if name in active else []
            found = [_try(lambda: set(scan_formids(p)["new_ids"]), None, Exception) for p in copies]
            cache[name] = None if not found or None in found else set().union(*found)  # any copy may win
        return cache[name]
    def dead(p): return _try(lambda: dead_rule_file(p.read_text("utf-8-sig"), ids_of), False, (OSError, ValueError))
    away = [(p, h) for p in map(Path, hidden) if isf(h := p.with_name(p.name + ".mohidden")) and nexi(p)]
    return [p for m in mods for p in sorted(m.glob("*_DISTR.ini")) if dead(p)], [p for p, h in away if not dead(h)]
def bodyslide_uncovered_rows(mo2_root, uncovered):
    def built(mod): return any(extcf(p) == ".nif" for p in (Path(mo2_root, "mods", mod, "meshes")).rglob("*"))
    return [{"mod": m, "status": "INFO" if _JEWELRY.search(m) and built(m) else "WARN"} for m in uncovered]
def _ess_header(path):
    from modops_vfs_engine import MAX_HEADER, SAVE_MAGIC, Cursor, SaveFormatError
    with Path(path).open("rb") as f:
        if f.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        if not 36 <= (hsz := int.from_bytes(f.read(4), "little")) <= MAX_HEADER or lne(hdr := f.read(hsz),
                hsz): raise SaveFormatError("invalid or truncated save header")
    h = Cursor(hdr)
    def ws(): return dec_r(h.take(h.number("<H")))
    version, number, player, level, location = h.number("<I"), h.number("<I"), ws(), h.number("<I"), ws()
    return mk('header_size version save_number player level location', hsz, version, number, player, level, location)
_HINT_ROUTES, _TOUR_DEFECT_CLASS, _DEFECT_ROUTES = ({k: tuple(v) for k, v in vit(_LG, n)} for n in _QT8)
def classify_live_failures(res, *, tour_receipt=None):
    res = res if is_dict(res) else {}
    def _d(m, k): return v if is_dict(m) and is_dict(v := m.get(k)) else {}
    gates = _d(res, "log_gates")
    tour = tour_receipt or {}
    findings = []
    seen = set()
    e4 = _d(gates, "e4")
    shots = gseq(res, "screenshots")
    def add(fc, sev, why, culprit=None, tool=None, act="inspect", ev=()):
        if (k := (fc, str(why), culprit or "", tool or "", act)) not in seen:
            seen.add(k)
            findings.append(mk('failure_class severity reason culprit tool action evidence',
                fc, sev, str(why), culprit, tool, act, [str(x)[:240] for x in list(ev)[:8]],
            ))
    if dlls := list(gseq(res, "dlls")):
        add("skse_dll_failure", "blocking", "DLL_DIALOG", res.get("probable_mod"), None, "skse_dll_quarantine", dlls)
    for k, dft in _QT7:
        if geq(g := _d(e4, k), "status", "FAIL"):
            add("skse_dll_failure", "blocking", g.get("reason") or dft, act="skse_scan", ev=gseq(g, "evidence"))
    if geq(g := _d(e4, "skse_inactive"), "status", "REPORTED"):
        add("skse_dll_failure", "warning", "SKSE_PLUGIN_INACTIVE", act="skse_scan", ev=[r.get("line") for r in (gseq(g, "inactive"))[:4]])
    if rej := _d(_d(res, "evidence"), "coc_on_load").get("rejected_lines"):
        add("skse_dll_failure", "blocking", "COC_PLUGIN_REJECTED", act="skse_scan", ev=rej)
    cmap = _d(_d(res, "crash"), "mapping")
    dx = _d(res, "crash_diagnosis")
    culp = nx((m for m in (res.get("frozen_mod"), cmap.get("probable_mod"),
        _d(res, "triage").get("probable_mod"), res.get("probable_mod")) if m and m != "unknown"))
    if geq(res, "status", "CRASH") or geq(dx, "status", "DIAGNOSED"):
        add("crash_attribution", "blocking", res.get("reason") or dx.get("exception") or "CRASH", culp, None,
            "crash_quarantine" if culp else "crash_triage", [x for x in (cmap.get("via"), dx.get("module"), *(gseq(dx, "top_frames"))[:3]) if x])
        for h in gseq(dx, "hints"):
            if r := _HINT_ROUTES.get(h.get("code")): add(r[0], "warning", "CRASH_HINT_" + h["code"], culp, r[1], r[2], [gstr(h, "hint")])
    for d in gseq(res, "blocking_defects"):
        if r := _DEFECT_ROUTES.get(d.get("code")): add(r[0], "blocking", d["code"], None, r[1], r[2], gseq(d, "captures"))
    if purp := [s.get("label") or s.get("path") for s in shots if (gnum(_d(s, "image"), "purple_share")) > 0.01]:
        add("texture_pbr_error", "blocking", "PURPLE_TEXTURE_SHARE", None, "pgpatcher", "texture_qa", purp)
    if geq(cs := _d(e4, "community_shaders"), "status", "FAIL"):
        ev = gseq(cs, "evidence")
        add("render_display_config", "blocking", cs.get("reason") or "CS_INIT_OR_COMPILE_ERROR", act="display_tune", ev=ev)
        if any(_PBR_RX.search(str(ln)) for ln in ev): add("texture_pbr_error", "blocking", "PBR_SHADER_ERROR", None, "pgpatcher", "texture_qa", ev)
    if gin(cht := _d(e4, "cs_cht"), "status", _QT4) and gnin(cht, "reason", _QT6):
        ev = gseq(cht, "evidence")
        add("cht_glyph_leak", "blocking" if veq(cht, "status", "FAIL") else "warning", cht.get("reason") or "CS_CHT_ERROR",
            None, "cht_fill", "fonts" if "atlas" in str(ev) else "cht_fill", ev)
    for chk in gseq(_d(res, "ui_qa"), "checks"):
        if gne(chk, "status", "FAIL"): continue
        _c0 = chk.get
        nm = text_of(_c0("name"))
        rsn = text_of(_c0("reason"))
        if rsn == "LANGUAGE_FAIL" or geq(_d(_d(_d(chk, "verdict"), "parts"), "language"), "status", "FAIL"):
            add("cht_glyph_leak", "blocking", f"UI_CHT_{nm.upper()}", None, "cht_fill", "cht_fill", [_c0("screenshot") or nm])
        if rsn in _QT134:
            add("mcm_ini_drift", "blocking", rsn, act="mcm_ini_sync", ev=[_c0("screenshot") or nm])
        if rsn == "MAP_VIEWPORT_BLANK_OR_HAZE":
            add("render_display_config", "blocking", rsn, act="display_tune", ev=[_c0("screenshot") or nm])
        if nm.startswith("mcm"): add("mcm_ini_drift", "blocking", f"MCM_CHECK_{nm.upper()}", act="mcm_ini_sync", ev=[rsn or nm])
    for row in (ts if is_seq(ts := tour.get("settings")) else ()):
        if is_seq(row) and lge(row, 3) and vnin(row, 1, (None, row[2])):
            add("mcm_ini_drift", "warning", f"INI_DRIFT_{row[0]}", act="mcm_ini_sync", ev=['{}: want={} got={}'.format(row[0], row[1], row[2])])
    for k in _QT5:
        if gin(g := _d(gates, k), "status", _QT4) and g.get("blocking"):
            _c1 = g.get
            add("animation_spell_papyrus", "blocking", _c1("reason") or k.upper(), None, "pandora", "tool_rebuild",
                _c1("error_lines") or _c1("blocking_lines") or _c1("regressions") or ())
    if geq(g := _d(gates, "tdm"), "status", "REPORTED"):
        add("animation_spell_papyrus", "warning", "TDM_API_ERRORS", None, "pandora", "tool_rebuild", gseq(g, "api_errors"))
    if geq(pap := _d(e4, "papyrus"), "status", "FAIL"):
        add("animation_spell_papyrus", "blocking", pap.get("reason") or "PAPYRUS_STACK_DUMP",
            None, "conflict_patch", "papyrus_script_triage", gseq(pap, "evidence"))
    if ub := pap.get("unbound_scripts"):
        add("animation_spell_papyrus", "warning", "PAPYRUS_UNBOUND_SCRIPTS", None, "conflict_patch", "papyrus_script_triage", ub)
    if dead := _d(gates, "rule_triage").get("dead_inis"):
        add("animation_spell_papyrus", "warning", "DEAD_SPID_RULE_INI", act="spid_rule_hide", ev=dead)
    for k, v in _d(res, "combat_vision").items():
        if k.startswith("tpose-") and is_dict(v) and geq(v, "status", "FAIL"):
            add("animation_spell_papyrus", "blocking", f"COMBAT_{k.upper()}", None, "pandora", "tool_rebuild", [v.get("reason") or k])
    if gin(trp := _d(e4, "trp"), "status", _QT4) and trp.get("blocking"):
        add("render_display_config", "blocking", trp.get("reason") or "TRP_ERROR", act="trp_reconfigure", ev=gseq(trp, "evidence"))
    perf = _d(res, "perf")
    if geq(perf, "status", "FAIL") or text_of(res.get("reason")).startswith(_QT3):
        add("render_display_config", "blocking", perf.get("reason") or res.get("reason") or "PERF_FLOOR_FAIL",
            act="c1_demote", ev=[text_of(perf.get("frame_time"))])
    if geq(fq := _d(res, "focus_qa"), "status", "FAIL"):
        add("render_display_config", "blocking", fq.get("reason") or "FOCUS_LOSS_FREEZES_THE_GAME", act="display_tune", ev=[gstr(fq, "error")])
    if vfw := sorted({w for s in shots for w in gseq(_d(_d(s, "image"), "visual_fidelity"), "warnings")}):
        add("render_display_config", "warning", "VISUAL_FIDELITY_DRIFT", act="display_tune", ev=vfw)
    for sid, row in (_d(tour, "stops") or _d(tour, "rows")).items():
        if ndict(row) or gnin(row, "status", _QT2): continue
        for df in gseq(row, "defects"):
            fc, tn, act = _TOUR_DEFECT_CLASS.get(df, _QT1)
            mods = gseq(_d(row, "mods"), df)
            add(fc, "blocking" if vin(row, "status", _QT0) else "warning", f"TOUR_{df.upper()}", mods[0] if mods else None, tn, act, [f"{sid}: {df}"])
    if geq(end := _d(tour, "endurance"), "status", "FAIL"):
        add("tour_visual_defect", "blocking", "TOUR_ENDURANCE_FAIL", act="endurance_triage", ev=gseq(end, "bad"))
    return mk('schema status failure_classes findings',
        "modops.live-diagnosis.v1", "DEFECTS_FOUND" if findings else "CLEAN", sorted({f["failure_class"] for f in findings}), findings,
    )
