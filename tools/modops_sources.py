from itertools import chain
import modops_add as add
from modops_shared import use_shared
use_shared(globals(), 'sources_rx')
from modops_add import ADDON as _add_ADDON, CHINESE as _add_CHINESE, dlc_rows as _add_dlc_rows, foreign as _add_foreign, foreign_page as _add_foreign_page, manifest_paths as _add_manifest_paths
import modops_size as size
COMMUNITY_SOURCES = REPO_ROOT / 'config/community-sources.json'

class SourceRefused(RuntimeError):
    code = property(lambda self: self.args[0])

def _oc():
    return __import__('modops_owner_click')

def _typed(path, kind):
    ban(_X504((data := read_json(path)), 'modops.%s.v1' % kind), f'{kind}.json: wrong schema')
    return data

def community_policy(path=COMMUNITY_SOURCES):
    return _typed(path, 'community-sources')

def classify_community_url(url, closure=None, *, policy=None):
    import modops_net
    c = closure or read_json(COMMUNITY_SOURCES.with_name('network-closure.json'))
    pol = policy or community_policy()
    try:
        u = modops_net.check_url(url, (*c['hosts'], *c['owner_page_hosts']), host_suffixes=c['nexus_cdn_suffixes'])
    except modops_net.NetRefused as exc:
        return ('refused', vs(exc.args, -1), 'unlisted')
    return ('refused', host, 'unlisted') if not (host := cf(u.hostname)) or _X148(host) or '..' in host else ('refused', host,
            'nsfw_disabled') if gnis(pol, 'allow_nsfw') and (any((host in cfs(gt(t, 'nsfw_hosts')) for t in gt(pol,
            'tiers'))) or _NSFW_PATH.search(u.path or '')) else ('nexus_api_or_click' if (plat := next((p for k, p in PLATFORM_KEYS if k in host),
            'other')) == 'nexus' else 'auto_direct' if host in cfs(c['hosts']) else 'community_click_card', host, plat)

def _auto(url):
    return _X149(classify_community_url(url), 'auto_direct')

class RequirementsSchemaError(RuntimeError):
    pass

class BatchItemError(RuntimeError):
    pass
_SCHEMA_ERR_TERMS = _QT100

def requirement_modid(requirement):
    return None if ndict(requirement) else (val if val > 0 else None) if is_int((val := requirement.get('modId',
            gmid(requirement)))) else (parsed if (parsed := int(val)) > 0 else None) if is_text(val) and val.isascii() and val.isdecimal() else None

def _gql_salvage(exc):
    if ndict((pdata := ga(exc, 'partial_data'))):
        return
    bad = getattr(exc, 'error_paths', ()) or ()
    return {ak: None if ak in bad else av for ak, av in pdata.items()}

def _gql_classify(exc):
    return BatchItemError(str(exc)) if 'batch item error' in (low := cf(exc)) else RequirementsSchemaError(str(exc)) if 'schema error' in low or 'never downloading from website' in low or any_in(_SCHEMA_ERR_TERMS,
            low) else None

_REQ_SEL = 'modRequirements{nexusRequirements(count:40){nodes{modId modName url notes externalRequirement}}dlcRequirements{gameExpansion{name}}}'

class NexusGithubAdapter:

    def __init__(self, *, nexus=None, github=None, contents=None):
        self._nexus = nexus
        self._github = github
        self._contents = contents

    @property
    def requirements_batch_size(self):
        return 1 if self._nexus is not None else 25

    def requirements_batch(self, modids):
        ban(not modids or lgt(modids, self.requirements_batch_size) or any((nint(m) or m < 1 for m in modids)), 'invalid requirement batch')
        if self._nexus is not None:
            return {m: self.metadata({'kind': 'nexus', 'modid': m}) for m in modids}
        import modops
        frags = [f'r{i}:mod(modId:"{m}",gameId:1704){{{_REQ_SEL}}}' for i, m in enumerate(modids)]
        try: res = modops.nexus_query('query { ' + j1(frags) + ' }', {})
        except modops.ModopsError as exc:
            if (res := _gql_salvage(exc)) is None:
                if (err := _gql_classify(exc)) is not None: raise err from exc
                raise
        if ndict(res) or ((errs := res.get('errors')) and any_in(_SCHEMA_ERR_TERMS, cf(j1(
            (f"{gs(e, 'message')} {gs(gmap(e, 'extensions'), 'code')}" for e in (errs if is_list(errs) else ()) if is_dict(e)))))):
            raise RequirementsSchemaError('Nexus GraphQL validation errors')
        if errs:
            if is_list(errs) and any((is_dict(e) and _X66(e) for e in errs)):
                raise BatchItemError('Nexus GraphQL batch item error')
            raise modops.ModopsError('Nexus GraphQL server error')
        return {mid: ({'requirements_unverified': True, 'requirements': []} if nlist((nodes := og(og((data := og(res.get(f'r{i}'), 'modRequirements')),
            'nexusRequirements'), 'nodes'))) or nlist((dlc := og(data, 'dlcRequirements'))) else {'requirements': [n for n in nodes
            if not _rs(add.JUDGE['optional'], text_of(og(n, 'notes')))] + _add_dlc_rows(dlc)}) for i, mid in enumerate(modids)}

    def metadata_batch(self, modids, *, step=20, max_calls=None, calls_out=None, budget_ok=None):
        if not (mids := [m for m in dict.fromkeys(modids) if is_int(m) and m > 0]) or self._nexus is not None: return {}
        import modops
        def pick(res, j):
            if ndict((data := res.get(f'm{j}'))) or ng(data, 'name') or nlist((raw_f := res.get(f'f{j}'))): return _OMIT
            info = mkd('files name author version updated adult description summary tags nexus_category requirements contents metadata_complete', [_sized(f) for f in raw_f if is_dict(f)], data['name'], gstr(data, 'author'), _X78(data), data.get('updatedAt'), data.get('adultContent'), _X768(data), _X769(data), glist(data, 'tags'), _X64(gmap(data, 'modCategory')), [], None, True)
            return {**info, 'requirements_unverified': True} if ndict((item := data.get('modRequirements'))) else {**info, 'requirements': _X770(gmap(item,
                'nexusRequirements')) + _add_dlc_rows(item.get('dlcRequirements'))}
        return _batched(mids, None, lambda j, m: f'm{j}:mod(modId:"{m}",gameId:1704){{name author version updatedAt adultContent description summary tags{{name}} modCategory{{name}} {_REQ_SEL}}} f{j}:modFiles(modId:"{m}",gameId:1704){{fileId name version category categoryId date sizeInBytes description}}',
            pick, key=lambda m: m, query_fn=modops.nexus_query, calls=nn(calls_out, [0]),
            cap=max(0, max_calls) if max_calls is not None else len(mids), step=step, budget_ok=budget_ok, classify=True)

    def file_contents(self, modid, fileid):
        return (self._contents or add.nexus_file_contents)(modid, fileid)

    def identify(self, url):
        return parsed if 'verdict' not in (parsed := add.parse_url(url)) and _X287(parsed, _QT25) else None

    def metadata(self, item):
        if (kind := _X122(item)) == 'nexus':
            info = (self._nexus or add.nexus_metadata)(item['modid'])
            ban(ndict(info), 'Nexus metadata must be an object')
            if _X711((info := dict(info))) and _X168(item) and vgt(item, 'fileid', 0):
                if (idx := self.file_contents(item['modid'], item['fileid'])) is not None:
                    info['contents'] = idx
            return info
        if kind == 'github':
            info = (self._github or add.github_metadata)(item['repo'], _X270(item))
            ban(ndict(info), 'GitHub metadata must be an object')
            return info
        return

    def resolve(self, requirement):
        return None if ndict(requirement) else self.identify(url) if is_text((url := gor2(requirement, 'url',
                'source_url'))) and url else self.identify(f'https://www.nexusmods.com/skyrimspecialedition/mods/{mid}') if (mid := requirement_modid(requirement)) is not None and _X772(requirement) else None
RENEWAL_SLOTS_FILE = COMMUNITY_SOURCES.with_name('renewal-slots.json')
TIER_1_CALL_CAP = 60

def _has_ok17_dll(txt):
    s = text_of(txt)
    return any((nrx(_NEG_17_DLL, s[max(0, m.start() - 50):m.start()]) and nrx(_POST_NEG_17_DLL, s[m.end():m.end() + 40]) for m in _OK17_DLL.finditer(s)))

def _hard_bad_dll(modid, dll_paths, text):
    return modid in _BAD_DLL_IDS or any((ncf(Path(p)) in _BAD_DLL_NAMES for p in dll_paths)) or rx_b(_QR101, text)

def _bad_rt(txt, name=None):
    return bool(add.BAD_RUNTIME.search(txt) and nrx(add.OK_RUNTIME, nn(name, txt)))

def wrong_build(f):
    text = _TAG_HTML_RX.sub(' ', f"{(_c0 := gnm(f))} {_X768(f)}")
    if _bad_rt(f"{_c0} {_X146(f)}", text_of(_c0)) or _bad_rt(text):
        return True
    builds = _BUILD.findall(text)
    return False if any((b.startswith('7.') for b, _ in builds)) or _QR102.search(text) or any((plus for _, plus in builds)) else bool(builds
            or _QR103.search(text))

def _nx_files(mid, fid=None):
    return 'https://www.nexusmods.com/skyrimspecialedition/mods/%s?tab=files' % mid + (f'&file_id={fid}' if fid else '')

def _norm_title(val):
    return _QR104.sub(' ', cfo(val)).strip()

def _nk(v):
    return _norm_title(v).replace(' ', '')
_spaced = lambda v: _QR105.sub(' ', v)

def _idents(e):
    out = [(nm := _VER.sub('', _X284(e))), sp_s((repo := gs_o(e, 'repo')))[-1], _VER.sub('', gs_o(e, 'archive')) if repo else '']
    if (m := _QR106.fullmatch(nm)) and re.match('.*'.join(m[1] or m[4]), m[2] or m[3], _RI):
        out.append(m[2] or m[3])
    return {k for v in out if (k := _nk(v))}

def _all_esl(pl):
    return all((_X541(p) for p in pl))

def _is_light(r):
    pl = _X82(r)
    txt = f"{_X64(r)} {_X769(r)}"
    desc = f"{gstr(r, 'file_description')} {_X768(r)}"
    return True if _all_esl(pl) or True in (r.get('esl'), _X424(r)) else False if _SRC_RX[0].search(
        f"{txt} {gstr(r, 'file_name')} {desc}") else bool(_LIGHT.search(gstr(r, 'file_name')) or (_X19(pl) and (_LIGHT_SUM.search(txt)
                or _SRC_RX[1].search(desc))))

def _safe_name(raw, mid, seen):

    def plain(s):
        return _X25(_QR107.sub(' ', _QR117.sub('-', str(s))))
    mid = plain(mid)
    n = 1
    clean = out = _X25(plain(raw or '')[:155]) or f'Nexus {mid}'
    if _WIN_DEV_RX.fullmatch(clean):
        clean = out = 'Mod {} {}'.format(clean, mid)
    while cfin(out, seen):
        out, n = ('{} ({}{})'.format(_X25(clean[:140]), mid, f'-{n}' if n > 1 else ''), n + 1)
    seen.add(cf(out))
    return out
_SLOTS_MEMO = StatMemo(64, copy_on_return=False)

def _slots_ro(path=None):
    return _SLOTS_MEMO.get_or_compute(Path(path or RENEWAL_SLOTS_FILE), lambda p: _typed(p, 'renewal-slots'))

def _slots_cfg(path=None):
    return copy.deepcopy(_slots_ro(path))

def blocked_fn(cfg=None):
    cfg = cfg or _slots_cfg()

    def key(v):
        return _nk(v) or cfo(v)
    ids = {str(i) for k in ('blocked_modids', 'engine_fixes_toml_blocklist', 'cs_aio_subsumed_blocklist') for i in gseq(cfg, k) if i}
    names = {key(n) for n in gseq(cfg, 'blocked_names') if n}
    return lambda e: _X705(e) in ids or key(gnm(e)) in names or key(_X176(e)) in names

def _dl_index(ctx, want=(), *, online=True):
    import modops
    for (m, _), p in vit((idx := {'by_id': _oc().arrived(ctx, want, online=online), 'by_mod': {}, 'by_name': {}}), 'by_id'):
        idx['by_mod'].setdefault(m, p)
    for root in (_X366(ctx), _X31(ctx), *(xd if is_list((xd := og(ga(ctx, 'local_settings'), 'extra_download_dirs'))) else ())):
        if not root or nisd(root):
            continue
        rows = modops.cache_index(Path(root))
        for p in sk(Path(root).iterdir(), lambda q: (fmns(q), q.name), rev=True):
            if nisf(p) or extl(p) not in _QT9:
                continue
            idx['by_name'].setdefault(ncf(p), p)
            mt = rtext(meta, 'utf-8-sig') if isf((meta := _X180(p))) else ''
            mid, fid = (_X91(m) if (m := _rs('^%s=(\\d+)' % k, mt, _RM)) else 0 for k in _QT24)
            if not (mid and fid) and is_dict((row := rows.get(p.name))) and (row.get('size', (size := fsz(p))) == size):
                mid, fid = (v if is_int((v := row.get(k))) else old for k, old in (('modid', mid), ('fileid', fid)))
            if mid > 0:
                idx['by_mod'].setdefault(mid, p)
                if fid > 0:
                    idx['by_id'].setdefault((mid, fid), p)
    return idx

def _published(nodes, *, allow_adult=False):
    return [n for n in nodes if is_dict(n) and (allow_adult or gnis(n, 'adultContent')) and cfeq(n.get('status', 'published'), 'published')
        and (not _add_foreign_page(n))]

def _mods_frag(category, term=None, count=40, offset=0, *, include_adult=False):
    return 'mods(filter: { ' + jc(['gameId: [{ value: "1704", op: EQUALS }]'] + ([] if include_adult
            else ['adultContent: [{ value: false, op: EQUALS }]']) + ([f'categoryName: [{{ value: {_jdumps(category)}, op: EQUALS }}]'] if category
            else []) + ([f'name: [{{ value: {_jdumps(term)}, op: WILDCARD }}]'] if term
            else [])) + f' }}, count: {int(count)}' + (f', offset: {int(offset)}' if offset and int(offset) > 0
            else '') + ', sort: [{ endorsements: { direction: DESC } }]) ' + '{ nodes { modId name version updatedAt endorsements downloads status adultContent modCategory { name } summary tags { name } } }'

def _gql_category_mods(query_fn, category, *, term=None, count=40, calls=None, cap=TIER_1_CALL_CAP, offset=0, raw=False, include_adult=False):
    if calls is not None and vge(calls, 0, cap):
        return []
    if calls is not None:
        calls[0] += 1
    return (lambda ns: ns if raw else _published(ns, allow_adult=include_adult))(as_list(_X770(gmap(query_fn('query { ' + _mods_frag(category, term, count,
        offset, include_adult=include_adult) + ' }', {}) or {}, 'mods'))))
_OMIT = object()

def _batched(keys, single, frag, pick, *, key, query_fn, calls, cap, sink=None, step=35, budget_ok=None, classify=False):
    out = nn(sink, {})
    step = 1 if single is not None else step

    def _run(sub, lim):
        if not sub or vge(calls, 0, lim) or (budget_ok and (not budget_ok(calls[0] + 1))):
            return
        calls[0] += 1
        if single is not None:
            out.update({key(k): v for k in sub if (v := single(k)) is not _OMIT})
            return
        try:
            res = query_fn('query { ' + j1((frag(j, k) for j, k in enumerate(sub))) + ' }', {}) or {}
        except Exception as exc:
            if (res := _gql_salvage(exc)) is None:
                if 'batch item error' in cf(exc):
                    if _X145(sub) and vlt(calls, 0, lim):
                        _run(sub[:len(sub) // 2], lim)
                        _run(sub[len(sub) // 2:], lim)
                    return
                if classify and (err := _gql_classify(exc)) is not None:
                    raise err from exc
                raise
        if classify and ndict(res):
            raise RequirementsSchemaError('Nexus GraphQL validation errors')
        for j, k in enumerate(sub):
            if (v := pick(res, j)) is not _OMIT:
                out[key(k)] = v
    for idx, ch in enumerate((chunks := [keys[i:i + step] for i in range(0, len(keys), step)])):
        if vge(calls, 0, cap):
            break
        _run(ch, max(calls[0] + 1, cap - (len(chunks) - idx - 1)))
    return out

def _sized(f, k='sizeInBytes'):
    return {**f, k: int(v) if (v := gs_s(f, k)).isdecimal() else None}

def _batch_mod_files(mids, *, query_fn, files_fn, calls, cap, sink=None):
    return _batched(mids, files_fn and (lambda m: files_fn(m) or []), lambda j,
        m: 'm{}:modFiles(modId:"{}",gameId:1704){{fileId name version category categoryId date sizeInBytes description}}'.format(j,
        m), lambda res, j: lmap(_sized,
        raw) if is_list((raw := res.get(f'm{j}'))) else _OMIT, key=lambda m: m, query_fn=query_fn, calls=calls, cap=cap, sink=sink)

def _batch_mod_contents(pairs, *, query_fn, contents_fn, calls, cap, sink=None, sample=0):
    return _batched(pairs, contents_fn and (lambda p: contents_fn(*p)),
        lambda j, p: f'a{j}:modFileContents(filter:{{fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}]}},count:{sample
                or 1}){{totalCount nodes{{filePath}}}} c{j}:modFileContents(filter:{{op:AND,fileId:[{{value:{p[1]}}}],gameId:[{{value:1704}}],filter:{_ORS}}},count:60){{nodes{{modId filePath}}}}',
        lambda res, j: _X770(gmap(res, f'c{j}')) + _X770(a)[:sample] if (a := gmap(res, f'a{j}')).get('totalCount') else None,
        key=_X112(), query_fn=query_fn, calls=calls, cap=cap, sink=sink, step=20)

def _tex_key(f, tier):
    nm = _X45(f)
    nv = cf(f"{nm} {_X78(f)}")

    def hit(rx, s=nm):
        return bool(_rs(f'(?<![a-z0-9])(?:{rx})(?![a-z0-9])', s))
    return ((2 if tier == '4K' and hit('pbr') else 1 if tier == '2K' and hit('pbr') else 0) + (-4 if tier in _QT23 and hit('8k',
            nv) else -3 if tier == '1K' and hit('4k', nv) else -2 if tier == '2K' and hit('4k', nv) else -2 if tier == '4K' and hit('8k',
            nv) else -4 if tier == '4K' and hit('1k|x1024|512|performance|lite|reduced|low[ _-]?res|mid[ _-]?quality|downscale|fps[ _-]?boost')
            and (not hit('4k|cubemaps?')) else 3 if tier == '4K' and hit('4k') and (not hit('1k|2k')) else 2 if tier == '4K' and hit('4k')
            else 3 if tier == '2K' and hit('2k') and (not hit('1k|4k')) else 3 if tier == '1K' and hit('1k|performance|lite') and (not hit('2k'))
            else -2 if tier == '4K' and hit('1k|512|performance|lite') and (not hit('4k|2k')) else -1 if tier == '4K' and hit('2k') and (not hit('4k'))
            else 1 if tier in _QT23 and hit('2k') else 0), (2 if hit('no[ _-]?esps?|pluginless', nv) else 0) + (1 if hit('esl|espfe', nv) else 0))

def _union_rx(pats):
    return _rcomp('|'.join(parts)) if (parts := [f'(?i:{p[4:]})' if p.startswith('(?i)') else f'(?:{p})' for p in pats]) else None
_BASE_SLOTS = _typed(RENEWAL_SLOTS_FILE, 'renewal-slots')
_TRAPS = gmap(_BASE_SLOTS, 'curation_traps')
_rc = _rcomp
PLATFORM_KEYS = m_tup(tuple, gt(_BASE_SLOTS, 'platform_keys'))
_OVERHAUL_DEPS = tuple(((_rc(m), _rc(b)) for m, b in gt(_BASE_SLOTS, 'overhaul_deps')))
_OVERHAUL_ANY = _union_rx([m for m, _ in gt(_BASE_SLOTS, 'overhaul_deps')])
_FREE_CC = frozenset(map(str.casefold, gt(_BASE_SLOTS, 'free_cc')))
_PAID_CC_PACKS = tuple(((_rc(p), m_tup(str.casefold, cs)) for p, cs in gt(_BASE_SLOTS, 'paid_cc_packs')))
_PAID_CC_ANY = _union_rx([p for p, _ in gt(_BASE_SLOTS, 'paid_cc_packs')])
_BAD_DLL_IDS = frozenset(gt(_TRAPS, 'bad_dll_modids'))
_BAD_DLL_NAMES = frozenset(map(str.casefold, gt(_TRAPS, 'bad_dll_names')))
_STACK_CONFLICTS = tuple(((r['reason'], _rc(r['cand']), _rc(r['active'])) for r in gt(_TRAPS, 'stack_conflicts')))
_STACK_ANY = _union_rx(plk(gt(_TRAPS, 'stack_conflicts'), 'cand'))
_MTD_ACT, _MTD_CAND = (_rc(v) if (v := _TRAPS.get(k)) else None for k in _QT22)
_VIS_DOWN_ANY = _union_rx([_VISUAL_DOWNGRADE.pattern, *filter(None, (_TRAPS.get('visual_downgrade_extra'),))])
_FILLER_ANY = _union_rx([_FILLER_RX.pattern, *filter(None, (_TRAPS.get('filler_extra'),))])
_STALE_ANY = _union_rx([_STALE.pattern, *filter(None, (_TRAPS.get('stale_extra'),))])
_QOC_AUX_RX = _rc(
    r'\b(?:retextures?|pbr|settings?\s+loader|soundtracks?|npc\s+overhaul|(?:elevenlabs\s+voiced|voiced\s+(?:addon|add-on|patch|narration))|replacers?'
    r'|(?:landscapes?|textures?|books?|mesh(?:es)?)\s+fix(?:es)?|start\s+when\s+you\s+want|delayed\s+start)\b', _RI)
_LOW_CAT45_RX = _rc(r'(?<![a-z0-9])(?:512|1k|1024|downscale)(?![a-z0-9])', _RI)
_FW_SOTA_RX = _rc(r'\b(?:oif|object\s+impact\s+framework|sound\s+record\s+distributor|srd|music\s+type\s+distributor|mtd|commonlibsse-?ng|simonrim)\b', _RI)
_GP_RICH_RX = _rc(
    r'\b(?:quest|dungeon|encounter|boss|overhaul|follower|companion|simonrim|spell|magic|combat'
    r'|moveset|behavior|dialogue|ai\b|survival|alchemy|enchant|smithing|crime|stealth|bard|perk|new\s+land)\b', _RI)
_SPAM_PEN_RX = _rc(
    r'\b(?:smoothcam.*preset|camera\s+preset|truehud\s+preset|cs\s*2\.?0?\s+preset|lut\s+preset'
    r'|reshade\s+preset|voice\s+pack|dbvo\b|pc\s+head\s+tracking|reskin|recolor(?:ed)?|music\s+replacer|settings?\s+loader)\b', _RI)
_BASE_BLOCKED = blocked_fn(_BASE_SLOTS)
_BASE_EXCL = tuple((_rc(p, _RI) for p in gt(_BASE_SLOTS, 'exclude_patterns')))
_EF_BLOCK_IDS = frozenset(gseq(_BASE_SLOTS, 'engine_fixes_toml_blocklist')) | frozenset((108069, 143617, 178468, 92919, 103083))
_CS_SUBSUMED_IDS = frozenset(gseq(_BASE_SLOTS, 'cs_aio_subsumed_blocklist'))
_SCR_DATA = _jl(
    '{"hard":[".reg",".cmd",".vbs",".msi",".jar",".8bi",".docx",".synth"],"src":[".exe",".cpp",".h",".hpp",".pas",".py"],'
    '"pr":[["ENB_PRESET","(?:^|/)enbseries/[^/]+\\\\.(?:fx|fxh|ini)$|(?:^|/)(?:enbseries|enblocal)\\\\.ini$"],'
    '["UI_CONFLICT","(?:^|/)scripts/ski_configmanager\\\\.pex$"],["CONTROLMAP_CONFLICT","(?:^|/)controlmap\\\\.txt$"],'
    '["MAIN_MENU_CONFLICT","(?:^|/)meshes/interface/logo/logo\\\\.nif$|(?:^|/)textures/interface/objects/mainmenuwallpaper[^/]*\\\\.dds$"]],'
    '"nr":[["GRASS_BREAKER","\\\\b(?:remove\\\\s+grass|blank\\\\s+grass)\\\\b"],["STACK_BREAKER","\\\\bworld\\\\s+randomizer\\\\b"],'
    '["UI_CONFLICT","\\\\bmenumaid\\\\b"],["CONTROLMAP_CONFLICT","\\\\bquick\\\\s*save\\\\s+and\\\\s+load\\\\s+disabler\\\\b"],'
    '["MAIN_MENU_CONFLICT","\\\\bmain\\\\s*menus?\\\\b.*\\\\b(?:replacer|theme|fantasy|nordic|vintage)\\\\b"]],'
    '"rx":["\\\\b(?:not|no|never|cannot|can\x27t|non[- ]?)\\\\s+(?:(?:be|compact|convert|flag|flagged|mark|marked|as|or|an?)\\\\s+){0,4}(?:esl|esp[- ]?fe|light\\\\s+plugin)\\\\b",'
    '"\\\\b(?:esp[- ]?fe|esl[- ]?(?:flagged|i?fied)|(?:flagged|marked)\\\\s+(?:as\\\\s+)?(?:an?\\\\s+)?esl|light\\\\s+plugin)\\\\b(?!\\\\s+(?:version|option|patch))",'
    '"(?:^|/)strings/(?:skyrim|update|dawnguard|hearthfires|dragonborn)_english\\\\.(?:dl|il)?strings$|(?:^|/)strings/[^/]+_(?:german|french|spanish|italian|russian|polish|japanese|korean|czech|portuguese|deutsch)\\\\.(?:dl|il)?strings$|(?:^|/)interface/translate_english\\\\.txt$",'
    '"(?:^|/)shaders/terrainblending/|(?:^|/)particlelights/[^/]+\\\\.ini$",'
    '"\\\\b(?:vanilla\\\\s+grass|grass\\\\s+precache)\\\\b",'
    '"\\\\b(?:batch\\\\s+files?|godly\\\\s+stats|complete\\\\s+.+\\\\s+instantly|without\\\\s+tedious|console\\\\s+command)\\\\b",'
    '"(?:^|/)meshes/actors/character/character assets(?: female)?/skeleton[^/]*\\\\.nif$",'
    '"(?:\\\\bxp(?:msse|32)\\\\b.*\\\\bpatch(?:es)?\\\\b|\\\\bpatch(?:es)?\\\\b.*\\\\bxp(?:msse|32)\\\\b)"]}'
)
_HARD_NON_MOD_EXT = vt(_SCR_DATA, 'hard')
_SRC_TOOL_EXT = vt(_SCR_DATA, 'src')
_SCR_PATH_RX = tuple((k, _rc(p, _RI)) for k, p in _SCR_DATA['pr'])
_SCR_NAME_RX = tuple((k, _rc(p, _RI)) for k, p in _SCR_DATA['nr'])
_SRC_RX = tuple(_rc(p, _RI) for p in _SCR_DATA['rx'])

def _is_vr_only(nm, fn='', summ='', nxcat='', tags=()):
    return True if cfo(nxcat) == 'vr' else True if any((cfeq(_X339(t, t), 'skyrim vr required') for t in tags
            or ())) else True if fn and (_VR_ONLY_RX.search(fn) or _VR_TOK.search(fn)) and nrx(_SE_AE_TOK, fn) and nrx(_VR_MULTI_RX,
            fn) else nrx(_VR_MULTI_RX, (full := '{} {} {}'.format(nm, fn, summ))) and bool((_VR_ONLY_RX.search(full) or _VR_TOK.search(nm))
            and nrx(_SE_AE_TOK, full))

_SRC_T = qa_table('sources')
_FW_RULES = m_tup(tuple, _SRC_T['fw_rules'])
_CAT_ANCHORS = {k: tuple(v) for k, v in vit(_SRC_T, 'cat_anchors')}

def _pick_main(files, texture_tier=None, mod_name=''):
    norm = [{**f, 'fileId': f.get('fileId', _X182(f))} for f in files or () if is_dict(f) and nrx(_STALE, _X284(f))]

    def _cat(f): return str(f.get('category', gs(f, 'categoryId'))).upper()
    def is_main(f): return _cat(f) in add.MAIN
    if any((is_main(f) and (not _add_foreign(gnm(f))) for f in norm)):
        norm = [f for f in norm if not _add_foreign(gnm(f))]
    if not (mains := [f for f in norm if is_main(f) and _X142(f) and vgt(f, 'fileId', 0)]):
        if _X19((active := [f for f in norm if _cat(f) in add._ACTIVE_CATS and _X142(f) and vgt(f,
                'fileId', 0) and (not wrong_build(f)) and nrx(_NON_MOD, _X284(f))])):
            return active[0]
    if (ok := [f for f in mains if not wrong_build(f)]):
        norm = [f for f in norm if f not in mains or f in ok]

    def prim(f):
        s = f"{_X64(f)} {_X78(f)}"
        return nrx(_ADDON_MAIN, _rsub(_resc(mod_name), ' ', s, flags=_RI) if mod_name else s)
    if texture_tier in TEX_TIERS and ok and _X145({_tex_key(f, texture_tier) for f in ok}):
        return max(ok, key=lambda f: (prim(f), *_tex_key(f, texture_tier), f['fileId']))
    if (prim_ok := lflt(prim, ok)) and llt(prim_ok, len(ok)):
        norm = [f for f in norm if f not in ok or f in prim_ok]
    return ch if (ch := add.choose_file(norm)[0]) else max(ok or mains, key=lambda f: (prim(f), f['fileId']), default=None)

@lru_cache(maxsize=4096)
def _patch_base_info(en):
    if not en or _PATCH_TITLE.search(en):
        return
    head = _X440(_DASH_SPLIT.split(base, maxsplit=1)) if '-' in (base := _VER.sub('', en).strip()) else ''
    if not (' ' in head and _X608(head) and _X110(size._stems(head) - size._GENERIC)):
        head = ''
    return (cf(base) if _X655(base) else '', cf(head), sb if _X99((sb := size.subject(base))) else None)

def _rn(e):
    return e if is_text(e) else text_of(_X339(e) or ga(e, 'name'))

def _on_rows(existing):
    return [e for e in existing if (is_dict(e) or (e if is_text(e) else ga(e, 'name')))
            and og(e, 'enabled', True) and ga(e, 'enabled') is not False and not (og(e, 'profile_disabled') or ga(e, 'profile_disabled'))]

def _active_tuple(existing):
    return m_tup(_rn, _on_rows(existing))

@lru_cache(maxsize=32)
def _patch_base_rows(names):
    rows = []
    for en in names:
        if en and (info := _patch_base_info(en)) is not None:
            ap(rows, en, cf(en), *info)
    return tuple(rows)

@lru_cache(maxsize=256)
def _overhaul_present(names, idx):
    brx = sub2(_OVERHAUL_DEPS, idx, 1)
    return any((brx.fullmatch(_clean_base(n)) for n in names))

@lru_cache(maxsize=32)
def _has_nordic_ui(names):
    return amap(_NORDIC_UI_BASE.search, names)

def _match_patch_bases(name, existing, *, first_only=False):
    low_nm = cfo(name)
    subj = size.subject(name)
    out = []
    for en, en_cf, base_cf, head_cf, sb in _patch_base_rows(_active_tuple(existing)):
        if en_cf == low_nm:
            continue
        if base_cf and base_cf in low_nm or (head_cf and head_cf in low_nm and _rs(f'(?i)(?<![a-z0-9]){_resc(head_cf)}(?![a-z0-9])', low_nm)) or (subj
            and sb and (sb <= subj)):
            out.append(en)
            if first_only:
                return out
    return uniq(out)

@lru_cache(maxsize=4096)
def _clean_base(name):
    return _ED_TAIL.sub('', _VER.sub('', text_of(name)).strip()).strip(' -_:')

def _cc_orphan(cand, nm, fn, file_paths, have_cc):
    if any(((g := cf(gf)).startswith('cc') and g not in have_cc for gf in gseq(cand, 'game_files'))):
        return True
    joined = j1(file_paths) if file_paths else ''
    if file_paths and any((nany((p.startswith('cc%s-' % cf(code)) for p in have_cc)) for code in _CC_DIR_RX.findall(joined))):
        return True
    if (file_paths or 'cc' in cf(f'{nm} {fn}')) and any((cfnin(m, have_cc) for m in _CC_PLG_RX.findall('{} {} {}'.format(nm, fn, joined)))):
        return True
    hay = f'{nm} {fn_cc}'.strip() if (fn_cc := (' - '.join((s for s in _DASH_SPLIT.split(fn) if nrx(_COMPAT_RX, s))) if fn and 'compat' in cf(fn)
            else fn)) else nm
    return False if _CC_VANILLA_MULTI.search(nm) and nrx(_CC_EXPLICIT_TAG, nm) else bool(_PAID_CC_ANY and _PAID_CC_ANY.search(hay) and any((prx.search(hay)
            and nany((c in have_cc for c in req_ccs)) for prx, req_ccs in _PAID_CC_PACKS)) or (have_cc <= _FREE_CC and 'creation club' in cf(hay)
            and nrx(_CC_FREE_WORDS, hay) and nrx(_CC_MENU_RM, hay)))

def quest_overhaul_conflicts(cand, active, *, paths=(), cfg=None):
    if not (nm := _X284(cand)) or _PATCH_TITLE.search(nm) or _add_ADDON.search(nm) or _add_CHINESE.search(nm):
        return []
    mid = int(mv) if is_text((mv := gmid(cand))) and mv.isdigit() else gmid(cand)
    plugs = smap(cf, _X82(cand))
    ws = {cf(w) for p in paths or () for m in [_WS_PATH.search(sl(str(p)))] if m for w in [cf(m[1] or m[2] or '')] if w and w not in _VANILLA_WS}
    cand_aux = rx_b(_QOC_AUX_RX, nm)
    hits = []
    for slot in gseq(cfg or _slots_cfg(), 'quest_overhaul_conflicts'):
        if ndict(slot):
            continue
        sids = set(filter(is_int, gseq(slot, 'modids')))
        splugs = smap(cf, _X82(slot))
        rx = gor(slot, 'match_words', '(?!)')
        direct = mid in sids or bool(plugs & splugs) or bool(ws & smap(cf, gseq(slot, 'worldspaces')))
        if cand_aux and not direct:
            continue
        try:
            matched = direct or bool(_rs(rx, nm, _RI))
        except _rerr:
            continue
        if not matched:
            continue
        for e in active:
            if not (en := _X284(e)) or cfeq(en, cf(nm)) or (is_int(mid) and _X169(e, mid)):
                continue
            if _PATCH_TITLE.search(en) or _add_ADDON.search(en) or _add_CHINESE.search(en) or _X369(e):
                continue
            e_direct = _X192(e, sids) or bool(smap(cf, _X82(e)) & splugs)
            if _QOC_AUX_RX.search(en) and not e_direct:
                continue
            if e_direct or _rs(rx, en, _RI):
                hits.append(en)
    return uniq(hits)

def screen_candidate_quality(cand, existing, *, texture_tier=None, has_pbr_stack=None, has_modern_anim_stack=None, game_data_plugins=None, installed_cc=None,
        allow_foreign_body=False):
    def g(k): return gs_o(cand, k)
    nm = g('name')
    fn = g('file_name')
    summ = g('summary') or g('why')
    nxcat = g('nexus_category')
    cat = g('category')
    nfs = f'{nm} {fn} {summ}'
    body_txt = f'{nm} {fn}' if fn else nm
    if (early := ('OBSOLETE_OR_EXCLUDED' if _STALE_ANY.search(body_txt)
            else 'MODDERS_RESOURCE' if nxcat == 'Modders Resources' or ('modder' in cf(nm) and _MODDER_RES_RX.search(nm))
            else 'NON_MOD' if _NON_MOD.search(f'{nm}\n{fn}' if fn and fn != nm else nm)
            else 'FILLER_NOISE' if _FILLER_ANY.search(nm) else None)):
        return early
    np_ = lambda p: sl(str(og(p, 'filePath', p)))
    file_paths = lmap(np_, gseq(cand, 'file_paths'))
    dll_paths = uniq([*map(np_, (*gseq(cand, 'dll_paths'), *(d if is_seq((d := cand.get('dlls'))) else ()))),
            *(p for p in file_paths if _SKSE_DLL.search(p) or cf_end(p, '.dll'))])
    mid = int(mv) if is_text((mv := gmid(cand))) and mv.isdigit() else gmid(cand)
    if gb(cand, 'dll') or gb(cand, 'dlls') or any((_SKSE_DLL.search(p) or cf_end(p, '.dll') for p in dll_paths)):
        txt = f"{nfs} {g('file_description')} {j1(dll_paths)}"
        if _hard_bad_dll(mid, dll_paths, (tfv := f"{txt} {g('file_version')}")) or _bad_rt(tfv, fn) or (fn and _VR_TOK.search(fn)
                and nrx(_SE_AE_TOK, fn)) or (_PRE17_DLL.search(tfv) and not _has_ok17_dll(tfv)):
            return 'INCOMPATIBLE_DLL_RUNTIME'
    if _is_vr_only(nm, fn, summ, nxcat, _X766(cand)): return 'VR_ONLY'
    low_paths = lmap(cf, file_paths)
    has_game = any((p.endswith(_GAME_EXTS) for p in low_paths))
    no_zh = nrx(_add_CHINESE, body_txt)
    a_summ = str(g('summary') or g('description') or g('why'))
    a_paths = (*file_paths, *dll_paths)
    act_t = _active_tuple(existing)
    if (rej := ('ENGINE_FIXES_TOML_OVERRIDE' if mid in _EF_BLOCK_IDS or (mid != 17230 and any((f'/{p}'.endswith('/enginefixes.toml') for p in low_paths)))
            else 'CS_1X_SUBSUMED' if mid in _CS_SUBSUMED_IDS or (mid != 86492 and amap(_SRC_RX[3].search, low_paths))
            else 'SKELETON_OVERWRITE' if mid != 1988 and amap(_SRC_RX[6].search, low_paths) and nrx(_SRC_RX[7], body_txt)
            else 'FOREIGN_TRANSLATION' if _add_foreign_page(cand) or (no_zh and nrx(add._EN_TR, nfs) and (_FOREIGN_STRONG_RX.search(body_txt)
                or ((_add_foreign(nm) or _add_foreign(fn)) and (_FOREIGN_TRANS_KW.search(nfs) or _FOREIGN_TAG_RX.search(body_txt)))
                or (file_paths and ng(cand, 'file_paths_truncated') and (tr := [p for p in low_paths if '/interface/translations/' in f'/{p}' and p.endswith('.txt')])
                    and nany((p.endswith(_QT21) for p in tr)))))
            else 'INCOMPATIBLE_ANIMATION' if (fn and _MCO_TOK.search(fn) and not (_BFCO_RX.search(fn) or _OAR_TOK.search(fn) or _NEG_FNIS.search(fn)) and amap(_BFCO_RX.search, act_t)) or (
                not (_BFCO_RX.search(body_txt) or (a_paths and amap(_BFCO_RX.search, a_paths))) and (
                (a_paths and amap(_OLD_ANIM_PATH.search, a_paths)) or (_OLD_ANIM_FW.search(nm) and nrx(_NEG_FNIS, nm))
                or (_OLD_ANIM_MOVESET.search(body_txt) and nrx(_NEG_FNIS, body_txt))
                or (a_summ and ('requir' in (sl_ := cf(a_summ)) or 'only' in sl_) and _LEGACY_SUMM_RX.search(a_summ)
                    and nrx(_BFCO_RX, a_summ) and nrx(_NEG_FNIS, a_summ) and (has_modern_anim_stack if has_modern_anim_stack is not None
                    else amap(_MODERN_ANIM_RX.search, act_t)))))
            else 'NON_MOD' if low_paths and (any((p.endswith(_HARD_NON_MOD_EXT) for p in low_paths)) or (not has_game and any((p.endswith(_SRC_TOOL_EXT)
                    for p in low_paths))))
            else 'CHEAT_BAT_FILE' if low_paths and not has_game and any((p.endswith('.txt') for p in low_paths)) and _SRC_RX[5].search(nfs)
            else 'CHT_OVERWRITE' if no_zh and amap(_SRC_RX[2].search, low_paths)
            else 'GRASS_BREAKER' if any((p.endswith('.cgid') for p in low_paths)) or _SRC_RX[4].search(body_txt)
            else nx((k for k, rx in _SCR_PATH_RX if (k != 'UI_CONFLICT' or mid != 12604) and amap(rx.search, low_paths)))
            or nx((k for k, rx in _SCR_NAME_RX if (k != 'UI_CONFLICT' or mid != 12604) and rx.search(body_txt)))
            or ('BLOCKED_MOD' if _BASE_BLOCKED(cand)
            else 'INCOMPATIBLE_BODY' if not allow_foreign_body and _FOREIGN_BODY_RX.search(body_txt) and nrx(_OUR_BODY_RX, f'{body_txt} {summ}')
            else 'FONT_FILE' if no_zh and amap(_FONT_PATH_RX.search, file_paths)
            else 'CHEAT_BAT_FILE' if file_paths and amap(_BAT_PATH_RX.search, file_paths) and not has_game
            else 'ORPHAN_CC_CONTENT' if _cc_orphan(cand, nm, fn, file_paths, smap(cf, cc_src) if (cc_src := nn(game_data_plugins,
                    installed_cc)) is not None else _FREE_CC)
            else None))):
        return rej
    stripped = j1(_OPT_DEP_CLAUSE.sub(' ', nm).split()) if '(' in nm or 'compatible' in cf(nm) or 'vanilla' in cf(nm) else nm
    req_s = j1(_REQ_RX.findall(summ)) if summ and 'requir' in cf(summ) else ''
    probe = f'{stripped} {fn} {req_s}'.strip() if fn or req_s else stripped
    if _OVERHAUL_ANY and _OVERHAUL_ANY.search(probe):
        cn = _clean_base(nm)
        hits = [(mrx, _overhaul_present(act_t, idx)) for idx, (mrx, brx) in enumerate(_OVERHAUL_DEPS)
            if (m := mrx.search(probe)) and nrm(_QR108, probe[m.end():]) and not (fn and _QR109.search(fn) and nrx(mrx, fn)) and nfm(brx, cn)]
        if fn and any((ok and mrx.search(fn) for mrx, ok in hits)):
            hits = [(mrx, ok) for mrx, ok in hits if ok or mrx.search(fn)]
        if any((not ok for _, ok in hits)): return 'ORPHAN_PATCH'
    on = _on_rows(existing)
    pbr = has_pbr_stack if has_pbr_stack is not None else (amap(_PBR_RX.search, act_t) or any((_PBR_RX.search(_ef_lbl(e)) for e in on)))
    if (mid_rej := ('ORPHAN_PATCH' if _PATCH_TITLE.search(nm) and ng(cand, 'patch_for')
            and not ((reqs := [cf(r) for r in _X370(cand) if strip_s(r)]) and all_in(reqs, cfs(act_t)))
            and not _match_patch_bases(nm, existing, first_only=True)
            else 'VISUAL_DOWNGRADE' if _VIS_DOWN_ANY and _VIS_DOWN_ANY.search(body_txt) and nrx(_VIS_UPGRADE_CTX, nm) and (texture_tier == '4K' or pbr)
            else 'UI_CONFLICT' if mid != 463 and (
                (not (cat.startswith('10 ') or nxcat == 'Audio' or nrx(_UI_CONFLICT_RX, nm) or _NORDIC_UI_RX.search(body_txt)) and _has_nordic_ui(act_t))
                or ((amap(_SKYHUD_PATH_RX.search, file_paths) or _SKYHUD_NM_RX.search(nm)) and nrx(_NORDIC_UI_RX, body_txt)
                    and amap(_NORDIC_TRUEHUD_RX.search, act_t)))
            else 'STANDALONE_FACEGEOM' if file_paths and amap(_VANILLA_FACEGEOM_RX.search, file_paths) and nrx(_CURATED_NPC_OVH,
                    nm) and amap(_EASYNPC_RX.search, act_t)
            else None)):
        return mid_rej
    if _STACK_ANY and _STACK_ANY.search(nm) and nrx(_PATCH_TITLE, nm):
        if (sr := nx((rsn for rsn, crx, arx in _STACK_CONFLICTS if (rsn != 'UI_CONFLICT' or mid != 463) and crx.search(nm) and nrx(arx, nm)
                and amap(arx.search, act_t)))): return sr
    if _MTD_ACT and _MTD_CAND and _MTD_CAND.search(nm) and nrx(_PATCH_TITLE, nm) and amap(_MTD_ACT.search, act_t) and nrx(_MTD_TXT_RX,
            f'{nfs} {j1(file_paths)} '):
        if (cand_plgs := {ncf(Path(str(p))) for p in (*_X82(cand), *file_paths) if cf(p).endswith(_QT20)}) and not cand_plgs <= {cf(p)
                for e in on if _MTD_ACT.search(_rn(e)) for p in (_X317(e) or ga(e, 'plugins') or ())}:
            return 'STACK_CONFLICT'
    is_tex = cat == '3 Textures: landscape, architecture, clutter' or (nxcat in _TEX_NX_CATS and nsw(cat, _QT19))
    if (old_aio := rx_b(_OLD_TEX_AIO, nm)) or is_tex:
        low_hit = is_tex and rx_b(_LOW_RES_TEX_RX, body_txt)
        arch_hit = is_tex and bool(_ARCH_TEX_RX.search(nm) and _TEX_OVERHAUL_RX.search(body_txt) and nrx(_ARCH_PROP_EXCL, nm))
        if (old_aio or low_hit or arch_hit) and nrx(_PBR_RX, f'{body_txt} {nxcat} {summ}') and pbr:
            if old_aio or (arch_hit and has_pbr_stack is True): return 'SHADOWED_BY_PBR'
            ns = size.subject(nm)
            pbr_rows = [e for e in on if _PBR_RX.search(_ef_lbl(e))]
            def hit_p(e): return bool((en := _rn(e)) and (size.same_subject(en, nm, summ) or (ns and ns <= size.subject(en))))
            if low_hit and amap(hit_p, pbr_rows) or (arch_hit and any((_BASE_AIO_RX.search(_rn(e)) or hit_p(e) for e in pbr_rows))):
                return 'SHADOWED_BY_PBR'
    if (texture_tier == '4K' or pbr) and (cat.startswith(('3 ', '4 ', '5 ')) or nxcat in _TEX_NX_CATS) and _LOW_CAT45_RX.search(body_txt):
        if nrx(_PBR_RX, f'{body_txt} {summ}') and nrx(_HI_RES_RX, body_txt) and nrx(_QR111, body_txt) and 'cubemap' not in cf(body_txt):
            return 'VISUAL_DOWNGRADE'
    ex_full = f'{body_txt} {summ}' if summ else body_txt
    return 'OBSOLETE_OR_EXCLUDED' if any((p.search(ex_full if p.pattern.startswith('(?s:^') else body_txt) for p in _BASE_EXCL
        if not (texture_tier == '1K' and not pbr and _VIS_EXCL_HINT.search(p.pattern)) and not (allow_foreign_body and 'BHUNP|UUNP' in p.pattern))) else None

def score_candidate_quality(cand, existing, *, texture_tier=None, balance=None, cfg=None):
    txt = '{} {} {}'.format(text_of((_c0 := cand.get)('name')), text_of(_c0('file_name')), _c0('summary') or _c0('why') or '')
    bal = balance or size.audit_taxonomy_balance(existing, cfg)
    cat, sid = size.classify_subcategory(cand, cfg)
    up_yr = int(u) if (u := gs_o(cand, 'updatedAt')[:4]).isdigit() else 0
    mid = gmid(cand) or 0
    miss = gt(bal, 'missing_subcategories')
    thin = gt(bal, 'thin_subcategories')
    return (15.0 if not (plugs := _X82(cand)) or _is_light(cand) else -25.0 * len(plugs)) + sum(w for c, w in (
        (_PBR_RX.search(txt), 35.0),
        (texture_tier == '4K' and _QR110.search(txt), 20.0),
        (texture_tier == '2K' and _QR111.search(txt), 15.0),
        (_has_ok17_dll(txt), 15.0),
        (_MODERN_TAG_RX.search(txt), 20.0),
        (_FW_SOTA_RX.search(txt), 15.0),
        (up_yr >= 2024 or (not up_yr and mid >= 100000), 25.0),
        (2022 <= up_yr < 2024 or (not up_yr and 60000 <= mid < 100000), 10.0),
        (0 < up_yr <= 2018 and not (_PBR_RX.search(txt) or _MODERN_TAG_RX.search(txt)), -15.0),
        (cat[:2] in ('7 ', '8 ', '9 ') or _GP_RICH_RX.search(txt), 20.0),
        (_SPAM_PEN_RX.search(txt), -50.0),
        (sid.endswith('.other') and bool(miss or thin), -15.0),
        (0 < gi0(cand, 'size_bytes') < 5120 and not plugs and nrx(_MODERN_TAG_RX, txt), -15.0),
        (sid in miss, 40.0),
        (sid not in miss and sid in thin, 25.0),
        (cat in gd(bal, 'underweight_categories'), 15.0),
        (cat in gd(bal, 'overweight_categories'), -40.0),
    ) if c)

def auto_wire_edges(entry, existing, *, paths=None, manifest=None, wire_requires=True):
    nm = _X284(entry)
    etier = gor(entry, 'tier', 1000)
    if not (avail := [e for e in existing if is_dict(e) and _X46(e) and _X789(e) and gnm(e) and cfne(e['name'], cf(nm)) and (gor(e,
            'tier', 1000) <= etier)]):
        return entry

    def add_uniq(dst, vals):
        return dst.extend((v for v in vals if v and cfnin(v, cfs(dst))))
    req = list(_X370(entry))
    pfor = list(_X371(entry))
    after = list(gseq(entry, 'after'))
    over = list(gseq(entry, 'overwrites'))
    both = f"{(txt := '{} {} {}'.format(nm, gstr(entry, 'file_name'), gstr(entry, 'why')))} {j1((sl(str(og(p, 'filePath', p))) for p in paths or ()))}"

    def _is_sub(n):
        return bool(_PATCH_TITLE.search(n) or _add_ADDON.search(n) or _QR112.search(n))

    def anchor(rx):
        return min([e['name'] for e in avail if _rs(rx, e['name'], _RI)], key=lambda n: (_is_sub(n), len(n), cf(n)), default=None)
    if _PATCH_TITLE.search(nm) or _add_ADDON.search(nm):
        if (bases := _match_patch_bases(nm, avail)):
            add_uniq(pfor, bases)
            add_uniq(after, bases)
            if wire_requires:
                add_uniq(req, bases)
    for trig_rx, anc_rx in _FW_RULES:
        if _rs(trig_rx, both) and (a := anchor(anc_rx)) and cfne(a, cf(nm)):
            add_uniq(after, [a])
            if wire_requires:
                add_uniq(req, [a])
    if manifest and any((_SKSE_DLL.search(str(d)) for d in gseq(manifest, 'dlls'))):
        if (a := anchor('^address library\\b')):
            add_uniq(after, [a])
            if wire_requires:
                add_uniq(req, [a])
    if nrx(_BASE_AIO_RX, nm) and (geq(entry, 'category', '3 Textures: landscape, architecture, clutter') or _PBR_RX.search(txt)):
        add_uniq(after, (aios := [e['name'] for e in avail if _BASE_AIO_RX.search(e['name']) and (not _is_sub(e['name']))]))
        add_uniq(over, aios)
    if not (req or pfor or after or over):
        for anc_rx in (*gt(_CAT_ANCHORS, _X280(entry)), '^unofficial skyrim special edition patch\\b'):
            if (a := anchor(anc_rx)):
                add_uniq(after, [a])
                break
    entry['requires'] = req
    if pfor:
        entry['patch_for'] = pfor
    if after:
        entry['after'] = after
    if over:
        entry['overwrites'] = over
    return entry

def _hw_recs(ctx):
    try:
        rec = read_json(pf(ctx, 'modops-hardware-report.json')).get('recommendations')
    except _E_OVTA:
        return {}
    return as_dict(rec)

def _resolve_texture_tier(ctx, override=None):
    return (override if override in TEX_TIERS else None) if override is not None else t if (t := _hw_recs(ctx).get('texture_tier')) in TEX_TIERS else None

def _c1_fps(ctx):
    try:
        if not (w := g2((c := read_json(_X451(ctx))), 'winner', 'name')):
            return
        f = [m for p in _X454(c) if _X128(p, w) and geq(p, 'status', 'PASS') for v in gt(p, 'vistas') if (m := g2(v, 'frame_time',
            'median_fps')) is not None]
    except _E_OVKTA:
        return
    return min(f) if f and all((is_num(x) and nis(x, bool) for x in f)) else None

def _qf_bump(txt, pol, fps=None, tex=None):
    if ng(pol, 'quality_first'):
        return 0

    def hit(rx):
        return _rs(f'(?i)(?<![a-z0-9])(?:{rx})(?![a-z0-9])', txt)
    return -1 if (hi := QF_RX.search(txt)) and fps is not None and (fps < float(pol.get('min_fps_floor', 30))) else -bool(hit('4k|8k')
        and (not hit('1k'))) if tex == '1K' else int(bool(hit('2k') if tex == '2K' else hi))

def _peer_tier(endorsements, txt, pol, fps=None, tex=None, nd={}):
    e = max(int(endorsements or 0), gi0(nd, 'downloads') // 200)
    age = time.gmtime().tm_year - int(up) if (up := gs_o(nd, 'updatedAt')[:4]).isdigit() else 3
    mod_fw = bool(_MODERN_TAG_RX.search(txt) or _FW_SOTA_RX.search(txt))
    return max(1, 1 + (e >= 2000) + (e >= 10000) + _qf_bump(txt, pol, fps, tex) + mod_fw + (e >= 300 and age <= 2) - (age > 5))

def is_stale_mod(entry, now=None, months=18, mo2=None, undated=0):
    ts = int((_c0 := entry.get)('file_date_epoch') or undated)
    core = _c0('dlls') or _c0('dll') or _c0('core') or (mo2 and any(_X6(mo2, entry['folder'], 'SKSE/Plugins').glob('*.dll')))
    return ts > 0 and (not core) and ((time.time() if now is None else now) - ts > months * 30.44 * 86400)

def _excl(cfg, existing):
    from modops_sort import _ADDON, _UI_CHT
    names = jn((n for e in existing if _X46(e) and (not (_ADDON.search((n := _X284(e))) or _UI_CHT.search(n)))))
    chains = [c for c in gt(cfg, 'upgrade_chains') if og(c, 'legacy') and c.get('successor')]
    active = {i for i, c in enumerate(chains) if _rs(c['successor'], names, _RI | _RM)}
    changed = True
    while changed:
        changed = False
        act_samples = jn([j1(_QR9039.sub(' ', _rsub('^\\^|\\$$|\\\\b|\\(\\?:|\\(\\?![^)]*\\)', '', str(sub2(chains, i, 'legacy')))).split('|', 1)[0].split()) for i in active])
        for i, c in enumerate(chains):
            if i not in active and act_samples and _rs(c['successor'], act_samples, _RI | _RM):
                active.add(i)
                changed = True
    return [_rcomp(p, _RI) for p in gt(cfg, 'exclude_patterns')] + [_rcomp(sub2(chains, i, 'legacy'), _RI) for i in sorted(active)]

def _src(p, *more):
    return {k: p[k] for k in ('repo', 'tag', 'archive', 'url', 'sha256', *more) if gok(p, k)}

def _pin_ok(p):
    if not (is_dict(p) and all((gt_s(p, k) and p[k] for k in _QT17)) and _SHA.fullmatch(p['sha256']) and _auto((u := p['url'])) and _safe_arc(p['archive'])):
        return False
    k = p.get('kind', 'github')
    r = _X176(p)
    return _valid_gh_repo(r) and _tag_scoped_url('github', r, u) if k == 'github' else _forge_ok(k, u) and (True if r is None
            else (_valid_cb_repo(r) if k == 'codeberg' else _valid_forge_repo(r)) and _tag_scoped_url(k, r,
            u)) if k in _FORGES else not r and (urlsplit(u).hostname or '') not in _GH_HOSTS
GLOBAL_SOURCES = COMMUNITY_SOURCES.with_name('global-sources.json')

def load_global_sources(path=None):
    return _typed(path or GLOBAL_SOURCES, 'global-sources')

def _gh_author_repos(author):
    import modops
    since = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 185 * 86400))
    try:
        return (r := modops.request_json('{}/{}per_page=50'.format(modops.GITHUB_API,
                'search/repositories?q=topic:{}+stars:>=25+pushed:>{}&sort=updated&'.format(author[6:], since) if author.startswith('topic:')
                else f'users/{author}/repos?sort=updated&'))) and og(r, 'items', r)
    except modops.ModopsError:
        return

def _author_rows(gcfg, gm, g_excl, calls, cap, author_repos_fn):
    for author in (*gt(gcfg, 'trusted_github_authors'), *('topic:' + t for t in gd(gcfg, 'github_topics'))):
        if nfm(_QR113, str(author)):
            continue
        if nlist((names := gm.get((key := 'author:{}:{}'.format(cf(author), time.strftime('%G-%V')))))):
            if vge(calls, 0, cap):
                return
            calls[0] += 1
            if nlist((raw := (author_repos_fn or _gh_author_repos)(author))):
                continue
            names = gm[key] = [fn for r in raw if is_dict(r) and ng(r, 'fork') and ng(r, 'archived') and gnin(r, 'language', _TOOL_LANGS)
                and _valid_gh_repo((fn := gs_o(r, 'full_name'))) and (author.startswith('topic:') or cfeq(sp_s(fn)[0],
                cf(author))) and (not _bad_rt((t := f"{fn} {_X768(r)}"))) and nany((p.search(t) for p in g_excl))]
        for fn in names:
            if author.startswith('topic:') and ng(gcfg, 'github_topics_auto_adopt'):
                pfm('[pulse] advisory {} (topic {}): not auto-adopted', fn, author[6:])
            else:
                yield mkd('name kind platform repo category plugins discovered', sp_s(fn)[1], 'github', 'github', fn, author.startswith('topic:')
                    and g2(gcfg, 'github_topics', author[6:]) or '1 Fixes, engine and SKSE frameworks', [], author)

def _ef_lbl(e):
    return e if is_text(e) else f"{_rn(e)} {text_of(og(e, 'file_name') or ga(e, 'file_name'))}"

def _curate_global_first(ctx, catalogue, rules, existing, target_tier, target_count, *, global_sources_path, excl_pats, used_ids, used_names, used_plugs,
        calls, cap, github_fn=None, cache=None, author_repos_fn=None, max_non_esl=None, light_left=None, slots_used=None, inspect_plugins_fn=None, cfg=None):
    used = nn(slots_used, [0, 0])
    if not global_sources_path or nisf(global_sources_path):
        return ([], {})
    gcfg = load_global_sources(global_sources_path)
    gm = sdd(cache, 'global_mods') if cache is not None else {}
    g_excl = excl_pats + [_rcomp(p, _RI) for p in gt(gcfg, 'non_mod_exclude_patterns')] + [_STALE, _NON_MOD]
    blocked = blocked_fn(cfg)
    mirrors = load_direct_mirrors()
    seen = {_X718(e) for e in (*existing, *mirrors) if _X176(e)}
    norms = set().union(*map(_idents, (*existing, *mirrors)))
    out = []
    by_cat = {}
    have = Counter((_X280(e) for e in existing if _X46(e)))
    down = set()

    def gh(repo):
        if not (got := (github_fn or _gh_latest)(repo)) and github_fn is None:
            down.add(cf(repo))
        return got
    for row in chain(sk(filter(is_dict, gt(gcfg, 'curated_entries')), lambda r: have[_X280(r)]), _author_rows(gcfg, gm, g_excl, calls, cap,
            author_repos_fn)):
        if lge(out, target_count):
            break
        repo = text_of((_c0 := row.get)('repo'))
        if not (raw_nm := text_of(_c0('name'))) or (repo and cfin(repo, seen)) or cfin(raw_nm, used_names):
            continue
        if repo:
            seen.add(cf(repo))
        if not norms.isdisjoint(_idents(row)) or _NON_MOD.search(repo) or _bad_rt(raw_nm) or blocked(row) or any((p.search(t) for p in g_excl
                for t in {raw_nm, _spaced(raw_nm)})) or _X192(row, used_ids) or add._exclusive(catalogue, rules, _c0('modid'), name=raw_nm,
                category=_c0('category'))[1]:
            continue
        needs_api = not (_c0('url') and _SHA.fullmatch(text_of(_c0('sha256')).lower()))
        key = f'repo:{cf(repo)}'
        if (pref := (gm.get(key) if needs_api and repo else None)) is False:
            continue
        if not (_pin_ok(pref) and _X719(pref) == cf(repo)):
            if needs_api:
                if _X527(down):
                    continue
                if vge(calls, 0, cap):
                    break
                calls[0] += 1
            pref = resolve_preferred_source(row, mirrors=[], github_fn=gh)
            if needs_api and repo and cfnin(repo, down):
                gm[key] = pref if _pin_ok(pref) else False
        if not _pin_ok(pref) or _bad_rt('{} {}'.format(pref['tag'], pref['archive'])):
            continue
        if screen_candidate_quality(mku(row, 'name file_name file_version plugins', raw_nm, pref['archive'], pref['tag'], (plugs := lflt(is_text,
                got if is_list((got := (inspect_plugins_fn(row, pref) if inspect_plugins_fn else None))) else _X82(row)))), existing) is not None:
            continue
        esl = _all_esl(plugs) or (True in (_c0('esl'), _c0('light')) and gis(row, 'plugins_verified') and bool(plugs)
                and (cfs(plugs) <= {cf(p) for p in _X82(row) if is_text(p)}))
        if any((cfin(p, used_plugs) for p in plugs)) or (not esl and max_non_esl is not None and (used[0] + len(plugs) > max_non_esl)) or (esl and plugs
                and (light_left is not None) and (used[1] + len(plugs) > light_left)):
            continue
        used[0 if not esl else 1] += len(plugs)
        name = _safe_name(raw_nm, _c0('modid') or (repo or raw_nm), used_names)
        if is_int(_c0('modid')) and _X717(row):
            used_ids.add(row['modid'])
        norms |= _idents({'name': name})
        used_plugs.update(map(cf, plugs))
        out.append({**mkd('name kind preferred_source auto_download platform version file_name file_version plugins light category tier requires cht runtime_evidence why sources',
                name, pref['kind'], PREFERRED, True, (plat := (pref.get('platform') or _c0('platform') or pref['kind'])), pref['tag'], pref['archive'],
                pref['tag'], plugs, esl if plugs else None, _c0('category') or '1 Fixes, engine and SKSE frameworks', target_tier, [], None,
                f'Global auto-direct community ({plat}, SHA-256)', 'tier-{} global-first ({})'.format(target_tier, plat), [pref['url']]),
                **({} if is_list(got) or gis(row, 'plugins_verified') else {'plugins_unscanned': True}), **_src(pref)})
        inc(by_cat, f'global:{plat}')
        if lge(out, target_count):
            break
    return (out, by_cat)

def _rate_limited(exc):
    if 'rate limited' not in cf(exc):
        raise exc
    return str(exc)

def _tier_policy(catalogue, target_tier):
    lo = size.VERIFIED_MAX + (pol := size.size_policy(catalogue))['size_unit']
    unit, top = gv(pol, 'size_unit size_max')
    ban(nint(target_tier) or not lo <= target_tier <= top or (target_tier - pol['size_base']) % unit,
            'target_tier must be a multiple of {} from {} to {}'.format(unit, lo, top))
    return pol

def curate_tier_batch(ctx, target_tier=2000, *, target_count=500, discover=True, max_calls=50,
                      output_path=None, click_output=None, apply=False, query_fn=None,
                      files_fn=None, contents_fn=None, slots_path=None, github_fn=None,
                      cache_path=None, global_first=True, global_sources_path=None,
                      author_repos_fn=None, inspect_plugins_fn=None, texture_tier=None, zero_full_slots=False):
    import modops
    cat_path = Path(ctx.catalogue)
    catalogue = _jl(dec_s(cat_path.read_bytes()))
    _tier_policy(catalogue, target_tier)
    zero_full_slots = bool(zero_full_slots or target_tier >= 5500)
    ban(texture_tier not in (None, *TEX_TIERS), f"texture_tier must be one of {TEX_TIERS}")
    texture_tier = _resolve_texture_tier(ctx, texture_tier)
    if gis(community_policy(), "allow_nsfw"): raise SourceRefused("NSFW_POLICY_NOT_ALLOWED")
    cfg = _slots_cfg(slots_path)
    rules = _X748(ctx) or {}
    existing = lflt(is_dict, _X420(catalogue))
    used_ids = {e["modid"] for e in existing if _X709(e)}
    used_names = {_X45(e) for e in existing}
    used_plugs = {cf(p) for e in existing for p in _X687(e) if is_text(p)}
    qfn = query_fn or modops.nexus_query
    calls = [0]
    mirrors = all_direct_mirrors()
    mir_ids = smap(gmid, mirrors)  # mirrors rank before click cards
    chk(1 <= (cap := int(max_calls)) <= CURATE_CALL_MAX, f"max_calls must be 1..{CURATE_CALL_MAX}")
    excl_pats = _excl(cfg, existing)
    blocked = blocked_fn(cfg)
    taken = set().union(*map(_idents, existing))
    used_ids |= {m["modid"] for m in mirrors if gmid(m) and not taken.isdisjoint(_idents(m))}
    base_bud = modops.plugin_budget([e for e in existing if _X46(e) and e.get("tier", 1000) <= target_tier], ctx)
    max_non_esl = 0 if zero_full_slots else min(max(0, (204 if target_tier >= 2500 else 244) - base_bud["full"]), target_count // 10)
    light_left = max(0, 3800 - base_bud["light"])
    mo2 = _X134(ctx)
    out_file = Path(output_path) if output_path else (Path(mo2, "modops", f"tier-{target_tier}-batch.json") if mo2 and apply else None)
    cache_file = Path(cache_path) if cache_path else out_file and out_file.with_name(out_file.stem + ".cache.json")
    old = read_json_or(cache_file) if cache_file else None
    if not (is_dict(old) and _X21(old, CURATE_CACHE)
            and gt_d(old, "mods") and gt_d(old, "offsets")):
        old = {}
    cache = mkd('schema texture_tier mods offsets exhausted global_mods',
        CURATE_CACHE, old.get("texture_tier"),
        {k: r for k, r in gmit(old, "mods")
                      if _QR114.fullmatch(k) and is_dict(r) and is_num(r.get('rank')) and nis(r.get('rank'), bool)
                      and all((gt_s(r, f) for f in _QT18)) and (gno(r, 'fileid') or (is_int(r['fileid']) and vgt(r, 'fileid', 0) and gt_s(r, 'file_name')))
                      and (ng(r, 'has_contents') or (_X115(r) and allm(is_text, r['plugins'])))},
        {k: v for k, v in gmit(old, "offsets") if is_int(v) and v >= 0},
        lflt(is_text, old["exhausted"])
             if gt_l(old, "exhausted") else [],
        {k: v for k, v in gmo.items() if is_text(k) and (is_list(v) and allm(_valid_gh_repo, v) if k.startswith('author:') else v is False or _pin_ok(v))}
             if is_dict(gmo := old.get("global_mods")) else {},
    )
    pool = cache["mods"]
    now_ts = int(time.time())
    tier_chg = gne(cache, "texture_tier", texture_tier)
    for r in pool.values():
        _m0 = r.get
        if _m0("rejected_reason") == "CONTENTS_UNAVAILABLE" and (_m0("contents_unavailable_fid") != _m0("fileid")
                or now_ts - int(_m0("contents_unavailable_at") or 0) > 7 * 86400):
            for k in _QT16: r.pop(k, None)
        if tier_chg:
            for k in _QT15: r.pop(k, None)
    if tier_chg: cache["texture_tier"] = texture_tier
    bal = size.audit_taxonomy_balance(existing, cfg)
    has_pbr = any(_PBR_RX.search(_ef_lbl(e)) for e in existing if _X46(e))
    gplugs = modops.implicit_game_plugins(ctx) if _X48(ctx) and isf(gm(ctx, "Skyrim.ccc")) else None
    cat3 = "3 Textures: landscape, architecture, clutter"
    cat3_cap = float(g2(gmap(cfg, "category_quotas"), cat3, "max_share", 0.22))
    def eligible(mid, r):
        name = r["name"]
        txt = f"{name} {r['summary']}"
        spaced = f"{_spaced(name)} {r['summary']}"
        if mid in used_ids or r.get("rejected_reason") or blocked({"modid": mid, "name": name}) or _bad_rt(txt): return False
        if _STALE.search(name) or _NON_MOD.search(name) or not taken.isdisjoint(_idents({"name": name})): return False
        if screen_candidate_quality({**r, "modid": mid}, existing, texture_tier=texture_tier, has_pbr_stack=has_pbr, game_data_plugins=gplugs): return False
        return False if any(p.search(t) for p in excl_pats for t in {txt, spaced}) else not add._exclusive(catalogue, rules, mid, name=name,
            category=r["nexus_category"])[1]
    dl_idx = _dl_index(ctx, want=m_tup(int, pool), online=False)  # on-disk archives need no click
    def qscore(r): return score_candidate_quality(r, existing, texture_tier=texture_tier, balance=bal, cfg=cfg) / 40.0
    ranked = lambda: sorted((m for k, r in pool.items() if eligible(m := int(k), r)), key=lambda m: (m not in mir_ids and m not in dl_idx["by_mod"],
            pool[str(m)]["rank"], m))
    def _ready_count():
        ok = ne = 0
        for m in ranked():
            if not (gfid(r := pool[str(m)]) and r.get("has_contents")): continue
            if _is_light(r): ok += 1
            elif ne + (n := _X739(r)) <= max_non_esl:
                ok += 1
                ne += n
        return ok
    g_path = global_sources_path if global_sources_path is not None else GLOBAL_SOURCES if global_first and slots_path is None and query_fn is None else None
    g_entries, by_cat = _curate_global_first(ctx, catalogue, rules, existing, target_tier, target_count, global_sources_path=g_path if global_first else None,
        excl_pats=excl_pats, used_ids=used_ids, used_names=used_names, used_plugs=used_plugs, calls=calls, cap=cap, github_fn=github_fn,
        cache=cache, author_repos_fn=author_repos_fn, max_non_esl=max_non_esl, light_left=light_left, slots_used=(g_used := [0,
                0]), inspect_plugins_fn=inspect_plugins_fn, cfg=cfg)
    taken.update(*map(_idents, g_entries))
    nx_target = max(0, target_count - len(g_entries))
    rate_limited = None
    reserve = 0 if nx_target == 0 else (-(-(nx_target + 120) // 35) - (-(nx_target + 40) // 35))
    def key_of(r): return _X791(r) or f"term:{r.get('term')}"
    def _pkd(o): return [m for m in o if vget(pool, str(m), "fileid")] if nx_target > 0 else []
    try:
        if discover and nx_target > 0 and _ready_count() < nx_target:
            def quota_of(r): return max(1, int(r.get("quota", 1)))
            cats = [r for r in gt(cfg, "tier_expansion_categories") if key_of(r) not in cache["exhausted"]]
            have = Counter(_X280(e) for e in existing if _X46(e))
            cats.sort(key=lambda r: (have[_X280(r)] / quota_of(r), g0(cache["offsets"], key_of(r)) / quota_of(r)))
            qsum = sum_m(quota_of, cats) or 1
            explore = cap - reserve if cap > reserve else max(1, cap // 2)  # a short budget splits
            for row in cats:
                if vge(calls, 0, explore) or sum(eligible(int(k), r) and "has_contents" not in r for k, r in pool.items()) >= nx_target * 2: break
                key = key_of(row)
                quota = quota_of(row)
                made = calls[0]
                n = max(1, min(50, round(2 * nx_target * quota / qsum)))
                off = g0(cache["offsets"], key)
                _m1 = row.get
                raw = _gql_category_mods(qfn, _m1("nexus_category"), term=_m1("term"), count=n,
                                         calls=calls, cap=cap, offset=off, raw=True)
                if vgt(calls, 0, made) and not raw: vapp(cache, "exhausted", key)
                elif vgt(calls, 0, made): cache["offsets"][key] = off + n  # the next run pages on
                for i, nd in enumerate(_published(raw)):
                    if g2(nd, "modCategory", "name") == "Modders Resources": continue
                    _m2 = nd.get
                    if is_int(mid := _m2("modId")) and mid > 0 and str(mid) not in pool:
                        pool[str(mid)] = mkd('name summary version updatedAt category nexus_category rank',
                            text_of(_m2("name")), text_of(_m2("summary")), _m2("version"), _m2("updatedAt"), row["category"],
                            _m1("nexus_category") or _m1("term"), (off + i + 0.5) / quota,
                        )
        order = ranked() if nx_target > 0 else []
        if (rem := nx_target - _ready_count()) > 0:
            f_need = [m for m in order if "fileid" not in pool[str(m)]][:max(rem * 2, rem + 120)]
            c_res = max(1, -(-min(rem + 40, len(order)) // 35))
            _k0 = calls[0]
            f_cap = max(_k0, cap - c_res) if cap - _k0 > c_res else _k0 + max(1, (cap - _k0) // 2)
            fm = {}
            try: _batch_mod_files(f_need, query_fn=qfn, files_fn=files_fn, calls=calls, cap=f_cap, sink=fm)
            except modops.ModopsError as exc: rate_limited = _rate_limited(exc)
            for m in (m for m in f_need if m in fm):
                _k1 = str(m)
                cn = _X284((ch := _pick_main(fm[m], texture_tier, sub2(pool, _k1, 'name')) or {}))
                if not ch or _NON_MOD.search(cn) or texture_tier == "4K" and _LOW_4K.search(f"{sub2(pool, _k1, 'name')} {cn}") and nrx(_QR115, cn):
                    pool[_k1].update(fileid=None, rejected_reason="NON_MOD" if ch and _NON_MOD.search(cn) else ("LOW_RES_FOR_4K" if ch else "NO_MAIN_FILE"))
                else:
                    upd_k(pool[_k1], 'fileid file_name file_version size_bytes file_description', ch["fileId"], cn, _X146(ch),
                            _X285(ch), _X790(ch)[:500])
        picked = _pkd(order)
        if not rate_limited:
            need = [] if (rem2 := nx_target - _ready_count()) <= 0 else [(m, sub2(pool, str(m),
                    "fileid")) for m in picked if "has_contents" not in pool[str(m)]][:max(rem2 * 2, rem2 + 40)]
            cm = {}
            try: _batch_mod_contents(need, query_fn=qfn, contents_fn=contents_fn, calls=calls, cap=cap, sink=cm, sample=40)
            except modops.ModopsError as exc: rate_limited = _rate_limited(exc)
            useful = __import__("modops_compat_patches").adds_files(ctx, cm)
            for m, fid in (p for p in need if _X620(p, cm)):
                r = pool[str(m)]
                if (paths := cm[fid]) is None:
                    upd_k(r, 'rejected_reason contents_unavailable_fid contents_unavailable_at', "CONTENTS_UNAVAILABLE", fid, int(time.time()))
                    continue
                man = add.manifest_paths(paths) if paths else {"plugins": [], "dlls": []}
                upd_k(r, 'has_contents plugins dlls', True, man["plugins"], bool(lflt(_SKSE_DLL.search, man["dlls"])))
                qcand = mku(r, 'modid dll_paths file_paths file_paths_truncated', m, man["dlls"], paths, lge(paths, 60))
                if (qbad := screen_candidate_quality(qcand, existing, texture_tier=texture_tier, has_pbr_stack=has_pbr, game_data_plugins=gplugs)):
                    r["rejected_reason"] = qbad
                elif not (man["plugins"] or r["dlls"] or fid in useful):
                    r["rejected_reason"] = "ADDS_NOTHING"
    except modops.ModopsError as exc:
        rate_limited = _rate_limited(exc)
        order = ranked() if nx_target > 0 else []
        picked = _pkd(order)
    finally:
        if cache_file: write_json(cache_file, cache)
    if picked: dl_idx = _dl_index(ctx, want=tuple(picked), online=(discover and query_fn is None))
    batch_entries = [auto_wire_edges(e, existing) for e in g_entries]
    click_rows = []
    mir_auto = 0
    non_esl_used, light_used = g_used  # global-first plugins already spent part of both budgets
    cat3_on = g0(bal["categories"], cat3) + sum(1 for e in batch_entries if geq(e, "category", cat3))
    tot_on = bal["total"] + len(batch_entries)
    has_other_cats = any(vne(r, "category", cat3) and not r.get("rejected_reason") and r.get("has_contents") for r in (pool[str(m)] for m in picked))
    picked.sort(key=lambda m: (m not in mir_ids and m not in dl_idx["by_mod"], math.log1p(max(0.0, (r := pool[str(m)])["rank"])) - qscore(r), m))
    for mid in picked:
        if lge(batch_entries, target_count): break
        if (r := pool[str(mid)]).get("rejected_reason") or ng(r, "has_contents"): continue
        if veq(r, "category", cat3) and has_other_cats and tot_on >= 20 and (cat3_on + 1) / (tot_on + 1) > cat3_cap: continue
        fid = r["fileid"]
        if lne((plugs := cf_excl(r["plugins"], used_plugs)), _X739(r)): continue
        if add.exclusive_conflicts(_X748(ctx), [*existing, *batch_entries, {"name": r["name"], "modid": mid}]):
            r["rejected_reason"] = "EXCLUSIVE_CONFLICT"
            continue
        new = {"new": f"{r['name']}: {r['summary']}"[:400]}
        near = [e["name"] for e in existing if _X46(e) and geq(e, "category", r["category"]) and size.same_subject(e["name"], r["name"],
                r["summary"])]
        if r["summary"] and _says("fits_list", new) == "no" or any(_says("same_function", {**new, "installed": n}) == "yes" for n in near[:3]):
            r["rejected_reason"] = "SYSTEM_ONE_DOUBT"
            continue
        is_esl = _is_light(r)
        if (not is_esl and non_esl_used + len(plugs) > max_non_esl) or (is_esl and plugs and light_used + len(plugs) > light_left): continue
        used_plugs.update(map(cf, plugs))
        if not is_esl: non_esl_used += len(plugs)
        elif plugs: light_used += len(plugs)
        name = _safe_name(r["name"], mid, used_names)
        ver = str(r.get("file_version") or _X146(r) or "1.0")
        cached = vget(dl_idx, "by_id", (mid, fid)) if isinstance(fid, int) and fid > 0 else vget(dl_idx, "by_mod", mid)
        url = _nx_files(mid, fid)
        entry = mkd('name kind modid fileid version file_name file_version plugins light category tier requires cht archive runtime_evidence why sources',
            name, "nexus", mid, fid, ver, r["file_name"], ver, plugs, True if (plugs and is_esl) else (False if plugs else None), r["category"],
            target_tier, [], None, cached.name if cached else "", "Tier-1 GraphQL v2 metadata curated",
            r["summary"][:300] or 'tier-{} curation ({})'.format(target_tier, r['nexus_category']), [url],
        )
        auto_wire_edges(entry, existing + batch_entries)
        if not _pin_ok(pref := r.get("preferred_source")):  # only verified pins are cached
            r.pop("preferred_source", None)
            if _pin_ok(pref := resolve_preferred_source(entry, mirrors=mirrors, github_fn=github_fn)): r["preferred_source"] = pref
        if _pin_ok(pref) and not modops.version_newer(ver, pref["tag"]):
            mir_auto += 1
            entry.update(kind=pref["kind"], preferred_source=PREFERRED, auto_download=True, version=pref["tag"],
                         **_src(pref, "platform"))
        batch_entries.append(entry)
        tot_on += 1
        if veq(r, "category", cat3): cat3_on += 1
        by_cat[r["nexus_category"]] = g0(by_cat, r["nexus_category"]) + 1
        if not cached and _X359(entry):
            click_rows.append(mkd('modid fileid name category size_bytes url reason',
                mid, fid, name, r["nexus_category"], _X185(r), url, "CLICK_REQUIRED",
            ))
    grown = None
    grow_ok = False
    grow_err = None
    if batch_entries:
        try: grown, grow_ok = modops.grow_plan(catalogue, {"entries": batch_entries}, ctx=ctx)[0], True
        except modops.ModopsError as exc: grow_err = str(exc)
    te = size.tier_expansion_readiness(grown or {**catalogue, "entries": list(existing) + batch_entries}, target_tier, ctx=ctx)
    final_bal = size.audit_taxonomy_balance(_X651(grown) or (list(existing) + batch_entries), cfg)
    batch_doc = mkd(
        'schema target_tier count api_calls effective_max_calls call_budget esl_bias_pct auto_direct source_breakdown by_category grow_ok grow_error rate_limited more_categories taxonomy_balance readiness entries',
        "modops.tier-batch.v1", target_tier, len(batch_entries), calls[0], cap,
        "OK" if nx_target == 0 or cap > reserve or not discover else "INSUFFICIENT_CALL_BUDGET",
        te.get("esl_bias_pct"), len(g_entries) + mir_auto,
        mkd('global_auto_direct nexus_mirror_auto_direct nexus_fallback_click', len(g_entries), mir_auto, len(click_rows)),
        by_cat, grow_ok, grow_err, rate_limited,
        bool(discover and any(key_of(r) not in cache["exhausted"] for r in gt(cfg, "tier_expansion_categories"))),
        final_bal, te, batch_entries,
    )
    if out_file: arb_p(out_file, (jdump(batch_doc, indent=2) + "\n").encode())
    if cache_file: write_json(cache_file, cache)
    if (applied := bool(apply and grow_ok and batch_entries)): modops._backup_write_catalogue(cat_path, grown)
    click_written = None if click_output is False else _oc().publish_optional(ctx, "expansions", click_rows, click_output, applied)
    return mku(batch_doc, 'applied batch_file cache_file cached_mods click_page click_count click_rows',
        applied, str(out_file) if out_file else None, str(cache_file) if cache_file else None, len(pool), click_written, len(click_rows), click_rows,
    )

def curate_to_tier(ctx, target_tier=4000, *, step_budget=None, max_calls_per_wave=120, discover=True, click_output=None, apply=False,
        include_4k_upgrades=False, cache_dir=None, include_tier_upgrades=False, texture_tier=None, zero_full_slots=False, **batch_kw):
    import modops
    unit = _tier_policy(_jl(dec_s(rbytes((cat_path := Path(ctx.catalogue))))), target_tier)['size_unit']
    ban(texture_tier not in (None, *TEX_TIERS), f'texture_tier must be one of {TEX_TIERS}')
    eff_tier = '4K' if include_4k_upgrades and texture_tier is None else _resolve_texture_tier(ctx, texture_tier)
    advisory = 'tier {} exceeds the hardware recommended max tier {}'.format(target_tier,
            rec_max) if is_int((rec_max := _hw_recs(ctx).get('recommended_max_tier'))) and target_tier > rec_max else None
    mo2 = _X134(ctx)
    waves = []
    clicks = []
    keys = set()
    staged = []
    rate_limited = None
    shared_cache = Path(cache_dir, f"curate-{eff_tier or 'auto'}-shared.cache.json") if cache_dir else None

    def add_click(r):
        if (k := ((_c0('modid'), _c0('fileid')) if (_c0 := r.get)('modid') else _c0('url'))) not in keys:
            keys.add(k)
            clicks.append(r)
    with tempfile.TemporaryDirectory(prefix='modops-waves-') as tmp:
        scratch = Path(tmp, cat_path.name)
        wctx = copy.copy(ctx)
        shutil.copyfile(cat_path, scratch)
        wctx.catalogue = scratch

        def load():
            return _jl(dec_s(rbytes(scratch)))

        def cnt(t):
            return sum((n for k, n in size.counts(load()).items() if int(k) <= t))
        for t in range(size.VERIFIED_MAX + unit, target_tier + 1, unit):
            if (have := cnt(t)) >= t:
                ap_d(waves, 'tier skipped have', t, 'ALREADY_FILLED', have)
                continue
            for w in range(max(6, -(-(t - have) // unit) + 1)):
                out = Path(tmp, 'tier-{}{}.json'.format(t, (sfx := (f'-w{w + 1}' if w else ''))))
                ok = (rep := curate_tier_batch(wctx, t, target_count=min(step_budget or unit, t - have), discover=discover, max_calls=max_calls_per_wave,
                        output_path=out, click_output=False, apply=True, cache_path=shared_cache or Path(tmp, f'tier-{t}.cache.json'), texture_tier=eff_tier,
                        zero_full_slots=zero_full_slots, **batch_kw))['grow_ok'] or (not (rep['count'] or rep['grow_error']) and gb(rep, 'more_categories'))
                waves.append({'tier': t, 'global_auto_direct': sub2(rep, 'source_breakdown', 'global_auto_direct'), **pick_g(rep, _QT14), 'grow_ok': ok})
                if rep['grow_ok']:
                    for r in rep['click_rows']:
                        add_click(r)
                    ap(staged, f'{t}{sfx}', out)
                if rep.get('rate_limited'):
                    rate_limited = rep['rate_limited']
                    break
                old = have
                have = cnt(t)
                if not ok or step_budget or have >= t or (rep['grow_ok'] and have <= old):
                    break
            if rate_limited or not ok:
                break
        if include_4k_upgrades or include_tier_upgrades:
            up = eff_tier or '2K'
            got = _dl_index(ctx, want=tuple(_X712((rows := {e['name']: e for e in load()['entries'] if is_dict(e) and _X46(e) and (e.get('tier',
                    1000) <= target_tier) and e.get('variants') and _X709(e)}).values())), online=discover and gno(batch_kw,
                    'query_fn'))['by_id']
            for ch in modops.texture_variants(lvals(rows), up)[0]:
                if ((mid := sub2(rows, (_c0 := ch['name']), 'modid')), (fid := ch['planned_fileid'])) not in got:
                    add_click(mkd('modid fileid name url category reason', mid, fid, _c0, _nx_files(mid, fid), text_of(vget(rows, _c0, 'category')),
                        f'{up}_TEXTURE_UPGRADE'))
        ran = [w for w in waves if 'skipped' not in w]
        grown = [w for w in ran if w['grow_ok'] and w['count']]
        if (applied := bool(apply and grown)):
            modops._backup_write_catalogue(cat_path, load())
            if mo2:
                for t, out in staged:
                    arb_p(Path(mo2, 'modops', f'tier-{t}-batch.json'), rbytes(out))
    all_ok = all(plki(ran, 'grow_ok')) and bool(grown or not ran) and (not rate_limited)
    page = _oc().publish_optional(ctx, 'expansions', clicks, click_output, bool(clicks and apply and (applied or all_ok)))

    def total(k):
        return sum((g0(w, k) for w in grown))
    return mk('schema target_tier waves total_curated total_auto_direct global_auto_direct click_count click_rows click_page applied all_grow_ok rate_limited texture_tier hardware_advisory',
            'modops.multiwave-curation.v1', target_tier, waves, total('count'), total('auto_direct'), total('global_auto_direct'), len(clicks), clicks,
            {'path': page, 'count': len(clicks)}, applied, all_ok, rate_limited, eff_tier, advisory)

def _cand_from_entry(e, cid, quality_tier=1, supersedes=(), save_safe=True, pin_verified=True):
    esl = not (plugs := lflt(is_text, _X687(e))) or _X425(e) or gis(e, 'esl') or _all_esl(plugs)
    dll = bool((_c0 := e.get)('dlls') or _c0('dll'))
    extras = {k: e[k] for k in _QT13 if gok(e, k)}
    if is_text(_c0('md5')) and e['md5']:
        extras['md5'] = e['md5']
    if _c0('folder') and _c0('name') and vne(e, 'folder', e['name']):
        extras['catalogue_name'] = e['name']
    return {**extras, **mkd('id name quality_tier cht_coverage esl supersedes known_defects full_slots plugins dll runtimes save_safe pin_verified', cid,
            _c0('folder') or _c0('name', cid), quality_tier, 1.0 if _c0('cht') else 0.0, esl, list(supersedes), gi0(e, 'known_defects'),
            0 if esl else len(plugs), plugs, dll, list(_c0('supported_runtimes') or _c0('runtimes') or (['1.7.104'] if dll else [])), bool(save_safe),
            pin_verified)}

def _valid_gh_repo(repo):
    return bool(_GH_REPO_RX.fullmatch(str(repo))) and _X172(sp_s(str(repo)), _QT7)

def _gh_latest(repo):
    import modops
    if not _valid_gh_repo(repo):
        return {}
    try:
        return modops.request_json('{}/repos/{}/releases/latest'.format(modops.GITHUB_API, repo))
    except modops.ModopsError as exc:
        return {'message': 'Not Found'} if ga(exc.__cause__, 'code') == 404 else {}

def _valid_forge_repo(repo):
    return bool(_FORGE_REPO_RX.fullmatch(str(repo or '')))

def _valid_cb_repo(r):
    return is_text(r) and r.count('/') == 1 and _valid_forge_repo(r)

def _forge_latest(url, host):
    try:
        return rows[0] if is_list((rows := __import__('modops_net').fetch_json(url, hosts=(host,), redirects=0))) and rows else {}
    except Exception:
        return {}

def score_release_asset(name, tag=''):
    return None if _bad_rt((nc := cf(name))) or _BAD_ASSET_RX.search(nc) or (not cf_end(name, _QT9)) else sc if (sc := (300 if _RT17_RX.search(nc)
            else 200 if _RTNG_RX.search(nc) else 100 if _RT16_RX.search(nc)
            else 0)) else None if _bad_rt((tc := cf(tag))) or _BAD_ASSET_RX.search(tc) else 300 if _RT17_RX.search(tc) else 200 if _RTNG_RX.search(tc) else 100 if _RT16_RX.search(tc) else 50

def _extract_sha256_for(asset_name, body='', sidecar_text='', exact_sidecar=False):
    if exact_sidecar and _SHA.fullmatch((raw := str(sidecar_text or '').strip())):
        return raw.lower()
    pat = _rcomp('(?<![\\w.-])' + _resc(t) + '(?![\\w.-])') if (t := cf(asset_name)) else None
    for src in (sidecar_text, body):
        for ln in str(src or '').splitlines():
            if (True if pat is None else rx_b(pat, cf(ln))) and (m := (_HEX64_RX.search(ln) or _SHA_TAG_RX.search(ln))):
                return _X30(m)
    return ''
DIRECT_MIRRORS = COMMUNITY_SOURCES.with_name('direct-mirrors.json')
PREFERRED = 'non_nexus_preferred'

def _forge_ok(kind, url):
    return True if kind not in _FORGES else _X149((cl := classify_community_url(url)), 'auto_direct') and _X620(cl, _FORGE_HOSTS.get(kind, (_FORGES[kind],)))

def _tag_scoped_url(kind, repo, url):
    if not (is_text(repo) and repo and is_text(url)) or (sp := urlsplit(url)).scheme != 'https':
        return False
    if '\\' in (raw_p := unquote(sp.path or '')) or any_in(sp_s(raw_p), _QT4063):
        return False
    low = cf(url)
    rc = cf(repo)
    return low.startswith('https://github.com/%s/releases/download/' % rc) if kind == 'github' else low.startswith(('https://gitlab.com/%s/-/releases/' % rc,
            'https://gitlab.com/%s/uploads/' % rc, 'https://assets.gitlab-static.net/%s/' % rc)) or (low.startswith('https://gitlab.com/api/v4/projects/')
            and bool(_rm('^/api/v4/projects/%s/packages/' % _resc(cf(quote(rc, safe=''))), cf(sp.path
            or '')))) if kind == 'gitlab' else low.startswith(('https://codeberg.org/%s/releases/download/' % rc,
            'https://cdn.codeberg.org/%s/' % rc)) if kind == 'codeberg' else False

def _safe_arc(a):
    return False if ntext(a) or not a or vin(a, -1, ' .') or (not cf_end(a, _QT9)) or (pn_of(a) != a) or (a in _QT7) else nany((ord(c) < 32
        or c in '\\/:<>|?*"' for c in a)) and cfnin(_X28(a.split('.', 1)[0]), _WIN_DEV)

def _rx(pat):
    try:
        return _rcomp(pat or '.*', _RI)
    except (_rerr, TypeError):
        return

def _mirror_ok(m):
    k, r, u = gg(m, 'kind repo url')
    return (_valid_gh_repo(r) if k == 'github' else _valid_cb_repo(r) if k == 'codeberg' else _valid_forge_repo(r)) and (not u or (_auto(u)
        and _tag_scoped_url(k, r, u))) if k == 'github' or (k in _FORGES and r is not None) else k in ('direct',
        *_FORGES) and r is None and _auto((u := gstr(m, 'url'))) and _forge_ok(k, u) and (k in _FORGES or (urlsplit(u).hostname or '') not in _GH_HOSTS)

def load_direct_mirrors(path=None):
    return [m for m in gt(_typed(path or DIRECT_MIRRORS, 'direct-mirrors'), 'mirrors') if is_dict(m) and _mirror_ok(m)]

def global_direct_mirrors(path=None):
    keep = _QT12
    return [{k: e[k] for k in keep if gok(e, k)} for e in gt(load_global_sources(path), 'curated_entries') if is_dict(e) and _X709(e) and _X717(e) and _mirror_ok(e)]

def all_direct_mirrors(direct_path=None, global_path=None):
    ban(direct_path is None and global_path is None and not lint_mirror_pins()['ok'], 'mirror pin lint failed')
    seen, out = set(), []
    for m in (*load_direct_mirrors(direct_path), *global_direct_mirrors(global_path)):
        if (mid := gmid(m)) is None or ((k := (mid, gfid(m), gstr(m, 'archive_pattern'))) not in seen and not seen.add(k)):
            out.append(m)
    return out

def _pid(v): return v if is_int(v) and v > 0 else 0

def match_mirror_entry(entry, mirrors, *, shared_modid=False):
    if (mid := _pid(gmid(entry))):
        same = [m for m in mirrors if is_dict(m) and _pid(gmid(m)) == mid]
    elif shared_modid or not (en := _X284(entry).strip()):
        return None
    else:
        same = [m for m in mirrors if is_dict(m) and (n := _X64(m))
            and _rfull(_resc(n) + '(?:\\s+v?\\d+(?:\\.\\d+)*\\+?)*', en, _RI)]
    if not shared_modid and _X98(same) and nany((_pid(gfid(m)) or gstr(m, 'archive_pattern') for m in same)):
        return nx(iter(same))
    fid = _pid(gfid(entry))
    fns = tuple(filter(None, (gs_o(entry, 'archive'), _X283(entry))))
    return (fid and nx((m for m in same if _pid(gfid(m)) == fid))) or nx((m for m in same
        if not (fid and _pid(gfid(m))) and fns and (pat := gstr(m, 'archive_pattern')) and (rx := _rx(pat)) and amap(rx.search, fns)))

def _mirror_for(entry, mirrors):
    return match_mirror_entry(entry, mirrors)

def lint_mirror_pins(global_doc=None, direct_doc=None):
    gdoc = _typed(GLOBAL_SOURCES, 'global-sources') if global_doc is None else global_doc
    ddoc = _typed(DIRECT_MIRRORS, 'direct-mirrors') if direct_doc is None else direct_doc
    rows = ([('global-sources', r) for r in (*gseq(gdoc, 'curated_entries'), *_X167(gdoc))]
            + [('direct-mirrors', r) for r in gseq(ddoc, 'mirrors')])
    errors = [] if rows else [mk('source name issues', 'config', 'empty', ['empty_mirror_docs'])]
    pinned = unpinned = 0
    for src, row in rows:
        if ndict(row):
            bad, lbl = ['non_dict_entry'], str(row)[:60]
        else:
            url, sha = _X405(row), _X151(row).lower()
            pat_bad = ['invalid_archive_pattern'] if (pat := gstr(row, 'archive_pattern')) and not _rx(pat) else []
            if not pat_bad and not (url or sha or gis(row, 'preferred')) and _X279(row) and _valid_gh_repo(_X176(row)):
                unpinned += 1
                continue
            bad = [*(['invalid_or_disallowed_url'] if not url or not _auto(url) else ()), *(['invalid_sha256'] if nfm(_SHA, sha) else ()), *pat_bad]
            lbl = gnm(row) or str(gmid(row) or gs_o(row, 'repo') or '?')
        if bad: ap_d(errors, 'source name issues', src, lbl, bad)
        else: pinned += 1
    return mk('ok errors pinned unpinned total', not errors, errors, pinned, unpinned, len(rows))

def resolve_preferred_source(entry, *, mirrors=None, github_fn=None, gitlab_fn=None, codeberg_fn=None, sidecar_fn=None, prefer_non_nexus=True,
        prefer_fresh=False, score_assets=False):
    fb = {'source_policy': 'nexus_fallback', 'kind': 'nexus', **(keep := {k: entry[k] for k in _QT11 if gok(entry, k)})}
    if not prefer_non_nexus:
        return fb
    _c1 = entry.get

    def pin(kind, plat, tag, arc, link, dig, **kw):
        return {**keep, 'source_policy': PREFERRED, 'kind': kind, 'platform': plat, **kw, 'tag': tag, 'archive': arc, 'url': link, 'sha256': dig}

    def aurl(a):
        return text_of(a.get('direct_asset_url') or a.get('browser_download_url') or _X175(a))

    def safe_at(a, t):
        return _safe_arc(a) and (not _bad_rt((ac := cf(a)))) and (bool(_RT17_RX.search(ac) or _RTNG_RX.search(ac) or _RT16_RX.search(ac)) or not _bad_rt(cf(t)))

    def r_ok(k, r):
        return _valid_cb_repo(r) if k == 'codeberg' else _valid_forge_repo(r) if k == 'gitlab' else _valid_gh_repo(r)

    def try_pin(get, kind, rep=None, def_ver=True, fixed_plat=None):
        if prefer_fresh or ntext((u := get('url'))) or nfm(_SHA, (s := text_of(get('sha256')).lower())) or (not _auto(u)):
            return
        sc_ok = _tag_scoped_url(kind, rep, u) if rep and kind in ('github', *_FORGES) else kind in _FORGES or (urlsplit(u).hostname or '') not in _GH_HOSTS
        return None if not (sc_ok and _forge_ok(kind, u) and safe_at((arc := str(get('archive') or p_ent(urlsplit(u)).name)),
                (tag := str(get('tag') or (get('version') if def_ver else None) or '1.0')))) else pin(kind if rep and kind in ('github',
                *_FORGES) else 'direct', fixed_plat or get('platform') or classify_community_url(u)[2], tag, arc, u, s, **{'repo': rep} if rep else {})
    repo = _c1('repo') if (ek := _c1('kind')) != 'nexus' and r_ok(ek, _c1('repo')) else None
    if (hit := try_pin(_c1, ek, repo)):
        return hit
    if ek in _FORGES and (not repo or _c1('url')) and (not prefer_fresh):
        return {**fb, 'reason': 'UNPINNED_DIRECT_MIRROR'}
    mkind = (_c0 := (_mirror_for(entry, all_direct_mirrors() if mirrors is None else mirrors) or {}).get)('kind') or (ek if ek in (*_QT10, *_FORGES) else None)
    if (mkind == 'direct' or (mkind in _FORGES and (not _c0('repo')))) and is_text(_c0('url')) and (not prefer_fresh):
        return try_pin(_c0, mkind) or {**fb, 'reason': 'UNPINNED_DIRECT_MIRROR'}
    if not (repo := (_c0('repo') or repo)):
        return fb
    if not r_ok((forge := (mkind if mkind in _FORGES else 'github')), repo):
        return {**fb, 'reason': 'UNPINNED_DIRECT_MIRROR'}
    if (rx := _rx(_c0('asset_regex') or _c1('asset_regex'))) is None:
        return mku(fb, 'repo reason', repo, 'BAD_ASSET_REGEX')
    if (pin_fb := try_pin(_c0, forge, repo, False, forge)) and (not __import__('modops').version_newer(text_of(_c1('version')), pin_fb['tag'])):
        return pin_fb
    tag = gs_o((rel := as_dict(
        gitlab_fn(repo) if forge == 'gitlab' and gitlab_fn else _forge_latest(f"https://gitlab.com/api/v4/projects/{quote(repo,
                safe='')}/releases?per_page=1", 'gitlab.com') if forge == 'gitlab'
        else codeberg_fn(repo) if forge == 'codeberg' and codeberg_fn else _forge_latest('https://codeberg.org/api/v1/repos/%s/releases?limit=1' % repo,
                'codeberg.org') if forge == 'codeberg'
        else (github_fn or _gh_latest)(repo))), 'tag_name')
    raw_assets = gseq(gmap(rel, 'assets'), 'links') if forge == 'gitlab' else gseq(rel, 'assets')
    assets = [a for a in raw_assets if cf_end((an := _X284(a)), _QT9) and rx.fullmatch(an)]
    if _X92(assets):
        if not (score_assets and assets):
            return pin_fb or mku(fb, 'repo reason', repo, 'NO_SINGLE_RELEASE_ARCHIVE')
        if not (scored := [(sc, a) for a in assets if (sc := score_release_asset(_X284(a), tag)) is not None]):
            return pin_fb or mku(fb, 'repo reason', repo, 'NO_COMPATIBLE_RELEASE_ARCHIVE')
        top = max((sc for sc, _ in scored))
        if _X92((best := [a for sc, a in scored if sc == top])):
            return pin_fb or mku(fb, 'repo reason', repo, _QT4064[1])
        assets = best
    name = _X18((a0 := assets[0]))
    dl = aurl(a0)
    sha_hex = dig[7:].lower() if _QR116.fullmatch((dig := gs_o(a0, 'digest'))) else ''
    if not sha_hex and forge in _FORGES:
        ex_sc = {cf(name) + (s if s[:1] == '.' else '.' + s) for s in _QT3009}
        ahosts = _FORGE_HOSTS.get(forge, (_FORGES[forge],))
        for cand in sk([c for c in raw_assets if cf(_X284(c)).endswith(_QT3009)], lambda c: cfnin(_X284(c), ex_sc)):
            if (sc_url := aurl(cand)) and _auto(sc_url) and _tag_scoped_url(forge, repo, sc_url):
                try:
                    sc_txt = sidecar_fn(sc_url) if sidecar_fn else __import__('modops_net').fetch_text(sc_url, hosts=ahosts, redirects=2)
                except Exception:
                    continue
                if (sha_hex := _extract_sha256_for(name, '', sc_txt, exact_sidecar=cfin(_X284(cand), ex_sc))):
                    break
        if not sha_hex:
            sha_hex = _extract_sha256_for(name, _X776(rel) or rel.get('body') or '')
    return mku(fb, 'repo reason', repo, 'UNSAFE_RELEASE_ASSET') if not safe_at(name, tag) else pin_fb or mku(fb, 'repo reason', repo,
            'NO_COMPATIBLE_RELEASE_ARCHIVE') if score_assets and score_release_asset(name, tag) is None else (pin_fb if pin_fb and (not tag.strip()
            or tag == pin_fb['tag']) else mku(fb, 'repo tag archive reason', repo, tag, name, 'UNPINNED_RELEASE_ASSET')) if not (tag.strip()
            and _SHA.fullmatch(sha_hex) and _tag_scoped_url(forge, repo, dl) and _auto(dl)) else pin(forge, forge, tag, name, dl, sha_hex, repo=repo)

def curate_mirrors(ctx, *, mirrors_path=None, etag_cache=None, apply=False, online=True, github_fn=None, gitlab_fn=None, codeberg_fn=None, sidecar_fn=None):
    doc = _typed((mpath := Path(mirrors_path or DIRECT_MIRRORS)), 'direct-mirrors')
    etags = read_json_dict(et_path) if (et_path := (Path(etag_cache) if etag_cache else m2(ctx, 'modops/.modops-mirror-etag.json') if _X134(ctx) else None)) and isf(et_path) else {}
    updated = []
    skipped = []
    rows = []
    for m in gt(doc, 'mirrors'):
        if ndict(m) or not _mirror_ok(m):
            ap_d(skipped, 'mirror reason', m, 'INVALID_MIRROR')
            rows.append(m)
            continue
        if not online:
            rows.append(m)
            continue
        if _X171((pref := resolve_preferred_source(m, mirrors=[m], github_fn=github_fn, gitlab_fn=gitlab_fn, codeberg_fn=codeberg_fn, sidecar_fn=sidecar_fn,
            prefer_fresh=True, score_assets=True)), PREFERRED) and _SHA.fullmatch(_X385(pref)):
            rows.append((nm := mku(m, 'tag archive url sha256', pref['tag'], pref['archive'], pref['url'], pref['sha256'])))
            if nm != m:
                ap_d(updated, 'name repo tag sha256', gnm(m), _X176(m), pref['tag'], pref['sha256'])
            etags[f"{_X122(m)}:{gor2(m, 'repo', 'url')}"] = {'tag': pref['tag'], 'sha256': pref['sha256']}
        else:
            rows.append(m)
            ap_d(skipped, 'name repo reason', gnm(m), _X176(m), _X543(pref) or 'UNRESOLVED')
    if apply and updated:
        write_json(mpath, {**doc, 'mirrors': rows}, indent=1, sort_keys=False)
    if et_path and etags and apply:
        mkdirp(et_path)
        write_json(et_path, etags, durable=True)
    return mk('schema updated skipped applied total', 'modops.curate-mirrors.v1', updated, skipped, bool(apply and updated), len(rows))

def check_mirror_updates(entries, *, mirrors=None, github_fn=None, ctx=None):
    import modops, modops_nexus_api as nx
    mirrors = all_direct_mirrors() if mirrors is None else mirrors
    out = []
    rows = [e for e in entries if is_dict(e) and _X51(e, _QT8) and _mirror_for(e, mirrors)]
    for e, f in zip(rows, nx.pooled(lambda e: resolve_preferred_source(e, mirrors=mirrors, github_fn=github_fn, prefer_fresh=True), rows,
            ctx and nx.update_cache(ctx))):
        inst = text_of(gor2(e, 'version', 'file_version'))
        if _pin_ok((pref := f.result())) and modops.version_newer(pref['tag'], inst):
            ap_d(out, 'name source installed available tag mirror entry', gnm(e), pref['kind'], inst, pref['tag'], pref['tag'], pref, e)
    return out

def _says(topic, state, **kw):
    return og(__import__('modops_systemone').ask(topic, state, **kw), 'choice')

def _arbitrate_renewal_ties(clean_slots, *, soft_refs=None):
    for sid, sl in list(clean_slots.items()):
        cur = nx((c for c in sl['candidates'] if veq(c, 'id', sl['current'])))

        def sc(c):
            return size.rank(c, sl['current'])
        elig = [c for c in sl['candidates'] if vne(c, 'id', sl['current']) and gis(c, 'pin_verified') and (g0(c, 'known_defects') == 0) and (ng(sl,
            'save_locked') or gis(c, 'save_safe')) and (c.get('quality_tier', 1) > (cur or {}).get('quality_tier', 1))]
        if not 2 <= len((tied := [c for c in elig if sc(c) == max(map(sc, elig))])) <= 8:
            continue
        if not (ch := _says('renewal_tie', {'slot': str(sid), 'current': _X284(cur or {})}, choices={c['id']: '{} (esl={})'.format(c.get('name',
            c['id']), c.get('esl')) for c in tied})):
            continue
        if veq(size.plan_slot_renewals({sid: (new := {**sl, 'candidates': [{**c, 'cht_coverage': min(1.0, float(g0(c, 'cht_coverage')) + 0.05)} if veq(c, 'id', ch) else c for c in sl['candidates']]})}, soft_refs=soft_refs)[sid], 'id', ch):
            clean_slots[sid] = new

def _chain_match(cur_name, cand_name, chains):
    cn = text_of(cur_name)
    nn = text_of(cand_name)
    return any((_rs(c['legacy'], cn, _RI) and _rs(c['successor'], nn, _RI) for c in chains))

def _norm_asset(path):
    if (s := _X346(slcf(str(path)))).startswith(_ASSET_PREFIXES):
        return s
    hits = [i + 1 for pfx in _ASSET_PREFIXES if (i := s.find('/' + pfx)) >= 0]
    return s[min(hits):] if hits else ''

def _safe_mod_dir(mo2, name, folder=None):
    if not mo2 or (mods_root := try_or(lambda: _X6(mo2).resolve(), None, OSError)) is None:
        return
    seen = set()
    for is_f, raw in ((True, folder), (False, name)):
        if ntext(raw) or not raw:
            continue
        raw_ok = '..' not in raw and '/' not in raw and ('\\' not in raw) and (':' not in raw) and (raw != '.') and (not Path(raw).is_absolute())
        if is_f and (not raw_ok):
            continue
        for c in (raw if raw_ok else '', (clean := _X25(_QR117.sub('', raw))), _QR107.sub(' ', clean)):
            if not c or c in _QT7 or '..' in Path(c).parts or (c in seen):
                continue
            seen.add(c)
            if (cand := try_or(lambda r=c: (mods_root / r).resolve(), None,
                OSError)) is not None and cand.parent == mods_root and cand.is_relative_to(mods_root) and isd(cand):
                return cand
    return

def _det_replacement_ok(cur_name, cand_name, cand_summary, norm_paths, man, mo2, chains, size_mod, *, folder=None, cache=None):
    if _chain_match(cur_name, cand_name, chains):
        return True
    if not (mo2 and cur_name and size_mod.same_subject(cur_name, cand_name, cand_summary)) or not (safe_dir := _safe_mod_dir(mo2, cur_name, folder)):
        return False
    if cache is not None and (ck := str(safe_dir)) in cache:
        res = cache[ck]
    else:
        fs = [cf(relp(p, safe_dir)) for p in grglob(safe_dir) if isf(p)]
        res = ({pstem(r) for r in fs if '/' not in r and r.endswith(_QT6)}, {pstem(r) for r in fs if wraps(r, 'skse/plugins/', '.dll')},
            {r for r in fs if r.startswith(_ASSET_PREFIXES)}, any(('/' not in r and r.endswith(_QT5) for r in fs)))
        if cache is not None: cache[ck] = res
    inst_plgs, inst_dlls, inst_assets, inst_bsa = res
    if not (inst_plgs or inst_dlls or inst_assets or inst_bsa):
        return False
    cand_plgs = {stcf(str(p)) for p in _X82(man)}
    if inst_plgs and (not inst_plgs <= cand_plgs) or (inst_dlls and (not inst_dlls <= {stcf(str(p)) for p in gseq(man, 'dlls')})):
        return False
    cand_assets = {a for p in norm_paths if (a := _norm_asset(p))}
    cand_bsa = any((p.endswith(_QT5) for p in norm_paths))
    return False if (inst_assets or inst_bsa) and (not (cand_assets
        or cand_bsa)) else True if inst_plgs or inst_dlls else bool(inst_assets) and lge(inst_assets & cand_assets, max(1, (len(inst_assets) + 1) // 2))

def discover_renewal_spec(ctx, *, discover=False, save_mode='active_save', slots_path=None, max_calls=40, click_output=None, query_fn=None, files_fn=None,
        contents_fn=None, github_fn=None, write=False):
    import modops, modops_requirements as rq
    from modops_vfs_engine import ordered_mods
    ban(save_mode not in size.SAVE_MODES, f'invalid save_mode: {save_mode}')
    cfg = _slots_cfg(slots_path)
    catalogue = _jl(dec_s(rbytes(ctx.catalogue)))
    on = cfs(ordered_mods(prof)) if (prof := _X52(ctx)) and isf(_X326(prof)) else None
    rows = lflt(is_dict, _X420(catalogue))
    reg = [r for r in rq.build_installed_registry(mo2, prof, rows, write=write)['mods'] if r['enabled'] is not False] if (mo2 := (_X134(ctx) and m2(ctx))) and prof else []
    fids = {gnm(e): gfid(e) for e in rows}
    real = {r['catalogue_name']: r['folder'] for r in sk((r for r in reg if r['catalogue_name']), lambda r: (vok(r, 'fileid') and veq(r, 'fileid',
            fids.get(r['catalogue_name'])), cfeq(r['folder'], cfk(r, 'catalogue_name'))))}
    existing = [{**e, 'folder': f} for e in rows if _X46(e) and (n := gnm(e)) and (f := real.get(n, n)) and (on is None or cfin(f, on))]
    by_modid = {m: e for e in existing for m in (*gt(e, 'nexus_alias_modids'), gmid(e)) if is_int(m)}
    by_repo = {_X718(e): e for e in existing if _X176(e)}
    by_norm = {_norm_title(_rsub(rx, '', e['name'])): e for rx in _QT4 for e in existing}
    dl_idx = _dl_index(ctx, want=tuple({m for sl in gt(cfg, 'slots') for kc in gt(sl, 'known_candidates') if is_int((m := gmid(kc))) and m > 0}),
            online=discover and query_fn is None)
    reg = {'mods': [r for r in reg if nv(r, 'catalogue_name')]}

    def cached(mid, fid):
        return (vget(dl_idx, 'by_id', (mid, fid)) if fid else vget(dl_idx, 'by_mod', mid)) if mid else None

    def is_pinned(c):
        nm = (_c0 := c.get)('name')
        return True if mo2 and nm and size.dir_matches_cand(_X6(mo2, str(nm)), c) else True if _c0('sha256') and _c0('url') or cached(_c0('modid'),
                _c0('fileid')) else bool(_c0('archive') and cfk(c, 'archive') in dl_idx['by_name'])
    calls = [0]
    cap = min(int(max_calls), TIER_1_CALL_CAP)
    qfn = query_fn or modops.nexus_query
    peers = {}
    mirrors = all_direct_mirrors()
    tex = _resolve_texture_tier(ctx)

    def match(kc):
        return by_modid.get(gmid(kc)) or by_repo.get(_X719(kc)) or rq.match_installed_mod(reg, **kc) or by_norm.get(_norm_title(gnm(kc)))
    live = [sl for sl in gt(cfg, 'slots') if ng(sl, 'complementary') and amap(match, gt(sl, 'known_candidates'))]
    info = {}

    def files(mids, lim):
        return _batch_mod_files(mids, query_fn=qfn, files_fn=files_fn, calls=calls, cap=lim)

    def resolve(mids, lim):
        picks = {m: ch for m, f in files(mids, lim).items() if (ch := _pick_main(f, tex))}
        return (picks, _batch_mod_contents([(m, ch['fileId']) for m, ch in picks.items()], query_fn=qfn, contents_fn=contents_fn, calls=calls, cap=cap,
                sample=25))
    if discover:
        mids = sorted({m for sl in live for kc in sl['known_candidates'] if not match(kc) and is_int((m := gmid(kc))) and (m > 0)})
        picks, cm = resolve(mids, cap)
        info = {m: {'fileid': ch['fileId'], 'size_bytes': _X285(ch),
                'md5': _X155(ch)} | ({'plugins': _add_manifest_paths(cm[ch['fileId']])['plugins']} if gok(cm, ch['fileId']) else {}) for m,
                ch in picks.items()}
    slots = {}
    progress = stop = None

    def _by_id(cs, cid, d=None):
        return next((x for x in cs if veq(x, 'id', cid)), d)

    def mk_slot(cur, nx, terms, cat, cands):
        return mk('current save_locked nexus_category search_terms category candidates', cur, save_mode == 'active_save', nx, terms, cat, cands)
    for sl in live:
        sid = sl['slot_id']
        cands = []
        cur_id = None
        for kc in gt(sl, 'known_candidates'):
            cid = kc['id']
            ssafe = (_c0 := kc.get)('save_safe', gf(sl, 'save_safe_default'))
            if (m_ent := match(kc)):
                cur_id = cid
                cands.append(_cand_from_entry(m_ent, cid, _c0('quality_tier', 1), gt(kc, 'supersedes'), ssafe, True))
            else:
                if (hit := cached(gmid((item := {**info.get(_c0('modid'), {}), **kc, 'category': sl.get('category', 'Core')})), gfid(item))):
                    item.setdefault('archive', hit.name)
                if discover and _X20((pref := resolve_preferred_source(item, mirrors=mirrors, github_fn=github_fn))):
                    item.update(_src(pref), preferred_source=PREFERRED)
                elif discover and _X50(pref) and _X278(item):
                    item.update({k: pref[k] for k in _QT3 if gok(pref, k)})
                cands.append(_cand_from_entry(item, cid, _c0('quality_tier', 2), gt(kc, 'supersedes'), ssafe, is_pinned(item)))
        if cur_id:
            slots[sid] = mk_slot(cur_id, _X791(sl), gt(sl, 'search_terms'), _X280(sl), cands)
    cat_to_nx = {c['category']: c['nexus_category'] for c in sk((c for c in gt(cfg, 'tier_expansion_categories') if _X280(c)
            and _X791(c)), lambda c: gnum(c, 'quota'))}
    for c, nx in _QT2:
        cat_to_nx.setdefault(c, nx)
    kq = {kc['modid']: kc.get('quality_tier', 1) for sl in gt(cfg, 'slots') for kc in gt(sl, 'known_candidates') if _X709(kc)}

    def qt(e):
        return kq.get(gmid(e)) or e.get('quality_tier') or 1
    for eg in gt(_X748(ctx) or {}, 'exclusive_groups'):
        if (gid := f"exclusive-{eg.get('group', 'group')}") in slots:
            continue
        mids = set(_X706(eg))
        mnames = smap(cf, _X707(eg))
        if (matched := [e for e in existing if _X192(e, mids) or _X45(e) in mnames]):
            cur = (_c1 := matched[0])
            cmid = gmid(_c1)
            cname = cfk(_c1, 'folder')
            if nany((cmid is not None and _X169(m, cmid) or _X45(m) == cname for sl in slots.values() for m in sl['candidates'])):
                c_cat = gor(cur, 'category', 'Core')
                cid = f"inst-{cmid or _norm_title(cur['name']).replace(' ', '-')}"
                grp = [e for e in rows if (gnm(e) or cur['name']) != cur['name'] and ng(e, 'superseded_by') and nrx(_STALE, _X18(e)) and (_X192(e, mids) or cfk(e, 'name') in mnames)]
                ups = {}
                cur_pbr_eg = rx_b(_PBR_RX, (cur_lbl_eg := _ef_lbl(cur)))
                for e in (e for e in grp if qt(e) > qt(cur)):
                    cand_lbl_eg = _ef_lbl(e)
                    if cur_pbr_eg and nrx(_PBR_RX, cand_lbl_eg):
                        continue
                    if not size.res_fits(tex, cur_lbl_eg, cand_lbl_eg):
                        continue
                    if (eid := f"cat-{gmid(e) or _norm_title(e['name']).replace(' ', '-')}") != cid:
                        ups.setdefault(eid, _cand_from_entry(e, eid, qt(e), (), True, is_pinned(e)))
                slots[gid] = mk_slot(cid, cat_to_nx.get(c_cat), [], c_cat, [_cand_from_entry(cur, cid, qt(cur)), *ups.values()])
    if discover:
        from modops_sort import entry_category
        seen_names = {_X45(m) for sl in slots.values() for m in sl['candidates']}
        stale = []
        seen_names |= {cf(r) for x in existing for r in _X723(x)}
        for e in existing:
            if _X369(e) or nint(gmid(e)) or vlt(e, 'modid', 1) or seen_names & {cfn(e), cfk(e, 'folder')}:
                continue
            try:
                if (ec := entry_category(e)) in cat_to_nx:
                    ap(stale, gi0(e, 'file_date_epoch'), e, ec)
            except ValueError:
                continue
        chains = gseq(cfg, 'upgrade_chains')
        months = pol.get('staleness_months', 18) if (pol := gmap(cfg, 'policy')).get('auto_replace_stale_same_category') else None

        def chain_leg(e):
            return ng(e, 'core') and any((_rs(c['legacy'], _X284(e), _RI) for c in chains))

        def plain_old(e, u=1):
            return months and is_stale_mod(e, months=months, mo2=mo2, undated=u)

        def old(e, u=1):
            return plain_old(e, u) or bool(months and chain_leg(e))
        state_p = mo2 / 'modops/renewal-scan-state.json' if mo2 else None
        rr = size.stale_round(stale, old, state_p)
        olds = {vs(e, 'modid') for _, e, _ in stale if old(e)}
        seen_ids = (read_json_or(state_p) or {}).get('checked', {}) if state_p else {}
        stop = None
        hits = {}
        picks = {}
        cmap = {}
        try:
            dates = files([e['modid'] for ts, e, _ in rr if not ts and old(e)], cap // 4)
        except modops.ModopsError as exc:
            dates = {}
            stop = _rate_limited(exc)
        for _, e, ec in rr:
            e.update({'file_date_epoch': f.get('date') for f in gt(dates, e['modid']) if f.get('fileId', _X182(f)) == gfid(e)})
            cid = f"inst-{e['modid']}"
            slots[f"stale-{e['modid']}"] = mk_slot(cid, cat_to_nx[ec], [max(size.subject(e['name']), key=lambda w: (len(w), w), default='')], ec,
                    [_cand_from_entry(e, cid)])
        cur_rows = [*((f"stale-{e['modid']}", e) for _, e, _ in rr), *((sid, {**c, 'folder': c['name']}) for sid, sl in slots.items() if nsw(sid,
                'stale-') and (c := _by_id(sl['candidates'], sl['current'])))]
        plain_aged = {s for s, e in cur_rows if plain_old(e, 0)}
        aged = {s for s, e in cur_rows if old(e, 0)}
        cur_folders = {s: e.get('folder') for s, e in cur_rows}
        excl_pats = _excl(cfg, existing)
        found = []
        fps = _c1_fps(ctx)
        blocked = blocked_fn(cfg)
        inst_cache = {}

        def _gd_scan(gd):
            return None if nisd(gd) else tuple((p.name for p in gd.iterdir() if try_or(p.is_file, False, OSError) and ((nl := ncf(p)) in _OFFICIAL_GD
                    or wraps(nl, 'cc', _QT1))))
        game_data_plugins = try_or(lambda: _gd_scan(gd), None, OSError) if (gd := gm_data(ctx)) else None
        asks = [(sid, _X791(sl), gor(sl, 'search_terms', (None,))[0]) for sid, sl in sk(slots.items(), lambda kv: (_X524(kv, aged),
                kv[0].startswith('stale-')))]
        try:
            stop or _batched([a for a in asks if a[1] or a[2]], None, lambda j, a: f's{j}:' + _mods_frag(a[1], a[2], 8), lambda res,
                    j: _published(gseq(gmap(res, f's{j}'), 'nodes')), key=ig(0), query_fn=qfn, calls=calls, cap=cap - cap // 2, sink=hits)
        except modops.ModopsError as exc:
            stop = _rate_limited(exc)
        for sid, nodes in hits.items():
            sl = slots[sid]
            cur = next((c for c in sub2(slots, sid, 'candidates') if sid.startswith('stale-')), None)
            seen_mids = smap(gmid, sl['candidates'])
            for nd in nodes:
                mid = nd.get('modId')
                txt = (nm := _X284(nd)) + f" {_X769(nd)}"
                if is_int(mid) and mid > 0 and (mid not in seen_mids) and (not match((kc := {'modid': mid, 'name': nm}))) and (not blocked(kc)) and (g2(nd,
                        'modCategory', 'name') != 'Modders Resources') and nany((p.search(txt) for p in excl_pats)) and (not _bad_rt(txt)) and nrx(_STALE,
                        nm) and nrx(_NON_MOD, nm) and (cur is None or _chain_match(cur['name'], nm, chains) or size.same_subject(cur['name'], nm,
                        _X767(nd))):
                    ap(found, sid, nd, txt)
        try:
            picks, cmap = ({}, {}) if stop else resolve([*dict.fromkeys((nd['modId'] for _, nd, _ in found))], (calls[0] + cap + 1) // 2)
        except modops.ModopsError as exc:
            stop = _rate_limited(exc)
        seen_ids = {**seen_ids, **{s[6:]: int(time.time()) for s in hits if s.startswith('stale-') and (not (stop and any((s == f[0] for f in found))))}}
        progress = {'checked': len(olds & set(seen_ids)), 'old': len(olds), 'stopped': stop}
        for sid, nd, txt in found:
            sl = slots[sid]
            cs = sl['candidates']
            nid = f"nx-{(mid := nd['modId'])}"
            if not (ch := picks.get(mid)) or any(veq(c, 'id', nid) for c in cs + gl(peers, sid)):
                continue
            raw_paths = cmap.get((fid := ch['fileId']))
            man = _add_manifest_paths(raw_paths)
            known = raw_paths is not None
            norm_paths = [slcf(str(og(p, 'filePath', p))) for p in raw_paths or ()]
            plugs = man['plugins']
            dlls = man['dlls']
            has_data = bool(plugs or amap(_SKSE_DLL.search, dlls) or any(add.DATA_PATH.search(p) or _X698(p) for p in norm_paths) or not norm_paths)
            if _NON_MOD.search((fn := text_of((_c2 := ch.get)('name')))) or (known and not has_data):
                continue
            nm = text_of((_c3 := nd.get)('name'))
            summ = text_of(_c3('summary'))
            ch_txt = f"{fn} {(fd := text_of(_c2('description')))}"
            nx_cat = text_of(g2(nd, 'modCategory', 'name'))
            tags = _X766(nd)
            q_rej = screen_candidate_quality(mk('name modid file_name file_version file_description summary nexus_category category file_paths file_paths_truncated dll_paths dlls plugins tags',
                nm, mid, fn, text_of(_c2('version')), fd, summ, nx_cat, sl['category'], raw_paths or (), lge(raw_paths or (),
                        60), dlls, bool(dlls), plugs, tags),
                existing, texture_tier=tex, game_data_plugins=game_data_plugins)
            if q_rej == 'INCOMPATIBLE_DLL_RUNTIME' and nsw(sid, 'stale-') and not wrong_build(ch) and not _hard_bad_dll(mid, dlls,
                    f'{txt} {ch_txt}') and _has_ok17_dll(ch_txt) and not _is_vr_only(nm, fn, summ, nx_cat, tags):
                q_rej = None
            if q_rej or (dlls and (wrong_build(ch) or not _has_ok17_dll(f'{txt} {ch_txt}'))):
                continue
            esl = known and _all_esl(plugs)
            qt = _peer_tier(_c3('endorsements'), txt, pol, fps, tex, nd) + (sid in aged)
            pin = is_pinned(mkd('id modid fileid name archive', nid, mid, fid, (peer_name := _safe_name(nm or nid, mid, set())), _c2('name')))
            mir_q = {'kind': 'nexus', 'modid': mid, 'fileid': fid, 'file_name': fn}
            pref = resolve_preferred_source(mir_q, mirrors=mirrors, github_fn=github_fn) if _mirror_for(mir_q, mirrors) else {}
            auto = _src(pref) | {'preferred_source': PREFERRED} if _pin_ok(pref) else {}
            push(peers, sid, (peer := {**mkd('id name modid fileid version size_bytes category quality_tier cht_coverage esl supersedes known_defects full_slots plugins dll runtimes save_safe contents_known md5 pin_verified archive url',
                nid, peer_name, mid, fid, _c2('version'), _c2('sizeInBytes'), sl['category'], qt, 0.0, esl, [], 0, 0 if esl else len(plugs), plugs,
                bool(dlls), ['1.7.104'] if dlls else [], known and not plugs, known, _c2('md5'), pin or bool(auto), fn, _nx_files(mid, fid)), **auto}))
            if sid not in aged or not cs:
                continue
            cn = (cur_c := _by_id(cs, sl['current'], cs[0]))['name']
            cur_ts = gi0(cur_c, 'file_date_epoch')
            cand_ts = _X144(ch)
            cur_mid = gi0(cur_c, 'modid')
            up_yr = int(u) if (u := text_of(_c3('updatedAt'))[:4]).isdigit() else 0
            cur_yr = time.gmtime(cur_ts).tm_year if cur_ts > 0 else 0
            cur_lbl = _ef_lbl(cur_c)
            cand_lbl = f'{nm} {fn}'
            cur_dir = _safe_mod_dir(mo2, cn, (cur_fld := cur_folders.get(sid)))
            chain_hit = _chain_match(cn, nm, chains)
            if (known and not (cur_ts > 0 and cand_ts > 0 and cand_ts <= cur_ts + (180 * 86400 if mid < cur_mid else 0))
                    and not (cur_yr > 0 and up_yr > 0 and up_yr < cur_yr)
                    and not (cur_ts > 0 and cand_ts <= 0 and up_yr <= cur_yr and mid < cur_mid)
                    and not ((rx_b(_PBR_RX, cur_lbl) or bool(cur_dir and any(isd(cur_dir / sub) for sub in _QT0))) and nrx(_PBR_RX, cand_lbl))
                    and size.res_fits(tex, cur_lbl, cand_lbl) and not (tex == '4K' and _HI_RES_RX.search(cur_lbl) and nrx(_HI_RES_RX, cand_lbl))
                    and qt - cur_c['quality_tier'] >= (1 if chain_hit else 3 if sid.startswith('stale-') else 2) and (chain_hit if sid not in plain_aged else chain_hit or size.same_subject(cn, nm, summ))
                    and (chain_hit or (verdict := _says('same_function', {'new': txt[:400], 'installed': cn})) == 'yes'
                        or (verdict is None and _det_replacement_ok(cn, nm, summ, norm_paths, man, mo2, chains, size, folder=cur_fld, cache=inst_cache)))):
                cs.append(peer)
        try:
            stop or size.pin_nexus_md5(slots, cached, query_fn=qfn, calls=calls, cap=cap)
        except modops.ModopsError as exc:
            stop = progress['stopped'] = _rate_limited(exc)
    clean_slots = {k: {'current': v['current'], 'save_locked': v['save_locked'], 'candidates': v['candidates']} for k, v in slots.items()}
    soft_refs, soft_warn = size.scan_profile_soft_refs(ctx) if (mo2 and prof and isd(prof)) and any((_X392(r) for r in size.plan_slot_renewals(clean_slots).values())) else ({}, [])
    _arbitrate_renewal_ties(clean_slots, soft_refs=soft_refs)
    plan = size.plan_slot_renewals(clean_slots, soft_refs=soft_refs)
    clicks = []
    for sid, rw in plan.items():
        if veq(rw, 'decision', 'BLOCKED_UNVERIFIED_SOURCE') and rw.get('id'):
            _c5 = (c := _by_id(sub2(clean_slots, sid, 'candidates'), rw['id'], {})).get
            if (mid := _c5('modid')) or _valid_gh_repo(_c5('repo')):
                fid = _c5('fileid')
                cur = _by_id(sub2(clean_slots, sid, 'candidates'), rw['current'], {})
                clicks.append(mkd('slot replaces version modid fileid size_bytes name url reason', sid, gnm(cur), _c5('version'), mid, fid, _c5('size_bytes'),
                        _c5('name') or rw['id'], _c5('url') or (_nx_files(mid, fid) if mid else f"https://github.com/{_c5('repo')}/releases/latest"),
                        'replaces {} (tier/score {})'.format(rw.get('current'), rw.get('score'))))
    if write and discover and state_p:
        doc = read_json_or(state_p) or {}
        found = [sub2(sub2(clean_slots, s, 'candidates'), 0, 'modid') for s, r in plan.items() if s.startswith('stale-') and vne(r, 'id',
                r['current'])] + (gl(doc, 'found') if stop else [])
        write_json(state_p, mku(doc, 'schema checked found', 'modops.renewal-scan-state.v1', seen_ids, found))
    page = _oc().publish_optional(ctx, 'renewals', clicks, click_output, bool(write and (not stop) and (discover or clicks)))
    return mkd('schema tier save_mode slots soft_refs soft_warnings plan owner_click_needed peers click_page progress api_calls', 'modops.renewal-spec.v1',
            size.profile_size(ctx) or g2(catalogue, 'scale', 'size', 1000), save_mode, clean_slots, soft_refs, soft_warn, plan, clicks, peers, page, progress,
            calls[0])

def validate_upgrade_chains_acyclic(cfg=None):
    from modops_sort import tarjan_scc
    doc = cfg if is_dict(cfg) else _slots_cfg()
    chains = [c for c in gseq(doc, 'upgrade_chains') if og(c, 'id')]
    graph = {c['id']: set() for c in chains}

    def _sample(pat):
        s = _QR9038.sub('', str(pat))
        s = _QR9039.sub(' ', s).split('|', 1)[0]
        return j1(s.split())
    comp = [(c['id'], _rcomp(c['legacy'], _RI), _rcomp(c['successor'], _RI), _sample(c['legacy']),
        _sample(c['successor'])) for c in chains if c.get('legacy') and c.get('successor')]
    for cid, _lrx, srx, _ls, ss in comp:
        for oid, olrx, _osrx, ols, _oss in comp:
            if cid != oid and (ss and olrx.search(ss) or (ols and srx.search(ols))):
                vadd(graph, cid, oid)
    for sl in gseq(doc, 'slots'):
        for c in gseq(sl, 'known_candidates'):
            cid = f"slot:{c['id']}"
            graph.setdefault(cid, set()).update((f'slot:{t}' for t in gseq(c, 'supersedes')))
    return {'ok': not (cycles := [comp for comp in tarjan_scc(graph) if _X145(comp) or _X569(comp, gt(graph, comp[0]))]), 'cycles': cycles}

def tes4_reverse_master_veto(old_plugins, active_plugin_paths):
    from modops_conflicts import read_tes4
    old_cf = {cf(p) for p in old_plugins if p}
    deps = {}
    for pname, path in (active_plugin_paths or {}).items():
        if cfin(pname, old_cf) or not path or nisf((p := Path(path))):
            continue
        try:
            with open(p, 'rb') as fh:
                masters = gt(read_tes4(fh, fsz(p)), 'masters')
        except _E_OV:
            continue
        for m in masters:
            if (mk_ := cf(m)) in old_cf:
                push(deps, mk_, pname)
    return mkd('vetoed reason dependents', bool(deps), 'TES4_REVERSE_MASTER_DEPENDENCY' if deps else None, {k: sorted(v) for k, v in deps.items()})
