"""Post-launch log gates."""
from modops_stability import _try
import json, ntpath, re
from collections import Counter
from datetime import datetime
from pathlib import Path
from modops_autodebug import section_header
from types import SimpleNamespace
from modops_shared import _err, active_plugins_list, enabled_mods, read_json, read_json_or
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
_SKSE_REJECT = re.compile(r"""(?im)^(?:could(?:n't| not) load plugin\b.*|plugin (?!.*\bloaded correctly).*?\.dll"?[ \t]*(?:\(.*?\)[ \t]*)?(?=[a-z])[^(\r\n]*?"""
    r"(?:disabled|incompatible|not compatible|must be recompiled|failed to load|crashed during).*)")
def load_allowlists(path=None): return data if isinstance(data := read_json(path or ALLOWLIST_FILE), dict) else {}
def _severity(line): return m.group(1).lower() if (m := _LEVEL.search(line)) else None
def _is_error(line): return (sev := _severity(line)) in ("e",
    "c", "f", "error", "critical", "fatal") or (sev is None and bool(re.search(r"\b(error|fatal|exception|failed)\b", line, re.I)))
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
def _unverified(path, reason, gate_reason): return {"status": "UNVERIFIED",
    "reason": gate_reason, "detail": reason, "path": str(path), "blocking": True}
def gate_oar(text):
    lines = text.splitlines()
    errors = [l[:300] for l in lines if _is_error(l)]
    blocks = sum(1 for l in lines if _OAR_BLOCK.search(l))
    bad = bool(errors) or blocks < 1
    return {"errors": len(errors), "error_lines": errors[:MAX_LISTED],
        "replacement_blocks": blocks, "status": "UNVERIFIED" if bad else "PASS",
        "reason": "OAR_LOG_GATE" if bad else "OAR_LOG_CLEAN", "blocking": bad,
        **({"detail": "errors" if errors else "no Creating replacement animations block"} if bad else {})}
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
    return {"failures_seen": len(seen), "baseline_pairs": len(baseline),
        "allowlisted": known, "regressions": regressions[:MAX_LISTED],
        "regression_count": len(regressions), "status": "UNVERIFIED" if bad else "PASS",
        "reason": "BDI_LOG_GATE" if bad else "BDI_BASELINE_ONLY", "blocking": bad}
_JBO_WARN = re.compile(r"^WARN : FNIS Parser > Scan FNIS Animations > JBO in default(?:fe)?male > FAILED\s*$", re.I)
_JBO_ANIMS = tuple(f"animations\\jbo\\mt_jump{n}.hkx".encode() for n in ("fallback", "fastback", "landback",
    *(f"land{kind}{side}" for kind in ("highimpact", "impact") for side in ("", "back", "left", "right"))))
_JBO_HKX = ("Behaviors/0_Master.hkx", "Characters/DefaultMale.hkx", "Characters Female/DefaultFemale.hkx")
def jbo_verified(output):
    """All 11 Jump Behavior Overhaul paths are in each generated HKX, so the FNIS folder scan warning is noise."""
    try: blobs = [(Path(output) / "meshes" / "actors" / "character" / rel).read_bytes().lower() for rel in _JBO_HKX]
    except OSError: return False
    return all(name in blob for blob in blobs for name in _JBO_ANIMS)
_FNIS_SCAN = re.compile(r"^WARN : FNIS Parser > (?:Scan FNIS Animations|ProcessFNISAnimationsCreature) > (_1stperson/)?([^/>]+) in (?:defaultmale|defaultfemale|firstperson) > FAILED\s*$", re.I)
def fnis_folder_patched(line, roots, codes):
    """The scanned folder holds no FNIS list, and every mod that fills it has an active Nemesis or Pandora patch that adds its animations."""
    if not (m := _FNIS_SCAN.match(line)): return False
    rel = Path("meshes/actors/character") / (m[1] or "") / "animations" / m[2]
    holders = [Path(r) for r in roots if (Path(r) / rel).is_dir()]
    if any(re.fullmatch(r"fnis_.*list\.txt", f.name, re.I) for h in holders for f in (h / rel).iterdir()): return False
    return bool(holders) and all(any((h / engine / "mod" / str(c) / "info.ini").is_file() for engine in ("Nemesis_Engine", "Pandora_Engine") for c in codes) for h in holders)
def gate_pandora(text, allow, patch_codes=(), output=None, roots=()):
    rules = [re.compile(i["pattern"]) for i in allow.get("pandora_warn_allowlist") or []]
    warns = [l.rstrip() for l in text.splitlines() if l.startswith(("WARN", "ERROR", "FATAL"))]
    codes = [re.compile(r"\b" + re.escape(str(c)) + r"\b", re.I) for c in patch_codes]
    unlisted, blocking, listed = [], [], 0
    if output is not None and any(map(_JBO_WARN.match, warns)) and jbo_verified(output): rules.append(_JBO_WARN)
    for line in warns:
        if any(r.search(line) for r in rules) or fnis_folder_patched(line, roots, patch_codes):
            listed += 1
            continue
        unlisted.append(line[:300])
        if line.startswith(("ERROR", "FATAL")) or _PATCH_FAILURE.search(line) or (re.search(r"(?i)\b(FAILED|missing)\b", line) and any(c.search(line) for c in codes)): blocking.append(line[:300])
    return {"warn_lines": len(warns), "allowlisted": listed,
        "unlisted": unlisted[:MAX_LISTED], "unlisted_count": len(unlisted),
        "blocking_lines": blocking[:MAX_LISTED], "status": "UNVERIFIED" if blocking else ("PASS" if not unlisted else "REPORTED"),
        "reason": "PANDORA_LOG_GATE" if blocking else ("PANDORA_WARN_ALLOWLISTED" if not unlisted else "PANDORA_WARN_UNLISTED"),
        "blocking": bool(blocking)}
def gate_tdm(text, allow, plugins=None):
    ignore = [re.compile(re.escape(str(i["pattern"])), re.I) for i in allow.get("tdm_ignore") or [] if not i.get("absent_dll") or (plugins is not None and str(i["absent_dll"]).casefold() not in plugins)]
    unique = sorted({re.sub(r"^\[[^\]]*\] \[[^\]]*\] ", "", l)[:300] for l in text.splitlines() if _severity(l) in ("w", "warn", "warning", "e", "error", "c", "critical", "f", "fatal") and re.search(r"\bAPI\b|Failed to", l) and not any(r.search(l) for r in ignore)})
    return {"status": "PASS" if not unique else "REPORTED", "reason": "TDM_API_CLEAN" if not unique else "TDM_API_ERRORS",
        "api_errors": unique[:MAX_LISTED], "blocking": False}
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
        out["pandora"] = {"status": "REPORTED", "reason": "PANDORA_LOG_" + prob,
            "blocking": False, "path": str(pandora_log)} if text is None else {**gate_pandora(text, allow, patch_codes, Path(pandora_log).parent, roots),
            "path": str(pandora_log)}
        if out["pandora"].get("blocking"): blockers.append(out["pandora"]["reason"])
    else: out["pandora"] = {"status": "N/A", "reason": "no_pandora_output", "blocking": False}
    return {**out, "blockers": blockers, "status": "UNVERIFIED" if blockers else "PASS",
        "reason": blockers[0] if blockers else "LOG_GATES_CLEAN"}
def summary_lines(gates):
    lines = [f"[world] 規則檔的每一條規則都失效：{ini}" for ini in (gates.get("rule_triage") or {}).get("dead_inis") or ()]
    lines += [f"[world] log gate {n}: {r.get('status')} {r.get('reason')}" + (f" ({r['detail']})" if r.get("detail") else "") for n in ("oar", "bdi", "pandora", "tdm") for r in [gates.get(n) or {}] if r.get("status") not in ("PASS", "N/A", None)]
    return lines + [f"[world] log gate {n}: {r.get('status')} {r.get('reason')}" for n, r in sorted((gates.get("e4") or {}).items()) if isinstance(r, dict) and r.get("status") not in ("PASS", "N/A")]
def enabled_plugin_dlls(ctx):
    from modops_conflicts import profile_mods
    roots = [Path(ctx.mo2) / "mods" / n for n, on in profile_mods(ctx.profile_dir) if on] + [Path(ctx.mo2) / "overwrite",
        Path(ctx.game) / "Data"]
    return {p.name.casefold() for r in roots for p in (r / "SKSE" / "Plugins").glob("*.dll")}
def evaluate_run(ctx, launched_at, *, allow=None):
    try:
        plugins, output = enabled_plugin_dlls(ctx), Path(ctx.mo2) / "mods" / "Pandora Output"
        rows = read_json_or(output / "Pandora_Engine" / "ActiveMods.json", [])
        codes = [r["code"] for r in rows if isinstance(r, dict) and r.get("active") and r.get("code")] if isinstance(rows, list) else []
        engine = output / "Engine.log"
        return evaluate(Path(ctx.ini) / "SKSE", launched_at,
            pandora_log=engine if engine.parent.is_dir() else None, allow=allow,
            patch_codes=codes, oar="openanimationreplacer.dll" in plugins,
            bdi="behaviordatainjector.dll" in plugins, tdm="truedirectionalmovement.dll" in plugins, plugins=plugins,
            roots=[*(Path(ctx.mo2) / "mods" / n for n in enabled_mods(ctx.profile_dir)), Path(ctx.mo2) / "overwrite"])
    except Exception as exc: return {"status": "UNVERIFIED",
        "reason": "LOG_GATES_UNVERIFIED", "error": _err(exc),
        "blockers": ["LOG_GATES_UNVERIFIED"]}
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
_PAPYRUS_UNBOUND = re.compile(r'Cannot open store for class "([^"]+)", missing file|\bScript (\S+) cannot be bound\b', re.I)
def _papyrus_signature(entry): return f"{_papyrus_script(entry['frames'])}: " + re.sub(r"\[[^\]]*\]|\([0-9A-F]{8}\)|(?<![A-Za-z])\d+", "#", entry["message"])[:200]
def gate_papyrus(text, allow=None, since=None):
    rules = [(re.compile(i["pattern"]), re.compile(i["script"], re.I), re.compile(i["quest"], re.I) if i.get("quest") else None) for i in (allow or {}).get("papyrus_stack_allowlist") or [] if i.get("script")]
    if not (entries := _papyrus_entries(text)): return _e4_unverified("PAPYRUS_FORMAT_UNKNOWN")
    if not (entries := [e for e in entries if _papyrus_in_window(e["stamp"], since)]): return _e4_unverified("PAPYRUS_NO_ENTRIES_IN_WINDOW")
    blocks = [e for e in entries if e["stack"]]
    unlisted = [e for e in blocks if not _papyrus_listed(e, rules)]
    fatal = [e for e in unlisted if _PAPYRUS_DUMP_TEXT.search(e["message"]) or _papyrus_qa_or_unattributed(e["frames"])]
    errors = sum(1 for e in entries if e["message"].lower().startswith("error:"))
    kinds = Counter(_papyrus_signature(e) for e in unlisted if not e["message"].lower().startswith("warning:"))  # a warning only follows its error
    evidence = [f"errors={errors} stack_blocks={len(blocks)} unlisted={len(unlisted)} blocking={len(fatal)}"]
    for e in unlisted[:MAX_LISTED]:
        evidence.append(f"[{e['stamp']}] {e['message']}"[:300])
        evidence.extend(f"    {f}"[:300] for f in e["frames"][:2])
    return {"errors": errors, "stack_blocks": len(blocks), "unlisted_stack_blocks": len(unlisted),
        "signatures": sorted(kinds), "loudest": list(max(((n, s) for s, n in kinds.items()), default=(0, ""))),
        "unbound_scripts": sorted({(m[1] or m[2]).casefold() for e in entries if (m := _PAPYRUS_UNBOUND.search(e["message"]))}),
        "blocking_stack_blocks": len(fatal), "evidence": evidence, "status": "FAIL" if fatal else "PASS",
        "reason": "PAPYRUS_STACK_DUMP" if fatal else ("PAPYRUS_UNLISTED_REPORT_ONLY" if unlisted else "PAPYRUS_NO_UNLISTED_STACK"),
        "blocking": bool(fatal)}
def gate_d3dx9_preload(text):
    lines = [l.strip() for l in text.splitlines()]
    for i, line in enumerate(lines):
        if _D3DX9_HOOK.search(line):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            ev = [line[:300], nxt[:300]]
            if nxt.casefold() == "success": return {"status": "PASS", "reason": "D3DX9_PRELOAD_OK", "blocking": False, "evidence": ev}
            return {'status': 'FAIL', 'reason': 'D3DX9_PRELOAD_FAILED',
                'blocking': True, 'evidence': ev} if _D3DX9_FAILED.search(nxt) else _e4_unverified('D3DX9_PRELOAD_NOT_CONFIRMED', evidence=ev)
    return _e4_unverified("D3DX9_PRELOAD_LINE_NOT_FOUND")
def _cs_is_error(level, message): return level in ("E", "C") or (level == "W" and bool(re.search(r"(?i)\b(fail\w*|error)\b", message) and re.search(r"(?i)shader", message) and re.search(r"(?i)compil", message)))
def _last_session(text, header): return text[text.rfind("\n", 0, i) + 1:] if (i := text.rfind(header)) >= 0 else text
def _cs_expect_fg(ctx):
    try:
        import modops_stability as st
        p = st._find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json") if hasattr(ctx,
            "mo2") and hasattr(ctx, "profile_dir") else None
        up = (read_json(p).get("Upscaling") or {}) if p else {}
        return up.get("frameGenerationMode", 1) != 0
    except Exception: return True
def _cs_rows(text): return [m.groups() for m in map(_CS_LINE.match, _last_session(text, "CommunityShaders v").splitlines()) if m]
def gate_community_shaders(text, *, expect_fg=True):
    if not (rows := _cs_rows(text)): return _e4_unverified("CS_FORMAT_UNKNOWN")
    errors, fg, up = [f"[{lv}] {msg}"[:300] for lv, msg in rows if _cs_is_error(lv, msg)], [msg for _, msg in rows if _CS_FRAMEGEN.search(msg)], [msg for _, msg in rows if _CS_UPSCALER.search(msg)]
    ev = [f"errors={len(errors)} frame_generation={len(fg)} upscaler={len(up)}", *errors[:MAX_LISTED]]
    if errors: return {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR",
        "blocking": True, "evidence": ev, "errors": len(errors)}
    missing = ",".join(n for n, found in ((("frame_generation", fg), ("upscaler", up)) if expect_fg else (("upscaler", up),)) if not found)
    return _e4_unverified("CS_ACTIVE_NOT_CONFIRMED", detail=missing,
        evidence=ev) if missing else {"status": "PASS", "reason": "CS_CLEAN_ACTIVE",
        "blocking": False, "evidence": ev}
def gate_cs_cht(text):
    if not (rows := _cs_rows(text)): return _e4_unverified("CS_FORMAT_UNKNOWN")
    bad, locs, atlas = [f"[{lv}] {msg}"[:300] for lv, msg in rows if _cs_is_error(lv, msg) or (lv in ("W", "E", "C") and "[I18n]" in msg and "zh_TW" in msg)], [m.group(1) for _, msg in rows if (m := _CS_LOCALE.search(msg))], any("Rebuilt font atlas with locale glyph support for 'zh_TW'" in msg for _, msg in rows)
    ev = [f"locale={locs[-1] if locs else None} cjk_atlas={atlas} problems={len(bad)}", *bad[:MAX_LISTED]]
    if bad: return {"status": "FAIL", "reason": "CS_CHT_INIT_ERROR", "blocking": True, "evidence": ev, "errors": len(bad)}
    return {"status": "PASS", "reason": "CS_CHT_ACTIVE", "blocking": False,
        "evidence": ev} if locs[-1:] == ["zh_TW"] and atlas else _e4_unverified("CS_CHT_NOT_CONFIRMED", evidence=ev)
def gate_grass_cache(text):
    from modops_ngio import CACHE_ENABLED_LINE, CACHE_INDEX_RE
    text = _last_session(text, "NGIO-NG v")
    errors, idx, helper = [l.strip()[:300] for l in text.splitlines() if _NGIO_ERROR.search(l)], re.findall(CACHE_INDEX_RE, text), "Grass Cache Helper NG detected" in text
    ev = [f"helper={helper} enabled={CACHE_ENABLED_LINE in text} indexed_files={idx[-1][0] if idx else 0} worldspaces={idx[-1][1] if idx else 0} errors={len(errors)}",
        *errors[:MAX_LISTED]]
    if errors: return {"status": "FAIL", "reason": "GRASS_CACHE_RUNTIME_ERROR",
        "blocking": True, "evidence": ev, "runtime_evidence": "UNVERIFIED"}
    return {"status": "PASS", "reason": "GRASS_CACHE_LOADED",
        "blocking": False, "evidence": ev, "runtime_evidence": "VERIFIED"} if helper and CACHE_ENABLED_LINE in text and idx and int(idx[-1][0]) > 0 else _e4_unverified("GRASS_CACHE_NOT_CONFIRMED",
        evidence=ev, runtime_evidence="UNVERIFIED")
_TRP_FRAMEGEN, _TRP_NR_ACTIVE = re.compile(r"runtime DLSS-G state\b.*\bstatus=0\b.*\bactuallyPresented=([2-9]|\d{2,})\b"), re.compile(r"\[SourceDLSSG NR\].*\bactive=true\b")
def gate_trp(text):
    if not (rows := [m.groups() for m in map(_CS_LINE.match, _last_session(text, "TheosRenderPipeline v").splitlines()) if m]): return _e4_unverified("TRP_FORMAT_UNKNOWN")
    errors = [f"[{lv}] {msg}"[:300] for lv, msg in rows if lv in ("E", "C")]
    loaded, nr, fg = any("TheosRenderPipeline loaded" in m for _, m in rows), any(_TRP_NR_ACTIVE.search(m) for _, m in rows), any(_TRP_FRAMEGEN.search(m) for _, m in rows)
    ev = [f"loaded={loaded} nr_active={nr} dlssg_active={fg} errors={len(errors)}", *errors[:MAX_LISTED]]
    if errors: return {"status": "FAIL", "reason": "TRP_RUNTIME_ERROR", "blocking": True, "evidence": ev, "errors": len(errors), "nr_active": nr, "dlssg_active": fg}
    return {"status": "PASS", "reason": "TRP_CLEAN_ACTIVE", "blocking": False, "evidence": ev, "nr_active": nr, "dlssg_active": fg} if loaded else _e4_unverified("TRP_INIT_NOT_CONFIRMED", evidence=ev)
def frame_generation_enabled(ctx, launched_at):
    text, _ = read_run_log(Path(ctx.ini) / "SKSE" / "CommunityShaders.log", launched_at)
    if text and _CS_FRAMEGEN.search(_last_session(text, "CommunityShaders v")) is not None: return True
    trp, _ = read_run_log(Path(ctx.ini) / "SKSE" / "TheosRenderPipeline.log", launched_at)
    return bool(trp) and _TRP_FRAMEGEN.search(_last_session(trp, "TheosRenderPipeline v")) is not None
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
    text = _last_session(text, "SKSE64 runtime: initialize")
    if rejected := [m.strip()[:300] for m in _SKSE_REJECT.findall(text)]:
        return {"status": "FAIL", "reason": "SKSE_PLUGIN_REJECTED", "blocking": True, "evidence": rejected[:MAX_LISTED]}
    if _skse_plugin_map(text) is None:
        # SKSE writes the list only while it loads a co-save; a new game or `coc` from the main menu loads none
        loaded = re.search(r"(?m)^\s*(?:loading co-save|Loading plugin list:|HandleLoadGame:.*)\s*$", text)
        if not loaded and re.search(r"(?m)^\s*init complete\s*$", text): return {"status": "N/A", "reason": "SKSE_NO_COSAVE_LOADED", "blocking": False, "evidence": []}
        return _e4_unverified("SKSE_PLUGIN_LIST_NOT_FOUND", detail="a co-save was loaded, but its plugin list cannot be read" if loaded else
            f"no co-save was loaded in this run ({sum(1 for l in text.splitlines() if l.strip() == 'Saving plugin list:')} co-save(s) written)")
    if (problems := skse_cosave_problems(text)): return {"status": "FAIL",
        "reason": "SKSE_COSAVE_MISSING_PLUGIN", "blocking": True, "evidence": problems[:MAX_LISTED],
        "problems": len(problems)}
    return {"status": "PASS", "reason": "SKSE_PLUGIN_LIST_CLEAN",
        "blocking": False, "evidence": ["plugin list block present; no plugin maps to a missing slot (provisional)"]}
_SKSE_INACTIVE = re.compile(r"\b(?:will (?:remain|stay)|remains|stays) (?:disabled|inactive)\b", re.I)
def gate_skse_inactive(folder, launched_at):
    rows = [{"log": p.name, "line": line.strip()[:300]} for p in sorted(Path(folder).glob("*.log")) for line in (read_run_log(p, launched_at)[0] or "").splitlines() if _SKSE_INACTIVE.search(line) and _severity(line) not in ("i", "info")]  # info: a fix that is not needed
    return {"status": "REPORTED" if rows else "PASS", "reason": "SKSE_PLUGIN_INACTIVE" if rows else "SKSE_PLUGINS_ACTIVE", "blocking": False, "path": str(folder), "inactive": rows[:MAX_LISTED]}
def evaluate_e4(ctx, launched_at, *, allow=None):
    names, out = ("papyrus", "engine_fixes_preload", "community_shaders", "skse_cosave", "cs_cht", "grass_cache"), {}
    try:
        allow, since, ini_skse = (allow if allow is not None else load_allowlists()), (datetime.fromtimestamp(launched_at) if launched_at is not None else None), Path(ctx.ini) / "SKSE"
        specs = (("papyrus", Path(ctx.ini).joinpath(*PAPYRUS_LOG), "PAPYRUS", lambda t: gate_papyrus(t, allow, since)),
            ("engine_fixes_preload", Path(ctx.game) / "d3dx9_42.log", "D3DX9_42", gate_d3dx9_preload),
            ("community_shaders", ini_skse / "CommunityShaders.log", "CS", lambda t: gate_community_shaders(t, expect_fg=_cs_expect_fg(ctx))),
            ("skse_cosave", ini_skse / "skse64.log", "SKSE", gate_skse_cosave),
            ("cs_cht", ini_skse / "CommunityShaders.log", "CS_CHT", gate_cs_cht if getattr(ctx, "lang", "zh") != "en" else lambda _t: {"status": "PASS", "reason": "CS_EN_MODE", "blocking": False, "evidence": []}),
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
    else: out["trp"] = {"status": "N/A", "reason": "trp_not_enabled", "blocking": False, "path": str(trp_path)}
    return {**out, "skse_inactive": _try(lambda: gate_skse_inactive(ini_skse, launched_at), _e4_unverified("SKSE_INACTIVE_ERROR"), Exception)}
def merge_e4(gates, e4):
    gates["e4"] = e4
    failed = [n for n, r in sorted(e4.items()) if r.get("status") == "FAIL" or (n == "trp" and r.get("status") == "UNVERIFIED" and r.get("blocking"))]
    gates["e4_unverified"] = [n for n, r in sorted(e4.items()) if r.get("status") == "UNVERIFIED"]
    if failed:
        blockers = gates.setdefault("blockers", [])
        blockers.extend(e4[n].get("reason") or n.upper() for n in failed)
        gates["status"], gates["reason"] = "UNVERIFIED", blockers[0]
    return gates
CORE_HOOK_DLLS = frozenset((
    "skyrimse.exe", "enginefixes.dll", "po3_tweaks.dll", "communityshaders.dll", "crashlogger.dll",
    "usvfs_x64.dll", "d3d11.dll", "dxgi.dll", "skse64_1_7_104.dll", "skse64_loader.exe",
    "modopsfirstrun.dll", "modopsqacoc.dll", "gameoverlayrenderer64.dll", "ntdll.dll", "kernelbase.dll",
))
_EXC = re.compile(r'Unhandled exception "([^"]+)" at 0x[0-9A-Fa-f]+ ([\w.-]+\.(?:dll|exe))\+([0-9A-Fa-f]+)', re.I)
_FRAME = re.compile(r"([\w.-]+\.(?:dll|exe))\+([0-9A-Fa-f]+)", re.I)
_STACK_HEAD, _SCAN_FRAME = re.compile(r"([A-Z ]*CALL STACK)\b.*:\s*$"), re.compile(r"\s*\[\s*\d+\s*\]\[[S?]\]")
def parse_crashlogger_log(src):
    text, sections, cur = src.read_text(encoding="utf-8", errors="replace") if isinstance(src, Path) else src, {}, "HEAD"
    for line in text.splitlines():
        cur = section_header(line) or (m.group(1) if (m := _STACK_HEAD.match(line)) else cur)
        sections.setdefault(cur, []).append(line)
    regs = "\n".join((*sections.get("REGISTERS", ()), *sections.get("POSSIBLE RELEVANT OBJECTS", ())))
    stack = "\n".join(l for name, rows in sections.items() if name.endswith("CALL STACK") and "RECONSTRUCTED" not in name  # that one is all stack scan
                      for l in rows if not _SCAN_FRAME.match(l))
    exc = _EXC.search(text)
    return {"exception": exc and exc.group(1), "module": exc and exc.group(2), "rva": exc and int(exc.group(3), 16),
            "frames": [(m.group(1), int(m.group(2), 16)) for m in _FRAME.finditer(stack)],
            "formids": re.findall(r"FormID:\s*0x([0-9A-Fa-f]{8})", regs), "files": ["".join(q) for q in re.findall(r"File:\s*(?:`([^`]+)`|\"([^\"]+)\"|'([^']+)')", regs)],
            "assets": re.findall(r"[`\"']([^`\"'\r\n]+\.(?:nif|dds))[`\"']", regs, re.I), "device_removed": "DXGI_ERROR_DEVICE_REMOVED" in text}
TOP_N_FRAMES = 5
def _base(module): return ntpath.basename(str(module or "")).lower()
def _top_frames(frames): return [(_base(m), r) for m, r in frames if _base(m) not in CORE_HOOK_DLLS][:TOP_N_FRAMES]
CRASH_HINTS = tuple(map(tuple, read_json(ALLOWLIST_FILE.with_name("crash-hints.json"))))
_CRASH_PLUGIN = re.compile(r"([\"'`])((?:(?!\1)[^\r\n])+?\.es[mpl])\1", re.I)
_CRASH_ASSET = re.compile(r"([\"'`])((?:(?!\1)[^\r\n])+?\.(?:nif|dds|hkx))\1", re.I)
_CRASH_FORMID = re.compile(r"\[0x([0-9A-Fa-f]{8})\]|FormID:\s*0x([0-9A-Fa-f]{8})")
_BASE_ESMS = {"skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"}
def _uniq(items, limit): return list(dict.fromkeys(items))[:limit]
def _mtime(p):
    try: return p.stat().st_mtime
    except OSError: return -1
_CRASH_SKIP = {"MODULES", "SKSE PLUGINS", "PLUGINS", "SYSTEM SPECS",
    "PROCESS INFO", "GAME STATE"}
def _crash_focus(text):
    keep, cur = [], "HEAD"
    for line in text.splitlines():
        if (cur := section_header(line) or cur).upper() not in _CRASH_SKIP: keep.append(line)
    return "\n".join(keep)
def diagnose_crash_log(path_or_dir, *, since=None):
    src = Path(path_or_dir) if path_or_dir else None
    if src is not None and src.is_dir(): src = max(filter(Path.is_file, src.glob("crash-*.log")), key=_mtime, default=None)
    text, prob = read_run_log(src) if src is not None else (None, "LOG_MISSING")
    if text is None: return {"schema": "modops.crash-diagnosis.v1",
        "status": "ABSENT", "reason": prob, "log": str(src) if src else None}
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
E4X_LOGS = {"kid": "po3_KeywordItemDistributor.log", "spid": "po3_SpellPerkItemDistributor.log",
    "bos": "po3_BaseObjectSwapper.log", "srd": "SoundRecordDistributor.log",
            "skypatcher": "SkyPatcher.log", "oar": "OpenAnimationReplacer.log", "payload": "PayloadInterpreter.log"}
_E4X_ERR = re.compile(r"\[(?:E|C|(?i:error|critical))\]|\bFAIL\b|\b(?:Error|ERROR)\b|(?i:syntax error)")
_E4X_WARN = re.compile(r"\[(?:W|(?i:warn(?:ing)?))\]|\bSKIP\b|(?i:not found|doesn't exist|does not exist|(?<!\b0 )\binvalid\b)")
_E4X_BENIGN = re.compile(r"(?i)Failed to dispatch message to MergeMapper|\bPlugin\b.*\bis not loaded, skipping configs")
_RULE_FAIL = re.compile(r"\bfail : |Failed to parse|skipping config|unrecognized", re.I)
_RULE_PLUGIN = re.compile(r"[^\[\]()|~,\\/:*?\"<>]+?\.es[mpl]\b", re.I)
def _rule_bucket(line, active):
    names = {m.strip().lstrip("+-").casefold() for m in _RULE_PLUGIN.findall(line)} - _BASE_ESMS  # a base master beside a failed editor id is not the culprit
    if not names or not active: return "unattributed"
    known = lambda n: n in active or (n.startswith("0x") and n.endswith(tuple(active)))  # typo such as 0X826Book Of Shadows.esp
    return "active_plugin_error" if all(map(known, names)) else "missing_plugin"
def triage_rule_logs(mo2_root, profile_dir, skse_log_dir):
    """Split KID, SPID, BOS and SkyPatcher problems by whether the plugin they name is active."""
    from modops import implicit_game_plugins
    ini = _try(lambda: (Path(mo2_root) / "ModOrganizer.ini").read_text(encoding="utf-8-sig", errors="replace"), "", OSError)
    game = re.search(r"(?m)^gamePath=(?:@ByteArray\()?(.+?)\)?\s*$", ini)
    if active := {p.casefold() for p in active_plugins_list(profile_dir)}:  # no plugins.txt: nothing can be attributed
        active |= {p.casefold() for p in implicit_game_plugins(SimpleNamespace(game=Path(game[1]) if game else None))}
    total, logs = dict.fromkeys(("missing_plugin", "active_plugin_error", "unattributed"), 0), {}
    for name in ("kid", "spid", "bos", "skypatcher"):
        text, prob = read_run_log(path := Path(skse_log_dir) / E4X_LOGS[name])
        logs[name] = row = {"status": prob or "READ", "path": str(path), **dict.fromkeys(total, 0), "samples": {}}
        for line in (text or "").splitlines():
            if "MergeMapper" in line or not any(rx.search(line) for rx in (_RULE_FAIL, _E4X_BENIGN, _E4X_ERR, _E4X_WARN)): continue
            bucket = _rule_bucket(re.sub(r"^(?:\[[^\]]*\]\s*){1,3}(?=[^\s\[])", "", line), active)
            row[bucket], total[bucket] = row[bucket] + 1, total[bucket] + 1
            if len(kept := row["samples"].setdefault(bucket, [])) < 5: kept.append(line.strip()[:300])
    failed, dead = Counter(re.findall(r"(?m)\[([^\[\]\r\n]+\.ini)\][^\r\n]*\bFAIL\b", read_run_log(Path(skse_log_dir) / E4X_LOGS["spid"])[0] or "")), []
    for ini, count in sorted(failed.items()):
        if path := next((p for mod in enabled_mods(profile_dir) if (p := Path(mo2_root) / "mods" / mod / ini).is_file()), None):
            rules = len(re.findall(r"(?m)^[ \t]*\w+[ \t]*=", path.read_text(encoding="utf-8-sig", errors="replace")))
            if 0 < rules <= count: dead.append(f"{ini} ({path.parent.name}, {rules}/{rules})")
    return {**total, "logs": logs, "dead_inis": dead}
def dead_rule_file(text, ids_of):
    """Every SPID rule names a form its active plugin does not hold. ids_of(plugin) gives its own form ids, or None when they are unknown; any doubt keeps the file."""
    rules = re.findall(r"(?m)^[ \t]*[^;#\[\s=][^=\r\n]*=[ \t]*([^|\r\n]*)", text)
    for form in rules:
        if not (m := re.fullmatch(r"0x([0-9A-F]+)\s*~\s*([^~]+\.es[mpl])\s*", form, re.I)) or (ids := ids_of(m[2].casefold())) is None: return False
        if {(n := int(m[1], 16)) & 0xFFFFFF, n & 0xFFF} & ids: return False
    return bool(rules)
def dead_rule_files(mo2_root, profile_dir, hidden=()):
    """(rule files to hide, files of `hidden` to bring back). shortcut: SPID only, extend when the KID, BOS or SkyPatcher triage names whole dead files."""
    from modops_stability import scan_formids
    mods, active, cache = [Path(mo2_root) / "mods" / n for n in enabled_mods(profile_dir)], {p.casefold() for p in active_plugins_list(profile_dir)}, {}
    def ids_of(name):
        if name not in cache:
            copies = [p for m in mods if (p := m / name).is_file()] if name in active else []
            found = [_try(lambda: set(scan_formids(p)["new_ids"]), None, Exception) for p in copies]
            cache[name] = None if not found or None in found else set().union(*found)  # any copy may win
        return cache[name]
    dead = lambda p: _try(lambda: dead_rule_file(p.read_text(encoding="utf-8-sig"), ids_of), False, (OSError, ValueError))
    away = [(p, h) for p in map(Path, hidden) if (h := p.with_name(p.name + ".mohidden")).is_file() and not p.exists()]
    return [p for m in mods for p in sorted(m.glob("*_DISTR.ini")) if dead(p)], [p for p, h in away if not dead(h)]
_JEWELRY = re.compile(r"jewel|necklace|amulet|choker|earring|\brings?\b", re.I)
def bodyslide_uncovered_rows(mo2_root, uncovered):
    """A jewelry pack that ships built meshes works without a BodySlide batch, so it is INFO; the rest stay WARN."""
    built = lambda mod: any(p.suffix.casefold() == ".nif" for p in (Path(mo2_root) / "mods" / mod / "meshes").rglob("*"))
    return [{"mod": m, "status": "INFO" if _JEWELRY.search(m) and built(m) else "WARN"} for m in uncovered]
def _ess_header(path):
    from modops_vfs_engine import MAX_HEADER, SAVE_MAGIC, Cursor, SaveFormatError
    with Path(path).open("rb") as f:
        if f.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        if not 36 <= (hsz := int.from_bytes(f.read(4), "little")) <= MAX_HEADER or len(hdr := f.read(hsz)) != hsz: raise SaveFormatError("invalid or truncated save header")
    h = Cursor(hdr)
    ws = lambda: h.take(h.number("<H")).decode("utf-8", "replace")
    version, number, player, level, location = h.number("<I"), h.number("<I"), ws(), h.number("<I"), ws()
    return {"header_size": hsz, "version": version, "save_number": number, "player": player, "level": level, "location": location}
_HINT_ROUTES = {
    "SHADER_UPSCALER": ("render_display_config", None, "display_tune"),
    "ANIMATION_BEHAVIOR": ("animation_spell_papyrus", "pandora", "tool_rebuild"),
    "SPELL_MAGIC_EFFECT": ("animation_spell_papyrus", "conflict_patch", "tool_rebuild"),
    "PAPYRUS_VM_SCRIPT": ("animation_spell_papyrus", "conflict_patch", "papyrus_script_triage"),
    "MESH_NIF": ("texture_pbr_error", "pgpatcher", "texture_qa"),
    "TEXTURE_DDS": ("texture_pbr_error", "pgpatcher", "texture_qa"),
    "NAVMESH_PATHING": ("tour_visual_defect", "conflict_patch", "tool_rebuild"),
}
_TOUR_DEFECT_CLASS = {
    "missing_or_purple": ("texture_pbr_error", "pgpatcher", "texture_qa"),
    "missing_file": ("texture_pbr_error", "pgpatcher", "texture_qa"),
    "english_text": ("cht_glyph_leak", "cht_fill", "cht_fill"),
    "wrong_animation": ("animation_spell_papyrus", "pandora", "tool_rebuild"),
    "side_saddle": ("animation_spell_papyrus", "pandora", "tool_rebuild"),
    "ground_hole": ("tour_visual_defect", "conflict_patch", "tool_rebuild"),
    "floating_or_buried": ("tour_visual_defect", "conflict_patch", "tool_rebuild"),
    "bad_light": ("tour_visual_defect", "conflict_patch", "tool_rebuild"),
    "lod_seam": ("tour_visual_defect", "dyndolod", "tool_rebuild"),
    "clipping": ("tour_visual_defect", "bodyslide", "tool_rebuild"),
    "black_face": ("tour_visual_defect", "face_forward", "tool_rebuild"),
    "ui_overlap": ("mcm_ini_drift", None, "hud_layout"),
    "error_notice": ("tour_visual_defect", None, "notice_triage"),
    "slow": ("render_display_config", None, "c1_demote"),
    "crash": ("crash_attribution", None, "crash_quarantine"),
}
_DEFECT_ROUTES = {
    "RENDER_ARTIFACT": ("texture_pbr_error", "pgpatcher", "texture_qa"),
    "ENGLISH_LEAK": ("cht_glyph_leak", "cht_fill", "cht_fill"),
    "TOFU_GLYPH": ("cht_glyph_leak", None, "fonts"),
    "HUD_OVERLAP": ("mcm_ini_drift", None, "hud_layout"),
    "NOTIFICATION_SPAM": ("mcm_ini_drift", None, "mod_settings"),
    "CHARACTER_NECK_SEAM_OR_GREY_FACE": ("tour_visual_defect", "face_forward", "tool_rebuild"),
    "HAIR_FLOATING_EXPLODED": ("tour_visual_defect", "face_forward", "tool_rebuild"),
}
_PBR_RX = re.compile(r"(?i)\b(?:pbr|parallax|complex\s*material|true\s*pbr|purple|missing\s*texture)\b")
def classify_live_failures(res, *, tour_receipt=None):
    res = res if isinstance(res, dict) else {}
    gates = res.get("log_gates") or {}
    e4, tour, findings, seen = gates.get("e4") or {}, tour_receipt or {}, [], set()
    def add(fc, sev, why, culprit=None, tool=None, act="inspect", ev=()):
        k = (fc, str(why), culprit or "", tool or "", act)
        if k not in seen:
            seen.add(k)
            findings.append({"failure_class": fc, "severity": sev, "reason": str(why), "culprit": culprit,
                "tool": tool, "action": act, "evidence": [str(x)[:240] for x in list(ev)[:8]]})
    if dlls := list(res.get("dlls") or ()):
        add("skse_dll_failure", "blocking", "DLL_DIALOG", res.get("probable_mod"), None, "skse_dll_quarantine", dlls)
    for k, dft in (("skse_cosave", "SKSE_PLUGIN_REJECTED"), ("engine_fixes_preload", "D3DX9_PRELOAD_FAILED")):
        if (g := e4.get(k) or {}).get("status") == "FAIL":
            add("skse_dll_failure", "blocking", g.get("reason") or dft, act="skse_scan", ev=g.get("evidence") or ())
    if (g := e4.get("skse_inactive") or {}).get("status") == "REPORTED":
        add("skse_dll_failure", "warning", "SKSE_PLUGIN_INACTIVE", act="skse_scan", ev=[r.get("line") for r in (g.get("inactive") or ())[:4]])
    if rej := ((res.get("evidence") or {}).get("coc_on_load") or {}).get("rejected_lines") or ():
        add("skse_dll_failure", "blocking", "COC_PLUGIN_REJECTED", act="skse_scan", ev=rej)
    cmap, dx = (res.get("crash") or {}).get("mapping") or {}, res.get("crash_diagnosis") or {}
    culp = next((m for m in (res.get("frozen_mod"), cmap.get("probable_mod"),
        (res.get("triage") or {}).get("probable_mod"), res.get("probable_mod")) if m and m != "unknown"), None)
    if res.get("status") == "CRASH" or dx.get("status") == "DIAGNOSED":
        add("crash_attribution", "blocking", res.get("reason") or dx.get("exception") or "CRASH", culp, None,
            "crash_quarantine" if culp else "crash_triage", [x for x in (cmap.get("via"), dx.get("module"), *(dx.get("top_frames") or ())[:3]) if x])
        for h in dx.get("hints") or ():
            if r := _HINT_ROUTES.get(h.get("code")): add(r[0], "warning", "CRASH_HINT_" + h["code"], culp, r[1], r[2], [h.get("hint") or ""])
    for d in res.get("blocking_defects") or ():
        if r := _DEFECT_ROUTES.get(d.get("code")): add(r[0], "blocking", d["code"], None, r[1], r[2], d.get("captures") or ())
    shots = res.get("screenshots") or ()
    if purp := [s.get("label") or s.get("path") for s in shots if ((s.get("image") or {}).get("purple_share") or 0) > 0.01]:
        add("texture_pbr_error", "blocking", "PURPLE_TEXTURE_SHARE", None, "pgpatcher", "texture_qa", purp)
    cs = e4.get("community_shaders") or {}
    if cs.get("status") == "FAIL":
        ev = cs.get("evidence") or ()
        add("render_display_config", "blocking", cs.get("reason") or "CS_INIT_OR_COMPILE_ERROR", act="display_tune", ev=ev)
        if any(_PBR_RX.search(str(ln)) for ln in ev): add("texture_pbr_error", "blocking", "PBR_SHADER_ERROR", None, "pgpatcher", "texture_qa", ev)
    if (cht := e4.get("cs_cht") or {}).get("status") in ("FAIL", "UNVERIFIED") and cht.get("reason") not in ("CS_EN_MODE", "CS_CHT_LOG_MISSING"):
        ev = cht.get("evidence") or ()
        add("cht_glyph_leak", "blocking" if cht["status"] == "FAIL" else "warning", cht.get("reason") or "CS_CHT_ERROR",
            None, "cht_fill", "fonts" if "atlas" in str(ev) else "cht_fill", ev)
    for chk in (res.get("ui_qa") or {}).get("checks") or ():
        if chk.get("status") != "FAIL": continue
        nm = str(chk.get("name") or "")
        if chk.get("reason") == "LANGUAGE_FAIL" or ((chk.get("verdict") or {}).get("parts") or {}).get("language", {}).get("status") == "FAIL":
            add("cht_glyph_leak", "blocking", f"UI_CHT_{nm.upper()}", None, "cht_fill", "cht_fill", [chk.get("screenshot") or nm])
        if nm.startswith("mcm"): add("mcm_ini_drift", "blocking", f"MCM_CHECK_{nm.upper()}", act="mcm_ini_sync", ev=[chk.get("reason") or nm])
    for row in (ts if isinstance(ts := tour.get("settings"), (list, tuple)) else ()):
        if isinstance(row, (list, tuple)) and len(row) >= 3 and row[1] not in (None, row[2]):
            add("mcm_ini_drift", "warning", f"INI_DRIFT_{row[0]}", act="mcm_ini_sync", ev=[f"{row[0]}: want={row[1]} got={row[2]}"])
    for k in ("oar", "bdi", "pandora"):
        if (g := gates.get(k) or {}).get("status") in ("FAIL", "UNVERIFIED") and g.get("blocking"):
            add("animation_spell_papyrus", "blocking", g.get("reason") or k.upper(), None, "pandora", "tool_rebuild",
                g.get("error_lines") or g.get("blocking_lines") or g.get("regressions") or ())
    if (g := gates.get("tdm") or {}).get("status") == "REPORTED":
        add("animation_spell_papyrus", "warning", "TDM_API_ERRORS", None, "pandora", "tool_rebuild", g.get("api_errors") or ())
    if (pap := e4.get("papyrus") or {}).get("status") == "FAIL":
        add("animation_spell_papyrus", "blocking", pap.get("reason") or "PAPYRUS_STACK_DUMP",
            None, "conflict_patch", "papyrus_script_triage", pap.get("evidence") or ())
    if ub := pap.get("unbound_scripts") or ():
        add("animation_spell_papyrus", "warning", "PAPYRUS_UNBOUND_SCRIPTS", None, "conflict_patch", "papyrus_script_triage", ub)
    if dead := (gates.get("rule_triage") or {}).get("dead_inis") or ():
        add("animation_spell_papyrus", "warning", "DEAD_SPID_RULE_INI", act="spid_rule_hide", ev=dead)
    for k, v in (res.get("combat_vision") or {}).items():
        if k.startswith("tpose-") and isinstance(v, dict) and v.get("status") == "FAIL":
            add("animation_spell_papyrus", "blocking", f"COMBAT_{k.upper()}", None, "pandora", "tool_rebuild", [v.get("reason") or k])
    if (trp := e4.get("trp") or {}).get("status") in ("FAIL", "UNVERIFIED") and trp.get("blocking"):
        add("render_display_config", "blocking", trp.get("reason") or "TRP_ERROR", act="trp_reconfigure", ev=trp.get("evidence") or ())
    perf = res.get("perf") or {}
    if perf.get("status") == "FAIL" or str(res.get("reason") or "").startswith(("PERF_P1_LOW_FPS_BELOW", "PERF_MEDIAN_FPS_BELOW")):
        add("render_display_config", "blocking", perf.get("reason") or res.get("reason") or "PERF_FLOOR_FAIL",
            act="c1_demote", ev=[str(perf.get("frame_time") or "")])
    if (fq := res.get("focus_qa") or {}).get("status") == "FAIL":
        add("render_display_config", "blocking", fq.get("reason") or "FOCUS_LOSS_FREEZES_THE_GAME", act="display_tune", ev=[fq.get("error") or ""])
    if vfw := sorted({w for s in shots for w in (((s.get("image") or {}).get("visual_fidelity") or {}).get("warnings") or ())}):
        add("render_display_config", "warning", "VISUAL_FIDELITY_DRIFT", act="display_tune", ev=vfw)
    smap = s if isinstance(s := tour.get("stops"), dict) else (r if isinstance(r := tour.get("rows"), dict) else {})
    for sid, row in smap.items():
        if not isinstance(row, dict) or row.get("status") not in ("DEFECT", "REPAIRING", "CRASH"): continue
        for df in row.get("defects") or ():
            fc, tn, act = _TOUR_DEFECT_CLASS.get(df, ("tour_visual_defect", None, "inspect"))
            mods = (row.get("mods") or {}).get(df) or ()
            sev = "blocking" if row["status"] in ("DEFECT", "CRASH") else "warning"
            add(fc, sev, f"TOUR_{df.upper()}", mods[0] if mods else None, tn, act, [f"{sid}: {df}"])
    if (end := tour.get("endurance") or {}).get("status") == "FAIL":
        add("tour_visual_defect", "blocking", "TOUR_ENDURANCE_FAIL", act="endurance_triage", ev=end.get("bad") or ())
    return {"schema": "modops.live-diagnosis.v1", "status": "DEFECTS_FOUND" if findings else "CLEAN",
        "failure_classes": sorted({f["failure_class"] for f in findings}), "findings": findings}
