import re
from collections import Counter, defaultdict
from pathlib import Path
import modops_owner_terms as owner_terms, modops_translate as tr
from modops_shared import (
    ap, cfin, cfnin, g0, gd, gin, gne, gs, gt, is_dict, is_text, jc, jn, leq, lge, lgt, lle, llt, lne, load_consts,
    ndict, nrx, ntext, nv, qa_table, suniq, uniq, vapp, vit, vle, vnin, vt,
)
from re import fullmatch as _rfull
load_consts(globals(), "closure_c")
_CL = qa_table("closure")
MAINLAND_EXTRA = vt(_CL, "mainland_extra")
_INTERJECTIONS = frozenset(_CL["interjections"])
LABEL_FIELDS = _QT100
VERB_STARTS = frozenset(_CL["verb_starts"].split())
_AEDRA = vt(_CL, "aedra")
_DAEDRA = vt(_CL, "daedra")
ALT_FORMS = {k: (_AEDRA if v == "__AEDRA__" else _DAEDRA if v == "__DAEDRA__" else tuple(v)) for k, v in vit(_CL, "alt_forms")}
def glossary_table_terms(path):
    terms = {}
    try: text = Path(path).read_text("utf-8-sig")
    except OSError: return terms
    for line in text.splitlines():
        if (m := _TABLE_ROW.match(line)):
            en = m[1]
            zh = m[2]
            if en not in _QT101 and _CJK.search(zh) and nrx(_QR102, en + zh) and lle(en, 40) and "|" not in zh: terms.setdefault(en, zh)
    return terms
def _surface_form(text, surf): return tr.taiwan_unify(text, surface=surf, include_owner=False) if surf == "vmad" else text
def _mask_hidden(text): return tr._GLOSSARY_HIDDEN.sub(lambda m: " " * len(m.group()), text)
def _occurrences(term, text, flags=0): return re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(term) + r"(?![A-Za-z0-9-])", text, flags)
def _inside_longer(start, end, spans): return any(vle(o, 0, start) and end <= o[1] and o[1] - o[0] > end - start for o in spans)
class Rules:
    def __init__(self, *, official_cache=None, overrides_path=None, glossary_md=None):
        import modops_model_translate as mt
        taiwan = tuple(dict.fromkeys((*mt._taiwan_terms(), *MAINLAND_EXTRA)))
        self.ambiguous, self.owner = mt._ambiguous_examples(), owner_terms.load_rules()
        def unify(d): return {k: tr.taiwan_unify(v, include_owner=False) for k, v in d.items()}
        def unify_amb(en, vs):
            if ndict(vs): return vs
            out = {}
            for v, n in vs.items():
                u = tr.taiwan_unify(owner_terms.apply(en, v, self.owner), include_owner=False)
                out[u] = g0(out, u) + n
            return out
        overrides = unify(owner_terms.apply_table(mt._overrides(overrides_path), self.owner))
        official = {}
        ambig_off = {}
        case_counts = None
        lowercase = ()
        if official_cache:
            data = mt._json(official_cache, {})
            if is_dict(data) and is_dict(data.get("entries")):
                official = unify(owner_terms.apply_table({k: v for k, v in vit(data, "entries") if is_text(k) and is_text(v)}, self.owner))
                ambig_off = {en: unify_amb(en, vs) for en, vs in (gd(data, "ambiguous") or {}).items()}
                case_counts = data.get("case_counts")
                lowercase = frozenset(gt(data, "lowercase_words") or ())
        for en, vs in ambig_off.items():
            if is_dict(vs) and leq(vs, 1): official.setdefault(en, next(iter(vs)))
        blob = jn(official.values())
        self.taiwan = tuple(t for t in taiwan if blob.count(t) < 3)
        blocked = {k.casefold() for k, vs in ambig_off.items() if not (is_dict(vs) and leq(vs, 1))}
        fixed = {**official, **overrides}
        keys = tr.glossary_ambiguous_keys(fixed, blocked, chosen_keys=overrides)
        index = tr.glossary_index(fixed, lowercase_words=lowercase, ambiguous_keys=keys, mainland_terms=self.taiwan)
        supported, ev = tr.glossary_supported_keys(index, fixed, authoritative_keys=overrides, official_keys=official, case_counts=case_counts)
        self.index, self.lowercase, self.ambiguous_keys, self.mt = tr.glossary_filter_supported(index, supported, ev["enforced_values"]), lowercase, keys, mt
        self.exact = {**{k: v for k, v in official.items() if cfnin(k, blocked)}, **overrides}
        self._ordinary = tr._keep_source_dictionary_words() | tr._GLOSSARY_STOPWORDS | _INTERJECTIONS
        self.proper = self._proper_nouns(official)
        terms = {en: zh for en, zh in official.items() if cfnin(en, blocked) and self._official_term(en, zh)}
        if glossary_md: terms.update(unify(owner_terms.apply_table(glossary_table_terms(glossary_md), self.owner)))
        terms.update(overrides)
        self.terms, self.whole_text_only = {}, set()
        for en, zh in terms.items():
            if tr.is_glossary_stopword(en): continue
            if " " not in en and en not in ALT_FORMS and self._common_word(en):
                self.whole_text_only.add(en)
                continue
            forms = {zh, *gt(ALT_FORMS, en)} | (set(gt(ambig_off, en)) if is_dict(ambig_off) else set())
            for r in self.owner:
                if r.matches(en): forms.update(r.forms())
            self.terms[en] = frozenset(forms)
        self._phrases = defaultdict(list)
        for en, zh in official.items():
            if 2 <= len(en.split()) <= 6 and lle(en, 60) and lle(zh, 24) and _CJK.search(zh) and _QR103.fullmatch(en):
                vapp(self._phrases, _WORDS.findall(en)[0].casefold(), (en.rstrip(" ."), zh))
        self.names = {en: zh for en, zh in official.items() if cfnin(en, blocked) and en not in self.terms and 2 <= len(en.split()) <= 4 and lle(en,
            40) and _rfull(r"[A-Z][A-Za-z'-]*(?: (?:of|the|and|[A-Z][A-Za-z'-]*))+", en) and vnin(en.split(), 0, VERB_STARTS) and vnin(en.split(), 0,
                _QT959) and 2 <= len(zh) <= 10 and _rfull(r"[一-鿿．·-]+", zh)}
        self._by_word = defaultdict(list)
        for en in self.terms: vapp(self._by_word, _WORDS.findall(en)[0].casefold(), en)
    def _owner_form_present(self, term, cht): return any(f in cht for r in self.owner if r.matches(term) for f in r.forms())
    def _common_word(self, word):
        f = word.casefold()
        return f in self.lowercase or f in self._ordinary or word not in self.proper
    @staticmethod
    def _proper_nouns(official):
        cap = Counter()
        low = Counter()
        for text in official:
            for i, m in enumerate(_WORDS.finditer(text)):
                w = m.group()
                if w[0].islower(): low[w.casefold()] += 1
                elif i: cap[w] += 1
        return frozenset(w for w, n in cap.items() if n >= 2 and nv(low, w.casefold()))
    def _official_term(self, en, zh):
        words = en.split()
        if not (3 <= len(en) <= 40 and 1 <= len(words) <= 4 and en[0].isupper() and _rfull(r"[A-Za-z' -]+",
            en) and 1 <= len(zh) <= 12 and _CJK.search(zh) and not re.search(r"[，。？！：；、「」…<>%$\[\]{}\d]", zh) and vnin(words, 0, VERB_STARTS)):
            return False
        if leq(words, 1): return lge(en, 5) and en in self.proper and cfnin(en, self._ordinary)
        return False if any(w == "the" and (i == 0 or words[i - 1] != "of") for i,
            w in enumerate(words)) else all(w[0].isupper() or w in _QT1 for w in words) and any(w in self.proper for w in words if w not in _QT1)
    def _term_problem(self, en, cht, surf="plugin"):
        visible = _mask_hidden(en)
        for word in {w.casefold() for w in _WORDS.findall(visible)}:
            for phrase, zh in gt(self._phrases, word):
                if phrase in visible and (zh in cht or _surface_form(zh, surf) in cht): visible = visible.replace(phrase, " " * len(phrase))
        folded = {w.casefold() for w in _WORDS.findall(visible)}
        folded |= {w[:-2] for w in folded if w.endswith("'s") and lgt(w, 3)}
        found = [(m.start(), m.end(), term) for word in folded for term in gt(self._by_word, word) for m in _occurrences(term, visible,
            re.I if " " in term else 0) if all(w[0].isupper() or w in _QT301 for w in m.group().split()) or not term[0].isupper()]
        for start, end, term in suniq(found):
            if _inside_longer(start, end, found): continue
            forms = {_surface_form(f, surf) for f in self.terms[term]}
            if any(f in cht or (lge(f, 3) and f[:-1] in cht) for f in forms): continue
            if " " not in term and any(f.endswith("人") for f in forms) and _QR110.match(visible[end:]): continue
            lead = visible[:start].rstrip(" \"'(")
            if " " not in term and (not lead or lead[-1] in ".!?:\n") and cfin(term, self._ordinary): continue
            return 'glossary term not preserved: {} ({})'.format(term, ' or '.join(sorted(forms)))
        return
    def _name_problem(self, en, cht, surf="plugin"):
        visible = _mask_hidden(en)
        hits = []
        for name, zh in self.names.items():
            for m in _occurrences(name, visible) if name in visible else ():
                tail = visible[m.end():]
                before = _QR111.search(visible[:m.start()])
                after = _QR112.match(tail)
                if (before and before.group(1)[0].isupper() and not before.group(1).endswith("'s")) or (after and after.group(1)[0].isupper()) or re.match(r" of [A-Z]", tail): continue
                ap(hits, m.start(), m.end(), name, zh)
        for start, end, name, zh in sorted(hits):
            if _inside_longer(start, end, hits): continue
            zh_s = _surface_form(zh, surf)
            if zh_s not in cht and (llt(zh_s, 3) or zh_s[:-1] not in cht): return 'official name not preserved: {} ({})'.format(name, zh_s)
        return
    def _english_left(self, en, cht):
        if en == cht: return
        allowed = set(_WORDS.findall(tr._GLOSSARY_HIDDEN.sub(" ", en)))
        folded = {w.casefold() for w in allowed}
        visible = tr._GLOSSARY_HIDDEN.sub(" ", cht)
        for m in _QUOTED.finditer(visible):
            words = _WORDS.findall(m.group())
            if words and all(cfin(w, folded) for w in words): visible = visible.replace(m.group(), " ")
        left = [w for w in _WORDS.findall(visible) if lgt(w, 1) and not (w.isupper() and cfin(w,
            folded)) and not (w in allowed and w[0].isupper() and cfnin(w, self._ordinary))]
        return ("English words left: " + jc(uniq(left)[:5])) if left else None
    def problem(self, row, cht):
        en = row["en"]
        surf = "vmad" if gin(row, "surface", _QT0) else "plugin"
        if ntext(cht) or not cht.strip(): return "empty translation"
        if _EDGE.match(cht).groups() != _EDGE.match(en).groups(): return "leading or trailing whitespace differs"
        if tr._KANA.search(en) or tr._KANA.search(cht): return "kana (Japanese) text"
        if (stale := owner_terms.old_forms(en, cht, self.owner)): return "owner term: " + jc(('use {} not {}'.format(new, old) for _r, old, new in stale))
        exact = None if (ex := self.exact.get(en)) is None else _surface_form(ex, surf)
        if exact != cht and (absent := owner_terms.missing_forms(en, cht,
            self.owner)): return "owner term: " + jc((f"{rid} needs {' or '.join(forms)}" for rid, forms in absent))
        if lne(_BRACKET.findall(en),
            len(_BRACKET.findall(cht))) or en.count("[") != cht.count("[") or en.count("]") != cht.count("]"): return "square brackets differ"
        if ({gs(row, "field")} | {x.rsplit(".", 1)[-1] for x in gt(row, "also") or ()}) & set(LABEL_FIELDS) and lgt(cht, max(16,
            len(en))): return "short player-visible label too long"
        if tr.is_mojibake_text(cht): return "mojibake or corrupted characters"
        reason = self.mt.check_answer({"en": en, "terms": ([] if exact == cht or gne(row, "class", "EN") else [[h[0], _surface_form(h[1],
            surf)] for h in tr.glossary_hits(en, self.index) if vnin(h, 0, self.whole_text_only) and not self._owner_form_present(h[0], cht)]),
                "where": '{}.{} {}'.format(gs(row, 'record'), gs(row, 'field'), gs(row, 'plugin'))}, cht, taiwan=self.taiwan,
                    ambiguous=self.ambiguous, exact=exact, lowercase_words=self.lowercase, ambiguous_keys=self.ambiguous_keys, surface=surf)
        if reason and exact is not None and reason.startswith("authoritative"): return f"{reason}: use {exact}"
        if exact == cht: return reason
        prob = reason or self._term_problem(en, cht, surf) or self._name_problem(en, cht, surf) or self._english_left(en, cht)
        return prob or ("non-unified Taiwan terminology or glyph" if tr.taiwan_unify(cht, surface=surf, include_owner=False) != cht else None)
