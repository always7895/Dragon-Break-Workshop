"""Traditional Chinese coverage, dictionary harvest and text fill for the whole modlist (stdlib only)."""
from contextlib import suppress
import configparser, fnmatch, hashlib, html, json, marshal, math, re, struct, sys, time, unicodedata, zlib
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
import modops_archive_refs as _archives
from modops_conflicts import PluginError, effective_load_order, iter_records, iter_subrecords, read_tes4
from modops_contracts_leaf import KANA as _KANA, TAG as _TAG, has_hangul
from modops_decision_engine import tes4_bytes as _tes4_bytes
from modops_lstring import (_body as _record_body, _child, _sub_bytes as _encode_sub, build_table as _build_strings_table, encode_entry as _encode_strings_entry, string_spans as _lstring_spans, table_kind as strings_kind)
from modops_vfs_engine import PEX_MAGIC as _PEX_MAGIC, _lz4_decode, _u32, open_plugin as _open_plugin, pex_string_table as _pex_string_table
import modops_owner_terms as owner_terms, modops_s2twp as s2twp
from modops_shared import _err, active_plugins_list, atomic_replace_bytes, hash_file, read_json, read_json_or, sha256_bytes, sha256_json, write_json
CLASSES, SAMPLE_LIMIT, GAME_LABEL, SCHEMA = ("CHT", "CHS", "EN", "OTHER", "ID", "JA"), 20, "(game Data)", "modops.translate.v1"
_PARSE_ERRORS = (ValueError, struct.error, zlib.error)  # PluginError, UnicodeError and JSON errors are ValueErrors
_READ_ERRORS = (OSError, *_PARSE_ERRORS)
ROOT = Path(__file__).resolve().parents[1]
RECORD_SUBRECORDS = {**dict.fromkeys(("CELL", "WRLD", "LCTN", "DIAL", "REFR", "CONT", "DOOR", "FURN", "SLGM", "LIGH", "TREE", "EXPL", "HAZD", "ENCH", "TACT", "PROJ", "HDPT", "EYES"), ("FULL",)),
    **dict.fromkeys(("WEAP", "ARMO", "MISC", "ALCH", "INGR", "SPEL", "KEYM", "AMMO", "SCRL", "SHOU", "AVIF", "RACE", "CLAS", "APPA"), ("FULL", "DESC")),
    "BOOK": ("FULL", "DESC", "CNAM"), "MGEF": ("FULL", "DESC", "DNAM"), "QUST": ("FULL", "DESC", "NNAM", "CNAM"), "PERK": ("FULL", "DESC", "EPF2"), "FACT": ("FULL", "MNAM", "FNAM"),
    "NPC_": ("FULL", "SHRT"), "INFO": ("NAM1", "RNAM"), "MESG": ("FULL", "DESC", "ITXT"), "ACTI": ("FULL", "RNAM"), "FLOR": ("FULL", "RNAM"), "WOOP": ("FULL", "TNAM"),
    "LSCR": ("DESC",), "REGN": ("RDMP",), "BPTD": ("BPTN",), "GMST": ("DATA",),
}
_SUBS = {k.encode(): frozenset(s.encode() for s in v) for k, v in RECORD_SUBRECORDS.items()}
_SUBS[b"QUST"] |= {b"VMAD"}
# shortcut: PERK stays out because a localized EPFT=7 EPFD lstring would be inlined as garbage; audit EPFD before adding it.
_LOCALIZED_TEXT_LAYOUTS = {b"MGEF": frozenset((b"FULL", b"DESC", b"DNAM")), b"ACTI": frozenset((b"FULL", b"RNAM")), b"FLOR": frozenset((b"FULL", b"RNAM")), b"NPC_": frozenset((b"FULL", b"SHRT")), **{k.encode(): _SUBS[k.encode()] for k in ("RACE", "ENCH", "FACT", "CLAS", "LSCR", "REGN", "BPTD", "TACT", "PROJ", "APPA", "HDPT", "EYES")}}
_TOP_GROUPS = frozenset(_SUBS) - {b"INFO", b"REFR"}
_ASSET_TEXT = re.compile(rb"\A[\$A-Za-z0-9_./\\-]+\.(?:dds|nif|wav|fuz|hkx|swf|pex|txt|esp|esm|esl)\Z|\A(?:textures|meshes|sound|music|interface|scripts|strings|shaders|video|grass|lodsettings|menus|data|skyrim)[/\\][A-Za-z0-9_./\\-]+\Z|\A[A-Za-z]:\\[^\r\n]+\Z|\A[\s0-9.+-]*\Z", re.I)
_GMST_INTERNAL = frozenset((b"svdsgmanual", b"svdsgplate", b"sparticlearrayattachexcludelist", b"sgfwlive", b"sactiveminedescription"))
def _gmst_text(edid, payload, localized, *, allow_asset=False):
    return edid[:1] in (b"s", b"S") and edid.lower() not in _GMST_INTERNAL and (allow_asset or (localized and len(payload) == 4) or not _ASSET_TEXT.search(_cstr(payload)))
def _known_traditional_characters():
    ent = d.get("entries") if isinstance(d := read_json_or(ROOT / "config/cht-dictionary.json", {}), dict) else None
    return frozenset(c for v in ent.values() if isinstance(v, str) for c in v) if isinstance(ent, dict) else frozenset()
_KNOWN_HAN = _known_traditional_characters()
SIMPLIFIED_ONLY, _GBK_ST = frozenset(s2twp.simplified_only_characters() - _KNOWN_HAN - {"肴"} | set("丝别剧焕荚软马")), frozenset(s2twp._tables()["st_characters"])
_SOURCE_SIMPLIFIED_HINTS, _ASCII_ALPHA, _CJK_RE = frozenset("万筑"), re.compile("[A-Za-z]"), re.compile("[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff\U00020000-\U0002a6df]")  # _CJK_RE: the _is_cjk ranges
_CJK_SEQ, _cjk_str = re.compile(_CJK_RE.pattern + "+"), (lambda t: "".join(_CJK_SEQ.findall(t)))
JA_PLUGIN_MIN_KANA, JA_PLUGIN_SHARE = 5, 0.2
_IDENT_CHARS = re.compile(r"[A-Za-z0-9_.:\-]+")
_CAMEL_OR_DIGIT = re.compile(r"[a-z][A-Z]|[A-Za-z][0-9]|[0-9][A-Za-z]")
# Player-visible item names an author left as CamelCase; other record types and zz-style prefixes stay internal IDs.
_CAMEL_NAME, _CAMEL_NAME_RECORDS = re.compile(r"[A-Z][A-Za-z]*[a-z][A-Z][A-Za-z]*"), frozenset(("CONT", "DOOR", "FURN", "MISC", "WEAP"))
_TRANSLATION_FILE = re.compile(r"^interface/(?:translations/)?([^/]+)_(english|chinese)\.txt$")
_TRANSLATION_KEY = re.compile(r"^\$[A-Za-z_](?:[\x20-\x7a\x7c\x7e]|\{(?:\$[A-Za-z_][A-Za-z0-9_]*|[0-9]+)?\})*$")
@lru_cache(maxsize=8192)
def _stem(name): return Path(name).stem  # plugin names repeat once per text row
def is_translation_key(text): return isinstance(text, str) and bool(_TRANSLATION_KEY.match(text.strip()))
def _low(plugin): return plugin["name"].casefold()
def _ids(plugin): return plugin["record"]["records"]
def _cstr(raw): return raw.split(b"\0", 1)[0]
def _bom(data): return b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
def _gap_key(g): return g["origin"], g["object_id"], g["subrecord"], g["n"]
def _in_plugin(g): return g["surface"] in ("plugin_text", "vmad")
def _strings_rel(plugin, kind): return f"strings/{_stem(plugin)}_english.{kind}".casefold()
def _original(sc, *rels): return next((it for rel in rels for it in reversed(sc.providers.get(rel, ())) if it[0] != FILL_MOD), None)  # winning (mod, file) below the fill
def _is_cjk(ch): return 0x4E00 <= (c := ord(ch)) <= 0x9FFF or 0x3400 <= c <= 0x4DBF or 0xF900 <= c <= 0xFAFF or 0x20000 <= c <= 0x2A6DF
def _s2twp_output(text):
    if not _CJK_RE.search(text): return text
    out, pos = [], 0
    for m in _TAG.finditer(text):
        out.extend((s2twp.convert(text[pos:m.start()]), m.group(0)))
        pos = m.end()
    return "".join([*out, s2twp.convert(text[pos:])])
FORCED_WORDS_PATH, TAIWAN_UNIFY_PATH, PEX_NOTIFICATIONS_PATH, SKSE_UI_CONFIG_PATH = ROOT / "config/cht-forced-words.json", ROOT / "config/cht-taiwan-unify.json", ROOT / "config/cht-pex-notifications.json", ROOT / "config/cht-skse-ui.json"
_RESOURCE_SURFACES = ("translation_txt", "localized_strings", "mcm_config", "skse_ui", "tween_json", "pex_notifications")
_UI_SURFACES, _CFG_CACHE = frozenset(("translation_txt", "mcm_config", "vmad", "skse_ui", "tween_json")), {}
def _config(path, build):
    if (key := owner_terms.file_stamp(path)) not in _CFG_CACHE: _CFG_CACHE[key] = build((read_json_or(path, {}) or {}) if key[1] is not None else {})
    return _CFG_CACHE[key]
def _unify_rules(d):
    protect, common, owner, ui = list(d.get("protect", ())), dict(d.get("common_pairs", {})), dict(d.get("owner_pairs", {})), dict(d.get("ui_only_pairs", {}))
    all_pairs = {**common, **owner, **ui}
    if bad := [(k, v) for v in all_pairs.values() if v not in protect for k in all_pairs if k in v]: raise ValueError(f"{TAIWAN_UNIFY_PATH.name}: replacement contains a source term: {bad[:3]}")
    keep = "|".join([_TAG.pattern, r"\[pagebreak\]", *map(re.escape, sorted(protect, key=len, reverse=True))])
    def rx(pairs): return (re.compile(f"(?P<keep>{keep})|" + "|".join(map(re.escape, sorted(pairs, key=len, reverse=True)))) if pairs else None), pairs
    tables, prot_rx = {(u, o): rx({**common, **(owner if o else {}), **(ui if u else {})}) for u in (False, True) for o in (False, True)}, re.compile("|".join(map(re.escape, sorted(protect, key=len, reverse=True)))) if protect else None
    return str.maketrans({"\ufeff": "", **d.get("glyph_normalize", {})}), tables, prot_rx, {}, d.get("ui_key_overrides", {})
def _unify(): return _config(TAIWAN_UNIFY_PATH, _unify_rules)
def _ui_override(rel, key, official=None):
    """Reviewed text of one (file, key), else the Chinese text the game ships for it, else None."""
    return _unify()[4].get(rel.rsplit("/", 1)[-1].casefold(), {}).get(key) or (official or {}).get(key)
def _official_ui(rel, game, cache=None):
    """{key: text} of the Chinese menu file in the game archive, for the English file of the same name."""
    if not game or rel.casefold() != "interface/translate_english.txt" or not (bsa := Path(game) / "Data" / "Skyrim - Interface.bsa").is_file(): return {}
    if ("ui", str(bsa)) not in (cache := {} if cache is None else cache):
        try: rows = _parse_translation_txt_data(_bsa_resources(bsa)["interface/translate_chinese.txt"].read_bytes())
        except (KeyError, *_READ_ERRORS): rows = {}
        cache["ui", str(bsa)] = {k: taiwan_unify(v, surface="translation_txt") for k, v in rows.items() if _clean_cht(v)}
    return cache["ui", str(bsa)]
def _translate_outside_tags(text, glyph):
    if "<" not in text: return text.translate(glyph)
    out, pos = [], 0
    for m in _TAG.finditer(text):
        out.extend((text[pos:m.start()].translate(glyph), m.group(0)))
        pos = m.end()
    return "".join([*out, text[pos:].translate(glyph)])
def taiwan_unify(text, *, surface="plugin", include_owner=True, cfg=None):  # cfg: a hot loop's one snapshot of the rules (no stat per text)
    if not isinstance(text, str) or not _CJK_RE.search(text): return text
    glyph, tables, _, memo, _ = cfg or _unify()
    if (hit := memo.get(key := (text, surface in _UI_SURFACES, bool(include_owner)))) is not None: return hit  # one result per text and rules version
    (rx, pairs), text = tables[key[1:]], _translate_outside_tags(text, glyph)
    seen = {text}
    while rx and (nxt := rx.sub(lambda m: m.group() if m.group("keep") is not None else pairs[m.group()], text)) != text and nxt not in seen and len(seen) < 64: seen.add(text := nxt)
    if len(memo) < 1 << 20: memo[key] = text  # shortcut: bounded to about a million texts; a larger catalogue just recomputes the rest
    return text
def strip_unify_protected(text):
    if not isinstance(text, str) or not _CJK_RE.search(text): return text
    rx = _unify()[2]
    return rx.sub("\0", text) if rx else text
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")  # the dictionary keeps {mail} in place of an address
_COMP_IMG, _COMP_FONT = re.compile(r"(<img\b[^>]*>)(.+)"), re.compile(r"(<font\b[^>]*>)(.+)(</font>)", re.I)
_COMP_WRAP, _COMP_DUR = re.compile(r"([\[\(])([^\[\]\(\)]+)([\]\)])"), re.compile(r"^(\{[0-9]+\}|%[0-9.]*[dfs]|\d+(?:\.\d+)?)\s+(seconds?|minutes?|hours?|days?)$", re.I)
_COMP_PREFIX = ((re.compile(r"^Spell Tome:\s*(.+)$"), "法術書：{}", False), (re.compile(r"^Recipe:\s*(.+)$"), "配方：{}", False), (re.compile(r"^Scroll of\s+(.+)$"), "{}卷軸", False),
    (re.compile(r"^Staff of\s+(.+)$"), "{}法杖", False), (re.compile(r"^Potion of\s+(.+)$"), "{}藥水", False), (re.compile(r"^Draught of\s+(.+)$"), "濃縮{}藥水", False),
    (re.compile(r"^Philter of\s+(.+)$"), "精煉{}藥水", False), (re.compile(r"^Elixir of\s+(.+)$"), "極致{}藥水", False), (re.compile(r"^Poison of\s+(.+)$"), "{}毒藥", False),
    (re.compile(r"^Key to (?:the )?(.+)$"), "{}鑰匙", False), (re.compile(r"^(.+?)\s+Key$"), "{}鑰匙", True), (re.compile(r"^(?:Conjure|Summon)\s+(.+)$"), "召喚{}", False))
_COMP_POSS = re.compile(r"^(.+?)'s\s+(Key|Journal|Diary|Note|Letter|House|Room)$")
_COMP_POSS_ZH = {"Key": "鑰匙", "Journal": "日記", "Diary": "日記", "Note": "便條", "Letter": "信件", "House": "家", "Room": "房間"}
_COMP_ENCH = re.compile(r"^(.+?)\s+of\s+(Minor|Major|Extreme|Eminent|Peerless)?\s*(.+)$")
_COMP_NON_EQUIP = frozenset("font page line text menu button option mode color size scale style title label tab bar slot panel list group key".split())
_COMP_NON_EQUIP_ZH = ("字型", "按鈕", "選項", "分頁", "設定", "列表", "欄位", "面板", "樣式", "顏色", "尺寸")
_COMP_TIER_ZH = {"": "", "Minor": "次級", "Major": "高階", "Extreme": "極致", "Eminent": "卓越", "Peerless": "無雙"}
_COMP_DUR_ZH = {"second": "秒", "seconds": "秒", "minute": "分鐘", "minutes": "分鐘", "hour": "小時", "hours": "小時", "day": "天", "days": "天"}
_CI_DICT_CACHE: dict[tuple, dict[str, tuple[str, str]]] = {}
def _ci_lookup(text, dictionary):
    if text in dictionary: return dictionary[text]
    if not (len(text.split()) >= 2 or (text.isupper() and len(text) >= 4 and not keep_source_text(text))): return None
    tok = dictionary._cache_token if isinstance(dictionary, _CachedDict) else None
    ckey = ("tok", tok) if tok is not None else ("id", id(dictionary), len(dictionary))
    if (cmap := _CI_DICT_CACHE.get(ckey)) is None:
        if len(_CI_DICT_CACHE) >= 8: _CI_DICT_CACHE.clear()
        cmap = _CI_DICT_CACHE[ckey] = {k.casefold(): (k, v) for k, v in dictionary.items() if isinstance(k, str) and isinstance(v, str)}
    if (pair := cmap.get(text.casefold())) is not None and dictionary.get(pair[0]) == pair[1]: return pair[1]
    return next((v for k, v in dictionary.items() if isinstance(k, str) and isinstance(v, str) and k.casefold() == text.casefold()), None) if tok is None else None
def _compose_translation(text, dictionary, surface, *, _depth=0):
    if _depth > 1 or not dictionary or not isinstance(text, str) or len(text) > 160 or "\n" in text or "\r" in text or _KANA.search(text) or is_mojibake_text(text): return None
    def finish(cand):
        if not (isinstance(cand, str) and cand and cand != text and _clean_cht(cand) and _placeholders(text) == _placeholders(cand)): return None
        uni = taiwan_unify(cand, surface=surface)
        return uni if batch_problems(text, uni) is None else None
    def sub(part): return _ci_lookup(part, dictionary) or _compose_translation(part, dictionary, surface, _depth=_depth + 1)
    pre, post = _edge_ws(text)
    core = text.strip()
    if not core: return None
    if (pre or post) and (hit := _ci_lookup(core, dictionary)): return finish(pre + hit + post)
    if len(core) >= 3 and core[0] == '"' and core[-1] == '"' and core.count('"') == 2 and (hit := sub(core[1:-1])): return finish(f'{pre}"{hit}"{post}')
    if (m := _COMP_IMG.fullmatch(core)) and (hit := sub(m[2])): return finish(pre + m[1] + hit + post)
    if (m := _COMP_FONT.fullmatch(core)) and (hit := sub(m[2])): return finish(pre + m[1] + hit + m[3] + post)
    if (m := _COMP_WRAP.fullmatch(core)) and not keep_source_text(core) and ((m[1], m[3]) in (("[", "]"), ("(", ")"))) and (hit := sub(m[2])):
        return finish(pre + (f"[{hit}]" if m[1] == "[" else f"（{hit}）") + post)
    if (hit := _ci_lookup(core, dictionary)): return finish(pre + hit + post)
    if m := _COMP_DUR.fullmatch(core): return finish(f"{pre}{m[1]} {_COMP_DUR_ZH[m[2].casefold()]}{post}")
    is_ui = surface in _UI_SURFACES
    for rx, tmpl, non_ui in _COMP_PREFIX:
        if (not non_ui or not is_ui) and (m := rx.fullmatch(core)) and (hit := _ci_lookup(m[1], dictionary)): return finish(pre + tmpl.format(hit) + post)
    if (m := _COMP_POSS.fullmatch(core)) and (hit := _ci_lookup(m[1], dictionary)): return finish(f"{pre}{hit}的{_COMP_POSS_ZH[m[2]]}{post}")
    if not is_ui and (m := _COMP_ENCH.fullmatch(core)) and m[1].casefold() not in _COMP_NON_EQUIP and (b := _ci_lookup(m[1], dictionary)) and not b.endswith(_COMP_NON_EQUIP_ZH) and (e := _ci_lookup(m[3], dictionary)):
        return finish(f"{pre}{_COMP_TIER_ZH[m[2] or '']}{e}之{b}{post}")
    for sep, zsep in ((": ", "："), (" - ", " - "), (" / ", " / ")):
        if sep in core and len(parts := core.split(sep)) == 2 and (a := _ci_lookup(parts[0], dictionary)) and (b := _ci_lookup(parts[1], dictionary)):
            return finish(f"{pre}{a}{zsep}{b}{post}")
    return None
def _translation_for(text, dictionary, surface=None):
    # surface=None keeps the raw s2twp/dictionary expectation that target-pair verification relies on.
    if not isinstance(text, str) or _KANA.search(text): return None
    if "@" in text and text not in dictionary and len(mail := _EMAIL.findall(text)) == 1:
        hit = _translation_for(_EMAIL.sub("{mail}", text), dictionary, surface)
        return hit.replace("{mail}", mail[0]) if hit else None
    src = classify_source(text)
    if text in dictionary and (src in ("EN", "CHS") or _is_accented_latin(text)): return dictionary[text] if surface is None else taiwan_unify(dictionary[text], surface=surface)
    if surface is not None and (rep := repair_mojibake_text(text)) != text and not is_mojibake_text(rep):
        if rep in dictionary and (classify_source(rep) in ("EN", "CHS") or _is_accented_latin(rep)): return taiwan_unify(dictionary[rep], surface=surface)
        return taiwan_unify(_s2twp_output(rep) if classify_source(rep) == "CHS" else rep, surface=surface)
    if is_mojibake_text(text): return None
    if surface is not None and dictionary and src == "EN" and (comp := _compose_translation(text, dictionary, surface)) is not None: return comp
    base = _s2twp_output(text) if src == "CHS" else text
    conv = base if surface is None else taiwan_unify(base, surface=surface)
    return conv if conv != text else None
def has_kana(text): return isinstance(text, str) and _KANA.search(_TAG.sub(" ", text)) is not None
def _clean_cht(text): return isinstance(text, str) and classify(text) == "CHT" and not has_kana(text) and not is_mojibake_text(text)
def _verified_target_pair(source, target, dictionary, *, japanese=False, surface=None):
    if not (isinstance(source, str) and source != target and _clean_cht(target)): return False
    if japanese: return dictionary.get(source) == target
    if surface == "skse_ui" and _skse_ui()["values"].get(source) == target: return True
    if (surface in ("mcm_config", "skse_ui") or (surface == "plugin_text" and _CAMEL_NAME.fullmatch(source))) and classify_source(source) == "ID" and source in dictionary: return dictionary[source] == target or taiwan_unify(dictionary[source], surface=surface) == target
    src_eff = rep if (rep := repair_mojibake_text(source)) != source and not is_mojibake_text(rep) else source
    if classify_source(src_eff) == "CHT" and not has_kana(src_eff) and not is_mojibake_text(src_eff) and surface is not None: return taiwan_unify(src_eff, surface=surface) == target
    if classify_source(src_eff) not in ("EN", "CHS") and not _is_accented_latin(src_eff): return False
    return _translation_for(source, dictionary) == target or (surface is not None and _translation_for(source, dictionary, surface) == target)
def japanese_plugins(parsed):
    names = set()
    for p in parsed:
        if p.get("mod") != FILL_MOD:
            cjk = kana = 0
            for *_x, val in p["record"]["texts"]:
                if not isinstance(val, int):
                    txt = decode_text(val)
                    hk = has_kana(txt)
                    if hk or _CJK_RE.search(_TAG.sub(" ", txt)):
                        cjk += 1
                        kana += hk
            if kana >= JA_PLUGIN_MIN_KANA and kana >= JA_PLUGIN_SHARE * cjk: names.add(_low(p))
    return names
def is_japanese_source(text, *, japanese_plugin=False): return has_kana(text) or (japanese_plugin and _CJK_RE.search(_TAG.sub(" ", text)) is not None)
def _validated_pair(text, pair):
    return (isinstance(pair, tuple) and len(pair) == 2 and pair[1] == text and (pair[0] != pair[1] or classify_source(pair[0]) == "CHS") and isinstance(pair[0], str) and bool(pair[0]) and (classify_source(pair[0]) != "CHT" or is_japanese_source(pair[0], japanese_plugin=True) or is_mojibake_text(pair[0])) and _clean_cht(pair[1]))
def _owner_fold(text):
    for rule in owner_terms.load_rules():
        for old, new in rule.pairs: text = text.replace(old, new)
    return text
def _verified_owner_pair(source, target, dictionary, *, surface=None):
    if not (isinstance(source, str) and source != target and (classify_source(source) in ("EN", "CHS") or classify(source) == "CHT") and not has_kana(source) and _clean_cht(target)): return False
    exp = _translation_for(source, dictionary, surface) or (_translation_for(source, dictionary) if surface is not None else None) or (source if classify(source) == "CHT" and not is_mojibake_text(source) else None)
    if exp is None or not (pairs := [(o, n) for r in owner_terms.load_rules() for o, n in r.pairs]): return False
    by_old = {o: tuple(dict.fromkeys((o, *(n for oo, n in pairs if oo == o), _owner_fold(o)))) for o, _ in pairs}
    parts = re.split("(" + "|".join(map(re.escape, sorted(by_old, key=len, reverse=True))) + ")", exp)
    return bool(re.fullmatch("".join(("(?:" + "|".join(map(re.escape, by_old[p])) + ")" if p in by_old else re.escape(p)) for p in parts), target))
def scan_class(text, pair, *, japanese_plugin=False):
    if _validated_pair(text, pair): return classify(text)
    if is_japanese_source(text, japanese_plugin=japanese_plugin): return "JA"
    if (rep := repair_mojibake_text(text)) != text and not is_mojibake_text(rep): return classify_source(rep)
    return classify_source(text)
def _classify(text, *, source=False):
    st = _TAG.sub(" ", text) if source else text
    if str.isascii(text): return ("ID" if is_identifier(text) else "EN") if _ASCII_ALPHA.search(st if source else _TAG.sub(" ", text)) else "OTHER"  # same verdict as the loops below, without per-character work
    if cjk := set(_CJK_RE.findall(st)): return "CHS" if not cjk.isdisjoint(SIMPLIFIED_ONLY) or (source and not cjk.isdisjoint(_SOURCE_SIMPLIFIED_HINTS)) else "CHT"
    latin = accented = 0
    for ch in (st if source else _TAG.sub(" ", text)):
        if ch.isalpha():
            if (o := ord(ch)) < 128 or (source and 0x400 <= o <= 0x4FF): latin += 1
            elif 0xC0 <= o <= 0x24F: accented += 1
            else: return "OTHER"
    return ("ID" if is_identifier(text) else "EN") if latin > 4 * accented else "OTHER"  # short accented words (Café, Épée) stay OTHER
def classify(text): return _classify(text)
def classify_source(text): return _classify(text, source=True)
def is_identifier(text): return bool(_IDENT_CHARS.fullmatch(text)) and ("_" in text or bool(_CAMEL_OR_DIGIT.search(text)))
def _is_accented_latin(text):
    return (isinstance(text, str) and not is_identifier(text) and not _CJK_RE.search(text) and bool(al := [ord(c) for c in _TAG.sub(" ", text) if c.isalpha()]) and all(o < 128 or 0xC0 <= o <= 0x24F for o in al) and any(0xC0 <= o <= 0x24F for o in al))
_CP1252_PROSE = re.compile(rb"""(?:[\x00-\x7f]|[\x85\x91-\x97](?=[\x00-\x7f\x85\x8c\x91-\x97\x9c\xc0-\xff]|$)|\x99(?=[\x00-\x3f\x5b-\x60\x7b-\x7f\x85\x91-\x97\xa0\xbb]|$)|[\xa9\xae](?=[\x00-\x3f\x7f\x85\x91-\x97\xa0]|$)|\xa0(?=[\x00-\x7f\xc0-\xff]|$)|(?<![A-Za-z])\xab(?=[\x00-\x7f\xc0-\xff]|$)|\xbb(?=[\x00-\x40\x5b-\x60\x7b-\x7f\x85\x91-\x97\xa0]|$)|(?<=\d)\xb0(?=[\x00-\x7f]|$)|(?<=[A-Z])\xb4(?=[A-Za-z])|(?<=[A-Z]S)\xb4(?=[^A-Za-z]|$)|(?<=[ \t\r\n]\xb4N)\xb4(?=[ \t\r\n])|(?<=[a-z])\xb4(?=[a-z])|(?<=[A-Za-z]\xb4n)\xb4(?=[A-Z])|(?<=[a-z])(?<![A-Za-z]\xb4n)\xb4(?=N\xb4[A-Za-z])|(?<=[a-z]s)\xb4(?=[ \t\r\n.,!?;:"'()\[\]{}]|$)|(?<=[ \t\r\n]\xb4n)\xb4(?=[ \t\r\n])|(?<=[> \t\r\n"'(\[\x93.!?,;])\xb4(?=[A-Za-z])|\A\xb4(?=[A-Za-z])|(?<=[A-Za-z])\x9c(?=[a-z])|(?<=[A-Z])\xdf(?=[A-Z])|(?<=[A-Z])[\x8a\x8c\x8e\x9f\xc0-\xd6\xd8-\xde]{1,2}(?=[\x00-\x7f\x85\x91-\x97\x99\xa0\xa9\xab\xae\xb4\xbb]|$)|(?:(?<=[a-z])|(?<![A-Z])(?<=[A-Z]))[\x9a\x9e\xdf-\xf6\xf8-\xff]{1,2}(?=[\x00-\x3f\x5b-\x5f\x61-\x7a\x85\x91-\x97\x99\xa0\xa9\xab\xae\xb4\xbb]|$)|(?<![A-Za-z\xc0-\xff])(?:[\x8c\x9c\xc1\xc2\xc4-\xd4\xd6\xd8-\xf6\xf8-\xff](?=[a-z](?![A-Z]))|[\xd8-\xde](?:[\xc0-\xd6\xd8-\xde](?=[A-Z])|[\xe0-\xf6\xf8-\xff](?=[a-z](?![A-Z])))|[\xc0-\xd6][\xf0\xf8\xfe](?=[a-z](?![A-Z]))|[\x8c\xc0-\xd6\xd8-\xde](?=[A-Z][\x8c\xc0-\xd6\xd8-\xdeA-Z])|[\xc0\xe0](?=[ \-]|$)))*""")
_CP1252_PROSE_EXT = re.compile(_CP1252_PROSE.pattern.replace(rb"[\x8c\x9c\xc1\xc2\xc4-\xd4\xd6\xd8-\xf6\xf8-\xff]", rb"[\x8a\x8c\x8e\x9a\x9c\x9e\x9f\xc0-\xd6\xd8-\xf6\xf8-\xff]").replace(rb"[\xc0-\xd6][\xf0\xf8\xfe]", rb"[\x8a\x8e\xc0-\xd6][\xe0-\xf6\xf8-\xff]"))
_EN_CONTEXT, _CP1252_ACCENT_WORD = re.compile(rb"[A-Za-z]{2}[ \t]|[ \t][A-Za-z]{2}"), re.compile(rb"(?<![A-Za-z\x80-\xff])(?:[\x8a\x8e\x9a\x9e\x9f\xc0-\xd6\xd8-\xf6\xf8-\xff][a-z]{2,}|[\x8a\x8e\xc0-\xd6\xd8-\xde][\xe0-\xf6\xf8-\xff][a-z]+)(?![A-Za-z\x80-\xff])")
_CP1251_TEXT, _CYR_RUN, _CYR_MIX_NP, _ASCII_PUNCT = re.compile(rb"(?:[\x00-\x7f]|[\x85\x96\x97\xa8\xab\xb8\xbb\xc0-\xff])*"), re.compile(rb"(?:[\xc0-\xff]{2}[\xa8\xb8\xc0-\xff]|[\xc0-\xff][\xa8\xb8\xc0-\xff][\xc0-\xff]|[\xa8\xb8\xc0-\xff][\xc0-\xff]{2})"), re.compile(rb"[\xb8\xe0-\xff][\xa8\xc0-\xdf]|[\xa8\xc0-\xc6][\xa8\xc0-\xdf][\xb8\xe0-\xff]|[\xa8\xb8\xc0-\xff][A-Za-z]|[A-Za-z][\xa8\xb8\xc0-\xff]|\xa8[\xc0-\xdf]\xa8|\xb8[\xe0-\xff]\xb8|\xa8[\xe0-\xff]\xb8|[\xa8\xc0\xc5\xc8\xce\xd3\xdb\xdd\xde\xdf][\xda\xdc]|\xa8[\xa8\xc0\xc5\xc8\xce\xd3\xdb\xdd\xde\xdf]|(?<![\xa8\xc0-\xdf])[\xda\xdb\xdc]|[\xda\xdc]{2}"), str.maketrans({"’": "'", "‘": "'", "´": "'", "“": '"', "”": '"', "…": "..."})
_CYR_MIX = re.compile(_CYR_MIX_NP.pattern + rb"|[\xa8\xb8\xc0-\xff][_\^\]\\`]|[_\[\\\^`][\xa8\xb8\xc0-\xff]|[\xa8\xb8\xc0-\xc6][@\[{\|}~]")
def _is_cyr_punct_only(b): return bool(_CYR_RUN.search(b) and _CP1251_TEXT.fullmatch(b) and not _CYR_MIX_NP.search(b) and _CYR_MIX.search(b) and (b"\xab" in b) == (b"\xbb" in b))
_EMBEDDED_CJK, _EMBEDDED_CJK_S, _EMBEDDED_CJK_G, _CJK_RUN, _NON_ASC = re.compile(r"\A(?![\s\S]*(?:[\u3400-\u9fff]{2}|(?<![A-Za-z])[\u3400-\u9fff](?![a-z])|(?<![A-Za-z])[\u3400-\u9fff][a-z]{1,12}[\u3400-\u9fff]))[\s\S]*?[A-Za-z][\u3400-\u9fff][a-z]"), re.compile(r"\A(?![\s\S]*(?:[\u3400-\u9fff]{2}|(?<![A-Za-z])[\u3400-\u9fff][a-z]{1,12}[\u3400-\u9fff](?![A-Za-z])))[\s\S]*?[\u3400-\u9fff][A-Za-z]"), re.compile(r"\A(?![\s\S]*[\u3400-\u9fff]{2})[\s\S]*?[\u3400-\u9fff][A-Za-z]"), re.compile(r"[\u4e00-\u9fff]+"), re.compile(r"[^\x00-\x7f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_HI_BYTES, _ASC_PAD, _CYR_VOWEL, _CYR_SYM, _CYR_ABBR, _DBCS_CH = bytes(range(128, 256)), bytes(c for c in range(128) if not chr(c).isalpha()), frozenset(b"\xa8\xb8\xc0\xc5\xc8\xce\xd3\xdb\xdd\xde\xdf\xe0\xe5\xe8\xee\xf3\xfb\xfd\xfe\xff"), re.compile(rb"(?<![\xb0\xb9])[\xb0\xb9]+(?=[\x00-\x7f\x85\x96\x97\xab\xbb]|$)|(?<![\x80-\x84\x86-\x95\x98-\xaa\xac-\xba\xbc-\xff])\xb9[\xb0\xb9]*|(?<=[\d\xbb])[\xb0\xb9]+|(?<![\x80-\x84\x86-\x95\x98-\xaa\xac-\xff])\xb0+(?=[\xca\xd1\xd4\xf1](?=[\x00-\x7f\x85\x96\x97\xab\xbb]|$))"), re.compile(rb"(?<![\xa8\xb8\xc0-\xff])(?:[\xc0-\xdf](?:(?:[\xa8\xc0-\xdf][\xc0-\xdf])+|[\xa8\xc0-\xdf]+(?=[\xb8\xe0\xe5\xe8\xee\xf3\xfb-\xfe]\x00))(?:[\xe0\xe5\xe8\xee\xf3\xfb]|([\xb8\xfc-\xfe]))|[\xc0-\xdf](?:[\xc0-\xdf]+[\xe0-\xff]{2,4}|[\xa8\xc0-\xdf]+([\xb8\xe0-\xff]{2,4}))|(?:(?<=\x00)[\xa8\xc0-\xdf][\xa8\xc0-\xdf]+(?=[\xb8\xe0\xe5\xe8\xee\xf3\xfb-\xfe])|(?:[\xc0-\xdf]{2})+\xa8)([\xb8\xe0-\xff])|\xa8[\xc0-\xdf]+([\xe0-\xff]{2,4}))(?![\xa8\xb8\xc0-\xff])"), re.compile(rb"[\x81-\xfe][\x40-\x7e\x80-\xfe]|[\s\S]")
_CP1252_PAIR = re.compile(rb"""(?<=[a-z])\xb4[a-z]+(?![A-Za-z])|(?<=[a-z]s)\xb4(?=[ \t\r\n.,!?;:"'()\[\]{}]|$)|(?<=[A-Za-z]n)\xb4t(?![A-Za-z])|(?<![A-Za-z])I\xb4(?:[dmsDMS]|ve|ll|VE|LL)(?![A-Za-z])|(?<![A-Za-z])O\xb4(?=[A-Z]{2,}|[A-Z][a-z])|(?<![A-Za-z])[A-Z]+\xb4(?:[DSR]|RE|VE|LL)(?![A-Za-z])|(?<![A-Za-z])[A-Z]*N\xb4T(?![A-Za-z])|(?<=\d)\xb0(?=[\x00-\x7f]|$)|(?<=[>.!?,;"'(\[\x93])\xb4(?:[dsrDSR]|re|ve|ll|RE|VE|LL)(?![A-Za-z])|(?<=[ \t])\xb4s(?=[ \t]+[A-Za-z])|(?<=[ \t\r\n])\xb4[nN](?=\xb4|[ \t]+[A-Za-z])|(?<=[A-Za-z])\xb4[nN](?=\xb4[A-Za-z])|(?<=[A-Za-z]\xb4[nN])\xb4(?=[A-Za-z])|(?<![A-Za-z])[A-Z][a-z]{0,3}\xb4(?=[a-z]{2,})|(?<![A-Za-z])\xb4(?:cause|Cause|CAUSE|tis|Tis|TIS|twas|Twas|TWAS|til|Til|TIL|em|Em|EM)(?![A-Za-z])|\x99(?=[\x00-\x3f\x5b-\x60\x7b-\x7f\x85\x91-\x97\xa0\xbb]|$)|[\xa9\xae](?=[\x00-\x3f\x7f\x85\x91-\x97\xa0]|$)|(?<=[A-Z])\xdf(?=[A-Z])|(?<=[A-Z])[\x8a\x8c\x8e\x9f\xc0-\xd6\xd8-\xde]{1,2}(?=[\x00-\x7f\x85\x91-\x97\x99\xa0\xa9\xab\xae\xb4\xbb]|$)|(?:(?<=[a-z])|(?<![A-Z])(?<=[A-Z]))[\x9a\x9e\xdf-\xf6\xf8-\xff]{1,2}(?=[\x00-\x3f\x5b-\x5f\x61-\x7a\x85\x91-\x97\x99\xa0\xa9\xab\xae\xb4\xbb]|$)|(?<![A-Za-z\xc0-\xff])(?:[\xd8-\xde][\xe0-\xf6\xf8-\xff](?=[a-z](?![A-Z]))|[\xc0-\xd6][\xf0\xf8\xfe](?=[a-z](?![A-Z]))|[\xd8-\xde][\xc0-\xd6\xd8-\xde](?=[A-Z])|[\x8c\xc6\xd8\xde](?=[a-z]{2,}(?![A-Za-z\xc0-\xff]))|[\xc1\xc2\xc4\xc7-\xd4\xd6\xd8-\xde](?=[a-z]{1,2}[\xdf-\xf6\xf8-\xff])|[\xc0\xe0](?=[ \-]|$))""")
_CP1252_PUNCT, _SJIS_Q = re.compile(rb"[\x85\x91-\x97\xa0\xab\xbb]"), re.compile(rb"\x81[eg](?=[A-Za-z0-9])|(?<=[A-Za-z0-9.,!?;:])\x81[fh]")
_CP1252_CLEAN_SYM = re.compile(rb"(?:[\x00-\x7f]|[\x85\x91-\x97\x99\xa0\xa7\xa9\xab\xae\xbb\xb0]|(?<=\d)\xd7(?=\d)|(?<![\x80-\xff])[\xc0-\xd6\xd8-\xde](?=[A-Z])|(?<=[A-Z])[\xc0-\xd6\xd8-\xde](?=[^A-Za-z\x80-\xff]|$))+")
_NORDIC_SHORT = re.compile(rb"\A[\xd8-\xde][\xe0-\xf6\xf8-\xff][a-z]{1,3}\Z")
def _is_2b_big5_alpha(b): return len(s := b.strip(_ASC_PAD)) == 2 and (0xC0 <= s[0] <= 0xF9 or s[0] in b"\x8c\x9c" or (0xA4 <= s[0] <= 0xFD and (len(b.strip(b" \t\r\n.,!?;:\"'()[]{}<>-+*/#%&=~|$@\\^_`")) == 2) == (s[0] < 0xC0))) and (0x41 <= s[1] <= 0x5A or 0x61 <= s[1] <= 0x7A)
def _is_prose_raw(raw): return not _is_2b_big5_alpha(raw) and bool((len(raw.translate(None, _HI_BYTES)) >= 0.5 * len(raw) or _NORDIC_SHORT.fullmatch(raw)) and (b"\xab" in raw) == (b"\xbb" in raw) and (_CP1252_PROSE.fullmatch(raw) or (_EN_CONTEXT.search(raw) and _CP1252_PROSE_EXT.fullmatch(raw))))
def _is_cyr(raw): return bool(_CYR_RUN.search(raw) and _CP1251_TEXT.fullmatch(raw) and not _CYR_MIX.search(raw) and (b"\xab" in raw) == (b"\xbb" in raw))
def _emb_cjk(raw, t, prose=None):
    if _is_prose_raw(raw) if prose is None else prose:
        return bool((_EMBEDDED_CJK_G if b"\xab" in raw and b"\xbb" in raw else _EMBEDDED_CJK_S).search(t) or (0 < sum(map(_is_cjk, t)) == len(_CP1252_PAIR.findall(raw))))
    return bool(_EMBEDDED_CJK.search(t))
def _ambig_cp950(raw):
    if _is_prose_raw(raw): raw = _CP1252_PUNCT.sub(b" ", _CP1252_PAIR.sub(b" ", _CP1252_ACCENT_WORD.sub(b" ", raw) if _EN_CONTEXT.search(raw) else raw))
    return (t := _decode_utf8(raw, "cp950")) is not None and bool(cjk := [c for c in t if _is_cjk(c)]) and all(c in _KNOWN_HAN for c in cjk)
def _cjk_punct_ok(raw, txt):
    if any(_is_cjk(c) for c in txt) or _bad_non_cjk(txt, _decode_stats()[5]): return False
    b = _cstr(raw)
    return any(_decode_utf8(b, c) == txt for c in ("gbk", "cp950"))
_U8_GOOD = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\uff01-\uff5e\u2014\u2026]")
_TRUNC_U8_ISO, _TRUNC_U8_TAIL = re.compile(rb"(?<![\x80-\xff])(?:[\xe4-\xed][\x80-\xbf]|\xef[\xbc-\xbe]|[\xf0-\xf4][\x80-\xbf]{1,2})(?![\x80-\xff])"), re.compile(rb"(?:[\xe0-\xef][\x80-\xbf]?|[\xf0-\xf4][\x80-\xbf]{0,2})\Z")
def _is_known_gbk(b, gbk_han, punct):
    if (t := _decode_utf8(b, "gbk")) is None or _bad_non_cjk(t, punct): return None
    return (t, cjk) if (cjk := [c for c in t if _is_cjk(c)]) and all(c in gbk_han for c in cjk) else None
def _is_ambig_accent_only(b): return bool(not _is_prose_raw(b) and _CP1252_PROSE_EXT.fullmatch(b) and _CP1252_ACCENT_WORD.search(b) and _CP1252_ACCENT_WORD.sub(b" ", b).isascii())
def _is_euckr_hangul(b, tg, cjkg, gbk_log, gbk_bi2):
    if len(cjkg) < 2 or _bi_hits(tg, gbk_bi2) > 0 or min(gbk_log.get(c, 0.0) for c in cjkg) >= 3.5: return False
    na = [c for c in _decode_utf8(b, "euc-kr") or "" if ord(c) >= 128]
    return len(na) >= 2 and all(0xAC00 <= ord(c) <= 0xD7A3 for c in na)
def _is_truncated_utf8(raw):
    b = _cstr(raw)
    try:
        b.decode("utf-8")
        return False
    except UnicodeDecodeError as exc:
        if _is_prose_raw(b): return False
        gbk_han, _, gbk_log, cht_bi2, gbk_bi2, punct, _ = _decode_stats()
        u = b.decode("utf-8", "replace")
        u_good, u_bad = [c for c in _U8_GOOD.findall(u) if not _is_cjk(c) or c in gbk_han], u.count("\ufffd") + sum(1 for c in u if 0x0250 <= ord(c) < 0x2000)
        if _is_known_cp950(b):
            t950 = b.decode("cp950")
            cjk950, bi0 = [c for c in t950 if _is_cjk(c)], _bi_hits(t950, cht_bi2) == 0
            return bool((len(u_good) >= 2 and u_bad <= max(2, len(u_good) // 2) and (bi0 or len(u_good) >= 3)) or (len(u_good) == 1 and u_bad == 1 and bi0 and not all(_big5_l1(c) for c in cjk950) and u.find("\ufffd") > u.find(u_good[0])) or (_TRUNC_U8_ISO.search(b) and (len(u_good) >= 1 or not all(_big5_l1(c) for c in cjk950))))
        if (kg := _is_known_gbk(b, gbk_han, punct)) is not None:
            tg, cjkg = kg
            gbi, all_gl1, ubi = _bi_hits(tg, gbk_bi2), all(_gbk_l1(c) for c in cjkg), _bi_hits(u, cht_bi2) + _bi_hits(u, gbk_bi2)
            return bool((len(u_good) >= 2 and u_bad <= max(2, len(u_good) // 2) and (gbi == 0 or len(u_good) >= 3 or (ubi > 0 and gbi < len(cjkg) - 1)) and not (all_gl1 and gbi >= max(1, len(cjkg) - 1)))
                        or (len(u_good) == 1 and u_bad == 1 and u.find("\ufffd") > u.find(u_good[0]) and (gbi == 0 or (not all_gl1 and any(gbk_log.get(c, 0.0) == 0.0 for c in cjkg))))
                        or (_TRUNC_U8_ISO.search(b) and (len(u_good) >= 1 or not all_gl1) and gbi == 0))
        return bool((len(u_good) >= 1 and u_bad <= max(2, len(u_good))) or _TRUNC_U8_ISO.search(b) or (exc.reason == "unexpected end of data" and exc.end == len(b) and _TRUNC_U8_TAIL.search(b)))
_GBK_PAIRS = (("【", "】"), ("《", "》"), ("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("〈", "〉"), ("〖", "〗"), ("〔", "〕"))
def _gbk_punct_win(gt, t): return ("……" in gt and "……" not in t) or any(a in gt and b in gt and not (a in t and b in t) for a, b in _GBK_PAIRS)
def _is_ambig_big5_l1(b, tg, cjkg, gbk_bi2, punct, cht_bi1=()):
    if (t950 := _decode_utf8(b, "cp950")) is None or _gbk_punct_win(tg, t950) or _emb_cjk(b, t950) or _bad_non_cjk(t950, punct): return False
    c950 = [c for c in t950 if _is_cjk(c)]
    if not (c950 and all(c not in SIMPLIFIED_ONLY for c in c950)): return False
    if len(c950) >= 2 and cht_bi1 and _bi_hits(t950, cht_bi1) >= len(c950) - 1: return True
    return len(cjkg) <= 2 and all(c in _KNOWN_HAN or _big5_l1(c) for c in c950) and (_bi_hits(tg, gbk_bi2) == 0 or (len(c950) == 2 and c950[0] == c950[1]))
def _is_1c_b5_gbk_ambig(b, txt):
    if len(cjk := [c for c in txt if _is_cjk(c)]) != 1 or (gt := _decode_utf8(b, "gbk")) is None: return False
    return not (_emb_cjk(b, gt) or _bad_non_cjk(gt, _decode_stats()[5])) and len(gc := [c for c in gt if _is_cjk(c)]) == 1 and gc[0] != cjk[0] and _gbk_l1(gc[0])
def _is_4b_cyr_big5_ambig(b, punct):
    if len(b) != 4 or (t950 := _decode_utf8(b, "cp950")) is None: return False
    return not _bad_non_cjk(t950, punct) and len(c950 := [c for c in t950 if _is_cjk(c)]) == 2 and all((c in _KNOWN_HAN or _big5_l1(c)) and c not in SIMPLIFIED_ONLY for c in c950)
def _is_trusted_gbk(b, txt):
    gbk_han, _, gbk_log, _, gbk_bi2, punct, cht_bi1 = _decode_stats()
    if (kg := _is_known_gbk(b, gbk_han, punct)) is None or kg[0] != txt: return False
    return not ((len(kg[1]) == 1 and not _gbk_l1(kg[1][0])) or _is_ambig_accent_only(b) or _is_euckr_hangul(b, kg[0], kg[1], gbk_log, gbk_bi2) or _is_ambig_big5_l1(b, kg[0], kg[1], gbk_bi2, punct, cht_bi1))
def _cyr_untrusted(b, txt): return bool((_is_cyr_punct_only(b) or ((c_b := _CYR_SYM.sub(lambda s: b"\0" * len(s[0]), b)) and (b"\xab" in c_b) == (b"\xbb" in c_b) and _CP1251_TEXT.fullmatch(c_b) and txt != b.decode("cp1251") and _CYR_ABBR.search(c_b) and (st := _decode_stats(), dc := [c for c in ("gbk", "cp950") if b.decode(c, "replace") == txt], bd := {k.start() for k in _DBCS_CH.finditer(b)}) and any(m.lastindex is None or not any(any((p := w[k:k + 2]) in st[4] or p in st[6] for k in range(len(w) - 1)) for i in (m.start() - 1, m.start()) if i in bd for c in dc for w in (b[i:m.end() + 1].decode(c, "ignore"),)) for m in _CYR_ABBR.finditer(c_b))) or (_is_cyr(b) and _is_known_cp950(b) and not all(_big5_l1(c) for c in b.decode("cp950") if _is_cjk(c))) or ((_is_cyr(c_b) or _is_cyr_punct_only(c_b)) and not (len(b) == 4 and c_b.endswith(b"\0") and max(b[0], b[2]) < (0xC6 if txt == b.decode("cp950", "replace") else 0xD8)) and (runs := _CJK_RUN.findall(txt)) and not (any(hs := [_bi_hits(r, _decode_stats()[4]) or _bi_hits(r, _decode_stats()[6]) for r in runs]) and all(h or len(r) < 2 for h, r in zip(hs, runs))))) and not (
        (runs := _CJK_RUN.findall(txt)) and txt == b.decode("cp950", "replace") and all(len(r) >= 2 and _bi_hits(r, _decode_stats()[6]) >= len(r) - 1 and (len(r) > 2 or (rb := r.encode("cp950"))[0] == 0xA8 or not _CYR_VOWEL.intersection(rb)) for r in runs)))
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
    if (_is_cyr(b) and b.decode("cp1251") == txt and not _is_4b_cyr_big5_ambig(b, _decode_stats()[5])) or (classify_source(txt) in ("CHT", "CHS") and (_is_known_cp950(b) or _is_trusted_gbk(b, txt))): return False
    if _is_prose_raw(b): return _ambig_cp950(b)
    return not (not _ambig_cp950(b) and (_cjk_punct_ok(b, txt) or (not _is_2b_big5_alpha(b) and (b"\xab" in b) == (b"\xbb" in b) and _CP1252_CLEAN_SYM.fullmatch(b) and txt in ((c12 := b.decode("cp1252")), c12.translate(_ASCII_PUNCT))) or ((q := _SJIS_Q.sub(lambda m: b"'" if m[0][1] < 0x67 else b'"', b)).isascii() and _EN_CONTEXT.search(q) and txt == q.decode())))
def _raw_q_only(raw, txt):
    b = _cstr(raw)
    return ("??" in txt and not is_mojibake_text(txt) and not _is_truncated_utf8(b) and not _is_ambig_accent_only(b) and not _is_1c_b5_gbk_ambig(b, txt) and not _cyr_untrusted(b, txt) and ((classify_source(txt) in ("CHT", "CHS") and (_is_known_cp950(b) or _is_trusted_gbk(b, txt))) or (_is_prose_raw(b) and not _ambig_cp950(b))))
def _unusable_raw(raw, txt, dictionary): return _raw_untrusted(raw, txt) and not (_raw_q_only(raw, txt) and txt in (dictionary or {}))
def _pair_ok(source, target, dictionary, surface=None): return _verified_target_pair(source, target, dictionary or {}, surface=surface) or _verified_owner_pair(source, target, dictionary or {}, surface=surface)
def _big5_l1(c): return len(b := c.encode("cp950")) == 2 and (0xA4 <= b[0] <= 0xC5 or (b[0] == 0xC6 and b[1] <= 0x7E))
def _gbk_l1(c): return len(b := c.encode("gbk")) == 2 and 0xB0 <= b[0] <= 0xD7 and 0xA1 <= b[1] <= 0xFE
@lru_cache(maxsize=1)
def _decode_stats():
    ent, tbls = load_dictionary(ROOT / "config/cht-dictionary.json"), s2twp._tables()
    t2s = {tc: s for m in ("tw_variants", "st_characters") for s, tv in tbls[m].items() if len(s) == 1 for tc in tv if len(tc) == 1} | {"著": "着"}
    gbk_han, blob = _KNOWN_HAN | frozenset(c for m in ("st_characters", "st_phrases", "tw_variants") for s in tbls[m] for c in s if "\u4e00" <= c <= "\u9fff"), "\n".join(v for v in ent.values() if isinstance(v, str))
    ok_p, runs = frozenset(c for c in _NON_ASC.findall(blob) if unicodedata.category(c)[0] in "PSZ" and not has_kana(c)) | frozenset("【】〖〗〔〕％＋※★☆●○◎◇◆□■△▲▽▼→←↑↓ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ℃｜§÷─•︰") | frozenset(map(chr, range(0xFF01, 0xFF5F))), _CJK_RUN.findall(blob)
    rblob, t2s_map = "\n".join(runs), str.maketrans(t2s)
    cht_f, sblob, cht_bi, gbk_bi = Counter(rblob), rblob.translate(t2s_map), Counter(), Counter()
    cht_f.pop("\n", None)
    for r in runs: cht_bi.update(r[i:i + 2] for i in range(len(r) - 1))
    for r in sblob.splitlines(): gbk_bi.update(r[i:i + 2] for i in range(len(r) - 1))
    def _add_bi(cnt, w):
        if len(w) >= 2 and _CJK_RUN.fullmatch(w):
            cnt.update(w[i:i + 2] for i in range(len(w) - 1))
            if len(w) == 2: cnt[w] += 1
    for s in tbls["st_phrases"]: _add_bi(gbk_bi, s)
    for s, tv in tbls["tw_phrases"].items():
        _add_bi(gbk_bi, s)
        for w in (s, *(tv if isinstance(tv, (list, tuple)) else (tv,))): _add_bi(cht_bi, w)
    for sec, d in (read_json_or(TAIWAN_UNIFY_PATH, {}) or {}).items():
        if sec in ("common_pairs", "owner_pairs", "ui_only_pairs") and isinstance(d, dict):
            for s, v in d.items():
                if len(s) == 2 and _CJK_RUN.fullmatch(s):
                    gbk_bi[s] += 2
                    gbk_bi[s.translate(t2s_map)] += 2
                if isinstance(v, str) and len(v) == 2 and _CJK_RUN.fullmatch(v): cht_bi[v] += 2
    gbk_f = Counter(cht_f)
    for m in ("st_characters", "tw_variants"):
        for s, tv in tbls[m].items():
            if len(s) == 1 and (mx := max((cht_f.get(tc, 0) for tc in tv), default=0)) > gbk_f[s]: gbk_f[s] = mx
    gbk_f["着"] = max(gbk_f["着"], cht_f["著"])
    cht_bi1 = set(cht_bi)
    for vs in tbls["st_phrases"].values():
        for w in (vs if isinstance(vs, (list, tuple)) else (vs,)):
            if len(w) >= 2 and _CJK_RUN.fullmatch(w): cht_bi1.update(w[i:i + 2] for i in range(len(w) - 1))
    return gbk_han, {c: math.log1p(n) for c, n in cht_f.items()}, {c: math.log1p(n) for c, n in gbk_f.items()}, frozenset(k for k, n in cht_bi.items() if n >= 2), frozenset(k for k, n in gbk_bi.items() if n >= 2), ok_p, frozenset(cht_bi1)
def _bad_non_cjk(t, punct): return any(ord(c) >= 128 and not _is_cjk(c) and c not in punct for c in set(t))
def _bi_hits(t, bi): return sum(t[i:i + 2] in bi for i in range(len(t) - 1))
def _avg_log(cjk, logm): return sum(logm.get(c, 0.0) for c in cjk) / len(cjk)
def _cjk_ok(t, cjk, known_fn, cyr):
    if (k := sum(map(known_fn, cjk))) == len(cjk): return True
    return not cyr and (((asc := sum(c.isascii() and c.isalpha() for c in _TAG.sub(" ", t).replace("[pagebreak]", " "))) <= len(cjk) and k * 2 > len(cjk)) or (len(cjk) >= 2 and k * 2 >= len(cjk) and asc <= len(cjk) // 2))
def _is_known_cp950(raw, prose=None, cyr=None):
    if (t := _decode_utf8(raw, "cp950")) is None: return False
    cjk, uc = _cjk_str(t), set(_cjk_str(t))
    if not (cjk and uc.isdisjoint(SIMPLIFIED_ONLY)) or _emb_cjk(raw, t, prose): return False
    if len(cjk) == 1 and not _big5_l1(cjk[0]) and cjk[0].encode("cp950")[1] < 0x80: return False
    gbk_han, cht_log, gbk_log, cht_bi2, gbk_bi2, punct, cht_bi1 = _decode_stats()
    if _bad_non_cjk(t, punct): return False
    cyr, all_b5 = (_is_cyr(raw) if cyr is None else cyr), uc <= _KNOWN_HAN and all(map(_big5_l1, uc))
    if cyr and all(b != 0xB8 and b < 0xE0 for b in raw) and not (len(cjk) == 2 and raw.startswith(b"\xa8") and b"\xa8" not in raw[1:] and all_b5 and not any(b in _CYR_VOWEL for b in raw[1:])):
        if len(cjk) < 2 or _bi_hits(t, cht_bi1) < max(1, len(cjk) // 2): return False
    if (gt := _decode_utf8(raw, "gbk")) is not None and not _emb_cjk(raw, gt, prose) and not _bad_non_cjk(gt, punct) and (gc := _cjk_str(gt)) and (ugc := set(gc)) <= gbk_han:
        if _gbk_punct_win(gt, t): return False
        cb, gb, has_st = _bi_hits(t, cht_bi2), _bi_hits(gt, gbk_bi2), not ugc.isdisjoint(_GBK_ST)
        if all(map(_gbk_l1, ugc)) and cb <= gb and has_st and not all_b5: return False
        if len(cjk) >= 2 and len(gc) >= len(cjk):
            cs, gs = _avg_log(cjk, cht_log), _avg_log(gc, gbk_log)
            if (gb > cb and (gs >= cs - (1.5 if has_st else 0.5) or (cb == 0 and has_st))) or (gb == cb == 0 and gs > cs + (1.5 if all_b5 else 0.5)): return False
    return _cjk_ok(t, cjk, (lambda c: c in _KNOWN_HAN or _big5_l1(c)) if len(cjk) >= 2 else _KNOWN_HAN.__contains__, cyr)
def _is_cp1252_prose(raw): return _is_prose_raw(raw) and not _is_known_cp950(raw, True)
def decode_text(raw):
    raw = _cstr(raw)
    if (t := _decode_utf8(raw)) is not None: return t.replace("\ufeff", "")
    prose, cyr = _is_prose_raw(raw), _is_cyr(raw)
    known = _is_known_cp950(raw, prose, cyr)
    if prose and not known: return raw.decode("cp1252").translate(_ASCII_PUNCT)
    if known: return raw.decode("cp950")
    all_caps, dec, st = cyr and all(b != 0xB8 and b < 0xE0 for b in raw), {}, None
    for c in ("gbk", "cp950"):
        if (t := _decode_utf8(raw, c)) is None: continue
        cjk, uc = _cjk_str(t), set(_cjk_str(t))
        if not _emb_cjk(raw, t, prose):
            gbk_han, _, _, _, gbk_bi2, punct, _ = (st := st or _decode_stats())
            if not _bad_non_cjk(t, punct):
                skip_g = c == "gbk" and len(cjk) == 1 and (not _gbk_l1(cjk[0]) or (not cyr and _is_ambig_big5_l1(raw, t, cjk, gbk_bi2, punct)))
                if cjk and (uc <= gbk_han if c == "gbk" else all(x in _KNOWN_HAN or (len(cjk) >= 2 and _big5_l1(x)) for x in uc)) and not skip_g:
                    if not cyr: return t
                    if c == "gbk" and ((all(map(_gbk_l1, uc)) and not all_caps) or (len(cjk) >= 2 and _bi_hits(t, gbk_bi2) >= max(1, len(cjk) // 2))): return t
                elif not cjk and not cyr: return t
        dec[c] = (t, cjk)
    if cyr: return raw.decode("cp1251")
    for c in ("cp950", "gbk"):
        if c in dec and (cjk := dec[c][1]) and not _emb_cjk(raw, t := dec[c][0], prose):
            gbk_han, _, _, _, _, punct, _ = st
            if not _bad_non_cjk(t, punct) and _cjk_ok(t, cjk, gbk_han.__contains__ if c == "gbk" else (lambda x: x in _KNOWN_HAN or _big5_l1(x)), False): return t
    if (t := _decode_utf8(raw, "cp1252")) is not None: return t
    if (t := _decode_utf8(raw, "cp932")) is not None and not _emb_cjk(raw, t, prose) and (has_kana(t) or not any(_is_cjk(x) for x in t)): return t if has_kana(t) else t.translate(_ASCII_PUNCT)
    return raw.decode("cp1252", "replace")
_MOJI_CJK, _LATIN1_RUN = re.compile(r"(?<![A-Za-z])([A-Za-z]+)([\u3400-\u9fff])"), re.compile("[\u00c0-\u00ff]{3,}")
def _moji_char(ch, after_lower, before_lower=False, before_end=False, after_i=False, all_caps_prev=False, prev_n=False, next_u=""):
    known = ch in _KNOWN_HAN
    if known and not (before_lower or before_end or next_u): return None
    for mode, codecs in ((0, ("gbk", "cp950")), (1, ("cp950", "gbk"))):
        for codec in codecs:
            try: raw = ch.encode(codec)
            except UnicodeEncodeError: continue
            if len(raw) != 2 or not raw[1:].isalpha(): continue
            ok, c2 = (raw[0] in b"\x85\x91\x92\x93\x94\x96\x97\xb4") if mode == 0 else (0xE0 <= raw[0] <= 0xFF and raw[0] != 0xF7 and after_lower and raw[1:].islower()), raw[1:]
            if (ok if not known else (before_lower and ok) or (raw[0] == 0xB4 and (
                    (before_end and (((after_lower or after_i) and (c2 in (b"d", b"s") or (c2 == b"m" and after_i) or (c2 == b"t" and prev_n))) or (after_i and c2 == b"M") or (all_caps_prev and (c2 in (b"D", b"S") or (c2 == b"T" and prev_n)))))
                    or (next_u and next_u.isascii() and (all_caps_prev or after_i) and (c2 + next_u.encode("ascii")) in (b"LL", b"RE", b"VE"))))): return raw.decode("cp1252").translate(_ASCII_PUNCT)
    return None
_STRAY = re.compile(r"(?<=[A-Za-z])\ufffd(?=['’][A-Za-z])")  # "You\x81'd": the rest of a lost apostrophe beside the one put in for it
def repair_mojibake_text(text):
    if not isinstance(text, str) or not text or text.isascii() or len(text.encode("ascii", "ignore")) < 0.7 * len(text): return text  # encode keeps exactly the ASCII characters
    text = _STRAY.sub("", text)
    hits, n = [], len(text)
    for m in _MOJI_CJK.finditer(text):
        prev, ch, at = m.group(1), m.group(2), m.start(2)
        nxt = text[at + 1:at + 2]
        nxt_u = nxt if nxt and nxt.isascii() and nxt.isupper() and not (at + 2 < n and text[at + 2].isalpha()) else ""
        if (r := _moji_char(ch, prev[-1].islower(), bool(nxt and nxt.isascii() and nxt.islower()), not (nxt and nxt.isalpha()), prev == "I", prev.isupper(), prev[-1] in "nN", nxt_u)): hits.append((at, r))
    if not hits or len(hits) != sum(map(_is_cjk, text)): return text
    parts, pos = [], 0
    for at, rep in hits:
        parts.extend((text[pos:at], rep))
        pos = at + 1
    parts.append(text[pos:])
    return "".join(parts)
_MOJI_MEMO = {}
def is_mojibake_text(text):
    if not isinstance(text, str): return False
    if (hit := _MOJI_MEMO.get(text)) is None:
        hit = "\ufffd" in text or "嚙踝蕭" in text or (bool(_CORRUPT_Q.search(text)) and not _WORD_OR_CJK.search(text)) or bool(_LATIN1_RUN.search(text)) or repair_mojibake_text(text) != text  # 嚙踝蕭: U+FFFD bytes read back as Big5
        if len(_MOJI_MEMO) < 1 << 20: _MOJI_MEMO[text] = hit  # pure function of the text; bounded like the unify memo
    return hit
def parse_strings(data, kind): return {sid: data[ts:end - 1].split(b"\0", 1)[0] for sid, _s, ts, end in _lstring_spans(data, kind, unique_ids=True)}
def _rewrite_strings(data, kind, fn):
    rows, changed = [], {}
    for sid, start, ts, end in _lstring_spans(data, kind, unique_ids=True):
        rep = fn(sid, data[ts:end - 1])
        rows.append((sid, data[start:end] if rep is None else _encode_strings_entry(kind, rep.encode("utf-8"))))
        if rep is not None: changed[sid] = rep
    return (_build_strings_table(rows) if changed else data), changed
def fill_strings(data, kind, dictionary, *, allow_empty=False, skip=()):
    return _rewrite_strings(data, kind, lambda sid, raw: None if sid in skip or not (dictionary or allow_empty) or (_decode_utf8(raw) is None and (((dec := decode_text(raw)) not in (dictionary or {}) and _is_corrupted_string(raw) and "??" in dec) or _unusable_raw(raw, dec, dictionary))) else _translation_for(decode_text(raw), dictionary, "localized_strings"))
_EN_WORDS, _EN_RUN, _CORRUPT_Q, _WORD_OR_CJK = re.compile(r"[A-Za-z]{3,}"), re.compile(r"(?<![A-Za-z])[A-Za-z]+(?:[\x00-\x40\x5b-\x60\x7b-\x7f]+[A-Za-z]+){39,}"), re.compile(r"\?{2,}|？{2,}"), re.compile(r"[\w\u4e00-\u9fff]")
def _decode_utf8(raw, codec="utf-8"):
    try: return raw.decode(codec)
    except UnicodeDecodeError: return None
def _is_corrupted_string(raw):
    if (s := _decode_utf8(raw)) is not None: return is_mojibake_text(s)
    if _is_truncated_utf8(raw) or not _is_known_cp950(raw): return True
    s950 = raw.decode("cp950")
    return is_mojibake_text(s950) or "??" in s950 or not _WORD_OR_CJK.search(s950)
def _official_bsa_strings(game_dir, stem, kind, cache=None):
    stem_cf, kind_cf = stem.casefold(), kind.casefold()
    if not game_dir or stem_cf not in ("skyrim", "update", "dawnguard", "hearthfires", "dragonborn"): return {}, {}
    if (key := (str(bsa := Path(game_dir) / "Data" / "Skyrim - Interface.bsa"), stem_cf, kind_cf)) not in (cache := {} if cache is None else cache):
        if not bsa.is_file(): return {}, {}
        try:
            if (inv := cache.get(("inv", str(bsa)))) is None: inv = cache[("inv", str(bsa))] = {r["name"].casefold(): r for r in _archives.bsa_inventory(bsa)}
            total = bsa.stat().st_size
            with bsa.open("rb") as h:
                out = {lang: parse_strings(_archives.bsa_member_data(h, r, total), kind_cf) for lang in ("chinese", "english") if (r := inv.get(f"strings/{stem_cf}_{lang}.{kind_cf}"))}
            cache[key] = (out.get("chinese", {}), out.get("english", {}))
        except _READ_ERRORS: cache[key] = ({}, {})
    return cache[key]
def _book_text(t): return _TAG.sub(" ", re.sub(r"(?i)\[pagebreak\]", " ", t))
def _official_cn(c): return ct if c and not _is_corrupted_string(c) and classify(ct := decode_text(c)) in ("CHT", "CHS") and not has_kana(ct) and not has_hangul(ct) else None
def _repair_string(sid, raw, dictionary, cn_map, en_map, *, surface="localized_strings"):
    dictionary = dictionary or {}
    # Official CHT strings that kept an untranslated English block (40+ consecutive words) take the official Chinese text directly, never a dictionary entry.
    partial = not (corrupt := _is_corrupted_string(raw)) and surface == "localized_strings" and cn_map and (t := _decode_utf8(raw)) and classify(t) == "CHT" and _EN_RUN.search(e := _book_text(t)) and (ct := _official_cn(cn_map.get(sid))) is not None and 4 * len(_EN_WORDS.findall(_book_text(ct))) < len(_EN_WORDS.findall(e))
    if not (corrupt or partial): return None
    txt, en_txt = _decode_utf8(raw), (decode_text(en_raw) if (en_raw := en_map.get(sid) if en_map else None) is not None else None)
    en_ok = bool(en_txt is not None and "\ufffd" not in en_txt and _WORD_OR_CJK.search(en_txt))
    if txt is not None and "\ufffd" not in txt and not _LATIN1_RUN.search(txt) and repair_mojibake_text(txt) == txt and not en_ok: return None
    src_d = None if partial else en_txt if en_txt is not None else ((dec if not _unusable_raw(raw, dec := decode_text(raw), dictionary) else None) if txt is None else (txt if repair_mojibake_text(txt) != txt else None))
    rep = _translation_for(src_d, dictionary, surface) if src_d is not None else None
    if (rep is None or "\ufffd" in rep or classify(rep) != "CHT") and cn_map and (cn_raw := cn_map.get(sid)) and not _is_corrupted_string(cn_raw):
        cn_txt = decode_text(cn_raw)
        rep = taiwan_unify(owner_terms.apply(en_txt, _s2twp_output(cn_txt) if classify(cn_txt) == "CHS" else cn_txt), surface=surface)
    if rep is None and en_ok and not is_mojibake_text(en_txt): rep = en_txt
    if rep is None and txt is None and not _raw_untrusted(raw, dec := decode_text(raw)): rep = dec
    return None if (rep is None or "\ufffd" in rep or is_mojibake_text(rep) or rep == txt or ("??" in rep and not (dictionary and src_d in dictionary))) else rep
def repair_corrupted_strings(data, kind, dictionary, cn_map, en_map): return _rewrite_strings(data, kind, lambda sid, raw: _repair_string(sid, raw, dictionary, cn_map, en_map))
def _origins(masters, path): return [m.casefold() for m in masters] + [path.name.casefold()]
def _record_error(path, kind, form_id, pos, exc): return PluginError(f"{path.name}: {kind.decode('latin-1')} {form_id:08X} at file offset {pos} (payload starts {pos + 24}): {exc}")
_VMAD_FIXED, _VMAD_ARRAY = {0: 0, 1: 8, 3: 4, 4: 4, 5: 1}, {11: 8, 13: 4, 14: 4, 15: 1}
def _vmad_spans(p, *, all_strings=False, objs=None):
    pos, spans = 0, []
    def take(n):
        nonlocal pos
        if (pos := pos + n) > len(p): raise ValueError("truncated VMAD")
        return p[pos - n:pos]
    def wstr():
        start = pos
        return start, take(struct.unpack("<H", take(2))[0])
    ver, fmt, scripts = struct.unpack("<hhH", take(6))
    if ver not in (4, 5) or fmt != 2: raise ValueError("unsupported VMAD version")
    for _ in range(scripts):
        script, _ = wstr()[1].decode("latin-1").casefold(), take(1)
        for _ in range(struct.unpack("<H", take(2))[0]):
            name, (ptype, _status) = wstr()[1].decode("latin-1").casefold(), take(2)
            if ptype in _VMAD_FIXED or ptype in _VMAD_ARRAY:
                raw = take(_VMAD_FIXED[ptype] if ptype in _VMAD_FIXED else struct.unpack("<I", take(4))[0] * _VMAD_ARRAY[ptype])
                if objs is not None and ptype in (1, 11): objs += [_u32(raw, o) for o in range(4, len(raw), 8)]  # object: u16, alias, FormID
            elif ptype in (2, 12):
                for _ in range(1 if ptype == 2 else struct.unpack("<I", take(4))[0]):
                    if (start := wstr()) and (all_strings or (ptype, name) == (2, "modname") or (ptype, name) == (12, "pages") and start[1][:1] != b"$"): spans.append((start[0], pos, start[1], script if name == "pages" else ""))
            else: raise ValueError("unknown VMAD property type")
    return spans
def _vmad_skeleton(p, spans):
    if not spans: return sha256_bytes(p)
    parts, last = [], 0
    for s, e, *_ in spans:
        parts.extend((p[last:s], b"\0"))
        last = e
    return sha256_bytes(b"".join((*parts, p[last:])))
def _vmad_texts(payload):
    try: return _vmad_spans(payload)
    except (ValueError, struct.error): return []
def _vmad_rewrite(p, reps):
    if any(not isinstance(v, str) or not v or is_translation_key(v) for v in reps.values()): return p, 0
    spans, parts, last = _vmad_texts(p), [], 0
    for i, (start, end, *_) in enumerate(spans):
        if (new := reps.get(i)) is not None:
            if len(enc := new.encode("utf-8")) > 0xFFFF: return p, 0
            parts += [p[last:start], struct.pack("<H", len(enc)), enc]
            last = end
    data = b"".join(parts) + p[last:]
    ok = len(enc_all := [s[2] for s in _vmad_texts(data)]) == len(spans) and all(enc_all[i] == (reps[i].encode("utf-8") if i in reps else s[2]) for i, s in enumerate(spans))
    return (data, sum(i in reps for i in range(len(spans)))) if ok and len(reps) <= len(spans) else (p, 0)
_CELL_CHILDREN = frozenset((b"REFR", b"ACHR", b"PGRE", b"PMIS", b"PHZD", b"PARW", b"PBAR", b"PBEA", b"PCON", b"PFLA", b"LAND", b"NAVM"))
def _valid_grup(mm, kind, gpath, seen_parents=None):
    if not gpath: return False
    gt, g0_l = tuple(_u32(mm, gp + 12) for gp in gpath), mm[gpath[0] + 8:gpath[0] + 12]
    if g0_l not in _TOP_GROUPS or gt[0] != 0: return False
    if seen_parents is not None:
        pkind_map = {1: b"WRLD", 6: b"CELL", 7: b"DIAL"}
        for depth, gp in enumerate(gpath):
            if (g := struct.unpack_from("<II", mm, gp + 8))[1] in pkind_map and seen_parents.get((pkind_map[g[1]], g[0])) != gpath[:depth]: return False
    if kind == b"INFO": return g0_l == b"DIAL" and gt == (0, 7)
    if kind == b"CELL": return (g0_l == b"CELL" and gt in ((0,), (0, 2, 3))) or (g0_l == b"WRLD" and gt in ((0, 1), (0, 1, 4, 5)))
    if kind in _CELL_CHILDREN:
        if gt[-1] in (8, 9, 10) and (len(gt) < 2 or gt[-2] != 6 or mm[gpath[-1] + 8:gpath[-1] + 12] != mm[gpath[-2] + 8:gpath[-2] + 12]): return False
        base = gt[:-1] if gt[-1] in (8, 9, 10) else gt
        return (g0_l == b"CELL" and base in ((0, 6), (0, 2, 3, 6))) or (g0_l == b"WRLD" and base in ((0, 1, 6), (0, 1, 4, 5, 6)))
    return g0_l == kind and gt == (0,)
_MULTI_SUBS = {b"INFO": frozenset((b"NAM1",)), b"QUST": frozenset((b"NNAM", b"CNAM")), b"MESG": frozenset((b"ITXT",)), b"PERK": frozenset((b"EPF2",)), b"FACT": frozenset((b"MNAM", b"FNAM")), b"BPTD": frozenset((b"BPTN",))}
def read_plugin_text(path, *, all_groups=False):
    res = {"masters": [], "localized": False, "records": set(), "rtypes": {}, "parents": defaultdict(set), "dups": set(), "bad_groups": False, "texts": [], "errors": [], "edids": {}, "tabs": {}, "vmad_digests": {}, "vmad_payloads": {}, "nontext_digests": {}, "sub_counts": {}}
    def walk(mm, size):
        hdr, seen_parents, last_path, gparents = read_tes4(mm, size), {}, None, []
        res["masters"], res["localized"], origins = hdr["masters"], bool(hdr["flags"] & 0x80), _origins(hdr["masters"], path)
        for (pos, kind, flags, fid, end, _d), gpath in _record_paths(mm, size, hdr["start"], top=None if all_groups else _TOP_GROUPS):
            if all_groups and (not fid or not _valid_grup(mm, kind, gpath, seen_parents)): res["bad_groups"] = True
            if not fid: continue
            if all_groups and kind in (b"WRLD", b"CELL", b"DIAL"): seen_parents[(kind, fid)] = gpath
            idx, oid = (fid >> 24) & 0xFF, fid & 0xFFFFFF
            if idx >= len(origins):
                res["errors"].append(f"unresolved FormID master index {idx} at offset {pos}")
                continue
            if (rk := ((origin := origins[idx]), oid)) in res["records"]: res["dups"].add(rk)
            res["records"].add(rk)
            res["rtypes"][rk] = kind.decode("latin-1")
            if gpath is not last_path: last_path, gparents = gpath, [(g[1], origins[g[0] >> 24], g[0] & 0xFFFFFF) for gpos in gpath if (g := struct.unpack_from("<II", mm, gpos + 8))[1] in (1, 6, 7) and g[0] >> 24 < len(origins)]  # once per group path
            for gp in gparents:
                if (gp[0] == 7 and kind == b"INFO") or (gp[0] == 6 and kind in _CELL_CHILDREN) or (gp[0] == 1 and (kind == b"CELL" or kind in _CELL_CHILDREN)): res["parents"][gp].add(rk)
            if (wanted := _SUBS.get(kind)) is None:
                if all_groups:
                    res["bad_groups"] = True
                    with suppress(_PARSE_ERRORS):
                        for sub, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                            if sub == b"VMAD":
                                res["vmad_payloads"].setdefault(rk, []).append(payload)
                                res["vmad_digests"].setdefault(rk, []).append(sha256_bytes(payload))
                continue
            seen, rtype, edid, edid_n, vmad_n, gmst_p, nt = defaultdict(int), kind.decode(), b"", 0, 0, [], hashlib.sha256(kind + struct.pack("<I", flags & ~0x40000))
            try:
                for sub, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if sub not in wanted and sub != b"VMAD":
                        cp = _clamp_sub_formids(kind, sub, payload, len(hdr["masters"]))
                        nt.update(sub + struct.pack("<I", len(cp)) + cp)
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
                                except (ValueError, struct.error):
                                    import modops_vfs_engine as vfs
                                    try: vfs.parse_vmad(payload)
                                    except (ValueError, struct.error): res["bad_groups"] = True
                                    spans = []
                            else: spans = _vmad_texts(payload)
                            for s in spans:
                                res["texts"].append((origin, oid, rtype, "VMAD", seen["VMAD"], s[2]))
                                if s[3]: res["tabs"][(origin, oid, seen["VMAD"])] = s[3]
                                seen["VMAD"] += 1
                        res["vmad_digests"].setdefault(rk, []).append(_vmad_skeleton(payload, spans))
                        if all_groups: res["vmad_payloads"].setdefault(rk, []).append(payload)
                    elif sub in wanted:
                        name, val = sub.decode(), (_u32(payload) if res["localized"] and len(payload) == 4 else _cstr(payload))
                        n, seen[name] = seen[name], seen[name] + 1
                        if kind == b"GMST":
                            if all_groups and name == "DATA" and n > 0: res["bad_groups"] = True
                            gmst_p.append((name, n, payload, val))
                        else:
                            if all_groups and n > 0 and sub not in _MULTI_SUBS.get(kind, ()): res["bad_groups"] = True
                            if val and rk != ("skyrim.esm", 7): res["texts"].append((origin, oid, rtype, name, n, val))  # Player 0x7: any override breaks player FaceGen tint
            except _PARSE_ERRORS as exc: raise _record_error(path, kind, fid, pos, exc) from exc
            finally:
                res["nontext_digests"][rk] = nt.digest()
                if seen: res["sub_counts"][rk] = dict(seen)
                if kind == b"GMST":
                    if all_groups and (edid_n != 1 or seen["DATA"] != 1 or edid[:1] not in (b"s", b"S") or edid.lower() in _GMST_INTERNAL): res["bad_groups"] = True
                    res["texts"] += [(origin, oid, rtype, name, n, val) for name, n, payload, val in gmst_p if (edid[:1] in (b"s", b"S") if all_groups else _gmst_text(edid, payload, res["localized"]) and val)]
    try: _open_plugin(path, walk)
    except _READ_ERRORS as exc: res["errors"].append(f"parse error: {type(exc).__name__}: {exc}")
    return res
@lru_cache(maxsize=1)
def _parser_version():
    mods = ("modops_translate.py", "modops_vfs_engine.py", "modops_sort.py")
    return (sys.version, *(hash_file(Path(__file__).with_name(n)) for n in mods))
def _parsed(mo2, name, key, build, *, keep=lambda value: True):
    """build(), kept under <MO2>/modops/cht-parse for the next run until its key (size, mtime_ns, ...) or the parser source changes."""
    if mo2 is None or not (root := Path(mo2) / "modops").is_dir(): return build()
    path, key = root / "cht-parse" / (sha256_bytes(name.encode("utf-8", "surrogatepass"))[:32] + ".bin"), (_parser_version(), name, *key)
    with suppress(OSError, EOFError, IndexError, TypeError, ValueError):
        if (hit := marshal.loads(path.read_bytes()))[0] == key: return hit[1]
    if keep(value := build()):
        try: atomic_replace_bytes(path, marshal.dumps((key, value)), make_parents=True)
        except (OSError, ValueError): pass  # the cache is optional
    return value
def plugin_index(path):
    res = {"masters": [], "own": {}, "overrides": {}, "errors": []}
    def walk(mm, size):
        hdr = read_tes4(mm, size)
        res["masters"], origins, own_idx = hdr["masters"], _origins(hdr["masters"], path), len(hdr["masters"])
        for _p, kind, _f, fid, _e, _d in iter_records(mm, size, hdr["start"]):
            if fid:
                idx, oid = (fid >> 24) & 0xFF, fid & 0xFFFFFF
                if idx == own_idx: res["own"][oid] = kind.decode()
                elif idx < own_idx: res["overrides"][(origins[idx], oid)] = kind.decode()
                else: res["errors"].append(f"unresolved FormID master index {idx}")
    try: _open_plugin(path, walk)
    except (OSError, ValueError, struct.error) as exc: res["errors"].append(f"parse error: {type(exc).__name__}: {exc}")
    return res
def plugin_header(path):
    def read(mm, size):
        hdr = read_tes4(mm, size)
        flags = hdr.pop("flags")
        for k in ("start", "raw_masters"): hdr.pop(k)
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
            with self.archive.open("rb") as h: self._data = _archives.bsa_member_data(h, self.entry, self.archive.stat().st_size)
        return self._data
_STRINGS_REL, _SCRIPT_REL, _MCM_REL, _TWEEN_REL = re.compile(r"strings/(.*)_english\.(.*)"), re.compile(r"scripts/([^/]+)\.pex"), re.compile(r"mcm/config/[^/]+/config\.json"), re.compile(r"interface/tweenoptions/(?:categories/)?[^/]+\.json")
def _surface(rel):
    if (m := _TRANSLATION_FILE.match(rel)) and m[2] == "english": return "translation_txt"
    if _STRINGS_REL.fullmatch(rel): return "localized_strings"
    return next((name for rx, name in ((_MCM_REL, "mcm_config"), (_TWEEN_REL, "tween_json"), (_SCRIPT_REL, "pex_notifications")) if rx.fullmatch(rel)), "skse_ui" if rel.startswith("skse/plugins/") and skse_ui_pattern(rel) else None)
def _resource_path(relative):
    rel = relative.replace("\\", "/").casefold()
    if ":" in rel or rel.startswith("/") or any(p in ("", ".", "..") for p in rel.split("/")): raise ValueError("unsafe resource path")
    return rel
def _bsa_resources(path, *, all_pex=False, scripts=False):
    resources = {}
    for r in _archives.bsa_inventory(path):
        rel = _resource_path(r["name"])
        if (rel.startswith("strings/") and rel.endswith((".strings", ".dlstrings", ".ilstrings")) or ((rel.startswith("interface/") and rel.endswith(".txt")) if all_pex else _TRANSLATION_FILE.match(rel))
                or (rel.startswith("scripts/") and rel.endswith(".pex") if all_pex else (m := _SCRIPT_REL.fullmatch(rel)) and (scripts or pex_notification_literals_for(m[1])))):
            if rel in resources: raise ValueError("duplicate BSA resource")
            resources[rel] = _BSAResource(path, rel, r)
    return resources
def _decode_ini_bytes(data):
    for codec in ("utf-8-sig", "cp1252", "mbcs"):
        with suppress(UnicodeDecodeError, LookupError):
            text = data.decode(codec)
            if codec != "mbcs" or not any(0x80 <= ord(ch) <= 0x9F for ch in text): return text
    raise UnicodeDecodeError("utf-8", data, 0, min(1, len(data)), "no supported INI text encoding")
def _lenient_main_ini(data):
    lines, section, seen = [], None, set()
    for line in _decode_ini_bytes(data).splitlines():
        s = line.strip()
        if not s or s.startswith((";", "#")): continue
        if s.startswith("[") and (close := s.find("]")) > 1 and s[1:close].strip():
            section = s[1:close].strip()
            lines.append("[" + section.casefold() + "]")
        elif section is not None and "=" in line:
            key, val = line.split("=", 1)
            if (name := key.strip()) and (ident := (section.casefold(), name.casefold())) not in seen:
                seen.add(ident)
                lines.append(name + "=" + val)
    return "\n".join(lines) + "\n"
def _runtime_settings(ctx):
    parser, main = configparser.ConfigParser(interpolation=None, strict=False), ctx.profile_dir / "Skyrim.ini"
    if not main.is_file() and getattr(ctx, "ini", None): main = ctx.ini / "Skyrim.ini"
    paths = ([ctx.game / "Skyrim_Default.ini"] if not main.is_file() and getattr(ctx, "game", None) else []) + ([main] if main.is_file() else [])
    paths.extend((ctx.profile_dir / "SkyrimCustom.ini", ctx.profile_dir / "initweaks.ini"))
    inputs = {}
    for p in paths:
        if p.is_file():
            raw = p.read_bytes()
            inputs[str(p)] = sha256_bytes(raw)
            parser.read_string(_lenient_main_ini(raw))
    if (lang := parser.get("general", "sLanguage", fallback="ENGLISH").casefold()) != "english": raise ValueError("CHT fill requires runtime sLanguage=ENGLISH")
    arcs = [n.strip() for k in ("sResourceArchiveList", "sResourceArchiveList2") for n in parser.get("archive", k, fallback="").split(",") if n.strip()]
    return {"language": lang, "configured_archives": arcs, "ini_inputs": inputs, "ini_ignored": []}
def _data_folders(mo2, enabled, game):  # lowest priority first
    return ([(GAME_LABEL, Path(game) / "Data")] if game else []) + [(m, Path(mo2) / "mods" / m) for m in enabled] + [("(overwrite)", Path(mo2) / "overwrite")]
def runtime_resources(ctx, enabled, order):
    settings = _runtime_settings(ctx)
    archives, plugin_inis = {}, {}
    for owner, folder in _data_folders(ctx.mo2, enabled, ctx.game):
        if folder.is_dir():
            for p in sorted(folder.iterdir()):
                if p.is_file() and p.suffix.casefold() == ".bsa": archives[p.name.casefold()] = (owner, p)
                elif p.is_file() and p.suffix.casefold() == ".ini": plugin_inis[p.name.casefold()] = p
    names = list(settings["configured_archives"])
    for plugin in order:
        stem = Path(plugin).stem.casefold()
        if ini := plugin_inis.get(stem + ".ini"):
            raw = ini.read_bytes()
            settings["ini_inputs"][str(ini)] = sha256_bytes(raw)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read_string(_decode_ini_bytes(raw))
                names.extend(n.strip() for sec in parser.sections() if sec.casefold() == "archive" for k in ("sResourceArchiveList", "sResourceArchiveList2") for n in parser.get(sec, k, fallback="").split(",") if n.strip())
            except (configparser.Error, UnicodeDecodeError) as exc: settings["ini_ignored"].append({"path": str(ini), "reason": type(exc).__name__})
        names.extend((stem + ".bsa", stem + " - textures.bsa"))
    found, settings["loaded_archives"] = defaultdict(list), []
    for key in reversed(list(dict.fromkeys(reversed([n.casefold() for n in names])))):
        if key in archives:
            owner, p = archives[key]
            settings["loaded_archives"].append({"mod": owner, "path": str(p)})
            for rel, res in _bsa_resources(p, all_pex=(owner == FILL_MOD), scripts=True).items(): found[rel].append((owner, res))
    for rel, chain in _loose_providers(ctx.mo2, enabled, ctx.game).items(): found[rel].extend(chain)
    return _with_notifying_pex(found, ctx.mo2), settings
def resource_providers(mo2, enabled_lowest_first, game=None): return _with_notifying_pex(_loose_providers(mo2, enabled_lowest_first, game), mo2)
def _loose_providers(mo2, enabled_lowest_first, game=None):
    found = defaultdict(list)
    def child(folder, name): return d if folder and (d := _child(folder, name)) and d.is_dir() else None
    for name, folder in _data_folders(mo2, enabled_lowest_first, game):
        if not folder.is_dir(): continue
        def add(rel, p): found[rel.casefold()].append((name, p))
        for p in (strings.rglob("*") if (strings := child(folder, "strings")) else ()):
            if p.is_file() and p.suffix.casefold() in (".strings", ".dlstrings", ".ilstrings"): add("strings/" + p.relative_to(strings).as_posix(), p)
        interface = child(folder, "interface")
        for p in (interface.rglob("*.txt") if interface else ()):
            if name == FILL_MOD or _TRANSLATION_FILE.match(("interface/" + p.relative_to(interface).as_posix()).casefold()): add("interface/" + p.relative_to(interface).as_posix(), p)
        tween = child(interface, "tweenoptions")
        for sub, prefix in ((tween, "interface/tweenoptions/"), (child(tween, "categories"), "interface/tweenoptions/categories/")):
            for p in (sub.glob("*.json") if sub else ()): add(prefix + p.name, p)
        for p in ((scripts.rglob("*.pex") if name == FILL_MOD else scripts.glob("*.pex")) if (scripts := child(folder, "scripts")) else ()):
            if p.is_file(): add("scripts/" + p.relative_to(scripts).as_posix(), p)
        for p in filter(Path.is_file, folder.glob("*_DESC.ini")): add(p.name, p)  # Description Framework, Data root only
        for sub in (cfg.iterdir() if (cfg := child(child(folder, "mcm"), "config")) else ()):
            if sub.is_dir() and (target := _child(sub, "config.json")) and target.is_file(): add(f"mcm/config/{sub.name}/config.json", target)
        plugins = child(child(folder, "skse"), "plugins")
        for pat in (_skse_ui()["files"] if plugins else ()):
            *dirs, leaf = pat[len("skse/plugins/"):].split("/")
            d = plugins
            for part in dirs: d = child(d, part)
            for p in (d.iterdir() if d else ()):
                if p.is_file() and fnmatch.fnmatchcase(p.name.casefold(), leaf): add("/".join(("skse/plugins", *dirs, p.name)), p)
    return dict(found)
def active_plugins(profile): return [x for x in active_plugins_list(profile) if x]
class _ModRow:
    def __init__(self, name): self.name, self.surfaces, self.plugins, self.samples, self.problems = name, {}, [], [], []
    def count(self, surface, key): self.surfaces.setdefault(surface, {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0})[key] += 1
    def sample(self, plugin, formid, record, subrecord, text, source=None):
        if len(self.samples) < SAMPLE_LIMIT: self.samples.append({"plugin": plugin, "formid": formid, "record": record, "subrecord": subrecord, "text": text[:120], **({"strings": source} if source else {})})
    def totals(self):
        out = {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0}
        for row in self.surfaces.values():
            for k, v in row.items(): out[k] += v
        return out
    def as_dict(self):
        t = self.totals()
        untrans = t["EN"] + t["CHS"]
        judged = t["CHT"] + untrans + t["JA"]
        return {"mod": self.name, "plugins": sorted(self.plugins), "untranslated": untrans, "japanese_source": t["JA"], "percent_cht": round(100.0 * t["CHT"] / judged, 2) if judged else None, "totals": t, "surfaces": self.surfaces, "samples": self.samples, "problems": self.problems}
def _decode_data(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"): return raw.decode("utf-16")
    if b"\0" in raw[:200]: return raw.decode("utf-16-le", "replace")
    try: return raw.decode("utf-8-sig")
    except UnicodeDecodeError: return decode_text(raw)
_TXT_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)?")
def _txt_lines(text, keepends=False): return [m.group(0) if keepends else m.group(0).rstrip("\r\n") for m in _TXT_LINE.finditer(text) if m.group(0)]
def _translation_txt_pairs(data):
    return [(ln.partition("\t")[0].strip().casefold(), ln.partition("\t")[2].rstrip("\r\n")) for raw_ln in _txt_lines(_decode_data(data)) if (ln := raw_ln.lstrip("\ufeff")).startswith("$") and "\t" in ln]
def _parse_translation_txt_data(data):
    out = {}
    for k, v in _translation_txt_pairs(data): out.setdefault(k, v)
    return out
def parse_translation_txt(path): return _parse_translation_txt_data(path.read_bytes())
_MISSING_TRANSLATION_KEYS = {"quicklootie_english.txt": (("$qlie_SortRule_Enchanted", "Enchanted Items"),),
    "i4iconaddon_english.txt": (("$MagicWind", "Wind"),),
    "translate_english.txt": (("$CSKILLS", "Custom Skills"), ("$hint_cskill", "Custom Skills"), ("$leftbumper_hint", "Previous Page"),
        ("$rightbumper_hint", "Next Page"), ("$RDOStartingUpMsg", "RDO: Initializing dialogue overhaul..."),
        ("$RDOUpdatedToNewestVersion", "RDO: Updated to the newest version."), ("$RDOCombatHotKeyNotification", "RDO: Stopping combat."))}
def _keyed_lines(text): return [(k.strip(), v) for ln in _txt_lines(text) if (s := ln.lstrip("\ufeff")).startswith("$") and "\t" in s for k, _, v in [s.partition("\t")]]
def add_missing_translation_keys(data, name, lower=()):
    if not (missing := (*_MISSING_TRANSLATION_KEYS.get(name.casefold(), ()), *lower)) or not data.startswith(b"\xff\xfe"): return data
    text, lines = data[2:].decode("utf-16-le"), {}
    have = {k.casefold() for k, _ in _keyed_lines(text)}
    for k, v in missing: lines.setdefault(k.casefold(), f"{k}\t{v}\r\n")
    extra = "".join(line for k, line in lines.items() if k not in have)
    return data + (("" if not text or text.endswith(("\n", "\r")) else "\r\n") + extra).encode("utf-16-le") if extra else data
def _has_pua(text): return any(0xE000 <= ord(c) <= 0xF8FF for c in text)
def _clean_txt_bytes(raw):
    if not raw.startswith(b"\xff\xfe"): return False
    try: raw[2:].decode("utf-16-le")
    except UnicodeDecodeError: return False
    pairs = _translation_txt_pairs(raw)
    return bool(pairs) and not any(is_mojibake_text(v) or _has_pua(v) for _, v in pairs)
def translation_source(sc, rel, path):
    """The winning file plus the lines only the copies below it have: a translation made for an older version must not take the words of a new option away."""
    raw, lower = path.read_bytes(), []
    chain = [below for mod, below in reversed(sc.providers.get(rel, ())) if mod != FILL_MOD and below != path]
    if not raw.startswith(b"\xff\xfe"):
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
    if not data.startswith(b"\xff\xfe"): raise ValueError("Interface translation must have a UTF-16LE BOM")
    parts, changed, offset, occ = [data[:2]], {}, 2, defaultdict(int)
    for line in _txt_lines(data[2:].decode("utf-16-le"), keepends=True):
        enc, content = line.encode("utf-16-le"), line.rstrip("\r\n")
        raw_key, sep, val = content.partition("\t")
        key = raw_key.lstrip("\ufeff")
        k_cf = key.strip().casefold()
        if key.startswith("$") and sep:
            n, occ[k_cf] = occ[k_cf], occ[k_cf] + 1
            rep = fn(k_cf, val, n) if with_occ else fn(k_cf, val)
        else: rep = None
        if rep is None or rep == val: parts.append(data[offset:offset + len(enc)])
        else:
            if check_delims and any(c in rep for c in ("\r", "\n", "\t", "\0")): raise ValueError("Interface replacement contains a line/column delimiter")
            pfx, sfx = len((raw_key + sep).encode("utf-16-le")), len(content.encode("utf-16-le"))
            parts.extend((data[offset:offset + pfx], rep.encode("utf-16-le"), data[offset + sfx:offset + len(enc)]))
            changed[k_cf] = rep
        offset += len(enc)
    return b"".join(parts), changed
def fill_translation_txt(data, dictionary, *, allow_empty=False, name="", official=None):
    def text(k, v): return _ui_override(name, k, official) or _translation_for(v, dictionary, "translation_txt")
    return _rewrite_translation_txt(data, text if dictionary or allow_empty else lambda _k, _v: None, check_delims=True)
_MCM_TEXT_KEYS = frozenset({"text", "help", "pagedisplayname", "displayname", "label", "title", "description", "tooltip"})
def _load_json_dups(raw):
    dups = []
    def hook(pairs):
        d = {}
        for k, v in pairs:
            if k in d: dups.append((k, d[k]))
            d[k] = v
        return d
    return json.loads(raw, object_pairs_hook=hook), dups
def _mcm_visit(node, fn):
    """Replace every display text of a config.json tree with fn(text), in document order."""
    if isinstance(node, dict):
        for k, it in node.items():
            low = str(k).casefold()
            if isinstance(it, str) and low in _MCM_TEXT_KEYS: node[k] = fn(it)
            elif low == "options" and isinstance(it, list): node[k] = [fn(x) if isinstance(x, str) else x for x in it]
            else: _mcm_visit(it, fn)
    elif isinstance(node, list):
        for it in node: _mcm_visit(it, fn)
def mcm_display_strings(node):
    out = []
    _mcm_visit(node, lambda text: out.append(text) or text)
    return out
PEX_NOTIFICATIONS = {k.casefold(): tuple(v) for k, v in ((read_json_or(PEX_NOTIFICATIONS_PATH, {}) or {}).get("scripts") or {}).items()}
_PEX_OP_ARGS = {0: 0, 1: 3, 2: 3, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3, 9: 3, 10: 2, 11: 2, 12: 2, 13: 2, 14: 2, 15: 3, 16: 3, 17: 3, 18: 3, 19: 3, 20: 1, 21: 2, 22: 2, 26: 1, 27: 3, 28: 3, 29: 3, 30: 2, 31: 2, 32: 3, 33: 3, 34: 4, 35: 4, 36: 3, 37: 1, 38: 3, 39: 3, 40: 5, 41: 5, 42: 3, 43: 3, 44: 1, 45: 3, 46: 1, 47: 5}
_PEX_VARIADIC = {23: 3, 24: 2, 25: 3}
def pex_notification_literals_for(script):
    key = script.casefold()
    return PEX_NOTIFICATIONS.get(key, ()) + tuple(lit for pfx, lits in PEX_NOTIFICATIONS.items() if pfx.endswith("__") and key.startswith(pfx) for lit in lits)
_PEX_MENU = re.compile(r"add(?:header|text|toggle|slider|menu|color|keymap|input)option(st)?|setinfotext|settitletext|showmessage|setmenudialogoptions|set(?:text|menu)optionvalue(st)?", re.I)  # SkyUI menu page calls
_PEX_NOTIFY, _PEX_NAME = re.compile(rb"notification|messagebox|" + _PEX_MENU.pattern.encode(), re.I), re.compile(r"[\w:$.#\[\]-]*")
_PEX_TAG = re.compile(r"""^['"](?:\s+\w+=['"][^'"<>]*['"]?)*\s*(?:/?>|$)|</?\w[^>]*(?:>|$)""")  # a tag, its cut-off head or its tail
_PEX_PATH = re.compile(r"[\w. -]*(?:\\[\w. -]*)+")
_PEX_DEBUG = re.compile(r"ERROR:Failed to start zzz\w+|Initiating (?:\w+ Alias|Wuuthrad)|CWFortSiege Stage 100|(?:Done )?Setting Enemy Forts to be cleared of bandits and ready for missions\..*")  # VIGILANT, Zim, USSEP
def _pex_notify_literals(data):
    """Literals of a compiled script that reach only a notification, a message box or a menu page, directly, through string building or as an entry of a list."""
    if not _PEX_NOTIFY.search(data): return ()
    try: functions, members, names = _pex_parse(data)
    except (IndexError, ValueError, struct.error): return ()
    held, size = defaultdict(set), None
    for name, text in members: held[name.casefold()].add(text)
    while size != (size := sum(map(len, held.values()))):  # until no variable gains a literal
        shown, used, menu, tabs = set(), set(), set(), set()
        for _name, _calls, _lits, code in functions:
            temps, pages, now = {}, set(), set()  # now: temporaries that hold the open page
            def texts(arg): return {arg[1]} if arg[0] == 2 else temps.pop(arg[1].casefold(), None) or held.get(arg[1].casefold(), ()) if arg[0] == 1 else ()  # a compiler temporary is read once
            for op, args in code:
                name = str(args[0][1]).casefold() if args else ""
                if op in (13, 14, 27, 32) or op == 33 and name not in pages:  # assign, cast, strcat, one entry read from or written to a list
                    got = {x for a in args[1 + (op == 33):2 if op == 32 else None] for x in texts(a)}
                    if name.startswith("::temp"): temps[name] = got
                    else: (used if name.startswith("::") else held[name]).update(got)  # ::x_var is a property: other scripts read it
                elif op == 33: tabs.update(texts(args[2]))
                elif op == 28 and name == "pages": pages.add(args[2][1].casefold())  # the list of tabs at the left of a menu
                elif op == 28 and name == "currentpage": now.add(args[2][1].casefold())
                elif op == 15: (tabs if any(a[0] == 1 and ((n := a[1].casefold()) in now or _name.casefold() == "onpagereset" and not n.startswith("::")) for a in args[1:]) else used).update(x for a in args[1:] for x in texts(a))
                elif op == 23 and (page := _PEX_MENU.fullmatch(name)):  # self, result and a state name are not text
                    for i, a in enumerate(args[1:]): (used if i < 2 or page[1] and i == 2 or page[2] and i > 2 else menu).update(texts(a))
                else: (shown if op == 25 and name == "debug" and args[1][1].casefold() in ("notification", "messagebox") else used).update(x for a in args for x in texts(a))
    def text(x):  # "$Key": its words stand in a translation file
        t = _PEX_TAG.sub("", x)
        if t.startswith("$") or not re.search(r"[^\W\d_]", html.unescape(t)) or _PEX_PATH.fullmatch(t) or _PEX_DEBUG.fullmatch(x): return False
        return not _PEX_NAME.fullmatch(t) or x.casefold() not in names and (x in tabs or x in menu and t.strip("[].:!?").isalpha() and not re.search(r"[a-z][A-Z]", t))  # shortcut: a single word of a notification may double as an identifier; list it in cht-pex-notifications.json once checked
    return tuple(sorted(filter(text, (shown | menu) - used | tabs)))  # the script compares a tab only with the open page: both change together
def pex_literals(script, data): return frozenset() if script.casefold() == "dbbigstringarrayexample" else frozenset((*pex_notification_literals_for(script), *_pex_notify_literals(data)))
def _with_notifying_pex(found, mo2):
    """Drop scripts whose winner shows no literal text; the kept chains stay whole, so the fill always copies the real winner."""
    memo = {}
    def shows(p):
        try: return b"onpagereset" in (raw := p.read_bytes()).lower() or bool(_pex_notify_literals(raw))
        except _READ_ERRORS: return False
    def notifies(src):  # answers for the whole archive or scripts folder are kept until one of its files changes
        if (box := src.archive if isinstance(src, _BSAResource) else src.parent) not in memo:
            items = [r for r in _bsa_resources(box, scripts=True).values() if r.name.endswith(".pex")] if box.is_file() else [p for p in box.glob("*.pex") if p.is_file()]
            stats = [(p.name, (st := p.stat()).st_size, st.st_mtime_ns) for p in ([box] if box.is_file() else items)]
            memo[box] = frozenset(_parsed(mo2, f"{box}|pex", stats, lambda: [p.name.casefold() for p in items if shows(p)]))
        return src.name.casefold() in memo[box]
    def keep(rel, chain):
        if not (m := _SCRIPT_REL.fullmatch(rel)) or pex_notification_literals_for(m[1]) or any(n == FILL_MOD for n, _ in chain): return True
        try: return chain[-1][0] != GAME_LABEL and notifies(chain[-1][1])  # the game's own scripts only show debug text
        except (OSError, ValueError, struct.error): return False
    return {rel: chain for rel, chain in found.items() if keep(rel, chain)}
def _pex_parse(data):
    """(functions, variables with a text, every name the script uses in lower case)."""
    (_, strings, pos), names = _pex_string_table(data), set()
    def text(idx): return strings[idx].decode("utf-8", "replace")
    def named(*ids): names.update(text(i).casefold() for i in ids)
    def u(fmt):
        nonlocal pos
        val = struct.unpack_from(fmt, data, pos)
        pos += struct.calcsize(fmt)
        return val[0] if len(val) == 1 else val
    def value():
        k = u(">B")
        if k not in (0, 1, 2, 3, 4, 5): raise ValueError("bad .pex value type")
        return (k, None) if k == 0 else (k, u(">H" if k in (1, 2) else (">i" if k in (3, 4) else ">B")))
    if u(">B"):
        pos += 8
        for _ in range(u(">H")):
            named(*u(">HHH"))
            pos += 1
            lines = u(">H")
            pos += 2 * lines
    for _ in range(u(">H")): named(u(">HB")[0])
    found, variables = [], []
    def function(name):
        nonlocal pos
        named(u(">HHIB")[0])
        for _ in range(2):
            for _ in range(u(">H")): named(*u(">HH"))
        calls, lits, instrs = [], [], []
        for _ in range(u(">H")):
            op = u(">B")
            if op in _PEX_VARIADIC:
                args = [value() for _ in range(_PEX_VARIADIC[op])]
                args += [value() for _ in range(value()[1])]
                calls.append((op, [text(a[1]) for a in args if a[0] == 1]))
            elif op in _PEX_OP_ARGS: args = [value() for _ in range(_PEX_OP_ARGS[op])]
            else: raise ValueError("unknown .pex opcode")
            lits.extend(text(a[1]) for a in args if a[0] == 2)
            named(*(a[1] for a in args if a[0] == 1))
            instrs.append((op, [(a[0], text(a[1])) if a[0] in (1, 2) else a for a in args]))
        found.append((name, calls, lits, instrs))
    for _ in range(u(">H")):
        me, _, parent, _, _, state = u(">HIHHIH")
        named(me, parent, state)
        for _ in range(u(">H")):
            vn, kind, _ = u(">HHI")
            named(vn, kind)
            init = value()
            if init[0] == 2: variables.append((text(vn), text(init[1])))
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
        try: txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            out.append(raw)
            continue
        target = None
        if txt in wanted and (val := dictionary.get(txt) or dictionary.get(txt.strip())) and (val := taiwan_unify(val, surface="vmad")) not in (txt, txt.strip()):
            target = (txt[:len(txt) - len(txt.lstrip())] + val + txt[len(txt.rstrip()):]) if val.strip() == val else val
        if target is None or len(enc := target.encode("utf-8")) > 0xFFFF: out.append(raw)
        else:
            changed[txt] = target
            out.append(enc)
    return (data[:start] + struct.pack(">H", len(out)) + b"".join(struct.pack(">H", len(x)) + x for x in out) + data[end:], changed) if changed else (data, {})
_JSON_TOK = re.compile(r'"(?:[^"\\]|\\.)*"|[:{}\[\],]|true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?')
_INI_PAIR = re.compile(r'^([ \t]*("(?:[^"\\\r\n]|\\.)*"[ \t]*|[^;#\[\s"=][^=\r\n]*)=[ \t]*)([^\r\n]*)$')
def _rewrite_ini_values(text, swap):
    out = []
    for ln in _txt_lines(text, keepends=True):
        body = ln.rstrip("\r\n")
        if m := _INI_PAIR.fullmatch(body):
            v = m.group(3).rstrip(" \t")
            out.append(m.group(1) + swap(m.group(2).rstrip(" \t"), v) + m.group(3)[len(v):] + ln[len(body):])
        else: out.append(ln)
    return "".join(out)
def _rewrite_json_values(text, swap):
    json.loads(text)
    toks, parts, last = list(_JSON_TOK.finditer(text)), [], 0
    for i in range(2, len(toks)):
        if toks[i - 1].group() == ":" and toks[i - 2].group()[0] == '"' and toks[i].group()[0] == '"':
            if (new := swap(json.loads(toks[i - 2].group()), src := json.loads(toks[i].group()))) != src:
                parts.extend((text[last:toks[i].start()], json.dumps(new, ensure_ascii=False)))
                last = toks[i].end()
    return text if not parts else (lambda o: (json.loads(o), o)[1])("".join([*parts, text[last:]]))
_DESC_ROW = re.compile(r"(?P<key>[^|\r\n]+)\|(?P<text>[^|\r\n]*)(?P<tail>\|[^\r\n]*)?(?P<eol>\r\n|\r|\n|)")  # text ends at the next |
def parse_desc_ini(text):
    """Description Framework rows `<FormID>~<Plugin>|<Text>[|<Priority>]` or `<EditorID>|<Text>`; comments and blanks keep only raw."""
    rows = []
    for line in _txt_lines(text, keepends=True):
        m = None if line.lstrip().startswith(("#", ";")) else _DESC_ROW.fullmatch(line)
        prio = (p := re.fullmatch(r"\|(-?\d+)\s*", m["tail"] or "")) and p[1] if m else None
        rows.append({"raw": line, **({"key": m["key"], "text": m["text"], "priority": prio, "tail": m["tail"] or "", "eol": m["eol"]} if m else {})})
    return rows
def translate_desc_ini(text, dictionary):
    """(text, {source: target}): rows with a checked dictionary translation change; every other byte stays."""
    out, changed = [], {}
    for row in parse_desc_ini(text):
        src = row.get("text")
        # a line break or a | would split the row: the trailing fields stay byte for byte
        if src and (tgt := _translation_for(src, dictionary, "plugin")) and tgt != src and batch_problems(src, tgt) is None and not re.search(r"[\r\n|]", tgt):
            changed[src] = tgt
            row["raw"] = f"{row['key']}|{tgt}{row['tail']}{row['eol']}"
        out.append(row["raw"])
    return "".join(out), changed
def fill_desc_ini(data, dictionary):
    text, changed = translate_desc_ini(_decode_data(data), dictionary)
    return _bom(data) + text.encode("utf-8"), changed
def desc_ini_report(winners, limit=10):
    """Report only: winning *_DESC.ini rows ({rel: (mod, path)}) whose text is still English."""
    files, total, left = 0, 0, []
    for rel, (mod, path) in sorted(winners.items()):
        if not rel.endswith("_desc.ini") or "/" in rel: continue
        try: rows = [r for r in parse_desc_ini(_decode_data(Path(path).read_bytes())) if r.get("text")]
        except (OSError, ValueError): continue
        files, total = files + 1, total + len(rows)
        left += [{"mod": mod, "file": Path(path).name, "key": r["key"], "text": r["text"]} for r in rows if classify_source(r["text"]) in ("EN", "CHS") and not keep_source_text(r["text"])]
    return {"files": files, "total_entries": total, "english_left": len(left), "unique_english": len({r["text"] for r in left}), "samples": left[:limit]}
def fill_tween_json(data, dictionary):
    text, bom, changed = data.decode("utf-8-sig"), _bom(data), {}
    swap = lambda k, s: changed.setdefault(s, t) if k in ("menuName", "top", "left", "right", "bottom") and (t := _translation_for(s, dictionary, "tween_json")) is not None and t != s else s
    return bom + _rewrite_json_values(text, swap).encode("utf-8"), changed
def _skse_ui():
    return _config(SKSE_UI_CONFIG_PATH, lambda d: {"files": {k.casefold(): re.compile(v, re.I) for k, v in (d.get("files") or {}).items()}, "values": dict(d.get("values") or {}), "compare": {k.casefold(): v for k, v in (d.get("compare_equipment") or {}).items()}})
def skse_ui_pattern(rel): return next((p for k, p in _skse_ui()["files"].items() if fnmatch.fnmatchcase(rel.casefold(), k)), None)
def _direct_cht_entry(src, dictionary, surface, *, require_str=False):
    if not dictionary or src not in dictionary: return None
    if not isinstance(v := dictionary[src], str):
        if require_str: raise ValueError("MCM translation is not a string")
        return None
    return taiwan_unify(v, surface=surface) if (classify(v) == "CHT" and not _KANA.search(v) and not is_mojibake_text(v) and _placeholders(src) == _placeholders(v)) else None
def _ce_value_target(key, val):
    ce = _skse_ui()["compare"]
    if (low := key.strip().casefold()) in ce and (m := _CE_VALUE.fullmatch(val.strip())) is not None and classify_source(m.group(2)) == "EN":
        nv = m.group(1) + ce[low] + m.group(3)
        if classify(nv) == "CHT" and not _KANA.search(nv) and not is_mojibake_text(nv): return nv
    return None
def fill_skse_ui(data, rel, dictionary):
    pat, values, changed = skse_ui_pattern(rel), _skse_ui()["values"], {}
    is_mcm, is_ce = rel.casefold() == MCM_UNLOCKED_JSON.casefold(), rel.casefold() == CE_TRANSLATION_INI.casefold()
    bom, text = _bom(data), data.decode("utf-8-sig")
    def swap(key, val):
        if pat is None or not pat.search(key) or is_translation_key(val) or not val.strip() or _KANA.search(val): return val
        new = (_ce_value_target(key, val) if is_ce else None) or (values.get(val) if val in values else (_direct_cht_entry(val, dictionary, "skse_ui") if is_mcm and classify_source(val) == "ID" else _translation_for(val, dictionary, "skse_ui")))
        if new is None or new == val: return val
        changed[val] = new
        return new
    out = _rewrite_json_values(text, swap) if rel.casefold().endswith(".json") else _rewrite_ini_values(text, swap)
    return (bom + out.encode("utf-8"), changed) if changed else (data, {})
CE_TRANSLATION_INI, MCM_UNLOCKED_JSON = "SKSE/Plugins/CompareEquipmentNG_translation.ini", "SKSE/Plugins/MCM-Unlocked_UserData.json"
CE_TRANSLATIONS, _CE_VALUE = dict(_skse_ui()["compare"]), re.compile(r"((?:<(?!/)[^>]*>)*)([^<]*)((?:</[^>]*>)*)")
def fill_compare_translation_ini(data):
    bom, text, changed, out = _bom(data), data.decode("utf-8-sig"), {}, []
    for line in _txt_lines(text, keepends=True):
        body = line.rstrip("\r\n")
        key, sep, val = body.partition("=")
        nv = _ce_value_target(key, val) if sep and not body.lstrip().startswith("#") else None
        if nv is None: out.append(line)
        else:
            changed[key.strip().casefold()] = nv
            out.append(f"{key}={val[:len(val) - len(val.lstrip())]}{nv}{line[len(body):]}")
    return bom + "".join(out).encode("utf-8"), changed
def localize_compare_equipment_ini(mo2, backup_dir=None): return _localize_overwrite(mo2, CE_TRANSLATION_INI, fill_compare_translation_ini, backup_dir)
def localize_overwrite_ui_files(mo2, backup_dir=None, *, dictionary=None, dictionary_path=None):
    def mcm(raw):
        base = load_dictionary(ROOT / "config/cht-dictionary.json")
        d = ({**base, **load_dictionary(dictionary_path)} if dictionary_path else base) if dictionary is None else dictionary
        return fill_skse_ui(raw, MCM_UNLOCKED_JSON, dictionary if dictionary is not None else {**_id_exact_entries(d), **usable_dictionary(d)[0]})
    return localize_compare_equipment_ini(mo2, backup_dir) + _localize_overwrite(mo2, MCM_UNLOCKED_JSON, mcm, backup_dir) + _localize_overwrite(mo2, _DRP_INI, _patch_drp_ini, backup_dir)
def _localize_overwrite(mo2, rel, fill, backup_dir):
    path = Path(mo2) / "overwrite" / rel
    if not path.is_file() or path.is_symlink(): return 0
    try: data, changed = fill(raw := path.read_bytes())
    except ValueError: return 0
    if not changed: return 0
    if backup_dir is not None and not (bak := Path(backup_dir) / (path.name + ".orig")).exists():
        bak.parent.mkdir(parents=True, exist_ok=True)
        bak.write_bytes(raw)
    atomic_replace_bytes(path, data)
    return len(changed)
def fill_mcm_config(data, dictionary, *, allow_empty=False):
    bom, raw, changes = _bom(data), data.decode("utf-8-sig"), {}
    doc = _load_json_dups(raw)[0]
    def val(txt):
        if is_translation_key(txt) or not (dictionary or allow_empty) or _KANA.search(txt): return txt
        tr_txt = _direct_cht_entry(txt, dictionary, "mcm_config", require_str=True) if (dictionary and (classify_source(txt) in ("ID", "EN", "CHS") or _is_accented_latin(txt)) and txt in dictionary) else _translation_for(txt, dictionary, "mcm_config")
        if tr_txt is None or tr_txt == txt: return txt
        if not isinstance(tr_txt, str): raise ValueError("MCM translation is not a string")
        changes[txt] = tr_txt
        return tr_txt
    _mcm_visit(doc, val)
    return (bom + (json.dumps(doc, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else "")).encode("utf-8"), changes) if changes else (data, {})
FILL_MOD, FILL_NAME, _PLACEHOLDER = "ModOps - CHT Fill", "ModOps - CHT Fill.esp", _TAG
CONFLICT_PATCH_MOD, _FILL_PREFIX = "ModOps - Conflict Patch", Path(FILL_NAME).stem.casefold() + " - "
_CONFLICT_PATCH_NAME = re.compile(r"modops - conflict patch( \d+)?\.esp", re.IGNORECASE)
_UNSOUND = ("localized", "dups", "bad_groups", "errors")  # a fill record with any of these proves nothing
def _is_generated_fill(plugin):
    name = _low(plugin)
    return plugin["mod"] == FILL_MOD and (name == FILL_NAME.casefold() or (name.startswith(_FILL_PREFIX) and name.endswith(".esp")))
def _is_conflict_patch(plugin): return plugin["mod"] == CONFLICT_PATCH_MOD and _CONFLICT_PATCH_NAME.fullmatch(plugin["name"]) is not None
def conflict_patch_skip(plugins):
    last = {k: _is_conflict_patch(p) for p in plugins if p.get("mod") != FILL_MOD for k in _ids(p)}
    return {k for k, patch in last.items() if patch}
def conflict_patch_digest(records): return sha256_bytes("\n".join(f"{o}:{i:06X}" for o, i in sorted(records)).encode("utf-8"))
def conflict_patch_inputs(visible, active):
    parts, records = [], set()
    for name in active:
        if (it := visible.get(name.casefold())) and it.get("provider") == CONFLICT_PATCH_MOD and _CONFLICT_PATCH_NAME.fullmatch(it["name"]):
            parts.append([it["name"], hash_file(p := Path(it["path"]))])
            records |= read_plugin_text(p)["records"]
    return {"plugins": parts, "records": len(records), "skip_sha256": conflict_patch_digest(records)}
def _fill_source_prefix_matches(fill, source):
    if not (isinstance(fill, dict) and isinstance(source, dict) and all(k in source for k in ("name", "mod", "record")) and _is_generated_fill(fill) and not _is_generated_fill(source)): return False
    masters, own = fill["record"].get("masters", ()), source["record"].get("masters", ())
    idx, name = len(own), _low(fill)
    return (idx < len(masters) and tuple(n.casefold() for n in masters[:idx]) == tuple(n.casefold() for n in own)
            and masters[idx].casefold() == _low(source)
            and name in (FILL_NAME.casefold(), f"{Path(FILL_NAME).stem} - {Path(source['name']).stem}{Path(FILL_NAME).suffix}".casefold(),
                         f"{Path(FILL_NAME).stem} - {source['name']}{Path(FILL_NAME).suffix}".casefold()))
def _original_fill_sources(parsed, final):
    original = {k: pos for pos, p in enumerate(parsed) if p.get("mod") != FILL_MOD for k in _ids(p)}
    fill_sources, sources, pg, by_name = {}, {}, {"WRLD": 1, "CELL": 6, "DIAL": 7}, defaultdict(list)
    for sp, s in enumerate(parsed): by_name[str(s.get("name")).casefold()].append(sp)  # a source is named in the fill's masters: only those can match
    for key, pos in final.items():
        if not _is_generated_fill(fill := parsed[pos]): continue
        if pos not in fill_sources:
            if any(map(fill["record"].get, _UNSOUND)): fill_sources[pos] = None
            else:
                cands = sorted((len(s["record"]["masters"]), sp) for sp in {sp for m in fill["record"]["masters"] for sp in by_name.get(m.casefold(), ())} if _fill_source_prefix_matches(fill, s := parsed[sp]) and _ids(fill) <= _ids(s) and any(original.get(k) == sp for k in _ids(fill)))
                fill_sources[pos] = cands[0][1] if cands and (len(cands) == 1 or cands[0][0] != cands[1][0]) else None
        spos, opos = fill_sources[pos], original.get(key)
        if spos is not None and opos is not None:
            frt, ort, srt = fill["record"].get("rtypes") or {}, parsed[opos]["record"].get("rtypes") or {}, parsed[spos]["record"].get("rtypes") or {}
            if opos == spos:
                if not (frt and ort) or (frt.get(key) is not None and frt.get(key) == ort.get(key)): sources[key] = opos
            elif parsed[opos]["name"].casefold() in {n.casefold() for n in fill["record"]["masters"][len(parsed[spos]["record"]["masters"]) + 1:]} and (rt := frt.get(key)) in pg and ort.get(key) == srt.get(key) == rt:
                if any(original.get(ck) == spos and frt.get(ck) is not None and frt.get(ck) == srt.get(ck) for ck in ((fill["record"].get("parents") or {}).get((pg[rt], *key), set()) & (parsed[spos]["record"].get("parents") or {}).get((pg[rt], *key), set()))):
                    sources[key] = opos
    return sources
def _placeholders(text): return sorted(_PLACEHOLDER.findall(text))
class _Strings:
    def __init__(self, providers): self.providers, self.cache = providers, {}
    def _file(self, plugin, kind, mod):
        chain = self.providers.get(_strings_rel(plugin, kind), ())
        return (chain[-1] if chain else None) if mod is None else next(((o, p) for o, p in reversed(chain) if o == mod), None)
    def table(self, plugin, kind, mod=None):
        key = (plugin.casefold(), kind, mod)
        if key not in self.cache:
            hit = self._file(plugin, kind, mod)
            try: self.cache[key] = (parse_strings(hit[1].read_bytes(), kind), hit[1].name) if hit else None
            except (OSError, ValueError, struct.error): self.cache[key] = None
        return self.cache[key]
    def lookup(self, plugin, sid, kind, mod=None):
        tbl = self.table(plugin, kind, mod)
        return (tbl[0][sid], tbl[1]) if tbl and sid in tbl[0] else (None, None)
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
    if prior is not None:  # a rescan of the same profile with new validated targets: its plugins, order and resources stand
        (sc := Scan()).__dict__.update({k: getattr(prior, k) for k in ("ctx", "game", "enabled", "priority", "visible", "load_order", "providers", "runtime")}, cache={})
        return sc, list(sc.load_order)
    from modops import BASE_MASTERS
    from modops_conflicts import ordered_mods, plugin_paths
    sc = Scan()
    sc.ctx, sc.game, sc.enabled, sc.cache = ctx, getattr(ctx, "game", None), ordered_mods(ctx.profile_dir), {}
    sc.priority = {m: i for i, m in enumerate(sc.enabled)}
    sc.visible = plugin_paths(ctx.mo2, ctx.game, sc.enabled) | {n.casefold(): {"name": n, "path": Path(p), "provider": FILL_MOD} for n, p in extra}
    implicit, ptxt, order, seen = _implicit_plugins(ctx), ctx.profile_dir / "plugins.txt", [], set()
    listed = {l.strip().lstrip("*").strip().casefold() for l in ptxt.read_text(encoding="utf-8-sig").splitlines() if l.strip() and not l.lstrip().startswith("#")} if ptxt.is_file() else set()
    for name in [*BASE_MASTERS, *[p for p in implicit if p.casefold() not in listed and p.casefold() in sc.visible], *active_plugins(ctx.profile_dir), *(n for n, _ in extra)]:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            order.append(name)
    order = effective_load_order(order, sc.visible, implicit=implicit)
    sc.load_order = list(order)
    sc.providers, sc.runtime = runtime_resources(ctx, sc.enabled, [n for n in order if n.casefold() in sc.visible])
    for rel, path in extra_resources: sc.providers.setdefault(_resource_path(rel), []).append((FILL_MOD, Path(path)))
    return sc, order
def _tab_stays(sc, plugin, key, tab):
    """A tab of a mod menu keeps its name when the menu's script uses the same word as a name of its own or cannot be read: page and script must change together."""
    if (script := plugin["record"].get("tabs", {}).get(key)) is None: return False
    try: return tab.casefold() in _pex_parse(sc.providers[f"scripts/{script}.pex"][-1][1].read_bytes())[2]
    except (KeyError, *_READ_ERRORS): return True
def _skip_vmad_modname(sc, mod, txt):
    if (info := getattr(sc, "_mcm_info", None)) is None:
        mods, names = set(), set()
        for rel, ch in (getattr(sc, "providers", None) or {}).items():
            if rel.startswith("mcm/config/") and rel.endswith("/config.json") and len(parts := rel.split("/")) >= 4 and (non_fill := [(m, p) for m, p in ch if m != FILL_MOD]):
                mods.update(m for m, _ in non_fill)
                names.add(re.sub(r"[\s_\-]+", "", parts[2].casefold()))
                with suppress(OSError, ValueError, AttributeError):
                    if isinstance(mn := _load_json_dups(_decode_data(non_fill[-1][1].read_bytes()))[0].get("modName"), str): names.add(re.sub(r"[\s_\-]+", "", mn.casefold()))
        info = sc._mcm_info = (mods, names)
    return mod in info[0] or re.sub(r"[\s_\-]+", "", txt.casefold()) in info[1]
def iter_skse_tween_values(rel, path, *, fallback=False):
    raw = lambda: path if isinstance(path, (bytes, bytearray)) else path.read_bytes()
    dec = lambda b: _decode_data(b) if fallback else b.decode("utf-8-sig")
    if _TWEEN_REL.fullmatch(rel):
        vals = []
        _rewrite_json_values(dec(raw()), lambda k, v: (vals.append((k, v)) or v) if k in ("menuName", "top", "left", "right", "bottom") else v)
        return "tween_json", vals
    if rel.startswith("skse/plugins/") and (pat := skse_ui_pattern(rel)) is not None:
        txt, vals = dec(raw()), []
        if rel.endswith(".json"): _rewrite_json_values(txt, lambda k, v: (vals.append((k, v)) or v) if pat.search(k) else v)
        else: _rewrite_ini_values(txt, lambda k, v: (vals.append((k, v)) or v) if pat.search(k) else v)
        return "skse_ui", vals
    return None, ()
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
    sc.strings = _Strings(sc.providers) if prior is None else prior.strings
    sc.validated_targets, validated_targets, rows, sc.parsed, missing, sc.plugin_texts = validated_targets, validated_targets or {}, {}, [], [], {} if prior is None else prior.plugin_texts
    def row(mod): return rows.setdefault(mod, _ModRow(mod))
    for name in order:
        if (info := sc.visible.get(name.casefold())) is None:
            if name not in BASE_MASTERS: missing.append(name)
            continue
        rec = _plugin_text(sc.plugin_texts, info["path"], (mod := info["provider"] or GAME_LABEL) == FILL_MOD, mo2=getattr(ctx, "mo2", None))
        row(mod).plugins.append(info["name"])
        row(mod).problems.extend(f"{info['name']}: {e}" for e in rec["errors"][:5])
        sc.parsed.append({"name": info["name"], "mod": mod, "path": info["path"], "record": rec})
    final = {k: pos for pos, p in enumerate(sc.parsed) for k in _ids(p)}
    if prior is not None and len(prior.parsed) == len(sc.parsed) and all(a["record"] is b["record"] and a["mod"] == b["mod"] for a, b in zip(prior.parsed, sc.parsed)):
        for k in ("record_winners", "fill_source_positions", "original_winners", "fill_record_winners", "patch_skip", "ja_plugins"): setattr(sc, k, getattr(prior, k))  # same parsed plugins, same winners
    else:
        sc.record_winners = {k: sc.parsed[pos]["path"] for k, pos in final.items()}
        sc.fill_source_positions = _original_fill_sources(sc.parsed, final)
        sc.original_winners = {k: pos for pos, p in enumerate(sc.parsed) if p.get("mod") != FILL_MOD for k in _ids(p)}
        sc.fill_record_winners = {k: sc.parsed[pos]["path"] for k, pos in sc.original_winners.items()}
        sc.patch_skip, sc.ja_plugins = conflict_patch_skip(sc.parsed), japanese_plugins(sc.parsed)
    sc.refill_gaps, sc.gaps, sc.japanese_gaps, sc.heal_gaps, sc.accent_gaps, sc.cht_winners, last_clean, clean_by_edid, ucfg = [], [], [], [], [], [], {}, {}, _unify()
    sc.plugin_classes, sc.plugin_nonprose, sc.occurrences = defaultdict(lambda: defaultdict(int)), defaultdict(list), defaultdict(list)
    ja_plugins = sc.ja_plugins
    def source_gap(plugin, pos, origin, oid, rtype, sub, n, val, txt, cls, sfile):
        pn, raw_ed = plugin["name"], (plugin["record"].get("edids") or {}).get((origin, oid))
        return {"mod": plugin["mod"], "surface": "vmad" if sub == "VMAD" else "plugin_text", "plugin": pn, "formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub,
                "n": n, "text": txt, "class": cls, "strings": sfile, "parsed": pos, "origin": origin, "object_id": oid,
                **({"edid": raw_ed.decode("utf-8", "replace")} if isinstance(raw_ed, bytes) and raw_ed else {}),
                "string_id": val if isinstance(val, int) else None,
                "strings_path": _strings_rel(pn, strings_kind(rtype, sub)) if isinstance(val, int) else None}
    def add_surf_gap(t_row, mod, surface, rel, formid, rec_t, sub_t, txt, cls, n=0):
        t_row.count(surface, cls)
        if cls in ("EN", "CHS", "JA"):
            t_row.sample(rel, formid, rec_t, sub_t, txt)
            (sc.japanese_gaps if cls == "JA" else sc.gaps).append({"mod": mod, "surface": surface, "plugin": rel, "formid": formid, "record": rec_t, "subrecord": sub_t, "n": n, "text": txt, "class": cls, "strings": None})
    for pos, plugin in enumerate(sc.parsed):
        p_row, pname, is_fill = row(plugin["mod"]), plugin["name"], plugin["mod"] == FILL_MOD
        for fields in plugin["record"]["texts"]:
            origin, oid, rtype, sub, n, val = fields
            rkey, key, spos, sfile, srel = (origin, oid), (origin, oid, sub, n), sc.fill_source_positions.get((origin, oid)), None, None
            if isinstance(val, int):
                skind = strings_kind(rtype, sub)
                srel = _strings_rel(pname, skind)
                raw, sfile = sc.strings.lookup(pname, val, skind)
                if raw is None:
                    if final[rkey] == pos: p_row.count("plugin_text", "unresolved")
                    continue
            else: raw = val
            if rtype == "GMST" and _ASSET_TEXT.search(_cstr(raw)): continue
            txt = decode_text(raw)
            if sub == "VMAD" and (not raw or is_translation_key(txt) or _skip_vmad_modname(sc, sc.parsed[spos]["mod"] if is_fill and spos is not None else plugin["mod"], txt) or _tab_stays(sc, plugin, (origin, oid, n), txt)): continue
            pair = validated_targets.get("plugin_text", {}).get(key)
            if srel is not None: pair = validated_targets.get("localized_strings", {}).get((srel, val), pair)
            is_ja = (pname.casefold() in ja_plugins or str(origin).casefold() in ja_plugins) and not is_fill
            cls = scan_class(txt, pair, japanese_plugin=is_ja)
            if cls == "ID" and sub == "FULL" and not isinstance(val, int) and rtype in _CAMEL_NAME_RECORDS and _CAMEL_NAME.fullmatch(txt): cls = "EN"
            raw_bad, txt_moj = (not is_fill and not isinstance(val, int) and _decode_utf8(val) is None and _is_corrupted_string(val)), (not is_fill and is_mojibake_text(txt))
            moj, clean, edid = txt_moj or raw_bad, last_clean.get(key), (None if is_fill else plugin["record"]["edids"].get(rkey))
            if moj and clean is None and edid and edid.lower().endswith(b"patched"): clean = clean_by_edid.get((rtype, edid[:-7].lower(), sub, n))
            uni = taiwan_unify(txt, surface="vmad" if sub == "VMAD" else "plugin", cfg=ucfg) if cls == "CHT" and not is_fill and not moj else txt
            raw_untr, raw_amb = (u := not is_fill and _raw_untrusted(raw, txt)), (u and not _raw_q_only(raw, txt))
            if cls in ("CHT", "CHS", "JA") and not is_fill and _is_truncated_utf8(raw): cls = "OTHER"
            if not is_fill:
                otxt, ocls, omoj = txt, cls, txt_moj or raw_untr
                if srel is not None and (w := sc.winners.get(srel)) is not None and w[0] == FILL_MOD:
                    omod = (_original(sc, srel) or (None,))[0]
                    oraw = sc.strings.lookup(pname, val, skind, omod)[0] if omod else None
                    otxt = decode_text(oraw) if oraw is not None else None
                    ocls, omoj = (scan_class(otxt, None, japanese_plugin=is_ja), is_mojibake_text(otxt) or _raw_untrusted(oraw, otxt)) if otxt is not None else (None, True)
                if not omoj:
                    if ocls in ("EN", "CHT", "CHS", "OTHER"):
                        last_clean[key] = (ocls, otxt)
                        if edid: clean_by_edid[(rtype, edid.lower(), sub, n)] = (ocls, otxt)
                    if ocls in ("EN", "ID", "CHT"): sc.occurrences[key].append((ocls, otxt))
            if cls == "CHT" and not is_fill and not isinstance(val, int) and sc.original_winners.get(rkey) == pos:
                sc.cht_winners.append(source_gap(plugin, pos, *fields, txt, cls, sfile))
            heal = {"corrupted_source": True, "clean": clean, "raw_corrupt": raw_bad, "raw_ambig": raw_amb} if moj else ({"unified": uni} if uni != txt else None)
            if final[rkey] != pos:
                if spos == pos or (sc.parsed[final[rkey]]["mod"] == FILL_MOD and sc.original_winners.get(rkey) == pos):
                    if heal or cls in ("EN", "CHS", "JA"): (sc.heal_gaps if heal else sc.refill_gaps).append({**source_gap(plugin, pos, *fields, txt, cls, sfile), **(heal or {}), **({"raw_ambig": True} if raw_amb else {})})
                    elif cls == "OTHER" and _is_accented_latin(txt): sc.accent_gaps.append(source_gap(plugin, pos, *fields, txt, cls, sfile))
                p_row.count("plugin_text", "overridden")
                continue
            if is_fill and spos is None:
                p_row.count("plugin_text", "unresolved" if cls in ("EN", "CHS", "JA") else cls)
                if cls in ("EN", "CHS", "JA") and not p_row.problems: p_row.problems.append(f"{pname}: generated override has no verified active source")
                continue
            src_p, src_pos = (sc.parsed[spos], spos) if is_fill else (plugin, pos)
            cur_gap, cur_row = source_gap(src_p, src_pos, *fields, txt, cls, sfile), row(src_p["mod"])
            if raw_amb: cur_gap["raw_ambig"] = True
            if heal: sc.heal_gaps.append({**cur_gap, **heal})
            cur_row.count("plugin_text", cls)
            sc.plugin_classes[cur_gap["plugin"].casefold()][cls] += 1
            if cls in ("ID", "OTHER"):
                if cls == "OTHER" and not moj and not is_fill and _is_accented_latin(txt): sc.accent_gaps.append(cur_gap)
                sc.plugin_nonprose[cur_gap["plugin"].casefold()].append({"plugin": cur_gap["plugin"], "formid": cur_gap["formid"], "record": rtype, "subrecord": sub, "class": cls, "text": txt})
            elif cls in ("EN", "CHS", "JA"):
                cur_row.sample(cur_gap["plugin"], cur_gap["formid"], rtype, sub, txt, sfile)
                (sc.japanese_gaps if cls == "JA" else sc.gaps).append(cur_gap)
    translations, mcm = [], []
    for rel, (mod, path) in sorted(sc.winners.items()):
        if (m := _SCRIPT_REL.fullmatch(rel)) and (src := _original(sc, rel)):
            try: wanted, before, after = pex_literals(m[1], raw := src[1].read_bytes()), _pex_string_table(raw)[1], _pex_string_table(path.read_bytes())[1]
            except (OSError, ValueError, struct.error): continue
            for i, (s, o) in enumerate(zip(before, after)):
                if _decode_utf8(s) in wanted and (txt := _decode_utf8(o)): add_surf_gap(row(src[0]), src[0], "pex_notifications", rel, f"#{i}", "pex", "literal", txt, scan_class(txt, validated_targets.get("pex_notifications", {}).get((rel, i))), i)
            continue
        if mod == FILL_MOD and (mod := (_original(sc, *((rel, _CS_EN) if rel == _CS_ZHTW else (rel,))) or (None,))[0]) is None: continue
        if (m := _TRANSLATION_FILE.match(rel)) and m.group(2) == "english":
            zh = sc.winners.get(rel[:-len("english.txt")] + "chinese.txt")
            entry = {"file": rel, "english_provider": mod, "chinese_provider": zh[0] if zh else None, "keys": 0, "missing_in_chinese": 0 if zh else None, "missing_samples": [], "problems": []}
            try: en_pairs, zh_m = _translation_txt_pairs(translation_source(sc, rel, path)), (parse_translation_txt(zh[1]) if zh else None)
            except (OSError, ValueError) as exc:
                entry["problems"].append(_err(exc))
                row(mod).problems.append(f"{rel}: {exc}")
                translations.append(entry)
                continue
            en_m, occ = {}, defaultdict(int)
            for k, v in en_pairs: en_m.setdefault(k, v)
            entry["keys"], t_row = len(en_m), row(mod)
            for k, v in en_pairs:
                n = occ[k]
                occ[k] += 1
                if zh_m is not None and k not in zh_m:
                    entry["missing_in_chinese"] += 1
                    if len(entry["missing_samples"]) < 10: entry["missing_samples"].append(k)
                add_surf_gap(t_row, mod, "translation_txt", rel, k, "txt", "value", v, scan_class(v, validated_targets.get("translation_txt", {}).get((rel, k, n))), n)
            entry["same_keys_in_chinese"] = zh_m is not None and set(zh_m) == set(en_m)
            translations.append(entry)
        elif rel.startswith("mcm/config/"):
            entry = {"file": rel, "provider": mod, "strings": 0, "cjk": 0, "keyed": 0}
            try: doc, mcm_dups = _load_json_dups(_decode_data(Path(path).read_bytes()))
            except (OSError, ValueError) as exc:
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
                        cls = scan_class(txt, validated_targets.get("mcm_config", {}).get((rel, ordinal)))
                        entry["cjk"] += cls in ("CHT", "CHS")
                        add_surf_gap(t_row, mod, "mcm_config", rel, "-", "json", "display text", txt, cls, ordinal)
            for txt in (t for dk, dv in mcm_dups for t in mcm_display_strings({dk: dv})):
                if txt.strip() and not is_translation_key(txt): add_surf_gap(t_row, mod, "mcm_config", rel, "-", "json", "display text", txt, scan_class(txt, None), -1)
            mcm.append(entry)
        else:
            if rel == _CS_EN and _CS_ZHTW in sc.winners: continue
            try: surf, vals = iter_skse_tween_values(rel, path)
            except UnicodeError:
                try: surf, vals = iter_skse_tween_values(rel, path, fallback=True)
                except (OSError, ValueError): surf = None
            except (OSError, ValueError): surf = None
            if surf:
                t_row = row(mod)
                for ordinal, (sk, sv) in enumerate(vals):
                    if isinstance(sv, str) and sv.strip() and not is_translation_key(sv): add_surf_gap(t_row, mod, surf, rel, sk, "skse" if surf == "skse_ui" else "tween", "value", sv, scan_class(sv, validated_targets.get(surf, {}).get((rel, ordinal))), ordinal)
    mods = sorted((r.as_dict() for r in rows.values()), key=lambda x: (-x["untranslated"], x["mod"].casefold()))
    counted = CLASSES + ("unresolved", "overridden")
    overall = {c: sum(m["totals"][c] for m in mods) for c in counted}
    judged, surfaces = overall["CHT"] + overall["EN"] + overall["CHS"] + overall["JA"], {}
    for m in mods:
        for sn, cnts in m["surfaces"].items():
            into = surfaces.setdefault(sn, {c: 0 for c in counted})
            for k, v in cnts.items(): into[k] += v
    for cnts in surfaces.values(): cnts["percent_cht"] = round(100.0 * cnts["CHT"] / j, 2) if (j := cnts["CHT"] + cnts["EN"] + cnts["CHS"] + cnts["JA"]) else None
    sc.report = {"schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed), "active_plugins_not_found": missing,
                 "overall": {**overall, "untranslated": overall["EN"] + overall["CHS"], "japanese_source": overall["JA"],
                             "identifier_skipped": overall["ID"], "percent_cht": round(100.0 * overall["CHT"] / judged, 2) if judged else None},
                 "surfaces": surfaces, "mods": mods, "translation_files": translations, "mcm_configs": mcm,
                 "japanese_source": japanese_report(sc), "seconds": round(time.monotonic() - started, 1)}
    return sc
def installed_language_options(ctx, mod):
    rec = read_json_or(Path(ctx.mo2) / "mods" / mod / ".modops-install.json", encoding="utf-8") if getattr(ctx, "mo2", None) else None
    return [str(o) for o in rec.get("fomod", ()) if re.search(r"(?i)language|lang ", str(o))] if isinstance(rec, dict) else []
def japanese_report(sc, *, samples=5):
    mods = {}
    for g in sc.japanese_gaps:
        r = mods.setdefault(g["mod"], {"count": 0, "plugins": defaultdict(int), "surfaces": defaultdict(int), "samples": []})
        r["count"], r["plugins"][g["plugin"]], r["surfaces"][g["surface"]] = r["count"] + 1, r["plugins"][g["plugin"]] + 1, r["surfaces"][g["surface"]] + 1
        if len(r["samples"]) < samples: r["samples"].append({k: g.get(k) for k in ("plugin", "formid", "record", "subrecord", "text")})
    for mod, r in mods.items():
        r.update(plugins=dict(sorted(r["plugins"].items())), surfaces=dict(sorted(r["surfaces"].items())), installed_language_options=installed_language_options(sc.ctx, mod), classification="japanese_source")
    return {"count": len(sc.japanese_gaps), "mods": dict(sorted(mods.items(), key=lambda kv: (-kv[1]["count"], kv[0].casefold())))}
def build_report(ctx): return scan_profile(ctx).report
def _nontext_records(path, own_origin):
    tf = {**_SUBS, **{k: frozenset((b"FULL", b"DESC")) for k in (b"ENCH", b"AVIF", b"LSCR", b"RACE", b"CLAS")}, b"QUST": _SUBS[b"QUST"] - {b"VMAD"}, b"GMST": frozenset()}
    def walk(mm, size):
        origins, res = [*_origins((hdr := read_tes4(mm, size))["masters"], path)[:-1], own_origin], {}
        for pos, kind, flags, fid, end, _d in iter_records(mm, size, hdr["start"]):
            if not fid: continue
            if (fid >> 24) >= len(origins) or (key := (origins[fid >> 24], fid & 0xFFFFFF)) in res: raise ValueError(f"unresolved or duplicate FormID {fid:08X} at {pos}")
            dg = hashlib.sha256(kind + struct.pack("<I", flags & ~0x40000))
            try:
                for tag, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if tag not in tf.get(kind, ()): dg.update(tag + struct.pack("<I", len(payload)) + payload)
            except _PARSE_ERRORS as exc: raise _record_error(path, kind, fid, pos, exc) from exc
            res[key] = dg.digest()
        return res
    return _open_plugin(path, walk)
def translation_fit(base_plugin_path, translated_plugin_path):
    bp, tp = Path(base_plugin_path), Path(translated_plugin_path)
    if any(re.fullmatch(r"(?:dyndolod|occlusion)\.(?:esp|esm|esl)", p.name.casefold()) for p in (bp, tp)): return {"fit": "STALE", "reasons": ["GENERATED_PLUGIN: load-order-generated plugin"], "counts": {}}
    base, other = plugin_index(bp), plugin_index(tp)
    if errors := [f"base: {e}" for e in base["errors"][:3]] + [f"translation: {e}" for e in other["errors"][:3]]: return {"fit": "UNKNOWN", "reasons": errors, "counts": {}}
    reasons, counts = [], {}
    ma, mb = {m.casefold() for m in base["masters"]}, {m.casefold() for m in other["masters"]}
    if ma != mb: reasons.append(f"masters differ: translation lacks {', '.join(sorted(ma - mb) or ['-'])}; adds {', '.join(sorted(mb - ma) or ['-'])}")
    elif [m.casefold() for m in base["masters"]] != [m.casefold() for m in other["masters"]]:
        return {"fit": "UNKNOWN", "reasons": ["master ordering differs; references cannot be compared safely"], "counts": {}}
    for label, a, b in (("new_records", base["own"], other["own"]), ("overrides", base["overrides"], other["overrides"])):
        dr, ad, rt = sorted(set(a) - set(b)), sorted(set(b) - set(a)), sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
        counts[label] = {"base": len(a), "translation": len(b), "dropped": len(dr), "added": len(ad), "retyped": len(rt)}
        reasons += [text for rows, text in ((dr, f"{label}: translation drops {len(dr)} of {len(a)}"), (ad, f"{label}: translation adds {len(ad)}"), (rt, f"{label}: {len(rt)} records changed type")) if rows]
    if not reasons:
        try: a, b = _nontext_records(bp, bp.name.casefold()), _nontext_records(tp, bp.name.casefold())
        except _READ_ERRORS as exc: return {"fit": "UNKNOWN", "reasons": [str(exc)], "counts": counts}
        changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
        counts["content_differences"] = len(changed)
        if changed: reasons.extend([f"CONTENT_DIFFERS: {len(changed)} overlapping records differ in non-text bytes/flags", *(f"{o}:{i:06X}" for o, i in changed[:5])])
    return {"fit": "STALE" if reasons else "MATCH", "reasons": reasons, "counts": counts}
def plugin_copies(sc):
    if "copies" not in sc.cache:
        chains, game = defaultdict(list), sc.ctx.game
        for mod, folder, prio in ([(GAME_LABEL, game / "Data", -1)] if game is not None else []) + [(m, sc.ctx.mo2 / "mods" / m, sc.priority[m]) for m in sc.enabled if m != FILL_MOD]:
            if folder.is_dir():
                for p in sorted(folder.iterdir()):
                    if p.is_file() and p.suffix.lower() in (".esp", ".esm", ".esl"): chains[p.name.casefold()].append({"name": p.name, "mod": mod, "path": p, "priority": prio})
        sc.cache["copies"] = {k: v for k, v in chains.items() if len(v) > 1}
    return sc.cache["copies"]
def _decoded_copy(sc, copy):
    if "texts" not in copy:
        rec, owner = _plugin_text(getattr(sc, "plugin_texts", {}), copy["path"], store=False, mo2=sc.ctx.mo2), copy["mod"]
        texts, counts, meta = {}, defaultdict(int), {}
        for origin, oid, rtype, sub, n, val in rec["texts"]:
            if (raw := sc.strings.lookup(copy["name"], val, strings_kind(rtype, sub), owner)[0] if isinstance(val, int) else val) is not None:
                txt = decode_text(raw)
                if _raw_untrusted(raw, txt): continue
                cls, key = source_class(txt), (origin, oid, sub, n)
                texts[key], meta[key], counts[cls] = (cls, txt), (rtype, rec.get("edids", {}).get((origin, oid))), counts[cls] + 1
        copy.update(record=rec, texts=texts, meta=meta, cht=counts["CHT"], en=counts["EN"])
    return copy
def fit_row(base, copy, copies):
    fit, top = translation_fit(base["path"], copy["path"]), max(copies, key=lambda c: c["priority"])
    return {"plugin": base["name"], "base_mod": base["mod"], "base_priority": base["priority"], "base_cht": base["cht"], "base_en": base["en"], "translation_mod": copy["mod"], "translation_priority": copy["priority"],
            "translation_cht": copy["cht"], "translation_en": copy["en"], "wins": copy["priority"] == top["priority"], "winner": top["mod"], "fit": fit["fit"], "reasons": fit["reasons"][:6]}
def fit_table(sc):
    rows = []
    for chain in sorted(plugin_copies(sc).values(), key=lambda c: c[0]["name"].casefold()):
        copies = [_decoded_copy(sc, c) for c in chain]
        base = min(copies, key=lambda c: (c["cht"], c["priority"]))
        for copy in copies:
            if copy is not base and copy["cht"] > base["cht"]: rows.append(fit_row(base, copy, copies))
    return sorted(rows, key=lambda r: (r["plugin"].casefold(), r["translation_priority"]))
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
    __setitem__, __delitem__ = _clear_tok(dict.__setitem__), _clear_tok(dict.__delitem__)
    update, pop, popitem, clear, __ior__ = _clear_tok(dict.update), _clear_tok(dict.pop), _clear_tok(dict.popitem), _clear_tok(dict.clear), _clear_tok(dict.__ior__)
    def setdefault(self, key, default=None):
        if key not in self: self._cache_token = None
        return super().setdefault(key, default)
_DICTIONARY_CACHE: dict[str, tuple[tuple, dict[str, str]]] = {}
def load_dictionary(path):
    path = Path(path)
    if not path.is_file(): return {}
    stamp = (str(path.resolve()), (st := path.stat()).st_mtime_ns, st.st_size)
    if (cached := _DICTIONARY_CACHE.get(stamp[0])) is None or cached[0] != stamp:
        data = read_json(path)
        entries = data.get("entries") if isinstance(data, dict) else None
        if not isinstance(entries, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in entries.items()): raise ValueError(f"{path}: 'entries' must map EN text to CHT text")
        cached = _DICTIONARY_CACHE[stamp[0]] = (stamp, entries)
    return _CachedDict(cached[1], stamp)
_USABLE_FILL_CACHE: dict[tuple, tuple[dict[str, str], list[dict[str, str]]]] = {}
def merge_dictionary(hand, harvested): return _CachedDict(hand, hand._cache_token) if not harvested and isinstance(hand, _CachedDict) and hand._cache_token is not None else {**harvested, **hand}
_SMALL_USABLE_CACHE: dict[tuple, tuple[dict[str, str], list[dict[str, str]]]] = {}
_REAL_UF = (owner_terms.apply, owner_terms.apply_table, owner_terms.load_rules, taiwan_unify, classify, classify_source, is_mojibake_text, _unify, SIMPLIFIED_ONLY)
def _is_real_uf(): return (owner_terms.apply, owner_terms.apply_table, owner_terms.load_rules, taiwan_unify, classify, classify_source, is_mojibake_text, _unify, SIMPLIFIED_ONLY) == _REAL_UF
def usable_dictionary(entries):
    ucfg = _unify()
    small = _is_real_uf() and isinstance(entries, dict) and len(entries) <= 256 and all(isinstance(k, str) and isinstance(v, str) for k, v in entries.items())
    if small and (hit := _SMALL_USABLE_CACHE.get(skey := (id(ucfg), tuple(entries.items())))) is not None: return dict(hit[0]), [dict(r) for r in hit[1]]
    usable, rejected = {}, []
    for en, cht in entries.items():
        rsn = ("kana (Japanese) text is not converted" if _KANA.search(en) or _KANA.search(cht) else
               "key is not plain English or Simplified Chinese text" if classify_source(en) not in ("EN", "CHS") and not _is_accented_latin(en) and not _CAMEL_NAME.fullmatch(en) else
               "value is not Traditional Chinese" if classify(cht) != "CHT" else "value contains mojibake or corrupted characters" if is_mojibake_text(cht) else "placeholders differ" if _placeholders(en) != _placeholders(cht) else None)
        if rsn: rejected.append({"en": en, "reason": rsn})
        else: usable[en] = taiwan_unify(cht, cfg=ucfg)
    for en, cht in list(usable.items()):
        if not _CJK_RE.search(en) and (na := en.translate(_ASCII_PUNCT)) != en and _placeholders(na) == _placeholders(cht): usable.setdefault(na, cht)
    if small:
        if len(_SMALL_USABLE_CACHE) >= 4096: _SMALL_USABLE_CACHE.clear()
        _SMALL_USABLE_CACHE[skey] = (dict(usable), [dict(r) for r in rejected])
    return usable, rejected
def _usable_fill_dictionary(sc, dictionary):
    extra = {}
    for attr in ("gaps", "refill_gaps", "heal_gaps"):
        for gap in (vals if isinstance(vals := getattr(sc, attr, None), (list, tuple)) else ()):
            if isinstance(txt := gap.get("text"), str) and not gap.get("raw_ambig") and txt not in dictionary and txt not in extra and "??" not in txt and not _KANA.search(txt) and not is_mojibake_text(txt) and (conv := _translation_for(txt, {})) is not None:
                extra[txt] = conv
    tok = dictionary._cache_token if isinstance(dictionary, _CachedDict) else None
    if tok is None: return usable_dictionary(owner_terms.apply_table({**dictionary, **extra} if extra else dictionary))
    key = (tok, id(owner_terms.apply_table), id(owner_terms.apply), tuple(id(r) for r in owner_terms.load_rules()), id(classify_source), id(classify), id(_unify()))
    if (base := _USABLE_FILL_CACHE.get(key)) is None:
        cp = None
        if _is_real_uf() and (pdir := __import__("os").environ.get("PYTHONPYCACHEPREFIX")):
            sig = sha256_json([tok, owner_terms.digest(), owner_terms.file_stamp(TAIWAN_UNIFY_PATH)[1:], owner_terms.file_stamp(Path(__file__))[1:], owner_terms.file_stamp(Path(s2twp.__file__))[1:]])[:20]
            cp = Path(pdir) / f"dbw-usable-{sig}.marshal"
            with suppress(OSError, ValueError, EOFError):
                if cp.is_file(): base = _USABLE_FILL_CACHE[key] = marshal.loads(cp.read_bytes())
        if base is None:
            base = _USABLE_FILL_CACHE[key] = usable_dictionary(owner_terms.apply_table(dictionary))
            if cp is not None:
                with suppress(OSError, ValueError): atomic_replace_bytes(cp, marshal.dumps(base), make_parents=True)
    if not extra: return dict(base[0]), [dict(r) for r in base[1]]
    eu, er = usable_dictionary(owner_terms.apply_table(extra))
    return {**base[0], **eu}, [dict(r) for r in base[1]] + er
_GLUED_EDID = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,}(?=[\u4e00-\u9fff])")
_NUMBER, _PERCENT, _ZH_DIGITS = re.compile(r"\d+(?:[.,\uff0c]\d+)*"), re.compile(r"(\d+(?:\.\d+)?)\s*[%％]"), "零一二三四五六七八九十"
def _forced_words():
    return _config(FORCED_WORDS_PATH, lambda d: {re.compile(k): tuple(re.compile(x, re.I) for x in v) for k, v in (d.get("words") or {}).items()})
_SHARE_WORD = re.compile(r"half|doubl|twice|tripl|quarter|percent|third|full|complete|\ball\b", re.I)
def _numbers_differ(src, out):
    given, shown = ({int(re.sub("[.,\uff0c]", "", x)) for x in _NUMBER.findall(t)} for t in (src, out))
    spelled = {_ZH_DIGITS.find(c) for c in out.replace("兩", "二")}
    if given - shown - spelled and not re.search("[十百千萬]|翻倍", out): return True
    return bool(set(_PERCENT.findall(out)) - set(_PERCENT.findall(src))) and not _SHARE_WORD.search(src)
_LINE_SMALL = frozenset("the and you that for are was this have with not but they your will can what".split())
def _line_words(text): return set(re.findall(r"[a-z]{3,}", text.lower())) - _LINE_SMALL
_OFFICIAL_LINES = {}
def know_official(entries):
    """The game's own lines: {Chinese: [words of its English]}, so that an old translation of a changed record is told from a right one."""
    _OFFICIAL_LINES.clear()
    for en, cht in (entries or {}).items():
        if isinstance(cht, str) and len(_CJK_RE.findall(cht)) >= 5: _OFFICIAL_LINES.setdefault(cht, []).append(_line_words(en))
@lru_cache(maxsize=1)
def _wrong_pairs(): return frozenset(read_json(ROOT / "config/cht-wrong-pairs.json")["pairs"])
def suspect_pair(en, cht):
    """Why this Chinese cannot be the translation of this English, or None: it belongs to another sentence, impossible length, other numbers, or a menu word forced into a sentence."""
    if sha256_bytes(f"{en}\0{cht}".encode("utf-8", "surrogatepass"))[:16] in _wrong_pairs(): return "translation belongs to another sentence"
    if (said := _OFFICIAL_LINES.get(cht)) and len(own := _line_words(en)) >= 2 and not any(own & words for words in said): return "official translation of another sentence"
    src, out = (_GLOSSARY_HIDDEN.sub("<>", t).strip() for t in (en, cht))
    words, han = re.findall(r"[A-Za-z']+", src), len(_CJK_RE.findall(out))
    if not words or not han or _CJK_RE.search(src): return None
    letters = sum(map(len, words))
    if len(words) >= 6 and han < 0.4 * len(words) or han >= 8 and han > max(4 * len(words) + 4, letters): return "translation length does not fit the source"
    if len(en) < 1000 and _numbers_differ(src, out): return "translation has other numbers than the source"
    for rx, (on, unless) in _forced_words().items():
        if rx.search(out) and on.search(src) and not unless.search(src): return "menu word forced into the translation: " + rx.pattern
    return None
def batch_texts(values): return {v for v, n in Counter(values).items() if n >= 50 and len(_CJK_RE.findall(v)) >= 6}  # one long text on 50 sources: a failed batch
def broken_cht_copy(en, cht): return bool(m := _GLUED_EDID.match(cht)) and m.group(0).casefold() not in en.casefold()
def harvest_dictionary(sc):
    pairs, stats = defaultdict(lambda: defaultdict(int)), defaultdict(int)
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
        if len(ent) > 1: feed("load_order", ent)
    merged = defaultdict(list)
    for ch in plugin_copies(sc).values():
        for copy in ch:
            if copy["mod"] != FILL_MOD:
                for k, it in _decoded_copy(sc, copy)["texts"].items():
                    if it[0] in ("EN", "ID", "CHT"): merged[(ch[0]["name"].casefold(),) + k].append(it)
    for ent in merged.values(): feed("plugin_copies", ent)
    stems = defaultdict(lambda: defaultdict(list))
    for rel, ch in sc.providers.items():
        if m := _TRANSLATION_FILE.match(rel):
            for mod, path in ch:
                if mod != FILL_MOD:
                    try:
                        for k, v in _parse_translation_txt_data(raw := path.read_bytes()).items():
                            if not (raw[:2] not in (b"\xff\xfe", b"\xfe\xff") and _decode_utf8(raw) is None and "??" in v): stems[m.group(1)][k].append((source_class(v), v))
                    except (OSError, ValueError): stats["interface_unreadable"] += 1
    for keys in stems.values():
        for items in keys.values(): feed("interface", items)
    many = batch_texts(v for o in pairs.values() for v in o)
    suspect = {en: max(o, key=o.get) for en, o in sorted(pairs.items())}
    good = {en: g for en, o in pairs.items() if (g := {v: n for v, n in o.items() if v not in many and not suspect_pair(en, v)})}
    return {"entries": {en: next(iter(o)) for en, o in sorted(good.items()) if len(o) == 1}, "suspect": {en: v for en, v in suspect.items() if en not in good}, "conflicts": {en: dict(sorted(o.items(), key=lambda kv: (-kv[1], kv[0]))) for en, o in sorted(good.items()) if len(o) > 1}, "sources": dict(sorted(stats.items())), "pairs_total": sum(len(v) for v in pairs.values())}
def rejected_winners(sc, many):
    """Gaps for winning Chinese texts that cannot belong to the English of the same field in another copy: text is that English, winner what is on screen."""
    hidden, out = {}, []
    for copy in sorted((c for chain in plugin_copies(sc).values() for c in chain), key=lambda c: c["priority"]):
        hidden.update((k, t) for k, (cls, t) in _decoded_copy(sc, copy)["texts"].items() if cls == "EN")
    for g in sc.cht_winners:
        en = next((t for cls, t in reversed(sc.occurrences.get(_gap_key(g), ())) if cls == "EN"), hidden.get(_gap_key(g)))
        if en and (g["text"] in many or suspect_pair(en, g["text"])): out.append({**g, "text": en, "class": "EN", "winner": g["text"]})
    return out
def prior_dictionary(sc, hand):
    """(dictionary, harvest) of a scan. A text that belongs to another line stays usable until a better one exists; sc.rejected lists its English for the translator."""
    official = (read_json_or(off, {}) or {}).get("entries") if (off := _official_file(sc.ctx)) else None
    know_official(official)
    harvested, reviewed = harvest_dictionary(sc), read_json_or(ROOT / "config/cht-glossary-overrides.json", {}) or {}
    trusted = {*load_dictionary(ROOT / "config/cht-dictionary.json"), *(o.get("english") for o in reviewed.get("overrides", ())), *(official or ())}
    good, merged = harvested["entries"], merge_dictionary(hand, {**harvested["suspect"], **harvested["entries"]})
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
    """What a translator must redo, in file order: one row per English text that shows a rejected translation."""
    rows = {}
    for g in (*sc.gaps, *sc.refill_gaps, *sc.rejected_gaps):
        if (why := sc.rejected.get(g["text"])) is not None:
            context = {k: g[k] for k in ("surface", "plugin", "formid", "record", "subrecord")}
            rows.setdefault(g["text"], {**{k: g[k] for k in ("text", "class", "mod")}, "count": 0, "reason": why, "context": context})["count"] += 1
    return list(rows.values())
def harvest_positional(sc):
    found = {}
    if hasattr(sc, "cache"):
        for ch in plugin_copies(sc).values():
            if len(copies := [_decoded_copy(sc, c) for c in ch if c["mod"] != FILL_MOD]) >= 2:
                base = min(copies, key=lambda c: (c["cht"], c["priority"]))
                for copy in sorted(copies, key=lambda c: c["priority"]):
                    if copy is not base and copy["cht"] > base["cht"]:
                        for fld, (cls, txt) in copy["texts"].items():
                            src, (rt, edid) = base["texts"].get(fld), base["meta"].get(fld, (None, None))
                            if cls in ("CHT", "CHS") and src and src[0] == "EN" and rt and edid and (rt, edid) == copy["meta"].get(fld):
                                tgt = txt if cls == "CHT" else _s2twp_output(txt)
                                if classify(tgt) == "CHT" and not _KANA.search(tgt) and not is_mojibake_text(txt) and not is_mojibake_text(tgt) and _placeholders(src[1]) == _placeholders(tgt) and re.findall(r"\d+", src[1]) == re.findall(r"\d+", tgt):
                                    found[(base["name"].casefold(), rt, *fld)] = (src[1], tgt)
    return found
def _rebuild_body(body, wanted, replacements, *, zero_loc=False):
    orig, rebuilt, seen, replaced = [], [], defaultdict(int), 0
    for kind, payload in iter_subrecords(body):
        orig.append(_encode_sub(kind, payload))
        if kind == b"VMAD" and kind in wanted:
            payload, n = _vmad_rewrite(payload, {n: v for (name, n), v in replacements.items() if name == "VMAD"})
            replaced += n
        elif kind in wanted:
            name = kind.decode("latin-1")
            n, seen[name] = seen[name], seen[name] + 1
            if (new := replacements.get((name, n))) is not None: payload, replaced = new.encode("utf-8") + b"\0", replaced + 1
            elif zero_loc and payload == b"\0\0\0\0": payload = b"\0"
        rebuilt.append(_encode_sub(kind, payload))
    return None if b"".join(orig) != body else (b"".join(rebuilt), replaced)
def _record_bytes(source_header, body): return source_header[0:4] + struct.pack("<II", len(body), _u32(source_header, 8) & ~0x00040000) + source_header[12:24] + body
def _record_paths(mm, size, start, *, top=_TOP_GROUPS):
    cursor, stack, path = start, [], ()
    for rec in iter_records(mm, size, start, top=top):
        pos = rec[0]
        while cursor < pos:
            while stack and cursor >= stack[-1][1]: stack.pop()
            if (end := cursor + _u32(mm, cursor + 4)) <= pos: cursor = end
            else:
                stack.append((cursor, end))
                cursor += 24
        while stack and pos >= stack[-1][1]: stack.pop()
        if len(path) != len(stack) or (stack and path[-1] != stack[-1][0]): path = tuple([g[0] for g in stack])  # the innermost group fixes its parents: same top, same path object
        yield rec, path
        cursor = rec[4]
_PARENT_FORM_IDS = {b"DIAL": frozenset((b"BNAM", b"QNAM")), b"CELL": frozenset((b"LTMP", b"XLCN", b"XCWT", b"XOWN", b"XILL", b"XCCM", b"XCAS", b"XEZN", b"XCMO", b"XCIM", b"XGLB")), b"WRLD": frozenset((b"LTMP", b"XEZN", b"XLCN", b"WNAM", b"CNAM", b"NAM2", b"NAM3", b"INAM", b"ZNAM"))}
_PARENT_FORM_ID_ARRAYS = {b"DIAL": frozenset(), b"CELL": frozenset((b"XCLR",)), b"WRLD": frozenset()}
_PARENT_NON_FORM_IDS = {b"DIAL": frozenset((b"EDID", b"FULL", b"PNAM", b"DATA", b"SNAM", b"TIFC")),
    b"CELL": frozenset((b"EDID", b"FULL", b"DATA", b"XCLC", b"XCLL", b"XCLW", b"XNAM", b"XWEM", b"XRNK", b"TVDT", b"MHDT", b"LNAM", b"XWCN", b"XWCS", b"XWCU")),
    b"WRLD": frozenset((b"EDID", b"FULL", b"WCTR", b"PNAM", b"NAM4", b"DNAM", b"ICON", b"MICO", b"MODL", b"MODT", b"MNAM", b"ONAM", b"NAMA", b"DATA", b"NAM0", b"NAM9", b"TNAM", b"UNAM", b"XWEM", b"NNAM", b"XNAM", b"MHDT")),
}
_PARENT_FIXED_NO_IDS = {b"DIAL": {b"PNAM": (4,), b"DATA": (4,), b"SNAM": (4,), b"TIFC": (4,)}, b"CELL": {b"DATA": (1, 2), b"XCLW": (4,), b"XRNK": (4,)}, b"WRLD": {b"PNAM": (2,), b"NAM4": (4,), b"DNAM": (8,), b"ONAM": (16,), b"NAMA": (4,), b"DATA": (1,), b"NAM0": (8,), b"NAM9": (8,)}}
def _winning_parent_index(path, cache):
    if path not in cache:
        def collect(mm, size):
            origins, rows = _origins((hdr := read_tes4(mm, size))["masters"], path), {}
            for (pos, kind, _fl, form, end, _d), _g in _record_paths(mm, size, hdr["start"]):
                if kind in _PARENT_FORM_IDS and form and (form >> 24) < len(origins):
                    k = (kind, (origins[form >> 24], form & 0xFFFFFF))
                    rows[k] = None if k in rows else bytes(mm[pos:end])
            return hdr["masters"], hdr["raw_masters"], bool(hdr["flags"] & 0x80), rows
        cache[path] = _open_plugin(path, collect)
    return cache[path]
def _inline_parent_full(path, kind, payload, resolve):
    if len(payload) != 4: raise ValueError("winning parent localized FULL is not a string ID")
    if (sid := _u32(payload)) == 0: return b"\0"
    if not isinstance(txt := resolve(path, kind, b"FULL", sid), str) or "\0" in txt: raise ValueError(f"winning parent localized FULL ID {sid} is unavailable")
    return txt.encode("utf-8") + b"\0"
def _parent_offsets(kind, tag, payload, bad_prefix):
    name, size = tag.decode("latin-1"), len(payload)
    if kind == b"WRLD" and tag == b"RNAM": ok, offsets = size >= 8 and size == 8 + 8 * _u32(payload, 4), range(8, size, 8)
    elif tag in _PARENT_FORM_IDS[kind]: ok, offsets = size == 4, (0,)
    elif tag in _PARENT_FORM_ID_ARRAYS[kind]: ok, offsets = not size % 4, range(0, size, 4)
    elif tag in _PARENT_NON_FORM_IDS[kind]: ok, offsets = size in _PARENT_FIXED_NO_IDS[kind].get(tag, (size,)), ()
    else: raise ValueError("winning parent has unmapped subrecord " + name)
    if not ok: raise ValueError(f"{bad_prefix} {name}")
    return offsets
def _unpack_parent_raw(raw, kind, prefix):
    if len(raw) < 24 or raw[:4] != kind or (hdr := struct.unpack_from("<III", raw, 4))[0] != len(raw) - 24: raise ValueError(f"{prefix}: record header/length")
    body = raw[24:]
    if hdr[1] & 0x00040000:
        if len(body) < 4 or len(body := zlib.decompress(body[4:])) != _u32(raw, 24): raise ValueError(f"{prefix}: compressed size")
    return hdr[1], hdr[2], body
def _remap_winning_parent(path, kind, identity, master_names, raw_masters, load_order, cache, resolve=None):
    wmasters, wraw, localized, entries = _winning_parent_index(path, cache)
    if (winner := entries.get((kind, identity))) is None or (localized and resolve is None):
        raise ValueError("winning parent is localized" if winner is not None else "winning parent record missing or ambiguous")
    origins = [*(n.casefold() for n in wmasters), path.name.casefold()]
    if len(set(origins)) != len(origins): raise ValueError("winning parent has duplicate master names")
    _fl, form, body = _unpack_parent_raw(winner, kind, "winning parent")
    values, chunks = [form], []
    for tag, payload in iter_subrecords(body):
        if kind == b"WRLD" and tag == b"OFST": continue
        if localized and tag == b"FULL": payload = _inline_parent_full(path, kind, payload, resolve)
        offsets = _parent_offsets(kind, tag, payload, "winning parent malformed subrecord")
        chunks.append((tag, payload, offsets))
        values.extend(_u32(payload, off) for off in offsets)
    required = {path.name.casefold()}
    for val in values:
        if val:
            if (idx := val >> 24) >= 0xFE or idx >= len(origins): raise ValueError(f"winning parent unresolved or unsupported FormID {val:08X}")
            required.add(origins[idx])
    choices = {**{n.casefold(): (n, r) for n, r in zip(wmasters, wraw)}, path.name.casefold(): (path.name, path.name.encode("cp1252") + b"\0")}
    order, missing = {n.casefold(): i for i, n in enumerate(load_order)}, required - {n.casefold() for n in master_names}
    if any(n not in order for n in missing): raise ValueError("winning parent required master not in load order: " + ", ".join(sorted(missing - order.keys())))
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
    if len(names) > 254 or len(set(names)) != len(names): raise ValueError(f"{pfx}: full-master limit or duplicates")
    def ref(val):
        if not val: return None
        if (idx := val >> 24) >= len(names) or idx >= 0xFE: raise ValueError(f"{pfx}: FormID master index")
        return names[idx], val & 0xFFFFFF
    fields = []
    for tag, payload in iter_subrecords(body):
        if kind == b"WRLD" and tag == b"OFST": continue
        if inline_full is not None and tag == b"FULL": payload = inline_full(payload)
        offsets = _parent_offsets(kind, tag, payload, f"{pfx}: subrecord")
        tmpl, refs = bytearray(payload), tuple(ref(_u32(payload, off)) for off in offsets)
        for off in offsets: tmpl[off:off + 4] = b"\0\0\0\0"
        fields.append((tag, bytes(tmpl), refs))
    return kind, flags & ~0x00040000, raw[16:24], ref(form), tuple(fields)
def _assert_winning_parent_integrity(path, kind, identity, rewritten, master_names, extra, cache, resolve=None):
    masters, _raw, localized, rows = _winning_parent_index(path, cache)
    if (orig := rows.get((kind, identity))) is None or (localized and resolve is None) or len(targets := [*master_names, *(n for n, _ in extra)]) > 254: raise ValueError("winning parent integrity mismatch")
    if _parent_semantic_record(orig, kind, [*masters, path.name], (lambda p: _inline_parent_full(path, kind, p, resolve)) if localized else None) != _parent_semantic_record(rewritten, kind, targets):
        raise ValueError("winning parent integrity mismatch: subrecord or FormID differs")
def _translate_parent_full(raw_rec, dictionary):
    dictionary = dictionary or {}
    body = raw_rec[24:]
    full = next((p for t, p in iter_subrecords(body) if t == b"FULL"), None)
    if full is None: return raw_rec, None
    src = decode_text(full)
    untr = _unusable_raw(full, src, dictionary)
    rep = None if (untr or (_decode_utf8(full) is None and _is_corrupted_string(full) and "??" in src and src not in dictionary)) else _translation_for(src, dictionary, "plugin")
    raw_bad = rep is None and not untr and _decode_utf8(full) is None and _is_corrupted_string(full)
    if not raw_bad and (not rep or rep == src): return raw_rec, None
    out = src if raw_bad else rep
    rebuilt = _rebuild_body(body, frozenset((b"FULL",)), {("FULL", 0): out})
    return (_record_bytes(raw_rec[:24], rebuilt[0]), (src, out, raw_bad)) if rebuilt and rebuilt[1] == 1 else (raw_rec, None)
_FILL_FIDS = {k.encode(): frozenset(f"{v} EFID EITM ETYP MDOB SCRI".encode().split()) for k, v in {"": "",
    **dict.fromkeys(("BOOK", "MISC", "ALCH", "INGR", "KEYM", "AMMO", "SLGM", "SCRL", "APPA"), "YNAM ZNAM"),
    "WEAP": "YNAM ZNAM CNAM INAM WNAM SNAM XNAM NAM7 TNAM UNAM NAM9 NAM8 BAMT BIDS",
    "ARMO": "YNAM ZNAM RNAM TNAM MODL BAMT BIDS",
    "NPC_": "INAM VTCK TPLT RNAM WNAM PKID CNAM ZNAM SPLO PNAM DOFT SOFT FTST HCLF ATKR DPLT CRIF CSCR ECOR SPOR OCOR GWOR ANAM GNAM",
    "CONT": "SNAM QNAM", "DOOR": "SNAM ANAM BNAM", "INFO": "TPIC PNAM DNAM ANAM", "REFR": "NAME XOWN XEZN XLCN"}.items()}
def _layout_fid_offsets(kind, tag, p):
    import modops_conflict_patch as cp
    if (spec := cp.layout(kind.decode("latin-1"), tag.decode("latin-1"))) is None: return ()
    sk = spec[0]
    if sk == "fid": return spec[2] if spec[1] in (None, len(p)) else ()
    if sk == "arr": return () if len(p) % spec[1] else tuple(at + o for at in range(0, len(p), spec[1]) for o in spec[2])
    if sk == "sized": return dict(spec[1]).get(len(p), ())
    if sk == "coed": return (0,) if len(p) == 12 else ()
    if sk == "ctda":
        with suppress(cp.Skip, ValueError, struct.error): return cp._ctda_offsets(p, kind.decode("latin-1"), tag.decode("latin-1"))
    if sk == "alttex":
        with suppress(cp.Skip, ValueError, struct.error): return cp._alttex_offsets(p, kind.decode("latin-1"), tag.decode("latin-1"))
    return ()
def _clamp_sub_formids(kind, tag, p, own):
    if kind in _PARENT_FORM_IDS:
        try: offs = _parent_offsets(kind, tag, p, "")
        except ValueError: offs = ()
    else:
        is_z = (
            (tag == b"CNTO" and len(p) in (8, 12))
            or (tag in (b"SNAM", b"PRKR") and kind == b"NPC_" and len(p) == 8)
            or (tag == b"COED" and len(p) == 12)
            or (len(p) == 4 and tag in _FILL_FIDS.get(kind, _FILL_FIDS[b""]))
        )
        offs = (() if len(p) % 4 else range(0, len(p), 4)) if tag == b"KWDA" else (0,) if is_z else _layout_fid_offsets(kind, tag, p)
    return bytes(own if i - 3 in offs else c for i, c in enumerate(p)) if (offs := {o for o in offs if o + 4 <= len(p) and own < p[o + 3] < 0xFE}) else p
def _clamp_record_formids(body, kind, own):
    """TESFile reads a master byte past the plugin itself as the plugin: pin such TES5 FormID fields to it (the fill has more masters). None: VMAD object out of range."""
    parts, hit = [], False
    for tag, p in iter_subrecords(body):
        if tag == b"VMAD":
            with suppress(ValueError, struct.error): _vmad_spans(p, objs=(objs := []))
            if any(own < (v >> 24) < 0xFE for v in objs): return None
        if (cp := _clamp_sub_formids(kind, tag, p, own)) is not p: p, hit = cp, True
        parts.append(_encode_sub(tag, p))
    return b"".join(parts) if hit else body
def _fill_one(plugin, items, record_winners, *, load_order=(), winning_cache=None, localized_lookup=None, repair_lookup=None, dictionary=None, force=()):
    dictionary = dictionary or {}
    wanted = defaultdict(dict)
    for idx, gap, cht in items: wanted[(gap["origin"], gap["object_id"])][(gap["subrecord"], gap["n"])] = (idx, gap, cht)
    for k in force: wanted.setdefault(k, {})
    out = {"records": 0, "strings": 0, "filled": set(), "skipped": [], "validated_targets": {}, "keys": set()}
    selected, parents, tree, winning_cache, parent_rep = {}, {}, {}, ({} if winning_cache is None else winning_cache), [None]
    loc_fields = defaultdict(dict)
    def skip(formid, kind, reason): out["skipped"].append({"formid": formid, "record": kind.decode(), "reason": reason})
    if plugin["record"]["localized"]:
        for origin, oid, k, sub, n, val in plugin["record"]["texts"]:
            if isinstance(val, int): loc_fields[(origin, oid, k)][(sub, n)] = val
    def parent_text(path, kind, tag, sid):
        kind_s = strings_kind(kind.decode(), tag.decode())
        raw = localized_lookup(path.name, sid, kind_s)[0] if localized_lookup else None
        if raw is None: return None
        txt, rep = decode_text(raw), (repair_lookup(path.name, sid, kind_s, raw) if tag == b"FULL" and repair_lookup else None)
        if rep is not None: parent_rep[0] = (txt, rep)
        return None if rep is None and _unusable_raw(raw, txt, dictionary) else txt
    def build(mm, size):
        hdr = read_tes4(mm, size)
        out["masters"] = [*hdr["masters"], plugin["name"]]
        try:
            src_mast = plugin["name"].encode("cp1252") + b"\0"
            for r in hdr["raw_masters"]: r.rstrip(b"\0").decode("cp1252")
        except UnicodeError as exc:
            out["skipped"].append({"plugin": plugin["name"], "record": "TES4", "reason": f"master filename is not representable in cp1252: {exc}"})
            return
        out["raw_masters"], origins = [*hdr["raw_masters"], src_mast], _origins(hdr["masters"], plugin["path"])
        for (pos, kind, flags, fid, end, _d), path in _record_paths(mm, size, hdr["start"]):
            if kind in (b"WRLD", b"CELL", b"DIAL"): parents[(kind, fid)] = (pos, end, path)
            if (subs := _SUBS.get(kind)) is None or not fid or (key := ((origins[(fid >> 24) & 0xFF], fid & 0xFFFFFF) if ((fid >> 24) & 0xFF) < len(origins) else None)) not in wanted: continue
            replacements, loc_targets, fk_str = {sub: cht for sub, (_i, _g, cht) in wanted[key].items()}, {}, f"{key[0]}:{key[1]:06X}"
            if plugin["record"]["localized"]:
                audited, rec_loc = _LOCALIZED_TEXT_LAYOUTS.get(kind), loc_fields.get((key[0], key[1], kind.decode()), {})
                if audited is None or not {s.encode() for s, _ in replacements} <= audited or any(s.encode() not in audited for s, _ in rec_loc):
                    skip(fk_str, kind, "localized inline record type not audited")
                    continue
                unres = None
                for fld, sid in rec_loc.items():
                    if fld not in replacements:
                        kind_s = strings_kind(kind.decode(), fld[0])
                        raw = localized_lookup(plugin["name"], sid, kind_s)[0] if localized_lookup else None
                        if localized_lookup is None or raw is None or "\0" in (txt := decode_text(raw)):
                            unres = f"{fld[0]} ID {sid}: {'no localized resource resolver' if localized_lookup is None else ('localized resource unavailable' if raw is None else 'invalid localized text')}"
                            break
                        if repair_lookup and (rep := repair_lookup(plugin["name"], sid, kind_s, raw)) is not None:
                            replacements[fld] = rep
                            if (rep != txt or classify_source(txt) == "CHS") and (_clean_repaired_text(rep) or _verified_target_pair(txt, rep, dictionary, surface="plugin")): loc_targets[fld] = (txt, rep)
                        elif not (unres := unres or (f"{fld[0]} ID {sid}: corrupted localized text" if _unusable_raw(raw, txt, dictionary) else None)):
                            replacements[fld] = tgt = _translation_for(txt, dictionary, "plugin") or txt
                            if _verified_target_pair(txt, tgt, dictionary, surface="plugin"): loc_targets[fld] = (txt, tgt)
                if unres:
                    skip(fk_str, kind, unres)
                    continue
            try: built = _rebuild_body(_record_body(mm, pos, end, flags), subs, replacements, zero_loc=plugin["record"]["localized"])
            except _PARSE_ERRORS as exc: raise _record_error(plugin["path"], kind, fid, pos, exc) from exc
            if built is None or built[1] != len(replacements) or (body := _clamp_record_formids(built[0], kind, len(origins) - 1)) is None:
                skip(fk_str, kind, "record layout does not round-trip" if built is None else "text subrecord not found at its occurrence" if built[1] != len(replacements) else "corrupted out-of-range VMAD FormID")
                continue
            if not path: raise ValueError(f"fill record has no top-level GRUP at {pos}")
            required, parent_vt, losing, next_names, next_raw = {}, {}, None, list(out["masters"]), list(out["raw_masters"])
            for depth, gpos in enumerate(path):
                label, gtype = struct.unpack_from("<II", mm, gpos + 8)
                if pkind := {1: b"WRLD", 6: b"CELL", 7: b"DIAL"}.get(gtype):
                    if (parent := parents.get((pkind, label))) is None or parent[2] != path[:depth] or (label >> 24) >= len(origins):
                        raise ValueError(f"missing/misplaced/unresolved {pkind.decode()} parent at {gpos}")
                    p_pos, p_end, p_path = parent
                    pkey, winner = (origins[label >> 24], label & 0xFFFFFF), record_winners.get((origins[label >> 24], label & 0xFFFFFF))
                    if winner == plugin["path"]:
                        clamped = _clamp_record_formids(p_body := _record_body(mm, p_pos, p_end, _u32(mm, p_pos + 8)), pkind, len(origins) - 1)
                        required[p_pos] = (p_path, bytes(mm[p_pos:p_end]) if clamped is None or clamped is p_body else _record_bytes(bytes(mm[p_pos:p_pos + 24]), clamped))
                    elif p_pos in selected: required[p_pos] = selected[p_pos]
                    else:
                        try:
                            if not isinstance(winner, Path) or (winner.name.casefold().startswith(Path(FILL_NAME).stem.casefold()) and winner.parent.name == FILL_MOD):
                                raise ValueError("winning parent is not a real active plugin")
                            parent_rep[0] = None
                            data, extra = _remap_winning_parent(winner, pkind, pkey, next_names, next_raw, load_order, winning_cache, resolve=parent_text)
                            _assert_winning_parent_integrity(winner, pkind, pkey, data, next_names, extra, winning_cache, resolve=parent_text)
                            if (prep := parent_rep[0]) is not None and (rebuilt := _rebuild_body(data[24:], frozenset((b"FULL",)), {("FULL", 0): prep[1]})) and rebuilt[1] == 1:
                                data, pvt = _record_bytes(data[:24], rebuilt[0]), (*prep, True)
                            else: data, pvt = _translate_parent_full(data, dictionary)
                            if pvt is not None and (_pair_ok(pvt[0], pvt[1], dictionary, "plugin") or (pvt[2] and _clean_repaired_text(pvt[1]))):
                                parent_vt[p_pos] = ((pkey[0], pkey[1], "FULL", 0), pvt[:2])
                            next_names.extend(n for n, _ in extra)
                            next_raw.extend(r for _, r in extra)
                            required[p_pos] = (p_path, data)
                        except _READ_ERRORS as exc:
                            losing = {"formid": fk_str, "record": kind.decode(), "parent": f"{pkey[0]}:{pkey[1]:06X}", "winner": str(winner), "reason": str(exc)}
                            break
                elif gtype in (8, 9, 10) and (depth == 0 or struct.unpack_from("<II", mm, path[depth - 1] + 8) != (label, 6)): raise ValueError(f"CELL child GRUP has a mismatched parent at {gpos}")
            if losing:
                out["skipped"].append(losing)
                continue
            out["masters"], out["raw_masters"] = next_names, next_raw
            for p_pos, par in required.items():
                if p_pos not in selected:
                    selected[p_pos] = par
                    if p_pos in parent_vt: out["validated_targets"][parent_vt[p_pos][0]] = parent_vt[p_pos][1]
            selected[pos] = (path, _record_bytes(bytes(mm[pos:pos + 24]), body))
            out["keys"].add(key)
            out["strings"] += len(wanted[key])
            out["filled"].update(i for i, _g, _c in wanted[key].values() if i is not None)
            for (sub, n), (_i, gap, tgt) in wanted[key].items():
                if (_verified_target_pair(src := gap["text"], tgt, {src: tgt} if gap.get("positional") else dictionary, japanese=bool(gap.get("japanese_source")), surface=gap.get("surface"))
                        or _verified_owner_pair(src, tgt, {src: tgt} if gap.get("positional") else dictionary, surface=gap.get("surface"))
                        or (gap.get("corrupted_source") and _clean_repaired_text(tgt) and (
                            _clean_target_ok(gap.get("clean"), tgt, dictionary, gap.get("surface"))
                            or (gap.get("raw_corrupt") and not gap.get("raw_ambig") and src == tgt and classify_source(src) == "CHS" and tgt == taiwan_unify(_s2twp_output(src), surface=gap.get("surface")))))):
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
        parts, gcnt = [], 0
        for pos in sorted(branch):
            if isinstance(node := branch[pos], bytes): parts.append(node)
            else:
                content, nested = emit(node[1])
                parts.append(node[0][:4] + struct.pack("<I", 24 + len(content)) + node[0][8:] + content)
                gcnt += 1 + nested
        return b"".join(parts), gcnt
    content, gcnt = emit(tree)
    out["records"] = len(selected)
    out["data"] = _tes4_bytes(out["raw_masters"], out["records"], grup_count=gcnt) + content
    return out
_CHT_SKSE_FONT, _CHT_FULL_CJK_FONT = "NotoSansJP-Medium.ttf", "JunkItOverlay-CJK.ttf"
_CS_EN, _CS_ZHTW, _SMF_FONT_INI = "skse/plugins/communityshaders/translations/en.json", "skse/plugins/communityshaders/translations/zh_tw.json", "SKSE/Plugins/SKSEMenuFramework.ini"
_VBT_INI, _DRP_INI = "SKSE/Plugins/VariousBookTags_UserConfig.ini", "SKSE/Plugins/DynamicRegionPopup.ini"
_DRP_HOLDS = {"haafingar": ("海芬加領", "海芬加", "哈芬加爾"), "hjaalmarch": ("雅爾陲領", "希雅陲", "希亞爾摩奇"), "thepale": ("蒼原領", "蒼原"),
    "winterhold": ("冬堡領", "冬堡"), "eastmarch": ("東陲領", "東陲", "東境"), "thereach": ("邊峪領", "邊塞領", "瑞馳領", "瑞馳"),
    "whiterunhold": ("白漫領", "白漫"), "therift": ("裂谷領", "裂痕"), "falkreathhold": ("佛克瑞斯領", "佛克瑞斯")}
_CHT_FONT_TARGETS = (
    ("Dialogue History ", "Interface/DialogueHistory/fonts.ini", frozenset({"buttonfont", "titlefont", "localhistoryfont", "globalhistoryfont"})),
    ("Floating Subtitles ", "Interface/FloatingSubtitles/fonts.ini", frozenset({"primaryfont", "secondaryfont"})),
    ("Photo Mode ", "Interface/PhotoMode/fonts.ini", frozenset({"fonts"})),)
def _res_info(relative, source, mod, surface, strings, raw, data, **extra):
    return {"relative": relative, "source": str(source), "source_mod": mod, "surface": surface, "strings": strings, "source_sha256": sha256_bytes(raw), "sha256": sha256_bytes(data), **extra}
def _patch_ini_values(raw, required_ok, repl_fn, *, strip_comment=False):
    try:
        text, parser = raw.decode("utf-8-sig"), configparser.ConfigParser(interpolation=None, strict=True, inline_comment_prefixes=(";", "#"))
        parser.read_string(text)
    except (UnicodeError, configparser.Error): return raw, {}
    present = {s.casefold(): s for s in parser.sections()}
    if not required_ok(parser, present): return raw, {}
    changed, current, parts = {}, None, []
    for line in text.splitlines(keepends=True):
        body, eol = line.rstrip("\r\n"), line[len(line.rstrip("\r\n")):]
        if hd := re.fullmatch(r"\s*\[\s*([^\]\r\n]+?)\s*\]\s*(?:[;#].*)?", body): current = hd.group(1).strip().casefold()
        if (m := re.fullmatch(r"(\s*([^=;#\r\n]+?)\s*=\s*)([^;#\r\n]*?)(\s*(?:[;#].*)?)", body)) and (spec := repl_fn(current, m.group(2).strip().casefold())) is not None and (m.group(3).strip() != spec[1] or (strip_comment and m.group(4).strip())):
            body = m.group(1) + spec[1] + ("" if strip_comment else m.group(4))
            changed[spec[0]] = spec[1]
        parts.append(body + eol)
    return (_bom(raw) + "".join(parts).encode("utf-8"), changed) if changed else (raw, {})
def _patch_cht_font_ini(raw, sections, *, font=_CHT_SKSE_FONT):
    return _patch_ini_values(raw, lambda p, pre: sections <= set(pre) and all(p.has_option(pre[s], "sFont") for s in sections), lambda sec, key: (sec, font) if sec in sections and key == "sfont" else None)
def _patch_smf_font_ini(raw):
    targets = {"primaryfont": "Futura Condensed (CN)", "enablechinese": "true"}
    return _patch_ini_values(raw, lambda p, pre: "fonts" in pre and p.has_option(pre["fonts"], "PrimaryFont") and p.has_option(pre["fonts"], "EnableChinese"), lambda sec, key: (key, targets[key]) if sec == "fonts" and key in targets else None, strip_comment=True)
def _patch_vbt_ini(raw):
    keys = frozenset(("skilltags", "modnametags"))
    return _patch_ini_values(raw, lambda p, pre: "general" in pre and all(p.has_option(pre["general"], k) for k in ("SkillTags", "ModNameTags")), lambda sec, key: (key, "false") if sec == "general" and key in keys else None)
def _patch_drp_ini(raw):
    def repl(p, pre):
        sec, out = pre.get("holdregions"), {}
        for k, aliases in _DRP_HOLDS.items():
            if sec and p.has_option(sec, k):
                cur = [x.strip() for x in p.get(sec, k).split(",") if x.strip()]
                if add := [a for a in aliases if a not in cur]: out[k] = ", ".join([*cur, *add])
        return out
    want = {}
    def ok(p, pre):
        want.update(repl(p, pre))
        return bool(want)
    return _patch_ini_values(raw, ok, lambda sec, key: (key, want[key]) if sec == "holdregions" and key in want else None)
_FONT_MAP = re.compile(rb'(?im)^([ \t]*map[ \t]+"[^"]+"[ \t]*=[ \t]*")([^"]+)')
def _exact_font_names(data, find):
    """The game finds the fonts of its map in any letter case, menus of other plugins only as the font library spells them and show ??? instead."""
    import modops_finalscan as fs
    names, changed = {}, {}
    for lib in fs._FONTLIB.findall(data.decode("utf-8-sig", "replace")):
        with suppress(*_READ_ERRORS, *fs._DECODE_ERRORS, IndexError):
            if hit := find(_resource_path(lib)): names = {**{n.casefold(): n for n, _ in fs._swf_fonts(hit[1].read_bytes())}, **names}
    def exact(m):
        if (new := names.get((old := m[2].decode("utf-8", "replace")).casefold(), old)) != old: changed[old] = new
        return m[1] + changed.get(old, old).encode("utf-8")
    return (out, changed) if (out := _FONT_MAP.sub(exact, data)) and changed else (data, {})
def _cht_skse_font_fills(sc):
    ctx, enabled = getattr(sc, "ctx", None), getattr(sc, "enabled", ())
    if (mo2 := getattr(ctx, "mo2", None)) is None or not enabled: return []
    base, prepared, imgui_hits = Path(mo2) / "mods", [], 0
    def won(rel): return next(((m, base / m / rel) for m in reversed(enabled) if m != FILL_MOD and (base / m / rel).is_file()), None)
    for rel_ini, patch in ((_SMF_FONT_INI, _patch_smf_font_ini), (_VBT_INI, _patch_vbt_ini), (_DRP_INI, _patch_drp_ini), ("Interface/fontconfig.txt", lambda raw: _exact_font_names(raw, won))):
        if not (Path(mo2) / "overwrite" / rel_ini).exists() and (src := won(rel_ini)):
            with suppress(OSError):
                if (dc := patch(raw := src[1].read_bytes()))[1]: prepared.append((rel_ini.casefold(), _res_info(rel_ini, src[1], src[0], "font_ini", len(dc[1]), raw, dc[0]), dc[0], dc[1]))
    if not any((base / m / "Interface/ImGuiIcons/Fonts" / _CHT_SKSE_FONT).is_file() and (base / m / "Interface/ImGuiIcons/Fonts/OFL.txt").is_file() for m in enabled if m != FILL_MOD): return prepared
    selected_font, cjk_src = _CHT_SKSE_FONT, None
    for mod in enabled:
        if mod.startswith("Junk It ") and mod != FILL_MOD:
            names = (_CHT_FULL_CJK_FONT, "LICENSE.md", "OFL.txt", "ResourceHanRounded-OFL.txt")
            paths = {n: base / mod / "Interface/JunkIt" / n for n in names}
            if all(p.is_file() for p in paths.values()):
                with suppress(OSError):
                    lic = {n: paths[n].read_bytes() for n in names[1:]}
                    if b"SIL OPEN FONT LICENSE" in lic["OFL.txt"] and b"SIL OPEN FONT LICENSE" in lic["ResourceHanRounded-OFL.txt"] and b"JunkItOverlay-CJK.ttf" in lic["LICENSE.md"]:
                        selected_font, cjk_src = _CHT_FULL_CJK_FONT, (mod, paths, lic)
                        break
    for mod_pfx, rel, sections in _CHT_FONT_TARGETS:
        if any(m.startswith(mod_pfx) and (base / m / rel).is_file() for m in enabled) and not (Path(mo2) / "overwrite" / rel).exists():
            if src := won(rel):
                with suppress(OSError):
                    data, changed = _patch_cht_font_ini(raw := src[1].read_bytes(), sections, font=selected_font)
                    if changed:
                        imgui_hits += 1
                        prepared.append((rel.casefold(), _res_info(rel, src[1], src[0], "font_ini", len(changed), raw, data), data, changed))
    if imgui_hits and cjk_src is not None:
        mod, paths, lic = cjk_src
        for orig, dest, surf in ((_CHT_FULL_CJK_FONT, _CHT_FULL_CJK_FONT, "font_asset"), ("LICENSE.md", "JunkItOverlay-CJK-LICENSE.md", "font_license"), ("OFL.txt", "JunkItOverlay-CJK-Quicksand-OFL.txt", "font_license"), ("ResourceHanRounded-OFL.txt", "JunkItOverlay-CJK-ResourceHanRounded-OFL.txt", "font_license")):
            data, rel = (paths[orig].read_bytes() if orig == _CHT_FULL_CJK_FONT else lic[orig]), "Interface/ImGuiIcons/Fonts/" + dest
            prepared.append((rel.casefold(), _res_info(rel, paths[orig], mod, surf, 0, data, data), data, {}))
    return prepared
def _resource_fills(sc, dictionary):
    localized, prepared, bsa_cache = {Path(p["name"]).stem.casefold() for p in sc.parsed if p["record"]["localized"]}, [], {}
    for rel, (owner, source) in sorted(sc.winners.items()):
        surface, fn, rel_out = "", None, rel
        if owner == FILL_MOD:
            if (orig := _original(sc, rel)) is None: continue
            owner, source = orig
        if (m := _TRANSLATION_FILE.match(rel)) and m.group(2) == "english":
            try:
                raw = translation_source(sc, rel, source)
                data, changed = fill_translation_txt(raw, dictionary, allow_empty=True, name=rel, official=_official_ui(rel, getattr(sc, "game", None), bsa_cache))
            except (OSError, ValueError): continue
            relative, surface = "Interface/" + ("Translations/" if rel.startswith("interface/translations/") else "") + source.name, "translation_txt"
        elif m := _STRINGS_REL.fullmatch(rel):
            if (stem := m[1]) not in localized: continue
            kind = m[2]
            try:
                raw = source.read_bytes()
                data, repaired = repair_corrupted_strings(raw, kind, dictionary, *_official_bsa_strings(getattr(sc, "game", getattr(getattr(sc, "ctx", None), "game", None)), stem, kind, bsa_cache))
                data, changed = fill_strings(data, kind, dictionary, allow_empty=True, skip=repaired)
            except _READ_ERRORS: continue
            changed, relative, surface = {**repaired, **changed}, "Strings/" + source.name, "localized_strings"
        elif _TWEEN_REL.fullmatch(rel):
            surface = "tween_json"
            relative, fn, exc = "Interface/tweenoptions/" + ("categories/" if "/categories/" in rel else "") + source.name, (lambda r: fill_tween_json(r, dictionary)), (ValueError,)
        elif _SCRIPT_REL.fullmatch(rel): surface, relative, fn, exc = "pex_notifications", "Scripts/" + source.name, (lambda r: fill_pex_notifications(r, source.stem, dictionary)), (ValueError, struct.error)
        elif rel.endswith("_desc.ini") and "/" not in rel: surface, relative, fn, exc = "desc_ini", source.name, (lambda r: fill_desc_ini(r, dictionary)), (ValueError,)
        elif _MCM_REL.fullmatch(rel): surface, relative, fn, exc = "mcm_config", f"MCM/Config/{source.parent.name}/{source.name}", (lambda r: fill_mcm_config(r, dictionary, allow_empty=True)), (ValueError,)
        elif rel.startswith("skse/plugins/") and not (owner == "(overwrite)" and rel in (CE_TRANSLATION_INI.casefold(), MCM_UNLOCKED_JSON.casefold())) and skse_ui_pattern(rel):
            if rel == _CS_EN and any(m != FILL_MOD for m, _ in sc.providers.get(_CS_ZHTW, ())): continue
            surface, rel_out, fn, exc = "skse_ui", (_CS_ZHTW if rel == _CS_EN else rel), (lambda r: fill_skse_ui(r, rel, dictionary)), (ValueError,)
            relative = "SKSE/Plugins/CommunityShaders/Translations/zh_TW.json" if rel == _CS_EN else ("/".join(("SKSE", "Plugins", *source.parts[-(k - 2):])) if len(source.parts) >= (k := rel.count("/") + 1) and "/".join(source.parts[-k:]).casefold() == rel else "SKSE/Plugins/" + rel[13:len(rel) - len(source.name.casefold())] + source.name)
        else: continue
        if fn is not None:
            try: data, changed = fn(raw := source.read_bytes())
            except (OSError, *exc): continue
        if not changed and (surface != "translation_txt" or raw == source.read_bytes()): continue  # lines added from below count as a change
        if rel_out == _CS_ZHTW and rel == _CS_EN: data = _bom(data) + _rewrite_json_values(data.decode("utf-8-sig"), lambda k, v: {"language": "繁體中文", "locale": "zh_TW"}.get(k, v)).encode("utf-8")
        if owner == "(overwrite)": raise ValueError(f"MO2 overwrite would outrank the fill mod: {rel}")
        occ = sum(t in changed for t in mcm_display_strings(_load_json_dups(raw.decode("utf-8-sig"))[0])) if surface == "mcm_config" else len(changed)
        prepared.append((rel_out, _res_info(relative, source, owner, surface, occ, raw, data), data, changed, raw))
    _owner_term_fills(sc, prepared)
    prepared.extend(_cht_skse_font_fills(sc))
    return prepared
def owner_term_strings(base, current, kind, skip=()):
    rules, english = owner_terms.load_rules(), parse_strings(base, kind)
    def rewrite(sid, raw):
        if sid in english and sid not in skip and (old := _decode_utf8(raw)) is not None: return new if (new := owner_terms.apply(decode_text(english[sid]), old, rules)) != old else None
        return None
    return _rewrite_strings(current, kind, rewrite)
def owner_term_txt(base, current, skip=()):
    rules, eng, occ = owner_terms.load_rules(), {}, defaultdict(int)
    for k, v in _translation_txt_pairs(base):
        eng[(k, occ[k])] = v
        occ[k] += 1
    return _rewrite_translation_txt(current, lambda k, v, n: owner_terms.apply(eng.get((k, n)), v, rules) if k not in skip else v, with_occ=True)
def _owner_term_fills(sc, prepared):
    if not owner_terms.load_rules(): return
    localized = {Path(p["name"]).stem.casefold() for p in sc.parsed if p["record"]["localized"]}
    index, sc.owner_term_skips = {it[0]: n for n, it in enumerate(prepared)}, []
    for rel in sorted(sc.winners):
        m, is_str = _TRANSLATION_FILE.match(rel), _STRINGS_REL.fullmatch(rel)
        if not (is_str or (m and m.group(2) == "english")): continue
        chain = [it for it in sc.providers.get(rel, ()) if it[0] != FILL_MOD]
        if len(chain) < 2 or (is_str and is_str[1] not in localized) or chain[-1][0] == "(overwrite)": continue
        w_owner, w_src, slot = chain[-1][0], chain[-1][1], index.get(rel)
        try:
            base, raw = _source_bytes(chain[0][1], "" if is_str else "translation_txt"), w_src.read_bytes() if is_str else translation_source(sc, rel, w_src)
            cur = prepared[slot][2] if slot is not None else raw
            data, changed = owner_term_strings(base, cur, rel.rsplit(".", 1)[-1]) if is_str else owner_term_txt(base, cur)
        except _READ_ERRORS as exc:
            sc.owner_term_skips.append({"resource": rel, "provider": w_owner, "reason": _err(exc)[:160]})
            continue
        if not changed: continue
        if slot is not None:
            o_rel, info, _, o_chg, s_data = prepared[slot]
            prepared[slot] = (o_rel, {**info, "strings": info["strings"] + len(set(changed) - set(o_chg)), "sha256": sha256_bytes(data)}, data, {**o_chg, **changed}, s_data)
        else:
            rel_out = ("Strings/" + w_src.name) if is_str else ("Interface/" + ("Translations/" if rel.startswith("interface/translations/") else "") + w_src.name)
            prepared.append((rel, _res_info(rel_out, w_src, w_owner, "localized_strings" if is_str else "translation_txt", len(changed), raw, data, owner_terms=True), data, changed, raw))
def _iter_resource_pairs(rel, surface, source_data, output_data):
    if surface == "translation_txt":
        sp, op = _translation_txt_pairs(source_data), _translation_txt_pairs(output_data)
        if [k for k, _ in sp] == [k for k, _ in op]:
            occ = defaultdict(int)
            for (k, st), (_, ot) in zip(sp, op):
                n = occ[k]
                occ[k] += 1
                yield (k, n), st, ot
    elif surface == "localized_strings":
        kind = rel.rsplit(".", 1)[-1]
        src_m, out_m = parse_strings(source_data, kind), parse_strings(output_data, kind)
        yield from ((sid, decode_text(sr), decode_text(out_m[sid])) for sid, sr in src_m.items() if sid in out_m)
    elif surface == "mcm_config":
        sd, (od, od_dups) = _load_json_dups(source_data.decode("utf-8-sig"))[0], _load_json_dups(output_data.decode("utf-8-sig"))
        sv, ov = mcm_display_strings(sd), ([] if od_dups else mcm_display_strings(od))
        if len(sv) == len(ov): yield from ((i, s, o) for i, (s, o) in enumerate(zip(sv, ov)))
    elif surface in ("skse_ui", "tween_json"):
        sv, ov = iter_skse_tween_values(rel, source_data)[1], iter_skse_tween_values(rel, output_data)[1]
        if len(sv) == len(ov): yield from ((i, s, o) for i, ((ks, s), (ko, o)) in enumerate(zip(sv, ov)) if ks == ko)
    elif surface == "pex_notifications":
        ss, sp_s, se = _pex_string_table(source_data)
        os_, op_s, oe = _pex_string_table(output_data)
        if source_data[:ss] == output_data[:os_] and source_data[se:] == output_data[oe:] and len(sp_s) == len(op_s):
            yield from ((i, sr.decode("utf-8"), or_.decode("utf-8")) for i, (sr, or_) in enumerate(zip(sp_s, op_s)) if sr != or_)
def _corrupted_strings_sids(rel, source_data):
    return {sid for sid, raw in parse_strings(source_data, rel.rsplit(".", 1)[-1]).items() if _is_corrupted_string(raw) or is_mojibake_text(decode_text(raw))}
def _clean_repaired_text(tgt):
    if not (isinstance(tgt, str) and tgt and not has_kana(tgt) and not has_hangul(tgt) and not is_mojibake_text(tgt) and "??" not in tgt): return False
    if classify(tgt) == "CHT" or keep_source_text(tgt): return True
    if any(ord(c) >= 128 and c.isalpha() for c in tgt): return False
    words = re.findall(r"[A-Za-z]+", _TAG.sub(" ", tgt))
    return not words or all(keep_source_text(w) or (len(w) == 1 and w in "CFKMG") for w in words)
def _clean_target_ok(c, tgt, dictionary, surf):
    return c is not None and (((c[0] in ("CHT", "CHS", "OTHER") or keep_source_text(c[1])) and tgt == taiwan_unify(_s2twp_output(c[1]) if c[0] == "CHS" else c[1], surface=surf)) or _pair_ok(c[1], tgt, dictionary, surf))
def _repair_target_ok(sid, raw_b, tgt, dictionary, stem, kind, game, bsa_cache, surf):
    rep = _repair_string(sid, raw_b, dictionary, *_official_bsa_strings(game, stem, kind, bsa_cache), surface=surf)
    return rep is not None and (tgt == taiwan_unify(rep, surface=surf) or _verified_owner_pair(rep, tgt, dictionary, surface=surf))
def _pex_target_ok(wanted, s, o, dictionary):
    if not (s != o and s in wanted and _clean_cht(o)): return False
    if not isinstance(val := (dictionary.get(s) or dictionary.get(s.strip())), str): return False
    u = taiwan_unify(val, surface="vmad")
    exp = (s[:len(s) - len(s.lstrip())] + u + s[len(s.rstrip()):]) if u.strip() == u else u
    return o == exp or _verified_owner_pair(s, o, dictionary, surface="vmad")
def _resource_targets(rel, surface, source_data, data, dictionary, game, bsa_cache, changed=None):
    """{key: (source, target)} for every translated value the dictionary, the owner terms or the official text confirms; changed limits it to one fill's own edits."""
    is_loc, out = surface == "localized_strings", {}
    stem, kind = _STRINGS_REL.fullmatch(rel).groups() if is_loc else (None, None)
    raw_of, corrupt = (parse_strings(source_data, kind), _corrupted_strings_sids(rel, source_data)) if is_loc else ({}, ())
    ce_keys, wanted = [k for k, _ in iter_skse_tween_values(rel, source_data)[1]] if surface == "skse_ui" and rel == CE_TRANSLATION_INI.casefold() else None, pex_literals(Path(rel).stem, source_data) if surface == "pex_notifications" else ()
    for k, s, o in _iter_resource_pairs(rel, surface, source_data, data):
        if (o == s and k not in corrupt) or (changed is not None and (k[0] not in changed if surface == "translation_txt" else changed.get(k if is_loc else s) != o)): continue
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
    if (idx := rec.get("_tidx")) is None or idx[0] != len(rec["texts"]): idx = rec["_tidx"] = (len(rec["texts"]), {(o, i, s, n): (rt, v) for o, i, rt, s, n, v in reversed(rec["texts"])})
    if (hit := idx[1].get(identity)) is not None:
        rtype, val = hit
        if isinstance(val, int):
            kind, owner = strings_kind(rtype, identity[2]), None
            if original and (owner := (_original(sc, _strings_rel(plugin["name"], kind)) or (None,))[0]) is None: return (None, None, None) if with_raw else ((None, False) if with_corrupt else None)
            raw = sc.strings.lookup(plugin["name"], val, kind, owner)[0]
            if with_raw: return (decode_text(raw), raw, val) if raw is not None else (None, None, None)
            return ((decode_text(raw), _is_corrupted_string(raw)) if raw is not None else (None, False)) if with_corrupt else (decode_text(raw) if raw is not None else None)
        txt = decode_text(val)
        if with_raw: return (txt, val, None)
        return (txt, _is_corrupted_string(val)) if with_corrupt else txt
    return (None, None, None) if with_raw else ((None, False) if with_corrupt else None)
def _validated_installed_fill_targets(sc, dictionary):
    rejected = {_gap_key(g): g["text"] for g in getattr(sc, "rejected_gaps", ())}
    targets, game, bsa_cache = {k: {} for k in ("plugin_text", *_RESOURCE_SURFACES)}, getattr(sc, "game", getattr(getattr(sc, "ctx", None), "game", None)), {}
    if fills := [p for p in sc.parsed if _is_generated_fill(p)]:
        pos_hits, rec_hits, ja_hits = harvest_positional(sc), _read_source_receipts(sc, by_fill=True)[0], read_japanese_source()[0]
        patch_base, heal_clean = {k: p["name"] for p in sc.parsed if not _is_conflict_patch(p) and not _is_generated_fill(p) for k in _ids(p)} if any(_is_conflict_patch(p) for p in sc.parsed) else {}, {_gap_key(g): g["clean"] for g in getattr(sc, "heal_gaps", ()) if g.get("clean")}
    for fill in fills:
        for origin, oid, rt, sub, n, _v in fill["record"]["texts"]:
            if sc.record_winners.get((origin, oid)) == fill["path"] and (spos := sc.fill_source_positions.get((origin, oid))) is not None:
                ident, surf = (origin, oid, sub, n), ("vmad" if sub == "VMAD" else "plugin_text")
                src_p, (src, orig_raw, orig_sid), tgt = sc.parsed[spos], _plugin_field_text(sc, sc.parsed[spos], ident, original=True, with_raw=True), _plugin_field_text(sc, fill, ident)
                if src is not None and tgt is not None:
                    src_corrupt, cht_ok = orig_raw is not None and _is_corrupted_string(orig_raw), _clean_cht(tgt)
                    src_untrusted = orig_raw is not None and _unusable_raw(orig_raw, src, dictionary)
                    ok = not ((src_corrupt and "??" in tgt and src not in dictionary) or src_untrusted) and (_pair_ok(src, tgt, dictionary, surf) or (ident in rejected and _pair_ok(rejected[ident], tgt, dictionary, surf)))
                    if not ok and src_corrupt and _clean_repaired_text(tgt):
                        ok = (_clean_target_ok(heal_clean.get(ident), tgt, dictionary, surf)
                              or (orig_sid is not None and _repair_target_ok(orig_sid, orig_raw, tgt, dictionary, Path(src_p["name"]).stem, strings_kind(rt, sub), game, bsa_cache, "plugin"))
                              or (_decode_utf8(orig_raw) is None and not src_untrusted and src == tgt and classify_source(src) == "CHS" and tgt == taiwan_unify(_s2twp_output(src), surface=surf)))
                    if not ok and cht_ok:
                        if (jm := ja_hits.get((str(origin).casefold(), oid, sub, n))) is not None and src in jm and tgt == taiwan_unify(jm[src], surface=surf): ok = True
                        elif src not in dictionary:
                            holder = patch_base.get((origin, oid)) if _is_conflict_patch(src_p) else None
                            ph = pos_hits.get((_low(src_p), rt, *ident)) or (pos_hits.get((holder.casefold(), rt, *ident)) if holder else None)
                            rk = rec_hits.get((_low(fill), _low(src_p), *ident)) if ph is None else None
                            cand = ph if ph is not None else rk
                            if (cand is not None and cand[0] == src and tgt == taiwan_unify(owner_terms.apply(cand[0], cand[1]), surface=surf)
                                    and reuse_problem(cand[0], tgt) is None and _t6a_problem(getattr(sc, "ctx", None), {"text": src, "class": classify_source(src), "surface": surf, "record": rt, "subrecord": sub, "plugin": src_p["name"]}, tgt) is None): ok = True
                    if ok: targets["plugin_text"][ident] = (src, tgt)
    for rel, (owner, out_path) in sc.winners.items():
        if owner == FILL_MOD and (src_hit := _original(sc, *((rel, _CS_EN) if rel == _CS_ZHTW else (rel,)))):
            surf = _surface(rel) if src_hit[0] != "(overwrite)" or not rel.startswith("skse/plugins/") else None
            if surf:
                with suppress(_READ_ERRORS): targets[surf].update(_resource_targets(rel, surf, translation_source(sc, rel, src_hit[1]) if surf == "translation_txt" else src_hit[1].read_bytes(), out_path.read_bytes(), dictionary, game, bsa_cache))
    return targets
SOURCE_RECEIPT_NAME, SOURCE_RECEIPT_SCHEMA = "cht-fill-source-receipt.json", "modops.cht-fill-source-receipt.v1"
def _edge_ws(s): return s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]
def reuse_problem(en, cht):
    if not (isinstance(en, str) and isinstance(cht, str) and cht): return "not text"
    if _KANA.search(en) or _KANA.search(cht): return "kana (Japanese) text"
    if en == cht: return "target equals source"
    if classify_source(en) not in ("EN", "CHS"): return "source is not English or Simplified Chinese"
    if (en != en.strip() or cht != cht.strip()) and _edge_ws(en) != _edge_ws(cht): return "edge whitespace differs"
    return batch_problems(en, cht) or ("placeholders differ" if _placeholders(en) != _placeholders(cht) else None)
def _official_file(ctx):
    cand = getattr(ctx, "official_cache", None) or ((Path(pdir) / "modops-cht-official.json") if (pdir := getattr(ctx, "profile_dir", None)) else None)
    return Path(cand) if cand and Path(cand).is_file() else None
_T6A = {}
def _t6a_problem(ctx, gap, cht):
    try:
        off = _official_file(ctx)
        stamp, uid = (str(off), off.stat().st_mtime_ns if off else None), id(_unify())
        if _T6A.get("official") != stamp or _T6A.get("unify") != uid or "rules" not in _T6A:
            import modops_closure
            _T6A["rules"], _T6A["official"], _T6A["unify"] = modops_closure.Rules(official_cache=off), stamp, uid
        return _T6A["rules"].problem({"en": gap["text"], "class": gap.get("class", "EN"), "surface": gap.get("surface", ""), "record": gap.get("record", ""), "field": gap.get("subrecord", ""), "plugin": gap.get("plugin", "")}, cht)
    except Exception as exc: return "validator unavailable: " + type(exc).__name__
def _read_source_receipts(sc, *, by_fill=False):
    hits, stats, seen, srcs = {}, {"used": 0, "by_plugin": defaultdict(int), "rejected": defaultdict(int), "receipts": 0}, {}, {_low(p): p for p in getattr(sc, "parsed", ()) if not _is_generated_fill(p)}
    orig, base_w = {k: sn for sn, p in srcs.items() for k in _ids(p)}, {k: sn for sn, p in srcs.items() if not _is_conflict_patch(p) for k in _ids(p)}
    for fill in getattr(sc, "parsed", ()):
        if not _is_generated_fill(fill) or any(map(fill["record"].get, _UNSOUND)): continue
        folder = Path(fill["path"]).parent
        if folder not in seen:
            d = read_json_or(folder / SOURCE_RECEIPT_NAME, encoding="utf-8")
            cf = {k.casefold(): v for k, v in d["fills"].items() if isinstance(k, str)} if isinstance(d, dict) and d.get("schema") == SOURCE_RECEIPT_SCHEMA and isinstance(d.get("fills"), dict) else None
            seen[folder] = cf if cf is not None and len(cf) == len(d["fills"]) else None
            stats["receipts"] += seen[folder] is not None
        if not isinstance(entry := (seen[folder] or {}).get(_low(fill)), dict): continue
        try: dg = hash_file(Path(fill["path"]))
        except OSError: continue
        if dg != entry.get("sha256"):
            stats["rejected"]["fill changed since the receipt"] += 1
            continue
        if not isinstance(rows := entry.get("entries", ()), list):
            if "entries" in entry: stats["rejected"]["malformed row"] += 1
            continue
        cur = {(o, i, s, n): decode_text(v) for o, i, _r, s, n, v in fill["record"]["texts"] if not isinstance(v, int)}
        owners, recs = [s for s in srcs.values() if _fill_source_prefix_matches(fill, s)], _ids(fill)
        owner_cf = {exact[0]} if (exact := [sn for s in owners if recs <= _ids(s) and any(orig.get(k) == (sn := _low(s)) for k in recs)] or [sn for s in owners if recs <= _ids(s) and any(base_w.get(k) == (sn := _low(s)) for k in recs)]) else ({owners[0]["name"].casefold()} if len(owners) == 1 and recs <= owners[0]["record"]["records"] else set())
        for row in rows:
            try:
                plg, o, i, s, n, en, cht = row
                if not (isinstance(plg, str) and isinstance(o, str) and isinstance(s, str) and type(i) is int and type(n) is int): raise TypeError
                key, p_cf = (o, i, s, n), plg.casefold()
            except (AttributeError, TypeError, ValueError):
                stats["rejected"]["malformed row"] += 1
                continue
            if prob := ("receipt plugin does not match fill" if p_cf not in owner_cf else "fill text differs from the receipt" if cur.get(key) != cht else reuse_problem(en, cht)): stats["rejected"][prob] += 1
            else: hits[(_low(fill), p_cf, *key) if by_fill else (p_cf, *key)] = (en, cht)
    return hits, stats
JAPANESE_SOURCE_SCHEMA, JAPANESE_SOURCE_PATH = "modops.cht-japanese-source.v1", ROOT / "config/cht-japanese-source.json"
_JA_FORMID = re.compile(r"^([^:]+):([0-9A-Fa-f]{1,8})$")
def japanese_problem(ja, cht):
    if not (isinstance(ja, str) and isinstance(cht, str) and cht.strip()): return "not text"
    if _KANA.search(cht): return "target still has kana"
    if ja == cht: return "target equals source"
    if classify(cht) != "CHT": return "target is not Traditional Chinese"
    if is_mojibake_text(cht): return "target contains mojibake or corrupted characters"
    if _edge_ws(ja) != _edge_ws(cht): return "edge whitespace differs"
    return "placeholders differ" if _placeholders(ja) != _placeholders(cht) else ("tags, placeholders, numbers or line breaks differ" if protected_tokens(ja) != protected_tokens(cht) else None)
def read_japanese_source(path=None):
    hits, rejected = {}, defaultdict(int)
    if (data := read_json_or(Path(path) if path else JAPANESE_SOURCE_PATH, encoding="utf-8")) is None: return hits, {}
    if not isinstance(data, dict) or data.get("schema") != JAPANESE_SOURCE_SCHEMA: return hits, {"schema": 1}
    if not isinstance(rows := data.get("entries", []), list): return hits, {"malformed row": 1}
    for row in rows:
        try:
            if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in ("formid", "subrecord", "plugin", "ja", "cht")) or type(n := row.get("n", 0)) is not int: raise TypeError
            m = _JA_FORMID.match(row["formid"])
            key, ja, cht = (m.group(1).casefold(), int(m.group(2), 16), row["subrecord"], n), row["ja"], row["cht"]
        except (KeyError, AttributeError, TypeError, ValueError):
            rejected["malformed row"] += 1
            continue
        if prob := (japanese_problem(ja, cht) or ("source is not Japanese" if not is_japanese_source(ja, japanese_plugin=True) else None)): rejected[prob] += 1
        else: hits.setdefault(key, {})[ja] = cht
    return hits, dict(rejected)
def _id_exact_entries(dictionary):
    return {k: v for k, v in dictionary.items() if isinstance(v, str) and classify_source(k) == "ID" and classify(v) == "CHT" and not _KANA.search(v) and not is_mojibake_text(v) and _placeholders(k) == _placeholders(v)}
@owner_terms.one_stat_per_run()
def build_cht_fill(ctx, dictionary, out_path, scan=None, japanese_source=None):
    from modops import BASE_MASTERS
    from modops_conflicts import generator_owners, is_foreign_generator_output
    sc = scan or scan_profile(ctx)
    usable, rejected = _usable_fill_dictionary(sc, dictionary)
    ja_hits, ja_rejected = read_japanese_source(japanese_source)
    receipt_hits, receipt_stats = _read_source_receipts(sc)
    out_path, by_plugin = Path(out_path), defaultdict(list)
    skipped, src_over = {"localized": defaultdict(int), "unsupported_record": defaultdict(int), "no_dictionary_entry": 0, "records": [], "conflict_patch_wins": 0}, {_gap_key(g): g for g in getattr(sc, "refill_gaps", ())}
    candidates = {_gap_key(g): ((idx if o["text"] == g["text"] else None, o) if (o := src_over.get(_gap_key(g))) is not None else (idx, g)) for idx, g in enumerate(sc.gaps) if _in_plugin(g)}
    for k, g in src_over.items(): candidates.setdefault(k, (None, g))
    positional = harvest_positional(sc)
    for g in getattr(sc, "japanese_gaps", ()):
        if _in_plugin(g): candidates.setdefault(_gap_key(g), (None, g))
    for g in getattr(sc, "heal_gaps", ()):
        if g.get("string_id") is None:
            ck = _gap_key(g)
            candidates[ck] = (candidates[ck][0] if ck in candidates else None, g)
    for g in getattr(sc, "accent_gaps", ()):
        if g["text"] in usable and not (sc.parsed[g["parsed"]]["record"]["localized"] and g.get("string_id") is not None): candidates.setdefault(_gap_key(g), (None, g))
    for g in getattr(sc, "rejected_gaps", ()):
        if usable.get(g["text"]) not in (None, taiwan_unify(g["winner"])) and g["text"] not in sc.rejected: candidates[_gap_key(g)] = (None, g)
    ja_skips, ja_emitted, refill_skips, refill_emitted = [], [], [], []
    def add_skip(lst, gap, reason): lst.append({k: gap.get(k) for k in ("mod", "plugin", "formid", "record", "subrecord", "n", "text")} | {"reason": reason})
    owners = generator_owners(Path(mo2) / "mods", generated=_catalogue_generated(ctx)) if (mo2 := getattr(ctx, "mo2", None)) is not None else {}
    if foreign := {i for i, p in enumerate(sc.parsed) if p["mod"] != GAME_LABEL and is_foreign_generator_output(p["name"], p["mod"], owners)}:
        for idx, g in candidates.values():
            if idx is None and g.get("parsed") in foreign: add_skip(refill_skips, g, "generator_output_not_owned")
        candidates = {k: v for k, v in candidates.items() if v[1].get("parsed") not in foreign}
    patch_skip, patch_pos, patch_base = getattr(sc, "patch_skip", None) or set(), {i for i, p in enumerate(sc.parsed) if _is_conflict_patch(p)}, {}
    if patch_pos:
        patch_base = {k: p["name"] for i, p in enumerate(sc.parsed) if i not in patch_pos and not _is_generated_fill(p) for k in _ids(p)}
        patch_gaps, kept = {_gap_key(g): (i, g) for i, g in enumerate(sc.gaps) if _in_plugin(g) and g.get("parsed") in patch_pos}, {}
        for ck, (idx, g) in candidates.items():
            if (g["origin"], g["object_id"]) in patch_skip and g.get("parsed") not in patch_pos:
                skipped["conflict_patch_wins"] += 1
                if idx is None: add_skip(refill_skips, g, "conflict patch wins the record")
                if ck in patch_gaps: kept[ck] = patch_gaps[ck]
            else: kept[ck] = (idx, g)
        candidates = kept
    def queue(idx, gap, cht): by_plugin[gap["parsed"]].append((idx, gap, cht))
    for idx, gap in candidates.values():
        if "unified" in gap or (gap.get("corrupted_source") and not (gap.get("raw_corrupt") and not gap.get("raw_ambig") and "??" not in gap["text"] and not is_mojibake_text(gap["text"]) and gap.get("class") in ("EN", "CHS", "JA"))):
            rep, clean = repair_mojibake_text(gap["text"]), gap.get("clean")
            rep_ok = not is_mojibake_text(rep)
            cht = (gap.get("unified") or (None if gap.get("raw_ambig") else usable.get(gap["text"]) or (usable.get(rep) if rep_ok else None))
                   or (rep if rep_ok and gap.get("raw_corrupt") and "??" not in rep and not gap.get("raw_ambig") else None)
                   or (clean and (taiwan_unify(_s2twp_output(clean[1]) if clean[0] == "CHS" else clean[1]) if clean[0] in ("CHT", "CHS") else usable.get(clean[1])))
                   or (rep if rep_ok and rep != gap["text"] and not gap.get("raw_ambig") and not (gap.get("raw_corrupt") and "??" in rep) else None) or (clean[1] if clean else None))
            if cht: queue(idx if classify(cht) == "CHT" else None, gap, taiwan_unify(cht, surface=gap["surface"]))
            else: add_skip(refill_skips, gap, "corrupted source text has no clean replacement")
            continue
        if gap.get("class") == "JA":
            hit = ja_hits.get((str(gap["origin"]).casefold(), gap["object_id"], gap["subrecord"], gap["n"]))
            if gap.get("string_id") is not None or hit is None or gap["text"] not in hit:
                add_skip(ja_skips, gap, "japanese source in a localized STRINGS table is not filled" if gap.get("string_id") is not None else ("no japanese-source translation at this field" if hit is None else "japanese source text changed"))
            else:
                queue(None, {**gap, "positional": True, "japanese_source": True}, taiwan_unify(hit[gap["text"]], surface=gap["surface"]))
                ja_emitted.append(gap)
            continue
        if not gap.get("raw_ambig") and (cht := usable.get(gap["text"]) or (None if gap.get("raw_corrupt") and "??" in gap["text"] else _translation_for(gap["text"], usable, gap["surface"]))) is not None:
            if not (sc.parsed[gap["parsed"]]["record"]["localized"] and gap.get("string_id") is not None):
                queue(idx, gap, taiwan_unify(cht, surface=gap["surface"]))
                if idx is None: refill_emitted.append(gap)
            continue
        hit = positional.get((gap["plugin"].casefold(), gap["record"], *_gap_key(gap)))
        if hit is None and gap.get("parsed") in patch_pos and (holder := patch_base.get((gap["origin"], gap["object_id"]))): hit = positional.get((holder.casefold(), gap["record"], *_gap_key(gap)))
        if hit is None and gap.get("string_id") is None and (kept := receipt_hits.get((gap["plugin"].casefold(), *_gap_key(gap))) or (receipt_hits.get((h.casefold(), *_gap_key(gap))) if gap.get("parsed") in patch_pos and (h := patch_base.get((gap["origin"], gap["object_id"]))) else None)) is not None:
            if kept[0] == gap["text"]:
                hit = kept
                receipt_stats["used"] += 1
                receipt_stats["by_plugin"][gap["plugin"]] += 1
            else: receipt_stats["rejected"]["source English changed"] += 1
        raw_out = (taiwan_unify(_s2twp_output(gap["text"]), surface=gap["surface"]) if gap.get("class") == "CHS" else gap["text"]) if gap.get("raw_corrupt") and "??" not in gap["text"] and not gap.get("raw_ambig") else None
        if hit and hit[0] == gap["text"] and gap.get("string_id") is None:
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
    winners, order, win_cache, game, bsa_cache = getattr(sc, "fill_record_winners", sc.record_winners), [p["name"] for p in sc.parsed if not _is_generated_fill(p)], {}, getattr(sc, "game", getattr(ctx, "game", None)), {}
    def orig_strings(name, sid, kind): return sc.strings.lookup(name, sid, kind, hit[0]) if (hit := _original(sc, _strings_rel(name, kind))) else (None, None)
    def repair_loc(name, sid, kind, raw): return _repair_string(sid, raw, usable, *_official_bsa_strings(game, Path(name).stem, kind, bsa_cache), surface="plugin")
    def one(pos, items):
        res = _fill_one(sc.parsed[pos], items, winners, load_order=order, winning_cache=win_cache, localized_lookup=orig_strings, repair_lookup=repair_loc, dictionary=usable)
        res["items"] = items
        return sc.parsed[pos], res
    # Patch fills load last; a patch-won parent another fill borrows is already a verbatim patch copy, so it is never re-emitted unchanged.
    built = [one(pos, it) for pos, it in sorted(by_plugin.items(), key=lambda kv: (kv[0] in patch_pos, kv[0]))]
    refusals = defaultdict(list)
    for p, b in built:
        skipped["records"].extend(b["skipped"])
        for e in b["skipped"]:
            if e.get("formid") or e.get("plugin"): refusals[(_low(p), e.get("formid"))].append(e["reason"])
    loaded, kept_built = {_low(p) for p in sc.parsed if not _is_generated_fill(p)} | {m.casefold() for m in BASE_MASTERS}, []
    for p, b in built:
        if (absent := [m for m in b.get("masters", ()) if m.casefold() not in loaded]) and b["records"] and not _is_conflict_patch(p):
            rsn = "fill master inactive or absent: " + ", ".join(absent)
            skipped["records"].append({"plugin": p["name"], "mod": p["mod"], "reason": rsn})
            refusals[(_low(p), None)].append(rsn)
        else: kept_built.append((p, b))
    emitted_keys = {(p["path"], k) for p, b in kept_built for k in b["keys"]}
    def refusal_msg(gap, default):
        pn = _low(sc.parsed[gap["parsed"]])
        return "; ".join(dict.fromkeys(r)) if (r := refusals.get((pn, gap["formid"]), ()) or refusals.get((pn, None), ())) else default
    for lst, emitted, msg in ((refill_skips, refill_emitted, "refill record not emitted despite a translation"), (ja_skips, ja_emitted, "japanese-source record not emitted despite a translation")):
        for g in emitted:
            if (sc.parsed[g["parsed"]]["path"], (g["origin"], g["object_id"])) not in emitted_keys: add_skip(lst, g, refusal_msg(g, msg))
    built, res_dict = [(p, b) for p, b in kept_built if b["records"]], {**_id_exact_entries(dictionary), **usable}
    resources, files, filled, receipt_fills = _resource_fills(sc, res_dict), [], set(), {}
    validated_targets = {k: {} for k in ("plugin_text", *_RESOURCE_SURFACES)}
    if built: out_path.parent.mkdir(parents=True, exist_ok=True)
    stem_counts = Counter(Path(p["name"]).stem.casefold() for p, _ in built)
    for plugin, b in built:
        label = plugin["name"] if stem_counts[Path(plugin["name"]).stem.casefold()] > 1 else Path(plugin["name"]).stem
        target = out_path if len(built) == 1 else out_path.with_name(f"{out_path.stem} - {label}{out_path.suffix}")
        target.write_bytes(b["data"])
        receipt_fills[target.name] = {"sha256": sha256_bytes(b["data"]), "entries": [[plugin["name"], *_gap_key(g), g["text"], cht] for _, g, cht in b.get("items", ()) if g.get("positional") and not g.get("japanese_source") and (g["origin"], g["object_id"]) in b["keys"]]}
        actual = {(o, i, s, n): decode_text(v) for o, i, _r, s, n, v in read_plugin_text(target, all_groups=True)["texts"] if not isinstance(v, int)}
        for ident, pair in b["validated_targets"].items():
            if actual.get(ident) != pair[1]: raise ValueError(f"fill replacement did not round-trip: {plugin['name']} {ident[0]}:{ident[1]:06X} {ident[2]}.{ident[3]}")
            validated_targets["plugin_text"][ident] = pair
        filled |= b["filled"]
        files.append({"path": str(target), "source": plugin["name"], "source_mod": plugin["mod"], "records": b["records"], "strings": b["strings"], "masters": b["masters"]})
    if receipt_fills:
        (out_path.parent / SOURCE_RECEIPT_NAME).write_text(json.dumps({"schema": SOURCE_RECEIPT_SCHEMA, "fills": receipt_fills}, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    resource_files, changes, repaired_sids = [], {}, {}
    for res in resources:
        rel, info, data, changed, src_data = (*res, None) if len(res) == 4 else res
        if info["surface"] in _RESOURCE_SURFACES: validated_targets[info["surface"]].update(_validated_resource_targets(rel, info, data, changed, res_dict, src_data, game=game, bsa_cache=bsa_cache))
        if info["surface"] == "localized_strings" and src_data is not None: repaired_sids[rel] = _corrupted_strings_sids(rel, src_data)
        target = out_path.parent / info["relative"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        resource_files.append({**info, "path": str(target)})
        changes[rel] = changed
    for idx, gap in enumerate(sc.gaps):
        rel, key = ((gap["plugin"], gap["formid"]) if (s := gap["surface"]) == "translation_txt" else ((_CS_ZHTW if gap["plugin"] == _CS_EN and _CS_ZHTW in changes else gap["plugin"], gap["text"]) if s in ("mcm_config", "skse_ui", "tween_json", "pex_notifications") else (gap.get("strings_path"), gap.get("string_id"))))
        if s == "translation_txt":
            if (rel, key, gap.get("n")) in validated_targets["translation_txt"]: filled.add(idx)
        elif key in changes.get(rel, {}) and classify(got := changes[rel][key]) == "CHT" and not is_mojibake_text(got):
            if (s == "pex_notifications" or _pair_ok(gap["text"], got, res_dict, s)
                    or (s == "skse_ui" and rel == CE_TRANSLATION_INI.casefold() and _ce_value_target(gap["formid"], gap["text"]) == got)
                    or (gap.get("string_id") is not None and (is_mojibake_text(gap["text"]) or key in repaired_sids.get(rel, ())))): filled.add(idx)
    counts = {"plugin_text": sum(f["strings"] for f in files), "translation_txt": 0, "localized_strings": 0}
    for res in resource_files: counts[res["surface"]] = counts.get(res["surface"], 0) + res["strings"]
    rej_by_text = {r["en"]: r["reason"] for r in rejected}
    skipped_gaps, reasons, by_mod = [], defaultdict(int), defaultdict(lambda: defaultdict(int))
    for idx, gap in enumerate(sc.gaps):
        if idx not in filled:
            txt = gap["text"]
            rsn = ("generator_output_not_owned" if _in_plugin(gap) and gap.get("parsed") in foreign else
                   ("resource not emitted or source text mismatch" if not _in_plugin(gap) else
                    "localized STRINGS resource not emitted or ID missing" if gap.get("string_id") is not None else
                    refusal_msg(gap, "plugin record not emitted despite usable dictionary")) if (txt in usable or _translation_for(txt, usable, gap["surface"]) is not None) else
                   f"dictionary rejected: {rej_by_text[txt]}" if txt in rej_by_text else "no_dictionary_entry")
            skipped_gaps.append({k: gap.get(k) for k in ("mod", "plugin", "formid", "record", "subrecord", "n", "surface", "text", "string_id", "strings_path")} | {"reason": rsn})
            reasons[rsn], by_mod[gap["mod"]][rsn] = reasons[rsn] + 1, by_mod[gap["mod"]][rsn] + 1
    for it in (*refill_skips, *ja_skips): reasons[it["reason"]] += 1
    skipped.update({"gaps": skipped_gaps, "refill": refill_skips,
        "receipt_reuse": {"receipts": receipt_stats["receipts"], "used": receipt_stats["used"], "by_plugin": dict(sorted(receipt_stats["by_plugin"].items())), "rejected": dict(sorted(receipt_stats["rejected"].items()))},
        "japanese_source": {"gaps": ja_skips, "rejected_entries": ja_rejected, "emitted": len(ja_emitted) - sum(1 for it in ja_skips if it["reason"].startswith("japanese-source record not emitted"))},
        "by_reason": dict(sorted(reasons.items())), "by_mod": {n: dict(sorted(c.items())) for n, c in sorted(by_mod.items())},
        "owner_terms": list(getattr(sc, "owner_term_skips", ())), "localized": dict(skipped["localized"]), "unsupported_record": dict(skipped["unsupported_record"]),
    })
    return {"files": files, "resource_files": resource_files, "surface_strings": counts, "strings": sum(counts.values()), "records": sum(f["records"] for f in files), "skipped": skipped, "rejected_entries": rejected, "filled": filled, "validated_targets": validated_targets, "scan": sc}
_PROTECTED, _FORMAT_SPEC = re.compile(r"(?i:\[pagebreak\])|<[^>]*>|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}|[0-9]+(?:\.[0-9]+)?"), re.compile(r"%[-+#0-9.]*[a-zA-Z%]")
_WORD, _MAX_TERM_WORDS = re.compile(r"[A-Za-z0-9']+"), 8
_GLOSSARY_STOPWORDS = frozenset(("a an the i me my mine myself we us our ours ourselves you your yours yourself yourselves he him his himself she her hers herself it its itself they them their theirs themselves this these that those who whom whose whoever what which whatever whichever someone anyone everyone nobody somebody anybody everybody something anything everything nothing each every either neither both all any some none few many much more most another other others such several enough less little of in on at to for from with by as into onto upon out off up down over under above below across through between among around about along against beside besides behind beyond before after during since until till within without toward towards throughout underneath and or but nor yet if than then because although though unless while whereas whether so lest am is are was were be been being do does did doing done have has had having can could may might must shall should will would not no yes oh ah uh um hmm hey hi okay ok oops alas aye").split())
def is_glossary_stopword(term): return isinstance(term, str) and term.strip().rstrip(".,!?;:…'\"’”)]}").casefold() in _GLOSSARY_STOPWORDS
def protected_tokens(text): return sorted(_PROTECTED.findall(text)), _FORMAT_SPEC.findall(text), text.count("\n")  # format specifiers are positional
def source_class(text): return "JA" if isinstance(text, str) and _KANA.search(text) else classify_source(text)
def batch_problems(source, translation, *, english_words=()):
    if isinstance(translation, str) and _KANA.search(translation): return "value contains kana (Japanese text is not Chinese)"
    if has_hangul(translation): return "value contains Hangul (Korean text is not Chinese)"
    if isinstance(translation, str) and is_mojibake_text(translation): return "value contains mojibake or corrupted characters"
    if classify(translation) != "CHT" and not (source == translation and protected_only_source(source, english_words=english_words)): return "value is not Traditional Chinese"
    return "tags, placeholders, numbers or line breaks differ" if protected_tokens(source) != protected_tokens(translation) else None
_CORPUS_NONPROSE = re.compile(r"(?i)<[^>]*>|https?://[^\s<>\"']+|\bwww\.[^\s<>\"']+|\b(?:img|image|icon|path|file):[^\s<>\"']+|(?<!\w)[A-Za-z]:[\\/][^\s<>\"']+|(?<!\w)[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+(?:[/\\][^\s<>\"']*)?|(?<!\w)[A-Za-z0-9_-]+(?:[/\\][A-Za-z0-9_.-]+)+")
def corpus_case_counts(texts, counts=None):
    counts = {} if counts is None else counts
    for txt in texts:
        if isinstance(txt, str):
            clean = _CORPUS_NONPROSE.sub(lambda m: " " * len(m.group()), txt)
            for tok in _WORD.finditer(clean):
                w, k = tok.group(), tok.group().casefold()
                if w.islower(): counts.setdefault(k, [0, 0])[0] += 1
                elif w[:1].isupper() and (pfx := clean[:tok.start()].rstrip(" \t")) and pfx[-1] not in ".!?…\n\r\"'“”‘’<>:)]}": counts.setdefault(k, [0, 0])[1] += 1
    return counts
def lowercase_corpus_words(texts): return {k for k, (low, _cap) in corpus_case_counts(texts).items() if low}
def is_enforced_glossary_term(term, lowercase_words=()): return bool(isinstance(term, str) and not is_glossary_stopword(term) and (words := _WORD.findall(term)) and (len(words) != 1 or words[0].casefold() not in lowercase_words))
_GLOSSARY_EN_ENDINGS, _GLOSSARY_ZH_SENTENCE, _HTML_TAG_RE, _GLOSSARY_MISS = (".", "?", "!", "…"), frozenset("。？！；，…"), re.compile(r"<[^>]*>"), object()
_GLOSSARY_ENTRY_CACHE: dict[tuple, dict] = {}
@lru_cache(maxsize=32)
def _mainland_re(terms): return re.compile("|".join(parts)) if (parts := [re.escape(t) for t in terms if t]) else None
def glossary_ambiguous_keys(entries, official_ambiguous=(), chosen_keys=()):
    seen, collisions = {}, set()
    for en, zh in entries.items():
        if isinstance(en, str) and isinstance(zh, str):
            if (prev := seen.get(k := en.casefold())) is None: seen[k] = zh
            elif prev != zh: collisions.add(k)
    return frozenset(collisions | ({e.casefold() for e in official_ambiguous if isinstance(e, str)} - {e.casefold() for e in chosen_keys if isinstance(e, str)}))
def glossary_term_value(en, zh, *, lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    if not (isinstance(zh, str) and zh and is_enforced_glossary_term(en, lowercase_words)): return None
    words, mre = _WORD.findall(en), _mainland_re(tuple(mainland_terms))
    if not words or len(words) > 4 or en.rstrip().endswith(_GLOSSARY_EN_ENDINGS) or any(m in zh for m in _GLOSSARY_ZH_SENTENCE) or en.casefold() in ambiguous_keys or (mre is not None and mre.search(strip_unify_protected(zh)) is not None):
        return None
    disp = _HTML_TAG_RE.sub("", zh) if "<" in zh else zh
    return None if len("".join(disp.split())) > max(10, 4 * len(words) + 6) else zh
class _GlossaryIndex(dict):
    def __init__(self):
        super().__init__()
        self.forms = {}
def glossary_index(entries, limit_words=_MAX_TERM_WORDS, *, lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    blocked, index, lowercase = glossary_ambiguous_keys(entries, ambiguous_keys), _GlossaryIndex(), frozenset(lowercase_words)
    ckey = (mterms := tuple(mainland_terms), id(_unify()), glossary_term_value, is_enforced_glossary_term, is_glossary_stopword, strip_unify_protected)
    if (cache := _GLOSSARY_ENTRY_CACHE.get(ckey)) is None:
        if len(_GLOSSARY_ENTRY_CACHE) >= 16: _GLOSSARY_ENTRY_CACHE.pop(next(iter(_GLOSSARY_ENTRY_CACHE)))
        cache = _GLOSSARY_ENTRY_CACHE[ckey] = {}
    for pair in entries.items():
        if (words := cache.get(pair, _GLOSSARY_MISS)) is _GLOSSARY_MISS:  # casefolded words of a usable pair, else None; the caller's own word sets are checked below
            en, cht = pair
            words = [w.casefold() for w in _WORD.findall(en)] if len(en) <= 80 and en.strip() == en and "{" not in en and "{" not in (cht or "") and glossary_term_value(en, cht, mainland_terms=mterms) is not None else None
            if len(cache) < 200000: cache[pair] = words
        if words and len(words) <= limit_words and not (len(words) == 1 and words[0] in lowercase) and pair[0].casefold() not in blocked:
            if index.setdefault(key := " ".join(words), pair)[1] == pair[1] and pair[0] not in (v := index.forms.setdefault(key, [])): v.append(pair[0])
    return index
_GLOSSARY_HIDDEN = re.compile(r"<[^>]*>|\[[^\]]*\]|%(?:[0-9]+\$)?[-+#0-9.]*[A-Za-z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")
_SCRIPT_FONT_FACES = frozenset(("magescriptfont", "dwemerfont", "daedricfont", "falmerfont", "dragonfont"))
_SOURCE_TAG, _FONT_FACE = re.compile(r"<!--.*?-->|<[^>]*>", re.DOTALL), re.compile(r"""\bface\s*=\s*(['"])\$([A-Za-z]+Font)\1""", re.I)
_KEEP_CODES = frozenset(("NOTUSED", "PDGAXP", "PLAYSTATION", "OohQ", "Th", "ARMR", "BFCO", "FEC", "MCE", "RIT", "XBOW", "XBOX", "ZAP", "HUD"))
_KEEP_SOURCE_BRACKET, _KEEP_BOOK_TAG = re.compile(r"\[([A-Za-z0-9_/-]+)\]\Z"), re.compile(r"\[pagebreak\]|<\s*/?\s*(?:font|p|br|b|i|u|div|span|center|strong|em|img|hr)\b[^>]*>", re.I)
@lru_cache(maxsize=1)
def _keep_source_dictionary_words():
    words = set(_GLOSSARY_STOPWORDS) | set(("sky junk iron sword armor armour bow blade blades load heavy dummy vanilla sack vile maul conditioning inhale shout shouts spell dragon attack press start save cancel open close play yes no hello world word words item items name names page light dark water fire steel gold silver stone music temp teleport").split())
    if isinstance(ent := (read_json_or(ROOT / "config/cht-dictionary.json", {}) or {}).get("entries"), dict): words.update(k.casefold() for k in ent if isinstance(k, str) and re.fullmatch(r"[A-Za-z]{2,}", k))
    return frozenset(words)
def _script_font_only_source(text):
    if not isinstance(text, str) or "<font" not in text.casefold(): return False
    active, prev, letters = [], 0, False
    for tag in _SOURCE_TAG.finditer(text):
        if any(c.isalpha() for c in text[prev:tag.start()]):
            if not active or not active[-1]: return False
            letters = True
        mk = tag.group()
        if re.match(r"<\s*/\s*font\b", mk, re.I):
            if not active: return False
            active.pop()
        elif re.match(r"<\s*font\b", mk, re.I):
            active.append((f.group(2).casefold() in _SCRIPT_FONT_FACES) if (f := _FONT_FACE.search(mk)) else (active[-1] if active and "face" not in mk.casefold() else False))
        prev = tag.end()
    return bool(active and active[-1]) if any(c.isalpha() for c in text[prev:]) else letters
_KEEP_STRIP = re.compile(r"<[^>]*>|(?i:\[pagebreak\])|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")
_KEEP_PRINTF = re.compile(r"%%|%(?:[0-9]+\$)?[-+#0-9.]*[diouxXeEfFgGaAcspn](?![A-Za-z])")
_ROMAN, _ROMAN_WORDS = re.compile(r"M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"), frozenset(("MIX", "DIV", "LIV"))
def keep_source_reason(text, *, english_words=()):
    if _script_font_only_source(text): return "cipher script text (Dwemer, Daedric, Falmer, Dragon or mage font)"
    if not isinstance(text, str): return None
    if bm := _KEEP_SOURCE_BRACKET.fullmatch(text):
        tok, parts = bm.group(1), bm.group(1).split("-")
        if re.fullmatch(r"/[A-Za-z_][A-Za-z0-9_-]*/|(?:is|has)[A-Z][A-Za-z0-9_]*|[a-z][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*", tok) or (len(parts) > 1 and all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", p) for p in parts) and any(re.search(r"[a-z][A-Z]|[0-9]|_", p) for p in parts)):
            return "technical id (animation or keyword tag)"
    if _KEEP_BOOK_TAG.search(text) and (vp := "".join(_KEEP_BOOK_TAG.sub("", text).split())) and all(unicodedata.category(c).startswith("P") for c in vp):
        return "format token (book markup around punctuation only)"
    vis = _KEEP_PRINTF.sub(" ", _KEEP_STRIP.sub(" ", text)).strip()
    if re.search(r"[A-Za-z][%°]", vis) or not vis or len("".join(vis.split())) > 12 or not re.fullmatch(r"(?:[+-]?\d+(?:\.\d+)?(?:%|[ \t]*°[CFK]?)?|[A-Za-z0-9]+)(?:[ \t-]+(?:[+-]?\d+(?:\.\d+)?(?:%|[ \t]*°[CFK]?)?|[A-Za-z0-9]+))*", vis): return None
    if vis == "CBBE 3BA": return "technical id (body mesh code)"
    ordinary, corpus = _keep_source_dictionary_words(), english_words if isinstance(english_words, (set, frozenset)) else frozenset(w.casefold() for w in english_words if isinstance(w, str))
    if (len(vis) == 1 and vis.isupper()) or (2 <= len(vis) <= 7 and _ROMAN.fullmatch(vis) and vis not in _ROMAN_WORDS and vis.casefold() not in ordinary and vis.casefold() not in corpus):
        return "format token (single letter or roman numeral)"
    words = re.findall(r"[A-Za-z]+", vis)
    if any(len(w) > 1 and w.islower() for w in words): return None
    if any(w not in _KEEP_CODES and (w.casefold() in ordinary or w.casefold() in corpus) for w in words): return None
    coded = bool(re.search(r"[A-Za-z]-?\d|\d-?[A-Za-z]", re.sub(r"[+-]?\d+(?:\.\d+)?(?:[ \t]*-[ \t]*[+-]?\d+(?:\.\d+)?)?(?:%|[ \t]*°[CFK]?)", "", vis)))
    return "technical id (acronym or product code)" if all(w in _KEEP_CODES or (w.isupper() and (len(w) <= 2 or (len(w) <= 4 and (coded or not any(c in "AEIOUY" for c in w))))) or (sum(c.isupper() for c in w) >= 3 and any(c.islower() for c in w) and re.fullmatch(r"(?:[A-Z][a-z]?){3,6}", w)) for w in words) else None
def keep_source_text(text, *, english_words=()): return keep_source_reason(text, english_words=english_words) is not None
def protected_only_source(text, *, english_words=()):
    return isinstance(text, str) and ((_GLOSSARY_HIDDEN.search(text) is not None and all(re.search(r"[A-Za-z]", s) is None for s in _glossary_visible_segments(text))) or keep_source_text(text, english_words=english_words))
def _glossary_visible_segments(text):
    prev = 0
    for m in _GLOSSARY_HIDDEN.finditer(text):
        if prev < m.start(): yield text[prev:m.start()]
        prev = m.end()
    if prev < len(text): yield text[prev:]
_GLOSSARY_CONTEXT_PATTERNS = {k: tuple(re.compile(e, re.I) for e in v) for k, v in {
    "iron": (r"\bIron Maiden\b", r"\bMeteoric Iron\b", r"\bAtronach Iron\b", r"\bIron Hearts\b", r"\bHot Iron\b", r"\bIron as Tribute\b"),
    "load": (r"\bHeavy[- ]Load\b", r"\bHowl Load\b"), "dummy": (r"\b(?:Animal Strength|Animal Vitality|Totem Blessing) Dummy\b", r"\bDummy Ability\b"),
    "vanilla": (r"\bVanilla (?:Cake|Extract|Bean|Powder|Icing|Cream)\b", r"\bChocolate Vanilla\b", r"\bExtract from Vanilla Plant\b", r"\b(?:tsp|teaspoons?|cups?)\s+(?:of\s+)?Vanilla\b"),
    "sack": (r"\bSack of Flour\b",), "bow": (r"\bBow down\b",), "the pale": (r"\bthe Pale Lady\b",), "shouts": (r"\bShouts from\b",),
    "vile": (r"(?:^|[.!?…]\s+)Vile[.!?…]",), "maul": (r"\bSpiked Maul\b",), "conditioning": (r"\bConditioning Kit\b",), "blades": (r"\bBlades of Akatosh\b",), "inhale": (r"\(\s*Inhale\s*\)",),
}.items()}
def glossary_context_advisory(source, term):
    words = _WORD.findall(term) if isinstance(source, str) and isinstance(term, str) else ()
    if not words or not (contexts := _GLOSSARY_CONTEXT_PATTERNS.get(" ".join(w.casefold() for w in words))): return False
    find, seen = re.compile(r"(?<![A-Za-z0-9_])" + r"\s+".join(map(re.escape, words)) + r"(?![A-Za-z0-9_])", re.I), False
    for seg in _glossary_visible_segments(source):
        for m in find.finditer(seg):
            seen = True
            if not any(c.start() <= m.start() and m.end() <= c.end() for p in contexts for c in p.finditer(seg)): return False
    return seen
def glossary_term_occurs(text, term, surface_forms=()):
    if not (isinstance(text, str) and isinstance(term, str) and term): return False
    vis = tuple(_glossary_visible_segments(text))
    return any(isinstance(f, str) and f and not (len(toks := _WORD.findall(f)) == 1 and toks[0].islower()) and any(re.search(r"(?<!\w)(?<![A-Za-z]-)" + re.escape(f) + r"(?!\w)(?!-[A-Za-z])", p) for p in vis) for f in (term, *surface_forms))
def _glossary_surface_at(segment, start, end, forms):
    if ((start and (segment[start - 1].isalnum() or segment[start - 1] == "_")) or (end < len(segment) and (segment[end].isalnum() or segment[end] == "_")) or (start >= 2 and segment[start - 1] == "-" and segment[start - 2].isalpha()) or (end + 1 < len(segment) and segment[end] == "-" and segment[end + 1].isalpha())):
        return None
    surf = segment[start:end]
    return next((f for f in forms if f == surf and (w := _WORD.findall(f)) and not (len(w) == 1 and w[0].islower())), None)
def glossary_hits(text, index, limit=14):
    hits, seen_keys = [], set()
    for seg in _glossary_visible_segments(text):
        words = list(_WORD.finditer(seg))
        taken = [False] * len(words)
        for sz in range(min(_MAX_TERM_WORDS, len(words)), 0, -1):
            for st in range(len(words) - sz + 1):
                if any(taken[st:st + sz]) or (surf := " ".join(m.group().casefold() for m in words[st:st + sz])) in seen_keys: continue
                if not (found := index.get(surf)) or is_glossary_stopword(found[0]): continue
                if (matched := _glossary_surface_at(seg, words[st].start(), words[st + sz - 1].end(), getattr(index, "forms", {}).get(surf, (found[0],)))) is None or text.strip().casefold() == found[0].casefold() or glossary_context_advisory(text, matched):
                    continue
                hits.append([matched, found[1]])
                seen_keys.add(surf)
                taken[st:st + sz] = [True] * sz
                if len(hits) >= limit: return hits
    return hits
_GLOSSARY_SUPPORT_CACHE = {}
def _glossary_support_copy(ev): return {k: (v.copy() if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in ev.items()}
def glossary_supported_keys(index, known_pairs, authoritative_keys=(), min_contexts=3, consensus_pct=60, *, official_keys=(), case_counts=None):
    trusted = {" ".join(w.casefold() for w in _WORD.findall(en)) for en in authoritative_keys if isinstance(en, str)}
    official_pairs, off_keys = (official_keys if isinstance(official_keys, dict) else {}), frozenset(" ".join(w.casefold() for w in _WORD.findall(en)) for en in official_keys if isinstance(en, str))
    case_counts, h = (case_counts if isinstance(case_counts, dict) else {}), hashlib.sha256()
    def put(*vals):
        for v in vals: h.update(len(b := str(v).encode("utf-8")).to_bytes(4, "big") + b)
    put("support.v3.value-core.official-or-combined", min_contexts, consensus_pct)
    for tag, seq in (("reviewed", sorted(trusted)), ("official", sorted(off_keys))):
        for k in seq: put(tag, k)
    for k, (en, zh) in sorted(index.items()): put("term", k, en, zh, *(x for f in getattr(index, "forms", {}).get(k, ()) for x in ("form", f)), *(("caps", k, repr(case_counts.get(k))) if k in off_keys else ()))
    for tag, sm in (("pair", known_pairs), ("official-pair", official_pairs)):
        for en, zh in sorted(sm.items()):
            if isinstance(en, str) and isinstance(zh, str): put(tag, en, zh)
    if (cached := _GLOSSARY_SUPPORT_CACHE.get(ckey := h.digest())) is not None: return set(cached[0]), _glossary_support_copy(cached[1])
    vals, off_vals, tot, agr, off_tot, off_agr = defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(int)
    forms, max_w = getattr(index, "forms", {}), max((len(k.split(" ")) for k in index), default=0)
    for en, zh in known_pairs.items():
        if not (isinstance(en, str) and isinstance(zh, str)): continue
        obs = set()
        for seg in _glossary_visible_segments(en):
            words = list(_WORD.finditer(seg))
            for st in range(len(words)):
                part = []
                for ln in range(1, min(max_w, len(words) - st) + 1):
                    part.append(words[st + ln - 1].group().casefold())
                    if (k := " ".join(part)) in index and k not in obs and en.casefold() != index[k][0].casefold() and _glossary_surface_at(seg, words[st].start(), words[st + ln - 1].end(), forms.get(k, (index[k][0],))) is not None:
                        obs.add(k)
        is_off = en in official_pairs and official_pairs[en] == zh
        for k in obs:
            full = index[k][1]
            vals[k].append(zh)
            tot[k], agr[k] = tot[k] + 1, agr[k] + (full in zh)
            if is_off:
                off_vals[k].append(zh)
                off_tot[k], off_agr[k] = off_tot[k] + 1, off_agr[k] + (full in zh)
    def passes(c, m): return c >= min_contexts and m * 100 >= c * consensus_pct
    supported, enforced_values, basis = set(), {}, {}
    for k, (_en, full) in index.items():
        if (n := tot[k]) < min_contexts:
            if k in trusted:
                supported.add(k)
                enforced_values[k], basis[k] = full, "reviewed-no-evidence"
            continue
        chosen, why = (full, "official-full") if passes(off_tot[k], off_agr[k]) else ((full, "combined-full") if passes(n, agr[k]) else (None, None))
        if chosen is None:
            for ln in range(len(full) - 1, 1, -1):
                core = full[:ln]
                if all(0x3400 <= ord(c) <= 0x9fff or 0xf900 <= ord(c) <= 0xfaff or 0x20000 <= ord(c) <= 0x2ebef for c in core):
                    if passes(off_tot[k], sum(core in t for t in off_vals[k])):
                        chosen, why = core, "official-core"
                        break
                    if passes(n, sum(core in t for t in vals[k])):
                        chosen, why = core, "combined-core"
                        break
        if chosen is not None:
            supported.add(k)
            enforced_values[k], basis[k] = chosen, why
    ev = {"tested": len(index), "supported": len(supported), "total": dict(tot), "agree": dict(agr), "official_total": dict(off_tot), "official_agree": dict(off_agr), "enforced_values": enforced_values, "basis": basis}
    _GLOSSARY_SUPPORT_CACHE.clear()
    _GLOSSARY_SUPPORT_CACHE[ckey] = (frozenset(supported), _glossary_support_copy(ev))
    return supported, ev
def glossary_filter_supported(index, supported, enforced_values=None):
    ev, sel = enforced_values or {}, _GlossaryIndex()
    for k, pair in index.items():
        if k in supported:
            sel[k] = (pair[0], ev.get(k, pair[1]))
            if k in index.forms: sel.forms[k] = list(index.forms[k])
    return sel
def todo_batches(sc, known=(), skip_mods=(), size=300, index=None, include_kept_source=False, english_words=()):
    known, skip_mods, items = set(known), tuple(skip_mods), {}
    for gap in sc.gaps:
        if (txt := gap["text"]) in known or (not include_kept_source and keep_source_text(txt, english_words=english_words)) or (skip_mods and gap["mod"].startswith(skip_mods)): continue
        rank = 1 if not _in_plugin(gap) else (2 if sc.parsed[gap["parsed"]]["record"]["localized"] else 0)
        it = items.setdefault(txt, {"en": txt, "count": 0, "class": gap["class"], "where": f"{gap['record']}.{gap['subrecord']} {gap['plugin']}", "rank": rank})
        if not it.get("ctx"):
            ctx_p = [f"edid={gap['edid']}" for _ in (1,) if gap.get("edid")] + [f"key={gap['formid']}" for _ in (1,) if not _in_plugin(gap) and gap.get("formid") not in (None, "-")]
            if ctx_p: it["ctx"] = "; ".join(ctx_p)
        it["count"] += 1
        it["rank"] = min(it["rank"], rank)
    ordered = sorted(items.values(), key=lambda i: (i["rank"], -i["count"], i["en"]))
    for it in ordered: it["terms"] = glossary_hits(it["en"], index) if index and it["class"] == "EN" else []
    return [ordered[i:i + size] for i in range(0, len(ordered), size)]
def merge_batch(batch, answers, dictionary):
    wanted, added, problems = {it["en"] for it in batch}, 0, []
    for en, cht in answers.items():
        if rsn := ("not in this batch" if en not in wanted else batch_problems(en, cht)): problems.append({"en": en, "cht": cht, "reason": rsn})
        else:
            added += en not in dictionary
            dictionary[en] = cht
    return {"added": added, "problems": problems}
def save_dictionary(path, entries):
    existing = read_json(path) if (path := Path(path)).is_file() else {}
    existing["entries"] = dict(sorted(entries.items()))
    existing.setdefault("schema", "modops.cht-dictionary.v1")
    write_json(path, existing, sort_keys=False)
def cht_todo(sc, filled=(), dictionary=None, *, excluded_texts=(), english_words=()):
    dictionary, filled, excluded_texts = dictionary or {}, set(filled), set(excluded_texts)
    excluded, surfaces, mod_surfaces, kept_source, kept_where, mods = defaultdict(int), defaultdict(int), defaultdict(lambda: defaultdict(int)), defaultdict(int), {}, defaultdict(dict)
    for idx, gap in enumerate(sc.gaps):
        if idx in filled or gap["class"] not in ("EN", "CHS"): continue
        txt = gap["text"]
        if rsn := keep_source_reason(txt, english_words=english_words):
            kept_source[txt] += 1
            kept_where.setdefault(txt, {"mods": set(), "reason": rsn})["mods"].add(gap["mod"])
        elif txt in excluded_texts: excluded[txt] += 1
        else:
            surf = "localized_strings" if gap.get("string_id") is not None else gap["surface"]
            surfaces[surf], mod_surfaces[gap["mod"]][surf] = surfaces[surf] + 1, mod_surfaces[gap["mod"]][surf] + 1
            entry = mods[gap["mod"]].setdefault(txt, {"text": txt, "count": 0, "class": gap["class"], "context": {k: gap[k] for k in ("surface", "plugin", "formid", "record", "subrecord")}, **({"suggestion": dictionary[txt]} if txt in dictionary else {})})
            entry["count"] += 1
    rows = sorted(({"mod": m, "strings": sum(e["count"] for e in ent), "unique": len(ent), "surfaces": dict(sorted(mod_surfaces[m].items())), "entries": ent} for m, txts in mods.items() for ent in (sorted(txts.values(), key=lambda e: (-e["count"], e["text"])),)), key=lambda r: (-r["unique"], r["mod"].casefold()))
    return {"schema": "modops.cht-todo.v1", "profile": sc.ctx.profile, "strings": sum(r["strings"] for r in rows), "unique": sum(r["unique"] for r in rows),
            "surfaces": dict(sorted(surfaces.items())), "excluded": {"strings": sum(excluded.values()), "unique": len(excluded)},
            "kept_source": {"strings": sum(kept_source.values()), "unique": len(kept_source)},
            "kept_source_entries": [{"text": t, "count": kept_source[t], "reason": kept_where[t]["reason"], "mods": sorted(kept_where[t]["mods"])} for t in sorted(kept_source)],
            "mods": rows}
STALE_RECEIPT, STALE_ERRORS = "modops-cht-stale.json", []
def stale_plugins(profile_dir):
    if not (path := Path(profile_dir) / STALE_RECEIPT).is_file(): return []
    try:
        return sorted({r["plugin"] for m in read_json(path).get("mods", {}).values() for r in m.get("plugins", ()) if isinstance(r, dict) and isinstance(r.get("plugin"), str)}, key=str.casefold)
    except (OSError, ValueError, AttributeError) as exc:
        STALE_ERRORS.append(f"{STALE_RECEIPT}: {type(exc).__name__}: {exc}")
        return []
def stale_english_counts(sc, plugins, *, english_words=()):
    wanted, keys = {n.casefold(): n for n in plugins}, ("total", "CHT", "left", "left_chs", "kept", "identifiers", "other")
    rows, kept, left, other = {n: dict.fromkeys(keys, 0) for n in wanted.values()}, [], [], []
    def add(name, key, items, item):
        rows[name][key] += 1
        items.append(item)
    for k, cm in sc.plugin_classes.items():
        if k in wanted: rows[wanted[k]]["total"], rows[wanted[k]]["CHT"] = sum(cm.values()), cm.get("CHT", 0)
    for k, items in sc.plugin_nonprose.items():
        if k in wanted:
            for it in items:
                if it["class"] == "ID": add(wanted[k], "identifiers", kept, {**it, "reason": "editor-style identifier (technical id, not prose)"})
                else: add(wanted[k], "other", other, it)
    for gap in sc.gaps:
        if _in_plugin(gap) and (name := wanted.get(gap["plugin"].casefold())) and gap["class"] in ("EN", "CHS"):
            it = {"plugin": name, **{k: gap[k] for k in ("formid", "record", "subrecord", "class", "text")}}
            if rsn := keep_source_reason(gap["text"], english_words=english_words): add(name, "kept", kept, {**it, "reason": rsn})
            else:
                add(name, "left", left, it)
                rows[name]["left_chs"] += gap["class"] == "CHS"
    totals = {k: sum(r[k] for r in rows.values()) for k in keys}
    totals["english_after"] = totals["left"] + totals["kept"] + totals["identifiers"]
    return {"plugins": dict(sorted(rows.items(), key=lambda kv: kv[0].casefold())), "totals": totals, "kept": kept, "left": left, "other": other}
def _scan_with_prior_fill(ctx, hand_path):
    src_scan = scan_profile(ctx)
    merged, harvested = prior_dictionary(src_scan, hand := load_dictionary(hand_path))
    src_scan.validated_targets = targets = _validated_installed_fill_targets(src_scan, {**_id_exact_entries(merged), **_usable_fill_dictionary(src_scan, merged)[0]})
    if not any(targets.values()): return src_scan, hand, harvested, merged
    sc = scan_profile(ctx, validated_targets=targets, prior=src_scan)
    sc.rejected, sc.rejected_gaps = src_scan.rejected, src_scan.rejected_gaps
    return sc, hand, harvested, merged
@owner_terms.one_stat_per_run()
def stale_report(ctx, dictionary_path=None, plugins=None): return stale_english_counts(_scan_with_prior_fill(ctx, Path(dictionary_path) if dictionary_path else (p if (p := ctx.profile_dir / "modops-translate-dictionary.json").is_file() else ROOT / "config/cht-dictionary.json"))[0], stale_plugins(ctx.profile_dir) if plugins is None else plugins)
def cht_pipeline_inputs(ctx, dictionary_path=None, scan=None, *, excluded_texts=()):
    sc, game = scan if scan is not None else _init_scan(ctx)[0], getattr(ctx, "game", None)
    mo2, font_rels = getattr(ctx, "mo2", None), (_SMF_FONT_INI, _VBT_INI, _DRP_INI, *(r for _, r, _ in _CHT_FONT_TARGETS), "Interface/ImGuiIcons/Fonts/" + _CHT_SKSE_FONT, "Interface/ImGuiIcons/Fonts/OFL.txt")
    junk_rels = tuple(f"Interface/JunkIt/{n}" for n in (_CHT_FULL_CJK_FONT, "LICENSE.md", "OFL.txt", "ResourceHanRounded-OFL.txt"))
    font_paths = ({p for m in sc.enabled if m != FILL_MOD for r in (font_rels + (junk_rels if m.startswith("Junk It ") else ())) if (p := Path(mo2) / "mods" / m / r).is_file()} | {p for r in font_rels if (p := Path(mo2) / "overwrite" / r).is_file()}) if mo2 is not None else set()
    paths = {it["path"] for it in sc.visible.values()} | {c["path"] for ch in plugin_copies(sc).values() for c in ch} | font_paths | {
        Path(dictionary_path) if dictionary_path else ROOT / "config/cht-dictionary.json", owner_terms.DEFAULT_PATH, JAPANESE_SOURCE_PATH, TAIWAN_UNIFY_PATH, FORCED_WORDS_PATH, PEX_NOTIFICATIONS_PATH, SKSE_UI_CONFIG_PATH,
        *(Path(__file__).with_name(f"modops_{n}.py") for n in ("translate", "conflicts", "owner_terms", "closure", "s2twp", "decision_engine", "lstring", "vfs_engine")),
        *(ROOT / f"config/cht-{n}.json" for n in ("glossary-overrides", "taiwan-terms", "s2t-ambiguous")),
        *(p for p in ((Path(game) / "Data" / "Skyrim - Interface.bsa", Path(game) / "Skyrim.ccc") if game else ()) if p.is_file()),}
    # Only CHT suppliers: a grass or mesh-only mod moving in modlist.txt must not invalidate the fill.
    root = Path(mo2 or "") / "mods"
    owners = {m for ch in sc.providers.values() for m, _ in ch}
    owners |= {p.relative_to(root).parts[0] for p in paths if p.is_relative_to(root)}
    supplies = lambda m: m in owners or any(any((root / m).glob(g)) for g in ("*.bsa", "Interface/fontconfig*.txt", "SKSE/Plugins/SkyPatcher"))
    return {"language": "english", "enabled_low_first": [m for m in sc.enabled if supplies(m)], "active_plugins": sorted(set(active_plugins(ctx.profile_dir))), "load_order": list(getattr(sc, "load_order", ())), "runtime": sc.runtime,
            "files": {str(p): (hash_file(p) if p.is_file() else None) for p in sorted(paths)},
            "resources": {rel: [{"mod": m, "source": str(s), "sha256": sha256_bytes(s.read_bytes())} for m, s in ch] for rel, ch in sorted(sc.providers.items())},
            "excluded_texts": sorted(set(excluded_texts))}
@owner_terms.one_stat_per_run()
def cht_pipeline(ctx, out_dir, dictionary_path=None, *, excluded_texts=()):
    out_dir, hand_path = Path(out_dir), (Path(dictionary_path) if dictionary_path else ROOT / "config/cht-dictionary.json")
    out_dir.mkdir(parents=True, exist_ok=True)
    sc, hand, harvested, merged = _scan_with_prior_fill(ctx, hand_path)
    fits, excluded_texts = fit_table(sc), tuple(sorted(set(excluded_texts)))
    inputs, fill = cht_pipeline_inputs(ctx, hand_path, sc, excluded_texts=excluded_texts), build_cht_fill(ctx, merged, out_dir / "fill" / FILL_NAME, scan=sc)
    after = scan_profile(ctx, extra=[(Path(f["path"]).name, f["path"]) for f in fill["files"]], extra_resources=[(f["relative"], f["path"]) for f in fill["resource_files"]], validated_targets=fill["validated_targets"])
    before, now, todo = sc.report["overall"], after.report["overall"], cht_todo(after, dictionary=merged, excluded_texts=excluded_texts)
    english = desc_ini_report(after.winners, limit=None)["samples"]
    todo["rejected"] = [*rejected_rows(sc), *({"text": r["text"], "count": 1, "class": "EN", "mod": r["mod"], "reason": "description row is still English",
        "context": {"surface": "desc_ini", "plugin": r["file"], "formid": "-", "record": "DESC", "subrecord": "INI"}} for r in english)]
    ck = ("CHT", "CHS", "EN", "ID", "OTHER", "JA", "untranslated", "percent_cht")
    summary = {"schema": "modops.cht-fill.v1", "profile": ctx.profile, "fingerprint": sha256_json(inputs), "inputs": inputs,
        "dictionary": {"hand": len(hand), "harvested": len(harvested["entries"]), "merged": len(merged), "conflicts": len(harvested["conflicts"]),
                       "sources": harvested["sources"], "rejected_entries": fill["rejected_entries"][:50], "rejected_count": len(fill["rejected_entries"])},
        "identifiers": {"skipped": before["ID"], "en_with_identifiers": before["EN"] + before["ID"], "en_without_identifiers": before["EN"]},
        "fill": {**{k: fill[k] for k in ("files", "records", "strings", "resource_files", "surface_strings", "skipped")}, "load_order": "load the whole fill mod and its plugins last"},
        "coverage": {"before": {k: before[k] for k in ck}, "after": {k: now[k] for k in ck}},
        "japanese_source": {"before": sc.report["japanese_source"]["count"], "after": after.report["japanese_source"]["count"], "mods_after": after.report["japanese_source"]["mods"]},
        "todo": {"strings": todo["strings"], "unique": todo["unique"], "mods": len(todo["mods"]), "rejected": len(todo["rejected"])},
        "fit": {"rows": len(fits), "match": sum(r["fit"] == "MATCH" for r in fits), "stale": sum(r["fit"] == "STALE" for r in fits), "unknown": sum(r["fit"] == "UNKNOWN" for r in fits)},
    }
    del STALE_ERRORS[:]
    stale = stale_plugins(ctx.profile_dir)
    if STALE_ERRORS: summary["stale_cht_error"] = list(STALE_ERRORS)
    if stale:
        cnts = stale_english_counts(after, stale)
        summary["stale_cht"] = {"plugins": cnts["plugins"], "totals": cnts["totals"], "kept": cnts["kept"], "left": cnts["left"][:200]}
    for name, payload in (("cht-fit.json", fits), ("cht-dictionary-harvested.json", {"schema": "modops.cht-dictionary.v1", **harvested}), ("cht-fill-summary.json", summary), ("cht-todo.json", todo)):
        write_json(out_dir / name, payload, sort_keys=False)
    summary["scan_after"] = after
    return summary
def render_markdown(report, mod_limit=None):
    o, pct = report["overall"], lambda v: "n/a" if v is None else f"{v:.2f}%"
    lines = ["# Traditional Chinese coverage", "",
        f"Profile `{report['profile']}`: {report['plugins_scanned']} plugins scanned, **{pct(o['percent_cht'])} CHT** ({o['CHT']} CHT, {o['CHS']} CHS, {o['EN']} EN, {o['ID']} editor-style identifiers skipped, {o['OTHER']} other, {o['JA']} Japanese source (kana, never counted as CHT), {o['overridden']} overridden by a later plugin, {o['unresolved']} unresolved string IDs). Untranslated = EN + CHS = **{o['untranslated']}**. Read-only; plugins are never edited.",
        "", "## By surface", "", "| Surface | CHT | CHS | EN | ID | OTHER | Unresolved | % CHT |", "|---|---:|---:|---:|---:|---:|---:|---:|",
        *(f"| {n} | {c['CHT']} | {c['CHS']} | {c['EN']} | {c['ID']} | {c['OTHER']} | {c['unresolved']} | {pct(c['percent_cht'])} |" for n, c in sorted(report["surfaces"].items())),
        "", "## Mods by untranslated strings", "", "| Mod | Untranslated | CHT | CHS | EN | ID | OTHER | % CHT | Plugins |", "|---|---:|---:|---:|---:|---:|---:|---:|---|",
        *(f"| {m['mod']} | {m['untranslated']} | {m['totals']['CHT']} | {m['totals']['CHS']} | {m['totals']['EN']} | {m['totals']['ID']} | {m['totals']['OTHER']} | {pct(m['percent_cht'])} | {', '.join(m['plugins'])} |" for m in report["mods"][:mod_limit]),
        "", "## First untranslated samples", "",]
    for m in report["mods"]:
        if not m["untranslated"]: break
        lines.extend([f"### {m['mod']} ({m['untranslated']})", *(f"- `{s['plugin']}` {s['formid']} {s['record']}.{s['subrecord']}: {s['text'].replace('|', '\\|').replace(chr(10), ' ')}" for s in m["samples"][:5]), ""])
    lines.extend(["## Interface translation files", "", "| File | English from | Chinese from | Keys | Missing in Chinese |", "|---|---|---|---:|---:|",
        *(f"| {t['file']} | {t['english_provider']} | {t['chinese_provider'] or '-'} | {t['keys']} | {'-' if t['missing_in_chinese'] is None else t['missing_in_chinese']} |" for t in report["translation_files"]),
        "", "## MCM config.json", "", "| File | Provider | Strings | CJK | `$key` references |", "|---|---|---:|---:|---:|",
        *(f"| {e['file']} | {e['provider']} | {e['strings']} | {e['cjk']} | {e['keyed']} |" for e in report["mcm_configs"]),
        *(["", "## Active plugins with no file found", "", *(f"- {n}" for n in report["active_plugins_not_found"])] if report["active_plugins_not_found"] else []),
        *(["", "## Problems", "", *(f"- {mod}: {p}" for mod, p in probs)] if (probs := [(m["mod"], p) for m in report["mods"] for p in m["problems"]]) else []),
    ])
    return "\n".join(lines) + "\n"
def write_report(report, out_dir):
    (out_dir := Path(out_dir)).mkdir(parents=True, exist_ok=True)
    jp, mp = out_dir / "modops-translate.json", out_dir / "modops-translate.md"
    write_json(jp, report, sort_keys=False)
    mp.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    return jp, mp
def run(args, out_dir=None):
    import modops
    if not (ctx := modops.Context(args)).profile_dir.is_dir(): raise modops.ModopsError("MO2 profile does not exist")
    o, (_, md_path) = (report := build_report(ctx))["overall"], write_report(report, out_dir or ctx.profile_dir)
    print(f"[translate] {report['plugins_scanned']} plugins: {o['percent_cht']}% CHT, {o['untranslated']} untranslated (EN {o['EN']}, CHS {o['CHS']}); {md_path}")
    return 0
def main(argv=None):
    import argparse, modops
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog", "out", "fill-dir", "dictionary"): parser.add_argument(f"--{name}", default=None)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--stale-report", action="store_true")
    args = parser.parse_args(argv)
    if args.stale_report:
        rep = stale_report(modops.Context(args), args.dictionary)
        if args.out: write_json(Path(args.out) / "stale-english.json", rep, sort_keys=False)
        t = rep["totals"]
        print(f"[translate] stale plugins: {t['total']} strings, {t['CHT']} CHT, {t['english_after']} English after the fill ({t['kept']} kept source, {t['identifiers']} identifiers, {t['left']} left: {t['left'] - t['left_chs']} EN, {t['left_chs']} CHS)")
        return 0
    code = run(args, out_dir=args.out)
    if args.fill_dir:
        c = (s := cht_pipeline(modops.Context(args), args.fill_dir, args.dictionary))["coverage"]
        print(f"[translate] fill: {s['fill']['strings']} strings in {s['fill']['records']} records, {len(s['fill']['files'])} plugin(s); CHT {c['before']['percent_cht']}% -> {c['after']['percent_cht']}%; {s['todo']['unique']} unique texts left for a translator")
    return code
def strip_skypatcher_english_names(mods_dir, enabled_mods, out_dir, *, dictionary=None):
    """T16: overlay each winning SkyPatcher ini translating or stripping English fullName tokens; other directives stay."""
    from modops_vfs_engine import SP_FULLNAME, _ce_won, sp_english
    out_dir, rows, written = Path(out_dir), [], set()
    def sub(m):
        if not sp_english(name := m.group(1)): return m.group(0)
        if dictionary and (hit := _translation_for(name, dictionary, "plugin")) and not re.search(r"[:,=|~\r\n]", hit):
            return m.group(0)[:m.start(1) - m.start(0)] + hit + m.group(0)[m.end(1) - m.start(0):]
        return ""
    mods = [m for m in enabled_mods if m.casefold() != out_dir.name.casefold()]
    for rel, src in _ce_won(mods_dir, mods, "SKSE/Plugins/SkyPatcher/**/*.ini").items():
        dst, kept, n = out_dir.joinpath(*src.parts[-len(Path(rel).parts):]), [], 0
        for ln in src.read_bytes().decode("utf-8", "replace").split("\n"):
            if (new := ln if ln.lstrip().startswith((";", "#")) else SP_FULLNAME.sub(sub, ln)) != ln:
                n += 1
                if not new.strip() or ":" not in new.partition("=")[2]: continue  # no directive left
            kept.append(new)
        if n:
            data = "\n".join(kept).encode("utf-8")
            if not dst.is_file() or dst.read_bytes() != data: atomic_replace_bytes(dst, data, make_parents=True)
            written.add(dst.relative_to(out_dir).as_posix().casefold())
            rows.append({"rel": rel, "lines": n})
    for old in sorted((out_dir / "SKSE/Plugins/SkyPatcher").rglob("*.ini")):  # source gone, disabled or clean: drop the stale overlay copy
        if old.relative_to(out_dir).as_posix().casefold() not in written: old.unlink()
    return rows
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
