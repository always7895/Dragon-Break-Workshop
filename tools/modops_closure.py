"""English closure (T6a): export the English left in the final load order, import translations."""
import argparse, json, re, struct, sys
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops_owner_terms as owner_terms  # noqa: E402
import modops_translate as tr  # noqa: E402
from modops_conflicts import iter_records, iter_subrecords, read_tes4  # noqa: E402
from modops_shared import atomic_replace_bytes, read_json_or, sha256_bytes  # noqa: E402
SCHEMA = "modops.closure.v1"
DEFAULT_CHUNK = 500
DEFAULT_DICTIONARY = ROOT / "config" / "cht-dictionary.json"
MAX_ALSO = 5
_BRACKET = re.compile(r"\[[^\]\r\n]*\]")
MAINLAND_EXTRA = ("插件", "信息", "質量", "默認", "激活", "用戶", "登錄", "網絡", "鼠標", "屏幕", "文件夾", "服務器", "硬盤", "打印", "軟件", "硬件", "視頻", "音頻", "調試")
_INTERJECTIONS = frozenset(("hello", "greetings", "welcome", "well", "yes", "no", "please", "thanks", "sorry", "listen", "look", "come", "go", "stop", "wait", "help"))
_WORDS = re.compile(r"[A-Za-z](?:[A-Za-z']*[A-Za-z])?")
_EDGE = re.compile(r"\A(\s*).*?(\s*)\Z", re.S)
_TABLE_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
_CJK = re.compile("[一-鿿]")
LABEL_FIELDS = ("FULL", "ITXT")
VERB_STARTS = frozenset(("Explore Retrieve Return Talk Find Speak Defeat Kill Collect Deliver Bring Visit Go Enter Travel Meet Ask Read Obtain Complete Investigate Escort Clear Destroy Steal Learn Take Use Open Get Search Follow Report Protect Rescue Help Check Fight Join Seek Convince Persuade Examine Discover Reach Stop Choose Wait Start Give Cast Accept Activate Pick Optional").split())
ALT_FORMS = {"Tamriel": ("泰姆瑞爾",), "Dwemer": ("鍛莫", "矮人"), "The Rift": ("裂谷",), "Bosmer": ("木精靈", "波茲莫"), "Dunmer": ("丹莫", "暗精靈"), "Altmer": ("傲爾特莫", "高等精靈"), "Orsimer": ("歐瑞斯莫", "獸人"), "Aedra": ("伊德拉", "聖靈", "創世神", "阿埃德拉", "眾神", "諸神"), "Aedric": ("伊德拉", "聖靈", "創世神", "阿埃德拉", "眾神", "諸神"), "Daedra": ("迪德拉", "魔神", "魔族", "魔侯", "外來神", "魔裔", "達德拉"), "Daedric": ("迪德拉", "魔神", "魔族", "魔侯", "外來神", "魔裔", "達德拉"), "Shrine of Mehrunes Dagon": ("神殿", "祭壇"), "Whiterun": ("白漫",), "Solitude": ("獨孤城",), "Dragonborn": ("龍裔",), "Skyrim": ("天際",)}
_QUOTED = re.compile(r"[（(「『\"“][^）)」』\"”]*[）)」』\"”]")
_ZH_NAME = re.compile(r"chinese|traditional|\bcht\b|cht[ _-]|[ _-]cht|taiwan|\bzh\b|\btw\b|\btc\b|繁|中文|漢化|汉化|正體|正体|國語", re.I)
SEARCH_ALIASES = {"Alternate Start": ("Live Another Life",), "OBIS SE": ("Organized Bandits",), "The Notice Board SE": ("Notice Board",), "Lore Weapon Expansion SE": ("Lore Weapon Expansion",), "VIGILANT SE": ("Vigilant",), "Wet and Cold SE": ("Wet and Cold",), "Zim's Immersive Artifacts": ("Immersive Artifacts",), "Even Better Quest Objectives SE": ("Better Quest Objectives",), "New Beginnings": ("Live Another Life Extension",)}
def text_id(text): return sha256_bytes(text.encode("utf-8"))[:12]
def mod_slug(mod): return f"{re.sub(r'[^A-Za-z0-9]+', '-', mod).strip('-')[:48] or 'mod'}-{sha256_bytes(mod.encode('utf-8'))[:6]}".lower()
def remaining_gaps(sc, *, english_words=()):
    for gap in sc.gaps:
        if gap["class"] in ("EN", "CHS") and not (gap["surface"] == "translation_txt" and gap["text"].startswith("$")) and not tr.keep_source_reason(gap["text"], english_words=english_words):
            yield gap
def _edid_map(sc):
    out = {}
    for p in getattr(sc, "parsed", ()):
        for k, raw in p["record"].get("edids", {}).items(): out.setdefault(k, raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))
    return out
def _fid(origins, value):
    idx = (value >> 24) & 0xFF
    return (origins[idx], value & 0xFFFFFF) if idx < len(origins) else None
def dialogue_context(path, sc=None):
    out, edids, path = {}, (_edid_map(sc) if sc is not None else {}), Path(path)
    def label(key): return None if key is None else f"{key[0]}:{key[1]:06X}" + (f" {edids[key]}" if edids.get(key) else "")
    def handler(mm, size):
        header = read_tes4(mm, size)
        origins, dial = tr._origins(header["masters"], path), {}
        for pos, kind, flags, form_id, end, dial_pos in iter_records(mm, size, header["start"], top=frozenset((b"DIAL",))):
            if kind not in (b"DIAL", b"INFO") or not form_id: continue
            try: body = tr._record_body(mm, pos, end, flags)
            except (ValueError, struct.error): continue
            subs, conds = {}, []
            for name, payload in iter_subrecords(body):
                subs.setdefault(name, payload)
                if name == b"CTDA" and len(payload) >= 20: conds.append(payload)
            if kind == b"DIAL":
                quest = _fid(origins, struct.unpack("<I", subs[b"QNAM"])[0]) if len(subs.get(b"QNAM", b"")) == 4 else None
                full = subs.get(b"FULL", b"")
                dial[pos] = {"topic": subs.get(b"EDID", b"").split(b"\0", 1)[0].decode("utf-8", "replace"), "topic_text": full.split(b"\0", 1)[0].decode("utf-8", "replace") if len(full) != 4 else "", "quest": label(quest)}
                continue
            ctx = dict(dial.get(dial_pos, {}))
            speakers = [label(_fid(origins, struct.unpack("<I", subs[b"ANAM"])[0]))] if len(subs.get(b"ANAM", b"")) == 4 else []
            voices, aliases = [], []
            for p in conds:
                fn, param = struct.unpack_from("<H", p, 8)[0], struct.unpack_from("<I", p, 12)[0]
                if fn == 72 and (lbl := label(_fid(origins, param))): speakers.append(lbl)
                elif fn == 426 and (lbl := label(_fid(origins, param))): voices.append(lbl)
                elif fn == 566: aliases.append(str(param))
            ctx["speaker"] = ", ".join(list(dict.fromkeys(s for s in speakers if s))[:3]) or None
            ctx["voice_type"] = ", ".join(list(dict.fromkeys(voices))[:3]) or None
            ctx["quest_alias"] = ", ".join(list(dict.fromkeys(aliases))[:3]) or None
            if (key := _fid(origins, form_id)): out[key] = {k: v for k, v in ctx.items() if v}
    try: tr._open_plugin(path, handler)
    except (OSError, ValueError, struct.error, tr.PluginError, tr.zlib.error): pass
    return out
def collect_items(sc, *, english_words=(), known=None):
    known, edids, by_text, contexts, items = known or {}, _edid_map(sc), {}, {}, []
    for gap in remaining_gaps(sc, english_words=english_words): by_text.setdefault(gap["text"], []).append(gap)
    for text, gaps in by_text.items():
        counts = Counter(g["mod"] for g in gaps)
        mod = sorted(counts, key=lambda m: (-counts[m], m.casefold()))[0]
        first = next(g for g in gaps if g["mod"] == mod)
        item = {"id": text_id(text), "mod": mod, "surface": first["surface"], "plugin": first["plugin"], "record": first["record"], "formid": first["formid"], "field": first["subrecord"], "en": text, "class": first["class"], "count": len(gaps)}
        if text in known: item["has_entry"], item["known_cht"] = True, known[text]
        if first["surface"] in ("plugin_text", "vmad"):
            key = (first.get("origin"), first.get("object_id"))
            if edids.get(key): item["editor_id"] = edids[key]
            if first["record"] == "INFO" and first.get("parsed") is not None:
                if first["parsed"] not in contexts: contexts[first["parsed"]] = dialogue_context(sc.parsed[first["parsed"]]["path"], sc)
                if (info := contexts[first["parsed"]].get(key)): item["context"] = info
        else: item["editor_id"] = str(first["formid"])
        others = [f"{g['plugin']}|{g['formid']}|{g['record']}.{g['subrecord']}" for g in gaps if g is not first and g["mod"] == mod][:MAX_ALSO]
        if others: item["also"] = others
        if (other_mods := sorted(m for m in counts if m != mod)): item["shared_with"] = other_mods
        items.append(item)
    return items
def _line(row): return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
def export_batches(sc, out_dir, *, chunk=DEFAULT_CHUNK, english_words=(), known=None, skip_known=False):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    items = collect_items(sc, english_words=english_words, known=known)
    skipped_known = [i for i in items if i.get("has_entry")] if skip_known else []
    if skip_known: items = [i for i in items if not i.get("has_entry")]
    by_mod = defaultdict(list)
    for item in items: by_mod[item["mod"]].append(item)
    rank, mods, written = {"plugin_text": 0, "vmad": 0, "translation_txt": 1, "mcm_config": 2}, [], set()
    for mod in sorted(by_mod, key=lambda m: (-len(by_mod[m]), m.casefold())):
        rows = sorted(by_mod[mod], key=lambda i: (rank.get(i["surface"], 9), i["plugin"].casefold(), i["record"], i["formid"], i["field"], i["en"]))
        files = []
        for start in range(0, len(rows), chunk):
            name = f"{mod_slug(mod)}-{start // chunk + 1:03d}.jsonl"
            (out / name).write_text("".join(_line(r) + "\n" for r in rows[start:start + chunk]), encoding="utf-8", newline="\n")
            written.add(name)
            files.append({"file": name, "lines": len(rows[start:start + chunk])})
        mods.append({"mod": mod, "unique": len(rows), "strings": sum(r["count"] for r in rows), "batches": len(files), "files": files})
    for stale in out.glob("*.jsonl"):
        if stale.name not in written: stale.unlink()
    manifest = {"schema": SCHEMA, "profile": sc.ctx.profile if hasattr(sc, "ctx") else None, "chunk": chunk, "mods": mods, "skipped_known": len(skipped_known), "flagged_known": sum(1 for i in items if i.get("has_entry")), "totals": {"mods": len(mods), "unique": len(items), "strings": sum(i["count"] for i in items), "batches": sum(m["batches"] for m in mods)}}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest
def glossary_table_terms(path):
    terms = {}
    try: text = Path(path).read_text(encoding="utf-8-sig")
    except OSError: return terms
    for line in text.splitlines():
        if (m := _TABLE_ROW.match(line)):
            en, zh = m.group(1), m.group(2)
            if en not in ("English", "---") and _CJK.search(zh) and not re.search(r"[/(),;]", en + zh) and len(en) <= 40 and "|" not in zh: terms.setdefault(en, zh)
    return terms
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
        visible = tr._GLOSSARY_HIDDEN.sub(lambda m: " " * len(m.group()), en)
        for word in {w.casefold() for w in _WORDS.findall(visible)}:
            for phrase, zh in self._phrases.get(word, ()):
                if phrase in visible and (zh in cht or (surf == "vmad" and tr.taiwan_unify(zh, surface=surf, include_owner=False) in cht)): visible = visible.replace(phrase, " " * len(phrase))
        folded = {w.casefold() for w in _WORDS.findall(visible)}
        folded |= {w[:-2] for w in folded if w.endswith("'s") and len(w) > 3}
        found = [(m.start(), m.end(), term) for word in folded for term in self._by_word.get(word, ()) for m in re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(term) + r"(?![A-Za-z0-9-])", visible, re.I if " " in term else 0) if all(w[0].isupper() or w in ("of", "the", "and", "in") for w in m.group().split()) or not term[0].isupper()]
        for start, end, term in sorted(set(found)):
            if any(o != (start, end, term) and o[0] <= start and end <= o[1] and o[1] - o[0] > end - start for o in found): continue
            forms = {tr.taiwan_unify(f, surface=surf, include_owner=False) for f in self.terms[term]} if surf == "vmad" else self.terms[term]
            if any(f in cht or (len(f) >= 3 and f[:-1] in cht) for f in forms): continue
            if " " not in term and any(f.endswith("人") for f in forms) and re.match(r" [A-Z]", visible[end:]): continue
            lead = visible[:start].rstrip(" \"'(")
            if " " not in term and (not lead or lead[-1] in ".!?:\n") and term.casefold() in self._ordinary: continue
            return f"glossary term not preserved: {term} ({' or '.join(sorted(forms))})"
        return None
    def _name_problem(self, en, cht, surf="plugin"):
        visible, hits = tr._GLOSSARY_HIDDEN.sub(lambda m: " " * len(m.group()), en), []
        for name, zh in self.names.items():
            if name not in visible: continue
            for m in re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(name) + r"(?![A-Za-z0-9-])", visible):
                before, after = re.search(r"([A-Za-z'-]+)[ ]$", visible[:m.start()]), re.match(r" ([A-Za-z'-]+)", visible[m.end():])
                if (before and before.group(1)[0].isupper() and not before.group(1).endswith("'s")) or (after and after.group(1)[0].isupper()) or re.match(r" of [A-Z]", visible[m.end():]): continue
                hits.append((m.start(), m.end(), name, zh))
        for start, end, name, zh in sorted(hits):
            if any(o[:3] != (start, end, name) and o[0] <= start and end <= o[1] and o[1] - o[0] > end - start for o in hits): continue
            zh_s = tr.taiwan_unify(zh, surface=surf, include_owner=False) if surf == "vmad" else zh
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
        exact = tr.taiwan_unify(ex, surface=surf, include_owner=False) if (ex := self.exact.get(en)) is not None and surf == "vmad" else ex
        if exact != cht and (absent := owner_terms.missing_forms(en, cht, self.owner)): return "owner term: " + ", ".join(f"{rid} needs {' or '.join(forms)}" for rid, forms in absent)
        if len(_BRACKET.findall(en)) != len(_BRACKET.findall(cht)) or en.count("[") != cht.count("[") or en.count("]") != cht.count("]"): return "square brackets differ"
        if ({row.get("field", "")} | {x.rsplit(".", 1)[-1] for x in row.get("also", ()) or ()}) & set(LABEL_FIELDS) and len(cht) > max(16, len(en)): return "short player-visible label too long"
        if tr.is_mojibake_text(cht): return "mojibake or corrupted characters"
        terms = [] if exact == cht or row.get("class") != "EN" else [[h[0], tr.taiwan_unify(h[1], surface=surf, include_owner=False) if surf == "vmad" else h[1]] for h in tr.glossary_hits(en, self.index) if h[0] not in self.whole_text_only and not self._owner_form_present(h[0], cht)]
        reason = self.mt.check_answer({"en": en, "terms": terms, "where": f"{row.get('record', '')}.{row.get('field', '')} {row.get('plugin', '')}"}, cht, taiwan=self.taiwan, ambiguous=self.ambiguous, exact=exact, lowercase_words=self.lowercase, ambiguous_keys=self.ambiguous_keys, surface=surf)
        if reason and exact is not None and reason.startswith("authoritative"): return f"{reason}: use {exact}"
        if exact == cht: return reason
        prob = reason or self._term_problem(en, cht, surf) or self._name_problem(en, cht, surf) or self._english_left(en, cht)
        return prob or ("non-unified Taiwan terminology or glyph" if tr.taiwan_unify(cht, surface=surf, include_owner=False) != cht else None)
def _read_jsonl(path):
    rows = []
    for num, raw in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not raw.strip(): continue
        try: row = json.loads(raw)
        except ValueError as exc:
            rows.append({"_error": f"line {num}: invalid JSON ({exc})", "_line": num})
            continue
        if not isinstance(row, dict): rows.append({"_error": f"line {num}: not an object", "_line": num})
        else:
            row["_line"] = num
            rows.append(row)
    return rows
def import_files(paths, *, dictionary_path=DEFAULT_DICTIONARY, rules=None, reject_dir=None, dry_run=False):
    rules, dictionary_path = rules or Rules(), Path(dictionary_path)
    data = read_json_or(dictionary_path, None) or {"schema": "modops.cht-dictionary.v1", "entries": {}}
    entries, pending = dict(data.get("entries", {})), {}
    summary = {"files": 0, "lines": 0, "accepted": 0, "added": 0, "unchanged": 0, "kept_existing": 0, "todo": 0, "rejected": 0, "source_chinese": 0, "reasons": Counter(), "per_file": []}
    for path in map(Path, paths):
        rejected, stats = [], Counter()
        for row in _read_jsonl(path):
            summary["lines"] += 1
            if "_error" in row:
                rejected.append({"line": row["_line"], "reason": row["_error"]})
                continue
            en, cht = row.get("en"), row.get("cht")
            if not isinstance(en, str) or not en: rejected.append({"line": row["_line"], "reason": "missing en"})
            elif tr.classify_source(en) == "CHS": stats["source_chinese"] += 1
            elif row.get("id") not in (None, text_id(en)): rejected.append({"id": text_id(en), "line": row["_line"], "en": en, "reason": "id does not match en"})
            elif cht in (None, ""): stats["todo"] += 1
            else:
                if isinstance(cht, str) and cht.strip(): cht = en[:len(en) - len(en.lstrip())] + cht.strip() + en[len(en.rstrip()):]
                if (reason := rules.problem(row, cht)): rejected.append({"id": text_id(en), "line": row["_line"], "en": en, "cht": cht, "reason": reason})
                elif pending.get(en, cht) != cht: rejected.append({"id": text_id(en), "line": row["_line"], "en": en, "cht": cht, "reason": "another line of this import gives a different value"})
                else:
                    pending[en] = cht
                    stats["accepted"] += 1
        for item in rejected: summary["reasons"][item["reason"].split(":")[0]] += 1
        if reject_dir is not None and not dry_run:
            target = Path(reject_dir) / f"{path.stem}.rejected.jsonl"
            if rejected:
                Path(reject_dir).mkdir(parents=True, exist_ok=True)
                target.write_text("".join(_line(r) + "\n" for r in rejected), encoding="utf-8", newline="\n")
            elif target.exists(): target.unlink()
        summary["files"] += 1
        for k in ("accepted", "todo", "source_chinese"): summary[k] += stats[k]
        summary["rejected"] += len(rejected)
        summary["per_file"].append({"file": path.name, "accepted": stats["accepted"], "todo": stats["todo"], "rejected": len(rejected)})
    for en, cht in pending.items():
        if en not in entries:
            entries[en] = cht
            summary["added"] += 1
        else: summary["unchanged" if entries[en] == cht else "kept_existing"] += 1
    if summary["added"] and not dry_run:
        data["entries"] = dict(sorted(entries.items()))
        data.setdefault("schema", "modops.cht-dictionary.v1")
        atomic_replace_bytes(dictionary_path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    summary["reasons"] = dict(summary["reasons"])
    return summary
def known_values(dictionary_path=DEFAULT_DICTIONARY):
    import modops_model_translate as mt
    return tr.usable_dictionary({**tr.load_dictionary(dictionary_path), **mt._overrides()})[0]
def status(batch_dir, dictionary_path=DEFAULT_DICTIONARY):
    entries, done, total, per_mod = tr.load_dictionary(dictionary_path), 0, 0, {}
    for path in sorted(Path(batch_dir).glob("*.jsonl")):
        for row in _read_jsonl(path):
            if "en" in row:
                total += 1
                hit = row["en"] in entries
                done += hit
                slot = per_mod.setdefault(row.get("mod", path.stem), [0, 0])
                slot[0] += hit
                slot[1] += 1
    return {"done": done, "total": total, "todo": total - done, "per_mod": {m: {"done": d, "total": t} for m, (d, t) in sorted(per_mod.items())}}
def search_key(mod_name, version=""):
    name = mod_name[:-len(version)].rstrip() if version and mod_name.endswith(version) else mod_name
    return name.split(" - ")[0].strip() or name
def find_cht_mods(names, catalogue_path=None, *, query=None, files=None, pages=3, page_size=100):
    import modops
    query, files = query or modops.nexus_query, files or modops.nexus_files
    entries = json.loads((Path(catalogue_path) if catalogue_path else ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8-sig")).get("entries", [])
    by_name, known = {e.get("name"): e for e in entries}, {}
    for e in entries:
        for mid in [e.get("modid"), *(e.get("nexus_alias_modids") or [])]:
            if isinstance(mid, int) and mid: known.setdefault(mid, e.get("name"))
    gql = "query($f:ModsFilter,$o:Int,$c:Int){mods(filter:$f,offset:$o,count:$c){totalCount nodes{modId name}}}"
    rows = []
    for name in names:
        entry = by_name.get(name) or {}
        key, seen, found, total = search_key(name, str(entry.get("version") or "")), set(), [], 0
        for text in (key, *SEARCH_ALIASES.get(key, ())):
            for page in range(pages):
                block = (query(gql, {"o": page * page_size, "c": page_size, "f": {"name": [{"value": text, "op": "WILDCARD"}], "gameDomainName": [{"value": "skyrimspecialedition"}]}}).get("mods") or {})
                if page == 0: total += block.get("totalCount") or 0
                nodes = block.get("nodes") or []
                for node in nodes:
                    mid, title = node.get("modId"), str(node.get("name") or "")
                    if mid not in seen and _ZH_NAME.search(title):
                        seen.add(mid)
                        found.append({"modid": mid, "name": title})
                if len(nodes) < page_size: break
        for item in found:
            item["in_catalogue"] = known.get(item["modid"])
            try: item["files"] = [{"fileid": f.get("fileId"), "name": f.get("name"), "version": f.get("version"), "category": f.get("category")} for f in files(item["modid"])]
            except Exception as exc: item["files"], item["files_error"] = [], type(exc).__name__
        rows.append({"mod": name, "search": key, "base_modid": entry.get("modid"), "nexus_matches": total, "candidates": found})
    return rows
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    exp = sub.add_parser("export", help="write JSONL work files for the English left")
    for n in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog"): exp.add_argument(f"--{n}", default=None)
    for a, kw in (("--profile", {"required": True}), ("--out", {"required": True}), ("--chunk", {"type": int, "default": DEFAULT_CHUNK}), ("--mark-known", {"action": "store_true"}), ("--skip-known", {"action": "store_true"})): exp.add_argument(a, **kw)
    imp = sub.add_parser("import", help="validate translated JSONL and merge into the dictionary")
    for a, kw in (("files", {"nargs": "+"}), ("--dictionary", {"default": str(DEFAULT_DICTIONARY)}), ("--official-cache", {"default": None}), ("--glossary", {"default": None}), ("--reject-dir", {"default": None}), ("--dry-run", {"action": "store_true"})): imp.add_argument(a, **kw)
    cht = sub.add_parser("cht-mods", help="Nexus Traditional Chinese translation mods of the top mods")
    for a, kw in (("batch_dir", {}), ("--top", {"type": int, "default": 20}), ("--out", {"required": True})): cht.add_argument(a, **kw)
    stat = sub.add_parser("status", help="how many exported lines already have an entry")
    for a, kw in (("batch_dir", {}), ("--dictionary", {"default": str(DEFAULT_DICTIONARY)})): stat.add_argument(a, **kw)
    args = p.parse_args(argv)
    if args.cmd == "export":
        import modops
        sc = tr.scan_profile(modops.Context(args))
        m = export_batches(sc, args.out, chunk=args.chunk, known=known_values() if args.mark_known or args.skip_known else None, skip_known=args.skip_known)
        print(json.dumps(m["totals"], indent=1))
        return 0
    if args.cmd == "import":
        s = import_files(args.files, dictionary_path=args.dictionary, rules=Rules(official_cache=args.official_cache, glossary_md=args.glossary), reject_dir=args.reject_dir or str(Path(args.files[0]).resolve().parent / "rejected"), dry_run=args.dry_run)
        print(json.dumps({k: v for k, v in s.items() if k != "per_file"}, ensure_ascii=False, indent=1))
        return 0 if not s["rejected"] else 2
    if args.cmd == "cht-mods":
        top = sorted(json.loads((Path(args.batch_dir) / "manifest.json").read_text(encoding="utf-8"))["mods"], key=lambda m: (-m["strings"], m["mod"]))[:args.top]
        rows = find_cht_mods([m["mod"] for m in top])
        for row, mod in zip(rows, top): row["strings"] = mod["strings"]
        Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps([{"mod": r["mod"], "candidates": len(r["candidates"])} for r in rows], ensure_ascii=False, indent=1))
        return 0
    print(json.dumps(status(args.batch_dir, args.dictionary), ensure_ascii=False, indent=1))
    return 0
if __name__ == "__main__": raise SystemExit(main())
