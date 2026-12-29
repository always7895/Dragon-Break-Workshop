import json, os, re
from pathlib import Path
import modops_rules
from modops_shared import (
    REPO_ROOT, _E_OVKTA, _E_OVTA, active_plugins_list, ag, atomic_replace_bytes, cf_end, enabled_mods, ga, gaf, geq,
    gis, gmap, hash_cache, hash_file, hash_files_many, is_dict, is_link, is_num, isd, isf, jc, jn, load_consts, m2,
    mk, mp, nall, nany, ncf, nfm, ng, nis, nisf, nx, og, pf, push, read_json_or, relp, scan_tree, sha256_bytes,
    unlink_ok, vne,
)
from modops_vfs_engine import watched
load_consts(globals(), "fastpath_c")
# a change here makes the game QA due again, never an install step
def digest(path): return hash_file(path)
def _safe_file(path, dirs=None):
    if nisf(p := Path(path)) or p.is_symlink(): return False
    if dirs is None: return nany((is_link(q) for q in p.parents))
    for q in p.parents:
        if (ok := dirs.get(q)) is not None: return ok
        if is_link(q): return dirs.setdefault(q, False)
    for q in p.parents: dirs.setdefault(q, True)
    return True
def _watch_configs():
    base = REPO_ROOT / "config"
    return {f"watch/config/{relp(p, base)}": p for g in CONFIG_GLOBS for p in base.glob(g)}
def _diff_choices(was, now):
    return sorted(k for k, v in (now or {}).items() if None not in (v, og(was, k)) and v != was[k])
def install_digests(ctx):
    groups = {}
    for name, value in sorted((n, v) for n, v in modops_rules.inputs(ctx, "install").items() if nfm(LISTS, n)):
        push(groups, "install/" + "/".join(name.split("/")[:3]), [name, value])
    out = {**{k: modops_rules.digest(v) for k, v in groups.items()},
           "install/enabled mods": modops_rules.digest(enabled_mods(ctx.profile_dir)),
           "install/active plugins": modops_rules.digest(active_plugins_list(ctx.profile_dir))}
    if ga(ctx, "mo2") and isd(gdir := m2(ctx, 'mods/Grass Cache')):
        rec_p = gdir / ".modops-grass.json"
        gsub = nx((p for p in sorted(gdir.iterdir(), key=ag('name')) if isd(p) and ncf(p) == "grass"))
        if isf(rec_p) and gsub is not None:
            cgid_rows = []
            with os.scandir(gsub) as it:
                for e in it:
                    if e.is_file(follow_symlinks=False) and cf_end(e.name, ".cgid"):
                        st = e.stat(follow_symlinks=False)
                        cgid_rows.append('{}:{}:{}'.format(ncf(e), st.st_size, st.st_mtime_ns))
            if cgid_rows:
                cgid_rows.sort()
                out["install/grass cache"] = sha256_bytes((hash_file(rec_p) + "\n" + jn(cgid_rows)).encode())
        if "install/grass cache" not in out and (rows := sorted(
            '{}:{}:{}'.format(r, (st := e.stat(follow_symlinks=False)).st_size, st.st_mtime_ns)
            for r, e in scan_tree(gdir) if r.endswith(".cgid")
        )):
            out["install/grass cache"] = sha256_bytes(jn(rows).encode())
    return out
def manifest(ctx, entries):
    if (cp := (m2(ctx, 'modops/tool-inputs/stat-hashes.marshal')) if ga(ctx, "mo2") else None): hash_cache(cp)
    with modops_rules.shared_scan(ctx):
        metadata, files = watched(ctx, entries)
        files.update(_watch_configs())
        if (cat := ga(ctx, "catalogue")) and isf(cat): files["catalogue"] = Path(cat)
        safe_dirs = {}
        if nall((_safe_file(p, safe_dirs) for p in files.values())): raise OSError("watched file is missing or linked")
        items = [(n, p) for n, p in files.items() if nfm(LISTS, n)]
        read = dict(zip((n for n, _ in items), hash_files_many((p for _, p in items), fn=digest)))
        inst = install_digests(ctx)
    if cp and not gaf(ctx, "dry"): hash_cache(cp, save=True)
    return mk('metadata choices files qa',
        metadata, __import__("modops_audit").choices(ctx), {**{n: d for n, d in read.items() if nfm(QA_FILE, n)}, **inst},
        {n: d for n, d in read.items() if QA_FILE.fullmatch(n)},
    )
def _receipt(ctx): return pf(ctx, RECEIPT)
def proof(ctx):
    d = read_json_or(_receipt(ctx))
    return (d if is_dict(d) and geq(d, "schema", SCHEMA) and gis(d, "prelaunch_complete")
            and is_dict(m := d.get("manifest")) and m.get("files") else {})
def current(ctx, entries, *, requires_install):
    ctx._fastpath_install = ctx._fastpath_meta = None
    try:
        if not (before := proof(ctx).get("manifest")): return False
        if any(vne(now := manifest(ctx, entries), k, before.get(k)) for k in _QT1):
            return bool(print("[tool] fast path RAN (" + (modops_rules.changed(before["files"], now["files"]) or "selection or mod folders changed") + ")"))
        if new := _diff_choices(before.get("choices"), now.get("choices")):
            return bool(print("[tool] fast path RAN (changed: " + jc(new) + ")"))
        import modops_vfs_engine as _ov
        pending = _ov.pending
        why = ("install" if any(requires_install(ctx, e) for e in entries) else "overwrite" if pending(ctx, entries)
               else "tour repair" if isf(pf(ctx, "modops-tour.json")) and __import__("modops_tour").repairs_pending(ctx) else "")
        if not why: ctx._fastpath_install, ctx._fastpath_meta = now["files"], (now["metadata"], gmap(now, "choices"))
        return not why or bool(print(f"[tool] fast path RAN ({why} pending)"))
    except _E_OVKTA as exc:
        return bool(print('[tool] fast path RAN ({}: {})'.format(type(exc).__name__, exc)))
def untested(ctx, *, install_files=None):
    if ng(seal := proof(ctx), "tested"): return "no complete QA pass is on record for this install"
    root = REPO_ROOT
    man = seal["manifest"]
    try:
        was_qa = gmap(man, "qa")
        was_f = man["files"]
        def pref(d, p): return {n: v for n, v in d.items() if n.startswith(p)}
        now_qa = {n: digest(root / n.replace("qa_coc/", "tools/qa_coc/", 1)) for n in was_qa}
        now_w = {n: digest(p) for n, p in _watch_configs().items()}
        now_i = pref(install_files, "install/") if is_dict(install_files) else install_digests(ctx)
        if why := (modops_rules.changed(was_qa, now_qa)
                   or modops_rules.changed(pref(was_f, "watch/config/"), now_w)
                   or modops_rules.changed(pref(was_f, "install/"), now_i)):
            return why
        cm = ga(ctx, "_fastpath_meta") if is_dict(install_files) else None
        if bad := _diff_choices(man.get("choices"), cm[1] if cm else __import__("modops_audit").choices(ctx)):
            return "choices changed: " + jc(bad)
        was_m = gmap(man, "metadata")
        md = mp(ctx)
        now_m = cm[0] if cm else mk('members game_runtime profile grass_cache',
            sorted(ncf(p) for p in md.iterdir() if isd(p)) if isd(md) else [], str(Path(ctx.game, "SkyrimSE.exe")) if ga(ctx, "game") else "",
            str(ctx.profile_dir), __import__("modops_done")._grass_cache_status(ctx),
        )
        return ("metadata changed: " + jc(b)) if (b := [k for k in now_m if k in was_m and vne(was_m, k, now_m[k])]) else ""
    except _E_OVTA as exc: return "install unreadable: " + type(exc).__name__
def stored_pipeline_started(ctx):
    val = proof(ctx).get("pipeline_started")
    return float(val) if is_num(val) and nis(val, bool) else None
def seal(ctx, entries, *, tested=False, pipeline_started=None):
    st = pipeline_started if pipeline_started is not None else stored_pipeline_started(ctx)
    data = {"schema": SCHEMA, "prelaunch_complete": True, "tested": tested, "manifest": manifest(ctx, entries),
            **({} if st is None else {"pipeline_started": float(st)})}
    atomic_replace_bytes(_receipt(ctx), json.dumps(data, separators=_QT100, sort_keys=True).encode(), suffix=".new")
    return _receipt(ctx)
def final_blockers(ctx, done):
    from modops_done import CRITICAL_ROWS
    if not (rows := {r.get("id"): r.get("status") for r in (done.get("rows") if is_dict(done) else None) or ()}): return ["done report missing"]
    st = og(read_json_or(pf(ctx, DELETED_RECORDS_REPORT)), "status")
    return (['row {} {}'.format(n, rows[n]) for n in (*CRITICAL_ROWS, *OFFLINE_ROWS) if rows.get(n, "DONE") != "DONE"]
            + ["row lod missing"] * ("lod" not in rows)
            + [f"{DELETED_RECORDS_REPORT} {st or 'missing'}"] * (st not in _QT0))
def final_seal(ctx, entries, outcome, done, **kwargs):
    if why := final_blockers(ctx, done):
        unlink_ok(_receipt(ctx))
        return print("[fastpath] no seal: " + "; ".join(why))
    return seal(ctx, entries, tested=(outcome == 0 and geq(ga(ctx, "_go_report") or {}, "result", "VERIFY_PASS") and geq(done, "status", "DONE")), **kwargs)
