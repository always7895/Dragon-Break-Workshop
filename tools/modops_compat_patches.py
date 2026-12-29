import os, re, struct, time, zlib
from pathlib import Path
import modops_bashtags as B
from modops_bashtags import UNKNOWN
from modops_conflicts import is_master_plugin
from modops_vfs_engine import _tes4, ordered_mods
from modops_shared import (
    _E_OVS, _E_OVZ, _unverified, active_plugins_list, add_s, arb_p, as_dict, atomic_replace_bytes, cf, cf_end, cfin,
    cfk, cfne, cfnin, enc_u, g0, g2, ga, gb, gcf, gd, geq, gfl, gin, gl, glist, gmap, gne, gno, gnum, gok, gs, gs_s,
    gseq, gstr, gt, gt1, is_dict, is_int, is_list, is_text, isd, isf, j0, j1, jc, jn, leq, lge, lgt, load_consts, m2,
    mk, mp, ncf, ng, nis, nrx, nsw, nv, og, pmap, push, rbytes, read_json_dict, read_json_or, rtext, scan_tree,
    sha256_bytes, sk, sl, slcf, sub2, text_of, uniq, upd_k, veq, vgt, vi, vin, vl, vne, vnin, vno, vok, vs, vt,
    write_json,
)
from os.path import splitext as _pext
from re import I as _RI
load_consts(globals(), "compat_patches_rx")
def _is_patcher_advisory(row, owner_name=""):
    text = text_of(row.get("text"))
    urls = gseq(row, "urls")
    if _PATCHER_ADVISORY.search(text): return True
    if any(geq(u, "nexus_mod_id", 164) for u in urls) and _SCRIPT_HINT.search(text): return True
    return bool(_RUNTIME_PATCHER.search(text_of(owner_name)) and _SCRIPT_HINT.search(text))
def _cond_clauses(condition):
    pos, neg, nfiles, stack, flip = [], [], [], [], False
    for m in _ACTIVE.finditer(condition or ""):
        tok = m[0].lower()
        if m[1]:
            flip = not flip
        elif tok in _QT15:
            flip = False
        elif tok == "(":
            stack.append(flip)
            flip = False
        elif tok == ")":
            flip = False
            if stack: stack.pop()
        elif (pl := m[2]):
            (neg if (sum(stack) + flip) % 2 else pos).append(pl)
            flip = False
        elif (fp := m[3]):
            negated = bool((sum(stack) + flip) % 2)
            if "/" not in fp and _QR100.search(fp) and (B.is_regex_name(fp) or "\\" not in fp):
                (neg if negated else pos).append(fp)
            elif negated:
                nfiles.append(fp if B.is_regex_name(fp) else slcf(fp))
            flip = False
    return pos, neg, nfiles
def pe_version(path):
    from modops_vfs_engine import dll_file_version
    try: return dll_file_version(Path(path)) or None
    except OSError: return
def pe_product_version(path):
    try:
        if (path := Path(path)).stat().st_size <= 128 * 1024 * 1024 and (at := (data := path.read_bytes()).find(key := "ProductVersion".encode("utf-16-le") + b"\0\0")) >= 0:
            pos = at + len(key)
            while pos < len(data) and veq(data, pos, 0) and pos - at - len(key) < 4: pos += 1
            end = pos
            while end + 1 < len(data) and data[end:end + 2] != b"\0\0" and end - pos < 128: end += 2
            if _QR101.fullmatch(text := data[pos:end].decode("utf-16-le", "ignore").strip()): return _QR102.sub(".", text)
    except OSError: return
    return pe_version(path)
def make_versions(visible, facts, game_root):
    def real_path(path):
        norm = sl(str(path))
        if norm.startswith("../"): return Path(game_root, norm[3:]) if game_root else None
        if facts is None: return
        facts.files(norm)
        return Path(found) if (found := og(facts.index, norm.casefold())) else None
    def exe_for(path):
        norm = sl(str(path))
        return real if cf_end(norm, _EXE_SUFFIX) and (real := real_path(norm)) is not None and isf(real) else None
    def versions(path):
        if (item := visible.get(cf(path))) is not None:
            try: return B.description_version(item["path"]) or ""
            except _E_OVZ: return
        return pe_version(real) if (real := exe_for(path)) else None
    return versions, (lambda path: pe_product_version(real) if (real := exe_for(path)) else None)
def make_context(order, visible, facts, game_root):
    def is_master(name): return bool(is_master_plugin(name, item["path"])) if (item := visible.get(cf(name))) else False
    versions, product_versions = make_versions(visible, facts, game_root)
    return B.ConditionContext(active=order, files=facts.files if facts else None, list_dir=facts.list_dir if facts else None, checksums=facts.checksums if facts else None, is_master=is_master, versions=versions, product_versions=product_versions)
def is_overlay(entry): return gin(entry, "kind", _QT14) or bool(_OVERLAY.search(str(gs(entry, "name"))))
def catalogue_index(catalogue):
    entries = [e for e in gl(catalogue or {}, "entries") if is_dict(e)]
    by_plugin = {}
    by_modid = {}
    for entry in sk(entries, lambda e: (is_overlay(e), gne(e, "kind", "nexus"))):
        if is_overlay(entry): continue
        if (modid := entry.get("modid")) and isinstance(modid, int) and modid > 0: by_modid.setdefault(modid, gs(entry, "name"))
        for plugin in list(glist(entry, "plugins")) + [i if is_text(i) else gs(i or {}, "name") for i in (glist(entry, "archive_plugin_inventory"))]:
            if plugin: by_plugin.setdefault(cf(plugin), entry)
    return by_plugin, by_modid
def _classify(text):
    if any(text.startswith(s) for s in _SKIP_TEXT): return
    return "OBSOLETE" if _OBSOLETE.search(text) else "INCOMPATIBLE" if _INCOMPATIBLE.search(text) else "PATCH_AVAILABLE" if _PATCHISH.search(text) else None
def _state_name(state): return "UNKNOWN" if state is UNKNOWN else ("TRUE" if state else "FALSE")
def _squash(text): return _QR103.sub(" ", text).strip()
def _tally(rows, field):
    out = {}
    for row in rows: out[row[field]] = g0(out, row[field]) + 1
    return dict(sorted(out.items()))
def _masters(path):
    try: return list(_tes4(path)["masters"])
    except _E_OVS: return []
def _shares_stem(name, trigger):
    if _MAIN_HINT.search(name): return False
    a = _QR104.sub("", cf(name))
    b = _QR104.sub("", cf(trigger))
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return n >= 8 and (n >= len(a) or n == len(b) or not a[n - 1].isalnum() or not a[n].isalnum())
def _patch_names(condition, text, urls, by_plugin, by_name, trigger=""):
    link_ids, (pos, negated, _) = {u["nexus_mod_id"] for u in urls if u.get("nexus_mod_id")}, _cond_clauses(condition)
    t_init = j0((w[0] for w in _TOKEN.findall(_QR104.sub("", cf(trigger)))))
    pos_toks = {t for p in pos for t in _tokens(p)} | {t for b in _QR105.findall(text) for t in _tokens(b)}
    def _matches(n, owner):
        stem = _QR104.sub("", n.casefold())
        return (leq({x.casefold() for x in negated}, 1) or _looks_like_patch(n, owner) or stem in text.casefold()
                or _shares_stem(n, trigger) or (lge(t_init, 2) and re.match(rf"{re.escape(t_init)}[-_ ]", stem))
                or bool(pos_toks and (_tokens(stem) & pos_toks)) or (owner and link_ids and gin(owner, "modid", link_ids)))
    return uniq((n for n in negated if _matches(n, by_plugin.get(n.casefold()))))
def _looks_like_patch(name, owner): return bool(_QR106.search(name) or (owner and (owner.get("patch_for") or geq(owner, "category", "patch"))))
def _target_gone(catalogue, enabled_mods):
    if enabled_mods is None: return []
    enabled = {cf(m) for m in enabled_mods}
    out = []
    for entry in gl(catalogue or {}, "entries"):
        if not is_dict(entry): continue
        _c0 = entry.get("patch_for")
        targets = [_c0] if is_text(_c0) else _c0
        if targets and gcf(entry, "name") in enabled and not any(cf(t) in enabled for t in targets):
            out.append(mk('plugin mod reason text action', gs(entry, "name"), entry.get("name"), "TARGET_NOT_ENABLED", "patch_for " + jc(map(str,
                    targets)), "REMOVE_REVIEW"))
    return out
def _candidates(rows, by_plugin, by_modid, active_keys, cover=None):
    out, seen, (cov_plugin, cov_modid) = [], set(), cover or (by_plugin, by_modid)
    for row in rows:
        if vne(row, "class", "PATCH_AVAILABLE"): continue
        patch_names = [p for p in row["patch_plugins"] if cfnin(p, active_keys)]
        if row["patch_plugins"] and not patch_names: continue
        nexus = [u for u in row["urls"] if u["nexus_mod_id"] and veq(u, "nexus_game", "skyrimspecialedition") and vne(u, "nexus_mod_id", 164)]
        modid = None
        source = None
        if nexus:
            ae = [u for u in nexus if _QR107.search(row["text"][max(0, (idx := row["text"].find(u["url"])) - 40):idx + vl(u, "url") + 20])]
            modid = (ae[0] if ae else nexus[0])["nexus_mod_id"]
            source = "masterlist"
        elif (owner := by_plugin.get(cfk(row, "plugin"))) and isinstance(owner.get("modid"), int) and vgt(owner, "modid", 0) and _QR108.search(row["text"]):
            modid = owner["modid"]
            source = "catalogue:" + gs_s(owner, "name")
        in_cat = sorted({cov_plugin[p.casefold()].get("name") for p in patch_names if cfin(p,
                cov_plugin)} | ({cov_modid[modid]} if modid and source == "masterlist" and not patch_names and cov_modid.get(modid) else set()))
        key = (tuple(p.casefold() for p in patch_names), modid, cfk(row, "plugin"), row["text"])
        if key in seen: continue
        seen.add(key)
        pf = next((names for g in (row["target_plugins"],
            [row["plugin"]]) if (names := uniq((o["name"] for p in g if (o := by_plugin.get(p.casefold())) and o.get("name"))))), [])
        mo = {}
        for p in (row["plugin"], *row["target_plugins"]): mo.setdefault(p, g2(by_plugin, p.casefold(), "name"))
        trig_owner = g2(by_plugin, cfk(row, "plugin"), "name") or row.get("mod") or ""
        if in_cat: status = "COVERED_BY_CATALOGUE"
        elif _is_patcher_advisory(row, trig_owner): status = "PATCHER_ADVISORY"
        else: status = "NEEDS_FILE" if modid and (patch_names or row.get("patch_files")) else ("MASTERLIST_URL_ONLY" if modid else "MASTERLIST_TEXT_ONLY")
        out.append(mk(
                'id trigger_plugin target_plugins patch_plugins patch_files state nexus_modid modid_source nexus_url file_hint file_id '
                    'file_name file_check url_text catalogue_entries status patch_for master_owners masterlist_text',
                        sha256_bytes(enc_u(repr(key)))[:12], row["plugin"], row["target_plugins"], patch_names, glist(row, "patch_files"),
                        row["state"], modid, source, NEXUS_MOD_URL.format(modid) if modid else None, patch_names[0] if patch_names else None, None,
                        None, None, [u["url"] for u in row["urls"]], in_cat, status, pf, mo, row["text"]))
    return out
def build_report(masterlist, order, visible, ctx, catalogue=None, enabled_mods=None):
    by_plugin, by_modid = catalogue_index(catalogue)
    active_keys, rows, unknown_rows, removals, seen_pairs, unknown_total = {cf(n) for n in order}, [], [], [], set(), 0
    by_name = {gcf(e, "name"): e for e in gl(catalogue or {}, "entries") if is_dict(e)}
    def provider(name): return g2(visible, cf(name), "provider")
    def note_unknown(plugin, kind, label, cond):
        nonlocal unknown_total
        unknown_total += 1
        unknown_rows.append(mk('plugin kind label condition', plugin, kind, label, cond))
    for name in order:
        shown = provider(name)
        owner = (by_name.get(cf(shown)) if shown else None) or by_plugin.get(cf(name))
        shown = shown or og(owner, "name")
        for entry in masterlist.entries_for(name):
            for tag in entry.tags:
                if B.evaluate(tag.condition, ctx) is UNKNOWN: note_unknown(name, "tag", tag.name, tag.condition)
            for msg in entry.messages:
                if (st := B.evaluate(msg.condition, ctx)) is False: continue
                text = _squash(msg.text)
                if st is UNKNOWN: note_unknown(name, "message", text[:120], msg.condition)
                if (cls := _classify(text)) is None or (k := (name.casefold(), cls, text, msg.condition or "")) in seen_pairs: continue
                seen_pairs.add(k)
                cond = msg.condition or ""
                urls = B.message_urls(msg.text)
                pos_pl, _, neg_files = _cond_clauses(cond)
                rows.append(mk('plugin mod class state kind text condition target_plugins patch_plugins patch_files urls', name, shown, cls,
                        _state_name(st), msg.kind, text, cond, pos_pl, _patch_names(cond, text, urls, by_plugin, by_name, name), neg_files, urls))
                if cls == "OBSOLETE" and st is True: removals.append(mk('plugin mod reason text action', name, shown, "MASTERLIST_OBSOLETE", text,
                        "REMOVE_REVIEW"))
            for kind, items in (("inc", entry.inc), ("req", entry.req)):
                for item in items:
                    _c0 = item["condition"]
                    if (st := B.evaluate(_c0, ctx)) is UNKNOWN: note_unknown(name, kind, item["name"], _c0)
                    elif st is not False and ((kind == "inc") == (cfin(item["name"], active_keys) or ctx.exists(item["name"]) is True)):
                        if kind == "inc": rows.append(
                                mk('plugin mod class state kind text condition target_plugins patch_plugins urls incompatible_with both_active display',
                                        name, shown, "INCOMPATIBLE", "TRUE", "inc", f"{name} is incompatible with {item['name']}", _c0 or "", [
                                                ], [], [], item["name"], cfin(item["name"], active_keys), item["display"]))
                        else:
                            _c1 = item['name']
                            rows.append(mk('plugin mod class state kind text condition target_plugins patch_plugins urls display', name, shown,
                                    "MISSING_REQUIREMENT", "TRUE", "req", f"{name} requires {_c1}", _c0 or "", [], [_c1], [], item["display"]))
                            if _looks_like_patch(name,
                                    owner): removals.append(mk('plugin mod reason text action', name, shown, "REQUIREMENT_MISSING", f"requires {_c1}",
                                            "REMOVE_REVIEW"))
    def _cond_hit(cond):
        c = cond.casefold()
        return (any(t in c for t in _QT300)
                or any(ch in c for ch in "\\*+?[]^$|") or any(ak in c for ak in active_keys))
    ml_entries = [
        entry for entry in masterlist.plugins
        if B.is_regex_name(entry.name) or ncf(entry) in active_keys
        or any(msg.condition and _cond_hit(msg.condition) for msg in entry.messages)
    ]
    patch_set = {
        n.casefold() for entry in ml_entries for msg in entry.messages
        if msg.condition and _classify(sq := _squash(msg.text)) == "PATCH_AVAILABLE"
        for n in _patch_names(msg.condition, sq, B.message_urls(msg.text), by_plugin, by_name, entry.name)
    }
    for name in order:
        item = visible.get(cf(name))
        owner = by_name.get(cf(provider(name))) or by_plugin.get(cf(name))
        if item is not None and (cfin(name, patch_set) or _looks_like_patch(name, owner)):
            for master in _masters(item["path"]):
                if cfnin(master,
                        active_keys): removals.append(mk('plugin mod reason master text action', name, provider(name) or og(owner, "name"),
                                "MASTER_INACTIVE", master, f"master {master} is not active", "REMOVE_REVIEW"))
    removals = list({(cfk(r, "plugin"), r["reason"]): r for r in reversed(removals + _target_gone(catalogue, enabled_mods))}.values())[::-1]
    candidates = _candidates(rows, by_plugin, by_modid, active_keys,
        None if enabled_mods is None else catalogue_index({"entries": [e for e in gl(catalogue or {},
                "entries") if is_dict(e) and e.get("enabled") is not False and e.get("profile_disabled") is not True]}))
    return mk('schema masterlist_sha256 active_plugins counts rows candidates removals unknown', SCHEMA, ga(masterlist, "sha256"), len(order),
            mk('by_class by_state removals candidates unknown', _tally(rows, "class"), _tally(rows, "state"), len(removals), len(candidates),
                    unknown_total), rows, candidates, removals, unknown_rows)
def _tokens(text): return {t for t in _TOKEN.findall(cf(text)) if t not in _NOISE}
def _name_score(name, hints):
    compact = j0((_QR109.sub("", h.casefold()) for h in hints))
    return sum(len(w) for w in _tokens(name) if lge(w, 3) and w in compact)
def _plugin_hit(have, hints):
    for h in hints:
        if B.is_regex_name(h):
            try:
                if any(re.fullmatch(h, p, _RI) for p in have): return True
            except re.error: continue
        elif cfin(h, have): return True
    return False
def choose_patch_file(modid, hints, files, contents, *, limit=20, local=(), file_hints=(), extra_hints=(), drop_tokens=()):  # local: this page's files already on disk
    import modops_add
    f_wanted = [h if B.is_regex_name(h) else slcf(h).strip("/") for h in file_hints if h]
    drop = {t.casefold() for t in drop_tokens}
    score_hints = [w for s in [*hints, *(Path(h).name for h in f_wanted if not B.is_regex_name(h)), *extra_hints] for w in _tokens(s) if w not in drop] or list(hints)
    rows = sk((f for f in files or [] if is_dict(f) and is_int(f.get("fileId")) and str(gs(f, "category")).upper() not in _OLD),
            lambda f: (vnin(f, "fileId", local), -_name_score(gs(f, "name"), score_hints), -int(gnum(f, "date"))))
    known_any = False
    tried = rows[:limit]
    for row in tried:
        if (idx := contents(modid, row["fileId"])) is None: continue
        known_any = True
        if hints and _plugin_hit({p.casefold() for p in modops_add.manifest_paths(idx)["plugins"]}, hints): return row, "MATCH"
        if f_wanted:
            paths = [sl(str(x.get("filePath") or x.get("fileName") or x.get("path") if is_dict(x) else x)) for x in idx]
            for w in f_wanted:
                if B.is_regex_name(w):
                    try:
                        if any(re.search(w, p, _RI) for p in paths): return row, "MATCH"
                    except re.error: continue
                elif any(w in p.casefold() for p in paths): return row, "MATCH"
    return (tried[0], "NAME_ONLY") if (not known_any and tried and _name_score(gs(tried[0], "name"), score_hints)) else _QT110
def _fetch_contents(fn, modid, fileid):
    try: return fn(modid, fileid, raise_on_api_error=True)
    except TypeError: return fn(modid, fileid)
def _file_rows(modid):
    import modops, modops_sources
    try: return glist(modops_sources._batch_mod_files([modid], query_fn=modops.nexus_query, files_fn=None, calls=[0], cap=1), modid)
    except modops.ModopsError as exc:
        if "rate limited" not in cf(exc): raise
        import modops_nexus_api as nx
        if (sec := nx.read_credential()) is None: raise
        try:
            with sec: data = nx._get('games/{}/mods/{}/files.json'.format(nx.GAME, modid), sec, breaker=nx.Breaker(cap=5))
        except nx.NexusApiError as nerr: raise modops.ModopsError(str(nerr)) from nerr
        return [
            mk('fileId name version category date sizeInBytes',
                f["file_id"], f.get("name") or f.get("file_name") or "", text_of(f.get("version")), text_of(f.get("category_name")).upper(),
                int(gnum(f, "uploaded_timestamp")), int(gnum(f, "size_in_bytes")) or None,
            )
            for f in gseq(data or {}, "files") if is_dict(f) and isinstance(f.get("file_id"), int)
        ]
def _file_fields(modid, row, check): return mk('file_id file_name file_check status size_bytes file_version file_category nexus_url', row["fileId"],
        str(gstr(row,
                "name")), check, "PENDING_OWNER_CLICK", row.get("sizeInBytes"), row.get("version"), row.get("category"), NEXUS_MOD_URL.format(
                        modid) + "?tab=files&file_id=" + vs(row, "fileId"))
def _local(report, modid): return {f for m, f in gt(report, "on_disk") if m == modid}
def resolve_files(report, *, files=None, contents=None):
    import modops, modops_add, modops_sources
    default_files = files is None
    default_contents = contents is None
    files, contents, cache = files or _file_rows, contents or modops_add.nexus_file_contents, {}
    if default_files:
        mids = uniq((
            it["nexus_modid"] for it in report["candidates"]
            if veq(it, "status", "NEEDS_FILE") and _exact(it.get("nexus_modid"))
        ))
        _c0 = len(mids)
        if _c0 > 1:
            chunks = (_c0 + 34) // 35
            try:
                batched = modops_sources._batch_mod_files(
                    mids, query_fn=modops.nexus_query, files_fn=None, calls=[0], cap=chunks + min(_c0, chunks * 6)
                )
                cache.update({m: rows for m, rows in batched.items() if is_list(rows)})
            except (modops.ModopsError, RuntimeError, OSError, ValueError): pass
    for item in report["candidates"]:
        if vne(item, "status", "NEEDS_FILE"): continue
        modid = item["nexus_modid"]
        try:
            if modid not in cache: cache[modid] = files(modid)
            bold = _QR105.findall(text_of(item.get("masterlist_text")))
            drop = _tokens(gstr(item, "trigger_plugin")) if text_of(item.get("modid_source")).startswith("catalogue:") else ()
            pfiles = gseq(item, "patch_files")
            need_full = default_contents and any(not str(p).lower().endswith(modops_add.CONTENT_EXTENSIONS) for p in pfiles)
            raw_fn = modops_add.file_rows if need_full else contents
            row, check = choose_patch_file(modid, item["patch_plugins"], cache[modid],
                    ((lambda m, f, _fn=raw_fn: _fetch_contents(_fn, m, f)) if default_contents else raw_fn), local=_local(report,
                            modid), file_hints=pfiles, extra_hints=bold, drop_tokens=drop)
        except (modops.ModopsError, OSError, ValueError): row, check = _QT111
        item["file_check"] = check
        if row is not None: item.update(_file_fields(modid, row, check))
        elif check == "NO_MATCH": item["status"] = "CHECKED_NO_MATCH"
    report["counts"]["candidates_by_status"] = _tally(report["candidates"], "status")
    return report
def _hub_key(text): return frozenset(_tokens(str(text).replace("'", "")) - _EDITIONS)
def _hub_targets(order, by_plugin):  # {tokens: {owner: plugin}}: exact plugin tokens, camelCase split, clean mod name, or initials (RDO)
    from modops_sources import _VER, _spaced
    out = {}
    for plugin, name in ((p, vs(o, "name")) for p in order if (o := by_plugin.get(p.casefold())) and o.get("name")):
        stem = _QR104.sub("", plugin)
        initials = {j0((w[0] for w in _TOKEN.findall(stem.casefold())))} & {w for w in _TOKEN.findall(name.casefold()) if lgt(w, 2)}
        for key in {_hub_key(plugin), _hub_key(_spaced(stem)), _hub_key(_VER.sub("", name)), frozenset(initials)} - {frozenset()}:
            out.setdefault(key, {}).setdefault(name, plugin)
    return out
def _hub_owners(text, targets):  # every "A + B" segment needs one enabled owner, else None
    if "+" not in text and (hit := targets.get(_hub_key(text))): return hit if leq(hit, 1) else None
    found = [_hub_owners(p, targets) for p in parts] if lgt(parts := re.split(r"\+" if "+" in text else r"\s-\s|&|_", text), 1) else []
    return {k: v for f in found for k, v in f.items()} if found and all(found) else None
def _hub_match(plugin, names, targets):  # names: how this hub spells its own mod (the trigger, else the common prefix)
    parts = _QR112.split(re.sub(r"\.es[pml]$", "", plugin, flags=_RI))
    cut = next(((i, j) for key in filter(None, map(_hub_key, names)) for i in range(len(parts)) for j in range(i + 1,
            len(parts) + 1) if _hub_key(j1(parts[i:j])) == key), None)
    return _hub_owners(" - ".join(parts[:cut[0]] + parts[cut[1]:]), targets) if cut else None
def _hub_rows(hub, files, contents, cache, now, *, default_contents=False):  # raw file index per hub, so later runs re-match a new load order without the API
    old = row if is_dict(row := cache.get(_cache_key(hub))) and is_list(row.get("files")) else {}
    modid = hub["nexus_modid"]
    known = {r["fileId"]: r for r in gt(old, "files") if vok(r, "plugins")}
    if old and now - float(gnum(old, "at")) < (MATCH_SECONDS if leq(known, vl(old, "files")) else FILE_CACHE_MISS_SECONDS): return old
    fetch = (lambda m, f: _fetch_contents(contents, m, f)) if default_contents else contents
    try:
        raw = [f for f in files(modid) or () if is_dict(f) and _exact(f.get("fileId")) and str(gs(f, "category")).upper() in _HUB_CATEGORIES]
        raw.sort(key=lambda f: (str(gs(f, "category")).upper() != "MAIN", -vi(f, "fileId")))
        rows = [{**(known.get(f["fileId"]) or ({"plugins": man["plugins"] if man["known"] else None,
            "fomod": man["fomod"]} if (man := __import__("modops_add").manifest_paths(fetch(modid,
            f["fileId"]))) else {})), **{k: f.get(k) for k in _QT301}} for f in raw[:60]]
    except (__import__("modops").ModopsError, OSError, ValueError): return hub.update(file_check="API_UNAVAILABLE") or old
    return cache.update({_cache_key(hub): (new := {"check": "HUB", "files": rows, "at": now})}) or new
def _hub_pick(group, by_plugin, local=()):  # several editions of one patch: the downloaded one, else the catalogue's own edition; anything else stays URL-only
    own = {o: p for _, hits in group for m in hits.values() for o, p in m.items()}
    want = _EDITIONS & _tokens(j1(('{} {} {}'.format(o, e.get('version'), e.get('file_name')) for o, p in own.items() for e in [by_plugin[p.casefold()]])))
    tags = [_EDITIONS & _tokens(j1([vs(r, "name"), *r["plugins"]])) for r, _ in group]
    pick = ([g for g, t in zip(group, tags) if t == want] or [g for g, t in zip(group, tags) if not t]) if leq(want,
            1) else group if not want and not any(tags) else []
    pick = [g for g in group if vin(g[0], "fileId", local)][:1] or pick
    return [(*pick[0], own)] if leq(pick, 1) else []
def resolve_hub_files(report, order, by_plugin, files=None, contents=None, *, cache=None, now=0, rules=None, rejected=()):  # rejected: pages the catalogue already refused
    out, pins, targets, have = [], report.setdefault("needs_fomod_pin", []), _hub_targets(order, by_plugin), {p.casefold() for p in order} | set(by_plugin)
    default_contents = contents is None
    for hub in report["candidates"]:
        groups = {}
        modid = hub["nexus_modid"]
        any_hits = False
        found = _hub_rows(hub, files or _file_rows, contents or __import__("modops_add").nexus_file_contents, {} if cache is None else cache, now,
                default_contents=default_contents) if veq(hub, "status", "MASTERLIST_URL_ONLY") and _exact(modid) else {}
        found_files = gseq(found, "files")
        names = hub["trigger_plugin"], os.path.commonprefix(list(stems)).rpartition(" - ")[0] if lgt(stems := {p.casefold() for r in found_files
                for p in r["plugins"] or ()}, 1) else ""
        for row in found_files:
            if not (hits := {p: m for p in row["plugins"] or () if cfnin(p, have) and (m := _hub_match(p, names, targets))}): continue
            any_hits = True
            if needs_pin({"manifest": row, "entry": {"modid": modid, "fileid": row["fileId"]}}, rules): pins.append(mk('modid fileid name patches',
                modid, row["fileId"], text_of(row["name"]), sorted(hits),
            ))
            elif row["fomod"] or leq(hits, vl(row, "plugins")): push(groups, frozenset(o for m in hits.values() for o in m),
                    (row, hits))  # a loose archive installs every plugin, so each one needs its masters
        picked = [{**hub, **_file_fields(modid, row, "MATCH"), "id": sha256_bytes(f"{hub['id']}|{row['fileId']}".encode())[:12], "checked_at": found["at"], "patch_plugins": sorted(hits), "file_hint": min(hits), "target_plugins": sorted(own.values()), "patch_for": sorted(own), "master_owners": {**hub["master_owners"], **{p: o for o, p in own.items()}}} for g in groups.values() for row, hits, own in _hub_pick(g, by_plugin, _local(report, modid))]
        if picked: out += picked
        elif modid in rejected and vin(hub, "status", _QT13): continue
        elif (
            veq(hub, "status", "MASTERLIST_URL_ONLY") and ng(hub, "patch_plugins") and ng(hub, "patch_files")
            and found_files and gne(hub, "file_check", "API_UNAVAILABLE") and not any_hits
            and any(gok(r, "plugins") for r in found_files)
        ):
            out.append({**hub, "status": "HUB_CHECKED_NONE_NEEDED", "file_check": "HUB_NONE_NEEDED", "checked_at": found.get("at")})
        else: out.append(hub)
    report["candidates"] = out
    if is_dict(report.get("counts")): report["counts"].update(candidates=len(out), candidates_by_status=_tally(out, "status"))
    return report
def add_urls(report): return uniq((i["nexus_url"] for i in report["candidates"] if veq(i, "status", "PENDING_OWNER_CLICK") and i["file_id"]))
def screen_candidates(report, catalogue, *, screen, **kwargs): return screen(urls, catalogue, additional_file=True, **kwargs) if (urls := add_urls(report)) else []
def _items_for(report, modid, fileid=None):
    page = [i for i in report["candidates"] if veq(i, "nexus_modid", modid)]
    return page if fileid is None else [i for i in page if veq(i, "file_id", fileid)] or [i for i in page if vno(i, "file_id") and vnin(i, "status", _QT12)]
def patch_check(items, row):
    if not (hints := [p for item in items for p in item["patch_plugins"]]): return "NO_HINT"
    manifest = gmap(row, "manifest")
    return ("MATCH" if _plugin_hit({cf(p) for p in gl(manifest, "plugins")}, hints) else "MISMATCH") if manifest.get("known") else "UNVERIFIED"
def needs_pin(row, rules=None):
    entry = gmap(row, "entry")
    if not g2(row, "manifest", "fomod"): return False
    r = as_dict(rules)
    key = f"{entry.get('modid')}:{entry.get('fileid')}"
    locks = as_dict(gd(r, "fomod_locks"))
    return not (g2(r, "fomod_choices", key) or locks.get(key) or locks.get(entry.get("name")))
def prepare_rows(report, results, rules=None):
    out = []
    for row in results or []:
        if not is_dict(entry := row.get("entry")) or nis(entry.get("modid"), int):
            out.append(row)
            continue
        related, entry = _items_for(report, entry["modid"], entry.get("fileid")), dict(entry)
        if (pf := sorted({t for i in related for t in i["patch_for"]})): entry["patch_for"] = pf
        if ng(entry, "plugins") and (pp := sorted({p for i in related for p in gseq(i, "patch_plugins")})): entry["plugins"] = pp
        if (needs := [o for o in sorted({o for i in related for o in (gmap(i, "master_owners")).values() if o}) if o != entry.get("name")]):
            entry["requires"] = uniq([*gt(entry, "requires"), *needs])
        out.append({**row, "entry": entry, "patch_check": patch_check(related, row), "needs_pin": needs_pin(row, rules)})
    return out
def mismatches(report, results):
    return [mk('url modid fileid archive_plugins wanted',
        r.get("url"), sub2(r, "entry", "modid"), r["entry"].get("fileid"),
        g2(r, "manifest", "plugins", []),
        sorted({p for i in _items_for(report, sub2(r, "entry", "modid"),
        r["entry"].get("fileid")) for p in i["patch_plugins"]}),
    ) for r in prepare_rows(report, results) if geq(r, "patch_check", "MISMATCH")]
def _size_of(ctx, catalogue):
    try:
        from modops_size import selected_size
        return selected_size(ctx, catalogue)
    except Exception: return
def publish_candidates(ctx, catalogue, report, results, *, apply_fn=None, per_row_fallback=False):
    import modops_add
    prepared = prepare_rows(report, results, ga(ctx, "rules"))
    keys = [r["selection_key"] for r in modops_add.screened_rows(prepared) if r.get("selection_key") and gin(r, "verdict", ("ACCEPT",
        "REVIEW")) and isinstance(g2(r, "entry", "fileid"), int) and gne(r, "patch_check", "MISMATCH") and ng(r, "needs_pin")]
    pins = [{"modid": sub2(r, "entry", "modid"), "fileid": r["entry"].get("fileid"), "name": r["entry"].get("name")} for r in prepared if r.get("needs_pin")]
    pins = list({(p["modid"], p["fileid"]): p for p in [*pins, *gt(report, "needs_fomod_pin")]}.values())  # hub pins name their patches
    for r in prepared:
        if (entry := gmap(r, "entry")).get("modid"):
            for item in _items_for(report, entry.get("modid"), entry.get("fileid")):
                if veq(item, "file_id", entry.get("fileid")): item["patch_check"], item["needs_pin"] = r.get("patch_check"), gb(r, "needs_pin")
    if (downloads := ga(ctx, "downloads")) is not None:
        import modops_owner_click as owner_click
        owner_click.save_state(downloads, compat_candidates=report["candidates"], needs_fomod_pin=[p for p in pins if isinstance(p["fileid"], int)])
    applied = None
    refused = []
    if keys:
        import modops
        apply = apply_fn or modops_add.apply_selected
        try: applied = apply(ctx, catalogue, prepared, include_review=True, selected_keys=keys)
        except modops.ModopsError as exc:
            if not per_row_fallback or "owner-click page" in str(exc): raise
            done = []
            for key in keys:
                try: done += list(glist(apply(ctx, fresh := modops.load_json(ctx.catalogue), prepared, include_review=True, selected_keys=[key]) or {},
                    "applied"))
                except modops.ModopsError as one:
                    row = next((r for r in prepared if geq(r, "selection_key", key) or (r.get("entry") and modops_add.selection_key(r) == key)), None)
                    refused.append({"key": key, "reason": explain_refusal(one, gmap(row or {}, "entry"), fresh, _size_of(ctx, fresh))[:400]})
            applied = {"applied": done}
    return mk('selected applied mismatches needs_fomod_pin refused', keys, applied, mismatches(report, results), pins, refused)
FILE_CACHE = "modops-compat-file-cache.json"
FILE_CACHE_MISS_SECONDS = 24 * 3600
MATCH_SECONDS = 7 * 24 * 3600
_TRANSIENT = _QT115
def _cache_key(item):
    parts = [*sorted(p.casefold() for p in item["patch_plugins"]), *sorted(f"f:{p}" for p in gseq(item, "patch_files"))]
    return '{}|{}|'.format(item['nexus_modid'], cf(item['trigger_plugin'])) + "|".join(parts)
def _exact(value): return is_int(value) and value > 0
def _cache_match(row): return geq(row, "check", "MATCH") and _exact(row.get("file_id"))
def _cache_apply(report, cache, now, *, stale=False):  # stale: offline or rate limited, the last confirmed file and its time stand
    for item in report["candidates"]:
        if not (veq(item, "status", "NEEDS_FILE") or stale and vin(item, "file_check", _TRANSIENT)) or not is_dict(row := cache.get(_cache_key(item))): continue
        if gin(row, "check", ("HUB", *_TRANSIENT)): continue
        if _cache_match(row) and (stale or now - float(g0(row, "at") or 0) < MATCH_SECONDS):
            _c0 = row.get
            item.update(_file_fields(item["nexus_modid"], mk('fileId name sizeInBytes version category', row["file_id"], _c0("file_name"),
                    _c0("size_bytes"), _c0("file_version"), _c0("file_category")), "MATCH"), checked_at=_c0("at"))
        elif not stale and not _cache_match(row) and now - float(g0(row,
                "at") or 0) < FILE_CACHE_MISS_SECONDS: item["file_check"], item["cached_miss"] = row.get("check"), True
    return report
def _cache_store(report, cache, now, tried):
    for item in report["candidates"]:
        if vnin(item, "id", tried) or item.get("cached_miss") or gin(item, "file_check", _TRANSIENT) or ng(item, "file_check"): continue
        item["checked_at"], cache[_cache_key(item)] = now, {"check": item["file_check"], "at": now, **{k: item.get(k) for k in _QT11}}
    return cache
def _tier_text(catalogue, name):
    from modops_size import size_policy, tier_of
    if (e := next((e for e in gt(catalogue or {}, "entries") if is_dict(e) and gcf(e, "name") == cf(name)),
        None)) is None: return "not in the catalogue"
    try: return f"tier {tier_of(e, size_policy(catalogue))}"
    except Exception: return "tier unknown"
def not_selected_reason(item, selected, catalogue, size):
    parts = ["{} plugin {} is owned by '{}' ({}), not selected at size {}".format('trigger' if p == item['trigger_plugin'] else 'target', p, o,
            _tier_text(catalogue, o), size) for p, o in (gmap(item, "master_owners")).items() if o and cfnin(o, selected)]
    if (targets := item["patch_for"]) and not any(cfin(t, selected) for t in targets) and not parts:
        parts.append("patch target " + jc(("'{}' ({})".format(t, _tier_text(catalogue, t)) for t in targets)) + f" not selected at size {size}")
    return "; ".join(parts) or None
def explain_refusal(exc, entry, catalogue, size):
    if "require size" not in (text := str(exc)): return text
    from modops_size import size_policy, tier_of
    policy = size_policy(catalogue)
    high = []
    names = {gcf(e, "name"): e for e in gt(catalogue or {}, "entries") if is_dict(e)}
    for field in _QT10:
        for ref in gt(entry, field):
            try: tier = tier_of(owner, policy) if (owner := names.get(cf(ref))) else None
            except Exception: tier = None
            if tier is not None and size is not None and tier > size: high.append("{} '{}' is tier {}".format(field, ref, tier))
    return '{} ({})'.format(text,
            jc(high) if high else f'no requires/patch_for entry is above size {
                    size}; the tier came from the plugin capacity of this batch or the page’s own requirement list')
def adopt_repicks(ctx, cat):
    import modops, modops_add, modops_owner_click as oc, modops_sources as src
    done = []
    choices = gd(ga(ctx, "rules") or {}, "fomod_choices")
    for r in gseq(oc.load_state(ctx.downloads), "repicks"):
        path = src._dl_index(ctx)["by_id"].get((r["modid"], r["fileid"]))
        held = [e for e in cat["entries"] if (e.get("modid"), e.get("fileid")) == (r["modid"], r["old_fileid"]) and gt1(e, "enabled")]
        if not path or not held or any((e.get("modid"), e.get("fileid")) == (r["modid"], r["fileid"]) for e in cat["entries"]): continue
        row = held[0]
        if gno(r, "plugins"):  # Nexus had no file list yet: the archive itself tells
            try: r["plugins"] = modops_add.manifest_paths(modops_add.archive_rows(ctx, path))["plugins"]
            except (modops_add.Verdict, OSError, ValueError): continue
            if vne(r, "code", "ADDON_ONLY") and not {p.casefold() for e in held for p in gseq(e, "plugins")} <= {p.casefold() for p in r["plugins"]}: continue
        meta = mk('file_name file_version version archive',
            r["file_name"], text_of(r.get("file_version")), str(r.get("file_version") or row.get("version") or ""), path.name,
        )
        if veq(r, "code", "ADDON_ONLY"):
            _c0 = row['name']
            name = src._safe_name(f"{_c0} - {r['file_name']}", r["modid"], {cf(e.get("name")) for e in cat["entries"]})
            try: grown = modops.grow_plan(cat,
                    {"entries": [{**{k: row[k] for k in ("kind", "modid", "category", "tier") if k in row}, "name": name, "fileid": r["fileid"], **meta,
                            "plugins": r["plugins"], "requires": [
                                    ], "light": None, "cht": None, "runtime_evidence": "Nexus file list", "why": "missing base file of " + _c0}]}, ctx=ctx)[0]
            except modops.ModopsError as exc:
                print('[plan] base file {} not added: {}'.format(name, exc))
                continue
            cat["entries"] = [{**e, "requires": [*(gseq(e, "requires")),
                name]} if geq(e, "name", _c0) else e for e in grown["entries"]]  # the base loads first
        else:
            for row in held:  # a settings row can share the file
                modops._apply_variant_row(row, r["fileid"], meta, r["old_fileid"], choices)
                for k in _QT9: row.pop(k, None)
            held[0]["plugins"] = [*(gseq(held[0], "plugins")), *gt(r, "added")]
        done.append(r["name"])
    if done: modops._backup_write_catalogue(Path(ctx.catalogue), cat)
    return done
def adds_files(ctx, contents):
    from modops_add import DATA_PATH, overlaps
    names = {fid: [slcf(str(p.get("filePath") if is_dict(p) else p)) for p in paths] for fid,
        paths in contents.items() if paths is not None}
    files = {fid: {m[1] if (m := DATA_PATH.search(n)) else n for n in ns if DATA_PATH.search(n) or n.endswith(".bsa")} for fid, ns in names.items()}
    mods = ordered_mods(ctx.profile_dir) if isf(Path(ctx.profile_dir, "modlist.txt")) else ()
    seen = set().union(*overlaps(mp(ctx), mods, set().union(*files.values())).values())
    useful = set()
    for fid, own in files.items():
        if own - seen or nv(names, fid): useful.add(fid)
        seen |= own
    return useful
_CONFLICTS_MEMO = {}
def _conflicts_overrides(path):
    try: key = (os.path.abspath(path), (st := path.stat()).st_size, st.st_mtime_ns)
    except OSError: return ()
    if (hit := _CONFLICTS_MEMO.get(key)) is not None: return hit
    rows = [(cfk(r, "file"), r["winner"], vt(r, "losers")) for r in gseq(read_json_or(path) or {}, "file_overrides")]
    if lge(_CONFLICTS_MEMO, 4): _CONFLICTS_MEMO.clear()
    return _CONFLICTS_MEMO.setdefault(key, rows)
def _scan_mod_unused(root, mod, want_payload, doc_sfxs):
    folder = root / mod
    dlls = []
    bsas = []
    payload = []
    if not isd(folder): return mod, dlls, bsas, payload
    if not want_payload: return mod, [r for r, _ in scan_tree(folder / 'SKSE/Plugins', recurse=False) if r.endswith(".dll")], bsas, payload
    for rel, e in scan_tree(folder):
        lo = ncf(e)
        if "/" not in rel and lo.endswith(".bsa"): bsas.append(e.name)
        if rel.startswith("skse/plugins/") and rel.count("/") == 2 and lo.endswith(".dll"): dlls.append(lo)
        if lo != "meta.ini" and nsw(lo, ".modops") and vnin(_pext(lo), 1, doc_sfxs): payload.append(rel)
    return mod, dlls, bsas, payload
def unused_mods(ctx, cat):
    import modops, modops_add
    from collections import Counter
    root = mp(ctx)
    _c0 = ctx.profile_dir
    order = {m: i for i, m in enumerate(ordered_mods(_c0))}
    ours = {n for e in cat["entries"] if gin(e, "kind", _QT8) and (n := e.get("name")) in order and nrx(modops_add.CHINESE, n)}
    data = Path(ctx.game, "Data") if ga(ctx, "game") else root
    active = {p.casefold() for p in (*active_plugins_list(_c0), *(q.name for q in data.glob("*.es[mpl]")))}
    inis = jn((rtext(p, "utf-8-sig").casefold() for p in Path(_c0).glob("*.ini")))
    keyed = _QT7
    lost = {}
    by = {}
    out = mk('no_winning_file few_winning_textures archive_without_loader addon_without_base', [], [], [], [])
    doc_sfxs = modops.DOC_SUFFIXES
    for rel, winner, losers_all in _conflicts_overrides(Path(_c0, "modops-conflicts.json")):
        if not (group := ({winner, *losers_all} & ours)): continue
        *losers, top = sk(group, order.get)
        for m in losers:
            add_s(lost, m, rel)
            by.setdefault(m, Counter()).update([top])
    dlls = set()
    per_mod = {}
    for mod, mdlls, mbsas, mpay in pmap(lambda m: _scan_mod_unused(root, m, m in ours, doc_sfxs), order):
        dlls.update(mdlls)
        if mod in ours: per_mod[mod] = (mbsas, mpay)
    known = active | dlls
    for m in sorted(ours):
        mbsas, mpay = per_mod.get(m, _QT6)
        if m in lost:
            mine = set(mpay)
            imgs = {f for f in mine if f.endswith(".dds")}
            if (idle := not mine - lost[m]) or imgs and 5 * len(imgs - lost[m]) < len(imgs):
                out["no_winning_file" if idle else "few_winning_textures"].append({"mod": m, "beaten_by": [n for n, _ in by[m].most_common(3)]})
        for bn in mbsas:
            if not {_QR117.sub("", _pext(bn)[0].casefold()) + x for x in _QT5} & active and cfnin(bn, inis):
                out["archive_without_loader"].append({"mod": m, "archive": bn})
        keys = set()
        for f in mpay:
            if not (k := keyed.match(f)) or (key := k[1] or k[2] + ".dll") in known: break
            keys.add(key)
        else:
            if keys: out["addon_without_base"].append({"mod": m, "missing": sorted(keys)})
    return out
PAGES_PER_RUN = 350  # ten batched calls
def plan_review(ctx, entries):  # use better files that arrived, look for more, list mods that do nothing; finds are optional downloads
    import modops, modops_owner_click as oc, modops_size as size, modops_sources as src
    cat, names, path, now = read_json_or(ctx.catalogue), {e["name"] for e in entries}, m2(ctx, 'modops/renewal-scan-state.json'), time.time()
    from modops_tool_engine import load_tool_registry
    tools, out = {t["source"].get("modid") for t in load_tool_registry().values()}, {"adopted": adopt_repicks(ctx, cat), **unused_mods(ctx, cat)}  # tool versions are pinned by hand
    idle = {r["mod"]: k for k in _QT4 for r in out[k]}
    rows = [e for e in cat["entries"] if geq(e, "kind", "nexus") and gne(idle, e["name"], "no_winning_file") and gin(e, "name",
            names) and type(e.get("modid")) is type(e.get("fileid")) is int and vnin(e, "modid", tools)]
    stop, seen, calls, got, ids = [], gd(doc := read_json_or(path) or {}, "files"), [0], {}, {e["modid"] for e in rows}
    due = sk((m for m in ids if now - g0(seen, str(m)) > size.PAGE_FRESH), lambda m: (g0(seen, str(m)), m))[:PAGES_PER_RUN]
    def ask(fn, keys, sink, cap):  # what arrived before a rate limit counts
        try: stop or sink.update(fn(keys, query_fn=modops.nexus_query, sink=sink, calls=calls, cap=cap, **{"files_fn" if fn is src._batch_mod_files else "contents_fn": None}) or {})
        except modops.ModopsError as exc: stop.append(str(exc))
        return sink
    def contents(pairs):
        known = ask(src._batch_mod_contents, pairs, {}, 40)
        for mid in {m for m, fid in pairs if fid not in known}: got.pop(mid, None)  # not finished: asked again
        return known
    ask(src._batch_mod_files, due, got, 20)
    sizes = gd(doc, "sizes") | {f"{m}:{f['fileId']}": f["sizeInBytes"] for m, fs in got.items() for f in fs if f.get("sizeInBytes")}
    picks = [p for p in size.repick(rows, dict(got), contents, src._resolve_texture_tier(ctx) or "2K") if vne(p, "code", "LOWRES") or vnin(p, "name",
            idle)]  # a texture nobody would see is no gain
    current, fresh = {(e["modid"], e["fileid"]) for e in rows}, {(p["modid"], p["old_fileid"]) for p in picks}
    kept = lambda r: (r["modid"],
            r["old_fileid"]) in current - fresh and any(veq(f, "fileId", r["fileid"]) and geq(f, "category", "MAIN") for f in got.get(r["modid"],
                    [{"fileId": r["fileid"], "category": "MAIN"}]))
    oc.save_optional(ctx.downloads, "repicks", [r for r in gseq(oc.load_state(ctx.downloads),
        "repicks") if kept(r)] + picks)  # a card stays until its row or its file changes
    write_json(path, {**doc, "schema": "modops.renewal-scan-state.v1", "files": (seen := {k: v for k, v in seen.items() if int(k) in ids} | {str(m): now for m in got}), "sizes": {k: v for k, v in sizes.items() if tuple(map(int, k.split(":"))) in current}})
    try:
        if stop: raise modops.ModopsError(stop[0])
        spec = src.discover_renewal_spec(ctx, discover=True, write=True)
        ctx._plan_review_renewal_spec = ("active_save", spec)
        upd_k(out, 'renewals ready progress', vl(spec, "owner_click_needed"),
                sorted(s for s, r in spec["plan"].items() if veq(r, "decision", "UPGRADE_REPLACE")), spec["progress"])
        print('[renew] checked {} of {} old files; {} replacement(s) ready for update --renew, {} on the download page'.format(sub2(spec, 'progress',
                'checked'), sub2(spec, 'progress', 'old'), vl(out, 'ready'), out['renewals']))
    except modops.ModopsError as exc: print(f"[plan] Nexus lookup stopped: {exc}; the next plan goes on from here")
    out["repicks"] = glist(oc.load_state(ctx.downloads), "repicks")
    print('[plan] better files: checked {} of {} Nexus pages; {} on the download page, {} downloaded and used'.format(len(seen), len(ids), vl(out,
            'repicks'), vl(out, 'adopted')))
    print("[plan] " + jc((f"{vl(out, k)} {text}" for k, text in _QT3)) + ": modops-plan-review.json")
    write_json(Path(ctx.profile_dir, "modops-plan-review.json"), {"schema": "modops.plan-review.v1", **out})
    return out
def go_stage(ctx, entries, *, report_fn=None, resolve=None, screen=None, apply_fn=None, clock=None, files=None, contents=None):
    import modops, modops_add, modops_owner_click as owner_click
    clock, catalogue = clock or time.time, (modops.load_json(ctx.catalogue) if ga(ctx, "catalogue") else {})
    if gfl(as_dict(gd(as_dict(catalogue), "scale")), "compat_patches"): return {"status": "DISABLED"}
    report = (report_fn or compat_patch_report)(ctx)
    if geq(report, "status", "NO_MASTERLIST") or "candidates" not in report: return _unverified("pinned masterlist not available")
    import modops_sources as sources
    selected = {gcf(e, "name") for e in entries or ()}
    reasons = []
    size = _size_of(ctx, catalogue) if catalogue else None
    for item in report["candidates"]:
        if (why := not_selected_reason(item, selected, catalogue, size)) and vnin(item, "status", _QT2):
            item["status"], item["not_selected_reason"] = "TARGET_NOT_SELECTED", why
            reasons.append(why)
    report["on_disk"] = sorted(sources._dl_index(ctx, [c["nexus_modid"] for c in report["candidates"] if vin(c, "status", _QT1)])["by_id"])
    rows = [e for e in gt(catalogue or {}, "entries") if is_dict(e)]
    now = clock()
    _c0 = ctx.profile_dir
    before = dict(cache := read_json_dict(cache_path := Path(_c0, FILE_CACHE), encoding="utf-8"))
    for k in [k for k, v in cache.items() if is_dict(v) and gin(v, "check", _TRANSIENT)]: cache.pop(k, None)
    resolve_hub_files(report, active_plugins_list(_c0), {p: e for p, e in catalogue_index(catalogue)[0].items() if cfin(str(gs(e, "name")), selected)},
            files, contents, cache=cache, now=now, rules=ga(ctx,
                    "rules"), rejected={e.get("modid") for e in rows if e.get("exclude_reason")} - {e.get("modid") for e in rows if gt1(e, "enabled")})
    if is_dict(report.get("counts")): report["counts"]["candidates"] = vl(report, "candidates")
    summary = mk('status candidates target_not_selected target_not_selected_reasons', "OK", vl(report, "candidates"), len(reasons), reasons)
    _cache_apply(report, cache, now)
    if (todo := [c for c in report["candidates"] if veq(c, "status", "NEEDS_FILE") and ng(c, "cached_miss")]):
        try: (resolve or resolve_files)(report)
        except (modops.ModopsError, OSError, ValueError) as exc: summary["status"], summary["reason"] = "UNVERIFIED", f"file list unavailable: {type(exc).__name__}"
        else: _cache_store(report, cache, now, {c["id"] for c in todo})
        _cache_apply(report, cache, now, stale=True)
    try: cache == before or write_json(cache_path, cache, indent=1)
    except OSError: pass
    if any(geq(c, "file_check", "API_UNAVAILABLE") for c in report["candidates"] if veq(c, "status", "NEEDS_FILE")):
        summary["status"], summary["reason"] = _QT118
    write_report(_c0, report)
    results = []
    if add_urls(report):
        try: results = screen_candidates(report, catalogue, screen=screen or modops_add.screen_urls, ctx=ctx)
        except (modops.ModopsError, OSError,
                ValueError) as exc: summary["status"], summary["reason"] = "UNVERIFIED", 'screening failed: {}: {}'.format(type(exc).__name__, exc)
    try: published = publish_candidates(ctx, catalogue, report, results, apply_fn=apply_fn, per_row_fallback=True)
    except modops.ModopsError as exc:
        summary["status"], summary["reason"] = "UNVERIFIED", f"add gate refused: {exc}"
        published = mk('selected applied mismatches needs_fomod_pin refused', [], None, [], [], [])
    if published.get("refused"):
        _c1 = published["refused"]
        summary["status"], summary["refused"] = "UNVERIFIED", _c1
        summary["reason"] = f"{len(_c1)} row(s) refused by the add gate: " + "; ".join(r["reason"] for r in _c1[:2])
        for refusal in _c1:
            if not (m := _QR119.search(text_of(refusal.get("key")))): continue
            rmid = vi(m, 1)
            fileid = vi(m, 2)
            for item in report["candidates"]:
                if veq(item, "nexus_modid", rmid) and veq(item, "file_id",
                        fileid): item["status"], item["refused_reason"] = "REFUSED_BY_GATE", refusal["reason"]
        owner_click.save_state(ctx.downloads, compat_candidates=report["candidates"])
    upd_k(summary, 'applied selected mismatches needs_fomod_pin by_status', list(glist(gmap(published, "applied"), "applied")),
            vl(published, "selected"), vl(published, "mismatches"), vl(published, "needs_fomod_pin"), _tally(report["candidates"], "status"))
    if is_dict(report.get("counts")): report["counts"].update(candidates=vl(report, "candidates"), candidates_by_status=summary["by_status"])
    write_report(_c0, report)
    try: plan_review(ctx, entries)  # runs after compat resolution so optional sweeps never starve patch lookups of API quota
    except (modops.ModopsError, OSError, ValueError, KeyError,
            TypeError) as exc: print('[plan] review of better files unavailable: {}: {}'.format(type(exc).__name__, exc))
    page_path = Path(ctx.downloads, owner_click.OWNER_CLICK_PAGE)  # always rewritten: with nothing pending no later step would clear an old card
    if isf(page_path) or (state := owner_click.load_state(ctx.downloads)).get("compat_candidates") or state.get("needs_fomod_pin"):
        owner_click.write_page_with_state(ctx, modops_add.pending_nexus_click_entries(page_path) if isf(page_path) else [])
    return summary
def summary_line(summary):
    if gin(summary, "status", _QT0): return summary["status"]
    return (summary["status"] + (f" ({summary['reason']})" if summary.get("reason")
            else "")) + (f"; candidates {summary['candidates']}, " + jc((f"{k} {v}" for k,
                    v in summary["by_status"].items())) + f"; added to the catalogue {vl(summary, 'applied')}" if "by_status" in summary else "")
def write_report(profile_dir, report): return (path := Path(profile_dir, REPORT_NAME)) if (write_json(Path(profile_dir, REPORT_NAME), report,
    indent=1) or True) else path
_ORIG_LOAD_ML = B.load_masterlist
def _load_masterlist(path, expected_sha256, cache_path=None):
    if B.load_masterlist is not _ORIG_LOAD_ML: return B.load_masterlist(path, expected_sha256)
    import marshal, sys
    raw = rbytes(path)
    digest = sha256_bytes(raw)
    if expected_sha256 and cfne(digest, cf(expected_sha256)):
        raise B.MasterlistError('masterlist sha256 {} does not match the pin {}'.format(digest, expected_sha256))
    key = (digest, sys.version_info[:2])
    if cache_path and isf(cache_path):
        try:
            cached = marshal.loads(cache_path.read_bytes())
            if isinstance(cached, tuple) and leq(cached, 2) and veq(cached, 0, key): return B.Masterlist(cached[1], digest)
        except (EOFError, ValueError, TypeError, OSError): pass
    parsed = B.parse_yaml(raw.decode("utf-8-sig"))
    if cache_path:
        try: arb_p(cache_path, marshal.dumps((key, parsed), 4))
        except OSError: pass
    return B.Masterlist(parsed, digest)
def compat_patch_report(ctx, entries=None, *, masterlist_path=None):
    import modops, modops_conflict_patch as cp, modops_conflicts as conflicts, modops_translate as tr
    from modops_stability import LOOT_MASTERLIST_PIN
    path = Path(masterlist_path) if masterlist_path else (ctx.tools / 'loot-data/games/Skyrim Special Edition/masterlist.yaml')
    cpath = (m2(ctx, 'modops/tool-inputs/masterlist-parsed.marshal')) if ga(ctx, "mo2") else None
    try: masterlist = _load_masterlist(path, LOOT_MASTERLIST_PIN["sha256"], cpath)
    except (B.MasterlistError, OSError, ValueError, KeyError): return {"status": "NO_MASTERLIST"}
    enabled = list(conflicts.ordered_mods(ctx.profile_dir))
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled)
    names = uniq([*modops.BASE_MASTERS, *tr.active_plugins(ctx.profile_dir)])
    order = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx)) if cfin(p, visible)]
    game = ga(ctx, "game")
    cat_path = ga(ctx, "catalogue")
    report = build_report(masterlist, order, visible,
            make_context(order, visible, cp.FileFacts((([Path(game, "Data")] if game else []) + [mp(ctx, m) for m in enabled]), game),
                    game), read_json_or(Path(cat_path)) if cat_path and Path(cat_path).is_file() else None, enabled)
    report["game_exe_version"] = pe_version(Path(game, "SkyrimSE.exe")) if game else None
    write_report(ctx.profile_dir, report)
    return report
