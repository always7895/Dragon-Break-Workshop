"""Pure-Python Simplified Chinese to Traditional Chinese (Taiwan) conversion.

Dictionary data is vendored from BYVoid/OpenCC ver.1.2.0 under config/opencc.
The conversion order follows that release's s2twp.json:
ST phrases/characters, Taiwan phrases, then Taiwan variants.
"""

from functools import lru_cache
from pathlib import Path


_DATA = Path(__file__).resolve().parents[1] / "config" / "opencc"
_VALUE = object()
_CONTEXT_ST_PHRASES = {
    # OpenCC's character default selects 範/餘 in these tested surname phrases.
    # Preserve the Taiwan surname readings when the surrounding word makes them clear.
    "姓范": ("姓范",),
    "姓余": ("姓余",),
}


def _read_dictionary(name):
    entries = {}
    path = _DATA / name
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw or raw.startswith("#"):
            continue
        source, separator, raw_values = raw.partition("\t")
        values = tuple(raw_values.split()) if separator else ()
        if not source or not values:
            raise ValueError(f"{path}:{number}: malformed OpenCC dictionary row")
        if source in entries:
            raise ValueError(f"{path}:{number}: duplicate OpenCC dictionary key {source!r}")
        entries[source] = values
    return entries


def _trie(entries):
    root = {}
    for source, values in entries.items():
        node = root
        for char in source:
            node = node.setdefault(char, {})
        node[_VALUE] = values[0]
    return root


def _longest_match(text, start, trie):
    node = trie
    best_end = start
    best_value = None
    end = start
    while end < len(text):
        node = node.get(text[end])
        if node is None:
            break
        end += 1
        if _VALUE in node:
            best_end = end
            best_value = node[_VALUE]
    return best_end, best_value


def _replace_phrases(text, trie):
    output = []
    position = 0
    while position < len(text):
        end, replacement = _longest_match(text, position, trie)
        if replacement is None:
            output.append(text[position])
            position += 1
        else:
            output.append(replacement)
            position = end
    return "".join(output)


def _simplified_to_traditional_segments(text, phrase_trie, characters):
    segments = []
    position = 0
    while position < len(text):
        end, replacement = _longest_match(text, position, phrase_trie)
        if replacement is not None:
            source = text[position:end]
            segments.append((source, replacement))
            position = end
            continue
        source = text[position]
        segments.append((source, characters.get(source, (source,))[0]))
        position += 1
    return segments


@lru_cache(maxsize=1)
def _tables():
    """Read and index the pinned tables once per process."""
    st_phrases = _read_dictionary("STPhrases.txt")
    st_phrases.update(_CONTEXT_ST_PHRASES)
    st_characters = _read_dictionary("STCharacters.txt")
    tw_phrases = _read_dictionary("TWPhrases.txt")
    tw_variants = _read_dictionary("TWVariants.txt")
    # OpenCC's ordered lists use their first value as the default conversion.
    st_phrase_trie = _trie(st_phrases)
    tw_phrase_trie = _trie(tw_phrases)
    tw_variant_trie = _trie(tw_variants)

    # A character is Simplified-only when its ST mapping changes it and no
    # vendored Traditional output uses that character. This is data-derived.
    traditional_characters = set()
    for dictionary in (st_phrases, st_characters, tw_phrases, tw_variants):
        for values in dictionary.values():
            for value in values:
                traditional_characters.update(value)
    simplified_only = frozenset(
        source for source, values in st_characters.items()
        if source not in traditional_characters and any(value != source for value in values)
    )
    one_to_many = frozenset(
        source for source, values in st_characters.items()
        if len(set(values)) > 1
    )
    return {
        "st_phrases": st_phrases,
        "st_phrase_trie": st_phrase_trie,
        "st_characters": st_characters,
        "tw_phrases": tw_phrases,
        "tw_phrase_trie": tw_phrase_trie,
        "tw_variants": tw_variants,
        "tw_variant_trie": tw_variant_trie,
        "simplified_only": simplified_only,
        "one_to_many": one_to_many,
    }


def _convert_st_segments(text, tables):
    return _simplified_to_traditional_segments(
        text, tables["st_phrase_trie"], tables["st_characters"])


def _convert_taiwan(text, tables):
    text = _replace_phrases(text, tables["tw_phrase_trie"])
    return _replace_phrases(text, tables["tw_variant_trie"])


def convert(text):
    """Convert text using OpenCC's s2twp dictionary order."""
    if not isinstance(text, str):
        raise TypeError("s2twp input must be a string")
    if not text:
        return text
    tables = _tables()
    traditional = "".join(value for _source, value in _convert_st_segments(text, tables))
    return _convert_taiwan(traditional, tables)


def simplified_conversion(text):
    """Return only the ST phrase/character stage for source-script detection."""
    if not isinstance(text, str):
        raise TypeError("s2twp input must be a string")
    if not text:
        return text
    tables = _tables()
    return "".join(value for _source, value in _convert_st_segments(text, tables))


def has_simplified_phrase_difference(text):
    """Detect changed OpenCC ST phrases without treating character variants as CHS."""
    if not isinstance(text, str):
        raise TypeError("s2twp input must be a string")
    if not text:
        return False
    trie = _tables()["st_phrase_trie"]
    position = 0
    while position < len(text):
        end, replacement = _longest_match(text, position, trie)
        if replacement is None:
            position += 1
        else:
            if text[position:end] != replacement:
                return True
            position = end
    return False


def has_taiwan_phrase_difference(text):
    """Detect a Taiwan phrase rewrite after the ST stage, without flagging variants.

    This identifies Simplified Mainland wording such as 信息 and 屏幕 whose
    characters can look Traditional but whose phrase is translated for Taiwan.
    """
    if not isinstance(text, str):
        raise TypeError("s2twp input must be a string")
    if not text:
        return False
    tables = _tables()
    traditional = "".join(value for _source, value in
                          _convert_st_segments(text, tables))
    return _replace_phrases(traditional, tables["tw_phrase_trie"]) != traditional


def simplified_only_characters():
    """Return data-derived Simplified-only characters used by source detection."""
    return _tables()["simplified_only"]


def one_to_many_expectations(text):
    """Return source spans and expected s2twp text for one-to-many ST spans."""
    if not isinstance(text, str):
        raise TypeError("s2twp input must be a string")
    tables = _tables()
    expectations = []
    for source, traditional in _convert_st_segments(text, tables):
        if any(char in tables["one_to_many"] for char in source):
            expected = _convert_taiwan(traditional, tables)
            if expected and (source, expected) not in expectations:
                expectations.append((source, expected))
    return tuple(expectations)


def one_to_many_characters():
    """Return STCharacters keys with multiple official output alternatives."""
    return _tables()["one_to_many"]
