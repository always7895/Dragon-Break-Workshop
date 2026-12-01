"""Log gates read after the game has closed (world QA).

OAR, Behavior Data Injector and TrueDirectionalMovement logs are read from the SKSE log folder and
only count when written by this run (mtime at or after the launch). The Pandora Engine.log is the
output of the generate step, read as it stands. Allowlists and baselines live in
config/log-gate-allowlists.json, each entry with a reason.

A gate can block (UNVERIFIED, one reason per gate) or only report:
  OAR      0 error lines and at least one "Creating replacement animations" block -> OAR_LOG_GATE
  BDI      an (event, graph) injection failure outside the baseline -> BDI_LOG_GATE
  Pandora  a WARN outside the allowlist is reported; it blocks (PANDORA_LOG_GATE) only when it
           names a failed or missing patch
  TDM      API errors are reported only; an optional-integration one is dropped while its provider
           DLL is not installed
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ALLOWLIST_FILE = Path(__file__).resolve().parent.parent / "config" / "log-gate-allowlists.json"
MAX_LOG_BYTES = 16_000_000
MAX_LISTED = 40

_LEVEL = re.compile(r"\[(trace|debug|info|warn(?:ing)?|error|critical|fatal|[TDIWECF])\]", re.I)
_BDI_FAIL = re.compile(r'Fail to Inject a (event|variable) "([^"]+)" to graph "([^"]+)"')
_BDI_OTHER = re.compile(r"\[(?:E|C|F|error|critical|fatal)\]|failed!", re.I)
_OAR_BLOCK = re.compile(r"\] Creating replacement animations for ")
_PATCH_FAILURE = re.compile(
    r"(?i)(\bMod \"[^\"]+\"|\bpatch\b).*\b(FAILED|missing)\b|\b(FAILED|missing)\b.*\bpatch\b")


def load_allowlists(path=None):
    data = json.loads(Path(path or ALLOWLIST_FILE).read_text(encoding="utf-8-sig"))
    return data if isinstance(data, dict) else {}


def _severity(line):
    found = _LEVEL.search(line)
    return found.group(1).lower() if found else None


def _is_error(line):
    severity = _severity(line)
    if severity in ("e", "c", "f", "error", "critical", "fatal"):
        return True
    return severity is None and bool(re.search(r"\b(error|fatal|exception|failed)\b", line, re.I))


def read_run_log(path, launched_at=None):
    """(text, None) for a readable log written by this run, else (None, reason)."""
    path = Path(path)
    try:
        info = path.stat()
        if launched_at is not None and info.st_mtime < launched_at:
            return None, "STALE_LOG"
        if info.st_size > MAX_LOG_BYTES:
            return None, "LOG_EXCEEDS_REVIEW_BOUND"
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
    except FileNotFoundError:
        return None, "LOG_MISSING"
    except OSError as exc:
        return None, "LOG_UNREADABLE:" + type(exc).__name__
    if not text.strip():
        return None, "EMPTY_LOG"
    return text, None


def _unverified(path, reason, gate_reason):
    return {"status": "UNVERIFIED", "reason": gate_reason, "detail": reason, "path": str(path),
            "blocking": True}


def gate_oar(text):
    lines = text.splitlines()
    errors = [line[:300] for line in lines if _is_error(line)]
    blocks = sum(1 for line in lines if _OAR_BLOCK.search(line))
    row = {"errors": len(errors), "error_lines": errors[:MAX_LISTED], "replacement_blocks": blocks}
    if errors or blocks < 1:
        row.update(status="UNVERIFIED", reason="OAR_LOG_GATE", blocking=True,
                   detail="errors" if errors else "no Creating replacement animations block")
    else:
        row.update(status="PASS", reason="OAR_LOG_CLEAN", blocking=False)
    return row


def bdi_baseline_pairs(allow):
    pairs = {}
    for group in allow.get("bdi_baseline") or []:
        for pair in group.get("pairs") or []:
            kind = str(pair.get("kind", "event")).casefold()
            name = pair["name"] if "name" in pair else pair["event"]
            pairs[(kind, str(name).casefold(), str(pair["graph"]).casefold())] = group.get("reason")
    return pairs


def gate_bdi(text, allow):
    baseline = bdi_baseline_pairs(allow)
    seen, regressions, known = set(), [], 0
    for line in text.splitlines():
        found = _BDI_FAIL.search(line)
        if found:
            kind, name, graph = found.groups()
            key = (kind.casefold(), name.casefold(), graph.casefold())
            row = {"kind": kind, "event": name, "graph": graph}
        elif _BDI_OTHER.search(line):
            key = ("error", " ".join(line.split())[:300].casefold(), "")
            row = {"kind": "error", "line": " ".join(line.split())[:300]}
        else:
            continue
        if key in seen:
            continue
        seen.add(key)
        if key in baseline:
            known += 1
        else:
            regressions.append(row)
    row = {"failures_seen": len(seen), "baseline_pairs": len(baseline), "allowlisted": known,
           "regressions": regressions[:MAX_LISTED], "regression_count": len(regressions)}
    if regressions:
        row.update(status="UNVERIFIED", reason="BDI_LOG_GATE", blocking=True)
    else:
        row.update(status="PASS", reason="BDI_BASELINE_ONLY", blocking=False)
    return row


def gate_pandora(text, allow, patch_codes=()):
    rules = [(re.compile(item["pattern"]), item.get("reason", ""))
             for item in allow.get("pandora_warn_allowlist") or []]
    warns = [line.rstrip() for line in text.splitlines() if line.startswith(("WARN", "ERROR", "FATAL"))]
    codes = [re.compile(r"\b" + re.escape(str(c)) + r"\b", re.I) for c in patch_codes]
    unlisted, blocking, listed = [], [], 0
    for line in warns:
        if any(rule.search(line) for rule, _reason in rules):
            listed += 1
            continue
        unlisted.append(line[:300])
        names_patch = line.startswith(("ERROR", "FATAL")) or bool(_PATCH_FAILURE.search(line)) or (
            re.search(r"(?i)\b(FAILED|missing)\b", line) and any(c.search(line) for c in codes))
        if names_patch:
            blocking.append(line[:300])
    row = {"warn_lines": len(warns), "allowlisted": listed, "unlisted": unlisted[:MAX_LISTED],
           "unlisted_count": len(unlisted), "blocking_lines": blocking[:MAX_LISTED]}
    if blocking:
        row.update(status="UNVERIFIED", reason="PANDORA_LOG_GATE", blocking=True)
    else:
        row.update(status="PASS" if not unlisted else "REPORTED",
                   reason="PANDORA_WARN_ALLOWLISTED" if not unlisted else "PANDORA_WARN_UNLISTED",
                   blocking=False)
    return row


def gate_tdm(text, allow, plugins=None):
    """API failures of TDM; an allowlisted optional-integration failure is dropped only while its
    provider DLL (absent_dll) is verifiably not installed. plugins=None (unknown) drops none of them."""
    ignore = [re.compile(re.escape(str(item["pattern"])), re.I) for item in allow.get("tdm_ignore") or []
              if not item.get("absent_dll") or (
                  plugins is not None and str(item["absent_dll"]).casefold() not in plugins)]
    reported = []
    for line in text.splitlines():
        if _severity(line) not in ("w", "warn", "warning", "e", "error", "c", "critical", "f", "fatal"):
            continue
        if not re.search(r"\bAPI\b|Failed to", line):
            continue
        if any(rule.search(line) for rule in ignore):
            continue
        reported.append(re.sub(r"^\[[^\]]*\] \[[^\]]*\] ", "", line)[:300])
    unique = sorted(set(reported))
    return {"status": "PASS" if not unique else "REPORTED",
            "reason": "TDM_API_CLEAN" if not unique else "TDM_API_ERRORS",
            "api_errors": unique[:MAX_LISTED], "blocking": False}


def evaluate(skse_dir, launched_at, *, pandora_log=None, allow=None, patch_codes=(),
             oar=True, bdi=True, tdm=True, plugins=None):
    """Run every applicable gate; returns the `log_gates` record.

    oar/bdi/tdm say whether that plugin is enabled (a disabled plugin is N/A, never a failure).
    plugins: lowercase enabled SKSE plugin DLL names (enabled_plugin_dlls), None when unknown.
    A stale, missing or unreadable required log is UNVERIFIED under that gate's reason."""
    allow = allow if allow is not None else load_allowlists()
    skse_dir = Path(skse_dir)
    out = {"launched_at": launched_at}
    blockers = []

    def run(name, enabled, filename, gate_reason, fn):
        if not enabled:
            out[name] = {"status": "N/A", "reason": "not_enabled", "blocking": False}
            return
        path = skse_dir / filename
        text, problem = read_run_log(path, launched_at)
        row = fn(text) if text is not None else _unverified(path, problem, gate_reason)
        row["path"] = str(path)
        out[name] = row
        if row.get("blocking"):
            blockers.append(row["reason"])

    run("oar", oar, "OpenAnimationReplacer.log", "OAR_LOG_GATE", gate_oar)
    run("bdi", bdi, "BehaviorDataInjector.log", "BDI_LOG_GATE", lambda t: gate_bdi(t, allow))
    run("tdm", tdm, "TrueDirectionalMovement.log", "TDM_LOG_GATE", lambda t: gate_tdm(t, allow, plugins))
    if tdm and out["tdm"].get("blocking"):  # an unreadable TDM log is reported, never blocking
        out["tdm"]["blocking"] = False
        blockers.remove("TDM_LOG_GATE")
    if pandora_log is not None:
        text, problem = read_run_log(pandora_log)
        if text is None:
            out["pandora"] = {"status": "REPORTED", "reason": "PANDORA_LOG_" + problem,
                              "blocking": False, "path": str(pandora_log)}
        else:
            out["pandora"] = gate_pandora(text, allow, patch_codes)
            out["pandora"]["path"] = str(pandora_log)
            if out["pandora"].get("blocking"):
                blockers.append(out["pandora"]["reason"])
    else:
        out["pandora"] = {"status": "N/A", "reason": "no_pandora_output", "blocking": False}
    out["blockers"] = blockers
    out["status"] = "UNVERIFIED" if blockers else "PASS"
    out["reason"] = blockers[0] if blockers else "LOG_GATES_CLEAN"
    return out


def summary_lines(gates):
    """One short line per gate that is not clean (for the run log)."""
    lines = []
    for name in ("oar", "bdi", "pandora", "tdm"):
        row = gates.get(name) or {}
        if row.get("status") in ("PASS", "N/A", None):
            continue
        lines.append(f"[world] log gate {name}: {row.get('status')} {row.get('reason')}"
                     + (f" ({row.get('detail')})" if row.get("detail") else ""))
    for name, row in sorted((gates.get("e4") or {}).items()):
        if isinstance(row, dict) and row.get("status") != "PASS":
            lines.append(f"[world] log gate {name}: {row.get('status')} {row.get('reason')}")
    return lines


def enabled_plugin_dlls(ctx):
    """Lowercase names of the SKSE plugin DLLs of enabled mods, MO2 overwrite and the game root."""
    from modops_conflicts import profile_mods
    names = {p.name.casefold() for name, enabled in profile_mods(ctx.profile_dir) if enabled
             for p in (Path(ctx.mo2) / "mods" / name / "SKSE" / "Plugins").glob("*.dll")}
    # MO2 always mounts overwrite (last); a DLL that only lives there is still loaded.
    for root in (Path(ctx.mo2) / "overwrite", Path(ctx.game) / "Data"):
        names.update(p.name.casefold() for p in (root / "SKSE" / "Plugins").glob("*.dll"))
    return names


def evaluate_run(ctx, launched_at, *, allow=None):
    """Gates for one finished world run; never raises (a failure is recorded as UNVERIFIED)."""
    try:
        plugins = enabled_plugin_dlls(ctx)
        output = Path(ctx.mo2) / "mods" / "Pandora Output"
        codes = []
        try:
            rows = json.loads((output / "Pandora_Engine" / "ActiveMods.json").read_text(encoding="utf-8-sig"))
            codes = [r["code"] for r in rows if isinstance(r, dict) and r.get("active") and r.get("code")]
        except (OSError, ValueError, KeyError):
            pass
        engine = output / "Engine.log"
        return evaluate(Path(ctx.ini) / "SKSE", launched_at,
                        pandora_log=engine if engine.parent.is_dir() else None, allow=allow,
                        patch_codes=codes, oar="openanimationreplacer.dll" in plugins,
                        bdi="behaviordatainjector.dll" in plugins,
                        tdm="truedirectionalmovement.dll" in plugins, plugins=plugins)
    except Exception as exc:  # a gate that cannot run must not leave the world at PASS
        return {"status": "UNVERIFIED", "reason": "LOG_GATES_UNVERIFIED",
                "error": f"{type(exc).__name__}: {exc}", "blockers": ["LOG_GATES_UNVERIFIED"]}


# ---- E4 gates: Papyrus stacks, Engine Fixes d3dx9_42 preload, CommunityShaders, SKSE co-save ----
# Each gate returns PASS, FAIL or UNVERIFIED with evidence lines. A missing, stale or unreadable log is
# UNVERIFIED, never FAIL. Not wired into evaluate(): the controller hooks evaluate_e4() at integration.

PAPYRUS_STAMP = "%m/%d/%Y - %I:%M:%S%p"
PAPYRUS_LOG = ("Logs", "Script", "Papyrus.0.log")  # under the My Games Skyrim Special Edition folder
_PAPYRUS_ENTRY = re.compile(r"^\[(\d{2}/\d{2}/\d{4} - \d{2}:\d{2}:\d{2}[AP]M)\] (.*)$")
_PAPYRUS_STACK_MARK = re.compile(r"^stack:\s*$", re.I)
# PROVISIONAL: "dumping stacks:" and "Dumping stack <id>:" are engine forms from knowledge, not seen in any
# local log. Confirm against a real VM-overload log before relying on them.
_PAPYRUS_DUMP_TEXT = re.compile(r"\b(dumping stacks?|stack dump)\b", re.I)
_PAPYRUS_FRAME = re.compile(r'\.(\w+)\.\w+\(\)\s+-\s+"([^"]*)"')  # <script>.<function>() - "<file>"
_D3DX9_HOOK = re.compile(r"registering preload hook\s*$", re.I)
_D3DX9_FAILED = re.compile(r"\bfail", re.I)
# The thread id is space-padded to five characters ("[5612 ]" for a four-digit id), so allow padding.
_CS_LINE = re.compile(r"^\[\d{2}:\d{2}:\d{2}\.\d{3}\] \[ *\d+ *\] \[([IWEDC])\] (.*)$")
_CS_FRAMEGEN = re.compile(r"\[Frame Generation\] Frame Generation enabled")
_CS_UPSCALER = re.compile(r"\[Streamline\] DLSS is available|\[Upscaling\].*\b(enabled|active)\b", re.I)
# PROVISIONAL: the SKSE "Loading plugin list:" block maps (old -> new) per plugin. A plugin that
# SKSE gives slot 255 (or 65535 for a light slot) is treated as missing on reload. This is from engine
# knowledge and needs one live confirmation (load a save with a test plugin disabled).
_SKSE_PLUGIN_LIST = re.compile(r"^Loading plugin list:\s*$")
_SKSE_PLUGIN_MAP = re.compile(r"^\s*\((\d+) -> (\d+)\)\s+(.+?)\s*$")
_SKSE_MISSING_SLOTS = ("255", "65535")


def _e4_unverified(reason, **extra):
    return dict({"status": "UNVERIFIED", "reason": reason, "blocking": True, "evidence": []}, **extra)


def _papyrus_entries(text):
    entries = []
    for line in text.splitlines():
        found = _PAPYRUS_ENTRY.match(line)
        if found:
            entries.append({"stamp": found.group(1), "message": found.group(2), "stack": False, "frames": []})
        elif entries and _PAPYRUS_STACK_MARK.match(line):
            entries[-1]["stack"] = True
        elif entries and entries[-1]["stack"] and line[:1] in ("\t", " "):
            entries[-1]["frames"].append(line.strip())
    for entry in entries:
        if _PAPYRUS_DUMP_TEXT.search(entry["message"]):
            entry["stack"] = True
    return entries


def _papyrus_in_window(stamp, since):
    if since is None:
        return True
    try:
        return datetime.strptime(stamp, PAPYRUS_STAMP) >= since
    except ValueError:
        return True


def _papyrus_script(frames):
    """Script of the first non-native frame (the segment before the function name), or '' if none."""
    for frame in frames:
        found = _PAPYRUS_FRAME.search(frame)
        if found and found.group(2) != "<native>":
            return found.group(1)
    return ""


def _papyrus_qa_or_unattributed(frames):
    """True when no non-native frame names a script, or any non-native frame is a ModOpsQA* script."""
    scripts = [m.group(1) for m in map(_PAPYRUS_FRAME.search, frames) if m and m.group(2) != "<native>"]
    return not scripts or any(s.lower().startswith("modopsqa") for s in scripts)


_PAPYRUS_OWNER = re.compile(r"^\[(.*?)\]\.\w+\.\w+\(\)\s+-\s+\"")
_PAPYRUS_QUEST = re.compile(r"(?:^|\s)quest\s+(\S+)\s+\(")


def _papyrus_quest(frames):
    """Quest name of the first non-native frame owner ('[alias Player on quest Q (id)]' or '[Q (id)]'), or ''."""
    for frame in frames:
        found = _PAPYRUS_FRAME.search(frame)
        if found and found.group(2) != "<native>":
            owner = _PAPYRUS_OWNER.match(frame)
            if not owner:
                return ""
            text = owner.group(1)
            quest = _PAPYRUS_QUEST.search(text)
            if quest:
                return quest.group(1)
            bare = re.match(r"(\S+)\s+\([0-9A-Fa-f]+\)$", text)
            return bare.group(1) if bare else ""
    return ""


def _papyrus_listed(entry, rules):
    """An allowlist rule matches only when its message pattern and its script regex both match.

    Each rule carries 'pattern' (message) and 'script' (fullmatch on the first non-native frame's script),
    and may carry 'quest' (fullmatch on the quest named by that frame's owner; an unknown quest never matches).
    A rule without 'script' is skipped in gate_papyrus, so a message alone can never be allowlisted."""
    script = _papyrus_script(entry["frames"])
    quest = _papyrus_quest(entry["frames"])
    return any(msg.search(entry["message"]) and scope.fullmatch(script)
               and (owner is None or (quest and owner.fullmatch(quest)))
               for msg, scope, owner in rules)


def gate_papyrus(text, allow=None, since=None):
    """FAIL when a stack block (an error line followed by a 'stack:' block) is outside the allowlist.

    since: datetime; entries stamped before it (earlier sessions) are ignored. Errors are counted only.
    No entry inside the window is UNVERIFIED, never PASS."""
    rules = [(re.compile(item["pattern"]), re.compile(item["script"], re.I),
              re.compile(item["quest"], re.I) if item.get("quest") else None)
             for item in (allow or {}).get("papyrus_stack_allowlist") or [] if item.get("script")]
    entries = _papyrus_entries(text)
    if not entries:
        return _e4_unverified("PAPYRUS_FORMAT_UNKNOWN")
    entries = [e for e in entries if _papyrus_in_window(e["stamp"], since)]
    if not entries:
        return _e4_unverified("PAPYRUS_NO_ENTRIES_IN_WINDOW")
    blocks = [e for e in entries if e["stack"]]
    unlisted = [e for e in blocks if not _papyrus_listed(e, rules)]
    # Report-only: a named third-party script's unlisted block. Still FAIL: VM dumps, QA-owned scripts and
    # blocks with no attributable script (R22: stop one new modlist script flake per live run).
    fatal = [e for e in unlisted if _PAPYRUS_DUMP_TEXT.search(e["message"])
             or _papyrus_qa_or_unattributed(e["frames"])]
    errors = sum(1 for e in entries if e["message"].lower().startswith("error:"))
    evidence = [f"errors={errors} stack_blocks={len(blocks)} unlisted={len(unlisted)} blocking={len(fatal)}"]
    for entry in unlisted[:MAX_LISTED]:
        evidence.append(f"[{entry['stamp']}] {entry['message']}"[:300])
        evidence.extend(f"    {frame}"[:300] for frame in entry["frames"][:2])
    row = {"errors": errors, "stack_blocks": len(blocks), "unlisted_stack_blocks": len(unlisted),
           "blocking_stack_blocks": len(fatal), "evidence": evidence}
    if fatal:
        row.update(status="FAIL", reason="PAPYRUS_STACK_DUMP", blocking=True)
    elif unlisted:
        row.update(status="PASS", reason="PAPYRUS_UNLISTED_REPORT_ONLY", blocking=False)
    else:
        row.update(status="PASS", reason="PAPYRUS_NO_UNLISTED_STACK", blocking=False)
    return row


def gate_d3dx9_preload(text):
    """PASS when the d3dx9_42 preloader line 'registering preload hook' is followed by 'success'.

    FAIL only when that line is followed by a failure line. Any other shape is UNVERIFIED."""
    lines = [line.strip() for line in text.splitlines()]
    for index, line in enumerate(lines):
        if not _D3DX9_HOOK.search(line):
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        evidence = [line[:300], following[:300]]
        if following.casefold() == "success":
            return {"status": "PASS", "reason": "D3DX9_PRELOAD_OK", "blocking": False, "evidence": evidence}
        if _D3DX9_FAILED.search(following):
            return {"status": "FAIL", "reason": "D3DX9_PRELOAD_FAILED", "blocking": True, "evidence": evidence}
        return _e4_unverified("D3DX9_PRELOAD_NOT_CONFIRMED", evidence=evidence)
    return _e4_unverified("D3DX9_PRELOAD_LINE_NOT_FOUND")


def _cs_is_error(level, message):
    if level in ("E", "C"):
        return True
    return (level != "I" and re.search(r"(?i)\b(fail\w*|error)\b", message) is not None
            and re.search(r"(?i)shader", message) is not None and re.search(r"(?i)compil", message) is not None)


def gate_community_shaders(text):
    """FAIL on any init or shader compile error line; PASS only when frame generation and the upscaler
    are both confirmed active. Lines without the CommunityShaders '[time] [thread] [level] message' shape
    mean an unknown format (UNVERIFIED)."""
    rows = [m.groups() for m in (_CS_LINE.match(line) for line in text.splitlines()) if m]
    if not rows:
        return _e4_unverified("CS_FORMAT_UNKNOWN")
    errors = [f"[{level}] {message}"[:300] for level, message in rows if _cs_is_error(level, message)]
    framegen = [message for _level, message in rows if _CS_FRAMEGEN.search(message)]
    upscaler = [message for _level, message in rows if _CS_UPSCALER.search(message)]
    evidence = [f"errors={len(errors)} frame_generation={len(framegen)} upscaler={len(upscaler)}"]
    evidence.extend(errors[:MAX_LISTED])
    if errors:
        return {"status": "FAIL", "reason": "CS_INIT_OR_COMPILE_ERROR", "blocking": True,
                "evidence": evidence, "errors": len(errors)}
    if not framegen or not upscaler:
        missing = [name for name, found in (("frame_generation", framegen), ("upscaler", upscaler)) if not found]
        return _e4_unverified("CS_ACTIVE_NOT_CONFIRMED", detail=",".join(missing), evidence=evidence)
    return {"status": "PASS", "reason": "CS_CLEAN_ACTIVE", "blocking": False, "evidence": evidence}


def frame_generation_enabled(ctx, launched_at):
    """True only when this run's CommunityShaders.log says frame generation is enabled (else False, so
    the stricter 90 / 60 perf floor applies)."""
    text, _problem = read_run_log(Path(ctx.ini) / "SKSE" / "CommunityShaders.log", launched_at)
    return bool(text) and _CS_FRAMEGEN.search(text) is not None


def _skse_plugin_map(log_text):
    """(old, new, name) rows of the last 'Loading plugin list:' block; None when the block is absent."""
    lines = log_text.splitlines()
    starts = [i for i, line in enumerate(lines) if _SKSE_PLUGIN_LIST.match(line.strip())]
    if not starts:
        return None
    rows = []
    for line in lines[starts[-1] + 1:]:
        found = _SKSE_PLUGIN_MAP.match(line)
        if not found:
            break
        rows.append(found.groups())
    return rows or None


def skse_cosave_problems(log_text):
    """Plugin-list rows that SKSE maps to a missing slot (provisional, see _SKSE_MISSING_SLOTS)."""
    if not log_text:
        return []
    rows = _skse_plugin_map(log_text) or []
    return [f"({old} -> {new})\t{name}"[:300] for old, new, name in rows if new in _SKSE_MISSING_SLOTS]


def gate_skse_cosave(text):
    """FAIL when a plugin maps to a missing slot; UNVERIFIED when no plugin list block is present."""
    if not text:
        return _e4_unverified("SKSE_LOG_FORMAT_UNKNOWN")
    if _skse_plugin_map(text) is None:
        # SKSE writes "Loading plugin list:" only when it loads a co-save; a run that loaded no
        # save (no save-check) has nothing to judge. "Saving plugin list:" (autosaves) is no proof.
        saves = sum(1 for line in text.splitlines() if line.strip() == "Saving plugin list:")
        return _e4_unverified("SKSE_PLUGIN_LIST_NOT_FOUND",
                              detail=f"no co-save was loaded in this run ({saves} co-save(s) written)")
    problems = skse_cosave_problems(text)
    if problems:
        return {"status": "FAIL", "reason": "SKSE_COSAVE_MISSING_PLUGIN", "blocking": True,
                "evidence": problems[:MAX_LISTED], "problems": len(problems)}
    return {"status": "PASS", "reason": "SKSE_PLUGIN_LIST_CLEAN", "blocking": False,
            "evidence": ["plugin list block present; no plugin maps to a missing slot (provisional)"]}


def evaluate_e4(ctx, launched_at, *, allow=None):
    """The four E4 gates for one world run, keyed by gate name. Never raises: an error is UNVERIFIED.

    Papyrus uses the My Games Logs/Script folder and the run start as its window; d3dx9_42.log is
    written to the game root; CommunityShaders.log and skse64.log are in the My Games SKSE folder."""
    names = ("papyrus", "engine_fixes_preload", "community_shaders", "skse_cosave")
    try:
        allow = allow if allow is not None else load_allowlists()
        since = datetime.fromtimestamp(launched_at) if launched_at is not None else None
        ini_skse = Path(ctx.ini) / "SKSE"
        specs = (
            ("papyrus", Path(ctx.ini).joinpath(*PAPYRUS_LOG), "PAPYRUS",
             lambda text: gate_papyrus(text, allow, since)),
            ("engine_fixes_preload", Path(ctx.game) / "d3dx9_42.log", "D3DX9_42", gate_d3dx9_preload),
            ("community_shaders", ini_skse / "CommunityShaders.log", "CS", gate_community_shaders),
            ("skse_cosave", ini_skse / "skse64.log", "SKSE", gate_skse_cosave),
        )
    except Exception as exc:  # a gate that cannot start is UNVERIFIED for every log
        error = f"{type(exc).__name__}: {exc}"
        return {name: _e4_unverified("E4_GATES_ERROR", error=error) for name in names}
    out = {}
    for name, path, prefix, fn in specs:
        try:
            text, problem = read_run_log(path, launched_at)
            row = fn(text) if text is not None else _e4_unverified(f"{prefix}_{problem}")
        except Exception as exc:  # a gate that cannot run is UNVERIFIED, never PASS or FAIL
            row = _e4_unverified(f"{prefix}_ERROR", error=f"{type(exc).__name__}: {exc}")
        row["path"] = str(path)
        out[name] = row
    return out


def merge_e4(gates, e4):
    """Fold the E4 rows into a log_gates record (VERIFY only). A FAIL row blocks the run; an
    UNVERIFIED row is reported under "e4_unverified" and never blocks (E9 counts it NOT_DONE)."""
    gates["e4"] = e4
    failed = [name for name, row in sorted(e4.items()) if row.get("status") == "FAIL"]
    gates["e4_unverified"] = [name for name, row in sorted(e4.items())
                              if row.get("status") == "UNVERIFIED"]
    if failed:
        blockers = gates.setdefault("blockers", [])
        blockers.extend(e4[name].get("reason") or name.upper() for name in failed)
        gates["status"] = "UNVERIFIED"
        gates["reason"] = blockers[0]
    return gates
