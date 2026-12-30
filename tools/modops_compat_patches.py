import modops_bashtags as B
from modops_bashtags import UNKNOWN
from modops_conflicts import is_master_plugin
from modops_vfs_engine import _tes4, ordered_mods
from modops_shared import use_shared
use_shared(globals(), 'compat_patches_rx')
from modops_bashtags import (
    Masterlist as _bas_Masterlist, MasterlistError as _bas_MasterlistError, is_regex_name as _bas_is_regex_name, message_urls as _bas_message_urls,
)
import modops_add
from modops_size import size_policy, tier_of
def _is_patcher_advisory(row, owner_name=""):
    return True if _PATCHER_ADVISORY.search((text := _X727(row))) else True if any((geq(u, "nexus_mod_id", 164) for u in gseq(row,
        "urls"))) and _SCRIPT_HINT.search(text) else bool(_RUNTIME_PATCHER.search(text_of(owner_name)) and _SCRIPT_HINT.search(text))
def _cond_clauses(condition):
    pos = []
    neg = []
    nfiles = []
    stack = []
    flip = False
    for m in _ACTIVE.finditer(condition or ""):
        tok = _X106(m)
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
            if "/" not in fp and _QR100.search(fp) and (_bas_is_regex_name(fp) or "\\" not in fp):
                (neg if negated else pos).append(fp)
            elif negated:
                nfiles.append(fp if _bas_is_regex_name(fp) else slcf(fp))
            flip = False
    return pos, neg, nfiles
def pe_version(path):
    from modops_vfs_engine import dll_file_version
    try: return dll_file_version(Path(path)) or None
    except OSError: return
def pe_product_version(path):
    try:
        if fsz(path := Path(path)) <= 128 * 1024 * 1024 and (at := (data := path.read_bytes()).find(key := _X631("ProductVersion") + b"\0\0")) >= 0:
            pos = at + len(key)
            while lgt(data, pos) and veq(data, pos, 0) and pos - at - len(key) < 4: pos += 1
            end = pos
            while lgt(data, end + 1) and data[end:end + 2] != b"\0\0" and end - pos < 128: end += 2
            if _QR101.fullmatch(text := data[pos:end].decode("utf-16-le", "ignore").strip()): return _QR102.sub(".", text)
    except OSError: return
    return pe_version(path)
def make_versions(visible, facts, game_root):

    def real_path(path):
        if _X728(norm := sl(str(path))):
            return Path(game_root, norm[3:]) if game_root else None
        if facts is None:
            return
        facts.files(norm)
        return Path(found) if (found := og(facts.index, norm.casefold())) else None

    def exe_for(path):
        return real if cf_end((norm := sl(str(path))), _EXE_SUFFIX) and (real := real_path(norm)) is not None and isf(real) else None

    def versions(path):
        if (item := cg(visible, path)) is not None:
            try:
                return B.description_version(item['path']) or ''
            except _E_OVZ:
                return
        return pe_version(real) if (real := exe_for(path)) else None
    return (versions, lambda path: pe_product_version(real) if (real := exe_for(path)) else None)
def make_context(order, visible, facts, game_root):
    versions, product_versions = make_versions(visible, facts, game_root)
    return B.ConditionContext(active=order, files=facts.files if facts else None, list_dir=facts.list_dir if facts else None,
        checksums=facts.checksums if facts else None, is_master=lambda name: bool(is_master_plugin(name, item['path'])) if (item := cg(visible,
            name)) else False, versions=versions, product_versions=product_versions)
def is_overlay(entry): return _X51(entry, _QT14) or rx_b(_OVERLAY, _X284(entry))
def catalogue_index(catalogue):
    by_plugin = {}
    by_modid = {}
    for entry in sk(lflt(is_dict, _X218(catalogue or {})), lambda e: (is_overlay(e), _X154(e))):
        if is_overlay(entry):
            continue
        if (modid := gmid(entry)) and is_int(modid) and (modid > 0):
            by_modid.setdefault(modid, _X47(entry))
        for plugin in list(_X722(entry)) + [i if is_text(i) else _X47(i or {}) for i in glist(entry, "archive_plugin_inventory")]:
            if plugin:
                by_plugin.setdefault(cf(plugin), entry)
    return (by_plugin, by_modid)
def _classify(text):
    if amap(text.startswith, _SKIP_TEXT): return
    return "OBSOLETE" if _OBSOLETE.search(text) else "INCOMPATIBLE" if _INCOMPATIBLE.search(text) else "PATCH_AVAILABLE" if _PATCHISH.search(text) else None
def _squash(text): return _QR103.sub(" ", text).strip()
def _tally(rows, field):
    out = {}
    for row in rows: inc(out, row[field])
    return sdict(out)
def _masters(path):
    try:
        return _X214(_tes4(path))
    except _E_OVS:
        return []
def _shares_stem(name, trigger):
    if _MAIN_HINT.search(name):
        return False
    a = _QR104.sub("", cf(name))
    b = _QR104.sub("", cf(trigger))
    return (n := next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))) >= 8 and (lle(a, n) or leq(b, n)
        or (not a[n - 1].isalnum()) or (not a[n].isalnum()))
def _patch_names(condition, text, urls, by_plugin, by_name, trigger=''):
    link_ids, (pos, negated, _) = ({u['nexus_mod_id'] for u in urls if u.get('nexus_mod_id')}, _cond_clauses(condition))
    t_init = j0(_X395(_TOKEN.findall(_QR104.sub('', cf(trigger)))))
    pos_toks = {t for p in pos for t in _tokens(p)} | {t for b in _QR105.findall(text) for t in _tokens(b)}

    def _matches(n, owner):
        stem = _QR104.sub('', n.casefold())
        return _X19(cfs(negated)) or _looks_like_patch(n, owner) or stem in text.casefold() or _shares_stem(n, trigger) or (_X99(t_init)
    and re.match(f'{_resc(t_init)}[-_ ]', stem)) or bool(pos_toks and _tokens(stem) & pos_toks) or (owner and link_ids and _X192(owner, link_ids))
    return uniq((n for n in negated if _matches(n, cg(by_plugin, n))))
def _looks_like_patch(name, owner):
    return bool(_QR106.search(name) or (owner and _X692(owner, geq(owner, "category", "patch"))))
def _target_gone(catalogue, enabled_mods):
    if enabled_mods is None:
        return []
    enabled = smap(cf, enabled_mods)
    out = []
    for entry in _X218(catalogue or {}):
        if ndict(entry):
            continue
        if (targets := ([_c0] if is_text((_c0 := _X369(entry))) else _c0)) and _X45(entry) in enabled and nany_cfin(targets, enabled):
            ap_d(out, 'plugin mod reason text action', _X47(entry), gnm(entry), 'TARGET_NOT_ENABLED', 'patch_for ' + jc(map(str, targets)),
                'REMOVE_REVIEW')
    return out
def _candidates(rows, by_plugin, by_modid, active_keys, cover=None):
    out, seen, (cov_plugin, cov_modid) = ([], set(), cover or (by_plugin, by_modid))
    for row in rows:
        if vne(row, 'class', 'PATCH_AVAILABLE'):
            continue
        patch_names = cf_excl(row['patch_plugins'], active_keys)
        if row['patch_plugins'] and (not patch_names):
            continue
        nexus = [u for u in row['urls'] if u['nexus_mod_id'] and veq(u, 'nexus_game', 'skyrimspecialedition') and vne(u, 'nexus_mod_id', 164)]
        modid = source = None
        if nexus:
            modid = (ae[0] if (ae := [u for u in nexus if _QR107.search(row['text'][max(0, (idx := row['text'].find(u['url'])) - 40):idx + vl(u,
                'url') + 20])]) else nexus[0])['nexus_mod_id']
            source = 'masterlist'
        elif (owner := by_plugin.get(_X223(row))) and _X709(owner) and _X717(owner) and _QR108.search(row['text']):
            modid = owner['modid']
            source = 'catalogue:' + _X228(owner)
        in_cat = sorted({vget(cov_plugin, p.casefold(), 'name') for p in patch_names if cfin(p, cov_plugin)} | ({cov_modid[modid]} if modid
            and source == 'masterlist' and (not patch_names) and cov_modid.get(modid) else set()))
        if (key := (m_tup(cf, patch_names), modid, _X223(row), row['text'])) in seen:
            continue
        seen.add(key)
        pf = next((names for g in (row['target_plugins'], [row['plugin']]) if (names := uniq((o['name'] for p in g if (o := by_plugin.get(p.casefold()))
            and gnm(o))))), [])
        mo = {}
        for p in (row['plugin'], *row['target_plugins']):
            mo.setdefault(p, g2(by_plugin, p.casefold(), 'name'))
        status = 'COVERED_BY_CATALOGUE' if in_cat else 'PATCHER_ADVISORY' if _is_patcher_advisory(row, g2(by_plugin, _X223(row), 'name')
            or _X361(row) or '') else 'NEEDS_FILE' if modid and (patch_names
            or row.get('patch_files')) else 'MASTERLIST_URL_ONLY' if modid else 'MASTERLIST_TEXT_ONLY'
        out.append(mk('id trigger_plugin target_plugins patch_plugins patch_files state nexus_modid modid_source nexus_url file_hint file_id file_name file_che'
            'ck url_text catalogue_entries status patch_for master_owners masterlist_text', sha256_bytes(enc_u(repr(key)))[:12], row['plugin'], row['target_plugins'], patch_names, glist(row, 'patch_files'), row['state'], modid, source, NEXUS_MOD_URL.format(modid) if modid else None, patch_names[0] if patch_names else None, None, None, None, plk(row['urls'], 'url'), in_cat, status, pf, mo, row['text']))
    return out
def build_report(masterlist, order, visible, ctx, catalogue=None, enabled_mods=None):
    by_plugin, by_modid = catalogue_index(catalogue)
    active_keys = smap(cf, order)
    rows = []
    unknown_rows = []
    removals = []
    seen_pairs = set()
    unknown_total = 0
    _z0 = _X218(catalogue or {})
    by_name = {_X45(e): e for e in _z0 if is_dict(e)}

    def provider(name):
        return g2(visible, cf(name), 'provider')

    def note_unknown(plugin, kind, label, cond):
        nonlocal unknown_total
        unknown_total += 1
        ap_d(unknown_rows, 'plugin kind label condition', plugin, kind, label, cond)
    for name in order:
        shown = provider(name)
        owner = (by_name.get(cf(shown)) if shown else None) or by_plugin.get(cf(name))
        shown = shown or _X137(owner)
        for entry in masterlist.entries_for(name):
            for tag in entry.tags:
                if B.evaluate(tag.condition, ctx) is UNKNOWN:
                    note_unknown(name, 'tag', tag.name, tag.condition)
            for msg in entry.messages:
                if (st := B.evaluate(msg.condition, ctx)) is False:
                    continue
                text = _squash(msg.text)
                if st is UNKNOWN:
                    note_unknown(name, 'message', text[:120], msg.condition)
                if (cls := _classify(text)) is None or (k := (name.casefold(), cls, text, msg.condition or '')) in seen_pairs:
                    continue
                seen_pairs.add(k)
                urls = _bas_message_urls(msg.text)
                pos_pl, _, neg_files = _cond_clauses((cond := (msg.condition or '')))
                rows.append(mk('plugin mod class state kind text condition target_plugins patch_plugins patch_files urls', name, shown, cls,
                    'UNKNOWN' if st is UNKNOWN else 'TRUE' if st else 'FALSE', msg.kind, text, cond, pos_pl, _patch_names(cond, text, urls, by_plugin,
                        by_name, name), neg_files, urls))
                if cls == 'OBSOLETE' and st is True:
                    ap_d(removals, 'plugin mod reason text action', name, shown, 'MASTERLIST_OBSOLETE', text, 'REMOVE_REVIEW')
            for kind, items in (('inc', entry.inc), ('req', entry.req)):
                for item in items:
                    if (st := B.evaluate((_c0 := item['condition']), ctx)) is UNKNOWN:
                        note_unknown(name, kind, item['name'], _c0)
                    elif st is not False and (kind == 'inc') == (cfin(item['name'], active_keys) or ctx.exists(item['name']) is True):
                        if kind == 'inc':
                            rows.append(mk('plugin mod class state kind text condition target_plugins patch_plugins urls incompatible_with both_active display',
                                name, shown, 'INCOMPATIBLE', 'TRUE', 'inc', '{} is incompatible with {}'.format(name,
                                    item['name']), _c0 or '', [], [], [], item['name'], cfin(item['name'], active_keys), item['display']))
                        else:
                            rows.append(mk('plugin mod class state kind text condition target_plugins patch_plugins urls display', name, shown,
                                'MISSING_REQUIREMENT', 'TRUE', 'req', '{} requires {}'.format(name,
                                    (_c1 := item['name'])), _c0 or '', [], [_c1], [], item['display']))
                            if _looks_like_patch(name, owner):
                                removals.append(mk('plugin mod reason text action', name, shown, 'REQUIREMENT_MISSING', f'requires {_c1}', 'REMOVE_REVIEW'))
    ml_entries = [entry for entry in masterlist.plugins if _bas_is_regex_name(entry.name) or ncf(entry) in active_keys or any((msg.condition
        and (lambda cond: any_in(_QT300, (c := cond.casefold())) or any_in('\\*+?[]^$|', c) or any_in(active_keys,
            c))(msg.condition) for msg in entry.messages))]
    patch_set = {n.casefold() for entry in ml_entries for msg in entry.messages if msg.condition and _classify((sq := _squash(msg.text)))
        == 'PATCH_AVAILABLE' for n in _patch_names(msg.condition, sq, _bas_message_urls(msg.text), by_plugin, by_name, entry.name)}
    for name in order:
        item = visible.get(cf(name))
        owner = gor(by_name, cf(provider(name)), by_plugin.get(cf(name)))
        if item is not None and (cfin(name, patch_set) or _looks_like_patch(name, owner)):
            for master in _masters(item['path']):
                if cfnin(master, active_keys):
                    removals.append(mk('plugin mod reason master text action', name, provider(name) or _X137(owner), 'MASTER_INACTIVE', master,
                        'master %s is not active' % master, 'REMOVE_REVIEW'))
    removals = lvals({(_X223(r), r['reason']): r for r in reversed(removals + _target_gone(catalogue, enabled_mods))})[::-1]
    candidates = _candidates(rows, by_plugin, by_modid, active_keys,
        None if enabled_mods is None else catalogue_index({'entries': [e for e in _z0 if is_dict(e) and _X729(e) and _X81(e)]}))
    return mk('schema masterlist_sha256 active_plugins counts rows candidates removals unknown', SCHEMA, ga(masterlist, 'sha256'), len(order),
        mk('by_class by_state removals candidates unknown', _tally(rows, 'class'), _tally(rows, 'state'), len(removals), len(candidates),
            unknown_total), rows, candidates, removals, unknown_rows)
def _tokens(text): return {t for t in _TOKEN.findall(cf(text)) if t not in _NOISE}
def _name_score(name, hints):
    compact = j0((_QR109.sub("", h.casefold()) for h in hints))
    return sum(len(w) for w in _tokens(name) if _X462(w) and w in compact)
def _plugin_hit(have, hints):
    for h in hints:
        if _bas_is_regex_name(h):
            try:
                if any(_rfull(h, p, _RI) for p in have): return True
            except _rerr: continue
        elif cfin(h, have): return True
    return False
def choose_patch_file(modid, hints, files, contents, *, limit=20, local=(), file_hints=(), extra_hints=(), drop_tokens=()):
    f_wanted = [h if _bas_is_regex_name(h) else _X730(slcf(h)) for h in file_hints if h]
    drop = cfs(drop_tokens)
    score_hints = [w for s in [*hints, *(pn_of(h) for h in f_wanted if not _bas_is_regex_name(h)),
        *extra_hints] for w in _tokens(s) if w not in drop] or list(hints)
    rows = sk((f for f in files or [] if is_dict(f) and _X142(f) and (_X143(f).upper() not in _OLD)),
        lambda f: (vnin(f, "fileId", local), -_name_score(_X47(f), score_hints), -_X144(f)))
    known_any = False
    for row in (tried := rows[:limit]):
        if (idx := contents(modid, row["fileId"])) is None:
            continue
        known_any = True
        if hints and _plugin_hit(cfs(modops_add.manifest_paths(idx)["plugins"]), hints):
            return (row, "MATCH")
        if f_wanted:
            paths = [sl(str(_X731(x) or _X66(x) if is_dict(x) else x)) for x in idx]
            for w in f_wanted:
                if _bas_is_regex_name(w):
                    try:
                        if any((_rsearch(w, p, _RI) for p in paths)):
                            return (row, "MATCH")
                    except _rerr:
                        continue
                elif any((w in p.casefold() for p in paths)):
                    return (row, "MATCH")
    return (tried[0], "NAME_ONLY") if not known_any and tried and _name_score(_X47(tried[0]), score_hints) else _QT110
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
                f["file_id"], gor2(f, "name", "file_name") or "", _X281(f), gs_o(f, "category_name").upper(),
                gi0(f, "uploaded_timestamp"), gi0(f, "size_in_bytes") or None,
            )
            for f in _X732(data or {}) if is_dict(f) and gt_i(f, "file_id")
        ]
def _file_fields(modid, row, check): return mk('file_id file_name file_check status size_bytes file_version file_category nexus_url', row["fileId"],
        _X284(row), check, "PENDING_OWNER_CLICK", _X285(row), _X146(row), _X280(row), NEXUS_MOD_URL.format(
                        modid) + "?tab=files&file_id=" + vs(row, "fileId"))
def _local(report, modid): return {f for m, f in gt(report, "on_disk") if m == modid}
def resolve_files(report, *, files=None, contents=None):
    import modops, modops_add, modops_sources
    default_files = files is None
    default_contents = contents is None
    files = files or _file_rows
    contents = contents or modops_add.nexus_file_contents
    cache = {}
    if default_files:
        if (_c0 := len((mids := uniq((it["nexus_modid"] for it in report["candidates"] if _X733(it)
            and _exact(_X181(it))))))) > 1:
            chunks = (_c0 + 34) // 35
            try:
                cache.update({m: rows for m, rows in modops_sources._batch_mod_files(mids, query_fn=modops.nexus_query, files_fn=None, calls=[0],
                    cap=chunks + min(_c0, chunks * 6)).items() if is_list(rows)})
            except (modops.ModopsError, RuntimeError, OSError, ValueError):
                pass
    for item in report["candidates"]:
        if vne(item, "status", "NEEDS_FILE"):
            continue
        modid = item["nexus_modid"]
        try:
            if modid not in cache:
                cache[modid] = files(modid)
            bold = _QR105.findall(gs_o(item, "masterlist_text"))
            drop = _tokens(_X734(item)) if gs_o(item, "modid_source").startswith("catalogue:") else ()
            pfiles = _X735(item)
            raw_fn = modops_add.file_rows if default_contents and any((new(str(p).lower(), modops_add.CONTENT_EXTENSIONS) for p in pfiles)) else contents
            row, check = choose_patch_file(modid, item["patch_plugins"], cache[modid],
                (lambda m, f, _fn=raw_fn: _fetch_contents(_fn, m, f)) if default_contents else raw_fn, local=_local(report, modid), file_hints=pfiles,
                extra_hints=bold, drop_tokens=drop)
        except (modops.ModopsError, OSError, ValueError):
            row, check = _QT111
        item["file_check"] = check
        if row is not None:
            item.update(_file_fields(modid, row, check))
        elif check == "NO_MATCH":
            item["status"] = "CHECKED_NO_MATCH"
    report["counts"]["candidates_by_status"] = _tally(report["candidates"], "status")
    return report
def _hub_key(text): return frozenset(_tokens(str(text).replace("'", "")) - _EDITIONS)
def _hub_targets(order, by_plugin):
    from modops_sources import _VER, _spaced
    out = {}
    for plugin, name in ((p, _X18(o)) for p in order if (o := cg(by_plugin, p)) and gnm(o)):
        initials = {j0(_X395(_TOKEN.findall((stem := _QR104.sub('', plugin)).casefold())))} & {w for w in _TOKEN.findall(name.casefold()) if _X527(w)}
        for key in {_hub_key(plugin), _hub_key(_spaced(stem)), _hub_key(_VER.sub('', name)), frozenset(initials)} - {frozenset()}:
            sdd(out, key).setdefault(name, plugin)
    return out
def _hub_owners(text, targets):
    if '+' not in text and (hit := targets.get(_hub_key(text))):
        return hit if _X19(hit) else None
    return {k: v for f in found for k, v in f.items()} if (found := ([_hub_owners(p,
        targets) for p in parts] if _X145(parts := re.split('\\+' if '+' in text else '\\s-\\s|&|_', text)) else [])) and all(found) else None
def _hub_match(plugin, names, targets):
    parts = _QR112.split(_QR4003.sub("", plugin))
    return _hub_owners(" - ".join(parts[:cut[0]] + parts[cut[1]:]), targets) if (cut := nx(((i, j) for key in filter(None,
        map(_hub_key, names)) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1) if _hub_key(j1(parts[i:j])) == key))) else None
def _hub_rows(hub, files, contents, cache, now, *, default_contents=False):
    old = row if is_dict((row := cache.get(_cache_key(hub)))) and _X585(row) else {}
    modid = hub["nexus_modid"]
    known = {r["fileId"]: r for r in _X591(old) if vok(r, "plugins")}
    if old and now - gf0(old, "at") < (MATCH_SECONDS if leq(known, _X490(old)) else FILE_CACHE_MISS_SECONDS):
        return old
    fetch = (lambda m, f: _fetch_contents(contents, m, f)) if default_contents else contents
    try:
        (raw := [f for f in files(modid) or () if is_dict(f) and _exact(_X736(f))
            and (_X143(f).upper() in _HUB_CATEGORIES)]).sort(key=lambda f: (_X143(f).upper() != "MAIN", -_X190(f)))
        rows = [{**gor(known, f["fileId"], {"plugins": man["plugins"] if man["known"] else None,
            "fomod": man["fomod"]} if (man := __import__("modops_add").manifest_paths(fetch(modid, f["fileId"]))) else {}),
            **pick_g(f, _QT301)} for f in raw[:60]]
    except (__import__("modops").ModopsError, OSError, ValueError):
        return hub.update(file_check="API_UNAVAILABLE") or old
    return cache.update({_cache_key(hub): (new := {"check": "HUB", "files": rows, "at": now})}) or new
def _hub_pick(group, by_plugin, local=()):
    own = {o: p for _, hits in group for m in hits.values() for o, p in m.items()}
    want = _EDITIONS & _tokens(j1(('{} {} {}'.format(o, _X146(e), _X282(e)) for o, p in own.items() for e in [cv(by_plugin, p)])))
    tags = [_EDITIONS & _tokens(j1([_X18(r), *r['plugins']])) for r, _ in group]
    pick = [g for g, t in zip(group, tags) if t == want] or [g for g, t in zip(group, tags) if not t] if _X19(want) else group if not want and nany(tags) else []
    pick = [g for g in group if vin(g[0], 'fileId', local)][:1] or pick
    return [(*pick[0], own)] if _X19(pick) else []
def resolve_hub_files(report, order, by_plugin, files=None, contents=None, *, cache=None, now=0, rules=None, rejected=()):
    out = []
    pins = sdl(report, 'needs_fomod_pin')
    targets = _hub_targets(order, by_plugin)
    have = cfs(order) | set(by_plugin)
    default_contents = contents is None
    for hub in report['candidates']:
        groups = {}
        modid = hub['nexus_modid']
        any_hits = False
        found_files = _X732(found := (_hub_rows(hub, files or _file_rows, contents or __import__('modops_add').nexus_file_contents, nn(cache, {}), now,
            default_contents=default_contents) if _X737(hub) and _exact(modid) else {}))
        names = (hub['trigger_plugin'],
            os.path.commonprefix(list(stems)).rpartition(' - ')[0] if _X145(stems := {p.casefold() for r in found_files for p in _X738(r, ())}) else '')
        for row in found_files:
            if not (hits := {p: m for p in _X738(row, ()) if cfnin(p, have) and (m := _hub_match(p, names, targets))}):
                continue
            any_hits = True
            if needs_pin({'manifest': row, 'entry': {'modid': modid, 'fileid': row['fileId']}}, rules):
                pins.append(mk('modid fileid name patches', modid, row['fileId'], text_of(row['name']), sorted(hits)))
            elif row['fomod'] or leq(hits, _X739(row)):
                push(groups, frozenset((o for m in hits.values() for o in m)), (row, hits))
        if (picked := [{**hub, **_file_fields(modid, row, 'MATCH'), 'id': sha256_bytes('{}|{}'.format(hub['id'], row['fileId']).encode())[:12],
            'checked_at': found['at'], 'patch_plugins': sorted(hits), 'file_hint': min(hits), 'target_plugins': sorted(own.values()), 'patch_for': sorted(own), 'master_owners': {**hub['master_owners'],
                **{p: o for o, p in own.items()}}} for g in groups.values() for row, hits, own in _hub_pick(g, by_plugin, _local(report, modid))]):
            out += picked
        elif modid in rejected and _X435(hub, _QT13):
            continue
        elif _X737(hub) and _X740(hub) and _X741(hub) and found_files and gne(hub, 'file_check',
            'API_UNAVAILABLE') and (not any_hits) and any((gok(r, 'plugins') for r in found_files)):
            out.append(mku(hub, 'status file_check checked_at', 'HUB_CHECKED_NONE_NEEDED', 'HUB_NONE_NEEDED', found.get('at')))
        else:
            out.append(hub)
    report['candidates'] = out
    if _X742(report):
        upd_k(report['counts'], 'candidates candidates_by_status', len(out), _tally(out, 'status'))
    return report
def add_urls(report): return uniq((i["nexus_url"] for i in report["candidates"] if veq(i, "status", "PENDING_OWNER_CLICK") and i["file_id"]))
def screen_candidates(report, catalogue, *, screen, **kwargs): return screen(urls, catalogue, additional_file=True, **kwargs) if (urls := add_urls(report)) else []
def _items_for(report, modid, fileid=None):
    page = by_veq(report["candidates"], "nexus_modid", modid)
    return page if fileid is None else by_veq(page, "file_id", fileid) or [i for i in page if vno(i, "file_id") and _X743(i, _QT12)]
def patch_check(items, row):
    return "NO_HINT" if not (hints := [p for item in items for p in item["patch_plugins"]]) else ("MATCH" if _plugin_hit(smap(cf, _X101(manifest)),
        hints) else "MISMATCH") if (manifest := gmap(row, "manifest")).get("known") else "UNVERIFIED"
def needs_pin(row, rules=None):
    if not g2(row, "manifest", "fomod"):
        return False
    key = "{}:{}".format(gmid((entry := _X744(row))), gfid(entry))
    locks = as_dict(_X89(r := as_dict(rules)))
    return not (g2(r, "fomod_choices", key) or locks.get(key) or locks.get(gnm(entry)))
def prepare_rows(report, results, rules=None):
    out = []
    for row in results or []:
        if ndict(entry := _X745(row)) or nis(gmid(entry), int):
            out.append(row)
            continue
        related = _items_for(report, entry["modid"], gfid(entry))
        entry = dict(entry)
        if (pf := sorted({t for i in related for t in i["patch_for"]})): entry["patch_for"] = pf
        if _X117(entry) and (pp := sorted({p for i in related for p in gseq(i, "patch_plugins")})): entry["plugins"] = pp
        if (needs := [o for o in sorted({o for i in related for o in (gmap(i, "master_owners")).values() if o}) if o != gnm(entry)]):
            entry["requires"] = uniq([*_X723(entry), *needs])
        out.append(mku(row, 'entry patch_check needs_pin', entry, patch_check(related, row), needs_pin(row, rules)))
    return out
def mismatches(report, results):
    return [mk('url modid fileid archive_plugins wanted',
        _X175(r), _X746(r), _X747(r),
        g2(r, "manifest", "plugins", []),
        sorted({p for i in _items_for(report, _X746(r),
        _X747(r)) for p in i["patch_plugins"]}),
    ) for r in prepare_rows(report, results) if geq(r, "patch_check", "MISMATCH")]
def _size_of(ctx, catalogue):
    try:
        from modops_size import selected_size
        return selected_size(ctx, catalogue)
    except Exception: return
def publish_candidates(ctx, catalogue, report, results, *, apply_fn=None, per_row_fallback=False):
    prepared = prepare_rows(report, results, _X748(ctx))
    keys = [r["selection_key"] for r in modops_add.screened_rows(prepared) if _X749(r) and gin(r, "verdict", ("ACCEPT", "REVIEW"))
        and is_int(g2(r, "entry", "fileid")) and _X750(r) and _X751(r)]
    pins = [{"modid": _X746(r), "fileid": gfid(r["entry"]), "name": _X752(r)} for r in prepared if r.get("needs_pin")]
    pins = lvals({_X191(p): p for p in [*pins, *gt(report, "needs_fomod_pin")]})
    for r in prepared:
        if gmid((entry := _X744(r))):
            for item in _items_for(report, gmid(entry), gfid(entry)):
                if _X753(item, gfid(entry)):
                    item["patch_check"], item["needs_pin"] = (r.get("patch_check"), gb(r, "needs_pin"))
    if (downloads := _X366(ctx)) is not None:
        import modops_owner_click as owner_click
        owner_click.save_state(downloads, compat_candidates=report["candidates"], needs_fomod_pin=[p for p in pins if is_int(p["fileid"])])
    applied = None
    refused = []
    if keys:
        import modops
        apply = apply_fn or modops_add.apply_selected
        try:
            applied = apply(ctx, catalogue, prepared, include_review=True, selected_keys=keys)
        except modops.ModopsError as exc:
            if not per_row_fallback or "owner-click page" in str(exc):
                raise
            done = []
            for key in keys:
                try:
                    done += list(_X754(apply(ctx, (fresh := modops.load_json(ctx.catalogue)), prepared, include_review=True, selected_keys=[key]) or {}))
                except modops.ModopsError as one:
                    ap_d(refused, "key reason", key, explain_refusal(one, _X744(nx((r for r in prepared if geq(r, "selection_key", key)
                        or (_X745(r) and modops_add.selection_key(r) == key))) or {}), fresh, _size_of(ctx, fresh))[:400])
            applied = {"applied": done}
    return mk("selected applied mismatches needs_fomod_pin refused", keys, applied, mismatches(report, results), pins, refused)
FILE_CACHE = "modops-compat-file-cache.json"
FILE_CACHE_MISS_SECONDS = 24 * 3600
MATCH_SECONDS = 7 * 24 * 3600
_TRANSIENT = _QT115
def _cache_key(item):
    return '{}|{}|'.format(item['nexus_modid'], cfk(item, 'trigger_plugin')) + '|'.join(sorted(map(cf, item['patch_plugins']))
        + sorted((f'f:{p}' for p in _X735(item))))
def _exact(value): return is_int(value) and value > 0
def _cache_match(row): return geq(row, "check", "MATCH") and _exact(_X182(row))
def _cache_apply(report, cache, now, *, stale=False):
    for item in report["candidates"]:
        if not (_X733(item) or (stale and vin(item, "file_check", _TRANSIENT))) or ndict((row := cache.get(_cache_key(item)))):
            continue
        if _X755(row, ("HUB", *_TRANSIENT)):
            continue
        if _cache_match(row) and (stale or now - float(_X756(row) or 0) < MATCH_SECONDS):
            item.update(_file_fields(item["nexus_modid"], mk("fileId name sizeInBytes version category", row["file_id"], (_c0 := row.get)("file_name"),
                _c0("size_bytes"), _c0("file_version"), _c0("file_category")), "MATCH"), checked_at=_c0("at"))
        elif not stale and (not _cache_match(row)) and (now - float(_X756(row) or 0) < FILE_CACHE_MISS_SECONDS):
            item["file_check"], item["cached_miss"] = (row.get("check"), True)
    return report
def _cache_store(report, cache, now, tried):
    for item in report["candidates"]:
        if vnin(item, "id", tried) or item.get("cached_miss") or gin(item, "file_check", _TRANSIENT) or ng(item, "file_check"): continue
        item["checked_at"], cache[_cache_key(item)] = now, {"check": item["file_check"], "at": now, **pick_g(item, _QT11)}
    return cache
def _tier_text(catalogue, name):
    if (e := nx((e for e in _X420(catalogue or {}) if is_dict(e) and _X45(e) == cf(name)))) is None: return "not in the catalogue"
    try: return f"tier {tier_of(e, size_policy(catalogue))}"
    except Exception: return "tier unknown"
def not_selected_reason(item, selected, catalogue, size):
    parts = ["{} plugin {} is owned by '{}' ({}), not selected at size {}".format('trigger' if p == item['trigger_plugin'] else 'target', p, o,
        _tier_text(catalogue, o), size) for p, o in gmit(item, 'master_owners') if o and cfnin(o, selected)]
    if (targets := item['patch_for']) and nany_cfin(targets, selected) and (not parts):
        parts.append('patch target ' + jc(("'{}' ({})".format(t, _tier_text(catalogue, t)) for t in targets)) + f' not selected at size {size}')
    return '; '.join(parts) or None
def explain_refusal(exc, entry, catalogue, size):
    if 'require size' not in (text := str(exc)):
        return text
    policy = size_policy(catalogue)
    high = []
    names = {_X45(e): e for e in _X420(catalogue or {}) if is_dict(e)}
    for field in _QT10:
        for ref in gt(entry, field):
            try:
                tier = tier_of(owner, policy) if (owner := cg(names, ref)) else None
            except Exception:
                tier = None
            if tier is not None and size is not None and (tier > size):
                high.append("{} '{}' is tier {}".format(field, ref, tier))
    return '{} ({})'.format(text, jc(high) if high
    else f'no requires/patch_for entry is above size {size}; the tier came from the plugin capacity of this batch or the page’s own requirement list')
def adopt_repicks(ctx, cat):
    import modops, modops_add, modops_owner_click as oc, modops_sources as src
    done = []
    choices = _X85(_X748(ctx) or {})
    for r in _X757(oc.load_state(ctx.downloads)):
        path = vget(src._dl_index(ctx), "by_id", _X191(r))
        held = [e for e in cat["entries"] if (gmid(e), gfid(e)) == _X758(r) and _X46(e)]
        if not path or not held or any(((gmid(e), gfid(e)) == _X191(r) for e in cat["entries"])):
            continue
        row = held[0]
        if gno(r, "plugins"):
            try:
                r["plugins"] = modops_add.manifest_paths(modops_add.archive_rows(ctx, path))["plugins"]
            except (modops_add.Verdict, OSError, ValueError):
                continue
            if vne(r, "code", "ADDON_ONLY") and (not {p.casefold() for e in held for p in _X82(e)} <= cfs(r["plugins"])):
                continue
        meta = mk("file_name file_version version archive", r["file_name"], gs_o(r, "file_version"), str(r.get("file_version") or _X146(row) or ""),
            path.name)
        if veq(r, "code", "ADDON_ONLY"):
            name = src._safe_name("{} - {}".format((_c0 := row["name"]), r["file_name"]), r["modid"], {cf(gnm(e)) for e in cat["entries"]})
            try:
                grown = modops.grow_plan(cat, {"entries": [{**pick_in(row, _QT2000), "name": name, "fileid": r["fileid"], **meta, "plugins": r["plugins"],
                    "requires": [], "light": None, "cht": None, "runtime_evidence": "Nexus file list", "why": "missing base file of " + _c0}]}, ctx=ctx)[0]
            except modops.ModopsError as exc:
                pfm("[plan] base file {} not added: {}", name, exc)
                continue
            cat["entries"] = [{**e, "requires": [*_X370(e), name]} if _X128(e, _c0) else e for e in grown["entries"]]
        else:
            for row in held:
                modops._apply_variant_row(row, r["fileid"], meta, r["old_fileid"], choices)
                for k in _QT9:
                    row.pop(k, None)
            held[0]["plugins"] = [*_X82(held[0]), *gt(r, "added")]
        done.append(r["name"])
    if done:
        modops._backup_write_catalogue(Path(ctx.catalogue), cat)
    return done
def adds_files(ctx, contents):
    from modops_add import DATA_PATH, overlaps
    names = {fid: [slcf(str(og(p, "filePath", p))) for p in paths] for fid,
        paths in contents.items() if paths is not None}
    files = {fid: {m[1] if (m := DATA_PATH.search(n)) else n for n in ns if DATA_PATH.search(n) or _X698(n)} for fid, ns in names.items()}
    mods = ordered_mods(ctx.profile_dir) if isf(_X293(ctx)) else ()
    seen = set().union(*overlaps(mp(ctx), mods, set().union(*files.values())).values())
    useful = set()
    for fid, own in files.items():
        if own - seen or nv(names, fid): useful.add(fid)
        seen |= own
    return useful
_CONFLICTS_MEMO = {}
def _conflicts_overrides(path):
    try: key = (_op_abs(path), (st := path.stat()).st_size, st.st_mtime_ns)
    except OSError: return ()
    if (hit := _CONFLICTS_MEMO.get(key)) is not None: return hit
    rows = [(_X759(r), r["winner"], vt(r, "losers")) for r in gseq(read_json_or(path) or {}, "file_overrides")]
    if _X606(_CONFLICTS_MEMO): _CONFLICTS_MEMO.clear()
    return _CONFLICTS_MEMO.setdefault(key, rows)
def _scan_mod_unused(root, mod, want_payload, doc_sfxs):
    dlls = []
    bsas = []
    payload = []
    if nisd((folder := (root / mod))):
        return (mod, dlls, bsas, payload)
    if not want_payload:
        return (mod, [r for r, _ in scan_tree(folder / "SKSE/Plugins", recurse=False) if _X350(r)], bsas, payload)
    for rel, e in scan_tree(folder):
        lo = ncf(e)
        if "/" not in rel and _X698(lo):
            bsas.append(e.name)
        if _X638(rel) and _X671(rel) == 2 and _X350(lo):
            dlls.append(lo)
        if lo != "meta.ini" and nsw(lo, ".modops") and _X172(_pext(lo), doc_sfxs):
            payload.append(rel)
    return (mod, dlls, bsas, payload)
def unused_mods(ctx, cat):
    import modops, modops_add
    from collections import Counter
    root = mp(ctx)
    _c0 = ctx.profile_dir
    order = {m: i for i, m in enumerate(ordered_mods(_c0))}
    ours = {n for e in cat["entries"] if _X51(e, _QT8) and (n := gnm(e)) in order and nrx(modops_add.CHINESE, n)}
    active = cfs((*active_plugins_list(_c0), *(map(ag('name'), (_X215(ctx) if _X48(ctx) else root).glob("*.es[mpl]")))))
    inis = jn((_X217(p).casefold() for p in pglob(_c0, "*.ini")))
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
            imgs = {f for f in mine if _X693(f)}
            if (idle := not mine - lost[m]) or imgs and lgt(imgs, 5 * len(imgs - lost[m])):
                vapp(out, "no_winning_file" if idle else "few_winning_textures", {"mod": m, "beaten_by": [n for n, _ in by[m].most_common(3)]})
        for bn in mbsas:
            if not {_QR117.sub("", _X84(_pext(bn))) + x for x in _QT5} & active and cfnin(bn, inis):
                vapp(out, "archive_without_loader", {"mod": m, "archive": bn})
        keys = set()
        for f in mpay:
            if not (k := keyed.match(f)) or (key := k[1] or k[2] + ".dll") in known: break
            keys.add(key)
        else:
            if keys: vapp(out, "addon_without_base", {"mod": m, "missing": sorted(keys)})
    return out
PAGES_PER_RUN = 350  # ten batched calls
def plan_review(ctx, entries):
    import modops, modops_owner_click as oc, modops_size as size, modops_sources as src
    cat = read_json_or(ctx.catalogue)
    names = _X83(entries)
    path = m2(ctx, 'modops/renewal-scan-state.json')
    now = time.time()
    from modops_tool_engine import load_tool_registry
    tools = {vget(t, 'source', 'modid') for t in load_tool_registry().values()}
    out = {'adopted': adopt_repicks(ctx, cat), **unused_mods(ctx, cat)}
    idle = {r['mod']: k for k in _QT4 for r in out[k]}
    rows = [e for e in cat['entries'] if _X121(e) and gne(idle, e['name'], 'no_winning_file') and _X109(e, names)
        and (type(gmid(e)) is type(gfid(e)) is int) and _X760(e, tools)]
    stop = []
    seen = _X320(doc := (read_json_or(path) or {}))
    calls = [0]
    got = {}
    ids = _X761(rows)
    due = sk((m for m in ids if now - g0(seen, str(m)) > size.PAGE_FRESH), lambda m: (g0(seen, str(m)), m))[:PAGES_PER_RUN]

    def ask(fn, keys, sink, cap):
        try:
            stop or sink.update(fn(keys, query_fn=modops.nexus_query, sink=sink, calls=calls, cap=cap,
                **{'files_fn' if fn is src._batch_mod_files else 'contents_fn': None}) or {})
        except modops.ModopsError as exc:
            stop.append(str(exc))
        return sink

    def contents(pairs):
        known = ask(src._batch_mod_contents, pairs, {}, 40)
        for mid in {m for m, fid in pairs if fid not in known}:
            got.pop(mid, None)
        return known
    ask(src._batch_mod_files, due, got, 20)
    sizes = _X762(doc) | {'{}:{}'.format(m, f['fileId']): f['sizeInBytes'] for m, fs in got.items() for f in fs if _X285(f)}
    picks = [p for p in size.repick(rows, dict(got), contents, src._resolve_texture_tier(ctx) or '2K') if vne(p, 'code', 'LOWRES') or _X373(p, idle)]
    current = {_X191(e) for e in rows}
    fresh = {_X758(p) for p in picks}
    oc.save_optional(ctx.downloads, 'repicks', lflt(lambda r: _X758(r) in current - fresh and any((_X763(f, r['fileid']) and geq(f,
        'category', 'MAIN') for f in got.get(r['modid'], [{'fileId': r['fileid'], 'category': 'MAIN'}]))), _X757(oc.load_state(ctx.downloads))) + picks)
    write_json(path, {**doc, 'schema': 'modops.renewal-scan-state.v1', 'files': (seen := ({k: v for k, v in seen.items() if int(k) in ids}
        | {str(m): now for m in got})), 'sizes': {k: v for k, v in sizes.items() if m_tup(int, _X4(k)) in current}})
    try:
        if stop:
            raise modops.ModopsError(stop[0])
        ctx._plan_review_renewal_spec = ('active_save', (spec := src.discover_renewal_spec(ctx, discover=True, write=True)))
        upd_k(out, 'renewals ready progress', vl(spec, 'owner_click_needed'), sorted((s for s, r in _X391(spec) if _X392(r))), spec['progress'])
        pfm('[renew] checked {} of {} old files; {} replacement(s) ready for update --renew, {} on the download page', sub2(spec, 'progress', 'checked'),
            sub2(spec, 'progress', 'old'), vl(out, 'ready'), out['renewals'])
    except modops.ModopsError as exc:
        pfm('[plan] Nexus lookup stopped: {}; the next plan goes on from here', exc)
    out['repicks'] = glist(oc.load_state(ctx.downloads), 'repicks')
    pfm('[plan] better files: checked {} of {} Nexus pages; {} on the download page, {} downloaded and used', len(seen), len(ids), vl(out, 'repicks'), vl(out,
        'adopted'))
    print('[plan] ' + jc(('{} {}'.format(vl(out, k), text) for k, text in _QT3)) + ': modops-plan-review.json')
    write_json(pf(ctx, 'modops-plan-review.json'), {'schema': 'modops.plan-review.v1', **out})
    return out
def go_stage(ctx, entries, *, report_fn=None, resolve=None, screen=None, apply_fn=None, clock=None, files=None, contents=None):
    import modops, modops_add, modops_owner_click as owner_click
    clock = clock or time.time
    if gfl(as_dict(_X396(as_dict((catalogue := (modops.load_json(ctx.catalogue) if _X9(ctx) else {}))))), "compat_patches"):
        return {"status": "DISABLED"}
    if geq((report := (report_fn or compat_patch_report)(ctx)), "status", "NO_MASTERLIST") or "candidates" not in report:
        return _unverified("pinned masterlist not available")
    import modops_sources as sources
    selected = {_X45(e) for e in entries or ()}
    reasons = []
    size = _size_of(ctx, catalogue) if catalogue else None
    for item in report["candidates"]:
        if (why := not_selected_reason(item, selected, catalogue, size)) and _X743(item, _QT2):
            upd_k(item, "status not_selected_reason", "TARGET_NOT_SELECTED", why)
            reasons.append(why)
    report["on_disk"] = sorted(sources._dl_index(ctx, [c["nexus_modid"] for c in report["candidates"] if _X435(c, _QT1)])["by_id"])
    rows = lflt(is_dict, _X420(catalogue or {}))
    now = clock()
    before = dict((cache := read_json_dict((cache_path := Path((_c0 := ctx.profile_dir), FILE_CACHE)), encoding="utf-8")))
    for k in [k for k, v in cache.items() if is_dict(v) and _X755(v, _TRANSIENT)]:
        cache.pop(k, None)
    resolve_hub_files(report, active_plugins_list(_c0), {p: e for p, e in _X764(catalogue_index(catalogue)) if cfin(_X284(e), selected)}, files,
        contents, cache=cache, now=now, rules=_X748(ctx),
        rejected={gmid(e) for e in rows if e.get("exclude_reason")} - {gmid(e) for e in rows if _X46(e)})
    if _X742(report):
        report["counts"]["candidates"] = _X765(report)
    summary = mk("status candidates target_not_selected target_not_selected_reasons", "OK", _X765(report), len(reasons), reasons)
    _cache_apply(report, cache, now)
    if (todo := [c for c in report["candidates"] if _X733(c) and ng(c, "cached_miss")]):
        try:
            (resolve or resolve_files)(report)
        except (modops.ModopsError, OSError, ValueError) as exc:
            summary["status"], summary["reason"] = ("UNVERIFIED", f'file list unavailable: {ename(exc)}')
        else:
            _cache_store(report, cache, now, plks(todo, "id"))
        _cache_apply(report, cache, now, stale=True)
    try:
        cache == before or write_json(cache_path, cache, indent=1)
    except OSError:
        pass
    if any((geq(c, "file_check", "API_UNAVAILABLE") for c in report["candidates"] if _X733(c))):
        summary["status"], summary["reason"] = _QT118
    write_report(_c0, report)
    results = []
    if add_urls(report):
        try:
            results = screen_candidates(report, catalogue, screen=screen or modops_add.screen_urls, ctx=ctx)
        except (modops.ModopsError, OSError, ValueError) as exc:
            summary["status"], summary["reason"] = ("UNVERIFIED", "screening failed: {}: {}".format(ename(exc), exc))
    try:
        published = publish_candidates(ctx, catalogue, report, results, apply_fn=apply_fn, per_row_fallback=True)
    except modops.ModopsError as exc:
        upd_k(summary, "status reason", "UNVERIFIED", f'add gate refused: {exc}')
        published = mk("selected applied mismatches needs_fomod_pin refused", [], None, [], [], [])
    if published.get("refused"):
        upd_k(summary, "status refused", "UNVERIFIED", (_c1 := published["refused"]))
        summary["reason"] = f'{len(_c1)} row(s) refused by the add gate: ' + "; ".join(plki(_c1[:2], "reason"))
        for refusal in _c1:
            if not (m := _QR119.search(gs_o(refusal, "key"))):
                continue
            rmid = _X91(m)
            fileid = _X158(m)
            for item in report["candidates"]:
                if veq(item, "nexus_modid", rmid) and _X753(item, fileid):
                    item["status"], item["refused_reason"] = ("REFUSED_BY_GATE", refusal["reason"])
        owner_click.save_state(ctx.downloads, compat_candidates=report["candidates"])
    upd_k(summary, "applied selected mismatches needs_fomod_pin by_status", list(_X754(gmap(published, "applied"))), vl(published, "selected"),
        vl(published, "mismatches"), vl(published, "needs_fomod_pin"), _tally(report["candidates"], "status"))
    if _X742(report):
        upd_k(report["counts"], "candidates candidates_by_status", _X765(report), summary["by_status"])
    write_report(_c0, report)
    try:
        plan_review(ctx, entries)
    except (modops.ModopsError, OSError, ValueError, KeyError, TypeError) as exc:
        pfm("[plan] review of better files unavailable: {}: {}", ename(exc), exc)
    if isf((page_path := dl_p(ctx,
        owner_click.OWNER_CLICK_PAGE))) or (state := owner_click.load_state(ctx.downloads)).get("compat_candidates") or state.get("needs_fomod_pin"):
        owner_click.write_page_with_state(ctx, modops_add.pending_nexus_click_entries(page_path) if isf(page_path) else [])
    return summary
def summary_line(summary):
    return summary["status"] if _X135(summary, _QT0) else (summary["status"] + (' (%s)' % summary['reason'] if _X120(summary)
            else "")) + (f"; candidates {summary['candidates']}, " + jc((f"{k} {v}" for k,
                    v in vit(summary, "by_status"))) + f"; added to the catalogue {vl(summary, 'applied')}" if "by_status" in summary else "")
def write_report(profile_dir, report):
    write_json((path := Path(profile_dir, REPORT_NAME)), report, indent=1)
    return path
_ORIG_LOAD_ML = B.load_masterlist
def _load_masterlist(path, expected_sha256, cache_path=None):
    if B.load_masterlist is not _ORIG_LOAD_ML:
        return B.load_masterlist(path, expected_sha256)
    import marshal, sys
    digest = sha256_bytes((raw := rbytes(path)))
    if expected_sha256 and cfne(digest, expected_sha256):
        raise _bas_MasterlistError('masterlist sha256 {} does not match the pin {}'.format(digest, expected_sha256))
    key = (digest, sys.version_info[:2])
    if cache_path and isf(cache_path):
        try:
            if is_tup((cached := marshal.loads(cache_path.read_bytes()))) and _X286(cached) and _X149(cached, key):
                return _bas_Masterlist(cached[1], digest)
        except (EOFError, ValueError, TypeError, OSError):
            pass
    parsed = B.parse_yaml(dec_s(raw))
    if cache_path:
        try:
            arb_p(cache_path, marshal.dumps((key, parsed), 4))
        except OSError:
            pass
    return _bas_Masterlist(parsed, digest)
def compat_patch_report(ctx, entries=None, *, masterlist_path=None):
    import modops, modops_conflict_patch as cp, modops_conflicts as conflicts, modops_translate as tr
    from modops_stability import LOOT_MASTERLIST_PIN
    try:
        masterlist = _load_masterlist(Path(masterlist_path) if masterlist_path else _X302(ctx),
            LOOT_MASTERLIST_PIN['sha256'], _X307(ctx) if _X134(ctx) else None)
    except (_bas_MasterlistError, OSError, ValueError, KeyError):
        return {'status': 'NO_MASTERLIST'}
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, (enabled := list(conflicts.ordered_mods(ctx.profile_dir))))
    report = build_report(masterlist, (order := cf_keep(conflicts.effective_load_order(uniq([*modops.BASE_MASTERS, *tr.active_plugins(ctx.profile_dir)]),
        visible, implicit=tr._implicit_plugins(ctx)), visible)), visible, make_context(order, visible,
        cp.FileFacts(([_X258(game)] if (game := _X48(ctx)) else []) + [mp(ctx, m) for m in enabled], game), game),
        read_json_or(Path(cat_path)) if (cat_path := _X9(ctx)) and isf(cat_path) else None, enabled)
    report['game_exe_version'] = pe_version(_X486(game)) if game else None
    write_report(ctx.profile_dir, report)
    return report
