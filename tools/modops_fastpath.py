import modops_rules
from modops_shared import use_shared
use_shared(globals(), 'fastpath_c')
from modops_vfs_engine import watched
from modops_win32 import mft_change_time_ns
from modops_rules import changed as _rul_changed
_FP_SKIP_RUNTIME = _QT5206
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
        push(groups, "install/" + _X932(sp_s(name)[:3]), [name, value])
    out = {**{k: modops_rules.digest(v) for k, v in groups.items()},
           "install/enabled mods": modops_rules.digest(enabled_mods(ctx.profile_dir)),
           "install/active plugins": modops_rules.digest(active_plugins_list(ctx.profile_dir))}
    if _X134(ctx) and ((gdir := _X2064(ctx)).is_symlink() or isd(gdir)):
        ban(gdir.is_symlink(), f"linked grass cache: {gdir}", OSError)
        ban((rec_p := gdir / ".modops-grass.json").is_symlink(), f"linked grass receipt: {rec_p}", OSError)
        if (gsub := nx((p for p in sk(gdir.iterdir(),
                _X1180()) if _X2066(p) and (p.is_symlink() or isd(p))))) is not None: ban(gsub.is_symlink(), f"linked grass dir: {gsub}",
                OSError)
        def _cg(rel, e):
            return '{}:{}:{}:{}:{}{}'.format(rel, (st := stat_ns(e)).st_size, st.st_mtime_ns, st.st_ino, (chg := mft_change_time_ns(e.path) or 0),
                ":" + hash_file(e.path) if st.st_size <= 4096 or modops_rules._racily_clean(st.st_mtime_ns, st.st_ino, chg) else "")
        if isf(rec_p) and gsub is not None:
            cgid_rows = []
            with _X1105(gsub) as it:
                for e in it:
                    ban(e.is_symlink(), f"linked grass file: {e.path}", OSError)
                    if isf_ns(e) and _X2067(e.name): cgid_rows.append(_cg(ncf(e), e))
            if cgid_rows:
                cgid_rows.sort()
                out["install/grass cache"] = _X2068('{}\n{}'.format(hash_file(rec_p), jn(cgid_rows)))
        if "install/grass cache" not in out and (rows := sorted(_cg(r, e) for r, e in scan_tree(gdir) if _X2069(r))):
            out["install/grass cache"] = _X4163(rows)
    return out
def manifest(ctx, entries):
    if (cp := (_X1889(ctx)) if _X134(ctx) else None): hash_cache(cp)
    with modops_rules.shared_scan(ctx):
        metadata, files = watched(ctx, entries)
        files.update(_watch_configs())
        if (cat := _X9(ctx)) and isf(cat): files["catalogue"] = Path(cat)
        _X2070(any(nisf(q := Path(p)) or q.is_symlink() or any(map(is_link, q.parents)) for p in files.values()), OSError)
        items = [(n, p) for n, p in files.items() if nfm(LISTS, n)]
        read = dict(zip((n for n, _ in items), hash_files_many((p for _, p in items), fn=digest)))
        inst = install_digests(ctx)
    if cp and _X358(ctx): _X1890(cp)
    return mk('metadata choices files qa',
        metadata, _X1857().choices(ctx), {**{n: d for n, d in read.items() if nfm(QA_FILE, n)}, **inst},
        {n: d for n, d in read.items() if QA_FILE.fullmatch(n)},
    )
def _receipt(ctx): return pf(ctx, RECEIPT)
def proof(ctx):
    return (d if is_dict((d := read_json_or(_receipt(ctx)))) and _X21(d, SCHEMA) and _X2072(d)
            and is_dict(m := _X2073(d)) and _X586(m) else {})
def current(ctx, entries, *, requires_install):
    ctx._fastpath_install = ctx._fastpath_meta = None
    try:
        if not (before := _X2073(proof(ctx))): return False
        if any(vne(now := manifest(ctx, entries), k, before.get(k)) for k in _QT1):
            return bool(pfm('[tool] fast path RAN ({})', _rul_changed(before["files"], now["files"]) or "selection or mod folders changed"))
        if new := _diff_choices(_X2074(before), _X2074(now)):
            return bool(pfm('[tool] fast path RAN (changed: {})', jc(new)))
        import modops_vfs_engine as _ov
        if (not (why := ('install' if any((requires_install(ctx, e) for e in entries)) else 'overwrite' if _ov.pending(ctx,
                entries) else 'tour repair' if _X4164(ctx) and _X2062().repairs_pending(ctx) else ''))):
            ctx._fastpath_install, ctx._fastpath_meta = now["files"], (now["metadata"], _X2076(now))
        return not why or bool(pfm('[tool] fast path RAN ({} pending)', why))
    except _E_OVKTA as exc:
        return bool(pfm('[tool] fast path RAN ({}: {})', ename(exc), exc))
def untested(ctx, *, install_files=None):
    if _X2077((seal := proof(ctx))): return "no complete QA pass is on record for this install"
    root = REPO_ROOT
    man = seal["manifest"]
    try:
        was_f = man["files"]
        def pref(d, p): return {n: v for n, v in d.items() if n.startswith(p)}
        if why := (_rul_changed((was_qa := _X2078(man)), {n: digest(root / _X2079(n)) for n in was_qa})
                   or _rul_changed(pref(was_f, "watch/config/"), {n: digest(p) for n, p in _watch_configs().items()})
                   or _rul_changed(pref(was_f, "install/"), pref(install_files, "install/") if is_dict(install_files) else install_digests(ctx))):
            return why
        if bad := _diff_choices(_X2074(man), cm[1] if (cm := _X2080(ctx) if is_dict(install_files) else None) else _X1857().choices(ctx)):
            return "choices changed: " + jc(bad)
        was_m = _X2081(man)
        md = mp(ctx)
        now_m = cm[0] if cm else mk('members game_runtime profile grass_cache',
            sorted(ncf(p) for p in md.iterdir() if isd(p)) if isd(md) else [], _X4165(ctx) if _X48(ctx) else "",
            str(ctx.profile_dir), _X2082()._grass_cache_status(ctx),
        )
        if not cm and "absent_mods" in was_m:
            mem = _X2084(now_m)
            now_m["absent_mods"] = sorted(n for n in (_X2085(was_m) or was_m["absent_mods"]) if n not in mem)
        return ("metadata changed: " + jc(b)) if (b := [k for k in now_m if k in was_m and vne(was_m, k, now_m[k])]) else ""
    except _E_OVTA as exc: return "install unreadable: " + ename(exc)
def stored_pipeline_started(ctx):
    return float(val) if is_num((val := _X2086(proof(ctx)))) and nis(val, bool) else None
def seal(ctx, entries, *, tested=False, pipeline_started=None):
    st = (nn(pipeline_started, stored_pipeline_started(ctx)))
    atomic_replace_bytes(_receipt(ctx), enc_u(json.dumps({"schema": SCHEMA, "prelaunch_complete": True, "tested": tested,
        "manifest": manifest(ctx, entries), **({} if st is None else {"pipeline_started": float(st)})}, separators=_QT100, sort_keys=True)), suffix=".new")
    return _receipt(ctx)
def final_blockers(ctx, done):
    from modops_done import CRITICAL_ROWS
    if not (rows := {_X2088(r): _X17(r) for r in (_X2089(done)) or ()}): return ["done report missing"]
    return (['row {} {}'.format(n, rows[n]) for n in (*CRITICAL_ROWS, *OFFLINE_ROWS) if rows.get(n, "DONE") != "DONE"]
            + ["row lod missing"] * ("lod" not in rows)
            + [f"{DELETED_RECORDS_REPORT} {(st := _X1395(read_json_or(pf(ctx, DELETED_RECORDS_REPORT)))) or 'missing'}"] * (st not in _QT0))
def final_seal(ctx, entries, outcome, done, **kwargs):
    if why := final_blockers(ctx, done):
        unlink_ok(_receipt(ctx))
        return print("[fastpath] no seal: " + _X1126(why))
    return seal(ctx, entries, tested=(outcome == 0 and geq(ga(ctx, "_go_report") or {}, "result", "VERIFY_PASS") and geq(done, "status", "DONE")), **kwargs)
