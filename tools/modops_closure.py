"""Terminology rules (T6a) of one translation: glossary terms, official names, owner terms and leftover English."""
import re
from collections import Counter, defaultdict
from pathlib import Path
import modops_owner_terms as owner_terms, modops_translate as tr
_BRACKET = re.compile(r"\[[^\]\r\n]*\]")
MAINLAND_EXTRA = (
    "插件", "信息", "質量", "默認", "激活", "用戶", "登錄", "網絡", "鼠標", "屏幕", "文件夾", "服務器", "硬盤", "打印", "軟件", "硬件", "視頻", "音頻", "調試")
_INTERJECTIONS = frozenset(("hello", "greetings", "welcome", "well", "yes", "no", "please", "thanks", "sorry", "listen", "look", "come", "go", "stop", "wait", "help"))
_WORDS = re.compile(r"[A-Za-z](?:[A-Za-z']*[A-Za-z])?")
_EDGE = re.compile(r"\A(\s*).*?(\s*)\Z", re.S)
_TABLE_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
_CJK = re.compile("[一-鿿]")
LABEL_FIELDS = ("FULL", "ITXT")
VERB_STARTS = frozenset((
    "Explore Retrieve Return Talk Find Speak Defeat Kill Collect Deliver Bring Visit "
    "Go Enter Travel Meet Ask Read Obtain Complete Investigate Escort Clear Destroy Steal Learn Take Use Open Get Search Follow Report Protect Rescue Help Check Fight Join Seek Convince Persuade Examine Discover Reach Stop Choose Wait Start Give Cast Accept Activate Pick Optional").split())
_AEDRA, _DAEDRA = ("伊德拉", "聖靈", "創世神", "阿埃德拉", "眾神", "諸神"), ("迪德拉", "魔神", "魔族", "魔侯", "外來神", "魔裔", "達德拉")
ALT_FORMS = {"Tamriel": ("泰姆瑞爾",), "Dwemer": ("鍛莫", "矮人"), "The Rift": ("裂谷",),
    "Bosmer": ("木精靈", "波茲莫"), "Dunmer": ("丹莫", "暗精靈"), "Altmer": ("傲爾特莫", "高等精靈"), "Orsimer": ("歐瑞斯莫", "獸人"),
    "Aedra": _AEDRA, "Aedric": _AEDRA, "Daedra": _DAEDRA, "Daedric": _DAEDRA,
    "Shrine of Mehrunes Dagon": ("神殿", "祭壇"), "Whiterun": ("白漫",), "Solitude": ("獨孤城",), "Dragonborn": ("龍裔",), "Skyrim": ("天際",)}
_QUOTED = re.compile(r"[（(「『\"“][^）)」』\"”]*[）)」』\"”]")
def glossary_table_terms(path):
    terms = {}
    try: text = Path(path).read_text(encoding="utf-8-sig")
    except OSError: return terms
    for line in text.splitlines():
        if (m := _TABLE_ROW.match(line)):
            en, zh = m.group(1), m.group(2)
            if en not in ("English", "---") and _CJK.search(zh) and not re.search(r"[/(),;]", en + zh) and len(en) <= 40 and "|" not in zh: terms.setdefault(en, zh)
    return terms
def _surface_form(text, surf): return tr.taiwan_unify(text, surface=surf, include_owner=False) if surf == "vmad" else text
def _mask_hidden(text): return tr._GLOSSARY_HIDDEN.sub(lambda m: " " * len(m.group()), text)
def _occurrences(term, text, flags=0): return re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(term) + r"(?![A-Za-z0-9-])", text, flags)
def _inside_longer(start, end, spans): return any(o[0] <= start and end <= o[1] and o[1] - o[0] > end - start for o in spans)
class Rules:
    def __init__(self, *, official_cache=None, overrides_path=None, glossary_md=None):
        import modops_model_translate as mt
        taiwan = tuple(dict.fromkeys((*mt._taiwan_terms(), *MAINLAND_EXTRA)))
        self.ambiguous, self.owner = mt._ambiguous_examples(), owner_terms.load_rules()
        unify = lambda d: {k: tr.taiwan_unify(v, include_owner=False) for k, v in d.items()}
        def unify_amb(en, vs):
            if not isinstance(vs, dict): return vs
            out = {}
            for v, n in vs.items():
                u = tr.taiwan_unify(owner_terms.apply(en, v, self.owner), include_owner=False)
                out[u] = out.get(u, 0) + n
            return out
        overrides = unify(owner_terms.apply_table(mt._overrides(overrides_path), self.owner))
        official, ambig_off, case_counts, lowercase = {}, {}, None, ()
        if official_cache:
            data = mt._json(official_cache, {})
            if isinstance(data, dict) and isinstance(data.get("entries"), dict):
                official = unify(owner_terms.apply_table({k: v for k, v in data["entries"].items() if isinstance(k, str) and isinstance(v, str)}, self.owner))
                ambig_off = {en: unify_amb(en, vs) for en, vs in (data.get("ambiguous", {}) or {}).items()}
                case_counts, lowercase = data.get("case_counts"), frozenset(data.get("lowercase_words", ()) or ())
        for en, vs in ambig_off.items():
            if isinstance(vs, dict) and len(vs) == 1: official.setdefault(en, next(iter(vs)))
        blob = "\n".join(official.values())
        self.taiwan = tuple(t for t in taiwan if blob.count(t) < 3)
        blocked = {k.casefold() for k, vs in ambig_off.items() if not (isinstance(vs, dict) and len(vs) == 1)}
        fixed = {**official, **overrides}
        keys = tr.glossary_ambiguous_keys(fixed, blocked, chosen_keys=overrides)
        index = tr.glossary_index(fixed, lowercase_words=lowercase, ambiguous_keys=keys, mainland_terms=self.taiwan)
        supported, ev = tr.glossary_supported_keys(index, fixed, authoritative_keys=overrides, official_keys=official, case_counts=case_counts)
        self.index, self.lowercase, self.ambiguous_keys, self.mt = tr.glossary_filter_supported(index, supported, ev["enforced_values"]), lowercase, keys, mt
        self.exact = {**{k: v for k, v in official.items() if k.casefold() not in blocked}, **overrides}
        self._ordinary = tr._keep_source_dictionary_words() | tr._GLOSSARY_STOPWORDS | _INTERJECTIONS
        self.proper = self._proper_nouns(official)
        terms = {en: zh for en, zh in official.items() if en.casefold() not in blocked and self._official_term(en, zh)}
        if glossary_md: terms.update(unify(owner_terms.apply_table(glossary_table_terms(glossary_md), self.owner)))
        terms.update(overrides)
        self.terms, self.whole_text_only = {}, set()
        for en, zh in terms.items():
            if tr.is_glossary_stopword(en): continue
            if " " not in en and en not in ALT_FORMS and self._common_word(en):
                self.whole_text_only.add(en)
                continue
            forms = {zh, *ALT_FORMS.get(en, ())} | (set(ambig_off.get(en, ())) if isinstance(ambig_off, dict) else set())
            for r in self.owner:
                if r.matches(en): forms.update(r.forms())
            self.terms[en] = frozenset(forms)
        self._phrases = defaultdict(list)
        for en, zh in official.items():
            if 2 <= len(en.split()) <= 6 and len(en) <= 60 and len(zh) <= 24 and _CJK.search(zh) and re.fullmatch(r"[A-Za-z' ,.-]+", en):
                self._phrases[_WORDS.findall(en)[0].casefold()].append((en.rstrip(" ."), zh))
        self.names = {en: zh for en, zh in official.items() if en.casefold() not in blocked and en not in self.terms and 2 <= len(en.split()) <= 4 and len(en) <= 40 and re.fullmatch(r"[A-Z][A-Za-z'-]*(?: (?:of|the|and|[A-Z][A-Za-z'-]*))+", en) and en.split()[0] not in VERB_STARTS and en.split()[0] not in ("Board", "Take", "Leave", "Pick") and 2 <= len(zh) <= 10 and re.fullmatch(r"[一-鿿．·-]+", zh)}
        self._by_word = defaultdict(list)
        for en in self.terms: self._by_word[_WORDS.findall(en)[0].casefold()].append(en)
    def _owner_form_present(self, term, cht): return any(f in cht for r in self.owner if r.matches(term) for f in r.forms())
    def _common_word(self, word):
        f = word.casefold()
        return f in self.lowercase or f in self._ordinary or word not in self.proper
    @staticmethod
    def _proper_nouns(official):
        cap, low = Counter(), Counter()
        for text in official:
            for i, m in enumerate(_WORDS.finditer(text)):
                w = m.group()
                if w[0].islower(): low[w.casefold()] += 1
                elif i: cap[w] += 1
        return frozenset(w for w, n in cap.items() if n >= 2 and not low[w.casefold()])
    def _official_term(self, en, zh):
        words = en.split()
        if not (3 <= len(en) <= 40 and 1 <= len(words) <= 4 and en[0].isupper() and re.fullmatch(r"[A-Za-z' -]+", en) and 1 <= len(zh) <= 12 and _CJK.search(zh) and not re.search(r"[，。？！：；、「」…<>%$\[\]{}\d]", zh) and words[0] not in VERB_STARTS):
            return False
        if len(words) == 1: return len(en) >= 5 and en in self.proper and en.casefold() not in self._ordinary
        if any(w == "the" and (i == 0 or words[i - 1] != "of") for i, w in enumerate(words)): return False
        return all(w[0].isupper() or w in ("of", "the") for w in words) and any(w in self.proper for w in words if w not in ("of", "the"))
    def _term_problem(self, en, cht, surf="plugin"):
        visible = _mask_hidden(en)
        for word in {w.casefold() for w in _WORDS.findall(visible)}:
            for phrase, zh in self._phrases.get(word, ()):
                if phrase in visible and (zh in cht or _surface_form(zh, surf) in cht): visible = visible.replace(phrase, " " * len(phrase))
        folded = {w.casefold() for w in _WORDS.findall(visible)}
        folded |= {w[:-2] for w in folded if w.endswith("'s") and len(w) > 3}
        found = [(m.start(), m.end(), term) for word in folded for term in self._by_word.get(word, ()) for m in _occurrences(term, visible, re.I if " " in term else 0) if all(w[0].isupper() or w in ("of", "the", "and", "in") for w in m.group().split()) or not term[0].isupper()]
        for start, end, term in sorted(set(found)):
            if _inside_longer(start, end, found): continue
            forms = {_surface_form(f, surf) for f in self.terms[term]}
            if any(f in cht or (len(f) >= 3 and f[:-1] in cht) for f in forms): continue
            if " " not in term and any(f.endswith("人") for f in forms) and re.match(r" [A-Z]", visible[end:]): continue
            lead = visible[:start].rstrip(" \"'(")
            if " " not in term and (not lead or lead[-1] in ".!?:\n") and term.casefold() in self._ordinary: continue
            return f"glossary term not preserved: {term} ({' or '.join(sorted(forms))})"
        return None
    def _name_problem(self, en, cht, surf="plugin"):
        visible, hits = _mask_hidden(en), []
        for name, zh in self.names.items():
            for m in _occurrences(name, visible) if name in visible else ():
                tail = visible[m.end():]
                before, after = re.search(r"([A-Za-z'-]+)[ ]$", visible[:m.start()]), re.match(r" ([A-Za-z'-]+)", tail)
                if (before and before.group(1)[0].isupper() and not before.group(1).endswith("'s")) or (after and after.group(1)[0].isupper()) or re.match(r" of [A-Z]", tail): continue
                hits.append((m.start(), m.end(), name, zh))
        for start, end, name, zh in sorted(hits):
            if _inside_longer(start, end, hits): continue
            zh_s = _surface_form(zh, surf)
            if zh_s not in cht and (len(zh_s) < 3 or zh_s[:-1] not in cht): return f"official name not preserved: {name} ({zh_s})"
        return None
    def _english_left(self, en, cht):
        if en == cht: return None
        allowed = set(_WORDS.findall(tr._GLOSSARY_HIDDEN.sub(" ", en)))
        folded, visible = {w.casefold() for w in allowed}, tr._GLOSSARY_HIDDEN.sub(" ", cht)
        for m in _QUOTED.finditer(visible):
            words = _WORDS.findall(m.group())
            if words and all(w.casefold() in folded for w in words): visible = visible.replace(m.group(), " ")
        left = [w for w in _WORDS.findall(visible) if len(w) > 1 and not (w.isupper() and w.casefold() in folded) and not (w in allowed and w[0].isupper() and w.casefold() not in self._ordinary)]
        return ("English words left: " + ", ".join(list(dict.fromkeys(left))[:5])) if left else None
    def problem(self, row, cht):
        en, surf = row["en"], ("vmad" if row.get("surface") in ("translation_txt", "mcm_config", "vmad", "skse_ui", "tween_json") else "plugin")
        if not isinstance(cht, str) or not cht.strip(): return "empty translation"
        if _EDGE.match(cht).groups() != _EDGE.match(en).groups(): return "leading or trailing whitespace differs"
        if tr._KANA.search(en) or tr._KANA.search(cht): return "kana (Japanese) text"
        if (stale := owner_terms.old_forms(en, cht, self.owner)): return "owner term: " + ", ".join(f"use {new} not {old}" for _r, old, new in stale)
        exact = None if (ex := self.exact.get(en)) is None else _surface_form(ex, surf)
        if exact != cht and (absent := owner_terms.missing_forms(en, cht, self.owner)): return "owner term: " + ", ".join(f"{rid} needs {' or '.join(forms)}" for rid, forms in absent)
        if len(_BRACKET.findall(en)) != len(_BRACKET.findall(cht)) or en.count("[") != cht.count("[") or en.count("]") != cht.count("]"): return "square brackets differ"
        if ({row.get("field", "")} | {x.rsplit(".", 1)[-1] for x in row.get("also", ()) or ()}) & set(LABEL_FIELDS) and len(cht) > max(16, len(en)): return "short player-visible label too long"
        if tr.is_mojibake_text(cht): return "mojibake or corrupted characters"
        terms = [] if exact == cht or row.get("class") != "EN" else [[h[0], _surface_form(h[1], surf)] for h in tr.glossary_hits(en, self.index) if h[0] not in self.whole_text_only and not self._owner_form_present(h[0], cht)]
        reason = self.mt.check_answer({"en": en, "terms": terms, "where": f"{row.get('record', '')}.{row.get('field', '')} {row.get('plugin', '')}"}, cht, taiwan=self.taiwan, ambiguous=self.ambiguous, exact=exact, lowercase_words=self.lowercase, ambiguous_keys=self.ambiguous_keys, surface=surf)
        if reason and exact is not None and reason.startswith("authoritative"): return f"{reason}: use {exact}"
        if exact == cht: return reason
        prob = reason or self._term_problem(en, cht, surf) or self._name_problem(en, cht, surf) or self._english_left(en, cht)
        return prob or ("non-unified Taiwan terminology or glyph" if tr.taiwan_unify(cht, surface=surf, include_owner=False) != cht else None)
