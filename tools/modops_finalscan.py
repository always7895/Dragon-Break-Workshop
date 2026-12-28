from contextlib import suppress
import configparser, json, lzma, os, re, struct, zlib
from collections import Counter
from pathlib import Path
import modops_contracts_leaf as cc
from modops_size import load_order_master_digest
import modops_translate as tr
from modops_shared import _err, is_dict, is_text, read_json
from modops_shared import load_consts
load_consts(globals(), "finalscan_c")
SCHEMA = "modops.finalscan.v1"
LEAK_CODES = _QT11
def script_leak_gate(counts):
    for key, code in LEAK_CODES:
        if counts.get(key, 0): raise RuntimeError(f"{code}: {counts[key]} winning strings leak")
_READ_ERRORS = (OSError, ValueError, struct.error)
_DECODE_ERRORS = (ValueError, struct.error, zlib.error, lzma.LZMAError)
def _attr(obj, name): return getattr(obj, name, None) or {}
def _whole_swf(ok):
    if not ok: raise ValueError("truncated SWF")
def _swf_glyphs(data): return set().union(*(glyphs for _, glyphs in _swf_fonts(data)))
def _swf_fonts(data):
    _whole_swf(len(data) >= 8)
    if data[:3] == b"CWS": data = data[:8] + zlib.decompress(data[8:])
    elif data[:3] == b"ZWS":
        _whole_swf(len(data) >= 17)
        data = data[:8] + lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(data[12:17] + b"\xff" * 8 + data[17:])  # unknown size: accepts streams with or without an end marker
    elif data[:3] != b"FWS": raise ValueError("not a SWF file")
    _whole_swf(len(data) >= 9 and len(data) >= struct.unpack_from("<I", data, 4)[0])
    pos = 12 + (5 + 4 * (data[8] >> 3) + 7) // 8
    out = []
    while pos + 2 <= len(data):
        code, length = divmod(struct.unpack_from("<H", data, pos)[0], 64)
        pos += 2
        if length == 0x3F:
            _whole_swf(pos + 4 <= len(data))
            length, pos = struct.unpack_from("<I", data, pos)[0], pos + 4
        tag_end = pos + length
        _whole_swf(tag_end <= len(data))
        if code in _QT100:
            _whole_swf(length >= 5 and (at := pos + 5 + data[pos + 4]) + 2 <= tag_end)
            if (n := struct.unpack_from("<H", data, at)[0]):
                wide_off = data[pos + 2] & 0x08
                wide_code = data[pos + 2] & 0x04 or code == 75
                off_w = 4 if wide_off else 2
                code_w = 2 if wide_code else 1
                off_pos = at + 2 + n * off_w
                _whole_swf(off_pos + off_w <= tag_end)
                codes = at + 2 + struct.unpack_from("<I" if wide_off else "<H", data, off_pos)[0]
                _whole_swf(off_pos + off_w <= codes <= tag_end - n * code_w)
                out.append((data[pos + 5:pos + 5 + data[pos + 4]].rstrip(b"\0").decode("utf-8", "replace"), set(map(chr, struct.unpack_from(f"<{n}{'H' if wide_code else 'B'}", data, codes)))))
        if code == 0: return out
        pos = tag_end
    raise ValueError("truncated SWF")
_TTF_CACHE = {}
def _ttf_glyphs(data):
    offs = (struct.unpack_from(">I", data, 12) if struct.unpack_from(">I", data, 8)[0] else ()) if data[:4] == b"ttcf" else (0,)
    out = set()
    for head in offs:
        tables = {data[head + 12 + 16 * i:head + 16 + 16 * i]: struct.unpack_from(">I", data, head + 20 + 16 * i)[0] for i in range(struct.unpack_from(">H", data, head + 4)[0])}
        base = tables[b"cmap"]
        for i in range(struct.unpack_from(">H", data, base + 2)[0]):
            pid, eid, off = struct.unpack_from(">HHI", data, base + 4 + 8 * i)
            if pid != 0 and (pid, eid) not in _QT10: continue
            sub = base + off
            if (fmt := struct.unpack_from(">H", data, sub)[0]) == 4:  # shortcut: glyph-0 holes inside a segment count as covered, decode idRangeOffset if a font relies on them
                n = struct.unpack_from(">H", data, sub + 6)[0] // 2
                ends = struct.unpack_from(f">{n}H", data, sub + 14)
                starts = struct.unpack_from(f">{n}H", data, sub + 16 + 2 * n)
                out.update(chr(c) for s, e in zip(starts, ends) for c in range(s, min(e, 0xFFFE) + 1))
            elif fmt == 12:
                for g in range(struct.unpack_from(">I", data, sub + 12)[0]):
                    s, e = struct.unpack_from(">2I", data, sub + 16 + 12 * g)
                    out.update(map(chr, range(s, min(e, 0x10FFFF) + 1)))
    return out
def _cached_ttf(p):
    try:
        key = (str(p), (st := p.stat()).st_mtime_ns, st.st_size)
        if (g := _TTF_CACHE.get(key)) is None: g = _TTF_CACHE[key] = _ttf_glyphs(p.read_bytes())
        return g
    except (OSError, KeyError, struct.error, IndexError): return None
def _loose(sc, rel):
    ctx = sc.ctx
    hit = None
    for folder in ([ctx.game / "Data"] if getattr(ctx, "game", None) else []) + [ctx.mo2 / "mods" / m for m in sc.enabled] + [ctx.mo2 / "overwrite"]:
        if (folder / rel).is_file(): hit = folder / rel
    return hit
def _vfs_bytes(sc, rel, *, include_game_bsa=True, cache=None):
    if (w := _attr(sc, "winners").get(rel.casefold())) is not None: return w[1].read_bytes()
    if (hit := _loose(sc, rel)) is not None: return hit.read_bytes()
    ctx, cache = sc.ctx, ({} if cache is None else cache)
    loaded = _attr(sc, "runtime").get("loaded_archives")
    if loaded:
        bsas = [Path(a["path"]) for a in reversed(loaded) if is_dict(a) and a.get("path") and (include_game_bsa or a.get("mod") != tr.GAME_LABEL)]
    else:
        data_dir = ctx.game / "Data" if include_game_bsa and getattr(ctx, "game", None) else None
        seen = set()
        bsas = []
        for folder in [ctx.mo2 / "mods" / m for m in reversed(sc.enabled)] + ([data_dir] if data_dir else []):
            for bsa in [folder / "Skyrim - Interface.bsa"] if folder == data_dir else (sorted(folder.glob("*.bsa")) if folder.is_dir() else ()):
                if bsa.is_file() and (bk := bsa.name.casefold()) not in seen:
                    seen.add(bk)
                    bsas.append(bsa)
    for bsa in bsas:
        if not bsa.is_file(): continue
        if (inv := cache.get(bsa)) is None:
            try: inv = cache[bsa] = {r["name"].casefold(): r for r in tr._archives.bsa_inventory(bsa)}
            except _READ_ERRORS: inv = cache[bsa] = {}
        if (ent := inv.get(rel.casefold())) is not None:
            size = ent["length"]
            flags = ent["flags"]
            comp = bool(flags & 4) ^ bool(size & 0x40000000)
            with bsa.open("rb") as h:
                return tr._archives._member(
                    h, ent["offset"], size & 0x3fffffff, bsa.stat().st_size,
                    comp, bsa=True, embedded=bool(flags & 0x100), version=ent["version"],
                )
    return None
def extract_profile_font_glyphs(sc):
    if getattr(sc, "ctx", None) is None: return None
    bc, ctx = {}, sc.ctx
    def loose(rel): return _vfs_bytes(sc, rel, include_game_bsa=False, cache=bc)
    try: cfg_raw = loose("interface/fontconfig.txt")
    except (OSError, *_DECODE_ERRORS) as exc: raise ValueError(f"interface/fontconfig.txt: unreadable ({type(exc).__name__})") from exc
    if cfg_raw is None: return None
    sets, declared, folders = {"ui": set(), "book": set(), "handwritten": set()}, set(), [ctx.mo2 / "mods" / m for m in sc.enabled] + [ctx.mo2 / "overwrite"]
    def vfs_swf(rel, label=None):
        try: return _swf_glyphs(blob) if (blob := _vfs_bytes(sc, rel, cache=bc)) is not None else set()
        except (*_DECODE_ERRORS, IndexError) as exc: raise ValueError(f"{label or rel}: unreadable font SWF ({type(exc).__name__})") from exc
    def ttf_sets(sub, pattern):
        found = {}
        for root in (f / sub for f in folders if (f / sub).is_dir()): found.update((p.relative_to(root).as_posix().casefold(), p) for p in root.glob(pattern))
        return [g for p in found.values() if (g := _cached_ttf(p))]
    for lib in _FONTLIB.findall(cfg_raw.decode("utf-8-sig", "replace")):
        declared.add(kind := "handwritten" if "handwritten" in (rel := tr._resource_path(lib)) else "book" if "skyrimbooks" in rel else "ui")
        sets[kind] |= vfs_swf(rel, lib)
    if "book" not in declared: sets["book"] = set(sets["ui"])
    smf_en, smf_pri, cs_lang, cs_cjk = False, "", "", set()
    with suppress(OSError, *_DECODE_ERRORS, configparser.Error):
        if (ini := loose("skse/plugins/sksemenuframework.ini")) is not None:
            cp = configparser.ConfigParser(interpolation=None, strict=True)
            cp.read_string(ini.decode("utf-8-sig"))
            if fs_sec := next((s for s in cp.sections() if s.casefold() == "fonts"), None):
                smf_en, smf_pri = (cp.get(fs_sec, key, fallback="").strip().casefold() for key in _QT9)
                smf_en = smf_en == "true"
    smf_ttf = set().union(*(g if smf_en else {c for c in g if ord(c) < 0x2E80 or 0xE000 <= ord(c) <= 0xF8FF} for g in ttf_sets("SKSE/Plugins/fonts", "*.ttf")))
    cs_en = set().union(*ttf_sets("Interface/CommunityShaders/Fonts", "**/*.ttf"))
    sets["smf"] = vfs_swf("interface/fonts_en.swf") | smf_ttf | (vfs_swf("interface/fonts_cn.swf") if smf_en and smf_pri == "futura condensed (cn)" else set())
    with suppress(OSError, *_DECODE_ERRORS, AttributeError):
        if (su := loose("skse/plugins/communityshaders/settingsuser.json")) is not None:
            cs_lang = (json.loads(su.decode("utf-8-sig")).get("General") or {}).get("Language") or ""
    if cs_lang == "zh_TW":
        wf = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        cs_cjk = next((g for fn in _QT8 if (g := _cached_ttf(wf / fn))), set())
    sets["cs_en"], sets["cs"] = cs_en, cs_en | cs_cjk
    return {**sets, "all": set().union(*sets.values()), "declared": declared}
ALLOWLIST = Path(__file__).resolve().parents[1] / "config" / "final-english-allowlist.json"
def load_allowlist(path=None):
    if not (path := Path(path) if path else ALLOWLIST).is_file(): return [], []
    try: data = read_json(path)
    except (OSError, ValueError) as exc: return [], [f"allowlist {path.name}: {type(exc).__name__}: {exc}"]
    entries = []
    problems = []
    for i, entry in enumerate(data.get("entries", []) if is_dict(data) else []):
        if not is_dict(entry) or not str(entry.get("reason", "")).strip() or not any(entry.get(f) not in _QT101 for f in _MATCH_FIELDS):
            problems.append(f"allowlist entry {i}: needs a reason and a matcher field")
        else: entries.append(entry)
    return entries, problems
def _allowed(gap, entries):
    g = {f: str(gap.get(f, "")).casefold() for f in _MATCH_FIELDS[:-1]}
    return next((e["reason"] for e in entries if (e.get("text") in (None, "") or e["text"] == gap.get("text")) and all(str(e[f]).casefold() == g[f] for f in _MATCH_FIELDS[:-1] if e.get(f) not in (None, ""))), None)
def _allowlist_matcher(entries):
    by_t, by_p, by_s, wild = {}, {}, {}, []
    for e in entries:
        if e.get("text"): by_t.setdefault(e["text"], []).append(e)
        elif e.get("plugin"): by_p.setdefault(str(e["plugin"]).casefold(), []).append(e)
        elif e.get("surface"): by_s.setdefault(str(e["surface"]).casefold(), []).append(e)
        else: wild.append(e)
    return lambda g: bool(c := (
        *by_t.get(g.get("text"), ()), *by_p.get(str(g.get("plugin", "")).casefold(), ()),
        *by_s.get(str(g.get("surface", "")).casefold(), ()), *wild,
    )) and _allowed(g, c) is not None
def _winning_text(sc):
    owner = {}
    rows = {}
    for plugin in sc.parsed: owner.update(dict.fromkeys(plugin["record"]["records"], plugin))
    for plugin in sc.parsed:
        for item in plugin["record"]["texts"]:
            if owner.get(k := (item[0], item[1])) is plugin: rows.setdefault(k, []).append(item)
    return {k: (p, rows.get(k, [])) for k, p in owner.items() if k in rows or p.get("mod") == tr.FILL_MOD}
def _patch_checks(sc, final=None):
    final, out, patch_paths = _winning_text(sc) if final is None else final, {"records": 0, "texts": Counter(), "by_record": {}, "english": []}, {p["path"] for p in sc.parsed if tr._is_conflict_patch(p)}
    for key, owner in sc.fill_record_winners.items():
        if owner not in patch_paths or key not in final: continue
        plugin, texts = final[key]
        texts = [t for t in texts if t[2] in _QT7]
        if not texts: continue
        out["records"] += 1
        for origin, oid, rtype, sub, _, value in texts:
            raw = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))[0] if isinstance(value, int) else value
            if raw is None: continue
            text = tr.decode_text(raw)
            cls = tr.classify(text)
            out["texts"][cls] += 1
            out["by_record"][rtype] = out["by_record"].get(rtype, 0) + 1
            if (cls in _QT1 and not tr.keep_source_reason(text)) or tr.has_kana(text):
                out["english"].append({"formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub, "text": text, "plugin": plugin["name"]})
    out["texts"] = dict(out["texts"])
    return out
def _original(sc, rel, fallback_rel=None):
    return next((hit for key in (rel, fallback_rel) if key for hit in reversed(sc.providers.get(key, ())) if hit[0] != tr.FILL_MOD), _QT102)
def _src_mod(sc, rel, mod, fallback_rel=None): return mod if mod != tr.FILL_MOD else _original(sc, rel, fallback_rel)[0] or mod
def _orig_prov(sc, rel, fallback_rel=None): return _original(sc, rel, fallback_rel)[1]
def _od(s, t): return isinstance(s, str) and s != t and bool(hit := [r for r in tr.owner_terms.load_rules() if r.matches(s)]) and (tr.owner_terms.apply(s, t, hit) != t or bool(tr.owner_terms.missing_forms(s, t, hit)))  # only matching rules act
def _unv_pair(vt, surf, key, src, text):
    return vt is not None and (src is None or (src != text and vt.get(surf, {}).get(key) != (src, text) and not (tr.is_mojibake_text(src) and tr.repair_mojibake_text(src) == text)))
def _gap_vt(g, vt):
    s = g.get("surface")
    if s in _QT6:
        p = vt.get("plugin_text", {}).get((g.get("origin"), g.get("object_id"), g.get("subrecord"), g.get("n")))
        return vt.get("localized_strings", {}).get((g.get("strings_path"), g.get("string_id")), p) if g.get("strings_path") else p
    return vt.get(s, {}).get((g.get("plugin"), g.get("formid"), g.get("n")) if s == "translation_txt" else (g.get("plugin"), g.get("n")))
def _corrupt(raw, text): return tr._decode_utf8(raw) is None and (tr._is_corrupted_string(raw) or tr._raw_untrusted(raw, text))
def _row(where, text, mod, surface, plugin, formid="-", *, drift=False, unv=False, **extra):
    row = {"mod": mod, "surface": surface, "plugin": plugin, "text": text, "_owner_drift": drift, "_unv_target": unv, **extra}
    return where, text, row if formid is None else {**row, "formid": formid}
def _non_pairs(raw): return [ln for raw_ln in tr._txt_lines(raw[2:].decode("utf-16-le")) if (ln := raw_ln.lstrip("\ufeff")) and not (ln.startswith("$") and "\t" in ln)]
def _translation_files(sc, language, vt=None):
    rows, problems, runtime_keys, values = [], [], set(), []
    for rel in sorted(sc.winners):
        m = _FILE.match(rel)
        if not m or m.group(2) != "english": continue
        target_rel = rel[:-len("english.txt")] + language + ".txt"
        source = _orig_prov(sc, rel) or sc.winners[rel][1]
        row = {"file": rel, "runtime_file": target_rel, "provider": None, "problems": []}
        winner = sc.winners.get(target_rel)
        if winner is None: row["problems"].append("no winning counterpart for the runtime language")
        else:
            row["provider"] = winner[0]
            try:
                raw = winner[1].read_bytes()
                if not raw.startswith(b"\xff\xfe"): row["problems"].append("not UTF-16 LE with a BOM")
                else: raw[2:].decode("utf-16-le")
                keys, wanted = tr._parse_translation_txt_data(raw), tr._parse_translation_txt_data(tr.translation_source(sc, rel, source))
                if (missing := sorted(set(wanted) - set(keys))): row["problems"].append(f"{len(missing)} English key(s) missing, e.g. {', '.join(missing[:3])}")
                row["keys"] = len(keys)
            except (OSError, ValueError) as exc: row["problems"].append(_err(exc))
        problems.extend(f"{rel}: {p}" for p in row["problems"])
        rows.append(row)
    font_txts = None
    def add(where, text="", formid="-", *, drift=False, unv=vt is not None): values.append(_row(where, text, src_mod, "translation_txt", rel, formid, drift=drift, unv=unv))
    for rel, (mod, path) in sc.winners.items():
        m = _FILE.match(rel)
        filled = mod == tr.FILL_MOD
        if not (m and m.group(2) == language):
            if not (filled and rel.startswith("interface/") and rel.endswith(".txt") and not tr.skse_ui_pattern(rel)): continue
            try: raw_t = path.read_bytes()
            except OSError: raw_t = None
            if raw_t is not None and isinstance(path, Path):
                if font_txts is None: font_txts = {r: d for r, _i, d, _c in tr._cht_skse_font_fills(sc) if r.startswith("interface/") and r.endswith(".txt")}
                if rel in font_txts and raw_t == font_txts[rel]: continue
            src_mod = mod
            add(f"{rel} ({mod})")
            try: lines = () if raw_t is None else tr._txt_lines(tr._decode_data(raw_t))
            except ValueError: continue
            for ln in filter(None, lines): add(f"{rel} (rogue)", ln)
            continue
        ok_p, fb, cur_non, orig_non, extra_bad = True, None if language == "english" else rel[:-len(language + ".txt")] + "english.txt", None, None, False
        pairs, keys, src_mod, orig_pairs, plain = [], set(), _src_mod(sc, rel, mod, fb), None, None
        try:
            raw_b = path.read_bytes()
            pairs = tr._translation_txt_pairs(raw_b)
            if filled and (ok_p := raw_b.startswith(b"\xff\xfe")): cur_non = _non_pairs(raw_b)
            keys = {k for k, _ in pairs}
            runtime_keys |= keys
        except (OSError, ValueError): ok_p = False
        op_utf16 = True
        if filled and (op := _orig_prov(sc, rel, fb)):
            with suppress(OSError, ValueError):
                op_raw = op.read_bytes()
                op_utf16 = op_raw.startswith(b"\xff\xfe")
                ob = tr.translation_source(sc, rel, op)
                plain = tr._translation_txt_pairs(op_raw)
                orig_pairs = tr._translation_txt_pairs(ob)
                if ob.startswith(b"\xff\xfe"): orig_non = _non_pairs(ob)
        seq_bad = len(keys) != len(pairs) if orig_pairs is None else [k for k, _ in pairs] != [k for k, _ in orig_pairs]
        if filled:
            for bad_ln in (Counter(cur_non) - Counter(orig_non)).elements() if cur_non is not None and orig_non is not None else (cur_non or ()): add(f"{rel} (non-pair)", bad_ln)
            extra_bad = bool(cur_non) if orig_pairs is None else (cur_non != orig_non or (pairs == plain and op_utf16))
        occ = Counter()
        for i, (k, v) in enumerate(pairs):
            n, occ[k] = occ[k], occ[k] + 1
            s = orig_pairs[i][1] if orig_pairs is not None and not seq_bad else None
            add(f"{rel} {k}", v, k, drift=filled and _od(s, v), unv=filled and _unv_pair(vt, "translation_txt", (rel, k, n), s, v))
        if filled and (not ok_p or seq_bad or extra_bad or (orig_pairs is None and not keys)): add(f"{rel} ({src_mod})")
    return rows, problems, runtime_keys, values
def _vmad_leaks(vp, src_vp=None):
    import modops_vfs_engine as vfs
    vstrs = []
    try: vstrs = [tr.decode_text(s[2]) for s in tr._vmad_spans(vp, all_strings=True)]
    except (ValueError, struct.error): vstrs = _VMAD_RUN.findall(vp.decode("utf-8", "replace")) or [tr.decode_text(vp)]
    try:
        if tail := vp[vfs.parse_vmad(vp):]:
            src_tail = None
            if src_vp is not None:
                try: src_tail = src_vp[vfs.parse_vmad(src_vp):]
                except (ValueError, struct.error): src_tail = None
            if src_tail is None or tail != src_tail:
                found, i = [], 0
                while i + 2 <= len(tail):
                    n = struct.unpack_from("<H", tail, i)[0]
                    if 0 < n <= len(tail) - i - 2:
                        with suppress(UnicodeDecodeError):
                            s = tail[i + 2:i + 2 + n].decode("utf-8")
                            if s and all(ch.isprintable() or ch in "\r\n\t" for ch in s):
                                found.append(s)
                                i += 2 + n
                                continue
                    i += 1
                runs = _VMAD_RUN.findall(tail.decode("utf-8", "replace"))
                vstrs.extend([*found, *runs] or [tail.decode("utf-8", "replace")])
    except (ValueError, struct.error):
        if not vstrs: vstrs = [tr.decode_text(vp)]
    return list(dict.fromkeys(vstrs)) or [""]
def _parent_nontext_ok(plugin, src_p, key, pcache):
    kind = (plugin["record"]["rtypes"].get(key) or "").encode("latin-1")
    if kind not in tr._PARENT_FORM_IDS: return False
    try:
        fm, _fr, _fl, frows = tr._winning_parent_index(plugin["path"], pcache)
        sm, _sr, _sl, srows = tr._winning_parent_index(src_p["path"], pcache)
        fraw, sraw = frows.get((kind, key)), srows.get((kind, key))
        return fraw is not None and sraw is not None and tr._parent_semantic_record(fraw, kind, fm, lambda _p: b"") == tr._parent_semantic_record(sraw, kind, ([*sm, src_p["name"]] if len(sm) < 254 else sm), lambda _p: b"")
    except (OSError, ValueError, struct.error, zlib.error): return False
def _winning_strings(sc, vt=None, final=None):
    out, fsp, vt, by_pos, seen_sids, pcache, src_vmad = [], _attr(sc, "fill_source_positions"), (getattr(sc, "validated_targets", None) if vt is None else vt), {}, set(), {}, {}
    winners = _attr(sc, "winners")
    checked = vt is not None
    for key, (plugin, texts) in (_winning_text(sc) if final is None else final).items():
        is_fill, fid = plugin.get("mod") == tr.FILL_MOD, f"{key[0]}:{key[1]:06X}"
        spos = fsp.get(key) if is_fill else None
        src_p = plugin if spos is None else sc.parsed[spos]
        rec, src_rec = plugin["record"], src_p["record"]
        is_parent_rec = is_fill and any((gt, *key) in (rec.get("parents") or {}) for gt in _QT5)
        def add(record, sub="", text="", surface="plugin_text", *, tag="", unv=True, **extra):
            out.append(_row(f"{plugin['name']} {fid}{tag}", text, src_p.get("mod"), surface, src_p["name"], fid, unv=unv, record=record, subrecord=sub, **extra))
        def add_record(): add(src_rec["rtypes"].get(key, ""))
        def add_vmad(leaks):
            for leak in leaks: add(src_rec["rtypes"].get(key, "QUST"), "VMAD", leak, "vmad", tag=" VMAD")
        def differs(field): return (rec.get(field) or {}).get(key) != (src_rec.get(field) or {}).get(key)
        vps = (rec.get("vmad_payloads") or {}).get(key) or ()
        if checked and is_fill and spos is None:
            for vp in vps: add_vmad(_vmad_leaks(vp))
        if checked and spos is not None:
            if (by_rec := by_pos.get(spos)) is None:
                by_rec = by_pos[spos] = {}
                for it in src_rec["texts"]: by_rec.setdefault((it[0], it[1]), []).append(it)
            sm_p = [*(m.casefold() for m in src_rec["masters"]), src_p["name"].casefold()]
            if ([m.casefold() for m in rec["masters"][:len(sm_p)]] != sm_p or differs("nontext_digests")) and not (is_parent_rec and _parent_nontext_ok(plugin, src_p, key, pcache)): add_record()
            if differs("vmad_digests"):
                if (sv_map := src_vmad.get(src_p["path"])) is None: sv_map = src_vmad[src_p["path"]] = tr.read_plugin_text(src_p["path"], all_groups=True).get("vmad_payloads") or {}
                svps = sv_map.get(key) or ()
                add_vmad([s for i, vp in enumerate(vps) for s in _vmad_leaks(vp, svps[i] if i < len(svps) else None)] if vps else [""])
            elif differs("sub_counts"): add_record()
            have = {(s, n) for _, _, _, s, n, _ in texts}
            for _, _, rt, s, n, v in by_rec.get(key, ()):
                if (s, n) not in have:
                    if isinstance(v, int):
                        sk = tr.strings_kind(rt, s)
                        ow = _src_mod(sc, f"strings/{tr._stem(src_p['name'])}_english.{sk}".casefold(), tr.FILL_MOD)
                        v = sc.strings.lookup(src_p["name"], v, sk, ow)[0] if ow != tr.FILL_MOD else None
                    if v and (head := v.split(b"\0", 1)[0]) and not (rt == "GMST" and tr._ASSET_TEXT.search(head)): add(rt, s, tag=f" {rt}.{s}")
        rec_changed = loc_any = False
        for origin, oid, rtype, sub, n, value in texts:
            srel, raw, field, tag = None, value, (origin, oid, sub, n), f" {rtype}.{sub}"
            if isinstance(value, int):
                srel = f"strings/{tr._stem(plugin['name'])}_english.{tr.strings_kind(rtype, sub)}".casefold()
                seen_sids.add((srel, value))
                raw = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))[0]
            loc_fill = srel is not None and sc.winners.get(srel, (None,))[0] == tr.FILL_MOD
            if raw is None:
                if checked and srel and (is_fill or (loc_fill and tr._plugin_field_text(sc, src_p, field, original=True) is not None)): add(rtype, sub, tag=tag)
                continue
            text, filled, fill_edit = tr.decode_text(raw), is_fill or loc_fill, spos is not None or loc_fill
            loc_any = loc_any or loc_fill
            src, oraw, _ = tr._plugin_field_text(sc, src_p, field, original=True, with_raw=True) if fill_edit else _QT4
            if fill_edit and (text != src or (oraw is not None and raw != oraw)): rec_changed = True
            laundered = bool(fill_edit and oraw is not None and src == text and tr._raw_untrusted(oraw, text))
            if not filled or (fill_edit and src == text and not laundered):
                if sub == "VMAD" and not raw: continue
                if rtype == "GMST" and tr._ASSET_TEXT.search(raw.split(b"\0", 1)[0]): continue
                if sub == "VMAD" and not tr.is_translation_key(text) and (tr._skip_vmad_modname(sc, src_p.get("mod"), text) or tr._tab_stays(sc, plugin, (field[0], field[1], field[3]), text)): continue
            surf, tgt_k = ("localized_strings", (srel, value)) if spos is None else ("plugin_text", field)
            unv = checked and filled and (not fill_edit or _unv_pair(vt, surf, tgt_k, src, text) or (laundered and vt.get(surf, {}).get(tgt_k) != (src, text)))
            add(rtype, sub, text, "vmad" if sub == "VMAD" else "plugin_text", tag=tag, unv=unv, drift=fill_edit and _od(src, text), _raw_corrupt=_corrupt(raw, text) or laundered)
        if checked and spos is not None and not (is_parent_rec or rec_changed or loc_any): add_record()
    loc_stems = {Path(p["name"]).stem.casefold() for p in getattr(sc, "parsed", ()) if (p.get("record") or {}).get("localized")}
    def table(path, kind):
        try: return tr.parse_strings(path.read_bytes(), kind)
        except _READ_ERRORS: return None
    for rel, (mod, path) in sorted(winners.items()):
        if mod == tr.FILL_MOD and rel.startswith("strings/") and rel.endswith(_QT3):
            kind, src_mod, orig_tbl = rel.rsplit(".", 1)[-1], _src_mod(sc, rel, mod), None
            m = _QR103.fullmatch(rel)
            cur_tbl = table(path, kind)
            known = m and m.group(1) in loc_stems
            if known and cur_tbl is not None and (op := _orig_prov(sc, rel)) is not None: orig_tbl = table(op, kind)
            if orig_tbl is None or set(orig_tbl) != set(cur_tbl) or cur_tbl == orig_tbl: out.append(_row(f"{rel} ({src_mod})", "", src_mod, "localized_strings", rel, unv=checked))
            for sid, rraw in (cur_tbl or {}).items():
                text, oraw, flags = tr.decode_text(rraw), (orig_tbl or {}).get(sid), {"unv": checked}
                if known:
                    if (rel, sid) in seen_sids or oraw == rraw: continue
                    src = tr.decode_text(oraw) if oraw is not None else None
                    laundered = bool(oraw is not None and src == text and tr._raw_untrusted(oraw, text))
                    unv = _unv_pair(vt, "localized_strings", (rel, sid), src, text) or (laundered and checked and vt.get("localized_strings", {}).get((rel, sid)) != (src, text))
                    flags = {"unv": unv, "drift": _od(src, text), "_raw_corrupt": _corrupt(rraw, text) or laundered}
                out.append(_row(f"{rel} #{sid}", text, src_mod, "localized_strings", rel, f"#{sid}", record="strings", subrecord=kind, **flags))
    return out
class _JObj(list): pass
def _json_str_leaves(obj):
    if is_text(obj): yield obj
    elif isinstance(obj, (dict, list)):
        for v in obj.values() if is_dict(obj) else (v for _, v in obj) if isinstance(obj, _JObj) else obj: yield from _json_str_leaves(v)
def _check_fill_json(cur_raw, orig_raw, allow_key, *, cs_from_en=False, allow_orig_dups=False):
    def load(raw): return (json.loads(raw, object_pairs_hook=_JObj), ()) if allow_orig_dups else tr._load_json_dups(raw)
    try: cur_doc, cur_dups = load(cur_raw)
    except ValueError: return False, []
    leaks = [s for _, v in cur_dups for s in _json_str_leaves(v)]
    try: orig_doc = None if orig_raw is None else load(orig_raw)[0]
    except ValueError: orig_doc = None
    if orig_doc is None: return False, list(_json_str_leaves(cur_doc)) + leaks
    bad, cs_exp = bool(cur_dups), {"language": "繁體中文", "locale": "zh_TW"}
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
                bad, bm = True, dict(other)
                for k, v in rows:
                    if k in bm: walk(v, bm[k], k, False, sub_f)
                    else: leak(v)
        elif isinstance(a, list):
            if len(a) != len(b): leak(a)
            else:
                for x, y in zip(a, b): walk(x, y, "" if in_list else pk, True, sub_f)
        elif is_text(a):
            if a != cs_exp[pk] if cs_from_en and not in_list and not frozen and pk in cs_exp else a != b and (frozen or not allow_key(pk, in_list)): leak(a)
        elif a != b: bad = True
    walk(cur_doc, orig_doc)
    return not bad, leaks
def _check_fill_ini(cur_raw, orig_raw, allow_key):
    cl = tr._txt_lines(cur_raw)
    if orig_raw is None: return False, cl
    ol = tr._txt_lines(orig_raw)
    if len(cl) != len(ol): return False, [x for x in cl if x not in set(ol)]
    def tail(m): return m.group(3)[len(m.group(3).rstrip(" \t")):]
    def allowed(a, b): return a == b or bool((ma := tr._INI_PAIR.fullmatch(a)) and (mb := tr._INI_PAIR.fullmatch(b)) and ma.group(1) == mb.group(1) and tail(ma) == tail(mb) and allow_key(ma.group(2).rstrip(" \t"), False))
    leaks = [a for a, b in zip(cl, ol) if not allowed(a, b)]
    return not leaks, leaks
def _check_fill_line(cur_raw, orig_raw, rx):
    cl = tr._txt_lines(cur_raw)
    if orig_raw is None or len(cl) != len(ol := tr._txt_lines(orig_raw)):
        return False, cl if orig_raw is None else [x for x in cl if x not in set(ol)]
    ok = lambda a, b: (ma := rx.fullmatch(a)) and (mb := rx.fullmatch(b)) and ma[1] == mb[1] and ma.groups()[2:] == mb.groups()[2:]
    leaks = [a for a, b in zip(cl, ol) if a != b and not ok(a, b)]
    return not leaks, leaks
def _desc_ini_values(sc):
    out = []
    for rel, (mod, path) in sorted(_attr(sc, "winners").items()):
        if rel.endswith("_desc.ini") and "/" not in rel:
            with suppress(OSError, ValueError):
                for r in tr.parse_desc_ini(tr._decode_data(Path(path).read_bytes())):
                    if r.get("text"): out.append(_row(f"{rel} {r['key']} ({mod})", r["text"], mod, "desc_ini", rel, r["key"]))
    return out
def _mcm_values(sc, vt=None):
    out = []
    def add(text="", **flags): out.append(_row(f"{rel} ({src_mod})", text, src_mod, "mcm_config", rel, None, **flags))
    for rel, (mod, path) in sorted(sc.winners.items()):
        if rel.startswith("mcm/config/") and rel.endswith(".json"):
            filled, src_mod, orig_raw, orig_v = mod == tr.FILL_MOD, _src_mod(sc, rel, mod), None, None
            if filled and (op := _orig_prov(sc, rel)) is not None:
                with suppress(OSError, ValueError): orig_v = list(tr.mcm_display_strings(tr._load_json_dups(orig_raw := tr._decode_data(op.read_bytes()))[0]))
            try:
                raw_b = path.read_bytes()
                bad_enc = not filled and tr._decode_utf8(raw_b) is None
                cur_raw = raw_b.decode("utf-8-sig") if filled else tr._decode_data(raw_b)
                doc, dups = tr._load_json_dups(cur_raw)
                cur_v = list(tr.mcm_display_strings(doc))
                for i, t in enumerate(cur_v):
                    s = orig_v[i] if orig_v is not None and len(orig_v) == len(cur_v) else None
                    add(t, _raw_corrupt=bad_enc, drift=filled and _od(s, t), unv=filled and _unv_pair(vt, "mcm_config", (rel, i), s, t))
                if filled:
                    ok_j, leaks = _check_fill_json(cur_raw, orig_raw, lambda k, il: k.casefold() == "options" if il else k.casefold() in tr._MCM_TEXT_KEYS)
                    for s in leaks: add(s, unv=vt is not None)
                    if not ok_j or not cur_v or orig_v is None or cur_v == orig_v: add(unv=vt is not None)
                else:
                    for dk, dv in dups:
                        for t in tr.mcm_display_strings({dk: dv}): add(t, _raw_corrupt=bad_enc)
                    if bad_enc and not cur_v and not dups: add(_raw_corrupt=True)
            except (OSError, ValueError): add(**({"unv": vt is not None} if filled else {"_raw_corrupt": True}))
    return out
def _pex_values(sc, vt=None):
    out = []
    def add(tag, text="", formid="-", *, drift=False, unv=vt is not None): out.append(_row(f"{rel} {tag}", text, src_mod, "pex_notifications", rel, formid, drift=drift, unv=unv))
    for rel, (mod, path) in sorted(_attr(sc, "winners").items()):
        if mod == tr.FILL_MOD and rel.startswith("scripts/") and rel.endswith(".pex"):
            src_mod, op = _src_mod(sc, rel, mod), _orig_prov(sc, rel)
            whole = f"({src_mod})"
            try:
                s_raw = path.read_bytes()
                ss, sp_s, se = tr._pex_string_table(s_raw)
                if op is not None:
                    o_raw = op.read_bytes()
                    os_, op_s, oe = tr._pex_string_table(o_raw)
            except _READ_ERRORS:
                add(whole)
                continue
            if op is None:
                add(whole)
                for i, sr in enumerate(sp_s): add(f"#{i}", tr.decode_text(sr), f"#{i}")
            elif s_raw[:ss] != o_raw[:os_] or s_raw[se:] != o_raw[oe:] or len(sp_s) != len(op_s):
                add(whole)
                o_set = set(op_s)
                for i, sr in enumerate(sp_s):
                    if sr not in o_set and (txt := tr._decode_utf8(sr)) is not None: add(f"#{i}", txt, f"#{i}")
            else:
                for i, (sr, or_) in enumerate(zip(sp_s, op_s)):
                    if sr == or_: continue
                    try: txt, src = sr.decode("utf-8"), or_.decode("utf-8")
                    except UnicodeDecodeError: add(f"#{i}", formid=f"#{i}")
                    else: add(f"#{i}", txt, f"#{i}", drift=_od(src, txt), unv=_unv_pair(vt, "pex_notifications", (rel, i), src, txt))
                if sp_s == op_s: add(whole)
    return out
def _raw_keys(sc, runtime_keys, strings, mcm=None, skse=(), tl=()):
    found = {}
    for rows, always in ((_mcm_values(sc) if mcm is None else mcm, False), (strings, False), (skse, False), (tl, True)):
        for where, text, _ in rows:
            if is_text(text) and (m := _KEY.match(text.strip())):
                full = "$" + m.group(1).strip()
                if always or not {full.casefold(), re.sub(r"\{[^}]*\}", "{}", full).casefold(), full.split("{")[0].casefold()} & runtime_keys: found.setdefault(full, []).append(where)
    return found
def _book_font_parts(text):
    hw, norm, stack, pos = [], [], [], 0
    for m in _QR105.finditer(text):
        (hw if stack and stack[-1] else norm).append(text[pos:m.start()])
        if (tok := m.group(0)).startswith("</"):
            if stack: stack.pop()
        else: stack.append("handwritten" in tok.casefold() if _QR106.search(tok) else bool(stack and stack[-1]))
        pos = m.end()
    (hw if stack and stack[-1] else norm).append(text[pos:])
    return "".join(hw), "".join(norm)
def _skse_values(sc, vt):
    out, checked = [], vt is not None
    def add(text="", formid=None, *, surface, tag="", **flags): out.append(_row(f"{rel}{tag} ({src_m})", text, src_m, surface, rel, formid, **flags))
    def text_of(path):
        try: return path.read_bytes().decode("utf-8-sig") if path is not None else None
        except (OSError, UnicodeError): return None
    def values_of(path):
        try: return tr.iter_skse_tween_values(rel, path)
        except (OSError, ValueError): return _QT102
    for rel, (mod, path) in sorted(sc.winners.items()):
        filled = mod == tr.FILL_MOD
        zhtw = rel == tr._CS_ZHTW
        if not filled and rel == tr._CS_EN and tr._CS_ZHTW in sc.winners: continue
        fb = tr._CS_EN if zhtw else None
        src_m, op = _src_mod(sc, rel, mod, fb), _orig_prov(sc, rel, fb) if filled else None
        (orig_surf, orig_vs), (surf, vs) = values_of(op) if op else _QT102, values_of(path)
        spec = tr._skse_ui_spec(rel)
        is_st = bool(surf or orig_surf or _QR107.fullmatch(rel) or spec is not None)
        if filled and rel == tr._CS_EN: add(formid="-", surface="skse_ui", unv=True)
        if surf:
            shown = len(out)
            for i, (k, v) in enumerate(vs):
                s = orig_vs[i][1] if orig_vs is not None and len(orig_vs) == len(vs) and orig_vs[i][0] == k else None
                tv = v if is_text(v) else ""
                vis = is_text(v) and bool(v.strip())
                if vis or (filled and (s is None or v != s)):
                    add(tv, k, surface=surf, tag=f" {k}", drift=filled and vis and not tr.is_translation_key(v) and _od(s, tv), unv=filled and _unv_pair(vt, surf, (rel, i), s, v))
            bare = len(out) == shown
            if filled and rel.endswith(_QT2):
                orig_cs_zh = _orig_prov(sc, rel) if zhtw else None
                cs_from_en = zhtw and orig_cs_zh is None
                allow_k = (lambda k, il: not il and k in ("menuName", "top", "left", "right", "bottom")) if surf == "tween_json" else (lambda k, il: not il and (p := tr.skse_ui_pattern(tr._CS_EN if cs_from_en else rel)) is not None and bool(p.search(k)))
                cur_raw = text_of(path)
                orig_raw = text_of(op)
                if cur_raw is None: ok_j, leaks = False, []
                elif spec and spec[0] == "line": ok_j, leaks = _check_fill_line(cur_raw, orig_raw, spec[1])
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
                raw_ok_ini = rel.endswith(".ini") and all(ln.lstrip().startswith((b";", b"#")) or tr._decode_utf8(ln) is not None for ln in path.read_bytes().splitlines())
                for k, v in tr.iter_skse_tween_values(rel, path, fallback=True)[1]:
                    if is_text(v) and v.strip() and not (raw_ok_ini and tr.keep_source_reason(v)): add(v, k, surface=bad_s, tag=f" {k}", _raw_corrupt=True)
            if len(out) == shown and not raw_ok_ini: add(surface=bad_s, _raw_corrupt=True)
    return out
def _record_key(gap): return gap.get("origin"), gap.get("object_id")
@tr.owner_terms.one_stat_per_run()
def verify_final_winners(ctx, *, allowlist_path=None, scan=None, language="english", sample_limit=40, simplified_only=None, glyphs=None):
    learned = Path(ctx.profile_dir) / "modops-translate-dictionary.json" if getattr(ctx, "profile_dir", None) else None
    dictionary = learned if learned is not None and learned.is_file() else tr.ROOT / "config/cht-dictionary.json"
    sc = scan if scan is not None else tr._scan_with_prior_fill(ctx, dictionary)[0]
    (entries, allow_problems), ucfg = load_allowlist(allowlist_path), tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules)
    listed = _allowlist_matcher(entries)
    left, kept, allowed, vt, vt_auto, parsed = [], 0, 0, getattr(sc, "validated_targets", None), False, getattr(sc, "parsed", ())
    fill_archives = [a for a in _attr(sc, "runtime").get("loaded_archives", ()) if is_dict(a) and a.get("mod") == tr.FILL_MOD]
    if vt is None and getattr(ctx, "mo2", None) is not None and (fill_archives or any(p.get("mod") == tr.FILL_MOD for p in parsed) or any(m == tr.FILL_MOD for m, _ in _attr(sc, "winners").values())):
        merged = tr.prior_dictionary(sc, tr.load_dictionary(dictionary))[0]
        fill_d = {**tr._id_exact_entries(merged), **tr._usable_fill_dictionary(sc, merged)[0]}
        vt, vt_auto = tr._validated_installed_fill_targets(sc, fill_d), True
    strings = _winning_strings(sc, vt, (final := _winning_text(sc)))
    simplified = tr.SIMPLIFIED_ONLY if simplified_only is None else frozenset(simplified_only)
    fsp = _attr(sc, "fill_source_positions")
    rw = _attr(sc, "record_winners")
    fp = {p["path"] for p in parsed if p.get("mod") == tr.FILL_MOD}
    unv_rec = {rk for rk, wp in rw.items() if wp in fp and rk not in fsp}
    unv_h = [g for g in getattr(sc, "heal_gaps", ()) if _record_key(g) in unv_rec]
    unv_fill = [(w, t, m) for w, t, m in strings if m.get("mod") == tr.FILL_MOD and (vt is not None or not listed(m))]
    unv = [g for g in (*getattr(sc, "refill_gaps", ()), *unv_h) if _record_key(g) not in fsp] + [{**m, "class": c} for _, t, m in unv_fill if (c := tr.scan_class(t, None)) in ("EN", "CHS", "JA")]
    def pending(gaps, classes): return [*(g for g in gaps if not (vt_auto and tr._validated_pair(g["text"], _gap_vt(g, vt)))), *(g for g in unv if g["class"] in classes)]
    for gap in pending(sc.gaps, _QT1):
        if gap["class"] not in _QT1: continue
        if tr.keep_source_reason(gap["text"]): kept += 1
        elif listed(gap): allowed += 1
        else: left.append(gap)
    japanese = [g for g in pending(getattr(sc, "japanese_gaps", ()), ("JA",)) if not tr.keep_source_reason(g["text"]) and not listed(g)]
    patch, (files, file_problems, runtime_keys, tl_values), mcm, pex_vals = _patch_checks(sc, final), _translation_files(sc, language, vt), _mcm_values(sc, vt), _pex_values(sc, vt)
    for a in fill_archives: pex_vals.append(_row(Path(str(a.get("path", ""))).name or tr.FILL_MOD, "", tr.FILL_MOD, "pex_notifications", str(a.get("path", "")), unv=True))
    for p in parsed:
        if p.get("mod") == tr.FILL_MOD and (not tr._is_generated_fill(p) or not p["record"]["records"]):
            pex_vals.append(_row(p.get("name") or tr.FILL_MOD, "", tr.FILL_MOD, "plugin_text", p.get("name") or "", unv=True))
    skse_vals, desc_vals = _skse_values(sc, vt), _desc_ini_values(sc)
    raw = _raw_keys(sc, runtime_keys, strings, mcm, skse_vals, tl_values)
    every = (strings + tl_values + [x for x in mcm if not tr.is_translation_key(x[1]) or x[2].get("_raw_corrupt")]
             + [x for x in skse_vals if not tr.is_translation_key(x[1]) or x[2].get("_unv_target") or x[2].get("_raw_corrupt")]
             + pex_vals + desc_vals)
    unv_n = sum(1 for _, _, m in (*strings, *tl_values, *mcm, *skse_vals, *pex_vals) if m.get("_unv_target")) + max(len(unv_fill), len(unv_rec))
    every = [x for x in every if not listed(x[2])]
    leak = cc.leak_counts([t for _, t, _ in every], simplified)
    gate_problems = [f"UNVERIFIED_FILL_OVERRIDE: {unv_n} winning fill override(s) lack a verified source or target"] if unv_n else []
    def healed(flag): return [(f"{g.get('plugin')} {g.get('formid')}", g["text"]) for g in unv_h if flag(g) and not listed(g)]
    moji = [(w, t) for w, t, m in every if tr.is_mojibake_text(t) or m.get("_raw_corrupt")] + healed(lambda g: g.get("corrupted_source"))
    dm = {}
    drift = [
        (w, t) for w, t, m in every
        if m.get("_owner_drift") or dm.setdefault(
            (t, sf := "vmad" if m["surface"] in _QT_VMS or m.get("subrecord") == "VMAD" else "plugin"),
            tr.taiwan_unify(t, surface=sf, cfg=ucfg) != t and not cc.script_class(t, simplified),
        )
    ] + healed(lambda g: "unified" in g)
    fonts, missing, glyph_rows = {**dict.fromkeys(("ui", "book", "handwritten", "smf", "cs_en", "cs"), glyphs), "declared": {"ui", "book", "handwritten"}} if glyphs is not None else extract_profile_font_glyphs(sc), set(), []
    if fonts is not None:
        book, declared, smf_ui, gm = fonts["book"], fonts.get("declared") or set(), fonts["smf"] & fonts["ui"], {}
        book_hw = fonts["handwritten"] if "handwritten" in declared else (fonts["handwritten"] or book)
        def font_for(w, m):
            if w.endswith(" BOOK.DESC"): return "book", book
            if m["surface"] != "skse_ui": return "ui", fonts["ui"]
            p = (m.get("plugin") or "").casefold()
            return (("smf_ui", smf_ui) if p.startswith("skse/plugins/followerequipcontrol/")
                    else ("smf", fonts["smf"]) if p.startswith("skse/plugins/sksemenuframeworkstrings")
                    else ("cs_en", fonts["cs_en"]) if p == tr._CS_EN
                    else ("cs", fonts["cs"]) if p.startswith("skse/plugins/communityshaders/") else ("ui", fonts["ui"]))
        for w, t, m in every:
            if w.endswith(" BOOK.DESC") and "handwritten" in t.casefold():
                if (gone := gm.get(gk := (t, "bh"))) is None:
                    hw, nm = _book_font_parts(t)
                    gone = gm[gk] = sorted(set(cc.missing_glyphs(hw, book_hw)) | set(cc.missing_glyphs(nm, book)))
            else:
                fk, fset = font_for(w, m)
                if (gone := gm.get(gk := (t, fk))) is None: gone = gm[gk] = cc.missing_glyphs(t, fset)
            if gone:
                missing.update(gone)
                glyph_rows.append({"where": w, "missing": "".join(gone)})
    d = tr.desc_ini_report(_attr(sc, "winners"))
    counts = {
        "retranslate_left": sum(r["count"] for r in tr.rejected_rows(sc)) if _attr(sc, "rejected") else 0,
        "desc_ini_english_left": d["english_left"], "english_left": len(left),
        "japanese_left": max(len(japanese), leak["japanese_left"]), "korean_left": leak["korean_left"],
        "simplified_left": leak["simplified_left"], "cyrillic_left": leak.get("cyrillic_left", 0),
        "english_kept_source": kept, "english_allowlisted": allowed, "translation_files": len(files),
        "translation_file_problems": len(file_problems), "raw_keys": len(raw),
        "raw_key_uses": sum(map(len, raw.values())), "conflict_patch_records": patch["records"],
        "conflict_patch_english": len(patch["english"]), "allowlist_problems": len(allow_problems),
        "missing_glyphs": len(missing), "mojibake_left": len(moji), "taiwan_unify_left": len(drift),
    }
    try: script_leak_gate(counts)
    except RuntimeError as exc: gate_problems.append(str(exc))
    if missing: gate_problems.append(f"CHT_GLYPH_MISSING: {len(missing)} glyphs: {''.join(sorted(missing)[:32])}")
    if moji: gate_problems.append(f"MOJIBAKE_LEFT: {len(moji)} corrupted/mojibake strings left")
    if drift: gate_problems.append(f"TAIWAN_TERM_DRIFT: {len(drift)} non-unified strings left")
    def samples(gaps): return [{k: g.get(k, "-") for k in _QT0} for g in gaps[:sample_limit]]
    def top(field): return Counter(g[field] for g in left)
    return {"schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed), "ok": not (left or japanese or d["english_left"] or file_problems or raw or patch["english"] or allow_problems or gate_problems), "counts": counts, "gate_problems": gate_problems, "by_surface": dict(top("surface")), "top_mods": top("mod").most_common(15), "top_plugins": top("plugin").most_common(15), "samples": samples(left), "japanese_samples": samples(japanese), "conflict_patch": patch, "translation_problems": file_problems, "raw_key_samples": {k: v[:3] for k, v in sorted(raw.items())[:sample_limit]}, "allowlist_problems": allow_problems, "missing_glyph_samples": glyph_rows[:sample_limit], "mojibake_samples": moji[:sample_limit], "taiwan_unify_samples": drift[:sample_limit], "desc_ini": d}
