from functools import lru_cache
from pathlib import Path
from modops_shared import (
    REPO_ROOT, ap, gt, gv, is_text, j0, leq, lgt, mkd, ntext, vin,
)
_DATA = REPO_ROOT / 'config/opencc'
_VALUE = object()
_CONTEXT_ST_PHRASES = {"姓范": ("姓范",), "姓余": ("姓余",)}
def _str(text):
    if ntext(text): raise TypeError("s2twp input must be a string")
    return text
def _read_dictionary(name):
    entries = {}
    path = _DATA / name
    for num, raw in enumerate(path.read_text("utf-8").splitlines(), 1):
        if not raw or raw.startswith("#"): continue
        source, sep, rest = raw.partition("\t")
        values = tuple(rest.split()) if sep else ()
        if not source or not values or source in entries: raise ValueError('{}:{}: invalid or duplicate OpenCC row'.format(path, num))
        entries[source] = values
    return entries
def _trie(entries):
    root = {}
    for source, values in entries.items():
        node = root
        for ch in source: node = node.setdefault(ch, {})
        node[_VALUE] = values[0]
    return root
def _longest_match(text, start, trie):
    node = trie
    best_end = start
    best_val = None
    end = start
    while end < len(text) and vin(text, end, node):
        node = node[text[end]]
        end += 1
        if _VALUE in node: best_end, best_val = end, node[_VALUE]
    return best_end, best_val
def _replace_phrases(text, trie):
    out = []
    pos = 0
    while pos < len(text):
        end, rep = _longest_match(text, pos, trie)
        out.append(text[pos] if rep is None else rep)
        pos = pos + 1 if rep is None else end
    return j0(out)
def _st_segments(text, tables):
    trie, chars = gv(tables, 'st_phrase_trie st_characters')
    out = []
    pos = 0
    while pos < len(text):
        end, rep = _longest_match(text, pos, trie)
        ch = text[pos]
        out.append((ch, chars.get(ch, (ch,))[0]) if rep is None else (text[pos:end], rep))
        pos = pos + 1 if rep is None else end
    return out
@lru_cache(maxsize=1)
def _tables():
    st_p = {**_read_dictionary("STPhrases.txt"), **_CONTEXT_ST_PHRASES}
    st_c = _read_dictionary("STCharacters.txt")
    tw_p = _read_dictionary("TWPhrases.txt")
    tw_v = _read_dictionary("TWVariants.txt")
    trad = {ch for d in (st_p, st_c, tw_p, tw_v) for vals in d.values() for v in vals for ch in v}
    return mkd('st_phrases st_phrase_trie st_characters tw_phrases tw_phrase_trie tw_variants tw_variant_trie simplified_only one_to_many',
        st_p, _trie(st_p), st_c, tw_p, _trie(tw_p), tw_v, _trie(tw_v),
        frozenset(k for k, vals in st_c.items() if k not in trad and any(v != k for v in vals)),
        frozenset(k for k, vals in st_c.items() if lgt(set(vals), 1)),
    )
def _convert_taiwan(text, tables): return _replace_phrases(_replace_phrases(text, tables["tw_phrase_trie"]), tables["tw_variant_trie"])
def simplified_conversion(text): return j0((v for _, v in _st_segments(text, _tables()))) if _str(text) else ""
def convert(text): return _convert_taiwan(simplified_conversion(text), _tables()) if _str(text) else ""
def simplified_only_characters(): return _tables()["simplified_only"]
def _poly_tw_walk(text, t):
    pos = 0
    marks = {}
    parts = []
    for s, trad in _st_segments(_str(text), t):
        if leq(s, 1) and s in t["one_to_many"] and lgt(cands := polysemy_candidates(s), 1): marks[pos] = (s, len(trad), cands)
        parts.append(trad)
        pos += len(trad)
    s1 = j0(parts)
    trie, vt = gv(t, 'tw_phrase_trie tw_variant_trie')
    i = 0
    while i < len(s1):
        end, rep = _longest_match(s1, i, trie)
        if rep is not None:
            yield False, None, _replace_phrases(rep, vt)
            i = end
        elif (mk := marks.get(i)) is not None:
            yield True, mk[0], mk[2]
            i += mk[1]
        else:
            yield False, None, _replace_phrases(s1[i], vt)
            i += 1
def unmatched_polysemy_chars(text): return tuple(dict.fromkeys(s for p, s, _ in _poly_tw_walk(text, _tables()) if p))
def polysemy_candidates(ch):
    t = _tables()
    return tuple(dict.fromkeys(_convert_taiwan(v, t) for v in gt(t["st_characters"], _str(ch))))
def poly_template(text, slots):
    return j0((f"\ufdd0{len(slots) - 1}\ufdd1" if p and not slots.append(v) else v for p, _, v in _poly_tw_walk(text, _tables())))
def one_to_many_expectations(text):
    tables = _tables()
    out = []
    for src, trad in _st_segments(_str(text), tables):
        if any(ch in tables["one_to_many"] for ch in src):
            exp = _convert_taiwan(trad, tables)
            if exp and (src, exp) not in out: ap(out, src, exp)
    return tuple(out)
