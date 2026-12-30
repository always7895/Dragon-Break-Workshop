"""Contract and CHT codec leaf shared by Phase S/R, the FOMOD solver, the crash bisect and the final scan.

Every contract is a tuple, so no caller can widen it at runtime. It imports only `re` (no model, network
or process module), so any engine and the model-blocked Phase R replay can depend on it without a cycle.
"""
import re
# A fomod_choice escalation is keyed by exactly these fields; candidates_sha256 is the
# sha256 of the sorted candidate names joined by "\n" (UTF-8).
FOMOD_KEY_FIELDS = ("archive_sha256", "step_idx", "group_name", "candidates_sha256")
_MARKUP = (
    r"(?i:</?(?:(?:font|br|p|img|mag|dur|area|textformat|span|li|b|i|u)\b[^>]*>"
    r"|a(?=\s+href\s*=|\s*>)[^>]*>|(?:Alias|Global)(?:\.[A-Za-z0-9_]+)?\s*=[^>]*>"
    r"|[A-Za-z_][A-Za-z0-9_.-]*=[^>]*>|[\u4e00-\u9fff][^\s<>=，。、；：！？,;:!?]*=[^\s<>，。、；：！？,;:!?]*>))"
)
TAG = re.compile(_MARKUP + r"|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")
PAGEBREAK = re.compile(r"\[pagebreak\]", re.I)
KANA = re.compile(r"[ぁ-ゖゝ-ゟァ-ヺー-ヿ\u31f0-\u31ff\uff66-\uff9d]")  # + phonetic extensions, half-width katakana
HANGUL = re.compile(r"[\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\ud7b0-\ud7ff]")  # syllables, jamo, compat jamo, extended A/B
CYRILLIC = re.compile(r"[\u0400-\u04ff]")
COUNT_KEYS = {"KR": "korean_left", "JA": "japanese_left", "CHS": "simplified_left"}
def body(text):
    return PAGEBREAK.sub(" ", TAG.sub(" ", text))
def has_hangul(text): return isinstance(text, str) and HANGUL.search(TAG.sub(" ", text)) is not None
def has_cyrillic(text): return isinstance(text, str) and CYRILLIC.search(TAG.sub(" ", text)) is not None
def script_class(text, simplified_only=frozenset(), jp_shinjitai=frozenset()):
    if HANGUL.search((visible := TAG.sub(' ', text))): return "KR"
    if KANA.search(visible) or (jp_shinjitai and any(ch in jp_shinjitai for ch in visible)): return "JA"
    return "RU" if CYRILLIC.search(visible) else "CHS" if any(ch in simplified_only for ch in visible) else None
def leak_counts(strings, simplified_only=frozenset(), jp_shinjitai=frozenset()):
    counts = dict.fromkeys(COUNT_KEYS.values(), 0)
    for s in strings:
        if (kind := script_class(s, simplified_only, jp_shinjitai)):
            counts[k] = counts.get((k := "cyrillic_left" if kind == "RU" else COUNT_KEYS[kind]), 0) + 1
    return counts
def missing_glyphs(text, glyphs):
    return sorted({ch for ch in body(text) if ord(ch) > 0x7F and ch not in glyphs})
