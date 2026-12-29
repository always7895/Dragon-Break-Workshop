"""Traditional Chinese coverage, dictionary harvest and text fill for the whole modlist (stdlib only)."""
from contextlib import suppress
import configparser, hashlib, html, json, marshal, math, os, re, struct, sys, threading, time, unicodedata, zlib
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
import modops_vfs_engine as _archives
from modops_conflicts import PluginError, effective_load_order, iter_records, iter_subrecords, read_tes4
from modops_contracts_leaf import KANA as _KANA, TAG as _TAG, has_cyrillic, has_hangul
from modops_decision_engine import tes4_bytes as _tes4_bytes
from modops_lstring import (_body as _record_body, _child, _sub_bytes as _encode_sub, build_table as _build_strings_table, encode_entry as _encode_strings_entry, string_spans as _lstring_spans, table_kind as strings_kind)
from modops_vfs_engine import _lz4_decode, _u32, open_plugin as _open_plugin, pex_string_table as _pex_string_table
import modops_owner_terms as owner_terms, modops_s2twp as s2twp
from json import dumps as _jd, loads as _jl
from re import compile as _rc, escape as _resc, fullmatch as _rfm, sub as _rsub
from struct import pack as _pk, unpack_from as _up
from struct import error as _SE
from modops_shared import (
    REPO_ROOT, _E_AOV, _E_OV, _E_VKTA, _err, active_plugins_list, ap, ap_d, arb_p, atomic_replace_bytes, cf,
    cf_start, cfeq, cfin, cfk, cfne, cfnin, dec_r, disk_memo, enc_u, exi, extcf, extl, fmns, fsz, g0, g2, ga, gd,
    geq, gin, gl, gmap, gne, gnin, gno, gok, gseq, hash_file, ig, is_dict, is_int, is_list, is_seq, is_text, isd,
    isf, j0, j1, jc, jn, leq, lge, lgt, lle, llt, lne, load_consts, m2, mkd, mkdirs, mku, nall, nany, ncf, ndict,
    nexi, nfm, ng, nint, nis, nisd, nisf, nlist, nn, nrx, nsw, ntext, nx, og, pf, push, qa_table, rbytes, read_json,
    read_json_dict, read_json_or, register_cache, relp, scan_tree, scf, sha256_bytes, sha256_json, slcf, stemcf,
    sub2, suniq, uniq, upd_k, vapp, veq, vget, vgt, vin, vit, vl, vle, vlt, vne, vnin, vno, vstrip, vt, vupd,
    write_json, wtext,
)
from hashlib import sha256 as _sha256
from re import I as _RI, findall as _rfind, fullmatch as _rfull, search as _rsearch
from struct import unpack as _upk, unpack_from as _upf
_ul = uniq
def _ut(x): return tuple(dict.fromkeys(x))
load_consts(globals(), "translate_rx")
_PARSE_ERRORS = (ValueError, _SE, zlib.error)  # PluginError, UnicodeError and JSON errors are ValueErrors
_READ_ERRORS = (OSError, *_PARSE_ERRORS)
ROOT = REPO_ROOT
_CT = read_json(ROOT / "config/cht-tables.json")
_bm = lambda d: {k.encode(): frozenset(s.encode() for s in v) for k, v in d.items()}
RECORD_SUBRECORDS = {k: tuple(v) for k, v in vit(_CT, "record_subrecords")}
_SUBS = _bm(RECORD_SUBRECORDS)
_SUBS[b"QUST"] |= {b"VMAD"}
_LOCALIZED_TEXT_LAYOUTS = _bm(_CT["localized_text_layouts"])
_TOP_GROUPS = frozenset(_SUBS) - {b"INFO", b"REFR"}
_GMST_INTERNAL = frozenset(_QT60)
def _gmst_text(edid, payload, localized, *, allow_asset=False):
    return edid[:1] in (b"s",
            b"S") and edid.lower() not in _GMST_INTERNAL and (allow_asset or (localized and leq(payload, 4)) or nrx(_ASSET_TEXT, _cstr(payload)))
def _known_traditional_characters():
    ent = d.get("entries") if is_dict(d := read_json_or(ROOT / "config/cht-dictionary.json", {})) else None
    return frozenset(c for v in ent.values() if is_text(v) for c in v) if is_dict(ent) else frozenset()
_OPENCC_FILES = ("STPhrases.txt", "STCharacters.txt", "TWPhrases.txt", "TWVariants.txt")
_fst = lambda p: owner_terms.file_stamp(p)[1:]
def _s2twp_stamps(): return [_fst(Path(s2twp.__file__)), *(_fst(s2twp._DATA / n) for n in _OPENCC_FILES)]
_HAN_LOCK = threading.Lock()
@lru_cache(maxsize=1)
def _han_tables():
    def _build():
        known = _known_traditional_characters()
        return known, frozenset(s2twp.simplified_only_characters() - known - {"肴"} | set("丝别剧焕荚软马")), frozenset(s2twp._tables()["st_characters"])
    return disk_memo("han_tbl", [_fst((ROOT / "config/cht-dictionary.json")), _fst(Path(__file__)), *_s2twp_stamps()], _build)
register_cache(_han_tables.cache_clear)
_HAN_IDX = {"_KNOWN_HAN": 0, "SIMPLIFIED_ONLY": 1, "_GBK_ST": 2}
def _han_get(k):
    if k in globals(): return globals()[k]
    if _han_tables.cache_info().currsize: return _han_tables()[_HAN_IDX[k]]
    with _HAN_LOCK: return _han_tables()[_HAN_IDX[k]]
def _known_han(): return _han_get("_KNOWN_HAN")
def _simplified_only(): return _han_get("SIMPLIFIED_ONLY")
def _gbk_st(): return _han_get("_GBK_ST")
def __getattr__(name):
    if name in _HAN_IDX: return _han_get(name)
    raise AttributeError('module {!r} has no attribute {!r}'.format(__name__, name))
_CJK_SEQ, _cjk_str = _rc(_CJK_RE.pattern + "+"), (lambda t: j0(_CJK_SEQ.findall(t)))
@lru_cache(maxsize=8192)
def _stem(name): return Path(name).stem  # plugin names repeat once per text row
def is_translation_key(text): return is_text(text) and bool(_TRANSLATION_KEY.match(text.strip()))
def _low(plugin): return cf(plugin["name"])
def _ids(plugin): return sub2(plugin, "record", "records")
def _cstr(raw): return raw.split(b"\0", 1)[0]
def _bom(data): return b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
def _gap_key(g): return g["origin"], g["object_id"], g["subrecord"], g["n"]
def _in_plugin(g): return vin(g, "surface", _QT55)
def _strings_rel(plugin, kind): return cf('strings/{}_english.{}'.format(_stem(plugin), kind))
def _original(sc,
        *rels): return nx((it for rel in rels for it in reversed(sc.providers.get(rel, ())) if vne(it, 0, FILL_MOD)))  # winning (mod, file) below the fill
def _is_cjk(ch): return 0x4E00 <= (c := ord(ch)) <= 0x9FFF or 0x3400 <= c <= 0x4DBF or 0xF900 <= c <= 0xFAFF or 0x20000 <= c <= 0x2A6DF
def _s2twp_output(text):
    if nrx(_CJK_RE, text): return text
    out = []
    pos = 0
    for m in _TAG.finditer(text):
        out.extend((s2twp.convert(text[pos:m.start()]), m[0]))
        pos = m.end()
    return j0([*out, s2twp.convert(text[pos:])])
FORCED_WORDS_PATH, TAIWAN_UNIFY_PATH, PEX_NOTIFICATIONS_PATH, SKSE_UI_CONFIG_PATH = (
    ROOT / f"config/cht-{n}.json" for n in _QT59
)
_CFG_CACHE = {}
def _config(path, build):
    if (key := owner_terms.file_stamp(path)) not in _CFG_CACHE: _CFG_CACHE[key] = build((read_json_dict(path)) if key[1] is not None else {})
    return _CFG_CACHE[key]
def _unify_rules(d):
    protect = list(gseq(d, "protect"))
    common = dict(gd(d, "common_pairs"))
    owner = dict(gd(d, "owner_pairs"))
    ui = dict(gd(d, "ui_only_pairs"))
    all_pairs = {**common, **owner, **ui}
    if bad := [(k, v) for v in all_pairs.values() if v not in protect for k in all_pairs if k in v]: raise ValueError(f"{TAIWAN_UNIFY_PATH.name}: replacement contains a source term: {bad[:3]}")
    keep = "|".join([_TAG.pattern, r"\[pagebreak\]", *map(_resc, sorted(protect, key=len, reverse=True))])
    def rx(pairs): return (_rc(f"(?P<keep>{keep})|" + "|".join(map(_resc, sorted(pairs, key=len, reverse=True)))) if pairs else None), pairs
    tables = {(u, o): rx({**common, **(owner if o else {}), **(ui if u else {})}) for u in _QT100 for o in _QT100}
    prot_rx = _rc("|".join(map(_resc, sorted(protect, key=len, reverse=True)))) if protect else None
    return str.maketrans({"\ufeff": "", **gd(d, "glyph_normalize")}), tables, prot_rx, {}, gd(d, "ui_key_overrides")
def _unify(): return _config(TAIWAN_UNIFY_PATH, _unify_rules)
def _ui_override(rel, key, official=None):
    return g2(_unify()[4], rel.rsplit("/", 1)[-1].casefold(), key) or og(official, key)
def _official_ui(rel, game, cache=None):
    if not game or cfne(rel, "interface/translate_english.txt") or nisf(bsa := Path(game, 'Data/Skyrim - Interface.bsa')): return {}
    if ("ui", str(bsa)) not in (cache := {} if cache is None else cache):
        try: rows = _parse_translation_txt_data(_bsa_resources(bsa)["interface/translate_chinese.txt"].read_bytes())
        except (KeyError, *_READ_ERRORS): rows = {}
        cache["ui", str(bsa)] = {k: taiwan_unify(v, surface="translation_txt") for k, v in rows.items() if _clean_cht(v)}
    return cache["ui", str(bsa)]
def _translate_outside_tags(text, glyph):
    if "<" not in text: return text.translate(glyph)
    out = []
    pos = 0
    for m in _TAG.finditer(text):
        out.extend((text[pos:m.start()].translate(glyph), m[0]))
        pos = m.end()
    return j0([*out, text[pos:].translate(glyph)])
def taiwan_unify(text, *, surface="plugin", include_owner=True, cfg=None):  # cfg: a hot loop's one snapshot of the rules (no stat per text)
    if ntext(text) or nrx(_CJK_RE, text): return text
    glyph, tables, _, memo, _ = cfg or _unify()
    if (hit := memo.get(key := (text, surface in _UI_SURFACES, bool(include_owner)))) is not None: return hit  # one result per text and rules version
    (rx, pairs), text = tables[key[1:]], _translate_outside_tags(text, glyph)
    seen = {text}
    while rx and (nxt := rx.sub(lambda m: m.group() if m.group("keep") is not None else pairs[m.group()],
            text)) != text and nxt not in seen and llt(seen, 64): seen.add(text := nxt)
    if llt(memo, 1 << 20): memo[key] = text  # shortcut: bounded to about a million texts; a larger catalogue just recomputes the rest
    return text
def strip_unify_protected(text):
    if ntext(text) or nrx(_CJK_RE, text): return text
    rx = _unify()[2]
    return rx.sub("\0", text) if rx else text
_COMP_PREFIX = tuple((_rc(p), t, nu) for p, t, nu in _CT["comp_prefix"])
_COMP_POSS_ZH = _CT["comp_poss_zh"]
_COMP_NON_EQUIP = frozenset(_CT["comp_non_equip"])
_COMP_NON_EQUIP_ZH = vt(_CT, "comp_non_equip_zh")
_COMP_TIER_ZH = _CT["comp_tier_zh"]
_COMP_DUR_ZH = _CT["comp_dur_zh"]
_CI_DICT_CACHE = {}
_CI_LOCK = threading.Lock()
_CI_SEQ = [0]
def _ci_wrap(mapping):
    with _CI_LOCK:
        _CI_SEQ[0] += 1
        return _CachedDict(mapping, ("ci", _CI_SEQ[0]))
def _ci_lookup(text, dictionary):
    if text in dictionary: return dictionary[text]
    if not (lge(text.split(), 2) or (text.isupper() and lge(text, 4) and not keep_source_text(text))): return
    tok = dictionary._cache_token if isinstance(dictionary, _CachedDict) else None
    low = text.casefold()
    n = len(dictionary)
    ckey = ("tok", tok) if tok is not None else ("id", id(dictionary))
    def _get(force=False):
        ent = None if force else _CI_DICT_CACHE.get(ckey)
        if ent is not None and (tok is not None or (ent[0] is dictionary and veq(ent, 1, n))): return ent[2]
        with _CI_LOCK:
            ent = None if force else _CI_DICT_CACHE.get(ckey)
            if ent is not None and (tok is not None or (ent[0] is dictionary and veq(ent, 1, n))): return ent[2]
            if lge(_CI_DICT_CACHE, 8): del _CI_DICT_CACHE[next(iter(_CI_DICT_CACHE))]
            cmap = {}
            for k, v in dictionary.items():
                if is_text(k) and is_text(v): cmap.setdefault(k.casefold(), (k, v))
            _CI_DICT_CACHE[ckey] = (None if tok is not None else dictionary, n, cmap)
            return cmap
    if (pair := _get().get(low)) is not None:
        return pair[1] if tok is not None or geq(dictionary, pair[0], pair[1]) else (pair[1] if (pair := _get(True).get(low)) is not None else None)
    return nx((v for k, v in dictionary.items() if is_text(k) and is_text(v) and cfeq(k, low))) if tok is None and n <= 256 else None
def _compose_translation(text, dictionary, surface, *, _depth=0):
    if _depth > 1 or not dictionary or nis(text, str) or lgt(text, 160) or "\n" in text or "\r" in text or _KANA.search(text) or is_mojibake_text(text): return
    def finish(cand):
        if not (is_text(cand) and cand and cand != text and _clean_cht(cand) and _placeholders(text) == _placeholders(cand)): return
        uni = taiwan_unify(cand, surface=surface)
        return uni if batch_problems(text, uni) is None else None
    def sub(part): return _ci_lookup(part, dictionary) or _compose_translation(part, dictionary, surface, _depth=_depth + 1)
    pre, post = _edge_ws(text)
    if not (core := text.strip()): return
    if (pre or post) and (hit := _ci_lookup(core, dictionary)): return finish(pre + hit + post)
    if lge(core, 3) and veq(core, 0, '"') and veq(core, -1, '"') and core.count('"') == 2 and (hit := sub(core[1:-1])): return finish(f'{pre}"{hit}"{post}')
    if (m := _COMP_IMG.fullmatch(core)) and (hit := sub(m[2])): return finish(pre + m[1] + hit + post)
    if (m := _COMP_FONT.fullmatch(core)) and (hit := sub(m[2])): return finish(pre + m[1] + hit + m[3] + post)
    if (m := _COMP_WRAP.fullmatch(core)) and not keep_source_text(core) and ((m[1], m[3]) in _QT58) and (hit := sub(m[2])):
        return finish(pre + (f"[{hit}]" if veq(m, 1, "[") else f"（{hit}）") + post)
    if (hit := _ci_lookup(core, dictionary)): return finish(pre + hit + post)
    if m := _COMP_DUR.fullmatch(core): return finish('{}{} {}{}'.format(pre, m[1], _COMP_DUR_ZH[m[2].casefold()], post))
    is_ui = surface in _UI_SURFACES
    for rx, tmpl, non_ui in _COMP_PREFIX:
        if (not non_ui or not is_ui) and (m := rx.fullmatch(core)) and (hit := _ci_lookup(m[1], dictionary)): return finish(pre + tmpl.format(hit) + post)
    if (m := _COMP_POSS.fullmatch(core)) and (hit := _ci_lookup(m[1], dictionary)): return finish('{}{}的{}{}'.format(pre, hit, _COMP_POSS_ZH[m[2]], post))
    if not is_ui and (m := _COMP_ENCH.fullmatch(core)) and cfnin(m[1],
            _COMP_NON_EQUIP) and (b := _ci_lookup(m[1], dictionary)) and not b.endswith(_COMP_NON_EQUIP_ZH) and (e := _ci_lookup(m[3], dictionary)):
        return finish('{}{}{}之{}{}'.format(pre, _COMP_TIER_ZH[m[2] or ''], e, b, post))
    for sep, zsep in _QT57:
        if sep in core and leq(parts := core.split(sep), 2) and (a := _ci_lookup(parts[0], dictionary)) and (b := _ci_lookup(parts[1], dictionary)):
            return finish('{}{}{}{}{}'.format(pre, a, zsep, b, post))
    return
def _translation_for(text, dictionary, surface=None):
    # surface=None keeps the raw s2twp/dictionary expectation that target-pair verification relies on.
    if ntext(text) or _KANA.search(text): return
    if "@" in text and text not in dictionary and leq(mail := _EMAIL.findall(text), 1):
        hit = _translation_for(_EMAIL.sub("{mail}", text), dictionary, surface)
        return hit.replace("{mail}", mail[0]) if hit else None
    src = classify_source(text)
    if text in dictionary and (src in _QT7 or _is_accented_latin(text)):
        return dictionary[text] if surface is None else taiwan_unify(dictionary[text], surface=surface)
    if surface is not None and (rep := repair_mojibake_text(text)) != text and not is_mojibake_text(rep):
        if rep in dictionary and (classify_source(rep) in _QT7 or _is_accented_latin(rep)):
            return taiwan_unify(dictionary[rep], surface=surface)
        return taiwan_unify(_s2twp_output(rep) if classify_source(rep) == "CHS" else rep, surface=surface)
    if is_mojibake_text(text): return
    if surface is not None and dictionary and src == "EN" and (comp := _compose_translation(text, dictionary, surface)) is not None: return comp
    base = _s2twp_output(text) if src == "CHS" else text
    conv = base if surface is None else taiwan_unify(base, surface=surface)
    return conv if conv != text else None
def has_kana(text): return is_text(text) and _KANA.search(_TAG.sub(" ", text)) is not None
def _clean_cht(text): return is_text(text) and classify(text) == "CHT" and not has_kana(text) and not is_mojibake_text(text)
def _verified_target_pair(source, target, dictionary, *, japanese=False, surface=None):
    if not (is_text(source) and source != target and _clean_cht(target)): return False
    if japanese: return geq(dictionary, source, target)
    if surface == "skse_ui" and geq(_skse_ui()["values"], source, target): return True
    if ((surface in _QT56 or (surface in _QT55 and _CAMEL_NAME.fullmatch(source)))
            and classify_source(source) == "ID" and source in dictionary):
        return veq(dictionary, source, target) or taiwan_unify(dictionary[source], surface=surface) == target
    src_eff = rep if (rep := repair_mojibake_text(source)) != source and not is_mojibake_text(rep) else source
    if classify_source(src_eff) == "CHT" and not has_kana(src_eff) and not is_mojibake_text(src_eff) and surface is not None: return taiwan_unify(src_eff, surface=surface) == target
    return False if classify_source(src_eff) not in _QT7 and not _is_accented_latin(src_eff) else _translation_for(source,
        dictionary) == target or (surface is not None and _translation_for(source, dictionary, surface) == target)
def japanese_plugins(parsed):
    names = set()
    for p in parsed:
        if gne(p, "mod", FILL_MOD):
            cjk = kana = 0
            for *_x, val in sub2(p, "record", "texts"):
                if not is_int(val):
                    txt = decode_text(val)
                    hk = has_kana(txt)
                    if hk or _CJK_RE.search(_TAG.sub(" ", txt)):
                        cjk += 1
                        kana += hk
            if kana >= JA_PLUGIN_MIN_KANA and kana >= JA_PLUGIN_SHARE * cjk: names.add(_low(p))
    return names
def is_japanese_source(text, *, japanese_plugin=False): return has_kana(text) or (japanese_plugin and _CJK_RE.search(_TAG.sub(" ", text)) is not None)
def _validated_pair(text, pair):
    return (isinstance(pair, tuple) and leq(pair, 2) and veq(pair, 1, text) and (vne(pair, 0,
            pair[1]) or classify_source(pair[0]) == "CHS") and is_text(pair[0]) and bool(pair[0]) and (classify_source(pair[0]) != "CHT"
                    or is_japanese_source(pair[0], japanese_plugin=True) or is_mojibake_text(pair[0])) and _clean_cht(pair[1]))
def _owner_fold(text):
    for rule in owner_terms.load_rules():
        for old, new in rule.pairs: text = text.replace(old, new)
    return text
def _verified_owner_pair(source, target, dictionary, *, surface=None):
    if not (is_text(source) and source != target and (classify_source(source) in _QT7 or classify(source) == "CHT")
            and not has_kana(source) and _clean_cht(target)): return False
    exp = _translation_for(source, dictionary, surface) or (_translation_for(source, dictionary) if surface is not None else None) or (source if classify(source) == "CHT" and not is_mojibake_text(source) else None)
    if exp is None or not (pairs := [(o, n) for r in owner_terms.load_rules() for o, n in r.pairs]): return False
    by_old = {o: _ut((o, *(n for oo, n in pairs if oo == o), _owner_fold(o))) for o, _ in pairs}
    parts = re.split("(" + "|".join(map(_resc, sorted(by_old, key=len, reverse=True))) + ")", exp)
    return bool(_rfm(j0((("(?:" + "|".join(map(_resc, by_old[p])) + ")" if p in by_old else _resc(p)) for p in parts)), target))
def scan_class(text, pair, *, japanese_plugin=False):
    if _validated_pair(text, pair): return classify(text)
    if is_japanese_source(text, japanese_plugin=japanese_plugin): return "JA"
    return classify_source(rep) if (rep := repair_mojibake_text(text)) != text and not is_mojibake_text(rep) else classify_source(text)
_TAG_CHARS = ("<", "%", "$", "{", "[", "&", "\\")
def _stags(t): return _TAG.sub(" ", t) if any(c in t for c in _TAG_CHARS) else t
def _classify(text, *, source=False):
    st = _stags(text) if source else text
    if str.isascii(text): return ("ID" if is_identifier(text) else "EN") if _ASCII_ALPHA.search(st if source else _stags(text)) else "OTHER"
    if cjk := set(_CJK_RE.findall(st)):
        if not cjk.isdisjoint(_simplified_only()) or (source and not cjk.isdisjoint(_SOURCE_SIMPLIFIED_HINTS)): return "CHS"
        return "KO" if has_hangul(st) else "CHT"
    if source and has_hangul(st): return "KO"
    latin = accented = 0
    for ch in (st if source else _stags(text)):
        if ch.isalpha():
            if (o := ord(ch)) < 128 or (source and 0x400 <= o <= 0x4FF): latin += 1
            elif 0xC0 <= o <= 0x24F: accented += 1
            else: return "OTHER"
    return ("ID" if is_identifier(text) else "EN") if latin > 4 * accented else "OTHER"  # short accented words (Café, Épée) stay OTHER
def classify(text): return _classify(text)
def classify_source(text): return _classify(text, source=True)
def is_identifier(text): return bool(_IDENT_CHARS.fullmatch(text)) and ("_" in text or bool(_CAMEL_OR_DIGIT.search(text)))
def _is_accented_latin(text):
    return (is_text(text) and not is_identifier(text) and nrx(_CJK_RE, text) and bool(al := [ord(c) for c in _TAG.sub(" ",
        text) if c.isalpha()]) and all(o < 128 or 0xC0 <= o <= 0x24F for o in al) and any(0xC0 <= o <= 0x24F for o in al))
_ASCII_PUNCT = str.maketrans(mkd('’ ‘ ´ “ ” …', "'", "'", "'", '"', '"', "..."))
def _is_cyr_punct_only(b): return bool(_CYR_RUN.search(b) and _CP1251_TEXT.fullmatch(b) and nrx(_CYR_MIX_NP,
        b) and _CYR_MIX.search(b) and (b"\xab" in b) == (b"\xbb" in b))
_HI_BYTES = bytes(range(128, 256))
_ASC_PAD = bytes(c for c in range(128) if not chr(c).isalpha())
_CYR_VOWEL = frozenset(b"\xa8\xb8\xc0\xc5\xc8\xce\xd3\xdb\xdd\xde\xdf\xe0\xe5\xe8\xee\xf3\xfb\xfd\xfe\xff")
def _is_2b_big5_alpha(b): return leq(s := b.strip(_ASC_PAD),
        2) and (0xC0 <= s[0] <= 0xF9 or vin(s, 0, b"\x8c\x9c") or (0xA4 <= s[0] <= 0xFD and (leq(b.strip(b" \t\r\n.,!?;:\"'()[]{}<>-+*/#%&=~|$@\\^_`"),
                2)) == (vlt(s, 0, 0xC0)))) and (0x41 <= s[1] <= 0x5A or 0x61 <= s[1] <= 0x7A)
def _is_prose_raw(raw): return not _is_2b_big5_alpha(raw) and bool((lge(raw.translate(None, _HI_BYTES),
        0.5 * len(raw)) or _NORDIC_SHORT.fullmatch(raw)) and (b"\xab" in raw) == (b"\xbb" in raw) and (_CP1252_PROSE.fullmatch(raw)
                or (_EN_CONTEXT.search(raw) and _CP1252_PROSE_EXT.fullmatch(raw))))
def _is_cyr(raw): return bool(_CYR_RUN.search(raw) and _CP1251_TEXT.fullmatch(raw) and nrx(_CYR_MIX, raw) and (b"\xab" in raw) == (b"\xbb" in raw))
def _emb_cjk(raw, t, prose=None):
    if _is_prose_raw(raw) if prose is None else prose:
        return bool((_EMBEDDED_CJK_G if b"\xab" in raw and b"\xbb" in raw else _EMBEDDED_CJK_S).search(t) or (0 < sum(map(_is_cjk, t)) == len(_CP1252_PAIR.findall(raw))))
    return bool(_EMBEDDED_CJK.search(t))
def _ambig_cp950(raw):
    if _is_prose_raw(raw): raw = _CP1252_PUNCT.sub(b" ", _CP1252_PAIR.sub(b" ", _CP1252_ACCENT_WORD.sub(b" ", raw) if _EN_CONTEXT.search(raw) else raw))
    return (t := _decode_utf8(raw, "cp950")) is not None and bool(cjk := [c for c in t if _is_cjk(c)]) and all(c in _known_han() for c in cjk)
def _cjk_punct_ok(raw, txt):
    if any(_is_cjk(c) for c in txt) or _bad_non_cjk(txt, _decode_stats()[5]): return False
    b = _cstr(raw)
    return any(_decode_utf8(b, c) == txt for c in _QT51)
def _is_known_gbk(b, gbk_han, punct):
    if (t := _decode_utf8(b, "gbk")) is None or _bad_non_cjk(t, punct): return
    return (t, cjk) if (cjk := [c for c in t if _is_cjk(c)]) and all(c in gbk_han for c in cjk) else None
def _is_ambig_accent_only(b): return bool(not _is_prose_raw(b) and _CP1252_PROSE_EXT.fullmatch(b) and _CP1252_ACCENT_WORD.search(b) and _CP1252_ACCENT_WORD.sub(b" ", b).isascii())
def _is_euckr_hangul(b, tg, cjkg, gbk_log, gbk_bi2):
    if llt(cjkg, 2) or _bi_hits(tg, gbk_bi2) > 0 or min(gbk_log.get(c, 0.0) for c in cjkg) >= 3.5: return False
    na = [c for c in _decode_utf8(b, "euc-kr") or "" if ord(c) >= 128]
    return lge(na, 2) and all(0xAC00 <= ord(c) <= 0xD7A3 for c in na)
def _is_truncated_utf8(raw):
    b = _cstr(raw)
    try:
        b.decode()
        return False
    except UnicodeDecodeError as exc:
        if _is_prose_raw(b): return False
        gbk_han, _, gbk_log, cht_bi2, gbk_bi2, punct, _ = _decode_stats()
        u = dec_r(b)
        u_good = [c for c in _U8_GOOD.findall(u) if not _is_cjk(c) or c in gbk_han]
        u_bad = u.count("\ufffd") + sum(1 for c in u if 0x0250 <= ord(c) < 0x2000)
        if _is_known_cp950(b):
            t950 = b.decode("cp950")
            cjk950 = [c for c in t950 if _is_cjk(c)]
            bi0 = _bi_hits(t950, cht_bi2) == 0
            _c0 = len(u_good)
            return bool((_c0 >= 2 and u_bad <= max(2,
                    _c0 // 2) and (bi0 or _c0 >= 3)) or (_c0 == 1 and u_bad == 1 and bi0 and nall((_big5_l1(c) for c in cjk950))
                            and u.find("\ufffd") > u.find(u_good[0])) or (_TRUNC_U8_ISO.search(b) and (_c0 >= 1 or nall((_big5_l1(c) for c in cjk950)))))
        if (kg := _is_known_gbk(b, gbk_han, punct)) is not None:
            tg, cjkg = kg
            gbi = _bi_hits(tg, gbk_bi2)
            all_gl1 = all(_gbk_l1(c) for c in cjkg)
            ubi = _bi_hits(u, cht_bi2) + _bi_hits(u, gbk_bi2)
            _c1 = len(u_good)
            return bool((_c1 >= 2 and u_bad <= max(2, _c1 // 2) and (gbi == 0 or _c1 >= 3 or (ubi > 0 and gbi < len(cjkg) - 1)) and not (all_gl1
                and gbi >= max(1, len(cjkg) - 1)))
                        or (_c1 == 1 and u_bad == 1 and u.find("\ufffd") > u.find(u_good[0]) and (gbi == 0 or (not all_gl1 and any(gbk_log.get(c,
                                0.0) == 0.0 for c in cjkg))))
                        or (_TRUNC_U8_ISO.search(b) and (_c1 >= 1 or not all_gl1) and gbi == 0))
        return bool((lge(u_good, 1) and u_bad <= max(2,
                len(u_good))) or _TRUNC_U8_ISO.search(b) or (exc.reason == "unexpected end of data" and exc.end == len(b) and _TRUNC_U8_TAIL.search(b)))
_GBK_PAIRS = tuple(map(tuple, qa_table("translate")["gbk_pairs"]))
def _gbk_punct_win(gt, t): return ("……" in gt and "……" not in t) or any(a in gt and b in gt and not (a in t and b in t) for a, b in _GBK_PAIRS)
def _is_ambig_big5_l1(b, tg, cjkg, gbk_bi2, punct, cht_bi1=()):
    if (t950 := _decode_utf8(b, "cp950")) is None or _gbk_punct_win(tg, t950) or _emb_cjk(b, t950) or _bad_non_cjk(t950, punct): return False
    c950 = [c for c in t950 if _is_cjk(c)]
    if not (c950 and all(c not in _simplified_only() for c in c950)): return False
    _c0 = len(c950)
    return True if _c0 >= 2 and cht_bi1 and _bi_hits(t950,
        cht_bi1) >= _c0 - 1 else lle(cjkg, 2) and all(c in _known_han() or _big5_l1(c) for c in c950) and (_bi_hits(tg,
        gbk_bi2) == 0 or (_c0 == 2 and veq(c950, 0, c950[1])))
def _is_1c_b5_gbk_ambig(b, txt):
    if lne(cjk := [c for c in txt if _is_cjk(c)], 1) or (gt := _decode_utf8(b, "gbk")) is None: return False
    return not (_emb_cjk(b, gt) or _bad_non_cjk(gt, _decode_stats()[5])) and leq(gc := [c for c in gt if _is_cjk(c)], 1) and vne(gc, 0,
            cjk[0]) and _gbk_l1(gc[0])
def _is_4b_cyr_big5_ambig(b, punct):
    if lne(b, 4) or (t950 := _decode_utf8(b, "cp950")) is None: return False
    return (not _bad_non_cjk(t950, punct) and leq(c950 := [c for c in t950 if _is_cjk(c)], 2)
            and all((c in _known_han() or _big5_l1(c)) and c not in _simplified_only() for c in c950))
def _is_trusted_gbk(b, txt):
    gbk_han, _, gbk_log, _, gbk_bi2, punct, cht_bi1 = _decode_stats()
    if (kg := _is_known_gbk(b, gbk_han, punct)) is None or vne(kg, 0, txt): return False
    _c0 = kg[1]
    return not ((leq(_c0, 1) and not _gbk_l1(sub2(kg, 1, 0))) or _is_ambig_accent_only(b) or _is_euckr_hangul(b, kg[0], _c0, gbk_log,
            gbk_bi2) or _is_ambig_big5_l1(b, kg[0], _c0, gbk_bi2, punct, cht_bi1))
def _cyr_untrusted(b, txt): return bool((_is_cyr_punct_only(b) or ((c_b := _CYR_SYM.sub(lambda s: b"\0" * vl(s, 0), b)) and (b"\xab" in c_b) == (
    b"\xbb" in c_b) and _CP1251_TEXT.fullmatch(c_b) and txt != b.decode("cp1251") and _CYR_ABBR.search(c_b) and (st := _decode_stats(), dc := [c
        for c in _QT1037 if b.decode(c, "replace") == txt], bd := {k.start() for k in _DBCS_CH.finditer(b)}) and any(m.lastindex is None or nany((any(
            (p := w[k:k + 2]) in st[4] or p in st[6] for k in range(len(w) - 1)) for i in (m.start() - 1, m.start()) if i in bd for c in dc for w in (
                b[i:m.end() + 1].decode(c, "ignore"),))) for m in _CYR_ABBR.finditer(c_b))) or (_is_cyr(b) and _is_known_cp950(b) and nall((_big5_l1(
                    c) for c in b.decode("cp950") if _is_cjk(c)))) or ((_is_cyr(c_b) or _is_cyr_punct_only(c_b)) and not (leq(b, 4) and c_b.endswith(
                    b"\0") and max(b[0], b[2]) < (0xC6 if txt == b.decode("cp950", "replace") else 0xD8)) and (runs := _CJK_RUN.findall(txt))
                    and not (any(hs := [_bi_hits(r, _decode_stats()[4]) or _bi_hits(r, _decode_stats()[6]) for r in runs]) and all(h or llt(r, 2)
                    for h, r in zip(hs, runs))))) and not (
        (runs := _CJK_RUN.findall(txt)) and txt == b.decode("cp950",
                "replace") and all(lge(r, 2) and _bi_hits(r, _decode_stats()[6]) >= len(r) - 1 and (lgt(r, 2) or veq(rb := r.encode("cp950"), 0,
                        0xA8) or not _CYR_VOWEL.intersection(rb)) for r in runs)))
def _raw_untrusted(raw, txt=None):
    b = _cstr(raw)
    if _decode_utf8(b) is not None: return False
    if _is_truncated_utf8(b) or _is_ambig_accent_only(b): return True
    txt = decode_text(b) if txt is None else txt
    if _STRAY.search(txt) and _STRAY.sub("", txt).isascii(): return False  # plain English once repaired: nothing left to doubt
    if _is_1c_b5_gbk_ambig(b, txt): return True
    if _cyr_untrusted(b, txt): return True
    if not _is_corrupted_string(b): return False
    if "??" in txt or is_mojibake_text(txt): return True
    if (_is_cyr(b) and b.decode("cp1251") == txt and not _is_4b_cyr_big5_ambig(b,
            _decode_stats()[5])) or (classify_source(txt) in _QT1038 and (_is_known_cp950(b) or _is_trusted_gbk(b, txt))): return False
    return _ambig_cp950(b) if _is_prose_raw(b) else not (not _ambig_cp950(b) and (_cjk_punct_ok(b,
        txt) or (not _is_2b_big5_alpha(b) and (b"\xab" in b) == (b"\xbb" in b) and _CP1252_CLEAN_SYM.fullmatch(b) and txt in ((c12 := b.decode("cp1252")),
        c12.translate(_ASCII_PUNCT))) or ((q := _SJIS_Q.sub(lambda m: b"'" if sub2(m, 0, 1) < 0x67 else b'"',
        b)).isascii() and _EN_CONTEXT.search(q) and txt == q.decode())))
def _raw_q_only(raw, txt):
    b = _cstr(raw)
    return ("??" in txt and not is_mojibake_text(txt) and not _is_truncated_utf8(b) and not _is_ambig_accent_only(b) and not _is_1c_b5_gbk_ambig(b,
            txt) and not _cyr_untrusted(b,
                    txt) and ((classify_source(txt) in _QT1038 and (_is_known_cp950(b) or _is_trusted_gbk(b,
                            txt))) or (_is_prose_raw(b) and not _ambig_cp950(b))))
def _unusable_raw(raw, txt, dictionary): return _raw_untrusted(raw, txt) and not ((_raw_q_only(raw, txt) or (classify_source(txt) == "EN" and not _ambig_cp950(raw))) and txt in (dictionary or {}))
def _pair_ok(source, target, dictionary, surface=None): return _verified_target_pair(source, target, dictionary or {}, surface=surface) or _verified_owner_pair(source, target, dictionary or {}, surface=surface)
def _big5_l1(c): return leq(b := c.encode("cp950"), 2) and (0xA4 <= b[0] <= 0xC5 or (veq(b, 0, 0xC6) and vle(b, 1, 0x7E)))
def _gbk_l1(c): return leq(b := c.encode("gbk"), 2) and 0xB0 <= b[0] <= 0xD7 and 0xA1 <= b[1] <= 0xFE
@lru_cache(maxsize=1)
def _decode_stats():
    dp = ROOT / "config/cht-dictionary.json"
    def _build():
        ent = load_dictionary(dp)
        tbls = s2twp._tables()
        t2s = {tc: s for m in _QT54 for s, tv in vit(tbls, m) if leq(s, 1) for tc in tv if leq(tc, 1)} | {"著": "着"}
        gbk_han = _known_han() | frozenset(c for m in _QT102 for s in tbls[m] for c in s if "\u4e00" <= c <= "\u9fff")
        blob = jn((v for v in ent.values() if is_text(v)))
        ok_p = frozenset(c for c in _NON_ASC.findall(blob) if vin(unicodedata.category(c), 0, "PSZ") and not has_kana(c)) | frozenset(
            "【】〖〗〔〕％＋※★☆●○◎◇◆□■△▲▽▼→←↑↓ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ℃｜§÷─•︰") | frozenset(map(chr, range(0xFF01, 0xFF5F)))
        runs = _CJK_RUN.findall(blob)
        rblob = jn(runs)
        t2s_map = str.maketrans(t2s)
        cht_f = Counter(rblob)
        sblob = rblob.translate(t2s_map)
        cht_bi = Counter()
        gbk_bi = Counter()
        cht_f.pop("\n", None)
        for r in runs: cht_bi.update(r[i:i + 2] for i in range(len(r) - 1))
        for r in sblob.splitlines(): gbk_bi.update(r[i:i + 2] for i in range(len(r) - 1))
        def _add_bi(cnt, w):
            _c0 = len(w)
            if _c0 >= 2 and _CJK_RUN.fullmatch(w):
                cnt.update(w[i:i + 2] for i in range(_c0 - 1))
                if _c0 == 2: cnt[w] += 1
        for s in tbls["st_phrases"]: _add_bi(gbk_bi, s)
        for s, tv in vit(tbls, "tw_phrases"):
            _add_bi(gbk_bi, s)
            for w in (s, *(tv if is_seq(tv) else (tv,))): _add_bi(cht_bi, w)
        for sec, d in (read_json_dict(TAIWAN_UNIFY_PATH)).items():
            if sec in _QT53 and is_dict(d):
                for s, v in d.items():
                    if leq(s, 2) and _CJK_RUN.fullmatch(s):
                        gbk_bi[s] += 2
                        gbk_bi[s.translate(t2s_map)] += 2
                    if is_text(v) and leq(v, 2) and _CJK_RUN.fullmatch(v): cht_bi[v] += 2
        gbk_f = Counter(cht_f)
        for m in _QT52:
            for s, tv in vit(tbls, m):
                if leq(s, 1) and (mx := max((g0(cht_f, tc) for tc in tv), default=0)) > gbk_f[s]: gbk_f[s] = mx
        gbk_f["着"] = max(gbk_f["着"], cht_f["著"])
        cht_bi1 = set(cht_bi)
        for vs in tbls["st_phrases"].values():
            for w in (vs if is_seq(vs) else (vs,)):
                if lge(w, 2) and _CJK_RUN.fullmatch(w): cht_bi1.update(w[i:i + 2] for i in range(len(w) - 1))
        return (gbk_han, {c: math.log1p(n) for c, n in cht_f.items()}, {c: math.log1p(n) for c, n in gbk_f.items()},
                frozenset(k for k, n in cht_bi.items() if n >= 2), frozenset(k for k, n in gbk_bi.items() if n >= 2), ok_p, frozenset(cht_bi1))
    if (load_dictionary, s2twp._tables, _known_han, read_json_dict) != _REAL_DEC_DEPS: return _build()
    return disk_memo("dec_st", [*map(_fst, (dp, TAIWAN_UNIFY_PATH, Path(__file__))), *_s2twp_stamps()], _build)
register_cache(_decode_stats.cache_clear)
def _bad_non_cjk(t, punct): return any(ord(c) >= 128 and not _is_cjk(c) and c not in punct for c in set(t))
def _bi_hits(t, bi): return sum(t[i:i + 2] in bi for i in range(len(t) - 1))
def _avg_log(cjk, logm): return sum(logm.get(c, 0.0) for c in cjk) / len(cjk)
def _cjk_ok(t, cjk, known_fn, cyr):
    if (k := sum(map(known_fn, cjk))) == len(cjk): return True
    return not cyr and (((asc := sum(c.isascii() and c.isalpha() for c in _TAG.sub(" ", t).replace("[pagebreak]",
            " "))) <= len(cjk) and k * 2 > len(cjk)) or (lge(cjk, 2) and k * 2 >= len(cjk) and asc <= len(cjk) // 2))
def _is_known_cp950(raw, prose=None, cyr=None):
    if (t := _decode_utf8(raw, "cp950")) is None: return False
    cjk = _cjk_str(t)
    uc = set(_cjk_str(t))
    if not (cjk and uc.isdisjoint(_simplified_only())) or _emb_cjk(raw, t, prose): return False
    if leq(cjk, 1) and not _big5_l1(cjk[0]) and vlt(cjk[0].encode("cp950"), 1, 0x80): return False
    gbk_han, cht_log, gbk_log, cht_bi2, gbk_bi2, punct, cht_bi1 = _decode_stats()
    if _bad_non_cjk(t, punct): return False
    kh = _known_han()
    cyr, all_b5 = (_is_cyr(raw) if cyr is None else cyr), uc <= kh and all(map(_big5_l1, uc))
    if cyr and all(b != 0xB8 and b < 0xE0 for b in raw) and not (leq(cjk,
            2) and raw.startswith(b"\xa8") and b"\xa8" not in raw[1:] and all_b5 and nany((b in _CYR_VOWEL for b in raw[1:]))):
        if llt(cjk, 2) or _bi_hits(t, cht_bi1) < max(1, len(cjk) // 2): return False
    if (gt := _decode_utf8(raw, "gbk")) is not None and not _emb_cjk(raw, gt, prose) and not _bad_non_cjk(gt, punct) and (gc := _cjk_str(gt)) and (ugc := set(gc)) <= gbk_han:
        if _gbk_punct_win(gt, t): return False
        cb = _bi_hits(t, cht_bi2)
        gb = _bi_hits(gt, gbk_bi2)
        has_st = not ugc.isdisjoint(_gbk_st())
        if all(map(_gbk_l1, ugc)) and cb <= gb and has_st and not all_b5: return False
        if lge(cjk, 2) and lge(gc, len(cjk)):
            cs = _avg_log(cjk, cht_log)
            gs = _avg_log(gc, gbk_log)
            if (gb > cb and (gs >= cs - (1.5 if has_st else 0.5) or (cb == 0 and has_st))) or (gb == cb == 0 and gs > cs + (1.5 if all_b5 else 0.5)): return False
    return _cjk_ok(t, cjk, (lambda c: c in kh or _big5_l1(c)) if lge(cjk, 2) else kh.__contains__, cyr)
def _is_cp1252_prose(raw): return _is_prose_raw(raw) and not _is_known_cp950(raw, True)
def decode_text(raw):
    raw = _cstr(raw)
    if (t := _decode_utf8(raw)) is not None: return t.replace("\ufeff", "")
    prose = _is_prose_raw(raw)
    cyr = _is_cyr(raw)
    known = _is_known_cp950(raw, prose, cyr)
    if prose and not known: return raw.decode("cp1252").translate(_ASCII_PUNCT)
    if known: return raw.decode("cp950")
    all_caps = cyr and all(b != 0xB8 and b < 0xE0 for b in raw)
    dec = {}
    st = None
    for c in _QT51:
        if (t := _decode_utf8(raw, c)) is None: continue
        cjk = _cjk_str(t)
        uc = set(_cjk_str(t))
        if not _emb_cjk(raw, t, prose):
            gbk_han, _, _, _, gbk_bi2, punct, _ = (st := st or _decode_stats())
            if not _bad_non_cjk(t, punct):
                skip_g = c == "gbk" and leq(cjk, 1) and (not _gbk_l1(cjk[0]) or (not cyr and _is_ambig_big5_l1(raw, t, cjk, gbk_bi2, punct)))
                if cjk and (uc <= gbk_han if c == "gbk" else all(x in _known_han() or (lge(cjk, 2) and _big5_l1(x)) for x in uc)) and not skip_g:
                    if not cyr: return t
                    if c == "gbk" and ((all(map(_gbk_l1, uc)) and not all_caps) or (lge(cjk, 2) and _bi_hits(t, gbk_bi2) >= max(1, len(cjk) // 2))): return t
                elif not cjk and not cyr: return t
        dec[c] = (t, cjk)
    if cyr: return raw.decode("cp1251")
    for c in _QT50:
        if c in dec and (cjk := sub2(dec, c, 1)) and not _emb_cjk(raw, t := sub2(dec, c, 0), prose):
            gbk_han, _, _, _, _, punct, _ = st
            if not _bad_non_cjk(t, punct) and _cjk_ok(
                t, cjk, gbk_han.__contains__ if c == "gbk" else (lambda x: x in _known_han() or _big5_l1(x)), False,
            ): return t
    if (t := _decode_utf8(raw, "cp1252")) is not None: return t
    if (t := _decode_utf8(raw, "cp932")) is not None and not _emb_cjk(raw, t,
            prose) and (has_kana(t) or nany((_is_cjk(x) for x in t))): return t if has_kana(t) else t.translate(_ASCII_PUNCT)
    return raw.decode("cp1252", "replace")
def _moji_char(ch, after_lower, before_lower=False, before_end=False, after_i=False, all_caps_prev=False, prev_n=False, next_u=""):
    known = ch in _known_han()
    if known and not (before_lower or before_end or next_u): return
    for mode, codecs in _QT49:
        for codec in codecs:
            try: raw = ch.encode(codec)
            except UnicodeEncodeError: continue
            if lne(raw, 2) or not raw[1:].isalpha(): continue
            ok, c2 = (vin(raw, 0, b"\x85\x91\x92\x93\x94\x96\x97\xb4")) if mode == 0 else (0xE0 <= raw[0] <= 0xFF and vne(raw, 0,
                    0xF7) and after_lower and raw[1:].islower()), raw[1:]
            if (ok if not known else (before_lower and ok) or (veq(raw, 0, 0xB4) and (
                    (before_end and (((after_lower or after_i) and (c2 in (b"d", b"s") or (c2 == b"m" and after_i) or (c2 == b"t" and prev_n))) or (after_i and c2 == b"M") or (all_caps_prev and (c2 in (b"D", b"S") or (c2 == b"T" and prev_n)))))
                    or (next_u and next_u.isascii() and (all_caps_prev or after_i) and (c2 + next_u.encode("ascii")) in (b"LL", b"RE", b"VE"))))): return raw.decode("cp1252").translate(_ASCII_PUNCT)
    return
def repair_mojibake_text(text):
    if ntext(text) or not text or text.isascii() or llt(text.encode("ascii",
        "ignore"), 0.7 * len(text)): return text  # encode keeps exactly the ASCII characters
    text = _STRAY.sub("", text)
    hits = []
    n = len(text)
    for m in _MOJI_CJK.finditer(text):
        prev = m[1]
        at = m.start(2)
        _c0 = at + 2
        nxt = text[at + 1:_c0]
        nxt_u = nxt if nxt and nxt.isascii() and nxt.isupper() and not (_c0 < n and text[_c0].isalpha()) else ""
        if (r := _moji_char(m[2], prev[-1].islower(), bool(nxt and nxt.isascii() and nxt.islower()), not (nxt and nxt.isalpha()), prev == "I",
                prev.isupper(), vin(prev, -1, "nN"), nxt_u)): ap(hits, at, r)
    if not hits or lne(hits, sum(map(_is_cjk, text))): return text
    parts = []
    pos = 0
    for at, rep in hits:
        parts.extend((text[pos:at], rep))
        pos = at + 1
    parts.append(text[pos:])
    return j0(parts)
_MOJI_MEMO = {}
def is_mojibake_text(text):
    if ntext(text): return False
    if (hit := _MOJI_MEMO.get(text)) is None:
        hit = "\ufffd" in text or "嚙踝蕭" in text or (bool(_CORRUPT_Q.search(text)) and nrx(_WORD_OR_CJK,
                text)) or bool(_LATIN1_RUN.search(text)) or repair_mojibake_text(text) != text  # 嚙踝蕭: U+FFFD bytes read back as Big5
        if llt(_MOJI_MEMO, 1 << 20): _MOJI_MEMO[text] = hit  # pure function of the text; bounded like the unify memo
    return hit
def parse_strings(data, kind): return {sid: data[ts:end - 1].split(b"\0", 1)[0] for sid, _s, ts, end in _lstring_spans(data, kind, unique_ids=True)}
def _rewrite_strings(data, kind, fn):
    rows = []
    changed = {}
    for sid, start, ts, end in _lstring_spans(data, kind, unique_ids=True):
        rep = fn(sid, data[ts:end - 1])
        ap(rows, sid, data[start:end] if rep is None else _encode_strings_entry(kind, rep.encode()))
        if rep is not None: changed[sid] = rep
    return (_build_strings_table(rows) if changed else data), changed
def fill_strings(data, kind, dictionary, *, allow_empty=False, skip=()):
    return _rewrite_strings(data, kind, lambda sid, raw: None if sid in skip or not (dictionary or allow_empty) or (_decode_utf8(raw) is None and (((dec := decode_text(raw)) not in (dictionary or {}) and _is_corrupted_string(raw) and "??" in dec) or _unusable_raw(raw, dec, dictionary))) else _translation_for(decode_text(raw), dictionary, "localized_strings"))
def _decode_utf8(raw, codec="utf-8"):
    try: return raw.decode(codec)
    except UnicodeDecodeError: return
def _is_corrupted_string(raw):
    if (s := _decode_utf8(raw)) is not None: return is_mojibake_text(s)
    if _is_truncated_utf8(raw) or not _is_known_cp950(raw): return True
    s950 = raw.decode("cp950")
    return is_mojibake_text(s950) or "??" in s950 or nrx(_WORD_OR_CJK, s950)
def _official_bsa_strings(game_dir, stem, kind, cache=None):
    stem_cf = stem.casefold()
    kind_cf = kind.casefold()
    if not game_dir or stem_cf not in _QT48: return {}, {}
    if (key := (str(bsa := Path(game_dir, 'Data/Skyrim - Interface.bsa')), stem_cf, kind_cf)) not in (cache := {} if cache is None else cache):
        if nisf(bsa): return {}, {}
        try:
            if (inv := cache.get(("inv", str(bsa)))) is None: inv = cache[("inv", str(bsa))] = {cfk(r, "name"): r for r in _archives.bsa_inventory(bsa)}
            total = fsz(bsa)
            with bsa.open("rb") as h:
                out = {lang: parse_strings(_archives.bsa_member_data(h, r, total),
                        kind_cf) for lang in _QT1039 if (r := inv.get('strings/{}_{}.{}'.format(stem_cf, lang, kind_cf)))}
            cache[key] = (gd(out, "chinese"), gd(out, "english"))
        except _READ_ERRORS: cache[key] = ({}, {})
    return cache[key]
def _book_text(t): return _TAG.sub(" ", _QR104.sub(" ", t))
def _official_cn(c): return ct if c and not _is_corrupted_string(c) and classify(ct := decode_text(c)) in _QT1038 and not has_kana(
        ct) and not has_hangul(ct) else None
def _repair_string(sid, raw, dictionary, cn_map, en_map, *, surface="localized_strings"):
    dictionary = dictionary or {}
    # Official CHT strings that kept an untranslated English block (40+ consecutive words) take the official Chinese text directly, never a dictionary entry.
    partial = not (corrupt := _is_corrupted_string(raw)) and surface == "localized_strings" and cn_map and (t := _decode_utf8(raw)) and classify(t) == "CHT" and _EN_RUN.search(e := _book_text(t)) and (ct := _official_cn(cn_map.get(sid))) is not None and 4 * len(_EN_WORDS.findall(_book_text(ct))) < len(_EN_WORDS.findall(e))
    if not (corrupt or partial): return
    txt = _decode_utf8(raw)
    en_txt = decode_text(en_raw) if (en_raw := en_map.get(sid) if en_map else None) is not None else None
    en_ok = bool(en_txt is not None and "\ufffd" not in en_txt and _WORD_OR_CJK.search(en_txt))
    if txt is not None and "\ufffd" not in txt and nrx(_LATIN1_RUN, txt) and repair_mojibake_text(txt) == txt and not en_ok: return
    src_d = None if partial else en_txt if en_txt is not None else ((dec if not _unusable_raw(raw, dec := decode_text(raw), dictionary) else None) if txt is None else (txt if repair_mojibake_text(txt) != txt else None))
    rep = _translation_for(src_d, dictionary, surface) if src_d is not None else None
    if (rep is None or "\ufffd" in rep or classify(rep) != "CHT") and cn_map and (cn_raw := cn_map.get(sid)) and not _is_corrupted_string(cn_raw):
        cn_txt = decode_text(cn_raw)
        rep = taiwan_unify(owner_terms.apply(en_txt, _s2twp_output(cn_txt) if classify(cn_txt) == "CHS" else cn_txt), surface=surface)
    if rep is None and en_ok and not is_mojibake_text(en_txt): rep = en_txt
    if rep is None and txt is None and not _raw_untrusted(raw, dec := decode_text(raw)): rep = dec
    return None if (rep is None or "\ufffd" in rep or is_mojibake_text(rep) or rep == txt or ("??" in rep and not (dictionary and src_d in dictionary))) else rep
def repair_corrupted_strings(data, kind, dictionary, cn_map, en_map): return _rewrite_strings(data, kind, lambda sid, raw: _repair_string(sid, raw, dictionary, cn_map, en_map))
def _origins(masters, path): return [m.casefold() for m in masters] + [ncf(path)]
def _record_error(path, kind, form_id, pos,
        exc): return PluginError('{}: {} {:08X} at file offset {} (payload starts {}): {}'.format(path.name, kind.decode('latin-1'), form_id, pos,
                pos + 24, exc))
_VMAD_FIXED = {0: 0, 1: 8, 3: 4, 4: 4, 5: 1}
_VMAD_ARRAY = {11: 8, 13: 4, 14: 4, 15: 1}
def _vmad_spans(p, *, all_strings=False, objs=None):
    pos, spans = 0, []
    def take(n):
        nonlocal pos
        if (pos := pos + n) > len(p): raise ValueError("truncated VMAD")
        return p[pos - n:pos]
    def wstr():
        return pos, take(_upk("<H", take(2))[0])
    ver, fmt, scripts = _upk("<hhH", take(6))
    if ver not in _QT105 or fmt != 2: raise ValueError("unsupported VMAD version")
    for _ in range(scripts):
        script = wstr()[1].decode("latin-1").casefold()
        _ = take(1)
        for _ in range(_upk("<H", take(2))[0]):
            name, (ptype, _status) = wstr()[1].decode("latin-1").casefold(), take(2)
            if ptype in _VMAD_FIXED or ptype in _VMAD_ARRAY:
                raw = take(_VMAD_FIXED[ptype] if ptype in _VMAD_FIXED else _upk("<I", take(4))[0] * _VMAD_ARRAY[ptype])
                if objs is not None and ptype in _QT106: objs += [_u32(raw, o) for o in range(4, len(raw), 8)]  # object: u16, alias, FormID
            elif ptype in _QT107:
                for _ in range(1 if ptype == 2 else _upk("<I", take(4))[0]):
                    if (start := wstr()) and (all_strings or (ptype, name) == _QT1040 or (ptype, name) == _QT1041 and start[1][:1] != b"$"): ap(spans,
                            start[0], pos, start[1], script if name == "pages" else "")
            else: raise ValueError("unknown VMAD property type")
    return spans
def _vmad_skeleton(p, spans):
    if not spans: return sha256_bytes(p)
    parts = []
    last = 0
    for s, e, *_ in spans:
        parts.extend((p[last:s], b"\0"))
        last = e
    return sha256_bytes(b"".join((*parts, p[last:])))
def _vmad_texts(payload):
    try: return _vmad_spans(payload)
    except (ValueError, _SE): return []
def _vmad_rewrite(p, reps):
    if any(ntext(v) or not v or is_translation_key(v) for v in reps.values()): return p, 0
    spans = _vmad_texts(p)
    parts = []
    last = 0
    for i, (start, end, *_) in enumerate(spans):
        if (new := reps.get(i)) is not None:
            if lgt(enc := new.encode(), 0xFFFF): return p, 0
            parts += [p[last:start], _pk("<H", len(enc)), enc]
            last = end
    data = b"".join(parts) + p[last:]
    _c0 = len(spans)
    ok = leq(enc_all := [s[2] for s in _vmad_texts(data)], _c0) and all(veq(enc_all, i, enc_u(reps[i]) if i in reps else s[2]) for i, s in enumerate(spans))
    return (data, sum(i in reps for i in range(_c0))) if ok and lle(reps, _c0) else (p, 0)
_CELL_CHILDREN = frozenset(_QT47)
def _valid_grup(mm, kind, gpath, seen_parents=None):
    if not gpath: return False
    gt = tuple(_u32(mm, gp + 12) for gp in gpath)
    g0_l = mm[gpath[0] + 8:gpath[0] + 12]
    if g0_l not in _TOP_GROUPS or vne(gt, 0, 0): return False
    if seen_parents is not None:
        pkind_map = {1: b"WRLD", 6: b"CELL", 7: b"DIAL"}
        for depth, gp in enumerate(gpath):
            if vin(g := _up("<II", mm, gp + 8), 1, pkind_map) and gne(seen_parents, (pkind_map[g[1]], g[0]), gpath[:depth]): return False
    if kind == b"INFO": return g0_l == b"DIAL" and gt == _QT110
    if kind == b"CELL": return (g0_l == b"CELL" and gt in _QT46) or (g0_l == b"WRLD" and gt in _QT45)
    if kind in _CELL_CHILDREN:
        if vin(gt, -1, _QT44) and (llt(gt, 2) or vne(gt, -2, 6) or mm[gpath[-1] + 8:gpath[-1] + 12] != mm[gpath[-2] + 8:gpath[-2] + 12]): return False
        base = gt[:-1] if vin(gt, -1, _QT44) else gt
        return (g0_l == b"CELL" and base in _QT43) or (g0_l == b"WRLD" and base in _QT42)
    return g0_l == kind and gt == (0,)
_MULTI_SUBS = _bm(_CT["multi_subs"])
def read_plugin_text(path, *, all_groups=False, data=None):
    res = mkd('masters localized records rtypes parents dups bad_groups texts errors edids tabs vmad_digests vmad_payloads nontext_digests sub_counts',
            [], False, set(), {}, defaultdict(set), set(), False, [], [], {}, {}, {}, {}, {}, {})
    def walk(mm, size):
        hdr = read_tes4(mm, size)
        seen_parents = {}
        last_path = None
        gparents = []
        _c0 = hdr["masters"]
        res["masters"], res["localized"], origins = _c0, bool(hdr["flags"] & 0x80), _origins(_c0, path)
        for (pos, kind, flags, fid, end, _d), gpath in _record_paths(mm, size, hdr["start"], top=None if all_groups else _TOP_GROUPS):
            if all_groups and (not fid or not _valid_grup(mm, kind, gpath, seen_parents)): res["bad_groups"] = True
            if not fid: continue
            if all_groups and kind in _QT16: seen_parents[(kind, fid)] = gpath
            idx = (fid >> 24) & 0xFF
            oid = fid & 0xFFFFFF
            if idx >= len(origins):
                vapp(res, "errors", 'unresolved FormID master index {} at offset {}'.format(idx, pos))
                continue
            if (rk := ((origin := origins[idx]), oid)) in res["records"]: res["dups"].add(rk)
            res["records"].add(rk)
            res["rtypes"][rk] = kind.decode("latin-1")
            if gpath is not last_path: last_path, gparents = gpath, [(g[1], origins[g[0] >> 24],
                    g[0] & 0xFFFFFF) for gpos in gpath if vin(g := _upf("<II", mm, gpos + 8), 1, _QT1042) and g[0] >> 24 < len(origins)]  # once per group path
            for gp in gparents:
                _c1 = gp[0]
                if (_c1 == 7 and kind == b"INFO") or (_c1 == 6 and kind in _CELL_CHILDREN) or (_c1 == 1
                        and (kind == b"CELL" or kind in _CELL_CHILDREN)): sub2(res, "parents", gp).add(rk)
            if (wanted := _SUBS.get(kind)) is None:
                if all_groups:
                    res["bad_groups"] = True
                    with suppress(_PARSE_ERRORS):
                        for sub, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                            if sub == b"VMAD":
                                push(res["vmad_payloads"], rk, payload)
                                push(res["vmad_digests"], rk, sha256_bytes(payload))
                continue
            seen, rtype, edid, edid_n, vmad_n, gmst_p, nt = defaultdict(int), kind.decode(), b"", 0, 0, [], _sha256(kind + _pk("<I", flags & ~0x40000))
            try:
                for sub, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if sub not in wanted and sub != b"VMAD":
                        cp = _clamp_sub_formids(kind, sub, payload, len(_c0))
                        nt.update(sub + _pk("<I", len(cp)) + cp)
                    if sub == b"EDID":
                        edid = res["edids"][(origin, oid)] = _cstr(payload)
                        edid_n += 1
                    if sub == b"VMAD":
                        vmad_n += 1
                        if all_groups and vmad_n > 1: res["bad_groups"] = True
                        spans = []
                        if sub in wanted and (all_groups or not res["localized"]):
                            if all_groups:
                                try: spans = _vmad_spans(payload)
                                except (ValueError, _SE):
                                    import modops_vfs_engine as vfs
                                    try: vfs.parse_vmad(payload)
                                    except (ValueError, _SE): res["bad_groups"] = True
                                    spans = []
                            else: spans = _vmad_texts(payload)
                            for s in spans:
                                vapp(res, "texts", (origin, oid, rtype, "VMAD", seen["VMAD"], s[2]))
                                if s[3]: res["tabs"][(origin, oid, seen["VMAD"])] = s[3]
                                seen["VMAD"] += 1
                        push(res["vmad_digests"], rk, _vmad_skeleton(payload, spans))
                        if all_groups: push(res["vmad_payloads"], rk, payload)
                    elif sub in wanted:
                        name = sub.decode()
                        val = _u32(payload) if res["localized"] and leq(payload, 4) else _cstr(payload)
                        n, seen[name] = seen[name], seen[name] + 1
                        if kind == b"GMST":
                            if all_groups and name == "DATA" and n > 0: res["bad_groups"] = True
                            ap(gmst_p, name, n, payload, val)
                        else:
                            if all_groups and n > 0 and sub not in gseq(_MULTI_SUBS, kind): res["bad_groups"] = True
                            if val and rk != _QT1043: vapp(res, "texts",
                                    (origin, oid, rtype, name, n, val))  # Player 0x7: any override breaks player FaceGen tint
            except _PARSE_ERRORS as exc: raise _record_error(path, kind, fid, pos, exc) from exc
            finally:
                res["nontext_digests"][rk] = nt.digest()
                if seen: res["sub_counts"][rk] = dict(seen)
                if kind == b"GMST":
                    if all_groups and (edid_n != 1 or vne(seen, "DATA", 1) or edid[:1] not in (b"s",
                            b"S") or edid.lower() in _GMST_INTERNAL): res["bad_groups"] = True
                    res["texts"] += [(origin, oid, rtype, name, n, val) for name, n, payload, val in gmst_p if (edid[:1] in (b"s", b"S") if all_groups else _gmst_text(edid, payload, res["localized"]) and val)]
    try:
        if data is not None: walk(memoryview(data), len(data))
        else: _open_plugin(path, walk)
    except _READ_ERRORS as exc: vapp(res, "errors", 'parse error: {}: {}'.format(type(exc).__name__, exc))
    return res
@lru_cache(maxsize=1)
def _parser_version():
    mods = _QT41
    return (sys.version, *(hash_file(Path(__file__).with_name(n)) for n in mods))
def _parsed(mo2, name, key, build, *, keep=lambda value: True):
    if mo2 is None or nisd(root := Path(mo2, "modops")): return build()
    path, key = root / "cht-parse" / (sha256_bytes(name.encode("utf-8", "surrogatepass"))[:32] + ".bin"), (_parser_version(), name, *key)
    with suppress(OSError, EOFError, IndexError, TypeError, ValueError):
        if veq(hit := marshal.loads(path.read_bytes()), 0, key): return hit[1]
    if keep(value := build()):
        try: arb_p(path, marshal.dumps((key, value)))
        except _E_OV: pass  # the cache is optional
    return value
def plugin_index(path):
    res = mkd('masters own overrides errors', [], {}, {}, [])
    def walk(mm, size):
        hdr = read_tes4(mm, size)
        _c0 = hdr["masters"]
        res["masters"], origins, own_idx = _c0, _origins(_c0, path), len(_c0)
        for _p, kind, _f, fid, _e, _d in iter_records(mm, size, hdr["start"]):
            if fid:
                idx = (fid >> 24) & 0xFF
                oid = fid & 0xFFFFFF
                if idx == own_idx: res["own"][oid] = kind.decode()
                elif idx < own_idx: res["overrides"][(origins[idx], oid)] = kind.decode()
                else: vapp(res, "errors", f"unresolved FormID master index {idx}")
    try: _open_plugin(path, walk)
    except (OSError, ValueError, _SE) as exc: vapp(res, "errors", 'parse error: {}: {}'.format(type(exc).__name__, exc))
    return res
def plugin_header(path):
    def read(mm, size):
        hdr = read_tes4(mm, size)
        flags = hdr.pop("flags")
        for k in _QT40: hdr.pop(k)
        return {**hdr, "flags": flags, "esl": bool(flags & 0x200), "localized": bool(flags & 0x80)}
    return _open_plugin(path, read)
class _BSAResource:
    def __init__(self, archive, relative, entry):
        self.archive, self.relative, self.entry, self._data = archive, relative, entry, None
        self.name = relative.rsplit("/", 1)[-1]
        self.stem = self.name.rsplit(".", 1)[0]
    def __str__(self): return f"{self.archive}::{self.relative}"
    def read_bytes(self):
        if self._data is None:
            with self.archive.open("rb") as h: self._data = _archives.bsa_member_data(h, self.entry, fsz(self.archive))
        return self._data
def _surface(rel):
    if (m := _TRANSLATION_FILE.match(rel)) and veq(m, 2, "english"): return "translation_txt"
    if _STRINGS_REL.fullmatch(rel): return "localized_strings"
    return next(
        (name for rx, name in ((_MCM_REL, "mcm_config"), (_TWEEN_REL, "tween_json"), (_SCRIPT_REL, "pex_notifications")) if rx.fullmatch(rel)),
        "skse_ui" if skse_ui_pattern(rel) else None,
    )
def _resource_path(relative):
    rel = slcf(relative)
    if ":" in rel or rel.startswith("/") or any(p in _QT39 for p in rel.split("/")): raise ValueError("unsafe resource path")
    return rel
def _bsa_resources(path, *, all_pex=False, scripts=False):
    resources = {}
    for r in _archives.bsa_inventory(path):
        rel = _resource_path(r["name"])
        if (rel.startswith("strings/") and rel.endswith(_QT1044) or ((rel.startswith("interface/") and rel.endswith(".txt")) if all_pex
            else _TRANSLATION_FILE.match(rel))
                or (rel.startswith("scripts/") and rel.endswith(".pex") if all_pex else (m := _SCRIPT_REL.fullmatch(rel)) and (scripts or pex_notification_literals_for(m[1])))):
            if rel in resources: raise ValueError("duplicate BSA resource")
            resources[rel] = _BSAResource(path, rel, r)
    return resources
def _decode_ini_bytes(data):
    for codec in _QT38:
        with suppress(UnicodeDecodeError, LookupError):
            text = data.decode(codec)
            if codec != "mbcs" or nany((0x80 <= ord(ch) <= 0x9F for ch in text)): return text
    raise UnicodeDecodeError("utf-8", data, 0, min(1, len(data)), "no supported INI text encoding")
def _lenient_main_ini(data):
    lines = []
    section = None
    seen = set()
    for line in _decode_ini_bytes(data).splitlines():
        s = line.strip()
        if not s or s.startswith(_QT113): continue
        if s.startswith("[") and (close := s.find("]")) > 1 and s[1:close].strip():
            section = s[1:close].strip()
            lines.append("[" + section.casefold() + "]")
        elif section is not None and "=" in line:
            key, val = line.split("=", 1)
            if (name := key.strip()) and (ident := (section.casefold(), name.casefold())) not in seen:
                seen.add(ident)
                lines.append(name + "=" + val)
    return jn(lines) + "\n"
def _runtime_settings(ctx):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    main = pf(ctx, "Skyrim.ini")
    if nisf(main) and ga(ctx, "ini"): main = ctx.ini / "Skyrim.ini"
    paths = ([ctx.game / "Skyrim_Default.ini"] if nisf(main) and ga(ctx, "game") else []) + ([main] if isf(main) else [])
    paths.extend((pf(ctx, "SkyrimCustom.ini"), pf(ctx, "initweaks.ini")))
    inputs = {}
    for p in paths:
        if isf(p):
            raw = p.read_bytes()
            inputs[str(p)] = sha256_bytes(raw)
            parser.read_string(_lenient_main_ini(raw))
    if (lang := parser.get("general", "sLanguage", fallback="ENGLISH").casefold()) != "english": raise ValueError("CHT fill requires runtime sLanguage=ENGLISH")
    arcs = [n.strip() for k in _QT37 for n in parser.get("archive", k, fallback="").split(",") if n.strip()]
    return mkd('language configured_archives ini_inputs ini_ignored', lang, arcs, inputs, [])
def _data_folders(mo2, enabled, game):  # lowest priority first
    return ([(GAME_LABEL, Path(game, "Data"))] if game else []) + [(m, Path(mo2, "mods", m)) for m in enabled] + [("(overwrite)", Path(mo2, "overwrite"))]
def runtime_resources(ctx, enabled, order):
    settings = _runtime_settings(ctx)
    archives = {}
    plugin_inis = {}
    for owner, folder in _data_folders(ctx.mo2, enabled, ctx.game):
        if isd(folder):
            for p in sorted(folder.iterdir()):
                if isf(p) and extcf(p) == ".bsa": archives[ncf(p)] = (owner, p)
                elif isf(p) and extcf(p) == ".ini": plugin_inis[ncf(p)] = p
    names = list(settings["configured_archives"])
    for plugin in order:
        stem = stemcf(Path(plugin))
        if ini := plugin_inis.get(stem + ".ini"):
            raw = ini.read_bytes()
            settings["ini_inputs"][str(ini)] = sha256_bytes(raw)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read_string(_decode_ini_bytes(raw))
                names.extend(n.strip() for sec in parser.sections() if cfeq(sec, "archive") for k in _QT1045 for n in parser.get(sec, k,
                        fallback="").split(",") if n.strip())
            except (configparser.Error, UnicodeDecodeError) as exc: vapp(settings, "ini_ignored", {"path": str(ini), "reason": type(exc).__name__})
        names.extend((stem + ".bsa", stem + " - textures.bsa"))
    found, settings["loaded_archives"] = defaultdict(list), []
    for key in reversed(_ul(reversed([n.casefold() for n in names]))):
        if key in archives:
            owner, p = archives[key]
            vapp(settings, "loaded_archives", {"mod": owner, "path": str(p)})
            for rel, res in _bsa_resources(p, all_pex=(owner == FILL_MOD), scripts=True).items(): vapp(found, rel, (owner, res))
    for rel, chain in _loose_providers(ctx.mo2, enabled, ctx.game).items(): found[rel].extend(chain)
    return _with_notifying_pex(found, ctx.mo2), settings
def resource_providers(mo2, enabled_lowest_first, game=None): return _with_notifying_pex(_loose_providers(mo2, enabled_lowest_first, game), mo2)
def _loose_providers(mo2, enabled_lowest_first, game=None):
    found = defaultdict(list)
    def child(folder, name): return d if folder and (d := _child(folder, name)) and isd(d) else None
    for name, folder in _data_folders(mo2, enabled_lowest_first, game):
        if nisd(folder): continue
        def add(rel, p): vapp(found, rel.casefold(), (name, p))
        for p in (strings.rglob("*") if (strings := child(folder, "strings")) else ()):
            if isf(p) and extcf(p) in _QT36: add("strings/" + relp(p, strings), p)
        if interface := child(folder, "interface"):
            for rel, e in scan_tree(interface):
                irel = "interface/" + rel
                if (_TWEEN_REL.fullmatch(irel)
                        or (irel.endswith(".txt") and (name == FILL_MOD or _TRANSLATION_FILE.match(irel)))
                        or skse_ui_pattern(irel)):
                    add(irel, Path(e.path))
        for p in ((scripts.rglob("*.pex") if name == FILL_MOD else scripts.glob("*.pex")) if (scripts := child(folder, "scripts")) else ()):
            if isf(p): add("scripts/" + relp(p, scripts), p)
        with suppress(OSError), os.scandir(folder) as it:
            for e in it:
                if isf(e) and ((rl := ncf(e)).endswith("_desc.ini") or skse_ui_pattern(rl)):
                    add(rl, Path(e.path))
        for sub in (cfg.iterdir() if (cfg := child(child(folder, "mcm"), "config")) else ()):
            if isd(sub) and (target := _child(sub, "config.json")) and isf(target): add(f"mcm/config/{sub.name}/config.json", target)
        if (plugins := child(child(folder, "skse"), "plugins")) and (rx := _skse_ui()["skse_rx"]):
            for rel, e in scan_tree(plugins):
                if rx.fullmatch(sr := "skse/plugins/" + rel): add(sr, Path(e.path))
    return dict(found)
def active_plugins(profile): return [x for x in active_plugins_list(profile) if x]
class _ModRow:
    def __init__(self, name): self.name, self.surfaces, self.plugins, self.samples, self.problems = name, {}, [], [], []
    def count(self, surface, key): self.surfaces.setdefault(surface, {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0})[key] += 1
    def sample(self, plugin, formid, record, subrecord, text, source=None):
        if llt(self.samples,
                SAMPLE_LIMIT): self.samples.append({"plugin": plugin, "formid": formid, "record": record, "subrecord": subrecord, "text": text[:120],
                        **({"strings": source} if source else {})})
    def totals(self):
        out = {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0}
        for row in self.surfaces.values():
            for k, v in row.items(): out[k] += v
        return out
    def as_dict(self):
        t = self.totals()
        untrans = t["EN"] + t["CHS"] + t["KO"]
        judged = t["CHT"] + untrans + t["JA"]
        return mkd('mod plugins untranslated japanese_source percent_cht totals surfaces samples problems', self.name, sorted(self.plugins), untrans,
                t["JA"], round(100.0 * t["CHT"] / judged, 2) if judged else None, t, self.surfaces, self.samples, self.problems)
def _decode_data(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"): return raw.decode("utf-16")
    if b"\0" in raw[:200]: return raw.decode("utf-16-le", "replace")
    try: return raw.decode("utf-8-sig")
    except UnicodeDecodeError: return decode_text(raw)
def _txt_lines(text, keepends=False): return [m[0] if keepends else m[0].rstrip("\r\n") for m in _TXT_LINE.finditer(text) if m[0]]
def _translation_txt_pairs(data):
    return [(scf(ln.partition("\t")[0]),
            ln.partition("\t")[2].rstrip("\r\n")) for raw_ln in _txt_lines(_decode_data(data)) if (ln := raw_ln.lstrip("\ufeff")).startswith(
                    "$") and "\t" in ln]
def _parse_translation_txt_data(data):
    out = {}
    for k, v in _translation_txt_pairs(data): out.setdefault(k, v)
    return out
def parse_translation_txt(path): return _parse_translation_txt_data(path.read_bytes())
_MISSING_TRANSLATION_KEYS = {k: tuple(map(tuple, v)) for k, v in vit(qa_table("translate"), "missing_translation_keys")}
def _keyed_lines(text): return [(k.strip(), v) for ln in _txt_lines(text) if (s := ln.lstrip("\ufeff")).startswith("$") and "\t" in s for k, _, v in [s.partition("\t")]]
def add_missing_translation_keys(data, name, lower=()):
    if not (missing := (*gseq(_MISSING_TRANSLATION_KEYS, name.casefold()), *lower)) or nsw(data, b"\xff\xfe"): return data
    text = data[2:].decode("utf-16-le")
    lines = {}
    have = {k.casefold() for k, _ in _keyed_lines(text)}
    for k, v in missing: lines.setdefault(k.casefold(), '{}\t{}\r\n'.format(k, v))
    extra = j0((line for k, line in lines.items() if k not in have))
    return data + (("" if not text or text.endswith(_QT35) else "\r\n") + extra).encode("utf-16-le") if extra else data
def _has_pua(text): return any(0xE000 <= ord(c) <= 0xF8FF for c in text)
def _clean_txt_bytes(raw):
    if nsw(raw, b"\xff\xfe"): return False
    try: raw[2:].decode("utf-16-le")
    except UnicodeDecodeError: return False
    pairs = _translation_txt_pairs(raw)
    return bool(pairs) and nany((is_mojibake_text(v) or _has_pua(v) for _, v in pairs))
def translation_source(sc, rel, path):
    raw = path.read_bytes()
    lower = []
    chain = [below for mod, below in reversed(gseq(sc.providers, rel)) if mod != FILL_MOD and below != path]
    if nsw(raw, b"\xff\xfe"):
        picked = None
        for below in chain:
            with suppress(OSError, ValueError):
                if _clean_txt_bytes(cand := below.read_bytes()):
                    picked = cand
                    break
        if picked is not None:
            with suppress(ValueError):
                lower += [(k, v) for k, v in _keyed_lines(_decode_data(raw)) if not is_mojibake_text(v) and not _has_pua(v)]
            raw = picked
        else:
            raw = b"\xff\xfe" + _decode_data(raw).encode("utf-16-le")
    for below in chain:
        with suppress(OSError, ValueError): lower += _keyed_lines(_decode_data(below.read_bytes()))
    return add_missing_translation_keys(raw, path.name, lower)
def _rewrite_translation_txt(data, fn, *, check_delims=False, with_occ=False):
    if nsw(data, b"\xff\xfe"): raise ValueError("Interface translation must have a UTF-16LE BOM")
    parts = [data[:2]]
    changed = {}
    offset = 2
    occ = defaultdict(int)
    for line in _txt_lines(data[2:].decode("utf-16-le"), keepends=True):
        enc = line.encode("utf-16-le")
        content = line.rstrip("\r\n")
        raw_key, sep, val = content.partition("\t")
        key = raw_key.lstrip("\ufeff")
        k_cf = scf(key)
        if key.startswith("$") and sep:
            n, occ[k_cf] = occ[k_cf], occ[k_cf] + 1
            rep = fn(k_cf, val, n) if with_occ else fn(k_cf, val)
        else: rep = None
        if rep is None or rep == val: parts.append(data[offset:offset + len(enc)])
        else:
            if check_delims and any(c in rep for c in _QT34): raise ValueError("Interface replacement contains a line/column delimiter")
            pfx = len((raw_key + sep).encode("utf-16-le"))
            sfx = len(content.encode("utf-16-le"))
            parts.extend((data[offset:offset + pfx], rep.encode("utf-16-le"), data[offset + sfx:offset + len(enc)]))
            changed[k_cf] = rep
        offset += len(enc)
    return b"".join(parts), changed
def fill_translation_txt(data, dictionary, *, allow_empty=False, name="", official=None):
    def text(k, v): return _ui_override(name, k, official) or _translation_for(v, dictionary, "translation_txt")
    return _rewrite_translation_txt(data, text if dictionary or allow_empty else lambda _k, _v: None, check_delims=True)
def _load_json_dups(raw):
    dups = []
    def hook(pairs):
        d = {}
        for k, v in pairs:
            if k in d: ap(dups, k, d[k])
            d[k] = v
        return d
    return _jl(raw, object_pairs_hook=hook), dups
def _mcm_visit(node, fn):
    if is_dict(node):
        for k, it in node.items():
            low = cf(k)
            if is_text(it) and low in _MCM_TEXT_KEYS: node[k] = fn(it)
            elif low == "options" and is_list(it): node[k] = [fn(x) if is_text(x) else x for x in it]
            else: _mcm_visit(it, fn)
    elif is_list(node):
        for it in node: _mcm_visit(it, fn)
def mcm_display_strings(node):
    out = []
    _mcm_visit(node, lambda text: out.append(text) or text)
    return out
PEX_NOTIFICATIONS = {k.casefold(): tuple(v) for k, v in (gmap(read_json_dict(PEX_NOTIFICATIONS_PATH), "scripts")).items()}
_PEX_OP_ARGS = {int(k): v for k, v in vit(_CT, "pex_op_args")}
_PEX_VARIADIC = {int(k): v for k, v in vit(_CT, "pex_variadic")}
def pex_notification_literals_for(script):
    key = script.casefold()
    return gseq(PEX_NOTIFICATIONS, key) + tuple(lit for pfx, lits in PEX_NOTIFICATIONS.items() if pfx.endswith("__") and key.startswith(pfx) for lit in lits)
def _pex_notify_literals(data):
    if nrx(_PEX_NOTIFY, data): return ()
    try: functions, members, names = _pex_parse(data)
    except (IndexError, ValueError, _SE): return ()
    held = defaultdict(set)
    size = None
    for name, text in members: held[name.casefold()].add(text)
    while size != (size := sum(map(len, held.values()))):  # until no variable gains a literal
        shown = set()
        used = set()
        menu = set()
        tabs = set()
        for _name, _calls, _lits, code in functions:
            temps, pages, now = {}, set(), set()  # now: temporaries that hold the open page
            def texts(arg): return {arg[1]} if veq(arg, 0, 2) else temps.pop(arg[1].casefold(), None) or held.get(arg[1].casefold(), ()) if veq(arg, 0,
                    1) else ()  # a compiler temporary is read once
            for op, args in code:
                name = cf(sub2(args, 0, 1)) if args else ""
                if op in _QT33 or op == 33 and name not in pages:  # assign, cast, strcat, one entry read from or written to a list
                    got = {x for a in args[1 + (op == 33):2 if op == 32 else None] for x in texts(a)}
                    if name.startswith("::temp"): temps[name] = got
                    else: (used if name.startswith("::") else held[name]).update(got)  # ::x_var is a property: other scripts read it
                elif op == 33: tabs.update(texts(args[2]))
                elif op == 28 and name == "pages": pages.add(sub2(args, 2, 1).casefold())  # the list of tabs at the left of a menu
                elif op == 28 and name == "currentpage": now.add(sub2(args, 2, 1).casefold())
                elif op == 15: (tabs if any(veq(a, 0, 1) and ((n := a[1].casefold()) in now or cfeq(_name, "onpagereset") and nsw(n,
                        "::")) for a in args[1:]) else used).update(x for a in args[1:] for x in texts(a))
                elif op == 23 and (page := _PEX_MENU.fullmatch(name)):  # self, result and a state name are not text
                    for i, a in enumerate(args[1:]): (used if i < 2 or page[1] and i == 2 or page[2] and i > 2 else menu).update(texts(a))
                else: (shown if op == 25 and name == "debug" and cfin(sub2(args, 1, 1), _QT32) else used).update(x for a in args for x in texts(a))
    def text(x):  # "$Key": its words stand in a translation file
        t = _PEX_TAG.sub("", x)
        if t.startswith("$") or nrx(_QR114, html.unescape(t)) or _PEX_PATH.fullmatch(t) or _PEX_DEBUG.fullmatch(x): return False
        return nfm(_PEX_NAME, t) or cfnin(x,
                names) and (x in tabs or x in menu and t.strip("[].:!?").isalpha() and not _rsearch(r"[a-z][A-Z]",
                        t))  # shortcut: a single word of a notification may double as an identifier; list it in cht-pex-notifications.json once checked
    return tuple(sorted(filter(text, (shown | menu) - used | tabs)))  # the script compares a tab only with the open page: both change together
def pex_literals(script, data): return frozenset() if cfeq(script,
        "dbbigstringarrayexample") else frozenset((*pex_notification_literals_for(script), *_pex_notify_literals(data)))
def _with_notifying_pex(found, mo2):
    memo = {}
    def shows(p):
        try: return b"onpagereset" in (raw := p.read_bytes()).lower() or bool(_pex_notify_literals(raw))
        except _READ_ERRORS: return False
    def notifies(src):  # answers for the whole archive or scripts folder are kept until one of its files changes
        if (box := src.archive if isinstance(src, _BSAResource) else src.parent) not in memo:
            items = [r for r in _bsa_resources(box, scripts=True).values() if r.name.endswith(".pex")] if box.is_file() else [p for p in box.glob("*.pex") if p.is_file()]
            stats = [(p.name, (st := p.stat()).st_size, st.st_mtime_ns) for p in ([box] if isf(box) else items)]
            memo[box] = frozenset(_parsed(mo2, f"{box}|pex", stats, lambda: [ncf(p) for p in items if shows(p)]))
        return ncf(src) in memo[box]
    def keep(rel, chain):
        if not (m := _SCRIPT_REL.fullmatch(rel)) or pex_notification_literals_for(m[1]) or any(n == FILL_MOD for n, _ in chain): return True
        try: return sub2(chain, -1, 0) != GAME_LABEL and notifies(sub2(chain, -1, 1))  # the game's own scripts only show debug text
        except (OSError, ValueError, _SE): return False
    return {rel: chain for rel, chain in found.items() if keep(rel, chain)}
def _pex_parse(data):
    (_, strings, pos), names = _pex_string_table(data), set()
    def text(idx): return dec_r(strings[idx])
    def named(*ids): names.update(text(i).casefold() for i in ids)
    def u(fmt):
        nonlocal pos
        val = _up(fmt, data, pos)
        pos += struct.calcsize(fmt)
        return val[0] if leq(val, 1) else val
    def value():
        k = u(">B")
        if k not in _QT31: raise ValueError("bad .pex value type")
        return (k, None) if k == 0 else (k, u(">H" if k in _QT116 else (">i" if k in _QT117 else ">B")))
    if u(">B"):
        pos += 8
        for _ in range(u(">H")):
            named(*u(">HHH"))
            pos += 1
            lines = u(">H")
            pos += 2 * lines
    for _ in range(u(">H")): named(u(">HB")[0])
    found = []
    variables = []
    def function(name):
        nonlocal pos
        named(u(">HHIB")[0])
        for _ in range(2):
            for _ in range(u(">H")): named(*u(">HH"))
        calls = []
        lits = []
        instrs = []
        for _ in range(u(">H")):
            op = u(">B")
            if op in _PEX_VARIADIC:
                args = [value() for _ in range(_PEX_VARIADIC[op])]
                args += [value() for _ in range(value()[1])]
                ap(calls, op, [text(a[1]) for a in args if veq(a, 0, 1)])
            elif op in _PEX_OP_ARGS: args = [value() for _ in range(_PEX_OP_ARGS[op])]
            else: raise ValueError("unknown .pex opcode")
            lits.extend(text(a[1]) for a in args if veq(a, 0, 2))
            named(*(a[1] for a in args if veq(a, 0, 1)))
            ap(instrs, op, [(a[0], text(a[1])) if vin(a, 0, _QT116) else a for a in args])
        ap(found, name, calls, lits, instrs)
    for _ in range(u(">H")):
        me, _, parent, _, _, state = u(">HIHHIH")
        named(me, parent, state)
        for _ in range(u(">H")):
            vn, kind, _ = u(">HHI")
            named(vn, kind)
            init = value()
            if veq(init, 0, 2): ap(variables, text(vn), text(init[1]))
        for _ in range(u(">H")):
            named(*u(">HHHI")[:2])
            fl = u(">B")
            if fl & 4: named(u(">H"))
            else:
                if fl & 1: function("(get)")
                if fl & 2: function("(set)")
        for _ in range(u(">H")):
            named(u(">H"))
            for _ in range(u(">H")):
                named(fn := u(">H"))
                function(text(fn))
    if pos != len(data): raise ValueError("trailing bytes after .pex objects")
    return found, variables, names
def fill_pex_notifications(data, script, dictionary):
    wanted, (start, strings, end), changed, out = pex_literals(script, data), _pex_string_table(data), {}, []
    for raw in strings:
        try: txt = raw.decode()
        except UnicodeDecodeError:
            out.append(raw)
            continue
        target = None
        if txt in wanted and (val := dictionary.get(txt) or dictionary.get(txt.strip())) and (val := taiwan_unify(val, surface="vmad")) not in (txt, txt.strip()):
            target = (txt[:len(txt) - len(txt.lstrip())] + val + txt[len(txt.rstrip()):]) if val.strip() == val else val
        if target is None or lgt(enc := target.encode(), 0xFFFF): out.append(raw)
        else:
            changed[txt] = target
            out.append(enc)
    return (data[:start] + _pk(">H", len(out)) + b"".join(_pk(">H", len(x)) + x for x in out) + data[end:], changed) if changed else (data, {})
def _rewrite_ini_values(text, swap):
    out = []
    for ln in _txt_lines(text, keepends=True):
        body = ln.rstrip("\r\n")
        if m := _INI_PAIR.fullmatch(body):
            v = m[3].rstrip(" \t")
            out.append(m[1] + swap(m[2].rstrip(" \t"), v) + m[3][len(v):] + ln[len(body):])
        else: out.append(ln)
    return j0(out)
def _rewrite_json_values(text, swap):
    _jl(text)
    toks = list(_JSON_TOK.finditer(text))
    parts = []
    last = 0
    for i in range(2, len(toks)):
        if toks[i - 1].group() == ":" and veq(toks[i - 2].group(), 0, '"') and veq(toks[i].group(), 0, '"'):
            _k0 = toks[i]
            if (new := swap(_jl(toks[i - 2].group()), src := _jl(_k0.group()))) != src:
                parts.extend((text[last:_k0.start()], _jd(new, ensure_ascii=False)))
                last = _k0.end()
    return text if not parts else (lambda o: (_jl(o), o)[1])(j0([*parts, text[last:]]))
def parse_desc_ini(text):
    rows = []
    for line in _txt_lines(text, keepends=True):
        m = None if line.lstrip().startswith(_QT118) else _DESC_ROW.fullmatch(line)
        prio = (p := _QR119.fullmatch(m["tail"] or "")) and p[1] if m else None
        rows.append({"raw": line, **(mkd('key text priority tail eol', m["key"], m["text"], prio, m["tail"] or "", m["eol"]) if m else {})})
    return rows
def translate_desc_ini(text, dictionary):
    out = []
    changed = {}
    for row in parse_desc_ini(text):
        src = row.get("text")
        # a line break or a | would split the row: the trailing fields stay byte for byte
        if src and (tgt := _translation_for(src, dictionary, "plugin")) and tgt != src and batch_problems(src, tgt) is None and nrx(_QR120, tgt):
            changed[src] = tgt
            row["raw"] = '{}|{}{}{}'.format(row['key'], tgt, row['tail'], row['eol'])
        out.append(row["raw"])
    return j0(out), changed
def fill_desc_ini(data, dictionary):
    text, changed = translate_desc_ini(_decode_data(data), dictionary)
    return _bom(data) + text.encode(), changed
def desc_ini_report(winners, limit=10):
    files = 0
    total = 0
    left = []
    for rel, (mod, path) in sorted(winners.items()):
        if not rel.endswith("_desc.ini") or "/" in rel: continue
        try: rows = [r for r in parse_desc_ini(_decode_data(rbytes(path))) if r.get("text")]
        except _E_OV: continue
        files, total = files + 1, total + len(rows)
        left += [mkd('mod file key text', mod, Path(path).name, r["key"], r["text"])
                 for r in rows if classify_source(r["text"]) in _QT7 and not keep_source_text(r["text"])]
    return {"files": files, "total_entries": total, "english_left": len(left), "unique_english": len({r["text"] for r in left}), "samples": left[:limit]}
def fill_tween_json(data, dictionary):
    text = data.decode("utf-8-sig")
    bom = _bom(data)
    changed = {}
    swap = lambda k, s: changed.setdefault(s, t) if k in _QT29 and (t := _translation_for(s, dictionary, "tween_json")) is not None and t != s else s
    return bom + _rewrite_json_values(text, swap).encode(), changed
def _rewrite_line_values(text, rx, swap):
    return j0((
        (b[:m.start(2)] + swap(b[:m.start(2)].strip(), m[2]) + b[m.end(2):] + ln[len(b):])
        if (m := rx.fullmatch(b := ln.rstrip("\r\n"))) and m[2] is not None else ln
        for ln in _txt_lines(text, keepends=True)
    ))
def _build_skse_ui(d):
    grx = lambda p: _rc("^" + _resc(p.casefold()).replace(r"\*\*/", "(?:.*/)?").replace(r"\*", "[^/]*").replace(r"\?", "[^/]") + "$")
    files = {k.casefold(): _rc(v, _RI) for k, v in (gmap(d, "files")).items()}
    specs = [(grx(k), (), "json" if k.endswith(".json") else "ini", p) for k, p in files.items()]
    sk_p = [k for k in files if k.startswith("skse/plugins/")]
    for k, c in (gmap(d, "extra_surfaces")).items():
        kf = k.casefold()
        mode = c.get("mode", "ini")
        ap(specs, grx(kf), tuple(map(grx, gseq(c, "exclude"))), mode, _rc(c["rx"] if mode == "line" else c.get("key_rx", "."), _RI))
        if kf.startswith("skse/plugins/"): sk_p.append(kf)
    return mkd('files specs skse_rx values compare',
        files, tuple(specs), _rc("|".join(f"(?:{grx(k).pattern})" for k in sk_p)) if sk_p else None, dict(gmap(d, "values")),
        {k.casefold(): v for k, v in (gmap(d, "compare_equipment")).items()},
    )
def _skse_ui(): return _config(SKSE_UI_CONFIG_PATH, _build_skse_ui)
def _skse_ui_spec(rel):
    rf, base = (r := rel.casefold()), r.rsplit("/", 1)[-1]
    return nx(((m, p) for rx, ex, m, p in _skse_ui()["specs"] if rx.fullmatch(rf) and nany((e.fullmatch(base) or e.fullmatch(rf) for e in ex))))
def skse_ui_pattern(rel): return sp[1] if (sp := _skse_ui_spec(rel)) else None
def _direct_cht_entry(src, dictionary, surface, *, require_str=False):
    if not dictionary or src not in dictionary: return
    if ntext(v := dictionary[src]):
        if require_str: raise ValueError("MCM translation is not a string")
        return
    return taiwan_unify(v,
            surface=surface) if (classify(v) == "CHT" and nrx(_KANA, v) and not is_mojibake_text(v) and _placeholders(src) == _placeholders(v)) else None
def _ce_value_target(key, val):
    ce = _skse_ui()["compare"]
    if (low := scf(key)) in ce and (m := _CE_VALUE.fullmatch(val.strip())) is not None and classify_source(m[2]) == "EN":
        nv = m[1] + ce[low] + m[3]
        if classify(nv) == "CHT" and nrx(_KANA, nv) and not is_mojibake_text(nv): return nv
    return
def _apply_skse(mode, pat, txt, fn):
    return _rewrite_line_values(txt, pat, fn) if mode == "line" else (_rewrite_json_values if mode == "json" else _rewrite_ini_values)(txt, fn)
def fill_skse_ui(data, rel, dictionary):
    mode, pat = _skse_ui_spec(rel) or _QT121
    values = _skse_ui()["values"]
    changed = {}
    is_mcm = cfeq(rel, MCM_UNLOCKED_JSON.casefold())
    is_ce = cfeq(rel, CE_TRANSLATION_INI.casefold())
    enc = "utf-16-le" if data.startswith(b"\xff\xfe") else "utf-16-be" if data.startswith(b"\xfe\xff") else "utf-8"
    bom = data[:2] if enc != "utf-8" else _bom(data)
    text = data[2:].decode(enc) if enc != "utf-8" else _decode_data(data)
    def swap(key, val):
        if pat is None or (mode != "line" and nrx(pat, key)) or is_translation_key(val) or not val.strip() or _KANA.search(val): return val
        new = ((_ce_value_target(key, val) if is_ce else None)
               or (values[val] if val in values else (_direct_cht_entry(val, dictionary, "skse_ui") if is_mcm and classify_source(val) == "ID"
                                                      else _translation_for(val, dictionary, "skse_ui"))))
        if new is None or new == val: return val
        changed[val] = new
        return new
    out = _apply_skse(mode, pat, text, swap)
    return (bom + out.encode(enc), changed) if changed else (data, {})
CE_TRANSLATIONS = dict(_skse_ui()["compare"])
def fill_compare_translation_ini(data):
    bom = _bom(data)
    text = data.decode("utf-8-sig")
    changed = {}
    out = []
    for line in _txt_lines(text, keepends=True):
        body = line.rstrip("\r\n")
        key, sep, val = body.partition("=")
        nv = _ce_value_target(key, val) if sep and nsw(body.lstrip(), "#") else None
        if nv is None: out.append(line)
        else:
            changed[scf(key)] = nv
            out.append('{}={}{}{}'.format(key, val[:len(val) - len(val.lstrip())], nv, line[len(body):]))
    return bom + j0(out).encode(), changed
def localize_compare_equipment_ini(mo2, backup_dir=None): return _localize_overwrite(mo2, CE_TRANSLATION_INI, fill_compare_translation_ini, backup_dir)
def localize_overwrite_ui_files(mo2, backup_dir=None, *, dictionary=None, dictionary_path=None):
    def mcm(raw):
        base = load_dictionary(ROOT / "config/cht-dictionary.json")
        d = ({**base, **load_dictionary(dictionary_path)} if dictionary_path else base) if dictionary is None else dictionary
        return fill_skse_ui(raw, MCM_UNLOCKED_JSON, dictionary if dictionary is not None else {**_id_exact_entries(d), **usable_dictionary(d)[0]})
    return localize_compare_equipment_ini(mo2, backup_dir) + _localize_overwrite(mo2, MCM_UNLOCKED_JSON, mcm, backup_dir) + _localize_overwrite(mo2, _DRP_INI, _patch_drp_ini, backup_dir)
def _localize_overwrite(mo2, rel, fill, backup_dir):
    path = Path(mo2, "overwrite", rel)
    if nisf(path) or path.is_symlink(): return 0
    try: data, changed = fill(raw := path.read_bytes())
    except ValueError: return 0
    if not changed: return 0
    if backup_dir is not None and nexi(bak := Path(backup_dir, path.name + ".orig")):
        mkdirs(bak.parent)
        bak.write_bytes(raw)
    atomic_replace_bytes(path, data)
    return len(changed)
def fill_mcm_config(data, dictionary, *, allow_empty=False):
    bom = _bom(data)
    raw = data.decode("utf-8-sig")
    changes = {}
    doc = _load_json_dups(raw)[0]
    def val(txt):
        if is_translation_key(txt) or not (dictionary or allow_empty) or _KANA.search(txt): return txt
        tr_txt = _direct_cht_entry(txt, dictionary, "mcm_config",
                require_str=True) if (dictionary and (classify_source(txt) in _QT1046 or _is_accented_latin(txt))
                        and txt in dictionary) else _translation_for(txt, dictionary, "mcm_config")
        if tr_txt is None or tr_txt == txt: return txt
        if ntext(tr_txt): raise ValueError("MCM translation is not a string")
        changes[txt] = tr_txt
        return tr_txt
    _mcm_visit(doc, val)
    return (bom + (_jd(doc, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else "")).encode(), changes) if changes else (data, {})
FILL_MOD = "ModOps - CHT Fill"
FILL_NAME = "ModOps - CHT Fill.esp"
_PLACEHOLDER = _TAG
_FILL_PREFIX = stemcf(Path(FILL_NAME)) + " - "
def _is_generated_fill(plugin):
    name = _low(plugin)
    return veq(plugin, "mod", FILL_MOD) and (name == FILL_NAME.casefold() or (name.startswith(_FILL_PREFIX) and name.endswith(".esp")))
def _is_conflict_patch(plugin): return veq(plugin, "mod", CONFLICT_PATCH_MOD) and _CONFLICT_PATCH_NAME.fullmatch(plugin["name"]) is not None
def conflict_patch_skip(plugins):
    last = {k: _is_conflict_patch(p) for p in plugins if gne(p, "mod", FILL_MOD) for k in _ids(p)}
    return {k for k, patch in last.items() if patch}
def conflict_patch_digest(records): return sha256_bytes(jn(('{}:{:06X}'.format(o, i) for o, i in sorted(records))).encode())
def conflict_patch_inputs(visible, active):
    parts = []
    records = set()
    for name in active:
        if (it := visible.get(name.casefold())) and geq(it, "provider", CONFLICT_PATCH_MOD) and _CONFLICT_PATCH_NAME.fullmatch(it["name"]):
            parts.append([it["name"], hash_file(p := Path(it["path"]))])
            records |= read_plugin_text(p)["records"]
    return {"plugins": parts, "records": len(records), "skip_sha256": conflict_patch_digest(records)}
def _fill_source_prefix_matches(fill, source):
    if not (is_dict(fill) and is_dict(source) and all(k in source for k in _QT1047) and _is_generated_fill(fill)
            and not _is_generated_fill(source)): return False
    masters = gseq(fill["record"], "masters")
    own = gseq(source["record"], "masters")
    idx = len(own)
    name = _low(fill)
    return (idx < len(masters) and tuple(n.casefold() for n in masters[:idx]) == tuple(n.casefold() for n in own)
            and cfeq(masters[idx], _low(source))
            and name in (FILL_NAME.casefold(), '{} - {}{}'.format(Path(FILL_NAME).stem, Path(source['name']).stem, Path(FILL_NAME).suffix).casefold(),
                         '{} - {}{}'.format(Path(FILL_NAME).stem, source['name'], Path(FILL_NAME).suffix).casefold()))
def _original_fill_sources(parsed, final):
    original = {k: pos for pos, p in enumerate(parsed) if gne(p, "mod", FILL_MOD) for k in _ids(p)}
    fill_sources = {}
    sources = {}
    pg = {"WRLD": 1, "CELL": 6, "DIAL": 7}
    by_name = defaultdict(list)
    for sp, s in enumerate(parsed): vapp(by_name, cf(s.get("name")), sp)  # a source is named in the fill's masters: only those can match
    for key, pos in final.items():
        if not _is_generated_fill(fill := parsed[pos]): continue
        if pos not in fill_sources:
            if any(map(fill["record"].get, _UNSOUND)): fill_sources[pos] = None
            else:
                cands = sorted((len(sub2(s, "record", "masters")), sp) for sp in {sp for m in sub2(fill, "record",
                        "masters") for sp in by_name.get(m.casefold(), ())} if _fill_source_prefix_matches(fill,
                                s := parsed[sp]) and _ids(fill) <= _ids(s) and any(geq(original, k, sp) for k in _ids(fill)))
                fill_sources[pos] = sub2(cands, 0, 1) if cands and (leq(cands, 1) or sub2(cands, 0, 0) != sub2(cands, 1, 0)) else None
        spos = fill_sources[pos]
        opos = original.get(key)
        if spos is not None and opos is not None:
            frt = gmap(fill["record"], "rtypes")
            ort = gmap(sub2(parsed, opos, "record"), "rtypes")
            srt = gmap(sub2(parsed, spos, "record"), "rtypes")
            if opos == spos:
                if not (frt and ort) or (gok(frt, key) and geq(frt, key, ort.get(key))): sources[key] = opos
            elif cfin(sub2(parsed, opos, "name"),
                    {n.casefold() for n in sub2(fill, "record", "masters")[len(sub2(parsed[spos], "record",
                            "masters")) + 1:]}) and (rt := frt.get(key)) in pg and ort.get(key) == srt.get(key) == rt:
                if any(geq(original, ck, spos) and gok(frt, ck) and geq(frt, ck, srt.get(ck)) for ck in ((gmap(fill["record"],
                    "parents")).get((pg[rt], *key), set()) & g2(sub2(parsed, spos, "record"), "parents", (pg[rt], *key), set()))):
                    sources[key] = opos
    return sources
def _placeholders(text): return sorted(_PLACEHOLDER.findall(text))
class _Strings:
    def __init__(self, providers): self.providers, self.cache = providers, {}
    def _file(self, plugin, kind, mod):
        chain = gseq(self.providers, _strings_rel(plugin, kind))
        return (chain[-1] if chain else None) if mod is None else nx(((o, p) for o, p in reversed(chain) if o == mod))
    def table(self, plugin, kind, mod=None):
        key = (plugin.casefold(), kind, mod)
        if key not in self.cache:
            hit = self._file(plugin, kind, mod)
            try: self.cache[key] = (parse_strings(hit[1].read_bytes(), kind), hit[1].name) if hit else None
            except (OSError, ValueError, _SE): self.cache[key] = None
        return self.cache[key]
    def lookup(self, plugin, sid, kind, mod=None):
        tbl = self.table(plugin, kind, mod)
        return (sub2(tbl, 0, sid), tbl[1]) if tbl and sid in tbl[0] else _QT124
class Scan: pass
def _catalogue_generated(ctx):
    try:
        from modops import _generated_mods
        return _generated_mods(ctx)
    except (AttributeError, ImportError, OSError, TypeError): return []
def _implicit_plugins(ctx):
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except (AttributeError, OSError, TypeError):
        from modops_conflicts import BASE_PLUGINS
        return BASE_PLUGINS
def _init_scan(ctx, extra=(), extra_resources=(), prior=None):
    if prior is not None:  # rescan of the same profile with new validated targets or overlay fills: reuse base scan state
        (sc := Scan()).__dict__.update({k: getattr(prior, k) for k in _QT30}, cache={})
        sc.visible = dict(prior.visible)
        sc.providers = {rel: list(ch) for rel, ch in prior.providers.items()} if extra_resources else prior.providers
        order = list(prior.load_order)
        if extra:
            sc.visible.update({n.casefold(): {"name": n, "path": Path(p), "provider": FILL_MOD} for n, p in extra})
            seen = {n.casefold() for n in order}
            for n, _ in extra:
                if cfnin(n, seen):
                    seen.add(n.casefold())
                    order.append(n)
            order = effective_load_order(order, sc.visible, implicit=_implicit_plugins(ctx))
        sc.load_order = list(order)
        for rel, path in extra_resources: push(sc.providers, _resource_path(rel), (FILL_MOD, Path(path)))
        return sc, order
    from modops import BASE_MASTERS
    from modops_conflicts import ordered_mods, plugin_paths
    sc = Scan()
    sc.ctx, sc.game, sc.enabled, sc.cache = ctx, ga(ctx, "game"), ordered_mods(ctx.profile_dir), {}
    sc.priority = {m: i for i, m in enumerate(sc.enabled)}
    sc.visible = plugin_paths(ctx.mo2, ctx.game, sc.enabled) | {n.casefold(): {"name": n, "path": Path(p), "provider": FILL_MOD} for n, p in extra}
    implicit = _implicit_plugins(ctx)
    ptxt = pf(ctx, "plugins.txt")
    order = []
    seen = set()
    listed = {scf(l.strip().lstrip("*")) for l in ptxt.read_text(encoding="utf-8-sig").splitlines() if l.strip() and nsw(l.lstrip(),
            "#")} if ptxt.is_file() else set()
    for name in [*BASE_MASTERS, *[p for p in implicit if cfnin(p, listed) and cfin(p, sc.visible)], *active_plugins(ctx.profile_dir), *(n for n, _ in extra)]:
        if cfnin(name, seen):
            seen.add(name.casefold())
            order.append(name)
    order = effective_load_order(order, sc.visible, implicit=implicit)
    sc.load_order = list(order)
    sc.providers, sc.runtime = runtime_resources(ctx, sc.enabled, [n for n in order if cfin(n, sc.visible)])
    for rel, path in extra_resources: push(sc.providers, _resource_path(rel), (FILL_MOD, Path(path)))
    return sc, order
def _tab_stays(sc, plugin, key, tab):
    if (script := g2(plugin["record"], "tabs", key)) is None: return False
    try: return cfin(tab, _pex_parse(sub2(sc.providers[f"scripts/{script}.pex"], -1, 1).read_bytes())[2])
    except (KeyError, *_READ_ERRORS): return True
def _skip_vmad_modname(sc, mod, txt):
    if (info := ga(sc, "_mcm_info")) is None:
        mods = set()
        names = set()
        for rel, ch in (ga(sc, "providers") or {}).items():
            if rel.startswith("mcm/config/") and rel.endswith("/config.json") and lge(parts := rel.split("/"),
                    4) and (non_fill := [(m, p) for m, p in ch if m != FILL_MOD]):
                mods.update(m for m, _ in non_fill)
                names.add(_QR125.sub("", parts[2].casefold()))
                with suppress(OSError, ValueError, AttributeError):
                    if is_text(mn := vget(_load_json_dups(_decode_data(sub2(non_fill, -1, 1).read_bytes())), 0, "modName")): names.add(_QR125.sub("",
                            mn.casefold()))
        info = sc._mcm_info = (mods, names)
    return mod in info[0] or _QR125.sub("", txt.casefold()) in info[1]
def iter_skse_tween_values(rel, path, *, fallback=False):
    raw = lambda: path if isinstance(path, (bytes, bytearray)) else path.read_bytes()
    dec = lambda b: _decode_data(b) if fallback else b.decode("utf-8-sig")
    if _TWEEN_REL.fullmatch(rel):
        vals = []
        _rewrite_json_values(dec(raw()), lambda k, v: (ap(vals, k, v) or v) if k in _QT29 else v)
        return "tween_json", vals
    if (spec := _skse_ui_spec(rel)) is not None:
        mode, pat = spec
        vals = []
        _apply_skse(mode, pat, dec(raw()), lambda k, v: (ap(vals, k, v) or v) if mode == "line" or pat.search(k) else v)
        return "skse_ui", vals
    return _QN126
def _plugin_text(memo, path, all_groups=False, *, store=True, mo2=None):  # read_plugin_text once per unchanged file; memo keeps only scanned records
    build = lambda: (rec := read_plugin_text(path, all_groups=all_groups)) | {"parents": dict(rec["parents"])}
    try: key = (str(path), all_groups, (st := Path(path).stat()).st_size, st.st_mtime_ns)
    except OSError: key = None
    if (rec := memo.get(key)) is None:
        rec = _parsed(mo2, f"{path}|{all_groups}", key[2:], build, keep=lambda r: not r["errors"] and time.time_ns() - st.st_mtime_ns > 2_000_000_000) if key else build()  # a file still being written is not kept
        if store and key: memo[key] = rec
    return rec
@owner_terms.one_stat_per_run()
def scan_profile(ctx, extra=(), extra_resources=(), *, validated_targets=None, prior=None):
    from modops import BASE_MASTERS
    started = time.monotonic()
    sc, order = _init_scan(ctx, extra, extra_resources, prior)
    sc.winners = {rel: ch[-1] for rel, ch in sc.providers.items()}
    sc.strings = _Strings(sc.providers) if (prior is None or extra_resources) else prior.strings
    sc.validated_targets, validated_targets, rows, sc.parsed, missing, sc.plugin_texts = validated_targets, validated_targets or {}, {}, [], [], {} if prior is None else prior.plugin_texts
    def row(mod): return rows.setdefault(mod, _ModRow(mod))
    for name in order:
        if (info := sc.visible.get(name.casefold())) is None:
            if name not in BASE_MASTERS: missing.append(name)
            continue
        rec = _plugin_text(sc.plugin_texts, info["path"], (mod := info["provider"] or GAME_LABEL) == FILL_MOD, mo2=ga(ctx, "mo2"))
        _c0 = info["name"]
        row(mod).plugins.append(_c0)
        row(mod).problems.extend(f"{_c0}: {e}" for e in rec["errors"][:5])
        sc.parsed.append(mkd('name mod path record', _c0, mod, info["path"], rec))
    final = {k: pos for pos, p in enumerate(sc.parsed) for k in _ids(p)}
    if prior is not None and leq(prior.parsed, len(sc.parsed)) and all(a["record"] is b["record"] and veq(a, "mod", b["mod"]) for a,
            b in zip(prior.parsed, sc.parsed)):
        for k in _QT28: setattr(sc, k, getattr(prior, k))  # same parsed plugins, same winners
    else:
        sc.record_winners = {k: sub2(sc.parsed, pos, "path") for k, pos in final.items()}
        sc.fill_source_positions = _original_fill_sources(sc.parsed, final)
        sc.original_winners = {k: pos for pos, p in enumerate(sc.parsed) if gne(p, "mod", FILL_MOD) for k in _ids(p)}
        sc.fill_record_winners = {k: sub2(sc.parsed, pos, "path") for k, pos in sc.original_winners.items()}
        sc.patch_skip, sc.ja_plugins = conflict_patch_skip(sc.parsed), japanese_plugins(sc.parsed)
    sc.refill_gaps, sc.gaps, sc.japanese_gaps, sc.heal_gaps, sc.accent_gaps, sc.cht_winners, last_clean, clean_by_edid, ucfg = [], [], [], [], [], [], {}, {}, _unify()
    sc.plugin_classes, sc.plugin_nonprose, sc.occurrences = defaultdict(lambda: defaultdict(int)), defaultdict(list), defaultdict(list)
    ja_plugins = sc.ja_plugins
    def source_gap(plugin, pos, origin, oid, rtype, sub, n, val, txt, cls, sfile):
        pn = plugin["name"]
        raw_ed = g2(plugin["record"], "edids", (origin, oid))
        return {"mod": plugin["mod"], "surface": "vmad" if sub == "VMAD" else "plugin_text", "plugin": pn, "formid": '{}:{:06X}'.format(origin, oid),
            "record": rtype, "subrecord": sub,
                "n": n, "text": txt, "class": cls, "strings": sfile, "parsed": pos, "origin": origin, "object_id": oid,
                **({"edid": dec_r(raw_ed)} if isinstance(raw_ed, bytes) and raw_ed else {}),
                "string_id": val if is_int(val) else None,
                "strings_path": _strings_rel(pn, strings_kind(rtype, sub)) if is_int(val) else None}
    def add_surf_gap(t_row, mod, surface, rel, formid, rec_t, sub_t, txt, cls, n=0):
        t_row.count(surface, cls)
        if cls in _QT24:
            t_row.sample(rel, formid, rec_t, sub_t, txt)
            (sc.japanese_gaps if cls == "JA" else sc.gaps).append(mkd('mod surface plugin formid record subrecord n text class strings', mod, surface,
                    rel, formid, rec_t, sub_t, n, txt, cls, None))
        elif cls == "OTHER" and _is_accented_latin(txt):
            sc.accent_gaps.append(mkd('mod surface plugin formid record subrecord n text class strings',
                mod, surface, rel, formid, rec_t, sub_t, n, txt, "EU", None,
            ))
    for pos, plugin in enumerate(sc.parsed):
        p_row = row(plugin["mod"])
        pname = plugin["name"]
        is_fill = veq(plugin, "mod", FILL_MOD)
        for fields in sub2(plugin, "record", "texts"):
            origin, oid, rtype, sub, n, val = fields
            rkey, key, spos, sfile, srel = (origin, oid), (origin, oid, sub, n), sc.fill_source_positions.get((origin, oid)), None, None
            if is_int(val):
                skind = strings_kind(rtype, sub)
                srel = _strings_rel(pname, skind)
                raw, sfile = sc.strings.lookup(pname, val, skind)
                if raw is None:
                    if veq(final, rkey, pos): p_row.count("plugin_text", "unresolved")
                    continue
            else: raw = val
            if rtype == "GMST" and _ASSET_TEXT.search(_cstr(raw)): continue
            txt = decode_text(raw)
            if sub == "VMAD" and (not raw or is_translation_key(txt) or _skip_vmad_modname(sc, sub2(sc.parsed, spos,
                    "mod") if is_fill and spos is not None else plugin["mod"], txt) or _tab_stays(sc, plugin, (origin, oid, n), txt)): continue
            pair = g2(validated_targets, "plugin_text", key)
            if srel is not None: pair = g2(validated_targets, "localized_strings", (srel, val), pair)
            is_ja = (cfin(pname, ja_plugins) or cf(origin) in ja_plugins) and not is_fill
            cls = scan_class(txt, pair, japanese_plugin=is_ja)
            if (cls == "ID" and not is_int(val) and _CAMEL_NAME.fullmatch(txt)
                    and ((sub == "FULL" and rtype in _CAMEL_NAME_RECORDS)
                         or (sub == "VMAD" and (origin, oid, n) in gseq(plugin["record"], "tabs")))):
                cls = "EN"
            raw_bad = not is_fill and not is_int(val) and _decode_utf8(val) is None and _is_corrupted_string(val)
            txt_moj = not is_fill and is_mojibake_text(txt)
            moj = txt_moj or raw_bad
            clean = last_clean.get(key)
            edid = None if is_fill else sub2(plugin, "record", "edids").get(rkey)
            if moj and clean is None and edid and edid.lower().endswith(b"patched"): clean = clean_by_edid.get((rtype, edid[:-7].lower(), sub, n))
            uni = taiwan_unify(txt, surface="vmad" if sub == "VMAD" else "plugin", cfg=ucfg) if cls == "CHT" and not is_fill and not moj else txt
            raw_untr, raw_amb = (u := not is_fill and _raw_untrusted(raw, txt)), (u and not _raw_q_only(raw, txt))
            if cls in _QT27 and not is_fill and _is_truncated_utf8(raw): cls = "OTHER"
            if not is_fill:
                otxt = txt
                ocls = cls
                omoj = txt_moj or raw_untr
                if srel is not None and (w := sc.winners.get(srel)) is not None and veq(w, 0, FILL_MOD):
                    omod = (_original(sc, srel) or (None,))[0]
                    oraw = sc.strings.lookup(pname, val, skind, omod)[0] if omod else None
                    otxt = decode_text(oraw) if oraw is not None else None
                    ocls, omoj = (scan_class(otxt, None, japanese_plugin=is_ja),
                            is_mojibake_text(otxt) or _raw_untrusted(oraw, otxt)) if otxt is not None else _QT1048
                if not omoj:
                    if ocls in _QT26:
                        last_clean[key] = (ocls, otxt)
                        if edid: clean_by_edid[(rtype, edid.lower(), sub, n)] = (ocls, otxt)
                    if ocls in _QT19: vapp(sc.occurrences, key, (ocls, otxt))
            if cls == "CHT" and not is_fill and not is_int(val) and geq(sc.original_winners, rkey, pos):
                sc.cht_winners.append(source_gap(plugin, pos, *fields, txt, cls, sfile))
            heal = mkd('corrupted_source clean raw_corrupt raw_ambig', True, clean, raw_bad, raw_amb) if moj else ({"unified": uni} if uni != txt else None)
            if vne(final, rkey, pos):
                if spos == pos or (veq(sc.parsed[final[rkey]], "mod", FILL_MOD) and geq(sc.original_winners, rkey, pos)):
                    if heal or cls in _QT1049: (sc.heal_gaps if heal else sc.refill_gaps).append({**source_gap(plugin, pos, *fields, txt, cls, sfile),
                            **(heal or {}), **({"raw_ambig": True} if raw_amb else {})})
                    elif cls == "OTHER" and _is_accented_latin(txt): sc.accent_gaps.append(source_gap(plugin, pos, *fields, txt, cls, sfile))
                p_row.count("plugin_text", "overridden")
                continue
            if is_fill and spos is None:
                p_row.count("plugin_text", "unresolved" if cls in _QT24 else cls)
                if cls in _QT24 and not p_row.problems: p_row.problems.append(f"{pname}: generated override has no verified active source")
                continue
            src_p, src_pos = (sc.parsed[spos], spos) if is_fill else (plugin, pos)
            cur_gap = source_gap(src_p, src_pos, *fields, txt, cls, sfile)
            cur_row = row(src_p["mod"])
            if raw_amb: cur_gap["raw_ambig"] = True
            if heal: sc.heal_gaps.append({**cur_gap, **heal})
            cur_row.count("plugin_text", cls)
            sc.plugin_classes[cfk(cur_gap, "plugin")][cls] += 1
            if cls in _QT25:
                if cls == "OTHER" and not moj and not is_fill and _is_accented_latin(txt): sc.accent_gaps.append(cur_gap)
                vapp(sc.plugin_nonprose, cfk(cur_gap, "plugin"),
                        mkd('plugin formid record subrecord class text', cur_gap["plugin"], cur_gap["formid"], rtype, sub, cls, txt))
            elif cls in _QT24:
                cur_row.sample(cur_gap["plugin"], cur_gap["formid"], rtype, sub, txt, sfile)
                (sc.japanese_gaps if cls == "JA" else sc.gaps).append(cur_gap)
    translations = []
    mcm = []
    for rel, (mod, path) in sorted(sc.winners.items()):
        if (m := _SCRIPT_REL.fullmatch(rel)) and (src := _original(sc, rel)):
            try: wanted, before, after = pex_literals(m[1], raw := src[1].read_bytes()), _pex_string_table(raw)[1], _pex_string_table(path.read_bytes())[1]
            except (OSError, ValueError, _SE): continue
            for i, (s, o) in enumerate(zip(before, after)):
                if _decode_utf8(s) in wanted and (txt := _decode_utf8(o)): add_surf_gap(row(src[0]), src[0], "pex_notifications", rel, f"#{i}", "pex",
                        "literal", txt, scan_class(txt, g2(validated_targets, "pex_notifications", (rel, i))), i)
            continue
        if mod == FILL_MOD and (mod := (_original(sc, *((rel, _CS_EN) if rel == _CS_ZHTW else (rel,))) or (None,))[0]) is None: continue
        if (m := _TRANSLATION_FILE.match(rel)) and veq(m, 2, "english"):
            zh = sc.winners.get(rel[:-len("english.txt")] + "chinese.txt")
            entry = mkd('file english_provider chinese_provider keys missing_in_chinese missing_samples problems', rel, mod, zh[0] if zh else None, 0,
                    0 if zh else None, [], [])
            try: en_pairs, zh_m = _translation_txt_pairs(translation_source(sc, rel, path)), (parse_translation_txt(zh[1]) if zh else None)
            except _E_OV as exc:
                vapp(entry, "problems", _err(exc))
                row(mod).problems.append(f"{rel}: {exc}")
                translations.append(entry)
                continue
            en_m = {}
            occ = defaultdict(int)
            for k, v in en_pairs: en_m.setdefault(k, v)
            entry["keys"], t_row = len(en_m), row(mod)
            for k, v in en_pairs:
                n = occ[k]
                occ[k] += 1
                if zh_m is not None and k not in zh_m:
                    entry["missing_in_chinese"] += 1
                    if llt(entry["missing_samples"], 10): vapp(entry, "missing_samples", k)
                add_surf_gap(t_row, mod, "translation_txt", rel, k, "txt", "value", v, scan_class(v, g2(validated_targets, "translation_txt", (rel, k, n))), n)
            entry["same_keys_in_chinese"] = zh_m is not None and set(zh_m) == set(en_m)
            translations.append(entry)
        elif rel.startswith("mcm/config/"):
            entry = mkd('file provider strings cjk keyed', rel, mod, 0, 0, 0)
            try: doc, mcm_dups = _load_json_dups(_decode_data(rbytes(path)))
            except _E_OV as exc:
                entry["problems"] = [_err(exc)]
                row(mod).problems.append(f"{rel}: {exc}")
                mcm.append(entry)
                continue
            t_row = row(mod)
            for ordinal, txt in enumerate(mcm_display_strings(doc)):
                if txt.strip():
                    entry["strings"] += 1
                    if is_translation_key(txt): entry["keyed"] += 1
                    else:
                        cls = scan_class(txt, g2(validated_targets, "mcm_config", (rel, ordinal)))
                        entry["cjk"] += cls in _QT11
                        add_surf_gap(t_row, mod, "mcm_config", rel, "-", "json", "display text", txt, cls, ordinal)
            for txt in (t for dk, dv in mcm_dups for t in mcm_display_strings({dk: dv})):
                if txt.strip() and not is_translation_key(txt): add_surf_gap(t_row, mod, "mcm_config", rel, "-", "json", "display text", txt, scan_class(txt, None), -1)
            mcm.append(entry)
        else:
            if rel == _CS_EN and _CS_ZHTW in sc.winners: continue
            try: surf, vals = iter_skse_tween_values(rel, path)
            except UnicodeError:
                try: surf, vals = iter_skse_tween_values(rel, path, fallback=True)
                except _E_OV: surf = None
            except _E_OV: surf = None
            if surf:
                t_row = row(mod)
                for ordinal, (sk, sv) in enumerate(vals):
                    if is_text(sv) and sv.strip() and not is_translation_key(sv): add_surf_gap(t_row, mod, surf, rel, sk,
                        "skse" if surf == "skse_ui" else "tween", "value", sv, scan_class(sv, g2(validated_targets, surf, (rel, ordinal))), ordinal)
    mods = sorted((r.as_dict() for r in rows.values()), key=lambda x: (-x["untranslated"], cfk(x, "mod")))
    counted = CLASSES + _QT129
    overall = {c: sum(sub2(m, "totals", c) for m in mods) for c in counted}
    judged = overall["CHT"] + overall["EN"] + overall["CHS"] + overall["JA"] + overall["KO"]
    surfaces = {}
    for m in mods:
        for sn, cnts in vit(m, "surfaces"):
            into = surfaces.setdefault(sn, {c: 0 for c in counted})
            for k, v in cnts.items(): into[k] += v
    for cnts in surfaces.values():
        j = cnts["CHT"] + cnts["EN"] + cnts["CHS"] + cnts["JA"] + cnts["KO"]
        cnts["percent_cht"] = round(100.0 * cnts["CHT"] / j, 2) if j else None
    sc.report = mkd('schema profile plugins_scanned active_plugins_not_found overall surfaces mods translation_files mcm_configs japanese_source seconds',
        SCHEMA, ctx.profile, len(sc.parsed), missing,
        mku(overall, 'untranslated japanese_source identifier_skipped percent_cht',
                     overall["EN"] + overall["CHS"] + overall["KO"], overall["JA"], overall["ID"],
                     round(100.0 * overall["CHT"] / judged, 2) if judged else None,
                 ),
        surfaces, mods, translations, mcm, japanese_report(sc), round(time.monotonic() - started, 1),
    )
    return sc
def installed_language_options(ctx, mod):
    rec = read_json_or(m2(ctx, "mods", mod, ".modops-install.json"), encoding="utf-8") if ga(ctx, "mo2") else None
    return [str(o) for o in gseq(rec, "fomod") if _QR130.search(str(o))] if is_dict(rec) else []
def japanese_report(sc, *, samples=5):
    mods = {}
    for g in sc.japanese_gaps:
        r = mods.setdefault(g["mod"], mkd('count plugins surfaces samples', 0, defaultdict(int), defaultdict(int), []))
        r["count"], r["plugins"][g["plugin"]], r["surfaces"][g["surface"]] = r["count"] + 1, sub2(r, "plugins", g["plugin"]) + 1, sub2(r, "surfaces",
                g["surface"]) + 1
        if llt(r["samples"], samples): vapp(r, "samples", {k: g.get(k) for k in _QT23})
    for mod, r in mods.items():
        upd_k(r, 'plugins surfaces installed_language_options classification', dict(sorted(vit(r, "plugins"))), dict(sorted(vit(r, "surfaces"))),
                installed_language_options(sc.ctx, mod), "japanese_source")
    return {"count": len(sc.japanese_gaps), "mods": dict(sorted(mods.items(), key=lambda kv: (-sub2(kv, 1, "count"), kv[0].casefold())))}
def build_report(ctx): return scan_profile(ctx).report
def _nontext_records(path, own_origin):
    tf = {**_SUBS, **{k: frozenset((b"FULL", b"DESC")) for k in _QT22}, b"QUST": _SUBS[b"QUST"] - {b"VMAD"}, b"GMST": frozenset()}
    def walk(mm, size):
        origins = [*_origins((hdr := read_tes4(mm, size))["masters"], path)[:-1], own_origin]
        res = {}
        for pos, kind, flags, fid, end, _d in iter_records(mm, size, hdr["start"]):
            if not fid: continue
            if (fid >> 24) >= len(origins) or (key := (origins[fid >> 24],
                    fid & 0xFFFFFF)) in res: raise ValueError('unresolved or duplicate FormID {:08X} at {}'.format(fid, pos))
            dg = _sha256(kind + _pk("<I", flags & ~0x40000))
            try:
                for tag, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if tag not in gseq(tf, kind): dg.update(tag + _pk("<I", len(payload)) + payload)
            except _PARSE_ERRORS as exc: raise _record_error(path, kind, fid, pos, exc) from exc
            res[key] = dg.digest()
        return res
    return _open_plugin(path, walk)
def translation_fit(base_plugin_path, translated_plugin_path):
    bp = Path(base_plugin_path)
    tp = Path(translated_plugin_path)
    if any(_rfull(r"(?:dyndolod|occlusion)\.(?:esp|esm|esl)", ncf(p)) for p in (bp, tp)): return {"fit": "STALE",
            "reasons": ["GENERATED_PLUGIN: load-order-generated plugin"], "counts": {}}
    base = plugin_index(bp)
    other = plugin_index(tp)
    if errors := [f"base: {e}" for e in base["errors"][:3]] + [f"translation: {e}" for e in other["errors"][:3]]: return {"fit": "UNKNOWN", "reasons": errors, "counts": {}}
    reasons = []
    counts = {}
    ma = {m.casefold() for m in base["masters"]}
    mb = {m.casefold() for m in other["masters"]}
    if ma != mb: reasons.append('masters differ: translation lacks {}; adds {}'.format(jc(sorted(ma - mb) or ['-']), jc(sorted(mb - ma) or ['-'])))
    elif [m.casefold() for m in base["masters"]] != [m.casefold() for m in other["masters"]]:
        return {"fit": "UNKNOWN", "reasons": ["master ordering differs; references cannot be compared safely"], "counts": {}}
    for label, a, b in (("new_records", base["own"], other["own"]), ("overrides", base["overrides"], other["overrides"])):
        dr = sorted(set(a) - set(b))
        ad = sorted(set(b) - set(a))
        rt = sorted(k for k in a.keys() & b.keys() if vne(a, k, b[k]))
        counts[label] = mkd('base translation dropped added retyped', len(a), len(b), len(dr), len(ad), len(rt))
        reasons += [text for rows,
                text in ((dr, '{}: translation drops {} of {}'.format(label, len(dr), len(a))), (ad, f"{label}: translation adds {len(ad)}"),
                        (rt, '{}: {} records changed type'.format(label, len(rt)))) if rows]
    if not reasons:
        try: a, b = _nontext_records(bp, ncf(bp)), _nontext_records(tp, ncf(bp))
        except _READ_ERRORS as exc: return {"fit": "UNKNOWN", "reasons": [str(exc)], "counts": counts}
        changed = sorted(k for k in a.keys() & b.keys() if vne(a, k, b[k]))
        counts["content_differences"] = len(changed)
        if changed: reasons.extend([f"CONTENT_DIFFERS: {len(changed)} overlapping records differ in non-text bytes/flags", *('{}:{:06X}'.format(o,
                i) for o, i in changed[:5])])
    return {"fit": "STALE" if reasons else "MATCH", "reasons": reasons, "counts": counts}
def plugin_copies(sc):
    if "copies" not in sc.cache:
        chains = defaultdict(list)
        game = sc.ctx.game
        for mod, folder, prio in ([(GAME_LABEL, game / "Data", -1)] if game is not None else []) + [(m, sc.ctx.mo2 / "mods" / m, sc.priority[m]) for m in sc.enabled if m != FILL_MOD]:
            if isd(folder):
                for p in sorted(folder.iterdir()):
                    if isf(p) and extl(p) in _QT21: vapp(chains, ncf(p), mkd('name mod path priority', p.name, mod, p, prio))
        sc.cache["copies"] = {k: v for k, v in chains.items() if lgt(v, 1)}
    return sc.cache["copies"]
def _decoded_copy(sc, copy):
    if "texts" not in copy:
        rec = _plugin_text(getattr(sc, "plugin_texts", {}), copy["path"], store=False, mo2=sc.ctx.mo2)
        owner = copy["mod"]
        texts = {}
        counts = defaultdict(int)
        meta = {}
        for origin, oid, rtype, sub, n, val in rec["texts"]:
            if (raw := sc.strings.lookup(copy["name"], val, strings_kind(rtype, sub), owner)[0] if is_int(val) else val) is not None:
                txt = decode_text(raw)
                if _raw_untrusted(raw, txt): continue
                cls = source_class(txt)
                key = (origin, oid, sub, n)
                texts[key], meta[key], counts[cls] = (cls, txt), (rtype, g2(rec, "edids", (origin, oid))), counts[cls] + 1
        upd_k(copy, 'record texts meta cht en', rec, texts, meta, counts["CHT"], counts["EN"])
    return copy
def fit_row(base, copy, copies):
    fit = translation_fit(base["path"], copy["path"])
    top = max(copies, key=ig("priority"))
    return mkd('plugin base_mod base_priority base_cht base_en translation_mod translation_priority translation_cht translation_en wins winner fit reasons',
        base["name"], base["mod"], base["priority"], base["cht"], base["en"], copy["mod"], copy["priority"], copy["cht"], copy["en"],
        veq(copy, "priority", top["priority"]), top["mod"], fit["fit"], fit["reasons"][:6],
    )
def fit_table(sc):
    rows = []
    for chain in sorted(plugin_copies(sc).values(), key=lambda c: cfk(c[0], "name")):
        copies = [_decoded_copy(sc, c) for c in chain]
        base = min(copies, key=ig("cht", "priority"))
        for copy in copies:
            if copy is not base and vgt(copy, "cht", base["cht"]): rows.append(fit_row(base, copy, copies))
    return sorted(rows, key=lambda r: (cfk(r, "plugin"), r["translation_priority"]))
def _clear_tok(fn):
    def wrap(self, *a, **kw):
        self._cache_token = None
        return fn(self, *a, **kw)
    return wrap
class _CachedDict(dict):
    __slots__ = ("_cache_token",)
    def __init__(self, mapping=(), token=None):
        super().__init__(mapping)
        self._cache_token = token
    __setitem__ = _clear_tok(dict.__setitem__)
    __delitem__ = _clear_tok(dict.__delitem__)
    update, pop, popitem, clear, __ior__ = _clear_tok(dict.update), _clear_tok(dict.pop), _clear_tok(dict.popitem), _clear_tok(dict.clear), _clear_tok(dict.__ior__)
    def setdefault(self, key, default=None):
        if key not in self: self._cache_token = None
        return super().setdefault(key, default)
_DICTIONARY_CACHE = {}
_DICTIONARY_BY_SHA = {}
register_cache(_DICTIONARY_BY_SHA.clear)
register_cache(_DICTIONARY_CACHE.clear)
def load_dictionary(path):
    path = Path(path)
    if nisf(path): return {}
    stamp = (str(path.resolve()), (st := path.stat()).st_mtime_ns, st.st_size)
    if (cached := _DICTIONARY_CACHE.get(stamp[0])) is None or vne(cached, 0, stamp):
        mkey = (2, sys.version_info[:2], *stamp[1:])
        entries = None
        csha = None
        mp = path.with_suffix(".marshal") if st.st_size >= 1 << 20 and path.name == "modops-translate-dictionary.json" else None
        if mp is not None and isf(mp):
            with suppress(OSError, ValueError, TypeError, EOFError):
                if (isinstance(raw := marshal.loads(mp.read_bytes()), tuple) and leq(raw, 3) and veq(raw, 0, mkey)
                        and (st.st_size < 65536 or is_text(raw[1])) and is_dict(raw[2])
                        and all(is_text(k) and is_text(v) for k, v in vit(raw, 2))):
                    csha = raw[1]
                    entries = raw[2]
        if entries is None:
            raw_b = path.read_bytes()
            def _parse():
                data = _jl(raw_b.decode("utf-8-sig"))
                ent = data.get("entries") if is_dict(data) else None
                if ndict(ent) or nall((is_text(k) and is_text(v) for k, v in ent.items())):
                    raise ValueError(f"{path}: 'entries' must map EN text to CHT text")
                return ent
            if lge(raw_b, 65536):
                csha = sha256_bytes(raw_b)
                if (entries := _DICTIONARY_BY_SHA.get(csha)) is None:
                    entries = disk_memo("ldict", csha, _parse)
                    if lge(_DICTIONARY_BY_SHA, 8): _DICTIONARY_BY_SHA.clear()
                    _DICTIONARY_BY_SHA[csha] = entries
            else: entries = _parse()
            if mp is not None:
                with suppress(OSError, ValueError, TypeError): arb_p(mp, marshal.dumps((mkey, csha, entries), 4))
        cached = _DICTIONARY_CACHE[stamp[0]] = (stamp, (("sha", csha) if csha else stamp), entries)
    return _CachedDict(cached[2], cached[1])
_REAL_DEC_DEPS = (load_dictionary, s2twp._tables, _known_han, read_json_dict)
_USABLE_FILL_CACHE = {}
_SMALL_USABLE_CACHE = {}
_FILE_USABLE_CACHE = {}
for _clr in (_USABLE_FILL_CACHE.clear, _SMALL_USABLE_CACHE.clear, _FILE_USABLE_CACHE.clear): register_cache(_clr)
def _file_tok(d):
    return t if isinstance(d, _CachedDict) and (t := d._cache_token) is not None and not (isinstance(t, tuple) and t[:1] == ("ci",)) else None
def merge_dictionary(hand, harvested): return _CachedDict(hand, t) if not harvested and (t := _file_tok(hand)) is not None else {**harvested, **hand}
_uf_now = lambda: (
    owner_terms.apply, owner_terms.apply_table, owner_terms.load_rules,
    taiwan_unify, classify, classify_source, is_mojibake_text, _unify, _simplified_only, _known_han, _gbk_st,
)
_REAL_UF = _uf_now()
def _is_real_uf():
    g = globals()
    return nany((k in g and vne(g, k, _han_tables()[i]) for k, i in _HAN_IDX.items())) and _uf_now() == _REAL_UF
def _udep(tok):
    return [tok, owner_terms.digest(), *map(_fst, (TAIWAN_UNIFY_PATH, ROOT / "config/cht-dictionary.json", Path(__file__))), *_s2twp_stamps()]
def usable_dictionary(entries):
    ucfg = _unify()
    tok = _file_tok(entries)
    real = _is_real_uf()
    def _compute():
        usable = {}
        rejected = []
        for en, cht in entries.items():
            rsn = (
                "kana (Japanese) text is not converted" if _KANA.search(en) or _KANA.search(cht) else
                "key is not plain English or Simplified Chinese text"
                if classify_source(en) not in _QT7 and not _is_accented_latin(en) and nfm(_CAMEL_NAME, en) else
                "value is not Traditional Chinese" if classify(cht) != "CHT" else
                "value contains mojibake or corrupted characters" if is_mojibake_text(cht) else
                "placeholders differ" if _placeholders(en) != _placeholders(cht) else None
            )
            if rsn: rejected.append({"en": en, "reason": rsn})
            else: usable[en] = taiwan_unify(cht, cfg=ucfg)
        for en, cht in list(usable.items()):
            if nrx(_CJK_RE, en) and (na := en.translate(_ASCII_PUNCT)) != en and _placeholders(na) == _placeholders(cht): usable.setdefault(na, cht)
        return usable, rejected
    if tok is not None and real:
        hit = _FILE_USABLE_CACHE.get(fk := (tok, id(ucfg)))
        if hit is None or hit[0] is not ucfg:
            if lge(_FILE_USABLE_CACHE, 64): _FILE_USABLE_CACHE.clear()
            res = disk_memo("udict", _udep(tok), _compute) if isinstance(tok, tuple) and tok[:1] == ("sha",) else _compute()
            hit = _FILE_USABLE_CACHE[fk] = (ucfg, res[0], res[1])
        return dict(hit[1]), [dict(r) for r in hit[2]]
    if real and tok is None and is_dict(entries) and lle(entries, 256) and all(is_text(k) and is_text(v) for k, v in entries.items()):
        hit = _SMALL_USABLE_CACHE.get(sk := (id(ucfg), tuple(entries.items())))
        if hit is None or hit[0] is not ucfg:
            if lge(_SMALL_USABLE_CACHE, 4096): _SMALL_USABLE_CACHE.clear()
            res = _compute()
            hit = _SMALL_USABLE_CACHE[sk] = (ucfg, res[0], res[1])
        return dict(hit[1]), [dict(r) for r in hit[2]]
    return _compute()
def _usable_fill_dictionary(sc, dictionary):
    extra = {}
    for attr in _QT20:
        for gap in (vals if is_seq(vals := ga(sc, attr)) else ()):
            if is_text(txt := gap.get("text")) and ng(gap,
                    "raw_ambig") and txt not in dictionary and txt not in extra and "??" not in txt and nrx(_KANA,
                            txt) and not is_mojibake_text(txt) and (conv := _translation_for(txt, {})) is not None:
                extra[txt] = conv
    if (tok := _file_tok(dictionary)) is None:
        u, r = usable_dictionary(owner_terms.apply_table({**dictionary, **extra} if extra else dictionary))
        return _ci_wrap(u), r
    ucfg = _unify()
    key = (tok, id(owner_terms.apply_table), id(owner_terms.apply), tuple(id(r) for r in owner_terms.load_rules()), id(classify_source), id(classify), id(ucfg))
    base = _USABLE_FILL_CACHE.get(key)
    if base is None or base[0] is not ucfg:
        if lge(_USABLE_FILL_CACHE, 64): _USABLE_FILL_CACHE.clear()
        fn = lambda: usable_dictionary(owner_terms.apply_table(dictionary))
        res = disk_memo("usable", _udep(tok), fn) if _is_real_uf() and isinstance(tok, tuple) and tok[:1] == ("sha",) else fn()
        base = _USABLE_FILL_CACHE[key] = (ucfg, res[0], res[1])
    if not extra: return _ci_wrap(base[1]), [dict(r) for r in base[2]]
    eu, er = usable_dictionary(owner_terms.apply_table(extra))
    return _ci_wrap({**base[1], **eu}), [dict(r) for r in base[2]] + er
_ZH_DIGITS = "零一二三四五六七八九十"
def _forced_words():
    return _config(FORCED_WORDS_PATH, lambda d: {_rc(k): tuple(_rc(x, _RI) for x in v) for k, v in (gmap(d, "words")).items()})
def _numbers_differ(src, out):
    given, shown = ({int(_QR132.sub("", x)) for x in _NUMBER.findall(t)} for t in (src, out))
    if given - shown - {_ZH_DIGITS.find(c) for c in out.replace("兩", "二")} and nrx(_QR133, out): return True
    return bool(set(_PERCENT.findall(out)) - set(_PERCENT.findall(src))) and nrx(_SHARE_WORD, src)
def _line_words(text): return set(_QR134.findall(text.lower())) - _LINE_SMALL
_OFFICIAL_LINES = {}
def know_official(entries):
    _OFFICIAL_LINES.clear()
    for en, cht in (entries or {}).items():
        if is_text(cht) and lge(_CJK_RE.findall(cht), 5): push(_OFFICIAL_LINES, cht, _line_words(en))
@lru_cache(maxsize=1)
def _wrong_pairs(): return frozenset(read_json(ROOT / "config/cht-wrong-pairs.json")["pairs"])
def suspect_pair(en, cht):
    if sha256_bytes(f"{en}\0{cht}".encode("utf-8", "surrogatepass"))[:16] in _wrong_pairs(): return "translation belongs to another sentence"
    if (said := _OFFICIAL_LINES.get(cht)) and lge(own := _line_words(en),
            2) and nany((own & words for words in said)): return "official translation of another sentence"
    src, out = (_GLOSSARY_HIDDEN.sub("<>", t).strip() for t in (en, cht))
    words = _QR135.findall(src)
    han = len(_CJK_RE.findall(out))
    if not words or not han or _CJK_RE.search(src): return
    letters = sum(map(len, words))
    _c0 = len(words)
    if _c0 >= 6 and han < 0.4 * _c0 or han >= 8 and han > max(4 * _c0 + 4, letters): return "translation length does not fit the source"
    if llt(en, 1000) and _numbers_differ(src, out): return "translation has other numbers than the source"
    for rx, (on, unless) in _forced_words().items():
        if rx.search(out) and on.search(src) and nrx(unless, src): return "menu word forced into the translation: " + rx.pattern
    return
def batch_texts(values): return {v for v, n in Counter(values).items() if n >= 50 and lge(_CJK_RE.findall(v), 6)}  # one long text on 50 sources: a failed batch
def broken_cht_copy(en, cht): return bool(m := _GLUED_EDID.match(cht)) and cf(m[0]) not in cf(en)
def harvest_dictionary(sc):
    pairs = defaultdict(lambda: defaultdict(int))
    stats = defaultdict(int)
    def feed(source, items):
        if not (chts := {t for c, t in items if c == "CHT"}): return
        stats[source + "_identifier_skipped"] += sum(1 for c, _ in items if c == "ID")
        for en in {t for c, t in items if c == "EN"}:
            for cht in chts:
                if broken_cht_copy(en, cht) or is_mojibake_text(cht): stats["broken_cht_skipped"] += 1
                elif _placeholders(en) != _placeholders(cht): stats["placeholder_mismatch"] += 1
                else:
                    pairs[en][cht] += 1
                    stats[source + "_pairs"] += 1
    for ent in sc.occurrences.values():
        if lgt(ent, 1): feed("load_order", ent)
    merged = defaultdict(list)
    for ch in plugin_copies(sc).values():
        for copy in ch:
            if vne(copy, "mod", FILL_MOD):
                for k, it in vit(_decoded_copy(sc, copy), "texts"):
                    if vin(it, 0, _QT19): vapp(merged, (cfk(ch[0], "name"),) + k, it)
    for ent in merged.values(): feed("plugin_copies", ent)
    stems = defaultdict(lambda: defaultdict(list))
    for rel, ch in sc.providers.items():
        if m := _TRANSLATION_FILE.match(rel):
            for mod, path in ch:
                if mod != FILL_MOD:
                    try:
                        for k, v in _parse_translation_txt_data(raw := path.read_bytes()).items():
                            if not (raw[:2] not in (b"\xff\xfe", b"\xfe\xff") and _decode_utf8(raw) is None and "??" in v): ap(sub2(stems, m[1], k),
                                    source_class(v), v)
                    except _E_OV: stats["interface_unreadable"] += 1
    for keys in stems.values():
        for items in keys.values(): feed("interface", items)
    many = batch_texts(v for o in pairs.values() for v in o)
    suspect = {en: max(o, key=o.get) for en, o in sorted(pairs.items())}
    good = {en: g for en, o in pairs.items() if (g := {v: n for v, n in o.items() if v not in many and not suspect_pair(en, v)})}
    return mkd('entries suspect conflicts sources pairs_total', {en: next(iter(o)) for en, o in sorted(good.items()) if leq(o, 1)},
            {en: v for en, v in suspect.items() if en not in good}, {en: dict(sorted(o.items(), key=lambda kv: (-kv[1], kv[0]))) for en,
                    o in sorted(good.items()) if lgt(o, 1)}, dict(sorted(stats.items())), sum(len(v) for v in pairs.values()))
def rejected_winners(sc, many):
    hidden = {}
    out = []
    for copy in sorted((c for chain in plugin_copies(sc).values() for c in chain), key=ig("priority")):
        hidden.update((k, t) for k, (cls, t) in vit(_decoded_copy(sc, copy), "texts") if cls == "EN")
    for g in sc.cht_winners:
        en = next((t for cls, t in reversed(gseq(sc.occurrences, _gap_key(g))) if cls == "EN"), hidden.get(_gap_key(g)))
        if en and (vin(g, "text", many) or suspect_pair(en, g["text"])): out.append({**g, "text": en, "class": "EN", "winner": g["text"]})
    return out
def prior_dictionary(sc, hand):
    official = (read_json_dict(off)).get("entries") if (off := _official_file(sc.ctx)) else None
    know_official(official)
    harvested = harvest_dictionary(sc)
    reviewed = read_json_dict(ROOT / "config/cht-glossary-overrides.json")
    trusted = {*load_dictionary(ROOT / "config/cht-dictionary.json"), *(o.get("english") for o in gseq(reviewed, "overrides")), *(official or ())}
    good = harvested["entries"]
    merged = merge_dictionary(hand, {**harvested["suspect"], **harvested["entries"]})
    many = batch_texts([*harvested["suspect"].values(), *hand.values()])
    sc.rejected_gaps, sc.rejected = rejected_winners(sc, many), {}
    for g in (*sc.gaps, *sc.refill_gaps, *sc.rejected_gaps):
        if (en := g["text"]) in trusted or en in sc.rejected: continue
        if (cht := merged.get(en)) is None: sc.rejected.update({en: "winning text belongs to another line"} if "winner" in g else {})
        elif cht in many or suspect_pair(en, cht):
            if en in good: merged[en] = good[en]
            else: sc.rejected[en] = suspect_pair(en, cht) or "one text on many sources"
    return merged, harvested
def rejected_rows(sc):
    rows = {}
    for g in (*sc.gaps, *sc.refill_gaps, *sc.rejected_gaps):
        if (why := sc.rejected.get(g["text"])) is not None:
            context = {k: g[k] for k in _QT18}
            rows.setdefault(g["text"], {**{k: g[k] for k in _QT17}, "count": 0, "reason": why, "context": context})["count"] += 1
    return list(rows.values())
def harvest_positional(sc):
    found = {}
    if hasattr(sc, "cache"):
        for ch in plugin_copies(sc).values():
            if lge(copies := [_decoded_copy(sc, c) for c in ch if vne(c, "mod", FILL_MOD)], 2):
                base = min(copies, key=ig("cht", "priority"))
                for copy in sorted(copies, key=ig("priority")):
                    if copy is not base and vgt(copy, "cht", base["cht"]):
                        for fld, (cls, txt) in vit(copy, "texts"):
                            src, (rt, edid) = vget(base, "texts", fld), vget(base, "meta", fld, _QT124)
                            if cls in _QT11 and src and veq(src, 0, "EN") and rt and edid and (rt, edid) == vget(copy, "meta", fld):
                                tgt = txt if cls == "CHT" else _s2twp_output(txt)
                                if classify(tgt) == "CHT" and nrx(_KANA,
                                        tgt) and not is_mojibake_text(txt) and not is_mojibake_text(tgt) and _placeholders(
                                                src[1]) == _placeholders(tgt) and _rfind(r"\d+", src[1]) == _rfind(r"\d+", tgt):
                                    found[(cfk(base, "name"), rt, *fld)] = (src[1], tgt)
    return found
def _rebuild_body(body, wanted, replacements, *, zero_loc=False):
    orig = []
    rebuilt = []
    seen = defaultdict(int)
    replaced = 0
    for kind, payload in iter_subrecords(body):
        orig.append(_encode_sub(kind, payload))
        if kind == b"VMAD" and kind in wanted:
            payload, n = _vmad_rewrite(payload, {n: v for (name, n), v in replacements.items() if name == "VMAD"})
            replaced += n
        elif kind in wanted:
            name = kind.decode("latin-1")
            n, seen[name] = seen[name], seen[name] + 1
            if (new := replacements.get((name, n))) is not None: payload, replaced = new.encode() + b"\0", replaced + 1
            elif zero_loc and payload == b"\0\0\0\0": payload = b"\0"
        rebuilt.append(_encode_sub(kind, payload))
    return None if b"".join(orig) != body else (b"".join(rebuilt), replaced)
def _record_bytes(source_header, body): return source_header[0:4] + _pk("<II", len(body), _u32(source_header, 8) & ~0x00040000) + source_header[12:24] + body
def _record_paths(mm, size, start, *, top=_TOP_GROUPS):
    cursor = start
    stack = []
    path = ()
    for rec in iter_records(mm, size, start, top=top):
        pos = rec[0]
        while cursor < pos:
            while stack and cursor >= sub2(stack, -1, 1): stack.pop()
            if (end := cursor + _u32(mm, cursor + 4)) <= pos: cursor = end
            else:
                ap(stack, cursor, end)
                cursor += 24
        while stack and pos >= sub2(stack, -1, 1): stack.pop()
        if lne(path, len(stack)) or (stack and vne(path, -1, sub2(stack, -1,
                0))): path = tuple([g[0] for g in stack])  # the innermost group fixes its parents: same top, same path object
        yield rec, path
        cursor = rec[4]
_PARENT_FORM_IDS = _bm(_CT["parent_form_ids"])
_PARENT_FORM_ID_ARRAYS = _bm(_CT["parent_form_id_arrays"])
_PARENT_NON_FORM_IDS = _bm(_CT["parent_non_form_ids"])
_PARENT_FIXED_NO_IDS = {k.encode(): {s.encode(): tuple(sz) for s, sz in m.items()} for k, m in vit(_CT, "parent_fixed_no_ids")}
def _winning_parent_index(path, cache):
    if path not in cache:
        def collect(mm, size):
            origins = _origins((hdr := read_tes4(mm, size))["masters"], path)
            rows = {}
            for (pos, kind, _fl, form, end, _d), _g in _record_paths(mm, size, hdr["start"]):
                if kind in _PARENT_FORM_IDS and form and (form >> 24) < len(origins):
                    k = (kind, (origins[form >> 24], form & 0xFFFFFF))
                    rows[k] = None if k in rows else bytes(mm[pos:end])
            return hdr["masters"], hdr["raw_masters"], bool(hdr["flags"] & 0x80), rows
        cache[path] = _open_plugin(path, collect)
    return cache[path]
def _inline_parent_full(path, kind, payload, resolve):
    if lne(payload, 4): raise ValueError("winning parent localized FULL is not a string ID")
    if (sid := _u32(payload)) == 0: return b"\0"
    if ntext(txt := resolve(path, kind, b"FULL", sid)) or "\0" in txt: raise ValueError(f"winning parent localized FULL ID {sid} is unavailable")
    return txt.encode() + b"\0"
def _parent_offsets(kind, tag, payload, bad_prefix):
    name = tag.decode("latin-1")
    size = len(payload)
    if kind == b"WRLD" and tag == b"RNAM": ok, offsets = size >= 8 and size == 8 + 8 * _u32(payload, 4), range(8, size, 8)
    elif tag in _PARENT_FORM_IDS[kind]: ok, offsets = size == 4, (0,)
    elif tag in _PARENT_FORM_ID_ARRAYS[kind]: ok, offsets = not size % 4, range(0, size, 4)
    elif tag in _PARENT_NON_FORM_IDS[kind]: ok, offsets = size in vget(_PARENT_FIXED_NO_IDS, kind, tag, (size,)), ()
    else: raise ValueError("winning parent has unmapped subrecord " + name)
    if not ok: raise ValueError(f"{bad_prefix} {name}")
    return offsets
def _unpack_parent_raw(raw, kind, prefix):
    if llt(raw, 24) or raw[:4] != kind or vne(hdr := _up("<III", raw, 4), 0, len(raw) - 24): raise ValueError(f"{prefix}: record header/length")
    body = raw[24:]
    if hdr[1] & 0x00040000:
        if llt(body, 4) or lne(body := zlib.decompress(body[4:]), _u32(raw, 24)): raise ValueError(f"{prefix}: compressed size")
    return hdr[1], hdr[2], body
def _remap_winning_parent(path, kind, identity, master_names, raw_masters, load_order, cache, resolve=None):
    wmasters, wraw, localized, entries = _winning_parent_index(path, cache)
    if (winner := entries.get((kind, identity))) is None or (localized and resolve is None):
        raise ValueError("winning parent is localized" if winner is not None else "winning parent record missing or ambiguous")
    origins = [*(n.casefold() for n in wmasters), ncf(path)]
    if lne(set(origins), len(origins)): raise ValueError("winning parent has duplicate master names")
    _fl, form, body = _unpack_parent_raw(winner, kind, "winning parent")
    values = [form]
    chunks = []
    for tag, payload in iter_subrecords(body):
        if kind == b"WRLD" and tag == b"OFST": continue
        if localized and tag == b"FULL": payload = _inline_parent_full(path, kind, payload, resolve)
        offsets = _parent_offsets(kind, tag, payload, "winning parent malformed subrecord")
        ap(chunks, tag, payload, offsets)
        values.extend(_u32(payload, off) for off in offsets)
    required = {ncf(path)}
    for val in values:
        if val:
            if (idx := val >> 24) >= 0xFE or idx >= len(origins): raise ValueError('winning parent unresolved or unsupported FormID {:08X}'.format(val))
            required.add(origins[idx])
    choices = {**{n.casefold(): (n, r) for n, r in zip(wmasters, wraw)}, ncf(path): (path.name, path.name.encode("cp1252") + b"\0")}
    order = {n.casefold(): i for i, n in enumerate(load_order)}
    missing = required - {n.casefold() for n in master_names}
    if any(n not in order for n in missing): raise ValueError("winning parent required master not in load order: " + jc(sorted(missing - order.keys())))
    if len(master_names) + len(missing) > 254: raise ValueError("winning parent exceeds 254 full-master limit")
    extra = [choices[n] for n in sorted(missing, key=order.__getitem__)]
    final = {n.casefold(): i for i, n in enumerate((*master_names, *(n for n, _ in extra)))}
    def remap(v): return ((final[origins[v >> 24]] << 24) | (v & 0xFFFFFF)) if v else 0
    rebuilt = []
    for tag, payload, offsets in chunks:
        if offsets:
            buf = bytearray(payload)
            for off in offsets: struct.pack_into("<I", buf, off, remap(_u32(buf, off)))
            payload = bytes(buf)
        rebuilt.append(_encode_sub(tag, payload))
    hdr = bytearray(winner[:24])
    struct.pack_into("<I", hdr, 12, remap(form))
    return _record_bytes(bytes(hdr), b"".join(rebuilt)), extra
def _parent_semantic_record(raw, kind, master_names, inline_full=None):
    pfx = "winning parent integrity mismatch"
    flags, form, body = _unpack_parent_raw(raw, kind, pfx)
    names = tuple(n.casefold() for n in master_names)
    if lgt(names, 254) or lne(set(names), len(names)): raise ValueError(f"{pfx}: full-master limit or duplicates")
    def ref(val):
        if not val: return
        if (idx := val >> 24) >= len(names) or idx >= 0xFE: raise ValueError(f"{pfx}: FormID master index")
        return names[idx], val & 0xFFFFFF
    fields = []
    for tag, payload in iter_subrecords(body):
        if kind == b"WRLD" and tag == b"OFST": continue
        if inline_full is not None and tag == b"FULL": payload = inline_full(payload)
        offsets = _parent_offsets(kind, tag, payload, f"{pfx}: subrecord")
        tmpl = bytearray(payload)
        refs = tuple(ref(_u32(payload, off)) for off in offsets)
        for off in offsets: tmpl[off:off + 4] = b"\0\0\0\0"
        ap(fields, tag, bytes(tmpl), refs)
    return kind, flags & ~0x00040000, raw[16:24], ref(form), tuple(fields)
def _assert_winning_parent_integrity(path, kind, identity, rewritten, master_names, extra, cache, resolve=None):
    masters, _raw, localized, rows = _winning_parent_index(path, cache)
    if (orig := rows.get((kind, identity))) is None or (localized and resolve is None) or lgt(targets := [*master_names, *(n for n, _ in extra)],
            254): raise ValueError("winning parent integrity mismatch")
    if _parent_semantic_record(orig, kind, [*masters, path.name], (lambda p: _inline_parent_full(path, kind, p, resolve)) if localized else None) != _parent_semantic_record(rewritten, kind, targets):
        raise ValueError("winning parent integrity mismatch: subrecord or FormID differs")
def _translate_parent_full(raw_rec, dictionary):
    dictionary = dictionary or {}
    body = raw_rec[24:]
    full = nx((p for t, p in iter_subrecords(body) if t == b"FULL"))
    if full is None: return raw_rec, None
    src = decode_text(full)
    untr = _unusable_raw(full, src, dictionary)
    rep = None if (untr or (_decode_utf8(full) is None and _is_corrupted_string(full) and "??" in src and src not in dictionary)) else _translation_for(src, dictionary, "plugin")
    raw_bad = rep is None and not untr and _decode_utf8(full) is None and _is_corrupted_string(full)
    if not raw_bad and (not rep or rep == src): return raw_rec, None
    out = src if raw_bad else rep
    rebuilt = _rebuild_body(body, frozenset((b"FULL",)), {_QT137: out})
    return (_record_bytes(raw_rec[:24], rebuilt[0]), (src, out, raw_bad)) if rebuilt and veq(rebuilt, 1, 1) else (raw_rec, None)
_FILL_FIDS = _bm(_CT["fill_fids"])
def _layout_fid_offsets(kind, tag, p):
    import modops_conflict_patch as cp
    if (spec := cp.layout(kind.decode("latin-1"), tag.decode("latin-1"))) is None: return ()
    sk = spec[0]
    if sk == "fid": return spec[2] if vin(spec, 1, (None, len(p))) else ()
    if sk == "arr": return () if len(p) % spec[1] else tuple(at + o for at in range(0, len(p), spec[1]) for o in spec[2])
    if sk == "sized": return gseq(dict(spec[1]), len(p))
    if sk == "coed": return (0,) if leq(p, 12) else ()
    if sk == "ctda":
        with suppress(cp.Skip, ValueError, _SE): return cp._ctda_offsets(p, kind.decode("latin-1"), tag.decode("latin-1"))
    if sk == "alttex":
        with suppress(cp.Skip, ValueError, _SE): return cp._alttex_offsets(p, kind.decode("latin-1"), tag.decode("latin-1"))
    return ()
def _clamp_sub_formids(kind, tag, p, own):
    if kind in _PARENT_FORM_IDS:
        try: offs = _parent_offsets(kind, tag, p, "")
        except ValueError: offs = ()
    else:
        is_z = (
            (tag == b"CNTO" and len(p) in _QT138)
            or (tag in (b"SNAM", b"PRKR") and kind == b"NPC_" and leq(p, 8))
            or (tag == b"COED" and leq(p, 12))
            or (leq(p, 4) and tag in _FILL_FIDS.get(kind, _FILL_FIDS[b""]))
        )
        offs = (() if len(p) % 4 else range(0, len(p), 4)) if tag == b"KWDA" else (0,) if is_z else _layout_fid_offsets(kind, tag, p)
    return bytes(own if i - 3 in offs else c for i, c in enumerate(p)) if (offs := {o for o in offs if o + 4 <= len(p) and own < p[o + 3] < 0xFE}) else p
def _clamp_record_formids(body, kind, own):
    parts = []
    hit = False
    for tag, p in iter_subrecords(body):
        if tag == b"VMAD":
            with suppress(ValueError, _SE): _vmad_spans(p, objs=(objs := []))
            if any(own < (v >> 24) < 0xFE for v in objs): return
        if (cp := _clamp_sub_formids(kind, tag, p, own)) is not p: p, hit = cp, True
        parts.append(_encode_sub(tag, p))
    return b"".join(parts) if hit else body
def _fill_one(plugin, items, record_winners, *, load_order=(), winning_cache=None, localized_lookup=None, repair_lookup=None, dictionary=None, force=()):
    dictionary = dictionary or {}
    wanted = defaultdict(dict)
    for idx, gap, cht in items: wanted[(gap["origin"], gap["object_id"])][(gap["subrecord"], gap["n"])] = (idx, gap, cht)
    for k in force: wanted.setdefault(k, {})
    out = mkd('records strings filled skipped validated_targets keys', 0, 0, set(), [], {}, set())
    selected, parents, tree, winning_cache, parent_rep = {}, {}, {}, ({} if winning_cache is None else winning_cache), [None]
    loc_fields = defaultdict(dict)
    def skip(formid, kind, reason): vapp(out, "skipped", {"formid": formid, "record": kind.decode(), "reason": reason})
    if sub2(plugin, "record", "localized"):
        for origin, oid, k, sub, n, val in sub2(plugin, "record", "texts"):
            if is_int(val): loc_fields[(origin, oid, k)][(sub, n)] = val
    def parent_text(path, kind, tag, sid):
        kind_s = strings_kind(kind.decode(), tag.decode())
        raw = localized_lookup(path.name, sid, kind_s)[0] if localized_lookup else None
        if raw is None: return
        txt = decode_text(raw)
        rep = repair_lookup(path.name, sid, kind_s, raw) if tag == b"FULL" and repair_lookup else None
        if rep is not None: parent_rep[0] = (txt, rep)
        return None if rep is None and _unusable_raw(raw, txt, dictionary) else txt
    def build(mm, size):
        hdr = read_tes4(mm, size)
        _c0 = plugin["name"]
        out["masters"] = [*hdr["masters"], _c0]
        try:
            src_mast = _c0.encode("cp1252") + b"\0"
            for r in hdr["raw_masters"]: r.rstrip(b"\0").decode("cp1252")
        except UnicodeError as exc:
            vapp(out, "skipped", {"plugin": _c0, "record": "TES4", "reason": f"master filename is not representable in cp1252: {exc}"})
            return
        _c1 = plugin["path"]
        out["raw_masters"], origins = [*hdr["raw_masters"], src_mast], _origins(hdr["masters"], _c1)
        for (pos, kind, flags, fid, end, _d), path in _record_paths(mm, size, hdr["start"]):
            if kind in _QT16: parents[(kind, fid)] = (pos, end, path)
            if (subs := _SUBS.get(kind)) is None or not fid or (key := ((origins[(fid >> 24) & 0xFF], fid & 0xFFFFFF) if ((fid >> 24) & 0xFF) < len(origins) else None)) not in wanted: continue
            replacements = {sub: cht for sub, (_i, _g, cht) in vit(wanted, key)}
            loc_targets = {}
            fk_str = '{}:{:06X}'.format(key[0], key[1])
            if sub2(plugin, "record", "localized"):
                audited = _LOCALIZED_TEXT_LAYOUTS.get(kind)
                rec_loc = gd(loc_fields, (key[0], key[1], kind.decode()))
                if audited is None or not {s.encode() for s, _ in replacements} <= audited or any(s.encode() not in audited for s, _ in rec_loc):
                    skip(fk_str, kind, "localized inline record type not audited")
                    continue
                unres = None
                for fld, sid in rec_loc.items():
                    if fld not in replacements:
                        _c2 = fld[0]
                        kind_s = strings_kind(kind.decode(), _c2)
                        raw = localized_lookup(_c0, sid, kind_s)[0] if localized_lookup else None
                        if localized_lookup is None or raw is None or "\0" in (txt := decode_text(raw)):
                            unres = '{} ID {}: {}'.format(_c2, sid,
                                    'no localized resource resolver' if localized_lookup is None else ('localized resource unavailable'
                                            if raw is None else 'invalid localized text'))
                            break
                        if repair_lookup and (rep := repair_lookup(_c0, sid, kind_s, raw)) is not None:
                            replacements[fld] = rep
                            if (rep != txt or classify_source(txt) == "CHS") and (_clean_repaired_text(rep) or _verified_target_pair(txt, rep, dictionary, surface="plugin")): loc_targets[fld] = (txt, rep)
                        elif not (unres := unres or (f"{_c2} ID {sid}: corrupted localized text" if _unusable_raw(raw, txt, dictionary) else None)):
                            replacements[fld] = tgt = _translation_for(txt, dictionary, "plugin") or txt
                            if _verified_target_pair(txt, tgt, dictionary, surface="plugin"): loc_targets[fld] = (txt, tgt)
                if unres:
                    skip(fk_str, kind, unres)
                    continue
            try: built = _rebuild_body(_record_body(mm, pos, end, flags), subs, replacements, zero_loc=sub2(plugin, "record", "localized"))
            except _PARSE_ERRORS as exc: raise _record_error(_c1, kind, fid, pos, exc) from exc
            if built is None or vne(built, 1, len(replacements)) or (body := _clamp_record_formids(built[0], kind, len(origins) - 1)) is None:
                skip(fk_str, kind,
                        "record layout does not round-trip" if built is None else "text subrecord not found at its occurrence" if vne(built, 1,
                                len(replacements)) else "corrupted out-of-range VMAD FormID")
                continue
            if not path: raise ValueError(f"fill record has no top-level GRUP at {pos}")
            required, parent_vt, losing, next_names, next_raw = {}, {}, None, list(out["masters"]), list(out["raw_masters"])
            for depth, gpos in enumerate(path):
                label, gtype = _up("<II", mm, gpos + 8)
                if pkind := {1: b"WRLD", 6: b"CELL", 7: b"DIAL"}.get(gtype):
                    if (parent := parents.get((pkind, label))) is None or vne(parent, 2, path[:depth]) or (label >> 24) >= len(origins):
                        raise ValueError('missing/misplaced/unresolved {} parent at {}'.format(pkind.decode(), gpos))
                    p_pos, p_end, p_path = parent
                    pkey = (origins[label >> 24], label & 0xFFFFFF)
                    winner = record_winners.get((origins[label >> 24], label & 0xFFFFFF))
                    if winner == _c1:
                        clamped = _clamp_record_formids(p_body := _record_body(mm, p_pos, p_end, _u32(mm, p_pos + 8)), pkind, len(origins) - 1)
                        required[p_pos] = (p_path, bytes(mm[p_pos:p_end]) if clamped is None or clamped is p_body else _record_bytes(bytes(mm[p_pos:p_pos + 24]), clamped))
                    elif p_pos in selected: required[p_pos] = selected[p_pos]
                    else:
                        try:
                            if nis(winner, Path) or (cf_start(winner.name, stemcf(Path(FILL_NAME))) and winner.parent.name == FILL_MOD):
                                raise ValueError("winning parent is not a real active plugin")
                            parent_rep[0] = None
                            data, extra = _remap_winning_parent(winner, pkind, pkey, next_names, next_raw, load_order, winning_cache, resolve=parent_text)
                            _assert_winning_parent_integrity(winner, pkind, pkey, data, next_names, extra, winning_cache, resolve=parent_text)
                            if (prep := parent_rep[0]) is not None and (rebuilt := _rebuild_body(data[24:], frozenset((b"FULL",)),
                                    {_QT1050: prep[1]})) and veq(rebuilt, 1, 1):
                                data, pvt = _record_bytes(data[:24], rebuilt[0]), (*prep, True)
                            else: data, pvt = _translate_parent_full(data, dictionary)
                            if pvt is not None and (_pair_ok(pvt[0], pvt[1], dictionary, "plugin") or (pvt[2] and _clean_repaired_text(pvt[1]))):
                                parent_vt[p_pos] = ((pkey[0], pkey[1], "FULL", 0), pvt[:2])
                            next_names.extend(n for n, _ in extra)
                            next_raw.extend(r for _, r in extra)
                            required[p_pos] = (p_path, data)
                        except _READ_ERRORS as exc:
                            losing = mkd('formid record parent winner reason', fk_str, kind.decode(), '{}:{:06X}'.format(pkey[0], pkey[1]), str(winner),
                                    str(exc))
                            break
                elif gtype in _QT1051 and (depth == 0 or _upf("<II", mm, path[depth - 1] + 8) != (label,
                        6)): raise ValueError(f"CELL child GRUP has a mismatched parent at {gpos}")
            if losing:
                vapp(out, "skipped", losing)
                continue
            out["masters"], out["raw_masters"] = next_names, next_raw
            for p_pos, par in required.items():
                if p_pos not in selected:
                    selected[p_pos] = par
                    if p_pos in parent_vt: out["validated_targets"][sub2(parent_vt, p_pos, 0)] = sub2(parent_vt, p_pos, 1)
            selected[pos] = (path, _record_bytes(bytes(mm[pos:pos + 24]), body))
            out["keys"].add(key)
            out["strings"] += vl(wanted, key)
            vupd(out, "filled", (i for i, _g, _c in wanted[key].values() if i is not None))
            for (sub, n), (_i, gap, tgt) in vit(wanted, key):
                _c3 = gap.get
                if (_verified_target_pair(src := gap["text"], tgt, {src: tgt} if _c3("positional") else dictionary, japanese=bool(_c3(
                    "japanese_source")), surface=_c3("surface"))
                        or _verified_owner_pair(src, tgt, {src: tgt} if _c3("positional") else dictionary, surface=_c3("surface"))
                        or (_c3("corrupted_source") and _clean_repaired_text(tgt) and (
                            _clean_target_ok(_c3("clean"), tgt, dictionary, _c3("surface"))
                            or (_c3("raw_corrupt") and ng(gap,
                                    "raw_ambig") and src == tgt and classify_source(src) == "CHS" and tgt == taiwan_unify(_s2twp_output(src),
                                            surface=_c3("surface")))))):
                    out["validated_targets"][(key[0], key[1], sub, n)] = (src, tgt)
            for (sub, n), pair in loc_targets.items(): out["validated_targets"][(key[0], key[1], sub, n)] = pair
        for pos, (path, data) in selected.items():
            branch = tree
            for gpos in path: branch = branch.setdefault(gpos, (bytes(mm[gpos:gpos + 24]), {}))[1]
            branch[pos] = data
    _open_plugin(plugin["path"], build)
    if not selected:
        out["data"] = b""
        return out
    def emit(branch):
        parts = []
        gcnt = 0
        for pos in sorted(branch):
            if isinstance(node := branch[pos], bytes): parts.append(node)
            else:
                content, nested = emit(node[1])
                parts.append(node[0][:4] + _pk("<I", 24 + len(content)) + node[0][8:] + content)
                gcnt += 1 + nested
        return b"".join(parts), gcnt
    content, gcnt = emit(tree)
    out["records"] = len(selected)
    out["data"] = _tes4_bytes(out["raw_masters"], out["records"], grup_count=gcnt) + content
    return out
_DRP_HOLDS = {k: tuple(v) for k, v in vit(_CT, "drp_holds")}
_CHT_FONT_TARGETS = tuple((a, b, frozenset(c)) for a, b, c in _CT["cht_font_targets"])
def _res_info(relative, source, mod, surface, strings, raw, data, **extra):
    return {"relative": relative, "source": str(source), "source_mod": mod, "surface": surface, "strings": strings, "source_sha256": sha256_bytes(raw), "sha256": sha256_bytes(data), **extra}
def _patch_ini_values(raw, required_ok, repl_fn, *, strip_comment=False):
    try:
        text = raw.decode("utf-8-sig")
        parser = configparser.ConfigParser(interpolation=None, strict=True, inline_comment_prefixes=_QT113)
        parser.read_string(text)
    except (UnicodeError, configparser.Error): return raw, {}
    if not required_ok(parser, {s.casefold(): s for s in parser.sections()}): return raw, {}
    changed = {}
    current = None
    parts = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        eol = line[len(line.rstrip("\r\n")):]
        if hd := _QR139.fullmatch(body): current = scf(hd.group(1))
        if (m := _rfull(r"(\s*([^=;#\r\n]+?)\s*=\s*)([^;#\r\n]*?)(\s*(?:[;#].*)?)", body)) and (spec := repl_fn(current,
                scf(m[2]))) is not None and (vstrip(m, 3) != spec[1] or (strip_comment and vstrip(m, 4))):
            body = m[1] + spec[1] + ("" if strip_comment else m[4])
            changed[spec[0]] = spec[1]
        parts.append(body + eol)
    return (_bom(raw) + j0(parts).encode(), changed) if changed else (raw, {})
def _patch_cht_font_ini(raw, sections, *, font=_CHT_SKSE_FONT):
    return _patch_ini_values(raw, lambda p, pre: sections <= set(pre) and all(p.has_option(pre[s], "sFont") for s in sections), lambda sec, key: (sec, font) if sec in sections and key == "sfont" else None)
def _patch_smf_font_ini(raw):
    targets = {"primaryfont": "Futura Condensed (CN)", "enablechinese": "true"}
    return _patch_ini_values(raw, lambda p, pre: "fonts" in pre and p.has_option(pre["fonts"], "PrimaryFont") and p.has_option(pre["fonts"], "EnableChinese"), lambda sec, key: (key, targets[key]) if sec == "fonts" and key in targets else None, strip_comment=True)
def _patch_vbt_ini(raw):
    keys = _QF141
    return _patch_ini_values(raw, lambda p, pre: "general" in pre and all(p.has_option(pre["general"], k) for k in _QT1052), lambda sec,
            key: (key, "false") if sec == "general" and key in keys else None)
def _patch_drp_ini(raw):
    def repl(p, pre):
        sec = pre.get("holdregions")
        out = {}
        for k, aliases in _DRP_HOLDS.items():
            if sec and p.has_option(sec, k):
                cur = [x.strip() for x in p.get(sec, k).split(",") if x.strip()]
                if add := [a for a in aliases if a not in cur]: out[k] = jc([*cur, *add])
        return out
    want = {}
    def ok(p, pre):
        want.update(repl(p, pre))
        return bool(want)
    return _patch_ini_values(raw, ok, lambda sec, key: (key, want[key]) if sec == "holdregions" and key in want else None)
def _exact_font_names(data, find):
    import modops_finalscan as fs
    names = {}
    changed = {}
    for lib in fs._FONTLIB.findall(data.decode("utf-8-sig", "replace")):
        with suppress(*_READ_ERRORS, *fs._DECODE_ERRORS, IndexError):
            if hit := find(_resource_path(lib)): names = {**{n.casefold(): n for n, _ in fs._swf_fonts(hit[1].read_bytes())}, **names}
    def exact(m):
        if (new := names.get((old := dec_r(m[2])).casefold(), old)) != old: changed[old] = new
        return m[1] + changed.get(old, old).encode()
    return (out, changed) if (out := _FONT_MAP.sub(exact, data)) and changed else (data, {})
def _cht_skse_font_fills(sc):
    ctx = ga(sc, "ctx")
    enabled = getattr(sc, "enabled", ())
    if (mo2 := ga(ctx, "mo2")) is None or not enabled: return []
    base = Path(mo2, "mods")
    prepared = []
    imgui_hits = 0
    def won(rel): return nx(((m, base / m / rel) for m in reversed(enabled) if m != FILL_MOD and isf(base / m / rel)))
    for rel_ini, patch in ((_SMF_FONT_INI, _patch_smf_font_ini), (_VBT_INI, _patch_vbt_ini), (_DRP_INI, _patch_drp_ini), ("Interface/fontconfig.txt", lambda raw: _exact_font_names(raw, won))):
        if nexi(Path(mo2, "overwrite", rel_ini)) and (src := won(rel_ini)):
            with suppress(OSError):
                if (dc := patch(raw := src[1].read_bytes()))[1]: ap(prepared, rel_ini.casefold(),
                        _res_info(rel_ini, src[1], src[0], "font_ini", vl(dc, 1), raw, dc[0]), dc[0], dc[1])
    if nany(((base / m / "Interface/ImGuiIcons/Fonts" / _CHT_SKSE_FONT).is_file() and (base / m / "Interface/ImGuiIcons/Fonts/OFL.txt").is_file()
            for m in enabled if m != FILL_MOD)): return prepared
    selected_font = _CHT_SKSE_FONT
    cjk_src = None
    for mod in enabled:
        if mod.startswith("Junk It ") and mod != FILL_MOD:
            names = (_CHT_FULL_CJK_FONT, "LICENSE.md", "OFL.txt", "ResourceHanRounded-OFL.txt")
            paths = {n: base / mod / "Interface/JunkIt" / n for n in names}
            if all(isf(p) for p in paths.values()):
                with suppress(OSError):
                    lic = {n: paths[n].read_bytes() for n in names[1:]}
                    if b"SIL OPEN FONT LICENSE" in lic["OFL.txt"] and b"SIL OPEN FONT LICENSE" in lic["ResourceHanRounded-OFL.txt"] and b"JunkItOverlay-CJK.ttf" in lic["LICENSE.md"]:
                        selected_font = _CHT_FULL_CJK_FONT
                        cjk_src = (mod, paths, lic)
                        break
    for mod_pfx, rel, sections in _CHT_FONT_TARGETS:
        if any(m.startswith(mod_pfx) and isf(base / m / rel) for m in enabled) and nexi(Path(mo2, "overwrite", rel)):
            if src := won(rel):
                with suppress(OSError):
                    data, changed = _patch_cht_font_ini(raw := src[1].read_bytes(), sections, font=selected_font)
                    if changed:
                        imgui_hits += 1
                        ap(prepared, rel.casefold(), _res_info(rel, src[1], src[0], "font_ini", len(changed), raw, data), data, changed)
    if imgui_hits and cjk_src is not None:
        mod, paths, lic = cjk_src
        for orig, dest, surf in ((_CHT_FULL_CJK_FONT, _CHT_FULL_CJK_FONT, "font_asset"), _QT143, _QT144, _QT145):
            data = paths[orig].read_bytes() if orig == _CHT_FULL_CJK_FONT else lic[orig]
            rel = "Interface/ImGuiIcons/Fonts/" + dest
            ap(prepared, rel.casefold(), _res_info(rel, paths[orig], mod, surf, 0, data, data), data, {})
    return prepared
def _resource_fills(sc, dictionary):
    localized = {stemcf(Path(p["name"])) for p in sc.parsed if sub2(p, "record", "localized")}
    prepared = []
    bsa_cache = {}
    for rel, (owner, source) in sorted(sc.winners.items()):
        surface = ""
        fn = None
        rel_out = rel
        if owner == FILL_MOD:
            if (orig := _original(sc, rel)) is None: continue
            owner, source = orig
        if (m := _TRANSLATION_FILE.match(rel)) and veq(m, 2, "english"):
            try:
                raw = translation_source(sc, rel, source)
                data, changed = fill_translation_txt(raw, dictionary, allow_empty=True, name=rel, official=_official_ui(rel, ga(sc, "game"), bsa_cache))
            except _E_OV: continue
            relative = "Interface/" + ("Translations/" if rel.startswith("interface/translations/") else "") + source.name
            surface = "translation_txt"
        elif m := _STRINGS_REL.fullmatch(rel):
            if (stem := m[1]) not in localized: continue
            kind = m[2]
            try:
                raw = source.read_bytes()
                data, repaired = repair_corrupted_strings(raw, kind, dictionary, *_official_bsa_strings(getattr(sc, "game", ga(ga(sc, "ctx"),
                    "game")), stem, kind, bsa_cache))
                data, changed = fill_strings(data, kind, dictionary, allow_empty=True, skip=repaired)
            except _READ_ERRORS: continue
            changed, relative, surface = {**repaired, **changed}, "Strings/" + source.name, "localized_strings"
        elif _TWEEN_REL.fullmatch(rel):
            surface = "tween_json"
            fn = lambda r: fill_tween_json(r, dictionary)
            exc = (ValueError,)
            relative = "Interface/tweenoptions/" + ("categories/" if rel.startswith("interface/tweenoptions/categories/") else "") + source.name
        elif _SCRIPT_REL.fullmatch(rel): surface, relative, fn, exc = "pex_notifications", "Scripts/" + source.name, (lambda r: fill_pex_notifications(r, source.stem, dictionary)), (ValueError, struct.error)
        elif rel.endswith("_desc.ini") and "/" not in rel: surface, relative, fn, exc = "desc_ini", source.name, (lambda r: fill_desc_ini(r, dictionary)), (ValueError,)
        elif _MCM_REL.fullmatch(rel): surface, relative, fn, exc = "mcm_config", 'MCM/Config/{}/{}'.format(source.parent.name,
                source.name), (lambda r: fill_mcm_config(r, dictionary, allow_empty=True)), (ValueError,)
        elif not (owner == "(overwrite)" and rel in (CE_TRANSLATION_INI.casefold(), MCM_UNLOCKED_JSON.casefold())) and skse_ui_pattern(rel):
            if rel == _CS_EN and any(m != FILL_MOD for m, _ in gseq(sc.providers, _CS_ZHTW)): continue
            surface = "skse_ui"
            rel_out = _CS_ZHTW if rel == _CS_EN else rel
            fn = lambda r: fill_skse_ui(r, rel, dictionary)
            exc = (ValueError,)
            k = rel.count("/") + 1
            sparts = getattr(source, "parts", ())
            if rel == _CS_EN: relative = "SKSE/Plugins/CommunityShaders/Translations/zh_TW.json"
            elif lge(sparts, k) and cfeq("/".join(sparts[-k:]), rel): relative = "/".join(sparts[-k:])
            elif rel == (sn := ncf(source)) or rel.endswith("/" + sn): relative = rel[:len(rel) - len(sn)] + source.name
            else: relative = rel
        else: continue
        if fn is not None:
            try: data, changed = fn(raw := source.read_bytes())
            except (OSError, *exc): continue
        if not changed and (surface != "translation_txt" or raw == source.read_bytes()): continue  # lines added from below count as a change
        if rel_out == _CS_ZHTW and rel == _CS_EN: data = _bom(data) + enc_u(_rewrite_json_values(data.decode("utf-8-sig"), lambda k, v: _QT1053.get(k, v)))
        if owner == "(overwrite)": raise ValueError(f"MO2 overwrite would outrank the fill mod: {rel}")
        occ = sum(t in changed for t in mcm_display_strings(_load_json_dups(raw.decode("utf-8-sig"))[0])) if surface == "mcm_config" else len(changed)
        ap(prepared, rel_out, _res_info(relative, source, owner, surface, occ, raw, data), data, changed, raw)
    _owner_term_fills(sc, prepared)
    prepared.extend(_cht_skse_font_fills(sc))
    return prepared
def owner_term_strings(base, current, kind, skip=()):
    rules = owner_terms.load_rules()
    english = parse_strings(base, kind)
    def rewrite(sid, raw):
        if sid in english and sid not in skip and (old := _decode_utf8(raw)) is not None: return new if (new := owner_terms.apply(decode_text(english[sid]), old, rules)) != old else None
        return
    return _rewrite_strings(current, kind, rewrite)
def owner_term_txt(base, current, skip=()):
    rules = owner_terms.load_rules()
    eng = {}
    occ = defaultdict(int)
    for k, v in _translation_txt_pairs(base):
        eng[(k, occ[k])] = v
        occ[k] += 1
    return _rewrite_translation_txt(current, lambda k, v, n: owner_terms.apply(eng.get((k, n)), v, rules) if k not in skip else v, with_occ=True)
def _owner_term_fills(sc, prepared):
    if not owner_terms.load_rules(): return
    localized = {stemcf(Path(p["name"])) for p in sc.parsed if sub2(p, "record", "localized")}
    index, sc.owner_term_skips = {it[0]: n for n, it in enumerate(prepared)}, []
    for rel in sorted(sc.winners):
        m = _TRANSLATION_FILE.match(rel)
        is_str = _STRINGS_REL.fullmatch(rel)
        if not (is_str or (m and veq(m, 2, "english"))): continue
        chain = [it for it in gseq(sc.providers, rel) if vne(it, 0, FILL_MOD)]
        if llt(chain, 2) or (is_str and vnin(is_str, 1, localized)) or sub2(chain, -1, 0) == "(overwrite)": continue
        w_owner = sub2(chain, -1, 0)
        w_src = sub2(chain, -1, 1)
        slot = index.get(rel)
        try:
            base, raw = _source_bytes(sub2(chain, 0, 1), "" if is_str else "translation_txt"), w_src.read_bytes() if is_str else translation_source(sc,
                    rel, w_src)
            cur = sub2(prepared, slot, 2) if slot is not None else raw
            data, changed = owner_term_strings(base, cur, rel.rsplit(".", 1)[-1]) if is_str else owner_term_txt(base, cur)
        except _READ_ERRORS as exc:
            ap_d(sc.owner_term_skips, 'resource provider reason', rel, w_owner, _err(exc)[:160])
            continue
        if not changed: continue
        if slot is not None:
            o_rel, info, _, o_chg, s_data = prepared[slot]
            prepared[slot] = (o_rel, {**info, "strings": info["strings"] + len(set(changed) - set(o_chg)), "sha256": sha256_bytes(data)}, data, {**o_chg, **changed}, s_data)
        else:
            ap(prepared, rel,
                    _res_info((("Strings/" + w_src.name) if is_str else ("Interface/" + ("Translations/" if rel.startswith("interface/translations/")
                            else "") + w_src.name)), w_src, w_owner, "localized_strings" if is_str else "translation_txt", len(
                                    changed), raw, data, owner_terms=True), data, changed, raw)
def _iter_resource_pairs(rel, surface, source_data, output_data):
    if surface == "translation_txt":
        sp = _translation_txt_pairs(source_data)
        op = _translation_txt_pairs(output_data)
        if [k for k, _ in sp] == [k for k, _ in op]:
            occ = defaultdict(int)
            for (k, st), (_, ot) in zip(sp, op):
                n = occ[k]
                occ[k] += 1
                yield (k, n), st, ot
    elif surface == "localized_strings":
        kind = rel.rsplit(".", 1)[-1]
        src_m = parse_strings(source_data, kind)
        out_m = parse_strings(output_data, kind)
        yield from ((sid, decode_text(sr), decode_text(out_m[sid])) for sid, sr in src_m.items() if sid in out_m)
    elif surface == "mcm_config":
        sd, (od, od_dups) = _load_json_dups(source_data.decode("utf-8-sig"))[0], _load_json_dups(output_data.decode("utf-8-sig"))
        sv = mcm_display_strings(sd)
        ov = [] if od_dups else mcm_display_strings(od)
        if leq(sv, len(ov)): yield from ((i, s, o) for i, (s, o) in enumerate(zip(sv, ov)))
    elif surface in _QT15:
        sv = iter_skse_tween_values(rel, source_data)[1]
        ov = iter_skse_tween_values(rel, output_data)[1]
        if leq(sv, len(ov)): yield from ((i, s, o) for i, ((ks, s), (ko, o)) in enumerate(zip(sv, ov)) if ks == ko)
    elif surface == "pex_notifications":
        ss, sp_s, se = _pex_string_table(source_data)
        os_, op_s, oe = _pex_string_table(output_data)
        if source_data[:ss] == output_data[:os_] and source_data[se:] == output_data[oe:] and leq(sp_s, len(op_s)):
            yield from ((i, sr.decode(), or_.decode()) for i, (sr, or_) in enumerate(zip(sp_s, op_s)) if sr != or_)
def _corrupted_strings_sids(rel, source_data):
    return {sid for sid, raw in parse_strings(source_data, rel.rsplit(".", 1)[-1]).items() if _is_corrupted_string(raw) or is_mojibake_text(decode_text(raw))}
def _clean_repaired_text(tgt):
    if not (is_text(tgt) and tgt and not has_kana(tgt) and not has_hangul(tgt) and not is_mojibake_text(tgt) and "??" not in tgt): return False
    if classify(tgt) == "CHT" or keep_source_text(tgt): return True
    if any(ord(c) >= 128 and c.isalpha() for c in tgt): return False
    words = _QR146.findall(_TAG.sub(" ", tgt))
    return not words or all(keep_source_text(w) or (leq(w, 1) and w in "CFKMG") for w in words)
def _clean_target_ok(c, tgt, dictionary, surf):
    return c is not None and (((vin(c, 0, _QT1054) or keep_source_text(c[1])) and tgt == taiwan_unify(_s2twp_output(c[1]) if veq(c, 0, "CHS") else c[1],
            surface=surf)) or _pair_ok(c[1], tgt, dictionary, surf))
def _repair_target_ok(sid, raw_b, tgt, dictionary, stem, kind, game, bsa_cache, surf):
    rep = _repair_string(sid, raw_b, dictionary, *_official_bsa_strings(game, stem, kind, bsa_cache), surface=surf)
    return rep is not None and (tgt == taiwan_unify(rep, surface=surf) or _verified_owner_pair(rep, tgt, dictionary, surface=surf))
def _pex_target_ok(wanted, s, o, dictionary):
    if not (s != o and s in wanted and _clean_cht(o)): return False
    if ntext(val := (dictionary.get(s) or dictionary.get(s.strip()))): return False
    u = taiwan_unify(val, surface="vmad")
    return o == ((s[:len(s) - len(s.lstrip())] + u + s[len(s.rstrip()):]) if u.strip() == u else u) or _verified_owner_pair(s, o, dictionary, surface="vmad")
def _resource_targets(rel, surface, source_data, data, dictionary, game, bsa_cache, changed=None):
    is_loc = surface == "localized_strings"
    out = {}
    stem, kind = _STRINGS_REL.fullmatch(rel).groups() if is_loc else _QT124
    raw_of, corrupt = (parse_strings(source_data, kind), _corrupted_strings_sids(rel, source_data)) if is_loc else ({}, ())
    ce_keys = [k for k, _ in iter_skse_tween_values(rel, source_data)[1]] if surface == "skse_ui" and rel == CE_TRANSLATION_INI.casefold() else None
    wanted = pex_literals(Path(rel).stem, source_data) if surface == "pex_notifications" else ()
    for k, s, o in _iter_resource_pairs(rel, surface, source_data, data):
        if (o == s and k not in corrupt) or (changed is not None and (vnin(k, 0, changed) if surface == "translation_txt" else gne(changed,
                k if is_loc else s, o))): continue
        if surface == "pex_notifications": ok = _pex_target_ok(wanted, s, o, dictionary)
        elif surface == "translation_txt" and (fixed := _ui_override(rel, k[0], _official_ui(rel, game, bsa_cache))): ok = o == fixed
        else:
            ok = not (k in corrupt and (("??" in o and s not in dictionary) or (k in raw_of and _unusable_raw(raw_of[k], s, dictionary)))) and (_pair_ok(s, o, dictionary, surface) or (ce_keys is not None and _ce_value_target(ce_keys[k], s) == o))
            ok = ok or (is_loc and _clean_repaired_text(o) and k in raw_of and _repair_target_ok(k, raw_of[k], o, dictionary, stem, kind, game, bsa_cache, surface))
        if ok: out[(rel, *k) if surface == "translation_txt" else (rel, k)] = (s, o)
    return out
def _source_bytes(path, surface): return add_missing_translation_keys(path.read_bytes(), path.name) if surface == "translation_txt" else path.read_bytes()
def _validated_resource_targets(rel, info, data, changed, dictionary, source_data=None, *, game=None, bsa_cache=None):
    if (surface := info.get("surface")) not in _RESOURCE_SURFACES: return {}
    if source_data is None: source_data = _source_bytes(Path(info["source"]), surface)
    if sha256_bytes(source_data) != info["source_sha256"] or sha256_bytes(data) != info["sha256"]: raise ValueError(f"fill source/output digest mismatch: {info['relative']}")
    return _resource_targets(rel, surface, source_data, data, dictionary, game, bsa_cache, changed)
def _plugin_field_text(sc, plugin, identity, *, original=False, with_corrupt=False, with_raw=False):
    rec = plugin["record"]
    if (idx := rec.get("_tidx")) is None or vne(idx, 0, vl(rec, "texts")): idx = rec["_tidx"] = (vl(rec, "texts"),
            {(o, i, s, n): (rt, v) for o, i, rt, s, n, v in reversed(rec["texts"])})
    if (hit := vget(idx, 1, identity)) is not None:
        rtype, val = hit
        if is_int(val):
            kind = strings_kind(rtype, identity[2])
            owner = None
            if original and (owner := (_original(sc, _strings_rel(plugin["name"], kind)) or (None,
                    ))[0]) is None: return _QT1055 if with_raw else (_QT1056 if with_corrupt else None)
            raw = sc.strings.lookup(plugin["name"], val, kind, owner)[0]
            return ((decode_text(raw), raw, val) if raw is not None else _QT14) if with_raw else (((decode_text(raw),
                _is_corrupted_string(raw)) if raw is not None else _QT1056) if with_corrupt else (decode_text(raw) if raw is not None else None))
        txt = decode_text(val)
        return (txt, val, None) if with_raw else ((txt, _is_corrupted_string(val)) if with_corrupt else txt)
    return _QT14 if with_raw else (_QT148 if with_corrupt else None)
def _validated_installed_fill_targets(sc, dictionary):
    rejected = {_gap_key(g): g["text"] for g in getattr(sc, "rejected_gaps", ())}
    targets = {k: {} for k in ("plugin_text", *_RESOURCE_SURFACES)}
    game = getattr(sc, "game", ga(ga(sc, "ctx"), "game"))
    bsa_cache = {}
    if fills := [p for p in sc.parsed if _is_generated_fill(p)]:
        pos_hits = harvest_positional(sc)
        rec_hits = _read_source_receipts(sc, by_fill=True)[0]
        ja_hits = read_japanese_source()[0]
        patch_base, heal_clean = {k: p["name"] for p in sc.parsed if not _is_conflict_patch(p) and not _is_generated_fill(p) for k in _ids(p)} if any(_is_conflict_patch(p) for p in sc.parsed) else {}, {_gap_key(g): g["clean"] for g in getattr(sc, "heal_gaps", ()) if g.get("clean")}
    for fill in fills:
        for origin, oid, rt, sub, n, _v in sub2(fill, "record", "texts"):
            if geq(sc.record_winners, (origin, oid), fill["path"]) and (spos := sc.fill_source_positions.get((origin, oid))) is not None:
                ident = (origin, oid, sub, n)
                surf = "vmad" if sub == "VMAD" else "plugin_text"
                src_p, (src, orig_raw, orig_sid), tgt = sc.parsed[spos], _plugin_field_text(sc, sc.parsed[spos], ident, original=True, with_raw=True), _plugin_field_text(sc, fill, ident)
                if src is not None and tgt is not None:
                    src_corrupt = orig_raw is not None and _is_corrupted_string(orig_raw)
                    cht_ok = _clean_cht(tgt)
                    src_untrusted = orig_raw is not None and _unusable_raw(orig_raw, src, dictionary)
                    ok = not ((src_corrupt and "??" in tgt and src not in dictionary) or src_untrusted) and (_pair_ok(src, tgt, dictionary, surf) or (ident in rejected and _pair_ok(rejected[ident], tgt, dictionary, surf)))
                    if not ok and src_corrupt and _clean_repaired_text(tgt):
                        ok = (_clean_target_ok(heal_clean.get(ident), tgt, dictionary, surf)
                              or (orig_sid is not None and _repair_target_ok(orig_sid, orig_raw, tgt, dictionary, Path(src_p["name"]).stem, strings_kind(rt, sub), game, bsa_cache, "plugin"))
                              or (_decode_utf8(orig_raw) is None and not src_untrusted and src == tgt and classify_source(src) == "CHS" and tgt == taiwan_unify(_s2twp_output(src), surface=surf)))
                    if not ok and cht_ok:
                        if (jm := ja_hits.get((cf(origin), oid, sub, n))) is not None and src in jm and tgt == taiwan_unify(jm[src], surface=surf): ok = True
                        elif src not in dictionary:
                            holder = patch_base.get((origin, oid)) if _is_conflict_patch(src_p) else None
                            ph = pos_hits.get((_low(src_p), rt, *ident)) or (pos_hits.get((holder.casefold(), rt, *ident)) if holder else None)
                            cand = nn(ph, (rec_hits.get((_low(fill), _low(src_p), *ident)) if ph is None else None))
                            if (cand is not None and veq(cand, 0, src) and tgt == taiwan_unify(owner_terms.apply(cand[0], cand[1]), surface=surf)
                                    and reuse_problem(cand[0], tgt) is None and _t6a_problem(ga(sc, "ctx"), mkd('text class surface record subrecord plugin',
                                        src, classify_source(src), surf, rt, sub, src_p["name"],
                                    ), tgt) is None): ok = True
                    if ok: targets["plugin_text"][ident] = (src, tgt)
    for rel, (owner, out_path) in sc.winners.items():
        if owner == FILL_MOD and (src_hit := _original(sc, *((rel, _CS_EN) if rel == _CS_ZHTW else (rel,)))):
            surf = _surface(rel) if vne(src_hit, 0, "(overwrite)") or nsw(rel, "skse/plugins/") else None
            if surf:
                with suppress(_READ_ERRORS): vupd(targets, surf,
                        _resource_targets(rel, surf, translation_source(sc, rel, src_hit[1]) if surf == "translation_txt" else src_hit[1].read_bytes(),
                                out_path.read_bytes(), dictionary, game, bsa_cache))
    return targets
def _edge_ws(s): return s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]
def reuse_problem(en, cht):
    if not (is_text(en) and is_text(cht) and cht): return "not text"
    if _KANA.search(en) or _KANA.search(cht): return "kana (Japanese) text"
    if en == cht: return "target equals source"
    if classify_source(en) not in _QT7: return "source is not English or Simplified Chinese"
    return "edge whitespace differs" if (en != en.strip() or cht != cht.strip()) and _edge_ws(en) != _edge_ws(cht) else batch_problems(en,
        cht) or ("placeholders differ" if _placeholders(en) != _placeholders(cht) else None)
def _official_file(ctx):
    cand = ga(ctx, "official_cache") or ((Path(pdir, "modops-cht-official.json")) if (pdir := ga(ctx, "profile_dir")) else None)
    return Path(cand) if cand and isf(cand) else None
_T6A = {}
def _t6a_problem(ctx, gap, cht):
    try:
        off = _official_file(ctx)
        stamp = (str(off), fmns(off) if off else None)
        uid = id(_unify())
        if gne(_T6A, "official", stamp) or gne(_T6A, "unify", uid) or "rules" not in _T6A:
            import modops_closure
            _T6A["rules"], _T6A["official"], _T6A["unify"] = modops_closure.Rules(official_cache=off), stamp, uid
        _c0 = gap.get
        return _T6A["rules"].problem(mkd('en class surface record field plugin', gap["text"], _c0("class", "EN"), _c0("surface", ""), _c0("record", ""),
                _c0("subrecord", ""), _c0("plugin", "")), cht)
    except Exception as exc: return "validator unavailable: " + type(exc).__name__
def _read_source_receipts(sc, *, by_fill=False):
    hits, stats, seen, srcs = {}, mkd('used by_plugin rejected receipts', 0, defaultdict(int), defaultdict(int),
            0), {}, {_low(p): p for p in getattr(sc, "parsed", ()) if not _is_generated_fill(p)}
    orig = {k: sn for sn, p in srcs.items() for k in _ids(p)}
    base_w = {k: sn for sn, p in srcs.items() if not _is_conflict_patch(p) for k in _ids(p)}
    for fill in getattr(sc, "parsed", ()):
        if not _is_generated_fill(fill) or any(map(fill["record"].get, _UNSOUND)): continue
        folder = Path(fill["path"]).parent
        if folder not in seen:
            d = read_json_or(folder / SOURCE_RECEIPT_NAME, encoding="utf-8")
            cf = {k.casefold(): v for k,
                v in vit(d, "fills") if is_text(k)} if is_dict(d) and geq(d, "schema", SOURCE_RECEIPT_SCHEMA) and is_dict(d.get("fills")) else None
            seen[folder] = cf if cf is not None and leq(cf, vl(d, "fills")) else None
            stats["receipts"] += seen[folder] is not None
        if ndict(entry := og(seen[folder], _low(fill))): continue
        try: dg = hash_file(Path(fill["path"]))
        except OSError: continue
        if dg != entry.get("sha256"):
            stats["rejected"]["fill changed since the receipt"] += 1
            continue
        if nlist(rows := entry.get("entries", ())):
            if "entries" in entry: stats["rejected"]["malformed row"] += 1
            continue
        cur = {(o, i, s, n): decode_text(v) for o, i, _r, s, n, v in sub2(fill, "record", "texts") if not is_int(v)}
        owners = [s for s in srcs.values() if _fill_source_prefix_matches(fill, s)]
        recs = _ids(fill)
        owner_cf = {exact[0]} if (exact := [sn for s in owners if recs <= _ids(s) and any(geq(orig, k,
                sn := _low(s)) for k in recs)] or [sn for s in owners if recs <= _ids(s) and any(geq(base_w, k,
                        sn := _low(s)) for k in recs)]) else ({cfk(owners[0], "name")} if leq(owners, 1) and recs <= sub2(owners[0], "record",
                                "records") else set())
        for row in rows:
            try:
                plg, o, i, s, n, en, cht = row
                if not (is_text(plg) and is_text(o) and is_text(s) and is_int(i) and is_int(n)): raise TypeError
                key = (o, i, s, n)
                p_cf = plg.casefold()
            except (AttributeError, TypeError, ValueError):
                stats["rejected"]["malformed row"] += 1
                continue
            if prob := ("receipt plugin does not match fill" if p_cf not in owner_cf else "fill text differs from the receipt" if gne(cur, key,
                    cht) else reuse_problem(en, cht)): stats["rejected"][prob] += 1
            else: hits[(_low(fill), p_cf, *key) if by_fill else (p_cf, *key)] = (en, cht)
    return hits, stats
JAPANESE_SOURCE_SCHEMA = "modops.cht-japanese-source.v1"
JAPANESE_SOURCE_PATH = ROOT / "config/cht-japanese-source.json"
def japanese_problem(ja, cht):
    if not (is_text(ja) and is_text(cht) and cht.strip()): return "not text"
    if _KANA.search(cht): return "target still has kana"
    if ja == cht: return "target equals source"
    if classify(cht) != "CHT": return "target is not Traditional Chinese"
    if is_mojibake_text(cht): return "target contains mojibake or corrupted characters"
    if _edge_ws(ja) != _edge_ws(cht): return "edge whitespace differs"
    return "placeholders differ" if _placeholders(ja) != _placeholders(cht) else ("tags, placeholders, numbers or line breaks differ" if protected_tokens(ja) != protected_tokens(cht) else None)
def read_japanese_source(path=None):
    hits = {}
    rejected = defaultdict(int)
    if (data := read_json_or(Path(path) if path else JAPANESE_SOURCE_PATH, encoding="utf-8")) is None: return hits, {}
    if ndict(data) or gne(data, "schema", JAPANESE_SOURCE_SCHEMA): return hits, {"schema": 1}
    if nlist(rows := gl(data, "entries")): return hits, {"malformed row": 1}
    for row in rows:
        try:
            if ndict(row) or nall((is_text(row.get(k)) for k in _QT13)) or nint(n := g0(row, "n")): raise TypeError
            m = _JA_FORMID.match(row["formid"])
            key = (cf(m[1]), int(m[2], 16), row["subrecord"], n)
            ja = row["ja"]
            cht = row["cht"]
        except _E_VKTA:
            rejected["malformed row"] += 1
            continue
        if prob := (japanese_problem(ja, cht) or ("source is not Japanese" if not is_japanese_source(ja, japanese_plugin=True) else None)): rejected[prob] += 1
        else: hits.setdefault(key, {})[ja] = cht
    return hits, dict(rejected)
_ID_EXACT_CACHE = {}
register_cache(_ID_EXACT_CACHE.clear)
def _id_exact_entries(dictionary):
    tok = _file_tok(dictionary) if _is_real_uf() else None
    ck = (tok, tuple(_s2twp_stamps()), _fst(ROOT / "config/cht-dictionary.json")) if tok is not None else None
    if ck is not None and (hit := _ID_EXACT_CACHE.get(ck)) is not None: return dict(hit)
    out = {k: v for k, v in dictionary.items()
           if is_text(v) and is_text(k) and " " not in k.strip() and is_identifier(k) and classify_source(k) == "ID"
           and classify(v) == "CHT" and nrx(_KANA, v) and not is_mojibake_text(v) and _placeholders(k) == _placeholders(v)}
    if ck is not None:
        if lge(_ID_EXACT_CACHE, 64): _ID_EXACT_CACHE.clear()
        _ID_EXACT_CACHE[ck] = out
        return dict(out)
    return out
@owner_terms.one_stat_per_run()
def build_cht_fill(ctx, dictionary, out_path, scan=None, japanese_source=None):
    from modops import BASE_MASTERS
    from modops_conflicts import generator_owners, is_foreign_generator_output
    sc = scan or scan_profile(ctx)
    usable, rejected = _usable_fill_dictionary(sc, dictionary)
    ja_hits, ja_rejected = read_japanese_source(japanese_source)
    receipt_hits, receipt_stats = _read_source_receipts(sc)
    out_path, by_plugin = Path(out_path), defaultdict(list)
    skipped = mkd('localized unsupported_record no_dictionary_entry records conflict_patch_wins', defaultdict(int), defaultdict(int), 0, [], 0)
    src_over = {_gap_key(g): g for g in getattr(sc, "refill_gaps", ())}
    candidates = {_gap_key(g): ((idx if veq(o, "text", g["text"]) else None, o) if (o := src_over.get(_gap_key(g))) is not None else (idx, g)) for idx,
            g in enumerate(sc.gaps) if _in_plugin(g)}
    for k, g in src_over.items(): candidates.setdefault(k, (None, g))
    positional = harvest_positional(sc)
    for g in getattr(sc, "japanese_gaps", ()):
        if _in_plugin(g): candidates.setdefault(_gap_key(g), (None, g))
    for g in getattr(sc, "heal_gaps", ()):
        if gno(g, "string_id"):
            ck = _gap_key(g)
            candidates[ck] = (sub2(candidates, ck, 0) if ck in candidates else None, g)
    for g in getattr(sc, "accent_gaps", ()):
        if vin(g, "text",
                usable) and not (sub2(sc.parsed[g["parsed"]], "record", "localized") and gok(g, "string_id")): candidates.setdefault(_gap_key(g), (None, g))
    for g in getattr(sc, "rejected_gaps", ()):
        if gnin(usable, g["text"], (None, taiwan_unify(g["winner"]))) and vnin(g, "text", sc.rejected): candidates[_gap_key(g)] = (None, g)
    ja_skips = []
    ja_emitted = []
    refill_skips = []
    refill_emitted = []
    def add_skip(lst, gap, reason): lst.append({k: gap.get(k) for k in _QT12} | {"reason": reason})
    owners = generator_owners(Path(mo2, "mods"), generated=_catalogue_generated(ctx)) if (mo2 := ga(ctx, "mo2")) is not None else {}
    if foreign := {i for i, p in enumerate(sc.parsed) if vne(p, "mod", GAME_LABEL) and is_foreign_generator_output(p["name"], p["mod"], owners)}:
        for idx, g in candidates.values():
            if idx is None and gin(g, "parsed", foreign): add_skip(refill_skips, g, "generator_output_not_owned")
        candidates = {k: v for k, v in candidates.items() if gnin(v[1], "parsed", foreign)}
    patch_skip = ga(sc, "patch_skip") or set()
    patch_pos = {i for i, p in enumerate(sc.parsed) if _is_conflict_patch(p)}
    patch_base = {}
    if patch_pos:
        patch_base = {k: p["name"] for i, p in enumerate(sc.parsed) if i not in patch_pos and not _is_generated_fill(p) for k in _ids(p)}
        patch_gaps = {_gap_key(g): (i, g) for i, g in enumerate(sc.gaps) if _in_plugin(g) and gin(g, "parsed", patch_pos)}
        kept = {}
        for ck, (idx, g) in candidates.items():
            if (g["origin"], g["object_id"]) in patch_skip and gnin(g, "parsed", patch_pos):
                skipped["conflict_patch_wins"] += 1
                if idx is None: add_skip(refill_skips, g, "conflict patch wins the record")
                if ck in patch_gaps: kept[ck] = patch_gaps[ck]
            else: kept[ck] = (idx, g)
        candidates = kept
    def queue(idx, gap, cht): vapp(by_plugin, gap["parsed"], (idx, gap, cht))
    for idx, gap in candidates.values():
        if "unified" in gap or (gap.get("corrupted_source") and not (gap.get("raw_corrupt") and ng(gap,
                "raw_ambig") and "??" not in gap["text"] and not is_mojibake_text(gap["text"]) and gin(gap, "class", _QT1049))):
            _c0 = gap["text"]
            rep = repair_mojibake_text(_c0)
            _c1 = gap.get
            clean = _c1("clean")
            rep_ok = not is_mojibake_text(rep)
            cht = (_c1("unified") or ((geq(gap, "class", "EN") and usable.get(_c0) or None) if _c1("raw_ambig") else usable.get(_c0) or (usable.get(
                rep) if rep_ok else None))
                   or (rep if rep_ok and _c1("raw_corrupt") and "??" not in rep and ng(gap, "raw_ambig") else None)
                   or (clean and (taiwan_unify(_s2twp_output(clean[1]) if veq(clean, 0, "CHS") else clean[1]) if vin(clean, 0,
                           _QT11) else usable.get(clean[1])))
                   or (rep if rep_ok and rep != _c0 and ng(gap,
                           "raw_ambig") and not (_c1("raw_corrupt") and "??" in rep) else None) or (clean[1] if clean else None))
            if cht: queue(idx if classify(cht) == "CHT" else None, gap, taiwan_unify(cht, surface=gap["surface"]))
            else: add_skip(refill_skips, gap, "corrupted source text has no clean replacement")
            continue
        if geq(gap, "class", "JA"):
            hit = ja_hits.get((cf(gap["origin"]), gap["object_id"], gap["subrecord"], gap["n"]))
            if gok(gap, "string_id") or hit is None or vnin(gap, "text", hit):
                add_skip(ja_skips, gap,
                        "japanese source in a localized STRINGS table is not filled" if gok(gap,
                                "string_id") else ("no japanese-source translation at this field" if hit is None else "japanese source text changed"))
            else:
                queue(None, {**gap, "positional": True, "japanese_source": True}, taiwan_unify(hit[gap["text"]], surface=gap["surface"]))
                ja_emitted.append(gap)
            continue
        if ng(gap, "raw_ambig") and (cht := usable.get(gap["text"])
                or (None if gap.get("raw_corrupt") and "??" in gap["text"] else _translation_for(gap["text"], usable, gap["surface"]))) is not None:
            if not (sub2(sc.parsed[gap["parsed"]], "record", "localized") and gok(gap, "string_id")):
                queue(idx, gap, taiwan_unify(cht, surface=gap["surface"]))
                if idx is None: refill_emitted.append(gap)
            continue
        hit = positional.get((cfk(gap, "plugin"), gap["record"], *_gap_key(gap)))
        if hit is None and gin(gap, "parsed",
                patch_pos) and (holder := patch_base.get((gap["origin"], gap["object_id"]))): hit = positional.get((holder.casefold(), gap["record"],
                        *_gap_key(gap)))
        if hit is None and gno(gap,
                "string_id") and (kept := receipt_hits.get((cfk(gap, "plugin"), *_gap_key(gap))) or (receipt_hits.get((h.casefold(),
                        *_gap_key(gap))) if gin(gap, "parsed", patch_pos) and (h := patch_base.get((gap["origin"], gap["object_id"]))) else None)) is not None:
            if veq(kept, 0, gap["text"]):
                hit = kept
                receipt_stats["used"] += 1
                receipt_stats["by_plugin"][gap["plugin"]] += 1
            else: receipt_stats["rejected"]["source English changed"] += 1
        raw_out = (taiwan_unify(_s2twp_output(gap["text"]), surface=gap["surface"]) if geq(gap, "class",
                "CHS") else gap["text"]) if gap.get("raw_corrupt") and "??" not in gap["text"] and ng(gap, "raw_ambig") else None
        if hit and veq(hit, 0, gap["text"]) and gno(gap, "string_id"):
            reused = taiwan_unify(owner_terms.apply(hit[0], hit[1]), surface=gap["surface"])
            if prob := (reuse_problem(hit[0], reused) or _t6a_problem(ctx, gap, reused)):
                receipt_stats["rejected"][prob] += 1
                if raw_out is not None: queue(idx if classify(raw_out) == "CHT" else None, gap, raw_out)
                if idx is not None and (raw_out is None or classify(raw_out) != "CHT"): skipped["no_dictionary_entry"] += 1
                if idx is None and raw_out is None: add_skip(refill_skips, gap, "refill: positional translation rejected: " + prob)
            else:
                queue(idx, {**gap, "positional": True}, reused)
                if idx is None: refill_emitted.append(gap)
        elif raw_out is not None:
            queue(idx if classify(raw_out) == "CHT" else None, gap, raw_out)
            if idx is not None and classify(raw_out) != "CHT": skipped["no_dictionary_entry"] += 1
        elif idx is not None: skipped["no_dictionary_entry"] += 1
        else: add_skip(refill_skips, gap, "refill: no dictionary, harvested, positional or receipt translation for the winner's text")
    winners = getattr(sc, "fill_record_winners", sc.record_winners)
    order = [p["name"] for p in sc.parsed if not _is_generated_fill(p)]
    game = getattr(sc, "game", ga(ctx, "game"))
    order_idx = {n.casefold(): i for i, n in enumerate(order)}
    str_lock = threading.Lock()
    mo2_root = ga(ctx, "mo2")
    fill_cache_dir = (Path(mo2_root, 'modops/cht-fill-cache')) if mo2_root is not None and isd(Path(mo2_root, "modops")) else None
    cache_env = (
        _parser_version(), "fill.v2",
        hash_file(Path(__file__)),
        hash_file(Path(__import__("modops_conflict_patch").__file__)),
        owner_terms.file_stamp(owner_terms.DEFAULT_PATH),
        owner_terms.file_stamp(TAIWAN_UNIFY_PATH),
    ) if fill_cache_dir else None
    def orig_strings(name, sid, kind):
        with str_lock: return sc.strings.lookup(name, sid, kind, hit[0]) if (hit := _original(sc, _strings_rel(name, kind))) else _QT124
    def _cache_key(plugin, items):
        if fill_cache_dir is None or sub2(plugin, "record", "localized"): return
        item_rks = {(g["origin"], g["object_id"]) for _, g, _ in items}
        parents_map = gmap(plugin["record"], "parents")
        need_p = sorted({(gp[1], gp[2]) for gp, kids in parents_map.items() if kids & item_rks})
        if any(gne(winners, pk, plugin["path"]) for pk in need_p): return
        rows_sig = [(g["origin"], g["object_id"], g["subrecord"], g["n"], g["text"], cht, bool(g.get("positional")),
                     bool(g.get("japanese_source")), bool(g.get("corrupted_source")), bool(g.get("raw_corrupt")),
                     bool(g.get("raw_ambig")), g.get("clean"), g.get("surface"), usable.get(g["text"])) for _, g, cht in items]
        return sha256_bytes(marshal.dumps((cache_env, plugin["name"], hash_file(plugin["path"]), rows_sig)))
    def one_job(job, win_cache, bsa_cache):
        pos, items = job
        plugin = sc.parsed[pos]
        ckey = _cache_key(plugin, items)
        cpath = (fill_cache_dir / f"{ckey[:32]}.bin") if ckey else None
        if cpath and isf(cpath):
            with suppress(OSError, EOFError, IndexError, TypeError, ValueError):
                tag, hit_key, rel_order, cached = marshal.loads(cpath.read_bytes())
                ms = gseq(cached, "masters")
                if (tag == "fill.v2" and hit_key == ckey and all(cfin(m, order_idx) for m in ms)
                        and [m.casefold() for m in sorted(ms, key=lambda x: order_idx[x.casefold()])] == rel_order):
                    res = dict(cached)
                    res["filled"] = {i for i, g, _ in items if i is not None and (g["origin"], g["object_id"]) in res["keys"]}
                    res["items"] = items
                    return plugin, res
        def repair_loc(name, sid, kind, raw):
            return _repair_string(sid, raw, usable, *_official_bsa_strings(game, Path(name).stem, kind, bsa_cache), surface="plugin")
        res = _fill_one(plugin, items, winners, load_order=order, winning_cache=win_cache,
                        localized_lookup=orig_strings, repair_lookup=repair_loc, dictionary=usable)
        if cpath:
            with suppress(OSError, ValueError):
                payload = {k: v for k, v in res.items() if k not in _QT10}
                ms = gseq(res, "masters")
                rel_order = [m.casefold() for m in sorted(ms, key=lambda x: order_idx.get(x.casefold(), -1))]
                arb_p(cpath, marshal.dumps(("fill.v2", ckey, rel_order, payload)))
        res["items"] = items
        return plugin, res
    # Patch fills load last; a patch-won parent another fill borrows is already a verbatim patch copy, so it is never re-emitted unchanged.
    jobs = sorted(by_plugin.items(), key=lambda kv: (vin(kv, 0, patch_pos), kv[0]))
    if llt(jobs, 8):
        win_cache = {}
        bsa_cache = {}
        built = [one_job(j, win_cache, bsa_cache) for j in jobs]
    else:
        tls = threading.local()
        bsa_cache = {}
        def _worker(j):
            if not hasattr(tls, "wc"): tls.wc, tls.bc = {}, {}
            return one_job(j, tls.wc, tls.bc)
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool: built = list(pool.map(_worker, jobs))
    refusals = defaultdict(list)
    for p, b in built:
        skipped["records"].extend(b["skipped"])
        for e in b["skipped"]:
            if e.get("formid") or e.get("plugin"): vapp(refusals, (_low(p), e.get("formid")), e["reason"])
    loaded = {_low(p) for p in sc.parsed if not _is_generated_fill(p)} | {m.casefold() for m in BASE_MASTERS}
    kept_built = []
    for p, b in built:
        if (absent := [m for m in gseq(b, "masters") if cfnin(m, loaded)]) and b["records"] and not _is_conflict_patch(p):
            rsn = "fill master inactive or absent: " + jc(absent)
            vapp(skipped, "records", {"plugin": p["name"], "mod": p["mod"], "reason": rsn})
            vapp(refusals, (_low(p), None), rsn)
        else: ap(kept_built, p, b)
    emitted_keys = {(p["path"], k) for p, b in kept_built for k in b["keys"]}
    def refusal_msg(gap, default):
        pn = _low(sc.parsed[gap["parsed"]])
        return "; ".join(dict.fromkeys(r)) if (r := gseq(refusals, (pn, gap["formid"])) or gseq(refusals, (pn, None))) else default
    for lst, emitted, msg in ((refill_skips, refill_emitted, "refill record not emitted despite a translation"), (ja_skips, ja_emitted, "japanese-source record not emitted despite a translation")):
        for g in emitted:
            if (sub2(sc.parsed, g["parsed"], "path"), (g["origin"], g["object_id"])) not in emitted_keys: add_skip(lst, g, refusal_msg(g, msg))
    built = [(p, b) for p, b in kept_built if b["records"]]
    res_dict = _ci_wrap({**_id_exact_entries(dictionary), **usable})
    resources = _resource_fills(sc, res_dict)
    files = []
    filled = set()
    receipt_fills = {}
    validated_targets = {k: {} for k in ("plugin_text", *_RESOURCE_SURFACES)}
    if built: mkdirs(out_path.parent)
    stem_counts = Counter(stemcf(Path(p["name"])) for p, _ in built)
    def _emit_fill(item):
        plugin, b = item
        _c0 = plugin["name"]
        label = _c0 if vgt(stem_counts, stemcf(Path(_c0)), 1) else Path(_c0).stem
        target = out_path if leq(built, 1) else out_path.with_name('{} - {}{}'.format(out_path.stem, label, out_path.suffix))
        target.write_bytes(b["data"])
        parsed_fill = read_plugin_text(target, all_groups=True, data=b["data"])
        actual = {(o, i, s, n): decode_text(v) for o, i, _r, s, n, v in parsed_fill["texts"] if not is_int(v)}
        for ident, pair in vit(b, "validated_targets"):
            if gne(actual, ident,
                    pair[1]): raise ValueError('fill replacement did not round-trip: {} {}:{:06X} {}.{}'.format(_c0, ident[0], ident[1], ident[2], ident[3]))
        return plugin, b, target, parsed_fill
    if llt(built, 8): emitted_rows = [_emit_fill(it) for it in built]
    else:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool: emitted_rows = list(pool.map(_emit_fill, built))
    for plugin, b, target, parsed_fill in emitted_rows:
        pos_entries = [[plugin["name"], *_gap_key(g), g["text"], cht] for _, g, cht in gseq(b, "items")
                       if g.get("positional") and ng(g, "japanese_source") and (g["origin"], g["object_id"]) in b["keys"]]
        receipt_fills[target.name] = {"sha256": sha256_bytes(b["data"]), "entries": pos_entries}
        for ident, pair in vit(b, "validated_targets"): validated_targets["plugin_text"][ident] = pair
        with suppress(OSError):
            st = target.stat()
            sc.plugin_texts[(str(target), True, st.st_size, st.st_mtime_ns)] = parsed_fill | {"parents": dict(parsed_fill["parents"])}
        filled |= b["filled"]
        files.append(mkd('path source source_mod records strings masters', str(target), plugin["name"], plugin["mod"], b["records"], b["strings"],
                b["masters"]))
    if receipt_fills:
        wtext(out_path.parent / SOURCE_RECEIPT_NAME,
                json.dumps({"schema": SOURCE_RECEIPT_SCHEMA, "fills": receipt_fills}, ensure_ascii=False, sort_keys=True) + "\n")
    resource_files = []
    changes = {}
    repaired_sids = {}
    for res in resources:
        rel, info, data, changed, src_data = (*res, None) if leq(res, 4) else res
        if vin(info, "surface", _RESOURCE_SURFACES): vupd(validated_targets, info["surface"],
                _validated_resource_targets(rel, info, data, changed, res_dict, src_data, game=game, bsa_cache=bsa_cache))
        if veq(info, "surface", "localized_strings") and src_data is not None: repaired_sids[rel] = _corrupted_strings_sids(rel, src_data)
        target = out_path.parent / info["relative"]
        mkdirs(target.parent)
        target.write_bytes(data)
        resource_files.append({**info, "path": str(target)})
        changes[rel] = changed
    for idx, gap in enumerate(sc.gaps):
        rel, key = ((gap["plugin"], gap["formid"]) if (s := gap["surface"]) == "translation_txt" else ((_CS_ZHTW if veq(gap, "plugin",
                _CS_EN) and _CS_ZHTW in changes else gap["plugin"], gap["text"]) if s in _QT1057 else (gap.get("strings_path"), gap.get("string_id"))))
        if s == "translation_txt":
            if (rel, key, gap.get("n")) in validated_targets["translation_txt"]: filled.add(idx)
        elif key in gd(changes, rel) and classify(got := sub2(changes, rel, key)) == "CHT" and not is_mojibake_text(got):
            if (s == "pex_notifications" or _pair_ok(gap["text"], got, res_dict, s)
                    or (s == "skse_ui" and rel == CE_TRANSLATION_INI.casefold() and _ce_value_target(gap["formid"], gap["text"]) == got)
                    or (gok(gap, "string_id") and (is_mojibake_text(gap["text"]) or key in gseq(repaired_sids, rel)))): filled.add(idx)
    counts = {"plugin_text": sum(f["strings"] for f in files), "translation_txt": 0, "localized_strings": 0}
    for res in resource_files: counts[res["surface"]] = g0(counts, res["surface"]) + res["strings"]
    rej_by_text = {r["en"]: r["reason"] for r in rejected}
    skipped_gaps = []
    reasons = defaultdict(int)
    by_mod = defaultdict(lambda: defaultdict(int))
    for idx, gap in enumerate(sc.gaps):
        if idx not in filled:
            txt = gap["text"]
            rsn = ("generator_output_not_owned" if _in_plugin(gap) and gin(gap, "parsed", foreign) else
                   ("resource not emitted or source text mismatch" if not _in_plugin(gap) else
                    "localized STRINGS resource not emitted or ID missing" if gok(gap, "string_id") else
                    refusal_msg(gap, "plugin record not emitted despite usable dictionary")) if (txt in usable or _translation_for(txt, usable, gap["surface"]) is not None) else
                   f"dictionary rejected: {rej_by_text[txt]}" if txt in rej_by_text else "no_dictionary_entry")
            skipped_gaps.append({k: gap.get(k) for k in _QT9} | {"reason": rsn})
            reasons[rsn], by_mod[gap["mod"]][rsn] = reasons[rsn] + 1, sub2(by_mod, gap["mod"], rsn) + 1
    for it in (*refill_skips, *ja_skips): reasons[it["reason"]] += 1
    skipped.update(mkd('gaps refill receipt_reuse japanese_source by_reason by_mod owner_terms localized unsupported_record',
        skipped_gaps, refill_skips,
        mkd('receipts used by_plugin rejected', receipt_stats["receipts"], receipt_stats["used"], dict(sorted(vit(receipt_stats, "by_plugin"))),
                dict(sorted(vit(receipt_stats, "rejected")))),
        {"gaps": ja_skips, "rejected_entries": ja_rejected,
                "emitted": len(ja_emitted) - sum(1 for it in ja_skips if it["reason"].startswith("japanese-source record not emitted"))},
        dict(sorted(reasons.items())), {n: dict(sorted(c.items())) for n, c in sorted(by_mod.items())}, list(getattr(sc, "owner_term_skips", ())),
        dict(skipped["localized"]), dict(skipped["unsupported_record"]),
    ))
    return mkd('files resource_files surface_strings strings records skipped rejected_entries filled validated_targets scan', files, resource_files,
            counts, sum(counts.values()), sum(f["records"] for f in files), skipped, rejected, filled, validated_targets, sc)
_MAX_TERM_WORDS = 8
_GLOSSARY_STOPWORDS = frozenset(_CT["glossary_stopwords"])
def is_glossary_stopword(term): return is_text(term) and cfin(term.strip().rstrip(".,!?;:…'\"’”)]}"), _GLOSSARY_STOPWORDS)
def protected_tokens(text):
    toks = _PROTECTED.findall(text)
    if "{" in text:
        toks = [*toks, "{}"] if _WHOLE_BRACE.fullmatch(text) else [*toks, *(t for t in _NAMED_BRACE.findall(text) if not t[1:-1].isdigit())]
    fmts = _FORMAT_SPEC.findall(text) + ([t.lower() for t in _HTML_SEQ.findall(text)] if "<" in text else [])
    return sorted(toks), fmts, (text.count("\r\n"), text.count("\n"), text.count("\r"))
def source_class(text): return "JA" if is_text(text) and _KANA.search(text) else classify_source(text)
def batch_problems(source, translation, *, english_words=()):
    if is_text(translation) and _KANA.search(translation): return "value contains kana (Japanese text is not Chinese)"
    if has_hangul(translation): return "value contains Hangul (Korean text is not Chinese)"
    if is_text(translation) and is_mojibake_text(translation): return "value contains mojibake or corrupted characters"
    if classify(translation) != "CHT" and not (source == translation and protected_only_source(source, english_words=english_words)): return "value is not Traditional Chinese"
    if protected_tokens(source) != protected_tokens(translation): return "tags, placeholders, numbers or line breaks differ"
    if "[" in source and (ub := _UI_BRACKET.findall(source)) and llt(_ANY_BRACKET.findall(translation), len(ub)):
        return "tags, placeholders, numbers or line breaks differ"
    return None
def corpus_case_counts(texts, counts=None):
    counts = {} if counts is None else counts
    for txt in texts:
        if is_text(txt):
            clean = _CORPUS_NONPROSE.sub(lambda m: " " * len(m.group()), txt)
            for tok in _WORD.finditer(clean):
                w = tok.group()
                k = tok.group().casefold()
                if w.islower(): counts.setdefault(k, [0, 0])[0] += 1
                elif w[:1].isupper() and (pfx := clean[:tok.start()].rstrip(" \t")) and vnin(pfx, -1, ".!?…\n\r\"'“”‘’<>:)]}"): counts.setdefault(k,
                        [0, 0])[1] += 1
    return counts
def lowercase_corpus_words(texts): return {k for k, (low, _cap) in corpus_case_counts(texts).items() if low}
def is_enforced_glossary_term(term,
        lowercase_words=()): return bool(is_text(term) and not is_glossary_stopword(term) and (words := _WORD.findall(term)) and (lne(words,
                1) or cfnin(words[0], lowercase_words)))
_GLOSSARY_MISS = object()
_GLOSSARY_ENTRY_CACHE = {}
def _clear_translate_caches():
    for d in (_CFG_CACHE, _CI_DICT_CACHE, _DICTIONARY_CACHE, _USABLE_FILL_CACHE, _SMALL_USABLE_CACHE, _FILE_USABLE_CACHE, _GLOSSARY_ENTRY_CACHE): d.clear()
register_cache(_clear_translate_caches)
@lru_cache(maxsize=32)
def _mainland_re(terms): return _rc("|".join(parts)) if (parts := [_resc(t) for t in terms if t]) else None
def glossary_ambiguous_keys(entries, official_ambiguous=(), chosen_keys=()):
    seen = {}
    collisions = set()
    for en, zh in entries.items():
        if is_text(en) and is_text(zh):
            if (prev := seen.get(k := en.casefold())) is None: seen[k] = zh
            elif prev != zh: collisions.add(k)
    return frozenset(collisions | ({e.casefold() for e in official_ambiguous if is_text(e)} - {e.casefold() for e in chosen_keys if is_text(e)}))
def glossary_term_value(en, zh, *, lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    if not (is_text(zh) and zh and is_enforced_glossary_term(en, lowercase_words)): return
    words = _WORD.findall(en)
    mre = _mainland_re(tuple(mainland_terms))
    if not words or lgt(words, 4) or en.rstrip().endswith(_GLOSSARY_EN_ENDINGS) or any(m in zh for m in _GLOSSARY_ZH_SENTENCE) or cfin(en,
            ambiguous_keys) or (mre is not None and mre.search(strip_unify_protected(zh)) is not None):
        return
    return None if lgt(j0((_HTML_TAG_RE.sub("", zh) if "<" in zh else zh).split()), max(10, 4 * len(words) + 6)) else zh
class _GlossaryIndex(dict):
    def __init__(self):
        super().__init__()
        self.forms = {}
def glossary_index(entries, limit_words=_MAX_TERM_WORDS, *, lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    blocked = glossary_ambiguous_keys(entries, ambiguous_keys)
    index = _GlossaryIndex()
    lowercase = frozenset(lowercase_words)
    ckey = (mterms := tuple(mainland_terms), id(_unify()), glossary_term_value, is_enforced_glossary_term, is_glossary_stopword, strip_unify_protected)
    if (cache := _GLOSSARY_ENTRY_CACHE.get(ckey)) is None:
        if lge(_GLOSSARY_ENTRY_CACHE, 16): _GLOSSARY_ENTRY_CACHE.pop(next(iter(_GLOSSARY_ENTRY_CACHE)))
        cache = _GLOSSARY_ENTRY_CACHE[ckey] = {}
    for pair in entries.items():
        if (words := cache.get(pair, _GLOSSARY_MISS)) is _GLOSSARY_MISS:  # casefolded words of a usable pair, else None; the caller's own word sets are checked below
            en, cht = pair
            words = [w.casefold() for w in _WORD.findall(en)] if lle(en,
                    80) and en.strip() == en and "{" not in en and "{" not in (cht or "") and glossary_term_value(en, cht,
                            mainland_terms=mterms) is not None else None
            if llt(cache, 200000): cache[pair] = words
        if words and lle(words, limit_words) and not (leq(words, 1) and vin(words, 0, lowercase)) and cfnin(pair[0], blocked):
            if veq(index.setdefault(key := j1(words), pair), 1, pair[1]) and vnin(pair, 0, v := index.forms.setdefault(key, [])): v.append(pair[0])
    return index
_SCRIPT_FONT_FACES = frozenset(_CT["script_font_faces"])
_KEEP_CODES = frozenset(_CT["keep_codes"])
@lru_cache(maxsize=1)
def _keep_source_dictionary_words():
    words = set(_GLOSSARY_STOPWORDS) | set(("sky junk iron sword armor armour bow blade blades load heavy dummy vanilla sack vile maul conditioning inhale shout shouts spell dragon attack press start save cancel open close play yes no hello world word words item items name names page light dark water fire steel gold silver stone music temp teleport").split())
    if is_dict(ent := og(read_json_or(ROOT / "config/cht-dictionary.json",
        {}), "entries")): words.update(k.casefold() for k in ent if is_text(k) and _rfull(r"[A-Za-z]{2,}", k))
    return frozenset(words)
def _script_font_only_source(text):
    if ntext(text) or "<font" not in text.casefold(): return False
    active = []
    prev = 0
    letters = False
    for tag in _SOURCE_TAG.finditer(text):
        if any(c.isalpha() for c in text[prev:tag.start()]):
            if not active or not active[-1]: return False
            letters = True
        mk = tag.group()
        if _QR151.match(mk):
            if not active: return False
            active.pop()
        elif _QR152.match(mk):
            active.append((cfin(f.group(2),
                    _SCRIPT_FONT_FACES)) if (f := _FONT_FACE.search(mk)) else (active[-1] if active and "face" not in mk.casefold() else False))
        prev = tag.end()
    return bool(active and active[-1]) if any(c.isalpha() for c in text[prev:]) else letters
def keep_source_reason(text, *, english_words=()):
    if _script_font_only_source(text): return "cipher script text (Dwemer, Daedric, Falmer, Dragon or mage font)"
    if ntext(text): return
    if bm := _KEEP_SOURCE_BRACKET.fullmatch(text):
        tok = bm.group(1)
        parts = bm.group(1).split("-")
        if _QR153.fullmatch(tok) or (lgt(parts, 1) and all(_QR154.fullmatch(p) for p in parts) and any(_QR155.search(p) for p in parts)):
            return "technical id (animation or keyword tag)"
    if _KEEP_BOOK_TAG.search(text) and (vp := j0(_KEEP_BOOK_TAG.sub("", text).split())) and all(unicodedata.category(c).startswith("P") for c in vp):
        return "format token (book markup around punctuation only)"
    vis = _KEEP_PRINTF.sub(" ", _KEEP_STRIP.sub(" ", text)).strip()
    if _QR156.search(vis) or not vis or lgt(j0(vis.split()), 12) or nfm(_QR157, vis): return
    if vis == "CBBE 3BA": return "technical id (body mesh code)"
    ordinary = _keep_source_dictionary_words()
    corpus = english_words if isinstance(english_words, (set, frozenset)) else frozenset(w.casefold() for w in english_words if is_text(w))
    if (leq(vis, 1) and vis.isupper()) or (2 <= len(vis) <= 7 and _ROMAN.fullmatch(vis) and vis not in _ROMAN_WORDS and cfnin(vis,
            ordinary) and cfnin(vis, corpus)):
        return "format token (single letter or roman numeral)"
    words = _QR146.findall(vis)
    if any(lgt(w, 1) and w.islower() for w in words): return
    if any(w not in _KEEP_CODES and (cfin(w, ordinary) or cfin(w, corpus)) for w in words): return
    coded = bool(_QR158.search(_rsub(r"[+-]?\d+(?:\.\d+)?(?:[ \t]*-[ \t]*[+-]?\d+(?:\.\d+)?)?(?:%|[ \t]*°[CFK]?)", "", vis)))
    return "technical id (acronym or product code)" if all(w in _KEEP_CODES or (w.isupper() and (lle(w, 2) or (lle(w,
            4) and (coded or nany((c in "AEIOUY" for c in w)))))) or (sum(c.isupper() for c in w) >= 3 and any(c.islower() for c in w)
                    and _rfull(r"(?:[A-Z][a-z]?){3,6}", w)) for w in words) else None
def keep_source_text(text, *, english_words=()): return keep_source_reason(text, english_words=english_words) is not None
def protected_only_source(text, *, english_words=()):
    return is_text(text) and ((_GLOSSARY_HIDDEN.search(text) is not None and all(_rsearch(r"[A-Za-z]",
        s) is None for s in _glossary_visible_segments(text))) or keep_source_text(text, english_words=english_words))
def _glossary_visible_segments(text):
    prev = 0
    for m in _GLOSSARY_HIDDEN.finditer(text):
        if prev < m.start(): yield text[prev:m.start()]
        prev = m.end()
    if prev < len(text): yield text[prev:]
_GLOSSARY_CONTEXT_PATTERNS = {k: tuple(_rc(e, _RI) for e in v) for k, v in vit(_CT, "glossary_context_patterns")}
def glossary_context_advisory(source, term):
    words = _WORD.findall(term) if is_text(source) and is_text(term) else ()
    if not words or not (contexts := _GLOSSARY_CONTEXT_PATTERNS.get(j1((w.casefold() for w in words)))): return False
    find = _rc(r"(?<![A-Za-z0-9_])" + r"\s+".join(map(_resc, words)) + r"(?![A-Za-z0-9_])", _RI)
    seen = False
    for seg in _glossary_visible_segments(source):
        for m in find.finditer(seg):
            seen = True
            if nany((c.start() <= m.start() and m.end() <= c.end() for p in contexts for c in p.finditer(seg))): return False
    return seen
def glossary_term_occurs(text, term, surface_forms=()):
    if not (is_text(text) and is_text(term) and term): return False
    vis = tuple(_glossary_visible_segments(text))
    return any(is_text(f) and f and not (leq(toks := _WORD.findall(f),
            1) and toks[0].islower()) and any(_rsearch(r"(?<!\w)(?<![A-Za-z]-)" + re.escape(f) + r"(?!\w)(?!-[A-Za-z])",
                    p) for p in vis) for f in (term, *surface_forms))
def _glossary_surface_at(segment, start, end, forms):
    if ((start and (segment[start - 1].isalnum() or veq(segment, start - 1, "_"))) or (end < len(segment) and (segment[end].isalnum() or veq(segment,
            end, "_"))) or (start >= 2 and veq(segment, start - 1, "-") and segment[start - 2].isalpha()) or (end + 1 < len(segment) and veq(segment,
                    end, "-") and segment[end + 1].isalpha())):
        return
    surf = segment[start:end]
    return nx((f for f in forms if f == surf and (w := _WORD.findall(f)) and not (leq(w, 1) and w[0].islower())))
def glossary_hits(text, index, limit=14):
    hits = []
    seen_keys = set()
    for seg in _glossary_visible_segments(text):
        words = list(_WORD.finditer(seg))
        _c0 = len(words)
        low = [m.group().casefold() for m in words]
        taken = [False] * _c0
        for sz in range(min(_MAX_TERM_WORDS, _c0), 0, -1):
            for st in range(_c0 - sz + 1):
                if any(taken[st:st + sz]) or (surf := j1(low[st:st + sz])) in seen_keys: continue
                if not (found := index.get(surf)) or is_glossary_stopword(found[0]): continue
                if (matched := _glossary_surface_at(seg, words[st].start(), words[st + sz - 1].end(), getattr(index, "forms", {}).get(surf, (found[0],
                        )))) is None or cfeq(text.strip(), found[0].casefold()) or glossary_context_advisory(text, matched):
                    continue
                hits.append([matched, found[1]])
                seen_keys.add(surf)
                taken[st:st + sz] = [True] * sz
                if lge(hits, limit): return hits
    return hits
_GLOSSARY_SUPPORT_CACHE = {}
def _glossary_support_copy(ev): return {k: (v.copy() if is_dict(v) else list(v) if is_list(v) else v) for k, v in ev.items()}
def glossary_supported_keys(index, known_pairs, authoritative_keys=(), min_contexts=3, consensus_pct=60, *, official_keys=(), case_counts=None):
    trusted = {j1((w.casefold() for w in _WORD.findall(en))) for en in authoritative_keys if is_text(en)}
    official_pairs = official_keys if is_dict(official_keys) else {}
    off_keys = frozenset(j1((w.casefold() for w in _WORD.findall(en))) for en in official_keys if is_text(en))
    case_counts, h = (case_counts if is_dict(case_counts) else {}), _sha256()
    def put(*vals):
        for v in vals: h.update(len(b := str(v).encode()).to_bytes(4, "big") + b)
    put("support.v3.value-core.official-or-combined", min_contexts, consensus_pct)
    for tag, seq in (("reviewed", sorted(trusted)), ("official", sorted(off_keys))):
        for k in seq: put(tag, k)
    for k, (en, zh) in sorted(index.items()): put("term", k, en, zh, *(x for f in getattr(index, "forms", {}).get(k, ()) for x in ("form", f)), *(("caps", k, repr(case_counts.get(k))) if k in off_keys else ()))
    for tag, sm in (("pair", known_pairs), ("official-pair", official_pairs)):
        for en, zh in sorted(sm.items()):
            if is_text(en) and is_text(zh): put(tag, en, zh)
    if (cached := _GLOSSARY_SUPPORT_CACHE.get(ckey := h.digest())) is not None: return set(cached[0]), _glossary_support_copy(cached[1])
    vals, off_vals, tot, agr, off_tot, off_agr = defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(int)
    forms = getattr(index, "forms", {})
    max_w = max((len(k.split(" ")) for k in index), default=0)
    for en, zh in known_pairs.items():
        if not (is_text(en) and is_text(zh)): continue
        obs = set()
        for seg in _glossary_visible_segments(en):
            words = list(_WORD.finditer(seg))
            for st in range(len(words)):
                part = []
                for ln in range(1, min(max_w, len(words) - st) + 1):
                    part.append(words[st + ln - 1].group().casefold())
                    if (k := j1(part)) in index and k not in obs and cfne(en, sub2(index, k, 0).casefold()) and _glossary_surface_at(seg,
                            words[st].start(), words[st + ln - 1].end(), forms.get(k, (sub2(index, k, 0),))) is not None:
                        obs.add(k)
        is_off = en in official_pairs and veq(official_pairs, en, zh)
        for k in obs:
            full = sub2(index, k, 1)
            vapp(vals, k, zh)
            tot[k], agr[k] = tot[k] + 1, agr[k] + (full in zh)
            if is_off:
                vapp(off_vals, k, zh)
                off_tot[k], off_agr[k] = off_tot[k] + 1, off_agr[k] + (full in zh)
    def passes(c, m): return c >= min_contexts and m * 100 >= c * consensus_pct
    supported = set()
    enforced_values = {}
    basis = {}
    for k, (_en, full) in index.items():
        if (n := tot[k]) < min_contexts:
            if k in trusted:
                supported.add(k)
                enforced_values[k], basis[k] = full, "reviewed-no-evidence"
            continue
        chosen, why = (full, "official-full") if passes(off_tot[k], off_agr[k]) else ((full, "combined-full") if passes(n, agr[k]) else _QT124)
        if chosen is None:
            for ln in range(len(full) - 1, 1, -1):
                core = full[:ln]
                if all(0x3400 <= ord(c) <= 0x9fff or 0xf900 <= ord(c) <= 0xfaff or 0x20000 <= ord(c) <= 0x2ebef for c in core):
                    if passes(off_tot[k], sum(core in t for t in off_vals[k])):
                        chosen = core
                        why = "official-core"
                        break
                    if passes(n, sum(core in t for t in vals[k])):
                        chosen = core
                        why = "combined-core"
                        break
        if chosen is not None:
            supported.add(k)
            enforced_values[k], basis[k] = chosen, why
    ev = mkd('tested supported total agree official_total official_agree enforced_values basis', len(index), len(supported), dict(tot), dict(agr),
            dict(off_tot), dict(off_agr), enforced_values, basis)
    _GLOSSARY_SUPPORT_CACHE.clear()
    _GLOSSARY_SUPPORT_CACHE[ckey] = (frozenset(supported), _glossary_support_copy(ev))
    return supported, ev
def glossary_filter_supported(index, supported, enforced_values=None):
    ev = enforced_values or {}
    sel = _GlossaryIndex()
    for k, pair in index.items():
        if k in supported:
            sel[k] = (pair[0], ev.get(k, pair[1]))
            if k in index.forms: sel.forms[k] = list(index.forms[k])
    return sel
def todo_batches(sc, known=(), skip_mods=(), size=300, index=None, include_kept_source=False, english_words=()):
    known, skip_mods, items = set(known), tuple(skip_mods), {}
    for gap in sc.gaps:
        if (txt := gap["text"]) in known or (not include_kept_source and keep_source_text(txt, english_words=english_words)) or (skip_mods and gap["mod"].startswith(skip_mods)): continue
        rank = 1 if not _in_plugin(gap) else (2 if sub2(sc.parsed[gap["parsed"]], "record", "localized") else 0)
        it = items.setdefault(txt, mkd('en count class where rank', txt, 0, gap["class"], f"{gap['record']}.{gap['subrecord']} {gap['plugin']}", rank))
        if ng(it, "ctx"):
            ctx_p = [f"edid={gap['edid']}" for _ in (1,) if gap.get("edid")] + [f"key={gap['formid']}" for _ in (1,
                    ) if not _in_plugin(gap) and gnin(gap, "formid", _QT1058)]
            if ctx_p: it["ctx"] = "; ".join(ctx_p)
        it["count"] += 1
        it["rank"] = min(it["rank"], rank)
    ordered = sorted(items.values(), key=lambda i: (i["rank"], -i["count"], i["en"]))
    for it in ordered: it["terms"] = glossary_hits(it["en"], index) if index and veq(it, "class", "EN") else []
    return [ordered[i:i + size] for i in range(0, len(ordered), size)]
def merge_batch(batch, answers, dictionary):
    wanted = {it["en"] for it in batch}
    added = 0
    problems = []
    for en, cht in answers.items():
        if rsn := ("not in this batch" if en not in wanted else batch_problems(en, cht)): ap_d(problems, 'en cht reason', en, cht, rsn)
        else:
            added += en not in dictionary
            dictionary[en] = cht
    return {"added": added, "problems": problems}
def save_dictionary(path, entries):
    existing = read_json(path) if isf(path := Path(path)) else {}
    existing["entries"] = dict(sorted(entries.items()))
    existing.setdefault("schema", "modops.cht-dictionary.v1")
    write_json(path, existing, sort_keys=False)
def cht_todo(sc, filled=(), dictionary=None, *, excluded_texts=(), english_words=()):
    dictionary, filled, excluded_texts = dictionary or {}, set(filled), set(excluded_texts)
    excluded, surfaces, mod_surfaces, kept_source, kept_where, mods = defaultdict(int), defaultdict(int), defaultdict(lambda: defaultdict(int)), defaultdict(int), {}, defaultdict(dict)
    for idx, gap in enumerate(sc.gaps):
        if idx in filled or vnin(gap, "class", _QT7): continue
        txt = gap["text"]
        if rsn := keep_source_reason(txt, english_words=english_words):
            kept_source[txt] += 1
            kept_where.setdefault(txt, {"mods": set(), "reason": rsn})["mods"].add(gap["mod"])
        elif txt in excluded_texts: excluded[txt] += 1
        else:
            surf = "localized_strings" if gok(gap, "string_id") else gap["surface"]
            _c0 = gap["mod"]
            surfaces[surf], mod_surfaces[_c0][surf] = surfaces[surf] + 1, sub2(mod_surfaces, _c0, surf) + 1
            entry = mods[_c0].setdefault(txt, {"text": txt, "count": 0, "class": gap["class"], "context": {k: gap[k] for k in _QT301},
                **({"suggestion": dictionary[txt]} if txt in dictionary else {})})
            entry["count"] += 1
    rows = sorted((mkd('mod strings unique surfaces entries', m, sum(e["count"] for e in ent), len(ent), dict(sorted(vit(mod_surfaces, m))), ent) for m,
            txts in mods.items() for ent in (sorted(txts.values(), key=lambda e: (-e["count"], e["text"])),)), key=lambda r: (-r["unique"], cfk(r, "mod")))
    return mkd('schema profile strings unique surfaces excluded kept_source kept_source_entries mods',
        "modops.cht-todo.v1", sc.ctx.profile, sum(r["strings"] for r in rows), sum(r["unique"] for r in rows), dict(sorted(surfaces.items())),
        {"strings": sum(excluded.values()), "unique": len(excluded)}, {"strings": sum(kept_source.values()), "unique": len(kept_source)},
        [mkd('text count reason mods', t, kept_source[t], sub2(kept_where, t, "reason"), sorted(sub2(kept_where, t, "mods"))) for t in sorted(kept_source)],
        rows,
    )
STALE_RECEIPT = "modops-cht-stale.json"
STALE_ERRORS = []
def stale_plugins(profile_dir):
    if nisf(path := Path(profile_dir, STALE_RECEIPT)): return []
    try:
        return sorted({r["plugin"] for m in gd(read_json(path), "mods").values() for r in m.get("plugins",
            ()) if is_dict(r) and is_text(r.get("plugin"))}, key=str.casefold)
    except _E_AOV as exc:
        STALE_ERRORS.append('{}: {}: {}'.format(STALE_RECEIPT, type(exc).__name__, exc))
        return []
def stale_english_counts(sc, plugins, *, english_words=()):
    wanted = {n.casefold(): n for n in plugins}
    keys = _QT8
    rows = {n: dict.fromkeys(keys, 0) for n in wanted.values()}
    kept = []
    left = []
    other = []
    def add(name, key, items, item):
        rows[name][key] += 1
        items.append(item)
    for k, cm in sc.plugin_classes.items():
        if k in wanted: rows[wanted[k]]["total"], rows[wanted[k]]["CHT"] = sum(cm.values()), g0(cm, "CHT")
    for k, items in sc.plugin_nonprose.items():
        if k in wanted:
            for it in items:
                if veq(it, "class", "ID"): add(wanted[k], "identifiers", kept, {**it, "reason": "editor-style identifier (technical id, not prose)"})
                else: add(wanted[k], "other", other, it)
    for gap in sc.gaps:
        if _in_plugin(gap) and (name := wanted.get(cfk(gap, "plugin"))) and vin(gap, "class", _QT7):
            it = {"plugin": name, **{k: gap[k] for k in _QT6}}
            if rsn := keep_source_reason(gap["text"], english_words=english_words): add(name, "kept", kept, {**it, "reason": rsn})
            else:
                add(name, "left", left, it)
                rows[name]["left_chs"] += veq(gap, "class", "CHS")
    totals = {k: sum(r[k] for r in rows.values()) for k in keys}
    totals["english_after"] = totals["left"] + totals["kept"] + totals["identifiers"]
    return mkd('plugins totals kept left other', dict(sorted(rows.items(), key=lambda kv: kv[0].casefold())), totals, kept, left, other)
def _scan_with_prior_fill(ctx, hand_path):
    src_scan = scan_profile(ctx)
    merged, harvested = prior_dictionary(src_scan, hand := load_dictionary(hand_path))
    src_scan.validated_targets = targets = _validated_installed_fill_targets(src_scan, {**_id_exact_entries(merged), **_usable_fill_dictionary(src_scan, merged)[0]})
    if nany(targets.values()): return src_scan, hand, harvested, merged
    sc = scan_profile(ctx, validated_targets=targets, prior=src_scan)
    sc.rejected, sc.rejected_gaps = src_scan.rejected, src_scan.rejected_gaps
    return sc, hand, harvested, merged
@owner_terms.one_stat_per_run()
def stale_report(ctx, dictionary_path=None,
        plugins=None): return stale_english_counts(_scan_with_prior_fill(ctx, Path(dictionary_path) if dictionary_path else (p if (p := pf(ctx,
                'modops-translate-dictionary.json')).is_file() else ROOT / "config/cht-dictionary.json"))[0], stale_plugins(
                        ctx.profile_dir) if plugins is None else plugins)
def cht_pipeline_inputs(ctx, dictionary_path=None, scan=None, *, excluded_texts=()):
    sc = scan if scan is not None else _init_scan(ctx)[0]
    game = ga(ctx, "game")
    mo2, font_rels = ga(ctx, "mo2"), (_SMF_FONT_INI, _VBT_INI, _DRP_INI, *(r for _, r, _ in _CHT_FONT_TARGETS),
        "Interface/ImGuiIcons/Fonts/" + _CHT_SKSE_FONT, "Interface/ImGuiIcons/Fonts/OFL.txt")
    junk_rels = tuple(f"Interface/JunkIt/{n}" for n in (_CHT_FULL_CJK_FONT, "LICENSE.md", "OFL.txt", "ResourceHanRounded-OFL.txt"))
    font_paths = ({p for m in sc.enabled if m != FILL_MOD for r in (font_rels + (junk_rels if m.startswith("Junk It ") else ())) if (p := Path(mo2, "mods", m,
        r)).is_file()} | {p for r in font_rels if isf(p := Path(mo2, "overwrite", r))}) if mo2 is not None else set()
    paths = {it["path"] for it in sc.visible.values()} | {c["path"] for ch in plugin_copies(sc).values() for c in ch} | font_paths | {
        Path(dictionary_path) if dictionary_path else ROOT / "config/cht-dictionary.json", owner_terms.DEFAULT_PATH, JAPANESE_SOURCE_PATH, TAIWAN_UNIFY_PATH, FORCED_WORDS_PATH, PEX_NOTIFICATIONS_PATH, SKSE_UI_CONFIG_PATH,
        *(Path(__file__).with_name(f"modops_{n}.py") for n in _QT5),
        *(ROOT / f"config/cht-{n}.json" for n in _QT4),
        *(p for p in ((Path(game, 'Data/Skyrim - Interface.bsa'), Path(game, "Skyrim.ccc")) if game else ()) if isf(p)),}
    # Only CHT suppliers: a grass or mesh-only mod moving in modlist.txt must not invalidate the fill.
    root = Path(mo2 or "", "mods")
    owners = {m for ch in sc.providers.values() for m, _ in ch}
    owners |= {p.relative_to(root).parts[0] for p in paths if p.is_relative_to(root)}
    supplies = lambda m: m in owners or any(any((root / m).glob(g)) for g in _QT3)
    return mkd('language enabled_low_first active_plugins load_order runtime files resources excluded_texts',
        "english", [m for m in sc.enabled if supplies(m)], suniq(active_plugins(ctx.profile_dir)), list(getattr(sc, "load_order", ())), sc.runtime,
        {str(p): (hash_file(p) if isf(p) else None) for p in sorted(paths)},
        {rel: [{"mod": m, "source": str(s), "sha256": hash_file(s) if isinstance(s, Path) else sha256_bytes(s.read_bytes())} for m, s in ch] for rel,
                ch in sorted(sc.providers.items())},
        suniq(excluded_texts),
    )
@owner_terms.one_stat_per_run()
def cht_pipeline(ctx, out_dir, dictionary_path=None, *, excluded_texts=()):
    out_dir, hand_path = Path(out_dir), (Path(dictionary_path) if dictionary_path else ROOT / "config/cht-dictionary.json")
    mkdirs(out_dir)
    sc, hand, harvested, merged = _scan_with_prior_fill(ctx, hand_path)
    fits, excluded_texts = fit_table(sc), tuple(suniq(excluded_texts))
    inputs = cht_pipeline_inputs(ctx, hand_path, sc, excluded_texts=excluded_texts)
    fill = build_cht_fill(ctx, merged, out_dir / "fill" / FILL_NAME, scan=sc)
    after = scan_profile(
        ctx,
        extra=[(Path(f["path"]).name, f["path"]) for f in fill["files"]],
        extra_resources=[(f["relative"], f["path"]) for f in fill["resource_files"]],
        validated_targets=fill["validated_targets"],
        prior=sc,
    )
    before = sc.report["overall"]
    now = after.report["overall"]
    todo = cht_todo(after, dictionary=merged, excluded_texts=excluded_texts)
    english = desc_ini_report(after.winners, limit=None)["samples"]
    todo["rejected"] = [*rejected_rows(sc), *(mkd('text count class mod reason context',
        r["text"], 1, "EN", r["mod"], "description row is still English",
        mkd('surface plugin formid record subrecord', "desc_ini", r["file"], "-", "DESC", "INI"),
    ) for r in english)]
    ck = _QT2
    summary = mkd('schema profile fingerprint inputs dictionary identifiers fill coverage japanese_source todo fit',
        "modops.cht-fill.v1", ctx.profile, sha256_json(inputs), inputs,
        mkd('hand harvested merged conflicts sources rejected_entries rejected_count',
            len(hand), vl(harvested, "entries"), len(merged), vl(harvested, "conflicts"), harvested["sources"], fill["rejected_entries"][:50],
            vl(fill, "rejected_entries"),
        ),
        {"skipped": before["ID"], "en_with_identifiers": before["EN"] + before["ID"], "en_without_identifiers": before["EN"]},
        {**{k: fill[k] for k in _QT1}, "load_order": "load the whole fill mod and its plugins last"},
        {"before": {k: before[k] for k in ck}, "after": {k: now[k] for k in ck}},
        {"before": sub2(sc.report, "japanese_source", "count"), "after": sub2(after.report, "japanese_source", "count"),
                "mods_after": sub2(after.report, "japanese_source", "mods")},
        mkd('strings unique mods rejected', todo["strings"], todo["unique"], vl(todo, "mods"), vl(todo, "rejected")),
        mkd('rows match stale unknown', len(fits), sum(veq(r, "fit", "MATCH") for r in fits), sum(veq(r, "fit", "STALE") for r in fits),
                sum(veq(r, "fit", "UNKNOWN") for r in fits)),
    )
    del STALE_ERRORS[:]
    stale = stale_plugins(ctx.profile_dir)
    if STALE_ERRORS: summary["stale_cht_error"] = list(STALE_ERRORS)
    if stale:
        cnts = stale_english_counts(after, stale)
        summary["stale_cht"] = mkd('plugins totals kept left', cnts["plugins"], cnts["totals"], cnts["kept"], cnts["left"][:200])
    for name, payload in (("cht-fit.json", fits), ("cht-dictionary-harvested.json", {"schema": "modops.cht-dictionary.v1", **harvested}), ("cht-fill-summary.json", summary), ("cht-todo.json", todo)):
        write_json(out_dir / name, payload, sort_keys=False)
    summary["scan_after"] = after
    return summary
def render_markdown(report, mod_limit=None):
    o = report["overall"]
    pct = lambda v: "n/a" if v is None else '{:.2f}%'.format(v)
    row = lambda *cols: "| " + " | ".join(map(str, cols)) + " |"
    cnts = ig("CHT", "CHS", "EN", "ID", "OTHER")
    lines = [
        "# Traditional Chinese coverage", "",
        f"Profile `{report['profile']}`: {report['plugins_scanned']} plugins scanned, **{pct(o['percent_cht'])} CHT** "
        f"({o['CHT']} CHT, {o['CHS']} CHS, {o['EN']} EN, {o['ID']} editor-style identifiers skipped, {o['OTHER']} other, "
        f"{o['JA']} Japanese source (kana, never counted as CHT), {o['overridden']} overridden by a later plugin, "
        f"{o['unresolved']} unresolved string IDs). Untranslated = EN + CHS = **{o['untranslated']}**. Read-only; plugins are never edited.",
        "", "## By surface", "", "| Surface | CHT | CHS | EN | ID | OTHER | Unresolved | % CHT |", "|---|---:|---:|---:|---:|---:|---:|---:|",
        *(row(n, *cnts(c), c["unresolved"], pct(c["percent_cht"])) for n, c in sorted(vit(report, "surfaces"))),
        "", "## Mods by untranslated strings", "",
        "| Mod | Untranslated | CHT | CHS | EN | ID | OTHER | % CHT | Plugins |", "|---|---:|---:|---:|---:|---:|---:|---:|---|",
        *(row(m["mod"], m["untranslated"], *cnts(m["totals"]), pct(m["percent_cht"]), jc(m["plugins"])) for m in report["mods"][:mod_limit]),
        "", "## First untranslated samples", "",
    ]
    for m in report["mods"]:
        if not m["untranslated"]: break
        lines.extend([
            '### {} ({})'.format(m['mod'], m['untranslated']),
            *(f"- `{s['plugin']}` {s['formid']} {s['record']}.{s['subrecord']}: "
              f"{s['text'].replace('|', '\\|').replace(chr(10), ' ')}" for s in m["samples"][:5]),
            "",
        ])
    lines.extend([
        "## Interface translation files", "", "| File | English from | Chinese from | Keys | Missing in Chinese |", "|---|---|---|---:|---:|",
        *(row(t["file"], t["english_provider"], t["chinese_provider"] or "-", t["keys"],
              "-" if vno(t, "missing_in_chinese") else t["missing_in_chinese"]) for t in report["translation_files"]),
        "", "## MCM config.json", "", "| File | Provider | Strings | CJK | `$key` references |", "|---|---|---:|---:|---:|",
        *(row(e["file"], e["provider"], e["strings"], e["cjk"], e["keyed"]) for e in report["mcm_configs"]),
        *(["", "## Active plugins with no file found", "", *(f"- {n}" for n in report["active_plugins_not_found"])]
          if report["active_plugins_not_found"] else []),
        *(["", "## Problems", "", *('- {}: {}'.format(mod, p) for mod, p in probs)]
          if (probs := [(m["mod"], p) for m in report["mods"] for p in m["problems"]]) else []),
    ])
    return jn(lines) + "\n"
def write_report(report, out_dir):
    mkdirs(out_dir := Path(out_dir))
    jp = out_dir / "modops-translate.json"
    mp = out_dir / "modops-translate.md"
    write_json(jp, report, sort_keys=False)
    wtext(mp, render_markdown(report))
    return jp, mp
def run(args, out_dir=None):
    import modops
    if nisd((ctx := modops.Context(args)).profile_dir): raise modops.ModopsError("MO2 profile does not exist")
    o, (_, md_path) = (report := build_report(ctx))["overall"], write_report(report, out_dir or ctx.profile_dir)
    print('[translate] {} plugins: {}% CHT, {} untranslated (EN {}, CHS {}); {}'.format(report['plugins_scanned'], o['percent_cht'], o['untranslated'],
            o['EN'], o['CHS'], md_path))
    return 0
def main(argv=None):
    import argparse, modops
    parser = argparse.ArgumentParser(description=__doc__)
    for name in _QT0: parser.add_argument(f"--{name}", default=None)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--stale-report", action="store_true")
    args = parser.parse_args(argv)
    if args.stale_report:
        rep = stale_report(modops.Context(args), args.dictionary)
        if args.out: write_json(Path(args.out, "stale-english.json"), rep, sort_keys=False)
        t = rep["totals"]
        print('[translate] stale plugins: {} strings, {} CHT, {} English after the fill ({} kept source, {} identifiers, {} left: {} EN, '
            '{} CHS)'.format(t['total'], t['CHT'], t['english_after'], t['kept'], t['identifiers'], t['left'], t['left'] - t['left_chs'], t['left_chs']))
        return 0
    code = run(args, out_dir=args.out)
    if args.fill_dir:
        c = (s := cht_pipeline(modops.Context(args), args.fill_dir, args.dictionary))["coverage"]
        print('[translate] fill: {} strings in {} records, {} plugin(s); CHT {}% -> {}%; {} unique texts left for a translator'.format(sub2(s, 'fill',
                'strings'), sub2(s, 'fill', 'records'), len(sub2(s, 'fill', 'files')), sub2(c, 'before', 'percent_cht'), sub2(c, 'after',
                        'percent_cht'), sub2(s, 'todo', 'unique')))
    return code
def skypatcher_fullname_rows(sc):
    if ga(ctx := ga(sc, "ctx"), "mo2") is None or not (en := getattr(sc, "enabled", ())): return []
    from modops_vfs_engine import SP_FULLNAME, _ce_won, sp_english
    md = m2(ctx, "mods")
    ow = m2(ctx, "overwrite")
    out = []
    for rel, src in _ce_won(md, en, "SKSE/Plugins/SkyPatcher/**/*.ini", overwrite_dir=ow).items():
        mod = src.relative_to(md).parts[0] if src.is_relative_to(md) else "(overwrite)"
        with suppress(OSError):
            for ln in src.read_bytes().decode("utf-8-sig", "replace").splitlines():
                if ln.lstrip().startswith(_QT1059): continue
                for m in SP_FULLNAME.finditer(ln.split("//", 1)[0].split(";", 1)[0]):
                    if sp_english(m[1]):
                        out.append(mkd('class text mod surface record subrecord plugin formid n strings',
                            "EN", m[1], mod, "skypatcher", "SP", "fullName", rel, "-", 0, None,
                        ))
    return out
def strip_skypatcher_english_names(mods_dir, enabled_mods, out_dir, *, dictionary=None):
    from modops_vfs_engine import SP_FULLNAME, _ce_won, sp_english
    out_dir, rows, written = Path(out_dir), [], set()
    def sub(m):
        if not sp_english(name := m[1]): return m[0]
        if dictionary and (hit := _translation_for(name, dictionary, "plugin")) and nrx(_QR161, hit):
            return m[0][:m.start(1) - m.start(0)] + hit + m[0][m.end(1) - m.start(0):]
        return ""
    for rel, src in _ce_won(mods_dir, [m for m in enabled_mods if cfne(m, ncf(out_dir))], "SKSE/Plugins/SkyPatcher/**/*.ini").items():
        dst = out_dir.joinpath(*src.parts[-len(Path(rel).parts):])
        kept = []
        n = 0
        for ln in dec_r(src.read_bytes()).split("\n"):
            if (new := ln if ln.lstrip().startswith(_QT113) else SP_FULLNAME.sub(sub, ln)) != ln:
                n += 1
                if not new.strip() or ":" not in new.partition("=")[2]: continue  # no directive left
            kept.append(new)
        if n:
            data = jn(kept).encode()
            if nisf(dst) or dst.read_bytes() != data: arb_p(dst, data)
            written.add(relp(dst, out_dir).casefold())
            rows.append({"rel": rel, "lines": n})
    for old in sorted((out_dir / "SKSE/Plugins/SkyPatcher").rglob("*.ini")):  # source gone, disabled or clean: drop the stale overlay copy
        if cfnin(relp(old, out_dir), written): old.unlink()
    return rows
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
