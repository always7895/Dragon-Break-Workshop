import html
import modops
from modops_shared import use_shared
use_shared(globals(), 'owner_click_c')
from modops import ModopsError as _mod_ModopsError
PAGE = read_json(REPO_ROOT / 'config/ready-messages.json')["page"]
CARDS = sub2(PAGE, "zh", "cards")
_VERIFIED = {}
_CLICK_JS = rtext(REPO_ROOT.joinpath("config", "owner-click.js"))
def _exact_id(value): return is_int(value) and value > 0
def _file_url(modid, fileid): return modops.nexus_link({"modid": modid, "fileid": fileid})
def _esc(value): return html.escape(str(value), quote=True)
def _text(value): return html.escape(html.unescape(str(value)), quote=False)  # Nexus names arrive entity-encoded (CC&#39;s)
def _meta(e):
    size = nx((v for k in _QT4 if _exact_id(v := e.get(k))))
    return {"kind": e.get("kind") if gin(e, "kind", CARDS) else None, "size_bytes": size, "version": gor2(e, "file_version", "version"),
        **pick_g(e, _QT300), "gain": gnum(e, "gain")}
def _a(url, text): return '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>'.format(_esc(url), _esc(text))
def _cache_index_map(roots):
    found = _dd(list)
    for root in map(Path, roots):
        if nisd(root): continue
        for fn, row in modops.cache_index(root).items():
            if is_text(fn) and is_dict(row) and geq(row, "kind", "nexus"):
                try: vapp(found, (vi(row, "modid"), vi(row, "fileid")), (root / pn_of(fn), row))
                except _E_KTV: continue
    return found
def _verified_in_cache(index, key):
    for path, row in gt(index, key):
        try:
            if nisf(path): continue
            info = path.stat()
            _c0 = row.get
            if info.st_size != _c0("size"): continue
            stamp = (str(path), info.st_size, info.st_mtime_ns, _c0("sha256"), _c0("md5"))
            if stamp not in _VERIFIED: _VERIFIED[stamp] = hash_file(path) == _c0("sha256") and modops.md5(path) == _c0("md5")
            if _VERIFIED[stamp]: return path
        except OSError: continue
    return
def compat_download_ok(item):
    return is_dict(item) and (gnf(item, "enabled") and gnis(item, "profile_disabled") and geq(item, "status",
            "PENDING_OWNER_CLICK") and geq(item, "file_check", "MATCH") and gne(item, "patch_check", "MISMATCH") and ng(item,
                    "needs_pin") and _exact_id(item.get("file_id")) and _exact_id(item.get("nexus_modid")))
def owner_click_plan(*, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=_QT3, mirrors=None,
    quarantined=()):
    cards = {}
    url_only = {}
    pins = {}

    def wanted(rows):
        return [e for e in rows or () if is_dict(e) and gt1(e, 'enabled') and gnis(e, 'profile_disabled')]
    req_rows = wanted(required)
    mir_covered = set()
    if mirrors:
        import modops as _m, modops_sources as src
        q_pairs = set()
        q_mids = set()
        q_shas = set()

        def _qid(x):
            return x if _exact_id(x) else int(x) if is_text(x) and llt(x, 12) and x.isdecimal() and (int(x) > 0) else 0

        def _sha_s(x):
            return cf(s) if is_text(x) and src._SHA.fullmatch((s := x.strip())) else ''

        def _put_q(m, s):
            if m:
                q_pairs.add((m, s)) if s else q_mids.add(m)
            elif s:
                q_shas.add(s)

        def _add_q(q):
            if (m := _qid(q)):
                q_mids.add(m)
            elif is_text(q):
                if ':' in q:
                    qms, _, qs = q.partition(':')
                    if (m := _qid(qms)):
                        _put_q(m, scf(qs))
                elif (s := _sha_s(q)):
                    q_shas.add(s)
            elif is_dict(q):
                _put_q(_qid(gor2(q, 'modid', 'nexus_modid')), scf(gs_o(q, 'sha256')))
            elif isinstance(q, (list, tuple)) and q and (m := _qid(q[0])):
                _put_q(m, scf(text_of(q[1])) if lgt(q, 1) else '')
        if is_dict(quarantined):
            for qk, qv in quarantined.items():
                if qv is False or qv is None:
                    continue
                if (m := _qid(qk)):
                    if is_text(qv):
                        _put_q(m, _sha_s(qv))
                    elif is_dict(qv):
                        _put_q(m, scf(gs_o(qv, 'sha256')))
                    elif isinstance(qv, (list, tuple, set)):
                        for it in qv:
                            _put_q(m, _sha_s(it))
                    else:
                        q_mids.add(m)
                else:
                    _add_q(qk)
                    _add_q(qv)
        else:
            for q in quarantined or ():
                _add_q(q)
        mids = [gmid(r) for r in req_rows if r.get('kind', 'nexus') == 'nexus' and _exact_id(gmid(r))]

        def noop(_r):
            return {}
        for e in req_rows:
            if e.get('kind', 'nexus') != 'nexus' or mids.count((mid := gmid(e))) != 1 or e.get('patch_for') or e.get('optional'):
                continue
            pref = src.resolve_preferred_source(e, mirrors=mirrors, github_fn=noop, gitlab_fn=noop, codeberg_fn=noop)
            sha = cf(gs_o(pref, 'sha256'))
            tag = gs_o(pref, 'tag')
            e_ver = str(e.get('version') or (vm[1] if (vm := _m._QR136.search(text_of(gor2(e, 'archive', 'file_name')))) else ''))
            if geq(pref, 'source_policy', src.PREFERRED) and sha and pref.get('url') and (mid not in q_mids) and (sha not in q_shas) and ((mid, sha) not
    in q_pairs) and (not e_ver or (bool(_m._QR9002.search(tag)) and (not _m.version_newer(e_ver, tag)))):
                mir_covered.add(id(e))
    for pin in needs_fomod_pin:
        pm = gor2(pin, 'modid', 'nexus_modid')
        pf_id = gor2(pin, 'fileid', 'file_id')
        chk(_exact_id(pm) and _exact_id(pf_id), 'needs_fomod_pin row lacks exact modid/fileid')
        pins[pm, pf_id] = {'modid': pm, 'name': gs_o(pin, 'name')}

    def take(group, e, mid, fid, name, patch_for):
        chk(_exact_id(mid), f'{group} download lacks modid: {name}')
        if not _exact_id(fid):
            return url_only.update({(mid, name): {'name': name, 'modid': mid}})
        if group == 'compat' and (mid, fid) in pins:
            return
        meta = _meta(e)
        file = text_of(gor2(e, 'archive', 'file_name'))
        row = cards.setdefault((mid, fid), mk('modid fileid mod_name file_name url group patch_for entry meta', mid, fid, name, file, _file_url(mid, fid),
    group, [], e, meta))
        upd_k(row, 'file_name patch_for meta', row['file_name'] or file, uniq([*row['patch_for'], *([patch_for] if is_text(patch_for) else patch_for
    or ())]), {**meta, **{k: v for k, v in vit(row, 'meta') if v}})
    for e in req_rows:
        _c0 = e.get
        if _c0('kind', 'nexus') == 'nexus' and id(e) not in mir_covered:
            take('required', e, _c0('modid'), _c0('fileid'), text_of(_c0('name')), _c0('patch_for'))
    for e in wanted(compat_candidates):
        if gin(e, 'status', _QT2) and _exact_id(e.get('nexus_modid')):
            lbl = (e.get('patch_plugins') or ([e['file_name']] if e.get('file_name') else []) or lmap(pn_of, gseq(e, 'patch_files')) or [gstr(e,
    'trigger_plugin')])[0]
            take('compat', e, e['nexus_modid'], e['file_id'] if compat_download_ok(e) else None, str(lbl), e.get('patch_for'))
    for e in wanted(optional_4k):
        take('4k', e, gmid(e), gfid(e), gs_o(e, 'name'), e.get('patch_for'))
    index = _cache_index_map(cache_roots)
    done = {(int(a), int(b)) for a, b in arrived}
    open_ = [r for k, r in cards.items() if k not in done and (not (vin(r, 'group', cache_groups) and _verified_in_cache(index, k)))]
    open_.sort(key=lambda r: (-gnum(r['meta'], 'gain'), gi0(r['entry'], 'priority'), cfk(r, 'mod_name'), r['fileid']))

    def by_name(rows):
        return sk(rows.values(), lambda r: (cfn(r), r['modid']))
    return mk('groups url_only needs_fomod_pin overall', {g: by_veq(open_, 'group', g) for g in _QT996}, by_name(url_only), by_name(pins),
    {'total': cnt_veq(cards.values(), 'group', 'required')})
def _mb(size): return '{:,.1f} GB'.format(size / 2**30) if size >= 2**30 else '{:,.1f} MB'.format(size / 2**20)
def _names(t, names): return t["comma"].join(vfmt(t, "name", _text(n)) for n in names[:3]) + (vfmt(t, "more", len(names)) if lgt(names, 3) else "")
def _card(t, row):
    g, meta = gv(row, 'group meta')
    entry = gmap(row, "entry")
    pairs = row["patch_for"]
    kind = gor(meta, "kind", "optional") if g == "4k" else g
    zh = t is PAGE["zh"]
    reason = meta.get("purpose") if zh or gs_s(meta, "purpose").isascii() else None
    does = reason or meta.get("replaces") and vfmt(t, "replaces", vfmt(t, "name", meta["replaces"])) or meta.get("purpose_zh" if zh else "why")
    why = [vfmt(t, "match", t["and"].join(vfmt(t, "name", _text(p)) for p in pairs[:3]))] if lgt(pairs,
            1) else [vfmt(t, "patch", _names(t, pairs))] if pairs else [_text(does)] if does else []
    if entry.get("needed_by"): why.append(vfmt(t, "needed", _names(t, entry["needed_by"])))
    size = meta.get("size_bytes")
    file = vfmt(t, "file", _text(row["file_name"] or row["mod_name"]), _text(meta.get("version") or t["no_version"]), vfmt(t, "size", _mb(size)) if size else t["no_size"])
    return ('<li data-group="{}"{}>{} <button class="unmark" type="button">{}</button><div>{}</div><div>{}</div><div>{}</div></li>'.format(g,
            (' data-kind="%s"' % kind if g == "4k" and kind != "optional" else ""), _a(row["url"],
                    vfmt(t, "get", html.unescape(vs(row, "mod_name")))), t["unmark"], file, t["purpose"].format(t["semi"].join(why) or sub2(t["cards"],
                            kind, 1)), vfmt(t, "without", sub2(t["cards"], kind, 2))))
def _total(t, rows):
    sizes = [vget(r, "meta", "size_bytes") for r in rows]
    return vfmt(t, "files", len(rows)) + (vfmt(t, "sum", _mb(sum(filter(None, sizes)))) if any(sizes) else "") + (vfmt(t, "unknown", n) if (n := sizes.count(None)) else "")
def render_owner_download_html(plan, lang="zh"):
    t = PAGE[lang]
    groups = plan["groups"]
    pins = plks(plan["needs_fomod_pin"], "modid")
    todo = groups["required"] + groups["compat"]
    optional = groups["4k"]
    def card(row): return _card(t, row)
    out = ['<!doctype html>', f'<html lang="{t["html"]}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="refresh" content="30">' * (max(sub2(plan, "overall", "total"), len(todo)) > 25), '<title>%s</title>' % t["title"], _STYLE,
            '<h1>%s</h1>' % t["title"],
           '<p>{}{}{}</p>'.format(vfmt(t, "todo", _total(t, todo)) if todo else t["nothing"],
                   vfmt(t, "optional", _total(t, optional)) if optional else "", vfmt(t, "time", time.strftime("%m/%d %H:%M")))]
    if todo or optional:
        out.append(f'<p>{t["steps"]}</p>')
        out.append(
            '<div id="dbw-bar"><span id="dbw-prog" role="status" data-text="{}"></span> <input id="dbw-q" type="search" '
                'placeholder="{}..." aria-label="{}"> <label><input id="dbw-hide" type="checkbox"> {}</label> <button id="dbw-reset" '
                    'type="button">{}</button></div>'.format(t["clicked"], t["search"], t["search"], t["hide"], t["reset"]))
    for key in _QT1:
        if groups[key]: out += [f"<h2>{sub2(t, 'groups', key)}</h2>", '<ol class="cards">', *map(card, groups[key]), "</ol>"]
    if optional: out.append(f"<h2>{sub2(t, 'groups', '4k')}</h2>")
    for head in dict.fromkeys(sub2(t["cards"], gor(r["meta"], "kind", "optional"),
            0) for r in optional):  # the most valuable card decides which heading comes first
        if rows := [r for r in optional if sub2(t["cards"], vget(r, "meta", "kind") or "optional", 0) == head]: out += [f"<h3>{t['heading'].format(head,
                _total(t, rows))}</h3>", '<ol class="cards">', *map(card, rows), "</ol>"]
    wait = [vfmt(t, "options", _names(t, [r["name"]])) for r in plan["needs_fomod_pin"]] + [t["no_file"].format(_names(t,
            [r["name"]])) for r in plan["url_only"] if vnin(r, "modid", pins)]
    if wait: out += [f"<h2>{t['wait']}</h2>", "<ul>", *(f"<li>{w}</li>" for w in wait), "</ul>"]
    out.append((f'<script id="dbw-click">{_CLICK_JS}</script>\n' if todo or optional else "") + '</html>')
    return jn(filter(None, out)) + "\n"
def write_owner_page(page, *, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=_QT3, lang="zh"):
    page = Path(page)
    plan = owner_click_plan(required=required, optional_4k=optional_4k, compat_candidates=compat_candidates, needs_fomod_pin=needs_fomod_pin, cache_roots=cache_roots, arrived=arrived, cache_groups=cache_groups)
    arb_p(page, enc_u(render_owner_download_html(plan, lang)))
    upd_k(plan, 'target page', str(page.parent), str(page))
    if page.name == OWNER_CLICK_PAGE:  # the state file is the record; the page only shows it
        save_state(page.parent,
                required=[{"name": r["mod_name"], "kind": "nexus", "modid": r["modid"], "fileid": r["fileid"], "archive": r["file_name"],
                        "patch_for": r["patch_for"], **{k: v for k, v in vit(r, "meta") if v and k in _QT997}} for r in sub2(plan, "groups", "required")])
    return plan
def load_state(downloads):  # a locked file is not an empty one
    try: data = modops._retry_locked(lambda: read_json(Path(downloads, OWNER_CLICK_STATE)))
    except (FileNotFoundError, ValueError): return {}
    return as_dict(data)
def save_state(downloads, **changes):
    changes = {k: [pick_g(i, _COMPAT_KEYS) for i in v if is_dict(i) and gnf(i, "enabled")
            and gnis(i, "profile_disabled")] if k == "compat_candidates" else v for k, v in changes.items() if v is not None}
    try:
        state = {**load_state(downloads), **changes}
        state.pop("tier_expansions", None)
        arb_p(Path(downloads, OWNER_CLICK_STATE), enc_u(json.dumps(state, indent=1, sort_keys=True) + "\n"))
    except OSError: return changes
    return state
def save_optional(downloads, group, rows):  # GitHub-only rows need no click
    kind = "optional" if group == "optional_4k" else group.removesuffix("s")
    return save_state(downloads, **{group: [{"kind": kind, **r} for r in rows if _exact_id(gmid(r))]})
def _installed_files(ctx):  # (modid, fileid) of enabled mods: MO2's meta.ini first, else our receipt
    from modops_vfs_engine import ordered_mods
    found = set()
    mods = mp(ctx)
    for name in ordered_mods(ctx.profile_dir):
        try: ini = rtext(Path(mods, name, "meta.ini"), "utf-8-sig")
        except OSError: ini = ""
        ids = {**(read_json_dict(Path(mods, name, ".modops-install.json"))), **{k.lower(): int(v) for k, v in _QR102.findall(ini)[::-1] if int(v)}}
        if is_int(mid := gmid(ids)) and mid > 0 and is_int(fid := gfid(ids)) and fid > 0: found.add((mid, fid))
    return found
def _wanted(ctx, rows):
    cat = lflt(is_dict, gt(read_json_dict(ga(ctx, 'catalogue') or ''), 'entries'))
    on = [e for e in cat if gt1(e, 'enabled') and ng(e, 'keep_disabled') and ng(e, 'profile_disabled')]
    users = _dd(list)
    for e in on:
        for name in gseq(e, 'requires'):
            vapp(users, cf(name), e['name'])
    known = {(gmid(e), gfid(e)): e for e in on}
    ids = smap(gmid, on)
    for e in on:
        ids |= {(gmid(e), og(v, 'fileid', v)) for v in (gfid(e), *gmap(e, 'variants').values())}
    sizes = gd(read_json_dict(Path(ga(ctx, 'mo2') or '', 'modops/renewal-scan-state.json')), 'sizes')
    return [{'size_bytes': sizes.get(f'{gmid(r)}:{gfid(r)}'), **gd(known, (gmid(r), gfid(r))), **{k: v for k, v in r.items() if v}, 'needed_by': cv(users,
    gnm(r))} for r in rows if not cat or r.get('kind', 'nexus') != 'nexus' or ((gmid(r), r['fileid']) if r.get('pending') and gfid(r) else gmid(r)) in ids]
def write_page_with_state(ctx, required, *, arrived=(), optional=None, compat=None, pins=None):
    state = save_state((downloads := dl_p(ctx)), optional_4k=None if optional is None else list(optional), compat_candidates=compat, needs_fomod_pin=pins)
    roots = lflt(None, (ga(ctx, 'download_cache'), downloads))
    extra = [e for k in OPTIONAL_LISTS for e in gseq(state, k) if is_dict(e)]
    patches = list(gseq(state, 'compat_candidates'))
    cat_doc = read_json_dict(ga(ctx, 'catalogue') or '')
    if (cat_rows := lflt(is_dict, gt(cat_doc, 'entries'))):
        if nis((cur_size := ga(ctx, 'size')), int):
            try:
                cur_size = __import__('modops_size').selected_size(ctx, cat_doc)
            except Exception:
                cur_size = None

        def _active_at_size(e):
            return False if not gt1(e, 'enabled') or e.get('keep_disabled') or e.get('profile_disabled') else not (isinstance(cur_size, int) and gt_i(e,
    'tier') and vgt(e, 'tier', cur_size))
        on_rows = lflt(_active_at_size, cat_rows)
        off_rows = [e for e in cat_rows if not _active_at_size(e)]

        def _mids_of(rs):
            return {m for e in rs if _exact_id((m := gmid(e)))}
        on_mids = _mids_of(on_rows)
        on_names = {gcf(e, 'name') for e in on_rows}
        off_mids = _mids_of(off_rows) - on_mids
        off_pairs = {(m, f) for e in off_rows if _exact_id((m := gmid(e))) and _exact_id((f := gfid(e)))}
        off_names = {gcf(e, 'name') for e in off_rows} - on_names
        import modops_sources as _src
        blocked = _src.blocked_fn()

        def _keep_extra(e):
            if _src._NON_MOD.search(gs_o(e, 'name')) or blocked(e):
                return False
            mid, fid = gg(e, 'modid fileid')
            return not (mid in off_mids or (mid, fid) in off_pairs or (e.get('old_fileid') and (mid, e['old_fileid']) in off_pairs) or (geq(e, 'kind',
    'renewal') and gcf(e, 'replaces') in off_names))
        extra = lflt(_keep_extra, extra)

        def _keep_patch(c):
            mid = c.get('nexus_modid')
            return not (mid in off_mids or blocked({'modid': mid, 'name': gs_o(c, 'file_name')}) or (geq(c, 'status', 'MASTERLIST_URL_ONLY') and mid
    in on_mids and ng(c, 'patch_plugins') and ng(c, 'patch_files')))
        patches = lflt(_keep_patch, patches)
    inst_have = _installed_files(ctx) if (extra or patches) and ga(ctx, 'mo2') and ga(ctx, 'profile_dir') else set()
    cached = read_json_dict(downloads / '.modops-nexus-cache.json')
    disk_have = {(vi(m, 'modId'), vi(m, 'fileId')) for k, r in cached.items() if og(r, 'matches') and isf(k.rsplit('|', 2)[0]) for m in r['matches']}
    have = inst_have | disk_have
    extra = [e for e in extra if ((gmid(e), gfid(e)) not in disk_have if geq(e, 'kind', 'reinstall') else (gmid(e), gfid(e)) not in have)]
    patches = [c for c in patches if gg(c, 'nexus_modid file_id') not in have]
    try:
        write_owner_page((page := (downloads / OWNER_CLICK_PAGE)), required=_wanted(ctx, required), optional_4k=extra, compat_candidates=patches,
    needs_fomod_pin=gseq(state, 'needs_fomod_pin'), cache_roots=roots, arrived=set(arrived), cache_groups=_QT998, lang=getattr(ctx, 'lang', 'zh'))
    except ValueError as exc:
        raise _mod_ModopsError(str(exc)) from exc
    for old in (p for d in (downloads, Path(ga(ctx, 'mo2') or downloads, 'modops')) for ext in _QT999 for p in d.glob(f'modops-nexus-*.{ext}') if p != page):
        try:
            old.unlink()
        except OSError:
            continue
    return page
def _nx_want_hit(f, want, in_dl):
    return True if not f.suffix else (True) if ((m := modops._arc_modid(f, strict=True)) and int(m) in want) else (bool(in_dl and want & smap(int, re.findall(r"(?:^|[\s-])([1-9]\d{0,6})[\s-](?=v?\d)", f.stem, re.I))))
def arrived(ctx, want=(), *, online=True):  # {(modid, fileid): path} of wanted pages' files, browser downloads use MD5
    if not ga(ctx, "downloads"): return {}
    want = set(filter(is_int, (*want, *(gmid(r) for k in OPTIONAL_LISTS for r in gseq(load_state(ctx.downloads), k)))))
    dl_root = pres(ctx.downloads)
    cache = read_json_dict(path := dl_p(ctx, ".modops-nexus-cache.json"))
    found = {}
    meta_hits = {}
    for f in modops._nexus_watch_files(ctx) if want else ():
        try:
            if not (isf(f) and modops._archive_ext(f)): continue
            if isf(meta := sfx_p(f, ".meta")):
                mt = rtext(meta, "utf-8-sig")
                mid, fid = (vi(m, 1) if (m := _rsearch('^%s=([1-9]\\d*)' % k, mt, _RM)) else 0 for k in _QT0)
                if mid and fid:
                    if mid in want: meta_hits[(mid, fid)] = f
                    continue
            if not _nx_want_hit(f, want, f.parent.resolve() == dl_root): continue
            st = f.stat()
            row = cache.setdefault('{}|{}|{}'.format(f, st.st_size, st.st_mtime_ns), {"md5": None, "matches": None})
            found[f] = row
            row["md5"] = row["md5"] or modops.md5(f)
        except OSError: continue
    new = sorted({
        r["md5"] for r in found.values()
        if gno(r, "matches") or nv(r, "matches") and time.time() - g0(r, "checked") > 3600
    }) if online else []
    for i in range(0, len(new), 12):
        try: hits = modops.nexus_hash_batch(new[i:i + 12])
        except _mod_ModopsError as exc:
            import modops_nexus_api as nx
            if "rate limited" in cf(exc) and (sec := nx.read_credential()) is not None:
                with sec:
                    br = nx.Breaker(cap=max(nx.MAX_KEYED_CALLS, len(new) + 10))
                    mc = nx.MetaCache(m2(ctx, 'modops/nexus-meta.json') if ga(ctx, "mo2") else None)
                    for d in new[i:]:
                        if not br.allow(): break
                        try: rows = nx.md5_search(d, secret=sec, breaker=br, cache=mc)
                        except nx.NexusApiError: break
                        for r in found.values():
                            if veq(r, "md5", d): r.update({"matches": rows, "checked": time.time()})
            break
        for r in found.values(): r.update({"matches": hits[r["md5"]], "checked": time.time()} if vin(r, "md5", hits) else {})
    if new: modops.write_json(path, cache)
    return {**meta_hits, **{(vi(m, "modId"), vi(m, "fileId")): f for f, r in found.items() for m in gseq(r, "matches")}}
def publish_optional(ctx, group, rows, output=None, save=True):  # on the one owner page; an explicit output gets its own copy
    from modops_add import pending_nexus_click_entries
    kind = "optional" if group == "optional_4k" else group.removesuffix("s")
    for r in rows if save else ():
        if ng(r, "modid"): pfm('[plan] GitHub release to check by hand: {} {}', gnm(r), r.get('url'))
    if save: save_optional(ctx.downloads, group, rows)
    return write_owner_page(output, optional_4k=[{**r, "kind": kind} for r in rows if gmid(r)], lang=getattr(ctx, "lang",
        "zh"))["page"] if output else (str(write_page_with_state(ctx, pending_nexus_click_entries(dl_p(ctx, OWNER_CLICK_PAGE)))) if save else None)
