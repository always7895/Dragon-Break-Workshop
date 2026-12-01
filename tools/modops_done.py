"""E9: the done report. Reads the reports that go already writes and decides DONE or NOT_DONE.

Read-only against the game and the profile: it only reads report files and, for the current
fingerprints, calls the same pure helpers go uses. It writes one file, modops-done.json, unless
write=False. Every criterion is one row with status DONE, NOT_DONE or MISSING, the evidence file
and the reason. A missing report is MISSING, and a MISSING row is NOT_DONE for the overall result.

Reports read (profile folder unless noted):
  modops-verify.json, modops-lod-run.json, modops-lod-gates.json, modops-grass-auto.json, modops-loot.json,
  modops-world.json (combat_qa, perf, log_gates.e4), modops-textures.json (purple_gate),
  modops-finalscan.json (E7 verify_final_winners report, written by the controller hook in go),
  the conflict patch receipt (mods/ModOps - Conflict Patch/.modops-generate.json summary) and,
  when newer than that receipt, modops-conflict-report.json (T12e),
  modops-e5.json (E5), modops-mcm-verify.json (E6a), modops-newgame-e3.json (E3),
  modops-second-go.json (controller marker), modops-deleted-records.json (F11), the PGPatcher
  receipt in mods/PGPatcher Output and the F2 critical reports: modops-generator-ownership.json,
  modops-autogen.json (EasyNPC), modops-skse-scan.json, modops-refcount.json and
  modops-masters.json. CS is compared now through
  modops_stability.tune(dry_run=True); grass is bound to the current fingerprint.
Controller hooks: done_report(ctx, go_report=None, go_started=...) is called last in go; the
in-memory go report is ctx._go_report. Every per-run file must be written at or after go_started.
Allowlists: config/log-gate-allowlists.json and config/texture-qa-allowlist.json (repo config),
plus config/final-english-allowlist.json (E7) and config/quick-auto-clean.json (F11) when present.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "modops.done.v1"
DONE, NOT_DONE, MISSING = "DONE", "NOT_DONE", "MISSING"
OUT_NAME = "modops-done.json"
SECOND_GO_MARKER = "modops-second-go.json"
FINALSCAN = "modops-finalscan.json"
FINALSCAN_SCHEMA = "modops.finalscan.v1"
CONFLICT_PATCH_DIR = "ModOps - Conflict Patch"
CONFLICT_RECEIPT = ".modops-generate.json"
PGPATCHER_RECEIPT = Path("PGPatcher Output") / ".modops-generate.json"
REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST_FILES = ("config/log-gate-allowlists.json", "config/texture-qa-allowlist.json")
OPTIONAL_ALLOWLIST_FILES = ("config/final-english-allowlist.json",  # E7; checked when present
                            "config/quick-auto-clean.json")  # F11 vetted QuickAutoClean plugins
BODY_STATUSES = ("CURRENT", "GENERATED")
OWNERSHIP_REPORT = "modops-generator-ownership.json"
AUTOGEN_REPORT = "modops-autogen.json"
EASYNPC_OK = ("CURRENT", "DISABLED")
# Not a blocker (only FAILED and unknown states block): the output is disabled, so the game is safe.
# Value = the owner step shown with the warning.
EASYNPC_WARN = {
    "REJECTED": "the same plugin set failed before and is not retried; change the plugin set"
                " (add, remove or update a mod) to allow a new EasyNPC run, or fix the cause named above",
    "TOOL_MISSING": "EasyNPC is not installed, so its output stays disabled; install EasyNPC to"
                    " generate it",
}
# SKSE DLL statuses that prove the winning DLL fits 1.7.104 (header or a current matching-runtime
# log); NON_PLUGIN is a DLL the log names as no SKSE plugin at all.
SKSE_OK = ("LOADED", "HEADER_OK", "NON_PLUGIN")
# F2: a critical row that is not DONE stops go before the game stage and makes go exit != 0.
CRITICAL_ROWS = ("generators", "loot", "skse_dlls", "refcount", "masters", "purple")




class _Unreadable:
    """Marks a report that exists but cannot be parsed; it is NOT_DONE, not MISSING."""

    def __init__(self, error):
        self.error = error


STALE = "STALE"
SLACK = 2.0  # seconds of filesystem timestamp slack


def _read(path: Path):
    """dict/list, None when absent, or _Unreadable."""
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return _Unreadable(f"{type(exc).__name__}: {exc}")


def _row(rid, criterion, status, evidence, reason=""):
    return {"id": rid, "criterion": criterion, "status": status, "evidence": evidence,
            "reason": reason}


def _profile(ctx) -> Path:
    return Path(ctx.profile_dir)


def _mtime(path: Path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def _epoch(value):
    """Epoch seconds from a number, datetime or ISO string; None when unknown."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp()
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()


class _Run:
    """The inputs of one done_report: ctx, the in-memory go report and the go start time."""

    def __init__(self, ctx, go_report, go_started, pipeline_started=None, from_go=False):
        self.ctx = ctx
        self.go_report = go_report if isinstance(go_report, dict) else None
        self.started = _epoch(go_started if go_started is not None else getattr(ctx, "_go_started", None))
        # Start of the full go that wrote the files a fastpath go does not rewrite (loot, textures,
        # e5, mcm). Equal to the go start in a full go; unknown means the strict go start applies.
        self.pipeline_started = _epoch(pipeline_started)
        if self.pipeline_started is None:
            self.pipeline_started = self.started
        self.from_go = from_go

    def stale(self, path: Path, anchor="go"):
        """True when the file is older than the anchor. Always False without a go start time
        (a go caller gets a NOT_DONE freshness row instead)."""
        start = self.pipeline_started if anchor == "pipeline" else self.started
        if start is None:
            return False
        stamp = _mtime(path)
        return stamp is None or stamp < start - SLACK


def _fresh_read(run: _Run, rid, criterion, name, evidence=None, anchor="go"):
    """(data, None) for a readable, fresh dict report, else (None, row)."""
    path = _profile(run.ctx) / name
    ev = evidence or name
    data = _read(path)
    if data is None:
        return None, _row(rid, criterion, MISSING, ev, f"{name} missing")
    if isinstance(data, _Unreadable):
        return None, _row(rid, criterion, NOT_DONE, ev, f"{name} unreadable: {data.error}")
    if run.stale(path, anchor):
        return None, _row(rid, criterion, NOT_DONE, ev, f"{STALE}: {name} is older than this go")
    if not isinstance(data, dict):
        return None, _row(rid, criterion, NOT_DONE, ev, f"{name} is not an object")
    return data, None


def _e4(world):
    """modops-world.json log_gates.e4 rows, or None."""
    if not isinstance(world, dict):
        return None
    gates = world.get("log_gates")
    if not isinstance(gates, dict):
        return None
    e4 = gates.get("e4")
    return e4 if isinstance(e4, dict) else None


def _current_lod_fingerprint(ctx):
    """The LOD input fingerprint go would write now (modops_autogen.lod_fingerprint), or None."""
    try:
        import modops_autogen
        return modops_autogen.lod_fingerprint(ctx)
    except Exception:  # noqa: BLE001 - an unavailable fingerprint is MISSING, never a guess
        return None


def _current_body_fingerprints(ctx):
    """BodySlide and HIMBO receipt fingerprints now (modops.body_receipt_fingerprints), or None."""
    try:
        import modops
        catalogue = modops.load_json(ctx.catalogue)
        return modops.body_receipt_fingerprints(ctx, catalogue)
    except Exception:  # noqa: BLE001
        return None


def _current_grass_fingerprint(ctx):
    try:
        import modops_ngio
        return modops_ngio.fingerprint(ctx)
    except Exception:  # noqa: BLE001
        return None


def _grass_cache_status(ctx):
    """modops_stability.grass_precache(execute=False)["status"], or None when it cannot run."""
    try:
        import modops_stability
        return modops_stability.grass_precache(ctx, execute=False).get("status")
    except Exception:  # noqa: BLE001
        return None


def _cs_dry_run(ctx):
    """modops_stability.tune(dry_run=True): the result dict, or the exception text as a str."""
    try:
        import modops_stability
        return modops_stability.tune(ctx, dry_run=True)
    except Exception as exc:  # noqa: BLE001 - ValueError for a missing owned key or a foreign dxgi proxy
        return f"{type(exc).__name__}: {exc}"


def _catalogue(ctx):
    try:
        import modops
        data = modops.load_json(ctx.catalogue)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


VERIFY_CRIT = "verify PASS from the launch after LOD"


def _check_verify(run: _Run):
    ctx, ev = run.ctx, "go report (in memory) or modops-verify.json"
    data = run.go_report if run.go_report is not None else getattr(ctx, "_go_report", None)
    source = "in-memory go report"
    if not isinstance(data, dict):
        path = _profile(ctx) / "modops-verify.json"
        data = _read(path)
        source = "modops-verify.json"
        if data is None:
            return _row("verify", VERIFY_CRIT, MISSING, ev, "no go report and modops-verify.json missing")
        if isinstance(data, _Unreadable):
            return _row("verify", VERIFY_CRIT, NOT_DONE, ev, data.error)
        if run.stale(path):
            return _row("verify", VERIFY_CRIT, NOT_DONE, ev, f"{STALE}: modops-verify.json is older than this go")
        if not isinstance(data, dict):
            return _row("verify", VERIFY_CRIT, NOT_DONE, ev, "modops-verify.json is not an object")
    if data.get("mode") != "VERIFY":
        return _row("verify", VERIFY_CRIT, NOT_DONE, ev, f"mode {data.get('mode')} (VERIFY required)")
    result = data.get("result")
    if result != "VERIFY_PASS":
        return _row("verify", VERIFY_CRIT, NOT_DONE, ev, f"result {result}")
    if data.get("post_verify_failure"):
        return _row("verify", VERIFY_CRIT, NOT_DONE, ev, f"post_verify_failure {data.get('post_verify_failure')}")
    if str(data.get("new_game_e3") or "") == "FAIL":
        return _row("verify", VERIFY_CRIT, NOT_DONE, ev, "new_game_e3 FAIL")
    lod_path = _profile(ctx) / "modops-lod-run.json"
    lod_run = _read(lod_path)
    generated = (isinstance(lod_run, dict) and bool(lod_run.get("pending")) and not run.stale(lod_path))
    first = data.get("first_verify_launch")
    if generated or first is not None:
        if not isinstance(first, dict) or data.get("first_verify_outcome") is None:
            return _row("verify", VERIFY_CRIT, NOT_DONE, ev,
                        "LOD rebuilt this go but no post-LOD verify launch evidence "
                        "(first_verify_launch, first_verify_outcome)")
        before = set(first.get("game_pids") or [])
        after = set(data.get("game_pids") or [])
        if not after or after & before:
            return _row("verify", VERIFY_CRIT, NOT_DONE, ev,
                        "final verify game_pids are empty or equal to the pre-LOD launch")
        return _row("verify", VERIFY_CRIT, DONE, ev, f"VERIFY_PASS from a separate post-LOD launch ({source})")
    return _row("verify", VERIFY_CRIT, DONE, ev, f"VERIFY_PASS, no LOD rebuilt this go ({source})")


def _check_lod(run: _Run):
    ctx = run.ctx
    ev = "modops-lod-run.json"
    crit = "LOD CURRENT with the current fingerprint and the post-LOD gates PASS"
    data = _read(_profile(ctx) / ev)
    if data is None:
        return _row("lod", crit, MISSING, ev, "modops-lod-run.json missing")
    if isinstance(data, _Unreadable):
        return _row("lod", crit, NOT_DONE, ev, data.error)
    if not isinstance(data, dict) or data.get("status") != "CURRENT":
        return _row("lod", crit, NOT_DONE, ev, f"status {data.get('status') if isinstance(data, dict) else data}")
    now = _current_lod_fingerprint(ctx)
    if now is None:
        return _row("lod", crit, MISSING, ev, "current LOD fingerprint unavailable")
    if data.get("fingerprint") != now:
        return _row("lod", crit, NOT_DONE, ev, "LOD fingerprint differs from the current one")
    auto = _read(_profile(ctx) / "modops-lod-auto.json")
    ev += "; modops-lod-auto.json"
    if not isinstance(auto, dict):
        return _row("lod", crit, MISSING if auto is None else NOT_DONE, ev,
                    "modops-lod-auto.json (chain state) missing or unreadable")
    if auto.get("status") != "CURRENT" or auto.get("input_fingerprint") != now:
        return _row("lod", crit, NOT_DONE, ev,
                    f"LOD chain state {auto.get('status')} (rolled back, rejected or for another fingerprint)")
    try:
        import modops_autogen
        if (_profile(ctx) / modops_autogen.PENDING_LOD_FILE).exists():
            return _row("lod", crit, NOT_DONE, ev, "a generated LOD chain is still pending (not verified)")
    except Exception:  # noqa: BLE001
        pass
    gates = _read(_profile(ctx) / "modops-lod-gates.json")
    ev += "; modops-lod-gates.json"
    if not isinstance(gates, dict):
        return _row("lod", crit, MISSING if gates is None else NOT_DONE, ev,
                    "post-LOD gates (order, placement, budgets) not recorded")
    if gates.get("fingerprint") != now or gates.get("status") != "PASS":
        problems = "; ".join(str(p) for p in (gates.get("problems") or [])[:3])
        return _row("lod", crit, NOT_DONE, ev,
                    f"post-LOD gates {gates.get('status')} for this fingerprint: {problems}".rstrip(": "))
    return _row("lod", crit, DONE, ev, "CURRENT, fingerprint equal, post-LOD gates PASS")


def _check_grass(run: _Run):
    """DONE only while the cache is ready and loaded now; a DONE receipt alone proves nothing."""
    ctx = run.ctx
    crit = "grass cache ready and loaded now (live status; receipt fingerprint bound)"
    ev = "modops-grass-auto.json fingerprint; grass_precache(execute=False) status"
    state = _read(_profile(ctx) / "modops-grass-auto.json")
    receipt = ""
    if isinstance(state, dict) and state.get("status") == "DONE":
        now = _current_grass_fingerprint(ctx)
        receipt = ("DONE receipt with the current fingerprint" if now is not None
                   and state.get("fingerprint") == now else "DONE receipt for another fingerprint")
    status = _grass_cache_status(ctx)
    if status is None:
        return _row("grass", crit, MISSING, ev, "grass status unavailable" + (f" ({receipt})" if receipt else ""))
    try:
        import modops_autogen
        ready = modops_autogen.GRASS_READY
    except Exception:  # noqa: BLE001
        ready = ("PASS", "ALREADY_DONE", "PREGENERATED", "CACHE_CLAIMED", "VERIFIED")
    if status in ready:
        return _row("grass", crit, DONE, ev, f"cache {status}" + (f"; {receipt}" if receipt else ""))
    return _row("grass", crit, NOT_DONE, ev, f"cache {status}" + (f"; {receipt}" if receipt else ""))


def _check_loot(run: _Run):
    crit = "LOOT PASS (FALLBACK is NOT_DONE)"
    data, bad = _fresh_read(run, "loot", crit, "modops-loot.json", anchor="pipeline")
    if bad:
        return bad
    value = data.get("status")
    if value is None:
        return _row("loot", crit, MISSING, "modops-loot.json", "no status field")
    return _row("loot", crit, DONE if value == "PASS" else NOT_DONE, "modops-loot.json", str(value))


def _check_world_block(run: _Run, rid, criterion, key):
    ev = "modops-world.json"
    world, bad = _fresh_read(run, rid, criterion, ev)
    if bad:
        return bad
    if key is None:
        value = world.get("status")
        if value is None:
            return _row(rid, criterion, MISSING, ev, "status missing in modops-world.json")
    else:
        block = world.get(key)
        if not isinstance(block, dict) or block.get("status") is None:
            return _row(rid, criterion, MISSING, ev, f"{key} missing in modops-world.json")
        value = block.get("status")
    return _row(rid, criterion, DONE if value == "PASS" else NOT_DONE, ev, str(value))


def _check_log_gate(run: _Run, rid, criterion, gate_name, extra=None):
    ev = "modops-world.json log_gates.e4"
    world, bad = _fresh_read(run, rid, criterion, "modops-world.json", ev)
    if bad:
        return bad
    e4 = _e4(world)
    if e4 is None:
        return _row(rid, criterion, MISSING, ev, "log_gates.e4 missing in modops-world.json")
    row = e4.get(gate_name)
    if not isinstance(row, dict) or row.get("status") is None:
        return _row(rid, criterion, MISSING, ev, f"{gate_name} missing")
    status = row.get("status")
    if status != "PASS":
        # UNVERIFIED counts NOT_DONE until a live log confirms PASS (E12 rule for d3dx9 and CS).
        return _row(rid, criterion, NOT_DONE, ev, f"{status} {row.get('reason') or ''}".strip())
    if extra is not None:
        ok, why = extra(row)
        if not ok:
            return _row(rid, criterion, NOT_DONE, ev, why)
    return _row(rid, criterion, DONE, ev, "PASS")


def _papyrus_extra(row):
    blocking = row.get("blocking_stack_blocks")   # unlisted third-party blocks are report-only
    if blocking is None:
        return False, "blocking_stack_blocks missing"
    if blocking != 0:
        return False, f"{blocking} blocking Papyrus stack dumps"
    return True, ""


def _check_visits(run: _Run):
    """Whiterun and a dungeon visit with no crash log. No code at base writes this yet: MISSING."""
    crit = "Whiterun and dungeon visits with no crash log"
    ev = "modops-world.json visits"
    world, bad = _fresh_read(run, "visits", crit, "modops-world.json", ev)
    if bad:
        return bad
    visits = world.get("visits")
    if not isinstance(visits, dict):
        return _row("visits", crit, MISSING, ev, "visits not written by any module yet")
    for key in ("whiterun", "dungeon"):
        block = visits.get(key)
        if not isinstance(block, dict) or block.get("status") is None:
            return _row("visits", crit, MISSING, ev, f"visits.{key} missing")
        if block.get("status") != "PASS" or block.get("crash_log"):
            return _row("visits", crit, NOT_DONE, ev, f"visits.{key} {block.get('status')}")
    return _row("visits", crit, DONE, ev, "Whiterun and dungeon PASS, no crash log")


def _check_purple(run: _Run):
    crit = "purple gate PASS"
    ev = "modops-textures.json"
    data, bad = _fresh_read(run, "purple", crit, ev, anchor="pipeline")
    if bad:
        return bad
    value = data.get("purple_gate")
    if value is None:
        return _row("purple", crit, MISSING, ev, "purple_gate missing")
    return _row("purple", crit, DONE if value == "PASS" else NOT_DONE, ev, str(value))


def _check_generators(run: _Run):
    crit = "EasyNPC not FAILED and every generator output won by its own generator"
    own, bad = _fresh_read(run, "generators", crit, OWNERSHIP_REPORT, anchor="pipeline")
    if bad:
        return bad
    problems = own.get("problems")
    if not isinstance(problems, list):
        return _row("generators", crit, MISSING, OWNERSHIP_REPORT, "problems missing")
    if problems:
        return _row("generators", crit, NOT_DONE, OWNERSHIP_REPORT,
                    "generator output ownership violated: " + "; ".join(map(str, problems[:3])))
    auto, bad = _fresh_read(run, "generators", crit, AUTOGEN_REPORT, anchor="pipeline")
    if bad:
        return bad
    if auto.get("error"):
        return _row("generators", crit, NOT_DONE, AUTOGEN_REPORT, "EasyNPC FAILED: " + str(auto["error"]))
    easynpc = auto.get("easynpc")
    if easynpc is None:
        if (_catalogue(run.ctx).get("easynpc_generation") or {}).get("enabled"):
            return _row("generators", crit, MISSING, AUTOGEN_REPORT, "easynpc missing although enabled")
        return _row("generators", crit, DONE, OWNERSHIP_REPORT, "ownership PASS; EasyNPC not enabled")
    status = easynpc.get("status") if isinstance(easynpc, dict) else easynpc
    why = (easynpc.get("error") or easynpc.get("reason") or easynpc.get("note")
           if isinstance(easynpc, dict) else None)
    if status in EASYNPC_WARN:
        # The same inputs already failed once; the output is disabled and the game is safe. This is
        # not a blocker: it clears by itself when the plugin set (the input fingerprint) changes.
        row = _row("generators", crit, DONE, AUTOGEN_REPORT,
                   f"ownership PASS; EasyNPC {status} (output disabled, not blocking)")
        row["warning"] = (f"EasyNPC {status}" + (f": {why}" if why else "") + "; " +
                          EASYNPC_WARN[status])
        return row
    if status not in EASYNPC_OK:
        return _row("generators", crit, NOT_DONE, AUTOGEN_REPORT,
                    f"EasyNPC {status}" + (f": {why}" if why else ""))
    return _row("generators", crit, DONE, AUTOGEN_REPORT, f"ownership PASS; EasyNPC {status}")


def _check_skse_dlls(run: _Run):
    crit = "every enabled SKSE DLL loaded or its header declares the installed runtime"
    ev = "modops-skse-scan.json"
    data, bad = _fresh_read(run, "skse_dlls", crit, ev, anchor="pipeline")
    if bad:
        return bad
    dlls = data.get("dlls")
    if not isinstance(dlls, list):
        return _row("skse_dlls", crit, MISSING, ev, "dlls missing")
    if data.get("unreadable_mods"):
        return _row("skse_dlls", crit, NOT_DONE, ev, "UNVERIFIED_UNREADABLE: " + ", ".join(
            str(m.get("name") if isinstance(m, dict) else m) for m in data["unreadable_mods"][:5]))
    open_rows = []
    for row in dlls:
        if not isinstance(row, dict):
            open_rows.append("malformed row")
            continue
        # An unknown winner (unreadable higher provider) is as unverified as a bad header.
        if not (row.get("effective") or row.get("winner") is None):
            continue
        status = row.get("status")
        not_plugin = status == "UNKNOWN" and (row.get("header") or {}).get("skse_exports_absent")
        if status not in SKSE_OK and not not_plugin:
            open_rows.append(f"{row.get('mod')}: {row.get('dll')} {status}")
    if open_rows:
        return _row("skse_dlls", crit, NOT_DONE, ev, "; ".join(open_rows[:5]) +
                    (f" (+{len(open_rows) - 5} more)" if len(open_rows) > 5 else ""))
    return _row("skse_dlls", crit, DONE, ev, f"{len(dlls)} DLL rows, every enabled one verified")


def _check_refcount(run: _Run):
    from modops_refcount import FAIL_THRESHOLD
    crit = f"placed references (spec_count) below {FAIL_THRESHOLD}, every active plugin counted"
    ev = "modops-refcount.json"
    data, bad = _fresh_read(run, "refcount", crit, ev, anchor="pipeline")
    if bad:
        return bad
    if data.get("error"):
        return _row("refcount", crit, NOT_DONE, ev, str(data["error"]))
    spec = data.get("spec_count")
    if not isinstance(spec, int) or isinstance(spec, bool):
        return _row("refcount", crit, MISSING, ev, "spec_count missing")
    uncounted = len(data.get("missing") or []) + len(data.get("unreadable") or [])
    if uncounted:
        return _row("refcount", crit, NOT_DONE, ev, f"{uncounted} active plugin(s) not counted")
    if spec >= FAIL_THRESHOLD or data.get("status") == "FAIL":
        return _row("refcount", crit, NOT_DONE, ev, f"spec_count {spec} >= {FAIL_THRESHOLD}")
    return _row("refcount", crit, DONE, ev, f"spec_count {spec} < {FAIL_THRESHOLD}")


def _check_masters(run: _Run):
    crit = "no plugin of the load order lost to a missing master"
    ev = "modops-masters.json"
    data, bad = _fresh_read(run, "masters", crit, ev, anchor="pipeline")
    if bad:
        return bad
    lost = data.get("missing_masters")
    if not isinstance(lost, list):
        return _row("masters", crit, MISSING, ev, "missing_masters missing")
    if lost:
        shown = "; ".join(f"{x.get('plugin')} needs {', '.join(x.get('missing') or [])}"
                          if isinstance(x, dict) else str(x) for x in lost[:5])
        return _row("masters", crit, NOT_DONE, ev, f"{len(lost)} plugin(s) inactive: {shown}")
    return _row("masters", crit, DONE, ev, "every listed plugin has its masters")


_CRITICAL_CHECKS = (_check_generators, _check_loot, _check_skse_dlls, _check_refcount,
                    _check_masters, _check_purple)


def critical_rows(ctx, *, go_started=None, pipeline_started=None):
    """F2: the critical rows alone, computed exactly as done_report computes them."""
    run = _Run(ctx, None, go_started, pipeline_started, True)
    return [check(run) for check in _CRITICAL_CHECKS]


def critical_open(report):
    """Critical rows of a done report that are not DONE; any one makes go exit != 0."""
    rows = report.get("rows") if isinstance(report, dict) else None
    return [r for r in rows or () if r.get("id") in CRITICAL_ROWS and r.get("status") != DONE]


def _check_english(run: _Run):
    crit = "English and Japanese final-winner scan 0, raw $ keys 0, translation files clean"
    data, bad = _fresh_read(run, "english_scan", crit, FINALSCAN)
    if bad:
        return bad
    if data.get("ok") is False and data.get("error"):
        return _row("english_scan", crit, NOT_DONE, FINALSCAN, "final scan failed: " + str(data.get("error")))
    counts = data.get("counts")
    if data.get("schema") != FINALSCAN_SCHEMA or not isinstance(counts, dict):
        return _row("english_scan", crit, MISSING, FINALSCAN, "schema or counts missing")
    needed = ("english_left", "japanese_left", "raw_keys", "translation_file_problems")
    absent = [k for k in needed if counts.get(k) is None]
    if absent or data.get("ok") is None:
        return _row("english_scan", crit, MISSING, FINALSCAN, "missing field " + ", ".join(absent or ["ok"]))
    shown = ", ".join(f"{k} {counts.get(k)}" for k in needed)
    if data.get("ok") is not True or any(counts.get(k) != 0 for k in needed):
        return _row("english_scan", crit, NOT_DONE, FINALSCAN, f"ok {data.get('ok')}, {shown}")
    if (counts.get("allowlist_problems") or 0) != 0:
        return _row("english_scan", crit, NOT_DONE, FINALSCAN,
                    f"allowlist_problems {counts.get('allowlist_problems')}")
    return _row("english_scan", crit, DONE, FINALSCAN, shown)


def _conflict_receipt(ctx):
    return Path(ctx.mo2) / "mods" / CONFLICT_PATCH_DIR / CONFLICT_RECEIPT


def _active_plugins(ctx):
    path = _profile(ctx) / "plugins.txt"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return None
    return {line.strip()[1:].strip().casefold() for line in lines if line.strip().startswith("*")}


def _conflict_binding(run: _Run, receipt):
    """A reason when the conflict receipt is not bound to this go, else ''. Every plugin the
    receipt lists must be active, this go's patch step must not have failed, and the fingerprint
    this go recorded must equal the receipt's."""
    plugins = [p for p in (receipt.get("plugins") or []) if isinstance(p, str)] if isinstance(receipt, dict) else []
    if plugins:
        active = _active_plugins(run.ctx)
        if active is None:
            return "plugins.txt unreadable: conflict patch activation unknown"
        off = [p for p in plugins if p.casefold() not in active]
        if off:
            return "conflict patch plugin(s) not active: " + ", ".join(off[:3])
    info = run.go_report.get("conflict_patch") if run.go_report else None
    if isinstance(info, dict):
        if info.get("status") not in ("CURRENT", "GENERATED", "EMPTY", "DISABLED"):
            return f"this go's conflict patch step {info.get('status')}"
        if info.get("fingerprint") != receipt.get("fingerprint"):
            return "receipt fingerprint differs from the one this go recorded"
    return ""


def _check_conflict(run: _Run):
    """The summary go stores in the conflict patch receipt (always current with the patch).

    modops-conflict-report.json is written by no go code at the base; the controller hook that
    writes it is optional. When present and not older than the receipt it must agree too."""
    ctx = run.ctx
    crit = "conflict-patch classification invariant (VMAD_FIX included)"
    ev = f"{CONFLICT_PATCH_DIR}/{CONFLICT_RECEIPT} summary; modops-conflict-report.json"
    receipt_path = _conflict_receipt(ctx)
    receipt = _read(receipt_path)
    if receipt is None:
        return _row("conflict_patch", crit, MISSING, ev, "conflict patch receipt missing")
    if isinstance(receipt, _Unreadable):
        return _row("conflict_patch", crit, NOT_DONE, ev, receipt.error)
    summary = receipt.get("summary") if isinstance(receipt, dict) else None
    if not isinstance(summary, dict) or "invariant_ok" not in summary:
        return _row("conflict_patch", crit, MISSING, ev, "receipt summary has no invariant_ok")
    errors = summary.get("errors")
    if (summary.get("invariant_ok") is not True or errors or
            summary.get("classes_sum") != summary.get("conflict_records")):
        return _row("conflict_patch", crit, NOT_DONE, ev,
                    f"invariant_ok {summary.get('invariant_ok')}, errors {len(errors or [])}, "
                    f"classes_sum {summary.get('classes_sum')} vs records {summary.get('conflict_records')}")
    bound = _conflict_binding(run, receipt)
    if bound:
        return _row("conflict_patch", crit, NOT_DONE, ev, bound)
    vmad_fix = summary.get("vmad_fix")
    if isinstance(vmad_fix, dict):
        if vmad_fix.get("invariant") is not True:
            return _row("conflict_patch", crit, NOT_DONE, ev,
                        f"VMAD_FIX invariant {vmad_fix.get('invariant')}, skipped {vmad_fix.get('skipped')}")
    report_path = _profile(ctx) / "modops-conflict-report.json"
    report = _read(report_path)
    if isinstance(report, _Unreadable):
        return _row("conflict_patch", crit, NOT_DONE, ev, report.error)
    if isinstance(report, dict) and (_mtime(report_path) or 0) >= (_mtime(receipt_path) or 0):
        totals = report.get("totals") or {}
        classification = report.get("classification") or {}
        vmad = totals.get("VMAD_FIX") or {}
        if not (totals.get("invariant") is True and classification.get("ok") is True
                and vmad.get("invariant") is True):
            return _row("conflict_patch", crit, NOT_DONE, ev,
                        f"report totals.invariant {totals.get('invariant')}, classification.ok "
                        f"{classification.get('ok')}, VMAD_FIX {vmad.get('invariant')}")
    if not isinstance(vmad_fix, dict) and not isinstance(report, dict):
        return _row("conflict_patch", crit, MISSING, ev,
                    "VMAD_FIX invariant not recorded (receipt summary predates it; regenerate the patch)")
    return _row("conflict_patch", crit, DONE, ev, "invariant holds")


def _check_bodyslide(run: _Run):
    ctx = run.ctx
    crit = "BodySlide CURRENT or GENERATED, and PGPatcher body_inputs equal the BodySlide fingerprints"
    ev = "modops-e5.json merge_status; PGPatcher Output/.modops-generate.json body_inputs"
    e5, bad = _fresh_read(run, "bodyslide", crit, "modops-e5.json", ev, anchor="pipeline")
    if bad:
        return bad
    receipt = _read(Path(ctx.mo2) / "mods" / PGPATCHER_RECEIPT)
    if receipt is None:
        return _row("bodyslide", crit, MISSING, ev, "PGPatcher receipt missing")
    if isinstance(receipt, _Unreadable) or not isinstance(receipt, dict):
        return _row("bodyslide", crit, NOT_DONE, ev, "unreadable PGPatcher receipt")
    merge = e5.get("merge_status")
    if merge not in BODY_STATUSES:
        return _row("bodyslide", crit, NOT_DONE, ev, f"BodySlide {merge}")
    now = _current_body_fingerprints(ctx)
    if now is None:
        return _row("bodyslide", crit, MISSING, ev, "current BodySlide fingerprints unavailable")
    have = receipt.get("body_inputs")
    if have is None:
        return _row("bodyslide", crit, MISSING, ev, "PGPatcher receipt has no body_inputs")
    if not have and not now:
        return _row("bodyslide", crit, NOT_DONE, ev, "body_inputs empty on both sides (nothing compared)")
    if have != now:
        return _row("bodyslide", crit, NOT_DONE, ev, "PGPatcher body_inputs differ from BodySlide fingerprints")
    return _row("bodyslide", crit, DONE, ev, f"BodySlide {merge}, body_inputs equal")


def _check_xpmsse(run: _Run):
    crit = "XPMSSE skeleton wins (E5)"
    ev = "modops-e5.json winners"
    e5, bad = _fresh_read(run, "xpmsse", crit, "modops-e5.json", ev, anchor="pipeline")
    if bad:
        return bad
    winners = e5.get("winners") or {}
    skeleton = winners.get("skeleton")
    if winners.get("status") is None or skeleton is None:
        return _row("xpmsse", crit, MISSING, ev, "winners missing")
    if winners.get("status") != "PASS" or not skeleton:
        return _row("xpmsse", crit, NOT_DONE, ev, f"winners {winners.get('status')}, skeleton rows {len(skeleton)}")
    return _row("xpmsse", crit, DONE, ev, "every skeleton winner is allowed")


def _check_mcm(run: _Run):
    crit = "MCM comparison equal (E6a)"
    ev = "modops-mcm-verify.json"
    data, bad = _fresh_read(run, "mcm", crit, ev, anchor="pipeline")
    if bad:
        return bad
    value = data.get("status")
    if value is None:
        return _row("mcm", crit, MISSING, ev, "no status field")
    return _row("mcm", crit, DONE if value == "PASS" else NOT_DONE, ev, str(value))


def _check_deleted_records(run: _Run):
    crit = "no winning deleted navmesh outside the official game plugins (F11)"
    ev = "modops-deleted-records.json"
    data, bad = _fresh_read(run, "deleted_records", crit, ev, anchor="pipeline")
    if bad:
        return bad
    status = data.get("status")
    if status is None:
        return _row("deleted_records", crit, MISSING, ev, "no status field")
    navmesh = data.get("navmesh") if isinstance(data.get("navmesh"), dict) else {}
    shown = (f"{status}: winning deleted navmeshes {len(navmesh.get('winning_deleted') or [])}, "
             f"official {len(navmesh.get('official_winning_deleted') or [])}, winning deleted references "
             f"{(data.get('udr') or {}).get('winning')} (report only)")
    return _row("deleted_records", crit, DONE if status in ("PASS", "WARN") else NOT_DONE, ev, shown)


def _check_cs(run: _Run):
    crit = "Community Shaders comparison equal (E6b, tune dry run)"
    ev = "modops_stability.tune(dry_run=True)"
    result = _cs_dry_run(run.ctx)
    if isinstance(result, str):
        return _row("cs", crit, NOT_DONE, ev, result)
    if not isinstance(result, dict) or not isinstance(result.get("changes"), list):
        return _row("cs", crit, MISSING, ev, "tune dry run returned no changes list")
    notes = [str(n) for n in (result.get("notes") or [])]
    absent = [n for n in notes if "SettingsUser.json not found" in n or "Upscaling settings missing" in n
              or "display refresh unknown" in n]
    if absent:
        return _row("cs", crit, NOT_DONE, ev, absent[0])
    cs_changes = [c for c in result["changes"]
                  if isinstance(c, dict) and str(c.get("file", "")).replace("\\", "/").endswith("SettingsUser.json")]
    if cs_changes:
        return _row("cs", crit, NOT_DONE, ev, f"{len(cs_changes)} Community Shaders setting(s) differ")
    return _row("cs", crit, DONE, ev, "SettingsUser.json equals the tuned values")


def _check_newgame(run: _Run):
    crit = "new game through Alternate Perspective, save, reload, co-save gates (E3)"
    ev = "modops-newgame-e3.json"
    data, bad = _fresh_read(run, "newgame_e3", crit, ev)
    if bad:
        return bad
    if data.get("status") != "PASS":
        return _row("newgame_e3", crit, NOT_DONE, ev, f"status {data.get('status')}")
    for key in ("cosave", "reload_cosave", "cosave_log"):
        block = data.get(key)
        if not isinstance(block, dict) or block.get("status") is None:
            return _row("newgame_e3", crit, MISSING, ev, f"{key} missing")
        if block.get("status") != "PASS":
            return _row("newgame_e3", crit, NOT_DONE, ev, f"{key} {block.get('status')}")
    return _row("newgame_e3", crit, DONE, ev, "PASS, co-save gates PASS")


def _check_second_go(run: _Run):
    crit = "an immediate second go rebuilds nothing (controller marker)"
    ev = SECOND_GO_MARKER
    data = _read(_profile(run.ctx) / SECOND_GO_MARKER)
    if data is None:
        return _row("second_go", crit, MISSING, ev, "controller marker not written")
    if isinstance(data, _Unreadable):
        return _row("second_go", crit, NOT_DONE, ev, data.error)
    if not isinstance(data, dict):
        return _row("second_go", crit, NOT_DONE, ev, "marker is not an object")
    stamp = _epoch(data.get("generated_at"))
    if stamp is None:
        return _row("second_go", crit, MISSING, ev, "generated_at missing")
    if run.started is not None and stamp < run.started - SLACK:
        return _row("second_go", crit, NOT_DONE, ev, f"{STALE}: marker predates this go")
    if not str(data.get("compared") or "").strip():
        return _row("second_go", crit, MISSING, ev, "compared (fastpath receipt hash) missing")
    rebuilt = data.get("rebuilt")
    if data.get("status") == "PASS" and rebuilt == []:
        return _row("second_go", crit, DONE, ev, "no rebuild")
    return _row("second_go", crit, NOT_DONE, ev, f"status {data.get('status')}, rebuilt {rebuilt}")


def _check_allowlists(run: _Run):
    crit = "every exception is in an allowlist file with a reason"
    files = list(ALLOWLIST_FILES) + [r for r in OPTIONAL_ALLOWLIST_FILES if (REPO_ROOT / r).is_file()]
    ev = ", ".join(files)
    bad, seen = [], 0
    for rel in files:
        data = _read(REPO_ROOT / rel)
        if data is None:
            return _row("allowlists", crit, MISSING, ev, f"{rel} missing")
        if isinstance(data, _Unreadable):
            return _row("allowlists", crit, NOT_DONE, ev, f"{rel}: {data.error}")
        lists = [v for v in (data.values() if isinstance(data, dict) else []) if isinstance(v, list)]
        for entries in lists:
            for entry in entries:
                seen += 1
                if not isinstance(entry, dict):
                    bad.append(f"{rel}: non-object entry (no reason)")
                elif not str(entry.get("reason") or "").strip():
                    bad.append(f"{rel}: {entry.get('mod') or entry.get('script') or entry.get('plugin') or '?'}")
    if bad:
        return _row("allowlists", crit, NOT_DONE, ev, "entries without reason: " + "; ".join(bad[:5]))
    return _row("allowlists", crit, DONE, ev, f"{seen} entries, all with a reason")


def _shown(ctx, go_report):
    """Report-only facts. Never a gate."""
    pagefile = go_report.get("pagefile") if isinstance(go_report, dict) else None
    if pagefile is None:
        verify = _read(_profile(ctx) / "modops-verify.json")
        pagefile = verify.get("pagefile") if isinstance(verify, dict) else None
    if pagefile is None:
        try:
            import modops
            pagefile = modops.pagefile_report()
        except Exception as exc:  # noqa: BLE001 - shown only
            pagefile = {"status": "UNVERIFIED", "reason": type(exc).__name__}
    tiers = (_catalogue(ctx).get("scale") or {}).get("tier_status")
    tier = tiers.get("1500") if isinstance(tiers, dict) else None
    tier_status = {"1500": tier if tier == "VERIFIED" else "UNVERIFIED", "gate": "REPORT_ONLY"}
    tools = go_report.get("tools") if isinstance(go_report, dict) else None
    return {"pagefile": pagefile, "tier_status": tier_status, "tool_decisions": tools or {}}


LABEL_ZH = {
    "verify": "LOD 後的驗證啟動通過", "lod": "LOD 為最新、指紋相符且 LOD 後檢查通過", "grass": "草地快取為最新",
    "loot": "LOOT 排序通過", "world": "世界檢查通過", "combat": "戰鬥檢查通過", "performance": "效能檢查通過",
    "visits": "白漫城與地城造訪無當機紀錄", "log_papyrus": "Papyrus 日誌閘門通過",
    "log_d3dx9_preload": "d3dx9_42 預載閘門通過", "log_community_shaders": "Community Shaders 日誌閘門通過",
    "log_skse_cosave": "SKSE 存檔附屬檔日誌閘門通過", "purple": "紫色貼圖閘門通過",
    "english_scan": "最終贏家英文掃描為零、原始 $ 鍵為零", "conflict_patch": "衝突補丁分類不變式成立",
    "bodyslide": "BodySlide 最新且 PGPatcher 輸入相符", "xpmsse": "XPMSSE 骨架勝出", "mcm": "MCM 比對相符",
    "cs": "Community Shaders 設定比對相符", "newgame_e3": "新遊戲、存檔、讀檔與附屬檔閘門通過",
    "second_go": "立即第二次 go 不重建任何項目", "freshness": "已知本次 go 的開始時間", "allowlists": "所有例外都在附理由的白名單中",
    "deleted_records": "非官方外掛沒有勝出的已刪除導航網格",
    "generators": "EasyNPC 未失敗且生成器輸出由其生成器勝出", "skse_dlls": "啟用的 SKSE DLL 皆符合 1.7.104",
    "refcount": "放置參照數低於 800000", "masters": "沒有外掛因缺少主檔而停用",
}
STATE_ZH = {DONE: "完成", NOT_DONE: "未完成", MISSING: "缺報告"}


def _summary_zh(rows, overall, shown):
    done = sum(1 for r in rows if r["status"] == DONE)
    lines = [f"Dragon Break 完成報告：{'全部完成' if overall == DONE else '尚未完成'}（{done}/{len(rows)} 項完成）"]
    for r in rows:
        reason = r["reason"]
        if reason.startswith(STALE):
            reason = "此次 go 之前的舊報告（" + reason + "）"
        lines.append(f"[{STATE_ZH[r['status']]}] {LABEL_ZH.get(r['id'], r['id'])}：{reason or '無'}")
        if r.get("warning"):
            lines.append("  警告（不阻擋）：" + str(r["warning"]))
    lines.append("關鍵項目（未完成時 go 在啟動遊戲前停止並以非零結束）：" + "、".join(
        LABEL_ZH[rid] for rid in CRITICAL_ROWS))
    pf = shown["pagefile"] or {}
    limit = pf.get("commit_limit_gb")
    lines.append("分頁檔（僅顯示，不修改）：" + str(pf.get("status"))
                 + (f"，提交上限 {limit} GB" if limit is not None else ""))
    lines.append("1500 規模狀態（僅顯示）：" + ("已驗證" if shown["tier_status"]["1500"] == "VERIFIED" else "未驗證"))
    if shown.get("tool_decisions"):
        lines.append("工具決策（僅顯示，CURRENT 為略過、RAN 為執行）：" + "、".join(
            f"{tool} {rows[-1]['decision']}（{rows[-1]['reason']}）" if rows[-1]["reason"] else f"{tool} {rows[-1]['decision']}"
            for tool, rows in shown["tool_decisions"].items() if rows))
    return "\n".join(lines) + "\n"


def _check_freshness(run: _Run):
    crit = "go start time known (freshness of per-run reports)"
    if run.started is None:
        return _row("freshness", crit, NOT_DONE, "ctx._go_started", "go start time unknown")
    return _row("freshness", crit, DONE, "ctx._go_started", "go start time known")


def done_report(ctx, go_report=None, *, go_started=None, pipeline_started=None, from_go=False,
                write=True) -> dict:
    """Build the done report for ctx.profile_dir. Writes modops-done.json unless write=False.

    go_report is the in-memory go report (ctx._go_report when None). go_started marks the start
    of this go (ctx._go_started when None); a per-run file older than it is NOT_DONE (STALE).
    pipeline_started is the start of the full go that sealed the fastpath receipt: files a fastpath
    go does not rewrite (loot, textures, e5, mcm) are checked against it. from_go=True (go callers)
    makes a missing go start a NOT_DONE row; the standalone CLI leaves freshness unchecked."""
    run = _Run(ctx, go_report if go_report is not None else getattr(ctx, "_go_report", None), go_started,
               pipeline_started, from_go)
    rows = [
        _check_verify(run),
        _check_lod(run),
        _check_grass(run),
        _check_loot(run),
        _check_generators(run),
        _check_skse_dlls(run),
        _check_refcount(run),
        _check_masters(run),
        _check_world_block(run, "world", "world PASS", None),
        _check_world_block(run, "combat", "combat PASS", "combat_qa"),
        _check_world_block(run, "performance", "performance PASS", "perf"),
        _check_visits(run),
        _check_log_gate(run, "log_papyrus", "Papyrus: PASS, unlisted stack dumps 0", "papyrus",
                        _papyrus_extra),
        _check_log_gate(run, "log_d3dx9_preload", "d3dx9_42 preload PASS (UNVERIFIED is NOT_DONE)",
                        "engine_fixes_preload"),
        _check_log_gate(run, "log_community_shaders", "CommunityShaders.log gate PASS (UNVERIFIED is NOT_DONE)",
                        "community_shaders"),
        _check_log_gate(run, "log_skse_cosave", "SKSE co-save log gate PASS", "skse_cosave"),
        _check_purple(run),
        _check_english(run),
        _check_conflict(run),
        _check_bodyslide(run),
        _check_xpmsse(run),
        _check_mcm(run),
        _check_deleted_records(run),
        _check_cs(run),
        _check_newgame(run),
        _check_second_go(run),
        _check_allowlists(run),
    ]
    if run.from_go:
        rows.append(_check_freshness(run))
    overall = DONE if all(r["status"] == DONE for r in rows) else NOT_DONE
    shown = _shown(ctx, run.go_report)
    report = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": overall,
        "rows": rows,
        "shown": shown,
        "summary_zh": _summary_zh(rows, overall, shown),
    }
    if write:
        from modops_shared import atomic_replace_bytes
        data = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        atomic_replace_bytes(_profile(ctx) / OUT_NAME, data, make_parents=True)
    return report
