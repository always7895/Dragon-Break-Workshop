import json, os, re
from pathlib import Path
import modops_rules
from modops_shared import (
    active_plugins_list, atomic_replace_bytes, enabled_mods, ga, gmap, hash_cache, hash_file, hash_files_many, is_dict, is_link,
    read_json_or, scan_tree, sha256_bytes, unlink_ok,
)
from modops_vfs_engine import watched
from modops_shared import load_consts
load_consts(globals(), "fastpath_c")
# a change here makes the game QA due again, never an install step
def digest(path): return hash_file(path)
def _safe_file(path, dirs=None):
    if not (p := Path(path)).is_file() or p.is_symlink(): return False
    if dirs is None: return not any(is_link(q) for q in p.parents)
    for q in p.parents:
        if (ok := dirs.get(q)) is not None: return ok
        if is_link(q): return dirs.setdefault(q, False)
    for q in p.parents: dirs.setdefault(q, True)
    return True
def _watch_configs():
    base = Path(__file__).resolve().parents[1] / "config"
    return {f"watch/config/{p.relative_to(base).as_posix()}": p for g in CONFIG_GLOBS for p in base.glob(g)}
def _diff_choices(was, now):
    return sorted(k for k, v in (now or {}).items() if None not in (v, (was or {}).get(k)) and v != was[k])
def install_digests(ctx):
    groups = {}
    for name, value in sorted((n, v) for n, v in modops_rules.inputs(ctx, "install").items() if not LISTS.fullmatch(n)):
        groups.setdefault("install/" + "/".join(name.split("/")[:3]), []).append([name, value])
    out = {**{k: modops_rules.digest(v) for k, v in groups.items()},
           "install/enabled mods": modops_rules.digest(enabled_mods(ctx.profile_dir)),
           "install/active plugins": modops_rules.digest(active_plugins_list(ctx.profile_dir))}
    if ga(ctx, "mo2") and (gdir := Path(ctx.mo2) / "mods" / "Grass Cache").is_dir():
        rec_p = gdir / ".modops-grass.json"
        gsub = next((p for p in sorted(gdir.iterdir(), key=lambda x: x.name) if p.is_dir() and p.name.casefold() == "grass"), None)
        if rec_p.is_file() and gsub is not None:
            cgid_rows = []
            with os.scandir(gsub) as it:
                for e in it:
                    if e.is_file(follow_symlinks=False) and e.name.casefold().endswith(".cgid"):
                        st = e.stat(follow_symlinks=False)
                        cgid_rows.append(f"{e.name.casefold()}:{st.st_size}:{st.st_mtime_ns}")
            if cgid_rows:
                cgid_rows.sort()
                out["install/grass cache"] = sha256_bytes((hash_file(rec_p) + "\n" + "\n".join(cgid_rows)).encode())
        if "install/grass cache" not in out and (rows := sorted(
            f"{r}:{(st := e.stat(follow_symlinks=False)).st_size}:{st.st_mtime_ns}"
            for r, e in scan_tree(gdir) if r.endswith(".cgid")
        )):
            out["install/grass cache"] = sha256_bytes("\n".join(rows).encode())
    return out
def manifest(ctx, entries):
    cp = (Path(ctx.mo2) / "modops" / "tool-inputs" / "stat-hashes.marshal") if ga(ctx, "mo2") else None
    if cp: hash_cache(cp)
    with modops_rules.shared_scan(ctx):
        metadata, files = watched(ctx, entries)
        files.update(_watch_configs())
        if (cat := ga(ctx, "catalogue")) and Path(cat).is_file(): files["catalogue"] = Path(cat)
        safe_dirs = {}
        if not all(_safe_file(p, safe_dirs) for p in files.values()): raise OSError("watched file is missing or linked")
        items = [(n, p) for n, p in files.items() if not LISTS.fullmatch(n)]
        read = dict(zip((n for n, _ in items), hash_files_many((p for _, p in items), fn=digest)))
        inst = install_digests(ctx)
    if cp and not getattr(ctx, "dry", False): hash_cache(cp, save=True)
    return {"metadata": metadata, "choices": __import__("modops_audit").choices(ctx),
            "files": {**{n: d for n, d in read.items() if not QA_FILE.fullmatch(n)}, **inst},
            "qa": {n: d for n, d in read.items() if QA_FILE.fullmatch(n)}}
def _receipt(ctx): return Path(ctx.profile_dir) / RECEIPT
def proof(ctx):
    d = read_json_or(_receipt(ctx))
    return (d if is_dict(d) and d.get("schema") == SCHEMA and d.get("prelaunch_complete") is True
            and is_dict(m := d.get("manifest")) and m.get("files") else {})
def current(ctx, entries, *, requires_install):
    ctx._fastpath_install = ctx._fastpath_meta = None
    try:
        if not (before := proof(ctx).get("manifest")): return False
        if any((now := manifest(ctx, entries))[k] != before.get(k) for k in _QT1):
            return bool(print("[tool] fast path RAN (" + (modops_rules.changed(before["files"], now["files"]) or "selection or mod folders changed") + ")"))
        if new := _diff_choices(before.get("choices"), now.get("choices")):
            return bool(print("[tool] fast path RAN (changed: " + ", ".join(new) + ")"))
        from modops_overwrite import pending
        why = ("install" if any(requires_install(ctx, e) for e in entries) else "overwrite" if pending(ctx, entries)
               else "tour repair" if (Path(ctx.profile_dir) / "modops-tour.json").is_file() and __import__("modops_tour").repairs_pending(ctx) else "")
        if not why: ctx._fastpath_install, ctx._fastpath_meta = now["files"], (now["metadata"], gmap(now, "choices"))
        return not why or bool(print(f"[tool] fast path RAN ({why} pending)"))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return bool(print(f"[tool] fast path RAN ({type(exc).__name__}: {exc})"))
def untested(ctx, *, install_files=None):
    if not (seal := proof(ctx)).get("tested"): return "no complete QA pass is on record for this install"
    root = Path(__file__).resolve().parents[1]
    man = seal["manifest"]
    try:
        was_qa, was_f = gmap(man, "qa"), man["files"]
        pref = lambda d, p: {n: v for n, v in d.items() if n.startswith(p)}
        now_qa = {n: digest(root / n.replace("qa_coc/", "tools/qa_coc/", 1)) for n in was_qa}
        now_w = {n: digest(p) for n, p in _watch_configs().items()}
        now_i = pref(install_files, "install/") if is_dict(install_files) else install_digests(ctx)
        if why := (modops_rules.changed(was_qa, now_qa)
                   or modops_rules.changed(pref(was_f, "watch/config/"), now_w)
                   or modops_rules.changed(pref(was_f, "install/"), now_i)):
            return why
        cm = ga(ctx, "_fastpath_meta") if is_dict(install_files) else None
        if bad := _diff_choices(man.get("choices"), cm[1] if cm else __import__("modops_audit").choices(ctx)):
            return "choices changed: " + ", ".join(bad)
        was_m, md = gmap(man, "metadata"), Path(ctx.mo2) / "mods"
        now_m = cm[0] if cm else {
            "members": sorted(p.name.casefold() for p in md.iterdir() if p.is_dir()) if md.is_dir() else [],
            "game_runtime": str(Path(ctx.game) / "SkyrimSE.exe") if ga(ctx, "game") else "",
            "profile": str(ctx.profile_dir), "grass_cache": __import__("modops_done")._grass_cache_status(ctx),
        }
        return ("metadata changed: " + ", ".join(b)) if (b := [k for k in now_m if k in was_m and was_m[k] != now_m[k]]) else ""
    except (OSError, ValueError, TypeError, AttributeError) as exc: return "install unreadable: " + type(exc).__name__
def stored_pipeline_started(ctx):
    val = proof(ctx).get("pipeline_started")
    return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None
def seal(ctx, entries, *, tested=False, pipeline_started=None):
    st = pipeline_started if pipeline_started is not None else stored_pipeline_started(ctx)
    data = {"schema": SCHEMA, "prelaunch_complete": True, "tested": tested, "manifest": manifest(ctx, entries),
            **({} if st is None else {"pipeline_started": float(st)})}
    atomic_replace_bytes(_receipt(ctx), json.dumps(data, separators=_QT100, sort_keys=True).encode(), suffix=".new")
    return _receipt(ctx)
def final_blockers(ctx, done):
    from modops_done import CRITICAL_ROWS
    rows = {r.get("id"): r.get("status") for r in (done.get("rows") if is_dict(done) else None) or ()}
    if not rows: return ["done report missing"]
    st = (read_json_or(Path(ctx.profile_dir) / DELETED_RECORDS_REPORT) or {}).get("status")
    return ([f"row {n} {rows[n]}" for n in (*CRITICAL_ROWS, *OFFLINE_ROWS) if rows.get(n, "DONE") != "DONE"]
            + ["row lod missing"] * ("lod" not in rows)
            + [f"{DELETED_RECORDS_REPORT} {st or 'missing'}"] * (st not in _QT0))
def final_seal(ctx, entries, outcome, done, **kwargs):
    if why := final_blockers(ctx, done):
        unlink_ok(_receipt(ctx))
        return print("[fastpath] no seal: " + "; ".join(why))
    tested = outcome == 0 and (ga(ctx, "_go_report") or {}).get("result") == "VERIFY_PASS" and done.get("status") == "DONE"
    return seal(ctx, entries, tested=tested, **kwargs)
