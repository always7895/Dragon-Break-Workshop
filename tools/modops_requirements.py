import collections, copy, datetime as dt, fnmatch, http.client, json, os, re, shutil, time, urllib.error
from pathlib import Path
import modops, modops_add as add
from modops_shared import (
    StatMemo, _E_KTV, _E_OV, _E_OVT, add_s, ap, ap_d, cf, cfeq, cfin, cfk, cfne, cfnin, cfo, env, extcf, fmns, g0,
    ga, gb, gcf, gd, geq, gf, gfl, gis, gl, glist, gne, gnin, gno, gok, gs, gs_s, gseq, gstr, gt, gt1, hash_file,
    ig, is_dict, is_int, is_list, is_text, isd, isf, iter_tes4_headers, j0, j1, jc, leq, lgt, lle, load_consts, mk,
    mkdirs, mku, mp, nany, ncf, ndict, new, ng, nisd, nisf, nlist, nn, nsym, nv, nx, og, push, qa_table,
    read_json_or, read_modlist_lines, rtext, scf, sk, sl, sub2, text_of, uniq, vapp, veq, vgt, vi, vit, vne, vnin,
    vok, vs, vt, write_json,
)
from modops_size import SMOKE, selected_entry, selected_size
from modops_tool_engine import load_tool_registry, registry_supersedes
from modops_sources import BatchItemError, NexusGithubAdapter, RequirementsSchemaError, requirement_modid
from json import dumps as _jd
load_consts(globals(), "requirements_c")
CACHE_TTL = dt.timedelta(days=7)
NEGATIVE_TTL = dt.timedelta(days=1)
_RQ = qa_table("requirements")
_NEXUS_ALIASES = {int(k): tuple(v) for k, v in vit(_RQ, "nexus_aliases")}
_SUPERSEDES = registry_supersedes(_TOOLS := load_tool_registry())
_KNOWN_ALTERNATIVES = (
    _KNOWN_ALT_STATIC[0],
    {"modids": _SUPERSEDES.pop("pandora", []), "mod_names": _PANDORA_NAMES},
    *_KNOWN_ALT_STATIC[1:],
    *({"modids": [m for m in (sub2(_TOOLS, t, "source").get("modid"), *old) if m]} for t, old in _SUPERSEDES.items()),
)
_GEN_PREFIXES = vt(_RQ, "gen_prefixes")
def _is_real_dir(p): return isd(p) and nsym(p) and not getattr(p, "is_junction", lambda: False)()
def _time(value=None):
    if value is None: return dt.datetime.now(dt.timezone.utc)
    if value.tzinfo is None: raise ValueError("audit clock must be timezone-aware")
    return value.astimezone(dt.timezone.utc)
def _load_cache_doc(path):
    val = read_json_or(path, {})
    return val if is_dict(val) and geq(val, "schema", CACHE_SCHEMA) else {}
def _loaded_cache(path): return items if is_dict(items := _load_cache_doc(path).get("items")) else {}
def _loaded_cursor(path, field="cursor"): return c if is_int(c := g0(_load_cache_doc(path), field)) and c >= 0 else 0
def _cache_key(modid, fileid=None, version=""): return _jd(["req", modid], ensure_ascii=False, separators=_QT100)
def _legacy_cache_key(modid, fileid, version): return _jd([modid, fileid, version], ensure_ascii=False, separators=_QT100)
def _meta_cache_key(modid, fileid=None):
    return _jd(["meta", modid] + ([] if fileid is None else [fileid]), ensure_ascii=False, separators=_QT100)
def _transport_failure(exc):
    if isinstance(exc, BatchItemError): return False
    if isinstance(exc, RequirementsSchemaError): return True
    if isinstance(exc, urllib.error.HTTPError): return exc.code == 429 or exc.code >= 500
    if isinstance(exc, (urllib.error.URLError, OSError, TimeoutError, ConnectionError, http.client.IncompleteRead)): return True
    msg = cf(exc)
    return ("never downloading from website" in msg or "graphql server error" in msg
            or "graphql schema error" in msg or "undefinedfield" in msg or any(t in msg for t in _TRANSPORT_TERMS))
def _budgets(ctx):
    s = read_json_or(Path(env("MODOPS_LOCAL_SETTINGS", modops.ROOT / 'config/local-settings.json')), {})
    s = s if is_dict(s) else {}
    out = []
    for attr, default, lo, hi in (("requirements_call_budget", DEFAULT_CALL_BUDGET, 0, 400), ("requirements_time_budget_seconds", DEFAULT_TIME_BUDGET, 0, 600)):
        val = getattr(ctx, attr, s.get(attr, default))
        if not is_int(val) or not lo <= val <= hi: raise ValueError('{} must be an integer in range {}..{}'.format(attr, lo, hi))
        out.append(val)
    return tuple(out)
def _backup_catalogue(ctx, catalogue):
    folder = Path(ctx.backup, "requirements")
    mkdirs(folder)
    if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)(): raise modops.ModopsError("requirements backup folder is linked")
    dest = folder / 'modlist-catalog-{}-{}.json'.format(modops.now(), os.urandom(4).hex())
    shutil.copy2(ctx.catalogue, dest)
    try: modops.write_catalogue(ctx.catalogue, catalogue)
    except BaseException:
        shutil.copy2(dest, ctx.catalogue)
        raise
    for older in sorted(folder.glob("modlist-catalog-*.json"), key=lambda p: fmns(p), reverse=True)[5:]:
        try: older.unlink()
        except OSError: pass
    return str(dest)
def curated_only(ctx, entries):
    chosen = [e for e in entries if getattr(ctx, "lang", "zh") != "en" or __import__("modops_sort").entry_category(e) != "Translation"]  # en: no CHT rows
    while True:
        active = {cfk(e, "name") for e in chosen}
        keep = [e for e in chosen if all(cf(d) in active for f in _QT6 for v in (gseq(e, f),) for d in ((v,) if is_text(v) else v))]
        if leq(keep, len(chosen)): return keep
        chosen = keep
def _eligible(entry, selected, ctx, *, _memo=None):  # _memo: one audit's quarantine inventory, install-receipt hashes and keep_disabled globs
    if entry.get("keep_disabled"): return "keep_disabled"
    if "q" not in (m := {} if _memo is None else _memo):
        try: m["q"] = modops.load_json(qp) if isf(qp := Path(ctx.profile_dir, "modops-quarantine.json")) else {}
        except _E_OVT: m["q"] = None
        m["hashes"], m["globs"] = {}, tuple(gcf(r, "mod_glob") for r in gt(ctx.rules, "keep_disabled") if is_dict(r) and r.get("mod_glob"))
    if ndict(q := m["q"]): return "quarantine inventory unverified"
    if (name := text_of(entry.get("name"))) in q:
        try:
            if name not in m["hashes"]: m["hashes"][name] = __import__("modops_autogen").quarantine_digest(mp(ctx, name))
            mod_dir = mp(ctx, name)
            if sub2(m, "hashes", name) == q[name] or (nv(q, name) and nany((isf(mod_dir / r) for r in _QT10))): return "quarantined by startup isolation"
        except _E_OVT: return "quarantine inventory unverified"
    if not selected_entry(entry, {}, selected): return "above selected size"
    return "disabled" if gfl(entry, "enabled") else ("keep_disabled by policy" if any(fnmatch.fnmatch(cf(entry["name"]),
        g) for g in m["globs"]) else None)
def _game_master_present(ctx, name, *, _memo=None):
    if (files := og(_memo, "gdata")) is None:
        try: files = frozenset(ncf(f) for f in g.iterdir() if isf(f)) if (game := ga(ctx,
            "game")) and isd(g := Path(game, "Data")) else frozenset()
        except OSError: files = frozenset()
        if _memo is not None: _memo["gdata"] = files
    return cfin(name, files)
def _dlc_master(ctx, requirement):
    text = j1((text_of(requirement.get(k)) for k in _QT9)).casefold()
    return nx((m for m in modops.BASE_MASTERS if cfin(m, text) or cfin(m[:-4], text)))
def _find_header(ctx, entry, plugin, *, _memo=None):
    folder = mp(ctx, entry["name"])
    dirs = {} if _memo is None else _memo.setdefault("dirs", {})
    if (key := cf(folder)) not in dirs:
        try: dirs[key] = {ncf(f): f for f in reversed(list(folder.iterdir())) if f.is_file() and nsym(f)} if folder.is_dir() and nsym(folder) else None
        except OSError: dirs[key] = None
    return og(dirs[key], plugin.casefold())
_MASTERS_MEMO = _MASTERS_CACHE = StatMemo()
def _verified_masters(path):
    return _MASTERS_MEMO.get(
        path, lambda p: sub2(next(iter_tes4_headers((p,), strict=True, max_header_bytes=8 << 20, require_hedr=False)), 1, "masters"),
    )
def _disabled_plugin_names(entry):
    vals = gseq(entry, "disabled_plugins")
    return {cf(v) for v in ((vals,) if is_text(vals) else vals)}
def _installed_master_index(ctx, entries, selected, *, _memo=None):
    index = {}
    for entry in entries:
        if ndict(entry) or _eligible(entry, selected, ctx,
            _memo=_memo) is not None or not _is_real_dir(folder := mp(ctx, vs(entry, "name"))): continue
        try:
            disabled = _disabled_plugin_names(entry)
            for f in folder.iterdir():
                if extcf(f) in _QT8 and isf(f) and nsym(f) and ncf(f) not in disabled:
                    push(index, ncf(f), (entry, f))
        except OSError: continue
    return index
def _generated_output(entry):
    name = gcf(entry, "name")
    return geq(entry, "kind", "generated") or name.startswith(_GEN_PREFIXES)
def _master_providers(entries, plugin, selected, ctx, *, consumer=None, installed=None, _memo=None):
    p_key = cf(plugin)
    c_key = cfo(consumer)
    it = ((e for e, _ in gt(installed,
            p_key)) if installed is not None else (e for e in entries if is_dict(e) and p_key not in _disabled_plugin_names(e) and any(cfeq(str(n),
                    p_key) for n in gt(e, "plugins"))))
    cands = []
    for idx, e in enumerate(it):
        if gcf(e, "name") == c_key or _eligible(e, selected, ctx, _memo=_memo) is not None: continue
        nm = cf(e["name"])
        ap(cands, geq(e, "kind", "translation") or nm.startswith("cht -") or any(k in nm for k in _QT7), idx, e)
    return [item for _, _, item in sk(cands, ig(0, 1))]
def _alias_name_matches(value, canonical):
    v = cfo(value).strip()
    c = cfo(canonical).strip()
    return bool(v and c) and (v == c or (v.startswith(c + " ") and bool(_QR101.match(v[len(c) + 1:]))))
def _declared_group_member(entry, group):
    mids = {str(m) for m in gt(group, "modids") if is_int(m) or (is_text(m) and m.isascii() and m.isdecimal())}
    return gs_s(entry, "modid") in mids or any(_alias_name_matches(entry.get("name"), n) for n in gt(group, "mod_names") if is_text(n))
def _requirement_in_group(modid, label, group):
    return (modid is not None and any(str(modid) == str(m) for m in gt(group, "modids"))) or any(_alias_name_matches(label,
        n) for n in gt(group, "mod_names") if is_text(n))
def _different_runtime(label): return bool(_VR_LE_RE.search(text_of(label)))
def _reason(detail, state, *, evidence, action, reason=None, name=None, modid=None):
    detail.append(mk('name modid state evidence action reason', name, modid, state, evidence, action, reason))
def _warning_reasons(rows):
    reqs = (req for rec in rows.values() for req in gt(rec, "requirements") if geq(req, "state", "REVIEW"))
    return dict(sorted(collections.Counter(str(req.get("reason") or "unknown") for req in reqs).items()))
def _new_report_row(name): return mk('name state requirements evidence action', name, "SATISFIED", [], [], "KEEP")
def _set_review(row, master, reason, *, evidence="GENERATED_TES4", action="REGENERATE"):
    if veq(row, "state", "SATISFIED"): row["state"], row["action"] = _QT102
    _reason(row["requirements"], "REVIEW", evidence=evidence, action=action, name=str(master), reason=str(reason))
def audit(ctx, *, adapter=None, now=None, offline=False, persist=True, cache_only=False, full=False):
    adapter, instant, original = adapter or NexusGithubAdapter(), _time(now), modops.load_json(ctx.catalogue)
    if ndict(original) or nlist(original.get("entries")): raise modops.ModopsError("invalid requirement audit catalogue")
    working = copy.deepcopy(original)
    migration = []
    for item in working["entries"]:
        if is_dict(item) and item.get("requirement_blocked"):
            if gfl(item, "enabled") and ng(item, "keep_disabled"):
                item["enabled"] = True
                migration.append(item["name"])
                print("[requirements] restored legacy requirement-blocked " + item["name"])
            item.pop("requirement_blocked", None)
    chosen = selected_size(ctx, working)
    _c0 = ctx.profile_dir
    cache_path = Path(_c0, "modops-requirements-cache.json")
    previous = _loaded_cache(cache_path)
    go_cursor = _loaded_cursor(cache_path)
    full_cursor = _loaded_cursor(cache_path, field="full_cursor")
    cache_cursor = full_cursor if full else go_cursor
    next_cursor = cache_cursor
    cache = dict(previous)
    metadata_cache, report_rows, memo, stack, qm = {}, {}, {}, [], {}
    auto_added = []
    reenables = []
    blocked_names = set()
    deferred_names = set()
    fetched = cache_hits = failed_calls = total_satisfied = 0
    evidence_pending = []
    parent_requirements = {}
    fetch_failures = {}
    call_budget, time_budget = _QT103 if full else _budgets(ctx)
    started = time.monotonic()
    exhausted = False
    def entry_key(e): return _cache_key(e["modid"])
    def enough_budget(cost):
        nonlocal exhausted
        next_call = getattr(modops, "_nexus_next_call", 0.0)
        sleep_guard = (not full and next_call - time.monotonic() > 5) or next_call > started + time_budget
        if (offline or cost > call_budget - fetched or time.monotonic() - started >= time_budget
                or (adapter.__class__ is NexusGithubAdapter and adapter._nexus is None and sleep_guard)):
            exhausted = True
            return False
        return True
    def cached_value(entry, *, meta=False, exact_file=False):
        mid = entry["modid"]
        fid = entry.get("fileid")
        ver = text_of(entry.get("version"))
        if exact_file:
            keys = [_meta_cache_key(mid, fid), _legacy_cache_key(mid, fid, ver)] if fid is not None else []
        else:
            keys = (([_meta_cache_key(mid, fid)] if fid is not None else [])
                    + [_meta_cache_key(mid), _legacy_cache_key(mid, fid, ver)]
                    if meta else [_cache_key(mid), _legacy_cache_key(mid, fid, ver), _jd([mid], ensure_ascii=False, separators=_QT100)])
        stale = None
        for k in keys:
            if not (is_dict(item := cache.get(k)) and is_dict(data := item.get("data"))): continue
            if meta and nlist(data.get("files")): continue
            if exact_file and gno(data, "contents") and ng(data, "contents_checked"): continue
            fresh = False
            try:
                obs_t = dt.datetime.fromisoformat(item["checked_utc"].replace("Z", "+00:00"))
                if obs_t.tzinfo is not None:
                    ttl = NEGATIVE_TTL if (data.get("requirements_unverified") or (exact_file and gno(data, "contents"))) else CACHE_TTL
                    fresh = dt.timedelta(0) <= instant - obs_t.astimezone(dt.timezone.utc) <= ttl
            except _E_KTV: pass
            if fresh and not meta and is_list(obs_v := item.get("obs")) and (fid is not None or ver):
                if [fid, ver] not in obs_v: fresh = False
            if fresh: return data, True
            if stale is None: stale = data
        return (stale, False) if stale is not None else _QT104
    def prefetch():
        nonlocal fetched, cache_hits, failed_calls, next_cursor
        priority = []
        refresh = []
        seen_wait = {}
        mod_entries = {}
        mods_root = mp(ctx)
        for e in working["entries"]:
            if (ndict(e) or gne(e, "kind", "nexus") or not is_int(e.get("modid"))
                    or not gt1(e, "enabled") or not selected_entry(e, working, chosen)): continue
            push(mod_entries, e["modid"], e)
            data, fresh = cached_value(e)
            if fresh or offline:
                if data is not None:
                    parent_requirements[entry_key(e)] = data
                    cache_hits += 1
            else:
                absent_disk = data is None and not _is_real_dir(mods_root / text_of(e.get("name")))
                if (prev_q := seen_wait.get(e["modid"])) is None:
                    seen_wait[e["modid"]] = "p" if absent_disk else "r"
                    (priority if absent_disk else refresh).append(e)
                elif prev_q == "r" and absent_disk:
                    seen_wait[e["modid"]] = "p"
                    refresh[:] = [x for x in refresh if vne(x, "modid", e["modid"])]
                    priority.append(e)
        width = w if is_int(w := getattr(adapter, "requirements_batch_size", 1)) and 1 <= w <= 25 else 1
        if priority:
            rot = cache_cursor % len(priority)
            priority = priority[rot:] + priority[:rot]
        elif refresh:
            rot = cache_cursor % len(refresh)
            refresh = refresh[rot:] + refresh[:rot]
        waiting = priority + refresh
        stopped = False
        processed = 0
        def save(e, val):
            val, k = val if is_dict(val) else {"requirements_unverified": True, "requirements": []}, entry_key(e)
            obs = sk({(x.get("fileid"), text_of(x.get("version"))) for x in mod_entries.get(e["modid"], (e,))}, str)
            parent_requirements[k] = val
            cache[k] = {"checked_utc": instant.isoformat(), "data": val, "obs": [list(p) for p in obs]}
        def fetch_batch(batch):
            nonlocal fetched, failed_calls, stopped, processed
            if stopped or not batch: return
            unique = uniq((e["modid"] for e in batch))
            cost = len(unique) if ga(adapter, "_nexus") is not None else 1
            if not enough_budget(cost):
                stopped = True
                return
            fetched += cost
            try:
                res = (
                    adapter.requirements_batch(unique)
                    if callable(ga(adapter, "requirements_batch"))
                    else {m: adapter.metadata({"kind": "nexus", "modid": m}) for m in unique}
                )
                if ndict(res): raise ValueError("requirements batch returned no mapping")
            except Exception as exc:
                failed_calls += 1
                if _transport_failure(exc):
                    stopped = True
                    for e in batch: fetch_failures[e["modid"]] = type(exc).__name__
                    return
                if leq(unique, 1):
                    for e in batch:
                        save(e, {"requirements_unverified": True, "requirements": [], "failure": type(exc).__name__})
                        fetch_failures[e["modid"]] = type(exc).__name__
                    processed += 1
                    return
                fetch_batch(batch[:len(batch) // 2])
                fetch_batch(batch[len(batch) // 2:])
                return
            for e in batch: save(e, res.get(e["modid"]))
            processed += len(unique)
        for i in range(0, len(waiting), width):
            fetch_batch(waiting[i:i + width])
            if stopped: break
        if waiting and processed:
            next_cursor = cache_cursor + processed
    prefetch()
    installed_masters = _installed_master_index(ctx, working["entries"], chosen, _memo=qm)
    by_name, by_mid = {}, {}  # first matching entry wins, as the linear scans did
    def index_name(rows):
        for e in (e for e in rows if is_dict(e)):
            by_name.setdefault(gcf(e, "name"), e)
            if is_int(e.get("modid")): by_mid.setdefault(e["modid"], e)
    index_name(working["entries"])
    lookup_name = lambda nm: by_name.get(nm.casefold())
    lookup_mid = lambda m: by_mid.get(m) if is_int(m) else None
    soft_entries = []
    soft_ids = {}
    soft_names = {}
    soft_alias_ids = {}
    def index_soft(e):
        if ndict(e) or _eligible(e, chosen, ctx, _memo=qm) is not None or e in soft_entries: return
        soft_entries.append(e)
        soft_names.setdefault(gcf(e, "name").strip(), e)
        if is_int(mid := e.get("modid")) and mid > 0: soft_ids.setdefault(mid, e)
        for aid, names in _NEXUS_ALIASES.items():
            if any(_alias_name_matches(e.get("name"), a) for a in names): soft_alias_ids.setdefault(aid, e)
        declared = gseq(e, "aliases")
        for alias in ([declared] if isinstance(declared, (str, int)) else declared):
            if (k := requirement_modid({"modId": alias})) is not None: soft_alias_ids.setdefault(k, e)
            elif is_text(alias): soft_names.setdefault(alias.casefold().strip(), e)
        for alias in gt(e, "nexus_alias_modids") or ():
            if is_int(alias) and alias > 0: soft_alias_ids.setdefault(alias, e)
    for initial in working["entries"]: index_soft(initial)
    def soft_provider(req_id, label):
        if req_id is not None and req_id in soft_ids: return soft_ids[req_id], "CATALOGUE_MODID"
        if (e := soft_names.get(cf(label).strip())) is not None: return e, "CATALOGUE_NAME"
        if req_id is not None and req_id in soft_alias_ids: return soft_alias_ids[req_id], "CATALOGUE_ALIAS"
        for g in list(_KNOWN_ALTERNATIVES) + [r for r in gt(ctx.rules, "exclusive_groups") if is_dict(r)]:
            if _requirement_in_group(req_id, label, g):
                for item in soft_entries:
                    if _declared_group_member(item, g): return item, "ACTIVE_ALTERNATIVE"
        return _QT105
    def metadata(item):
        nonlocal fetched, cache_hits, failed_calls
        kind = item.get("kind")
        key = None
        data = None
        if kind == "nexus":
            if not is_int(mid := item.get("modid")) or mid < 1: raise modops.ModopsError("Nexus requirement lacks exact modid")
            key = _meta_cache_key(mid, item.get("fileid"))
            if key in metadata_cache: return metadata_cache[key]
            data, fresh = cached_value(item, meta=True)
            if fresh and is_list(data.get("files")):
                metadata_cache[key] = data
                cache_hits += 1
                return data
        cost = 5 if (kind == "nexus" and isinstance(adapter, NexusGithubAdapter) and adapter._nexus is None) else 1
        stale_ok = data if data is not None and is_list(data.get("files")) else None
        if not enough_budget(cost): return stale_ok
        try:
            if ndict(info := adapter.metadata(item)): raise ValueError("metadata response not an object")
        except Exception as exc:
            failed_calls += 1
            fetch_failures[str(key)] = type(exc).__name__
            return stale_ok
        fetched += cost
        if key is not None: metadata_cache[key], cache[key] = info, {"checked_utc": instant.isoformat(), "data": info}
        return info
    def _attach_contents(first, parsed, identity):
        nonlocal fetched, failed_calls
        if gok(first, "contents") or gno(identity, "fileid"): return first
        if not callable(ga(adapter, "file_contents")): return metadata(identity)
        ckey = _meta_cache_key(parsed["modid"], identity["fileid"])
        if ckey in metadata_cache: return metadata_cache[ckey]
        cached_c, fresh_c = cached_value(identity, meta=True, exact_file=True)
        if fresh_c:
            metadata_cache[ckey] = cached_c
            return cached_c
        if not enough_budget(1): return first
        try: idx = adapter.file_contents(parsed["modid"], identity["fileid"])
        except Exception as exc:
            failed_calls += 1
            fetch_failures[ckey] = type(exc).__name__
            return first
        fetched += 1
        info = {**first, "contents_checked": True, **({"contents": idx} if idx is not None else {})}
        metadata_cache[ckey], cache[ckey] = info, {"checked_utc": instant.isoformat(), "data": info}
        return info
    def _prefetch_candidates():
        nonlocal fetched, failed_calls
        if offline or not (adapter.__class__ is NexusGithubAdapter and adapter._nexus is None): return
        mods_root = mp(ctx)
        cand_mids = []
        seen_c = set()
        for e in working["entries"]:
            if (ndict(e) or gne(e, "kind", "nexus") or not is_int(e.get("modid"))
                    or not gt1(e, "enabled") or not selected_entry(e, working, chosen)): continue
            nm = text_of(e.get("name"))
            if _is_real_dir(mods_root / nm) or e.get("patch_for") or "patch hub" in nm.casefold() or "patch page" in nm.casefold(): continue
            info = parent_requirements.get(entry_key(e)) or cached_value(e)[0]
            if ndict(info) or info.get("requirements_unverified") or nlist(reqs := info.get("requirements")): continue
            if sum(is_dict(r) and not (r.get("externalRequirement") and _dlc_master(ctx, r)) for r in reqs) > 5: continue
            for req in reqs:
                if ndict(req) or (req.get("externalRequirement") and _dlc_master(ctx, req)): continue
                rid = requirement_modid(req)
                lbl = str(req.get("modName") or req.get("name") or req.get("dlcName") or req.get("url") or "")
                if rid is None or rid == 30379 or rid in seen_c or _different_runtime(lbl): continue
                if vok(soft_provider(rid, lbl), 0) or lookup_mid(rid) is not None or lookup_name(lbl) is not None: continue
                d, fr = cached_value({"kind": "nexus", "modid": rid}, meta=True)
                if fr and is_list(og(d, "files")): continue
                seen_c.add(rid)
                cand_mids.append(rid)
        if not cand_mids: return
        step = 20
        for i in range(0, len(cand_mids), step):
            chunk = cand_mids[i:i + step]
            rem = call_budget - fetched
            if rem <= 0 or not enough_budget(1): break
            spent = [0]
            try:
                got = adapter.metadata_batch(chunk, step=step, max_calls=rem, calls_out=spent, budget_ok=enough_budget)
            except TypeError:
                spent[0] = 1
                got = adapter.metadata_batch(chunk, step=step)
            except Exception as exc:
                fetched += max(1, spent[0])
                failed_calls += 1
                if _transport_failure(exc): break
                continue
            fetched += spent[0] if spent[0] else 1
            for mid, info in (got or {}).items():
                if not (is_dict(info) and is_list(info.get("files"))): continue
                k = _meta_cache_key(mid)
                metadata_cache[k], cache[k] = info, {"checked_utc": instant.isoformat(), "data": info}
    _prefetch_candidates()
    def report(e): return report_rows.setdefault(cf(e["name"]), _new_report_row(vs(e, "name")))
    def block(entry, reason):
        rec = report(entry)
        rec["state"], rec["action"] = _QT106
        if reason not in rec.setdefault("blocking", []): vapp(rec, "blocking", reason)
        blocked_names.add(cf(entry["name"]))
        return False
    def hold(entry, reason):
        rec = report(entry)
        if vne(rec, "state", "BLOCKED"): rec["state"], rec["action"] = _QT107
        push(rec, "evidence", "METADATA_FAILURE: " + reason)
        deferred_names.add(cf(entry["name"]))
        return False
    def warn(entry, label, modid, reason, *, evidence="NEXUS_API", action="WARN"):
        _set_review(report(entry), label, reason, evidence=evidence, action=action)
        if modid is not None: sub2(report(entry), "requirements", -1)["modid"] = modid
        return True
    def reenable(entry, parent):
        if gt1(entry, "enabled"): return True
        if gis(entry, "keep_installed") or _eligible(entry, chosen, ctx, _memo=qm) not in _QT108: return False
        if is_int(entry.get("modid")) and vgt(entry, "modid", 0):
            _, present = add._exclusive(working, ctx.rules, entry["modid"], name=text_of(entry.get("name")), category=gstr(entry, "category"))
            if present or add.exclusive_conflicts(ctx.rules, [*(r for r in working["entries"] if r is not entry), {**entry, "enabled": True}]): return False
        entry["enabled"] = True
        index_soft(entry)
        for plugin, providers in _installed_master_index(ctx, [entry], chosen, _memo=qm).items(): installed_masters.setdefault(plugin, []).extend(providers)
        reenables.append({"name": entry["name"], "required_by": parent})
        print('[requirements] re-enabled owner-disabled prerequisite {} for {}'.format(entry['name'], parent))
        return True
    def candidate(parsed, parent, depth):
        if (("staged", parsed["kind"], parsed.get("modid") if veq(parsed, "kind", "nexus") else cfk(parsed, "repo"))) in stack: return _QT109
        if depth > MAX_DEPTH: return _QT110
        if veq(parsed, "kind", "github") and ng(parsed, "tag"): return _QT111
        try:
            if (first := metadata(parsed)) is None: return _QT112
            if veq(parsed, "kind", "nexus"):
                cf, msg = add.choose_file(gt(first, "files"), parsed.get("fileid"))
                if cf is None: return None, "Nexus requirement file ambiguous: " + jc(msg)
                identity = {**parsed, 'fileid': cf["fileId"], 'version': str(cf.get("version") or first.get("version") or "")}
                info = _attach_contents(first, parsed, identity)
                if info is None: return _QT112
                name = str(info.get("name") or f"Nexus {parsed['modid']}")
                version = str(cf.get("version") or info.get("version") or "")
            else:
                info = first
                identity = {**parsed, 'version': text_of(first.get("version"))}
                name = str(info.get("name") or parsed["repo"])
                version = identity["version"]
            if version and version not in name: name += " " + version
            if lookup_name(name) is not None: return None, "duplicate requirement mod name " + name
            stub = {"name": name, "kind": parsed["kind"], "requires": [], "plugins": [], "tier": chosen, "enabled": True, "version": version,
                    **({"modid": parsed["modid"], "fileid": identity["fileid"]} if veq(parsed, "kind", "nexus") else {"repo": parsed["repo"],
                            "tag": parsed.get("tag")})}
            if not walk(stub, depth, supplied_info=info): return None, f"nested requirement of {name} is not accepted"
            url = f"https://www.nexusmods.com/skyrimspecialedition/mods/{parsed['modid']}" if veq(parsed, "kind",
                    "nexus") else 'https://github.com/{}/releases/tag/{}'.format(parsed['repo'], parsed['tag'])
            row = add.screen_one(url, working, ctx=ctx, rules=ctx.rules, file_id=identity["fileid"], nexus=lambda _id: info) if veq(parsed, "kind",
                    "nexus") else add.screen_one(url, working, ctx=ctx, rules=ctx.rules, github=lambda *_: info)
            if vne(row, "verdict", "ACCEPT"): return None, f"screened {row['verdict']}: " + "; ".join(row.get("blocking") or row.get("reasons") or [])
            accepted = add._selected_entry(row)
            if vne(accepted, "name", name): return _QT113
            accepted["requires"] = [r for r in gl(accepted, "requires") if r in gl(stub, "requires")]
            if chosen == SMOKE: return _QT114
            accepted.update(mk('tier enabled why auto_requirement_of', chosen, True, "auto-added requirement of " + parent, [parent]))
            proposal, _, _, _ = modops.grow_plan(working, {"entries": [accepted]}, ctx=ctx)
            if lookup_name(name) is not None: return _QT115
            inserted = nx((e for e in proposal["entries"] if cfeq(e["name"], name.casefold())))
            if inserted is None or inserted.get("tier", chosen) > chosen: return _QT116
            vapp(working, "entries", inserted)
            index_name([inserted])
            index_soft(inserted)
            auto_added.append(mk('name required_by kind modid source', name, parent, parsed["kind"], parsed.get("modid"), url))
            return inserted, None
        except Exception as exc: return None, 'METADATA_FAILURE: {}: {}'.format(type(exc).__name__, exc)
    def walk(entry, depth, supplied_info=None):
        nonlocal total_satisfied
        name = vs(entry, "name")
        staged = supplied_info is not None
        key = ("staged", entry.get("kind"), entry.get("modid") if geq(entry, "kind", "nexus") else gcf(entry, "repo")) if staged else ("catalogue",
            name.casefold())
        if key in stack: return not staged
        if staged and depth > MAX_DEPTH: return False
        if key in memo: return memo[key]
        stack.append(key)
        detail = report(entry)
        accepted = True
        parent_inst = isd(mp(ctx, name))
        soft_cnt = 0
        def fail_req(state, source, action, rname, rid, reason):
            nonlocal accepted
            accepted = False
            _reason(detail["requirements"], state, evidence=source, action=action, name=rname, modid=rid, reason=reason)
            return False
        def sat(ev, act, rname, rid=None):
            nonlocal total_satisfied
            _reason(detail["requirements"], "SATISFIED", evidence=ev, action=act, name=rname, modid=rid)
            total_satisfied += 1
            return True
        def need(provider, *, source, description, req_id=None):
            existing = lookup_mid(req_id) if is_int(req_id) and req_id > 0 else lookup_name(description)
            if existing is not None:
                blocked = _eligible(existing, chosen, ctx, _memo=qm)
                if blocked == "disabled" and reenable(existing, name): blocked = None
                if blocked is None:
                    if cfne(existing["name"], name.casefold()) and walk(existing, depth):
                        if source != "TES4_HEADER" and vnin(existing, "name", entry.setdefault("requires", [])): vapp(entry, "requires", existing["name"])
                        if is_list(existing.get("auto_requirement_of")) and name not in existing["auto_requirement_of"]: vapp(existing,
                                "auto_requirement_of", name)
                        return sat(source, "CATALOGUE", existing["name"], req_id)
                    blocked = "dependency unavailable or cyclic"
                return fail_req("METADATA_FAILURE" if cfin(existing["name"], deferred_names) else "UNRESOLVABLE", source, "SKIP_THIS_RUN", description,
                        req_id, blocked)
            if provider is None: return fail_req("UNRESOLVABLE", source, "BLOCK", description, req_id, "no approved source adapter or catalogue provider")
            resolved, failure = candidate(provider, name, depth + 1)
            if resolved is None: return fail_req("METADATA_FAILURE" if str(failure).startswith("METADATA_FAILURE") else "UNRESOLVABLE", source, "SKIP_THIS_RUN", description, req_id, failure)
            _c0 = resolved["name"]
            if _c0 not in entry.setdefault("requires", []): vapp(entry, "requires", _c0)
            _reason(detail["requirements"], "RESOLVABLE", evidence=source, action="AUTO_ADDED", name=_c0, modid=req_id)
            return True
        def soft_need(req, label):
            req_id = requirement_modid(req)
            existing, ev = soft_provider(req_id, label)
            if existing is not None:
                if not parent_inst and is_list(p := existing.get("auto_requirement_of")) and name not in p: p.append(name)
                return sat("NEXUS_API", ev, existing["name"], req_id)
            if req_id == 30379:
                root = ga(ctx, "game")
                return sat("NEXUS_API", "GAME_ROOT_SKSE", "SKSE64", req_id) if root and isf(Path(root, "skse64_loader.exe")) else warn(entry, label,
                    req_id, "SKSE64 game-root installation not verified")
            if _different_runtime(label): return warn(entry, label, req_id, "other-runtime (VR/LE) declaration is not an AE prerequisite")
            if parent_inst or gb(entry, "patch_for") or soft_cnt > 5 or "patch hub" in name.casefold() or "patch page" in name.casefold():
                return warn(entry, label, req_id,
                        'suggested {} (Nexus {})'.format(label,
                                nn(req_id, 'unverified')) + ("; installed parent, REVIEW only" if parent_inst else "; patch hub, REVIEW only"))
            if (unavail := (lookup_mid(req_id) if req_id is not None else None) or lookup_name(label)) is not None:
                return warn(entry, label, req_id, "catalogue provider ineligible: " + str(_eligible(unavail, chosen, ctx, _memo=qm) or "unverified"))
            try: parsed = adapter.resolve(req)
            except Exception as exc: return warn(entry, label, req_id, "source resolution failed: " + type(exc).__name__)
            if parsed is None: return warn(entry, label, req_id, "no approved source adapter or catalogue provider")
            result, failure = candidate(parsed, name, depth + 1)
            if result is None: return warn(entry, label, req_id, failure)
            if not parent_inst and vnin(result, "name", entry.setdefault("requires", [])): vapp(entry, "requires", result["name"])
            _reason(detail["requirements"], "RESOLVABLE", evidence="NEXUS_API", action="AUTO_ADDED", name=result["name"], modid=req_id)
            return True
        try:
            for req in (curated := list(glist(entry, "requires"))):
                _c0 = str(req)
                if lookup_name(_c0) is None: fail_req("UNRESOLVABLE", "CURATED", "BLOCK", _c0, None, "named catalogue requirement missing")
                else: need(None, source="CURATED", description=_c0)
            if geq(entry, "kind", "nexus") and is_int(entry.get("modid")):
                try: info = supplied_info if supplied_info is not None else parent_requirements.get(entry_key(entry)) or cached_value(entry)[0]
                except Exception as exc: info, fetch_failures[entry["modid"]] = None, type(exc).__name__
                if ndict(info) or info.get("requirements_unverified") or nlist(info.get("requirements")):
                    vapp(detail, "evidence", "METADATA_FAILURE")
                    if curated: vapp(detail, "evidence", "curated requires fallback")
                    elif parent_inst: detail["state"], detail["action"] = _QT117
                    else: fail_req("METADATA_FAILURE", "NEXUS_API", "SKIP_THIS_RUN", name, None, "requirements metadata unavailable")
                else:
                    vapp(detail, "evidence", "NEXUS_API")
                    soft_cnt = sum(is_dict(r) and not (r.get("externalRequirement") and _dlc_master(ctx, r)) for r in info["requirements"])
                    for req in info["requirements"]:
                        if ndict(req):
                            warn(entry, "malformed requirement row", None, "malformed author-declared Nexus requirement")
                            continue
                        _c1 = req.get
                        label = str(_c1("modName") or _c1("name") or _c1("dlcName") or _c1("url") or "unknown")
                        if _c1("externalRequirement") and (master := _dlc_master(ctx, req)):
                            sat("DLC", "GAME_DATA", master) if _game_master_present(ctx, master, _memo=qm) else fail_req("UNRESOLVABLE", "DLC", "BLOCK", master, None, "missing required DLC master")
                        else: soft_need(req, label)
            disabled_p = _disabled_plugin_names(entry)
            for plugin in glist(entry, "plugins"):
                if cf(plugin) in disabled_p: continue
                if (file := _find_header(ctx, entry, str(plugin), _memo=qm)) is None:
                    ap_d(evidence_pending, 'mod plugin state', name, plugin, "PENDING_ARCHIVE")
                    if _generated_output(entry): warn(entry, str(plugin), None, "regenerate: generated output plugin not installed", evidence="GENERATED_TES4", action="REGENERATE")
                    continue
                try: masters = _verified_masters(file)
                except _E_OV as exc:
                    if _generated_output(entry): warn(entry, str(plugin), None, f"regenerate: generated TES4 header unavailable: {exc}", evidence="GENERATED_TES4", action="REGENERATE")
                    else: fail_req("METADATA_FAILURE" if isinstance(exc, OSError) else "UNRESOLVABLE", "TES4_HEADER", "SKIP_THIS_RUN", plugin, None, f"unverified master header: {exc}")
                    continue
                for master in masters:
                    if _game_master_present(ctx, master, _memo=qm): sat("TES4_HEADER", "GAME_DATA", master)
                    elif any(cfeq(owner["name"], name.casefold()) for owner, _ in gt(installed_masters, cf(master))): sat("TES4_HEADER",
                        "INSTALLED_SELF", master)
                    elif (provs := _master_providers(working["entries"], master, chosen, ctx, consumer=name, installed=installed_masters,
                            _memo=qm)): sat("TES4_HEADER", "INSTALLED_OWNER", sub2(provs, 0, "name"))
                    elif _generated_output(entry): warn(entry, str(master), None, f"regenerate: missing generated-output master {master}", evidence="GENERATED_TES4", action="REGENERATE")
                    else: fail_req("UNRESOLVABLE", "TES4_HEADER", "BLOCK", master, None, "missing master with no enabled eligible provider")
            for req in ((pf,) if is_text(pf := gseq(entry, "patch_for")) else pf):
                if (prov := lookup_name(str(req))) is None or _eligible(prov, chosen, ctx, _memo=qm) is not None: fail_req("UNRESOLVABLE", "CATALOGUE_PATCH", "BLOCK", str(req), None, "patch parent not enabled at selected size")
            if not accepted:
                states = {r["state"] for r in detail["requirements"]}
                hold(entry, "upstream requirements unavailable") if "METADATA_FAILURE" in states and "UNRESOLVABLE" not in states else block(entry, "one or more requirements unavailable")
            memo[key] = accepted
            return accepted
        finally: stack.pop()
    from modops_size import _tier_memo
    saved_tm = _tier_memo()
    try:
        for row in [e for e in list(working["entries"]) if is_dict(e) and gt1(e, "enabled") and selected_entry(e, working, chosen)]: walk(row, 0)
    finally: _tier_memo(saved_tm)
    while True:
        active = {cfk(e, "name") for e in working["entries"] if is_dict(e) and gt1(e, "enabled") and selected_entry(e, working,
            chosen) and cfnin(e["name"], blocked_names | deferred_names)}
        new_blocked = [(r, m) for r in working["entries"] if is_dict(r) and gt1(r, "enabled") and selected_entry(r, working,
            chosen) and cfnin(r["name"], blocked_names | deferred_names) and (m := [n for k in _QT1000 for n in gt(r, k) if cfnin(n, active)])]
        if not new_blocked: break
        for r, missing in new_blocked:
            hold(r, "dependent requirements unavailable: " + jc(missing)) if any(cf(n) in deferred_names for n in missing) else block(r,
                "dependency cascade: " + jc(missing))
    is_needed = lambda key, sp=(): any(is_dict(r) and gt1(r, "enabled") and cfnin(r["name"], blocked_names | deferred_names) and cfne(r["name"],
            key) and (cfin(r["name"], sp) or any(cfeq(str(q), key) for q in gt(r, "requires"))) for r in working["entries"])
    for item in reversed(list(auto_added)):
        key = cfk(item, "name")
        if is_needed(key, {cf(p) for p in gt(lookup_name(item["name"]) or {}, "auto_requirement_of")}): continue
        working["entries"] = [r for r in working["entries"] if not (is_dict(r) and cfeq(r["name"], key))]
        by_name.clear(), by_mid.clear(), index_name(working["entries"])
        auto_added.remove(item)
        if key in report_rows: report_rows[key]["state"], report_rows[key]["action"] = _QT118
    for item in list(reenables):
        if not is_needed(cfk(item, "name")):
            if (restored := lookup_name(item["name"])) is not None: restored["enabled"] = False
            reenables.remove(item)
    orig_by_name = {cfk(i, "name"): i for i in original["entries"] if is_dict(i) and is_text(i.get("name"))}
    for row in working["entries"]:
        if is_dict(row) and cfin(row["name"], blocked_names | deferred_names) and (old := orig_by_name.get(cfk(row, "name"))) is not None:
            row["requires"] = copy.deepcopy(old["requires"]) if "requires" in old else row.pop("requires", None) or []
            if "requires" not in old: row.pop("requires", None)
    vals = report_rows.values()
    output = mk(
        'schema audited_utc size parents summary auto_added reenabled warning_reasons metadata_failures call_budget time_budget_seconds '
            'budget_exhausted legacy_restored pending_master_evidence cached fetched offline full_audit',
        SCHEMA, instant.isoformat(), chosen, [report_rows[k] for k in sorted(report_rows)],
        mk('satisfied auto_added waiting_for_download blocked unverified_this_run warned keep_last_good reenabled',
        total_satisfied, len(auto_added), sum(nisd(Path(ctx.mo2, 'mods', i["name"])) for i in auto_added),
        sum(veq(r, "state", "BLOCKED") for r in vals), sum(veq(r, "state", "REQUIREMENTS_UNVERIFIED_THIS_RUN") for r in vals),
        sum(veq(r, "state", "REVIEW") for r in vals), sum(geq(r, "action", "KEEP_LAST_GOOD") for r in vals), len(reenables),
    ),
        auto_added, reenables, _warning_reasons(report_rows), failed_calls, call_budget, time_budget, exhausted, migration, evidence_pending,
        cache_hits, fetched, offline, full,
    )
    cache_doc = mk('schema items cursor full_cursor', CACHE_SCHEMA, cache, go_cursor if full else next_cursor, next_cursor if full else full_cursor)
    cache_dirty = cache != previous or next_cursor != cache_cursor
    if persist and not offline:
        mkdirs(Path(_c0))
        if working != original: output["catalogue_backup"] = _backup_catalogue(ctx, working)
        if cache_dirty or nisf(cache_path): modops.write_json(cache_path, cache_doc)
        modops.write_json(Path(_c0, "modops-requirements.json"), output)
    elif cache_only and not offline and cache_dirty:
        mkdirs(Path(_c0))
        modops.write_json(cache_path, cache_doc)
    selected = modops.read_catalogue(ctx) if persist and not offline else [dict(r) for r in working["entries"] if is_dict(r) and r.get("enabled",
        True) and selected_entry(r, working, chosen)]
    return curated_only(ctx, [r for r in selected if cfnin(r["name"], blocked_names | deferred_names)]), output
def audit_installed_masters(ctx, entries, report):
    chosen = selected_size(ctx, copy.deepcopy(modops.load_json(ctx.catalogue)))
    qm = {}
    rows = {cfk(r, "name"): r for r in report["parents"]}
    disabled = set()
    master_groups = {}
    gen_masters = {}
    installed = _installed_master_index(ctx, entries, chosen, _memo=qm)
    by_owner = {}
    for providers in installed.values():
        for owner, f in providers: push(by_owner, cfk(owner, "name"), f)
    for entry in entries:
        name = entry["name"]
        _k0 = name.casefold()
        item = rows.setdefault(_k0, _new_report_row(name))
        deployed = gt(by_owner, _k0)
        dp = _disabled_plugin_names(entry)
        dnames = {ncf(f) for f in deployed}
        for plugin in glist(entry, "plugins"):
            if cf(plugin) not in dp and cf(plugin) not in dnames:
                push(item, "evidence", f"TES4_HEADER_PENDING_OR_NOT_INSTALLED: {plugin}")
                if _generated_output(entry): _set_review(item, plugin, "regenerate: generated output plugin not installed")
        for path in deployed:
            try: masters = _verified_masters(path)
            except _E_OV as exc:
                masters = []
                if _generated_output(entry): _set_review(item, path.name, f"regenerate: generated TES4 header unavailable: {exc}")
                else:
                    _reason(item["requirements"], "UNRESOLVABLE", evidence="TES4_HEADER", action="BLOCK", name=path.name, reason=f"unverified master header: {exc}")
                    disabled.add(_k0)
            for master in masters:
                if _game_master_present(ctx, master, _memo=qm):
                    _reason(item["requirements"], "SATISFIED", evidence="INSTALLED_TES4", action="GAME_DATA", name=master)
                    report["summary"]["satisfied"] += 1
                    continue
                cands = _master_providers(entries, master, chosen, ctx, installed=installed, _memo=qm)
                verified = set()
                for prov in cands:
                    if (src := _find_header(ctx, prov, master, _memo=qm)) is not None:
                        try:
                            _verified_masters(src)
                            verified.add(cfk(prov, "name"))
                        except _E_OV: pass
                if verified:
                    if _generated_output(entry): push(gen_masters, _k0, (master, verified))
                    else: push(master_groups, _k0, verified)
                    _reason(item["requirements"], "SATISFIED", evidence="INSTALLED_TES4", action="ENABLED_MOD", name=master)
                    report["summary"]["satisfied"] += 1
                elif _generated_output(entry): _set_review(item, master, f"regenerate: missing generated-output master {master}")
                else:
                    disabled.add(_k0)
                    _reason(item["requirements"], "UNRESOLVABLE", evidence="INSTALLED_TES4", action="BLOCK", name=master, reason="required master has no verified enabled provider" if cands else "missing master with no enabled provider")
    while True:
        active = {cfk(e, "name") for e in entries} - disabled
        cascade = {cfk(e, "name") for e in entries if any(cf(d) not in active for f in _QT1000 for d in gt(e,
                f)) or any(not (o & active) for o in gt(master_groups, cfk(e, "name")))} - disabled
        if not cascade: break
        for nm in cascade: _reason(sub2(rows, nm, "requirements"), "UNRESOLVABLE", evidence="CATALOGUE", action="BLOCK", name=sub2(rows, nm, "name"),
                reason="dependency was blocked after archive inspection")
        disabled.update(cascade)
    final_active = {cfk(e, "name") for e in entries} - disabled
    for nm, pairs in gen_masters.items():
        if nm in disabled: continue
        for master, provs in pairs:
            if not (provs & final_active): _set_review(rows[nm], master, f"regenerate: generated-output master blocked ({master})")
    for nm in disabled: rows[nm]["state"], rows[nm]["action"] = _QT106
    report["summary"]["blocked"] = sum(veq(r, "state", "BLOCKED") for r in rows.values())
    report["summary"]["warned"] = sum(veq(r, "state", "REVIEW") for r in rows.values())
    report["warning_reasons"], report["parents"], report["installed_master_checked"] = _warning_reasons(rows), [rows[k] for k in sorted(rows)], True
    modops.write_json(Path(ctx.profile_dir, "modops-requirements.json"), report)
    return curated_only(ctx, [r for r in entries if cfnin(r["name"], disabled)])
def _version_identity(name): return _QR119.sub("", cf(name).strip())
def _installed_requirement_evidence(ctx, entries, pending=frozenset()):
    root = mp(ctx)
    folders = {}
    receipt_by_modid = {}
    if isd(root):
        for folder in root.iterdir():
            if not _is_real_dir(folder): continue
            name = ncf(folder)
            folders[name] = folder
            if isf(rec := folder / ".modops-install.json") and nsym(rec):
                if is_dict(ev := read_json_or(rec, None)) and is_int(ev.get("modid")) and vgt(ev, "modid", 0): ap(receipt_by_modid.setdefault(ev["modid"],
                    []), name, ev.get("fileid"))
    modlist = Path(ctx.profile_dir, "modlist.txt")
    active = {scf(l[1:]) for l in modlist.read_text(encoding="utf-8-sig").splitlines() if l.startswith("+") and l[1:].strip()} if isf(modlist) else set()
    by_name = {cfk(e, "name"): e for e in entries}
    full = [i for i in gl(read_json_or(ctx.catalogue, {}), "entries") if is_dict(i) and is_text(i.get("name"))]
    full.extend(e for e in entries if e not in full)
    def available(req):
        key = cf(req)
        aliases = {key}
        if (target := by_name.get(key)) is not None and is_int(target.get("modid")) and vgt(target, "modid", 0):
            mid = target["modid"]
            aliases.update(cfk(i, "name") for i in full if is_int(i.get("modid")) and veq(i, "modid", mid))
            aliases.update(nm for nm, _ in gt(receipt_by_modid, mid))
        if aliases & pending: return True
        vkeys = {_version_identity(n) for n in aliases}
        return any(n in folders or n in active for n in aliases) or any(_version_identity(n) in vkeys for n in folders.keys() | active)
    return folders, active, available
def deactivate_waiting_parents(ctx, entries, *, dry_run=False, pending_providers=frozenset()):
    by_name = {cf(r["name"]): r for r in entries}
    folders, active, available = _installed_requirement_evidence(ctx, entries, frozenset(cf(n) for n in pending_providers))
    if not (waiting := {n for n, e in by_name.items() if n in active and n in folders and any(not available(r) for r in gt(e, "requires"))}): return []
    depends_on = {}
    master_groups = {}
    plugin_owners = {}
    for name, entry in by_name.items():
        if name not in active: continue
        depends_on[name] = {cf(r) for k in _QT6 for r in gt(entry, k)}
        dp = _disabled_plugin_names(entry)
        for p in gt(entry, "plugins"):
            if cf(p) not in dp: add_s(plugin_owners, cf(p), name)
    for name, entry in by_name.items():
        if name in active:
            for plugin in gt(entry, "plugins"):
                if (file := _find_header(ctx, entry, str(plugin))) is None: continue
                try: masters = _verified_masters(file)
                except _E_OV as exc:
                    print(f"[requirements] BLOCKED unsafe deactivation: TES4 master inventory unverified for {entry['name']}")
                    raise modops.ModopsError(f"waiting-parent safety: TES4 master inventory unverified: {exc}") from exc
                for master in masters:
                    if (other := plugin_owners.get(cf(master), set()) - {name}): push(master_groups, name, other)
    affected = set(waiting)
    while lle(affected, 25):
        nxt = affected | {n for n, deps in depends_on.items() if n in active and (deps & affected or any(o <= affected for o in gt(master_groups, n)))}
        if nxt == affected: break
        affected = nxt
    base_cf = {v.casefold() for v in modops.BASE_MASTERS}
    protected = {cfk(e, "name") for e in entries if e.get("protected") or e.get("protected_framework") or e.get("protected_master") or any(cfin(str(p),
            base_cf) for p in gt(e, "plugins")) or cfin(e["name"], _QT1001)}
    if lgt(affected, 25) or affected & protected:
        reason = "more than 25 active mods" if lgt(affected,
                25) else "protected framework/master " + jc((sub2(by_name, k, "name") for k in sorted(affected & protected)))
        print("[requirements] BLOCKED unsafe waiting-parent deactivation: " + reason)
        err = modops.ModopsError("waiting-parent safety: " + reason)
        err.affected = frozenset(affected)
        raise err
    plugins = {cf(p) for k in affected for p in gt(by_name[k], "plugins") if not (plugin_owners.get(cf(p), set()) & (active - affected))}
    original = {}
    modified = {}
    for fname in _QT5:
        if nisf(path := Path(ctx.profile_dir, fname)): continue
        original[fname] = content = path.read_text("utf-8-sig")
        lines = content.splitlines(keepends=True)
        for i, line in enumerate(lines):
            cl = line.lstrip("\ufeff")
            pfx = line[:len(line) - len(cl)]
            if fname == "modlist.txt" and cl.startswith("+") and scf(cl[1:]) in affected: lines[i] = pfx + "-" + cl[1:]
            elif fname == "plugins.txt" and cl.startswith("*") and scf(cl[1:]) in plugins: lines[i] = pfx + cl[1:]
        modified[fname] = j0(lines)
    if dry_run: return [sub2(by_name, k, "name") for k in sorted(affected)]
    changed = [n for n in modified if vne(modified, n, original[n])]
    applied = []
    try:
        for n in changed:
            modops.write_text(Path(ctx.profile_dir, n), modified[n])
            applied.append(n)
    except Exception:
        for n in reversed(applied): modops.write_text(Path(ctx.profile_dir, n), original[n])
        raise
    if changed: print("[requirements] deactivated absent-provider chain: " + jc((sub2(by_name, k, "name") for k in sorted(affected))))
    return [sub2(by_name, k, "name") for k in sorted(affected)]
def print_summary(report): return "[requirements] satisfied {satisfied}, auto-added {auto_added} (waiting for download {waiting_for_download}), blocked {blocked}".format(**report["summary"])
def _file_names(values): return sorted({sl(str(v)).rsplit("/", 1)[-1].casefold() for v in values or ()})
def _repo_key(url):
    return (m := re.fullmatch(r"(?:(?:https?://)?(?:www\.)?github\.com/)?([\w-]+/[\w.-]+?)(?:\.git)?(?:[/?#].*)?", text_of(url).strip(),
        re.I)) and m[1].casefold()
def match_installed_mod(registry, *, modid=None, fileid=None, repo=None, plugins=(), dlls=(), sha256=None, name=None, **_other_fields):
    key = lambda v: cfo(v)
    want = {"plugins": set(_file_names(plugins)), "dlls": set(_file_names(dlls))}
    mid = key(modid)
    rp = _repo_key(repo)
    sha = key(sha256)
    nm = key(name)
    def same(r, k, v): return bool(v) and key(r.get(k)) == v
    def clash(r): return any(v and r.get(k) and not same(r, k, v) for k, v in (("modid", mid), ("repo", rp)))
    # at least half of the joint set: a merged overlay repeating one plugin is another mod
    def alike(r): return gnin(r, "category", _OVERLAYS) and any(2 * len(w & (h := set(gt(r, k)))) >= len(w | h) > 0 for k, w in want.items())
    for hit in (lambda r: same(r, "modid", mid), lambda r: same(r, "repo", rp), lambda r: same(r, "archive_sha256", sha),
                lambda r: not clash(r) and alike(r), lambda r: not clash(r) and same(r, "folder", nm)):
        if rows := [r for r in gt(registry, "mods") if hit(r)]:
            return max(rows,
                    key=lambda r: (same(r, "fileid", key(fileid)), sum(len(w & set(gt(r, k))) for k, w in want.items()), same(r, "folder", nm),
                            gis(r, "enabled")))
def build_installed_registry(mo2_dir, profile_dir, entries=(), *, write=True):
    from modops_sort import entry_category
    root = Path(mo2_dir, "mods")
    def key(v): return cf(v)
    mods = []
    on = {key(ln[1:].strip()): veq(ln, 0, "+") for ln in read_modlist_lines(profile_dir)}
    dirs = {key(d.name): d for d in (sorted(root.iterdir()) if isd(root) else ()) if _is_real_dir(d) and new(key(d.name), "_separator")}
    named = {key(e["name"]): e for e in entries if is_dict(e) and e.get("name")}
    def pair(r): return (gs_s(r, "modid"), gs_s(r, "fileid"))
    exact = {pair(e): e for e in reversed(named.values()) if e.get("modid") and e.get("fileid")}
    lost = {"mods": [{**e, "folder": e["name"], "repo": _repo_key(e.get("repo") or e.get("url")), "archive_sha256": e.get("sha256"),
                      **{k: _file_names(e.get(k)) for k in _QT4}} for n, e in named.items() if n not in dirs]}
    for n, d in dirs.items():
        ini = rtext(q, "utf-8-sig") if isf(q := d / "meta.ini") and nsym(q) else ""
        meta = {k.lower(): v.strip(' \t"') for k, v in _QR121.findall(ini)[::-1]}
        rec = next((r for f in _QT3 if is_dict(r := read_json_or(d / f))), {})
        def files(p, *ext): return _file_names(q.name for q in p.iterdir() if extcf(q) in ext and isf(q))
        row = {"plugins": files(d, ".esp", ".esm", ".esl"), "dlls": files(s,
            ".dll") if _is_real_dir(d / "SKSE") and _is_real_dir(s := d / 'SKSE/Plugins') else []}
        def first(k, *src): return nx((v for s in src if (v := s.get(k)) and str(v) not in _QT2))
        _c1 = rec.get
        ids = mk('modid fileid repo sha256', first("modid", meta, rec), first("fileid", meta, rec), first("url", meta) or first("repo", rec),
                _c1("archive_sha256") or _c1("sha256"))
        seen = row if entry_category({"name": d.name}) not in _OVERLAYS else {}  # an overlay repeats its parent's plugin names
        e = named.get(n)
        if not e or pair(e) != pair(ids): e = exact.get(pair(ids)) or e or gd(named,
                key(og(match_installed_mod(lost, **ids, **seen, name=_c1("name")), "folder")))
        _c0 = e.get
        row |= {k: first(k, meta, rec, e) for k in _QT1} | {"folder": d.name, "catalogue_name": _c0("name")}
        row |= {k: vi(row, k) if vs(row, k).isdecimal() else None for k in _QT0}
        mods.append(mku(row, 'repo archive_sha256 archive_md5 category enabled',
            nx(filter(None, map(_repo_key, (ids["repo"], _c0("repo"), row["url"])))), sha := ids["sha256"] or _c0("sha256"),
            _c1("archive_md5") or (_c0("md5") if sha == _c0("sha256") else None),
            _c0("category") or entry_category({"name": d.name, "kind": _c0("kind")}), gf(on, n) if on else None,
        ))
    if write: write_json(Path(profile_dir, INSTALLED_REGISTRY), {"schema": REGISTRY_SCHEMA, "mods": mods})
    return {"schema": REGISTRY_SCHEMA, "mods": mods}
