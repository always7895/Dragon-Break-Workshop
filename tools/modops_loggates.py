"""Log gates read after the game has closed (world QA)."""
from __future__ import annotations
from modops_stability import _try
import json, re
from datetime import datetime
from pathlib import Path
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
def _papyrus_in_window(stamp, since):
    return _try(lambda: since is None or datetime.strptime(stamp, PAPYRUS_STAMP) >= since, True, ValueError)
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
def _cs_is_error(level, message): return level in ("E", "C") or (level != "I" and bool(re.search(r"(?i)\b(fail\w*|error)\b", message) and re.search(r"(?i)shader", message) and re.search(r"(?i)compil", message)))
def gate_community_shaders(text):
    if not (rows := [m.groups() for m in (_CS_LINE.match(l) for l in text.splitlines()) if m]): return _e4_unverified("CS_FORMAT_UNKNOWN")
    errors, fg, up = [f"[{lv}] {msg}"[:300] for lv, msg in rows if _cs_is_error(lv, msg)], [msg for _, msg in rows if _CS_FRAMEGEN.search(msg)], [msg for _, msg in rows if _CS_UPSCALER.search(msg)]
    ev = [f"errors={len(errors)} frame_generation={len(fg)} upscaler={len(up)}", *errors[:MAX_LISTED]]
    if errors: return {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR", "blocking": True, "evidence": ev, "errors": len(errors)}
    return _e4_unverified('CS_ACTIVE_NOT_CONFIRMED', detail=','.join((n for n, found in (('frame_generation', fg), ('upscaler', up)) if not found)), evidence=ev) if not fg or not up else {'status': 'PASS', 'reason': 'CS_CLEAN_ACTIVE', 'blocking': False, 'evidence': ev}
def frame_generation_enabled(ctx, launched_at):
    text, _ = read_run_log(Path(ctx.ini) / "SKSE" / "CommunityShaders.log", launched_at)
    return bool(text) and _CS_FRAMEGEN.search(text) is not None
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
    names, out = ("papyrus", "engine_fixes_preload", "community_shaders", "skse_cosave"), {}
    try:
        allow, since, ini_skse = (allow if allow is not None else load_allowlists()), (datetime.fromtimestamp(launched_at) if launched_at is not None else None), Path(ctx.ini) / "SKSE"
        specs = (("papyrus", Path(ctx.ini).joinpath(*PAPYRUS_LOG), "PAPYRUS", lambda t: gate_papyrus(t, allow, since)), ("engine_fixes_preload", Path(ctx.game) / "d3dx9_42.log", "D3DX9_42", gate_d3dx9_preload), ("community_shaders", ini_skse / "CommunityShaders.log", "CS", gate_community_shaders), ("skse_cosave", ini_skse / "skse64.log", "SKSE", gate_skse_cosave))
    except Exception as exc: return {n: _e4_unverified("E4_GATES_ERROR", error=f"{type(exc).__name__}: {exc}") for n in names}
    for name, path, prefix, fn in specs:
        try:
            text, prob = read_run_log(path, launched_at)
            row = fn(text) if text is not None else _e4_unverified(f"{prefix}_{prob}")
        except Exception as exc: row = _e4_unverified(f"{prefix}_ERROR", error=f"{type(exc).__name__}: {exc}")
        out[name] = {**row, "path": str(path)}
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
