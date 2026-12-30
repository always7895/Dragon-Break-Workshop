import lzma
import modops_contracts_leaf as cc
from modops_size import load_order_master_digest
import modops_translate as tr
from modops_translate import FILL_MOD as _FM
from modops_shared import use_shared
use_shared(globals(), 'finalscan_c')
from modops_contracts_leaf import missing_glyphs as _con_missing_glyphs
from modops_translate import (
    _ASSET_TEXT as _tra__ASSET_TEXT, _CS_EN as _tra__CS_EN, _CS_ZHTW as _tra__CS_ZHTW, _INI_PAIR as _tra__INI_PAIR, _archives as _tra__archives, _decode_data as _tra__decode_data, _decode_utf8 as _tra__decode_utf8, _load_json_dups as _tra__load_json_dups, _parse_translation_txt_data as _tra__parse_translation_txt_data, _pex_string_table as _tra__pex_string_table, _stem as _tra__stem, _translation_txt_pairs as _tra__translation_txt_pairs, _txt_lines as _tra__txt_lines, decode_text as _tra_decode_text, is_translation_key as _tra_is_translation_key, iter_skse_tween_values as _tra_iter_skse_tween_values, keep_source_reason as _tra_keep_source_reason, mcm_display_strings as _tra_mcm_display_strings, owner_terms as _tra_owner_terms, skse_ui_pattern as _tra_skse_ui_pattern, strings_kind as _tra_strings_kind, translation_source as _tra_translation_source,
)
SCHEMA = "modops.finalscan.v1"
LEAK_CODES = _QT11
def script_leak_gate(counts):
    for key, code in LEAK_CODES:
        ban(n := g0(counts, key), '{}: {} winning strings leak'.format(code, n), RuntimeError)
_READ_ERRORS = (OSError, ValueError, _SE)
_DECODE_ERRORS = (ValueError, _SE, _zerr, lzma.LZMAError)
_FE = (OSError, *_DECODE_ERRORS)
_PEXT = (".html", ".htm", ".js", ".json")
_GP_TPL = _jl(
    '["MOJIBAKE_LEFT: %s corrupted/mojibake strings left","TAIWAN_TERM_DRIFT: %s non-unified strings left",'
    '"HALF_S2T_LEFT: %s half-converted strings left","EU_LATIN_LEFT: %s European diacritic strings left",'
    '"PRISMA_TOFU_GLYPH: %s PrismaUI CHT glyph miss(es)","PRISMA_ENGLISH_LEAK: %s untranslated PrismaUI string(s)"]'
)
def _attr(obj, name): return ga(obj, name) or {}
def _whole_swf(ok):
    chk(ok, "truncated SWF")
def _swf_fonts(data):
    _whole_swf(lge(data, 8))
    if (_v1 := data[:3]) in {b"CWS", b"CFX"}: data = data[:8] + zlib.decompress(data[8:])
    elif _v1 == b"ZWS":
        _whole_swf(lge(data, 17))
        data = data[:8] + lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(data[12:17] + b"\xff" * 8 + data[17:])  # unknown size: accepts streams with or without an end marker
    else: ban(_v1 not in {b"FWS", b"GFX"}, "not a SWF file")
    _whole_swf(lge(data, 9) and lge(data, u32(data, 4)))
    pos = 12 + (5 + 4 * (data[8] >> 3) + 7) // 8
    out = []
    while lge(data, pos + 2):
        code, length = divmod(u16(data, pos), 64)
        pos += 2
        if length == 0x3F:
            _whole_swf(lge(data, pos + 4))
            length = u32(data, pos)
            pos += 4
        _whole_swf(lge(data, (tag_end := pos + length)))
        if code in _QT100:
            _whole_swf(length >= 5 and (at := pos + 5 + data[pos + 4]) + 2 <= tag_end)
            if (n := u16(data, at)):
                wide_code = data[pos + 2] & 0x04 or code == 75
                off_w = 4 if (wide_off := data[pos + 2] & 0x08) else 2
                _whole_swf((off_pos := at + 2 + n * off_w) + off_w <= tag_end)
                _whole_swf(off_pos + off_w <= (codes := at + 2 + _up("<I" if wide_off else "<H", data,
                        off_pos)[0]) <= tag_end - n * (2 if wide_code else 1))
                ap(out, dec_r(data[pos + 5:at].rstrip(b"\0")), smap(chr, _up('<{}{}'.format(n, 'H' if wide_code else 'B'), data, codes)))
        if code == 0: return out
        pos = tag_end
    raise ValueError("truncated SWF")
def _swf_glyphs(data): return set().union(*(g for _, g in _swf_fonts(data)))
_TTF_CACHE = {}
def _ttf_glyphs(data):
    out = set()
    def b2(o): return _up(">H", data, o)[0]
    def b4(o): return _up(">I", data, o)[0]
    if data[:4] == b"ttcf":
        ban(llt(data, 12) or not (n := b4(8)) or llt(data, 12 + 4 * n), "corrupt ttc")
        heads = _up('>%sI' % n, data, 12)
    else: heads = (0,)
    seen = False
    for h in heads:
        if h + 12 > len(data): continue
        if (base := {data[h + 12 + 16 * i:h + 16 + 16 * i]: b4(h + 20 + 16 * i)
                for i in range(b2(h + 4)) if h + 24 + 16 * i <= len(data)}.get(b"cmap")) is None: continue
        seen = True
        for i in range(b2(base + 2)):
            pid, eid, off = _up(">HHI", data, base + 4 + 8 * i)
            if pid != 0 and (pid, eid) not in _QT10: continue
            if (fmt := b2(sub := base + off)) == 4:
                n = b2(sub + 6) // 2
                out.update(chr(c) for s, e in zip(_up('>%sH' % n, data, sub + 16 + 2 * n), _up('>%sH' % n, data, sub + 14)) for c in range(s, min(e,
                        65534) + 1))
            elif fmt == 12:
                for g in range(b4(sub + 12)):
                    s, e = _up(">2I", data, sub + 16 + 12 * g)
                    out.update(map(chr, range(s, min(e, 0x10FFFF) + 1)))
    ban(not seen, b"cmap", KeyError)
    return out
def _cached_ttf(p):
    try:
        key = (str(p), (st := p.stat()).st_mtime_ns, st.st_size)
        if (g := _TTF_CACHE.get(key)) is None: g = _TTF_CACHE[key] = _ttf_glyphs(p.read_bytes())
        return g
    except (OSError, KeyError, _SE, IndexError, ValueError): return
def _vfs_bytes(sc, rel, *, include_game_bsa=True, cache=None):
    if (w := _attr(sc, "winners").get(rel.casefold())) is not None: return w[1].read_bytes()
    ctx = sc.ctx
    if (hit := nx((folder / rel for folder in reversed(([gm(ctx, "Data")] if ga(ctx, "game") else [])
            + [mp(ctx, m) for m in sc.enabled] + [m2(ctx, "overwrite")]) if isf(folder / rel)))) is not None: return hit.read_bytes()
    cache = nn(cache, {})
    if (loaded := _attr(sc, "runtime").get("loaded_archives")):
        bsas = [vp(a, "path") for a in reversed(loaded) if og(a, "path") and include_game_bsa or gne(a, "mod", tr.GAME_LABEL)]
    else:
        seen = set()
        bsas = []
        for folder in [mp(ctx, m) for m in reversed(sc.enabled)] + ([data_dir] if (data_dir := gm(ctx, "Data") if include_game_bsa and ga(ctx,
                "game") else None) else []):
            for bsa in [folder / "Skyrim - Interface.bsa"] if folder == data_dir else (sorted(folder.glob("*.bsa")) if isd(folder) else ()):
                if isf(bsa) and (bk := ncf(bsa)) not in seen:
                    seen.add(bk)
                    bsas.append(bsa)
    for bsa in bsas:
        if nisf(bsa): continue
        if (inv := cache.get(bsa)) is None:
            try: inv = cache[bsa] = by_cfn(_tra__archives.bsa_inventory(bsa))
            except _READ_ERRORS: inv = cache[bsa] = {}
        if (ent := inv.get(rel.casefold())) is not None:
            size, flags = gv(ent, 'length flags')
            with bsa.open("rb") as h:
                return _tra__archives._member(
                    h, ent["offset"], size & 0x3fffffff, fsz(bsa),
                    (bool(flags & 4) ^ bool(size & 0x40000000)), bsa=True, embedded=bool(flags & 0x100), version=ent["version"],
                )
    return
def extract_profile_font_glyphs(sc):
    if ga(sc, "ctx") is None: return
    bc = {}
    ctx = sc.ctx
    def loose(rel): return _vfs_bytes(sc, rel, include_game_bsa=False, cache=bc)
    try: cfg_raw = loose("interface/fontconfig.txt")
    except _FE as exc: raise ValueError('interface/fontconfig.txt: unreadable (%s)' % ename(exc)) from exc
    if cfg_raw is None: return
    sets = mk('ui book handwritten', set(), set(), set())
    declared = set()
    folders = [mp(ctx, m) for m in sc.enabled] + [m2(ctx, "overwrite")]
    def vfs_swf(rel, label=None):
        try: return _swf_glyphs(blob) if (blob := _vfs_bytes(sc, rel, cache=bc)) is not None else set()
        except (*_DECODE_ERRORS, IndexError) as exc: raise ValueError('{}: unreadable font SWF ({})'.format(label or rel, ename(exc))) from exc
    def ttf_sets(sub, pattern):
        found = {}
        for root in (f / sub for f in folders if isd(f / sub)): found.update((relp(p, root).casefold(), p) for p in root.glob(pattern))
        return [g for p in found.values() if (g := _cached_ttf(p))]
    for lib in _FONTLIB.findall(dec_sr(cfg_raw)):
        declared.add(kind := "handwritten" if "handwritten" in (rel := tr._resource_path(lib)) else "book" if "skyrimbooks" in rel else "ui")
        sets[kind] |= vfs_swf(rel, lib)
    if "book" not in declared: sets["book"] = set(sets["ui"])
    smf_en = False
    smf_pri = cs_lang = ""
    cs_cjk = set()
    try:
        if (ini := loose("skse/plugins/sksemenuframework.ini")) is not None:
            (cp := configparser.ConfigParser(interpolation=None, strict=True)).read_string(dec_s(ini))
            if fs_sec := nx((s for s in cp.sections() if cfeq(s, "fonts"))):
                smf_en, smf_pri = (scf(cp.get(fs_sec, key, fallback="")) for key in _QT9)
                smf_en = smf_en == "true"
    except (*_FE, configparser.Error): pass
    smf_ttf = set().union(*(g if smf_en else {c for c in g if ord(c) < 0x2E80 or 0xE000 <= ord(c) <= 0xF8FF} for g in ttf_sets("SKSE/Plugins/fonts",
            "*.ttf")))
    cs_en = set().union(*ttf_sets("Interface/CommunityShaders/Fonts", "**/*.ttf"))
    sets["smf"] = vfs_swf("interface/fonts_en.swf") | smf_ttf | (vfs_swf("interface/fonts_cn.swf") if smf_en and smf_pri == "futura condensed (cn)"
            else set())
    try:
        if (su := loose("skse/plugins/communityshaders/settingsuser.json")) is not None:
            cs_lang = gstr(gmap(_jloads(dec_s(su)), "General"), "Language")
    except (*_FE, AttributeError): pass
    cs_cjk = next((g for fn in _QT8 if (g := _cached_ttf(Path(env("WINDIR", r"C:\Windows"), "Fonts", fn)))), set()) if cs_lang == "zh_TW" else set()
    upd_k(sets, 'cs_en cs', cs_en, cs_en | cs_cjk)
    return {**sets, 'all': set().union(*sets.values()), 'declared': declared}
ALLOWLIST = REPO_ROOT / 'config/final-english-allowlist.json'
def load_allowlist(path=None):
    if nisf(path := Path(path) if path else ALLOWLIST): return ([], [])
    try: data = read_json(path)
    except _E_OV as exc: return [], ['allowlist {}: {}: {}'.format(path.name, ename(exc), exc)]
    entries = []
    problems = []
    for i, entry in enumerate(gl(data, "entries") if is_dict(data) else []):
        if ndict(entry) or not strip_s(gstr(entry, "reason")) or nany((gnin(entry, f, _QT101) for f in _MATCH_FIELDS)):
            problems.append('allowlist entry %s: needs a reason and a matcher field' % i)
        else: entries.append(entry)
    return entries, problems
def _allowed(gap, entries):
    g = {f: gcf(gap, f) for f in _MATCH_FIELDS[:-1]}
    return nx((e["reason"] for e in entries if (gin(e, "text", _QT971) or veq(e, "text",
            gap.get("text"))) and all(cf(e[f]) == g[f] for f in _MATCH_FIELDS[:-1] if gnin(e, f, _QT971))))
def _allowlist_matcher(entries):
    by_t = {}
    by_p = {}
    by_s = {}
    wild = []
    for e in entries:
        if e.get("text"): push(by_t, e["text"], e)
        elif e.get("plugin"): push(by_p, cf(e["plugin"]), e)
        elif e.get("surface"): push(by_s, cf(e["surface"]), e)
        else: wild.append(e)
    return lambda g: bool(c := (
        *gseq(by_t, g.get("text")), *gseq(by_p, gcf(g, "plugin")),
        *gseq(by_s, gcf(g, "surface")), *wild,
    )) and _allowed(g, c) is not None
def _original(sc, rel, fallback_rel=None):
    return next((hit for key in (rel, fallback_rel) if key for hit in reversed(gseq(sc.providers, key)) if vne(hit, 0, _FM)), _QT102)
def _src_mod(sc, rel, mod, fallback_rel=None): return mod if mod != _FM else _original(sc, rel, fallback_rel)[0] or mod
def _orig_prov(sc, rel, fallback_rel=None): return _original(sc, rel, fallback_rel)[1]
def _od(s, t): return is_text(s) and s != t and bool(hit := [r for r in _tra_owner_terms.load_rules() if r.matches(s)]) and (_tra_owner_terms.apply(s, t,
    hit) != t or bool(_tra_owner_terms.missing_forms(s, t, hit)))  # only matching rules act
def _unv_pair(vt, surf, key, src, text):
    return vt is not None and (src is None or (src != text and gne(gd(vt, surf), key, (src,
            text)) and not (tr.is_mojibake_text(src) and tr.repair_mojibake_text(src) == text)))
def _corrupt(raw, text): return _tra__decode_utf8(raw) is None and (tr._is_corrupted_string(raw) or tr._raw_untrusted(raw, text))
def _row(where, text, mod, surface, plugin, formid="-", drift=False, unv=False, rc=False, **extra):
    row = mkd('mod surface plugin text _owner_drift _unv_target', mod, surface, plugin, text, drift, unv)
    if rc: row["_raw_corrupt"] = True
    if extra: row.update(extra)
    if formid is not None: row["formid"] = formid
    return where, text, row
def _non_pairs(raw): return [ln for raw_ln in _tra__txt_lines(raw[2:].decode("utf-16-le")) if (ln := raw_ln.lstrip("\ufeff")) and not (ln.startswith("$")
        and "\t" in ln)]
def _vmad_leaks(vp, src_vp=None):
    import modops_vfs_engine as vfs
    vstrs = []
    try: vstrs = [_tra_decode_text(s[2]) for s in tr._vmad_spans(vp, all_strings=True)]
    except _E_VS: vstrs = _VMAD_RUN.findall(dec_r(vp)) or [_tra_decode_text(vp)]
    try:
        if tail := vp[vfs.parse_vmad(vp):]:
            src_tail = None
            if src_vp is not None:
                try: src_tail = src_vp[vfs.parse_vmad(src_vp):]
                except _E_VS: src_tail = None
            if src_tail is None or tail != src_tail:
                found = []
                i = 0
                while lge(tail, i + 2):
                    if 0 < (n := u16(tail, i)) <= len(tail) - i - 2:
                        try:
                            s = tail[i + 2:i + 2 + n].decode()
                            if s and all(ch.isprintable() or ch in "\r\n\t" for ch in s):
                                found.append(s)
                                i += 2 + n
                                continue
                        except UnicodeDecodeError: pass
                    i += 1
                vstrs.extend((found + _VMAD_RUN.findall(dec_r(tail))) or [dec_r(tail)])
    except _E_VS:
        if not vstrs: vstrs = [_tra_decode_text(vp)]
    return uniq(vstrs) or [""]
def _parent_nontext_ok(plugin, src_p, key, pcache):
    if (kind := gstr(sub2(plugin, 'record', 'rtypes'), key).encode('latin-1')) not in tr._PARENT_FORM_IDS:
        return False
    try:
        fm, _fr, _fl, frows = tr._winning_parent_index(plugin['path'], pcache)
        sm, _sr, _sl, srows = tr._winning_parent_index(src_p['path'], pcache)
        sraw = srows.get((kind, key))
        return (fraw := frows.get((kind, key))) is not None and sraw is not None and (tr._parent_semantic_record(fraw, kind, fm,
                lambda _p: b'') == tr._parent_semantic_record(sraw, kind, [*sm, src_p['name']] if llt(sm, 254) else sm, lambda _p: b''))
    except _E_OVSZ:
        return False
class _JObj(list): pass
def _json_str_leaves(obj):
    if is_text(obj): yield obj
    elif isinstance(obj, _T_DL):
        for v in obj.values() if is_dict(obj) else (v for _, v in obj) if isinstance(obj, _JObj) else obj: yield from _json_str_leaves(v)
def _check_fill_json(cur_raw, orig_raw, allow_key, *, cs_from_en=False, allow_orig_dups=False):
    def load(raw): return (_jloads(raw, object_pairs_hook=_JObj), ()) if allow_orig_dups else _tra__load_json_dups(raw)
    try: cur_doc, cur_dups = load(cur_raw)
    except ValueError: return (False, [])
    leaks = [s for _, v in cur_dups for s in _json_str_leaves(v)]
    try: orig_doc = None if orig_raw is None else load(orig_raw)[0]
    except ValueError: orig_doc = None
    if orig_doc is None: return False, list(_json_str_leaves(cur_doc)) + leaks
    bad = bool(cur_dups)
    cs_exp = {"language": "繁體中文", "locale": "zh_TW"}
    def leak(value):
        nonlocal bad
        bad = True
        leaks.extend(_json_str_leaves(value))
    def walk(a, b, pk="", in_list=False, frozen=False):
        nonlocal bad
        sub_f = frozen or (in_list and allow_key(pk, True))
        if type(a) is not type(b): leak(a)
        elif isinstance(a, (dict, _JObj)):
            rows, other = (x.items() if is_dict(x) else x for x in (a, b))
            if [k for k, _ in rows] == [k for k, _ in other]:
                for (k, v), (_, bv) in zip(rows, other): walk(v, bv, k, False, sub_f)
            else:
                bad = True
                bm = dict(other)
                for k, v in rows:
                    if k in bm: walk(v, bm[k], k, False, sub_f)
                    else: leak(v)
        elif is_list(a):
            if lne(a, len(b)): leak(a)
            else:
                for x, y in zip(a, b): walk(x, y, "" if in_list else pk, True, sub_f)
        elif is_text(a):
            if a != cs_exp[pk] if cs_from_en and not in_list and not frozen and pk in cs_exp else a != b and (frozen or not allow_key(pk, in_list)): leak(a)
        elif a != b: bad = True
    walk(cur_doc, orig_doc)
    return not bad, leaks
def _check_fill_ini(cur_raw, orig_raw, allow_key):
    cl = _tra__txt_lines(cur_raw)
    if orig_raw is None: return False, cl
    if lne(cl, len((ol := _tra__txt_lines(orig_raw)))): return False, excl(cl, set(ol))
    return not (leaks := [a for a, b in zip(cl, ol) if a != b and not ((ma := _tra__INI_PAIR.fullmatch(a)) and (mb := _tra__INI_PAIR.fullmatch(b))
        and veq(ma, 1, mb[1]) and ma[3][len(ma[3].rstrip(' \t')):] == mb[3][len(mb[3].rstrip(' \t')):] and allow_key(ma[2].rstrip(' \t'), False))]), leaks
def _desc_ini_values(sc):
    out = []
    for rel, (mod, path) in sitems(_attr(sc, "winners")):
        if rel.endswith("_desc.ini") and "/" not in rel:
            try:
                for r in tr.parse_desc_ini(_tra__decode_data(rbytes(path))):
                    if r.get("text"): out.append(_row('{} {} ({})'.format(rel, r['key'], mod), r["text"], mod, "desc_ini", rel, r["key"]))
            except (OSError, ValueError): pass
    return out
_PRISMA_RX = tuple(re.compile(p, re.I | re.S) for p in _jl(
    r'''["<(script|style)\\b[^>]*>.*?</\\1>",">([^<]{2,200})<",'''
    r'''"\\b(?:title|placeholder|aria-label)\\s*=\\s*([\"\u0027])((?:\\\\.|(?!\\1)[^\\\\]){2,160})\\1",'''
    r'''"\\b(?:label|title|text|placeholder|header|button|description)\\s*[:=]\\s*([\"\u0027`])((?:\\\\.|(?!\\1)[^\\\\]){2,160})\\1",'''
    r'''"<!--.*?-->","<script\\b[^>]*>(.*?)</script>",'''
    r'''"\"(?:\\\\.|[^\"\\\\\\n])*\"|\u0027(?:\\\\.|[^\u0027\\\\\\n])*\u0027|`(?:\\\\.|[^`\\\\])*`|/\\*.*?\\*/|//[^\\n]*",'''
    r'''"\\\\(?:u([0-9a-f]{4})|u\\{([0-9a-f]{1,5})\\}|(.))",'''
    r'''"(?:^|/)(?:zh[-_](?:tw|hant)(?:[-_][a-z]+)?|cht)(?:[./]|$)"]'''
))
_PRISMA_M = _jl(
    '{"skip":["package.json","manifest.json","tsconfig.json"],"en":["en.json","en-us.json","en_us.json"],'
    '"ld":["/locales/en/","/locales/en-us/","/locales/en_us/"],'
    '"esc":{"n":"\\n","r":"\\r","t":"\\t","b":"\\b","f":"\\f","\\\\":"\\\\","\\"":"\\"","\'":"\'","`":"`","/":"/"}}'
)
def _prisma_unesc(s):
    return _PRISMA_RX[7].sub(lambda m: chr(int(m[1] or m[2], 16)) if (m[1] or m[2]) else _PRISMA_M['esc'].get(m[3], m[3]), s) if '\\' in s else s
def _prisma_js(src):
    return [_prisma_unesc(m[2]) for m in _PRISMA_RX[3].finditer(_PRISMA_RX[6].sub(lambda m: m[0] if m[0][:1] in '"\'`' else ' ', src))]
def _fomod_auto_defaulted(sc):
    return [{'mod': m, 'groups': gs} for m in (ga(sc, "enabled") or ())
        if ga(sc, "ctx") and ga(sc.ctx, "mo2") and isf(rec := mp(sc.ctx, m, ".modops-install.json"))
        and (gs := gl(read_json_or(rec, {}), "auto_defaulted_groups"))]
def _scan_prisma_views(sc, font_glyphs):
    views = {}
    if ga(sc, "ctx") and ga(sc.ctx, "mo2"):
        for mod, root in (*((m, mp(sc.ctx, m)) for m in ga(sc, "enabled") or ()), ("(overwrite)", m2(sc.ctx, "overwrite"))):
            if isd(vdir := root / "PrismaUI/views"):
                views.update({slcf(relp(p, root)): (mod, p) for p in sorted(vdir.rglob("*")) if isf(p) and cf_end(p.name, _PEXT)})
    views.update({r: v for r, v in sitems(_attr(sc, "winners")) if wraps(r, "prismaui/views/", _PEXT)})
    en_leaks = []
    tofu = []
    all_g = og(font_glyphs, "all") or og(font_glyphs, "ui")
    for rel, (mod, path) in sitems(views):
        if rel.endswith(".json"):
            bn = rel.rsplit("/", 1)[-1]
            d = next((x for x in _PRISMA_M["ld"] if x in rel), "")
            ld = rel.split(d, 1)[0] + d if d else (rel.rsplit("/", 1)[0] + "/" if bn in _PRISMA_M["en"] else "")
            if bn in _PRISMA_M["skip"] or (ld and not _PRISMA_RX[8].search(rel[len(ld):])
                    and any(o.endswith(".json") and o.startswith(ld) and _PRISMA_RX[8].search(o[len(ld):]) for o in views)):
                continue
        try: raw = rtext_s(path)
        except OSError: continue
        txts = ([*_PRISMA_RX[1].findall((clean := _PRISMA_RX[0].sub(" ", (no_c := _PRISMA_RX[4].sub(" ", raw))))),
            *(_prisma_unesc(m[2]) for m in _PRISMA_RX[2].finditer(clean)),
            *(t for sb in _PRISMA_RX[5].findall(no_c) for t in _prisma_js(sb))] if rel.endswith(_PEXT[:2])
            else list(_json_str_leaves(try_or(lambda r=raw: _jloads(r), None, ValueError))) if rel.endswith(".json") else _prisma_js(raw))
        for t in uniq(s.strip() for s in txts if s.strip()):
            if tr.classify(t) in _QT1 and not _tra_keep_source_reason(t) and not _tra_is_translation_key(t):
                ap_d(en_leaks, "code mod file text", "PRISMA_ENGLISH_LEAK", mod, rel, t)
            if all_g is not None and (cjk := j0(c for c in t if 0x2E80 <= (cp := ord(c)) <= 0x9FFF
                    or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x323AF)) and (gone := _con_missing_glyphs(cjk, all_g)):
                ap_d(tofu, "code mod file missing text", "PRISMA_TOFU_GLYPH", mod, rel, j0(gone), t)
    return mk("files english_leaks tofu_glyphs", len(views), en_leaks, tofu)
@_tra_owner_terms.one_stat_per_run()
def verify_final_winners(ctx, *, allowlist_path=None, scan=None, language='english', sample_limit=40, simplified_only=None, glyphs=None, gate_eu_latin=False):
    dictionary = learned if (learned := (pf(ctx, 'modops-translate-dictionary.json') if ga(ctx, 'profile_dir')
            else None)) is not None and isf(learned) else tr.ROOT / 'config/cht-dictionary.json'
    sc = scan if scan is not None else tr._scan_with_prior_fill(ctx, dictionary)[0]
    (entries, allow_problems), ucfg = (load_allowlist(allowlist_path), tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules))
    listed = _allowlist_matcher(entries)
    left = []
    kept = allowed = 0
    vt = ga(sc, 'validated_targets')
    vt_auto = False
    parsed = getattr(sc, 'parsed', ())
    winners = _attr(sc, 'winners')
    fill_archives = [a for a in gseq(_attr(sc, 'runtime'), 'loaded_archives') if is_dict(a) and geq(a, 'mod', _FM)]
    if vt is None and ga(ctx, 'mo2') is not None and (fill_archives or any((geq(p, 'mod', _FM) for p in parsed)) or any((m == _FM for m,
            _ in winners.values()))):
        vt = tr._validated_installed_fill_targets(sc, {**tr._id_exact_entries((merged := tr.prior_dictionary(sc, tr.load_dictionary(dictionary))[0])),
                **tr._usable_fill_dictionary(sc, merged)[0]})
        vt_auto = True
    ow_m = {}
    rw_m = {}
    for plugin in parsed:
        ow_m.update(dict.fromkeys(sub2(plugin, 'record', 'records'), plugin))
    for plugin in parsed:
        for item in sub2(plugin, 'record', 'texts'):
            if ow_m.get((k := (item[0], item[1]))) is plugin:
                push(rw_m, k, item)
    fsp = _attr(sc, 'fill_source_positions')
    by_pos = {}
    seen_sids = set()
    pcache = {}
    src_vmad = {}
    checked = vt is not None

    def _sr(nm, sk):
        return 'strings/{}_english.{}'.format(_tra__stem(nm), sk).casefold()
    _as = (strings := []).append
    for key, (plugin, texts) in (final := {k: (p, gl(rw_m, k)) for k, p in ow_m.items() if k in rw_m or geq(p, 'mod', _FM)}).items():
        fid = '{}:{:06X}'.format(key[0], key[1])
        spos = fsp.get(key) if (is_fill := geq(plugin, 'mod', _FM)) else None
        rec = plugin['record']
        src_rec = (src_p := (plugin if spos is None else parsed[spos]))['record']
        smod = src_p.get('mod')
        is_parent_rec = is_fill and any(((gt, *key) in gmap(rec, 'parents') for gt in _QT5))

        def add(record, sub='', text='', surface='plugin_text', tag='', unv=True, drift=False, rc=False):
            _as(_row('{} {}{}'.format(plugin['name'], fid, tag), text, smod, surface, src_p['name'], fid, drift, unv, rc, record=record, subrecord=sub))

        def add_record():
            add(gs(src_rec['rtypes'], key))

        def add_vmad(leaks):
            for leak in leaks:
                add(vget(src_rec, 'rtypes', key, 'QUST'), 'VMAD', leak, 'vmad', ' VMAD')

        def differs(field):
            return g2(rec, field, key) != g2(src_rec, field, key)
        vps = gseq(gmap(rec, 'vmad_payloads'), key)
        if checked and is_fill and (spos is None):
            for vp in vps:
                add_vmad(_vmad_leaks(vp))
        if checked and spos is not None:
            if (by_rec := by_pos.get(spos)) is None:
                by_rec = by_pos[spos] = {}
                for it in src_rec['texts']:
                    push(by_rec, (it[0], it[1]), it)
            if (cfl(rec['masters'][:len((sm_p := [*map(cf, src_rec['masters']), cfn(src_p)]))]) != sm_p
                    or differs('nontext_digests')) and (not (is_parent_rec and _parent_nontext_ok(plugin, src_p, key, pcache))):
                add_record()
            if differs('vmad_digests'):
                if (sv_map := src_vmad.get((_c0 := src_p['path']))) is None:
                    sv_map = src_vmad[_c0] = gmap(tr.read_plugin_text(_c0, all_groups=True), 'vmad_payloads')
                svps = gseq(sv_map, key)
                add_vmad([s for i, vp in enumerate(vps) for s in _vmad_leaks(vp, svps[i] if lgt(svps, i) else None)] if vps else [''])
            elif differs('sub_counts'):
                add_record()
            have = {(s, n) for _, _, _, s, n, _ in texts}
            for _, _, rt, s, n, v in gseq(by_rec, key):
                if (s, n) not in have:
                    if is_int(v):
                        v = sc.strings.lookup(src_p['name'], v, sk, ow)[0] if (ow := _src_mod(sc, _sr(src_p['name'], (sk := _tra_strings_kind(rt, s))),
                        _FM)) != _FM else None
                    if v and (head := v.split(b'\x00', 1)[0]) and (not (rt == 'GMST' and _tra__ASSET_TEXT.search(head))):
                        add(rt, s, '', 'plugin_text', ' {}.{}'.format(rt, s))
        rec_changed = loc_any = False
        for origin, oid, rtype, sub, n, value in texts:
            srel = None
            raw = value
            field = (origin, oid, sub, n)
            tag = ' {}.{}'.format(rtype, sub)
            if is_int(value):
                seen_sids.add(((srel := _sr(plugin['name'], (sk_ := _tra_strings_kind(rtype, sub)))), value))
                raw = sc.strings.lookup(plugin['name'], value, sk_)[0]
            loc_fill = srel is not None and veq(winners.get(srel, (None,)), 0, _FM)
            if raw is None:
                if checked and srel and (is_fill or (loc_fill and tr._plugin_field_text(sc, src_p, field, original=True) is not None)):
                    add(rtype, sub, '', 'plugin_text', tag)
                continue
            text = _tra_decode_text(raw)
            filled = is_fill or loc_fill
            loc_any = loc_any or loc_fill
            src, oraw, _ = tr._plugin_field_text(sc, src_p, field, original=True, with_raw=True) if (fill_edit := (spos is not None or loc_fill)) else _QT4
            if fill_edit and (text != src or (oraw is not None and raw != oraw)):
                rec_changed = True
            laundered = bool(fill_edit and oraw is not None and (src == text) and tr._raw_untrusted(oraw, text))
            if not filled or (fill_edit and src == text and (not laundered)):
                if sub == 'VMAD' and (not raw or (not _tra_is_translation_key(text) and (tr._skip_vmad_modname(sc, smod, text) or tr._tab_stays(sc, plugin,
                        (origin, oid, n), text)))) or (rtype == 'GMST' and _tra__ASSET_TEXT.search(raw.split(b'\x00', 1)[0])):
                    continue
            surf, tgt_k = ('localized_strings', (srel, value)) if spos is None else ('plugin_text', field)
            unv = checked and filled and (not fill_edit or _unv_pair(vt, surf, tgt_k, src, text) or (laundered and g2(vt, surf, tgt_k) != (src, text)))
            add(rtype, sub, text, 'vmad' if sub == 'VMAD' else 'plugin_text', tag, unv, fill_edit and _od(src, text), _corrupt(raw, text) or laundered)
        if checked and spos is not None and (not (is_parent_rec or rec_changed or loc_any)):
            add_record()
    loc_stems = {stcf(p['name']) for p in parsed if g2(p, 'record', 'localized')}

    def _tbl(path, kind):
        try:
            return tr.parse_strings(path.read_bytes(), kind)
        except _READ_ERRORS:
            return

    def _rd_s(p):
        return try_or(lambda: dec_s(p.read_bytes()), None, _E_OU) if p is not None else None

    def _vals(rel_, p):
        try:
            return _tra_iter_skse_tween_values(rel_, p)
        except _E_OV:
            return _QT102
    files = []
    file_problems = []
    runtime_keys = set()
    tl_values = []
    mcm = []
    pex_vals = []
    skse_vals = []
    font_txts = None
    for rel, (mod, path) in sitems(winners):
        filled = mod == _FM
        op0 = _orig_prov(sc, rel) if filled else None
        if filled and wraps(rel, 'strings/', _QT3):
            kind = rel.rsplit('.', 1)[-1]
            src_mod = _src_mod(sc, rel, mod)
            m = _QR103.fullmatch(rel)
            cur_tbl = _tbl(path, kind)
            orig_tbl = _tbl(op0, kind) if (known := (m and vin(m, 1, loc_stems))) and cur_tbl is not None and (op0 is not None) else None
            if orig_tbl is None or set(orig_tbl) != set(cur_tbl) or cur_tbl == orig_tbl:
                _as(_row('%s (%s)' % (rel, src_mod), '', src_mod, 'localized_strings', rel, '-', False, checked))
            for sid, rraw in (cur_tbl or {}).items():
                text = _tra_decode_text(rraw)
                un = checked
                dr = rc = False
                if known:
                    if (rel, sid) in seen_sids or (oraw := og(orig_tbl, sid)) == rraw:
                        continue
                    src = _tra_decode_text(oraw) if oraw is not None else None
                    laundered = bool(oraw is not None and src == text and tr._raw_untrusted(oraw, text))
                    un = _unv_pair(vt, 'localized_strings', (rel, sid), src, text) or (laundered and checked and gne(gd(vt, 'localized_strings'), (rel, sid),
                        (src, text)))
                    dr = _od(src, text)
                    rc = _corrupt(rraw, text) or laundered
                _as(_row('%s #%s' % (rel, sid), text, src_mod, 'localized_strings', rel, f'#{sid}', dr, un, rc, record='strings', subrecord=kind))
        if (fm := _FILE.match(rel)) and veq(fm, 2, 'english'):
            row = mk('file runtime_file provider problems', rel, (target_rel := (rel[:-len('english.txt')] + language + '.txt')), None, [])
            if (winner := winners.get(target_rel)) is None:
                vapp(row, 'problems', 'no winning counterpart for the runtime language')
            else:
                row['provider'] = winner[0]
                try:
                    if nsw((raw_ := winner[1].read_bytes()), b'\xff\xfe'):
                        vapp(row, 'problems', 'not UTF-16 LE with a BOM')
                    else:
                        raw_[2:].decode('utf-16-le')
                    keys = _tra__parse_translation_txt_data(raw_)
                    if (miss_ := sorted(set(_tra__parse_translation_txt_data(_tra_translation_source(sc, rel, _orig_prov(sc, rel) or path))) - set(keys))):
                        vapp(row, 'problems', '{} English key(s) missing, e.g. {}'.format(len(miss_), jc(miss_[:3])))
                    row['keys'] = len(keys)
                except _E_OV as exc:
                    vapp(row, 'problems', _err(exc))
            file_problems.extend(('%s: %s' % (rel, p) for p in row['problems']))
            files.append(row)

        def add_tl(where, text='', fid='-', dr=False, un=checked):
            tl_values.append(_row(where, text, src_mod, 'translation_txt', rel, fid, dr, un))
        if fm and veq(fm, 2, language):
            ok_p = op_utf16 = True
            cur_non = orig_non = orig_pairs = plain = None
            extra_bad = False
            pairs = []
            keys = set()
            src_mod = _src_mod(sc, rel, mod, (fb := None if language == 'english' else rel[:-len(language + '.txt')] + 'english.txt'))
            try:
                pairs = _tra__translation_txt_pairs((raw_b := path.read_bytes()))
                if filled and (ok_p := raw_b.startswith(b'\xff\xfe')): cur_non = _non_pairs(raw_b)
                keys = {k for k, _ in pairs}
                runtime_keys |= keys
            except _E_OV: ok_p = False
            if filled and (op := _orig_prov(sc, rel, fb)):
                try:
                    op_utf16 = (op_raw := op.read_bytes()).startswith(b'\xff\xfe')
                    plain = _tra__translation_txt_pairs(op_raw)
                    orig_pairs = _tra__translation_txt_pairs((ob := _tra_translation_source(sc, rel, op)))
                    if ob.startswith(b'\xff\xfe'): orig_non = _non_pairs(ob)
                except _E_OV: pass
            seq_bad = lne(keys, len(pairs)) if orig_pairs is None else plk(pairs, 0) != plk(orig_pairs, 0)
            if filled:
                for bad_ln in (Counter(cur_non) - Counter(orig_non)).elements() if cur_non is not None and orig_non is not None else cur_non or ():
                    add_tl(f'{rel} (non-pair)', bad_ln)
                extra_bad = bool(cur_non) if orig_pairs is None else cur_non != orig_non or (pairs == plain and op_utf16)
            occ = Counter()
            for i, (k, v) in enumerate(pairs):
                n = occ[k]
                occ[k] += 1
                s = sub2(orig_pairs, i, 1) if orig_pairs is not None and not seq_bad else None
                add_tl(f'{rel} {k}', v, k, filled and _od(s, v), filled and _unv_pair(vt, 'translation_txt', (rel, k, n), s, v))
            if filled and (not ok_p or seq_bad or extra_bad or (orig_pairs is None and not keys)): add_tl(f'{rel} ({src_mod})')
        elif filled and wraps(rel, 'interface/', '.txt') and not _tra_skse_ui_pattern(rel):
            raw_t = try_or(path.read_bytes, None, OSError)
            if raw_t is not None and isinstance(path, Path) and font_txts is None:
                font_txts = {r: d for r, _i, d, _c in tr._cht_skse_font_fills(sc) if wraps(r, 'interface/', '.txt')}
            if not (raw_t is not None and isinstance(path, Path) and rel in font_txts and raw_t == font_txts[rel]):
                src_mod = mod
                add_tl(f'{rel} ({mod})')
                for ln in filter(None, () if raw_t is None else try_or(lambda: _tra__txt_lines(_tra__decode_data(raw_t)), (), ValueError)):
                    add_tl(f'{rel} (rogue)', ln)
        if wraps(rel, 'mcm/config/', '.json'):
            src_mod = _src_mod(sc, rel, mod)
            orig_raw = orig_v = None

            def _ma(t='', dr=False, un=False, rc=False):
                mcm.append(_row('%s (%s)' % (rel, src_mod), t, src_mod, 'mcm_config', rel, None, dr, un, rc))
            if op0 is not None:
                try:
                    orig_v = list(tr.mcm_display_strings(tr._load_json_dups((orig_raw := _tra__decode_data(op0.read_bytes())))[0]))
                except (OSError, ValueError):
                    pass
            try:
                raw_b = path.read_bytes()
                bad_enc = not filled and _tra__decode_utf8(raw_b) is None
                doc, dups = _tra__load_json_dups((cur_raw := (dec_s(raw_b) if filled else _tra__decode_data(raw_b))))
                for i, t in enumerate((cur_v := list(_tra_mcm_display_strings(doc)))):
                    s = orig_v[i] if orig_v is not None and leq(orig_v, len(cur_v)) else None
                    _ma(t, filled and _od(s, t), filled and _unv_pair(vt, 'mcm_config', (rel, i), s, t), bad_enc)
                if filled:
                    ok_j, leaks = _check_fill_json(cur_raw, orig_raw, lambda k, il: cfeq(k, 'options') if il else cfin(k, tr._MCM_TEXT_KEYS))
                    for s in leaks:
                        _ma(s, False, checked)
                    if not ok_j or not cur_v or orig_v is None or (cur_v == orig_v):
                        _ma('', False, checked)
                else:
                    for dk, dv in dups:
                        for t in _tra_mcm_display_strings({dk: dv}):
                            _ma(t, False, False, bad_enc)
                    if bad_enc and (not cur_v) and (not dups):
                        _ma('', False, False, True)
            except _E_OV:
                _ma('', False, filled and checked, not filled)
        if filled and wraps(rel, 'scripts/', '.pex'):
            whole = '(%s)' % (src_mod := _src_mod(sc, rel, mod))

            def _pa(tag, text='', fid='-', dr=False, un=checked):
                pex_vals.append(_row('%s %s' % (rel, tag), text, src_mod, 'pex_notifications', rel, fid, dr, un))
            try:
                ss, sp_s, se = _tra__pex_string_table((s_raw := path.read_bytes()))
                if op0 is not None:
                    os_, op_s, oe = _tra__pex_string_table((o_raw := op0.read_bytes()))
            except _READ_ERRORS:
                _pa(whole)
            else:
                if op0 is None:
                    _pa(whole)
                    for i, sr in enumerate(sp_s):
                        _pa(f'#{i}', _tra_decode_text(sr), f'#{i}')
                elif s_raw[:ss] != o_raw[:os_] or s_raw[se:] != o_raw[oe:] or lne(sp_s, len(op_s)):
                    _pa(whole)
                    o_set = set(op_s)
                    for i, sr in enumerate(sp_s):
                        if sr not in o_set and (txt := _tra__decode_utf8(sr)) is not None:
                            _pa(f'#{i}', txt, f'#{i}')
                else:
                    for i, (sr, or_) in enumerate(zip(sp_s, op_s)):
                        if sr == or_:
                            continue
                        try:
                            txt = dec_u(sr)
                            src = dec_u(or_)
                        except UnicodeDecodeError:
                            _pa(f'#{i}', '', f'#{i}')
                        else:
                            _pa(f'#{i}', txt, f'#{i}', _od(src, txt), _unv_pair(vt, 'pex_notifications', (rel, i), src, txt))
                    if sp_s == op_s:
                        _pa(whole)
        if not filled and rel == _tra__CS_EN and (_tra__CS_ZHTW in winners):
            continue
        src_m = _src_mod(sc, rel, mod, (fb := (_tra__CS_EN if (zhtw := (rel == _tra__CS_ZHTW)) else None)))
        op = (_orig_prov(sc, rel, fb) if zhtw else op0) if filled else None

        def _sa(sf, t='', fid=None, tag='', dr=False, un=False, rc=False):
            skse_vals.append(_row('%s%s (%s)' % (rel, tag, src_m), t, src_m, sf, rel, fid, dr, un, rc))
        (orig_surf, orig_vs), (surf, vs) = (_vals(rel, op) if op else _QT102, _vals(rel, path))
        spec = tr._skse_ui_spec(rel)
        if filled and rel == _tra__CS_EN:
            _sa('skse_ui', '', '-', '', False, True)
        if surf:
            shown = len(skse_vals)
            for i, (k, v) in enumerate(vs):
                s = sub2(orig_vs, i, 1) if orig_vs is not None and leq(orig_vs, len(vs)) and (sub2(orig_vs, i, 0) == k) else None
                tv = as_str(v)
                if (vis := (is_text(v) and bool(v.strip()))) or (filled and (s is None or v != s)):
                    _sa(surf, tv, k, f' {k}', filled and vis and (not _tra_is_translation_key(v)) and _od(s, tv), filled and _unv_pair(vt, surf, (rel, i), s,
                        v))
            bare = leq(skse_vals, shown)
            if filled and rel.endswith(_QT2):
                cs_from_en = zhtw and op0 is None
                allow_k = (lambda k, il: not il
                        and k in _QT300) if surf == 'tween_json' else lambda k, il: not il and (p := _tra_skse_ui_pattern(_tra__CS_EN if cs_from_en
                        else rel)) is not None and rx_b(p, k)
                cur_raw = _rd_s(path)
                orig_raw = _rd_s(op)
                if cur_raw is None:
                    ok_j = False
                    leaks = []
                elif spec and veq(spec, 0, 'line'):
                    cl = _tra__txt_lines(cur_raw)
                    rx = spec[1]
                    if orig_raw is None or lne(cl, len((ol := _tra__txt_lines(orig_raw)))):
                        ok_j = False
                        leaks = cl if orig_raw is None else excl(cl, set(ol))
                    else:
                        leaks = [a for a, b in zip(cl, ol) if a != b and (not ((ma := rx.fullmatch(a)) and (mb := rx.fullmatch(b)) and veq(ma, 1,
                        mb[1]) and (ma.groups()[2:] == mb.groups()[2:])))]
                        ok_j = not leaks
                else:
                    ok_j, leaks = _check_fill_json(cur_raw, orig_raw, allow_k, cs_from_en=cs_from_en,
                        allow_orig_dups=True) if rel.endswith('.json') else _check_fill_ini(cur_raw, orig_raw, allow_k)
                for s in leaks:
                    _sa(surf, s, None, '', False, checked)
                bare = bare and (not leaks)
                if not ok_j or not vs or orig_vs is None or (vs == orig_vs) or (src_m == '(overwrite)'):
                    _sa(surf, '', '-', '', False, checked)
            if filled and bare and (orig_vs is None or orig_vs):
                _sa(surf, '', '-', '', False, checked)
        elif orig_surf or _QR107.fullmatch(rel) or spec is not None:
            bad_s = orig_surf or ('tween_json' if rel.startswith('interface/tweenoptions/') else 'skse_ui')
            if filled:
                _sa(bad_s, '', '-', '', False, checked)
                continue
            shown = len(skse_vals)
            raw_ok_ini = False
            try:
                raw_ok_ini = rel.endswith('.ini') and all((ln.lstrip().startswith(_QT4027) or _tra__decode_utf8(ln) is not None
                        for ln in path.read_bytes().splitlines()))
                for k, v in _tra_iter_skse_tween_values(rel, path, fallback=True)[1]:
                    if is_text(v) and v.strip() and (not (raw_ok_ini and _tra_keep_source_reason(v))):
                        _sa(bad_s, v, k, f' {k}', False, False, True)
            except (OSError, ValueError):
                pass
            if leq(skse_vals, shown) and (not raw_ok_ini):
                _sa(bad_s, '', None, '', False, False, True)
    simplified = tr.SIMPLIFIED_ONLY if simplified_only is None else frozenset(simplified_only)
    fp = {p['path'] for p in parsed if geq(p, 'mod', _FM)}
    unv_rec = {rk for rk, wp in _attr(sc, 'record_winners').items() if wp in fp and rk not in fsp}
    unv_h = [g for g in getattr(sc, 'heal_gaps', ()) if gg(g, 'origin object_id') in unv_rec]
    unv_fill = [(w, t, m) for w, t, m in strings if geq(m, 'mod', _FM) and (vt is not None or not listed(m))]
    unv = [g for g in (*getattr(sc, 'refill_gaps', ()), *unv_h) if gg(g, 'origin object_id') not in fsp] + [{**m, 'class': c} for _, t,
            m in unv_fill if (c := tr.scan_class(t, None)) in _QT972]

    def _vt_for(g):
        if (s := g.get('surface')) in _QT6:
            p = g2(vt, 'plugin_text', gg(g, 'origin object_id subrecord n'))
            return g2(vt, 'localized_strings', gg(g, 'strings_path string_id'), p) if g.get('strings_path') else p
        return g2(vt, s, gg(g, 'plugin formid n' if s == 'translation_txt' else 'plugin n'))

    def pending(gaps, classes):
        return [*(g for g in gaps if not (vt_auto and tr._validated_pair(g['text'], _vt_for(g)))), *(g for g in unv if vin(g, 'class', classes))]
    for gap in pending(sc.gaps, _QT1):
        if vnin(gap, 'class', _QT1):
            continue
        if _tra_keep_source_reason(gap['text']):
            kept += 1
        elif listed(gap):
            allowed += 1
        else:
            left.append(gap)
    japanese = [g for g in pending(getattr(sc, 'japanese_gaps', ()), ('JA',)) if not _tra_keep_source_reason(g['text']) and (not listed(g))]
    patch = mk('records texts by_record english', 0, Counter(), {}, [])
    patch_paths = {p['path'] for p in sc.parsed if tr._is_conflict_patch(p)}
    for key, owner in sc.fill_record_winners.items():
        if owner not in patch_paths or key not in final:
            continue
        plugin, texts = final[key]
        if not (texts := by_vin(texts, 2, _QT7)):
            continue
        patch['records'] += 1
        for origin, oid, rtype, sub, _, value in texts:
            if (raw := (sc.strings.lookup(plugin['name'], value, _tra_strings_kind(rtype, sub))[0] if is_int(value) else value)) is None:
                continue
            text = _tra_decode_text(raw)
            patch['texts'][(cls := tr.classify(text))] += 1
            inc(patch['by_record'], rtype)
            if cls in _QT1 and (not _tra_keep_source_reason(text)) or tr.has_kana(text):
                vapp(patch, 'english', mk('formid record subrecord text plugin', '{}:{:06X}'.format(origin, oid), rtype, sub, text, plugin['name']))
    patch['texts'] = dict(patch['texts'])
    pex_vals += [_row(pn_of(gs_o(a, 'path')) or _FM, '', _FM, 'pex_notifications', gs_o(a, 'path'), '-', False, True) for a in fill_archives] + [_row(gor(p,
            'name', _FM), '', _FM, 'plugin_text', gstr(p, 'name'), '-', False, True) for p in parsed if geq(p, 'mod', _FM) and cfne(gstr(p, 'name'),
            'modops_cht_overrides.esp') and (not tr._is_generated_fill(p) or not sub2(p, 'record', 'records'))]
    raw = {}
    for rows in (mcm, strings, skse_vals, tl_values):
        for where, text, _ in rows:
            if is_text(text) and (m := _KEY.match(text.strip())):
                full = '$' + vstrip(m, 1)
                if rows is tl_values or not {full.casefold(), _QR2000.sub('{}', full).casefold(), cfk(full.split('{'), 0)} & runtime_keys:
                    push(raw, full, where)
    every = [x for x in strings + tl_values + [x for x in mcm if not _tra_is_translation_key(x[1]) or vget(x, 2, '_raw_corrupt')] + [x
            for x in skse_vals if not _tra_is_translation_key(x[1]) or vget(x, 2, '_unv_target') or vget(x, 2,
            '_raw_corrupt')] + pex_vals + _desc_ini_values(sc) if not listed(x[2])]
    unv_n = sum((1 for _, _, m in (*strings, *tl_values, *mcm, *skse_vals, *pex_vals) if m.get('_unv_target'))) + max(len(unv_fill), len(unv_rec))
    leak = cc.leak_counts(plk(every, 1), simplified, (jp_sh := tr.jp_shinjitai_chars()))
    half_s2t = [(w, t) for w, t, _ in every if tr.half_s2t_hits(t, cfg=ucfg)]
    eu_latin = [g for g in getattr(sc, 'accent_gaps', ()) if not _tra_keep_source_reason(g['text']) and not listed(g)]
    gate_problems = [f'UNVERIFIED_FILL_OVERRIDE: {unv_n} winning fill override(s) lack a verified source or target'] if unv_n else []
    def healed(k):
        return [(f"{g.get('plugin')} {g.get('formid')}", g['text']) for g in unv_h if (g.get(k) if k == 'corrupted_source' else k in g) and not listed(g)]
    moji = [(w, t) for w, t, m in every if tr.is_mojibake_text(t) or m.get('_raw_corrupt')] + healed('corrupted_source')
    dm = {}
    drift = [(w, t) for w, t, m in every if m.get('_owner_drift') or (dm[dk] if (dk := (t, 'vmad' if vin(m, 'surface', _QT_VMS) or geq(m, 'subrecord',
            'VMAD') else 'plugin')) in dm else dm.setdefault(dk, tr.taiwan_unify(t, surface=dk[1], cfg=ucfg) != t and not cc.script_class(t, simplified,
            jp_sh)))] + healed('unified')
    missing = set()
    glyph_rows = []
    if (fonts := ({**dict.fromkeys(_QT301, glyphs), 'declared': {'ui', 'book', 'handwritten'}} if glyphs is not None
            else extract_profile_font_glyphs(sc))) is not None:
        book = fonts['book']
        fonts['smf_ui'] = fonts['smf'] & fonts['ui']
        gm = {}
        book_hw = fonts['handwritten'] if 'handwritten' in (fonts.get('declared') or set()) else fonts['handwritten'] or book
        _fpfx = _jl('[["skse/plugins/followerequipcontrol/","smf_ui"],["skse/plugins/sksemenuframeworkstrings","smf"],["skse/plugins/communityshaders/","cs"]]')
        for w, t, m in every:
            if w.endswith(' BOOK.DESC') and 'handwritten' in t.casefold():
                if (gone := gm.get((gk := (t, 'bh')))) is None:
                    hw = []
                    nm = []
                    stk = []
                    pos_ = 0
                    for bm in _QR105.finditer(t):
                        (hw if stk and stk[-1] else nm).append(t[pos_:bm.start()])
                        if (tok := bm[0]).startswith('</'):
                            if stk: stk.pop()
                        else: stk.append('handwritten' in tok.casefold() if _QR106.search(tok) else bool(stk and stk[-1]))
                        pos_ = bm.end()
                    (hw if stk and stk[-1] else nm).append(t[pos_:])
                    gone = gm[gk] = sorted(set(_con_missing_glyphs(j0(hw), book_hw)) | set(_con_missing_glyphs(j0(nm), book)))
            else:
                fk = ('book' if w.endswith(' BOOK.DESC') else 'ui' if vne(m, 'surface', 'skse_ui') else 'cs_en' if (p := gcf(m, 'plugin')) == _tra__CS_EN
                    else nx((k for pf_, k in _fpfx if p.startswith(pf_)), 'ui'))
                if (gone := gm.get((gk := (t, fk)))) is None: gone = gm[gk] = _con_missing_glyphs(t, fonts[fk])
            if gone:
                missing.update(gone)
                ap_d(glyph_rows, 'where missing', w, j0(gone))
    d = tr.desc_ini_report(_attr(sc, 'winners'))
    prisma = _scan_prisma_views(sc, fonts)
    counts = mkd('retranslate_left desc_ini_english_left english_left japanese_left korean_left simplified_left cyrillic_left english_kept_source english_allowlisted translation_files translation_file_problems raw_keys raw_key_uses conflict_patch_records conflict_patch_english allowlist_problems missing_glyphs mojibake_left taiwan_unify_left half_s2t_left eu_latin_left',
            sum_p(tr.rejected_rows(sc), 'count') if _attr(sc, 'rejected') else 0, d['english_left'], len(left), max(len(japanese),
            leak['japanese_left']), leak['korean_left'], leak['simplified_left'], g0(leak, 'cyrillic_left'), kept, allowed, len(files), len(file_problems),
            len(raw), sum(map(len, raw.values())), patch['records'], vl(patch, 'english'), len(allow_problems), len(missing), len(moji), len(drift),
            len(half_s2t), len(eu_latin))
    try: script_leak_gate(counts)
    except RuntimeError as exc: gate_problems.append(str(exc))
    eu_blk = eu_latin if gate_eu_latin else [g for g in eu_latin if any((c.isspace() for c in g['text'].strip()))]
    if missing: gate_problems.append(f'CHT_GLYPH_MISSING: {len(missing)} glyphs: {j0(sorted(missing)[:32])}')
    gate_problems += [tpl % len(xs) for xs, tpl in zip((moji, drift, half_s2t, eu_blk, prisma['tofu_glyphs'], prisma['english_leaks']), _GP_TPL) if xs]
    def samples(gaps): return [{k: g.get(k, '-') for k in _QT0} for g in gaps[:sample_limit]]
    return {"ok": not (left or japanese or d['english_left'] or file_problems or raw or patch['english'] or allow_problems or gate_problems),
            **mk('schema profile plugins_scanned counts gate_problems by_surface top_mods top_plugins samples japanese_samples conflict_patch '
            'translation_problems raw_key_samples allowlist_problems missing_glyph_samples mojibake_samples taiwan_unify_samples desc_ini '
            'prisma_views fomod_auto_defaulted', SCHEMA, ctx.profile,
            len(sc.parsed), counts, gate_problems, dict(Counter(plki(left, 'surface'))), Counter(plki(left, 'mod')).most_common(15), Counter(plki(left,
            'plugin')).most_common(15), samples(left), samples(japanese), patch, file_problems, {k: v[:3] for k, v in sitems(raw)[:sample_limit]},
            allow_problems, glyph_rows[:sample_limit], moji[:sample_limit], drift[:sample_limit], d, prisma, _fomod_auto_defaulted(sc))}
