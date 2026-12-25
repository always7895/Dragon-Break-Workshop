"""The seal of the last complete go: what its offline steps read, and whether the game QA passed on that install."""
import json, re
from pathlib import Path
import modops_rules
from modops_shared import atomic_replace_bytes, enabled_mods, hash_file, read_json_or
from modops_vfs_engine import watched
SCHEMA, RECEIPT, DELETED_RECORDS_REPORT = "modops.go-fastpath.v4", "modops-go-fastpath.json", "modops-deleted-records.json"
CONFIG_GLOBS = ("tools/*.json", "settings-surface/*.json")
# a change here makes the game QA due again, never an install step
QA_FILE = re.compile(r"tools/modops_(worldqa\w*|combat_qa|uiqa|actions_extra|visits|vision|newgame|refocus|ime|saverefs|loggates)\.py|qa_coc/.*|config/(uiqa-prompts|log-gate-allowlists)\.json")
LISTS = re.compile(r"~?profile/(modlist|plugins|loadorder|lockedorder|archives|modops-[^/]*)\.txt")  # our reports are no input, and MO2 rewrites its lists unchanged: their meaning counts, not their bytes
OFFLINE_ROWS = ("lod", "grass", "conflict_patch", "second_go")
def digest(path): return hash_file(path)
def _safe_file(path):
    p = Path(path)
    return p.is_file() and not p.is_symlink() and not any(q.is_symlink() or getattr(q, "is_junction", lambda: False)() for q in p.parents)
def install_digests(ctx):
    """Digest of every winning file, root file and profile list per folder, so a mismatch can name the place."""
    groups = {}
    for name, value in sorted((n, v) for n, v in modops_rules.inputs(ctx, "install").items() if not LISTS.fullmatch(n)): groups.setdefault("install/" + "/".join(name.split("/")[:3]), []).append([name, value])
    return {**{k: modops_rules.digest(v) for k, v in groups.items()}, "install/enabled mods": modops_rules.digest(enabled_mods(ctx.profile_dir))}
def manifest(ctx, entries):
    with modops_rules.shared_scan(ctx):
        metadata, files = watched(ctx, entries)
        base = Path(__file__).resolve().parents[1] / "config"
        files.update({f"watch/config/{p.relative_to(base).as_posix()}": p for g in CONFIG_GLOBS for p in base.glob(g)})
        if (catalogue := getattr(ctx, "catalogue", None)) and Path(catalogue).is_file(): files["catalogue"] = Path(catalogue)
        if not all(map(_safe_file, files.values())): raise OSError("watched file is missing or linked")
        read = {name: digest(p) for name, p in files.items() if not LISTS.fullmatch(name)}
        inst = install_digests(ctx)
    return {"metadata": metadata, "choices": __import__("modops_audit").choices(ctx), "files": {**{n: d for n, d in read.items() if not QA_FILE.fullmatch(n)}, **inst}, "qa": {n: d for n, d in read.items() if QA_FILE.fullmatch(n)}}
def _receipt(ctx): return Path(ctx.profile_dir) / RECEIPT
def proof(ctx): return d if isinstance(d := read_json_or(_receipt(ctx)), dict) and d.get("schema") == SCHEMA and d.get("prelaunch_complete") is True and isinstance(m := d.get("manifest"), dict) and m.get("files") else {}
def current(ctx, entries, *, requires_install):
    """True when no input of any offline step changed since the seal."""
    ctx._fastpath_install = None
    try:
        if not (before := proof(ctx).get("manifest")): return False
        if any((now := manifest(ctx, entries))[k] != before.get(k) for k in ("files", "metadata")):
            print("[tool] fast path RAN (" + (modops_rules.changed(before["files"], now["files"]) or "selection or mod folders changed") + ")")
            return False
        if new := sorted(k for k, v in now.get("choices", {}).items() if None not in (v, was := (before.get("choices") or {}).get(k)) and v != was): return bool(print("[tool] fast path RAN (changed: " + ", ".join(new) + ")"))
        from modops_overwrite import pending
        why = ("install" if any(requires_install(ctx, e) for e in entries) else "overwrite" if pending(ctx, entries)
               else "tour repair" if (Path(ctx.profile_dir) / "modops-tour.json").is_file() and __import__("modops_tour").repairs_pending(ctx) else "")
        if not why: ctx._fastpath_install = now["files"]
        return not why or bool(print(f"[tool] fast path RAN ({why} pending)"))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(f"[tool] fast path RAN ({type(exc).__name__}: {exc})")
        return False
def untested(ctx, *, install_files=None):
    """"" when the last complete QA passed on exactly this install with this QA code, else what differs."""
    if not (seal := proof(ctx)).get("tested"): return "no complete QA pass is on record for this install"
    root = Path(__file__).resolve().parents[1]
    try:
        now = {n: digest(root / n.replace("qa_coc/", "tools/qa_coc/", 1)) for n in seal["manifest"].get("qa") or {}}
        was = {n: d for n, d in seal["manifest"]["files"].items() if n.startswith("install/")}
        now_inst = {n: d for n, d in install_files.items() if n.startswith("install/")} if isinstance(install_files, dict) else install_digests(ctx)
        return modops_rules.changed(seal["manifest"].get("qa") or {}, now) or modops_rules.changed(was, now_inst)
    except (OSError, ValueError, TypeError, AttributeError) as exc: return "install unreadable: " + type(exc).__name__
def stored_pipeline_started(ctx):
    value = proof(ctx).get("pipeline_started")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
def seal(ctx, entries, *, tested=False, pipeline_started=None):
    started = pipeline_started if pipeline_started is not None else stored_pipeline_started(ctx)
    data = {"schema": SCHEMA, "prelaunch_complete": True, "tested": tested, "manifest": manifest(ctx, entries), **({} if started is None else {"pipeline_started": float(started)})}
    atomic_replace_bytes(_receipt(ctx), json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8"), suffix=".new")
    return _receipt(ctx)
def final_blockers(ctx, done):
    """Why the offline steps must run again. A failed game QA is no reason: its next try needs only the game."""
    from modops_done import CRITICAL_ROWS
    rows = {r.get("id"): r.get("status") for r in (done.get("rows") if isinstance(done, dict) else None) or ()}
    if not rows: return ["done report missing"]
    status = (read_json_or(Path(ctx.profile_dir) / DELETED_RECORDS_REPORT) or {}).get("status")
    return [f"row {n} {rows[n]}" for n in (*CRITICAL_ROWS, *OFFLINE_ROWS) if rows.get(n, "DONE") != "DONE"] + ["row lod missing"] * ("lod" not in rows) + [f"{DELETED_RECORDS_REPORT} {status or 'missing'}"] * (status not in ("PASS", "WARN"))
def final_seal(ctx, entries, outcome, done, **kwargs):
    if why := final_blockers(ctx, done):
        _receipt(ctx).unlink(missing_ok=True)
        return print("[fastpath] no seal: " + "; ".join(why))
    tested = outcome == 0 and (getattr(ctx, "_go_report", None) or {}).get("result") == "VERIFY_PASS" and done.get("status") == "DONE"
    return seal(ctx, entries, tested=tested, **kwargs)
