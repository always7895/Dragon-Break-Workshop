"""Contract and CHT codec leaf shared by Phase S/R, the FOMOD solver, the crash bisect and the final scan.

Every contract is a tuple, so no caller can widen it at runtime. It imports only `re` (no model, network
or process module), so any engine and the model-blocked Phase R replay can depend on it without a cycle.
"""
import re
PHASE_SR_KINDS = ("sort_order", "conflict_tiebreak", "compat_patch_select", "crash_hypothesis", "cht_term_disambig", "fomod_choice")
# A fomod_choice escalation is keyed by exactly these fields; candidates_sha256 is the
# sha256 of the sorted candidate names joined by "\n" (UTF-8).
FOMOD_KEY_FIELDS = ("archive_sha256", "step_idx", "group_name", "candidates_sha256")
# (anchor kind, crash-log section header, line regex with a `mod` group), probe rank order.
CRASH_PARSE_ANCHORS = (
    ("faulting_dll", "PROBABLE CALL STACK:",
     r"^\s*\[\s*[0-7]\]\s+0x[0-9A-Fa-f]+\s+(?P<mod>[^\s+]+\.dll)\+"),
    ("formid_owner", "POSSIBLE RELEVANT OBJECTS:",
     r"File:\s*[`\"'](?P<mod>[^`\"']+\.es[mpl])[`\"']"),
    ("asset_winner", "POSSIBLE RELEVANT OBJECTS:",
     r"[`\"'](?P<mod>(?:meshes|textures)[\\/][^`\"']+\.(?:nif|dds|tri|hkx))[`\"']"),
)
TAG = re.compile(r"<[^>]*>|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")
PAGEBREAK = re.compile(r"\[pagebreak\]", re.I)
KANA = re.compile(r"[ぁ-ゖゝ-ゟァ-ヺー-ヿ\u31f0-\u31ff\uff66-\uff9d]")  # + phonetic extensions, half-width katakana
HANGUL = re.compile(r"[\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\ud7b0-\ud7ff]")  # syllables, jamo, compat jamo, extended A/B
COUNT_KEYS = {"KR": "korean_left", "JA": "japanese_left", "CHS": "simplified_left"}
def body(text):
    """Visible text only: tags, format codes and [pagebreak] markers become spaces."""
    return PAGEBREAK.sub(" ", TAG.sub(" ", text))
def placeholder_tokens(text): return sorted(TAG.findall(text) + [m.casefold() for m in PAGEBREAK.findall(text)])
def has_hangul(text): return isinstance(text, str) and HANGUL.search(TAG.sub(" ", text)) is not None
def script_class(text, simplified_only=frozenset()):
    """'KR', 'JA' or 'CHS' for a leaked script, else None. Hangul is never filed as OTHER."""
    visible = TAG.sub(" ", text)
    if HANGUL.search(visible): return "KR"
    if KANA.search(visible): return "JA"
    return "CHS" if any(ch in simplified_only for ch in visible) else None
def leak_counts(strings, simplified_only=frozenset()):
    counts = dict.fromkeys(COUNT_KEYS.values(), 0)
    for s in strings:
        if (kind := script_class(s, simplified_only)): counts[COUNT_KEYS[kind]] += 1
    return counts
def missing_glyphs(text, glyphs):
    """Visible non-ASCII characters the font lacks; no glyph table means none is covered."""
    return sorted({ch for ch in body(text) if ord(ch) > 0x7F and ch not in glyphs})
