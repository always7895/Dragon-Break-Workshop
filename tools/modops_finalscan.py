from contextlib import suppress
import configparser, lzma, zlib
from collections import Counter
from pathlib import Path
import modops_contracts_leaf as cc
from modops_size import load_order_master_digest
import modops_translate as tr
from struct import unpack_from as _up
from struct import error as _SE
from modops_translate import FILL_MOD as _FM
from modops_shared import use_shared
use_shared(globals(), 'finalscan_c')
from json import loads as _jloads
from zlib import error as _zerr
from modops_contracts_leaf import missing_glyphs as _con_missing_glyphs
from modops_translate import (
    FILL_MOD as _tra_FILL_MOD, _ASSET_TEXT as _tra__ASSET_TEXT, _CS_EN as _tra__CS_EN, _CS_ZHTW as _tra__CS_ZHTW, _INI_PAIR as _tra__INI_PAIR, _archives as _tra__archives, _decode_data as _tra__decode_data, _decode_utf8 as _tra__decode_utf8, _load_json_dups as _tra__load_json_dups, _parent_semantic_record as _tra__parent_semantic_record, _parse_translation_txt_data as _tra__parse_translation_txt_data, _pex_string_table as _tra__pex_string_table, _plugin_field_text as _tra__plugin_field_text, _stem as _tra__stem, _translation_txt_pairs as _tra__translation_txt_pairs, _txt_lines as _tra__txt_lines, _winning_parent_index as _tra__winning_parent_index, decode_text as _tra_decode_text, is_translation_key as _tra_is_translation_key, iter_skse_tween_values as _tra_iter_skse_tween_values, keep_source_reason as _tra_keep_source_reason, mcm_display_strings as _tra_mcm_display_strings, owner_terms as _tra_owner_terms, skse_ui_pattern as _tra_skse_ui_pattern, strings_kind as _tra_strings_kind, translation_source as _tra_translation_source,
)
SCHEMA = "modops.finalscan.v1"
LEAK_CODES = _QT11
def script_leak_gate(counts):
    for key, code in LEAK_CODES:
        if g0(counts, key): raise RuntimeError('{}: {} winning strings leak'.format(code, counts[key]))
_READ_ERRORS = (OSError, ValueError, _SE)
_DECODE_ERRORS = (ValueError, _SE, _zerr, lzma.LZMAError)
def _attr(obj, name): return ga(obj, name) or {}
def _whole_swf(ok):
    chk(ok, "truncated SWF")
def _swf_glyphs(data): return set().union(*(glyphs for _, glyphs in _swf_fonts(data)))
def _swf_fonts(data):
    _whole_swf(lge(data, 8))
    _v1 = data[:3]
    if _v1 == b"CWS": data = data[:8] + zlib.decompress(data[8:])
    elif _v1 == b"ZWS":
        _whole_swf(lge(data, 17))
        data = data[:8] + lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(data[12:17] + b"\xff" * 8 + data[17:])  # unknown size: accepts streams with or without an end marker
    else: ban(_v1 != b"FWS", "not a SWF file")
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
        tag_end = pos + length
        _whole_swf(lge(data, tag_end))
        if code in _QT100:
            _whole_swf(length >= 5 and (at := pos + 5 + data[pos + 4]) + 2 <= tag_end)
            if (n := u16(data, at)):
                wide_off = data[pos + 2] & 0x08
                wide_code = data[pos + 2] & 0x04 or code == 75
                off_w = 4 if wide_off else 2
                off_pos = at + 2 + n * off_w
                _whole_swf(off_pos + off_w <= tag_end)
                codes = at + 2 + _up("<I" if wide_off else "<H", data, off_pos)[0]
                _whole_swf(off_pos + off_w <= codes <= tag_end - n * (2 if wide_code else 1))
                ap(out, dec_r(data[pos + 5:pos + 5 + data[pos + 4]].rstrip(b"\0")), smap(chr, _up(f"<{n}{'H' if wide_code else 'B'}", data, codes)))
        if code == 0: return out
        pos = tag_end
    raise ValueError("truncated SWF")
_TTF_CACHE = {}
def _ttf_glyphs(data):
    offs = (_up(">I", data, 12) if _up(">I", data, 8)[0] else ()) if data[:4] == b"ttcf" else (0,)
    out = set()
    for head in offs:
        base = {data[head + 12 + 16 * i:head + 16 + 16 * i]: _up(">I", data, head + 20 + 16 * i)[0] for i in range(_up(">H", data, head + 4)[0])}[b"cmap"]
        for i in range(_up(">H", data, base + 2)[0]):
            pid, eid, off = _up(">HHI", data, base + 4 + 8 * i)
            if pid != 0 and (pid, eid) not in _QT10: continue
            sub = base + off
            if (fmt := _up(">H", data,
                    sub)[0]) == 4:  # shortcut: glyph-0 holes inside a segment count as covered, decode idRangeOffset if a font relies on them
                n = _up(">H", data, sub + 6)[0] // 2
                ends = _up(f">{n}H", data, sub + 14)
                starts = _up(f">{n}H", data, sub + 16 + 2 * n)
                out.update(chr(c) for s, e in zip(starts, ends) for c in range(s, min(e, 0xFFFE) + 1))
            elif fmt == 12:
                for g in range(_up(">I", data, sub + 12)[0]):
                    s, e = _up(">2I", data, sub + 16 + 12 * g)
                    out.update(map(chr, range(s, min(e, 0x10FFFF) + 1)))
    return out
def _cached_ttf(p):
    try:
        key = (str(p), (st := p.stat()).st_mtime_ns, st.st_size)
        if (g := _TTF_CACHE.get(key)) is None: g = _TTF_CACHE[key] = _ttf_glyphs(p.read_bytes())
        return g
    except (OSError, KeyError, _SE, IndexError): return
def _loose(sc, rel):
    ctx = sc.ctx
    hit = None
    for folder in ([gm(ctx, "Data")] if ga(ctx, "game") else []) + [mp(ctx, m) for m in sc.enabled] + [m2(ctx, "overwrite")]:
        if isf(folder / rel): hit = folder / rel
    return hit
def _vfs_bytes(sc, rel, *, include_game_bsa=True, cache=None):
    if (w := _attr(sc, "winners").get(rel.casefold())) is not None: return w[1].read_bytes()
    if (hit := _loose(sc, rel)) is not None: return hit.read_bytes()
    ctx = sc.ctx
    cache = nn(cache, {})
    if (loaded := _attr(sc, "runtime").get("loaded_archives")):
        bsas = [vp(a, "path") for a in reversed(loaded) if og(a, "path") and include_game_bsa or gne(a, "mod", tr.GAME_LABEL)]
    else:
        data_dir = gm(ctx, "Data") if include_game_bsa and ga(ctx, "game") else None
        seen = set()
        bsas = []
        for folder in [mp(ctx, m) for m in reversed(sc.enabled)] + ([data_dir] if data_dir else []):
            for bsa in [folder / "Skyrim - Interface.bsa"] if folder == data_dir else (sorted(folder.glob("*.bsa")) if isd(folder) else ()):
                if isf(bsa) and (bk := ncf(bsa)) not in seen:
                    seen.add(bk)
                    bsas.append(bsa)
    for bsa in bsas:
        if nisf(bsa): continue
        if (inv := cache.get(bsa)) is None:
            try: inv = cache[bsa] = {cfn(r): r for r in _tra__archives.bsa_inventory(bsa)}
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
    except (OSError, *_DECODE_ERRORS) as exc: raise ValueError('interface/fontconfig.txt: unreadable (%s)' % ename(exc)) from exc
    if cfg_raw is None: return
    sets = {"ui": set(), "book": set(), "handwritten": set()}
    declared = set()
    folders = [mp(ctx, m) for m in sc.enabled] + [m2(ctx, "overwrite")]
    def vfs_swf(rel, label=None):
        try: return _swf_glyphs(blob) if (blob := _vfs_bytes(sc, rel, cache=bc)) is not None else set()
        except (*_DECODE_ERRORS, IndexError) as exc: raise ValueError('{}: unreadable font SWF ({})'.format(label or rel, ename(exc))) from exc
    def ttf_sets(sub, pattern):
        found = {}
        for root in (f / sub for f in folders if isd(f / sub)): found.update((relp(p, root).casefold(), p) for p in root.glob(pattern))
        return [g for p in found.values() if (g := _cached_ttf(p))]
    for lib in _FONTLIB.findall(cfg_raw.decode("utf-8-sig", "replace")):
        declared.add(kind := "handwritten" if "handwritten" in (rel := tr._resource_path(lib)) else "book" if "skyrimbooks" in rel else "ui")
        sets[kind] |= vfs_swf(rel, lib)
    if "book" not in declared: sets["book"] = set(sets["ui"])
    smf_en = False
    smf_pri = ""
    cs_lang = ""
    cs_cjk = set()
    with suppress(OSError, *_DECODE_ERRORS, configparser.Error):
        if (ini := loose("skse/plugins/sksemenuframework.ini")) is not None:
            cp = configparser.ConfigParser(interpolation=None, strict=True)
            cp.read_string(ini.decode("utf-8-sig"))
            if fs_sec := nx((s for s in cp.sections() if cfeq(s, "fonts"))):
                smf_en, smf_pri = (scf(cp.get(fs_sec, key, fallback="")) for key in _QT9)
                smf_en = smf_en == "true"
    smf_ttf = set().union(*(g if smf_en else {c for c in g if ord(c) < 0x2E80 or 0xE000 <= ord(c) <= 0xF8FF} for g in ttf_sets("SKSE/Plugins/fonts", "*.ttf")))
    cs_en = set().union(*ttf_sets("Interface/CommunityShaders/Fonts", "**/*.ttf"))
    sets["smf"] = vfs_swf("interface/fonts_en.swf") | smf_ttf | (vfs_swf("interface/fonts_cn.swf") if smf_en and smf_pri == "futura condensed (cn)" else set())
    with suppress(OSError, *_DECODE_ERRORS, AttributeError):
        if (su := loose("skse/plugins/communityshaders/settingsuser.json")) is not None:
            cs_lang = gstr(gmap(_jloads(su.decode("utf-8-sig")), "General"), "Language")
    if cs_lang == "zh_TW":
        wf = Path(env("WINDIR", r"C:\Windows"), "Fonts")
        cs_cjk = next((g for fn in _QT8 if (g := _cached_ttf(wf / fn))), set())
    upd_k(sets, 'cs_en cs', cs_en, cs_en | cs_cjk)
    return mku(sets, 'all declared', set().union(*sets.values()), declared)
ALLOWLIST = REPO_ROOT / 'config/final-english-allowlist.json'
def load_allowlist(path=None):
    if nisf(path := Path(path) if path else ALLOWLIST): return ([], [])
    try: data = read_json(path)
    except _E_OV as exc: return [], ['allowlist {}: {}: {}'.format(path.name, ename(exc), exc)]
    entries = []
    problems = []
    for i, entry in enumerate(gl(data, "entries") if is_dict(data) else []):
        if ndict(entry) or not strip_s(gstr(entry, "reason")) or nany((gnin(entry, f, _QT101) for f in _MATCH_FIELDS)):
            problems.append(f"allowlist entry {i}: needs a reason and a matcher field")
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
def _winning_text(sc):
    owner = {}
    rows = {}
    for plugin in sc.parsed: owner.update(dict.fromkeys(sub2(plugin, "record", "records"), plugin))
    for plugin in sc.parsed:
        for item in sub2(plugin, "record", "texts"):
            if owner.get(k := (item[0], item[1])) is plugin: push(rows, k, item)
    return {k: (p, gl(rows, k)) for k, p in owner.items() if k in rows or geq(p, "mod", _FM)}
def _patch_checks(sc, final=None):
    final = _winning_text(sc) if final is None else final
    out = mk('records texts by_record english', 0, Counter(), {},
            [])
    patch_paths = {p["path"] for p in sc.parsed if tr._is_conflict_patch(p)}
    for key, owner in sc.fill_record_winners.items():
        if owner not in patch_paths or key not in final: continue
        plugin, texts = final[key]
        if not (texts := by_vin(texts, 2, _QT7)): continue
        out["records"] += 1
        for origin, oid, rtype, sub, _, value in texts:
            if (raw := sc.strings.lookup(plugin["name"], value, _tra_strings_kind(rtype, sub))[0] if is_int(value) else value) is None: continue
            text = _tra_decode_text(raw)
            cls = tr.classify(text)
            out["texts"][cls] += 1
            inc(out["by_record"], rtype)
            if (cls in _QT1 and not _tra_keep_source_reason(text)) or tr.has_kana(text):
                vapp(out, "english", mk('formid record subrecord text plugin', '{}:{:06X}'.format(origin, oid), rtype, sub, text, plugin["name"]))
    out["texts"] = dict(out["texts"])
    return out
def _original(sc, rel, fallback_rel=None):
    return next((hit for key in (rel, fallback_rel) if key for hit in reversed(gseq(sc.providers, key)) if vne(hit, 0, _FM)), _QT102)
def _src_mod(sc, rel, mod, fallback_rel=None): return mod if mod != _FM else _original(sc, rel, fallback_rel)[0] or mod
def _orig_prov(sc, rel, fallback_rel=None): return _original(sc, rel, fallback_rel)[1]
def _od(s, t): return is_text(s) and s != t and bool(hit := [r for r in _tra_owner_terms.load_rules() if r.matches(s)]) and (_tra_owner_terms.apply(s, t,
    hit) != t or bool(_tra_owner_terms.missing_forms(s, t, hit)))  # only matching rules act
def _unv_pair(vt, surf, key, src, text):
    return vt is not None and (src is None or (src != text and gne(gd(vt, surf), key, (src,
            text)) and not (tr.is_mojibake_text(src) and tr.repair_mojibake_text(src) == text)))
def _gap_vt(g, vt):
    _c0 = g.get
    if (s := _c0("surface")) in _QT6:
        p = g2(vt, "plugin_text", (_c0("origin"), _c0("object_id"), _c0("subrecord"), _c0("n")))
        return g2(vt, "localized_strings", (_c0("strings_path"), _c0("string_id")), p) if _c0("strings_path") else p
    return g2(vt, s, (_c0("plugin"), _c0("formid"), _c0("n")) if s == "translation_txt" else (_c0("plugin"), _c0("n")))
def _corrupt(raw, text): return _tra__decode_utf8(raw) is None and (tr._is_corrupted_string(raw) or tr._raw_untrusted(raw, text))
def _row(where, text, mod, surface, plugin, formid="-", *, drift=False, unv=False, **extra):
    row = {"mod": mod, "surface": surface, "plugin": plugin, "text": text, "_owner_drift": drift, "_unv_target": unv, **extra}
    return where, text, row if formid is None else {**row, "formid": formid}
def _non_pairs(raw): return [ln for raw_ln in _tra__txt_lines(raw[2:].decode("utf-16-le")) if (ln := raw_ln.lstrip("\ufeff")) and not (ln.startswith("$") and "\t" in ln)]
def _translation_files(sc, language, vt=None):
    rows = []
    problems = []
    runtime_keys = set()
    values = []
    for rel in sorted(sc.winners):
        m = _FILE.match(rel)
        if not m or vne(m, 2, "english"): continue
        target_rel = rel[:-len("english.txt")] + language + ".txt"
        source = _orig_prov(sc, rel) or sub2(sc.winners, rel, 1)
        row = mk('file runtime_file provider problems', rel, target_rel, None, [])
        if (winner := sc.winners.get(target_rel)) is None: vapp(row, "problems", "no winning counterpart for the runtime language")
        else:
            row["provider"] = winner[0]
            try:
                if nsw((raw := winner[1].read_bytes()), b"\xff\xfe"): vapp(row, "problems", "not UTF-16 LE with a BOM")
                else: raw[2:].decode("utf-16-le")
                keys = _tra__parse_translation_txt_data(raw)
                wanted = _tra__parse_translation_txt_data(_tra_translation_source(sc, rel, source))
                if (missing := sorted(set(wanted) - set(keys))): vapp(row, "problems", f"{len(missing)} English key(s) missing, e.g. {jc(missing[:3])}")
                row["keys"] = len(keys)
            except _E_OV as exc: vapp(row, "problems", _err(exc))
        problems.extend(f"{rel}: {p}" for p in row["problems"])
        rows.append(row)
    font_txts = None
    def add(where, text="", formid="-", *, drift=False, unv=vt is not None): values.append(_row(where, text, src_mod, "translation_txt", rel, formid, drift=drift, unv=unv))
    for rel, (mod, path) in sc.winners.items():
        m = _FILE.match(rel)
        filled = mod == _FM
        if not (m and veq(m, 2, language)):
            if not (filled and wraps(rel, "interface/", ".txt") and not _tra_skse_ui_pattern(rel)): continue
            try: raw_t = path.read_bytes()
            except OSError: raw_t = None
            if raw_t is not None and isinstance(path, Path):
                if font_txts is None: font_txts = {r: d for r, _i, d, _c in tr._cht_skse_font_fills(sc) if wraps(r, "interface/", ".txt")}
                if rel in font_txts and raw_t == font_txts[rel]: continue
            src_mod = mod
            add('{} ({})'.format(rel, mod))
            try: lines = () if raw_t is None else _tra__txt_lines(_tra__decode_data(raw_t))
            except ValueError: continue
            for ln in filter(None, lines): add(f"{rel} (rogue)", ln)
            continue
        ok_p, fb, cur_non, orig_non, extra_bad = True, None if language == "english" else rel[:-len(language + ".txt")] + "english.txt", None, None, False
        pairs, keys, src_mod, orig_pairs, plain = [], set(), _src_mod(sc, rel, mod, fb), None, None
        try:
            raw_b = path.read_bytes()
            pairs = _tra__translation_txt_pairs(raw_b)
            if filled and (ok_p := raw_b.startswith(b"\xff\xfe")): cur_non = _non_pairs(raw_b)
            keys = {k for k, _ in pairs}
            runtime_keys |= keys
        except _E_OV: ok_p = False
        op_utf16 = True
        if filled and (op := _orig_prov(sc, rel, fb)):
            with suppress(OSError, ValueError):
                op_raw = op.read_bytes()
                op_utf16 = op_raw.startswith(b"\xff\xfe")
                ob = _tra_translation_source(sc, rel, op)
                plain = _tra__translation_txt_pairs(op_raw)
                orig_pairs = _tra__translation_txt_pairs(ob)
                if ob.startswith(b"\xff\xfe"): orig_non = _non_pairs(ob)
        seq_bad = lne(keys, len(pairs)) if orig_pairs is None else [k for k, _ in pairs] != [k for k, _ in orig_pairs]
        if filled:
            for bad_ln in (Counter(cur_non) - Counter(orig_non)).elements() if cur_non is not None and orig_non is not None else (cur_non or ()): add(f"{rel} (non-pair)", bad_ln)
            extra_bad = bool(cur_non) if orig_pairs is None else (cur_non != orig_non or (pairs == plain and op_utf16))
        occ = Counter()
        for i, (k, v) in enumerate(pairs):
            n = occ[k]
            occ[k] = occ[k] + 1
            s = sub2(orig_pairs, i, 1) if orig_pairs is not None and not seq_bad else None
            add(f"{rel} {k}", v, k, drift=filled and _od(s, v), unv=filled and _unv_pair(vt, "translation_txt", (rel, k, n), s, v))
        if filled and (not ok_p or seq_bad or extra_bad or (orig_pairs is None and not keys)): add('{} ({})'.format(rel, src_mod))
    return rows, problems, runtime_keys, values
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
                        with suppress(UnicodeDecodeError):
                            s = tail[i + 2:i + 2 + n].decode()
                            if s and all(ch.isprintable() or ch in "\r\n\t" for ch in s):
                                found.append(s)
                                i += 2 + n
                                continue
                    i += 1
                vstrs.extend([*found, *_VMAD_RUN.findall(dec_r(tail))] or [dec_r(tail)])
    except _E_VS:
        if not vstrs: vstrs = [_tra_decode_text(vp)]
    return uniq(vstrs) or [""]
def _parent_nontext_ok(plugin, src_p, key, pcache):
    if (kind := (gstr(sub2(plugin, "record", "rtypes"), key)).encode("latin-1")) not in tr._PARENT_FORM_IDS: return False
    try:
        fm, _fr, _fl, frows = _tra__winning_parent_index(plugin["path"], pcache)
        sm, _sr, _sl, srows = _tra__winning_parent_index(src_p["path"], pcache)
        fraw = frows.get((kind, key))
        sraw = srows.get((kind, key))
        return fraw is not None and sraw is not None and _tra__parent_semantic_record(fraw, kind, fm, lambda _p: b"") == _tra__parent_semantic_record(sraw,
                kind, ([*sm, src_p["name"]] if llt(sm, 254) else sm), lambda _p: b"")
    except _E_OVSZ: return False
def _winning_strings(sc, vt=None, final=None):
    out, fsp, vt, by_pos, seen_sids, pcache, src_vmad = [], _attr(sc, "fill_source_positions"), (ga(sc,
        "validated_targets") if vt is None else vt), {}, set(), {}, {}
    winners = _attr(sc, "winners")
    checked = vt is not None
    for key, (plugin, texts) in (_winning_text(sc) if final is None else final).items():
        is_fill = geq(plugin, "mod", _FM)
        fid = '{}:{:06X}'.format(key[0], key[1])
        spos = fsp.get(key) if is_fill else None
        src_p = plugin if spos is None else sc.parsed[spos]
        rec = plugin["record"]
        src_rec = src_p["record"]
        is_parent_rec = is_fill and any((gt, *key) in (gmap(rec, "parents")) for gt in _QT5)
        def add(record, sub="", text="", surface="plugin_text", *, tag="", unv=True, **extra):
            out.append(_row('{} {}{}'.format(plugin['name'], fid, tag), text, src_p.get("mod"), surface, src_p["name"], fid, unv=unv, record=record,
                    subrecord=sub, **extra))
        def add_record(): add(gs(src_rec["rtypes"], key))
        def add_vmad(leaks):
            for leak in leaks: add(vget(src_rec, "rtypes", key, "QUST"), "VMAD", leak, "vmad", tag=" VMAD")
        def differs(field): return g2(rec, field, key) != g2(src_rec, field, key)
        vps = gseq(gmap(rec, "vmad_payloads"), key)
        if checked and is_fill and spos is None:
            for vp in vps: add_vmad(_vmad_leaks(vp))
        if checked and spos is not None:
            if (by_rec := by_pos.get(spos)) is None:
                by_rec = by_pos[spos] = {}
                for it in src_rec["texts"]: push(by_rec, (it[0], it[1]), it)
            sm_p = [*(map(cf, src_rec["masters"])), cfn(src_p)]
            if (cfl(rec["masters"][:len(sm_p)]) != sm_p or differs("nontext_digests")) and not (is_parent_rec and _parent_nontext_ok(plugin, src_p, key, pcache)): add_record()
            if differs("vmad_digests"):
                _c0 = src_p["path"]
                if (sv_map := src_vmad.get(_c0)) is None: sv_map = src_vmad[_c0] = gmap(tr.read_plugin_text(_c0,
                    all_groups=True), "vmad_payloads")
                svps = gseq(sv_map, key)
                add_vmad([s for i, vp in enumerate(vps) for s in _vmad_leaks(vp, svps[i] if lgt(svps, i) else None)] if vps else [""])
            elif differs("sub_counts"): add_record()
            have = {(s, n) for _, _, _, s, n, _ in texts}
            for _, _, rt, s, n, v in gseq(by_rec, key):
                if (s, n) not in have:
                    if is_int(v):
                        sk = _tra_strings_kind(rt, s)
                        ow = _src_mod(sc, 'strings/{}_english.{}'.format(_tra__stem(src_p['name']), sk).casefold(), _FM)
                        v = sc.strings.lookup(src_p["name"], v, sk, ow)[0] if ow != _FM else None
                    if v and (head := v.split(b"\0", 1)[0]) and not (rt == "GMST" and _tra__ASSET_TEXT.search(head)): add(rt, s, tag=' {}.{}'.format(rt, s))
        rec_changed = loc_any = False
        for origin, oid, rtype, sub, n, value in texts:
            srel = None
            raw = value
            field = (origin, oid, sub, n)
            tag = ' {}.{}'.format(rtype, sub)
            if is_int(value):
                srel = 'strings/{}_english.{}'.format(_tra__stem(plugin['name']), _tra_strings_kind(rtype, sub)).casefold()
                seen_sids.add((srel, value))
                raw = sc.strings.lookup(plugin["name"], value, _tra_strings_kind(rtype, sub))[0]
            loc_fill = srel is not None and veq(sc.winners.get(srel, (None,)), 0, _FM)
            if raw is None:
                if checked and srel and (is_fill or (loc_fill and tr._plugin_field_text(sc, src_p, field, original=True) is not None)): add(rtype, sub, tag=tag)
                continue
            text = _tra_decode_text(raw)
            filled = is_fill or loc_fill
            fill_edit = spos is not None or loc_fill
            loc_any = loc_any or loc_fill
            src, oraw, _ = _tra__plugin_field_text(sc, src_p, field, original=True, with_raw=True) if fill_edit else _QT4
            if fill_edit and (text != src or (oraw is not None and raw != oraw)): rec_changed = True
            laundered = bool(fill_edit and oraw is not None and src == text and tr._raw_untrusted(oraw, text))
            if not filled or (fill_edit and src == text and not laundered):
                if sub == "VMAD" and not raw: continue
                if rtype == "GMST" and _tra__ASSET_TEXT.search(raw.split(b"\0", 1)[0]): continue
                if sub == "VMAD" and not _tra_is_translation_key(text) and (tr._skip_vmad_modname(sc, src_p.get("mod"), text) or tr._tab_stays(sc, plugin, (field[0], field[1], field[3]), text)): continue
            surf, tgt_k = ("localized_strings", (srel, value)) if spos is None else ("plugin_text", field)
            unv = checked and filled and (not fill_edit or _unv_pair(vt, surf, tgt_k, src, text) or (laundered and g2(vt, surf, tgt_k) != (src, text)))
            add(rtype, sub, text, "vmad" if sub == "VMAD" else "plugin_text", tag=tag, unv=unv, drift=fill_edit and _od(src, text), _raw_corrupt=_corrupt(raw, text) or laundered)
        if checked and spos is not None and not (is_parent_rec or rec_changed or loc_any): add_record()
    loc_stems = {stemcf(Path(p["name"])) for p in getattr(sc, "parsed", ()) if g2(p, "record", "localized")}
    def table(path, kind):
        try: return tr.parse_strings(path.read_bytes(), kind)
        except _READ_ERRORS: return
    for rel, (mod, path) in sitems(winners):
        if mod == _FM and wraps(rel, "strings/", _QT3):
            kind = rel.rsplit(".", 1)[-1]
            src_mod = _src_mod(sc, rel, mod)
            orig_tbl = None
            m = _QR103.fullmatch(rel)
            cur_tbl = table(path, kind)
            if (known := m and vin(m, 1, loc_stems)) and cur_tbl is not None and (op := _orig_prov(sc, rel)) is not None: orig_tbl = table(op, kind)
            if orig_tbl is None or set(orig_tbl) != set(cur_tbl) or cur_tbl == orig_tbl: out.append(_row('{} ({})'.format(rel, src_mod), "", src_mod,
                    "localized_strings", rel, unv=checked))
            for sid, rraw in (cur_tbl or {}).items():
                text = _tra_decode_text(rraw)
                oraw = og(orig_tbl, sid)
                flags = {"unv": checked}
                if known:
                    if (rel, sid) in seen_sids or oraw == rraw: continue
                    src = _tra_decode_text(oraw) if oraw is not None else None
                    laundered = bool(oraw is not None and src == text and tr._raw_untrusted(oraw, text))
                    unv = _unv_pair(vt, "localized_strings", (rel, sid), src,
                            text) or (laundered and checked and gne(gd(vt, "localized_strings"), (rel, sid), (src, text)))
                    flags = {"unv": unv, "drift": _od(src, text), "_raw_corrupt": _corrupt(rraw, text) or laundered}
                out.append(_row(f"{rel} #{sid}", text, src_mod, "localized_strings", rel, f"#{sid}", record="strings", subrecord=kind, **flags))
    return out
class _JObj(list): pass
def _json_str_leaves(obj):
    if is_text(obj): yield obj
    elif isinstance(obj, (dict, list)):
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
    def tail(m): return m[3][len(m[3].rstrip(" \t")):]
    def allowed(a, b): return a == b or bool((ma := _tra__INI_PAIR.fullmatch(a)) and (mb := _tra__INI_PAIR.fullmatch(b)) and ma.group(1) == mb.group(1) and tail(ma) == tail(mb) and allow_key(ma.group(2).rstrip(" \t"), False))
    leaks = [a for a, b in zip(cl, ol) if not allowed(a, b)]
    return not leaks, leaks
def _check_fill_line(cur_raw, orig_raw, rx):
    cl = _tra__txt_lines(cur_raw)
    if orig_raw is None or lne(cl, len(ol := _tra__txt_lines(orig_raw))):
        return False, cl if orig_raw is None else excl(cl, set(ol))
    def ok(a, b): return (ma := rx.fullmatch(a)) and (mb := rx.fullmatch(b)) and veq(ma, 1, mb[1]) and ma.groups()[2:] == mb.groups()[2:]
    leaks = [a for a, b in zip(cl, ol) if a != b and not ok(a, b)]
    return not leaks, leaks
def _desc_ini_values(sc):
    out = []
    for rel, (mod, path) in sitems(_attr(sc, "winners")):
        if rel.endswith("_desc.ini") and "/" not in rel:
            with suppress(OSError, ValueError):
                for r in tr.parse_desc_ini(_tra__decode_data(rbytes(path))):
                    if r.get("text"): out.append(_row('{} {} ({})'.format(rel, r['key'], mod), r["text"], mod, "desc_ini", rel, r["key"]))
    return out
def _mcm_values(sc, vt=None):
    out = []
    def add(text="", **flags): out.append(_row('{} ({})'.format(rel, src_mod), text, src_mod, "mcm_config", rel, None, **flags))
    for rel, (mod, path) in sitems(sc.winners):
        if wraps(rel, "mcm/config/", ".json"):
            filled = mod == _FM
            src_mod = _src_mod(sc, rel, mod)
            orig_raw = None
            orig_v = None
            if filled and (op := _orig_prov(sc, rel)) is not None:
                with suppress(OSError, ValueError): orig_v = list(tr.mcm_display_strings(tr._load_json_dups(orig_raw := _tra__decode_data(op.read_bytes()))[0]))
            try:
                raw_b = path.read_bytes()
                bad_enc = not filled and _tra__decode_utf8(raw_b) is None
                cur_raw = raw_b.decode("utf-8-sig") if filled else _tra__decode_data(raw_b)
                doc, dups = _tra__load_json_dups(cur_raw)
                cur_v = list(_tra_mcm_display_strings(doc))
                for i, t in enumerate(cur_v):
                    s = orig_v[i] if orig_v is not None and leq(orig_v, len(cur_v)) else None
                    add(t, _raw_corrupt=bad_enc, drift=filled and _od(s, t), unv=filled and _unv_pair(vt, "mcm_config", (rel, i), s, t))
                if filled:
                    ok_j, leaks = _check_fill_json(cur_raw, orig_raw, lambda k, il: cfeq(k, "options") if il else cfin(k, tr._MCM_TEXT_KEYS))
                    for s in leaks: add(s, unv=vt is not None)
                    if not ok_j or not cur_v or orig_v is None or cur_v == orig_v: add(unv=vt is not None)
                else:
                    for dk, dv in dups:
                        for t in _tra_mcm_display_strings({dk: dv}): add(t, _raw_corrupt=bad_enc)
                    if bad_enc and not cur_v and not dups: add(_raw_corrupt=True)
            except _E_OV: add(**({"unv": vt is not None} if filled else {"_raw_corrupt": True}))
    return out
def _pex_values(sc, vt=None):
    out = []
    def add(tag, text="", formid="-", *, drift=False, unv=vt is not None): out.append(_row(f"{rel} {tag}", text, src_mod, "pex_notifications", rel, formid, drift=drift, unv=unv))
    for rel, (mod, path) in sitems(_attr(sc, "winners")):
        if mod == _FM and wraps(rel, "scripts/", ".pex"):
            src_mod = _src_mod(sc, rel, mod)
            op = _orig_prov(sc, rel)
            whole = f"({src_mod})"
            try:
                s_raw = path.read_bytes()
                ss, sp_s, se = _tra__pex_string_table(s_raw)
                if op is not None:
                    o_raw = op.read_bytes()
                    os_, op_s, oe = _tra__pex_string_table(o_raw)
            except _READ_ERRORS:
                add(whole)
                continue
            if op is None:
                add(whole)
                for i, sr in enumerate(sp_s): add(f"#{i}", _tra_decode_text(sr), f"#{i}")
            elif s_raw[:ss] != o_raw[:os_] or s_raw[se:] != o_raw[oe:] or lne(sp_s, len(op_s)):
                add(whole)
                o_set = set(op_s)
                for i, sr in enumerate(sp_s):
                    if sr not in o_set and (txt := _tra__decode_utf8(sr)) is not None: add(f"#{i}", txt, f"#{i}")
            else:
                for i, (sr, or_) in enumerate(zip(sp_s, op_s)):
                    if sr == or_: continue
                    try: txt, src = sr.decode(), or_.decode()
                    except UnicodeDecodeError: add(f"#{i}", formid=f"#{i}")
                    else: add(f"#{i}", txt, f"#{i}", drift=_od(src, txt), unv=_unv_pair(vt, "pex_notifications", (rel, i), src, txt))
                if sp_s == op_s: add(whole)
    return out
def _raw_keys(sc, runtime_keys, strings, mcm=None, skse=(), tl=()):
    found = {}
    for rows, always in ((_mcm_values(sc) if mcm is None else mcm, False), (strings, False), (skse, False), (tl, True)):
        for where, text, _ in rows:
            if is_text(text) and (m := _KEY.match(text.strip())):
                full = "$" + vstrip(m, 1)
                if always or not {full.casefold(), _QR2000.sub("{}", full).casefold(),
                        cfk(full.split("{"), 0)} & runtime_keys: push(found, full, where)
    return found
def _book_font_parts(text):
    hw = []
    norm = []
    stack = []
    pos = 0
    for m in _QR105.finditer(text):
        (hw if stack and stack[-1] else norm).append(text[pos:m.start()])
        if (tok := m[0]).startswith("</"):
            if stack: stack.pop()
        else: stack.append("handwritten" in tok.casefold() if _QR106.search(tok) else bool(stack and stack[-1]))
        pos = m.end()
    (hw if stack and stack[-1] else norm).append(text[pos:])
    return j0(hw), j0(norm)
def _skse_values(sc, vt):
    out = []
    checked = vt is not None
    def add(text="", formid=None, *, surface, tag="", **flags): out.append(_row(('%s%s (%s)' % (rel, tag, src_m)), text, src_m, surface, rel, formid, **flags))
    def text_of(path):
        try: return path.read_bytes().decode("utf-8-sig") if path is not None else None
        except _E_OU: return
    def values_of(path):
        try: return _tra_iter_skse_tween_values(rel, path)
        except _E_OV: return _QT102
    for rel, (mod, path) in sitems(sc.winners):
        filled = mod == _FM
        zhtw = rel == _tra__CS_ZHTW
        if not filled and rel == _tra__CS_EN and _tra__CS_ZHTW in sc.winners: continue
        fb = _tra__CS_EN if zhtw else None
        src_m = _src_mod(sc, rel, mod, fb)
        op = _orig_prov(sc, rel, fb) if filled else None
        (orig_surf, orig_vs), (surf, vs) = values_of(op) if op else _QT102, values_of(path)
        spec = tr._skse_ui_spec(rel)
        is_st = bool(surf or orig_surf or _QR107.fullmatch(rel) or spec is not None)
        if filled and rel == _tra__CS_EN: add(formid="-", surface="skse_ui", unv=True)
        if surf:
            shown = len(out)
            for i, (k, v) in enumerate(vs):
                s = sub2(orig_vs, i, 1) if orig_vs is not None and leq(orig_vs, len(vs)) and sub2(orig_vs, i, 0) == k else None
                tv = as_str(v)
                if (vis := is_text(v) and bool(v.strip())) or (filled and (s is None or v != s)):
                    add(tv, k, surface=surf, tag=f" {k}", drift=filled and vis and not _tra_is_translation_key(v) and _od(s, tv), unv=filled and _unv_pair(vt, surf, (rel, i), s, v))
            bare = leq(out, shown)
            if filled and rel.endswith(_QT2):
                orig_cs_zh = _orig_prov(sc, rel) if zhtw else None
                cs_from_en = zhtw and orig_cs_zh is None
                allow_k = (lambda k, il: not il and k in _QT300) if surf == "tween_json" else (lambda k,
                    il: not il and (p := _tra_skse_ui_pattern(_tra__CS_EN if cs_from_en else rel)) is not None and rx_b(p, k))
                cur_raw = text_of(path)
                orig_raw = text_of(op)
                if cur_raw is None: ok_j, leaks = (False, [])
                elif spec and veq(spec, 0, "line"): ok_j, leaks = _check_fill_line(cur_raw, orig_raw, spec[1])
                elif rel.endswith(".json"): ok_j, leaks = _check_fill_json(cur_raw, orig_raw, allow_k, cs_from_en=cs_from_en, allow_orig_dups=True)
                else: ok_j, leaks = _check_fill_ini(cur_raw, orig_raw, allow_k)
                for s in leaks: add(s, surface=surf, unv=checked)
                bare = bare and not leaks
                if not ok_j or not vs or orig_vs is None or vs == orig_vs or src_m == "(overwrite)": add(formid="-", surface=surf, unv=checked)
            if filled and bare and (orig_vs is None or orig_vs): add(formid="-", surface=surf, unv=checked)
        elif is_st:
            bad_s = orig_surf or ("tween_json" if rel.startswith("interface/tweenoptions/") else "skse_ui")
            if filled:
                add(formid="-", surface=bad_s, unv=checked)
                continue
            shown = len(out)
            raw_ok_ini = False
            with suppress(OSError, ValueError):
                raw_ok_ini = rel.endswith(".ini") and all(ln.lstrip().startswith((b";", b"#")) or _tra__decode_utf8(ln) is not None for ln in path.read_bytes().splitlines())
                for k, v in _tra_iter_skse_tween_values(rel, path, fallback=True)[1]:
                    if is_text(v) and v.strip() and not (raw_ok_ini and _tra_keep_source_reason(v)): add(v, k, surface=bad_s, tag=f" {k}", _raw_corrupt=True)
            if leq(out, shown) and not raw_ok_ini: add(surface=bad_s, _raw_corrupt=True)
    return out
def _record_key(gap): return gap.get("origin"), gap.get("object_id")
@_tra_owner_terms.one_stat_per_run()
def verify_final_winners(ctx, *, allowlist_path=None, scan=None, language="english", sample_limit=40, simplified_only=None, glyphs=None):
    learned = pf(ctx, "modops-translate-dictionary.json") if ga(ctx, "profile_dir") else None
    dictionary = learned if learned is not None and isf(learned) else tr.ROOT / "config/cht-dictionary.json"
    sc = scan if scan is not None else tr._scan_with_prior_fill(ctx, dictionary)[0]
    (entries, allow_problems), ucfg = load_allowlist(allowlist_path), tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules)
    listed = _allowlist_matcher(entries)
    left, kept, allowed, vt, vt_auto, parsed = [], 0, 0, ga(sc, "validated_targets"), False, getattr(sc, "parsed", ())
    fill_archives = [a for a in gseq(_attr(sc, "runtime"), "loaded_archives") if is_dict(a) and geq(a, "mod", _FM)]
    if vt is None and ga(ctx, "mo2") is not None and (fill_archives or any(geq(p, "mod", _tra_FILL_MOD) for p in parsed) or any(m == _tra_FILL_MOD for m,
        _ in _attr(sc, "winners").values())):
        merged = tr.prior_dictionary(sc, tr.load_dictionary(dictionary))[0]
        vt = tr._validated_installed_fill_targets(sc, {**tr._id_exact_entries(merged), **tr._usable_fill_dictionary(sc, merged)[0]})
        vt_auto = True
    strings = _winning_strings(sc, vt, (final := _winning_text(sc)))
    simplified = tr.SIMPLIFIED_ONLY if simplified_only is None else frozenset(simplified_only)
    fsp = _attr(sc, "fill_source_positions")
    rw = _attr(sc, "record_winners")
    fp = {p["path"] for p in parsed if geq(p, "mod", _FM)}
    unv_rec = {rk for rk, wp in rw.items() if wp in fp and rk not in fsp}
    unv_h = [g for g in getattr(sc, "heal_gaps", ()) if _record_key(g) in unv_rec]
    unv_fill = [(w, t, m) for w, t, m in strings if geq(m, "mod", _FM) and (vt is not None or not listed(m))]
    unv = [g for g in (*getattr(sc, "refill_gaps", ()), *unv_h) if _record_key(g) not in fsp] + [{**m, "class": c} for _, t,
            m in unv_fill if (c := tr.scan_class(t, None)) in _QT972]
    def pending(gaps, classes): return [*(g for g in gaps if not (vt_auto and tr._validated_pair(g["text"], _gap_vt(g, vt)))),
            *(g for g in unv if vin(g, "class", classes))]
    for gap in pending(sc.gaps, _QT1):
        if vnin(gap, "class", _QT1): continue
        if _tra_keep_source_reason(gap["text"]): kept += 1
        elif listed(gap): allowed += 1
        else: left.append(gap)
    japanese = [g for g in pending(getattr(sc, "japanese_gaps", ()), ("JA",)) if not _tra_keep_source_reason(g["text"]) and not listed(g)]
    patch, (files, file_problems, runtime_keys, tl_values), mcm, pex_vals = _patch_checks(sc, final), _translation_files(sc, language, vt), _mcm_values(sc, vt), _pex_values(sc, vt)
    for a in fill_archives: pex_vals.append(_row(Path(gs_o(a, "path")).name or _tra_FILL_MOD, "", _tra_FILL_MOD, "pex_notifications", gs_o(a, "path"),
            unv=True))
    for p in parsed:
        if geq(p, "mod", _FM) and (not tr._is_generated_fill(p) or not sub2(p, "record", "records")):
            pex_vals.append(_row(gor(p, "name", _FM), "", _FM, "plugin_text", gstr(p, "name"), unv=True))
    skse_vals = _skse_values(sc, vt)
    desc_vals = _desc_ini_values(sc)
    raw = _raw_keys(sc, runtime_keys, strings, mcm, skse_vals, tl_values)
    every = (strings + tl_values + [x for x in mcm if not _tra_is_translation_key(x[1]) or vget(x, 2, "_raw_corrupt")]
             + [x for x in skse_vals if not _tra_is_translation_key(x[1]) or vget(x, 2, "_unv_target") or vget(x, 2, "_raw_corrupt")]
             + pex_vals + desc_vals)
    unv_n = sum(1 for _, _, m in (*strings, *tl_values, *mcm, *skse_vals, *pex_vals) if m.get("_unv_target")) + max(len(unv_fill), len(unv_rec))
    every = [x for x in every if not listed(x[2])]
    leak = cc.leak_counts([t for _, t, _ in every], simplified)
    gate_problems = [f"UNVERIFIED_FILL_OVERRIDE: {unv_n} winning fill override(s) lack a verified source or target"] if unv_n else []
    def healed(flag): return [(f"{g.get('plugin')} {g.get('formid')}", g["text"]) for g in unv_h if flag(g) and not listed(g)]
    moji = [(w, t) for w, t, m in every if tr.is_mojibake_text(t) or m.get("_raw_corrupt")] + healed(lambda g: g.get("corrupted_source"))
    dm = {}
    def _dr(t, sf):
        if (v := dm.get(dk := (t, sf))) is None:
            v = dm[dk] = tr.taiwan_unify(t, surface=sf, cfg=ucfg) != t and not cc.script_class(t, simplified)
        return v
    drift = [
        (w, t) for w, t, m in every
        if m.get("_owner_drift") or _dr(t, "vmad" if vin(m, "surface", _QT_VMS) or geq(m, "subrecord", "VMAD") else "plugin")
    ] + healed(lambda g: "unified" in g)
    fonts = {**dict.fromkeys(_QT301, glyphs), "declared": {"ui", "book",
        "handwritten"}} if glyphs is not None else extract_profile_font_glyphs(sc)
    missing = set()
    glyph_rows = []
    if fonts is not None:
        book = fonts["book"]
        smf_ui = fonts["smf"] & fonts["ui"]
        gm = {}
        book_hw = fonts["handwritten"] if "handwritten" in (fonts.get("declared") or set()) else (fonts["handwritten"] or book)
        def font_for(w, m):
            if w.endswith(" BOOK.DESC"): return "book", book
            if vne(m, "surface", "skse_ui"): return "ui", fonts["ui"]
            p = gcf(m, "plugin")
            return (("smf_ui", smf_ui) if p.startswith("skse/plugins/followerequipcontrol/")
                    else ("smf", fonts["smf"]) if p.startswith("skse/plugins/sksemenuframeworkstrings")
                    else ("cs_en", fonts["cs_en"]) if p == _tra__CS_EN
                    else ("cs", fonts["cs"]) if p.startswith("skse/plugins/communityshaders/") else ("ui", fonts["ui"]))
        for w, t, m in every:
            if w.endswith(" BOOK.DESC") and "handwritten" in t.casefold():
                if (gone := gm.get(gk := (t, "bh"))) is None:
                    hw, nm = _book_font_parts(t)
                    gone = gm[gk] = sorted(set(_con_missing_glyphs(hw, book_hw)) | set(_con_missing_glyphs(nm, book)))
            else:
                fk, fset = font_for(w, m)
                if (gone := gm.get(gk := (t, fk))) is None: gone = gm[gk] = _con_missing_glyphs(t, fset)
            if gone:
                missing.update(gone)
                ap_d(glyph_rows, 'where missing', w, j0(gone))
    d = tr.desc_ini_report(_attr(sc, "winners"))
    counts = {
        "retranslate_left": sum(r["count"] for r in tr.rejected_rows(sc)) if _attr(sc, "rejected") else 0,
        "desc_ini_english_left": d["english_left"], "english_left": len(left),
        "japanese_left": max(len(japanese), leak["japanese_left"]), "korean_left": leak["korean_left"],
        "simplified_left": leak["simplified_left"], "cyrillic_left": g0(leak, "cyrillic_left"),
        "english_kept_source": kept, "english_allowlisted": allowed, "translation_files": len(files),
        "translation_file_problems": len(file_problems), "raw_keys": len(raw),
        "raw_key_uses": sum(map(len, raw.values())), "conflict_patch_records": patch["records"],
        "conflict_patch_english": vl(patch, "english"), "allowlist_problems": len(allow_problems),
        "missing_glyphs": len(missing), "mojibake_left": len(moji), "taiwan_unify_left": len(drift),
    }
    try: script_leak_gate(counts)
    except RuntimeError as exc: gate_problems.append(str(exc))
    if missing: gate_problems.append('CHT_GLYPH_MISSING: {} glyphs: {}'.format(len(missing), j0(sorted(missing)[:32])))
    if moji: gate_problems.append('MOJIBAKE_LEFT: %s corrupted/mojibake strings left' % len(moji))
    if drift: gate_problems.append('TAIWAN_TERM_DRIFT: %s non-unified strings left' % len(drift))
    def samples(gaps): return [{k: g.get(k, "-") for k in _QT0} for g in gaps[:sample_limit]]
    def top(field): return Counter(plki(left, field))
    return {
        "ok": not (left or japanese or d["english_left"] or file_problems or raw or patch["english"] or allow_problems or gate_problems),
        **mk("schema profile plugins_scanned counts gate_problems by_surface top_mods top_plugins samples japanese_samples conflict_patch "
             "translation_problems raw_key_samples allowlist_problems missing_glyph_samples mojibake_samples taiwan_unify_samples desc_ini",
             SCHEMA, ctx.profile, len(sc.parsed), counts, gate_problems, dict(top("surface")), top("mod").most_common(15),
             top("plugin").most_common(15), samples(left), samples(japanese), patch, file_problems,
             {k: v[:3] for k, v in sitems(raw)[:sample_limit]}, allow_problems, glyph_rows[:sample_limit],
             moji[:sample_limit], drift[:sample_limit], d),
    }
