import collections, copy, datetime as dt, fnmatch, http.client, json, os, re, shutil, time, urllib.error
from pathlib import Path
import modops, modops_add as add
from modops_shared import (
    cf, cfo, ga, gseq, gstr, hash_file, is_dict, is_int, is_list, is_text, load_consts, mkdirs, qa_table, read_json_or,
    read_modlist_lines, rtext, text_of, write_json,
)
from modops_size import SMOKE, selected_entry, selected_size
from modops_tool_engine import load_tool_registry, registry_supersedes
from modops_sources import BatchItemError, NexusGithubAdapter, RequirementsSchemaError, requirement_modid
load_consts(globals(), "requirements_c")
CACHE_TTL, NEGATIVE_TTL = dt.timedelta(days=7), dt.timedelta(days=1)
_RQ = qa_table("requirements")
_NEXUS_ALIASES = {int(k): tuple(v) for k, v in _RQ["nexus_aliases"].items()}
_SUPERSEDES = registry_supersedes(_TOOLS := load_tool_registry())
_KNOWN_ALTERNATIVES = (
    _KNOWN_ALT_STATIC[0],
    {"modids": _SUPERSEDES.pop("pandora", []), "mod_names": _PANDORA_NAMES},
    *_KNOWN_ALT_STATIC[1:],
    *({"modids": [m for m in (_TOOLS[t]["source"].get("modid"), *old) if m]} for t, old in _SUPERSEDES.items()),
)
_GEN_PREFIXES = tuple(_RQ["gen_prefixes"])
def _is_real_dir(p): return p.is_dir() and not p.is_symlink() and not getattr(p, "is_junction", lambda: False)()
def _time(value=None):
    if value is None: return dt.datetime.now(dt.timezone.utc)
    if value.tzinfo is None: raise ValueError("audit clock must be timezone-aware")
    return value.astimezone(dt.timezone.utc)
def _load_cache_doc(path):
    val = read_json_or(path, {})
    return val if is_dict(val) and val.get("schema") == CACHE_SCHEMA else {}
def _loaded_cache(path): return items if is_dict(items := _load_cache_doc(path).get("items")) else {}
def _loaded_cursor(path, field="cursor"): return c if is_int(c := _load_cache_doc(path).get(field, 0)) and c >= 0 else 0
def _cache_key(modid, fileid=None, version=""): return json.dumps(["req", modid], ensure_ascii=False, separators=_QT100)
def _legacy_cache_key(modid, fileid, version): return json.dumps([modid, fileid, version], ensure_ascii=False, separators=_QT100)
def _meta_cache_key(modid, fileid=None):
    return json.dumps(["meta", modid] + ([] if fileid is None else [fileid]), ensure_ascii=False, separators=_QT100)
def _transport_failure(exc):
    if isinstance(exc, BatchItemError): return False
    if isinstance(exc, RequirementsSchemaError): return True
    if isinstance(exc, urllib.error.HTTPError): return exc.code == 429 or exc.code >= 500
    if isinstance(exc, (urllib.error.URLError, OSError, TimeoutError, ConnectionError, http.client.IncompleteRead)): return True
    msg = cf(exc)
    return ("never downloading from website" in msg or "graphql server error" in msg
            or "graphql schema error" in msg or "undefinedfield" in msg or any(t in msg for t in _TRANSPORT_TERMS))
def _budgets(ctx):
    s = read_json_or(Path(os.environ.get("MODOPS_LOCAL_SETTINGS", modops.ROOT / "config" / "local-settings.json")), {})
    s = s if is_dict(s) else {}
    out = []
    for attr, default, lo, hi in (("requirements_call_budget", DEFAULT_CALL_BUDGET, 0, 400), ("requirements_time_budget_seconds", DEFAULT_TIME_BUDGET, 0, 600)):
        val = getattr(ctx, attr, s.get(attr, default))
        if not is_int(val) or not lo <= val <= hi: raise ValueError(f"{attr} must be an integer in range {lo}..{hi}")
        out.append(val)
    return tuple(out)
def _backup_catalogue(ctx, catalogue):
    folder = Path(ctx.backup) / "requirements"
    mkdirs(folder)
    if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)(): raise modops.ModopsError("requirements backup folder is linked")
    dest = folder / f"modlist-catalog-{modops.now()}-{os.urandom(4).hex()}.json"
    shutil.copy2(ctx.catalogue, dest)
    try: modops.write_catalogue(ctx.catalogue, catalogue)
    except BaseException:
        shutil.copy2(dest, ctx.catalogue)
        raise
    for older in sorted(folder.glob("modlist-catalog-*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[5:]:
        try: older.unlink()
        except OSError: pass
    return str(dest)
def curated_only(ctx, entries):
    chosen = [e for e in entries if getattr(ctx, "lang", "zh") != "en" or __import__("modops_sort").entry_category(e) != "Translation"]  # en: no CHT rows
    while True:
        active = {e["name"].casefold() for e in chosen}
        keep = [e for e in chosen if all(cf(d) in active for f in _QT6 for v in (gseq(e, f),) for d in ((v,) if is_text(v) else v))]
        if len(keep) == len(chosen): return keep
        chosen = keep
def _eligible(entry, selected, ctx, *, _memo=None):  # _memo: one audit's quarantine inventory, install-receipt hashes and keep_disabled globs
    if entry.get("keep_disabled"): return "keep_disabled"
    if "q" not in (m := {} if _memo is None else _memo):
        try: m["q"] = modops.load_json(qp) if (qp := Path(ctx.profile_dir) / "modops-quarantine.json").is_file() else {}
        except (OSError, ValueError, TypeError): m["q"] = None
        m["hashes"], m["globs"] = {}, tuple(cf(r.get("mod_glob", "")) for r in ctx.rules.get("keep_disabled", ()) if is_dict(r) and r.get("mod_glob"))
    if not is_dict(q := m["q"]): return "quarantine inventory unverified"
    if (name := text_of(entry.get("name"))) in q:
        try:
            if name not in m["hashes"]: m["hashes"][name] = __import__("modops_autogen").quarantine_digest(Path(ctx.mo2) / "mods" / name)
            mod_dir = Path(ctx.mo2) / "mods" / name
            if m["hashes"][name] == q[name] or (not q[name] and not any((mod_dir / r).is_file() for r in _QT10)): return "quarantined by startup isolation"
        except (OSError, ValueError, TypeError): return "quarantine inventory unverified"
    if not selected_entry(entry, {}, selected): return "above selected size"
    if entry.get("enabled") is False: return "disabled"
    if any(fnmatch.fnmatch(cf(entry["name"]), g) for g in m["globs"]): return "keep_disabled by policy"
    return None
def _game_master_present(ctx, name, *, _memo=None):
    if (files := (_memo or {}).get("gdata")) is None:
        try: files = frozenset(f.name.casefold() for f in g.iterdir() if f.is_file()) if (game := getattr(ctx, "game", None)) and (g := Path(game) / "Data").is_dir() else frozenset()
        except OSError: files = frozenset()
        if _memo is not None: _memo["gdata"] = files
    return name.casefold() in files
def _dlc_master(ctx, requirement):
    text = " ".join(text_of(requirement.get(k)) for k in _QT9).casefold()
    return next((m for m in modops.BASE_MASTERS if m.casefold() in text or m[:-4].casefold() in text), None)
def _find_header(ctx, entry, plugin, *, _memo=None):
    folder = Path(ctx.mo2) / "mods" / entry["name"]
    dirs = {} if _memo is None else _memo.setdefault("dirs", {})
    if (key := cf(folder)) not in dirs:
        try: dirs[key] = {f.name.casefold(): f for f in reversed(list(folder.iterdir())) if f.is_file() and not f.is_symlink()} if folder.is_dir() and not folder.is_symlink() else None
        except OSError: dirs[key] = None
    return (dirs[key] or {}).get(plugin.casefold())
_MASTERS_CACHE = {}
def _verified_masters(path):
    from modops_conflicts import read_tes4
    st = (p := Path(path)).stat()
    if (hit := _MASTERS_CACHE.get(key := (str(p), st.st_mtime_ns, st.st_size))) is not None: return list(hit)
    with p.open("rb") as stream:
        hdr = stream.read(24)
        if len(hdr) != 24 or hdr[:4] != b"TES4": raise ValueError("not an SSE TES4 header")
        if (length := int.from_bytes(hdr[4:8], "little")) > 8 * 1024 * 1024 or st.st_size < length + 24: raise ValueError("TES4 header size is unverified")
        masters = read_tes4(stream, st.st_size)["masters"]
    if time.time_ns() - st.st_mtime_ns > 2_000_000_000:
        if len(_MASTERS_CACHE) >= 8192: _MASTERS_CACHE.clear()
        _MASTERS_CACHE[key] = tuple(masters)
    return masters
def _disabled_plugin_names(entry):
    vals = gseq(entry, "disabled_plugins")
    return {cf(v) for v in ((vals,) if is_text(vals) else vals)}
def _installed_master_index(ctx, entries, selected, *, _memo=None):
    index = {}
    for entry in entries:
        if not isinstance(entry, dict) or _eligible(entry, selected, ctx, _memo=_memo) is not None or not _is_real_dir(folder := Path(ctx.mo2) / "mods" / str(entry["name"])): continue
        try:
            disabled = _disabled_plugin_names(entry)
            for f in folder.iterdir():
                if f.suffix.casefold() in _QT8 and f.is_file() and not f.is_symlink() and f.name.casefold() not in disabled:
                    index.setdefault(f.name.casefold(), []).append((entry, f))
        except OSError: continue
    return index
def _generated_output(entry):
    name = cfo(entry.get("name"))
    return entry.get("kind") == "generated" or name.startswith(_GEN_PREFIXES)
def _master_providers(entries, plugin, selected, ctx, *, consumer=None, installed=None, _memo=None):
    p_key = cf(plugin)
    c_key = cfo(consumer)
    it = ((e for e, _ in installed.get(p_key, ())) if installed is not None else (e for e in entries if isinstance(e, dict) and p_key not in _disabled_plugin_names(e) and any(str(n).casefold() == p_key for n in e.get("plugins", ()))))
    cands = []
    for idx, e in enumerate(it):
        if cf(e.get("name", "")) == c_key or _eligible(e, selected, ctx, _memo=_memo) is not None: continue
        nm = cf(e["name"])
        cands.append((e.get("kind") == "translation" or nm.startswith("cht -") or any(k in nm for k in _QT7), idx, e))
    return [item for _, _, item in sorted(cands, key=lambda r: (r[0], r[1]))]
def _alias_name_matches(value, canonical):
    v = cfo(value).strip()
    c = cfo(canonical).strip()
    return bool(v and c) and (v == c or (v.startswith(c + " ") and bool(_QR101.match(v[len(c) + 1:]))))
def _declared_group_member(entry, group):
    mids = {str(m) for m in group.get("modids", ()) if is_int(m) or (is_text(m) and m.isascii() and m.isdecimal())}
    return str(entry.get("modid")) in mids or any(_alias_name_matches(entry.get("name"), n) for n in group.get("mod_names", ()) if is_text(n))
def _requirement_in_group(modid, label, group):
    return (modid is not None and any(str(modid) == str(m) for m in group.get("modids", ()))) or any(_alias_name_matches(label, n) for n in group.get("mod_names", ()) if isinstance(n, str))
def _different_runtime(label): return bool(_VR_LE_RE.search(text_of(label)))
def _reason(detail, state, *, evidence, action, reason=None, name=None, modid=None):
    detail.append({"name": name, "modid": modid, "state": state, "evidence": evidence, "action": action, "reason": reason})
def _warning_reasons(rows):
    reqs = (req for rec in rows.values() for req in rec.get("requirements", ()) if req.get("state") == "REVIEW")
    return dict(sorted(collections.Counter(str(req.get("reason") or "unknown") for req in reqs).items()))
def _new_report_row(name): return {"name": name, "state": "SATISFIED", "requirements": [], "evidence": [], "action": "KEEP"}
def _set_review(row, master, reason, *, evidence="GENERATED_TES4", action="REGENERATE"):
    if row["state"] == "SATISFIED": row["state"], row["action"] = _QT102
    _reason(row["requirements"], "REVIEW", evidence=evidence, action=action, name=str(master), reason=str(reason))
def audit(ctx, *, adapter=None, now=None, offline=False, persist=True, cache_only=False, full=False):
    adapter, instant, original = adapter or NexusGithubAdapter(), _time(now), modops.load_json(ctx.catalogue)
    if not is_dict(original) or not is_list(original.get("entries")): raise modops.ModopsError("invalid requirement audit catalogue")
    working, migration = copy.deepcopy(original), []
    for item in working["entries"]:
        if is_dict(item) and item.get("requirement_blocked"):
            if item.get("enabled") is False and not item.get("keep_disabled"):
                item["enabled"] = True
                migration.append(item["name"])
                print("[requirements] restored legacy requirement-blocked " + item["name"])
            item.pop("requirement_blocked", None)
    chosen, cache_path = selected_size(ctx, working), Path(ctx.profile_dir) / "modops-requirements-cache.json"
    previous = _loaded_cache(cache_path)
    go_cursor = _loaded_cursor(cache_path)
    full_cursor = _loaded_cursor(cache_path, field="full_cursor")
    cache_cursor = full_cursor if full else go_cursor
    next_cursor, cache = cache_cursor, dict(previous)
    metadata_cache, report_rows, memo, stack, qm = {}, {}, {}, [], {}
    auto_added, reenables, blocked_names, deferred_names = [], [], set(), set()
    fetched = cache_hits = failed_calls = total_satisfied = 0
    evidence_pending, parent_requirements, fetch_failures = [], {}, {}
    call_budget, time_budget = _QT103 if full else _budgets(ctx)
    started, exhausted = time.monotonic(), False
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
        mid, fid, ver = entry["modid"], entry.get("fileid"), text_of(entry.get("version"))
        if exact_file:
            keys = [_meta_cache_key(mid, fid), _legacy_cache_key(mid, fid, ver)] if fid is not None else []
        elif meta:
            keys = ([_meta_cache_key(mid, fid)] if fid is not None else []) + [_meta_cache_key(mid), _legacy_cache_key(mid, fid, ver)]
        else:
            keys = [_cache_key(mid), _legacy_cache_key(mid, fid, ver), json.dumps([mid], ensure_ascii=False, separators=_QT100)]
        stale = None
        for k in keys:
            if not (is_dict(item := cache.get(k)) and is_dict(data := item.get("data"))): continue
            if meta and not is_list(data.get("files")): continue
            if exact_file and data.get("contents") is None and not data.get("contents_checked"): continue
            fresh = False
            try:
                obs_t = dt.datetime.fromisoformat(item["checked_utc"].replace("Z", "+00:00"))
                if obs_t.tzinfo is not None:
                    neg = data.get("requirements_unverified") or (exact_file and data.get("contents") is None)
                    ttl = NEGATIVE_TTL if neg else CACHE_TTL
                    fresh = dt.timedelta(0) <= instant - obs_t.astimezone(dt.timezone.utc) <= ttl
            except (TypeError, KeyError, ValueError): pass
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
        mods_root = Path(ctx.mo2) / "mods"
        for e in working["entries"]:
            if (not is_dict(e) or e.get("kind") != "nexus" or not is_int(e.get("modid"))
                    or not e.get("enabled", True) or not selected_entry(e, working, chosen)): continue
            mod_entries.setdefault(e["modid"], []).append(e)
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
                    refresh[:] = [x for x in refresh if x["modid"] != e["modid"]]
                    priority.append(e)
        width = w if is_int(w := getattr(adapter, "requirements_batch_size", 1)) and 1 <= w <= 25 else 1
        if priority:
            rot = cache_cursor % len(priority)
            priority = priority[rot:] + priority[:rot]
        elif refresh:
            rot = cache_cursor % len(refresh)
            refresh = refresh[rot:] + refresh[:rot]
        waiting, stopped, processed = priority + refresh, False, 0
        def save(e, val):
            val, k = val if is_dict(val) else {"requirements_unverified": True, "requirements": []}, entry_key(e)
            obs = sorted({(x.get("fileid"), text_of(x.get("version"))) for x in mod_entries.get(e["modid"], (e,))}, key=str)
            parent_requirements[k] = val
            cache[k] = {"checked_utc": instant.isoformat(), "data": val, "obs": [list(p) for p in obs]}
        def fetch_batch(batch):
            nonlocal fetched, failed_calls, stopped, processed
            if stopped or not batch: return
            unique = list(dict.fromkeys(e["modid"] for e in batch))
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
                if not is_dict(res): raise ValueError("requirements batch returned no mapping")
            except Exception as exc:
                failed_calls += 1
                if _transport_failure(exc):
                    stopped = True
                    for e in batch: fetch_failures[e["modid"]] = type(exc).__name__
                    return
                if len(unique) == 1:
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
            by_name.setdefault(cf(e.get("name", "")), e)
            if is_int(e.get("modid")): by_mid.setdefault(e["modid"], e)
    index_name(working["entries"])
    lookup_name, lookup_mid = lambda nm: by_name.get(nm.casefold()), lambda m: by_mid.get(m) if is_int(m) else None
    soft_entries, soft_ids, soft_names, soft_alias_ids = [], {}, {}, {}
    def index_soft(e):
        if not is_dict(e) or _eligible(e, chosen, ctx, _memo=qm) is not None or e in soft_entries: return
        soft_entries.append(e)
        soft_names.setdefault(cfo(e.get("name")).strip(), e)
        if is_int(mid := e.get("modid")) and mid > 0: soft_ids.setdefault(mid, e)
        for aid, names in _NEXUS_ALIASES.items():
            if any(_alias_name_matches(e.get("name"), a) for a in names): soft_alias_ids.setdefault(aid, e)
        declared = gseq(e, "aliases")
        for alias in ([declared] if isinstance(declared, (str, int)) else declared):
            if (k := requirement_modid({"modId": alias})) is not None: soft_alias_ids.setdefault(k, e)
            elif is_text(alias): soft_names.setdefault(alias.casefold().strip(), e)
        for alias in e.get("nexus_alias_modids", ()) or ():
            if is_int(alias) and alias > 0: soft_alias_ids.setdefault(alias, e)
    for initial in working["entries"]: index_soft(initial)
    def soft_provider(req_id, label):
        if req_id is not None and req_id in soft_ids: return soft_ids[req_id], "CATALOGUE_MODID"
        if (e := soft_names.get(cf(label).strip())) is not None: return e, "CATALOGUE_NAME"
        if req_id is not None and req_id in soft_alias_ids: return soft_alias_ids[req_id], "CATALOGUE_ALIAS"
        for g in list(_KNOWN_ALTERNATIVES) + [r for r in ctx.rules.get("exclusive_groups", ()) if is_dict(r)]:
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
            if not is_dict(info := adapter.metadata(item)): raise ValueError("metadata response not an object")
        except Exception as exc:
            failed_calls += 1
            fetch_failures[str(key)] = type(exc).__name__
            return stale_ok
        fetched += cost
        if key is not None: metadata_cache[key], cache[key] = info, {"checked_utc": instant.isoformat(), "data": info}
        return info
    def _attach_contents(first, parsed, identity):
        nonlocal fetched, failed_calls
        if first.get("contents") is not None or identity.get("fileid") is None: return first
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
        mods_root = Path(ctx.mo2) / "mods"
        cand_mids = []
        seen_c = set()
        for e in working["entries"]:
            if (not is_dict(e) or e.get("kind") != "nexus" or not is_int(e.get("modid"))
                    or not e.get("enabled", True) or not selected_entry(e, working, chosen)): continue
            nm = text_of(e.get("name"))
            if _is_real_dir(mods_root / nm) or e.get("patch_for") or "patch hub" in nm.casefold() or "patch page" in nm.casefold(): continue
            info = parent_requirements.get(entry_key(e)) or cached_value(e)[0]
            if not is_dict(info) or info.get("requirements_unverified") or not is_list(reqs := info.get("requirements")): continue
            soft_cnt = sum(is_dict(r) and not (r.get("externalRequirement") and _dlc_master(ctx, r)) for r in reqs)
            if soft_cnt > 5: continue
            for req in reqs:
                if not is_dict(req) or (req.get("externalRequirement") and _dlc_master(ctx, req)): continue
                rid = requirement_modid(req)
                lbl = str(req.get("modName") or req.get("name") or req.get("dlcName") or req.get("url") or "")
                if rid is None or rid == 30379 or rid in seen_c or _different_runtime(lbl): continue
                if soft_provider(rid, lbl)[0] is not None or lookup_mid(rid) is not None or lookup_name(lbl) is not None: continue
                probe = {"kind": "nexus", "modid": rid}
                d, fr = cached_value(probe, meta=True)
                if fr and is_list((d or {}).get("files")): continue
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
    report = lambda e: report_rows.setdefault(cf(e["name"]), _new_report_row(str(e["name"])))
    def block(entry, reason):
        rec = report(entry)
        rec["state"], rec["action"] = _QT106
        if reason not in rec.setdefault("blocking", []): rec["blocking"].append(reason)
        blocked_names.add(cf(entry["name"]))
        return False
    def hold(entry, reason):
        rec = report(entry)
        if rec["state"] != "BLOCKED": rec["state"], rec["action"] = _QT107
        rec.setdefault("evidence", []).append("METADATA_FAILURE: " + reason)
        deferred_names.add(cf(entry["name"]))
        return False
    def warn(entry, label, modid, reason, *, evidence="NEXUS_API", action="WARN"):
        _set_review(report(entry), label, reason, evidence=evidence, action=action)
        if modid is not None: report(entry)["requirements"][-1]["modid"] = modid
        return True
    def reenable(entry, parent):
        if entry.get("enabled", True): return True
        if entry.get("keep_installed") is True or _eligible(entry, chosen, ctx, _memo=qm) not in _QT108: return False
        if is_int(entry.get("modid")) and entry["modid"] > 0:
            _, present = add._exclusive(working, ctx.rules, entry["modid"], name=text_of(entry.get("name")), category=gstr(entry, "category"))
            if present or add.exclusive_conflicts(ctx.rules, [*(r for r in working["entries"] if r is not entry), {**entry, "enabled": True}]): return False
        entry["enabled"] = True
        index_soft(entry)
        for plugin, providers in _installed_master_index(ctx, [entry], chosen, _memo=qm).items(): installed_masters.setdefault(plugin, []).extend(providers)
        reenables.append({"name": entry["name"], "required_by": parent})
        print(f"[requirements] re-enabled owner-disabled prerequisite {entry['name']} for {parent}")
        return True
    def candidate(parsed, parent, depth):
        key = ("staged", parsed["kind"], parsed.get("modid") if parsed["kind"] == "nexus" else parsed["repo"].casefold())
        if key in stack: return _QT109
        if depth > MAX_DEPTH: return _QT110
        if parsed["kind"] == "github" and not parsed.get("tag"): return _QT111
        try:
            if (first := metadata(parsed)) is None: return _QT112
            if parsed["kind"] == "nexus":
                cf, msg = add.choose_file(first.get("files", ()), parsed.get("fileid"))
                if cf is None: return None, "Nexus requirement file ambiguous: " + ", ".join(msg)
                identity = dict(parsed, fileid=cf["fileId"], version=str(cf.get("version") or first.get("version") or ""))
                info = _attach_contents(first, parsed, identity)
                if info is None: return _QT112
                name, version = str(info.get("name") or f"Nexus {parsed['modid']}"), str(cf.get("version") or info.get("version") or "")
            else:
                info, identity = first, dict(parsed, version=text_of(first.get("version")))
                name, version = str(info.get("name") or parsed["repo"]), identity["version"]
            if version and version not in name: name += " " + version
            if lookup_name(name) is not None: return None, "duplicate requirement mod name " + name
            stub = {"name": name, "kind": parsed["kind"], "requires": [], "plugins": [], "tier": chosen, "enabled": True, "version": version, **({"modid": parsed["modid"], "fileid": identity["fileid"]} if parsed["kind"] == "nexus" else {"repo": parsed["repo"], "tag": parsed.get("tag")})}
            if not walk(stub, depth, supplied_info=info): return None, f"nested requirement of {name} is not accepted"
            url = f"https://www.nexusmods.com/skyrimspecialedition/mods/{parsed['modid']}" if parsed["kind"] == "nexus" else f"https://github.com/{parsed['repo']}/releases/tag/{parsed['tag']}"
            row = add.screen_one(url, working, ctx=ctx, rules=ctx.rules, file_id=identity["fileid"], nexus=lambda _id: info) if parsed["kind"] == "nexus" else add.screen_one(url, working, ctx=ctx, rules=ctx.rules, github=lambda *_: info)
            if row["verdict"] != "ACCEPT": return None, f"screened {row['verdict']}: " + "; ".join(row.get("blocking") or row.get("reasons") or [])
            accepted = add._selected_entry(row)
            if accepted["name"] != name: return _QT113
            accepted["requires"] = [r for r in accepted.get("requires", []) if r in stub.get("requires", [])]
            if chosen == SMOKE: return _QT114
            accepted.update({"tier": chosen, "enabled": True, "why": "auto-added requirement of " + parent, "auto_requirement_of": [parent]})
            proposal, _, _, _ = modops.grow_plan(working, {"entries": [accepted]}, ctx=ctx)
            if lookup_name(name) is not None: return _QT115
            inserted = next((e for e in proposal["entries"] if e["name"].casefold() == name.casefold()), None)
            if inserted is None or inserted.get("tier", chosen) > chosen: return _QT116
            working["entries"].append(inserted)
            index_name([inserted])
            index_soft(inserted)
            auto_added.append({"name": name, "required_by": parent, "kind": parsed["kind"], "modid": parsed.get("modid"), "source": url})
            return inserted, None
        except Exception as exc: return None, f"METADATA_FAILURE: {type(exc).__name__}: {exc}"
    def walk(entry, depth, supplied_info=None):
        nonlocal total_satisfied
        name, staged = str(entry["name"]), supplied_info is not None
        key = ("staged", entry.get("kind"), entry.get("modid") if entry.get("kind") == "nexus" else str(entry.get("repo") or "").casefold()) if staged else ("catalogue", name.casefold())
        if key in stack: return not staged
        if staged and depth > MAX_DEPTH: return False
        if key in memo: return memo[key]
        stack.append(key)
        detail, accepted, parent_inst, soft_cnt = report(entry), True, (Path(ctx.mo2) / "mods" / name).is_dir(), 0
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
                    if existing["name"].casefold() != name.casefold() and walk(existing, depth):
                        if source != "TES4_HEADER" and existing["name"] not in entry.setdefault("requires", []): entry["requires"].append(existing["name"])
                        if isinstance(existing.get("auto_requirement_of"), list) and name not in existing["auto_requirement_of"]: existing["auto_requirement_of"].append(name)
                        return sat(source, "CATALOGUE", existing["name"], req_id)
                    blocked = "dependency unavailable or cyclic"
                return fail_req("METADATA_FAILURE" if existing["name"].casefold() in deferred_names else "UNRESOLVABLE", source, "SKIP_THIS_RUN", description, req_id, blocked)
            if provider is None: return fail_req("UNRESOLVABLE", source, "BLOCK", description, req_id, "no approved source adapter or catalogue provider")
            resolved, failure = candidate(provider, name, depth + 1)
            if resolved is None: return fail_req("METADATA_FAILURE" if str(failure).startswith("METADATA_FAILURE") else "UNRESOLVABLE", source, "SKIP_THIS_RUN", description, req_id, failure)
            if resolved["name"] not in entry.setdefault("requires", []): entry["requires"].append(resolved["name"])
            _reason(detail["requirements"], "RESOLVABLE", evidence=source, action="AUTO_ADDED", name=resolved["name"], modid=req_id)
            return True
        def soft_need(req, label):
            req_id = requirement_modid(req)
            existing, ev = soft_provider(req_id, label)
            if existing is not None:
                if not parent_inst and is_list(p := existing.get("auto_requirement_of")) and name not in p: p.append(name)
                return sat("NEXUS_API", ev, existing["name"], req_id)
            if req_id == 30379:
                root = ga(ctx, "game")
                return sat("NEXUS_API", "GAME_ROOT_SKSE", "SKSE64", req_id) if root and (Path(root) / "skse64_loader.exe").is_file() else warn(entry, label, req_id, "SKSE64 game-root installation not verified")
            if _different_runtime(label): return warn(entry, label, req_id, "other-runtime (VR/LE) declaration is not an AE prerequisite")
            if parent_inst or bool(entry.get("patch_for")) or soft_cnt > 5 or "patch hub" in name.casefold() or "patch page" in name.casefold():
                return warn(entry, label, req_id, f"suggested {label} (Nexus {req_id if req_id is not None else 'unverified'})" + ("; installed parent, REVIEW only" if parent_inst else "; patch hub, REVIEW only"))
            if (unavail := (lookup_mid(req_id) if req_id is not None else None) or lookup_name(label)) is not None:
                return warn(entry, label, req_id, "catalogue provider ineligible: " + str(_eligible(unavail, chosen, ctx, _memo=qm) or "unverified"))
            try: parsed = adapter.resolve(req)
            except Exception as exc: return warn(entry, label, req_id, "source resolution failed: " + type(exc).__name__)
            if parsed is None: return warn(entry, label, req_id, "no approved source adapter or catalogue provider")
            result, failure = candidate(parsed, name, depth + 1)
            if result is None: return warn(entry, label, req_id, failure)
            if not parent_inst and result["name"] not in entry.setdefault("requires", []): entry["requires"].append(result["name"])
            _reason(detail["requirements"], "RESOLVABLE", evidence="NEXUS_API", action="AUTO_ADDED", name=result["name"], modid=req_id)
            return True
        try:
            for req in (curated := list(entry.get("requires") or [])):
                if lookup_name(str(req)) is None: fail_req("UNRESOLVABLE", "CURATED", "BLOCK", str(req), None, "named catalogue requirement missing")
                else: need(None, source="CURATED", description=str(req))
            if entry.get("kind") == "nexus" and is_int(entry.get("modid")):
                try: info = supplied_info if supplied_info is not None else parent_requirements.get(entry_key(entry)) or cached_value(entry)[0]
                except Exception as exc: info, fetch_failures[entry["modid"]] = None, type(exc).__name__
                if not is_dict(info) or info.get("requirements_unverified") or not is_list(info.get("requirements")):
                    detail["evidence"].append("METADATA_FAILURE")
                    if curated: detail["evidence"].append("curated requires fallback")
                    elif parent_inst: detail["state"], detail["action"] = _QT117
                    else: fail_req("METADATA_FAILURE", "NEXUS_API", "SKIP_THIS_RUN", name, None, "requirements metadata unavailable")
                else:
                    detail["evidence"].append("NEXUS_API")
                    soft_cnt = sum(is_dict(r) and not (r.get("externalRequirement") and _dlc_master(ctx, r)) for r in info["requirements"])
                    for req in info["requirements"]:
                        if not is_dict(req):
                            warn(entry, "malformed requirement row", None, "malformed author-declared Nexus requirement")
                            continue
                        label = str(req.get("modName") or req.get("name") or req.get("dlcName") or req.get("url") or "unknown")
                        if req.get("externalRequirement") and (master := _dlc_master(ctx, req)):
                            sat("DLC", "GAME_DATA", master) if _game_master_present(ctx, master, _memo=qm) else fail_req("UNRESOLVABLE", "DLC", "BLOCK", master, None, "missing required DLC master")
                        else: soft_need(req, label)
            disabled_p = _disabled_plugin_names(entry)
            for plugin in entry.get("plugins") or []:
                if cf(plugin) in disabled_p: continue
                if (file := _find_header(ctx, entry, str(plugin), _memo=qm)) is None:
                    evidence_pending.append({"mod": name, "plugin": plugin, "state": "PENDING_ARCHIVE"})
                    if _generated_output(entry): warn(entry, str(plugin), None, "regenerate: generated output plugin not installed", evidence="GENERATED_TES4", action="REGENERATE")
                    continue
                try: masters = _verified_masters(file)
                except (OSError, ValueError) as exc:
                    if _generated_output(entry): warn(entry, str(plugin), None, f"regenerate: generated TES4 header unavailable: {exc}", evidence="GENERATED_TES4", action="REGENERATE")
                    else: fail_req("METADATA_FAILURE" if isinstance(exc, OSError) else "UNRESOLVABLE", "TES4_HEADER", "SKIP_THIS_RUN", plugin, None, f"unverified master header: {exc}")
                    continue
                for master in masters:
                    if _game_master_present(ctx, master, _memo=qm): sat("TES4_HEADER", "GAME_DATA", master)
                    elif any(owner["name"].casefold() == name.casefold() for owner, _ in installed_masters.get(str(master).casefold(), ())): sat("TES4_HEADER", "INSTALLED_SELF", master)
                    elif (provs := _master_providers(working["entries"], master, chosen, ctx, consumer=name, installed=installed_masters, _memo=qm)): sat("TES4_HEADER", "INSTALLED_OWNER", provs[0]["name"])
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
        for row in [e for e in list(working["entries"]) if is_dict(e) and e.get("enabled", True) and selected_entry(e, working, chosen)]: walk(row, 0)
    finally: _tier_memo(saved_tm)
    while True:
        active = {e["name"].casefold() for e in working["entries"] if isinstance(e, dict) and e.get("enabled", True) and selected_entry(e, working, chosen) and e["name"].casefold() not in blocked_names | deferred_names}
        new_blocked = [(r, m) for r in working["entries"] if isinstance(r, dict) and r.get("enabled", True) and selected_entry(r, working, chosen) and r["name"].casefold() not in blocked_names | deferred_names and (m := [n for k in ("requires", "patch_for") for n in r.get(k, ()) if n.casefold() not in active])]
        if not new_blocked: break
        for r, missing in new_blocked:
            hold(r, "dependent requirements unavailable: " + ", ".join(missing)) if any(str(n).casefold() in deferred_names for n in missing) else block(r, "dependency cascade: " + ", ".join(missing))
    is_needed = lambda key, sp=(): any(isinstance(r, dict) and r.get("enabled", True) and r["name"].casefold() not in blocked_names | deferred_names and r["name"].casefold() != key and (r["name"].casefold() in sp or any(str(q).casefold() == key for q in r.get("requires", ()))) for r in working["entries"])
    for item in reversed(list(auto_added)):
        key = item["name"].casefold()
        if is_needed(key, {cf(p) for p in (lookup_name(item["name"]) or {}).get("auto_requirement_of", ())}): continue
        working["entries"] = [r for r in working["entries"] if not (is_dict(r) and r["name"].casefold() == key)]
        by_name.clear(), by_mid.clear(), index_name(working["entries"])
        auto_added.remove(item)
        if key in report_rows: report_rows[key]["state"], report_rows[key]["action"] = _QT118
    for item in list(reenables):
        if not is_needed(item["name"].casefold()):
            if (restored := lookup_name(item["name"])) is not None: restored["enabled"] = False
            reenables.remove(item)
    orig_by_name = {i["name"].casefold(): i for i in original["entries"] if is_dict(i) and is_text(i.get("name"))}
    for row in working["entries"]:
        if is_dict(row) and row["name"].casefold() in blocked_names | deferred_names and (old := orig_by_name.get(row["name"].casefold())) is not None:
            row["requires"] = copy.deepcopy(old["requires"]) if "requires" in old else row.pop("requires", None) or []
            if "requires" not in old: row.pop("requires", None)
    vals = report_rows.values()
    output = {"schema": SCHEMA, "audited_utc": instant.isoformat(), "size": chosen, "parents": [report_rows[k] for k in sorted(report_rows)], "summary": {"satisfied": total_satisfied, "auto_added": len(auto_added), "waiting_for_download": sum(not (Path(ctx.mo2) / "mods" / i["name"]).is_dir() for i in auto_added), "blocked": sum(r["state"] == "BLOCKED" for r in vals), "unverified_this_run": sum(r["state"] == "REQUIREMENTS_UNVERIFIED_THIS_RUN" for r in vals),
                          "warned": sum(r["state"] == "REVIEW" for r in vals), "keep_last_good": sum(r.get("action") == "KEEP_LAST_GOOD" for r in vals), "reenabled": len(reenables)}, "auto_added": auto_added, "reenabled": reenables, "warning_reasons": _warning_reasons(report_rows), "metadata_failures": failed_calls, "call_budget": call_budget, "time_budget_seconds": time_budget, "budget_exhausted": exhausted, "legacy_restored": migration, "pending_master_evidence": evidence_pending, "cached": cache_hits, "fetched": fetched, "offline": offline, "full_audit": full}
    cache_doc = {"schema": CACHE_SCHEMA, "items": cache, "cursor": go_cursor if full else next_cursor, "full_cursor": next_cursor if full else full_cursor}
    cache_dirty = cache != previous or next_cursor != cache_cursor
    if persist and not offline:
        mkdirs(Path(ctx.profile_dir))
        if working != original: output["catalogue_backup"] = _backup_catalogue(ctx, working)
        if cache_dirty or not cache_path.is_file(): modops.write_json(cache_path, cache_doc)
        modops.write_json(Path(ctx.profile_dir) / "modops-requirements.json", output)
    elif cache_only and not offline and cache_dirty:
        mkdirs(Path(ctx.profile_dir))
        modops.write_json(cache_path, cache_doc)
    selected = modops.read_catalogue(ctx) if persist and not offline else [dict(r) for r in working["entries"] if isinstance(r, dict) and r.get("enabled", True) and selected_entry(r, working, chosen)]
    return curated_only(ctx, [r for r in selected if r["name"].casefold() not in blocked_names | deferred_names]), output
def audit_installed_masters(ctx, entries, report):
    chosen = selected_size(ctx, copy.deepcopy(modops.load_json(ctx.catalogue)))
    qm = {}
    rows, disabled, master_groups, gen_masters = {r["name"].casefold(): r for r in report["parents"]}, set(), {}, {}
    installed = _installed_master_index(ctx, entries, chosen, _memo=qm)
    by_owner = {}
    for providers in installed.values():
        for owner, f in providers: by_owner.setdefault(owner["name"].casefold(), []).append(f)
    for entry in entries:
        name = entry["name"]
        item = rows.setdefault(name.casefold(), _new_report_row(name))
        deployed = by_owner.get(name.casefold(), ())
        dp = _disabled_plugin_names(entry)
        dnames = {f.name.casefold() for f in deployed}
        for plugin in entry.get("plugins") or []:
            if cf(plugin) not in dp and cf(plugin) not in dnames:
                item.setdefault("evidence", []).append(f"TES4_HEADER_PENDING_OR_NOT_INSTALLED: {plugin}")
                if _generated_output(entry): _set_review(item, plugin, "regenerate: generated output plugin not installed")
        for path in deployed:
            try: masters = _verified_masters(path)
            except (OSError, ValueError) as exc:
                masters = []
                if _generated_output(entry): _set_review(item, path.name, f"regenerate: generated TES4 header unavailable: {exc}")
                else:
                    _reason(item["requirements"], "UNRESOLVABLE", evidence="TES4_HEADER", action="BLOCK", name=path.name, reason=f"unverified master header: {exc}")
                    disabled.add(name.casefold())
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
                            verified.add(prov["name"].casefold())
                        except (OSError, ValueError): pass
                if verified:
                    if _generated_output(entry): gen_masters.setdefault(name.casefold(), []).append((master, verified))
                    else: master_groups.setdefault(name.casefold(), []).append(verified)
                    _reason(item["requirements"], "SATISFIED", evidence="INSTALLED_TES4", action="ENABLED_MOD", name=master)
                    report["summary"]["satisfied"] += 1
                elif _generated_output(entry): _set_review(item, master, f"regenerate: missing generated-output master {master}")
                else:
                    disabled.add(name.casefold())
                    _reason(item["requirements"], "UNRESOLVABLE", evidence="INSTALLED_TES4", action="BLOCK", name=master, reason="required master has no verified enabled provider" if cands else "missing master with no enabled provider")
    while True:
        active = {e["name"].casefold() for e in entries} - disabled
        cascade = {e["name"].casefold() for e in entries if any(str(d).casefold() not in active for f in ("requires", "patch_for") for d in e.get(f, ())) or any(not (o & active) for o in master_groups.get(e["name"].casefold(), ()))} - disabled
        if not cascade: break
        for nm in cascade: _reason(rows[nm]["requirements"], "UNRESOLVABLE", evidence="CATALOGUE", action="BLOCK", name=rows[nm]["name"], reason="dependency was blocked after archive inspection")
        disabled.update(cascade)
    final_active = {e["name"].casefold() for e in entries} - disabled
    for nm, pairs in gen_masters.items():
        if nm in disabled: continue
        for master, provs in pairs:
            if not (provs & final_active): _set_review(rows[nm], master, f"regenerate: generated-output master blocked ({master})")
    for nm in disabled: rows[nm]["state"], rows[nm]["action"] = _QT106
    report["summary"]["blocked"] = sum(r["state"] == "BLOCKED" for r in rows.values())
    report["summary"]["warned"] = sum(r["state"] == "REVIEW" for r in rows.values())
    report["warning_reasons"], report["parents"], report["installed_master_checked"] = _warning_reasons(rows), [rows[k] for k in sorted(rows)], True
    modops.write_json(Path(ctx.profile_dir) / "modops-requirements.json", report)
    return curated_only(ctx, [r for r in entries if r["name"].casefold() not in disabled])
def _version_identity(name): return _QR119.sub("", cf(name).strip())
def _installed_requirement_evidence(ctx, entries, pending=frozenset()):
    root, folders, receipt_by_modid = Path(ctx.mo2) / "mods", {}, {}
    if root.is_dir():
        for folder in root.iterdir():
            if not _is_real_dir(folder): continue
            name = folder.name.casefold()
            folders[name] = folder
            if (rec := folder / ".modops-install.json").is_file() and not rec.is_symlink():
                if isinstance((ev := read_json_or(rec, None)), dict) and type(ev.get("modid")) is int and ev["modid"] > 0: receipt_by_modid.setdefault(ev["modid"], []).append((name, ev.get("fileid")))
    modlist = Path(ctx.profile_dir) / "modlist.txt"
    active = {l[1:].strip().casefold() for l in modlist.read_text(encoding="utf-8-sig").splitlines() if l.startswith("+") and l[1:].strip()} if modlist.is_file() else set()
    by_name = {e["name"].casefold(): e for e in entries}
    full = [i for i in read_json_or(ctx.catalogue, {}).get("entries", []) if is_dict(i) and is_text(i.get("name"))]
    full.extend(e for e in entries if e not in full)
    def available(req):
        key = cf(req)
        aliases = {key}
        if (target := by_name.get(key)) is not None and is_int(target.get("modid")) and target["modid"] > 0:
            mid = target["modid"]
            aliases.update(i["name"].casefold() for i in full if is_int(i.get("modid")) and i["modid"] == mid)
            aliases.update(nm for nm, _ in receipt_by_modid.get(mid, ()))
        if aliases & pending: return True
        vkeys = {_version_identity(n) for n in aliases}
        return any(n in folders or n in active for n in aliases) or any(_version_identity(n) in vkeys for n in folders.keys() | active)
    return folders, active, available
def deactivate_waiting_parents(ctx, entries, *, dry_run=False, pending_providers=frozenset()):
    by_name = {cf(r["name"]): r for r in entries}
    folders, active, available = _installed_requirement_evidence(ctx, entries, frozenset(cf(n) for n in pending_providers))
    if not (waiting := {n for n, e in by_name.items() if n in active and n in folders and any(not available(r) for r in e.get("requires", ()))}): return []
    depends_on = {}
    master_groups = {}
    plugin_owners = {}
    for name, entry in by_name.items():
        if name not in active: continue
        depends_on[name] = {cf(r) for k in _QT6 for r in entry.get(k, ())}
        dp = _disabled_plugin_names(entry)
        for p in entry.get("plugins", ()):
            if cf(p) not in dp: plugin_owners.setdefault(cf(p), set()).add(name)
    for name, entry in by_name.items():
        if name in active:
            for plugin in entry.get("plugins", ()):
                if (file := _find_header(ctx, entry, str(plugin))) is None: continue
                try: masters = _verified_masters(file)
                except (OSError, ValueError) as exc:
                    print(f"[requirements] BLOCKED unsafe deactivation: TES4 master inventory unverified for {entry['name']}")
                    raise modops.ModopsError(f"waiting-parent safety: TES4 master inventory unverified: {exc}") from exc
                for master in masters:
                    if (other := plugin_owners.get(cf(master), set()) - {name}): master_groups.setdefault(name, []).append(other)
    affected = set(waiting)
    while len(affected) <= 25:
        nxt = affected | {n for n, deps in depends_on.items() if n in active and (deps & affected or any(o <= affected for o in master_groups.get(n, ())))}
        if nxt == affected: break
        affected = nxt
    base_cf = {v.casefold() for v in modops.BASE_MASTERS}
    protected = {e["name"].casefold() for e in entries if e.get("protected") or e.get("protected_framework") or e.get("protected_master") or any(str(p).casefold() in base_cf for p in e.get("plugins", ())) or e["name"].casefold() in ("skyrim", "skse scripts")}
    if len(affected) > 25 or affected & protected:
        reason = "more than 25 active mods" if len(affected) > 25 else "protected framework/master " + ", ".join(by_name[k]["name"] for k in sorted(affected & protected))
        print("[requirements] BLOCKED unsafe waiting-parent deactivation: " + reason)
        err = modops.ModopsError("waiting-parent safety: " + reason)
        err.affected = frozenset(affected)
        raise err
    plugins = {cf(p) for k in affected for p in by_name[k].get("plugins", ()) if not (plugin_owners.get(cf(p), set()) & (active - affected))}
    original = {}
    modified = {}
    for fname in _QT5:
        if not (path := Path(ctx.profile_dir) / fname).is_file(): continue
        original[fname] = content = path.read_text("utf-8-sig")
        lines = content.splitlines(keepends=True)
        for i, line in enumerate(lines):
            cl = line.lstrip("\ufeff")
            pfx = line[:len(line) - len(cl)]
            if fname == "modlist.txt" and cl.startswith("+") and cl[1:].strip().casefold() in affected: lines[i] = pfx + "-" + cl[1:]
            elif fname == "plugins.txt" and cl.startswith("*") and cl[1:].strip().casefold() in plugins: lines[i] = pfx + cl[1:]
        modified[fname] = "".join(lines)
    if dry_run: return [by_name[k]["name"] for k in sorted(affected)]
    changed = [n for n in modified if modified[n] != original[n]]
    applied = []
    try:
        for n in changed:
            modops.write_text(Path(ctx.profile_dir) / n, modified[n])
            applied.append(n)
    except Exception:
        for n in reversed(applied): modops.write_text(Path(ctx.profile_dir) / n, original[n])
        raise
    if changed: print("[requirements] deactivated absent-provider chain: " + ", ".join(by_name[k]["name"] for k in sorted(affected)))
    return [by_name[k]["name"] for k in sorted(affected)]
def print_summary(report): return "[requirements] satisfied {satisfied}, auto-added {auto_added} (waiting for download {waiting_for_download}), blocked {blocked}".format(**report["summary"])
def _file_names(values): return sorted({str(v).replace("\\", "/").rsplit("/", 1)[-1].casefold() for v in values or ()})
def _repo_key(url):
    return (m := re.fullmatch(r"(?:(?:https?://)?(?:www\.)?github\.com/)?([\w-]+/[\w.-]+?)(?:\.git)?(?:[/?#].*)?", str(url or "").strip(), re.I)) and m.group(1).casefold()
def match_installed_mod(registry, *, modid=None, fileid=None, repo=None, plugins=(), dlls=(), sha256=None, name=None, **_other_fields):
    key, want = lambda v: cfo(v), {"plugins": set(_file_names(plugins)), "dlls": set(_file_names(dlls))}
    mid, rp, sha, nm = key(modid), _repo_key(repo), key(sha256), key(name)
    same = lambda r, k, v: bool(v) and key(r.get(k)) == v
    clash = lambda r: any(v and r.get(k) and not same(r, k, v) for k, v in (("modid", mid), ("repo", rp)))
    # at least half of the joint set: a merged overlay repeating one plugin is another mod
    alike = lambda r: r.get("category") not in _OVERLAYS and any(2 * len(w & (h := set(r.get(k, ())))) >= len(w | h) > 0 for k, w in want.items())
    for hit in (lambda r: same(r, "modid", mid), lambda r: same(r, "repo", rp), lambda r: same(r, "archive_sha256", sha),
                lambda r: not clash(r) and alike(r), lambda r: not clash(r) and same(r, "folder", nm)):
        if rows := [r for r in registry.get("mods", ()) if hit(r)]:
            return max(rows, key=lambda r: (same(r, "fileid", key(fileid)), sum(len(w & set(r.get(k, ()))) for k, w in want.items()), same(r, "folder", nm), r.get("enabled") is True))
def build_installed_registry(mo2_dir, profile_dir, entries=(), *, write=True):
    from modops_sort import entry_category
    root = Path(mo2_dir) / "mods"
    key = lambda v: cf(v)
    mods = []
    on = {key(ln[1:].strip()): ln[0] == "+" for ln in read_modlist_lines(profile_dir)}
    dirs = {key(d.name): d for d in (sorted(root.iterdir()) if root.is_dir() else ()) if _is_real_dir(d) and not key(d.name).endswith("_separator")}
    named = {key(e["name"]): e for e in entries if is_dict(e) and e.get("name")}
    pair = lambda r: (str(r.get("modid")), str(r.get("fileid")))
    exact = {pair(e): e for e in reversed(named.values()) if e.get("modid") and e.get("fileid")}
    lost = {"mods": [{**e, "folder": e["name"], "repo": _repo_key(e.get("repo") or e.get("url")), "archive_sha256": e.get("sha256"),
                      **{k: _file_names(e.get(k)) for k in _QT4}} for n, e in named.items() if n not in dirs]}
    for n, d in dirs.items():
        ini = rtext(q, "utf-8-sig") if (q := d / "meta.ini").is_file() and not q.is_symlink() else ""
        meta = {k.lower(): v.strip(' \t"') for k, v in _QR121.findall(ini)[::-1]}
        rec = next((r for f in _QT3 if is_dict(r := read_json_or(d / f))), {})
        files = lambda p, *ext: _file_names(q.name for q in p.iterdir() if q.suffix.casefold() in ext and q.is_file())
        row = {"plugins": files(d, ".esp", ".esm", ".esl"), "dlls": files(s, ".dll") if _is_real_dir(d / "SKSE") and _is_real_dir(s := d / "SKSE" / "Plugins") else []}
        first = lambda k, *src: next((v for s in src if (v := s.get(k)) and str(v) not in _QT2), None)
        ids = {"modid": first("modid", meta, rec), "fileid": first("fileid", meta, rec), "repo": first("url", meta) or first("repo", rec), "sha256": rec.get("archive_sha256") or rec.get("sha256")}
        seen = row if entry_category({"name": d.name}) not in _OVERLAYS else {}  # an overlay repeats its parent's plugin names
        e = named.get(n)
        if not e or pair(e) != pair(ids): e = exact.get(pair(ids)) or e or named.get(key((match_installed_mod(lost, **ids, **seen, name=rec.get("name")) or {}).get("folder")), {})
        row |= {k: first(k, meta, rec, e) for k in _QT1} | {"folder": d.name, "catalogue_name": e.get("name")}
        row |= {k: int(row[k]) if str(row[k]).isdecimal() else None for k in _QT0}
        mods.append({**row, "repo": next(filter(None, map(_repo_key, (ids["repo"], e.get("repo"), row["url"]))), None), "archive_sha256": (sha := ids["sha256"] or e.get("sha256")),
                     "archive_md5": rec.get("archive_md5") or (e.get("md5") if sha == e.get("sha256") else None),
                     "category": e.get("category") or entry_category({"name": d.name, "kind": e.get("kind")}), "enabled": on.get(n, False) if on else None})
    if write: write_json(Path(profile_dir) / INSTALLED_REGISTRY, {"schema": REGISTRY_SCHEMA, "mods": mods})
    return {"schema": REGISTRY_SCHEMA, "mods": mods}
