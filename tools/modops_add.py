import datetime as dt, urllib.parse, zipfile
from concurrent.futures import ThreadPoolExecutor
from modops_shared import use_shared
use_shared(globals(), 'add_rx')
_CONTENT_EXTS_ALL = (*CONTENT_EXTENSIONS, *(e.upper() for e in CONTENT_EXTENSIONS))
def foreign(name, english=_EN_RE): return bool(FOREIGN.search(text_of(name)) and nrx(english, str(name)) and nrx(CHINESE, str(name)))
def foreign_page(info, *texts):
    return False if nany((og(t, "name", t) == "Translation" for t in gseq(info, "tags"))) else not (CHINESE.search((txt := j1(map(str, (gnm(info), info.get("summary"), *texts))))) or (nrx(FOREIGN, gs_o(info, "name")) and _EN_TR.search(txt)))
def _error(message): return __import__("modops").ModopsError(message)
def _ban(cond, msg):
    if cond: raise _error(msg)
def _unsupported(reason): return {"verdict": "UNSUPPORTED_SOURCE", "reason": reason}
def _table(rules, key, empty): return rules.get(key, empty) if is_dict(rules) else empty
def parse_url(value):
    if (m := _QR100.fullmatch(orig := strip_s(value))): return {"kind": "direct", "repo": m[1], "canonical": orig}
    if nsw(orig, "https://") or any(c.isspace() or c in _QT937 or ord(c) < 32 for c in orig) or orig.startswith("-"):
        return _unsupported("invalid URL argument")
    try:
        host = ((url := urllib.parse.urlsplit(orig)).hostname or "").lower()
        if url.scheme != "https" or url.username or url.password or url.port not in _QT102 or url.fragment:
            return _unsupported("HTTPS canonical URL required")
    except ValueError: return _unsupported("invalid URL")
    if host in _QT24:
        return (_unsupported("Nexus path must be /<game>/mods/<id>") if not (m := NEXUS_PATH.fullmatch(url.path))
                else {"verdict": "REJECT", "reason": "not Special Edition"} if vlow(m, 1) != "skyrimspecialedition"
                else _unsupported("repeated file_id not allowed") if lgt(gl(q := urllib.parse.parse_qs(url.query, keep_blank_values=True), "file_id"), 1)
                else _unsupported("invalid file_id") if (fid := gor(q, "file_id", [None])[0]) is not None and not (fid.isdecimal() and int(fid) > 0)
                else mk("kind modid fileid canonical", "nexus", vi(m, 2), int(fid) if fid is not None else None,
                        f'https://www.nexusmods.com/skyrimspecialedition/mods/{m[2]}'))
    def bad_seg(s): return not s or s.startswith(".") or s.endswith(".") or s.lower() in _QT938
    if not url.query:
        for h, kind, rx, rel_s, err_s in (
            ("github.com", "github", GITHUB_PATH, "/releases/tag/", "noncanonical GitHub owner/repository/tag"),
            ("gitlab.com", "gitlab", _QR9004, "/-/releases/", "noncanonical GitLab repository"),
            ("codeberg.org", "codeberg", GITHUB_PATH, "/releases/tag/", "noncanonical Codeberg owner/repository"),
        ):
            if host == h and (m := rx.fullmatch(url.path)):
                if kind == "gitlab":
                    parts = sp_s(repo := m[1].removesuffix(".git"))
                    tag = _unq(m[2]) if m[2] else None
                else:
                    parts = (m[1], m[2].removesuffix(".git"))
                    repo = f"{parts[0]}/{parts[1]}"
                    tag = _unq(m[3]) if m[3] else None
                return (_unsupported(err_s) if llt(parts, 2) or amap(bad_seg, parts) or (tag and amap(bad_seg, sp_s(tag)))
                        else _unsupported("invalid release tag") if tag and nfm(_QR104, tag)
                        else mk("kind repo tag canonical", kind, repo, tag, f"https://{h}/{repo}" + (f"{rel_s}{tag}" if tag else "")))
    return _unsupported("only Skyrim SE Nexus, GitHub, GitLab and Codeberg supported")
def choose_file(files, selected=None):
    files = [r for r in files if is_dict(r) and gt_i(r, 'fileId') and vgt(r, 'fileId', 0)]
    if selected is not None:
        return ((found := nx((f for f in files if veq(f, 'fileId', selected)))), [] if found else [f'file ID {selected} is not available'])

    def cat_u(f):
        return str(f.get('category', gs(f, 'categoryId'))).upper()
    if leq((main := [f for f in files if cat_u(f) in MAIN]), 1):
        return (main[0], [])
    if not main:
        import modops_sources as src
        return (active[0], []) if leq((active := [f for f in files if cat_u(f) in _ACTIVE_CATS and (not foreign(gnm(f))) and (not src.wrong_build(f))]),
            1) else (non_upd[0], []) if leq((non_upd := [f for f in active if cat_u(f) not in _QT23]), 1) else (prim_act[0],
                []) if leq((prim_act := [f for f in non_upd or active if nrx(src._ADDON_MAIN, '{} {}'.format(gstr(f, 'name'), gstr(f, 'version')))]),
                    1) else (None, ['no unique MAIN file; choose --file-id'])

    def score(item):
        return (3 if OK_RUNTIME.search((lbl := j1((gs_o(item, k) for k in _QT17)))) else 0) - (5 if BAD_RUNTIME.search(lbl) else 0)
    if score((_c0 := (ranks := sk(main, score, rev=True))[0])) > 0 and score(_c0) > score(ranks[1]):
        return (_c0, [])
    import modops_sources as src
    return (prim[0], []) if leq((prim := [f for f in main if not foreign(gnm(f)) and (not src.wrong_build(f)) and nrx(src._ADDON_MAIN, '{} {}'.format(gstr(f,
        'name'), gstr(f, 'version')))]), 1) else (None, ['ambiguous MAIN files: ' + jc(('{} ({})'.format(f['fileId'], gs(f, 'name')) for f in main[:12]))])
def manifest_paths(paths):
    if not paths: return mk('known plugins dlls bsa scripts fomod', False, [], [], [], [], False)
    found = [sl(n) for i in paths if is_text(n := (gor2(i, "filePath", "fileName") or i.get("path") if is_dict(i) else i)) and n]
    return mk('known plugins dlls bsa scripts fomod', True, sorted({pn_of(p) for p in found if cfin(Path(p).suffix, _QT939)}),
            sorted(p for p in found if cf_end(p, ".dll")), sorted(p for p in found if cf_end(p, ".bsa")), sorted(p for p in found
                    if cf_end(p, ".pex")), any("fomod/moduleconfig.xml" in p.casefold() for p in found))
def dlc_rows(rows): return [{"name": n, "dlcName": n, "externalRequirement": True} for r in rows or () if is_dict(r) for n in [gor(gmap(r,
    "gameExpansion"), "name", "DLC")]]
def nexus_metadata(modid):
    import modops
    info = mk('files name author version updated adult description requirements contents metadata_complete', modops.nexus_files(modid), f'Nexus {modid}',
        '', '', None, None, '', [], None, False)
    try:
        data = gmap(modops.nexus_query('query($id:ID!){mod(modId:$id,gameId:1704){name author version updatedAt adultContent description summary tags{name} modCategory{name} mo'
            'dRequirements{nexusRequirements(count:40){nodes{modId modName url notes externalRequirement}}dlcRequirements{gameExpansion{name}}}}}', {'id': str(modid)}), 'mod')
    except (modops.ModopsError, ValueError, TypeError, KeyError):
        data = {}
    if (_c0 := data.get)('name'):
        upd_k(info, 'name author version updated adult description summary tags nexus_category metadata_complete', data['name'], gstr(data, 'author'),
            gstr(data, 'version'), _c0('updatedAt'), _c0('adultContent'), gstr(data, 'description'), gstr(data, 'summary'), glist(data, 'tags'),
            gstr(gmap(data, 'modCategory'), 'name'), True)
    return {**info, 'requirements_unverified': True} if ndict((item := _c0('modRequirements'))) else {**info,
        'requirements': glist(gmap(item, 'nexusRequirements'), 'nodes') + dlc_rows(item.get('dlcRequirements'))}
def nexus_file_contents(modid, fileid, *, page=80, max_pages=25, raise_on_api_error=False):
    import modops
    query = 'query($file:Int!,$offset:Int!){{all:modFileContents(filter:{{{}}},count:25){{totalCount nodes{{modId filePath}}}} sel:modFileContents(filter:{{op:AND,{},{}}},count:{},offset:$offset){{totalCount nodes{{modId filePath}}}}}}'.format((base := 'fileId:[{value:$file}],gameId:[{value:1704}]'), base, 'filter:[{{op:OR,fileExtensionExact:[{}],fileNameWildcard:[{}]}}]'.format(','.join((f'{{value:"{e}"}}' for e in _CONTENT_EXTS_ALL)), ','.join(('{value:"%s"}' % n for n in CONTENT_NAMES))), int(page))
    try:
        found = []
        sample = []
        offset = 0
        for _ in range(max_pages):
            every = gmap((res := modops.nexus_query(query, {'file': int(fileid), 'offset': offset})), 'all')
            nodes, total = gg(gmap(res, 'sel'), 'nodes totalCount')
            if nlist(nodes) or nint(total):
                return
            if offset == 0:
                if not (sample := lflt(is_dict, glist(every, 'nodes'))) or nint(every.get('totalCount')):
                    return
            if any((ndict(n) or gs_s(n, 'modId') != str(modid) for n in nodes + sample[:1])):
                return
            found.extend(nodes)
            offset += len(nodes)
            if offset >= total or not nodes:
                return found or sample if offset >= total else None
    except modops.ModopsError:
        if raise_on_api_error:
            raise
    except _E_KTV:
        pass
    return
def github_metadata(repo, tag):
    import modops
    path = f"/releases/tags/{_uquote(tag, safe='')}" if tag else '/releases?per_page=5'
    try:
        rel = modops.request_json('https://api.github.com/repos/{}{}'.format(repo, path))
    except modops.ModopsError as exc:
        if not (moved := _QR105.search(vs(ga(exc.__cause__, 'args') or ('',), -1))):
            raise
        rel = modops.request_json('https://api.github.com{}{}'.format(moved[0], path))
    if is_list(rel):
        rel = next((r for r in rel if ng(r, 'prerelease')), rel[0] if rel else {})
    return mk('repo name author version updated adult description files contents metadata_complete', now[1] if (now := _QR106.match(gs_s(rel,
        'html_url'))) else repo, sp_s(repo)[-1], sp_s(repo)[0], rel.get('tag_name') or tag or '', rel.get('published_at'), False, gstr(rel,
            'body'), [a for a in glist(rel, 'assets') if extl_in(Path(gs(a, 'name')), _QT940)], None, True)
def _existing(catalogue):
    return ((entries := lflt(is_dict, gl(catalogue, "entries"))), {e["modid"]: e for e in entries if gt_i(e, "modid") and vgt(e, "modid", 0)})
def _requirement_unavailable(entry, target_size):
    return "disabled" if gfl(entry, "enabled") or entry.get("keep_disabled") else "above the selected size" if nint((tier := entry.get("tier",
        1000))) or tier > target_size else None
def _provided_requirement(catalogue, rules, modid, target_size):
    return _QT107 if ntext((prov := og(_table(rules, "provided_requirements", {}),
        str(modid)))) or not prov else _QT108 if prov in _QT22 else _QT107 if (match := nx((e for e in _existing(catalogue)[0] if gcf(e,
        "name") == prov.casefold()))) is None or _requirement_unavailable(match, target_size) else (True, match["name"])
def _provided_offsite(rules, dependency):
    if ndict((table := _table(rules, "provided_requirements", {}))) or ng(dependency, "externalRequirement"): return False
    try: host = (urllib.parse.urlsplit(gs_o(dependency, "url")).hostname or "").casefold()
    except ValueError: return False
    return bool(host) and any(is_text(k) and k.startswith("host:") and v == "bootstrap"
            and (host == k[5:].casefold() or host.endswith("." + k[5:].casefold())) for k, v in table.items())
def selection_key(row):
    return "{}#{}".format(gstr(row, "url"), fid if is_int((fid := row.get("file_id"))) else 0)
def _all_exclusive_groups(rules):
    base = lflt(is_dict, _table(rules, "exclusive_groups", []))
    seen = {g.get("group") for g in base if g.get("group")}
    try: extra = gseq(__import__("modops_sources")._slots_ro(), "exclusive_groups")
    except _E_OV: extra = ()
    return base + [g for g in extra if is_dict(g) and gnin(g, "group", seen)]
def _exclusive(catalogue, rules, modid, *, name='', category=''):
    groups, (entries, _), excluded = (_all_exclusive_groups(rules), _existing(catalogue), _QT21)
    for item in groups:
        if ndict(item):
            continue
        members = set(filter(is_int, gt(item, 'modids')))
        inst_names = smap(cf, gt(item, 'mod_names'))
        if not (matches := (modid in members)) and nrx(excluded, name):
            try:
                matches = bool(_rsearch(gor(item, 'match_words', '(?!)'), name, _RI) or _rsearch(gor(item, 'category_words', '(?!)'), str(category), _RI))
            except _rerr:
                continue
        if not matches:
            continue
        if (present := [gnm(r) for r in entries if gt1(r, 'enabled') and (gin(r, 'modid', members) or cfin(gs(r, 'name'), inst_names)) and gne(r, 'modid',
            modid)]):
            return (item.get('group', 'exclusive'), present[:5])
    return (None, [])
def _exclusive_hard(rules, group, modid):
    return any(is_dict(i) and geq(i, "group", group) and gis(i, "hard")
               and is_int(modid) and modid in gt(i, "modids") for i in _all_exclusive_groups(rules))
def exclusive_conflicts(rules, rows):
    found = []
    for item in _all_exclusive_groups(rules):
        if nlist((sides := (item.get("hard_sides") if is_dict(item) and gis(item, "hard") else None))):
            continue
        if lge((hit := [names for side in sides for ids in [set(filter(is_int,
            side)) if is_list(side) else set()] for names in [[gnm(r) for r in rows if is_dict(r) and gt1(r, "enabled")
            and gin(r, "modid", ids)]] if names]), 2):
            ap(found, item.get("group", "exclusive"), gs(item, "reason"), [n for ns in hit for n in ns])
    return found
def _reason(row, message, verdict=None):
    blocking = sdl(row, "blocking")
    if message.startswith(_QT20) and message not in blocking:
        blocking.append(message)
    if message not in row["reasons"]:
        if llt(row["reasons"], 5): vapp(row, "reasons", message)
        elif verdict in _QT19: row["reasons"][-1] = message
    order = mk('ACCEPT REVIEW NEEDS_CHOICE UPDATE_AVAILABLE ALREADY_INSTALLED REJECT UNSUPPORTED_SOURCE', 0, 1, 2, 3, 3, 4, 4)
    if verdict and vge(order, verdict, order[row["verdict"]]): row["verdict"] = verdict
    return row
def _describe(row, info, fallback): row.update(name=str(gor(info, "name", fallback)), **pick_g(info, _QT18))
def _row_from_source(parsed, info, chosen, manifest):
    from modops_sort import entry_category
    name = str(gnm(info) or parsed.get('repo') or '')
    name = name if not (ver := str((_c0 := chosen.get)('version') or info.get('version') or '')) or ver in name else '{} {}'.format(name, ver)
    row = mk('name kind version file_name file_version plugins light category requires cht runtime_evidence why sources archive', name, parsed['kind'], ver,
        gs_o(chosen, 'name'), ver, (plugs := manifest['plugins']), True if plugs and all((cf_end(p, '.esl') for p in plugs)) else False if plugs else None,
        entry_category({'name': name}), [], None, 'metadata only; installed headers unverified', 'added by owner URL ' + dt.date.today().isoformat(),
        [parsed['canonical']], '')
    if veq(parsed, 'kind', 'nexus'):
        row.update(modid=parsed['modid'], fileid=chosen['fileId'], **{'size_bytes': int(size)} if (size := gs_s(chosen, 'sizeInBytes')).isdecimal() else {})
        vapp(row, 'sources', '{}?tab=files&file_id={}'.format(parsed['canonical'], chosen['fileId']))
    else:
        dig = text_of(_c0('digest'))
        if is_int(_c0('size')):
            row['size_bytes'] = chosen['size']
        row.update(**{'repo': parsed['repo'], 'tag': ver} if veq(parsed, 'kind', 'github') else {},
            sha256=dig[7:].lower() if _rfull('sha256:[a-fA-F0-9]{64}', dig) else '', archive=text_of(_c0('name')), url=text_of(_c0('browser_download_url')))
    return row
def _check_dll_runtime(result, evidence, is_github=False):
    good = rx_b(OK_RUNTIME, evidence)
    bad = rx_b(BAD_RUNTIME, evidence)
    if good and bad: _reason(result, "GitHub DLL asset has mixed old/current runtime" if is_github else "selected DLL file mixes old and current runtime", "REVIEW")
    elif bad: _reason(result, "DLL legacy/VR-only" if is_github else "SKSE DLL supports only legacy or VR runtime", "REJECT")
    elif not good: _reason(result, "DLL runtime unverified" if is_github else "DLL runtime not proven; header gate after download", "REVIEW")
def screen_one(url, catalogue, *, nexus=nexus_metadata, github=github_metadata, rules=None, file_id=None, ctx=None, depth=0, visited=None, cache=None,
    additional_file=False, budget=None):
    import modops
    from modops_size import selected_size, tier_budget_table
    from modops_sources import requirement_modid
    parsed = parse_url(url)
    cache = nn(cache, {})
    result = mk('url verdict tier name author version updated adult file_id files reasons blocking requires_modids also_needed manifest entry', url,
    'ACCEPT', (target_size := selected_size(ctx, catalogue)), '', '', '', None, None, None, [], [], [], [], [], None, None)
    if 'verdict' in parsed:
        return _reason(result, parsed['reason'], parsed['verdict'])
    entries, ids = _existing(catalogue)

    def _prep(info_, chosen_, idx_):
        man = manifest_paths(idx_)
        ent = {**_row_from_source(parsed, info_, chosen_, man), 'tier': target_size}
        __import__('modops_sources').auto_wire_edges(ent, entries, paths=idx_, manifest=man, wire_requires=False)
        upd_k(result, 'manifest entry', man, ent)
        return man
    if veq(parsed, 'kind', 'nexus'):
        if (modid := parsed['modid']) in (visited := (set() if visited is None else set(visited))):
            return _reason(result, 'cyclic requirement', 'REVIEW')
        visited.add(modid)
        try:
            if ('nexus', modid) not in cache:
                cache['nexus', modid] = nexus(modid)
            info = cache['nexus', modid]
        except (modops.ModopsError, OSError, ValueError) as exc:
            return _reason(result, 'Nexus metadata unavailable: ' + ename(exc), 'REVIEW')
        _describe(result, info, f'Nexus {modid}')
        files = glist(info, 'files')
        result['files'] = [mk('file_id name category version description', f.get('fileId'), gnm(f), f.get('category'), f.get('version'),
    f.get('description')) for f in files if is_dict(f)]
        chosen, notes = choose_file(files, nn(file_id, parsed['fileid']))
        if chosen is None:
            return _reason(result, notes[0] if notes else 'file choice required', 'NEEDS_CHOICE')
        result['file_id'] = (_k0 := chosen['fileId'])
        if (idx := g2(info, 'contents_by_file', _k0, (_c0 := info.get)('contents'))) is None and nexus is nexus_metadata:
            idx = nexus_file_contents(modid, _k0)
        manifest = _prep(info, chosen, idx)
        if gis(chosen, 'light_flag'):
            result['entry']['light'] = True
        for cond, msg, verd in ((not gf(info, 'metadata_complete'), 'mod name, author or metadata not fully verified', 'REVIEW'),
    (_c0('requirements_unverified'), 'requirements metadata unavailable; cannot prove masters', 'REVIEW'), (nv(manifest, 'known'),
    'archive contents unverified; inspect after owner download', 'REVIEW'), (foreign_page(info,
    gnm(chosen)), 'translation page in another language', 'REJECT'), (gis(info, 'adult'), 'adult content requires review', 'REVIEW')):
            if cond:
                _reason(result, msg, verd)
        fkey = f'{modid}:{_k0}'
        locks = _table(rules, 'fomod_locks', {})
        if manifest['fomod'] and (not (_table(rules, 'fomod_choices', {}).get(fkey) or locks.get(fkey) or locks.get(vget(result, 'entry', 'name')))):
            _reason(result, 'FOMOD choices need pinned options before install', 'REVIEW')
        if manifest['dlls']:
            _check_dll_runtime(result, j1((gs_o(chosen, k) for k in _QT17)))
        already = ids.get(modid)
        if additional_file and already is not None:
            if any((geq(e, 'modid', modid) and geq(e, 'fileid', _k0) for e in entries)):
                return _reason(result, 'this Nexus file is already in the catalogue', 'ALREADY_INSTALLED')
            already = None
            _reason(result, 'additional file of an installed mod', None)
        if additional_file:
            if cfnin((flbl := str(gor(chosen, 'name', _k0))), (nm := sub2(result, 'entry', 'name')).casefold()):
                nm = '{} - {} {}'.format(result['name'], flbl, gstr(chosen, 'version')).strip()
            result['entry']['name'] = '{} (file {})'.format(nm, _k0) if cfin(nm, {gcf(e, 'name') for e in entries}) else nm
        if already is not None:
            verdict = 'UPDATE_AVAILABLE' if gt_i(already, 'fileid') and vlt(already, 'fileid', _k0) else 'ALREADY_INSTALLED'
            return _reason(result, 'mod already installed; use update' if verdict == 'UPDATE_AVAILABLE' else 'Nexus mod ID already in catalogue', verdict)
        group, prior = (None, []) if additional_file else _exclusive(catalogue, rules, modid, name=result['name'], category=_c0('category')
    or _c0('categories') or '')
        if prior:
            _reason(result, 'exclusive {}: replaces {}'.format(group, jc(prior)), 'REJECT' if _exclusive_hard(rules, group, modid) else 'REVIEW')
        for opp_grp, _, opp in exclusive_conflicts(rules, entries + [{'name': '', 'modid': modid}]):
            if '' in opp:
                _reason(result, 'exclusive {}: incompatible with {}'.format(opp_grp, jc(filter(None, opp))), 'REJECT')
        owners = {p.casefold(): e['name'] for e in entries for p in gl(e, 'plugins') if is_text(p) and gnin(e, 'kind', _QT16)}
        if 2 * len((collision := cf_keep(manifest['plugins'], owners))) < vl(manifest, 'plugins'):
            result['entry']['plugins'] = excl(sub2(result, 'entry', 'plugins'), collision)
            result['entry']['requires'] += sorted({cv(owners, p) for p in collision})
        elif collision:
            _reason(result, 'duplicate plugin ' + jc(collision[:4]), 'REJECT')
        for dep in () if additional_file else glist(info, 'requirements'):
            if ndict(dep):
                continue
            if is_int((depid := requirement_modid(dep))) and depid > 0 and (depid not in result['requires_modids']):
                vapp(result, 'requires_modids', depid)
            if is_int(depid) and depid > 0 and ng(dep, 'externalRequirement'):
                provided, provider = _provided_requirement(catalogue, rules, depid, target_size)
                if provided:
                    if provider:
                        sub2(result, 'entry', 'requires').append(provider)
                elif depid in ids:
                    if (unavail := _requirement_unavailable(ids[depid], target_size)):
                        _reason(result, 'required Nexus mod {} is in the catalogue but {}'.format(depid, unavail), 'REVIEW')
                    else:
                        sub2(result, 'entry', 'requires').append(sub2(ids, depid, 'name'))
                elif depth >= 2:
                    vapp(result, 'also_needed', {'modid': depid, 'verdict': 'REVIEW'})
                    _reason(result, 'requirement recursion >2 needs review', 'REVIEW')
                else:
                    vapp(result, 'also_needed', (sub := screen_one(f'https://www.nexusmods.com/skyrimspecialedition/mods/{depid}', catalogue, nexus=nexus,
    github=github, rules=rules, ctx=ctx, depth=depth + 1, visited=visited, cache=cache, budget=budget)))
                    if veq(sub, 'verdict', 'ACCEPT') and sub['entry']:
                        sub2(result, 'entry', 'requires').append(sub2(sub, 'entry', 'name'))
                    else:
                        _reason(result, f'required Nexus mod {depid} not accepted', 'REVIEW')
            elif gcf(dep, 'dlcName') in BASE_DLC or _provided_offsite(rules, dep):
                continue
            else:
                vapp(result, 'also_needed', {'name': dep.get('name', 'external/DLC'), 'verdict': 'REVIEW'})
                _reason(result, 'off-site or DLC requirement', 'REVIEW')
        _reason(result, 'CHT by fill pipeline; translation unverified', None)
    else:
        try:
            info = github(parsed['repo'], parsed.get('tag'))
        except (modops.ModopsError, OSError, ValueError) as exc:
            return _reason(result, 'GitHub metadata unavailable: ' + ename(exc), 'REVIEW')
        _describe(result, info, parsed['repo'])
        if any((gcf(e, 'repo') == cfk(parsed, 'repo') for e in entries)):
            return _reason(result, 'GitHub repository already installed', 'ALREADY_INSTALLED')
        files = [f for f in glist(info, 'files') if is_dict(f) and extl_in(Path(gs(f, 'name')), _QT15)]
        result['files'] = [{'name': gnm(f), 'digest': f.get('digest')} for f in files]
        if lne(files, 1):
            return _reason(result, 'GitHub release needs one unambiguous archive', 'NEEDS_CHOICE')
        manifest = _prep(info, (chosen := files[0]), info.get('contents'))
        if ng(result['entry'], 'sha256'):
            _reason(result, 'publisher SHA256 missing; cannot be added until the release publishes a SHA256', 'REVIEW')
        if nv(manifest, 'known'):
            _reason(result, 'archive contents unverified', 'REVIEW')
        if manifest['dlls']:
            _check_dll_runtime(result, j1((gs_o(chosen, k) for k in _QT941)) + ' ' + gs_o(info, 'version'), is_github=True)
    if result['entry'] and vin(result, 'verdict', _QT1):
        if not (known_m := g2(result, 'manifest', 'known')):
            _reason(result, 'plugin count unknown; budget assumes 1 full', 'REVIEW')
        table = budget([result['entry']]) if budget else tier_budget_table({**catalogue, 'entries': list(gt(catalogue, 'entries')) + [result['entry']]},
    ctx=ctx, max_size=target_size)
        overflow = nx((r for r in table if r['over']))
        assumed = 0 if known_m else 1
        if overflow is None and table and (sub2(table, -1, 'full') + assumed > sub2(table, -1, 'full_limit')):
            overflow = {**last(table), 'full': sub2(table, -1, 'full') + assumed}
        if overflow:
            _reason(result,
    'capacity exceeded at selected size {}: full {}/{}, light {}/{}; no higher tier can bypass fixed plugin limits; verify installed headers or select an ESL/pluginless variant'.format(target_size, overflow['full'], overflow['full_limit'], overflow['light'], overflow['light_limit']), 'REJECT')
    return result
def screen_urls(urls, catalogue, **kwargs):
    cache = {}
    rows = {}
    for url in urls:
        if (row := screen_one(url, catalogue, cache=cache, **kwargs)).get("entry") and veq(row["entry"], "kind", "nexus"):
            row["url"] = parse_url(url)["canonical"]
        rows.setdefault(selection_key(row), row)
    return lvals(rows)
def screened_rows(results):  # each mod once, after what it needs
    rows = {}
    def walk(row):
        for dep in gseq(row, "also_needed"): walk(dep)
        if gno(row, "entry") or ng(row, "url"): return
        upd_k(row, 'selection_key kind tier', selection_key(row), gor(row, "kind", "mod"), vget(row, "entry", "tier", row.get("tier")))
        rows.setdefault(row["selection_key"], row)
    for res in results: walk(res)
    return lvals(rows)
def pending_nexus_click_entries(page):  # the state file beside the page is the record
    import modops_owner_click as owner_click
    return [{**e, "pending": True} for e in gseq(owner_click.load_state(Path(page).parent), "required") if is_dict(e)] if isf(page) else []
def _selected_entry(row):
    src = row["entry"]
    entry = {k: v for k, v in src.items() if k in ENTRY_FIELDS}
    if "verdict" in (parsed := parse_url(row.get("url"))) or vne(parsed, "kind", entry.get("kind")):
        raise _error("report source identity is inconsistent")
    if veq(parsed, "kind", "nexus"):
        if nint((fid := gfid(entry))) or fid <= 0 or gne(entry, "modid", parsed["modid"]) or gnin(row, "file_id", (None, fid)):
            raise _error("Nexus report file ID/source identity changed")
    elif veq(parsed, "kind", "github"):
        tag, archive = gg(entry, "tag archive")
        if cfne((repo := gs_o(entry, "repo")), cfk(parsed, "repo")):
            raise _error("GitHub report repository changed")
        if ntext(tag) or not tag or ntext(archive) or (not archive) or (archive in _QT938) or ("/" in archive) or ('\\' in archive):
            raise _error("GitHub archive tag/asset unverified")
        if gne(entry, "url", "https://github.com/{}/releases/download/{}/{}".format(repo, _uquote(tag, safe=""), _uquote(archive, safe=""))) or nfm(_QR9012,
            gs_o(entry, "sha256")):
            raise _error("GitHub archive host/repo/hash unverified")
    elif nfm(_QR9012, gs_o(src, "sha256")) or vne(parsed, "canonical", "archive:{}/{}".format(src["sha256"], src.get("archive"))):
        raise _error("archive source changed since the check")
    return entry
def apply_selected(ctx, catalogue, results, *, include_review=False, selected_keys=None, budget=None):
    import modops
    from modops_size import selected_size
    target_size = selected_size(ctx, catalogue)
    selected_set = {selection_key(r) for r in results if r.get("entry") and geq(r, "verdict", "ACCEPT")
        and r.get("url")} if selected_keys is None else set(selected_keys)
    if selected_keys is not None and (not selected_set):
        raise _error("add requires unique explicitly selected report rows")
    visible = screened_rows(results)
    if selected_set - {r["selection_key"] for r in visible if r.get("entry") and r.get("selection_key")}:
        raise _error("selected report row/file ID no longer exists")
    chosen = []
    for row in visible:
        if not (key := row.get("selection_key")) or key not in selected_set:
            continue
        if vnin(row, "verdict", _QT1):
            raise _error("selected row was not eligible: " + key)
        if veq(row, "verdict", "REVIEW") and (not include_review):
            raise _error("REVIEW row requires explicit --include-review: " + key)
        chosen.append(row)
    if not (new_entries := lmap(_selected_entry, chosen)):
        return mk("applied backup manual_page size", [], None, None, target_size)
    sel_ids = {vget(r, "entry", "modid") for r in chosen if is_int(vget(r, "entry", "modid"))}
    inst_ids = {e["modid"] for e in lflt(is_dict, gt(catalogue, "entries")) if gt_i(e, "modid") and vgt(e, "modid", 0)
        and (_requirement_unavailable(e, target_size) is None)}
    table = _table((rules := (getattr(ctx, "rules", {}) or {})), "provided_requirements", {})
    inst_ids |= {int(k) for k in as_dict(table) if str(k).isdecimal() and _provided_requirement(catalogue, rules, int(k), target_size)[0]}
    for row, entry in zip(chosen, new_entries):
        if (missing := excl(gt(row, "requires_modids"), sel_ids | inst_ids)):
            raise _error("required Nexus dependency modid {} not ticked or enabled at the selected size for {}".format(missing, sub2(row, "entry", "name")))
        if any(("requirements metadata unavailable" in str(r) for r in glist(row, "blocking") + glist(row, "reasons"))):
            raise _error(f"requirements metadata unavailable for {sub2(row, "entry", "name")}")
        entry["tier"] = target_size
    try:
        updated, additions, _, budget = modops.grow_plan(catalogue, {"entries": new_entries}, ctx=ctx, measured=budget and budget(new_entries)[0])
    except modops.ModopsError as exc:
        raise _error("add at size {} failed its fixed budget/dependency gate: {}".format(target_size, exc)) from exc
    if budget["full"] + (unknown := sum((not g2(r, "manifest", "known",
        False) for r in chosen))) > (limit := ((policy := modops.plugin_budget_policy(catalogue))["hard_full"] - policy["reserve_full"])):
        raise _error("add selected size {} exceeds fixed plugin budget: full {}/{} (including {} assumed unknown-manifest full slots)".format(target_size,
            budget["full"] + unknown, limit, unknown))
    page = dl_p(ctx, "modops-nexus-click.html")
    backup = (original := Path(ctx.catalogue)).with_name("{}.backup-{}-{}".format(original.name, modops.now(), os.urandom(3).hex()))
    try:
        pending = pending_nexus_click_entries(page)
    except _E_OV as exc:
        raise _error("cannot safely merge existing owner-click page") from exc
    shutil.copy2(original, backup)
    old_page = page.read_bytes() if isf(page) else None
    nexus = by_geq(additions, "kind", "nexus")
    try:
        modops.write_catalogue(original, updated)
        if nexus or pending:
            import modops_owner_click as owner_click
            owner_click.write_page_with_state(ctx, pending + nexus)
    except BaseException:
        shutil.copy2(backup, original)
        if old_page is not None:
            modops.atomic_replace_bytes(page, old_page)
        elif isf(page):
            page.unlink()
        raise
    return mk("applied backup manual_page size", plk(additions, "name"), str(backup), str(page) if pending or nexus else None, target_size)
# One question, one answer: does this mod fit my list? Facts first, then System One and Claude for what facts leave open.
REPO_ROOT = REPO_ROOT
JUDGE = read_json(REPO_ROOT / 'config/add-rules.json')
ARCHIVES = _QT14
SAY = dict(JUDGE["zh"])
DATA_PATH = _rcomp(rf"(?:^|/)((?:{JUDGE['folders']})/.+)$", _RI)
def speak(ctx): return SAY.update(JUDGE["en" if getattr(ctx, "lang", "zh") == "en" else "zh"]) or SAY["en"]  # 1: English
def reason(start): return next(r[1 + SAY["en"]] for r in JUDGE["refuse"] if veq(r, 0, start))
def listed(names): return SAY["between"].join(names)
class Verdict(Exception): """(kind, name or reason, sentence): nothing later can change it."""
def file_rows(modid, fileid, *, raise_on_api_error=False):
    import modops

    def part(k):
        return 'p{}:modFileContents(filter:{{fileId:[{{value:{}}}],gameId:[{{value:1704}}]}},count:80,offset:{}){{totalCount nodes{{modId filePath fileSize}}}}'.format(k, int(fileid), 80 * k)
    try:
        rows = vlist((first := modops.nexus_query('query{' + part(0) + '}', {})['p0']), 'nodes')
        for i in range(1, min((pages := (-(-first['totalCount'] // 80))), 41), 10):
            rows += [n for p in modops.nexus_query('query{' + j1(map(part, range(i, min(i + 10, pages)))) + '}', {}).values() for n in p['nodes']]
        if pages > 41:
            rows += nexus_file_contents(modid, fileid, raise_on_api_error=raise_on_api_error) or []
    except modops.ModopsError:
        if raise_on_api_error:
            raise
        return
    except _E_KTV:
        return
    return rows if rows and all((gs_s(r, 'modId') == str(modid) for r in rows)) else None
def archive_rows(ctx, path): return _listing(ctx, path, fmns(path))
@functools.lru_cache(256)
def _listing(ctx, path, _changed):
    import modops
    if zipfile.is_zipfile(path):
        with _ZipFile(path) as z:
            return [{'filePath': i.filename, 'fileSize': i.file_size} for i in z.infolist() if nisd(i)]
    try:
        text = modops._run_7z(modops.ensure_7zip(ctx), ['l', '-slt', '-ba', '-sccUTF-8', '--', str(path)], path.name, 'listing').replace('\r\n', '\n')
    except (modops.ModopsError, UnicodeError):
        raise Verdict('no', SAY['broken']) from None
    return [{'filePath': sl(f['Path']), 'fileSize': f.get('Size')} for f in [dict((line.partition(' = ')[::2] for line in block.splitlines())) for block in text.split('\n\n')] if f.get('Path') and gne(f, 'Folder', '+') and nsw(gs(f, 'Attributes'), 'D')]
def data_paths(rows):
    return {(m[1] if (m := DATA_PATH.search(p)) else last(p.rsplit('/', 1))).casefold(): gi0(r, 'fileSize') for r in rows for p in [sl(gs_o(r, 'filePath'))]}
def _unpack(ctx, path, out, *names):
    import modops
    if zipfile.is_zipfile(path):
        with _ZipFile(path) as z: z.extractall(out, [i for i in z.infolist() if cf_end(i.filename, names)])
    else: modops._run_7z(modops.ensure_7zip(ctx), ["x", "-aoa", "-y", "-r", f"-o{out}", "--", str(path), *("*" + n for n in names)], path.name, "extraction")
def chosen_plugins(ctx, path, entry, rows, asked=()):
    import modops
    from modops_systemone import decide_fomod_choice
    active = functools.partial(modops.fomod_file_active, ctx)
    fomod = manifest_paths(rows)['fomod']

    def decide(row, question):
        if (got := (ga(ctx, '_fomod_decider') or decide_fomod_choice)(row, question)):
            return got
        asked.append(question['group_name'])
        return [sub2(question['candidates'], 0, 'name')]
    with _TempDir(prefix='modops-add-') as tmp:
        raw = Path(tmp, 'raw')
        (out := Path(tmp, 'out')).mkdir()
        for p in (modops.safe_target(raw, sl(r['filePath'])) for r in rows):
            mkdirp(p)
            if fomod:
                p.touch()
        try:
            _unpack(ctx, path, raw, '.esp', '.esm', '.esl', 'moduleconfig.xml')
            modops._assemble_decided(raw, out, ga(ctx, 'rules') or {}, entry, decide, active_file=active, installed_file=lambda rel: active(rel)
                or modops.fomod_file_installed(ctx, rel))
            return {p.name: extl_eq(p, '.esl') or bool(modops._plugin_header(p)['flags'] & 512) for p in out.iterdir() if extl_in(p, _QT6)}
        except (modops.ModopsError, OSError, ValueError, struct.error):
            return
def dlls_run(ctx, path):  # the real headers: False when no SKSE plugin in the archive accepts this game
    from modops_stability import parse_skse_version
    with _TempDir(prefix="modops-add-") as tmp:
        _unpack(ctx, path, tmp, ".dll")
        seen = [r for r in map(parse_skse_version, Path(tmp).rglob("*.dll")) if ng(r, "skse_exports_absent")]
    return not seen or any(plki(seen, "compatible"))
def find_source(ctx, text, search):
    import modops
    text = strip_s(text).strip('"')
    if _QR112.match(text):
        if text.lower().startswith('file:'):
            raw_p = _unq((u := urllib.parse.urlsplit(text)).path + (f'#{u.fragment}' if u.fragment else ''))
            path = Path('//{}{}'.format(u.netloc, raw_p)) if u.netloc and cfne(u.netloc, 'localhost') else Path(raw_p.lstrip('/') if _rm('^/[a-zA-Z]:',
                raw_p) else raw_p)
        else:
            path = Path(text)
        if nisf(path) or extl(path) not in ARCHIVES:
            raise Verdict('no', SAY['missing'])
        try:
            hit = nx(iter(modops.nexus_hash_batch([(d := hash_file(path, 'md5'))])[d]))
        except modops.ModopsError:
            raise Verdict('busy', reason('Nexus metadata')) from None
        return (parse_url('https://www.nexusmods.com/skyrimspecialedition/mods/{}?file_id={}'.format(hit['modId'], hit['fileId'])),
            path) if hit else (parse_url('archive:{}/{}'.format(hash_file(path), path.name)), path)
    if (m := _QR114.search(text)):
        game, kind, mid = (m[i] or m[i + 3] for i in _QT13)
        if kind.lower() == 'collections':
            raise Verdict('no', SAY['collection'])
        if game.lower() not in _QT12:
            raise Verdict('no', SAY['oldrim' if game.lower() == 'skyrim' else 'other_game'])
        return (parse_url(f'https://www.nexusmods.com/skyrimspecialedition/mods/{mid}' + (f'?file_id={fid[1]}' if (fid := _QR115.search(text)) else '')),
            None)
    if (m := _QR116.search(text)):
        if 'verdict' not in (parsed := parse_url('https://github.com/{}/{}'.format(m[1], m[2].removesuffix('.git'))
            + (f'/releases/tag/{m[3]}' if m[3] else ''))):
            return ({**parsed, 'asset': _unq(vor(m, 4, ''))}, None)
    if '://' in text or _QR117.match(text):
        raise Verdict('no', SAY['site'], SAY['site_hint'])
    from modops_size import subject
    from modops_sources import _VER, _norm_title
    from modops_sort import _ADDON
    normed = _QR119.sub(' ', _QR9008.sub(' ', _SEARCH_NOISE.sub(' ', _VER.sub('', (clean := _QR118.sub(' ', text).strip()))))).strip()
    words = [w for w in normed.split() if lge(w, 3)]
    queries = uniq((q for q in (clean, _VER.sub('', clean).strip(), normed, j1(words[:2]) if lge(words, 3) else '') if lgt(q, 2)))
    found = []
    try:
        for q in queries:
            if (found := search(q)):
                break
    except modops.ModopsError:
        raise Verdict('busy', reason('Nexus metadata')) from None
    if (qtoks := set(_QR120.findall(clean.casefold()))):
        found = [n for n in found if qtoks & set(_QR120.findall(gcf(n, 'name')))] or found

    def _rank(n):
        ntoks = set(_QR120.findall((nm := gs_o(n, 'name')).casefold()))
        return (_norm_title(nm) == _norm_title(clean) or (leq(qtoks, 1) and qtoks <= ntoks and nrx(_ADDON, nm)), len(qtoks & ntoks) / max(1,
            len(qtoks)) >= 1.0, nrx(_ADDON, nm), gnum(n, 'endorsements'), -len(subject(nm) - subject(clean)))
    if (best := max(found, key=_rank, default=None)) is None:
        raise Verdict('no', SAY['not_found'], SAY['not_found_hint'])
    return (parse_url(f"https://www.nexusmods.com/skyrimspecialedition/mods/{best['modId']}"), None)
def overlaps(root, mods, paths):
    tree = {}
    hits = {}
    for p in paths:
        *dirs, leaf = sp_s(p)
        node = tree
        for d in dirs:
            node = sdd(node, d)
        add_s(node, "", leaf)

    def walk(node, rel, left):
        for m in left if "" in node else ():
            try:
                (same := (node[""] & cfs(os.listdir(_pjoin(root, m, rel))))) and hits.setdefault(m, set()).update((rel + n for n in same))
            except OSError:
                pass
        for d, sub in node.items():
            if d and (kept := [m for m in left if _op_isd(_pjoin(root, m, rel, d))]):
                walk(sub, f'{rel}{d}/', kept)
    walk(tree, "", list(mods))
    return hits
def _budget(ctx, catalogue, lights):
    import modops
    cap = og(read_json_or(pf(ctx, 'modops-capacity.json')), 'budget_measurement')
    policy = modops.plugin_budget_policy(catalogue)
    if ndict(cap):
        return

    def names(rows):
        return {p.casefold() for e in rows for p in gseq(e, 'plugins')}
    rows = lflt(running, (_k1 := catalogue['entries']))
    new = [e for e in _k1 if running(e) and nisd(ent_dir(ctx, e))]
    gone = names((e for e in _k1 if not running(e))) - names(rows)
    lights = {**{p.casefold(): on for job in gseq(read_json_or(pf(ctx, STATE)) or {}, 'pending') for p, on in gmit(job, 'lights')}, **{p.casefold(): on for p,
        on in lights.items()}}

    def table(entries):
        now = {n: False for n in lights if not n.endswith(_QT939)} | {n: r['light'] for r in gseq(cap, 'measured_plugin_classes') if (n := cfk(r,
            'plugin')) not in gone}
        for e in (*new, *entries):
            for p in names([e]):
                now.setdefault(p, lights.get(p, gis(e, 'light') or p.endswith('.esl')))
        light = sum(now.values())
        return [{**(row := mku(cap, 'full light full_limit light_limit', len(now) - light + g0(cap, 'recorded_full'), light + g0(cap, 'recorded_light'),
            policy['hard_full'] - policy['reserve_full'], policy['light'])), 'over': vgt(row, 'full', row['full_limit']) or vgt(row, 'light',
                row['light_limit'])}]
    return table
def running(e): return gt1(e, "enabled") and ng(e, "profile_disabled")
def mentions(text, active, modid):
    import modops_sources as src
    said = {}
    no = []
    above = ""
    for raw in _QR121.split(text_of(text)):
        line = j1(_QR122.sub("", raw).split())
        links = smap(int, _QR123.findall(raw)) - {modid}
        bad = line if _rsearch(JUDGE["forbids"], line) and (not _rsearch(JUDGE["allows"], line)) else ""
        for e in active:
            name = src._VER.sub("", (_c0 := e["name"]))
            if gin(e, "modid", links) or (lgt(name, 4) and name in line and _rsearch(f'(?<!\\w){_resc(name)}(?!\\w)', line)):
                said.setdefault(_c0, "{} {}".format(above, line).strip()[:240])
                if bad or above:
                    no.append(_c0)
        above = line if bad.endswith(":") else "" if "[/list" in raw else above
    return (said, uniq(no))
def loot_says(ctx, catalogue, plugins):
    import modops_bashtags as B, modops_compat_patches as cpp
    try:
        masters = B.load_masterlist(tl_p(ctx, 'loot-data/games/Skyrim Special Edition/masterlist.yaml'))
    except _E_OV:
        return ([], [])
    order = [*active_plugins_list(ctx.profile_dir), *plugins]
    new = cfs(plugins)
    owner = cpp.catalogue_index(catalogue)[0]
    report = cpp.build_report(masters, order, {}, B.ConditionContext(active=order), catalogue)

    def about(*names):
        return new & smap(cf, names)
    return (uniq((g2(owner, n.casefold(), 'name') or n for n in [n for r in report['rows'] if r.get('both_active') and about(r['plugin'], r['incompatible_with']) for n in gv(r, 'plugin incompatible_with') if cfnin(n, new)])), uniq((c['file_hint'] for c in report['candidates'] if _QR9014.fullmatch(vs(c, 'file_hint')) and about(c['trigger_plugin'], *c['target_plugins']))))
def second_opinion(name, info, near, settled=False, profile_dir=None):
    import modops_models as models
    from modops_systemone import ask
    about = '{}: {}'.format(name, gstr(info, 'summary'))[:400]
    data = mk('name summary page category installed mentioned', name, info.get('summary'), _QR9005.sub(' ', gs_o(info, 'description'))[:1500],
        info.get('nexus_category'), near, gmap(info, 'mentioned'))

    def local():
        return ({}, False) if settled else ({n: a['choice'] for n in near[:2] if (a := ask('same_function', {'new': about, 'installed': n}))}, gb(info,
            'summary') and geq(ask('fits_list', {'new': about}) or {}, 'choice', 'no'))
    up = models._port_open(models._nemotron_port())
    with ThreadPoolExecutor(1) as pool:
        text = pool.submit(models.run, 'triage', JUDGE['prompt'].replace('LANGUAGE', SAY['language']) + jdump(data), timeout=90, profile_dir=profile_dir)
        said, doubt = local() if up else ({}, False)
    got = got if is_dict((got := text.result().get('answer'))) else {}
    forbids = keep(got.pop('forbids', None) or (), data['mentioned'])
    got = {k: strip_s(v)[:120] for k, v in got.items()}
    if not (up or got):
        said, doubt = local()
    got = {k: v for k, v in got.items() if k not in _QT11 or (rx_b(CJK, v) != bool(SAY['en']) and v and (not (settled and k == 'warn')))}
    return {'warn': SAY['doubt'] if doubt else '', **got, 'same': nx((n for n, c in said.items() if c == 'yes')) or (got.get('same') if gin(got, 'same', near)
        and gne(said, got['same'], 'no') else None), 'forbids': forbids}
_AM = qa_table("add_msg")
_ADD_MSG = {k: tuple(v) for k, v in vit(_AM, "messages")}
_QUEST_OVERLAP_CATS = frozenset(_AM["quest_overlap_cats"])
def _amsg(key): return sub2(_ADD_MSG, key, SAY["en"])
def _is_patch_hub(entry):
    return lgt(gseq(entry, "patch_for"), 2) or rx_b(_PATCH_HUB_RX, gs_o(entry, "name"))
def _replace_cascade(active, roots):
    import modops_sources as src
    if not (root_cf := {cf(n) for n in roots if n}):
        return []
    dead_cf = set(root_cf)
    changed = True
    while changed:
        changed = False
        dead_mids = {e['modid'] for e in active if ncfin(e, dead_cf) and gt_i(e, 'modid') and vgt(e, 'modid', 0)}
        dead_bases = []
        for e in active:
            if ncfnin(e, dead_cf):
                continue
            for cand in ((base := src._VER.sub('', e['name']).strip()), vstrip(base.split(' - '), 0), _QR126.sub(' qe', base)):
                if lge(cand, 10):
                    dead_bases.append(cand.casefold())
        dead_stems = {stcf(p) for e in active if ncfin(e, dead_cf) for p in gseq(e, 'plugins') if lge(pstem(p), 7)}
        for e in active:
            nm = e['name']
            if (nm_cf := cfn(e)) in dead_cf or _is_patch_hub(e):
                continue
            req_cf = {cf(x) for x in gseq(e, 'requires') if x}
            pf_cf = {cf(x) for x in gseq(e, 'patch_for') if x}
            is_addon = bool(ADDON.search(nm) or CHINESE.search(nm) or geq(e, 'kind', 'translation') or pf_cf)
            hit = req_cf and req_cf <= dead_cf or (pf_cf and pf_cf <= dead_cf) or (is_addon and bool((req_cf | pf_cf) & dead_cf))
            if not hit and (not req_cf) and (not pf_cf) and is_addon:
                hit = gt_i(e, 'modid') and vin(e, 'modid', dead_mids) or any_in(dead_bases, nm_cf) or any_in(dead_stems, nm_cf)
            if hit:
                dead_cf.add(nm_cf)
                changed = True
    return [e['name'] for e in active if ncfin(e, dead_cf - root_cf)]
def _worldspace_conflicts(active, files, hits, nx_cat, entry_cat):
    import modops_sources as src
    is_quest = str(entry_cat).startswith('9 ') or str(nx_cat) in _QUEST_OVERLAP_CATS
    by_name = by_k(active, 'name')
    found = []
    for mod, shared in hits.items():
        if mod not in by_name or _is_patch_hub(by_name[mod]) or ADDON.search(mod) or CHINESE.search(mod):
            continue
        ws_hit = any(((m := src._WS_PATH.search(p)) and cfnin(m[1] or m[2] or '', src._VANILLA_WS) for p in shared))
        dlg_hit = any_sw(shared, _QT10)
        pex_hit = is_quest and text_of(vget(by_name, mod, 'category')).startswith('9 ') and (sum((p.endswith('.pex') for p in shared)) >= 3)
        if ws_hit or dlg_hit or pex_hit:
            found.append(mod)
    return uniq(found)
def check(ctx, catalogue, text, *, replace=False, replace_targets=None, **sources):
    card = mk('kind verdict title zh replaces adds clicks disk_mb vram_mb new_game minutes token', 'no', '', _QR9006.sub('', strip_s(text).strip('"'))[:120],
        [], [], [], 0, None, None, False, None, None)
    speak(ctx)
    plan = mk('rows drop archive decision reason_code replaces cascade_disable allow_replace', [], [], None, 'REJECT', None, [], [], bool(replace))
    try:
        card['kind'], name = (_judge(ctx, catalogue, text, card, plan, replace=replace, replace_targets=replace_targets, **sources), '')
    except Verdict as end:
        card['kind'], name = (end.args[0], vext(card, 'zh', end.args[2:]) or end.args[1])
    if vin(card, 'kind', _QT9):
        upd_k(card, 'replaces adds clicks disk_mb vram_mb', [], [], 0, None, None)
    plan['decision'] = 'REPLACE' if veq(card, 'kind', 'replaces') else 'ACCEPT' if vin(card, 'kind', _QT8) else 'REJECT'
    name = vjc(card, 'replaces') if veq(card, 'kind', 'replaces') else gs(plan, 'patches') if veq(card, 'kind', 'patched') else name
    card['verdict'] = vfmt(SAY, card['kind'], name)
    if veq(card, 'kind', 'busy'):
        card['kind'] = 'no'
    if llt(card['zh'], 2):
        card['zh'] = [*vor(card, 'zh', [vfmt(SAY, 'no_what', card['title'])]), SAY['kept']]
    return (card, plan)
def _judge(ctx, catalogue, text, card, plan, *, nexus=nexus_metadata, github=github_metadata, contents=file_rows, search=None, opinion=second_opinion,
    replace=False, replace_targets=None):
    import modops, modops_requirements as reqs, modops_size as size, modops_sources as src
    parsed, path = find_source(ctx, text, search or (lambda t: src._gql_category_mods(modops.nexus_query, None, term=t, count=20, include_adult=True)))
    if 'verdict' in parsed:
        raise Verdict('no', SAY['site'], SAY['site_hint'])
    if veq(parsed, 'kind', 'github'):
        try:
            found = dict(github(parsed['repo'], parsed.get('tag')))
        except (modops.ModopsError, OSError, ValueError):
            raise Verdict('busy', reason('GitHub metadata')) from None
        upd_k(parsed, 'repo canonical', (_h0 := gor(found, 'repo', parsed['repo'])), parsed['canonical'].replace(parsed['repo'], _h0))
    nx, (entries, _), zh, plan['archive'], infos = (veq(parsed, 'kind', 'nexus'), _existing(catalogue), card['zh'], str(path) if path else None, {})
    on = lflt(running, (held := [e for e in entries if (vin(parsed, 'modid', (gmid(e), *gseq(e, 'nexus_alias_modids'))) if nx else gcf(e, 'repo')
        == gcf(parsed, 'repo'))]))
    active = lflt(running, entries)
    root = mp(ctx)
    lights = {}
    arcs = {}
    questions = []
    waiting = {e['name']: e for e in active if gmid(e) and nisd(root / e['name'])}

    def history(e):
        return next((r for r in JUDGE['excluded'] if _rsearch(r[0], str(gor2(e, 'exclude_reason', 'evicted') or e.get('disabled_reason') or ''))))
    here = src._dl_index(ctx, [(_k0 := gmid(parsed)), *plki((*waiting.values(), *(alone := [e for e in entries if not running(e) and gmid(e)
        and vin(history(e), 1, _QT7)])), 'modid')])['by_id']
    again = by_vin(alone, 'modid', {m for m, _ in here})
    ctx._selected_rows, ctx._fomod_tops = (active, None)
    inside = {n: data_paths(archive_rows(ctx, arc)) for n, e in waiting.items() if (arc := here.get((e['modid'], gfid(e))))}

    def share(paths):
        both = {n: same for n, theirs in inside.items() if (same := (set(paths) & set(theirs)))}
        return {**overlaps(root, [e['name'] for e in active if gne(e, 'kind', 'generated')], paths), **both}
    tier = src._resolve_texture_tier(ctx) or '2K'
    known = {k for e in active for k in src._idents(e)}

    def only_vr(text):
        return bool(reqs._different_runtime(text)) and nrx(_QR128, text)

    def wanted(req):
        mid = src.requirement_modid(req)
        name = text_of(gor2(req, 'modName', 'name'))
        return not (any((reqs._requirement_in_group(mid, name, g) and any((reqs._declared_group_member(e,
            g) for e in active)) for g in reqs._KNOWN_ALTERNATIVES)) or _rsearch(JUDGE['optional'], gs_o(req,
                'notes')) or only_vr(name) or (src._idents({'name': name}) & known and mid not in smap(gmid, active)))

    def page(modid):
        info = infos[modid] = dict(nexus(modid))
        fid = parsed['fileid'] if nx and modid == parsed['modid'] else None
        if modid != gmid(parsed):
            here.update(src._dl_index(ctx, [modid])['by_id'])
        ready = [f for f in gseq(info, 'files') if (modid, f.get('fileId')) in here]
        best = fid or (ready[0] if leq(ready, 1) else src._pick_main(ready or info.get('files'), tier) or {}).get('fileId')
        info['files'] = [{**f, 'category': 'MAIN' if geq(f, 'fileId', best) else 'OPTIONAL' if gs_s(f,
            'category').upper() in MAIN else f.get('category')} for f in gseq(info, 'files')]
        info['asked'] = info.get('requirements')
        info['requirements'] = lflt(wanted, gseq(info, 'requirements'))
        arc = arcs[modid] = path if fid and path else here.get((modid, best))
        rows = archive_rows(ctx, arc) if arc else contents(modid, best) if best else None
        info['contents_by_file'] = {best: only_chosen(arc, mk('name modid fileid tier', '{} {}'.format(gnm(info), info.get('version')), modid, best,
            size.selected_size(ctx, catalogue)), rows)}
        return info

    def only_chosen(arc, entry, rows):
        if not arc or nv(manifest_paths(rows), 'plugins') or (took := chosen_plugins(ctx, arc, entry, rows, questions)) is None:
            return rows
        lights.update(took)
        return [r for r in rows if new((n := sl(r['filePath']).rsplit('/', 1)[-1]).lower(), _QT6) or n in took]

    def release(repo, tag):
        info = mk('name version metadata_complete files', _QR9009.sub('', path.stem), '', True, [{'name': path.name,
            'digest': f'sha256:{repo}'}]) if veq(parsed, 'kind', 'direct') else found

        def rank(f):
            return (veq(f, 'name', parsed.get('asset')), rx_b(OK_RUNTIME, (_z0 := f['name'].replace('_', ' '))), not src._bad_rt(_z0), nrx(_QR9013,
                f['name']), -vl(f, 'name'))
        info['files'] = sk((f for f in gseq(info, 'files') if src._safe_arc(gnm(f))), rank)[-1:]
        for f in info['files']:
            if not path and gs_o(f, 'digest').startswith('sha256:') and (gnum(f, 'size') < 1 << 30):
                plan['archive'] = str(modops.download_verified(f['browser_download_url'], dl_p(ctx, f['name']), f['digest'][7:]))
            if (_c0 := plan['archive']):
                arcs[None], info['contents'] = (Path(_c0), only_chosen(Path(_c0), {'name': info['name'], 'tier': size.selected_size(ctx, catalogue)},
                    archive_rows(ctx, Path(_c0))))
        infos[repo] = info
        return info
    extra = nx and bool(on) and vnin(parsed, 'fileid', (None, *(gfid(e) for e in on)))
    if on and (not extra):
        info = {}
        try:
            info = nexus(parsed['modid']) if nx else {}
        except modops.ModopsError:
            pass
        card['title'] = gnm(info) or sub2(on, 0, 'name')
        newest = g0(src._pick_main(info.get('files'), tier) or {}, 'fileId')
        zh += [vfmt(SAY, 'have_now', sub2(on, 0, 'name')), SAY['have_new'] if allm(gfid, on) and newest > max(plki(on, 'fileid')) else SAY['kept']]
        raise Verdict('have', '')
    row = screen_one(parsed['canonical'], (view := {**catalogue, 'entries': [e for e in entries if e not in again and (e not in held or extra)]}), nexus=page,
        github=release, rules=ga(ctx, 'rules'), file_id=gfid(parsed), ctx=ctx, additional_file=extra, budget=lambda _: [])
    info = gmap(infos, _k0 if nx else parsed['repo'])
    reasons = [*row['blocking'], *row['reasons']]
    name = card['title'] = entry['name'] if (entry := row['entry']) else row['name'] or card['title']
    card['title'] += '' if not entry or vin(entry, 'version', name) else ' ' + entry['version']
    zh.append(vfmt(SAY, 'what', kind if SAY['en'] else sub2(JUDGE, 'categories', kind)) if (kind := j1(gs_s(info,
        'nexus_category').split())) in JUDGE['categories'] else vfmt(SAY, 'no_what', name))
    if foreign(row['name']) and (any_sw(reasons, 'duplicate plugin') or _rsearch('(?i)translat|traduc|перевод|locali[sz]', '{} {}'.format(row['name'],
        info.get('summary')))):
        raise Verdict('no', reason('translation page'))
    if (twin := next((e['name'] for e in active if not (nx and gmid(e)) and src._idents(e) & src._idents({'name': row['name']})), None)):
        raise Verdict('have', '', vfmt(SAY, 'have_now', twin))
    if geq(info, 'nexus_category', 'VR') or {'name': 'Skyrim VR Required'} in gseq(info, 'tags') or only_vr('{} {}'.format(name, gstr(info, 'summary'))):
        raise Verdict('no', SAY['vr'])
    mine = cfs(gseq(entry or {}, 'plugins'))
    twins = [e for e in view['entries'] if gnin(e, 'kind', _QT942) and 2 * len(mine & smap(cf, gseq(e, 'plugins'))) >= max(1, len(mine))]
    if (owner := next((e['name'] for e in twins if running(e)), None)):
        raise Verdict('have', '', vfmt(SAY, 'same_plugin', owner))
    for old in held if not on else ():
        why = str(gor2(old, 'exclude_reason', 'evicted') or old.get('disabled_reason') or '')
        same_file = not nx or gin(old, 'fileid', (None, row['file_id']))
        _, kind, *said = history(old)
        if kind == 'base' and smap(src.requirement_modid, gseq(infos[parsed['modid']], 'asked')) & (smap(gmid, active) | {m for m,
            _ in here}) or ('缺少' in why and any((f"「{e['name']}" in why for e in active))):
            continue
        if kind == 'textures' and _dependents(active, [old['name']]):
            continue
        if (winner := (_QR132.search(why) if '取代' in why else None)) or kind == 'better':
            raise Verdict('better', winner[1] if winner else next((s for s in gseq(old, 'superseded_by') if nsw(str(s), 'evicted')), SAY['similar']))
        if why and (kind in _QT5 or same_file):
            raise Verdict('no', why.split('：')[0].split('。')[0] if CJK.search(why) and nv(SAY, 'en') else said[SAY['en']])
    for start, *_ in JUDGE['refuse']:
        if any_sw(reasons, start):
            raise Verdict('busy' if 'metadata' in start else 'no', reason(start), *([SAY['site_hint']] if 'SHA256' in start else ()))
    if (opp := next((r for r in reasons if r.startswith('exclusive') and 'incompatible with' in r), None)):
        opp_names = [n.strip() for n in opp.partition('incompatible with ')[2].split(',') if n.strip()]
        if not replace:
            raise Verdict('better', opp.partition('incompatible with ')[2])
        replace_targets = [*(replace_targets or ()), *opp_names]
    files = data_paths(raw_rows := row_files(info, row))
    cand_q = mku(entry or {}, 'name summary description nexus_category tags file_paths dll_paths dlls', row['name'], gstr(info, 'summary'),
        gstr(info, 'description'), gstr(info, 'nexus_category'), gseq(info, 'tags'), [gs_o(r, 'filePath') for r in raw_rows if is_dict(r)] + list(files),
        [p for p in files if p.endswith('.dll')], bool(g2(row, 'manifest', 'dlls')))
    gplugs = modops.implicit_game_plugins(ctx) if ga(ctx, 'game') and isf(gm(ctx, 'Skyrim.ccc')) else None
    has_excl_rep = any(r.startswith('exclusive') and ': replaces ' in r for r in reasons)
    def _scq(rows_): return src.screen_candidate_quality(cand_q, rows_, texture_tier=tier, game_data_plugins=gplugs, allow_foreign_body=has_excl_rep)
    if (qcode := _scq(active)) and qcode != 'ORPHAN_PATCH':
        plan['reason_code'] = qcode
        raise Verdict('no', SAY['tool'] if qcode == 'NON_MOD' else _amsg(_QMAP.get(qcode, 'filler')))
    if files and nany('/' in f or f.endswith(CONTENT_EXTENSIONS) for f in files):
        raise Verdict('no', next(r[2 + SAY['en']] for r in JUDGE['excluded'] if veq(r, 0, 'ENB_ONLY')) if _QR9010.search(name) else SAY['tool'])
    for r in (row, *(added := [d for d in screened_rows([row]) if d.get('entry') and d is not row])):
        old, twin = _dlls(ctx, share, r, gor(infos, vget(r, 'entry', 'modid'), info), arcs.get(vget(r, 'entry', 'modid')), zh)
        if twin and r is row and nv(entry, 'plugins'): raise Verdict('have', '', vfmt(SAY, 'same_dll', twin))
        if old: raise Verdict('no', SAY['bad_dll' if arcs else 'old_dll'] if r is row else vfmt(SAY, 'needs', r['name']))
    _needs(row, added, excl(entries, again), size, zh, {m for m, _ in here},
        {str(src.requirement_modid(r)): r.get('modName') for i in infos.values() for r in gseq(i, 'requirements')})
    if qcode == 'ORPHAN_PATCH' and _scq(active + [d['entry'] for d in added if d.get('entry')]) == 'ORPHAN_PATCH':
        plan['reason_code'] = 'ORPHAN_PATCH'
        raise Verdict('no', _amsg('orphan_patch'))
    bad, patches = loot_says(ctx, view, plugins) if (plugins := entry['plugins']) else ([], [])
    patch_rows = [] if extra or not nx else _page_patches(ctx, view, info, parsed, row, contents)
    patches = uniq([*(sub2(r, 'entry', 'name') for r in patch_rows), *(pstem(p) for p in patches)])
    hits = share([f for f in files if '/' in f])
    info['mentioned'], no = mentions(info.get('description'), active, _k0)
    same, more = ([], []) if extra or ADDON.search(name) else _rivals(ctx, view, active, row, info, files, hits, bad, opinion, zh, share, inside,
        replace=replace, replace_targets=replace_targets)
    no = excl(dict.fromkeys([*no, *more]), entry['requires'])
    cascade = _replace_cascade(active, swap) if (swap := _yielding(active, uniq([*no, *same]), allow_replace=replace)) else []
    if (all_off_cf := cfs((*swap, *cascade))):
        for k in _QT4:
            if entry.get(k):
                entry[k] = cf_excl(entry[k], all_off_cf)
        src.auto_wire_edges(entry, [e for e in active if cfnin(e['name'], all_off_cf)], paths=row_files(info, row), manifest=row.get('manifest'),
            wire_requires=False)
    swap_cf = cfs(swap)
    card['replaces'] = [e['name'] for e in active if cfin(e['name'], swap_cf)]
    upd_k(plan, 'replaces cascade_disable', vlist(card, 'replaces'), list(cascade))
    shared = sk(hits, lambda m: -vl(hits, m))
    if swap:
        dep_n = len(_dependents(active, swap))
        casc_txt = _amsg('replace_cascade').format(len(cascade), listed(cascade[:3])) if cascade else vfmt(SAY, 'swap_more', dep_n) if dep_n else ''
        change = (vfmt(SAY, 'forbids', listed(no)) if no else '') + (vfmt(SAY, 'swap', listed(others)) if (others := excl(swap, no)) else '') + casc_txt
    else:
        change = vfmt(SAY, 'patch', listed(patches[:3])) if patches else vfmt(SAY, 'overlap', listed(shared[:2]),
            len(set().union(*hits.values()))) if shared else SAY['side']
    zh.insert(1, change)
    if questions:
        zh.insert(2, vfmt(SAY, 'open', listed(dict.fromkeys(questions))))
    upd_k(plan, 'rows lights drop patches', [row, *added, *patch_rows], lights, uniq((e['name'] for e in (*held, *twins, *(a for a in again if vin(a, 'modid',
        {vget(d, 'entry', 'modid') for d in added}))) if not running(e))), jc(patches[:3]))
    lights.update({sub2(r, 'entry', 'name'): False for r in plan['rows'] if not g2(r, 'manifest', 'known')})
    if (table := _budget(ctx, {**view, 'entries': [{**e, 'enabled': False} if cfin(e['name'], all_off_cf) else e for e in view['entries']]}, lights)):
        plan['plugins'] = {k: v for k, v in vit(table(plk(plan['rows'], 'entry')), 0) if k in _QT3}
        if sub2(plan, 'plugins', 'full') > sub2(plan, 'plugins', 'full_limit') or sub2(plan, 'plugins', 'light') > sub2(plan, 'plugins', 'light_limit'):
            raise Verdict('no', SAY['limit'].format(**plan['plugins']))
    _cost(ctx, catalogue, card, plan, files, infos, info, here)
    return 'replaces' if swap else 'patched' if patches else 'fits'
def _dlls(ctx, share, row, info, archive, zh):
    if (shared := (set().union(*(there := share((native := {p.casefold(): p for r in row_files(info, row) if (m := DATA_PATH.search(sl(gs_s(r, 'filePath'))))
        and _QR9011.fullmatch((p := m[1]))}))).values()) & set(native))):
        vupd(row, 'entry', dict.fromkeys(_QT135, sorted((native[p] for p in shared))))
    if leq(shared, len(native)):
        return (False, nx(iter(there)))
    if archive:
        return (not dlls_run(ctx, archive), None)
    chosen = next((f for f in gseq(info, 'files') if geq(f, 'fileId', row['file_id'])), {})
    since = dt.datetime.fromisoformat(JUDGE['native_dll_since'] + 'T00:00:00+00:00').timestamp()
    text = j1(map(str, (gnm(chosen), chosen.get('version'), info.get('summary'), info.get('description'))))
    zh.append(SAY['dll_later'])
    return (int(gor(chosen, 'date', since)) < since and nrx(_QR136, text), None)
def row_files(info, row): return g2(info, "contents_by_file", row["file_id"]) or info.get("contents") or ()
def _dependents(active, names):
    ncf = smap(cf, names)
    return [e['name'] for e in active if ncfnin(e, ncf) and ncf & smap(cf, gseq(e, 'requires')) and (not ncf & smap(cf, gseq(e, 'patch_for')))]
def _needs(row, added, entries, size, zh, here, titles):
    if (base := [d['name'] for d in added if ADDON.search(row['name']) and size.subject(d['name']) & size.subject(row['name']) and gnin(d['entry'],
    'modid', here)]):
        raise Verdict('no', vfmt(SAY, 'base', base[0]))
    if (rival := nx((d['name'] for d in added if any_sw(d['reasons'], 'exclusive')))):
        raise Verdict('no', vfmt(SAY, 'clash', rival))
    off = {gs_s(e, 'modid'): e['name'] for e in entries if not gt1(e, 'enabled')}
    gone = [off.get(m[1], m[1]) for r in row['blocking'] if (m := _QR137.match(r))]
    gone += [gnm(d) or titles.get(last(vs(d, 'url').rsplit('/', 1))) or d['url'] for d in row['also_needed'] if d.get('url') and (vin(d, 'verdict',
    _QT943) or ng(d, 'entry'))]
    if gone:
        raise Verdict('no', vfmt(SAY, 'needs', gone[0]))
    if (outside := [d['name'] for d in row['also_needed'] if ng(d, 'url') and gnm(d)]):
        zh.append(vfmt(SAY, 'external', listed(outside[:2])))
def _page_patches(ctx, view, info, parsed, row, contents):
    import modops_compat_patches as cpp
    targets = cpp._hub_targets(active_plugins_list(ctx.profile_dir), cpp.catalogue_index(view)[0])
    own = _rcomp(_resc(gs_s(info, "name")), _RI)
    out = []
    for f in gseq(info, "files"):
        if gs_s(f, "category").upper() not in _QT2 or nrx(ADDON, gs_s(f, "name")) or foreign(f["name"]) or lgt(out, 5):
            continue
        if (owners := cpp._hub_owners(own.sub(" ", f["name"]).strip(" -+"), targets)):
            _c0 = f["fileId"]
            if (more := screen_one(parsed["canonical"], view, nexus=lambda _: {**info, "contents_by_file": {_c0: contents(parsed["modid"], _c0)}}, rules=ga(ctx, "rules"), file_id=_c0, ctx=ctx, additional_file=True, budget=lambda _: []))["entry"] and vin(more, "verdict", _QT1):
                upd_k(more["entry"], "patch_for requires", sorted(owners), [sub2(row, "entry", "name")])
                out.append(more)
    return out
def _rivals(ctx, view, active, row, info, files, hits, bad, opinion, zh, share, inside, *, replace=False, replace_targets=None):
    import modops_size as size, modops_sources as src
    root = mp(ctx)
    assets = sw_in(files, _QT139)
    plain = lflt(_QR140.fullmatch, files)
    group, there = _exclusive(view, ga(ctx, "rules"), gmid((_c0 := row["entry"])), name=(name := row["name"]), category=gstr(info, "nexus_category"))
    there = keep(there, (by_name := by_k(active, "name")))
    sure = _rsearch(gs(JUDGE["group_category"], group), gs_s(info, "nexus_category"))
    qconf = src.quest_overhaul_conflicts({**_c0, "name": name}, active, paths=files)
    wconf = _worldspace_conflicts(active, files, hits, info.get("nexus_category"), _c0.get("category"))
    explicit = []
    for t in replace_targets or ():
        if is_int(t):
            explicit += plk_geq(active, "name", "modid", t)
        elif is_text(t) and t.strip():
            explicit += [e["name"] for e in active if cfeq(e["name"], scf(t))]
    same = keep([*(there if sure else ()), *bad, *qconf, *wconf, *explicit], by_name)
    job = next((rx for rx in ("(?i)(?:{}){}".format(r, JUDGE["title_end"]) for r in vvals(JUDGE, "jobs")) if _rm(rx, name)), "(?!)")
    same += [n for n in by_name if _rm(job, n) and nrx(CHINESE, n)]
    for mod, shared in sk(hits.items(), lambda kv: -vl(kv, 1))[:3]:
        if lgt(assets, 2) and lge(shared, 0.6 * len(assets)) and ((vl(inside, mod) if mod in inside else sum((len(fs) for top in _QT944 for _, _,
            fs in os.walk(root / mod / top)))) <= 1.7 * len(shared)):
            same.append(mod)
    pbr = share(["textures/pbr/" + f[9:] for f in plain]) if lgt(plain, 2) and nany((f.startswith("textures/pbr/") for f in files)) else {}
    words = Counter((w for n in by_name for w in size.subject(n)))
    about = size._stems("{} {}".format(name, info.get("summary")))
    near = sk(by_name, lambda n: -sum((1 / words[w] for w in size.subject(n) & about)) / (1 + len(size.subject(n)) / 4))
    if (said := (opinion(name, info, same or [*there, *(n for n in near if size.subject(n) & about and nrx(ADDON, n))][:12], bool(same),
        ga(ctx, "profile_dir")) or {})).get("what"):
        zh[0] = said["what"]
    if said.get("warn"):
        zh.append(said["warn"])
    if pbr and lge(set().union(*pbr.values()), 0.6 * len(plain)):
        raise Verdict("better", (top := max(pbr, key=lambda m: vl(pbr, m))), vfmt(SAY, "pbr", top))
    if not same and said.get("same"):
        same = [said["same"]]
    for old in (same := uniq(same)[:5]):
        if geq(said, "better", "installed") and (not (replace or old in explicit)):
            raise Verdict("better", old, vfmt(SAY, "chosen", old))
    return (same, glist(said, "forbids"))
def _yielding(active, names, *, allow_replace=False):  # raises when the list cannot do without one of them
    if kept := nx((n for rx in JUDGE["keep"] for n in names if _rm(rx, n))): raise Verdict("better", kept, vfmt(SAY, "foundation", kept))
    if not allow_replace:
        for old in names:
            if (n := len(_dependents(active, [old]))) > 4: raise Verdict("better", old, vfmt(SAY, "needed", n, old))
    return names
def _cost(ctx, catalogue, card, plan, files, infos, info, here):
    import modops_saves, modops_sources as src
    active = {gnm(e): e for e in catalogue['entries']}
    mirrors = src.all_direct_mirrors()
    for r in (rows := plan['rows']):
        e = r['entry']
        r['requires_modids'] = keep(r['requires_modids'], {vget(x, 'entry', 'modid') for x in rows})
        vapp(card, 'adds', {'name': e['name'], 'auto': bool(vne(e, 'kind', 'nexus') or (r is rows[0] and plan['archive']) or gv(e, 'modid fileid') in here
            or src._mirror_for(e, mirrors))})
    card['clicks'] = sum((nv(a, 'auto') for a in card['adds']))

    def mb(n):
        return -(-n // 1000000)
    fetch = [gi0(r['entry'], 'size_bytes') for r in rows]
    upd_k(card, 'disk_mb vram_mb', mb(sum((unpacked := [sum((gi0(f, 'fileSize') for f in row_files(gor(infos, vget(r, 'entry', 'modid') or vget(r, 'entry',
        'repo'), info), r))) or 2 * n for r, n in zip(rows, fetch)]))) or None, mb(sum((n for f, n in files.items() if f.endswith('.dds') or f.endswith('textures.bsa')))) if files else None)
    if (short := (sum(unpacked) * 2 + sum(fetch) - shutil.disk_usage(ctx.mo2).free)) > 0:
        raise Verdict('no', vfmt(SAY, 'disk', mb(short)))
    tools = {k for k, r in vit(read_json(REPO_ROOT / 'config/tool-rules.json'), 'tools') if k in JUDGE['minutes'] and r.get('files') and any((_rm(r['files'],
        f) for f in files))} | ({'cht_fill'} if sub2(rows[0], 'entry', 'plugins') else set())
    tools |= {'dyndolod'} if 'texgen' in tools else set()
    card['minutes'] = round(max(sum(filter(is_num, (read_json_or(pf(ctx, 'modops-timings.json')) or {}).values())) / 60 or JUDGE['run_minutes'],
        JUDGE['run_minutes'] / 2) + sum((sub2(JUDGE, 'minutes', k) for k in tools)))
    card['new_game'] = any((vget(active, n, 'plugins') for n in (*card['replaces'], *gseq(plan,
        'cascade_disable')) if n in active)) or bool(_rsearch(JUDGE['new_game'], gs_o(info, 'description')))
    if (_c0 := card['new_game']):
        sub2(rows, 0, 'entry')['new_game'] = True
    note = '{}{}'.format(note, SAY['stop']) if (note := modops_saves.add_note(ctx, _c0)) else SAY['new_game' if _c0 else 'save']

    def size(n):
        return '{:,} MB'.format(n) if n else SAY['size']
    card['zh'] = [*card['zh'][:3 - bool((more := (vfmt(SAY, 'with', listed(plki(card['adds'][1:5], 'name'))) if lgt(rows, 1) else '')))], *filter(None,
        [more]), vfmt(SAY, 'cost', size(mb(sum(fetch))), size(card['disk_mb']), vfmt(SAY, 'click',
        card['clicks']) if card['clicks'] else '', card['minutes']) + note]
def _flip_ml(ml_path, targets_cf, fr, to):
    flipped = []
    out = []
    for ln in profile_text(ml_path).splitlines():
        if ln.startswith(fr) and scf(ln[1:]) in targets_cf:
            flipped.append(ln[1:].strip())
            out.append(to + ln[1:])
        else:
            out.append(ln)
    write_profile_text(ml_path, jn(out) + ('\n' if out else ''))
    return flipped
def accept(ctx, token, *, allow_replace=None):
    import modops
    speak(ctx)
    state = read_json_or((at := pf(ctx, STATE))) or {}
    path = Path(ctx.catalogue)
    _ban(not token or gne(state, 'token', token) or gne(state, 'catalogue_sha256', hash_file(path)), 'the list changed since the check; check this mod again')
    plan, card = gv(state, 'plan card')
    before = modops.load_json(path)
    rows = plan['rows']
    new = sub2(sub2(plan, 'rows', 0), 'entry', 'name')
    _ban(token != _token(plan, card, state['catalogue_sha256']), 'the check was changed; check this mod again')
    replaces = list(gseq(card, 'replaces'))
    cascade = list(gseq(plan, 'cascade_disable'))
    _ban((replaces or geq(plan, 'decision', 'REPLACE')) and (allow_replace is False or (allow_replace is None and ng(plan, 'allow_replace'))),
        'replacement requires explicit --replace / allow_replace=True confirmation')
    drop_cf = smap(cf, gseq(plan, 'drop'))
    all_off_cf = (rep_cf := smap(cf, replaces)) | smap(cf, cascade)
    next_entries = []
    touched = []
    for e in before['entries']:
        if (en_cf := gcf(e, 'name')) in drop_cf:
            touched.append(e)
            continue
        if en_cf in all_off_cf:
            touched.append(e)
            next_entries.append(mku(e, 'enabled superseded_by disabled_reason', False, [new],
                f'REPLACED_BY:{new}' if en_cf in rep_cf else f'ORPHAN_AFTER_REPLACE:{new}'))
        elif all_off_cf and (smap(cf, gseq(e, 'requires')) & all_off_cf or smap(cf, gseq(e, 'patch_for')) & all_off_cf):
            touched.append(e)
            upd = dict(e)
            for fk in ('requires', 'patch_for'):
                if upd.get(fk):
                    upd[fk] = cf_excl(upd[fk], all_off_cf)
            next_entries.append(upd)
        else:
            next_entries.append(e)
    if plan['archive'] and (src := vp(plan, 'archive')).parent.resolve() != pres(ctx.downloads) and nexi((dest := dl_p(ctx, src.name))):
        shutil.copy2(src, dest)
    applied = apply_selected(ctx, (cat := {**before, 'entries': next_entries}), rows, include_review=True, selected_keys=lmap(selection_key, rows),
        budget=_budget(ctx, cat, plan['lights']))
    snap_dir = None
    reclaimed = []
    ml_flipped = []
    save_protected = bool(all_off_cf and card.get('new_game') and ngaf(ctx, 'allow_save_loss') and __import__('modops_saves').playthrough(ctx))
    if all_off_cf and (not save_protected):
        mods_root = mp(ctx)
        snap_root = pf(ctx, 'modops-replace-snapshots', token[:12])
        for old in replaces + cascade:
            if isd((src_dir := (mods_root / old))):
                mkdirs(snap_root)
                if exi((dst_dir := (snap_root / old))):
                    rm_tree(dst_dir)
                shutil.move(str(src_dir), str(dst_dir))
                reclaimed.append(old)
        if isf((ml_path := pf(ctx, 'modlist.txt'))):
            mkdirs(snap_root)
            atomic_replace_bytes(snap_root / 'modlist.txt.bak', ml_path.read_bytes(), durable=True)
            ml_flipped = _flip_ml(ml_path, all_off_cf, '+', '-')
        if isd(snap_root):
            snap_dir = str(snap_root)
    job = mk('names before lights snapshot_dir reclaimed modlist_flipped', (done := applied['applied']), touched, plan['lights'], snap_dir, reclaimed,
        ml_flipped)
    modops.write_json(at, {'pending': [*gseq(state, 'pending'), job], 'removed': glist(state, 'removed')})
    return mk('accepted replaced cascade_disabled reclaimed deferred_for_save backup clicks zh', done, replaces, cascade, reclaimed, save_protected,
        applied['backup'], (_c0 := card['clicks']), [vfmt(SAY, 'accepted', listed(done)), *([vfmt(SAY, 'accepted_click', _c0)] if _c0 else [])])
def settle(ctx, code, why=''):
    import modops
    speak(ctx)
    if ng((state := (read_json_or((at := pf(ctx, STATE))) or {})), 'pending'):
        return []
    held, cat, left, out = (read_json_or(pf(ctx, 'modops-quarantine.json')) or {}, modops.load_json(ctx.catalogue), [], [])
    for job in state['pending']:
        mine = by_vin(cat['entries'], 'name', job['names'])
        if not (blamed := [n for e in mine for n in (e['name'], *gseq(e, 'plugins')) if n in held or bool(code and code != 3 and why
            and _rsearch(f'(?i)(?<![a-z0-9_]){_resc(n)}(?![a-z0-9_])', why))]):
            if code or nall((isd(mp(ctx, n)) for n in job['names'])):
                left.append(job)
            elif (sd := job.get('snapshot_dir')) and isd(sd):
                rm_tree(sd)
            continue
        old_cf = {gcf(e, 'name'): e for e in job['before']}
        cat['entries'] = [old_cf.pop(gcf(e, 'name'), e) for e in cat['entries'] if e not in mine] + lvals(old_cf)
        if (sd := job.get('snapshot_dir')) and isd(sd):
            snap_root = Path(sd)
            mods_root = mp(ctx)
            ml_path = pf(ctx, 'modlist.txt')
            for rname in gseq(job, 'reclaimed'):
                if isd(snap_root / rname) and nexi(mods_root / rname):
                    shutil.move(str(snap_root / rname), str(mods_root / rname))
            if (flipped_cf := smap(cf, gseq(job, 'modlist_flipped'))) and isf(ml_path):
                _flip_ml(ml_path, flipped_cf, '-', '+')
            elif isf(snap_root / 'modlist.txt.bak'):
                atomic_replace_bytes(ml_path, (snap_root / 'modlist.txt.bak').read_bytes(), durable=True)
            rm_tree(snap_root)
        ap_d(out, 'name zh en', (_c0 := sub2(job, 'names', 0)), vfmt(SAY, 'removed', _c0, SAY[(why_k := ('removed_test' if vin(blamed, 0,
            held) else 'removed_run'))]), sub2(JUDGE, 'en', 'removed').format(_c0, sub2(JUDGE, 'en', why_k)))
    if out:
        modops.write_catalogue(Path(ctx.catalogue), cat)
    modops.write_json(at, {**state, 'pending': left, 'removed': [*gseq(state, 'removed'), *out][-20:]})
    return out
def _token(plan, card, sha): return sha256_bytes(enc_u(_jd([plan, {**card, "token": None}, sha], sort_keys=True)))
def run_add(args):
    import modops
    from modops_size import SMOKE, selected_size
    allow_replace = bgaf(args, 'replace')
    with contextlib.redirect_stdout(sys.stderr):
        ctx = modops.Context(args)
        if args.accept:
            try:
                card = accept(ctx, args.accept, allow_replace=True if allow_replace else None)
            except modops.ModopsError as exc:
                pfm('ERROR: {}', exc)
                return 2
        else:
            catalogue = modops.load_json(ctx.catalogue)
            at = pf(ctx, STATE)
            if selected_size(ctx, catalogue) == SMOKE:
                raise _error('the smoke tier is fixed; select a normal size before adding mods')
            card, plan = check(ctx, catalogue, j1(args.text), replace=allow_replace)
            if plan['rows'] and vin(card, 'kind', _QT0):
                sha = hash_file(ctx.catalogue)
                card['token'] = _token((plan := json.loads(_jd(plan))), card, sha)
                modops.write_json(at, mku({k: v for k, v in (read_json_or(at) or {}).items() if k in _QT945}, 'token catalogue_sha256 card plan',
                    card['token'], sha, card, plan))
    print(_jd(card) if args.json else jn([gs(card, 'verdict'), *card['zh']]))
    return 0
