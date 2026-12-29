import collections, html, json, re, time
from pathlib import Path
import modops
from modops_shared import (
    REPO_ROOT, _E_KTV, arb_p, atomic_replace_bytes, cf, cfk, cfo, enc_u, g0, ga, gcf, gd, geq, gg, gin, gmap, gne,
    gno, gnum, gs_s, gseq, gstr, gt, gt1, gv, hash_file, is_dict, is_int, is_text, isd, isf, jn, lgt, load_consts,
    m2, mk, mp, ng, nis, nisd, nisf, nv, read_json, read_json_dict, read_json_or, rtext, sk, sub2, text_of, uniq,
    upd_k, vapp, veq, vget, vgt, vi, vin, vit, vnin, vs,
)
from collections import defaultdict as _dd
load_consts(globals(), "owner_click_c")
PAGE = read_json(REPO_ROOT / 'config/ready-messages.json')["page"]
CARDS = sub2(PAGE, "zh", "cards")
_VERIFIED = {}
_CLICK_JS = REPO_ROOT.joinpath("config", "owner-click.js").read_text("utf-8")
def _exact_id(value): return is_int(value) and value > 0
def _file_url(modid, fileid): return modops.nexus_link({"modid": modid, "fileid": fileid})
def _esc(value): return html.escape(str(value), quote=True)
def _text(value): return html.escape(html.unescape(str(value)), quote=False)  # Nexus names arrive entity-encoded (CC&#39;s)
def _meta(e):
    size = next((v for k in _QT4 if _exact_id(v := e.get(k))), None)
    return {"kind": e.get("kind") if gin(e, "kind", CARDS) else None, "size_bytes": size, "version": e.get("file_version") or e.get("version"),
        **{k: e.get(k) for k in _QT300}, "gain": gnum(e, "gain")}
def _a(url, text): return '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>'.format(_esc(url), _esc(text))
def _cache_index_map(roots):
    found = _dd(list)
    for root in map(Path, roots):
        if nisd(root): continue
        for fn, row in modops.cache_index(root).items():
            if is_text(fn) and is_dict(row) and geq(row, "kind", "nexus"):
                try: vapp(found, (vi(row, "modid"), vi(row, "fileid")), (root / Path(fn).name, row))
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
    return is_dict(item) and (item.get("enabled") is not False and item.get("profile_disabled") is not True and geq(item, "status",
            "PENDING_OWNER_CLICK") and geq(item, "file_check", "MATCH") and gne(item, "patch_check", "MISMATCH") and ng(item,
                    "needs_pin") and _exact_id(item.get("file_id")) and _exact_id(item.get("nexus_modid")))
def owner_click_plan(*, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=_QT3):
    cards = {}
    url_only = {}
    pins = {}
    for pin in needs_fomod_pin:
        if not (_exact_id(pin.get("modid")) and _exact_id(pin.get("fileid"))): raise ValueError("needs_fomod_pin row lacks exact modid/fileid")
        pins[pin["modid"], pin["fileid"]] = {"modid": pin["modid"], "name": text_of(pin.get("name"))}
    def wanted(rows): return [e for e in rows or () if is_dict(e) and e.get("enabled") is not False and e.get("profile_disabled") is not True]
    def take(group, e, mid, fid, name, patch_for):
        if not _exact_id(mid): raise ValueError(f"{group} download lacks modid: {name}")
        if not _exact_id(fid): return url_only.update({(mid, name): {"name": name, "modid": mid}})
        if group == "compat" and (mid, fid) in pins: return
        meta = _meta(e)
        file = str(e.get("archive") or e.get("file_name") or "")
        row = cards.setdefault((mid, fid),
                mk('modid fileid mod_name file_name url group patch_for entry meta', mid, fid, name, file, _file_url(mid, fid), group, [], e, meta))
        upd_k(row, 'file_name patch_for meta', row["file_name"] or file, uniq([*row["patch_for"],
            *([patch_for] if is_text(patch_for) else patch_for or ())]), {**meta, **{k: v for k, v in vit(row, "meta") if v}})
    for e in wanted(required):
        _c0 = e.get
        if _c0("kind", "nexus") == "nexus": take("required", e, _c0("modid"), _c0("fileid"), text_of(_c0("name")), _c0("patch_for"))
    for e in wanted(compat_candidates):
        if gin(e, "status", _QT2) and _exact_id(e.get("nexus_modid")):
            lbl = (e.get("patch_plugins") or ([e["file_name"]] if e.get("file_name") else []) or [Path(p).name for p in gseq(e, "patch_files")] or [gstr(e,
                "trigger_plugin")])[0]
            take("compat", e, e["nexus_modid"], e["file_id"] if compat_download_ok(e) else None, str(lbl), e.get("patch_for"))
    for e in wanted(optional_4k): take("4k", e, e.get("modid"), e.get("fileid"), text_of(e.get("name")), e.get("patch_for"))
    index = _cache_index_map(cache_roots)
    done = {(int(a), int(b)) for a, b in arrived}
    open_ = [r for k, r in cards.items() if k not in done and not (vin(r, "group", cache_groups) and _verified_in_cache(index, k))]
    open_.sort(key=lambda r: (-(gnum(r["meta"], "gain")), int(gnum(r["entry"], "priority")), cfk(r, "mod_name"), r["fileid"]))
    def by_name(rows): return sk(rows.values(), lambda r: (cfk(r, "name"), r["modid"]))
    return mk('groups url_only needs_fomod_pin overall', {g: [r for r in open_ if veq(r, "group", g)] for g in _QT996}, by_name(url_only),
            by_name(pins), {"total": sum(veq(r, "group", "required") for r in cards.values())})
def _mb(size): return '{:,.1f} GB'.format(size / 2**30) if size >= 2**30 else '{:,.1f} MB'.format(size / 2**20)
def _names(t, names): return t["comma"].join(t["name"].format(_text(n)) for n in names[:3]) + (t["more"].format(len(names)) if lgt(names, 3) else "")
def _card(t, row):
    g, meta = gv(row, 'group meta')
    entry = gmap(row, "entry")
    pairs = row["patch_for"]
    kind = meta.get("kind") or "optional" if g == "4k" else g
    zh = t is PAGE["zh"]
    reason = meta.get("purpose") if zh or gs_s(meta, "purpose").isascii() else None
    does = reason or meta.get("replaces") and t["replaces"].format(t["name"].format(meta["replaces"])) or meta.get("purpose_zh" if zh else "why")
    why = [t["match"].format(t["and"].join(t["name"].format(_text(p)) for p in pairs[:3]))] if lgt(pairs,
            1) else [t["patch"].format(_names(t, pairs))] if pairs else [_text(does)] if does else []
    if entry.get("needed_by"): why.append(t["needed"].format(_names(t, entry["needed_by"])))
    size = meta.get("size_bytes")
    file = t["file"].format(_text(row["file_name"] or row["mod_name"]), _text(meta.get("version") or t["no_version"]), t["size"].format(_mb(size)) if size else t["no_size"])
    return ('<li data-group="{}"{}>{} <button class="unmark" type="button">{}</button><div>{}</div><div>{}</div><div>{}</div></li>'.format(g,
            (f' data-kind="{kind}"' if g == "4k" and kind != "optional" else ""), _a(row["url"],
                    t["get"].format(html.unescape(vs(row, "mod_name")))), t["unmark"], file, t["purpose"].format(t["semi"].join(why) or sub2(t["cards"],
                            kind, 1)), t["without"].format(sub2(t["cards"], kind, 2))))
def _total(t, rows):
    sizes = [vget(r, "meta", "size_bytes") for r in rows]
    return t["files"].format(len(rows)) + (t["sum"].format(_mb(sum(filter(None, sizes)))) if any(sizes) else "") + (t["unknown"].format(n) if (n := sizes.count(None)) else "")
def render_owner_download_html(plan, lang="zh"):
    t = PAGE[lang]
    groups = plan["groups"]
    pins = {r["modid"] for r in plan["needs_fomod_pin"]}
    todo = groups["required"] + groups["compat"]
    optional = groups["4k"]
    def card(row): return _card(t, row)
    out = ['<!doctype html>', f'<html lang="{t["html"]}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="refresh" content="30">' * (max(sub2(plan, "overall", "total"), len(todo)) > 25), f'<title>{t["title"]}</title>', _STYLE,
            f'<h1>{t["title"]}</h1>',
           '<p>{}{}{}</p>'.format(t["todo"].format(_total(t, todo)) if todo else t["nothing"],
                   t["optional"].format(_total(t, optional)) if optional else "", t["time"].format(time.strftime("%m/%d %H:%M")))]
    if todo or optional:
        out.append(f'<p>{t["steps"]}</p>')
        out.append(
            '<div id="dbw-bar"><span id="dbw-prog" role="status" data-text="{}"></span> <input id="dbw-q" type="search" '
                'placeholder="{}..." aria-label="{}"> <label><input id="dbw-hide" type="checkbox"> {}</label> <button id="dbw-reset" '
                    'type="button">{}</button></div>'.format(t["clicked"], t["search"], t["search"], t["hide"], t["reset"]))
    for key in _QT1:
        if groups[key]: out += [f"<h2>{sub2(t, 'groups', key)}</h2>", '<ol class="cards">', *map(card, groups[key]), "</ol>"]
    if optional: out.append(f"<h2>{sub2(t, 'groups', '4k')}</h2>")
    for head in dict.fromkeys(sub2(t["cards"], r["meta"].get("kind") or "optional",
            0) for r in optional):  # the most valuable card decides which heading comes first
        if rows := [r for r in optional if sub2(t["cards"], vget(r, "meta", "kind") or "optional", 0) == head]: out += [f"<h3>{t['heading'].format(head,
                _total(t, rows))}</h3>", '<ol class="cards">', *map(card, rows), "</ol>"]
    wait = [t["options"].format(_names(t, [r["name"]])) for r in plan["needs_fomod_pin"]] + [t["no_file"].format(_names(t,
            [r["name"]])) for r in plan["url_only"] if vnin(r, "modid", pins)]
    if wait: out += [f"<h2>{t['wait']}</h2>", "<ul>", *(f"<li>{w}</li>" for w in wait), "</ul>"]
    out.append((f'<script id="dbw-click">{_CLICK_JS}</script>\n' if todo or optional else "") + '</html>')
    return jn(filter(None, out)) + "\n"
def write_owner_page(page, *, required=(), optional_4k=(), compat_candidates=(), needs_fomod_pin=(), cache_roots=(), arrived=(), cache_groups=_QT3, lang="zh"):
    page = Path(page)
    plan = owner_click_plan(required=required, optional_4k=optional_4k, compat_candidates=compat_candidates, needs_fomod_pin=needs_fomod_pin, cache_roots=cache_roots, arrived=arrived, cache_groups=cache_groups)
    arb_p(page, enc_u(render_owner_download_html(plan, lang)))
    plan["target"], plan["page"] = str(page.parent), str(page)
    if page.name == OWNER_CLICK_PAGE:  # the state file is the record; the page only shows it
        save_state(page.parent,
                required=[{"name": r["mod_name"], "kind": "nexus", "modid": r["modid"], "fileid": r["fileid"], "archive": r["file_name"],
                        "patch_for": r["patch_for"], **{k: v for k, v in vit(r, "meta") if v and k in _QT997}} for r in sub2(plan, "groups", "required")])
    return plan
def load_state(downloads):  # a locked file is not an empty one
    try: data = modops._retry_locked(lambda: read_json(Path(downloads, OWNER_CLICK_STATE)))
    except (FileNotFoundError, ValueError): return {}
    return data if is_dict(data) else {}
def save_state(downloads, **changes):
    changes = {k: [{ck: i.get(ck) for ck in _COMPAT_KEYS} for i in v if is_dict(i) and i.get("enabled") is not False
            and i.get("profile_disabled") is not True] if k == "compat_candidates" else v for k, v in changes.items() if v is not None}
    try:
        state = {**load_state(downloads), **changes}
        state.pop("tier_expansions", None)
        arb_p(Path(downloads, OWNER_CLICK_STATE), enc_u(json.dumps(state, indent=1, sort_keys=True) + "\n"))
    except OSError: return changes
    return state
def save_optional(downloads, group, rows):  # GitHub-only rows need no click
    kind = "optional" if group == "optional_4k" else group.removesuffix("s")
    return save_state(downloads, **{group: [{"kind": kind, **r} for r in rows if _exact_id(r.get("modid"))]})
def _installed_files(ctx):  # (modid, fileid) of enabled mods: MO2's meta.ini first, else our receipt
    from modops_vfs_engine import ordered_mods
    found = set()
    mods = mp(ctx)
    for name in ordered_mods(ctx.profile_dir):
        try: ini = rtext(mods / name / "meta.ini", "utf-8-sig")
        except OSError: ini = ""
        ids = {**(read_json_dict(mods / name / ".modops-install.json")), **{k.lower(): int(v) for k, v in _QR102.findall(ini)[::-1] if int(v)}}
        if is_int(mid := ids.get("modid")) and mid > 0 and is_int(fid := ids.get("fileid")) and fid > 0: found.add((mid, fid))
    return found
def _wanted(ctx, rows):  # the catalogue decides what is still wanted, how big it is and who needs it
    cat = [e for e in gt(read_json_dict(ga(ctx, "catalogue") or ""), "entries") if is_dict(e)]
    on = [e for e in cat if gt1(e, "enabled") and ng(e, "keep_disabled") and ng(e, "profile_disabled")]
    users = _dd(list)
    for e in on:
        for name in gseq(e, "requires"): vapp(users, cf(name), e["name"])
    known = {(e.get("modid"), e.get("fileid")): e for e in on}
    ids = {e.get("modid") for e in on}
    for e in on: ids |= {(e.get("modid"), v.get("fileid") if is_dict(v) else v) for v in (e.get("fileid"), *(gmap(e,
        "variants")).values())}  # a remembered card needs its exact file; this run's own list may be ahead of the catalogue
    sizes = gd(read_json_dict(Path(ga(ctx, "mo2") or "", 'modops/renewal-scan-state.json')), "sizes")
    return [{"size_bytes": sizes.get(f"{r.get('modid')}:{r.get('fileid')}"), **gd(known, (r.get("modid"), r.get("fileid"))), **{k: v for k,
            v in r.items() if v}, "needed_by": users[cf(r.get("name"))]} for r in rows if not cat or r.get("kind",
                    "nexus") != "nexus" or ((r.get("modid"), r["fileid"]) if r.get("pending") and r.get("fileid") else r.get("modid")) in ids]
def write_page_with_state(ctx, required, *, arrived=(), optional=None, compat=None, pins=None):
    state = save_state(downloads := Path(ctx.downloads), optional_4k=None if optional is None else list(optional), compat_candidates=compat, needs_fomod_pin=pins)
    roots = [p for p in (ga(ctx, "download_cache"), downloads) if p]
    extra = [e for k in OPTIONAL_LISTS for e in gseq(state, k) if is_dict(e)]
    patches = list(gseq(state, "compat_candidates"))
    cat_doc = read_json_dict(ga(ctx, "catalogue") or "")
    if (cat_rows := [e for e in gt(cat_doc, "entries") if is_dict(e)]):
        cur_size = ga(ctx, "size")
        if nis(cur_size, int):
            try: cur_size = __import__("modops_size").selected_size(ctx, cat_doc)
            except Exception: cur_size = None
        def _active_at_size(e):
            return False if not gt1(e, "enabled") or e.get("keep_disabled") or e.get("profile_disabled") else not (isinstance(cur_size,
                int) and isinstance(e.get("tier"), int) and vgt(e, "tier", cur_size))
        on_rows = [e for e in cat_rows if _active_at_size(e)]
        on_mids = {e.get("modid") for e in on_rows if _exact_id(e.get("modid"))}
        on_names = {gcf(e, "name") for e in on_rows}
        off_rows = [e for e in cat_rows if not _active_at_size(e)]
        off_mids = {e.get("modid") for e in off_rows if _exact_id(e.get("modid"))} - on_mids
        off_pairs = {(e.get("modid"), e.get("fileid")) for e in off_rows if _exact_id(e.get("modid")) and _exact_id(e.get("fileid"))}
        off_names = {gcf(e, "name") for e in off_rows} - on_names
        import modops_sources as _src
        blocked = _src.blocked_fn()
        def _keep_extra(e):
            if _src._NON_MOD.search(text_of(e.get("name"))) or blocked(e): return False
            mid, fid = gg(e, 'modid fileid')
            if mid in off_mids or (mid, fid) in off_pairs: return False
            return False if e.get("old_fileid") and (mid,
                e.get("old_fileid")) in off_pairs else (False if geq(e, "kind", "renewal") and gcf(e, "replaces") in off_names else True)
        extra = [e for e in extra if _keep_extra(e)]
        def _keep_patch(c):
            mid = c.get("nexus_modid")
            return (False) if (mid in off_mids or blocked({"modid": mid, "name": text_of(c.get("file_name"))})) else (False if geq(c, "status", "MASTERLIST_URL_ONLY") and mid in on_mids and ng(c, "patch_plugins") and ng(c, "patch_files") else True)
        patches = [c for c in patches if _keep_patch(c)]
    inst_have = _installed_files(ctx) if (extra or patches) and ga(ctx, "mo2") and ga(ctx, "profile_dir") else set()
    cached = read_json_dict(downloads / ".modops-nexus-cache.json")  # files already on disk are used, never asked for again
    disk_have = {(vi(m, "modId"), vi(m, "fileId")) for k, r in cached.items() if is_dict(r) and r.get("matches") and isf(k.rsplit("|",
        2)[0]) for m in r["matches"]}
    have = inst_have | disk_have
    extra = [e for e in extra if ((e.get("modid"), e.get("fileid")) not in disk_have if geq(e, "kind", "reinstall") else (e.get("modid"),
            e.get("fileid")) not in have)]
    patches = [c for c in patches if (c.get("nexus_modid"), c.get("file_id")) not in have]
    try: write_owner_page(page := downloads / OWNER_CLICK_PAGE, required=_wanted(ctx, required), optional_4k=extra, compat_candidates=patches,
        needs_fomod_pin=gseq(state, "needs_fomod_pin"), cache_roots=roots, arrived=set(arrived), cache_groups=_QT998, lang=getattr(ctx, "lang",
        "zh"))
    except ValueError as exc: raise modops.ModopsError(str(exc)) from exc
    for old in (p for d in (downloads, Path(ga(ctx, "mo2") or downloads, "modops")) for ext in _QT999 for p in d.glob(f"modops-nexus-*.{ext}") if p != page):
        try: old.unlink()  # one current page: older lists only mislead
        except OSError: continue
    return page
def _nx_want_hit(f, want, in_dl):
    if not f.suffix: return True
    return (True) if ((m := modops._arc_modid(f, strict=True)) and int(m) in want) else (bool(in_dl and want & {int(n) for n in re.findall(r"(?:^|[\s-])([1-9]\d{0,6})[\s-](?=v?\d)", f.stem, re.I)}))
def arrived(ctx, want=(), *, online=True):  # {(modid, fileid): path} of wanted pages' files, browser downloads use MD5
    if not ga(ctx, "downloads"): return {}
    want = {m for m in (*want, *(r.get("modid") for k in OPTIONAL_LISTS for r in gseq(load_state(ctx.downloads), k))) if is_int(m)}
    dl_root = Path(ctx.downloads).resolve()
    cache = read_json_dict(path := Path(ctx.downloads, ".modops-nexus-cache.json"))
    found = {}
    meta_hits = {}
    for f in modops._nexus_watch_files(ctx) if want else ():
        try:
            if not (isf(f) and modops._archive_ext(f)): continue
            if isf(meta := f.with_name(f.name + ".meta")):
                mt = rtext(meta, "utf-8-sig")
                mid, fid = (vi(m, 1) if (m := re.search(rf"^{k}=([1-9]\d*)", mt, re.M)) else 0 for k in _QT0)
                if mid and fid:
                    if mid in want: meta_hits[(mid, fid)] = f
                    continue
            if not _nx_want_hit(f, want, f.parent.resolve() == dl_root): continue
            st = f.stat()
            row = cache.setdefault('{}|{}|{}'.format(f, st.st_size, st.st_mtime_ns), {"md5": None, "matches": None})
            found[f], row["md5"] = row, row["md5"] or modops.md5(f)
        except OSError: continue
    new = sorted({
        r["md5"] for r in found.values()
        if gno(r, "matches") or nv(r, "matches") and time.time() - g0(r, "checked") > 3600
    }) if online else []
    for i in range(0, len(new), 12):
        try: hits = modops.nexus_hash_batch(new[i:i + 12])
        except modops.ModopsError as exc:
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
        if ng(r, "modid"): print('[plan] GitHub release to check by hand: {} {}'.format(r.get('name'), r.get('url')))
    if save: save_optional(ctx.downloads, group, rows)
    return write_owner_page(output, optional_4k=[{**r, "kind": kind} for r in rows if r.get("modid")], lang=getattr(ctx, "lang",
        "zh"))["page"] if output else (str(write_page_with_state(ctx, pending_nexus_click_entries(Path(ctx.downloads, OWNER_CLICK_PAGE)))) if save else None)
