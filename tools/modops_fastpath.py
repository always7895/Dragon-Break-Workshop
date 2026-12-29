import modops_rules
from modops_shared import use_shared
use_shared(globals(), 'fastpath_c')
from modops_vfs_engine import watched
from modops_win32 import mft_change_time_ns
from modops_rules import changed as _rul_changed
_FP_SKIP_RUNTIME = ("modops-repair-ledger.json", "modops-deferred-vision.jsonl")
# a change here makes the game QA due again, never an install step
def digest(path): return hash_file(path)
def _watch_configs():
    base = REPO_ROOT / "config"
    return {f"watch/config/{relp(p, base)}": p for g in CONFIG_GLOBS for p in base.glob(g)}
def _diff_choices(was, now):
    return sorted(k for k, v in (now or {}).items() if None not in (v, og(was, k)) and v != was[k])
def install_digests(ctx):
    groups = {}
    for name, value in sorted((n, v) for n, v in modops_rules.inputs(ctx, "install").items()
                              if nfm(LISTS, n) and new(n, _FP_SKIP_RUNTIME)):
        push(groups, "install/" + "/".join(sp_s(name)[:3]), [name, value])
    out = {**{k: modops_rules.digest(v) for k, v in groups.items()},
           "install/enabled mods": modops_rules.digest(enabled_mods(ctx.profile_dir)),
           "install/active plugins": modops_rules.digest(active_plugins_list(ctx.profile_dir))}
    if ga(ctx, "mo2") and ((gdir := m2(ctx, 'mods/Grass Cache')).is_symlink() or isd(gdir)):
        ban(gdir.is_symlink(), f"linked grass cache: {gdir}", OSError)
        ban((rec_p := gdir / ".modops-grass.json").is_symlink(), f"linked grass receipt: {rec_p}", OSError)
        if (gsub := nx((p for p in sk(gdir.iterdir(),
                ag('name')) if ncf(p) == "grass" and (p.is_symlink() or isd(p))))) is not None: ban(gsub.is_symlink(), f"linked grass dir: {gsub}",
                OSError)
        def _cg(rel, e):
            return '{}:{}:{}:{}:{}{}'.format(rel, (st := stat_ns(e)).st_size, st.st_mtime_ns, st.st_ino, (chg := mft_change_time_ns(e.path) or 0),
                ":" + hash_file(e.path) if modops_rules._racily_clean(st.st_mtime_ns, st.st_ino, chg) else "")
        if isf(rec_p) and gsub is not None:
            cgid_rows = []
            with os.scandir(gsub) as it:
                for e in it:
                    ban(e.is_symlink(), f"linked grass file: {e.path}", OSError)
                    if isf_ns(e) and cf_end(e.name, ".cgid"): cgid_rows.append(_cg(ncf(e), e))
            if cgid_rows:
                cgid_rows.sort()
                out["install/grass cache"] = sha256_bytes(enc_u(hash_file(rec_p) + "\n" + jn(cgid_rows)))
        if "install/grass cache" not in out and (rows := sorted(_cg(r, e) for r, e in scan_tree(gdir) if r.endswith(".cgid"))):
            out["install/grass cache"] = sha256_bytes(enc_u(jn(rows)))
    return out
def manifest(ctx, entries):
    if (cp := (m2(ctx, 'modops/tool-inputs/stat-hashes.marshal')) if ga(ctx, "mo2") else None): hash_cache(cp)
    with modops_rules.shared_scan(ctx):
        metadata, files = watched(ctx, entries)
        files.update(_watch_configs())
        if (cat := ga(ctx, "catalogue")) and isf(cat): files["catalogue"] = Path(cat)
        ban(any(nisf(q := Path(p)) or q.is_symlink() or any(map(is_link, q.parents)) for p in files.values()),
            'watched file is missing or linked', OSError)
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
    return (d if is_dict((d := read_json_or(_receipt(ctx)))) and geq(d, "schema", SCHEMA) and gis(d, "prelaunch_complete")
            and is_dict(m := d.get("manifest")) and m.get("files") else {})
def current(ctx, entries, *, requires_install):
    ctx._fastpath_install = ctx._fastpath_meta = None
    try:
        if not (before := proof(ctx).get("manifest")): return False
        if any(vne(now := manifest(ctx, entries), k, before.get(k)) for k in _QT1):
            return bool(print("[tool] fast path RAN (" + (_rul_changed(before["files"], now["files"]) or "selection or mod folders changed") + ")"))
        if new := _diff_choices(before.get("choices"), now.get("choices")):
            return bool(print("[tool] fast path RAN (changed: " + jc(new) + ")"))
        import modops_vfs_engine as _ov
        if (not (why := ('install' if any((requires_install(ctx, e) for e in entries)) else 'overwrite' if _ov.pending(ctx,
                entries) else 'tour repair' if isf(pf(ctx, 'modops-tour.json')) and __import__('modops_tour').repairs_pending(ctx) else ''))):
            ctx._fastpath_install, ctx._fastpath_meta = now["files"], (now["metadata"], gmap(now, "choices"))
        return not why or bool(pfm('[tool] fast path RAN ({} pending)', why))
    except _E_OVKTA as exc:
        return bool(pfm('[tool] fast path RAN ({}: {})', ename(exc), exc))
def untested(ctx, *, install_files=None):
    if ng(seal := proof(ctx), "tested"): return "no complete QA pass is on record for this install"
    root = REPO_ROOT
    man = seal["manifest"]
    try:
        was_qa = gmap(man, "qa")
        was_f = man["files"]
        def pref(d, p): return {n: v for n, v in d.items() if n.startswith(p)}
        if why := (_rul_changed(was_qa, {n: digest(root / n.replace("qa_coc/", "tools/qa_coc/", 1)) for n in was_qa})
                   or _rul_changed(pref(was_f, "watch/config/"), {n: digest(p) for n, p in _watch_configs().items()})
                   or _rul_changed(pref(was_f, "install/"), pref(install_files, "install/") if is_dict(install_files) else install_digests(ctx))):
            return why
        if bad := _diff_choices(man.get("choices"), cm[1] if (cm := ga(ctx,
                "_fastpath_meta") if is_dict(install_files) else None) else __import__("modops_audit").choices(ctx)):
            return "choices changed: " + jc(bad)
        was_m = gmap(man, "metadata")
        md = mp(ctx)
        now_m = cm[0] if cm else mk('members game_runtime profile grass_cache',
            sorted(ncf(p) for p in md.iterdir() if isd(p)) if isd(md) else [], str(gm(ctx, "SkyrimSE.exe")) if ga(ctx, "game") else "",
            str(ctx.profile_dir), __import__("modops_done")._grass_cache_status(ctx),
        )
        return ("metadata changed: " + jc(b)) if (b := [k for k in now_m if k in was_m and vne(was_m, k, now_m[k])]) else ""
    except _E_OVTA as exc: return "install unreadable: " + ename(exc)
def stored_pipeline_started(ctx):
    return float(val) if is_num((val := proof(ctx).get("pipeline_started"))) and nis(val, bool) else None
def seal(ctx, entries, *, tested=False, pipeline_started=None):
    st = (nn(pipeline_started, stored_pipeline_started(ctx)))
    atomic_replace_bytes(_receipt(ctx), enc_u(json.dumps({"schema": SCHEMA, "prelaunch_complete": True, "tested": tested,
        "manifest": manifest(ctx, entries), **({} if st is None else {"pipeline_started": float(st)})}, separators=_QT100, sort_keys=True)), suffix=".new")
    return _receipt(ctx)
def final_blockers(ctx, done):
    from modops_done import CRITICAL_ROWS
    if not (rows := {r.get("id"): r.get("status") for r in (og(done, "rows")) or ()}): return ["done report missing"]
    return (['row {} {}'.format(n, rows[n]) for n in (*CRITICAL_ROWS, *OFFLINE_ROWS) if rows.get(n, "DONE") != "DONE"]
            + ["row lod missing"] * ("lod" not in rows)
            + [f"{DELETED_RECORDS_REPORT} {(st := og(read_json_or(pf(ctx, DELETED_RECORDS_REPORT)), "status")) or 'missing'}"] * (st not in _QT0))
def final_seal(ctx, entries, outcome, done, **kwargs):
    if why := final_blockers(ctx, done):
        unlink_ok(_receipt(ctx))
        return print("[fastpath] no seal: " + "; ".join(why))
    return seal(ctx, entries, tested=(outcome == 0 and geq(ga(ctx, "_go_report") or {}, "result", "VERIFY_PASS") and geq(done, "status", "DONE")), **kwargs)
