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
  TDM      API errors other than the SmoothCam and IDRC ones are reported only
"""

from __future__ import annotations

import json
import re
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


def gate_tdm(text, allow):
    ignore = [re.compile(re.escape(str(item["pattern"])), re.I) for item in allow.get("tdm_ignore") or []]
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
             oar=True, bdi=True, tdm=True):
    """Run every applicable gate; returns the `log_gates` record.

    oar/bdi/tdm say whether that plugin is enabled (a disabled plugin is N/A, never a failure).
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
    run("tdm", tdm, "TrueDirectionalMovement.log", "TDM_LOG_GATE", lambda t: gate_tdm(t, allow))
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
    return lines


def enabled_plugin_dlls(ctx):
    """Lowercase names of the SKSE plugin DLLs of enabled mods and of the game root."""
    from modops_conflicts import profile_mods
    names = {p.name.casefold() for name, enabled in profile_mods(ctx.profile_dir) if enabled
             for p in (Path(ctx.mo2) / "mods" / name / "SKSE" / "Plugins").glob("*.dll")}
    names.update(p.name.casefold() for p in (Path(ctx.game) / "Data" / "SKSE" / "Plugins").glob("*.dll"))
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
                        tdm="truedirectionalmovement.dll" in plugins)
    except Exception as exc:  # a gate that cannot run must not leave the world at PASS
        return {"status": "UNVERIFIED", "reason": "LOG_GATES_UNVERIFIED",
                "error": f"{type(exc).__name__}: {exc}", "blockers": ["LOG_GATES_UNVERIFIED"]}
