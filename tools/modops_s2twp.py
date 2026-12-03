"""Pure-Python Simplified Chinese to Traditional Chinese (Taiwan) conversion."""
from functools import lru_cache
from pathlib import Path
_DATA = Path(__file__).resolve().parents[1] / "config" / "opencc"
_VALUE = object()
_CONTEXT_ST_PHRASES = {"姓范": ("姓范",), "姓余": ("姓余",)}
def _str(text):
    if not isinstance(text, str):
        raise TypeError("s2twp input must be a string")
    return text
def _read_dictionary(name):
    entries, path = {}, _DATA / name
    for num, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw or raw.startswith("#"):
            continue
        source, sep, rest = raw.partition("\t")
        values = tuple(rest.split()) if sep else ()
        if not source or not values or source in entries:
            raise ValueError(f"{path}:{num}: invalid or duplicate OpenCC row")
        entries[source] = values
    return entries
def _trie(entries):
    root = {}
    for source, values in entries.items():
        node = root
        for ch in source:
            node = node.setdefault(ch, {})
        node[_VALUE] = values[0]
    return root
def _longest_match(text, start, trie):
    node, best_end, best_val, end = trie, start, None, start
    while end < len(text) and text[end] in node:
        node = node[text[end]]
        end += 1
        if _VALUE in node:
            best_end, best_val = end, node[_VALUE]
    return best_end, best_val
def _replace_phrases(text, trie):
    out, pos = [], 0
    while pos < len(text):
        end, rep = _longest_match(text, pos, trie)
        out.append(text[pos] if rep is None else rep)
        pos = pos + 1 if rep is None else end
    return "".join(out)
def _st_segments(text, tables):
    trie, chars, out, pos = tables["st_phrase_trie"], tables["st_characters"], [], 0
    while pos < len(text):
        end, rep = _longest_match(text, pos, trie)
        ch = text[pos]
        out.append((ch, chars.get(ch, (ch,))[0]) if rep is None else (text[pos:end], rep))
        pos = pos + 1 if rep is None else end
    return out
@lru_cache(maxsize=1)
def _tables():
    st_p = {**_read_dictionary("STPhrases.txt"), **_CONTEXT_ST_PHRASES}
    st_c, tw_p, tw_v = _read_dictionary("STCharacters.txt"), _read_dictionary("TWPhrases.txt"), _read_dictionary("TWVariants.txt")
    trad = {ch for d in (st_p, st_c, tw_p, tw_v) for vals in d.values() for v in vals for ch in v}
    return {"st_phrases": st_p, "st_phrase_trie": _trie(st_p), "st_characters": st_c,
            "tw_phrases": tw_p, "tw_phrase_trie": _trie(tw_p), "tw_variants": tw_v, "tw_variant_trie": _trie(tw_v),
            "simplified_only": frozenset(k for k, vals in st_c.items() if k not in trad and any(v != k for v in vals)),
            "one_to_many": frozenset(k for k, vals in st_c.items() if len(set(vals)) > 1)}
def _convert_taiwan(text, tables):
    return _replace_phrases(_replace_phrases(text, tables["tw_phrase_trie"]), tables["tw_variant_trie"])
def simplified_conversion(text):
    return "".join(v for _, v in _st_segments(text, _tables())) if _str(text) else ""
def convert(text):
    return _convert_taiwan(simplified_conversion(text), _tables()) if _str(text) else ""
def has_simplified_phrase_difference(text):
    trie, pos = _tables()["st_phrase_trie"], 0
    if not _str(text):
        return False
    while pos < len(text):
        end, rep = _longest_match(text, pos, trie)
        if rep is not None and text[pos:end] != rep:
            return True
        pos = pos + 1 if rep is None else end
    return False
def has_taiwan_phrase_difference(text):
    if not _str(text):
        return False
    trad = simplified_conversion(text)
    return _replace_phrases(trad, _tables()["tw_phrase_trie"]) != trad
def simplified_only_characters():
    return _tables()["simplified_only"]
def one_to_many_characters():
    return _tables()["one_to_many"]
def one_to_many_expectations(text):
    tables, out = _tables(), []
    for src, trad in _st_segments(_str(text), tables):
        if any(ch in tables["one_to_many"] for ch in src):
            exp = _convert_taiwan(trad, tables)
            if exp and (src, exp) not in out:
                out.append((src, exp))
    return tuple(out)
