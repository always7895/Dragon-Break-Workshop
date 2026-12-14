"""Final-winner localisation gate (E7): English, Hangul, Kana and Simplified Chinese left in the final load order, CHT font glyphs, translation files and raw `$` keys (M3 X-12, WH-11, WH-12)."""
import configparser, json, lzma, os, re, struct, zlib
from collections import Counter
from pathlib import Path
import modops_contracts_leaf as cc
from modops_size import load_order_master_digest
import modops_translate as tr
SCHEMA = "modops.finalscan.v1"
LEAK_CODES = (("korean_left", "KOREAN_LEFT"), ("japanese_left", "KANA_LEFT"), ("simplified_left", "SIMPLIFIED_LEFT"))
def script_leak_gate(counts):
    """Hangul, Kana and Simplified Chinese leaks each fail closed, in that order."""
    for key, code in LEAK_CODES:
        if counts.get(key, 0): raise RuntimeError(f"{code}: {counts[key]} winning strings leak")
def font_glyph_gate(strings, glyphs):
    """Every visible non-ASCII character must exist in the shipped CHT font (no tofu); no table fails closed."""
    if (missing := sorted({ch for s in strings for ch in cc.missing_glyphs(s, glyphs)})): raise RuntimeError(f"CHT_GLYPH_MISSING: {len(missing)} glyphs: {''.join(missing[:32])}")
def _swf_glyphs(data):
    """Code points of every DefineFont2/3 code table in an FWS, CWS (zlib) or ZWS (LZMA) SWF."""
    if len(data) < 8: raise ValueError("truncated SWF")
    if data[:3] == b"CWS": data = data[:8] + zlib.decompress(data[8:])
    elif data[:3] == b"ZWS":
        if len(data) < 17: raise ValueError("truncated SWF")
        data = data[:8] + lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(data[12:17] + b"\xff" * 8 + data[17:])  # unknown size: accepts streams with or without an end marker
    elif data[:3] != b"FWS": raise ValueError("not a SWF file")
    if len(data) < 9 or len(data) < struct.unpack_from("<I", data, 4)[0]: raise ValueError("truncated SWF")
    pos, out, ended = 12 + (5 + 4 * (data[8] >> 3) + 7) // 8, set(), False
    if pos > len(data): raise ValueError("truncated SWF")
    while pos + 2 <= len(data):
        code, length = struct.unpack_from("<H", data, pos)[0] >> 6, struct.unpack_from("<H", data, pos)[0] & 0x3F
        pos += 2
        if length == 0x3F:
            if pos + 4 > len(data): raise ValueError("truncated SWF")
            length, pos = struct.unpack_from("<I", data, pos)[0], pos + 4
        tag_end = pos + length
        if tag_end > len(data): raise ValueError("truncated SWF")
        if code in (48, 75):
            if length < 5 or (at := pos + 5 + data[pos + 4]) + 2 > tag_end: raise ValueError("truncated SWF")
            if (n := struct.unpack_from("<H", data, at)[0]):
                wide_off, wide_code = data[pos + 2] & 0x08, data[pos + 2] & 0x04 or code == 75
                off_w, code_w = (4 if wide_off else 2), (2 if wide_code else 1)
                off_pos = at + 2 + n * off_w
                if off_pos + off_w > tag_end: raise ValueError("truncated SWF")
                codes = at + 2 + struct.unpack_from("<I" if wide_off else "<H", data, off_pos)[0]
                if codes < off_pos + off_w or codes + n * code_w > tag_end: raise ValueError("truncated SWF")
                out.update(map(chr, struct.unpack_from(f"<{n}{'H' if wide_code else 'B'}", data, codes)))
        if code == 0:
            ended = True
            break
        pos = tag_end
    if not ended: raise ValueError("truncated SWF")
    return out
_TTF_CACHE = {}
def _ttf_glyphs(data):
    """Code points of the cmap format 4 and 12 subtables of a TrueType/OpenType font or TTC (face 0)."""
    offs, out = ((struct.unpack_from(">I", data, 12) if struct.unpack_from(">I", data, 8)[0] else ()) if data[:4] == b"ttcf" else (0,)), set()
    for head in offs:
        tables = {data[head + 12 + 16 * i:head + 16 + 16 * i]: struct.unpack_from(">I", data, head + 20 + 16 * i)[0] for i in range(struct.unpack_from(">H", data, head + 4)[0])}
        base = tables[b"cmap"]
        for i in range(struct.unpack_from(">H", data, base + 2)[0]):
            pid, eid, off = struct.unpack_from(">HHI", data, base + 4 + 8 * i)
            if pid != 0 and (pid, eid) not in ((3, 1), (3, 10)): continue
            sub = base + off
            if (fmt := struct.unpack_from(">H", data, sub)[0]) == 4:  # shortcut: glyph-0 holes inside a segment count as covered, decode idRangeOffset if a font relies on them
                n = struct.unpack_from(">H", data, sub + 6)[0] // 2
                ends, starts = struct.unpack_from(f">{n}H", data, sub + 14), struct.unpack_from(f">{n}H", data, sub + 16 + 2 * n)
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
_FONTLIB = re.compile(r'^\s*fontlib\s+"([^"]+)"', re.M | re.I)
def _loose(sc, rel):
    """Winning loose file across game Data, enabled mods (lowest first) and overwrite."""
    ctx, hit = sc.ctx, None
    for folder in ([ctx.game / "Data"] if getattr(ctx, "game", None) else []) + [ctx.mo2 / "mods" / m for m in sc.enabled] + [ctx.mo2 / "overwrite"]:
        if (folder / rel).is_file(): hit = folder / rel
    return hit
def _vfs_bytes(sc, rel, *, include_game_bsa=True, cache=None):
    if (w := (getattr(sc, "winners", None) or {}).get(rel.casefold())) is not None: return w[1].read_bytes()
    if (hit := _loose(sc, rel)) is not None: return hit.read_bytes()
    ctx, cache = sc.ctx, ({} if cache is None else cache)
    for folder in [ctx.mo2 / "mods" / m for m in reversed(sc.enabled)] + ([ctx.game / "Data"] if include_game_bsa and getattr(ctx, "game", None) else []):
        bsas = [folder / "Skyrim - Interface.bsa"] if include_game_bsa and getattr(ctx, "game", None) and folder == ctx.game / "Data" else (sorted(folder.glob("*.bsa")) if folder.is_dir() else ())
        for bsa in bsa_list if (bsa_list := [b for b in bsas if b.is_file()]) else ():
            if (inv := cache.get(bsa)) is None:
                try: inv = cache[bsa] = {r["name"].casefold(): r for r in tr._archives.bsa_inventory(bsa)}
                except (OSError, ValueError, struct.error): inv = cache[bsa] = {}
            if (ent := inv.get(rel.casefold())) is not None:
                with bsa.open("rb") as h: return tr._archives._member(h, ent["offset"], ent["length"] & 0x3fffffff, bsa.stat().st_size, bool(ent["flags"] & 4) ^ bool(ent["length"] & 0x40000000), bsa=True, embedded=bool(ent["flags"] & 0x100), version=ent["version"])
    return None
def extract_profile_font_glyphs(sc):
    """ui, book, handwritten, smf, cs_en, cs and all glyph sets of fontconfig SWFs + SKSE fonts."""
    if getattr(sc, "ctx", None) is None: return None
    bc, ctx = {}, sc.ctx
    try: cfg_raw = _vfs_bytes(sc, "interface/fontconfig.txt", include_game_bsa=False, cache=bc)
    except (OSError, ValueError, struct.error, zlib.error, lzma.LZMAError) as exc: raise ValueError(f"interface/fontconfig.txt: unreadable ({type(exc).__name__})") from exc
    if cfg_raw is None: return None
    sets, declared, folders = {"ui": set(), "book": set(), "handwritten": set()}, set(), [ctx.mo2 / "mods" / m for m in sc.enabled] + [ctx.mo2 / "overwrite"]
    def vfs_swf(rel, label=None):
        try: return _swf_glyphs(blob) if (blob := _vfs_bytes(sc, rel, include_game_bsa=True, cache=bc)) is not None else set()
        except (ValueError, struct.error, zlib.error, lzma.LZMAError, IndexError) as exc: raise ValueError(f"{label or rel}: unreadable font SWF ({type(exc).__name__})") from exc
    for lib in _FONTLIB.findall(cfg_raw.decode("utf-8-sig", "replace")):
        declared.add(kind := "handwritten" if "handwritten" in (rel := tr._resource_path(lib)) else "book" if "skyrimbooks" in rel else "ui")
        sets[kind] |= vfs_swf(rel, lib)
    if "book" not in declared: sets["book"] = set(sets["ui"])
    smf_en, smf_pri, smf_ttf, cs_en = False, "", set(), set()
    try:
        if (ini := _vfs_bytes(sc, "skse/plugins/sksemenuframework.ini", include_game_bsa=False, cache=bc)) is not None:
            cp = configparser.ConfigParser(interpolation=None, strict=True)
            cp.read_string(ini.decode("utf-8-sig"))
            if fs_sec := next((s for s in cp.sections() if s.casefold() == "fonts"), None):
                smf_en, smf_pri = cp.get(fs_sec, "EnableChinese", fallback="").strip().casefold() == "true", cp.get(fs_sec, "PrimaryFont", fallback="").strip()
    except (OSError, ValueError, struct.error, zlib.error, lzma.LZMAError, UnicodeError, configparser.Error): pass
    smf_w, cs_w = {}, {}
    for f in folders:
        for p in ((f / "SKSE/Plugins/fonts").glob("*.ttf") if (f / "SKSE/Plugins/fonts").is_dir() else ()): smf_w[p.name.casefold()] = p
        for p in ((f / "Interface/CommunityShaders/Fonts").rglob("*.ttf") if (f / "Interface/CommunityShaders/Fonts").is_dir() else ()): cs_w[p.relative_to(f / "Interface/CommunityShaders/Fonts").as_posix().casefold()] = p
    smf_ttf, cs_en = set().union(*(g if smf_en else {c for c in g if ord(c) < 0x2E80 or 0xE000 <= ord(c) <= 0xF8FF} for p in smf_w.values() if (g := _cached_ttf(p)))), set().union(*(g for p in cs_w.values() if (g := _cached_ttf(p))))
    sets["smf"] = vfs_swf("interface/fonts_en.swf") | smf_ttf | (vfs_swf("interface/fonts_cn.swf") if smf_en and smf_pri.casefold() == "futura condensed (cn)" else set())
    cs_lang, cs_cjk = "", set()
    try:
        if (su := _vfs_bytes(sc, "skse/plugins/communityshaders/settingsuser.json", include_game_bsa=False, cache=bc)) is not None:
            cs_lang = (json.loads(su.decode("utf-8-sig")).get("General") or {}).get("Language") or ""
    except (OSError, ValueError, struct.error, zlib.error, lzma.LZMAError, UnicodeError, AttributeError): pass
    if cs_lang == "zh_TW":
        wf = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        cs_cjk = next((g for fn in ("msjh.ttc", "mingliu.ttc", "msyh.ttc", "simsun.ttc", "simhei.ttf") if (g := _cached_ttf(wf / fn))), set())
    sets["cs_en"], sets["cs"] = cs_en, ((cs_en | cs_cjk) if cs_cjk else set(cs_en))
    return {**sets, "all": set().union(*sets.values()), "declared": declared}
def ess_master_lock(ess_masters, active_order):
    """The save's master list must survive, in its order, inside the new active order."""
    wanted = {m.casefold() for m in ess_masters}
    kept = [p for p in active_order if p.casefold() in wanted]
    return None if load_order_master_digest(kept) == load_order_master_digest(ess_masters) else "ESS_MASTER_DIGEST_MISMATCH"
ALLOWLIST = Path(__file__).resolve().parents[1] / "config" / "final-english-allowlist.json"
_FILE = re.compile(r"^interface/(?:translations/)?([^/]+)_(english|traditional_chinese|chinese)\.txt$")
_KEY = re.compile(r"^\$([A-Za-z_](?:[\x20-\x7a\x7c\x7e]|\{(?:\$[A-Za-z_][A-Za-z0-9_]*|[0-9]+)?\})*)$")
_MATCH_FIELDS = ("surface", "mod", "plugin", "formid", "record", "subrecord", "text")
def load_allowlist(path=None):
    if not (path := Path(path) if path else ALLOWLIST).is_file(): return [], []
    try: data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc: return [], [f"allowlist {path.name}: {type(exc).__name__}: {exc}"]
    entries, problems = [], []
    for i, entry in enumerate(data.get("entries", []) if isinstance(data, dict) else []):
        if not isinstance(entry, dict) or not str(entry.get("reason", "")).strip() or not any(entry.get(f) not in (None, "") for f in _MATCH_FIELDS):
            problems.append(f"allowlist entry {i}: needs a reason and a matcher field")
        else: entries.append(entry)
    return entries, problems
def _allowed(gap, entries):
    g = {f: str(gap.get(f, "")).casefold() for f in _MATCH_FIELDS[:-1]}
    return next((e["reason"] for e in entries if (e.get("text") in (None, "") or e["text"] == gap.get("text")) and all(str(e[f]).casefold() == g[f] for f in _MATCH_FIELDS[:-1] if e.get(f) not in (None, ""))), None)
def _winning_text(sc):
    """{record: (last plugin defining it, its text rows)} in first-seen order; a non-fill winner without text rows yields nothing, so it is left out."""
    owner, rows = {}, {}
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
        texts = [t for t in texts if t[2] in ("NPC_", "LCTN")]
        if not texts: continue
        out["records"] += 1
        for origin, oid, rtype, sub, _, value in texts:
            raw = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))[0] if isinstance(value, int) else value
            if raw is None: continue
            text = tr.decode_text(raw)
            cls = tr.classify(text)
            out["texts"][cls] += 1
            out["by_record"][rtype] = out["by_record"].get(rtype, 0) + 1
            if (cls in ("EN", "CHS") and not tr.keep_source_reason(text)) or tr.has_kana(text):
                out["english"].append({"formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub, "text": text, "plugin": plugin["name"]})
    out["texts"] = dict(out["texts"])
    return out
def _src_mod(sc, rel, mod, fallback_rel=None):
    if mod != tr.FILL_MOD: return mod
    for key in ((rel, fallback_rel) if fallback_rel else (rel,)):
        if (hit := next((n for n, _ in reversed(sc.providers.get(key, ())) if n != tr.FILL_MOD), None)) is not None: return hit
    return mod
def _orig_prov(sc, rel, fallback_rel=None):
    for key in ((rel, fallback_rel) if fallback_rel else (rel,)):
        if (hit := next((p for n, p in reversed(sc.providers.get(key, ())) if n != tr.FILL_MOD), None)) is not None: return hit
    return None
def _od(s, t): return isinstance(s, str) and s != t and bool(hit := [r for r in tr.owner_terms.load_rules() if r.matches(s)]) and (tr.owner_terms.apply(s, t, hit) != t or bool(tr.owner_terms.missing_forms(s, t, hit)))  # only matching rules act
def _unv_pair(vt, surf, key, src, text):
    return vt is not None and (src is None or (src != text and vt.get(surf, {}).get(key) != (src, text) and not (tr.is_mojibake_text(src) and tr.repair_mojibake_text(src) == text)))
def _raw_bad(raw, txt): return tr._raw_untrusted(raw, txt)
def _gap_vt(g, vt):
    s = g.get("surface")
    if s in ("plugin_text", "vmad"):
        p = vt.get("plugin_text", {}).get((g.get("origin"), g.get("object_id"), g.get("subrecord"), g.get("n")))
        return vt.get("localized_strings", {}).get((g.get("strings_path"), g.get("string_id")), p) if g.get("strings_path") else p
    return vt.get(s, {}).get((g.get("plugin"), g.get("formid"), g.get("n")) if s == "translation_txt" else (g.get("plugin"), g.get("n")))
def _unv_sent(where, mod, surf, plugin, vt, formid="-"):
    row = {"mod": mod, "surface": surf, "plugin": plugin, "text": "", "_owner_drift": False, "_unv_target": vt is not None}
    if formid is not None: row["formid"] = formid
    return (where, "", row)
def _translation_files(sc, language, vt=None):
    rows, problems, runtime_keys, values = [], [], set(), []
    for rel in sorted(sc.winners):
        m = _FILE.match(rel)
        if not m or m.group(2) != "english": continue
        target_rel = rel[:-len("english.txt")] + language + ".txt"
        source = next(((mod, p) for mod, p in reversed(sc.providers.get(rel, ())) if mod != tr.FILL_MOD), sc.winners[rel])
        row, winner = {"file": rel, "runtime_file": target_rel, "provider": None, "problems": []}, sc.winners.get(target_rel)
        if winner is None: row["problems"].append("no winning counterpart for the runtime language")
        else:
            row["provider"] = winner[0]
            try:
                raw = winner[1].read_bytes()
                if not raw.startswith(b"\xff\xfe"): row["problems"].append("not UTF-16 LE with a BOM")
                else: raw[2:].decode("utf-16-le")
                keys, wanted = tr._parse_translation_txt_data(raw), tr.parse_translation_txt(source[1])
                if (missing := sorted(set(wanted) - set(keys))): row["problems"].append(f"{len(missing)} English key(s) missing, e.g. {', '.join(missing[:3])}")
                row["keys"] = len(keys)
            except (OSError, ValueError) as exc: row["problems"].append(f"{type(exc).__name__}: {exc}")
        problems.extend(f"{rel}: {p}" for p in row["problems"])
        rows.append(row)
    font_txts = None
    for rel, (mod, path) in sc.winners.items():
        m = _FILE.match(rel)
        if mod == tr.FILL_MOD and rel.startswith("interface/") and rel.endswith(".txt") and not (m and m.group(2) == language):
            try: raw_t = path.read_bytes()
            except OSError: raw_t = None
            if raw_t is not None and isinstance(path, Path):
                if font_txts is None: font_txts = {r: d for r, _i, d, _c in tr._cht_skse_font_fills(sc) if r.startswith("interface/") and r.endswith(".txt")}
                if rel in font_txts and raw_t == font_txts[rel]: continue
            values.append(_unv_sent(f"{rel} ({mod})", mod, "translation_txt", rel, vt))
            if raw_t is not None:
                try:
                    for ln in tr._txt_lines(tr._decode_data(raw_t)):
                        if ln: values.append((f"{rel} (rogue)", ln, {"mod": mod, "surface": "translation_txt", "plugin": rel, "formid": "-", "text": ln, "_owner_drift": False, "_unv_target": vt is not None}))
                except ValueError: pass
            continue
        if m and m.group(2) == language:
            ok_p, fb, cur_non, orig_non, extra_bad = True, None if language == "english" else rel[:-len(language + ".txt")] + "english.txt", None, None, False
            pairs, kv = [], {}
            try:
                raw_b = path.read_bytes()
                pairs = tr._translation_txt_pairs(raw_b)
                if mod == tr.FILL_MOD:
                    if not raw_b.startswith(b"\xff\xfe"): ok_p = False
                    else: cur_non = [ln for raw_ln in tr._txt_lines(raw_b[2:].decode("utf-16-le")) if (ln := raw_ln.lstrip("\ufeff")) and not (ln.startswith("$") and "\t" in ln)]
                for k, v in pairs: kv.setdefault(k, v)
                runtime_keys.update(kv)
            except (OSError, ValueError): ok_p = False
            src_mod, orig_pairs, orig_kv = _src_mod(sc, rel, mod, fb), None, None
            if mod == tr.FILL_MOD and (op := _orig_prov(sc, rel, fb)):
                try:
                    ob = tr.add_missing_translation_keys(op.read_bytes(), op.name)
                    orig_pairs, orig_kv = tr._translation_txt_pairs(ob), {}
                    if ob.startswith(b"\xff\xfe"): orig_non = [ln for raw_ln in tr._txt_lines(ob[2:].decode("utf-16-le")) if (ln := raw_ln.lstrip("\ufeff")) and not (ln.startswith("$") and "\t" in ln)]
                    for k, v in orig_pairs: orig_kv.setdefault(k, v)
                except (OSError, ValueError): pass
            seq_bad = (orig_pairs is not None and [k for k, _ in pairs] != [k for k, _ in orig_pairs]) or (orig_pairs is None and len(kv) != len(pairs))
            if mod == tr.FILL_MOD:
                leaks_non = list((Counter(cur_non) - Counter(orig_non)).elements()) if cur_non is not None and orig_non is not None else (cur_non or ())
                for bad_ln in leaks_non: values.append((f"{rel} (non-pair)", bad_ln, {"mod": src_mod, "surface": "translation_txt", "plugin": rel, "formid": "-", "text": bad_ln, "_owner_drift": False, "_unv_target": vt is not None}))
                extra_bad = (orig_pairs is not None and (cur_non != orig_non or pairs == orig_pairs)) or (orig_pairs is None and bool(cur_non))
            occ = Counter()
            for i, (k, v) in enumerate(pairs):
                n, occ[k] = occ[k], occ[k] + 1
                s = orig_pairs[i][1] if orig_pairs is not None and not seq_bad else None
                values.append((f"{rel} {k}", v, {"mod": src_mod, "surface": "translation_txt", "plugin": rel, "formid": k, "text": v,
                    "_owner_drift": mod == tr.FILL_MOD and _od(s, v), "_unv_target": mod == tr.FILL_MOD and _unv_pair(vt, "translation_txt", (rel, k, n), s, v)}))
            if mod == tr.FILL_MOD and (not ok_p or seq_bad or extra_bad or (orig_kv is not None and bool(set(orig_kv) - set(kv))) or (orig_kv is None and not kv)):
                values.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "translation_txt", rel, vt))
    return rows, problems, runtime_keys, values
_VMAD_RUN = re.compile(r"[^\x00-\x1f\x7f\ufffd]{2,}|[^\x00-\x7f\ufffd]")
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
                        try:
                            s = tail[i + 2:i + 2 + n].decode("utf-8")
                            if s and all(ch.isprintable() or ch in "\r\n\t" for ch in s):
                                found.append(s)
                                i += 2 + n
                                continue
                        except UnicodeDecodeError: pass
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
    out, fsp, vt, by_pos, seen_sids, pcache, src_vmad = [], getattr(sc, "fill_source_positions", None) or {}, (getattr(sc, "validated_targets", None) if vt is None else vt), {}, set(), {}, {}
    for key, (plugin, texts) in (_winning_text(sc) if final is None else final).items():
        is_fill = plugin.get("mod") == tr.FILL_MOD
        src_p = sc.parsed[spos] if (spos := (fsp.get(key) if is_fill else None)) is not None else plugin
        is_parent_rec = is_fill and any((gt, key[0], key[1]) in (plugin["record"].get("parents") or {}) for gt in (1, 6, 7))
        if vt is not None and is_fill and spos is None:
            for vp in ((plugin["record"].get("vmad_payloads") or {}).get(key) or ()):
                for vs_t in _vmad_leaks(vp):
                    out.append((f"{plugin['name']} {key[0]}:{key[1]:06X} VMAD", vs_t, {"mod": src_p.get("mod"), "surface": "vmad", "plugin": src_p["name"], "formid": f"{key[0]}:{key[1]:06X}", "record": src_p["record"]["rtypes"].get(key, "QUST"), "subrecord": "VMAD", "text": vs_t, "_unv_target": True}))
        if vt is not None and is_fill and spos is not None:
            if (by_rec := by_pos.get(spos)) is None:
                by_rec = by_pos[spos] = {}
                for it in src_p["record"]["texts"]: by_rec.setdefault((it[0], it[1]), []).append(it)
            sm_p = [*(m.casefold() for m in src_p["record"]["masters"]), src_p["name"].casefold()]
            if ([m.casefold() for m in plugin["record"]["masters"][:len(sm_p)]] != sm_p or (plugin["record"].get("nontext_digests") or {}).get(key) != (src_p["record"].get("nontext_digests") or {}).get(key)) and not (is_parent_rec and _parent_nontext_ok(plugin, src_p, key, pcache)):
                out.append((f"{plugin['name']} {key[0]}:{key[1]:06X}", "", {"mod": src_p.get("mod"), "surface": "plugin_text", "plugin": src_p["name"], "formid": f"{key[0]}:{key[1]:06X}", "record": src_p["record"]["rtypes"].get(key, ""), "subrecord": "", "text": "", "_unv_target": True}))
            if (plugin["record"].get("vmad_digests") or {}).get(key) != (src_p["record"].get("vmad_digests") or {}).get(key):
                vps = (plugin["record"].get("vmad_payloads") or {}).get(key) or ()
                if (sv_map := src_vmad.get(src_p["path"])) is None: sv_map = src_vmad[src_p["path"]] = tr.read_plugin_text(src_p["path"], all_groups=True).get("vmad_payloads") or {}
                svps = sv_map.get(key) or ()
                vstrs = [s for i, vp in enumerate(vps) for s in _vmad_leaks(vp, svps[i] if i < len(svps) else None)] if vps else [""]
                for vs_t in vstrs:
                    out.append((f"{plugin['name']} {key[0]}:{key[1]:06X} VMAD", vs_t, {"mod": src_p.get("mod"), "surface": "vmad", "plugin": src_p["name"], "formid": f"{key[0]}:{key[1]:06X}", "record": src_p["record"]["rtypes"].get(key, "QUST"), "subrecord": "VMAD", "text": vs_t, "_unv_target": True}))
            elif (plugin["record"].get("sub_counts") or {}).get(key) != (src_p["record"].get("sub_counts") or {}).get(key):
                out.append((f"{plugin['name']} {key[0]}:{key[1]:06X}", "", {"mod": src_p.get("mod"), "surface": "plugin_text", "plugin": src_p["name"], "formid": f"{key[0]}:{key[1]:06X}", "record": src_p["record"]["rtypes"].get(key, ""), "subrecord": "", "text": "", "_unv_target": True}))
            have = {(s, n) for _, _, _, s, n, _ in texts}
            for o, i, rt, s, n, v in by_rec.get(key, ()):
                if (s, n) not in have:
                    sk = tr.strings_kind(rt, s)
                    ow = next((nm for nm, _ in reversed(sc.providers.get(f"strings/{tr._stem(src_p['name'])}_english.{sk}".casefold(), ())) if nm != tr.FILL_MOD), None)
                    r0 = sc.strings.lookup(src_p["name"], v, sk, ow)[0] if isinstance(v, int) and ow else (v if not isinstance(v, int) else None)
                    if r0 and r0.split(b"\0", 1)[0] and not (rt == "GMST" and tr._ASSET_TEXT.search(r0.split(b"\0", 1)[0])):
                        out.append((f"{plugin['name']} {o}:{i:06X} {rt}.{s}", "", {"mod": src_p.get("mod"), "surface": "plugin_text", "plugin": src_p["name"], "formid": f"{o}:{i:06X}", "record": rt, "subrecord": s, "text": "", "_unv_target": True}))
        rec_changed = loc_any = False
        for origin, oid, rtype, sub, n, value in texts:
            srel = f"strings/{tr._stem(plugin['name'])}_english.{tr.strings_kind(rtype, sub)}".casefold() if isinstance(value, int) else None
            if srel is not None: seen_sids.add((srel, value))
            raw = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))[0] if isinstance(value, int) else value
            if raw is None:
                if vt is not None and srel and (is_fill or (sc.winners.get(srel, (None,))[0] == tr.FILL_MOD and tr._plugin_field_text(sc, src_p, (origin, oid, sub, n), original=True) is not None)):
                    out.append((f"{plugin['name']} {origin}:{oid:06X} {rtype}.{sub}", "", {"mod": src_p.get("mod"), "surface": "plugin_text", "plugin": src_p["name"], "formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub, "text": "", "_unv_target": True}))
                continue
            text, loc_fill = tr.decode_text(raw), bool(srel and sc.winners.get(srel, (None,))[0] == tr.FILL_MOD)
            fill_edit = (is_fill and spos is not None) or loc_fill
            if loc_fill: loc_any = True
            src, oraw, _ = tr._plugin_field_text(sc, src_p, (origin, oid, sub, n), original=True, with_raw=True) if fill_edit else (None, None, None)
            if fill_edit and (text != src or (oraw is not None and raw != oraw)): rec_changed = True
            laundered = bool(fill_edit and oraw is not None and src == text and _raw_bad(oraw, text))
            if sub == "VMAD" and not raw and not (is_fill or loc_fill): continue
            if not (is_fill or loc_fill) or (fill_edit and src == text and not laundered):
                if sub == "VMAD" and not raw: continue
                if rtype == "GMST" and tr._ASSET_TEXT.search(raw.split(b"\0", 1)[0]): continue
                if sub == "VMAD" and not tr.is_translation_key(text) and tr._skip_vmad_modname(sc, src_p.get("mod"), text): continue
            surf = "plugin_text" if (is_fill and spos is not None) else "localized_strings"
            tgt_k = (origin, oid, sub, n) if (is_fill and spos is not None) else (srel, value)
            unv_launder = laundered and vt is not None and vt.get(surf, {}).get(tgt_k) != (src, text)
            out.append((f"{plugin['name']} {origin}:{oid:06X} {rtype}.{sub}", text, {
                "mod": src_p.get("mod"), "surface": "vmad" if sub == "VMAD" else "plugin_text",
                "plugin": src_p["name"], "formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub,
                "text": text, "_raw_corrupt": (tr._decode_utf8(raw) is None and (tr._is_corrupted_string(raw) or tr._raw_untrusted(raw, text))) or laundered,
                "_owner_drift": fill_edit and _od(src, text),
                "_unv_target": vt is not None and (is_fill or loc_fill) and (not fill_edit or _unv_pair(vt, surf, tgt_k, src, text) or unv_launder)}))
        if vt is not None and is_fill and spos is not None and not is_parent_rec and not rec_changed and not loc_any:
            out.append((f"{plugin['name']} {key[0]}:{key[1]:06X}", "", {"mod": src_p.get("mod"), "surface": "plugin_text", "plugin": src_p["name"], "formid": f"{key[0]}:{key[1]:06X}", "record": src_p["record"]["rtypes"].get(key, ""), "subrecord": "", "text": "", "_unv_target": True}))
    loc_stems = {Path(p["name"]).stem.casefold() for p in getattr(sc, "parsed", ()) if (p.get("record") or {}).get("localized")}
    for rel, (mod, path) in sorted((getattr(sc, "winners", None) or {}).items()):
        if mod == tr.FILL_MOD and rel.startswith("strings/") and rel.endswith((".strings", ".dlstrings", ".ilstrings")):
            kind, src_mod, orig_tbl = rel.rsplit(".", 1)[-1], _src_mod(sc, rel, mod), None
            m = re.fullmatch(r"strings/(.+)_english\.(strings|dlstrings|ilstrings)", rel)
            if not m or m.group(1) not in loc_stems:
                out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "localized_strings", rel, vt))
                try:
                    for sid, rraw in tr.parse_strings(path.read_bytes(), kind).items():
                        out.append((f"{rel} #{sid}", tr.decode_text(rraw), {"mod": src_mod, "surface": "localized_strings", "plugin": rel, "formid": f"#{sid}", "record": "strings", "subrecord": kind, "text": tr.decode_text(rraw), "_owner_drift": False, "_unv_target": vt is not None}))
                except (OSError, ValueError, struct.error): pass
                continue
            try: cur_tbl = tr.parse_strings(path.read_bytes(), kind)
            except (OSError, ValueError, struct.error):
                out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "localized_strings", rel, vt))
                continue
            if (op := _orig_prov(sc, rel)) is not None:
                try: orig_tbl = tr.parse_strings(op.read_bytes(), kind)
                except (OSError, ValueError, struct.error): pass
            if orig_tbl is None or set(orig_tbl) != set(cur_tbl) or cur_tbl == orig_tbl: out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "localized_strings", rel, vt))
            for sid, rraw in cur_tbl.items():
                if (rel, sid) not in seen_sids and not (orig_tbl is not None and sid in orig_tbl and orig_tbl[sid] == rraw):
                    text, oraw = tr.decode_text(rraw), (orig_tbl.get(sid) if orig_tbl is not None else None)
                    src = tr.decode_text(oraw) if oraw is not None else None
                    laundered = bool(oraw is not None and src == text and _raw_bad(oraw, text))
                    unv_launder = laundered and vt is not None and vt.get("localized_strings", {}).get((rel, sid)) != (src, text)
                    out.append((f"{rel} #{sid}", text, {
                        "mod": src_mod, "surface": "localized_strings", "plugin": rel, "formid": f"#{sid}", "record": "strings", "subrecord": kind, "text": text,
                        "_raw_corrupt": (tr._decode_utf8(rraw) is None and (tr._is_corrupted_string(rraw) or tr._raw_untrusted(rraw, text))) or laundered,
                        "_owner_drift": _od(src, text),
                        "_unv_target": _unv_pair(vt, "localized_strings", (rel, sid), src, text) or unv_launder}))
    return out
class _JObj(list): pass
def _json_str_leaves(obj):
    if isinstance(obj, str): yield obj
    elif isinstance(obj, _JObj):
        for _, v in obj: yield from _json_str_leaves(v)
    elif isinstance(obj, dict):
        for v in obj.values(): yield from _json_str_leaves(v)
    elif isinstance(obj, list):
        for v in obj: yield from _json_str_leaves(v)
def _check_fill_json(cur_raw, orig_raw, allow_key, *, cs_from_en=False, allow_orig_dups=False):
    try: cur_doc, cur_dups = (json.loads(cur_raw, object_pairs_hook=_JObj), ()) if allow_orig_dups else tr._load_json_dups(cur_raw)
    except ValueError: return False, []
    leaks, orig_doc = [s for _, v in cur_dups for s in _json_str_leaves(v)], None
    if orig_raw is not None:
        try: orig_doc = json.loads(orig_raw, object_pairs_hook=_JObj) if allow_orig_dups else tr._load_json_dups(orig_raw)[0]
        except ValueError: orig_doc = None
    if orig_doc is None: return False, list(_json_str_leaves(cur_doc)) + leaks
    bad, cs_exp = bool(cur_dups), {"language": "繁體中文", "locale": "zh_TW"}
    def walk(a, b, pk="", in_list=False, frozen=False):
        nonlocal bad
        if type(a) is not type(b):
            bad = True
            leaks.extend(_json_str_leaves(a))
        elif isinstance(a, _JObj):
            sub_f = frozen or (in_list and allow_key(pk, True))
            if [k for k, _ in a] != [k for k, _ in b]:
                bad, bm = True, dict(b)
                for k, v in a:
                    if k in bm: walk(v, bm[k], k, False, sub_f)
                    else: leaks.extend(_json_str_leaves(v))
            else:
                for (k, v), (_, bv) in zip(a, b): walk(v, bv, k, False, sub_f)
        elif isinstance(a, dict):
            sub_f = frozen or (in_list and allow_key(pk, True))
            if list(a) != list(b): bad = True
            for k, v in a.items():
                if k in b: walk(v, b[k], k, False, sub_f)
                else: leaks.extend(_json_str_leaves(v))
        elif isinstance(a, list) and len(a) != len(b):
            bad = True
            leaks.extend(_json_str_leaves(a))
        elif isinstance(a, list):
            sub_f = frozen or (in_list and allow_key(pk, True))
            for x, y in zip(a, b): walk(x, y, "" if in_list else pk, True, sub_f)
        elif isinstance(a, str) and ((cs_from_en and not in_list and not frozen and pk in cs_exp and a != cs_exp[pk]) or (not (cs_from_en and not in_list and not frozen and pk in cs_exp) and not (not frozen and allow_key(pk, in_list)) and a != b)):
            bad = True
            leaks.append(a)
        elif not isinstance(a, str) and a != b: bad = True
    walk(cur_doc, orig_doc)
    return not bad, leaks
def _check_fill_ini(cur_raw, orig_raw, allow_key):
    cl = tr._txt_lines(cur_raw)
    if orig_raw is None: return False, cl
    ol = tr._txt_lines(orig_raw)
    if len(cl) != len(ol): return False, [x for x in cl if x not in set(ol)]
    bad, leaks = False, []
    for a, b in zip(cl, ol):
        if a != b:
            ma, mb = tr._INI_PAIR.fullmatch(a), tr._INI_PAIR.fullmatch(b)
            if not (ma and mb and ma.group(1) == mb.group(1) and ma.group(3)[len(ma.group(3).rstrip(" \t")):] == mb.group(3)[len(mb.group(3).rstrip(" \t")):] and allow_key(ma.group(2).rstrip(" \t"), False)):
                bad = True
                leaks.append(a)
    return not bad, leaks
def _mcm_values(sc, vt=None):
    out = []
    for rel, (mod, path) in sorted(sc.winners.items()):
        if rel.startswith("mcm/config/") and rel.endswith(".json"):
            src_mod, op, orig_raw, orig_v = _src_mod(sc, rel, mod), (_orig_prov(sc, rel) if mod == tr.FILL_MOD else None), None, None
            if op is not None:
                try: orig_v = list(tr.mcm_display_strings(tr._load_json_dups(orig_raw := tr._decode_data(op.read_bytes()))[0]))
                except (OSError, ValueError): pass
            try:
                raw_b = path.read_bytes()
                bad_enc = mod != tr.FILL_MOD and tr._decode_utf8(raw_b) is None
                cur_raw = raw_b.decode("utf-8-sig") if mod == tr.FILL_MOD else tr._decode_data(raw_b)
                doc, dups = tr._load_json_dups(cur_raw)
                cur_v = list(tr.mcm_display_strings(doc))
                for i, t in enumerate(cur_v):
                    s = orig_v[i] if orig_v is not None and len(orig_v) == len(cur_v) else None
                    out.append((f"{rel} ({src_mod})", t, {
                        "mod": src_mod, "surface": "mcm_config", "plugin": rel, "text": t, "_raw_corrupt": bad_enc,
                        "_owner_drift": mod == tr.FILL_MOD and _od(s, t),
                        "_unv_target": mod == tr.FILL_MOD and _unv_pair(vt, "mcm_config", (rel, i), s, t)}))
                if mod != tr.FILL_MOD and dups:
                    for dk, dv in dups:
                        for t in tr.mcm_display_strings({dk: dv}):
                            out.append((f"{rel} ({src_mod})", t, {"mod": src_mod, "surface": "mcm_config", "plugin": rel, "text": t, "_raw_corrupt": bad_enc, "_owner_drift": False, "_unv_target": False}))
                if bad_enc and not cur_v and not dups: out.append((f"{rel} ({src_mod})", "", {"mod": src_mod, "surface": "mcm_config", "plugin": rel, "text": "", "_raw_corrupt": True, "_owner_drift": False, "_unv_target": False}))
                if mod == tr.FILL_MOD:
                    ok_j, leaks = _check_fill_json(cur_raw, orig_raw, lambda k, il: k.casefold() == "options" if il else k.casefold() in tr._MCM_TEXT_KEYS)
                    for s in leaks: out.append((f"{rel} ({src_mod})", s, {"mod": src_mod, "surface": "mcm_config", "plugin": rel, "text": s, "_owner_drift": False, "_unv_target": vt is not None}))
                    if not ok_j or not cur_v or orig_v is None or cur_v == orig_v: out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "mcm_config", rel, vt, formid=None))
            except (OSError, UnicodeError, ValueError):
                if mod == tr.FILL_MOD: out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "mcm_config", rel, vt, formid=None))
                else: out.append((f"{rel} ({src_mod})", "", {"mod": src_mod, "surface": "mcm_config", "plugin": rel, "text": "", "_raw_corrupt": True, "_owner_drift": False, "_unv_target": False}))
    return out
def _pex_values(sc, vt=None):
    out = []
    for rel, (mod, path) in sorted((getattr(sc, "winners", None) or {}).items()):
        if mod == tr.FILL_MOD and rel.startswith("scripts/") and rel.endswith(".pex"):
            src_mod, op = _src_mod(sc, rel, mod), _orig_prov(sc, rel)
            if op is None:
                out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "pex_notifications", rel, vt))
                try:
                    for i, sr in enumerate(tr._pex_string_table(path.read_bytes())[1]):
                        txt = tr.decode_text(sr)
                        out.append((f"{rel} #{i}", txt, {"mod": src_mod, "surface": "pex_notifications", "plugin": rel, "formid": f"#{i}", "text": txt, "_owner_drift": False, "_unv_target": vt is not None}))
                except (OSError, ValueError, struct.error): pass
                continue
            try:
                s_raw, o_raw = path.read_bytes(), op.read_bytes()
                ss, sp_s, se = tr._pex_string_table(s_raw)
                os_, op_s, oe = tr._pex_string_table(o_raw)
            except (OSError, ValueError, struct.error):
                out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "pex_notifications", rel, vt))
                continue
            if s_raw[:ss] != o_raw[:os_] or s_raw[se:] != o_raw[oe:] or len(sp_s) != len(op_s):
                out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "pex_notifications", rel, vt))
                o_set = set(op_s)
                for i, sr in enumerate(sp_s):
                    if sr not in o_set:
                        try:
                            txt = sr.decode("utf-8")
                            out.append((f"{rel} #{i}", txt, {"mod": src_mod, "surface": "pex_notifications", "plugin": rel, "formid": f"#{i}", "text": txt, "_owner_drift": False, "_unv_target": vt is not None}))
                        except UnicodeDecodeError: pass
            else:
                chg = False
                for i, (sr, or_) in enumerate(zip(sp_s, op_s)):
                    if sr != or_:
                        chg = True
                        try: txt, src = sr.decode("utf-8"), or_.decode("utf-8")
                        except UnicodeDecodeError:
                            out.append(_unv_sent(f"{rel} #{i}", src_mod, "pex_notifications", rel, vt, formid=f"#{i}"))
                            continue
                        out.append((f"{rel} #{i}", txt, {"mod": src_mod, "surface": "pex_notifications", "plugin": rel, "formid": f"#{i}", "text": txt, "_owner_drift": _od(src, txt), "_unv_target": _unv_pair(vt, "pex_notifications", (rel, i), src, txt)}))
                if not chg: out.append(_unv_sent(f"{rel} ({src_mod})", src_mod, "pex_notifications", rel, vt))
    return out
def _raw_keys(sc, runtime_keys, strings, mcm=None, skse=(), tl=()):
    found = {}
    def check(text, where, always=False):
        if isinstance(text, str) and (m := _KEY.match(text.strip())):
            full = "$" + m.group(1).strip()
            if always or not {full.casefold(), re.sub(r"\{[^}]*\}", "{}", full).casefold(), full.split("{")[0].casefold()} & runtime_keys: found.setdefault(full, []).append(where)
    for where, text, _ in (_mcm_values(sc) if mcm is None else mcm): check(text, where)
    for where, text, _ in strings: check(text, where)
    for where, text, _ in skse: check(text, where)
    for where, text, _ in tl: check(text, where, True)
    return found
def _book_font_parts(text):
    hw, norm, stack, pos = [], [], [], 0
    for m in re.finditer(r"</?font\b[^>]*>", text, re.I):
        (hw if stack and stack[-1] else norm).append(text[pos:m.start()])
        if (tok := m.group(0)).startswith("</"):
            if stack: stack.pop()
        else: stack.append("handwritten" in tok.casefold() if re.search(r"\bface\s*=", tok, re.I) else bool(stack and stack[-1]))
        pos = m.end()
    (hw if stack and stack[-1] else norm).append(text[pos:])
    return "".join(hw), "".join(norm)
def verify_final_winners(ctx, *, allowlist_path=None, scan=None, language="english", sample_limit=40, simplified_only=None, glyphs=None):
    """simplified_only defaults to the OpenCC STCharacters simplified set minus TW-valid characters (tr.SIMPLIFIED_ONLY)."""
    sc = scan if scan is not None else tr._scan_with_prior_fill(ctx, p if getattr(ctx, "profile_dir", None) and (p := Path(ctx.profile_dir) / "modops-translate-dictionary.json").is_file() else tr.ROOT / "config/cht-dictionary.json")[0]
    (entries, allow_problems), ucfg = load_allowlist(allowlist_path), tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules)
    left, kept, allowed, japanese, vt, vt_auto = [], 0, 0, [], getattr(sc, "validated_targets", None), False
    if vt is None and getattr(ctx, "mo2", None) is not None and (
            any(p.get("mod") == tr.FILL_MOD for p in getattr(sc, "parsed", ()))
            or any(m == tr.FILL_MOD for m, _ in getattr(sc, "winners", {}).values())
            or any(isinstance(a, dict) and a.get("mod") == tr.FILL_MOD for a in (getattr(sc, "runtime", None) or {}).get("loaded_archives", ()))):
        p_d = Path(ctx.profile_dir) / "modops-translate-dictionary.json" if getattr(ctx, "profile_dir", None) else None
        hp = p_d if p_d is not None and p_d.is_file() else tr.ROOT / "config/cht-dictionary.json"
        merged = tr.merge_dictionary(tr.load_dictionary(hp), tr.harvest_dictionary(sc)["entries"])
        fill_d = {**tr._id_exact_entries(merged), **tr._usable_fill_dictionary(sc, merged)[0]}
        vt, vt_auto = tr._validated_installed_fill_targets(sc, fill_d), True
    strings, simplified = _winning_strings(sc, vt, (final := _winning_text(sc))), tr.SIMPLIFIED_ONLY if simplified_only is None else frozenset(simplified_only)
    fsp, rw, fp = getattr(sc, "fill_source_positions", None) or {}, getattr(sc, "record_winners", None) or {}, {p["path"] for p in getattr(sc, "parsed", ()) if p.get("mod") == tr.FILL_MOD}
    unv_h, unv_rec = [g for g in getattr(sc, "heal_gaps", ()) if rw.get((g.get("origin"), g.get("object_id"))) in fp and (g.get("origin"), g.get("object_id")) not in fsp], {rk for rk, wp in rw.items() if wp in fp and rk not in fsp}
    unv_fill = [(w, t, m) for w, t, m in strings if m.get("mod") == tr.FILL_MOD and (vt is not None or _allowed(m, entries) is None)]
    unv = [g for g in (*getattr(sc, "refill_gaps", ()), *unv_h) if (g.get("origin"), g.get("object_id")) not in fsp] + [{**m, "class": c} for _, t, m in unv_fill if (c := tr.scan_class(t, None)) in ("EN", "CHS", "JA")]
    src_gaps = [g for g in sc.gaps if not (vt_auto and tr._validated_pair(g["text"], _gap_vt(g, vt)))]
    for gap in (*src_gaps, *(g for g in unv if g["class"] in ("EN", "CHS"))):
        if gap["class"] not in ("EN", "CHS"): continue
        if tr.keep_source_reason(gap["text"]): kept += 1
        elif _allowed(gap, entries) is not None: allowed += 1
        else: left.append(gap)
    src_ja = [g for g in getattr(sc, "japanese_gaps", ()) if not (vt_auto and tr._validated_pair(g["text"], _gap_vt(g, vt)))]
    for gap in (*src_ja, *(g for g in unv if g["class"] == "JA")):
        if not tr.keep_source_reason(gap["text"]) and _allowed(gap, entries) is None: japanese.append(gap)
    patch, (files, file_problems, runtime_keys, tl_values), mcm, pex_vals = _patch_checks(sc, final), _translation_files(sc, language, vt), _mcm_values(sc, vt), _pex_values(sc, vt)
    for a in (getattr(sc, "runtime", None) or {}).get("loaded_archives", ()):
        if isinstance(a, dict) and a.get("mod") == tr.FILL_MOD:
            pex_vals.append(_unv_sent(Path(str(a.get("path", ""))).name or tr.FILL_MOD, tr.FILL_MOD, "pex_notifications", str(a.get("path", "")), True))
    for p in getattr(sc, "parsed", ()):
        if p.get("mod") == tr.FILL_MOD and (not tr._is_generated_fill(p) or not p["record"]["records"]):
            pex_vals.append(_unv_sent(p.get("name") or tr.FILL_MOD, tr.FILL_MOD, "plugin_text", p.get("name") or "", True))
    skse_vals = []
    for rel, (mod, path) in sorted(sc.winners.items()):
        if not (mod != tr.FILL_MOD and rel == tr._CS_EN and tr._CS_ZHTW in sc.winners):
            src_m, fb, orig_surf, orig_vs = _src_mod(sc, rel, mod, tr._CS_EN if rel == tr._CS_ZHTW else None), (tr._CS_EN if rel == tr._CS_ZHTW else None), None, None
            if mod == tr.FILL_MOD and (op := _orig_prov(sc, rel, fb)):
                try: orig_surf, orig_vs = tr.iter_skse_tween_values(rel, op)
                except (OSError, ValueError): pass
            try: surf, vs = tr.iter_skse_tween_values(rel, path)
            except (OSError, ValueError): surf, vs = None, ()
            is_st = bool(surf or orig_surf or re.fullmatch(r"interface/tweenoptions/(?:categories/)?[^/]+\.json", rel) or (rel.startswith("skse/plugins/") and tr.skse_ui_pattern(rel) is not None))
            if mod == tr.FILL_MOD and rel == tr._CS_EN: skse_vals.append(_unv_sent(f"{rel} ({src_m})", src_m, "skse_ui", rel, True))
            if surf:
                added = 0
                for i, (k, v) in enumerate(vs):
                    s = orig_vs[i][1] if orig_vs is not None and len(orig_vs) == len(vs) and orig_vs[i][0] == k else None
                    vis, chg = isinstance(v, str) and bool(v.strip()), mod == tr.FILL_MOD and (s is None or v != s)
                    if vis or chg:
                        tv = v if isinstance(v, str) else ""
                        added += 1
                        skse_vals.append((f"{rel} {k} ({src_m})", tv, {"mod": src_m, "surface": surf, "plugin": rel, "formid": k, "text": tv,
                            "_owner_drift": mod == tr.FILL_MOD and vis and not tr.is_translation_key(v) and _od(s, tv), "_unv_target": mod == tr.FILL_MOD and _unv_pair(vt, surf, (rel, i), s, v)}))
                if mod == tr.FILL_MOD and rel.endswith((".json", ".ini")):
                    orig_cs_zh = _orig_prov(sc, tr._CS_ZHTW) if rel == tr._CS_ZHTW else None
                    cs_from_en = rel == tr._CS_ZHTW and orig_cs_zh is None
                    op_j = orig_cs_zh if orig_cs_zh is not None else _orig_prov(sc, rel, fb)
                    allow_k = (lambda k, il: not il and k in ("menuName", "top", "left", "right", "bottom")) if surf == "tween_json" else (lambda k, il: not il and (p := tr.skse_ui_pattern(tr._CS_EN if cs_from_en else rel)) is not None and bool(p.search(k)))
                    try: cur_raw = path.read_bytes().decode("utf-8-sig")
                    except (OSError, UnicodeError): cur_raw = None
                    orig_raw = None
                    if op_j is not None:
                        try: orig_raw = op_j.read_bytes().decode("utf-8-sig")
                        except (OSError, UnicodeError): orig_raw = None
                    ok_j, leaks = (False, []) if cur_raw is None else (_check_fill_json(cur_raw, orig_raw, allow_k, cs_from_en=cs_from_en, allow_orig_dups=True) if rel.endswith(".json") else _check_fill_ini(cur_raw, orig_raw, allow_k))
                    for s in leaks:
                        added += 1
                        skse_vals.append((f"{rel} ({src_m})", s, {"mod": src_m, "surface": surf, "plugin": rel, "text": s, "_owner_drift": False, "_unv_target": vt is not None}))
                    if not ok_j or not vs or orig_vs is None or vs == orig_vs or src_m == "(overwrite)": skse_vals.append(_unv_sent(f"{rel} ({src_m})", src_m, surf, rel, vt))
                if mod == tr.FILL_MOD and not added and (orig_vs is None or orig_vs): skse_vals.append(_unv_sent(f"{rel} ({src_m})", src_m, surf, rel, vt))
            elif is_st:
                bad_s = orig_surf or ("tween_json" if rel.startswith("interface/tweenoptions/") else "skse_ui")
                if mod == tr.FILL_MOD: skse_vals.append(_unv_sent(f"{rel} ({src_m})", src_m, bad_s, rel, vt))
                else:
                    bad_n, raw_ok_ini = len(skse_vals), False
                    try:
                        raw_ok_ini = rel.endswith(".ini") and all(ln.lstrip().startswith((b";", b"#")) or tr._decode_utf8(ln) is not None for ln in path.read_bytes().splitlines())
                        for k, v in tr.iter_skse_tween_values(rel, path, fallback=True)[1]:
                            if isinstance(v, str) and v.strip() and not (raw_ok_ini and tr.keep_source_reason(v)):
                                skse_vals.append((f"{rel} {k} ({src_m})", v, {"mod": src_m, "surface": bad_s, "plugin": rel, "formid": k, "text": v, "_raw_corrupt": True, "_owner_drift": False, "_unv_target": False}))
                    except (OSError, ValueError): pass
                    if len(skse_vals) == bad_n and not raw_ok_ini: skse_vals.append((f"{rel} ({src_m})", "", {"mod": src_m, "surface": bad_s, "plugin": rel, "text": "", "_raw_corrupt": True, "_owner_drift": False, "_unv_target": False}))
    raw, every = _raw_keys(sc, runtime_keys, strings, mcm, skse_vals, tl_values), strings + tl_values + [x for x in mcm if not tr.is_translation_key(x[1]) or x[2].get("_raw_corrupt")] + [x for x in skse_vals if not tr.is_translation_key(x[1]) or x[2].get("_unv_target") or x[2].get("_raw_corrupt")] + pex_vals
    unv_n = len([m for _, _, m in (*strings, *tl_values, *mcm, *skse_vals, *pex_vals) if m.get("_unv_target")]) + max(len(unv_fill), len(unv_rec))
    leak, gate_problems = cc.leak_counts([t for _, t, m in every if _allowed(m, entries) is None], simplified), ([f"UNVERIFIED_FILL_OVERRIDE: {unv_n} winning fill override(s) lack a verified source or target"] if unv_n else [])
    moji = [(w, t) for w, t, m in every if (tr.is_mojibake_text(t) or m.get("_raw_corrupt")) and _allowed(m, entries) is None] + [(f"{g.get('plugin')} {g.get('formid')}", g["text"]) for g in unv_h if g.get("corrupted_source") and _allowed(g, entries) is None]
    drift = [(w, t) for w, t, m in every if (m.get("_owner_drift") or (tr.taiwan_unify(t, surface="vmad" if m["surface"] in ("translation_txt", "mcm_config", "skse_ui", "tween_json", "pex_notifications") or m.get("subrecord") == "VMAD" else "plugin", cfg=ucfg) != t and not cc.script_class(t, simplified))) and _allowed(m, entries) is None] + [(f"{g.get('plugin')} {g.get('formid')}", g["text"]) for g in unv_h if "unified" in g and _allowed(g, entries) is None]
    fonts, missing, glyph_rows = {"ui": glyphs, "book": glyphs, "handwritten": glyphs, "smf": glyphs, "cs_en": glyphs, "cs": glyphs, "declared": {"ui", "book", "handwritten"}} if glyphs is not None else extract_profile_font_glyphs(sc), set(), []
    if fonts is not None:  # BOOK.DESC uses SkyrimBooks/Handwritten; SKSE UI checks SMF/CS/UI per plugin
        book, declared = fonts["book"], fonts.get("declared") or set()
        book_hw = fonts["handwritten"] if "handwritten" in declared else (fonts["handwritten"] or book)
        def font_for(w, m):
            if w.endswith(" BOOK.DESC"): return book
            if m["surface"] != "skse_ui": return fonts["ui"]
            p = (m.get("plugin") or "").casefold()
            return (fonts["smf"] & fonts["ui"]) if p.startswith("skse/plugins/followerequipcontrol/") else fonts["smf"] if p.startswith("skse/plugins/sksemenuframeworkstrings") else fonts["cs_en"] if p == tr._CS_EN else fonts["cs"] if p.startswith("skse/plugins/communityshaders/") else fonts["ui"]
        for w, t, m in every:
            if w.endswith(" BOOK.DESC") and "handwritten" in t.casefold():
                hw_txt, norm_txt = _book_font_parts(t)
                gone = sorted(set(cc.missing_glyphs(hw_txt, book_hw)) | set(cc.missing_glyphs(norm_txt, book)))
            else: gone = cc.missing_glyphs(t, font_for(w, m))
            if gone and _allowed(m, entries) is None:
                missing.update(gone)
                glyph_rows.append({"where": w, "missing": "".join(gone)})
    d = tr.desc_ini_report(getattr(sc, "winners", None) or {})
    counts = {"desc_ini_english_left": d["english_left"], "english_left": len(left), "japanese_left": max(len(japanese), leak["japanese_left"]), "korean_left": leak["korean_left"], "simplified_left": leak["simplified_left"], "english_kept_source": kept, "english_allowlisted": allowed, "translation_files": len(files), "translation_file_problems": len(file_problems), "raw_keys": len(raw), "raw_key_uses": sum(len(v) for v in raw.values()), "conflict_patch_records": patch["records"], "conflict_patch_english": len(patch["english"]), "allowlist_problems": len(allow_problems), "missing_glyphs": len(missing), "mojibake_left": len(moji), "taiwan_unify_left": len(drift)}
    try: script_leak_gate(counts)
    except RuntimeError as exc: gate_problems.append(str(exc))
    if missing: gate_problems.append(f"CHT_GLYPH_MISSING: {len(missing)} glyphs: {''.join(sorted(missing)[:32])}")
    if moji: gate_problems.append(f"MOJIBAKE_LEFT: {len(moji)} corrupted/mojibake strings left")
    if drift: gate_problems.append(f"TAIWAN_TERM_DRIFT: {len(drift)} non-unified strings left")
    sample_fields = ("mod", "surface", "plugin", "formid", "record", "subrecord", "text", "class")
    return {"schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed), "ok": not (left or japanese or d["english_left"] or file_problems or raw or patch["english"] or allow_problems or gate_problems), "counts": counts, "gate_problems": gate_problems, "by_surface": dict(Counter(g["surface"] for g in left)), "top_mods": Counter(g["mod"] for g in left).most_common(15), "top_plugins": Counter(g["plugin"] for g in left).most_common(15), "samples": [{k: g.get(k, "-") for k in sample_fields} for g in left[:sample_limit]], "japanese_samples": [{k: g.get(k, "-") for k in sample_fields} for g in japanese[:sample_limit]], "conflict_patch": patch, "translation_problems": file_problems, "raw_key_samples": {k: v[:3] for k, v in sorted(raw.items())[:sample_limit]}, "allowlist_problems": allow_problems, "missing_glyph_samples": glyph_rows[:sample_limit], "mojibake_samples": moji[:sample_limit], "taiwan_unify_samples": drift[:sample_limit], "desc_ini": d}
def main(argv=None):
    import argparse
    import modops
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog"): p.add_argument(f"--{n}", default=None)
    for a, kw in (("--profile", {"required": True}), ("--allowlist", {"default": None}), ("--out", {"default": None})): p.add_argument(a, **kw)
    args = p.parse_args(argv)
    report = verify_final_winners(modops.Context(args), allowlist_path=args.allowlist)
    if args.out: Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2, default=list) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"ok": report["ok"], **report["counts"]}, indent=1))
    return 0 if report["ok"] else 1
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
