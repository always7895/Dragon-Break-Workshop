"""Log gates read after the game has closed (world QA)."""
from modops_stability import _try
import ctypes, hashlib, json, ntpath, os, re, tempfile, time, uuid
from datetime import datetime
from pathlib import Path
from modops_autodebug import section_header
from modops_shared import read_json_or
ALLOWLIST_FILE, MAX_LOG_BYTES, MAX_LISTED = Path(__file__).resolve().parent.parent / "config" / "log-gate-allowlists.json", 16_000_000, 40
_LEVEL, _BDI_FAIL, _BDI_OTHER, _OAR_BLOCK = re.compile(r"\[(trace|debug|info|warn(?:ing)?|error|critical|fatal|[TDIWECF])\]", re.I), re.compile(r'Fail to Inject a (event|variable) "([^"]+)" to graph "([^"]+)"'), re.compile(r"\[(?:E|C|F|error|critical|fatal)\]|failed!", re.I), re.compile(r"\] Creating replacement animations for ")
_PATCH_FAILURE = re.compile(r"(?i)(\bMod \"[^\"]+\"|\bpatch\b).*\b(FAILED|missing)\b|\b(FAILED|missing)\b.*\bpatch\b")
PAPYRUS_STAMP, PAPYRUS_LOG = "%m/%d/%Y - %I:%M:%S%p", ("Logs", "Script", "Papyrus.0.log")
_PAPYRUS_ENTRY = re.compile(r"^\[(\d{2}/\d{2}/\d{4} - \d{2}:\d{2}:\d{2}[AP]M)\] (.*)$")
_PAPYRUS_STACK_MARK, _PAPYRUS_DUMP_TEXT = re.compile(r"^stack:\s*$", re.I), re.compile(r"\b(dumping stacks?|stack dump)\b", re.I)
_PAPYRUS_FRAME, _PAPYRUS_OWNER, _PAPYRUS_QUEST = re.compile(r'\.(\w+)\.\w+\(\)\s+-\s+"([^"]*)"'), re.compile(r"^\[(.*?)\]\.\w+\.\w+\(\)\s+-\s+\""), re.compile(r"(?:^|\s)quest\s+(\S+)\s+\(")
_D3DX9_HOOK, _D3DX9_FAILED = re.compile(r"registering preload hook\s*$", re.I), re.compile(r"\bfail", re.I)
_CS_LINE, _CS_FRAMEGEN, _CS_UPSCALER = re.compile(r"^\[\d{2}:\d{2}:\d{2}\.\d{3}\] \[ *\d+ *\] \[([IWEDC])\] (.*)$"), re.compile(r"\[Frame Generation\] Frame Generation enabled"), re.compile(r"\[Streamline\] DLSS is available|\[Upscaling\].*\b(enabled|active)\b", re.I)
_CS_LOCALE, _NGIO_ERROR = re.compile(r"^\[I18n\] (?:Switched to locale '|Initialized\. Locale: )([\w-]+)"), re.compile(r"\[(?:error|critical)\]|appears to have frozen", re.I)
_SKSE_PLUGIN_LIST, _SKSE_PLUGIN_MAP, _SKSE_MISSING_SLOTS = re.compile(r"^Loading plugin list:\s*$"), re.compile(r"^\s*\((\d+) -> (\d+)\)\s+(.+?)\s*$"), ("255", "65535")
def load_allowlists(path=None): return data if isinstance(data := json.loads(Path(path or ALLOWLIST_FILE).read_text(encoding="utf-8-sig")), dict) else {}
def _severity(line): return m.group(1).lower() if (m := _LEVEL.search(line)) else None
def _is_error(line): return (sev := _severity(line)) in ("e", "c", "f", "error", "critical", "fatal") or (sev is None and bool(re.search(r"\b(error|fatal|exception|failed)\b", line, re.I)))
def read_run_log(path, launched_at=None):
    path = Path(path)
    try:
        info = path.stat()
        if launched_at is not None and info.st_mtime < launched_at: return None, "STALE_LOG"
        if info.st_size > MAX_LOG_BYTES: return None, "LOG_EXCEEDS_REVIEW_BOUND"
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
    except FileNotFoundError: return None, "LOG_MISSING"
    except OSError as exc: return None, "LOG_UNREADABLE:" + type(exc).__name__
    return (text, None) if text.strip() else (None, "EMPTY_LOG")
def _unverified(path, reason, gate_reason): return {"status": "UNVERIFIED", "reason": gate_reason, "detail": reason, "path": str(path), "blocking": True}
def gate_oar(text):
    lines = text.splitlines()
    errors = [l[:300] for l in lines if _is_error(l)]
    blocks = sum(1 for l in lines if _OAR_BLOCK.search(l))
    bad = bool(errors) or blocks < 1
    return {"errors": len(errors), "error_lines": errors[:MAX_LISTED], "replacement_blocks": blocks, "status": "UNVERIFIED" if bad else "PASS", "reason": "OAR_LOG_GATE" if bad else "OAR_LOG_CLEAN", "blocking": bad, **({"detail": "errors" if errors else "no Creating replacement animations block"} if bad else {})}
def bdi_baseline_pairs(allow): return {(str(p.get("kind", "event")).casefold(), str(p["name"] if "name" in p else p["event"]).casefold(), str(p["graph"]).casefold()): g.get("reason") for g in allow.get("bdi_baseline") or [] for p in g.get("pairs") or []}
def gate_bdi(text, allow):
    baseline, seen, regressions, known = bdi_baseline_pairs(allow), set(), [], 0
    for line in text.splitlines():
        if (found := _BDI_FAIL.search(line)):
            kind, name, graph = found.groups()
            key, row = (kind.casefold(), name.casefold(), graph.casefold()), {"kind": kind, "event": name, "graph": graph}
        elif _BDI_OTHER.search(line):
            norm = " ".join(line.split())[:300]
            key, row = ("error", norm.casefold(), ""), {"kind": "error", "line": norm}
        else: continue
        if key not in seen:
            seen.add(key)
            if key in baseline: known += 1
            else: regressions.append(row)
    bad = bool(regressions)
    return {"failures_seen": len(seen), "baseline_pairs": len(baseline), "allowlisted": known, "regressions": regressions[:MAX_LISTED], "regression_count": len(regressions), "status": "UNVERIFIED" if bad else "PASS", "reason": "BDI_LOG_GATE" if bad else "BDI_BASELINE_ONLY", "blocking": bad}
def gate_pandora(text, allow, patch_codes=()):
    rules = [re.compile(i["pattern"]) for i in allow.get("pandora_warn_allowlist") or []]
    warns = [l.rstrip() for l in text.splitlines() if l.startswith(("WARN", "ERROR", "FATAL"))]
    codes = [re.compile(r"\b" + re.escape(str(c)) + r"\b", re.I) for c in patch_codes]
    unlisted, blocking, listed = [], [], 0
    for line in warns:
        if any(r.search(line) for r in rules):
            listed += 1
            continue
        unlisted.append(line[:300])
        if line.startswith(("ERROR", "FATAL")) or _PATCH_FAILURE.search(line) or (re.search(r"(?i)\b(FAILED|missing)\b", line) and any(c.search(line) for c in codes)): blocking.append(line[:300])
    return {"warn_lines": len(warns), "allowlisted": listed, "unlisted": unlisted[:MAX_LISTED], "unlisted_count": len(unlisted), "blocking_lines": blocking[:MAX_LISTED], "status": "UNVERIFIED" if blocking else ("PASS" if not unlisted else "REPORTED"), "reason": "PANDORA_LOG_GATE" if blocking else ("PANDORA_WARN_ALLOWLISTED" if not unlisted else "PANDORA_WARN_UNLISTED"), "blocking": bool(blocking)}
def gate_tdm(text, allow, plugins=None):
    ignore = [re.compile(re.escape(str(i["pattern"])), re.I) for i in allow.get("tdm_ignore") or [] if not i.get("absent_dll") or (plugins is not None and str(i["absent_dll"]).casefold() not in plugins)]
    unique = sorted({re.sub(r"^\[[^\]]*\] \[[^\]]*\] ", "", l)[:300] for l in text.splitlines() if _severity(l) in ("w", "warn", "warning", "e", "error", "c", "critical", "f", "fatal") and re.search(r"\bAPI\b|Failed to", l) and not any(r.search(l) for r in ignore)})
    return {"status": "PASS" if not unique else "REPORTED", "reason": "TDM_API_CLEAN" if not unique else "TDM_API_ERRORS", "api_errors": unique[:MAX_LISTED], "blocking": False}
def evaluate(skse_dir, launched_at, *, pandora_log=None, allow=None, patch_codes=(), oar=True, bdi=True, tdm=True, plugins=None):
    allow, skse_dir, out, blockers = (allow if allow is not None else load_allowlists()), Path(skse_dir), {"launched_at": launched_at}, []
    for name, on, fnm, greason, fn in (("oar", oar, "OpenAnimationReplacer.log", "OAR_LOG_GATE", gate_oar), ("bdi", bdi, "BehaviorDataInjector.log", "BDI_LOG_GATE", lambda t: gate_bdi(t, allow)), ("tdm", tdm, "TrueDirectionalMovement.log", "TDM_LOG_GATE", lambda t: gate_tdm(t, allow, plugins))):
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
        out["pandora"] = {"status": "REPORTED", "reason": "PANDORA_LOG_" + prob, "blocking": False, "path": str(pandora_log)} if text is None else {**gate_pandora(text, allow, patch_codes), "path": str(pandora_log)}
        if out["pandora"].get("blocking"): blockers.append(out["pandora"]["reason"])
    else: out["pandora"] = {"status": "N/A", "reason": "no_pandora_output", "blocking": False}
    return {**out, "blockers": blockers, "status": "UNVERIFIED" if blockers else "PASS", "reason": blockers[0] if blockers else "LOG_GATES_CLEAN"}
def summary_lines(gates):
    lines = [f"[world] log gate {n}: {r.get('status')} {r.get('reason')}" + (f" ({r['detail']})" if r.get("detail") else "") for n in ("oar", "bdi", "pandora", "tdm") for r in [gates.get(n) or {}] if r.get("status") not in ("PASS", "N/A", None)]
    return lines + [f"[world] log gate {n}: {r.get('status')} {r.get('reason')}" for n, r in sorted((gates.get("e4") or {}).items()) if isinstance(r, dict) and r.get("status") != "PASS"]
def enabled_plugin_dlls(ctx):
    from modops_conflicts import profile_mods
    roots = [Path(ctx.mo2) / "mods" / n for n, on in profile_mods(ctx.profile_dir) if on] + [Path(ctx.mo2) / "overwrite", Path(ctx.game) / "Data"]
    return {p.name.casefold() for r in roots for p in (r / "SKSE" / "Plugins").glob("*.dll")}
def evaluate_run(ctx, launched_at, *, allow=None):
    try:
        plugins, output = enabled_plugin_dlls(ctx), Path(ctx.mo2) / "mods" / "Pandora Output"
        rows = read_json_or(output / "Pandora_Engine" / "ActiveMods.json", [])
        codes = [r["code"] for r in rows if isinstance(r, dict) and r.get("active") and r.get("code")] if isinstance(rows, list) else []
        engine = output / "Engine.log"
        return evaluate(Path(ctx.ini) / "SKSE", launched_at, pandora_log=engine if engine.parent.is_dir() else None, allow=allow, patch_codes=codes, oar="openanimationreplacer.dll" in plugins, bdi="behaviordatainjector.dll" in plugins, tdm="truedirectionalmovement.dll" in plugins, plugins=plugins)
    except Exception as exc: return {"status": "UNVERIFIED", "reason": "LOG_GATES_UNVERIFIED", "error": f"{type(exc).__name__}: {exc}", "blockers": ["LOG_GATES_UNVERIFIED"]}
def _e4_unverified(reason, **extra): return {"status": "UNVERIFIED", "reason": reason, "blocking": True, "evidence": [], **extra}
def _papyrus_entries(text):
    entries = []
    for line in text.splitlines():
        if (found := _PAPYRUS_ENTRY.match(line)): entries.append({"stamp": found.group(1), "message": found.group(2), "stack": False, "frames": []})
        elif entries and _PAPYRUS_STACK_MARK.match(line): entries[-1]["stack"] = True
        elif entries and entries[-1]["stack"] and line[:1] in ("\t", " "): entries[-1]["frames"].append(line.strip())
    for e in entries:
        if _PAPYRUS_DUMP_TEXT.search(e["message"]): e["stack"] = True
    return entries
def _papyrus_in_window(stamp, since): return _try(lambda: since is None or datetime.strptime(stamp, PAPYRUS_STAMP) >= since, True, ValueError)
def _papyrus_scripts(frames): return [m.group(1) for m in map(_PAPYRUS_FRAME.search, frames) if m and m.group(2) != "<native>"]
def _papyrus_script(frames): return next(iter(_papyrus_scripts(frames)), "")
def _papyrus_qa_or_unattributed(frames): return not (scripts := _papyrus_scripts(frames)) or any(s.lower().startswith("modopsqa") for s in scripts)
def _papyrus_quest(frames):
    for frame in frames:
        if (m := _PAPYRUS_FRAME.search(frame)) and m.group(2) != "<native>":
            if not (owner := _PAPYRUS_OWNER.match(frame)): return ""
            if (q := _PAPYRUS_QUEST.search(owner.group(1))): return q.group(1)
            return bare.group(1) if (bare := re.match(r"(\S+)\s+\([0-9A-Fa-f]+\)$", owner.group(1))) else ""
    return ""
def _papyrus_listed(entry, rules):
    script, quest = _papyrus_script(entry["frames"]), _papyrus_quest(entry["frames"])
    return any(msg.search(entry["message"]) and scope.fullmatch(script) and (owner is None or (quest and owner.fullmatch(quest))) for msg, scope, owner in rules)
def gate_papyrus(text, allow=None, since=None):
    rules = [(re.compile(i["pattern"]), re.compile(i["script"], re.I), re.compile(i["quest"], re.I) if i.get("quest") else None) for i in (allow or {}).get("papyrus_stack_allowlist") or [] if i.get("script")]
    if not (entries := _papyrus_entries(text)): return _e4_unverified("PAPYRUS_FORMAT_UNKNOWN")
    if not (entries := [e for e in entries if _papyrus_in_window(e["stamp"], since)]): return _e4_unverified("PAPYRUS_NO_ENTRIES_IN_WINDOW")
    blocks = [e for e in entries if e["stack"]]
    unlisted = [e for e in blocks if not _papyrus_listed(e, rules)]
    fatal = [e for e in unlisted if _PAPYRUS_DUMP_TEXT.search(e["message"]) or _papyrus_qa_or_unattributed(e["frames"])]
    errors = sum(1 for e in entries if e["message"].lower().startswith("error:"))
    evidence = [f"errors={errors} stack_blocks={len(blocks)} unlisted={len(unlisted)} blocking={len(fatal)}"]
    for e in unlisted[:MAX_LISTED]:
        evidence.append(f"[{e['stamp']}] {e['message']}"[:300])
        evidence.extend(f"    {f}"[:300] for f in e["frames"][:2])
    return {"errors": errors, "stack_blocks": len(blocks), "unlisted_stack_blocks": len(unlisted), "blocking_stack_blocks": len(fatal), "evidence": evidence, "status": "FAIL" if fatal else "PASS", "reason": "PAPYRUS_STACK_DUMP" if fatal else ("PAPYRUS_UNLISTED_REPORT_ONLY" if unlisted else "PAPYRUS_NO_UNLISTED_STACK"), "blocking": bool(fatal)}
def gate_d3dx9_preload(text):
    lines = [l.strip() for l in text.splitlines()]
    for i, line in enumerate(lines):
        if _D3DX9_HOOK.search(line):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            ev = [line[:300], nxt[:300]]
            if nxt.casefold() == "success": return {"status": "PASS", "reason": "D3DX9_PRELOAD_OK", "blocking": False, "evidence": ev}
            return {'status': 'FAIL', 'reason': 'D3DX9_PRELOAD_FAILED', 'blocking': True, 'evidence': ev} if _D3DX9_FAILED.search(nxt) else _e4_unverified('D3DX9_PRELOAD_NOT_CONFIRMED', evidence=ev)
    return _e4_unverified("D3DX9_PRELOAD_LINE_NOT_FOUND")
def _cs_is_error(level, message): return level in ("E", "C") or (level == "W" and bool(re.search(r"(?i)\b(fail\w*|error)\b", message) and re.search(r"(?i)shader", message) and re.search(r"(?i)compil", message)))
def _last_session(text, header): return text[text.rfind("\n", 0, i) + 1:] if (i := text.rfind(header)) >= 0 else text  # appended logs: judge only the newest launch
def _cs_expect_fg(ctx):
    try:
        import modops_stability as st
        p = st._find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json") if hasattr(ctx, "mo2") and hasattr(ctx, "profile_dir") else None
        up = (json.loads(p.read_text(encoding="utf-8-sig")).get("Upscaling") or {}) if p else {}
        return up.get("frameGenerationMode", 1) != 0
    except Exception: return True
def gate_community_shaders(text, *, expect_fg=True):
    if not (rows := [m.groups() for m in (_CS_LINE.match(l) for l in _last_session(text, "CommunityShaders v").splitlines()) if m]): return _e4_unverified("CS_FORMAT_UNKNOWN")
    errors, fg, up = [f"[{lv}] {msg}"[:300] for lv, msg in rows if _cs_is_error(lv, msg)], [msg for _, msg in rows if _CS_FRAMEGEN.search(msg)], [msg for _, msg in rows if _CS_UPSCALER.search(msg)]
    ev = [f"errors={len(errors)} frame_generation={len(fg)} upscaler={len(up)}", *errors[:MAX_LISTED]]
    if errors: return {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR", "blocking": True, "evidence": ev, "errors": len(errors)}
    missing = ",".join(n for n, found in ((("frame_generation", fg), ("upscaler", up)) if expect_fg else (("upscaler", up),)) if not found)
    return _e4_unverified("CS_ACTIVE_NOT_CONFIRMED", detail=missing, evidence=ev) if missing else {"status": "PASS", "reason": "CS_CLEAN_ACTIVE", "blocking": False, "evidence": ev}
def gate_cs_cht(text):  # zh_TW is the last locale CS switched to, its CJK font atlas was rebuilt, and no init or zh_TW I18n problem is logged
    if not (rows := [m.groups() for m in (_CS_LINE.match(l) for l in _last_session(text, "CommunityShaders v").splitlines()) if m]): return _e4_unverified("CS_FORMAT_UNKNOWN")
    bad, locs, atlas = [f"[{lv}] {msg}"[:300] for lv, msg in rows if _cs_is_error(lv, msg) or (lv in ("W", "E", "C") and "[I18n]" in msg and "zh_TW" in msg)], [m.group(1) for _, msg in rows if (m := _CS_LOCALE.search(msg))], any("Rebuilt font atlas with locale glyph support for 'zh_TW'" in msg for _, msg in rows)
    ev = [f"locale={locs[-1] if locs else None} cjk_atlas={atlas} problems={len(bad)}", *bad[:MAX_LISTED]]
    if bad: return {"status": "FAIL", "reason": "CS_CHT_INIT_ERROR", "blocking": True, "evidence": ev, "errors": len(bad)}
    return {"status": "PASS", "reason": "CS_CHT_ACTIVE", "blocking": False, "evidence": ev} if locs[-1:] == ["zh_TW"] and atlas else _e4_unverified("CS_CHT_NOT_CONFIRMED", evidence=ev)
def gate_grass_cache(text):  # NGIO-NG.log: Grass Cache Helper NG detected, the cache enabled and indexed, and no NGIO error or freeze
    from modops_ngio import CACHE_ENABLED_LINE, CACHE_INDEX_RE
    text = _last_session(text, "NGIO-NG v")
    errors, idx, helper = [l.strip()[:300] for l in text.splitlines() if _NGIO_ERROR.search(l)], re.findall(CACHE_INDEX_RE, text), "Grass Cache Helper NG detected" in text
    ev = [f"helper={helper} enabled={CACHE_ENABLED_LINE in text} indexed_files={idx[-1][0] if idx else 0} worldspaces={idx[-1][1] if idx else 0} errors={len(errors)}", *errors[:MAX_LISTED]]
    if errors: return {"status": "FAIL", "reason": "GRASS_CACHE_RUNTIME_ERROR", "blocking": True, "evidence": ev, "runtime_evidence": "UNVERIFIED"}
    return {"status": "PASS", "reason": "GRASS_CACHE_LOADED", "blocking": False, "evidence": ev, "runtime_evidence": "VERIFIED"} if helper and CACHE_ENABLED_LINE in text and idx and int(idx[-1][0]) > 0 else _e4_unverified("GRASS_CACHE_NOT_CONFIRMED", evidence=ev, runtime_evidence="UNVERIFIED")
def frame_generation_enabled(ctx, launched_at):
    text, _ = read_run_log(Path(ctx.ini) / "SKSE" / "CommunityShaders.log", launched_at)
    return bool(text) and _CS_FRAMEGEN.search(_last_session(text, "CommunityShaders v")) is not None
def _skse_plugin_map(log_text):
    lines = log_text.splitlines()
    if not (starts := [i for i, l in enumerate(lines) if _SKSE_PLUGIN_LIST.match(l.strip())]): return None
    rows = []
    for l in lines[starts[-1] + 1:]:
        if not (m := _SKSE_PLUGIN_MAP.match(l)): break
        rows.append(m.groups())
    return rows or None
def skse_cosave_problems(log_text): return [f"({o} -> {n})\t{name}"[:300] for o, n, name in (_skse_plugin_map(log_text) or [] if log_text else []) if n in _SKSE_MISSING_SLOTS]
def gate_skse_cosave(text):
    if not text: return _e4_unverified("SKSE_LOG_FORMAT_UNKNOWN")
    if _skse_plugin_map(text) is None: return _e4_unverified("SKSE_PLUGIN_LIST_NOT_FOUND", detail=f"no co-save was loaded in this run ({sum(1 for l in text.splitlines() if l.strip() == 'Saving plugin list:')} co-save(s) written)")
    if (problems := skse_cosave_problems(text)): return {"status": "FAIL", "reason": "SKSE_COSAVE_MISSING_PLUGIN", "blocking": True, "evidence": problems[:MAX_LISTED], "problems": len(problems)}
    return {"status": "PASS", "reason": "SKSE_PLUGIN_LIST_CLEAN", "blocking": False, "evidence": ["plugin list block present; no plugin maps to a missing slot (provisional)"]}
def evaluate_e4(ctx, launched_at, *, allow=None):
    names, out = ("papyrus", "engine_fixes_preload", "community_shaders", "skse_cosave", "cs_cht", "grass_cache"), {}
    try:
        allow, since, ini_skse = (allow if allow is not None else load_allowlists()), (datetime.fromtimestamp(launched_at) if launched_at is not None else None), Path(ctx.ini) / "SKSE"
        specs = (("papyrus", Path(ctx.ini).joinpath(*PAPYRUS_LOG), "PAPYRUS", lambda t: gate_papyrus(t, allow, since)), ("engine_fixes_preload", Path(ctx.game) / "d3dx9_42.log", "D3DX9_42", gate_d3dx9_preload), ("community_shaders", ini_skse / "CommunityShaders.log", "CS", lambda t: gate_community_shaders(t, expect_fg=_cs_expect_fg(ctx))), ("skse_cosave", ini_skse / "skse64.log", "SKSE", gate_skse_cosave), ("cs_cht", ini_skse / "CommunityShaders.log", "CS_CHT", gate_cs_cht), ("grass_cache", ini_skse / "NGIO-NG.log", "GRASS", gate_grass_cache))
    except Exception as exc: return {n: _e4_unverified("E4_GATES_ERROR", error=f"{type(exc).__name__}: {exc}") for n in names}
    for name, path, prefix, fn in specs:
        try:
            text, prob = read_run_log(path, launched_at)
            row = fn(text) if text is not None else _e4_unverified(f"{prefix}_{prob}")
        except Exception as exc: row = _e4_unverified(f"{prefix}_ERROR", error=f"{type(exc).__name__}: {exc}")
        out[name] = {**({"runtime_evidence": "UNVERIFIED"} if name == "grass_cache" else {}), **row, "path": str(path)}  # a missing or stale NGIO log is no runtime evidence
    return out
def merge_e4(gates, e4):
    gates["e4"] = e4
    failed = [n for n, r in sorted(e4.items()) if r.get("status") == "FAIL"]
    gates["e4_unverified"] = [n for n, r in sorted(e4.items()) if r.get("status") == "UNVERIFIED"]
    if failed:
        blockers = gates.setdefault("blockers", [])
        blockers.extend(e4[n].get("reason") or n.upper() for n in failed)
        gates["status"], gates["reason"] = "UNVERIFIED", blockers[0]
    return gates
SCHEMA, RECEIPT_NAME = "modops.shader-prewarm.v1", "modops-shader-prewarm.json"
VERSION_RE = re.compile(r"\[I\] CommunityShaders v(\d+(?:[-.]\d+)*)")
SAVED_MARK = "[I] Saved disk cache info (plugin version: "
MENU_MARK = "[I] NativeMenu: System menu hooks installed"
LEVEL_RE = re.compile(r"\[([IWEDCT])\] (.*)")
COMPILE_RE = re.compile(r"(?i)shader.*compil|compil.*shader")
FAIL_RE = re.compile(r"(?i)\b(fail\w*|error\w*)\b")
STATUSES = ("PASS", "FAIL_CS_ERROR", "TIMEOUT", "PROCESS_EXIT", "SKIPPED_CURRENT")
SHARING_VIOLATION, OPEN_EXISTING, GENERIC_READ, FILE_SHARE_READ = 32, 3, 0x80000000, 1
MAX_ERRORS = 20
def prewarm_key(cs_version, gpu_driver, preset_digest):
    parts = [str(cs_version).strip(), str(gpu_driver).strip(), str(preset_digest).strip()]
    if not all(parts): raise ValueError("prewarm key needs cs_version, gpu_driver and preset_digest")
    return hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()
def is_error(level, message):
    """Same rule as modops_loggates._cs_is_error: [E]/[C], or a failed shader compile."""
    if level in ("E", "C"): return True
    return level == "W" and bool(COMPILE_RE.search(message) and FAIL_RE.search(message))
def parse_log(text):
    out = {"version": None, "saved": False, "menu": False, "errors": []}
    for line in _last_session(text or "", "CommunityShaders v").splitlines():
        if out["version"] is None and (m := VERSION_RE.search(line)): out["version"] = m.group(1)
        out["saved"] = out["saved"] or SAVED_MARK in line
        out["menu"] = out["menu"] or MENU_MARK in line
        if (m := LEVEL_RE.search(line)) and is_error(*m.groups()): out["errors"].append(line.strip()[:300])
    out["errors"] = out["errors"][:MAX_ERRORS]
    return out
def cache_writers(cache_dir):
    """Files under cache_dir another process holds open for writing (share-read open fails with ERROR_SHARING_VIOLATION). Non-Windows hosts report none."""
    if os.name != "nt" or not os.path.isdir(cache_dir): return []
    import ctypes
    from ctypes import wintypes as w
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = w.HANDLE
    k32.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    busy = []
    for folder, _, names in os.walk(cache_dir):
        for name in names:
            path = os.path.join(folder, name)
            h = k32.CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)
            if h in (None, w.HANDLE(-1).value): busy += [path] if ctypes.get_last_error() == SHARING_VIOLATION else []
            else: k32.CloseHandle(h)
    return busy
def load_receipt(path):
    try:
        with open(path, encoding="utf-8") as src: data = json.load(src)
    except (OSError, ValueError): return {}
    return data if isinstance(data, dict) and data.get("schema") == SCHEMA else {}
def write_receipt(path, receipt):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".prewarm-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            json.dump(receipt, out, indent=2, sort_keys=True)
            out.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp): os.remove(tmp)
        raise
def run_prewarm(key_inputs, *, receipt_path, launch_menu, read_log, close_game, writers, clock=time.monotonic, sleep=time.sleep, poll_s=1.0, timeout_s=300.0, alive=lambda: True):
    """read_log must return only this run's log (modops_loggates.read_run_log), or a
    stale PASS log from the last launch would end the wait at once. writers() lists the
    ShaderCache files still open for writing (cache_writers bound to the cache folder)."""
    key = prewarm_key(**key_inputs)
    old = load_receipt(receipt_path)
    if old.get("key") == key and old.get("status") == "PASS": return {"status": "SKIPPED_CURRENT", "key": key, "errors": []}
    started, status, info, busy = clock(), "TIMEOUT", parse_log(""), []
    try:
        launch_menu()
        while True:
            info = parse_log(read_log())
            if info["errors"]:
                status = "FAIL_CS_ERROR"
                break
            marked = info["saved"] and info["menu"]
            busy = list(writers()) if marked else []
            if marked and not busy:
                status = "PASS"
                break
            if not alive():
                status = "PROCESS_EXIT"
                break
            if clock() - started >= timeout_s: break
            sleep(poll_s)
    finally: close_game()
    receipt = {"schema": SCHEMA, "key": key, "status": status,
               "inputs": {k: str(v) for k, v in sorted(key_inputs.items())},
               "cs_log_version": info["version"], "errors": info["errors"],
               "open_cache_writers": busy[:MAX_ERRORS],
               "elapsed_s": round(clock() - started, 3)}
    write_receipt(receipt_path, receipt)
    return {"status": status, "key": key, "errors": info["errors"], "cs_log_version": info["version"]}
CLOUD_TAG, CLOUD_TAG_MASK = 0x9000001A, 0xFFFF0FFF
RECALL_ON_DATA_ACCESS, ATTR_REPARSE = 0x00400000, 0x00000400
ONEDRIVE_ENV = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
FOLDERID_DOCUMENTS, FILE_FLAG_BACKUP_SEMANTICS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", 0x02000000
KLF_SUBSTITUTE_OK, KLF_NOTELLSHELL = 0x00000002, 0x00000080
WM_INPUTLANGCHANGEREQUEST, HKL_EN_US = 0x0050, 0x04090409
SMTO_ABORTIFHUNG, SEND_TIMEOUT_MS = 0x0002, 500
def is_cloud_tag(tag):
    """IO_REPARSE_TAG_CLOUD (0x9000001A) and CLOUD_1..CLOUD_F (0x9000101A..0x9000F01A)."""
    return (tag & CLOUD_TAG_MASK) == CLOUD_TAG
def _win_probe(path):
    """(attributes, reparse tag) of path itself via FindFirstFileW; None when it does not exist."""
    from ctypes import wintypes as w
    class FindData(ctypes.Structure):
        _fields_ = [("attrs", w.DWORD), ("times", w.DWORD * 6), ("size", w.DWORD * 2), ("tag", w.DWORD), ("res1", w.DWORD), ("name", w.WCHAR * 260), ("alt", w.WCHAR * 14)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.FindFirstFileW.restype, k32.FindFirstFileW.argtypes = w.HANDLE, (w.LPCWSTR, ctypes.c_void_p)
    k32.FindClose.argtypes = (w.HANDLE,)
    fd = FindData()
    handle = k32.FindFirstFileW(str(path), ctypes.byref(fd))
    if handle in (None, w.HANDLE(-1).value):
        err = ctypes.get_last_error()
        if err in (2, 3): return None
        raise OSError(err, "FindFirstFileW failed", str(path))
    k32.FindClose(handle)
    return fd.attrs, (fd.tag if fd.attrs & ATTR_REPARSE else 0)
def context_roots(ctx, root, save_roots):
    """Exact modops.Context runtime paths (WC-18): ROOT, mo2, ini, profile_dir, downloads, backup, save roots."""
    return [root, *(getattr(ctx, k, None) for k in ("mo2", "ini", "profile_dir", "downloads", "backup")), *save_roots]
def final_path(path):
    """GetFinalPathNameByHandleW: junctions and symlinks resolved; None when path cannot be opened."""
    from ctypes import wintypes as w
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = w.HANDLE
    k32.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    k32.GetFinalPathNameByHandleW.argtypes = (w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
    k32.CloseHandle.argtypes = (w.HANDLE,)
    handle = k32.CreateFileW(str(path), 0, 7, None, 3, FILE_FLAG_BACKUP_SEMANTICS, None)
    if handle in (None, w.HANDLE(-1).value): return None
    buf = ctypes.create_unicode_buffer(32768)
    try: n = k32.GetFinalPathNameByHandleW(handle, buf, 32768, 0)
    finally: k32.CloseHandle(handle)
    s = buf.value if n else None
    return s and ("\\\\" + s[8:] if s.startswith("\\\\?\\UNC\\") else s[4:] if s.startswith("\\\\?\\") else s)
def known_documents():
    """SHGetKnownFolderPath(FOLDERID_Documents): the real Documents folder, Known Folder Move included."""
    from ctypes import wintypes as w
    shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    shell.SHGetKnownFolderPath.restype = ctypes.c_long
    shell.SHGetKnownFolderPath.argtypes = (ctypes.c_void_p, w.DWORD, w.HANDLE, ctypes.POINTER(ctypes.c_void_p))
    ole.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    guid, out = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(FOLDERID_DOCUMENTS).bytes_le), ctypes.c_void_p()
    if shell.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) != 0:
        ole.CoTaskMemFree(out)
        return None
    try: return ctypes.wstring_at(out.value)
    finally: ole.CoTaskMemFree(out)
def _resolved(path, resolve):
    """Final path of the nearest existing node, with the missing tail re-appended."""
    for node in (path, *path.parents):
        if real := resolve(node): return Path(real) / path.relative_to(node)
    return path
def _under(path, roots):
    norm = os.path.normcase(str(path)).rstrip("\\/")
    return any(norm == r or norm.startswith(r + os.sep) for r in roots)
def _cloud_hit(path, real, clouds, probe):
    """ONEDRIVE_ENV_ROOT for either spelling, else the first cloud/recall ancestor of the resolved path."""
    if _under(path, clouds) or _under(real, clouds): return {"path": str(path), "reason": "ONEDRIVE_ENV_ROOT"}
    for node in (real, *real.parents):
        if node.parent == node: return None
        try: info = probe(node)
        except OSError as exc: return {"path": str(path), "ancestor": str(node), "reason": f"PROBE_FAILED:{exc.errno}"}
        if info and (info[0] & RECALL_ON_DATA_ACCESS or is_cloud_tag(info[1])): return {"path": str(path), "ancestor": str(node), "reason": f"CLOUD_REPARSE:{info[1]:#010x}"}
    return None
def guard_onedrive_runtime_paths(roots, *, probe=None, env=None, resolve=None, documents=None):
    """ONEDRIVE_MUTABLE_ROOT when a root (after junction resolution) or an ancestor is OneDrive, cloud-reparse
    or recall-on-access, or sits in a Documents folder that Known Folder Move put into OneDrive."""
    probe, env = probe or _win_probe, os.environ if env is None else env
    resolve = resolve or (final_path if os.name == "nt" else lambda p: None)
    documents = documents or (known_documents if os.name == "nt" else lambda: None)
    clouds = [os.path.normcase(os.path.abspath(env[k])).rstrip("\\/") for k in ONEDRIVE_ENV if env.get(k)]
    docs = documents()
    docs = docs and _resolved(Path(os.path.abspath(docs)), resolve)
    kfm = [os.path.normcase(str(docs)).rstrip("\\/")] if docs and _cloud_hit(docs, docs, clouds, probe) else []
    hits = []
    for root in roots:
        if not root:
            hits.append({"path": str(root), "reason": "UNRESOLVED_ROOT"})
            continue
        path = Path(os.path.abspath(root))
        real = _resolved(path, resolve)
        hit = {"path": str(path), "reason": "ONEDRIVE_KFM_DOCUMENTS"} if _under(real, kfm) else None
        if hit := hit or _cloud_hit(path, real, clouds, probe): hits.append(hit | ({"resolved": str(real)} if real != path else {}))
    return {"status": "FAIL" if hits else "PASS", "code": "ONEDRIVE_MUTABLE_ROOT" if hits else None, "hits": hits}
class WinInputApi:
    """Thin user32/kernel32 adapter; tests inject a fake with the same methods."""
    def __init__(self):
        from ctypes import wintypes as w
        self.u, self.k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
        self.u.GetForegroundWindow.restype = w.HWND
        self.u.GetKeyboardLayout.restype = self.u.LoadKeyboardLayoutW.restype = w.HKL
        self.u.LoadKeyboardLayoutW.argtypes, self.u.UnloadKeyboardLayout.argtypes = (w.LPCWSTR, w.UINT), (w.HKL,)
        self.u.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
        self.u.SendMessageTimeoutW.restype = w.LPARAM
        self.u.SendMessageTimeoutW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t))
        self.k.OpenProcess.restype = w.HANDLE
    def layout_list(self):
        buf = (ctypes.c_void_p * 64)()
        return tuple(v or 0 for v in buf[:self.u.GetKeyboardLayoutList(64, buf)])
    def foreground(self): return self.u.GetForegroundWindow() or 0
    def thread_layout(self, hwnd): return (self.u.GetKeyboardLayout(self.u.GetWindowThreadProcessId(hwnd, None)) or 0) if hwnd else 0
    def load(self, klid, flags): return self.u.LoadKeyboardLayoutW(klid, flags) or 0
    def unload(self, hkl): return bool(self.u.UnloadKeyboardLayout(hkl))
    def send(self, hwnd, msg, wp, lp):
        """SendMessageTimeoutW with SMTO_ABORTIFHUNG: a hung game window costs at most 500 ms, never a hang."""
        result = ctypes.c_size_t()
        return bool(self.u.SendMessageTimeoutW(hwnd, msg, wp, lp, SMTO_ABORTIFHUNG, SEND_TIMEOUT_MS, ctypes.byref(result)))
    def pid_of(self, hwnd):
        pid = ctypes.c_ulong()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value
    def process_start(self, pid):
        handle = self.k.OpenProcess(0x1000, False, pid)
        if not handle: return None
        times = [ctypes.c_ulonglong() for _ in range(4)]
        try: return times[0].value if self.k.GetProcessTimes(handle, *map(ctypes.byref, times)) else None
        finally: self.k.CloseHandle(handle)
    def close_ime(self, pid, hwnd):
        from modops_ime import close_window_ime
        return close_window_ime(pid, hwnd)
class EnglishInputSession:
    """Enter BEFORE MO2 spawns: snapshot H0 and L0, load en-US without activating it on this thread."""
    def __init__(self, pid=None, *, api=None, sleep=time.sleep, clock=time.monotonic):
        self.pid, self.api, self.sleep, self.clock = pid, api, sleep, clock
        self.h0, self.l0, self.loaded, self.restored, self.warnings = 0, (), 0, None, []
    def __enter__(self):
        self.api = self.api or WinInputApi()
        self.l0 = tuple(self.api.layout_list())
        self.h0 = self.api.thread_layout(self.api.foreground())
        self.loaded = self.api.load("00000409", KLF_SUBSTITUTE_OK | KLF_NOTELLSHELL)
        return self
    def enforce_on_hwnd(self, pid, hwnd, *, expected_start, ready=True):
        """Owned PID + creation time first; WM_IME_CONTROL (close_ime) only after the main-menu ready signal."""
        owned = expected_start is not None and self.api.pid_of(hwnd) == pid
        if not owned or self.api.process_start(pid) != expected_start: return {"status": "IME_OWNERSHIP_MISMATCH", "pid": pid, "hwnd": hwnd}
        self.pid = pid
        sent = self.api.send(hwnd, WM_INPUTLANGCHANGEREQUEST, 0, HKL_EN_US)
        return {"status": "ENGLISH_REQUESTED" if sent else "SEND_TIMEOUT", "ime": self.api.close_ime(pid, hwnd) if ready else None}
    def __exit__(self, *exc):
        end, fg = self.clock() + 1.5, self.api.foreground()
        while not fg and self.clock() < end:
            self.sleep(0.05)
            fg = self.api.foreground()
        if fg and self.h0 and (self.pid is None or self.api.pid_of(fg) != self.pid): self.api.send(fg, WM_INPUTLANGCHANGEREQUEST, 0, self.h0)
        if self.loaded and self.loaded not in self.l0 and not self.api.unload(self.loaded): self.warnings.append("UNLOAD_KEYBOARD_LAYOUT_FAILED")  # non-fatal: the layout stays loaded
        self.loaded = 0
        self.restored = tuple(self.api.layout_list()) == self.l0
        return False
CORE_HOOK_DLLS = frozenset((
    "skyrimse.exe", "enginefixes.dll", "po3_tweaks.dll", "communityshaders.dll", "crashlogger.dll",
    "usvfs_x64.dll", "d3d11.dll", "dxgi.dll", "skse64_1_7_104.dll", "skse64_loader.exe",
    "modopsfirstrun.dll", "modopsqacoc.dll", "gameoverlayrenderer64.dll", "ntdll.dll", "kernelbase.dll",
))
_EXC = re.compile(r'Unhandled exception "([^"]+)" at 0x[0-9A-Fa-f]+ ([\w.-]+\.(?:dll|exe))\+([0-9A-Fa-f]+)', re.I)
_FRAME = re.compile(r"([\w.-]+\.(?:dll|exe))\+([0-9A-Fa-f]+)", re.I)
def parse_crashlogger_log(src):
    """Exception, faulting module+RVA, PROBABLE CALL STACK frames, REGISTERS/RELEVANT OBJECTS FormIDs/plugins/assets."""
    text, sections, cur = src.read_text(encoding="utf-8", errors="replace") if isinstance(src, Path) else src, {}, "HEAD"
    for line in text.splitlines():
        cur = section_header(line) or cur
        sections.setdefault(cur, []).append(line)
    regs = "\n".join((*sections.get("REGISTERS", ()), *sections.get("POSSIBLE RELEVANT OBJECTS", ())))
    stack, exc = "\n".join(sections.get("PROBABLE CALL STACK", ())), _EXC.search(text)
    return {"exception": exc and exc.group(1), "module": exc and exc.group(2), "rva": exc and int(exc.group(3), 16),
            "frames": [(m.group(1), int(m.group(2), 16)) for m in _FRAME.finditer(stack)],
            "formids": re.findall(r"FormID:\s*0x([0-9A-Fa-f]{8})", regs), "files": ["".join(q) for q in re.findall(r"File:\s*(?:`([^`]+)`|\"([^\"]+)\"|'([^']+)')", regs)],
            "assets": re.findall(r"[`\"']([^`\"'\r\n]+\.(?:nif|dds))[`\"']", regs, re.I), "device_removed": "DXGI_ERROR_DEVICE_REMOVED" in text}
TOP_N_FRAMES = 5
def _base(module): return ntpath.basename(str(module or "")).lower()
def _top_frames(frames):
    """First TOP_N_FRAMES non-system (non core hook) frames, module names folded to lower-case basenames."""
    return [(_base(m), r) for m, r in frames if _base(m) not in CORE_HOOK_DLLS][:TOP_N_FRAMES]
def resolve_culprit(parsed, owner_of):
    """Core hook frames are transparent (exact names). A mod needs the exception module, a REGISTERS owner match or another of the top-N non-system stack frames owned by the same mod."""
    head = [(parsed["module"], parsed["rva"])] if parsed.get("module") else []
    top = _top_frames(head + list(parsed.get("frames") or ()))
    if not top: return {"mod": "unknown", "reason": "ONLY_CORE_HOOK_FRAMES"}
    (module, rva), mod = top[0], owner_of(top[0][0])
    faulting = _base(parsed.get("module")) == module
    regs = [x for x in (*parsed.get("files", ()), *parsed.get("assets", ())) if mod and owner_of(x) == mod]
    stack = sorted({f"STACK_FRAME:{m}" for m, _ in top[1:] if mod and m != module and owner_of(m) == mod})
    evidence = ["EXCEPTION_MODULE"] * faulting + regs + stack
    if mod and evidence: return {"mod": mod, "module": module, "rva": rva, "evidence": evidence}
    return {"mod": "unknown", "reason": "UNCORROBORATED", "module": module, "rva": rva}
def root_cause_key(parsed):
    """(fault_module_basename, module_relative_offset, exception_code, top_non_system_frame) for repeat-halt."""
    top = _top_frames(parsed.get("frames") or ())
    return (_base(parsed.get("module")), f"{parsed.get('rva') or 0:X}", str(parsed.get("exception") or "").upper(), f"{top[0][0]}+{top[0][1]:X}" if top else "")
def root_cause_hash(parsed): return hashlib.sha256("|".join(root_cause_key(parsed)).encode("utf-8")).hexdigest()
def triage_crash_and_quarantine(parsed, history, *, owner_of, quarantine, max_quarantine_retries=2):
    """VERIFY triage: one quarantine per crash, at most two per run; any repeated root cause halts at once."""
    culprit = resolve_culprit(parsed, owner_of)
    digest = root_cause_hash(parsed)
    if digest in history: return {"status": "REPEAT_ROOT_CAUSE_HALT", "root_cause": digest, "culprit": culprit}
    if len(history) >= max_quarantine_retries: return {"status": "QUARANTINE_RETRIES_EXHAUSTED", "root_cause": digest, "culprit": culprit}
    history.append(digest)
    if culprit["mod"] == "unknown": return {"status": "NO_CORROBORATED_CULPRIT", "root_cause": digest, "culprit": culprit}
    return {"status": "QUARANTINED", "root_cause": digest, "culprit": culprit, "result": quarantine(culprit["mod"])}
VISION_ABSENT_REASONS = frozenset(("NOT_INSTALLED", "LOCAL_PORT_CLOSED", "LOCAL_CPU_SERVICE_DOWN"))
NATIVE_STAGES = ("startup", "actions", "perf", "face_discoloration_fix")
def _ui_no_backend_ok(ui):
    try: from modops_worldqa import _ui_no_backend_ok as ok
    except ImportError: return False
    return ok(ui)
def _native_ui_pass(ui):
    num = lambda k: ui.get(k) if isinstance(ui.get(k), (int, float)) and not isinstance(ui.get(k), bool) else None
    floor = num("expected_min_mcm") or 1
    return (ui.get("status") == "PASS" and (num("mcm_count") or 0) >= max(1, floor) and ui.get("hud_state") == "VISIBLE"
            and 4.0 < (num("luma_mean") or 0) < 251.0 and (num("grid_variance") or 0) >= 12.0 and (m := num("magenta_ratio")) is not None and 0 <= m < 0.005)
def deterministic_native_verdict(res, listing, *, smoke=False, native_ui=None):
    """C-3/U-9 bare-PC verdict: "DETERMINISTIC_NO_BACKEND" only when every gate holds, else None (fail closed)."""
    if not all(isinstance(x, dict) for x in (res, listing, native_ui)) or listing.get("error") or listing.get("light") is not False: return None
    rows = {r.get("name"): r for r in listing.get("backends") or () if isinstance(r, dict)}
    if any(str(r.get("reason") or "").endswith("NOT_PROBED") for r in rows.values()): return None
    jobs = [e.get("backend") if isinstance(e, dict) else e for e in (listing.get("jobs") or {}).get("vision") or ()]
    vision = {b for b in jobs if b != "none"} | {n for n, r in rows.items() if r.get("vision") is True}
    absent = VISION_ABSENT_REASONS | ({"DISABLED_BY_ENV"} if os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1" else set())
    if not vision or any((rows.get(b) or {}).get("status") != "UNAVAILABLE" or rows[b].get("reason") not in absent for b in vision): return None
    st = lambda k: res[k].get("status") if isinstance(res.get(k), dict) else None
    if any(st(k) != "PASS" for k in NATIVE_STAGES) or st("combat_qa") not in (("PASS", "SKIPPED_SMOKE") if smoke else ("PASS",)): return None
    if st("extra_actions") not in ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS") or st("save_check") != "PASS": return None
    checks = res["ui_qa"].get("checks") if isinstance(res.get("ui_qa"), dict) else None
    if not isinstance(checks, list) or any(not isinstance(c, dict) or c.get("status") == "NATIVE_UNAVAILABLE" for c in checks): return None
    return "DETERMINISTIC_NO_BACKEND" if _native_ui_pass(native_ui) and _ui_no_backend_ok(res["ui_qa"]) else None
# CrashLogger auto-diagnosis, E4+ SKSE rule-parser logs and save health: all read-only and report-only.
CRASH_HINTS = (  # (code, signature over the whole log, remediation)
    ("MISSING_MASTER", r"(?i)missing masters?\b|masters? (?:file )?not (?:found|loaded)", "a plugin's master is missing or out of order: rerun modops.py go (masters gate) or reinstall the master's mod"),
    ("SKELETON_PHYSICS", r"(?i)hdtSMP64\.dll|\bFSMP\b|skeleton(?:_female)?\.nif|\bXPMSE", "skeleton or HDT-SMP/FSMP physics: let XPMSSE win and use the FSMP build for 1.7.104"),
    ("GPU_VRAM_D3D11", r"(?i)DXGI_ERROR_DEVICE_REMOVED|E_OUTOFMEMORY|\bd3d11\.dll\+|nvwgf2umx\.dll|nvldumdx\.dll|amdxx64\.dll", "GPU, VRAM or D3D11 fault: lower the texture tier or C1 preset, update the driver, close VRAM-heavy apps"),
    ("MESH_NIF", r"(?i)\.nif\b", "a mesh (.nif) is near the crash: reinstall or disable the mod that supplies it, then check it in NifSkope"),
    ("ANIMATION_HKX", r"(?i)\.hkx\b", "an animation (.hkx) is near the crash: rerun Pandora and check the animation mod"),
    ("TEXTURE_DDS", r"(?i)\.dds\b", "a texture (.dds) is near the crash: check the file is a valid BC-compressed DDS"))
# paired quotes: "Lydia's Armor.esp" keeps its apostrophe; findall yields (quote, name)
_CRASH_PLUGIN = re.compile(r"([\"'`])((?:(?!\1)[^\r\n])+?\.es[mpl])\1", re.I)
_CRASH_ASSET = re.compile(r"([\"'`])((?:(?!\1)[^\r\n])+?\.(?:nif|dds|hkx))\1", re.I)
_CRASH_FORMID = re.compile(r"\[0x([0-9A-Fa-f]{8})\]|FormID:\s*0x([0-9A-Fa-f]{8})")
_BASE_ESMS = {"skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"}
def _uniq(items, limit): return list(dict.fromkeys(items))[:limit]
def _mtime(p):
    try: return p.stat().st_mtime
    except OSError: return -1
_CRASH_SKIP = {"MODULES", "SKSE PLUGINS", "PLUGINS", "SYSTEM SPECS", "PROCESS INFO", "GAME STATE"}  # inventories name every DLL and plugin: no evidence
def _crash_focus(text):
    keep, cur = [], "HEAD"
    for line in text.splitlines():
        if (cur := section_header(line) or cur).upper() not in _CRASH_SKIP: keep.append(line)
    return "\n".join(keep)
def diagnose_crash_log(path_or_dir, *, since=None):
    """Newest crash-*.log under a folder (or one log): exception, faulting module, top frames, plugins, assets, FormIDs and remediation hints.
    stale is True when the log predates since (a later clean run): the evidence stays, marked historical."""
    src = Path(path_or_dir) if path_or_dir else None
    if src is not None and src.is_dir(): src = max(filter(Path.is_file, src.glob("crash-*.log")), key=_mtime, default=None)
    text, prob = read_run_log(src) if src is not None else (None, "LOG_MISSING")
    if text is None: return {"schema": "modops.crash-diagnosis.v1", "status": "ABSENT", "reason": prob, "log": str(src) if src else None}
    module = _base((parsed := parse_crashlogger_log(text))["module"])
    text = _crash_focus(text)
    plugins, assets = _uniq((m[1] for m in _CRASH_PLUGIN.findall(text)), 20), _uniq((m[1] for m in _CRASH_ASSET.findall(text)), 20)
    system = module in CORE_HOOK_DLLS or re.match(r"(?:vcruntime|msvcp|ucrtbase|kernel|ntdll|user32|gdi32|combase|d3d|dxgi|nvwgf|nvldum|amdxx|atidx)", module or "")
    where = "none" if not module else "game" if module == "skyrimse.exe" else "system" if system else "skse_plugin"
    hints = [{"code": c, "hint": h} for c, rx, h in CRASH_HINTS if re.search(rx, text)]
    if where == "skse_plugin": hints.insert(0, {"code": "SKSE_PLUGIN_DLL", "hint": f"crash inside {module}: run modops.py skse-scan to check it targets 1.7.104, then update or disable its mod"})
    if where == "game" and (mods := [p for p in plugins if p.casefold() not in _BASE_ESMS]): hints.append({"code": "PLUGIN_RECORD", "hint": f"records from {', '.join(mods[:3])} are involved: check their masters, load order and conflict patch"})
    mtime = _mtime(src)
    return {"schema": "modops.crash-diagnosis.v1", "status": "DIAGNOSED", "log": str(src), "mtime": mtime,
            "stale": since is not None and mtime < since, "exception": parsed["exception"], "module": parsed["module"],
            "rva": f"{parsed['rva']:X}" if parsed["rva"] is not None else None, "faulting": where, "top_frames": [f"{m}+{r:X}" for m, r in _top_frames(parsed["frames"])],
            "plugins": plugins, "assets": assets, "formids": _uniq(((a or b).upper() for a, b in _CRASH_FORMID.findall(text)), 40), "hints": hints}
E4X_LOGS = {"kid": "po3_KeywordItemDistributor.log", "spid": "po3_SpellPerkItemDistributor.log", "bos": "po3_BaseObjectSwapper.log", "srd": "SoundRecordDistributor.log",
            "skypatcher": "SkyPatcher.log", "oar": "OpenAnimationReplacer.log", "payload": "PayloadFramework.log"}
_E4X_ERR = re.compile(r"\[(?:E|C|(?i:error|critical))\]|\bFAIL\b|\b(?:Error|ERROR)\b|(?i:syntax error)")
_E4X_WARN = re.compile(r"\[(?:W|(?i:warn(?:ing)?))\]|\bSKIP\b|(?i:not found|doesn't exist|does not exist|(?<!\b0 )\binvalid\b)")  # "0 invalid entries" is a clean count
# an optional companion mod is simply not installed: a notice, not a rule problem
_E4X_BENIGN = re.compile(r"(?i)Failed to dispatch message to MergeMapper|\bPlugin\b.*\bis not loaded, skipping configs")
def gate_rule_log(text):
    errs, warns, benign = [], [], []
    for line in text.splitlines():
        if _E4X_BENIGN.search(line): benign.append(line.strip()[:300])
        elif _E4X_ERR.search(line): errs.append(line.strip()[:300])
        elif _E4X_WARN.search(line): warns.append(line.strip()[:300])
    status = "WARN" if errs or warns else "INFO" if benign else "PASS"
    return {"status": status, "errors": len(errs), "warnings": len(warns), "benign_warnings": len(benign),
            "samples": (errs + warns + benign)[:5], "blocking": False}
def evaluate_e4_extended(ctx, launched_at=None):
    """Report only (never a blocker): KID, SPID, BOS, SRD, SkyPatcher, OAR and Payload logs as PASS, WARN, STALE (older than launched_at) or ABSENT."""
    if not getattr(ctx, "ini", None): return {name: {"status": "ABSENT", "detail": "NO_INI_DIR", "blocking": False, "path": None} for name in E4X_LOGS}
    out, skse = {}, Path(ctx.ini) / "SKSE"
    for name, fnm in E4X_LOGS.items():
        text, prob = read_run_log(p := skse / fnm, launched_at)
        out[name] = {**(gate_rule_log(text) if text is not None else {"status": "STALE" if prob == "STALE_LOG" else "ABSENT", "detail": prob, "blocking": False}), "path": str(p)}
    return out
ESS_WARN_MB, SKSE_WARN_MB = 35, 5
PLUGINS_FULL_MAX, PLUGINS_LIGHT_MAX = 244, 3800  # headroom under the 254 full / 4096 light engine limits
def _ess_header(path):
    from modops_vfs_engine import MAX_HEADER, SAVE_MAGIC, Cursor, SaveFormatError
    with Path(path).open("rb") as f:
        if f.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        if not 36 <= (hsz := int.from_bytes(f.read(4), "little")) <= MAX_HEADER or len(hdr := f.read(hsz)) != hsz: raise SaveFormatError("invalid or truncated save header")
    h = Cursor(hdr)
    ws = lambda: h.take(h.number("<H")).decode("utf-8", "replace")
    version, number, player, level, location = h.number("<I"), h.number("<I"), ws(), h.number("<I"), ws()
    return {"header_size": hsz, "version": version, "save_number": number, "player": player, "level": level, "location": location}
def inspect_save_health(ctx, *, max_saves=10):
    """Newest .ess saves with their .skse co-saves: header, plugin counts and bloat (.ess > 35 MB or .skse > 5 MB WARN, bad header FAIL)."""
    from modops_vfs_engine import save_details, save_roots
    try: roots = save_roots(ctx)
    except OSError as exc: return {"schema": "modops.save-health.v1", "status": "UNVERIFIED", "error": str(exc), "saves": []}
    saves = sorted((p for r in roots if r.is_dir() for p in r.glob("*.ess") if p.is_file()), key=_mtime, reverse=True)[:max_saves]
    rows = []
    for ess in saves:
        co, row = ess.with_suffix(".skse"), {"file": str(ess), "ess_mb": 0, "skse_mb": None, "reasons": []}
        try:  # a save rotated away or locked mid-scan is UNREADABLE (WARN), not a crash
            row.update(ess_mb=round(ess.stat().st_size / 2**20, 2), skse_mb=round(co.stat().st_size / 2**20, 2) if co.is_file() else None)
            try: row.update(_ess_header(ess))
            except ValueError as exc: row["reasons"].append(f"HEADER_CORRUPT: {exc}")
            if not row["reasons"]:
                det = save_details(ess)
                row.update(plugins_full=len(det["full"]), plugins_light=len(det["light"]))
                if not det["verified"]: row["reasons"].append("BODY_UNVERIFIED")
                if row["plugins_full"] > PLUGINS_FULL_MAX: row["reasons"].append(f"PLUGINS_FULL_OVER_{PLUGINS_FULL_MAX}")
                if row["plugins_light"] > PLUGINS_LIGHT_MAX: row["reasons"].append(f"PLUGINS_LIGHT_OVER_{PLUGINS_LIGHT_MAX}")
        except OSError as exc: row["reasons"].append(f"UNREADABLE: {type(exc).__name__}: {exc}"[:300])
        if row["ess_mb"] > ESS_WARN_MB: row["reasons"].append(f"ESS_OVER_{ESS_WARN_MB}MB")
        if (row["skse_mb"] or 0) > SKSE_WARN_MB: row["reasons"].append(f"COSAVE_OVER_{SKSE_WARN_MB}MB")
        row["status"] = "FAIL" if any(r.startswith("HEADER_CORRUPT") for r in row["reasons"]) else "WARN" if row["reasons"] else "PASS"
        rows.append(row)
    status = next((s for s in ("FAIL", "WARN", "PASS") if any(r["status"] == s for r in rows)), "ABSENT")
    return {"schema": "modops.save-health.v1", "status": status, "thresholds_mb": {"ess": ESS_WARN_MB, "skse": SKSE_WARN_MB}, "saves": rows}
